"""Le générateur du coffre : des caractères tirés au hasard, ou une phrase de passe de mots français. Le hasard est
celui du système (``secrets``), jamais un tirage qu'on pourrait rejouer.

Les caractères évitent ceux qu'on confond à la lecture (``l``, ``o``, ``I``, ``O``, ``0``, ``1``) : une valeur
qu'on recopie à la main (le Wi-Fi d'une box) se lit sans doute. Chaque sorte demandée y figure au moins une fois.
"""

from __future__ import annotations

import secrets

from mika.adapters.vault import lists
from mika.ports.vault import (
    CHARACTERS,
    LENGTH_MAX,
    LENGTH_MIN,
    PASSPHRASE,
    WORDS_MAX,
    WORDS_MIN,
    Recipe,
    VaultError,
)

LOWER = "abcdefghijkmnpqrstuvwxyz"
UPPER = "ABCDEFGHJKLMNPQRSTUVWXYZ"
DIGITS = "23456789"
SYMBOLS = "!#$%&*+?@=-_"
#: un séparateur de phrase de passe : trois signes au plus, ni lettre ni chiffre (on lirait un mot de plus)
SEPARATOR_MAX = 3

_RANDOM = secrets.SystemRandom()


def _characters(recipe: Recipe) -> str:
    if not LENGTH_MIN <= recipe.length <= LENGTH_MAX:
        raise VaultError(f"longueur hors des bornes ({LENGTH_MIN} à {LENGTH_MAX})")
    pools = [LOWER] + [p for p, wanted in ((UPPER, recipe.upper), (DIGITS, recipe.digits),
                                           (SYMBOLS, recipe.symbols)) if wanted]
    alphabet = "".join(pools)
    chosen = [secrets.choice(pool) for pool in pools]  # chaque sorte au moins une fois
    chosen += [secrets.choice(alphabet) for _ in range(recipe.length - len(chosen))]
    _RANDOM.shuffle(chosen)
    return "".join(chosen)


def _passphrase(recipe: Recipe) -> str:
    if not WORDS_MIN <= recipe.words <= WORDS_MAX:
        raise VaultError(f"nombre de mots hors des bornes ({WORDS_MIN} à {WORDS_MAX})")
    sep = recipe.separator
    if len(sep) > SEPARATOR_MAX or any(c.isalnum() or c.isspace() for c in sep):
        raise VaultError("séparateur : trois signes au plus, ni lettre, ni chiffre, ni blanc")
    pool = lists.words()
    parts = [secrets.choice(pool) for _ in range(recipe.words)]
    if recipe.upper:
        i = secrets.randbelow(len(parts))
        parts[i] = parts[i].capitalize()
    if recipe.digits:
        parts.append(str(10 + secrets.randbelow(90)))
    return sep.join(parts)


def generate(recipe: Recipe) -> str:
    """Une valeur neuve selon la recette (``VaultError`` hors des bornes)."""
    if recipe.kind == CHARACTERS:
        return _characters(recipe)
    if recipe.kind == PASSPHRASE:
        return _passphrase(recipe)
    raise VaultError(f"générateur inconnu : « {recipe.kind[:20]} »")


__all__ = ["DIGITS", "LOWER", "SYMBOLS", "UPPER", "generate"]
