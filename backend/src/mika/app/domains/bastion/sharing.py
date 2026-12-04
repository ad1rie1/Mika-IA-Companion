"""Ce que le bastion partage (ADR 0331, 0310) : une machine — sa part des partages (``app/me/sharing.py``).

Ses partages ne sont pas dans les réglages : sa base les tient (``BastionPort.shares``), avec leurs niveaux à lui —
``connecter`` (s'y connecter sans voir aucun secret) et ``administrer`` (en plus, la régler ; ni les sessions des
autres, ni la décision sur un accord de Mika). Ils se lisent par ses ports (``stored``) ; la ressource d'un partage a la
clé du tableau de droits de la machine (``machine:<id>``, ``contracts/bastion.py``). Seul son propriétaire partage,
comme dans la fiche de la machine (``api/write.py``), par la même écriture du magasin, qui se pousse au direct ; un
partage qui s'en tient à un compte le garde quand son niveau change ; un partage retiré ferme aussitôt les terminaux
qu'il ouvrait (``Terminals.recheck``). La console ne le retire pas par les réglages
(``write`` : aucune) : la fiche de la machine le fait, au nom de l'opérateur (``plugins/bastion/inspect.py``).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from mika.app.domains.bastion.reach import me_key, owned_machine, store_of
from mika.app.domains.domain import SharingPart
from mika.app.me.api import Call, Denied, missing
from mika.app.me.sharing import Shared
from mika.contracts.bastion import machine_resource, resource_of
from mika.ports.bastion import SHARES, BastionError, person_key
from mika.vocab.access import PERSON

#: sa sorte, telle que l'API la dit
KIND = "serveurs"


def stored(port: Callable[[str], Any]) -> list[Shared]:
    """Tous ses partages, tels que sa base les tient : une machine (son nom), son propriétaire, qui la reçoit, à quel
    niveau."""
    store = port("bastion")
    if store is None:
        return []
    names: dict[int, str] = {}
    out: list[Shared] = []
    for s in store.shares():
        if s.machine not in names:
            m = store.machine(s.machine)
            names[s.machine] = m.name if m is not None else str(s.machine)
        out.append(Shared(KIND, machine_resource(s.machine), names[s.machine], PERSON + s.owner, s.person, s.level))
    return out


def every(settings: Any, names: Any = None) -> list[Shared]:
    """Ce que les réglages tiennent de ses partages : rien (sa base les tient, ``stored``)."""
    return []


async def share(call: Call, settings: Any, key: str, person: str, level: str) -> None:
    """Son propriétaire partage une de ses machines (``machine:<id>``), change ce niveau, ou le retire (vide). Un
    partage qui s'en tenait à un compte le garde."""
    number = resource_of(key)
    if number is None:
        raise missing()
    m = owned_machine(call, number)
    store, who = store_of(call), person_key(person)
    found = store.shares(machine=m.id, person=who)
    if not level:
        for s in found:
            store.unshare(s.id)
    else:
        try:
            store.share(m.id, who, level, me_key(call), account=found[0].account if found else 0)
        except BastionError as exc:
            raise Denied(400, str(exc)[:300]) from None
    terminals = call.port("bastion_terminals")
    if terminals is not None:  # ses terminaux ouverts sur cette machine se ferment s'il n'y a plus accès
        await terminals.recheck({m.id})


SHARING = SharingPart(KIND, word="machine", article="la ", every=every, share=share, stored=stored, levels=SHARES,
                      key_limit=40)


__all__ = ["KIND", "SHARING", "every", "share", "stored"]
