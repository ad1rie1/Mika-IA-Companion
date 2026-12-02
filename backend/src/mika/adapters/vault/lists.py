"""Les listes du coffre, rangées en fichiers de données à côté (``data/``), lues une fois : les mots des phrases de
passe (``mots.txt``), des mots de passe courants (``courants.txt``), des domaines qui proposent un code 2FA
(``deux_facteurs.txt``). Une ligne vide ou qui commence par ``#`` ne compte pas."""

from __future__ import annotations

import functools
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"


def _read(name: str) -> tuple[str, ...]:
    lines = (line.strip() for line in (DATA / name).read_text(encoding="utf-8").splitlines())
    return tuple(dict.fromkeys(line for line in lines if line and not line.startswith("#")))


@functools.cache
def words() -> tuple[str, ...]:
    """Les mots des phrases de passe."""
    return _read("mots.txt")


@functools.cache
def word_set() -> frozenset[str]:
    """Les mêmes, pour savoir si un mot en est."""
    return frozenset(words())


@functools.cache
def common() -> frozenset[str]:
    """Des mots de passe parmi les plus courants, en minuscules."""
    return frozenset(_read("courants.txt"))


@functools.cache
def two_factor() -> tuple[str, ...]:
    """Des domaines qui proposent un code 2FA."""
    return _read("deux_facteurs.txt")


__all__ = ["DATA", "common", "two_factor", "word_set", "words"]
