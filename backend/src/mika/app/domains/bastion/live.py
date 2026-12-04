"""La part du bastion dans le direct (ADR 0308, 0331, 0310) : ce que sa base et le journal y changent, et qui le voit.

Chaque écriture validée de sa base dit le sujet ``serveurs`` (``BastionStore._changed``) : les machines touchées et les
personnes qui y gagnent ou y perdent un accès. Le journal y ajoute ce qu'elle fait sur une machine : une demande
d'accord proposée, décidée, faite (``effect``), « Accorder 30 min », une procédure mise à son heure, ce qu'elle a fait
(``_bastion``). La trame d'une personne ne nomme que les machines qu'elle voit (``reach.seen_machines`` : les siennes,
celles qu'on lui partage) ; celle que l'écriture concerne et qui ne voit plus une de ces machines (une machine
supprimée, un partage retiré) relit tout le domaine — sans clé. Jamais une commande ni une sortie : des numéros.
"""

from __future__ import annotations

from typing import Any

from mika.app.domains.bastion.reach import me_key, seen_machines
from mika.app.domains.domain import LivePart
from mika.app.me.touches import Touch
from mika.app.me.touches import state_of as _state
from mika.contracts import bastion as bastion_c
from mika.ports.changes import SERVERS, Change

#: à qui va une touche du bastion : à qui voit ses machines (``judge``)
MACHINES = "bastion.machines"


def _machine(machine: int, *people: str) -> list[Touch]:
    return [Touch(SERVERS, MACHINES, keys=(str(machine),) if machine else (), owners=tuple(p for p in people if p))]


def from_change(change: Change) -> list[Touch]:
    """Une écriture de sa base, une fois validée : les machines touchées, et les personnes qu'elle concerne."""
    return [Touch(SERVERS, MACHINES, keys=change.keys, owners=change.accounts)]


def _bastion(e: Any, frame: Any, kernel: Any) -> list[Touch]:
    """Ce que le journal du bastion dit d'une machine : ce qu'elle y a fait, « Accorder 30 min », une procédure mise à
    son heure ou retirée de l'horaire."""
    name, d = e.type.name, e.data
    if name in (bastion_c.ACTED.name, bastion_c.GRANTED.name, bastion_c.SCHEDULED.name):
        return _machine(int(d.machine), str(d.owner))
    return []


def effect(proposal: int, frame: Any, kernel: Any, event: Any = None) -> list[Touch] | None:
    """Un effet du moteur est-il une demande du bastion (une commande, une commande sensible, une procédure proposée) ?
    Ses touches — sa machine, son propriétaire et la personne pour qui elle agit —, ou ``None``."""
    state = _state(frame, bastion_c.OWNER)
    req = state.requests.get(proposal) if state is not None else None
    if req is None:
        return None
    return _machine(req.machine, req.owner, req.person)


def judge(reader: Any, t: Touch) -> tuple[bool, tuple[str, ...]]:
    """Ce qu'elle en voit : les machines touchées qu'elle voit encore ; tout le domaine (sans clé) quand l'écriture la
    concerne et qu'elle ne voit plus une de ces machines, ou qu'elle n'en nomme aucune. Ce qu'elle voit
    (``reach.seen_machines``) se lit une fois par personne et par envoi."""
    seen = reader.once(MACHINES, lambda: seen_machines(reader.call), frozenset())
    concerned = me_key(reader.call) in t.owners
    kept = tuple(k for k in t.keys if k in seen)
    if concerned:
        return True, kept if t.keys and len(kept) == len(t.keys) else ()
    if not t.keys:
        return bool(seen), ()
    return bool(kept), kept


LIVE = LivePart(events={bastion_c.OWNER: _bastion}, changes={SERVERS: from_change}, judge={MACHINES: judge},
                effects=effect)
