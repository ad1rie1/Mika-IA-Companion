"""Pièces que Mika peut effectivement relire à la clôture d'un essai local (ADR 0440)."""

from __future__ import annotations

import asyncio
import shutil
from dataclasses import replace

import pytest

from mika.adapters.workshop import BwrapWorkshop
from mika.faculties.self.project_review import CANDIDATES, DIRECTORIES, EXCERPT, FILE_BYTES, Piece, pieces
from mika.ports.workshop import ENTRY_LINK, ENTRY_MODULE, TreeEntry
from tests.fixtures.atelier import Atelier


@pytest.mark.skipif(shutil.which("bwrap") is None, reason="bubblewrap absent")
def test_git_objects_at_closing_even_after_a_new_commit_and_a_local_edit(tmp_path):
    async def scenario():
        port = BwrapWorkshop(tmp_path)
        await port.write(1, "essai/été.md", "Ma première observation.\n")
        await port.write(1, ".caché", "hors du bilan")
        (port.folder(1) / "lien").symlink_to("essai/été.md")
        old = await port.commit(1, "premier travail")
        await port.write(1, "essai/été.md", "Un autre résultat.\n")
        await port.commit(1, "suite")
        await port.write(1, "essai/été.md", "Un brouillon.\n")
        assert await pieces(port, 1, old) == (Piece("essai/été.md", "Ma première observation.\n"),)

    asyncio.run(scenario())


def test_only_the_committed_version_of_this_project_in_stable_order():
    async def scenario():
        port = Atelier()
        for path, text in (("sub/2", "deux"), ("sub/1", "un"), ("sub/3", "trois"), ("a", "é" * (EXCERPT + 20)),
                           (".env", "secret"), (".cache/note", "caché"), ("b", "b\x00inaire"),
                           ("grand", "é" * (FILE_BYTES // 2 + 1)), ("vide", " \n")):
            await port.write(1, path, text)
        old = await port.commit(1, "essai")
        await port.write(1, "a", "modification enregistrée plus tard")
        await port.commit(1, "après")
        await port.write(1, "a", "brouillon")
        assert await pieces(port, 1, old) == (Piece("a", "é" * EXCERPT), Piece("sub/1", "un"), Piece("sub/2", "deux"))
        assert not await pieces(port, 2, old)
        assert not await pieces(None, 1, old)
        assert not port.ran

    asyncio.run(scenario())


@pytest.mark.parametrize("change", ["sha", "path", "too_big", "binary", "missing"])
def test_a_misidentified_or_unreadable_file_is_not_evidence(change):
    class Faulty(Atelier):
        async def ref_tree(self, project, ref, path="."):
            return [TreeEntry("../x", size=5), TreeEntry("/y", size=5), TreeEntry("link", ENTRY_LINK, 5),
                    TreeEntry("submodule", ENTRY_MODULE, 5), *await super().ref_tree(project, ref, path)]

        async def ref_file(self, project, ref, path, limit):
            assert path == "a" and limit == FILE_BYTES
            if change == "missing":
                raise FileNotFoundError
            blob = await super().ref_file(project, ref, path, limit)
            return replace(blob, **{change: True if change in ("too_big", "binary") else "autre"})

    async def scenario():
        port = Faulty()
        await port.write(1, "a", "un résultat")
        assert not await pieces(port, 1, await port.commit(1, "essai"))

    asyncio.run(scenario())


def test_no_guessing_a_revision_and_bounded_reads_even_when_every_file_is_unsuitable():
    class Counted(Atelier):
        listings = reads = 0

        async def ref_tree(self, *args):
            self.listings += 1
            return await super().ref_tree(*args)

        async def ref_file(self, *args, **kwargs):
            self.reads += 1
            return await super().ref_file(*args, **kwargs)

    async def scenario():
        port = Counted()
        for i in range(DIRECTORIES * 3):
            await port.write(1, f"lot{i}/a", " ")
        old = await port.commit(1, "lots")
        for ref in ("", "main", old[:8], "z" * 40):
            assert not await pieces(port, 1, ref)
        assert not port.listings
        assert not await pieces(port, 1, old)
        assert port.listings == DIRECTORIES
        port.reads = 0
        for i in range(CANDIDATES + 5):
            await port.write(1, str(i), "\x00")
        assert not await pieces(port, 1, await port.commit(1, "binaires"))
        assert port.reads == CANDIDATES

    asyncio.run(scenario())
