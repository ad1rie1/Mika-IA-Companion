"""Les écrits accessibles à l’atelier et les preuves d’une différence à la relecture (ADR 0436)."""

from __future__ import annotations

import unicodedata
from difflib import SequenceMatcher
from itertools import pairwise

from mika.contracts import self_ as c
from mika.kernel.language import quoted
from mika.kernel.prompt import neutral
from mika.vocab.phrasebook import phrase
from mika.vocab.words import same_words

type Span = tuple[int, int]


def pieces(options: tuple[c.Writing, ...], texts: dict[str, str]) -> list[str]:
    """Les textes privés d’une création incluent le programme et sa sortie."""
    return [texts[ref] for w in options for ref in (w.ref, w.program) if ref]


def menu(a: c.AspirationRef, texts: dict[str, str]) -> tuple[tuple[c.Writing, ...], list[str]]:
    """Numéros locaux au premier appel. Un témoin recopié à l’identique n’occupe qu’une place."""
    available = {}
    for w in a.writings:
        available.setdefault(texts[w.ref], w)
    lines = []
    for i, (text, w) in enumerate(available.items(), 1):
        shown = quoted(neutral(text))
        if w.program:
            code = quoted(neutral(texts[w.program]))
            if w == a.kept:
                lines.append(phrase("self.experiment.kept_program", index=i, version=w.version, text=code))
            else:
                lines.append(phrase("self.experiment.program", index=i, version=w.version, text=code))
        elif w == a.kept:
            lines.append(phrase("self.experiment.kept", index=i, version=w.version, text=shown))
        else:
            lines.append(phrase("self.experiment.writing", index=i, version=w.version, text=shown))
    return tuple(available.values()), lines


def drawing(text: str) -> bool:
    """Un dessin peut varier par ses lignes, ses symboles ou les intervalles entre ses marques."""
    rows = {line.rstrip() for line in text.splitlines() if line.strip()}
    marks = [i for i, ch in enumerate(text) if unicodedata.category(ch)[0] in "PS"]
    if len(rows) > 1:
        return bool(marks)
    if any(ch.isalnum() for ch in text):
        return False
    shapes = {text[i] for i in marks}
    if len(shapes) > 1 and any(unicodedata.category(ch).startswith("S") for ch in shapes):
        return True
    return len({b - a for a, b in pairwise(marks)}) > 1


def equivalent(x: str, y: str) -> bool:
    """Pour un plan ou un texte composé, les lignes, les alignements et les symboles portent du sens."""
    if neutral(x) == neutral(y):
        return True
    if not same_words(x, y):
        return False
    if drawing(x) or drawing(y) or any(ch == "\n" or unicodedata.category(ch).startswith("S") for ch in x + y):
        return x.casefold() == y.casefold()
    return True


def _unique(piece: str, quote: str) -> Span | None:
    start = piece.find(quote)
    if start < 0 or start != piece.rfind(quote) or not (any(ch.isalnum() for ch in quote) or drawing(quote)):
        return None
    return start, start + len(quote)


def _distinct(piece: str, other: str, span: Span) -> bool:
    # Du côté court, le seul indice d'un ajout au bord est la limite d'origine.
    return (piece[slice(*span)] not in other or other.startswith(piece) and span[1] == len(piece)
            or other.endswith(piece) and span[0] == 0)


def _shown_evidence(x: str, y: str, first: str, second: str) -> tuple[Span, Span] | None:
    """Deux passages propres à leur version, ou deux passages qui ont échangé leurs places."""
    first, second = first.strip(), second.strip()
    left, right = _unique(x, first), _unique(y, second)
    if not left or not right:
        return None
    if _distinct(x, y, left) and _distinct(y, x, right):
        return left, right
    # Une inversion est vérifiable sans mot nouveau. On exige quatre positions uniques, sans chevauchement.
    first_in_y, second_in_x = _unique(y, first), _unique(x, second)
    if first_in_y and second_in_x and (
            left[1] <= second_in_x[0] and right[1] <= first_in_y[0]
            or second_in_x[1] <= left[0] and first_in_y[1] <= right[0]):
        return left, right
    return None


def _original(piece: str, shown: str, span: Span) -> Span | None:
    """Retrouver les bornes exactes dans la pièce quand la citation a resserré un trait de dessin."""
    if piece == shown:
        return span
    bounds = {}
    for kind, a, b, i, j in SequenceMatcher(None, piece, shown, autojunk=False).get_opcodes():
        bounds[i], bounds[j] = a, b
        if kind == "equal":
            for k in span:
                if i < k < j:
                    bounds[k] = a + k - i
    left, right = span
    if left not in bounds or right not in bounds:
        return None
    original = bounds[left], bounds[right]
    if neutral(piece[slice(*original)]) != shown[left:right]:
        return None
    return original


def evidence(x: str, y: str, first: str, second: str) -> tuple[Span, Span] | None:
    """Seul compte ce que Mika a pu voir. Les positions conservées désignent les originaux effaçables."""
    a, b = neutral(x), neutral(y)
    if a == b or not (spans := _shown_evidence(a, b, first, second)):
        return None
    left, right = _original(x, a, spans[0]), _original(y, b, spans[1])
    return (left, right) if left and right else None
