"""Le kit des écrans d'une app (ADR 0322) : ce qu'un écran peut montrer, et son décodeur.

Une app forgée (écrite par le modèle, exécutée en bac à sable, donc non fiable) rend chaque écran en JSON :
``{"ui": 1, "title"?, "subtitle"?, "back"?, "actions"?, "blocks": [...]}``. ``decode`` le vérifie et le
normalise ; les clients (le client web, l'app Android) le dessinent, chacun à sa façon. Rien n'est rendu ici.

Contrat de ``decode`` (celui de l'enveloppe des vues, ``envelope.py``) :

- **jamais d'exception, jamais de rendu partiel** : à la première violation, l'écran entier est refusé, et le
  message nomme le chemin JSON du problème (``blocks[2].items[5].lead.icon : …``) ;
- **clés fermées** partout, clés requises vérifiées, types **exacts** (``type(x) is str``) : un objet exotique
  n'atteint jamais le code du décodeur, et ``True`` n'est pas un entier ;
- **bornes** (``Limits``) : imbrication, blocs, éléments d'une liste, caractères par texte et au total, points
  d'une courbe, séries, images. Un texte trop long refuse l'écran, il n'est jamais tronqué ;
- **jeux fermés** (``ports/forge_kit.py``) : une couleur, un ton, une icône sont nommés, jamais donnés ;
- **liens** : un autre écran de l'app (avec les seuls paramètres qu'il déclare), une adresse ``http(s)``, ou le chat
  (un texte qui préremplit son champ, jamais envoyé). Rien d'autre ;
- **gestes** : un bouton, une case, une puce, un formulaire ne nomment qu'une action **de cet écran**, et leurs
  arguments que les champs qu'elle déclare. Pour qui ne peut que lire (``can_act=False``), ils sont retirés de
  l'écran rendu — vérifiés quand même : un écran invalide l'est pour tous.

Les blocs, leurs champs et ce que chacun accepte sont des **tables** (``BLOCKS``, ``CELLS``, ``SHAPES``) : le
décodeur et le mode d'emploi (``described``) lisent les mêmes, ils ne peuvent pas diverger.
"""

from __future__ import annotations

import datetime
import math
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from mika.kernel.inspect import is_page_param
from mika.kernel.language import COLON, SEMICOLON, quoted
from mika.kernel.translate import localized
from mika.plugins.forge.safe import FORBIDDEN, kind_of, shown, url_problem
from mika.ports import forge_kit as kit
from mika.ports.forge import AppInterface, AppScreenSpec

VERSION = 1
#: un instant d'une app : des millisecondes depuis 1970 ; au-delà, ce sont des microsecondes (une erreur à dire)
_AT_MAX = 10**14
_I64 = 2**63 - 1
_PARAM = re.compile(r"[a-z][a-z0-9_]{0,47}")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,47}")
_MONTH = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


@dataclass(frozen=True, slots=True)
class Limits:
    """Les bornes d'un écran. ``depth`` compte les niveaux de blocs, ``blocks`` les blocs à toutes profondeurs,
    ``items`` les éléments d'une liste (lignes, cellules, puces…), ``points`` ceux d'une courbe, toutes séries."""

    depth: int = 8
    blocks: int = 200
    items: int = 200
    columns: int = 30
    chars: int = 10_000
    total_chars: int = 300_000
    points: int = 2_000
    series: int = 6
    images: int = 24


class Invalid(ValueError):
    """Une violation du contrat, au chemin JSON ``path`` (``""`` : la racine)."""

    def __init__(self, path: str, message: str) -> None:
        message = localized(message)
        super().__init__(f"{path or localized('écran')}{COLON}{message}")
        self.path = path
        self.message = message


def _at(path: str, key: str) -> str:
    step = f".{key}" if _IDENT.fullmatch(key) else f"[{quoted(shown(key))}]"
    return f"{path}{step}" if path else step.removeprefix(".")


def _ix(path: str, index: int) -> str:
    return f"{path}[{index}]"


# ── Les sortes de valeurs ─────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class K:
    """Une sorte de valeur : ce que le mode d'emploi en dit, et comment le décodeur la lit (``None`` : retirée de
    l'écran rendu, un geste pour qui ne peut que lire)."""

    said: str
    read: Callable[[_Decoder, Any, str], Any]


@dataclass(frozen=True, slots=True)
class Shape:
    """Un objet fermé : ses champs requis et facultatifs (nom → sorte), et sa règle d'ensemble (``check`` : rend
    l'objet décodé, ou ``None`` pour le retirer)."""

    name: str
    required: Mapping[str, K]
    optional: Mapping[str, K] = field(default_factory=dict)
    check: Callable[[_Decoder, dict[str, Any], str], dict[str, Any] | None] | None = None
    said: str = ""

    @property
    def allowed(self) -> frozenset[str]:
        return frozenset((*self.required, *self.optional))


def text(most: int = 0) -> K:
    return K(f"texte ≤{most}" if most else "texte", lambda d, v, p: d.text(v, p, most))


TEXT = text()
LABEL = text(80)


def integer(lo: int, hi: int) -> K:
    return K(f"entier {lo}–{hi}" if hi < 10_000 else f"entier ≥{lo}", lambda d, v, p: d.integer(v, p, lo, hi))


def choice(*options: str) -> K:
    return K("|".join(o or "« »" for o in options), lambda d, v, p: d.choice(v, p, options))


def _number(d: _Decoder, v: Any, p: str) -> int | float:
    return d.number(v, p)


def _ratio(d: _Decoder, v: Any, p: str) -> float:
    return min(1.0, max(0.0, float(d.number(v, p))))


def _text_or_number(d: _Decoder, v: Any, p: str) -> str | int | float:
    return d.number(v, p) if type(v) in (int, float) else d.text(v, p, 40)


NUMBER = K("nombre", _number)
RATIO = K("nombre 0–1", _ratio)
BOOL = K("vrai|faux", lambda d, v, p: d.boolean(v, p))
SHORT = K("texte ou nombre", _text_or_number)
ICON = K("icône", lambda d, v, p: d.closed(v, p, kit.ICONS, "icône inconnue"))
COLOR = K("couleur", lambda d, v, p: d.closed(v, p, kit.COLORS, "couleur inconnue"))
TONE = K("ton", lambda d, v, p: d.closed(v, p, kit.TONES, "ton inconnu"))
IMAGE = K("image", lambda d, v, p: d.image(v, p))
AT = K("instant", lambda d, v, p: d.instant(v, p))
MONTH = K("mois AAAA-MM", lambda d, v, p: d.pattern(v, p, _MONTH, "un mois AAAA-MM"))
DAY = K("jour AAAA-MM-JJ", lambda d, v, p: d.day(v, p))
CELL = K("cellule", lambda d, v, p: d.cell(v, p))
HREF = K("lien", lambda d, v, p: d.object(v, p, HREF_SHAPE))
BUTTON = K("bouton", lambda d, v, p: d.object(v, p, BUTTON_SHAPE))
ARGS = K("{champ: valeur}", lambda d, v, p: d.args(v, p))
BLOCKS = K("[blocs]", lambda d, v, p: d.children(v, p))


def numbers(most: int) -> K:
    return K(f"[nombres] ≤{most}", lambda d, v, p: d.numbers(v, p, most))


def texts(most: int) -> K:
    return K(f"[textes] ≤{most}", lambda d, v, p: [d.text(x, _ix(p, i), 40)
                                                                    for i, x in enumerate(d.seq(v, p, most, "textes"))])


def objects(shape: Shape, most: int = 0) -> K:
    def read(d: _Decoder, v: Any, p: str) -> list[dict[str, Any]]:
        got = (d.object(x, _ix(p, i), shape) for i, x in enumerate(d.seq(v, p, most or d.limits.items, shape.name)))
        return [x for x in got if x is not None]

    return K(f"[{shape.name}] ≤{most or 200}", read)


def obj(shape: Shape) -> K:
    return K(shape.name, lambda d, v, p: d.object(v, p, shape))


def buttons(most: int) -> K:
    return objects(BUTTON_SHAPE, most)


# ── Les règles d'ensemble ─────────────────────────────────────────────────


def _one_of(out: dict[str, Any], names: tuple[str, ...], path: str, what: str) -> str:
    present = [n for n in names if n in out]
    if len(present) != 1:
        raise Invalid(path, f"{what} porte un seul de : {', '.join(names)}")
    return present[0]


def _href(d: _Decoder, out: dict[str, Any], path: str) -> dict[str, Any]:
    which = _one_of(out, ("screen", "url", "chat"), path, "un lien")
    if which != "screen" and "params" in out:
        raise Invalid(_at(path, "params"), "« params » ne va qu'avec « screen »")
    if which == "screen":
        target = d.iface.screen(out["screen"])
        if target is None:
            raise Invalid(_at(path, "screen"), f"écran inconnu « {shown(out['screen'])} »")
        declared = {p.key for p in target.params}
        for key in out.get("params", {}):
            if key not in declared and not is_page_param(key):
                raise Invalid(_at(_at(path, "params"), key),
                              f"l'écran « {target.key} » ne déclare pas ce paramètre"
                              f" (déclarés : {', '.join(sorted(declared)) or 'aucun'})")
    if which == "url":
        problem = url_problem(out["url"])
        if problem:
            raise Invalid(_at(path, "url"), problem)
    return out


def _action_of(d: _Decoder, out: dict[str, Any], path: str) -> None:
    """L'action nommée est une action de cet écran, et ses arguments des champs qu'elle déclare."""
    action = d.screen.action(out["action"])
    if action is None:
        declared = ", ".join(a.key for a in d.screen.actions) or "aucune"
        raise Invalid(_at(path, "action"), f"l'écran « {d.screen.key} » ne déclare pas l'action "
                                           f"« {shown(out['action'])} » (déclarées : {declared})")
    fields = {f.key for f in action.fields}
    for name in ("args", "initial"):
        for key in out.get(name, {}):
            if key not in fields:
                raise Invalid(_at(_at(path, name), key), f"l'action « {action.key} » n'a pas ce champ"
                                                         f" (champs : {', '.join(sorted(fields)) or 'aucun'})")
    d.used.add(action.key)


def _button(d: _Decoder, out: dict[str, Any], path: str) -> dict[str, Any] | None:
    if "label" not in out and "icon" not in out:
        raise Invalid(path, "un bouton porte un « label », une « icon », ou les deux")
    which = _one_of(out, ("href", "action"), path, "un bouton")
    if which == "href" and ("args" in out or "form" in out):
        raise Invalid(path, "« args » et « form » ne vont qu'avec « action »")
    if which == "action":
        _action_of(d, out, path)
        if not d.can_act:
            return None
    return out


def _check(d: _Decoder, out: dict[str, Any], path: str) -> dict[str, Any]:
    _action_of(d, out, path)
    return out if d.can_act else {"on": out.get("on", False)}


def _tag(d: _Decoder, out: dict[str, Any], path: str) -> dict[str, Any]:
    if "href" in out and "action" in out:
        raise Invalid(path, "une puce porte un « href » ou une « action », pas les deux")
    if "args" in out and "action" not in out:
        raise Invalid(path, "« args » ne va qu'avec « action »")
    if "action" in out:
        _action_of(d, out, path)
        if not d.can_act:
            out = {k: v for k, v in out.items() if k not in ("action", "args")}
    return out


def _form(d: _Decoder, out: dict[str, Any], path: str) -> dict[str, Any] | None:
    _action_of(d, out, path)
    return out if d.can_act else None


def _lead(d: _Decoder, out: dict[str, Any], path: str) -> dict[str, Any]:
    _one_of(out, ("icon", "emoji", "avatar", "image", "number", "value"), path, "une tête de ligne")
    if "label" in out and "value" not in out:
        raise Invalid(_at(path, "label"), "« label » ne va qu'avec « value »")
    return out


def _pagination(d: _Decoder, out: dict[str, Any], path: str) -> dict[str, Any]:
    if "param" in out and not is_page_param(out["param"]):
        raise Invalid(_at(path, "param"), "attendu : page ou page_<nom> (lettres minuscules, chiffres, _)")
    last = max(1, -(-out["total"] // out["per_page"]))
    if out["page"] > last:
        raise Invalid(_at(path, "page"), f"page {out['page']} au-delà de la dernière ({last})")
    return out


def _chart(d: _Decoder, out: dict[str, Any], path: str) -> dict[str, Any]:
    series = out["series"]
    if not 1 <= len(series) <= d.limits.series:
        raise Invalid(_at(path, "series"), f"de 1 à {d.limits.series} séries")
    if sum(len(s["values"]) for s in series) > d.limits.points:
        raise Invalid(_at(path, "series"), f"plus de {d.limits.points} points au total")
    if out.get("kind") == "donut" and any(len(s["values"]) != 1 for s in series):
        raise Invalid(_at(path, "series"), "une part (« donut ») est une série d'une seule valeur")
    if "y" in out and (len(out["y"]) != 2 or out["y"][0] >= out["y"][1]):
        raise Invalid(_at(path, "y"), "deux nombres [bas, haut], le bas plus petit que le haut")
    return out


def _table(d: _Decoder, out: dict[str, Any], path: str) -> dict[str, Any]:
    columns = out["columns"]
    if not 1 <= len(columns) <= d.limits.columns:
        raise Invalid(_at(path, "columns"), f"de 1 à {d.limits.columns} colonnes")
    for i, row in enumerate(out["rows"]):
        if len(row["cells"]) != len(columns):
            raise Invalid(_ix(_at(path, "rows"), i), f"{len(row['cells'])} cellules pour {len(columns)} colonnes")
    return out


def _calendar(d: _Decoder, out: dict[str, Any], path: str) -> dict[str, Any]:
    for day in out.get("days", {}):
        if not day.startswith(out["month"] + "-"):
            raise Invalid(_at(_at(path, "days"), day), f"ce jour n'est pas du mois {out['month']}")
    return out


def _buttons_block(d: _Decoder, out: dict[str, Any], path: str) -> dict[str, Any] | None:
    return out if out["items"] else None  # tous ses boutons étaient des gestes, pour qui ne peut que lire


# ── Les formes ────────────────────────────────────────────────────────────

TINT = {"color": COLOR, "tone": TONE}
HREF_SHAPE = Shape("lien", {}, {"screen": K("clé d'écran", lambda d, v, p: d.text(v, p, 24)),
                                "params": K("{paramètre: valeur}", lambda d, v, p: d.params(v, p)),
                                "url": K("adresse http(s)", lambda d, v, p: d.text(v, p, 2048)),
                                "chat": text(500)}, _href,
                   said="un autre écran de l'app (avec ses paramètres déclarés), une adresse du dehors (ouverte à "
                        "part), ou le chat (son champ prérempli, rien n'est envoyé)")
BUTTON_SHAPE = Shape("bouton", {}, {"label": text(60), "icon": ICON, "hint": text(80),
                                    "style": choice("primary", "soft", "plain", "danger"), "size": choice("sm", "md"),
                                    "href": HREF, "action": text(24), "args": ARGS, "form": BOOL, **TINT}, _button,
                     said="« primary » est l'indigo du client (ce que tu fais) ; un lien, ou une action de cet "
                          "écran (« form »: true ouvre son formulaire au lieu de l'exécuter)")
BADGE = Shape("pastille", {"text": text(40)}, {"icon": ICON, **TINT})
DELTA = Shape("variation", {"text": text(20)}, {"dir": choice("up", "down", "flat"), "tone": TONE})
METER = Shape("jauge", {"ratio": RATIO}, {"text": text(20), **TINT})
LEAD = Shape("tête de ligne", {}, {"icon": ICON, "emoji": text(8), "avatar": text(60), "image": IMAGE,
                                   "number": integer(0, 9999), "value": SHORT, "label": text(12), **TINT}, _lead,
             said="une seule de : icon, emoji, avatar (un nom), image, number (un rang), value (+ label : un score)")
CHECK = Shape("case à cocher", {"action": text(24)}, {"args": ARGS, "on": BOOL}, _check,
              said="cochée ou décochée, elle appelle l'action avec ses args")
PAGINATION = Shape("pagination", {"page": integer(1, _I64), "total": integer(0, _I64),
                                  "per_page": integer(1, 200)}, {"param": text(48)}, _pagination)
ROW_ITEM = Shape("ligne", {"title": text(200)}, {
    "subtitle": text(300), "text": text(2000), "lead": obj(LEAD), "badges": objects(BADGE, 6), "meter": obj(METER),
    "meta": text(60), "href": HREF, "actions": buttons(3), "check": obj(CHECK), **TINT})
STAT = Shape("chiffre", {"label": text(60), "value": SHORT}, {
    "unit": text(12), "icon": ICON, "delta": obj(DELTA), "sub": text(120), "progress": RATIO,
    "spark": numbers(60), "href": HREF, **TINT})
FACT = Shape("fait", {"label": text(60), "value": CELL}, {"icon": ICON, "hint": text(120)})
ENTRY = Shape("événement", {"at": AT, "title": text(200)}, {"text": text(1000), "meta": text(120), "icon": ICON,
                                                             "href": HREF, **TINT})
TAG = Shape("puce", {"text": text(40)}, {"icon": ICON, "count": SHORT, "on": BOOL, "href": HREF,
                                         "action": text(24), "args": ARGS, **TINT}, _tag)
SERIES = Shape("série", {"label": text(60), "values": numbers(2_000)}, {"color": COLOR, "dash": BOOL})
SHOT = Shape("image de galerie", {"src": IMAGE}, {"title": text(80), "subtitle": text(120), "badge": obj(BADGE),
                                       "href": HREF})
TAB = Shape("onglet", {"key": text(24), "label": text(40), "items": BLOCKS}, {"icon": ICON, "count": SHORT})
HERO_STAT = Shape("chiffre du hero", {"value": SHORT, "label": text(40)})
PROGRESS = Shape("avancée", {"value": NUMBER}, {"max": NUMBER, "text": text(20), "label": text(40)})
CALENDAR_DAY = Shape("jour", {}, {"level": integer(0, 4), "label": text(12), "hint": text(120), "href": HREF,
                                  **TINT})
COLUMN = Shape("colonne", {"key": text(40), "label": text(60)}, {"align": choice("", "num")})
TABLE_ROW = Shape("ligne de table", {"cells": K("[cellules]", lambda d, v, p: d.cells(v, p))}, dict(TINT))
BACK = Shape("retour (d'un écran de détail)", {"screen": text(24)}, {"params": K("{paramètre: valeur}", lambda d, v, p: d.params(v, p)),
                                             "label": text(60)}, _href)

#: les blocs : leur type → leur forme (« span », sur tout bloc, est la part qu'il prend d'une grille)
BLOCK_SHAPES: dict[str, Shape] = {
    "hero": Shape("hero", {"title": text(200)}, {
        "text": text(1000), "kicker": text(80), "icon": ICON, "style": choice("band", "cover", "plain"),
        "image": IMAGE, "stats": objects(HERO_STAT, 4), "actions": buttons(3), "progress": obj(PROGRESS), **TINT},
        said="l'en-tête d'un écran"),
    "section": Shape("section", {"title": text(120), "items": BLOCKS}, {
        "description": text(300), "icon": ICON, "count": SHORT, "actions": buttons(2), "collapsible": BOOL,
        "open": BOOL, **TINT}),
    "grid": Shape("grid", {"items": BLOCKS}, {"columns": integer(1, 4), "min": choice("sm", "md", "lg")},
                  said="des colonnes : un nombre fixe, ou une largeur minimale ; elles se replient sur un téléphone"),
    "split": Shape("split", {"main": BLOCKS, "side": BLOCKS}, {"side_width": choice("sm", "md", "lg"),
                                                               "side_first": BOOL}),
    "tabs": Shape("tabs", {"items": objects(TAB, 12)}, {"style": choice("line", "pills"), "active": text(24)}),
    "card": Shape("card", {}, {"items": BLOCKS, "title": text(120), "subtitle": text(200), "icon": ICON,
                               "image": IMAGE, "badge": obj(BADGE), "style": choice("outline", "tint", "fill"),
                               "href": HREF, "actions": buttons(3), **TINT}),
    "divider": Shape("divider", {}, {"label": text(60)}),
    "text": Shape("text", {"text": TEXT}, {"style": choice("title", "lead", "body", "caption", "quote"),
                                           "icon": ICON},
                  said="un Markdown réduit : **gras**, *italique*, `code`, [lien](https://…), listes à tirets"),
    "note": Shape("note", {"text": TEXT}, {"tone": TONE, "title": text(120), "icon": ICON, "actions": buttons(2)}),
    "stats": Shape("stats", {"items": objects(STAT, 12)}, {"columns": integer(1, 6), "style": choice("tiles", "inline")}),
    "facts": Shape("facts", {"items": objects(FACT, 40)}, {"columns": integer(1, 3), "title": text(120)}),
    "list": Shape("list", {"items": objects(ROW_ITEM)}, {
        "style": choice("rows", "cards", "compact", "feed"), "min": choice("sm", "md", "lg"), "title": text(120),
        "empty": text(120), "pagination": obj(PAGINATION)}),
    "table": Shape("table", {"columns": K("[colonne : un texte, ou {key, label, align}]",
                                          lambda d, v, p: d.columns(v, p)),
                             "rows": K("[ligne : [cellules], ou {cells, color, tone}]",
                                       lambda d, v, p: d.rows(v, p))}, {"title": text(120), "empty": text(120), "dense": BOOL,
                                                           "pagination": obj(PAGINATION)}, _table,
                   said="une ligne : une liste de cellules, ou {cells, color, tone}"),
    "timeline": Shape("timeline", {"items": objects(ENTRY)}, {"title": text(120), "empty": text(120)}),
    "tags": Shape("tags", {"items": objects(TAG, 60)}, {"title": text(60)}),
    "empty": Shape("empty", {"title": text(120)}, {"text": text(300), "icon": ICON, "action": BUTTON}),
    "chart": Shape("chart", {"series": objects(SERIES, 6)}, {
        "kind": choice("line", "area", "bars", "stack", "donut", "spark"), "x": texts(2_000), "unit": text(12),
        "title": text(120), "height": choice("sm", "md", "lg"), "y": numbers(2), "zero": BOOL,
        "mark": integer(0, 1_999), "center": text(20), "center_label": text(40), "legend": BOOL}, _chart),
    "progress": Shape("progress", {"value": NUMBER}, {"max": NUMBER, "label": text(80), "text": text(40),
                                                      "hint": text(200), "style": choice("bar", "ring", "steps"),
                                                      **TINT}),
    "calendar": Shape("calendar", {"month": MONTH}, {
        "days": K("{AAAA-MM-JJ: jour}", lambda d, v, p: d.days(v, p)), "today": DAY,
        "legend": texts(2), "title": text(80), **TINT}, _calendar),
    "image": Shape("image", {"src": IMAGE}, {"alt": text(200), "caption": text(200),
                                             "ratio": choice("wide", "square", "portrait", "banner"),
                                             "fit": choice("cover", "contain"), "href": HREF}),
    "gallery": Shape("gallery", {"items": objects(SHOT, 24)}, {"columns": integer(1, 6), "min": choice("sm", "md", "lg"),
                                                               "ratio": choice("wide", "square", "portrait")}),
    "buttons": Shape("buttons", {"items": buttons(8)}, {"align": choice("start", "end", "center", "stretch")},
                     _buttons_block),
    "form": Shape("form", {"action": text(24)}, {"initial": ARGS, "args": ARGS, "title": text(120),
                                                 "layout": choice("stack", "inline"), "submit": text(40)}, _form,
                  said="le formulaire d'une action de cet écran, posé dans l'écran"),
}

#: les cellules d'une table ou la valeur d'un fait : leur ``kind`` → leur forme
CELL_SHAPES: dict[str, Shape] = {
    "text": Shape("text", {"text": text(500)}, {"emphasis": BOOL, "secondary": text(200), **TINT}),
    "num": Shape("num", {"text": text(60)}, dict(TINT)),
    "mono": Shape("mono", {"text": text(200)}),
    "muted": Shape("muted", {"text": text(500)}),
    "badge": Shape("badge", {"text": text(40)}, {"icon": ICON, **TINT}),
    "meter": Shape("meter", {"ratio": RATIO}, {"text": text(20), **TINT}),
    "when": Shape("when", {"at": AT}, {"relative": BOOL}),
    "link": Shape("link", {"text": text(200), "href": HREF}),
    "icon": Shape("icon", {"icon": ICON}, {"text": text(200), **TINT}),
    "avatar": Shape("avatar", {"text": text(60)}),
}

PAGE = Shape("écran", {"ui": K("1", lambda d, v, p: d.version(v, p)), "blocks": K("[blocs]", lambda d, v, p: d.children(v, p))}, {
    "title": text(120), "subtitle": text(60), "back": obj(BACK), "actions": buttons(4)})

#: les formes qu'un bloc ou une cellule emploient, pour le mode d'emploi
SHAPES = (ROW_ITEM, LEAD, CHECK, BADGE, METER, STAT, DELTA, HERO_STAT, PROGRESS, FACT, ENTRY, TAG, TAB, SERIES, SHOT,
          COLUMN, CALENDAR_DAY, PAGINATION, HREF_SHAPE, BUTTON_SHAPE, BACK)


# ── Le décodeur ───────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Screen:
    """Un écran décodé : sa page normalisée (``None`` : refusée, et ``error`` dit où), les adresses de ses images,
    combien de chaque bloc, et les actions qu'il emploie."""

    page: dict[str, Any] | None
    error: str = ""
    images: tuple[str, ...] = ()
    counts: tuple[tuple[str, int], ...] = ()
    actions: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return self.page is not None

    def summary(self) -> str:
        """Ce que contient un écran valide, en une ligne (``forge_test``)."""
        parts = ", ".join(f"{n} {k}" for k, n in self.counts) or localized("aucun bloc")
        acts = f"{SEMICOLON}actions{COLON}{', '.join(self.actions)}" if self.actions else ""
        return localized(f"écran valide : {parts}") + acts


def decode(payload: Any, iface: AppInterface, screen: AppScreenSpec, *, can_act: bool = True,
           limits: Limits = Limits()) -> Screen:
    """Un écran rendu par ``screen_<clé>``, vérifié et normalisé, ou refusé (``Screen.error``) au premier défaut.
    ``can_act`` faux : les gestes (boutons d'action, cases, formulaires) sont vérifiés puis retirés."""
    d = _Decoder(iface, screen, can_act, limits)
    try:
        page = d.object(payload, "", PAGE)
    except Invalid as exc:
        return Screen(None, str(exc))
    # une entrée pathologique (récursion, nombre démesuré) finit comme toute autre violation
    except (RecursionError, TypeError, OverflowError, ValueError) as exc:
        return Screen(None, f"{d.where or localized('écran')}{COLON}{localized('contenu illisible')} "
                            f"({type(exc).__name__})")
    assert page is not None
    return Screen(page, "", tuple(d.images), tuple(sorted(d.counts.items())), tuple(sorted(d.used)))


class _Decoder:
    __slots__ = ("blocks_left", "can_act", "chars_left", "counts", "depth", "iface", "images", "limits", "screen",
                 "used", "where")

    def __init__(self, iface: AppInterface, screen: AppScreenSpec, can_act: bool, limits: Limits) -> None:
        self.iface = iface
        self.screen = screen
        self.can_act = can_act
        self.limits = limits
        self.blocks_left = limits.blocks
        self.chars_left = limits.total_chars
        self.depth = 0
        self.images: list[str] = []
        self.counts: dict[str, int] = {}
        self.used: set[str] = set()
        #: le chemin du dernier bloc abordé (pour une erreur sans chemin propre)
        self.where = ""

    # ── primitives ──

    def text(self, value: Any, path: str, most: int = 0) -> str:
        if type(value) is not str:
            raise Invalid(path, f"un texte est attendu, pas {kind_of(value)}")
        bound = most or self.limits.chars
        if len(value) > bound:
            raise Invalid(path, f"texte de plus de {bound} caractères")
        if FORBIDDEN.search(value):
            raise Invalid(path, "caractère de contrôle ou invalide dans le texte")
        self.chars_left -= len(value)
        if self.chars_left < 0:
            raise Invalid(path, f"plus de {self.limits.total_chars} caractères au total")
        return value

    def integer(self, value: Any, path: str, lo: int, hi: int) -> int:
        if type(value) is not int:
            raise Invalid(path, f"un entier est attendu, pas {kind_of(value)}")
        if value < lo or value > hi:
            raise Invalid(path, f"entier hors de [{lo}, {hi}]")
        return value

    def number(self, value: Any, path: str) -> int | float:
        if type(value) is int:
            if -_I64 - 1 <= value <= _I64:
                return value
            raise Invalid(path, "nombre hors bornes")
        if type(value) is not float:
            raise Invalid(path, f"un nombre est attendu, pas {kind_of(value)}")
        if not math.isfinite(value):
            raise Invalid(path, "nombre non fini")
        return value

    def boolean(self, value: Any, path: str) -> bool:
        if type(value) is not bool:
            raise Invalid(path, f"vrai ou faux est attendu, pas {kind_of(value)}")
        return value

    def choice(self, value: Any, path: str, options: tuple[str, ...]) -> str:
        got = self.text(value, path, 40)
        if got not in options:
            raise Invalid(path, f"« {shown(got)} » inconnu (au choix : {', '.join(o or '« »' for o in options)})")
        return got

    def closed(self, value: Any, path: str, options: Any, what: str) -> str:
        got = self.text(value, path, 40)
        if not kit.known(got, options):
            raise Invalid(path, f"{what} « {shown(got)} »")
        return got

    def pattern(self, value: Any, path: str, rule: re.Pattern[str], what: str) -> str:
        got = self.text(value, path, 40)
        if not rule.fullmatch(got):  # tout le texte : ni un mois 13, ni un retour à la ligne en plus
            raise Invalid(path, f"{what} est attendu")
        return got

    def day(self, value: Any, path: str) -> str:
        got = self.pattern(value, path, _DAY, "un jour AAAA-MM-JJ")
        try:
            datetime.date.fromisoformat(got)
        except ValueError:
            raise Invalid(path, f"jour qui n'existe pas « {got} »") from None
        return got

    def instant(self, value: Any, path: str) -> int:
        at = self.integer(value, path, 0, _I64)
        if at >= _AT_MAX:
            raise Invalid(path, "un instant en millisecondes est attendu (int(time.time() * 1000)) : cette valeur "
                                "ressemble à des microsecondes")
        return at

    def image(self, value: Any, path: str) -> str:
        got = self.text(value, path, 2048)
        problem = url_problem(got)
        if problem:
            raise Invalid(path, problem)
        if got not in self.images:
            if len(self.images) >= self.limits.images:
                raise Invalid(path, f"plus de {self.limits.images} images dans l'écran")
            self.images.append(got)
        return got

    def seq(self, value: Any, path: str, most: int, what: str) -> list[Any] | tuple[Any, ...]:
        if type(value) not in (list, tuple):
            raise Invalid(path, f"une liste est attendue, pas {kind_of(value)}")
        if len(value) > most:
            raise Invalid(path, f"plus de {most} {what}")
        return value

    def numbers(self, value: Any, path: str, most: int) -> list[int | float]:
        return [self.number(x, _ix(path, i)) for i, x in enumerate(self.seq(value, path, most, "nombres"))]

    def mapping(self, value: Any, path: str, what: str, most: int) -> list[tuple[str, Any]]:
        """Un objet ouvert (paramètres, arguments, jours) : des noms, au plus ``most`` entrées."""
        if type(value) is not dict:
            raise Invalid(path, f"un objet est attendu, pas {kind_of(value)}")
        if len(value) > most:
            raise Invalid(path, f"plus de {most} {what}")
        for key in value:
            if type(key) is not str:
                raise Invalid(path, f"un nom de {what} est un texte, pas {kind_of(key)}")
        return list(value.items())

    def params(self, value: Any, path: str) -> dict[str, str]:
        """Les paramètres d'un lien vers un écran : des textes (un nombre, vrai/faux y deviennent un texte)."""
        out: dict[str, str] = {}
        for key, item in self.mapping(value, path, "paramètres", 20):
            ip = _at(path, key)
            if not _PARAM.fullmatch(key):
                raise Invalid(ip, f"nom de paramètre invalide (attendu : {_PARAM.pattern})")
            if type(item) is bool:
                out[key] = "1" if item else ""
            elif type(item) is int:
                out[key] = str(self.integer(item, ip, -_I64 - 1, _I64))
            elif type(item) is str:
                out[key] = self.text(item, ip, 200)
            else:
                raise Invalid(ip, f"un texte, un entier ou vrai/faux est attendu, pas {kind_of(item)}")
        return out

    def args(self, value: Any, path: str) -> dict[str, Any]:
        """Les arguments d'une action, tels que l'écran les prépare : l'hôte les vérifiera comme ceux d'un
        formulaire avant d'appeler l'app. Des valeurs simples, ou une liste de textes."""
        out: dict[str, Any] = {}
        for key, item in self.mapping(value, path, "arguments", 30):
            ip = _at(path, key)
            if item is None or type(item) is bool:
                out[key] = item
            elif type(item) in (int, float):
                out[key] = self.number(item, ip)
            elif type(item) is str:
                out[key] = self.text(item, ip, 2000)
            elif type(item) in (list, tuple):
                out[key] = [self.text(x, _ix(ip, i), 500) for i, x in enumerate(self.seq(item, ip, 100, "lignes"))]
            else:
                raise Invalid(ip, f"une valeur simple ou une liste de textes est attendue, pas {kind_of(item)}")
        return out

    def days(self, value: Any, path: str) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for key, item in self.mapping(value, path, "jours", 31):
            ip = _at(path, key)
            self.day(key, ip)
            got = self.object(item, ip, CALENDAR_DAY)
            if got is not None:
                out[key] = got
        return out

    def columns(self, value: Any, path: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        keys: set[str] = set()
        for i, raw in enumerate(self.seq(value, path, self.limits.columns, "colonnes")):
            p = _ix(path, i)
            if type(raw) is str:
                label = self.text(raw, p, 60)
                column: dict[str, Any] = {"key": label, "label": label}
            else:
                got = self.object(raw, p, COLUMN)
                assert got is not None
                column = got
            if column["key"] in keys:
                raise Invalid(p, f"clé de colonne en double « {shown(column['key'])} »")
            keys.add(column["key"])
            out.append(column)
        return out

    def rows(self, value: Any, path: str) -> list[dict[str, Any]]:
        """Les lignes d'une table : une liste de cellules, ou ``{cells, color, tone}`` ; toujours un objet ensuite."""
        out: list[dict[str, Any]] = []
        for i, raw in enumerate(self.seq(value, path, self.limits.items, "lignes")):
            p = _ix(path, i)
            if type(raw) in (list, tuple):
                out.append({"cells": self.cells(raw, p)})
            else:
                got = self.object(raw, p, TABLE_ROW)
                assert got is not None
                out.append(got)
        return out

    def cells(self, value: Any, path: str) -> list[Any]:
        return [self.cell(x, _ix(path, i)) for i, x in enumerate(self.seq(value, path, self.limits.columns,
                                                                          "cellules"))]

    def cell(self, value: Any, path: str) -> Any:
        t = type(value)
        if value is None or t is bool:
            return value
        if t is int or t is float:
            return self.number(value, path)
        if t is str:
            return self.text(value, path, 500)
        if t is not dict:
            raise Invalid(path, f"une cellule est un texte, un nombre, vrai/faux, null ou un objet, pas {kind_of(value)}")
        kind = value.get("kind")
        if type(kind) is not str or kind not in CELL_SHAPES:
            known = ", ".join(CELL_SHAPES)
            said = shown(kind) if type(kind) is str else kind_of(kind)
            raise Invalid(_at(path, "kind"), f"sorte de cellule inconnue « {said} » (au choix : {known})")
        rest = {k: v for k, v in value.items() if k != "kind"}
        got = self.object(rest, path, CELL_SHAPES[kind])
        return {"kind": kind, **(got or {})}

    def version(self, value: Any, path: str) -> int:
        if type(value) is not int or value != VERSION:
            raise Invalid(path, f"la version {VERSION} est attendue (« ui »: {VERSION})")
        return value

    # ── objets et blocs ──

    def object(self, value: Any, path: str, shape: Shape) -> dict[str, Any] | None:
        if type(value) is not dict:
            raise Invalid(path, f"{shape.name} : un objet est attendu, pas {kind_of(value)}")
        for key in value:
            if type(key) is not str:
                raise Invalid(path, "clé non textuelle")
            if key not in shape.allowed:
                raise Invalid(path, f"champ inconnu « {shown(key)} » pour {shape.name} "
                                    f"(permis : {', '.join(sorted(shape.allowed))})")
        for key in shape.required:
            if key not in value:
                raise Invalid(path, f"champ requis « {key} » manquant ({shape.name})")
        out: dict[str, Any] = {}
        for key, item in value.items():
            got = (shape.required.get(key) or shape.optional[key]).read(self, item, _at(path, key))
            if got is not None:
                out[key] = got
        return shape.check(self, out, path) if shape.check is not None else out

    def children(self, value: Any, path: str) -> list[dict[str, Any]]:
        if type(value) not in (list, tuple):
            raise Invalid(path, f"une liste de blocs est attendue, pas {kind_of(value)}")
        if len(value) > self.blocks_left:
            raise Invalid(path, f"plus de {self.limits.blocks} blocs au total")
        self.depth += 1
        try:
            got = (self.block(item, _ix(path, i)) for i, item in enumerate(value))
            return [b for b in got if b is not None]
        finally:
            self.depth -= 1

    def block(self, value: Any, path: str) -> dict[str, Any] | None:
        self.where = path
        if self.depth > self.limits.depth:
            raise Invalid(path, f"imbrication au-delà de {self.limits.depth} niveaux")
        self.blocks_left -= 1
        if self.blocks_left < 0:
            raise Invalid(path, f"plus de {self.limits.blocks} blocs au total")
        if type(value) is not dict:
            raise Invalid(path, f"un bloc est un objet, pas {kind_of(value)}")
        kind = value.get("type")
        if type(kind) is not str or kind not in BLOCK_SHAPES:
            said = shown(kind) if type(kind) is str else kind_of(kind)
            raise Invalid(_at(path, "type"), f"type de bloc inconnu « {said} » (forge_help composants : la liste)")
        rest = {k: v for k, v in value.items() if k not in ("type", "span")}
        span = self.integer(value["span"], _at(path, "span"), 1, 4) if "span" in value else 0
        got = self.object(rest, path, BLOCK_SHAPES[kind])
        if got is None:
            return None
        self.counts[kind] = self.counts.get(kind, 0) + 1
        return {"type": kind, **({"span": span} if span else {}), **got}


# ── Le mode d'emploi ──────────────────────────────────────────────────────


def _fields(shape: Shape) -> str:
    tinted = all(k in shape.optional for k in TINT)
    said = [f"{k}* ({localized(v.said)})" for k, v in shape.required.items()]
    said += [f"{k} ({localized(v.said)})" for k, v in shape.optional.items() if not (tinted and k in TINT)]
    if tinted:
        said.append("color, tone")
    return ", ".join(said)


def described() -> dict[str, str]:
    """Les blocs, les cellules et les formes du kit, champ par champ, tels que le décodeur les lit, et ses jeux fermés :
    les morceaux que ``forge_help composants`` pose dans son texte (``forge.guide.composants``, dans sa voix)."""
    def lines(shapes: Any, said: bool = True) -> str:
        return "\n".join(f"- {name}{' — ' + localized(shape.said) if said and shape.said else ''}{COLON}{_fields(shape)}"
                         for name, shape in shapes)

    return {"page": _fields(PAGE), "blocks": lines(BLOCK_SHAPES.items()), "cells": lines(CELL_SHAPES.items(), False),
            "shapes": lines((localized(shape.name), shape) for shape in SHAPES), "icons": ", ".join(sorted(kit.ICONS)),
            "colors": ", ".join(kit.COLORS), "tones": ", ".join(kit.TONES)}
