"""Le registre des sessions ouvertes des personnes (``ports/bastion.py::OpenSessions``, ADR 0333) : un état
d'exécution, en mémoire, perdu à l'arrêt comme les connexions qu'il tient.

- **Qui l'écrit** : le terminal (lot C) y inscrit chaque session qu'il ouvre (``hold`` : la ligne de la base, la
  connexion, le panneau « Mika » de l'écran) et l'en retire à sa fermeture (``release``) ; le bouton « Couper Mika »
  appelle ``cut``.
- **Ce qu'elle y fait** (``lend``) : un travail sur la connexion de la personne — son propre canal, à côté du shell,
  jamais dedans. Une session coupée ou fermée en route l'interrompt (``SessionCut``) ; une session qui n'est plus là,
  ou coupée, ne prête rien.
- **Le panneau** (``tell``) : ce qu'elle lance s'y affiche ; **l'écran** (``mark``) : un repère « Mika (rebond) » dans
  l'enregistrement de la session de la personne. Un panneau ou un écran qui casse ne fait pas tomber son travail.
- **Le shell de la personne** (ADR 0343) : ``screen`` lit son écran tel que le terminal le montre ; ``type`` y tape une
  commande par le terminal (``typist``), comme un travail prêté — « Couper Mika » ou la fermeture l'interrompent.
  « Tout accepter » (``trust``) se règle par session, faux à chaque ouverture.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, TypeVar

from mika.ports.bastion import CUT, Held, PanelLine, Screen, Session, SessionCut, Typed

log = logging.getLogger("mika.bastion")

T = TypeVar("T")


@dataclass(slots=True)
class _Slot:
    held: Held
    connection: Any
    panel: Callable[[PanelLine], None] | None = None
    marker: Callable[[str], None] | None = None
    tasks: set[asyncio.Task[Any]] = field(default_factory=set)
    screen: Callable[[int], Screen] | None = None
    typist: Callable[..., Awaitable[Typed]] | None = None


class MemorySessions:
    """``ports.bastion.OpenSessions`` en mémoire (le module le dit)."""

    def __init__(self) -> None:
        self._slots: dict[int, _Slot] = {}

    def hold(self, session: Session, connection: Any, *,
             panel: Callable[[PanelLine], None] | None = None, marker: Callable[[str], None] | None = None,
             since: int = 0, screen: Callable[[int], Screen] | None = None,
             typist: Callable[..., Awaitable[Typed]] | None = None) -> Held:
        held = Held(session=session.id, machine=session.machine, who=session.who, account=session.account,
                    user=session.user, route=session.route, since=since or session.started)
        old = self._slots.get(session.id)
        if old is not None:  # retenue deux fois : la nouvelle connexion remplace l'ancienne, « Couper » tient toujours
            self._stop(old)
            held = replace(held, cut=old.held.cut, cut_by=old.held.cut_by, trust=old.held.trust)
        self._slots[session.id] = _Slot(held, connection, panel, marker, screen=screen, typist=typist)
        return held

    def release(self, session_id: int) -> bool:
        slot = self._slots.pop(session_id, None)
        if slot is None:
            return False
        self._stop(slot)
        return True

    def cut(self, session_id: int, by: str, *, on: bool = True) -> Held | None:
        slot = self._slots.get(session_id)
        if slot is None:
            return None
        # couper, puis rendre la main : de nouveau « Un par un » (ADR 0343), jamais un « Tout accepter » oublié
        slot.held = replace(slot.held, cut=on, cut_by=by if on else "", trust=False)
        if on:
            self._stop(slot)
        return slot.held

    def held(self, *, machine: int | None = None, who: str | None = None) -> list[Held]:
        out = [s.held for s in self._slots.values()
               if (machine is None or s.held.machine == machine) and (who is None or s.held.who == who)]
        return sorted(out, key=lambda h: (h.since, h.session))

    def get(self, session_id: int) -> Held | None:
        slot = self._slots.get(session_id)
        return slot.held if slot is not None else None

    def trust(self, session_id: int, on: bool) -> Held | None:
        slot = self._slots.get(session_id)
        if slot is None:
            return None
        slot.held = replace(slot.held, trust=bool(on))
        return slot.held

    def screen(self, session_id: int, lines: int) -> Screen | None:
        slot = self._slots.get(session_id)
        if slot is None or slot.held.cut or slot.screen is None:
            return None
        try:
            return slot.screen(lines)
        except Exception as exc:  # noqa: BLE001 — un écran illisible ne fait pas tomber son outil : rien à lire
            log.warning("bastion : l'écran de la session %s ne s'est pas lu : %r", session_id, exc)
            return None

    async def type(self, session_id: int, command: str, timeout_s: float, *, proposal: int = 0, grant: str = "",
                   granted_by: str = "", sensitive: Sequence[str] = (),
                   check: Callable[[], str] | None = None) -> Typed:
        slot = self._slots.get(session_id)
        if slot is None or slot.held.cut or slot.typist is None:
            return Typed(refused=CUT)
        typist = slot.typist
        #: ce que le dactylo a fait partir (la commande rangée, l'écran jusque-là) : coupée ensuite, elle le sait
        gone: list[tuple[int, str]] = []

        async def work(_connection: Any) -> Typed:
            return await typist(command, timeout_s, proposal=proposal, grant=grant, granted_by=granted_by,
                                sensitive=tuple(sensitive), check=check,
                                sent=lambda n, output: gone.append((n, output)))

        try:
            return await self.lend(session_id, work)
        except SessionCut:
            if gone:  # partie avant la coupure : elle tourne peut-être, sa suite ne se lira pas
                n, output = gone[-1]
                return Typed(command=n, output=output, running=True, lost=True)
            return Typed(refused=CUT)

    async def lend(self, session_id: int, work: Callable[[Any], Awaitable[T]]) -> T:
        slot = self._slots.get(session_id)
        if slot is None or slot.held.cut:
            raise SessionCut("cette session n'est plus ouverte pour elle")
        task: asyncio.Task[T] = asyncio.ensure_future(work(slot.connection))
        slot.tasks.add(task)
        try:
            return await task
        except asyncio.CancelledError:
            me = asyncio.current_task()
            if me is not None and me.cancelling():  # c'est elle qu'on arrête (le serveur s'arrête) : ça remonte
                raise
            raise SessionCut("la session a été coupée ou fermée en route") from None
        finally:
            slot.tasks.discard(task)

    def tell(self, line: PanelLine) -> None:
        slot = self._slots.get(line.session)
        if slot is None or slot.panel is None:
            return
        try:
            slot.panel(line)
        except Exception as exc:  # noqa: BLE001 — un panneau qui casse ne fait pas tomber son travail
            log.warning("bastion : le panneau de la session %s n'a pas pris une ligne : %r", line.session, exc)

    def mark(self, session_id: int, label: str) -> None:
        slot = self._slots.get(session_id)
        if slot is None or slot.marker is None:
            return
        try:
            slot.marker(label)
        except Exception as exc:  # noqa: BLE001 — un écran qui casse ne fait pas tomber son travail
            log.warning("bastion : l'écran de la session %s n'a pas pris un repère : %r", session_id, exc)

    @staticmethod
    def _stop(slot: _Slot) -> None:
        for task in list(slot.tasks):
            task.cancel()


__all__ = ["MemorySessions"]
