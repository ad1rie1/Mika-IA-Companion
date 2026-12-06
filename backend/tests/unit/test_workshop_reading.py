"""Ce que ws_read rend d'un fichier de l'atelier (ADR 0344) : ses lignes numérotées, par morceaux, sous un en-tête
qui dit la plage lue et le total — un gros fichier ne se relit jamais en entier pour en voir une fonction."""

from __future__ import annotations

from mika.faculties.projects.atelier import read_lines
from mika.vocab.phrasebook import phrase

TEXT = "\n".join(f"ligne {i}" for i in range(1, 3001))


def test_a_file_reads_from_a_line_for_some_lines_under_its_range():
    said = read_lines("app.js", TEXT, 1800, 3).splitlines()
    assert said == [phrase("projects.workshop.read_range", path="app.js", first=1800, last=1802, total=3000),
                    "  1800\tligne 1800", "  1801\tligne 1801", "  1802\tligne 1802"]


def test_without_a_limit_a_big_file_shows_its_first_two_thousand_lines_and_says_so():
    said = read_lines("app.js", TEXT, 1, 0).splitlines()
    assert said[0] == phrase("projects.workshop.read_range", path="app.js", first=1, last=2000, total=3000)
    assert len(said) == 2001 and said[-1] == "  2000\tligne 2000"


def test_an_empty_file_and_a_line_past_its_end_say_so():
    assert read_lines("vide.txt", "", 1, 0) == phrase("projects.workshop.read_empty", path="vide.txt")
    assert read_lines("app.js", TEXT, 4000, 0) == phrase("projects.workshop.read_past", path="app.js", total=3000)
