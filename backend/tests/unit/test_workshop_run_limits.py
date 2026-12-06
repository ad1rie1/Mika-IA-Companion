"""Ce que ws_run laisse à un programme : une longue compilation a jusqu'au plus long temps des programmes qu'un
opérateur peut régler (toujours borné par ce qui reste à l'exécution), et une exécution lance assez de commandes
pour corriger et relancer ses tests plusieurs fois."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from mika.faculties.projects import atelier
from mika.faculties.projects.atelier import RUN_TIMEOUT_MAX_S, RUNS_MAX, RunArgs
from mika.faculties.projects.faculty import PROJECTS, ProjectsParams
from mika.kernel.clock import MINUTE


def test_a_long_build_has_as_long_as_the_longest_program_time_an_operator_can_set():
    longest = ProjectsParams.model_fields["run_programs_us"].metadata[0].hi
    assert RUN_TIMEOUT_MAX_S * 1_000_000 == longest == 30 * MINUTE
    assert RunArgs(argv=["make"], timeout_s=RUN_TIMEOUT_MAX_S).timeout_s == RUN_TIMEOUT_MAX_S
    assert RunArgs(argv=["make"]).timeout_s == 60
    with pytest.raises(ValidationError):
        RunArgs(argv=["make"], timeout_s=RUN_TIMEOUT_MAX_S + 1)


def test_a_run_launches_enough_commands_to_fix_and_test_again():
    spec = next(t for t in PROJECTS.tools if t.name == "ws_run")
    assert spec.handler is atelier.ws_run and spec.max_calls_per_episode == RUNS_MAX >= 16
