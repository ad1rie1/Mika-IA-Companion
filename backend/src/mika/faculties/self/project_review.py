"""Pièces du seul projet local à la clôture de son objectif, en lecture seule (ADR 0440)."""

from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass

from mika.contracts import self_ as c
from mika.faculties.self.studies import EXCERPT
from mika.ports.workshop import ENTRY_DIR, ENTRY_FILE, OutsideWorkshop, Workshop, hidden_path, secret_file

# Le temps d'une relecture reste borné même dans un grand dépôt. Les liens ne sont jamais suivis.
DIRECTORIES = 6
CANDIDATES = 10
FILE_BYTES = 16_384


def anchors(a: c.AspirationRef) -> tuple[int, ...]:
    """La même fenêtre de souvenirs lors de l'appel privé et du rejeu de son bilan."""
    return tuple(dict.fromkeys(a.anchors))[:6]


@dataclass(frozen=True)
class Piece:
    path: str
    text: str


async def pieces(port: Workshop | None, project: int, commit: str) -> tuple[Piece, ...]:
    """Ordre stable, par niveau puis par chemin. Aucun accès à la copie de travail ou à une branche."""
    if not port or not re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", commit):
        return ()
    folders = deque(["."])
    result = []
    remaining = CANDIDATES
    try:
        for _ in range(DIRECTORIES):
            if not folders:
                break
            folder = folders.popleft()
            entries = await port.ref_tree(project, commit, folder)
            if entries is None:
                return ()
            for item in sorted(entries, key=lambda x: x.path):
                path = item.path
                parent, _, name = path.rpartition("/")
                if ((parent or ".") != folder or not name or path.startswith("/") or "\\" in path
                        or name in (".", "..") or not path.isprintable() or hidden_path(path) or secret_file(path)):
                    continue
                if item.kind == ENTRY_DIR and len(folders) < DIRECTORIES:
                    folders.append(path)
                if item.kind != ENTRY_FILE or not 0 < item.size <= FILE_BYTES:
                    continue
                if not remaining:
                    return tuple(result)
                remaining -= 1
                blob = await port.ref_file(project, commit, path, limit=FILE_BYTES)
                if not blob or blob.sha != commit or blob.path != path:
                    return ()
                if (blob.kind != ENTRY_FILE or blob.binary or blob.too_big or blob.size > FILE_BYTES
                        or not blob.text.strip() or "\x00" in blob.text):
                    continue
                result.append(Piece(path, blob.text[:EXCERPT]))
                if len(result) == c.PROJECT_FILES:
                    return tuple(result)
    except (OSError, OutsideWorkshop):
        return ()
    return tuple(result)
