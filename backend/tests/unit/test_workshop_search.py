"""Ce que ws_search rend (ADR 0344) : combien de lignes, dans combien de fichiers, puis les lignes ; une liste coupée
dit ce qui manque et comment resserrer, une recherche arrêtée en route ne passe pas pour « rien trouvé »."""

from __future__ import annotations

from mika.faculties.projects.atelier import searched
from mika.kernel.faculty import ToolResult
from mika.ports.workshop import Found
from mika.vocab.phrasebook import phrase


def test_what_she_finds_comes_with_its_count_and_its_lines():
    said = searched(Found(("src/a.py:2:def main():", "src/b.py:1:main()"), matches=2, files=2, shown=2))
    assert said.splitlines() == [phrase("projects.workshop.search_found", lines="2 lignes", files="2 fichiers"),
                                 "src/a.py:2:def main():", "src/b.py:1:main()"]


def test_a_list_cut_short_says_how_many_are_missing_and_how_to_narrow_it():
    said = searched(Found(tuple(f"gros.txt:{i}:trouve" for i in range(1, 201)), matches=500, files=1, shown=200))
    assert said.splitlines()[0] == phrase("projects.workshop.search_found", lines="500 lignes", files="1 fichier")
    assert said.splitlines()[-1] == phrase("projects.workshop.search_more", shown=200, count=500)


def test_a_search_stopped_on_its_way_never_passes_for_nothing_found():
    assert searched(Found()) == phrase("projects.workshop.search_none")
    assert searched(Found(complete=False)) == phrase("projects.workshop.search_stopped")
    partial = searched(Found(("a.py:1:x",), matches=1, files=1, shown=1, complete=False))
    assert partial.splitlines()[-1] == phrase("projects.workshop.search_partial")


def test_a_pattern_git_refuses_is_a_refusal_she_reads():
    said = searched(Found(refused="Unmatched ( or \\("))
    assert isinstance(said, ToolResult) and not said.ok and "Unmatched" in said.content
