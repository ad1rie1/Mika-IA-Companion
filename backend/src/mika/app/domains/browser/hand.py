"""Prendre la main sur un onglet de son navigateur, d'où qu'on soit (ADR 0402) : la WebSocket
``/api/moi/navigateur/main``. La personne y voit l'onglet et y fait ses gestes ; le fil avec l'extension et la règle de
qui tient quoi sont dans ``adapters/browser``. Le contrat de ses trames : ``docs/protocole-moi/navigateur.md``.

- **Qui** : la personne, par sa session et une origine du client web, ou le jeton de son téléphone (``me/sockets.py``),
  jamais en clair sur Internet : l'onglet montre ses comptes, et elle peut y taper un mot de passe. Revérifié toutes les
  ``CHECK_S`` ; déconnectée, elle perd la main.
- **Le sien** : elle ne nomme que des onglets de Mika dans son navigateur à elle.
- **Rien ne se garde ni ne se journalise** de ce qui passe, sauf le fait d'avoir pris la main (audité).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from typing import Any

from starlette.routing import WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

from mika.adapters.browser import INSECURE, SIGNED_OUT, Browsers
from mika.adapters.browser.hand import Hand, events_of
from mika.adapters.web.accounts import CREDENTIAL_CHECK_S
from mika.adapters.web.hub import WS_UNAUTHORIZED
from mika.app.domains.vault.reach import secure_transport
from mika.app.me.api import PREFIX, MeApiBase, me_of
from mika.app.me.sockets import Credential, account_of
from mika.contracts.browser import PORT
from mika.ports.browser import AWAY
from mika.runtime.operations import audit

PATH = "/navigateur/main"
FOREIGN = 1008
#: ce qu'elle a pour dire quel onglet (s) ; une trame, au plus (caractères) ; la session se revérifie tous les tant (s)
OPEN_S, FRAME_MAX, CHECK_S = 10.0, 64 * 1024, CREDENTIAL_CHECK_S
#: où aller dans l'onglet qu'elle tient
WAYS = ("back", "reload")


async def _said(ws: WebSocket) -> dict[str, Any] | None:
    """Ce que dit son écran ; vide : illisible, ignoré ; ``None`` : il est parti."""
    try:
        message = await ws.receive()
    except RuntimeError:
        return None
    if message["type"] == "websocket.disconnect":
        return None
    text = message.get("text")
    try:
        said = json.loads(text) if isinstance(text, str) and len(text) <= FRAME_MAX else None
    except (ValueError, RecursionError):
        said = None
    return said if isinstance(said, dict) else {}


def _number(raw: Any) -> int:
    return raw if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0 else 0


async def _show(ws: WebSocket, hand: Hand) -> None:
    """L'onglet part vers son écran, jusqu'à ce que la main se perde."""
    with contextlib.suppress(WebSocketDisconnect, RuntimeError, OSError):
        async for frame in hand.frames():
            await (ws.send_text(frame) if isinstance(frame, str) else ws.send_bytes(frame))


async def _follow(ws: WebSocket, browsers: Browsers, person: str, hand: Hand) -> None:
    """Ses gestes partent vers l'onglet, jusqu'à ce qu'elle ferme."""
    while (said := await _said(ws)) is not None:
        kind = said.get("type")
        if kind == "hand":
            events = events_of(said.get("events"))
            if events:
                browsers.pass_on(person, hand, {"type": "hand", "tab": _number(said.get("tab")), "events": events})
        elif kind == "seen":
            browsers.pass_on(person, hand, {"type": "seen", "seq": _number(said.get("seq"))})
        elif kind == "go" and said.get("how") in WAYS:
            browsers.pass_on(person, hand, {"type": "go", "how": said["how"]})
        elif kind == "look" and _number(said.get("tab")):
            await browsers.hold(person, hand, _number(said["tab"]))


async def _guard(credential: Credential, accounts: Any, hand: Hand) -> None:
    while credential.holds(accounts):
        await asyncio.sleep(CHECK_S)
    hand.end(SIGNED_OUT)


def route(api: MeApiBase) -> WebSocketRoute:
    async def endpoint(ws: WebSocket) -> None:
        origin = ws.headers.get("origin")
        if origin is not None and origin not in api.origins:
            await ws.close(code=FOREIGN)
            return
        found = await account_of(ws, api)
        await ws.accept()
        if found is None or not secure_transport(ws):
            await ws.close(code=WS_UNAUTHORIZED if found is None else INSECURE)
            return
        account, token_id = found
        person = me_of(api.kernel.mind.frame(), account).person
        browsers, hand = api.kernel.ports.get(PORT), Hand()
        try:
            async with asyncio.timeout(OPEN_S):
                first = await _said(ws)
        except TimeoutError:
            first = {}
        if first is None:
            return
        got = await browsers.hold(person, hand, _number(first.get("tab"))) if browsers is not None else None
        if got is None or not got.ok:
            hand.end(got.why if got is not None else AWAY)
            await _show(ws, hand)
        else:
            await audit(api.kernel, "moi.navigateur_main", by=account.handle, subject_kind="navigateur",
                        subject=person)
            tasks = [asyncio.ensure_future(t) for t in (
                _show(ws, hand), _follow(ws, browsers, person, hand),
                _guard(Credential.of(ws, account, token_id), api.accounts, hand))]
            try:
                await asyncio.wait(tasks[:2], return_when=asyncio.FIRST_COMPLETED)
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                await browsers.release(person, hand)
        with contextlib.suppress(WebSocketDisconnect, RuntimeError, OSError):  # sa fenêtre est souvent déjà fermée
            await ws.close(1000)

    return WebSocketRoute(f"{PREFIX}{PATH}", endpoint)


__all__ = ["CHECK_S", "OPEN_S", "PATH", "route"]
