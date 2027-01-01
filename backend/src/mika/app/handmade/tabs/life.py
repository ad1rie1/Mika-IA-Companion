"""Elle › Humeur et corps : ses onglets, chacun dans sa forme (ADR 0177). Des vues d'un objet — elle — : un bandeau
d'alerte au plus, une bande de chiffres, puis des tuiles ; ce qui est long et technique se replie ou passe en
sous-onglet.

- **Humeur** : son humeur en grand, comme « En ce moment » la dit (``now.mood``) — le mot, le mélange de ce qu'elle
  ressent, ce que son prompt lui en dit, le plan plaisir × éveil et sa trace sur la période choisie — ; une bande de
  chiffres (son envie d'en parler, son fond, son visage, sa dernière balise) ; sa valence à côté de ses dernières
  balises, chacune avec ce qu'elle a dit ; les chiffres bruts repliés.
- **Postures** : une carte par personne — ce qu'elle ressent envers elle, la chaleur de part et d'autre du milieu,
  l'hostilité, l'attachement, l'amour et son seuil (ou, envers qui il ne peut pas naître, ce que permet son
  tempérament), ce qu'elle s'en dit — ; un bandeau si elle en veut à quelqu'un, un autre si elle est amoureuse
  (ADR 0363).
- **Besoins** : ses trois besoins en tuiles (la tension et son sens sur la dernière heure, ce qui le comble), ce que
  son prompt en dit, leur courbe, ce qui se passe ; ses règles repliées.
- **Sommeil et rythme** : une bande de chiffres ; ce que son prompt dit de l'heure et sa journée sur 24 heures (ses
  phases et leur teinte, sa nuit, maintenant) ; l'énergie et la pression de sommeil ; ses nuits à côté de ses
  transitions ; le détail replié.
- **Estime et récit** : une bande de chiffres qui mène à ses sous-onglets, un bandeau si elle doute ; son estime (sur
  son échelle, sa courbe, ses derniers coups, ses règles repliées), son récit, sa persona, son tempérament (sa
  réaction, sa défense, ses curseurs par famille, de part et d'autre du milieu).
- **Qui elle devient** : ses aspirations, ses expériences, ses motivations, ses hypothèses, ce qu’elle sait d’elle,
  ce qui la passionne, ce qui la définit et ses changements d’avis.

Les données restent celles des facultés (``affect``, ``needs``, ``body``, ``self``) : leurs filtres, leurs
paginations et la bascule « Tableau » des besoins aussi. Ce que leurs blocs ne disent pas se lit à leurs faits, au
même instant (``Look``) : le mélange et le plan de son humeur, son visage, le sens de ses besoins, ses nuits à
l'heure près, les familles de son tempérament. L'état d'un élément — une posture installée, réveillée par un message,
ses initiatives libres ou retenues, une nuit veillée tard — se lit à la clé de son étiquette (``key_of``), jamais à
ses mots ; la rancune, à la part de la jauge d'hostilité contre le seuil de la vue (``GRUDGE_FROM``) ; l'amour, à
ses faits (amoureuse, depuis quand, s'il peut naître : ``love_of``), sa jauge à la colonne de la vue.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import Any
from urllib.parse import urlencode

from markupsafe import Markup

from mika.app.handmade import MONTHS, Look, date_fr, love_of, loved, unit
from mika.app.handmade.now import mood as mood_of
from mika.app.handmade.now import needs as needs_of
from mika.app.handmade.tabs import Got, Line, Tab, anchored, blank, key_of, number, pairs, rest, text, tiles
from mika.contracts import affect as affect_c
from mika.contracts import needs as needs_c
from mika.contracts import self_ as self_c
from mika.faculties.affect.inspect import GRUDGE_FROM, INSTALLED, PERIODS
from mika.faculties.body import inspect as body_view
from mika.faculties.needs import describe as needs_said
from mika.faculties.needs.inspect import NAMES as NEED_NAMES
from mika.faculties.self.params import params as self_params
from mika.inspector.pages.subjects import subject_url_key
from mika.kernel import forms
from mika.kernel.clock import DAY
from mika.kernel.inspect import When, agree, num_fr, pct_fr, plural
from mika.vocab import affect as A
from mika.vocab import temperament as T

STYLES = ("handmade/vie.css",)

#: la période de l'humeur (le filtre de la faculté) : la fenêtre de sa trace sur le plan
SPANS = {"24h": DAY, "7j": 7 * DAY}
#: une heure dite « 06:00 » dans un texte de la faculté
HOUR_RE = re.compile(r"(\d{1,2}):(\d{2})")
#: les deux bouts d'un curseur, à la fin de son aide (« … (0 : imperturbable · 1 : à fleur de peau) »)
ENDS_RE = re.compile(r"\s*\(0 : (.+) · 1 : (.+)\)\s*$")
MINUTES = 24 * 60


# ── des outils communs ──


def _cell(line: Line, label: str) -> dict[str, Any] | None:
    """Une cellule qui dit quelque chose (ni absente, ni vide, ni « — »)."""
    c = line.get(label)
    return None if blank(c) else c


def _meter(c: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """Une jauge rendue, prête à dessiner : sa part (0–100), son texte, son ton."""
    if not c or c.get("t") != "meter":
        return None
    return {"w": round(100 * float(c["ratio"]), 1), "ratio": float(c["ratio"]), "text": c["text"],
            "tone": c.get("tone") or ""}


def _note(blocks: Sequence[Mapping[str, Any]]) -> str:
    """Le texte de la première note d'un détail (ce qu'elle a dit, ce qu'elle se dit)."""
    return next((str(d.get("text") or "") for d in blocks if d.get("t") == "note"), "")


def _minutes(value: str) -> int | None:
    found = HOUR_RE.search(value or "")
    return int(found[1]) % 24 * 60 + int(found[2]) if found else None




# ── Humeur ──


def _face(look: Look) -> dict[str, Any]:
    """Son visage : la lecture absolue de son humeur (ce que montre son avatar), comme une pastille rendue."""
    m = look.frame.get(affect_c.MOOD)
    return {"t": "swatch", "key": m.label.value, "text": A.FR[m.label], "weight": pct_fr(m.intensity)}


def _tag(line: Line) -> dict[str, Any]:
    emotion = line.get("émotion déclarée")
    return {"when": line.get("quand"), "who": line.get("à qui"), "how": line.text("comment"),
            "emotion": emotion if emotion and emotion.get("t") == "swatch" else None,
            "word": line.text("émotion déclarée"), "said": _note(line.detail)}


def humeur(got: Got) -> Markup | None:
    """Humeur : son humeur en grand, la bande de chiffres, sa valence et ses balises, les chiffres bruts."""
    stats, table = got.stats("Humeur générale"), got.table("Dernières balises")
    if stats is None or table is None:
        return None
    period = got.query.get("periode") or "24h"
    look = Look.of(got.ui, SPANS.get(period, DAY))
    m = mood_of(look)
    s = tiles(stats)
    voice = next((n["text"] for n in got.notes() if not n.get("title")), m["line"])
    detail = got.disclosure("Détails")
    raw = next((b for b in (detail or {}).get("items", []) if b.get("t") == "fields"), None)
    band = [
        {"label": "Envie d'en parler", "value": s.get("débordement", {}).get("value"),
         "sub": s.get("débordement", {}).get("sub", ""), "tone": s.get("débordement", {}).get("tone", "")},
        {"label": "Son fond", "value": s.get("son fond", {}).get("value"),
         "sub": s.get("son fond", {}).get("sub", "")},
        {"label": "Son visage", "value": _face(look), "sub": "ce que montre son avatar"},
        {"label": "Dernière balise", "value": s.get("dernière balise", {}).get("value"),
         "sub": s.get("dernière balise", {}).get("sub", "")},
    ]
    return got.draw("handmade/vie/humeur.html", m=m, voice=voice, band=[b for b in band if b["value"]],
                    chart=got.chart("Valence"), t=table, tags=[_tag(x) for x in got.lines("Dernières balises")],
                    raw=(raw or {}).get("pairs", []), period=dict(PERIODS).get(period, period))


# ── Postures ──


def _signed(c: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """La chaleur, signée (−1…1) : une jauge de part et d'autre de son milieu, vers le chaud ou vers le froid."""
    if not c or c.get("t") != "meter":
        return None
    cold = str(c["text"]).lstrip().startswith(("−", "-"))
    half = round(50 * float(c["ratio"]), 1)
    return {"x1": 50 - half if cold else 50, "x2": 50 if cold else 50 + half, "text": c["text"],
            "side": "cold" if cold and half > 2.5 else "warm" if half > 2.5 else ""}


def _person(who: Mapping[str, Any]) -> str:
    """La personne d'une carte : la clé de la fiche où mène son nom, ou celle que dit son survol (un moyen de
    communication qui n'est pas encore une personne)."""
    return subject_url_key(str(who.get("href") or ""), "person") or str(who.get("hint") or "")


def _love(look: Look | None, who: Mapping[str, Any], gauge: dict[str, Any] | None) -> dict[str, Any] | None:
    """L'amour sur la carte : la jauge de la vue, ce que ses faits disent de plus (amoureuse, depuis quand, son seuil,
    s'il peut naître) ; ``None`` sans jauge (une vue qui ne la porte pas)."""
    person = _person(who)
    if gauge is None or look is None or not person:
        return None
    return {**love_of(look, person), "w": gauge["w"], "text": gauge["text"]}


def _stance(line: Line, look: Look | None = None) -> dict[str, Any]:
    who = line.get("personne") or {"t": "text", "text": "?"}
    felt = line.get("ressentie envers elle")
    hostility = _meter(line.get("hostilité"))
    love = _love(look, who, _meter(line.get("amour")))
    # le détail de la carte : ses faits, et ce que les colonnes repliées disent que la carte ne montre pas (l'ancre)
    facts = [d for d in rest(line, ("dernière balise",)) if d.get("t") != "note"]
    installed = next((key_of(p["value"]) for d in facts if d.get("t") == "fields" for p in d.get("pairs", [])
                      if p["label"] == "installée"), "")
    return {
        "who": who, "initial": (text(who)[:1] or "?").upper(),
        "felt": felt if felt and felt.get("t") == "swatch" else None,
        "emotion": felt["key"] if felt and felt.get("t") == "swatch" else "neutral",
        "warmth": _signed(line.get("chaleur (−1…1)")), "hostility": hostility,
        "bond": _meter(line.get("attachement")), "love": love, "in_love": bool(love and love["in_love"]),
        "last": _cell(line, "dernière balise"), "when": line.get("quand"),
        "says": _note(line.rest),
        "installed": installed == INSTALLED.key, "grudge": bool(hostility and hostility["ratio"] >= GRUDGE_FROM),
        "facts": facts, "open": line.open,
    }


def postures(got: Got) -> Markup | None:
    """Postures : une carte par personne, un bandeau si elle en veut à quelqu'un, un autre si elle est amoureuse (de
    qui, depuis quand : toutes ses amours, pas seulement celles de la page)."""
    table = got.table("Postures envers chacun")
    if table is None:
        return None
    lines = got.lines("Postures envers chacun")
    # ses faits, au même instant, seulement quand la vue porte la jauge de l'amour (ADR 0363)
    look = Look.of(got.ui, DAY) if any(_meter(x.get("amour")) for x in lines) else None
    people = [_stance(x, look) for x in lines]
    loves = loved(look) if look is not None else []
    installed = sum(1 for p in people if p["installed"])
    lede = "ce qu'elle ressent envers chacun, et ce que leurs échanges ont installé"
    if loves:
        lede = "amoureuse " + ", ".join(f"{x['of']}{x['name']}" for x in loves) + " · " + lede
    if installed:
        lede = f"{plural(installed, 'posture installée', 'postures installées')} (plusieurs échanges concordants) · " + lede
    return got.draw("handmade/vie/postures.html", t=table, people=people, lede=lede, loves=loves,
                    grudges=[p["who"] for p in people if p["grudge"]])


# ── Besoins ──


#: un besoin, de son nom (la faculté le dit en mots) à sa clé (sa couleur, sa série)
NEED_KEYS = {name: key for key, name in NEED_NAMES.items()}
#: « En détail » : ce qui se passe en ce moment ; le reste (ses règles) se replie
NEEDS_NOW = ("rien ne s'est passé depuis", "on lui a parlé pour la dernière fois", "dernier vide ressenti",
             "en ce moment", "ce qu'elle a fait de ses mains")


def _need(line: Line, trends: Mapping[str, str]) -> dict[str, Any]:
    name = line.text("besoin")
    key = NEED_KEYS.get(name, "")
    return {"name": name[:1].upper() + name[1:], "key": key, "tension": _meter(line.get("tension")),
            "horizon": line.text("horizon"), "relief": line.text("ce qui le comble"),
            "when": line.get("dernier relevé"), "trend": trends.get(key, "")}


def besoins(got: Got) -> Markup | None:
    """Besoins : ses trois besoins en tuiles, ce que son prompt en dit, leur courbe, ce qui se passe."""
    table, fields = got.table("Ses besoins"), got.fields("En détail")
    if table is None or fields is None:
        return None
    look = Look.of(got.ui, DAY)
    trends = {r["key"]: r["trend"] for r in needs_of(look)["rows"]}
    needs = [_need(x, trends) for x in got.lines("Ses besoins")]
    strongest = max((n["tension"]["ratio"] for n in needs if n["tension"]), default=0.0)
    for n in needs:
        n["dominant"] = bool(n["tension"]) and strongest >= 0.05 and n["tension"]["ratio"] == strongest
    said = needs_said(look.frame.get(needs_c.NEEDS))
    calm = next((n["text"] for n in got.notes() if n.get("title")), "")
    every = fields.get("pairs", [])
    return got.draw("handmade/vie/besoins.html", t=table, needs=needs, said=said, calm=calm,
                    chart=got.chart("Ses besoins"), now=[p for p in every if p["label"] in NEEDS_NOW],
                    rules=[p for p in every if p["label"] not in NEEDS_NOW])


# ── Sommeil et rythme ──


def _pieces(start: int, end: int) -> list[tuple[int, int]]:
    """Un intervalle de la journée (en minutes), coupé à minuit s'il le passe."""
    end = end if end > start else end + MINUTES
    return [(start, min(end, MINUTES))] + ([(0, end - MINUTES)] if end > MINUTES else [])


def _pct(minutes: float) -> float:
    return round(100 * minutes / MINUTES, 3)


def _day(phases: Sequence[Line], night: str, now: int) -> dict[str, Any] | None:
    """Sa journée sur 24 heures : ses phases (leur teinte), sa nuit, maintenant — en pourcentages de la journée."""
    starts = sorted(((m, x) for x in phases if (m := _minutes(x.text("début"))) is not None), key=lambda p: p[0])
    if not starts:
        return None
    out = []
    for i, (start, line) in enumerate(starts):
        end = starts[(i + 1) % len(starts)][0]
        pieces = _pieces(start, end if len(starts) > 1 else start)
        tint = line.get("teinte")
        main = max(pieces, key=lambda p: p[1] - p[0])
        out.append({"name": line.text("phase"), "start": line.text("début"),
                    "tint": tint if tint and tint.get("t") == "swatch" else None,
                    "key": tint["key"] if tint and tint.get("t") == "swatch" else "neutral",
                    "rects": [{"x": _pct(a), "w": _pct(b - a)} for a, b in pieces],
                    "mid": _pct((main[0] + main[1]) / 2)})
    found = HOUR_RE.findall(night or "")
    sleep = []
    if len(found) >= 2:
        a, b = (int(h) % 24 * 60 + int(m) for h, m in found[:2])
        sleep = [{"x": _pct(x), "w": _pct(y - x)} for x, y in _pieces(a, b)]
    return {"phases": out, "sleep": sleep, "night": night,
            "now": _pct(now), "now_label": f"{now // 60:02d}:{now % 60:02d}",
            "now_anchor": "end" if now > MINUTES - 90 else "start" if now < 90 else "middle",
            "ticks": [{"x": _pct(h * 60), "label": f"{h:02d}:00",
                       "anchor": "start" if h == 0 else "end" if h == 24 else "middle", "major": h % 6 == 0}
                      for h in range(0, 25, 3)]}


def _nights(got: Got, look: Look) -> list[dict[str, Any]]:
    """Ses dernières nuits, lues dans la liste de la faculté (les instants à l'heure près, pas en dates longues)."""
    table = got.raw_table("Ses dernières nuits")
    out = []
    for row in (table.rows if table is not None else ()):
        cells = row.cells if hasattr(row, "cells") else tuple(row)
        start, end, slept, rousings, late, told = (*cells, *([None] * 6))[:6]
        if not isinstance(start, When):
            continue
        out.append({"day": date_fr(look.frame.local(start.at)), "from": look.hm(start.at),
                    "to": look.hm(end.at) if isinstance(end, When) else "", "slept": str(slept or ""),
                    "rousings": "" if str(rousings or "—") == "—" else str(rousings),
                    "late": getattr(late, "key", "") == body_view.LATE.key, "told": str(told or "")})
    return out


#: « En détail » du rythme : ce qui se dit aussi en étiquettes, à côté de ce que son prompt dit de l'heure
RHYTHM_FLAGS = ("réveillée par un message", "messages qui attendent son réveil", "initiatives et travail ordinaires")


def rythme(got: Got) -> Markup | None:
    """Sommeil et rythme : la bande de chiffres, sa journée sur 24 heures, ses courbes, ses nuits, ses transitions."""
    stats, fields, phases = got.stats("Son corps"), got.fields("En détail"), got.table("Son rythme")
    if stats is None or fields is None or phases is None:
        return None
    look = Look.of(got.ui, DAY)
    local = look.frame.local(look.now)
    facts = pairs(fields)
    flags = []
    if key_of(facts.get("réveillée par un message")) == body_view.WOKEN.key:
        flags.append({"text": "réveillée par un message", "tone": "info"})
    waiting = int(number(facts.get("messages qui attendent son réveil")) or 0)  # « aucun » : 0
    if waiting:
        waits = agree(waiting, "message attend", "messages attendent")
        flags.append({"text": f"{waiting} {waits} son réveil", "tone": "warn"})
    gate = facts.get("initiatives et travail ordinaires")
    if key_of(gate) in (body_view.SLOWED, body_view.VETOED):
        flags.append({"text": f"initiatives et travail {text(gate)}", "tone": (gate or {}).get("tone") or ""})
    return got.draw("handmade/vie/rythme.html", band=stats["items"],
                    voice=next((n["text"] for n in got.notes()), ""), flags=flags,
                    day=_day(got.lines("Son rythme"), text(facts.get("sa nuit")), local.hour * 60 + local.minute),
                    chart=got.chart("Énergie"), nights=_nights(got, look), t_nights=got.table("Ses dernières nuits"),
                    timeline=got.timeline("Dernières transitions"),
                    detail=[p for p in fields.get("pairs", []) if p["label"] not in RHYTHM_FLAGS])


# ── Estime et récit ──


#: la persona : ce qui la nomme (une ligne de faits), ce qui se lit en liste (des éléments séparés par « · »)
PERSONA_IDENTITY = ("nom", "nature", "langue", "fuseau")
PERSONA_LISTS = ("ce qui est vrai d'elle", "centres d'intérêt", "salutations", "exemples en conversation")


def _scale(s: Mapping[str, Any], look: Look) -> dict[str, Any] | None:
    """Son estime sur son échelle (0–100 %) : là où elle doute, là où elle est sûre d'elle, ses bornes — lues dans les
    paramètres de self, comme la vue les lit, et dites en % comme elle (plus relues dans son texte)."""
    estime = _meter(s.get("Estime", {}).get("value"))
    if estime is None:
        return None
    p = self_params(look.frame.env.params_of("self", look.frame.root))
    return {"value": estime["w"], "text": estime["text"], "tone": estime["tone"],
            "doubt": unit(p.doubt_below), "sure": unit(p.assured_above),
            "lo": unit(p.esteem_min), "hi": unit(p.esteem_max),
            "doubt_text": pct_fr(p.doubt_below), "sure_text": pct_fr(p.assured_above)}


def _knock(line: Line) -> dict[str, Any]:
    delta = line.text("coup")
    return {"when": line.get("quand"), "why": line.text("pourquoi"), "delta": delta,
            "tone": "danger" if delta.startswith(("−", "-")) else "ok"}


def _persona(fields: Mapping[str, Any] | None) -> dict[str, Any]:
    identity, lists, texts = [], [], []
    for p in (fields or {}).get("pairs", []):
        label, value = p["label"], p["value"]
        if label in PERSONA_IDENTITY:
            identity.append({"label": label, "value": value})
        elif label.startswith(PERSONA_LISTS):
            items = [x.strip() for x in text(value).split(" · ") if x.strip()] if not blank(value) else []
            lists.append({"label": label, "entries": items, "pairs": [x.split(" → ", 1) for x in items]
                          if label.startswith("exemples") and all(" → " in x for x in items) else []})
        else:
            texts.append({"label": label, "text": "" if blank(value) else text(value)})
    return {"identity": identity, "lists": lists, "texts": texts}


def _temperament(look: Look) -> dict[str, Any]:
    """Son tempérament, lu à sa persona : ses curseurs par famille, chacun avec ses deux bouts et ce qu'il pilote, de
    part et d'autre du milieu (0,5 : comme la plupart des gens) ; son profil."""
    t = look.frame.get(self_c.PERSONA).temperament
    sliders = set(T.SLIDERS)
    families: dict[str, list[dict[str, Any]]] = {}
    for f in forms.describe(T.Temperament):
        if f.path not in sliders:
            continue
        value = float(getattr(t, f.path))
        ends = ENDS_RE.search(f.help)
        drift = round(100 * (value - 0.5), 1)
        families.setdefault(f.group, []).append({
            "label": f.label, "value": num_fr(value, 2), "help": ENDS_RE.sub("", f.help),
            "lo": ends[1] if ends else "", "hi": ends[2] if ends else "",
            "x1": min(50.0, 50 + drift), "x2": max(50.0, 50 + drift), "far": abs(value - 0.5) >= 0.2})
    key = T.profile_of(t)
    return {"families": [{"name": k, "sliders": v} for k, v in families.items()],
            "profile": T.PROFILES[key].label if key else "ajusté à la main",
            "background": {"t": "swatch", "key": t.background.value, "text": A.FR[t.background], "weight": None}}


def soi(got: Got) -> Markup | None:
    """Estime et récit : la bande de chiffres, un bandeau si elle doute, puis ses sous-onglets."""
    stats, rules, persona = got.stats(), got.fields("L'estime"), got.fields("La persona")
    if stats is None or rules is None or persona is None:
        return None
    look = Look.of(got.ui, DAY)
    s = tiles(stats)
    story = got.fields("Son récit")
    proses = [b for b in got.walk() if b.get("t") == "prose"]
    knocks = anchored(got.table("Les derniers coups"), "soi-estime")
    return got.draw("handmade/vie/soi.html", band=stats["items"],
                    doubt=next((n["text"] for n in got.notes() if n.get("tone") == "warn"), ""),
                    scale=_scale(s, look), chart=got.chart("L'estime"), t_knocks=knocks,
                    knocks=[_knock(x) for x in got.lines("Les derniers coups")], rules=rules.get("pairs", []),
                    story=(story or {}).get("pairs", []), proses=proses,
                    untold=next((n["text"] for n in got.notes() if n.get("tone") == "muted"), ""),
                    persona=_persona(persona),
                    character=(got.fields("Quand on la blesse") or {}).get("pairs", []),
                    temperament=_temperament(look))


# ── Qui elle devient ──


def _knowing(line: Line) -> dict[str, Any]:
    said = line.get("ce que son prompt en dit") or {}
    return {"name": line.text("ce qu'elle sait d'elle"), "marks": line.text("ses marques"),
            "rule": line.text("les seuils"), "said": text(said), "quiet": said.get("kind") == "muted"}


def _passion(line: Line) -> dict[str, Any]:
    return {"subject": line.get("sujet"), "origin": line.text("d'où"), "level": line.get("niveau"),
            "glow": _meter(line.get("vivacité")), "fed": line.text("nourri"), "times": line.text("fois")}


def _timeline(got: Got) -> dict[str, Any]:
    table = anchored(got.table("Frise d’évolution"), "devenir-frise")
    scope = pairs(got.fields("Période de la frise"))
    axis, week = (text(scope.get(k)) for k in ("axe", "semaine"))
    choices = {"": "Tout", "atelier": "Atelier", "interieur": "Vie intérieure", "projets": "Projets"}

    def url(key: str, monday: str) -> str:
        # Changer de sélection revient toujours à la première page, dans la frise.
        query = urlencode({k: v for k, v in (("axe", key), ("semaine", monday)) if v})
        return f"?{query}#devenir-frise"

    def short(day: date) -> str:
        return f"{day.day} {MONTHS[day.month - 1]}"

    today = date.fromisoformat(text(scope["fin"]))
    weeks = []
    selected = ""
    for line in got.lines("Repères par semaine"):
        key = line.text("lundi")
        day = date.fromisoformat(key)
        end = min(day + timedelta(days=6), today)
        counts = {k: int(number(line[k]) or 0) for k in choices if k}
        start = short(day) if day.year == end.year else f"{short(day)} {day.year}"
        span = f"{start} – {short(end)} {end.year}" if day != end else f"{start} {day.year}"
        if key == week:
            selected = span
        weeks.append({"date": short(day), "span": span, "active": key == week, "key": key, "counts": counts,
                      "count": sum(counts.values()), "href": url(axis, "" if week == key else key)})
    items = []
    reviews = {step.text("essai"): step for step in got.lines("Expériences récentes")}
    for line in got.lines("Frise d’évolution"):
        kind = key_of(line["étape"])
        href = line["fiche"].get("href")
        label = "Voir le projet"
        if not blank(line.get("essai")):
            href, label = f"#essai-{line.text('essai')}", "Voir l’essai"
        elif not blank(line.get("fil")):
            href, label = f"#aspiration-{line.text('fil')}", "Voir le fil"
        elif kind == "interieur":
            section = line.text("section") or "elans"
            href, label = f"#devenir-{section}", "Voir le détail"
        day = date.fromisoformat(line.text("jour"))
        items.append({"line": line, "kind": kind, "day": date_fr(day), "hour": line.text("heure"),
                      "href": href, "label": label, "before": _cell(line, "avant"), "detail": _cell(line, "détail"),
                      "reviewed": [reviews[i] for i in line.text("bilans relus").split() if i in reviews]})
    return {"table": table, "items": items, "weeks": weeks, "selected": selected, "axis": axis,
            "limited": text(scope.get("limite")) == "oui", "reset": url(axis, ""),
            "max": max([1, *(w["count"] for w in weeks)]), "total": sum(w["count"] for w in weeks),
            "filters": [{"key": k, "label": label, "href": url(k, week)} for k, label in choices.items()]}


def _evolution(got: Got) -> dict[str, Any]:
    """Les compteurs et les renvois viennent des mêmes lignes que le détail, même en cas d’oubli."""
    experience = got.lines("Expériences récentes")
    works = []
    for line in got.lines("Aspirations en cours"):
        steps = [x for x in experience if x.text("fil") == line.text("fil")]
        works.append({"line": line, "steps": steps, "id": f"aspiration-{line.text('fil')}",
                      "used": int(number(line["tentatives"]) or 0), "limit": int(number(line["budget"]) or 0),
                      "balance": int(number(line["solde"]) or 0)})
    motives = [{"label": x.text("besoin"), "words": x.text("motivation"), "end": x["échéance"],
                "start": x["depuis"], "initial": x.text("au départ"),
                "pull": _meter(x["élan"]), "restraint": _meter(x["retenue"])}
               for x in got.lines("Motivations acquises")]
    return {"works": works, "steps": experience, "motives": motives, "trials": got.lines("Hypothèses personnelles"),
            "current": pairs(got.fields("Évolution personnelle")),
            "portrait": pairs(got.fields("Son regard sur elle-même")),
            "affinities": [pairs(card) for card in got.every("fields", "Affinité créative")],
            "pending": sum(key_of(x["récit"]) == "pending" for x in experience)}


def devenir(got: Got) -> Markup | None:
    """Ses aspirations et leur mise à l’épreuve, ses connaissances, ses passions et ses changements d’avis."""
    knowing, passions = got.table("Tenir parole"), got.table("Ce qui la passionne")
    changes, defining = got.table("Ses changements d'avis"), got.table("Ses goûts")
    if (knowing is None or passions is None or changes is None or defining is None
            or got.table("Frise d’évolution") is None or got.fields("Période de la frise") is None):
        return None
    return got.draw(
        "handmade/vie/devenir.html", **_evolution(got), frise=_timeline(got),
        t_knowing=anchored(knowing, "devenir-sait"), knowing=[_knowing(x) for x in got.lines("Tenir parole")],
        t_passions=anchored(passions, "devenir-passions"),
        passions=[_passion(x) for x in got.lines("Ce qui la passionne")],
        leads=(got.fields("Ses pistes") or {}).get("pairs", []),
        t_path=anchored(got.table("Comment ses goûts évoluent"), "devenir-gouts"), path=[
            {"subject": x.get("sujet"), "when": x.get("quand"), "read": x.get("dernière lecture"),
             "result": x.get("observation"), "direction": x.text("suite"), "question": x.text("question"),
             "hypothesis": x.text("hypothèse"), "reflection": x.text("recul"), "taste": x.text("goût")}
            for x in got.lines("Comment ses goûts évoluent")],
        t_changes=anchored(changes, "devenir-avis"), changes=[
            {"was": x.get("avant"), "now": x.get("maintenant"), "kind": x.text("sorte"), "when": x.get("quand")}
            for x in got.lines("Ses changements d'avis")],
        t_defining=anchored(defining, "devenir-definit"), defining=[
            {"text": x.get("ce qui la définit"), "kind": x.text("sorte"), "since": x.get("depuis")}
            for x in got.lines("Ses goûts")])


TABS: dict[str, Any] = {
    "vie/humeur": Tab(humeur, "handmade/now.css", *STYLES),
    "vie/postures": Tab(postures, *STYLES),
    "vie/needs": Tab(besoins, *STYLES),
    "vie/rythme": Tab(rythme, *STYLES),
    "vie/soi": Tab(soi, *STYLES),
    "vie/devenir": Tab(devenir, *STYLES, "handmade/vie_evolution.css"),
}
