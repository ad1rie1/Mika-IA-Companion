"""Des nombres dits au modèle, dans la langue de l'installation (ADR 0381) : « 1,5 Mo » et « 3 fichiers », “1.5 MB” et
“3 files”. La console, qui reste en français, garde les siens (``kernel.inspect`` : ``size_fr``, ``num_fr``,
``plural``), dont ceux-ci partent."""

from __future__ import annotations

import math

from mika.kernel.inspect import num_fr, plural, size_fr
from mika.kernel.language import english

_UNITS = ("bytes", "KB", "MB", "GB", "TB")


def figure(value: float, digits: int = 1) -> str:
    """« 1 200 », « 12,3 » ; “1,200”, “12.3”. Les zéros de la fin se taisent."""
    if not english():
        return num_fr(value, digits)
    text = f"{value:,.{digits}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def size_text(octets: float) -> str:
    """« 512 o », « 1,5 Ko », « 12,3 Mo » ; “512 bytes”, “1.5 KB”, “12.3 MB”. En base 1024."""
    if not english():
        return size_fr(octets)
    value, unit = float(octets), 0
    while abs(value) >= 1024 and unit < len(_UNITS) - 1:
        value, unit = value / 1024, unit + 1
    return f"{figure(value)} {_UNITS[unit] if unit or not math.isclose(value, 1) else 'byte'}"


def counted(n: int, french: tuple[str, str], in_english: tuple[str, str]) -> str:
    """Un compte et son nom accordé : ``counted(n, ("ligne", "lignes"), ("line", "lines"))``. En français zéro est un
    singulier, en anglais un pluriel."""
    if not english():
        return plural(n, *french)
    return f"{n:,} {in_english[0] if abs(n) == 1 else in_english[1]}"
