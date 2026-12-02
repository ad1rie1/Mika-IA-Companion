"""Le coffre dans les requêtes d'une app (ADR 0329, 0311) : l'app n'a qu'une référence ; l'hôte met la valeur au
moment d'envoyer, et la retire de ce qui revient. La valeur n'entre jamais dans la cage — ni dans le processus de
l'app, ni dans son environnement, ni dans sa base.

- **Une référence** (``coffre.<clé>.<partie>.<32 chiffres hexadécimaux>``) est tirée au hasard pour un appel de
  l'app : elle ne dit rien de la valeur, ne se devine pas et ne vaut que pendant cet appel (``_Call.refs``). Ses
  caractères restent les mêmes dans une adresse, un formulaire ou du JSON : l'hôte la retrouve partout où l'app l'a
  posée. Transformée par l'app (base64, hachage), elle ne se retrouve plus : pour l'authentification Basic,
  ``api.credentials`` (ou ``auth=``).
- **La placer** (``placed_*``) : dans l'adresse, encodée pour une adresse ; dans un en-tête, telle quelle (sur une
  ligne) ; dans le corps, échappée pour du JSON, encodée pour un formulaire, telle quelle pour un texte — selon le
  type que dit la requête.
- **La masquer** (``masks_of``, ``masked*``) : chaque valeur partie (et l'encodage Basic qui la porte) est retirée de
  ce qui revient à l'app — la réponse, ses en-têtes, son adresse, une erreur — sous sa forme brute, encodée pour une
  adresse, en base64, échappée pour du JSON ou du HTML. Une valeur de moins de ``MASK_MIN`` caractères ne se masque
  pas : elle mangerait la réponse entière. Un effort au mieux : une valeur que l'app transforme elle-même (hachée,
  coupée, réencodée autrement) ne se reconnaît plus.
- **Ce qui partira** (``what_of``) : la méthode, l'adresse sans sa requête (``http.shown_url``) et où la valeur va,
  la référence remplacée par le nom de l'entrée — ce que montre la carte d'un usage sur accord, et ce qui le
  reconnaît au passage suivant.
"""

from __future__ import annotations

import base64
import json
import re
import secrets
from collections.abc import Mapping
from typing import Any
from urllib.parse import quote, quote_plus

from mika.adapters.forge.http import shown_url
from mika.adapters.vault.masks import MASK, MASK_MIN, masked, masked_bytes, masks_of, scrubbed
from mika.ports.vault import APP_PARTS, CREDENTIALS

#: une référence : la clé de l'entrée, la partie, 128 bits tirés au hasard
REF = re.compile(r"coffre\.([a-z0-9][a-z0-9_-]{0,59})\.(" + "|".join(APP_PARTS) + r")\.([0-9a-f]{32})")
REF_BYTES = re.compile(REF.pattern.encode())
#: où une référence va, en mots (``what_of``)
WHERE_URL, WHERE_HEADER, WHERE_BODY = "l'adresse", "l'en-tête", "le corps"


def new_ref(key: str, part: str) -> str:
    """Une référence neuve à une partie d'une entrée, pour un appel."""
    return f"coffre.{key}.{part}.{secrets.token_hex(16)}"


def refs_in(*places: str | bytes | None) -> list[str]:
    """Les références posées dans ces textes ou ces octets, sans doublon, dans l'ordre où elles viennent."""
    out: dict[str, None] = {}
    for place in places:
        if isinstance(place, bytes):
            out.update(dict.fromkeys(m.group(0).decode() for m in REF_BYTES.finditer(place)))
        elif place:
            out.update(dict.fromkeys(m.group(0) for m in REF.finditer(place)))
    return list(out)


def basic(user: str, password: str) -> str:
    """L'authentification Basic : « identifiant:valeur » en base64."""
    return base64.b64encode(f"{user}:{password}".encode()).decode()


# ── la placer ───────────────────────────────────────────────────────────────


def _put(text: str, values: Mapping[str, str], encode: Any) -> str:
    return REF.sub(lambda m: encode(values[m.group(0)]) if m.group(0) in values else m.group(0), text)


def placed_url(url: str, values: Mapping[str, str]) -> str:
    """L'adresse, chaque référence remplacée par sa valeur encodée pour une adresse (rien n'y garde son sens : ni
    ``/``, ni ``?``, ni ``&``)."""
    return _put(url, values, lambda v: quote(v, safe=""))


def placed_header(text: str, values: Mapping[str, str]) -> str:
    """Un en-tête, chaque référence remplacée telle quelle ; ``ValueError`` si une valeur tient sur plusieurs lignes
    (elle ouvrirait un en-tête de plus)."""
    out = _put(text, values, str)
    if "\r" in out or "\n" in out:
        raise ValueError("coffre : une valeur sur plusieurs lignes ne va pas dans un en-tête")
    return out


def placed_body(body: bytes, content_type: str, values: Mapping[str, str]) -> bytes:
    """Le corps, chaque référence remplacée selon son type : échappée pour du JSON, encodée pour un formulaire,
    telle quelle pour un texte."""
    kind = content_type.lower()
    if "json" in kind:
        def encode(v: str) -> bytes:
            return json.dumps(v, ensure_ascii=False)[1:-1].encode()
    elif "x-www-form-urlencoded" in kind:
        def encode(v: str) -> bytes:
            return quote_plus(v).encode()
    else:
        def encode(v: str) -> bytes:
            return v.encode()
    return REF_BYTES.sub(lambda m: encode(values[m.group(0).decode()]) if m.group(0).decode() in values
                         else m.group(0), body)


# ── ce qui partira, en mots ────────────────────────────────────────────────


def named(text: str) -> str:
    """Un texte où chaque référence devient le nom de ce qu'elle désigne (``⟦edf:password⟧``) : jamais la valeur, ni
    les chiffres tirés au hasard."""
    return REF.sub(lambda m: f"⟦{m.group(1)}:{m.group(2)}⟧", text)


def what_of(method: str, url: str, headers: Mapping[str, str], body: bytes | None) -> str:
    """Ce qui partira : la méthode, l'adresse sans sa requête, et où vont les références (l'adresse, un en-tête nommé,
    le corps). Le même d'un passage à l'autre de l'app, tant que la requête ne change pas."""
    where = []
    if refs_in(url):
        where.append(WHERE_URL)
    where += [f"{WHERE_HEADER} {name}" for name, value in sorted(headers.items()) if refs_in(value)]
    if body and refs_in(body):
        where.append(WHERE_BODY)
    return f"{method.upper()} {shown_url(named(url))} — dans {', '.join(where) or WHERE_URL}"[:600]


def credentials_ref(text: str) -> bool:
    """Le texte n'est qu'une référence à « identifiant:valeur » (``api.credentials``)."""
    found = REF.fullmatch(text.strip())
    return found is not None and found.group(2) == CREDENTIALS


__all__ = ["MASK", "MASK_MIN", "REF", "basic", "credentials_ref", "masked", "masked_bytes", "masks_of", "named",
           "new_ref", "placed_body", "placed_header", "placed_url", "refs_in", "scrubbed", "what_of"]
