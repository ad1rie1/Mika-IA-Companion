"""La voie rapide : tous les scénarios de ``QUICK`` (``sim/catalog.py``), en
une minute de calcul environ, et la preuve des pannes (≥ 200 arrêts brutaux simulés) en
voie lente."""

from __future__ import annotations

import logging
import time

import pytest

from mika.app.composition import for_simulation
from mika.sim.catalog import QUICK, run_lane, run_plan

#: ce que la voie rapide peut coûter en calcul, en secondes : ~63 à ~73 mesurées le 2026-12-23 sur le poste chargé, pour
#: onze scénarios, sans dérive entre 3bddd99c7 et 223008d96. L'essentiel est la boucle de l'ordonnanceur, qui
#: redemande leur échéance à tous les processus à chaque ajout
LANE_CPU_S = 90


@pytest.fixture(autouse=True)
def _quiet():
    logging.disable(logging.WARNING)  # les tentatives d'écriture après une panne sont attendues
    yield
    logging.disable(logging.NOTSET)


@pytest.mark.slow
def test_quick_lane_is_green_and_fast(tmp_path):
    # le temps de calcul, pas celui de l'horloge : une autre suite sur la même machine ne la rend pas « lente »
    t0 = time.process_time()
    results = run_lane(for_simulation(), tmp_path)
    elapsed = time.process_time() - t0
    failures = [(r.name, r.seed, c.name, c.detail) for r in results for c in r.checks if not c.ok]
    assert not failures, failures
    assert elapsed < LANE_CPU_S, elapsed


@pytest.mark.slow
def test_two_hundred_crashes_lose_nothing_and_repeat_nothing(tmp_path):
    plan = next(p for p in QUICK if p.name.startswith("S13"))
    crashes = 0
    seed = 0
    while crashes < 200:
        seed += 1
        d = tmp_path / f"s{seed}"
        d.mkdir()
        r = run_plan(plan, for_simulation(), d, seed)
        assert r.ok, [(c.name, c.detail) for c in r.checks if not c.ok]
        crashes += r.metrics["crashes"]
    assert crashes >= 200
