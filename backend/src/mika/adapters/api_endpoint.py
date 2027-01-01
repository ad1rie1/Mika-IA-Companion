"""Destination commune à la découverte des modèles et aux appels qui utilisent la clé d'une fiche."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

OPENAI_BASE_URL = "https://api.openai.com/v1"
KEY_CHANGED = "Le service ou son adresse a changé. Indique sa clé ou efface l'ancienne."


def api_base(address: str | None) -> str:
    """Vide désigne OpenAI. Une adresse personnalisée doit pouvoir recevoir un chemin d'API."""
    url = (address or "").strip()
    if not url:
        return OPENAI_BASE_URL
    try:
        parts = urlsplit(url)
        if (parts.scheme in ("https", "http") and parts.hostname and parts.port != 0
                and parts.username is None and "?" not in url and "#" not in url
                and "\\" not in url and url.isprintable() and not any(c.isspace() for c in url)):
            return url.rstrip("/")
    except ValueError:
        pass
    raise ValueError("Indique une adresse http(s) complète sans identifiant ni paramètres.")


def key_scope(values: Mapping[str, Any]) -> tuple[str, str]:
    """La clé appartient au service et à sa racine d'API, y compris le chemin d'un proxy partagé."""
    kind = str(values.get("kind") or "transcription")
    if kind == "ollama_cloud":
        url = values.get("host") or "https://ollama.com"
    elif kind in ("openai", "transcription", "openai_compatible", "sdcpp"):
        url = str(values.get("base_url") or "").strip()
        if not url and kind in ("openai", "transcription"):
            url = OPENAI_BASE_URL
    else:
        url = ""
    return kind, str(url).strip().rstrip("/")


def transcription_model(base: str, model: str) -> str:
    return model.strip() or ("gpt-transcribe" if base == OPENAI_BASE_URL else "whisper-1")


def undated(model: str) -> str:
    """Un instantané OpenAI porte la date du modèle à la fin de son nom."""
    return re.sub(r"-20[0-9]{2}-[0-9]{2}-[0-9]{2}$", "", model.strip().lower())
