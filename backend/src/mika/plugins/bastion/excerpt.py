"""Ce qu'elle lit d'un texte trop long venu d'une machine ou d'un appareil : son début et sa fin."""

from __future__ import annotations

from mika.vocab.phrasebook import phrase


def bounded(text: str, limit: int) -> str:
    """Le début et la fin d'un texte, au plus ``limit`` caractères ; ce qui est coupé est dit."""
    if len(text) <= limit:
        return text
    head, tail = limit // 2, limit - limit // 2
    return text[:head] + "\n" + phrase("bastion.tools.cut", n=len(text) - limit) + "\n" + text[-tail:]


__all__ = ["bounded"]
