"""Les relais branchés maintenant (``ports/relays.py::RelaysPort``, ADR 0392) : un état d'exécution, en mémoire, sur
la base du bastion — et leur porte, ``/api/relais`` (``relay_door.py`` la tient, il inscrit ici chaque relais admis).

- **Un relais, un fil.** Le même qui se branche deux fois (sa clé copiée sur une autre machine, un réseau revenu avant
  que l'ancien fil soit dit mort) : le dernier garde la place, l'autre est fermé (``REPLACED``) et ne se retente pas.
- **Retiré, ou sa clé changée** : son fil se ferme aussitôt (``watch`` écoute la base), et tout ce qui passait par lui.
- **Une mesure** (un ping, un scan) s'inscrit avant de partir et se ferme quoi qu'il arrive : ce qui a répondu, ou
  pourquoi rien. ``begin`` la laisse courir ici ; ``stop`` l'arrête avec le serveur.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from mika.adapters.ssh.relay import RelayBusy, RelayLink, RelayRoute
from mika.kernel.clock import Clock
from mika.ports.bastion import CUT, FAILED, RELAY_AWAY, RELAY_BUSY, TOO_LONG, BastionError
from mika.ports.changes import SERVERS
from mika.ports.relays import MEASURE_S, Measure, MeasureDraft, RelayAway, RelayRows, Seen
from mika.ports.ssh import Route

log = logging.getLogger("mika.bastion")

#: comment le serveur ferme un fil (``services/mika-relaie/link.go`` : les deux premiers et ``INSECURE`` ne se
#: retentent pas) : clé inconnue ou retirée, la même clé branchée ailleurs, http hors du réseau local, l'arrêt
UNKNOWN, REPLACED, INSECURE, GOING = 4401, 4409, 4403, 1001
#: les mesures restées ouvertes qu'on ferme au démarrage, au plus
STALE_MAX = 200


@dataclass(eq=False)
class Branch:
    """Un relais branché : son fil, l'empreinte de la clé qui l'a ouvert, depuis quand, de quoi le fermer."""

    relay: int
    digest: str
    link: RelayLink
    close: Callable[[int], Awaitable[None]]
    since: int = 0

    async def cut(self, code: int) -> None:
        self.link.lost()
        await self.close(code)


class Relays:
    """``ports.relays.RelaysPort``. ``rows`` : la base (``adapters/bastion/relays.py``)."""

    def __init__(self, rows: RelayRows, clock: Clock) -> None:
        self.rows = rows
        self.clock = clock
        self._open: dict[int, Branch] = {}
        self._loop: asyncio.AbstractEventLoop | None = None
        self._tasks: set[asyncio.Task[Any]] = set()
        self._checking = False

    # ── qui est branché ──
    def since(self, relay_id: int) -> int:
        branch = self._open.get(relay_id)
        return branch.since if branch is not None else 0

    def streams(self, relay_id: int) -> int:
        """Combien de connexions passent par lui maintenant."""
        branch = self._open.get(relay_id)
        return branch.link.open_streams if branch is not None else 0

    def _link(self, relay_id: int) -> RelayLink | None:
        branch = self._open.get(relay_id)
        return branch.link if branch is not None else None

    async def join(self, branch: Branch) -> None:
        """Un relais admis prend sa place ; celui qui la tenait cède la sienne."""
        self._loop = asyncio.get_running_loop()
        branch.since = self.clock.now()
        before, self._open[branch.relay] = self._open.get(branch.relay), branch
        if before is not None:
            await before.cut(REPLACED)

    def leave(self, branch: Branch) -> None:
        branch.link.lost()
        if self._open.get(branch.relay) is branch:
            del self._open[branch.relay]
            self.rows.relay_left(branch.relay)

    # ── ce qui le débranche ──
    def watch(self, store: Any) -> None:
        store.on_change(self.changed)

    def changed(self, change: Any) -> None:
        """Une écriture validée de la base (dans le fil qui l'a faite) : une clé retirée ou changée ferme son fil."""
        loop = self._loop
        if loop is None or not self._open or self._checking or getattr(change, "topic", "") != SERVERS:
            return
        self._checking = True
        try:
            loop.call_soon_threadsafe(self._soon)
        except RuntimeError:  # la boucle est fermée : il n'y a plus rien à fermer
            self._checking = False

    def _soon(self) -> None:
        self._checking = False
        self._keep(asyncio.ensure_future(self.recheck()))

    async def recheck(self) -> int:
        """Les fils dont la clé ne vaut plus se ferment ; rend combien. Une base illisible ne ferme personne."""
        n = 0
        for branch in list(self._open.values()):
            try:
                found = self.rows.relay_by_digest(branch.digest)
            except Exception as exc:  # noqa: BLE001 — une base en panne : l'écriture suivante reprendra
                log.warning("relais : la revérification a échoué : %r", exc)
                return n
            if found is None or found.id != branch.relay:
                await branch.cut(UNKNOWN)
                n += 1
        return n

    # ── ce qu'on lui demande ──
    def route(self, relay_id: int) -> Route:
        return RelayRoute(relay_id, lambda: self._link(relay_id))

    def begin(self, draft: MeasureDraft) -> Measure:
        opened = self.rows.open_measure(draft)
        self._keep(asyncio.ensure_future(self._run(opened, draft)))
        return opened

    async def measure(self, draft: MeasureDraft) -> Measure:
        opened = self.rows.open_measure(draft)
        return await self._run(opened, draft)

    async def _run(self, opened: Measure, draft: MeasureDraft) -> Measure:
        seen: tuple[Seen, ...] = ()
        tried, refused = 0, FAILED
        try:
            link = self._link(draft.relay)
            if link is None:
                raise RelayAway("le relais n'est pas branché")
            got = await link.measure(draft.kind, draft.targets, ports=draft.ports, count=draft.count,
                                     timeout_s=MEASURE_S)
            seen, tried, refused = got.seen, got.tried, TOO_LONG if got.why else ""
        except RelayAway:
            refused = RELAY_AWAY
        except RelayBusy:
            refused = RELAY_BUSY
        except asyncio.CancelledError:
            refused = CUT
            raise
        except Exception:  # noqa: BLE001 — rien ne lève (le port le dit) : la panne est journalisée et dite
            log.exception("relais : la mesure %s est tombée en panne", opened.id)
        finally:
            closed = self._closed(opened, seen, tried, refused)
        return closed

    def _closed(self, opened: Measure, seen: tuple[Seen, ...], tried: int, refused: str) -> Measure:
        try:
            return self.rows.close_measure(opened.id, seen=seen, tried=tried, refused=refused)
        except BastionError:  # le relais est parti pendant ce temps, et ses mesures avec
            return Measure(opened.id, opened.relay, opened.kind, opened.who, opened.targets, opened.ports,
                           opened.person, opened.granted_by, opened.grant, opened.started, self.clock.now(), tried,
                           seen, refused or RELAY_AWAY)

    # ── le démarrage et l'arrêt ──
    def close_stale(self) -> int:
        """Les mesures que la base dit encore en cours au démarrage : plus rien ne les tient."""
        stale = self.rows.measures(opened=True, limit=STALE_MAX)
        for measure in stale:
            with contextlib.suppress(BastionError):
                self.rows.close_measure(measure.id, refused=CUT)
        return len(stale)

    def _keep(self, task: asyncio.Task[Any]) -> None:
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def stop(self) -> None:
        """Le serveur s'arrête : les mesures en cours aussi, puis les fils se ferment (les relais se rebranchent)."""
        tasks, self._tasks = list(self._tasks), set()
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        for branch in list(self._open.values()):
            await branch.cut(GOING)


__all__ = ["GOING", "INSECURE", "REPLACED", "UNKNOWN", "Branch", "Relays"]
