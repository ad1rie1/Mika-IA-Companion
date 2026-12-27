"""La porte du navigateur (ADR 0402) : la WebSocket ``/api/navigateur``, où l'extension du Chrome d'une personne se
branche d'elle-même. Le protocole est décrit dans ``docs/moteur/navigateur.md`` ; le fil, dans ``adapters/browser``.

- **Sa clé** (``mkn_…``) passe dans le premier message, jamais dans l'adresse : un navigateur ne pose pas d'en-tête sur
  une WebSocket, et aucun journal d'accès ne garde ainsi la clé.
- **Avant d'admettre** : une origine d'extension (aucune page web n'a rien à y faire), https ou le réseau local, ni une
  adresse qui vient d'échouer trop de fois, ni trop d'inconnues à la fois. Un refus accepte d'abord la connexion, pour
  que son code arrive à l'extension.
- Admis, le navigateur prend la place de celui qu'avait la personne (``Browsers.join``) et ses trames passent au fil
  jusqu'à la coupure. Une trame illisible le ferme (``UNREADABLE``).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import Callable
from typing import Any

from starlette.routing import WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

from mika.adapters.browser import INSECURE, UNKNOWN, Branch, BrowserFault, BrowserLink, Browsers, sites_frame
from mika.adapters.web.doors import EXTENSION_ORIGINS
from mika.adapters.web.gate import SlidingWindow, one_line
from mika.app.domains.browser.desk import BrowserDesk
from mika.app.domains.vault.reach import secure_transport
from mika.kernel.language import configured
from mika.ports.browser import Presence

log = logging.getLogger("mika.navigateur")

PATH = "/api/navigateur"
#: une trame illisible, pas présenté à temps, une page web, trop d'échecs ou d'inconnues de cette adresse
UNREADABLE, LATE, FOREIGN, TOO_MANY = 4400, 4408, 1008, 4429
#: au plus tant d'échecs d'une adresse par fenêtre (s)
FAILURES, FAILURES_S = 10, 60.0
#: les connexions pas encore présentées, au plus : d'une adresse, et en tout
UNKNOWN_PER_IP, UNKNOWN_MAX = 3, 16
#: ce qu'il a pour se présenter (s), et ce que pèse sa présentation au plus (caractères)
HELLO_S, HELLO_MAX = 10.0, 64 * 1024


async def _shut(ws: WebSocket, code: int) -> None:
    with contextlib.suppress(WebSocketDisconnect, RuntimeError, OSError):
        if ws.client_state.name == "CONNECTING":
            await ws.accept()
        await ws.close(code=code)


async def _received(ws: WebSocket) -> str | bytes | None:
    """Ce que l'extension envoie : une trame, ou une image (binaire) ; ``None`` : elle est partie."""
    try:
        message = await ws.receive()
    except RuntimeError:  # fermée d'ici pendant qu'on écoutait
        return None
    if message["type"] == "websocket.disconnect":
        return None
    text = message.get("text")
    return str(text) if text is not None else bytes(message.get("bytes") or b"")


def _hello(raw: str | bytes) -> dict[str, Any]:
    try:
        said = json.loads(raw) if isinstance(raw, str) and len(raw) <= HELLO_MAX else None
    except (ValueError, RecursionError):
        said = None
    if not isinstance(said, dict) or said.get("type") != "hello":
        raise BrowserFault("une présentation illisible")
    return said


async def _speak(ws: WebSocket, link: BrowserLink) -> None:
    """Ce que le fil a à dire part dans l'ordre, jusqu'à sa fin."""
    with contextlib.suppress(WebSocketDisconnect, RuntimeError, OSError):
        async for frame in link.frames():
            await ws.send_text(frame)


async def _listen(ws: WebSocket, link: BrowserLink) -> int:
    """Ce que l'extension dit passe au fil ; rend le code de fermeture (0 : elle est partie d'elle-même)."""
    try:
        while (raw := await _received(ws)) is not None:
            link.feed(raw) if isinstance(raw, str) else link.feed_image(raw)
    except BrowserFault as exc:
        log.warning("navigateur : %s", exc)
        return UNREADABLE
    return 0


def door(browsers: Browsers, desk: BrowserDesk, now: Callable[[], int], her: Callable[[], str]) -> WebSocketRoute:
    failures = SlidingWindow(FAILURES, FAILURES_S)
    unknown: dict[str, int] = {}

    def refused(ws: WebSocket, ip: str) -> int:
        """Le code du refus avant toute clé ; 0 : elle peut se présenter."""
        if not (ws.headers.get("origin") or "").startswith(EXTENSION_ORIGINS):
            return FOREIGN
        if failures.blocked(ip) or unknown.get(ip, 0) >= UNKNOWN_PER_IP or sum(unknown.values()) >= UNKNOWN_MAX:
            return TOO_MANY
        return 0 if secure_transport(ws) else INSECURE

    async def introduced(ws: WebSocket, ip: str) -> dict[str, Any] | int | None:
        """Sa présentation ; le code du refus si elle ne se lit pas ou tarde ; ``None`` : elle est partie."""
        unknown[ip] = unknown.get(ip, 0) + 1
        try:
            await ws.accept()
            async with asyncio.timeout(HELLO_S):
                raw = await _received(ws)
            return _hello(raw) if raw is not None else None
        except TimeoutError:
            return LATE
        except BrowserFault:
            return UNREADABLE
        except (WebSocketDisconnect, OSError):
            return None
        finally:
            unknown[ip] -= 1
            if unknown[ip] <= 0:
                del unknown[ip]

    async def endpoint(ws: WebSocket) -> None:
        ip = ws.client.host if ws.client else "?"
        code = refused(ws, ip)
        if code:
            await _shut(ws, code)
            return
        said = await introduced(ws, ip)
        if said is None:
            return
        if isinstance(said, int):
            await _shut(ws, said)
            return
        key = said.get("key")
        person, digest = desk.recognized(key) if isinstance(key, str) else ("", "")
        if not person:
            failures.fail(ip)
            await _shut(ws, UNKNOWN)
            return
        presence = Presence(one_line(str(said.get("version") or ""), 20), one_line(str(said.get("browser") or ""), 40),
                            said.get("paused") is True, now())
        branch = Branch(person, digest, BrowserLink(), lambda code: _shut(ws, code), presence)
        branch.link.say({"type": "welcome", "name": her(), "language": configured(),
                         "sites": sites_frame(browsers.sites(person))})
        await browsers.join(branch)
        speaker = asyncio.ensure_future(_speak(ws, branch.link))
        code = 0
        try:
            code = await _listen(ws, branch.link)
        finally:
            browsers.leave(branch)
            await speaker
            if code:
                await _shut(ws, code)

    return WebSocketRoute(PATH, endpoint)


__all__ = ["FAILURES", "HELLO_S", "PATH", "door"]
