"""Qui est au bout d'une WebSocket de l'API par personne (ADR 0331) : le terminal des serveurs, la main prise sur un
onglet du navigateur (ADR 0402). La même règle que ses routes, et de quoi la revérifier tant que la connexion vit."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from starlette.websockets import WebSocket

from mika.adapters.web.accounts import CLIENT_MOBILE
from mika.adapters.web.session import SESSION_COOKIE, native_token
from mika.app.me.api import MeApiBase


async def account_of(websocket: WebSocket, api: MeApiBase) -> tuple[Any, int] | None:
    """Le compte d'une connexion et son jeton (0 : une session web) : le jeton d'un téléphone (sans ``Origin``), sinon
    la session d'une origine du client web — un cookie sans ``Origin`` ne vient pas d'un navigateur, il ne vaut
    rien ; ``None`` : personne."""
    token = native_token(websocket.headers)
    if token:
        found = await api.accounts.use_token(token)
        if found is None or api.accounts.token_client(found[1]) != CLIENT_MOBILE:
            return None
        return found
    if websocket.headers.get("origin") is None:
        return None
    account = api.accounts.session(websocket.cookies.get(SESSION_COOKIE))
    return (account, 0) if account is not None else None


@dataclass(frozen=True, slots=True)
class Credential:
    """Ce qui a ouvert une connexion, revérifié tant qu'elle vit : un jeton de téléphone, sinon une session web."""

    account: int
    token_id: int
    token: str = field(repr=False)
    cookie: str = field(repr=False)

    @staticmethod
    def of(websocket: WebSocket, account: Any, token_id: int) -> Credential:
        return Credential(account.id, token_id, native_token(websocket.headers) if token_id else "",
                          "" if token_id else str(websocket.cookies.get(SESSION_COOKIE) or ""))

    def holds(self, accounts: Any) -> bool:
        """Vaut-il encore : son jeton (pas révoqué), sinon sa session web (ni finie ni effacée)."""
        if self.token_id:
            found = accounts.token(self.token)
            return found is not None and found[1] == self.token_id
        account = accounts.session(self.cookie)
        return account is not None and account.id == self.account


__all__ = ["Credential", "account_of"]
