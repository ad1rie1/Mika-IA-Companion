"""Ce qui trahit une phrase restée en français dans un texte que le modèle lit."""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from typing import Any

from mika.ports.llm import LLMRequest

_WORDS = re.compile(r"\b(?:les?|des?|du|une?|est|sont|avec|dans|pour|qui|que|pas|elle|tu|tes?|ton|sa|ses|sur|ou|et|au|aux|"
                    r"cette|ce|déjà|rien|aucune?|après|avant)\b", re.IGNORECASE)
#: un chemin de la console (« Connexions › Dépôts Git ») garde ses mots : la console est en français
_PATH = re.compile(r"[^\n.;:(]*›[^\n.;:)]*")
#: les codes et les clés gardent leur nom, entre accents graves ou entre guillemets droits
_CODE = re.compile(r"`[^`]*`|\"[^\"\n]*\"")


#: dans un schéma, ce que Pydantic tire du nom des champs, et les codes permis : des identifiants, pas des phrases
CODES = frozenset({"title", "enum", "const", "required", "default"})


def french(text: str) -> list[str]:
    """Les lignes de ce texte où le français affleure."""
    out = []
    for line in text.split("\n"):
        bare = _CODE.sub("", _PATH.sub("", line))
        if "«" in bare or "»" in bare or len(_WORDS.findall(bare)) >= 2:
            out.append(line.strip()[:200])
    return out


def texts(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for key, x in value.items():
            if key not in CODES:
                yield from texts(x)
    elif isinstance(value, (list, tuple)):
        for x in value:
            yield from texts(x)


def read_by(request: LLMRequest) -> Iterator[str]:
    """Tout ce que ce modèle a sous les yeux."""
    yield request.system_stable
    yield request.system_volatile
    if request.persona is not None:
        yield request.persona.text
        yield request.persona.reference
    for m in request.messages:
        yield m.content
    for tool in request.tools:
        yield tool.description
        yield from texts(tool.schema)
    yield from texts(request.output_schema)
