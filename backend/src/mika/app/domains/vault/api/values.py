"""Ouvrir une valeur (ADR 0329) : révéler ou copier la valeur, les notes, un champ, une ancienne version ; le code 2FA
du moment ; une carte du chat (la lire, la révéler, son code) ; et générer un mot de passe.

- **Seule porte qui rend une valeur** : un ``POST``, à la session de qui l'a (le jeton CSRF d'un navigateur, ou le
  jeton du téléphone), par la famille ``unseal*`` du magasin — chaque ouverture s'inscrit à l'historique de l'entrée,
  avec qui, par où (``web``, ``android``) et ce qui s'est passé (révélée, copiée, code montré).
- **Une cadence** : au plus ``reveals_per_h`` ouvertures par personne et par heure (un réglage, ``settings.py``) —
  révéler, copier, le code 2FA, une carte ; au-delà, 429. Le client masque de nouveau la valeur après
  ``hide_after_s`` et vide le presse-papier quand il le peut.
- **Qui ouvre quoi** : la sienne, tout ; un partage (``utiliser``, ``modifier``), la valeur, les notes, les champs, le
  code ; une ancienne version, à qui peut la changer ; une carte, ce qu'elle tend (une carte du code, son code seul).
- **Générer** ne lit rien du coffre : une valeur neuve, tirée par le serveur (``secrets``), et sa force.
- **Jamais en clair sur Internet** : chacune de ces routes répond 403 ``insecure_transport`` en http hors de la boucle
  locale et du réseau local (``reach.guard_transport``).
"""

from __future__ import annotations

import weakref
from typing import Any

from mika.adapters.vault import generate as draw
from mika.adapters.vault.strength import strength
from mika.adapters.web.gate import SlidingWindow
from mika.app.domains.vault.api.shapes import can_json, entry_json, fields_json
from mika.app.domains.vault.reach import (
    CARD,
    act,
    can_edit,
    category_of,
    guard_transport,
    opened_card,
    opened_entry,
    options,
    person_name,
    vault_of,
)
from mika.app.me.api import Call, Denied, missing
from mika.kernel.clock import US
from mika.ports.vault import (
    CHARACTERS,
    COPIED,
    PASSPHRASE,
    REVEALED,
    Card,
    Category,
    Entry,
    Recipe,
    VaultError,
)

#: les parts d'une entrée qui s'ouvrent : sa valeur, ses notes, un champ en plus, une ancienne version
PARTS = ("secret", "notes", "field", "version")
#: ce qu'on fait d'une valeur ouverte : la montrer, la copier (l'historique le dit)
ACTIONS = (REVEALED, COPIED)
#: la fenêtre de la cadence (s) ; son plafond est un réglage (``reveals_per_h``)
WINDOW_S = 3600.0
TOO_MANY = "Trop de valeurs ouvertes cette heure-ci : attends un peu avant de recommencer."

#: les ouvertures comptées, par API (un serveur en a une ; un test, la sienne)
_windows: weakref.WeakKeyDictionary[Any, SlidingWindow] = weakref.WeakKeyDictionary()


def spend(call: Call) -> None:
    """Une ouverture de plus pour ce compte ; 429 s'il est à sa borne de l'heure."""
    window = _windows.get(call.api)
    if window is None:
        window = _windows[call.api] = SlidingWindow(1, WINDOW_S)
    key = f"compte:{call.me.account.id}"
    if window.blocked(key, n=max(1, options(call).reveals_per_h)):
        raise Denied(429, TOO_MANY)
    window.fail(key)


def _refused(exc: VaultError) -> Denied:
    """Un refus du magasin : une valeur qui ne s'ouvre plus (la clé du serveur a changé), un champ ou une version qui
    n'est pas à cette entrée."""
    return Denied(409, str(exc)[:300] or "Cette valeur ne s'ouvre pas.")


def _hide(call: Call) -> int:
    return max(1, options(call).mask_us // US)


def _open(call: Call, e: Entry, level: str, card: Card | None = None) -> dict[str, Any]:
    """Une valeur de l'entrée, ouverte à sa session et inscrite à son historique."""
    part = call.arg("part", "secret", limit=10) or "secret"
    action = call.arg("action", REVEALED, limit=12) or REVEALED
    if part not in PARTS:
        raise Denied(400, "« part » : secret, notes, field ou version.", {"part": "une part connue"})
    if action not in ACTIONS:
        raise Denied(400, "« action » : revelee ou copiee.", {"action": "revelee ou copiee"})
    if card is not None and card.code:
        raise Denied(403, "Cette carte ne tend que le code 2FA du moment.")
    store, who = vault_of(call), act(call)
    if part == "secret" and not e.has_secret:
        raise Denied(409, "Cette entrée n'a pas de valeur.")
    if part == "notes" and not e.has_notes:
        raise Denied(409, "Cette entrée n'a pas de notes.")
    field = version = 0
    if part == "field":
        raw = call.arg("field", limit=20)
        field = int(raw) if raw.isdigit() else 0
        if not any(f.id == field for f in e.fields):
            raise missing()
    if part == "version":
        if not can_edit(level):
            raise Denied(403, "Ses anciennes valeurs sont à qui peut la changer.")
        raw = call.arg("version", limit=20)
        version = int(raw) if raw.isdigit() else 0
        if not any(v.id == version for v in store.versions(e.id)):
            raise missing()
    spend(call)
    try:
        if part == "field":
            value = store.unseal_field(e.id, field, who, action=action)
        elif part == "version":
            value = store.unseal_version(e.id, version, who)
        else:
            value = store.unseal(e.id, who, part=part, action=action)
    except VaultError as exc:
        raise _refused(exc) from None
    return {"value": value, "hide_after_s": _hide(call)}


def _code(call: Call, e: Entry) -> dict[str, Any]:
    if not e.has_totp:
        raise Denied(409, "Cette entrée n'a pas de code 2FA.")
    spend(call)
    try:
        found = vault_of(call).unseal_code(e.id, act(call))
    except VaultError as exc:
        raise _refused(exc) from None
    return {"code": found.code, "remaining": found.remaining, "period": found.period}


# ── une entrée ──


async def reveal(call: Call) -> dict[str, Any]:
    """Révéler ou copier (``action``) une part de l'entrée (``part`` : ``secret``, ``notes``, ``field`` et son
    ``field``, ``version`` et sa ``version``) → ``{"value", "hide_after_s"}``."""
    guard_transport(call)
    e, level = opened_entry(call, call.request.path_params["entry"])
    return _open(call, e, level)


async def code(call: Call) -> dict[str, Any]:
    """Le code 2FA du moment → ``{"code", "remaining", "period"}`` (les secondes qui lui restent)."""
    guard_transport(call)
    e, _level = opened_entry(call, call.request.path_params["entry"])
    return _code(call, e)


# ── une carte du chat ──


def _ref(call: Call) -> str:
    return str(call.request.path_params["ref"])[:40]


async def card(call: Call) -> dict[str, Any]:
    """Ce qu'une carte du chat montre, sans valeur : le nom, la catégorie, l'identifiant, les sites, ce qui s'y ouvre
    — une carte du code, le nom seul et son code."""
    ref = _ref(call)
    e, given, level = opened_card(call, ref)
    cache: dict[int, Category | None] = {}
    out = entry_json(call, e, level, category=category_of(call, e, cache), card=given)
    out["ref"] = ref
    out["fields"] = fields_json(e, card=given)
    out["can"] = {**can_json(e, level), "reveal": e.has_secret and not (given and given.code),
                  "notes": e.has_notes and not (given and given.code), "code": e.has_totp, "history": False,
                  "versions": False, "restore": False}
    if level == CARD and given is not None:
        out["owner_name"] = person_name(call, e.owner)
    return out


async def card_reveal(call: Call) -> dict[str, Any]:
    """Révéler ou copier ce qu'une carte tend (``part`` : ``secret``, ``notes``, ``field`` ; jamais une ancienne
    version par une carte)."""
    guard_transport(call)
    e, given, level = opened_card(call, _ref(call))
    if level == CARD and call.arg("part", limit=10) == "version":
        raise Denied(403, "Une carte ne tend pas ses anciennes valeurs.")
    return _open(call, e, level, given)


async def card_code(call: Call) -> dict[str, Any]:
    guard_transport(call)
    e, _given, _level = opened_card(call, _ref(call))
    return _code(call, e)


# ── générer ──


def _flag(call: Call, name: str, default: bool) -> bool:
    raw = call.request.query_params.get(name)
    got: Any = raw if raw is not None else call.data.get(name)
    if got is None:
        return default
    return got is True or (isinstance(got, str) and got.lower() in ("1", "true", "oui", "on"))


def recipe_of(call: Call) -> Recipe:
    """La recette demandée (``kind`` : ``caracteres`` ou ``phrase`` ; ``length``, ``upper``, ``digits``,
    ``symbols`` ; ``words``, ``separator``) ; hors des bornes, refusée."""
    kind = call.arg("kind", CHARACTERS, limit=12) or CHARACTERS
    if kind not in (CHARACTERS, PASSPHRASE):
        raise Denied(400, "« kind » : caracteres ou phrase.", {"kind": "caracteres ou phrase"})
    return Recipe(kind=kind, length=call.number("length", 20, low=-1, high=10_000),
                  upper=_flag(call, "upper", True), digits=_flag(call, "digits", True),
                  symbols=_flag(call, "symbols", True), words=call.number("words", 5, low=-1, high=10_000),
                  separator=call.arg("separator", "-", limit=3))


async def generate(call: Call) -> dict[str, Any]:
    """Un mot de passe neuf, tiré par le serveur, et sa force ; rien n'en est gardé."""
    guard_transport(call)
    try:
        value = draw(recipe_of(call))
    except VaultError as exc:
        raise Denied(400, str(exc)[:300]) from None
    return {"value": value, "strength": strength(value)}


__all__ = ["ACTIONS", "PARTS", "card", "card_code", "card_reveal", "code", "generate", "recipe_of", "reveal", "spend"]
