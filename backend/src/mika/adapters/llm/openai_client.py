"""Connexion et erreurs de compte communes aux deux API de texte OpenAI."""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any

from mika.adapters.api_endpoint import OPENAI_BASE_URL, api_base
from mika.ports.llm import AccountRefused, OutOfCredit, SignedOut, SpendLimit

try:
    import openai
except ImportError:  # pragma: no cover — extra llm absent
    openai = None


def account_error(status: int | None, body: Any) -> AccountRefused | None:
    if not isinstance(body, Mapping):
        body = {}
    if isinstance(body.get("error"), Mapping):
        body = body["error"]
    code = body.get("code") or body.get("type")
    if status == 401 and (not body.get("code") or code in (
            "invalid_api_key", "authentication_error", "invalid_api_key_error")):
        return SignedOut("Le service refuse la clé d'API.")
    if status == 429:
        if code in ("credit_balance_exhausted", "insufficient_quota", "billing_hard_limit_reached"):
            return OutOfCredit("Le compte n'a plus de crédit disponible.")
        if code in ("organization_spend_limit_exceeded", "project_spend_limit_exceeded",
                    "api_key_spend_limit_exceeded", "organization_usage_limit_exceeded"):
            return SpendLimit("Le plafond de dépense ou d'utilisation est atteint.")
    return None


async def _check_billing(response: Any) -> None:
    """Le SDK décide de reprendre un 429 avant de lever RateLimitError. Ne garder que les reprises utiles."""
    if response.status_code not in (401, 429):
        return
    await response.aread()
    try:
        body = response.json()
    except ValueError:
        return
    if account_error(response.status_code, body):
        response.headers["x-should-retry"] = "false"


def sdk_client(api_key: str, base_url: str, *, transport: Any = None) -> Any:
    if openai is None:
        raise RuntimeError("Le fournisseur OpenAI exige le paquet « openai » (extra « llm »).")
    base_url = api_base(base_url)
    key = api_key.strip()
    if not key and base_url == OPENAI_BASE_URL:
        raise ValueError("Il faut une clé pour l'API OpenAI.")
    # La fiche est la seule source des en-têtes de connexion, y compris derrière un proxy partagé.
    # Le SDK exige une valeur même pour un serveur sans clé. Dans ce cas Authorization est omis sur le fil.
    headers = {line.partition(":")[0].strip(): openai.omit
               for line in os.environ.get("OPENAI_CUSTOM_HEADERS", "").splitlines() if ":" in line}
    headers.update({"OpenAI-Organization": openai.omit, "OpenAI-Project": openai.omit,
                    "Authorization": f"Bearer {key or 'unused'}"})

    async def anonymous(request: Any) -> None:
        request.headers.pop("authorization", None)

    http = openai.DefaultAsyncHttpx2Client(transport=transport, follow_redirects=False,
                                          event_hooks={"response": [_check_billing],
                                                       "request": [] if key else [anonymous]})
    return openai.AsyncOpenAI(api_key=key or "unused", base_url=base_url, default_headers=headers,
                              http_client=http)


class OpenAIClient:
    defers_tools = False

    def __init__(self, api_key: str, model: str, *, base_url: str | None = None, temperature: float | None = None,
                 name: str = "openai", client: Any = None) -> None:
        self.name = name
        self.model = model
        self.temperature = temperature
        self.base_url = api_base(base_url)
        self._own = client is None
        self._client = sdk_client(api_key, self.base_url) if self._own else client

    def client_for(self, priority: int) -> Any:
        if priority == 0 and callable(getattr(self._client, "with_options", None)):
            return self._client.with_options(max_retries=1)
        return self._client

    async def aclose(self) -> None:
        if self._own:
            await self._client.close()


def raise_if_refused(exc: Exception) -> None:
    error = account_error(getattr(exc, "status_code", None), getattr(exc, "body", None))
    if error is not None:
        # Le diagnostic du service peut reprendre une partie de la clé refusée.
        raise error from None


def unsupported(exc: Exception, field: str, *, value: bool = False) -> bool:
    """Un code d'erreur structuré prime sur les mots employés dans le diagnostic."""
    if getattr(exc, "status_code", None) != 400:
        return False
    param, code = getattr(exc, "param", None), getattr(exc, "code", None)
    if param and param != field:
        return False
    if code:
        return (param == field and (code == "unsupported_parameter" or value and code == "unsupported_value"))
    text = str(exc).lower()
    if field not in text or "schema" in text and "invalid" in text:
        return False
    return any(s in text for s in ("unsupported parameter", "not supported", "unknown parameter", "unrecognized",
                                   "unexpected keyword", "extra inputs are not permitted")) or (
        value and "unsupported value" in text)
