"""La relecture d'une app forgée : son manifeste et son code.

Une politesse en français (c'est Mika qui lit ces messages pour corriger),
pas la défense — la défense est le bac à sable. Chaque message nomme le
champ fautif par son chemin (``views[0].actions[1].fields[2] (« ville »)``).

**Manifeste v2** (l'ancien reste lu : une ``config`` plate ``{clé: défaut}``
devient des réglages typés d'après leur défaut, une fonction ``view(api)``
devient la vue « principale ») :

.. code-block:: yaml

    title: Météo
    config:
      - {key: ville, type: str, label: Ville, group: Lieu, default: Paris}
      - {key: cle_api, type: secret, label: Clé d'API}
      - {key: n, type: int, min: 1, max: 20, default: 5}
    views:
      - key: jour
        label: Aujourd'hui
        params: [{key: ville, label: Ville, kind: search}]
        actions:
          - {key: rafraichir, label: Rafraîchir, fields: [{key: ville, type: text, required: true}]}

La vue ``jour`` s'écrit ``view_jour(api, params)`` ; l'action,
``action_jour_rafraichir(api, data)``.

**Ses écrans** (ADR 0322), pour les personnes qu'elle sert, dans leurs clients :

.. code-block:: yaml

    interface:
      icon: cart
      color: green
      nav: tabs
      screens:
        - key: liste
          label: Liste
          actions: [{key: ajouter, label: Ajouter, fields: [{key: nom, type: text, required: true}]}]
        - {key: recette, label: Recette, parent: liste, params: [{key: id, label: Recette}]}

L'écran ``liste`` s'écrit ``screen_liste(api, params)`` ; son action, ``action_liste_ajouter(api, data)``. Une
clé d'écran n'est jamais celle d'une vue : leurs actions donneraient la même fonction.
"""

from __future__ import annotations

import ast
import datetime
import re
from collections.abc import Mapping
from typing import Any

import yaml

from mika.kernel import schedule
from mika.kernel.inspect import is_page_param
from mika.kernel.language import COLON, quoted
from mika.kernel.translate import localized
from mika.ports import forge_kit as kit

TOOL = re.compile(r"^[a-z][a-z0-9_]{1,30}$")
#: le nom d'un service (``service_<nom>``) — « tick » est celui du rythme principal (``schedule``)
SERVICE = re.compile(r"^[a-z][a-z0-9_]{1,23}$")
MAX_SERVICES = 8
#: un type d'événement, ou un motif (« rss.noticed », « body.* », « forge.source.* » : ce qu'une autre app émet)
EVENT = re.compile(r"^[a-z_]+(\.[a-z0-9_]+)*\.([a-z0-9_]+|\*)$")
#: vues, actions, paramètres
KEY = re.compile(r"^[a-z][a-z0-9_]{0,23}$")
#: réglages, champs d'action
FIELD_KEY = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
HANDLERS = ("tick", "context", "view", "action", "on_event")
#: ses outils au plus, et leurs clés (ADR 0105 : chacun déclare ses arguments, dans le vocabulaire des champs d'action)
MAX_TOOLS = 8
_TOOL_KEYS = frozenset({"name", "description", "args", "timeout", "lit"})
#: la file de ses signaux (ADR 0105) : ses clés et leurs bornes
_SIGNALS_KEYS = frozenset({"queue", "per_call", "quota", "instructions"})
SIGNALS_BOUNDS = {"queue": (1, 100), "per_call": (1, 20), "quota": (1, 96)}
SIGNALS_DEFAULTS = {"queue": 20, "per_call": 1, "quota": 12}
INSTRUCTIONS_MAX = 600
#: les délais qu'un manifeste peut déclarer (secondes) : son battement, ses événements et ses services ; ses outils
#: (une réponse attend un outil : plus court) — au-delà de ce qu'il déclare, l'appel est tué (ADR 0105)
MAX_RUN_TIMEOUT = 120.0
MAX_TOOL_TIMEOUT = 60.0
FORBIDDEN_IMPORTS = frozenset({"subprocess", "socket", "ctypes", "multiprocessing", "threading", "asyncio", "signal",
                               "pty", "fcntl", "resource", "mmap", "importlib", "sys"})
MAX_SOURCE = 200_000
MAX_MANIFEST = 16_000

CONFIG_TYPES = ("str", "text", "int", "float", "bool", "secret", "select", "lines")
FIELD_TYPES = ("text", "textarea", "int", "number", "bool", "select", "email", "url", "lines", "date")
#: un jour, tel qu'un champ ``date`` le porte
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PARAM_KINDS = ("search", "select", "int", "bool")
#: les paramètres que la console garde pour elle (``page`` est donné à chaque vue)
RESERVED_PARAMS = frozenset({"page", "taille", "onglet", "vue", "fait", "avant", "q_global", "flash"})
#: les champs que le formulaire d'une action porte déjà
RESERVED_FIELDS = frozenset({"app", "vue", "action", "csrf", "confirmer"})
#: ce que porte en plus le formulaire d'une action d'écran (ADR 0322) : l'écran, le nom de qui agit
SCREEN_RESERVED_FIELDS = frozenset({"ecran", "qui"})
#: une clé d'écran que le chemin de l'API prend déjà (``…/apps/<app>/image``)
SCREEN_RESERVED_KEYS = frozenset({"image"})
RESERVED_CONFIG = frozenset({"csrf"})
MAX_VIEWS, MAX_PARAMS, MAX_ACTIONS, MAX_FIELDS, MAX_CONFIG, MAX_CHOICES = 8, 10, 10, 30, 30, 20
MAX_LENGTH = 10_000

_VIEW_KEYS = frozenset({"key", "label", "description", "order", "params", "actions"})
_PARAM_KEYS = frozenset({"key", "label", "kind", "choices", "default"})
_ACTION_KEYS = frozenset({"key", "label", "description", "confirm", "danger", "fields"})
_FIELD_KEYS = frozenset({"key", "type", "label", "description", "required", "default", "choices", "min", "max",
                         "max_length"})
_CONFIG_KEYS = frozenset({"key", "type", "label", "description", "group", "default", "choices", "min", "max"})
#: ce qu'un écran (ADR 0322) ajoute à une action et à ses champs : ce que les clients montrent, rien que l'hôte vérifie
_SCREEN_ACTION_KEYS = _ACTION_KEYS | {"icon", "submit"}
_SCREEN_FIELD_KEYS = _FIELD_KEYS | {"unit", "group", "placeholder", "wide"}
_INTERFACE_KEYS = frozenset({"icon", "color", "nav", "screens"})
_SCREEN_KEYS = frozenset({"key", "label", "icon", "description", "parent", "group", "params", "actions"})


class _Problems(list[str]):
    """Les problèmes, chacun préfixé du chemin du champ fautif, dans la langue de l'installation."""

    def at(self, path: str, message: str) -> None:
        super().append(f"{path}{COLON}{localized(message)}")

    def append(self, message: str) -> None:
        super().append(localized(message))


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v: Any) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool)


def _is_day(text: str) -> bool:
    """Un jour ``AAAA-MM-JJ`` qui existe (le 31 février n'en est pas un)."""
    if not DATE.match(text):
        return False
    try:
        datetime.date.fromisoformat(text)
    except ValueError:
        return False
    return True


def _text(p: _Problems, path: str, raw: Any, name: str, most: int) -> str:
    """Un texte facultatif d'un écran, borné : refusé s'il n'en est pas un, jamais coupé sans le dire."""
    if raw is None:
        return ""
    if not isinstance(raw, str):
        p.at(path, f"« {name} » : un texte")
        return ""
    if len(raw) > most:
        p.at(path, f"« {name} » : {most} caractères au plus")
        return raw[:most]
    return raw


def _icon(p: _Problems, path: str, raw: Any) -> str:
    if raw is None or raw == "":
        return ""
    if not kit.known(raw, kit.ICONS):
        p.at(path, f"icône inconnue « {str(raw)[:30]} » (forge_help composants : la liste des icônes)")
        return ""
    return str(raw)


def _where(path: str, key: Any) -> str:
    return f"{path} ({quoted(str(key)[:40])})" if key else path


def _unknown(p: _Problems, path: str, d: Mapping[Any, Any], allowed: frozenset[str]) -> bool:
    extra = sorted(str(k) for k in d if k not in allowed)
    if extra:
        p.at(path, f"option(s) inconnue(s) : {', '.join(extra)} (permises : {', '.join(sorted(allowed))})")
    return bool(extra)


def _choices(p: _Problems, path: str, raw: Any, required: bool) -> list[list[str]]:
    """``[a, b]`` ou ``[{value, label}]`` → ``[[valeur, libellé], …]``."""
    if raw is None or raw == []:
        if required:
            p.at(path, "« choices » est requis : une liste de 1 à 20 valeurs (ou {value, label})")
        return []
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_CHOICES:
        p.at(path, f"« choices » : une liste de 1 à {MAX_CHOICES} valeurs (ou {{value, label}})")
        return []
    out: list[list[str]] = []
    for i, c in enumerate(raw):
        if isinstance(c, dict) and set(c) <= {"value", "label"} and "value" in c:
            value, label = c["value"], c.get("label", c["value"])
        elif isinstance(c, str | int | float) and not isinstance(c, bool):
            value = label = c
        else:
            p.at(f"{path}.choices[{i}]", "une valeur (texte, nombre) ou {value, label}")
            continue
        value, label = str(value)[:100], str(label)[:100]
        if not value or value in {v for v, _ in out}:
            p.at(f"{path}.choices[{i}]", f"valeur vide ou en double « {value} »")
            continue
        out.append([value, label])
    return out


def _bounds(p: _Problems, path: str, d: Mapping[str, Any], numeric: bool) -> tuple[float | None, float | None]:
    lo, hi = d.get("min"), d.get("max")
    if (lo is not None or hi is not None) and not numeric:
        p.at(path, "« min » et « max » ne vont qu'avec un nombre (int, float ou number)")
        return None, None
    for name, v in (("min", lo), ("max", hi)):
        if v is not None and not _is_num(v):
            p.at(path, f"« {name} » doit être un nombre")
            return None, None
    if lo is not None and hi is not None and lo > hi:
        p.at(path, "« min » est plus grand que « max »")
    return lo, hi


def _typed_default(p: _Problems, path: str, kind: str, value: Any, choices: list[list[str]],
                   lo: float | None, hi: float | None) -> Any:
    """Le défaut s'il a le bon type (et tient dans ses bornes, parmi ses choix), sinon ``None`` et un problème."""
    if value is None:
        return None
    if kind == "date":  # YAML lit « 2026-10-01 » comme un jour : on le garde en texte
        text = value.isoformat() if type(value) is datetime.date else value if isinstance(value, str) else ""
        if not _is_day(text):
            p.at(path, "« default » doit être un jour AAAA-MM-JJ")
            return None
        return text
    ok = {"int": _is_int(value), "float": _is_num(value), "number": _is_num(value), "bool": isinstance(value, bool),
          "lines": isinstance(value, list) and all(isinstance(x, str | int | float) for x in value),
          }.get(kind, isinstance(value, str | int | float) and not isinstance(value, bool))
    if not ok:
        expected = {"int": "un entier", "float": "un nombre", "number": "un nombre", "bool": "vrai ou faux",
                    "lines": "une liste de textes"}.get(kind, "un texte")
        p.at(path, f"« default » doit être {expected}")
        return None
    if kind == "lines":
        return [str(x)[:500] for x in value][:100]
    if kind in ("int", "float", "number"):
        if (lo is not None and value < lo) or (hi is not None and value > hi):
            p.at(path, "« default » est hors de [min, max]")
        return value
    if kind == "bool":
        return value
    text = str(value)[:MAX_LENGTH]
    if kind == "select" and choices and text not in {v for v, _ in choices}:
        p.at(path, f"« default » « {text[:40]} » n'est pas parmi les choix")
    return text


# ── Réglages ──────────────────────────────────────────────────────────────


def _config_entry(p: _Problems, i: int, c: Any, seen: set[str]) -> dict[str, Any] | None:
    path = f"config[{i}]"
    if not isinstance(c, dict):
        p.at(path, "un objet {key, type, label, default…} est attendu")
        return None
    key = str(c.get("key") or "")
    path = _where(path, key)
    if _unknown(p, path, c, _CONFIG_KEYS):
        return None
    if not FIELD_KEY.match(key):
        p.at(path, "« key » : des minuscules, chiffres et _, commençant par une lettre (40 au plus)")
        return None
    if key in seen or key in RESERVED_CONFIG:
        p.at(path, "clé en double" if key in seen else "clé réservée")
        return None
    seen.add(key)
    kind = str(c.get("type") or "str")
    if kind not in CONFIG_TYPES:
        p.at(path, f"type inconnu « {kind[:20]} » (au choix : {', '.join(CONFIG_TYPES)})")
        return None
    choices = _choices(p, path, c.get("choices"), kind == "select")
    if kind != "select" and choices:
        p.at(path, "« choices » ne va qu'avec le type select")
    lo, hi = _bounds(p, path, c, kind in ("int", "float"))
    if kind == "secret" and c.get("default") is not None:
        p.at(path, "un secret n'a jamais de valeur par défaut (l'opérateur la donne dans la console)")
        default = None
    else:
        default = _typed_default(p, path, kind, c.get("default"), choices, lo, hi)
    return {"key": key, "type": kind, "label": str(c.get("label") or key)[:64],
            "description": str(c.get("description") or "")[:300], "group": str(c.get("group") or "")[:48],
            "default": default, "choices": choices, "min": lo, "max": hi}


def _legacy_config(config: dict[Any, Any]) -> list[dict[str, Any]]:
    """L'ancienne ``config`` plate : un réglage typé par son défaut."""
    out = []
    for key, value in list(config.items())[:MAX_CONFIG]:
        key = str(key)
        if not FIELD_KEY.match(key):
            continue
        kind = ("bool" if isinstance(value, bool) else "int" if _is_int(value) else "float" if _is_num(value)
                else "str")
        out.append({"key": key, "type": kind, "label": key, "description": "", "group": "", "default": value,
                    "choices": [], "min": None, "max": None})
    return out


def _config(p: _Problems, raw: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """(réglages typés, défauts simples) ; la forme plate reste comprise."""
    if raw is None or raw == {} or raw == []:
        return [], {}
    if isinstance(raw, dict):
        if not all(isinstance(v, str | int | float | bool) for v in raw.values()):
            p.at("config", "des valeurs simples (texte, nombre, vrai/faux), ou une liste de réglages typés")
            return [], {}
        return _legacy_config(raw), {str(k)[:40]: v for k, v in list(raw.items())[:MAX_CONFIG]}
    if not isinstance(raw, list) or len(raw) > MAX_CONFIG:
        p.at("config", f"une liste d'au plus {MAX_CONFIG} réglages {{key, type, label, default…}}")
        return [], {}
    seen: set[str] = set()
    fields = [x for x in (_config_entry(p, i, c, seen) for i, c in enumerate(raw)) if x is not None]
    simple = {f["key"]: f["default"] for f in fields
              if f["type"] not in ("secret", "lines") and isinstance(f["default"], str | int | float | bool)}
    return fields, simple


# ── Vues, paramètres, actions ─────────────────────────────────────────────


def _param(p: _Problems, path: str, raw: Any, seen: set[str]) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        p.at(path, "un objet {key, label, kind, choices, default} est attendu")
        return None
    key = str(raw.get("key") or "")
    path = _where(path, key)
    if _unknown(p, path, raw, _PARAM_KEYS):
        return None
    if not KEY.match(key):
        p.at(path, "« key » : des minuscules, chiffres et _, commençant par une lettre (24 au plus)")
        return None
    if key in RESERVED_PARAMS or is_page_param(key):
        p.at(path, f"« {key} » est réservé à la console (« page » est toujours donné à la vue)")
        return None
    if key in seen:
        p.at(path, "paramètre en double")
        return None
    seen.add(key)
    kind = str(raw.get("kind") or "search")
    if kind not in PARAM_KINDS:
        p.at(path, f"kind inconnu « {kind[:20]} » (au choix : {', '.join(PARAM_KINDS)})")
        return None
    choices = _choices(p, path, raw.get("choices"), kind == "select")
    default = raw.get("default")
    text = ""
    if default is not None:
        if kind == "bool":
            if not isinstance(default, bool):
                p.at(path, "« default » doit être vrai ou faux")
            text = "1" if default is True else ""
        elif kind == "int":
            if not _is_int(default):
                p.at(path, "« default » doit être un entier")
            else:
                text = str(default)
        else:
            text = str(default)[:200]
            if kind == "select" and choices and text not in {v for v, _ in choices}:
                p.at(path, f"« default » « {text[:40]} » n'est pas parmi les choix")
    return {"key": key, "label": str(raw.get("label") or key)[:48], "kind": kind, "choices": choices,
            "default": text}


def _field(p: _Problems, path: str, raw: Any, seen: set[str], screen: bool = False) -> dict[str, Any] | None:
    """Un champ d'action (ou un argument d'outil). ``screen`` : le champ d'une action d'écran, qui peut dire en plus
    son unité, son groupe, son exemple et s'il prend toute la largeur (ADR 0322)."""
    if not isinstance(raw, dict):
        p.at(path, "un objet {key, type, label, required…} est attendu")
        return None
    key = str(raw.get("key") or "")
    path = _where(path, key)
    if _unknown(p, path, raw, _SCREEN_FIELD_KEYS if screen else _FIELD_KEYS):
        return None
    if not FIELD_KEY.match(key):
        p.at(path, "« key » : des minuscules, chiffres et _, commençant par une lettre (40 au plus)")
        return None
    reserved = RESERVED_FIELDS | (SCREEN_RESERVED_FIELDS if screen else set())
    if key in reserved or key in seen:
        p.at(path, "clé en double" if key in seen else
             f"« {key} » est réservé au formulaire (évite {', '.join(sorted(reserved))})")
        return None
    seen.add(key)
    kind = str(raw.get("type") or "text")
    if kind not in FIELD_TYPES:
        p.at(path, f"type inconnu « {kind[:20]} » (au choix : {', '.join(FIELD_TYPES)})")
        return None
    choices = _choices(p, path, raw.get("choices"), kind == "select")
    if kind != "select" and choices:
        p.at(path, "« choices » ne va qu'avec le type select")
    lo, hi = _bounds(p, path, raw, kind in ("int", "number"))
    required = raw.get("required", False)
    if not isinstance(required, bool):
        p.at(path, "« required » doit être vrai ou faux")
        required = False
    max_length = raw.get("max_length")
    if max_length is not None and (not _is_int(max_length) or not 1 <= max_length <= MAX_LENGTH
                                   or kind not in ("text", "textarea", "email", "url")):
        p.at(path, f"« max_length » : un entier de 1 à {MAX_LENGTH}, pour un texte seulement")
        max_length = None
    default = _typed_default(p, path, kind, raw.get("default"), choices, lo, hi)
    out = {"key": key, "type": kind, "label": str(raw.get("label") or key)[:64],
           "description": str(raw.get("description") or "")[:300], "required": required, "default": default,
           "choices": choices, "min": lo, "max": hi, "max_length": max_length or 0}
    if screen:
        unit = _text(p, path, raw.get("unit"), "unit", 12)
        if unit and kind not in ("int", "number"):
            p.at(path, "« unit » ne va qu'avec un nombre (int ou number)")
            unit = ""
        wide = raw.get("wide", False)
        if not isinstance(wide, bool):
            p.at(path, "« wide » doit être vrai ou faux")
            wide = False
        out |= {"unit": unit, "group": _text(p, path, raw.get("group"), "group", 40),
                "placeholder": _text(p, path, raw.get("placeholder"), "placeholder", 80), "wide": wide}
    return out


def _action(p: _Problems, path: str, raw: Any, view: str, seen: set[str], screen: bool = False
            ) -> dict[str, Any] | None:
    """Une action d'une vue — ou d'un écran (``screen`` : elle peut dire en plus son icône et le mot de son bouton)."""
    if not isinstance(raw, dict):
        p.at(path, "un objet {key, label, fields…} est attendu")
        return None
    key = str(raw.get("key") or "")
    path = _where(path, key)
    if _unknown(p, path, raw, _SCREEN_ACTION_KEYS if screen else _ACTION_KEYS):
        return None
    if not KEY.match(key):
        p.at(path, "« key » : des minuscules, chiffres et _, commençant par une lettre (24 au plus)")
        return None
    if key in seen:
        p.at(path, "action en double")
        return None
    seen.add(key)
    danger = raw.get("danger", False)
    if not isinstance(danger, bool):
        p.at(path, "« danger » doit être vrai ou faux")
        danger = False
    fields_raw = raw.get("fields") or []
    if not isinstance(fields_raw, list) or len(fields_raw) > MAX_FIELDS:
        p.at(path, f"« fields » : une liste d'au plus {MAX_FIELDS} champs")
        fields_raw = []
    keys: set[str] = set()
    fields = [x for x in (_field(p, f"{path}.fields[{i}]", f, keys, screen) for i, f in enumerate(fields_raw))
              if x is not None]
    out = {"key": key, "label": str(raw.get("label") or key)[:48],
           "description": str(raw.get("description") or "")[:300], "confirm": str(raw.get("confirm") or "")[:200],
           "danger": danger, "fields": fields, "function": f"action_{view}_{key}"}
    if screen:
        out |= {"icon": _icon(p, path, raw.get("icon")), "submit": _text(p, path, raw.get("submit"), "submit", 40)}
    return out


def _views(p: _Problems, raw: Any) -> list[dict[str, Any]]:
    if raw is None or raw == []:
        return []
    if not isinstance(raw, list) or len(raw) > MAX_VIEWS:
        p.at("views", f"une liste d'au plus {MAX_VIEWS} vues {{key, label, params, actions}}")
        return []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for i, v in enumerate(raw):
        path = f"views[{i}]"
        if not isinstance(v, dict):
            p.at(path, "un objet {key, label, params, actions} est attendu")
            continue
        key = str(v.get("key") or "")
        path = _where(path, key)
        if _unknown(p, path, v, _VIEW_KEYS):
            continue
        if not KEY.match(key):
            p.at(path, "« key » : des minuscules, chiffres et _, commençant par une lettre (24 au plus)")
            continue
        if key in seen:
            p.at(path, "vue en double")
            continue
        seen.add(key)
        order = v.get("order", 100)
        if not _is_int(order):
            p.at(path, "« order » doit être un entier")
            order = 100
        params_raw, actions_raw = v.get("params") or [], v.get("actions") or []
        if not isinstance(params_raw, list) or len(params_raw) > MAX_PARAMS:
            p.at(path, f"« params » : une liste d'au plus {MAX_PARAMS} paramètres")
            params_raw = []
        if not isinstance(actions_raw, list) or len(actions_raw) > MAX_ACTIONS:
            p.at(path, f"« actions » : une liste d'au plus {MAX_ACTIONS} actions")
            actions_raw = []
        pkeys: set[str] = set()
        params = [x for x in (_param(p, f"{path}.params[{j}]", r, pkeys) for j, r in enumerate(params_raw))
                  if x is not None]
        akeys: set[str] = set()
        actions = [x for x in (_action(p, f"{path}.actions[{j}]", r, key, akeys) for j, r in enumerate(actions_raw))
                   if x is not None]
        out.append({"key": key, "label": str(v.get("label") or key)[:48],
                    "description": str(v.get("description") or "")[:300], "order": order, "params": params,
                    "actions": actions, "function": f"view_{key}"})
    functions: dict[str, str] = {}
    for v in out:
        for a in v["actions"]:
            other = functions.setdefault(a["function"], f"{v['key']}.{a['key']}")
            if other != f"{v['key']}.{a['key']}":
                p.at("views", f"les actions {other} et {v['key']}.{a['key']} donneraient la même fonction "
                              f"{a['function']} : renomme l'une d'elles")
    return out


# ── Ses écrans (ADR 0322) ─────────────────────────────────────────────────


def _screen(p: _Problems, path: str, raw: Any, seen: set[str]) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        p.at(path, "un objet {key, label, icon, parent, group, params, actions} est attendu")
        return None
    key = str(raw.get("key") or "")
    path = _where(path, key)
    if _unknown(p, path, raw, _SCREEN_KEYS):
        return None
    if not KEY.match(key):
        p.at(path, "« key » : des minuscules, chiffres et _, commençant par une lettre (24 au plus)")
        return None
    if key in seen:
        p.at(path, "écran en double")
        return None
    if key in SCREEN_RESERVED_KEYS:
        p.at(path, f"« {key} » est réservé (le chemin des images de ses écrans) : choisis une autre clé")
        return None
    seen.add(key)
    params_raw, actions_raw = raw.get("params") or [], raw.get("actions") or []
    if not isinstance(params_raw, list) or len(params_raw) > MAX_PARAMS:
        p.at(path, f"« params » : une liste d'au plus {MAX_PARAMS} paramètres")
        params_raw = []
    if not isinstance(actions_raw, list) or len(actions_raw) > MAX_ACTIONS:
        p.at(path, f"« actions » : une liste d'au plus {MAX_ACTIONS} actions")
        actions_raw = []
    pkeys: set[str] = set()
    params = [x for x in (_param(p, f"{path}.params[{j}]", r, pkeys) for j, r in enumerate(params_raw))
              if x is not None]
    akeys: set[str] = set()
    actions = [x for x in (_action(p, f"{path}.actions[{j}]", r, key, akeys, screen=True)
                           for j, r in enumerate(actions_raw)) if x is not None]
    parent = raw.get("parent")
    if parent is not None and not (isinstance(parent, str) and KEY.match(parent)):
        p.at(path, "« parent » : la clé d'un autre écran")
        parent = None
    return {"key": key, "label": _text(p, path, raw.get("label"), "label", 48) or key,
            "icon": _icon(p, path, raw.get("icon")), "description": _text(p, path, raw.get("description"),
                                                                           "description", 300),
            "parent": parent or "", "group": _text(p, path, raw.get("group"), "group", 40), "params": params,
            "actions": actions, "function": f"screen_{key}"}


def _interface(p: _Problems, raw: Any, views: list[dict[str, Any]]) -> dict[str, Any] | None:
    """``interface`` : l'icône, la couleur, la navigation et les écrans d'une app (ADR 0322) ; ``None`` sans elle."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        p.at("interface", "un objet {icon, color, nav, screens} est attendu")
        return None
    if _unknown(p, "interface", raw, _INTERFACE_KEYS):
        return None
    icon = _icon(p, "interface", raw.get("icon")) or kit.DEFAULT_ICON
    color = raw.get("color", kit.DEFAULT_COLOR)
    if not kit.known(color, kit.COLORS):
        p.at("interface", f"couleur inconnue « {str(color)[:20]} » (au choix : {', '.join(kit.COLORS)})")
        color = kit.DEFAULT_COLOR
    nav = raw.get("nav", kit.DEFAULT_NAV)
    if not kit.known(nav, kit.NAVS):
        p.at("interface", f"« nav » inconnu « {str(nav)[:20]} » (au choix : {', '.join(kit.NAVS)})")
        nav = kit.DEFAULT_NAV
    screens_raw = raw.get("screens")
    if not isinstance(screens_raw, list) or not 1 <= len(screens_raw) <= kit.MAX_SCREENS:
        p.at("interface.screens", f"une liste de 1 à {kit.MAX_SCREENS} écrans {{key, label, params, actions}}")
        return None
    seen: set[str] = set()
    screens = [x for x in (_screen(p, f"interface.screens[{i}]", s, seen) for i, s in enumerate(screens_raw))
               if x is not None]
    keys = {s["key"] for s in screens}
    for s in screens:
        path = _where("interface.screens", s["key"])
        if s["key"] in {v["key"] for v in views}:
            p.at(path, "une vue a déjà cette clé : leurs actions donneraient la même fonction (renomme l'écran)")
        if s["parent"] and s["parent"] not in keys:
            p.at(path, f"« parent » nomme un écran qui n'existe pas : « {s['parent']} »")
            s["parent"] = ""
    by_key = {s["key"]: s for s in screens}
    for s in screens:  # un parent ne mène jamais en boucle
        walked, cur = {s["key"]}, s["parent"]
        while cur:
            if cur in walked:
                p.at(_where("interface.screens", s["key"]), "« parent » tourne en rond")
                s["parent"] = ""
                break
            walked.add(cur)
            cur = by_key[cur]["parent"] if cur in by_key else ""
    navigable = [s for s in screens if not s["parent"]]
    if not navigable:
        p.at("interface.screens", "au moins un écran sans « parent » : celui qui s'ouvre")
    elif len(navigable) > kit.MAX_NAV_SCREENS:
        p.at("interface.screens", f"{kit.MAX_NAV_SCREENS} écrans au plus sans « parent » (les autres sont des "
                                  "écrans de détail, qu'on atteint par un lien)")
    return {"icon": icon, "color": color, "nav": nav, "screens": screens}


def _same_functions(p: _Problems, views: list[dict[str, Any]], interface: dict[str, Any] | None) -> None:
    """Deux actions (d'une vue ou d'un écran) qui donneraient la même fonction : « a_b » et « c » contre « a » et
    « b_c »."""
    seen: dict[str, str] = {}
    places = [(f"views {v['key']}.{a['key']}", a["function"]) for v in views for a in v["actions"]]
    if interface:
        places += [(f"interface {s['key']}.{a['key']}", a["function"]) for s in interface["screens"]
                   for a in s["actions"]]
    for where, function in places:
        other = seen.setdefault(function, where)
        if other != where and not (other.startswith("views") and where.startswith("views")):
            p.append(f"les actions {other} et {where} donneraient la même fonction {function} : renomme l'une d'elles")


# ── Le manifeste ──────────────────────────────────────────────────────────


def _services(p: _Problems, raw: Any) -> list[dict[str, Any]]:
    """Ses services (ADR 0104) : chacun son nom, son rythme et sa fonction ``service_<nom>(api)`` — plusieurs
    tâches planifiées dans une même app, chacune suivie à part."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        p.append("« services » : une liste d'entrées {name, schedule, description}")
        return []
    if len(raw) > MAX_SERVICES:
        p.append(f"« services » : {MAX_SERVICES} au plus")
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for i, s in enumerate(raw[:MAX_SERVICES]):
        where = f"services[{i}]"
        if not isinstance(s, dict) or not SERVICE.match(str(s.get("name") or "")):
            p.append(f"{where} : name en minuscules, chiffres et _ (2 à 24)")
            continue
        name = str(s["name"])
        if name == "tick":
            p.append(f"{where} : « tick » est le service du rythme principal (schedule) : choisis un autre nom")
            continue
        if name in seen:
            p.append(f"{where} (« {name} ») : déclaré deux fois")
            continue
        rule = str(s.get("schedule") or "").strip()
        try:
            if schedule.parse(rule).kind == "manual":
                p.append(f"{where} (« {name} ») : un service a un rythme (interval:1h, cron:0 9 * * *)")
                continue
        except ValueError as exc:
            p.append(f"{where} (« {name} ») : {exc}")
            continue
        seen.add(name)
        out.append({"name": name, "schedule": rule, "description": str(s.get("description") or "")[:300],
                    "timeout": _timeout(p, where, s.get("timeout"), MAX_RUN_TIMEOUT)})
    return out


def _timeout(p: _Problems, path: str, raw: Any, most: float) -> float:
    """Un délai déclaré (secondes, 1 à ``most``) ; 0 : le défaut."""
    if raw is None:
        return 0.0
    if not _is_num(raw) or not 1 <= raw <= most:
        p.at(path, f"« timeout » : un nombre de secondes, de 1 à {most:g}")
        return 0.0
    return float(raw)


def _signals(p: _Problems, raw: Any) -> dict[str, Any]:
    """Ce qu'elle fait des signaux de l'app (ADR 0105) : ``queue`` (sa file, 1 à 100), ``per_call`` (combien un appel
    en lit, 1 à 20), ``quota`` (appels par jour, 1 à 96), ``instructions`` (ce qu'elle doit en faire : à qui le dire,
    quoi garder). Rien de déclaré : les défauts."""
    out: dict[str, Any] = {**SIGNALS_DEFAULTS, "instructions": ""}
    if raw is None:
        return out
    if not isinstance(raw, dict):
        p.append("« signals » : un objet {queue, per_call, quota, instructions}")
        return out
    if _unknown(p, "signals", raw, _SIGNALS_KEYS):
        return out
    for key, (lo, hi) in SIGNALS_BOUNDS.items():
        value = raw.get(key)
        if value is None:
            continue
        if not _is_int(value) or not lo <= value <= hi:
            p.at("signals", f"« {key} » : un entier de {lo} à {hi}")
            continue
        out[key] = value
    text = raw.get("instructions")
    if text is not None:
        if not isinstance(text, str) or len(text) > INSTRUCTIONS_MAX:
            p.at("signals", f"« instructions » : un texte de {INSTRUCTIONS_MAX} caractères au plus")
        else:
            out["instructions"] = text.strip()
    return out


def _tools(p: _Problems, raw: Any) -> list[dict[str, Any]]:
    """Ses outils : ``{name, description, args, timeout}`` → ``tool_<nom>(api, args)``. Leurs arguments se déclarent
    comme les champs d'une action (ADR 0105) ; un outil qui n'en déclare pas n'en reçoit aucun."""
    if raw is None or raw == []:
        return []
    if not isinstance(raw, list):
        p.append("« tools » : une liste d'outils {name, description, args, timeout, lit}")
        return []
    if len(raw) > MAX_TOOLS:
        p.append(f"« tools » : {MAX_TOOLS} outils au plus")
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for i, t in enumerate(raw[:MAX_TOOLS]):
        path = f"tools[{i}]"
        if not isinstance(t, dict) or not TOOL.match(str(t.get("name") or "")):
            p.at(path, "un objet {name, description, args}, name en minuscules, chiffres et _ (2 à 31)")
            continue
        name = str(t["name"])
        path = _where(path, name)
        if _unknown(p, path, t, _TOOL_KEYS):
            continue
        if name in seen:
            p.at(path, "outil déclaré deux fois")
            continue
        seen.add(name)
        args_raw = t.get("args") or []
        if not isinstance(args_raw, list) or len(args_raw) > MAX_FIELDS:
            p.at(path, f"« args » : une liste d'au plus {MAX_FIELDS} arguments {{key, type, label, description, "
                       "required, default…}}")
            args_raw = []
        keys: set[str] = set()
        args = [x for x in (_field(p, f"{path}.args[{j}]", a, keys) for j, a in enumerate(args_raw)) if x is not None]
        reads = t.get("lit", False)
        if not isinstance(reads, bool):
            p.at(path, "« lit » : true (il lit, rien ne change ailleurs) ou false (il agit)")
            reads = False
        out.append({"name": name, "description": str(t.get("description") or "")[:300], "args": args,
                    "timeout": _timeout(p, path, t.get("timeout"), MAX_TOOL_TIMEOUT), "lit": reads})
    return out



def read_manifest(text: str) -> tuple[dict[str, Any], list[str]]:
    """(manifeste normalisé, problèmes en français)."""
    problems = _Problems()
    if len(text.encode()) > MAX_MANIFEST:
        return {}, [localized(f"le manifeste dépasse {MAX_MANIFEST // 1000} Ko")]
    try:
        data = yaml.safe_load(text) or {}
    except yaml.YAMLError as exc:
        return {}, [localized(f"manifeste illisible : {exc}")[:300]]
    if not isinstance(data, dict):
        return {}, [localized("le manifeste doit être un dictionnaire (title, description, schedule…)")]
    out: dict[str, Any] = {"title": str(data.get("title") or "")[:80], "description": str(data.get("description") or "")[:500],
                           "context": bool(data.get("context", False))}
    if not out["title"]:
        problems.append("il manque « title »")
    rule = str(data.get("schedule") or "manual").strip()
    try:
        schedule.parse(rule)
    except ValueError as exc:
        problems.append(str(exc))
    out["schedule"] = rule
    domains = data.get("allowed_domains") or []
    if not isinstance(domains, list) or not all(isinstance(d, str) and re.match(r"^[a-z0-9.-]+$", d) for d in domains):
        problems.append("« allowed_domains » : une liste de noms d'hôtes")
        domains = []
    # une indication seulement (ADR 0105 : son réseau est libre) — ce qu'elle compte appeler, montré dans la console
    out["allowed_domains"] = [d.lower() for d in domains][:50]
    out["config_fields"], out["config"] = _config(problems, data.get("config"))
    out["tools"] = _tools(problems, data.get("tools"))
    out["services"] = _services(problems, data.get("services"))
    out["timeout"] = _timeout(problems, "timeout", data.get("timeout"), MAX_RUN_TIMEOUT)
    out["signals"] = _signals(problems, data.get("signals"))
    events = data.get("events") or []
    if not isinstance(events, list) or not all(isinstance(e, str) and EVENT.match(e) for e in events):
        problems.append("« events » : une liste de types (« rss.noticed », « body.* »)")
        events = []
    out["events"] = [str(e) for e in events][:10]
    out["views"] = _views(problems, data.get("views"))
    out["interface"] = _interface(problems, data.get("interface"), out["views"])
    _same_functions(problems, out["views"], out["interface"])
    return out, list(problems)


# ── Le code ───────────────────────────────────────────────────────────────


def signatures(code: str) -> tuple[list[str], dict[str, int]]:
    """(problèmes, fonctions de premier niveau → nombre d'arguments positionnels
    acceptés, 99 avec ``*args``)."""
    problems: list[str] = []
    if len(code.encode()) > MAX_SOURCE:
        problems.append(f"le code dépasse {MAX_SOURCE // 1000} Ko")
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return [f"erreur de syntaxe ligne {exc.lineno} : {exc.msg}"], {}
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            names = [node.module.split(".")[0]]
        for n in names:
            if n in FORBIDDEN_IMPORTS:
                problems.append(f"« import {n} » n'a pas de sens ici : l'app n'a ni réseau, ni processus, ni "
                                "système à piloter — passe par api.*")
    functions = {n.name: 99 if n.args.vararg else len(n.args.posonlyargs) + len(n.args.args)
                 for n in tree.body if isinstance(n, ast.FunctionDef)}
    if not set(functions) & {*HANDLERS} and \
            not any(f.startswith(("tool_", "view_", "action_", "service_", "screen_")) for f in functions):
        problems.append("aucune fonction attendue : tick(api), service_<nom>(api), context(api), view_<vue>(api, "
                        "params), screen_<écran>(api, params), action_<vue ou écran>_<action>(api, data), "
                        "tool_<nom>(api, args) ou on_event(api, événement)")
    return problems, functions


def lint(code: str) -> tuple[list[str], set[str]]:
    """(problèmes, fonctions trouvées). La défense est le bac à sable ; ceci
    refuse l'inutile et l'illisible, en français, pour qu'elle corrige."""
    problems, functions = signatures(code)
    return problems, set(functions)


def coherence(manifest: Mapping[str, Any], functions: Mapping[str, int]) -> list[str]:
    """Ce que le manifeste déclare et que le code doit fournir, signature comprise."""
    problems: list[str] = []

    def need(name: str, args: str, what: str) -> None:
        if name not in functions:
            problems.append(f"{what} sans fonction {name}({args})")
        elif functions[name] < args.count(",") + 1:
            problems.append(f"{name} doit accepter {args.count(',') + 1} arguments : {name}({args})")

    for t in manifest.get("tools", []):
        need(f"tool_{t['name']}", "api, args", f"l'outil « {t['name']} » est déclaré")
    for s in manifest.get("services", []):
        need(f"service_{s['name']}", "api", f"le service « {s['name']} » est déclaré")
    for v in manifest.get("views", []):
        need(v["function"], "api, params", f"la vue « {v['key']} » est déclarée")
        for a in v["actions"]:
            need(a["function"], "api, data", f"l'action « {a['key']} » de la vue « {v['key']} » est déclarée")
    for s in (manifest.get("interface") or {}).get("screens", []):
        need(s["function"], "api, params", f"l'écran « {s['key']} » est déclaré")
        for a in s["actions"]:
            need(a["function"], "api, data", f"l'action « {a['key']} » de l'écran « {s['key']} » est déclarée")
    if manifest.get("context") and "context" not in functions:
        problems.append("« context: true » sans fonction context(api)")
    try:
        paced = schedule.parse(str(manifest.get("schedule") or "manual").strip()).kind != "manual"
    except ValueError:
        paced = False  # la règle elle-même est refusée ailleurs
    if paced and "tick" not in functions:  # un rythme appelle tick : sans elle, chaque passage échoue (ADR 0161)
        problems.append("« schedule » sans fonction tick(api) : un rythme appelle tick ; sans rythme, "
                        "« schedule: manual » (ses services ont le leur)")
    if manifest.get("events") and "on_event" not in functions:
        problems.append("« events » sans fonction on_event(api, événement)")
    return problems
