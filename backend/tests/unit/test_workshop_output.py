"""Ce qu'elle lit d'une commande de l'atelier : jamais une sortie coupée qui se fait passer pour entière ; un git qui
voulait écrire dans le dépôt apprend par quels outils on enregistre et on revient en arrière."""

from __future__ import annotations

from mika.faculties.projects.atelier import ran
from mika.ports.workshop import CUT_HINT, RunResult, describe
from mika.vocab.phrasebook import phrase


def test_a_short_output_is_whole_and_says_nothing_of_a_cut():
    said = describe(RunResult(("pytest",), 0, stdout="1 passed\n"))
    assert "1 passed" in said and "coupés" not in said and CUT_HINT not in said


def test_a_long_output_keeps_its_first_error_and_its_end_and_says_what_is_missing():
    out = "FAILED test_a.py::test_first - premiere erreur\n" + "x" * 20_000 + "\n=== 3 failed in 2.1s ==="
    said = describe(RunResult(("pytest",), 1, stdout=out), limit=3000)
    assert "premiere erreur" in said, "la première erreur, en tête, reste"
    assert said.rstrip().endswith(CUT_HINT) and "3 failed in 2.1s" in said, "le bilan, en fin, reste"
    assert f"[… {len(out) - 3000} caractères coupés ici …]" in said
    assert len(said) < 3000 + 600


def test_a_cut_made_by_the_workshop_itself_is_said_too():
    said = describe(RunResult(("make",), 0, stdout="début\n[… 9 caractères coupés …]\nfin", truncated=True))
    assert CUT_HINT in said


def test_a_git_that_tried_to_write_learns_which_tools_save_and_go_back():
    refused = RunResult(("git", "checkout", "--", "a.py"), 128,
                        stderr="fatal: Unable to create '/w/.git/index.lock': Read-only file system")
    assert ran(refused).endswith(phrase("projects.workshop.git_read_only"))
    assert phrase("projects.workshop.git_read_only") not in ran(RunResult(("git", "log"), 0, stdout="abc"))
    hint = phrase("projects.workshop.git_read_only")
    assert hint not in ran(RunResult(("make",), 2, stderr="Read-only file system"))
