"""Masquer une valeur du coffre dans ce qui revient (ADR 0329) : ce qu'une app de la Forge lit d'une réponse, ce
qu'un service MCP rend à Mika. Chaque valeur partie est retirée sous les formes où elle revient d'ordinaire — brute,
encodée pour une adresse (en majuscules et en minuscules), en base64, échappée pour du JSON (à la Python, à la Go) ou du
HTML. Un effort au mieux : une valeur que le service transforme lui-même (hachée, coupée, réencodée autrement) ne se
reconnaît plus. Une valeur de moins de ``MASK_MIN`` caractères ne se masque pas : elle mangerait la réponse entière.
"""

from __future__ import annotations

import base64
import html
import json
import re
from collections.abc import Iterable, Mapping
from typing import Any
from urllib.parse import quote, quote_plus

#: ce qui remplace une valeur dans ce qui revient
MASK = "[masqué]"
#: une valeur plus courte ne se masque pas (elle mangerait la réponse)
MASK_MIN = 4


#: un octet encodé pour une adresse (``%2B``) : certains serveurs l'écrivent en minuscules (``%2b``)
_PERCENT = re.compile(r"%[0-9A-F]{2}")
#: ce que le JSON de Go (et d'autres) échappe en plus : ``<``, ``>``, ``&`` (et parfois ``'``)
_GO_JSON = {"<": "\\u003c", ">": "\\u003e", "&": "\\u0026"}


def _lowered(text: str) -> str:
    return _PERCENT.sub(lambda m: m.group(0).lower(), text)


def masks_of(values: Iterable[str]) -> tuple[str, ...]:
    """Les formes sous lesquelles chaque valeur peut revenir : brute, encodée pour une adresse (trois façons, en
    majuscules et en minuscules), en base64 (standard ou pour une adresse, avec ou sans ``=``), échappée pour du JSON
    (à la Python, à la Go), échappée pour du HTML (``&amp;``, ``&#x27;``, ``&#39;``) ; les plus longues d'abord."""
    forms: set[str] = set()
    for value in values:
        if len(value) < MASK_MIN:
            continue
        raw = value.encode()
        b64, u64 = base64.b64encode(raw).decode(), base64.urlsafe_b64encode(raw).decode()
        urls = {quote(value, safe=""), quote(value), quote_plus(value)}
        escaped = {json.dumps(value)[1:-1], json.dumps(value, ensure_ascii=False)[1:-1]}
        go = {"".join(_GO_JSON.get(c, c) for c in e) for e in escaped}
        page = html.escape(value)
        forms |= {value, *urls, *(_lowered(u) for u in urls), b64, b64.rstrip("="), u64, u64.rstrip("="), *escaped,
                  *go, *(g.replace("'", "\\u0027") for g in go), page, page.replace("&#x27;", "&#39;"),
                  html.escape(value, quote=False)}
    return tuple(sorted((f for f in forms if len(f) >= MASK_MIN), key=lambda f: (-len(f), f)))


def masked(text: str, masks: Iterable[str]) -> str:
    for form in masks:
        if form in text:
            text = text.replace(form, MASK)
    return text


def masked_bytes(raw: bytes, masks: Iterable[str]) -> bytes:
    mark = MASK.encode()
    for form in masks:
        data = form.encode()
        if data in raw:
            raw = raw.replace(data, mark)
    return raw


def scrubbed(value: Any, masks: tuple[str, ...]) -> Any:
    """Une valeur rendue à l'app (un texte, un dictionnaire, une liste), chaque forme d'une valeur partie masquée."""
    if not masks:
        return value
    if isinstance(value, str):
        return masked(value, masks)
    if isinstance(value, bytes):
        return masked_bytes(value, masks)
    if isinstance(value, Mapping):
        return {scrubbed(k, masks): scrubbed(v, masks) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return type(value)(scrubbed(v, masks) for v in value)
    return value


__all__ = ["MASK", "MASK_MIN", "masked", "masked_bytes", "masks_of", "scrubbed"]
