"""Fermer les fournisseurs remplacés sans interrompre les appels encore servis."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable
from typing import Any

log = logging.getLogger("mika.closing")


class Closing:
    def __init__(self) -> None:
        self._tasks: set[asyncio.Task[None]] = set()
        self._pending: list[Any] = []

    @staticmethod
    async def _close(backend: Any) -> None:
        try:
            await backend.aclose()
        except Exception as exc:
            log.warning("Fermeture de %s impossible (%s)", type(backend).__name__, type(exc).__name__)

    def retire(self, backends: Iterable[Any]) -> None:
        self._pending.extend(b for b in backends if callable(getattr(b, "aclose", None)))
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return  # remplacement synchrone avant démarrage, repris au prochain passage ou à l'arrêt
        while self._pending:
            task = loop.create_task(self._close(self._pending.pop()))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def finish(self, backends: Iterable[Any]) -> None:
        self.retire(backends)
        if self._tasks:
            await asyncio.gather(*self._tasks)
