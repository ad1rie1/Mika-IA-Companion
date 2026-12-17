"""Les refus d'une route, dans la langue des interfaces (ADR 0381).

Un refus sort d'un peu partout — l'API par personne, la connexion, un fichier, une porte — et toujours sous la même
forme : un code d'au moins 400, ``{"error": "…", "fields": {…}}``. Ses mots se traduisent ici, au dernier moment, d'où
qu'ils viennent. Une réponse qui réussit est rendue par qui la compose : lui seul sait quels textes sont du serveur."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send

#: ce qui n'est pas l'écran d'un client : la console reste en français (ADR 0380), le serveur MCP parle à Mika
ELSEWHERE = ("/admin", "/mcp", "/inspecteur")


class SpokenErrors:
    def __init__(self, app: ASGIApp, render: Callable[[Any], Any]) -> None:
        self.app = app
        self.render = render

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or str(scope.get("path", "")).startswith(ELSEWHERE):
            await self.app(scope, receive, send)
            return
        held: Message | None = None
        body = b""

        async def reworded(message: Message) -> None:
            nonlocal held, body
            if message["type"] == "http.response.start":
                if message["status"] >= 400 and _is_json(message):
                    held = message  # le début attend la fin : la longueur du corps change avec ses mots
                    return
            elif held is not None and message["type"] == "http.response.body":
                body += message.get("body", b"")
                if message.get("more_body"):
                    return
                said = self._said(body)
                headers = [(k, v) for k, v in held["headers"] if k.lower() != b"content-length"]
                await send({**held, "headers": [*headers, (b"content-length", str(len(said)).encode())]})
                held = None
                await send({**message, "body": said})
                return
            await send(message)

        await self.app(scope, receive, reworded)

    def _said(self, body: bytes) -> bytes:
        try:
            got = json.loads(body)
        except ValueError:
            return body
        return json.dumps(self.render(got), ensure_ascii=False, separators=(",", ":")).encode()


def _is_json(message: Message) -> bool:
    return any(k.lower() == b"content-type" and v.startswith(b"application/json") for k, v in message["headers"])
