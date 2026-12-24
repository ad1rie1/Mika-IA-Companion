"""Le câblage du bastion (ADR 0331–0334, 0310) : sa base, qui est le port ``bastion`` du noyau (``BastionStore`` : les
machines de chacun, leurs sessions et leurs commandes, leurs procédures ; les écrans sous ``bastion/``), le registre
des sessions ouvertes des personnes (``bastion_sessions`` : en mémoire, ``sessions.py`` — le terminal y inscrit les
siennes), ses mains (``bastion_hands`` : ``hands.py``, sur le coffre, câblé avant lui), le registre des terminaux
ouverts (``bastion_terminals`` : ``api/terminal.py`` — ce que le propriétaire, un compte révoqué, un accès tombé ou
l'arrêt du serveur ferment), les relais branchés (``bastion_relays`` : ``relays.py``, et leur porte
``/api/relais``, ``relay_door.py`` — ADR 0392), ce qu'elle demande à un appareil à travers eux
(``bastion_exchanges`` : ``exchanges.py``, ADR 0395), et son entretien (``Upkeep`` : les sessions et les commandes gardées un an, les écrans 90 jours — ou ce
que l'opérateur a réglé, ``options.py::BastionOptions`` —, au démarrage puis toutes les six heures). Le direct écoute
sa base (``w.watched``).

Au démarrage, une session restée ouverte dans la base (le serveur s'est arrêté sans la fermer) se ferme : rien ne la
tient plus, ni une mesure restée en cours. À l'arrêt, les terminaux ouverts se ferment avant ses mains, et les relais
en dernier.

Ses réglages donnent au plugin la liste de départ des commandes sensibles et le réseau local (``inputs``) ; ses
tableaux de droits passent par la porte (``settings.py``). L'oubli d'une personne passe par sa base (le port
``bastion``), puis par ses tableaux (le port ``bastion_tableaux``, qui vient après dans l'ordre des noms : ceux des
machines parties avec elle, et les lignes qui la nomment).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Any

from mika.adapters.bastion.store import BastionStore
from mika.app.domains.bastion.api.terminal import CLOSED_BY_SERVER, Terminals
from mika.app.domains.bastion.exchanges import Exchanges
from mika.app.domains.bastion.hands import Hands
from mika.app.domains.bastion.relay_door import door
from mika.app.domains.bastion.relays import Relays
from mika.app.domains.bastion.sessions import MemorySessions
from mika.app.domains.bastion.settings import BastionSettings
from mika.app.wiring import Wiring
from mika.ports.bastion import BastionError, BastionPort, person_key
from mika.ports.changes import VAULT

log = logging.getLogger("mika.bastion")

NAME = "bastion"
#: ses mains, le registre des sessions ouvertes, celui des terminaux : des ports du noyau (``ports/bastion.py``)
HANDS, SESSIONS, TERMINALS = "bastion_hands", "bastion_sessions", "bastion_terminals"
#: les relais branchés (``ports/relays.py::RelaysPort``, ADR 0392)
RELAYS = "bastion_relays"
#: ce qu'elle demande à un appareil par un relais (``ports/exchanges.py::ExchangesPort``, ADR 0395)
EXCHANGES = "bastion_exchanges"
#: l'oubli dans ses tableaux de droits : un port que le noyau appelle après sa base (l'ordre des noms)
TABLES = "bastion_tableaux"
#: les sessions restées ouvertes qu'on ferme au démarrage, au plus
STALE_MAX = 500
#: l'entretien repasse toutes les six heures (s)
UPKEEP_EVERY_S = 6 * 3600.0


class Upkeep:
    """L'entretien de sa base (les sessions et les commandes d'il y a plus d'un an, les écrans de plus de 90 jours) et
    l'arrêt de ce que ses mains font encore en arrière-plan. Une panne se journalise et n'arrête rien."""

    def __init__(self, store: BastionPort, hands: Hands, terminals: Terminals,
                 settings: BastionSettings | None = None, relays: Relays | None = None) -> None:
        self.store = store
        self.relays = relays
        self.settings = settings
        self.hands = hands
        self.terminals = terminals
        self._task: asyncio.Task[None] | None = None

    def close_stale(self) -> int:
        """Les sessions que la base dit encore ouvertes au démarrage : rien ne les tient plus, elles se ferment."""
        n = 0
        for session in self.store.sessions(opened=True, limit=STALE_MAX):
            try:
                self.store.close_session(session.id, reason=CLOSED_BY_SERVER)
                n += 1
            except BastionError as exc:
                log.warning("bastion : la session %s ne s'est pas fermée : %s", session.id, exc)
        if self.relays is not None:
            self.relays.close_stale()
        return n

    async def _run(self) -> None:
        while True:
            try:
                purged = await asyncio.to_thread(self.purge)
                if purged.sessions or purged.screens:
                    log.info("bastion : %d sessions, %d commandes et %d écrans retirés", purged.sessions,
                             purged.commands, purged.screens)
            except Exception as exc:  # noqa: BLE001 — une base en panne : l'entretien repasse plus tard
                log.warning("bastion : l'entretien a échoué : %r", exc)
            await asyncio.sleep(UPKEEP_EVERY_S)

    def purge(self) -> Any:
        """Ce qui a passé sa garde, retiré : celle que l'opérateur a réglée, sinon celle des ADR."""
        if self.settings is None:
            return self.store.purge()
        options = self.settings.options()
        return self.store.purge(sessions_keep_us=options.sessions_us, screens_keep_us=options.screens_us)

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run(), name="bastion-entretien")

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        await self.terminals.stop()
        await self.hands.stop()
        if self.relays is not None:
            await self.relays.stop()


class TablesForgetting:
    """L'oubli d'une personne dans les tableaux de droits du bastion (``BastionSettings.forget_person``), après celui
    de sa base : le noyau appelle ``forget`` sur chaque port, dans l'ordre des noms."""

    def __init__(self, store: BastionPort, settings: BastionSettings) -> None:
        self.store = store
        self.settings = settings

    async def forget(self, subject: str) -> int:
        key = person_key(subject or "")
        if not key:
            return 0
        before = self.settings.bastion_tables()
        await self.settings.forget_person(key, lambda machine: self.store.machine(machine) is not None)
        return int(before != self.settings.bastion_tables())


def _vault_written(hands: Hands, change: Any) -> None:
    """Une écriture validée du coffre (dans le fil qui l'a faite) : les comptes de ses entrées suivent leur
    identifiant. Une écriture qui ne nomme pas ses entrées n'en change aucun identifiant (une catégorie, un import)."""
    if getattr(change, "topic", "") != VAULT:
        return
    entries = [int(k) for k in getattr(change, "keys", ()) if str(k).isdigit()]
    if entries:
        hands.follow_vault(entries)


def wire(w: Wiring) -> None:
    """Avant le noyau : sa base, le registre des sessions ouvertes, ses mains ; son entretien."""
    store = w.ports[NAME] = BastionStore(w.bases[NAME], recordings=w.data / "bastion", now=w.clock.now)
    w.watched.append(store)  # le direct écoute ses écritures (ADR 0308)
    sessions = w.ports[SESSIONS] = MemorySessions()
    relays = w.ports[RELAYS] = Relays(store, w.clock)
    relays.watch(store)  # une clé retirée ou changée ferme le fil de son relais
    hands = w.ports[HANDS] = Hands(store, w.ports["vault"], sessions, w.clock, her=w.her, relays=relays)
    w.ports[EXCHANGES] = Exchanges(store, w.ports["vault"], hands, relays)
    follow = getattr(w.ports["vault"], "on_change", None)
    if follow is not None:  # un compte reprend l'identifiant de son entrée dès que le coffre l'écrit (ADR 0342)
        follow(lambda change: _vault_written(hands, change))
    terminals = w.ports[TERMINALS] = Terminals()
    terminals.watch(store)  # une écriture sur une machine revérifie ses terminaux ouverts (un partage retiré…)
    w.parts[NAME] = Upkeep(store, hands, terminals, w.settings.of(BastionSettings), relays)
    w.ports[TABLES] = TablesForgetting(store, w.settings.of(BastionSettings))


def inputs(settings: Any) -> dict[str, dict[str, Any]]:
    """Ce que ses réglages donnent aux paramètres du plugin ``bastion`` : la liste de départ des commandes sensibles,
    le réseau local par la route serveur. Aucun secret."""
    options = settings.of(BastionSettings).options()
    return {NAME: {"start": options.start, "local": options.local}}


def bind(w: Wiring) -> None:
    """Une fois le serveur vivant : la porte des relais ; un compte déconnecté de partout, un jeton de téléphone
    révoqué ferment leurs terminaux."""
    w.routes.append(door(w.ports[RELAYS]))
    accounts = w.live.accounts if w.live is not None else None
    if accounts is not None:
        accounts.on_revoke.append(w.ports[TERMINALS].revoked)
        accounts.on_token_revoke.append(w.ports[TERMINALS].token_revoked)


async def start(w: Wiring) -> None:
    stale = w.parts[NAME].close_stale()
    if stale:
        log.info("bastion : %d sessions restées ouvertes, fermées au démarrage", stale)
    w.parts[NAME].start()


async def stop(w: Wiring) -> None:
    await w.parts[NAME].stop()


async def release(w: Wiring) -> None:
    w.ports[NAME].close()
