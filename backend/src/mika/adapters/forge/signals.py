"""Ce qu'une app signale, remis en ordre avant sa file (ADR 0398) : un texte court, et son lien à part, entier.

Un lien dans le texte se perdait avec la fin du texte, coupée sans le dire : le lien est un champ, jamais coupé. Une app
d'avant ce champ n'a rien à réécrire : une adresse qui termine son texte devient son lien.
"""

from __future__ import annotations

import re

from mika.kernel.language import either

#: le texte d'un signal, et son lien, au plus (caractères)
TEXT_MAX, LINK_MAX = 300, 2048
_LINK = re.compile(r"https?://\S+")
#: ce qui entoure une adresse dans une phrase et n'en fait pas partie
_AFTER, _BEFORE = ".,;:!?»”\"'>]", " \t\r\n:–—-|·(<[«“\"'"


def read_signal(summary: str, url: str = "") -> tuple[str, str, str]:
    """Le texte d'un signal, son lien, et ce que l'app doit savoir de ce qui n'est pas passé (vide : tout l'est)."""
    text, link, lost = summary.strip(), url.strip(), []
    if not link:
        text, link = _split(text)
    if link and not _LINK.fullmatch(link):
        link = ""
        lost.append(either("son lien n'est pas une adresse http(s) : il n'est pas gardé",
                           "its link is not an http(s) address: it is not kept"))
    elif len(link) > LINK_MAX:
        link = ""
        lost.append(either(f"son lien dépasse {LINK_MAX} caractères : il n'est pas gardé",
                           f"its link is over {LINK_MAX} characters: it is not kept"))
    if len(text) > TEXT_MAX:
        text = text[:TEXT_MAX - 1].rstrip() + "…"
        lost.append(either(f"son texte est coupé à {TEXT_MAX} caractères",
                           f"its text is cut at {TEXT_MAX} characters"))
    return text, link, " ; ".join(lost)


def _split(text: str) -> tuple[str, str]:
    """Le texte sans l'adresse qui le termine, et cette adresse ; un texte qui n'est qu'une adresse le reste."""
    last = text.split()[-1] if text else ""
    found = _LINK.search(last)
    if found is None:
        return text, ""
    link = found.group()
    while link[-1] in _AFTER or (link[-1] == ")" and link.count(")") > link.count("(")):
        link = link[:-1]
    if not _LINK.fullmatch(link):
        return text, ""
    return text[:len(text) - len(last) + found.start()].rstrip(_BEFORE) or text, link
