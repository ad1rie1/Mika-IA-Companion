"""Ses relais (ADR 0392) : ``GET /api/moi/serveurs/relais`` — ceux qu'on lui a donnés, branchés ou non, pour en choisir
un sur une de ses machines (``relais:<n>`` dans les ``routes`` de la machine, ``write.py``).

Rien d'autre ici : un relais se déclare, se règle, se mesure et se retire dans la console, ou par ``mika relais``. Un
relais est à une personne, et rien n'en est partagé : celui d'un autre ne se voit pas.
"""

from __future__ import annotations

from typing import Any

from mika.app.domains.bastion.reach import me_key, store_of
from mika.app.me.api import Call
from mika.app.me.common import millis
from mika.ports.relays import relays_of


async def listing(call: Call) -> dict[str, Any]:
    """``GET …/serveurs/relais`` : ses relais, par nom — s'ils sont branchés (depuis quand), les réseaux où ils se
    trouvent, celles de ses machines qui passent par eux. Jamais une clé."""
    store, me, registry = store_of(call), me_key(call), call.port("bastion_relays")
    machines = store.machines(owner=me)
    items = []
    for relay in store.relays(owner=me):
        since = registry.since(relay.id) if registry is not None else 0
        items.append({"id": relay.id, "key": relay.key, "name": relay.name, "purpose": relay.purpose,
                      "connected": bool(since), "since": millis(since), "seen": millis(relay.seen),
                      "networks": list(relay.networks),
                      "machines": [{"id": m.id, "name": m.name} for m in machines if relay.id in relays_of(m.routes)]})
    return {"items": items}


__all__ = ["listing"]
