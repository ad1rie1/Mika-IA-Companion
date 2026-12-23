"""La porte des relais (ADR 0392) : la WebSocket ``/api/relais``, où « Mika relaie » (``services/mika-relaie``) se
branche de lui-même. Le protocole est décrit dans ``docs/moteur/relais.md`` ; le fil, dans ``adapters/ssh/relay.py``.

- **Sa clé** (``mkr_…``) passe dans l'en-tête ``Authorization`` de la demande, jamais dans l'adresse : aucun journal
  d'accès ne la garde. La base n'en connaît que l'empreinte.
- **Avant d'admettre** : aucune origine (une page web n'a rien à y faire), ni http hors du réseau local, ni une adresse
  qui vient d'échouer trop de fois. Un refus accepte d'abord la connexion, pour que son code arrive au programme.
- Il se présente (``hello``) dans les ``HELLO_S`` secondes ; ce qu'il dit de lui se range, puis il prend sa place
  (``Relays.join``) et ses trames passent au fil jusqu'à la coupure. Une trame illisible le ferme (``UNREADABLE``).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from typing import Any

from starlette.routing import WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

from mika.adapters.ssh.relay import RelayFault, RelayLink
from mika.adapters.web.gate import NOTHING, SlidingWindow, presented
from mika.adapters.web.session import bearer
from mika.app.domains.bastion.relays import INSECURE, UNKNOWN, Branch, Relays
from mika.app.domains.vault.reach import secure_transport
from mika.kernel.language import configured
from mika.ports.bastion import BastionError
from mika.ports.relays import KEY_PREFIX, Relay

log = logging.getLogger("mika.bastion")

PATH = "/api/relais"
#: une trame illisible, pas présenté à temps, une page web, trop d'échecs de cette adresse
UNREADABLE, LATE, FOREIGN, TOO_MANY = 4400, 4408, 1008, 4429
#: au plus tant d'échecs d'une adresse par fenêtre (s)
FAILURES, FAILURES_S = 10, 60.0
#: ce qu'il a pour se présenter (s), et ce que pèse sa présentation au plus (caractères)
HELLO_S, HELLO_MAX = 10.0, 8192


async def _shut(ws: WebSocket, code: int) -> None:
    with contextlib.suppress(WebSocketDisconnect, RuntimeError, OSError):
        if ws.client_state.name == "CONNECTING":
            await ws.accept()
        await ws.close(code=code)


async def _hello(ws: WebSocket) -> dict[str, Any]:
    """Sa présentation ; ``RelayFault`` si elle ne se lit pas, ``TimeoutError`` si elle tarde."""
    async with asyncio.timeout(HELLO_S):
        message = await ws.receive()
    if message["type"] == "websocket.disconnect":
        raise WebSocketDisconnect(int(message.get("code") or 1006))
    raw = message.get("text")
    try:
        said = json.loads(raw) if isinstance(raw, str) and len(raw) <= HELLO_MAX else None
    except ValueError:
        said = None
    if not isinstance(said, dict) or said.get("type") != "hello":
        raise RelayFault("une présentation illisible")
    return said


async def _speak(ws: WebSocket, link: RelayLink) -> None:
    """Ce que le fil a à dire part dans l'ordre, jusqu'à sa fin."""
    with contextlib.suppress(WebSocketDisconnect, RuntimeError, OSError):
        async for frame in link.frames():
            await (ws.send_text(frame) if isinstance(frame, str) else ws.send_bytes(frame))


async def _listen(ws: WebSocket, link: RelayLink) -> int:
    """Ce qu'il dit passe au fil ; rend le code de fermeture (0 : il est parti de lui-même)."""
    while True:
        try:
            message = await ws.receive()
        except RuntimeError:  # fermée d'ici pendant qu'on écoutait
            return 0
        if message["type"] == "websocket.disconnect":
            return 0
        frame = message.get("text") if message.get("text") is not None else message.get("bytes")
        try:
            link.feed(frame if frame is not None else b"")
        except RelayFault as exc:
            log.warning("relais : %s", exc)
            return UNREADABLE


def door(relays: Relays) -> WebSocketRoute:
    failures = SlidingWindow(FAILURES, FAILURES_S)

    async def admitted(ws: WebSocket) -> tuple[Relay, str] | int:
        """Le relais dont c'est la clé, et l'empreinte de celle-ci ; sinon le code du refus."""
        ip = ws.client.host if ws.client else "?"
        if ws.headers.get("origin") is not None:
            return FOREIGN
        if failures.blocked(ip):
            return TOO_MANY
        if not secure_transport(ws):
            return INSECURE
        digest = presented(bearer(ws.headers.get("authorization")), KEY_PREFIX)
        relay = relays.rows.relay_by_digest(digest) if digest != NOTHING else None
        if relay is None:
            failures.fail(ip)
            return UNKNOWN
        return relay, digest

    async def endpoint(ws: WebSocket) -> None:
        found = await admitted(ws)
        if isinstance(found, int):
            await _shut(ws, found)
            return
        relay, digest = found
        await ws.accept()
        try:
            said = await _hello(ws)
            networks = said.get("networks")
            relay = relays.rows.relay_said(
                relay.id, hostname=str(said.get("hostname") or ""), system=str(said.get("system") or ""),
                version=str(said.get("version") or ""), address=ws.client.host if ws.client else "",
                networks=[str(n) for n in networks] if isinstance(networks, list) else ())
        except WebSocketDisconnect:
            return
        except TimeoutError:
            await _shut(ws, LATE)
            return
        except RelayFault:
            await _shut(ws, UNREADABLE)
            return
        except BastionError:  # retiré pendant qu'il se présentait
            await _shut(ws, UNKNOWN)
            return
        branch = Branch(relay.id, digest, RelayLink(), lambda code: _shut(ws, code))
        await relays.join(branch)
        branch.link.say({"type": "welcome", "name": relay.name, "language": configured()})
        speaker = asyncio.ensure_future(_speak(ws, branch.link))
        code = 0
        try:
            code = await _listen(ws, branch.link)
        finally:
            relays.leave(branch)
            await speaker
            if code:
                await _shut(ws, code)

    return WebSocketRoute(PATH, endpoint)


__all__ = ["FAILURES", "HELLO_S", "PATH", "door"]
