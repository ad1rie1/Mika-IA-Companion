"""Une seule façon de traiter un texte, importable par tous : le replier pour le comparer (ADR 0212), le couper
pour le montrer."""

from __future__ import annotations

import unicodedata


def unaccented(text: str) -> str:
    """Le texte sans ses accents (NFKD, puis sans ses marques combinantes) ; sa casse et ses ligatures restent."""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def fold(text: str) -> str:
    """Ce qu'on compare d'un texte : ni casse ni accents, les ligatures dépliées (« Sœur » → « soeur », NFKD ne les
    décompose pas). Replier ce qui l'est déjà ne change rien. Un texte qu'on garde replié, dans une base, change
    avec cette fonction : la changer, c'est le réécrire aussi."""
    return unaccented(text).casefold().replace("œ", "oe").replace("æ", "ae")


def clipped(text: str, limit: int) -> str:
    """Ce qu'on montre d'un texte en une ligne : ses blancs repliés en une espace ; au-delà de ``limit`` caractères,
    coupé et fini par « … », sans blanc devant, ellipse comprise dans ``limit``."""
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def pages(text: str, size: int) -> list[str]:
    """Un long texte en pages d'au plus ``size`` caractères, coupées sur une fin de ligne (sinon un blanc) quand
    c'est possible ; au moins une page, vide pour un texte vide."""
    out, start = [], 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            cut = max(text.rfind("\n", start + size // 2, end), text.rfind(" ", start + size // 2, end))
            end = cut if cut > start else end
        out.append(text[start:end].strip())
        start = end
    return [p for p in out if p] or [""]
