"""Le câblage du coffre (ADR 0329, 0310) : sa base, qui est le port ``vault`` du noyau (``VaultStore`` : les entrées
de chacun, scellées par la clé du serveur — la porte des réglages, ``settings.box``), et son entretien (``Upkeep`` :
l'historique plus vieux que ce que les réglages gardent, les cartes échues, retirés au démarrage puis toutes les
heures). Le direct écoute sa base, qui dit ses écritures (``on_change``, ADR 0308).

Ce que ses réglages donnent aux paramètres du plugin (``inputs``) : la durée d'une carte, rien d'autre — aucune entrée,
aucune valeur (ADR 0311). Les catégories d'un coffre neuf (celles des réglages) se posent à sa première ouverture
(``seed`` : l'API par personne l'appelle) ; une entrée que Mika range dans un coffre sans catégorie va hors catégorie,
à « Le connaît ».
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Any

from mika.adapters.vault.config import VaultOptions
from mika.adapters.vault.store import VaultStore
from mika.app.domains.vault.settings import VaultSettings
from mika.app.wiring import Wiring
from mika.ports.vault import Category, VaultError, VaultPort

log = logging.getLogger("mika.vault")

NAME = "vault"
#: l'entretien repasse toutes les heures (s)
UPKEEP_EVERY_S = 3600.0


class Upkeep:
    """L'entretien de sa base : l'historique plus vieux que ce que les réglages gardent part, et les cartes échues —
    au démarrage, puis toutes les heures. Une panne se journalise et n'arrête rien : il repasse à l'heure suivante."""

    def __init__(self, store: VaultPort, settings: VaultSettings) -> None:
        self.store = store
        self.settings = settings
        self._task: asyncio.Task[None] | None = None

    def tidy(self, keep_us: int) -> tuple[int, int]:
        """Un passage : l'historique plus vieux que ``keep_us`` et les cartes échues ; (lignes parties, cartes
        parties)."""
        return self.store.purge_history(keep_us), self.store.purge_cards()

    async def _run(self) -> None:
        while True:
            try:
                # la durée se lit ici, dans la boucle (les réglages) ; la purge se fait à côté
                keep = self.settings.options().history_us
                lines, cards = await asyncio.to_thread(self.tidy, keep)
                if lines or cards:
                    log.info("coffre : %d lignes d'historique et %d cartes échues retirées", lines, cards)
            except Exception as exc:  # noqa: BLE001 — une base en panne : l'entretien repasse à l'heure suivante
                log.warning("coffre : l'entretien a échoué : %r", exc)
            await asyncio.sleep(UPKEEP_EVERY_S)

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run(), name="coffre-entretien")

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task


def seed(store: VaultPort, options: VaultOptions, owner: str) -> list[Category]:
    """Les catégories de départ d'un coffre neuf (celles des réglages, avec le niveau de Mika sur chacune), s'il n'en a
    aucune ; sinon celles qu'il a. Deux ouvertures qui se croisent n'en posent pas deux fois (un nom déjà pris est
    laissé)."""
    if store.categories(owner):
        return store.categories(owner)
    for starter in options.starters:
        try:
            store.add_category(owner, starter.name, icon=starter.icon, color=starter.color, level=starter.level)
        except VaultError:
            continue
    return store.categories(owner)


def wire(w: Wiring) -> None:
    """Avant le noyau : sa base, le port ``vault`` ; son entretien."""
    own = w.settings.of(VaultSettings)
    # le coffre (ADR 0329) : les entrées de chacun, scellées par la clé du serveur (la même porte que les secrets des
    # réglages), hors du journal
    store = w.ports[NAME] = VaultStore(w.bases[NAME], w.settings.box, now=w.clock.now)
    w.parts[NAME] = Upkeep(store, own)
    # le direct (ADR 0308) : sa base prévient de ses écritures validées (le sujet ``coffre``)
    w.watched.append(store)


async def start(w: Wiring) -> None:
    w.parts[NAME].start()


async def stop(w: Wiring) -> None:
    await w.parts[NAME].stop()


async def release(w: Wiring) -> None:
    w.ports[NAME].close()


def inputs(settings: Any) -> dict[str, dict[str, Any]]:
    """Ce que ses réglages donnent aux paramètres du plugin ``vault`` : la durée d'une carte. Aucune entrée, aucune
    valeur (ADR 0311)."""
    return {NAME: {"card_us": settings.of(VaultSettings).options().card_us}}
