"""Lire et retoucher un fichier texte comme le font ses outils de fichiers (ADR 0344).

Une seule forme pour ses jumeaux — la Forge, l'atelier d'un projet, et ceux qui gagnent ces gestes : un fichier se lit
par lignes numérotées (``numbered``, ``read_lines`` avec son en-tête), à partir d'une ligne et pour un nombre de
lignes ; il se retouche par une liste de fragments exacts (``Edit``, ``apply_edits``), appliqués tous ou aucun ; ce qui a changé se montre avec un peu
autour (``spans_in``, ``around``). Rien ici ne lit ni n'écrit un fichier : chaque outil le fait chez lui.
"""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel, Field

from mika.vocab.phrasebook import phrase

#: ce qu'une lecture montre au plus quand elle ne dit pas combien (lignes)
READ_LINES = 2000
#: ce que prennent, dans la place d'une lecture, l'en-tête (outre le chemin) et le numéro d'une ligne
HEADER_ROOM, NUMBER_ROOM = 60, 8
#: une retouche : combien de fragments au plus, et la taille d'un fragment
EDITS_MAX, FRAGMENT_MAX = 20, 100_000
#: à quelles lignes un fragment trouvé plusieurs fois se dit, au plus
LINES_SAID = 12


class Edit(BaseModel):
    """Un fragment exact à remplacer (comme l'outil Edit de Claude Code)."""

    old_string: str = Field(min_length=1, max_length=FRAGMENT_MAX, description=phrase("textedit.old"))
    new_string: str = Field(max_length=FRAGMENT_MAX, description=phrase("textedit.new"))
    replace_all: bool = Field(default=False, description=phrase("textedit.all"))


def numbered(text: str, offset: int = 1, limit: int = 0) -> tuple[str, int]:
    """Les lignes d'un texte, numérotées comme ``cat -n`` (le numéro, une tabulation, la ligne), à partir de
    ``offset`` et pour ``limit`` lignes (``READ_LINES`` sans limite dite) ; rend (texte, nombre total de lignes)."""
    lines = text.splitlines()
    shown = lines[offset - 1: offset - 1 + (limit or READ_LINES)]
    return "\n".join(f"{offset + i:>6}\t{line}" for i, line in enumerate(shown)), len(lines)


def last_line(offset: int, limit: int, total: int) -> int:
    """La dernière ligne qu'une lecture par ``numbered`` montre."""
    return min(total, offset - 1 + (limit or READ_LINES))


def read_lines(path: str, text: str, offset: int, limit: int, room: int = 0) -> str:
    """Un fichier lu par lignes : ses lignes numérotées, de ``offset`` pour ``limit`` lignes, sous un en-tête qui dit
    la plage lue et le total — de quoi lire la suite d'un gros fichier sans le relire. ``room`` : au plus tant de
    caractères en tout, en lignes entières (une au moins) ; l'en-tête dit alors où la lecture s'arrête."""
    lines = text.splitlines()
    total = len(lines)
    if not total:
        return phrase("textedit.read_empty", path=path)
    if offset > total:
        return phrase("textedit.read_past", path=path, total=total)
    count = last_line(offset, limit, total) - offset + 1
    if room:
        left = room - len(path) - HEADER_ROOM
        fit = 0
        for line in lines[offset - 1: offset - 1 + count]:
            left -= len(line) + NUMBER_ROOM
            if fit and left < 0:
                break
            fit += 1
        count = fit
    body, _ = numbered(text, offset, count)
    return phrase("textedit.read_range", path=path, first=offset, last=offset + count - 1, total=total) + "\n" + body


def apply_edits(text: str, edits: Sequence[Edit], reread: str) -> tuple[str, str]:
    """Remplacer des fragments exacts, l'un après l'autre : rend (le nouveau texte, un problème en français — vide :
    tout s'applique). Un fragment introuvable, ou trouvé plusieurs fois sans ``replace_all``, arrête tout : le texte
    rendu est alors celui d'avant, intact. ``reread`` : l'outil qui relit le fichier, que le refus nomme."""
    original = text
    for n, e in enumerate(edits, start=1):
        if e.old_string == e.new_string:
            return original, phrase("textedit.identical", n=n)
        count = text.count(e.old_string)
        if count == 0:
            start = e.old_string.strip().splitlines()[0][:80] if e.old_string.strip() else repr(e.old_string[:40])
            return original, phrase("textedit.missing", n=n, start=start, read=reread)
        if count > 1 and not e.replace_all:
            at, lines = 0, []
            for _ in range(min(count, LINES_SAID)):
                at = text.index(e.old_string, at)
                lines.append(text.count("\n", 0, at) + 1)
                at += len(e.old_string)
            return original, phrase("textedit.many", n=n, count=count, lines=", ".join(map(str, lines)))
        text = text.replace(e.old_string, e.new_string, -1 if e.replace_all else 1)
    return text, ""


def edited(data: bytes, edits: Sequence[Edit], reread: str, path: str) -> tuple[str, str, str]:
    """Un fichier retouché par fragments, depuis ses octets : (le texte d'avant, celui d'après, un problème en français
    — vide : tout s'applique). Un fichier qui n'est pas du texte UTF-8 ne se retouche pas : il se récrirait autrement
    qu'il n'était."""
    try:
        old = data.decode("utf-8")
    except UnicodeDecodeError:
        return "", "", phrase("textedit.not_text", path=path)
    new, why = apply_edits(old, edits, reread)
    return old, new, why


def spans_in(text: str, edits: Sequence[Edit]) -> list[tuple[int, int]]:
    """Où se trouve, dans le texte retouché, ce que chaque retouche a mis (ses lignes)."""
    spans = []
    for e in edits:
        at = 0
        while e.new_string and (found := text.find(e.new_string, at)) >= 0:
            first = text.count("\n", 0, found) + 1
            spans.append((first, first + e.new_string.count("\n")))
            at = found + max(1, len(e.new_string))
            if not e.replace_all:
                break
    return spans


def around(text: str, spans: Sequence[tuple[int, int]], margin: int = 2, most: int = 60) -> str:
    """Les lignes retouchées et un peu autour, numérotées : de quoi vérifier sans tout relire."""
    lines = text.splitlines()
    keep: list[int] = []
    for first, last in spans:
        keep += range(max(1, first - margin), min(len(lines), last + margin) + 1)
    shown = sorted(set(keep))[:most]
    out, prev = [], 0
    for n in shown:
        if prev and n != prev + 1:
            out.append("   …")
        out.append(f"{n:>6}\t{lines[n - 1]}")
        prev = n
    return "\n".join(out)
