"""De quoi brancher un vrai « Mika relaie » (ADR 0392) : l'exécutable de ``services/mika-relaie``, construit une fois
par session de tests, et la vraie porte ``/api/relais`` servie par uvicorn sur la boucle locale."""

from __future__ import annotations

import asyncio
import contextlib
import os
import shutil
import subprocess
from collections.abc import AsyncIterator, Callable
from functools import lru_cache
from pathlib import Path
from typing import Any

import uvicorn
from starlette.applications import Starlette

from mika.app.domains.bastion.relay_door import door
from mika.app.domains.bastion.relays import Relays

SOURCES = Path(__file__).resolve().parents[3] / "services" / "mika-relaie"
GO = shutil.which("go")


@lru_cache(maxsize=1)
def relaie(into: Path) -> Path:
    """L'exécutable, construit pour cette machine (le cache de Go rend la suite rapide)."""
    out = into / "mika-relaie"
    subprocess.run([str(GO), "build", "-o", str(out), "."], cwd=SOURCES, check=True, capture_output=True, timeout=300)
    return out


@contextlib.asynccontextmanager
async def served(relays: Relays) -> AsyncIterator[str]:
    """La porte des relais sur la boucle locale ; rend l'adresse du serveur, puis arrête tout."""
    server = uvicorn.Server(uvicorn.Config(Starlette(routes=[door(relays)]), host="127.0.0.1", port=0,
                                           log_level="error", loop="asyncio", lifespan="off"))
    server.install_signal_handlers = lambda: None  # type: ignore[attr-defined]
    task = asyncio.ensure_future(server.serve())
    try:
        while not server.started:
            await asyncio.sleep(0.01)
        yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    finally:
        await relays.stop()
        server.should_exit = True
        await task


@contextlib.asynccontextmanager
async def running(binary: Path, server: str, key: str, home: Path) -> AsyncIterator[asyncio.subprocess.Process]:
    """Le programme lancé avec cette adresse et cette clé, arrêté au bout."""
    home.mkdir(parents=True, exist_ok=True)
    proc = await asyncio.create_subprocess_exec(
        str(binary), "-config", str(home / "config.json"), server, key, stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        env={**os.environ, "LANG": "fr_FR.UTF-8", "LC_ALL": "fr_FR.UTF-8"})
    try:
        yield proc
    finally:
        if proc.returncode is None:
            proc.terminate()
        await proc.communicate()


async def until(ready: Callable[[], Any], limit_s: float = 15.0) -> Any:
    for _ in range(int(limit_s / 0.02)):
        got = ready()
        if got:
            return got
        await asyncio.sleep(0.02)
    raise AssertionError("ça n'est pas venu à temps")
