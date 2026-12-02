"""La force d'une valeur, estimée sur place, sans dépendance : faible, moyenne, forte (``ports.vault.STRENGTHS``).

L'estimation compte ce qu'un attaquant devrait deviner, en bits :

- une valeur qui est un mot de passe courant (``data/courants.txt``), ou qui n'en diffère que par des chiffres ou des
  signes autour, ou par des chiffres à la place de lettres (``p4ssw0rd``), est faible d'emblée ;
- sinon elle se lit morceau par morceau (des lettres, des chiffres, des signes) : un morceau **reconnu** coûte ce
  qu'il coûte à deviner — un mot de la liste des phrases de passe ou un mot courant (le log₂ de la liste), une suite
  de lettres qui se prononce comme un mot (environ 17 bits, plus pour un long), une année, une répétition
  (``aaaa``), une suite (``1234``, ``abcd``, ``azerty``) — et un séparateur redit ne compte qu'une fois ;
- un morceau qu'on ne reconnaît pas compte comme des caractères tirés au hasard parmi toutes les sortes que la valeur
  emploie.

Moins de ``WEAK_BITS`` : faible ; moins de ``STRONG_BITS`` : moyenne ; au-delà : forte.
"""

from __future__ import annotations

import math
import re
import string

from mika.adapters.vault import lists
from mika.ports.vault import MEDIUM, STRONG, WEAK

WEAK_BITS = 40.0
STRONG_BITS = 64.0
#: une suite de lettres qui se prononce : un mot qu'on ne connaît pas (environ 100 000 possibles)
WORDLIKE_BITS = math.log2(100_000)
#: une année (de 1900 à 2099)
YEAR_BITS = math.log2(200)
#: les rangées d'un clavier, lues dans un sens ou dans l'autre
ROWS = ("azertyuiop", "qsdfghjklm", "wxcvbn", "qwertyuiop", "asdfghjkl", "zxcvbnm", "abcdefghijklmnopqrstuvwxyz",
        "0123456789")
_LEET = str.maketrans({"@": "a", "4": "a", "0": "o", "1": "i", "!": "i", "3": "e", "$": "s", "5": "s", "7": "t",
                       "+": "t", "8": "b"})
_TOKENS = re.compile(r"[^\W\d_]+|\d+|[\W_]+")
_VOWELS = set("aeiouy")


def _pool(value: str) -> int:
    size = 0
    size += 26 if any(c.islower() for c in value) else 0
    size += 26 if any(c.isupper() for c in value) else 0
    size += 10 if any(c.isdigit() for c in value) else 0
    size += 33 if any(c in string.punctuation or c.isspace() for c in value) else 0
    size += 100 if any(not c.isascii() for c in value) else 0
    return max(size, 10)


def is_common(value: str) -> bool:
    """Un mot de passe courant, à des chiffres ou des signes près autour, ou écrit avec des chiffres à la place de
    lettres."""
    junk = string.digits + string.punctuation + " "
    seen = {value.lower()}
    seen |= {v.strip(junk) for v in seen}
    seen |= {v.translate(_LEET) for v in seen}
    seen |= {v.strip(junk) for v in seen}
    found = lists.common()
    return any(v in found for v in seen if v)


def _run(token: str) -> bool:
    """Une répétition (``aaaa``, ``1111``) ou une suite (``abcd``, ``4321``, ``azerty``) de trois au moins."""
    low = token.lower()
    if len(low) < 3:
        return False
    if len(set(low)) == 1:
        return True
    return any(low in row or low in row[::-1] for row in ROWS)


def _wordlike(low: str) -> bool:
    """Une suite de lettres qui se prononce : des voyelles en proportion, pas de longue suite de consonnes."""
    if len(low) < 5:
        return False
    vowels = sum(c in _VOWELS for c in low) / len(low)
    longest = max((len(m) for m in re.findall(r"[^aeiouy]+", low)), default=0)
    return 0.25 <= vowels <= 0.75 and longest <= 4


def _letters(token: str, pool_bits: float) -> float:
    low = token.lower()
    caps = 0.0 if token.islower() else 1.0 if token[0].isupper() and token[1:].islower() else None
    if caps is None:  # des majuscules au milieu : rien de reconnu
        return len(token) * pool_bits
    if low in lists.common() or low in lists.word_set():
        return math.log2(len(lists.word_set())) + caps
    if _run(low):
        return math.log2(26) + math.log2(len(low)) + caps
    if _wordlike(low):
        return min(len(token) * pool_bits, WORDLIKE_BITS * max(1.0, len(low) / 8)) + caps
    return len(token) * pool_bits


def bits(value: str) -> float:
    """Ce qu'il faudrait deviner, en bits (une estimation)."""
    if not value:
        return 0.0
    if is_common(value):
        return min(10.0, len(value) * 1.0)
    pool_bits = math.log2(_pool(value))
    total = 0.0
    separators: set[str] = set()
    for token in _TOKENS.findall(value):
        if token[0].isdigit():
            if len(token) == 4 and token[:2] in ("19", "20"):
                total += YEAR_BITS
            elif _run(token):
                total += math.log2(10) + math.log2(len(token))
            else:
                total += len(token) * pool_bits
        elif not token[0].isalpha():
            if token in separators:
                continue  # un séparateur redit ne dit rien de plus
            separators.add(token)
            total += math.log2(33) + (math.log2(len(token)) if len(set(token)) == 1 else (len(token) - 1) * pool_bits)
        else:
            total += _letters(token, pool_bits)
    return total


def strength(value: str) -> str:
    """Faible, moyenne ou forte ; vide pour une valeur vide."""
    if not value:
        return ""
    found = bits(value)
    return WEAK if found < WEAK_BITS else MEDIUM if found < STRONG_BITS else STRONG


__all__ = ["STRONG_BITS", "WEAK_BITS", "bits", "is_common", "strength"]
