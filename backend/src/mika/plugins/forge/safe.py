"""Ce que lisent les deux décodeurs de ce qu'une app rend — l'enveloppe de ses vues (``envelope.py``) et ses écrans
(``kit.py``, ADR 0322) : un texte qui ne porte aucun caractère de contrôle, une adresse du dehors qu'on peut ouvrir,
et ce qu'un message d'erreur dit d'une valeur non fiable sans jamais en exécuter le code.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

#: une adresse au plus (caractères)
URL_MAX = 2048
#: contrôles C0 (hors tabulation et fins de ligne), DEL, C1, demi-substituts
#: (un substitut isolé ferait échouer l'encodage UTF-8 au rendu)
FORBIDDEN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff]")

_KIND_FR: tuple[tuple[type, str], ...] = (
    (dict, "un objet"), (list, "une liste"), (tuple, "une liste"), (str, "un texte"),
    (bool, "un booléen"), (int, "un entier"), (float, "un nombre"), (type(None), "null"),
)


def kind_of(value: Any) -> str:
    """Le genre d'une valeur, en français (comparaison d'identité : aucun code
    de la valeur n'est exécuté)."""
    t = type(value)
    for known, name in _KIND_FR:
        if t is known:
            return name
    return "une valeur d'un autre type"


def shown(text: str, width: int = 40) -> str:
    """Un texte non fiable, montrable dans un message : court et imprimable."""
    head = "".join(c if c.isprintable() else "?" for c in text[:width])
    return head + ("…" if len(text) > width else "")


def url_problem(text: str) -> str:
    """Ce qui ne va pas dans une adresse ``http(s)://hôte…`` (vide : rien) : ni identifiants, ni espace, ni
    caractère de contrôle ou invisible, ni barre oblique inverse ; jamais ``javascript:``, ``data:``, un chemin
    relatif ou ``//hôte``."""
    if len(text) > URL_MAX:
        return f"adresse de plus de {URL_MAX} caractères"
    if not text.isprintable() or " " in text or "\\" in text:
        return "caractère interdit dans l'adresse"
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        return "adresse illisible"
    if parts.scheme.lower() not in ("http", "https"):
        return "seules les adresses http(s) sont permises"
    if not parts.netloc or not parts.hostname:
        return "adresse sans hôte"
    if "@" in parts.netloc or parts.username is not None or parts.password is not None:
        return "identifiants interdits dans l'adresse"
    if port == 0:
        return "port invalide"
    return ""
