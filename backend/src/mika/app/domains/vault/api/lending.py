"""Partager son coffre (ADR 0329) : une entrée ou une catégorie entière à une personne qui a un compte (``utiliser``,
``modifier``), retirer un partage ; « ne plus la recevoir » ; une carte à usage limité (24 h par défaut, un réglage)
donnée à quelqu'un, retirée ; une app ou un service retiré d'une entrée.

Seul le propriétaire partage, tend une carte ou retire une app : ni ``utiliser`` ni ``modifier`` ne partagent plus
loin (403). Celle qui reçoit peut quitter un partage, ou jeter une carte qu'on lui a tendue. Chaque geste s'inscrit à
l'historique de l'entrée (le magasin) et se pousse au direct à qui gagne ou perd l'accès.
"""

from __future__ import annotations

from typing import Any

from mika.app.domains.vault.reach import (
    REF,
    act,
    me_key,
    options,
    owned_category,
    owned_entry,
    person_name,
    vault_of,
)
from mika.app.me.api import Call, Denied, missing
from mika.app.me.sharing import people
from mika.ports.vault import SHARES, VaultError

#: les niveaux d'un partage (vide : retirer)
LEVELS = tuple(code for code, _label in SHARES)


def _person(call: Call, *, giving: bool) -> str:
    """La personne visée : une personne qui a un compte actif, pas soi (retirer vaut aussi pour un compte fermé
    depuis)."""
    person = call.arg("person", limit=200)
    if not person:
        raise Denied(400, "« person » : la personne avec qui tu partages.", {"person": "valeur requise"})
    if person == me_key(call):
        raise Denied(400, "C'est déjà à toi : on ne se partage rien.", {"person": "c'est toi"})
    if giving and person not in {p["person"] for p in people(call)}:
        raise Denied(400, "Un partage va à une personne qui a un compte (pas à toi).", {"person": "personne inconnue"})
    return person


def _level(call: Call) -> str:
    level = call.arg("level", limit=20)
    if level and level not in LEVELS:
        raise Denied(400, "« level » : utiliser ou modifier (vide : retirer).", {"level": "utiliser ou modifier"})
    return level


async def _set(call: Call, *, entry: int = 0, category: int = 0, title: str) -> dict[str, Any]:
    level = _level(call)
    person = _person(call, giving=bool(level))
    store, me = vault_of(call), me_key(call)
    if not level:
        found = store.shares(owner=me, person=person, entry=entry, category=category)
        for s in found:
            store.unshare(s.id, act(call))
        return {"ok": True, "message": "Partage retiré." if found else "Ce partage n'était plus là."}
    try:
        store.share(me, person, level, act(call), entry=entry, category=category)
    except VaultError as exc:
        raise Denied(400, str(exc)[:300]) from None
    said = dict(SHARES)[level].lower()
    return {"ok": True, "message": f"« {title} » partagée avec {person_name(call, person)} ({said})."}


async def share_entry(call: Call) -> dict[str, Any]:
    """Partager une de ses entrées (``person``, ``level`` : ``utiliser``, ``modifier`` ; vide : retirer)."""
    e = owned_entry(call, call.request.path_params["entry"])
    return await _set(call, entry=e.id, title=e.name)


async def share_category(call: Call) -> dict[str, Any]:
    """Partager toute une catégorie : ce qu'on y range ensuite est partagé aussi."""
    c = owned_category(call, call.request.path_params["category"])
    return await _set(call, category=c.id, title=c.name)


async def quit_share(call: Call) -> dict[str, Any]:
    """« Ne plus la recevoir » : celle à qui un partage va le quitte (celui de l'entrée, ou de sa catégorie) ; son
    propriétaire le voit dans l'historique."""
    raw = str(call.request.path_params["share"])
    store, me = vault_of(call), me_key(call)
    found = next((s for s in store.shares(person=me) if str(s.id) == raw), None)
    if found is None:
        raise missing()
    store.unshare(found.id, act(call))
    return {"ok": True, "message": "Tu ne la reçois plus." if found.entry else "Tu ne reçois plus cette catégorie."}


# ── les cartes à usage limité ──


async def give_card(call: Call) -> dict[str, Any]:
    """Tendre une de ses entrées à une personne qui a un compte, sans partage durable : une carte qui vaut le temps
    réglé (24 h par défaut) ; ``code`` : son seul code 2FA. Elle la trouve dans « Partagées avec moi »."""
    e = owned_entry(call, call.request.path_params["entry"])
    person = _person(call, giving=True)
    store = vault_of(call)
    expires = call.kernel.mind.clock.now() + options(call).card_us
    try:
        card = store.give_card(e.id, person, expires, act(call), code=call.flag("code"))
    except VaultError as exc:
        raise Denied(409, str(exc)[:300]) from None
    return {"ok": True, "message": f"« {e.name} » tendue à {person_name(call, person)}.", "ref": f"c{card.id}"}


async def drop_card(call: Call) -> dict[str, Any]:
    """Retirer une carte en cours (``c<n>``) : le propriétaire de l'entrée, ou celle qui l'a reçue."""
    found = REF.fullmatch(str(call.request.path_params["ref"])[:40])
    if found is None or found.group(1) == "e":
        raise missing()
    store, me = vault_of(call), me_key(call)
    number = int(found.group(2))
    mine = {e.id for e in store.entries(me)}
    card = next((c for c in store.cards() if c.id == number and (c.entry in mine or c.person == me)), None)
    if card is None:
        raise missing()
    store.drop_card(card.id, act(call))
    return {"ok": True, "message": "Carte retirée."}


# ── les apps et les services ──


async def drop_link(call: Call) -> dict[str, Any]:
    """Retirer une app ou un service d'une de ses entrées : sa prochaine demande repassera par une carte d'accord."""
    e = owned_entry(call, call.request.path_params["entry"])
    store = vault_of(call)
    link = next((x for x in store.links(e.id) if str(x.id) == str(call.request.path_params["link"])), None)
    if link is None:
        raise missing()
    store.unlink(link.id, act(call))
    return {"ok": True, "message": f"« {link.name} » ne peut plus s'en servir."}


__all__ = ["drop_card", "drop_link", "give_card", "quit_share", "share_category", "share_entry"]
