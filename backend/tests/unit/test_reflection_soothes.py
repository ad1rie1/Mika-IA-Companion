"""Une réflexion n'est pas un exploit (lot G du chantier « émotions, conscience, mémoire », ADR 0096).

Repenser à ce qu'une amie lui a confié (« Repenser à ce que « Adrien » m'a confié »), à ce qu'elle croyait : menée au
bout, elle la rendait fière comme une chose accomplie, relevait son estime, comptait dans « tu mènes au bout ce que tu
entreprends » — l'inquiétude pour quelqu'un devenait un trophée. Désormais : un apaisement (le soulagement d'avoir
pris le temps d'y repenser), sans estime ni compte de réussites ; une réflexion qui n'aboutit pas reste un peu lourde,
sans frustration ni coup à l'estime. Ce qu'elle entreprend pour de bon garde sa fierté.

Une curiosité ordinaire non plus (ADR 0366) : sa veille de tous les jours — « en savoir plus sur ce mail », « fouiller
un peu du côté des sciences », close avec un résultat qu'elle juge elle-même ordinaire — la rendait fière et sûre
d'elle en permanence (38 réussites en trente jours). La fierté et l'estime viennent de ce qu'elle trouve notable, ou
de ce que quelqu'un attendait d'elle.
"""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

from mika.contracts import goals as goals_c
from mika.faculties.goals.faculty import _closed_felt
from mika.faculties.self import SelfParams, SelfState
from mika.faculties.self.esteem import _goal_closed
from mika.faculties.self.model import _goal_finished
from mika.faculties.self.records import DONE, REFLECTED
from mika.kernel.clock import HOUR
from mika.kernel.events import Content
from mika.vocab import causes, circadian
from mika.vocab.affect import Emotion
from tests.fixtures.mika import PARIS, at_paris

T0 = at_paris(2026, 9, 28, 15, 0)


def closed(status=goals_c.ACHIEVED, origin=goals_c.FROM_EXCHANGE, source="thought:12", *, notable=0.7,
           authority=goals_c.SELF):
    """Un but clos ; ``notable`` : ce que sa dernière séance dit du résultat (0 ordinaire, 1 à raconter)."""
    return NS(at=T0 + HOUR, data=goals_c.GoalClosed(
        goal=7, status=status, kind=goals_c.EXPLORATION, authority=authority,
        title=Content(ref="7.title", text="Repenser à ce que « Adrien » m'a confié", level=2), source=source,
        origin=origin, owner="user_1", about=("user_1",), sensitivity=2, notable=notable))


def cx():
    return NS(params=SelfParams(), tz=PARIS, now=T0 + HOUR,
              facts=NS(get=lambda key: circadian.DEFAULT if key.name == "body.rhythm" else None))


@pytest.mark.parametrize("origin, source", [(goals_c.FROM_EXCHANGE, "thought:12"), (goals_c.FROM_REVISION, "thought:3"),
                                            ("", "thought:12")])  # un journal d'avant : née d'une pensée
def test_an_achieved_reflection_soothes_it_does_not_make_her_proud(origin, source):
    felt = _closed_felt(closed(origin=origin, source=source), None)
    assert (felt.emotion, felt.reason) == (Emotion.RELIEVED, causes.REFLECTED)
    stuck = _closed_felt(closed(goals_c.STUCK, origin=origin, source=source), None)
    assert stuck.emotion is Emotion.MELANCHOLIC  # ça reste un peu lourd : pas de frustration


def test_what_she_undertakes_for_real_keeps_its_pride():
    felt = _closed_felt(closed(origin=goals_c.FROM_INTEREST, source="interest:Les plantes"), None)
    assert (felt.emotion, felt.reason) == (Emotion.PROUD, causes.ACHIEVED)


def test_a_reflection_neither_raises_nor_lowers_her_esteem():
    s = SelfState(esteem=0.5, esteem_at=T0)
    for status in (goals_c.ACHIEVED, goals_c.STUCK):
        after = _goal_closed(s, closed(status), cx())
        assert after.esteem == pytest.approx(s.esteem)
    assert [d.what for d in _goal_closed(s, closed(), cx()).deeds] == [REFLECTED]
    real = _goal_closed(s, closed(origin=goals_c.FROM_INTEREST, source="interest:x"), cx())
    assert real.esteem > s.esteem and [d.what for d in real.deeds] == [DONE]


def test_a_reflection_is_not_counted_among_what_she_brings_to_completion():
    s = SelfState()
    assert _goal_finished(s, closed(), cx()).record == s.record
    assert _goal_finished(s, closed(origin=goals_c.FROM_INTEREST, source="interest:x"), cx()).record != s.record


# ── Une curiosité ordinaire n'est pas un exploit non plus (ADR 0366) ───────


ORDINARY = {"origin": goals_c.FROM_SIGNAL, "source": "thought:12", "notable": 0.3}


@pytest.mark.parametrize("origin", sorted(goals_c.CURIOSITIES))
def test_an_ordinary_curiosity_brought_to_completion_does_nothing_special(origin):
    """« En savoir plus sur ce que j'ai remarqué dans mon courrier » (une newsletter), close avec « notable : 0,3 » :
    ni fierté, ni estime, ni « tu mènes tes buts au bout » — son journal dit quand même ce qu'elle a fait."""
    done = closed(origin=origin, source="x", notable=0.3)
    assert _closed_felt(done, None) is None
    s = SelfState(esteem=0.5, esteem_at=T0)
    after = _goal_closed(s, done, cx())
    assert after.esteem == pytest.approx(s.esteem) and [d.what for d in after.deeds] == [DONE]
    assert _goal_finished(SelfState(), done, cx()).record == ()


def test_what_she_finds_notable_or_what_someone_expected_stays_an_achievement():
    """Contrôles : la même curiosité qu'elle juge notable ; ce qu'on lui a demandé ; une promesse tenue ; une app
    réparée — même avec un résultat ordinaire, quelqu'un l'attendait. Un journal d'avant, sans origine : comme
    avant."""
    earned = [closed(**{**ORDINARY, "notable": 0.7}),
              closed(**ORDINARY, authority=goals_c.USER),
              closed(origin=goals_c.FROM_PROMISE, source="promise:4", notable=0.3),
              closed(origin=goals_c.FROM_REPAIR, source="app:veille", notable=0.3),
              closed(origin="", source="signal:9", notable=0.3)]
    for done in earned:
        assert _closed_felt(done, None).emotion is Emotion.PROUD
        s = SelfState(esteem=0.5, esteem_at=T0)
        assert _goal_closed(s, done, cx()).esteem > s.esteem
        assert _goal_finished(SelfState(), done, cx()).record != ()
    assert goals_c.routine(goals_c.EXPLORATION, goals_c.SELF, goals_c.FROM_INTEREST, 0.49)
    assert not goals_c.routine(goals_c.EXPLORATION, goals_c.SELF, goals_c.FROM_INTEREST, goals_c.ORDINARY_BELOW)
    assert not goals_c.routine(goals_c.PROJECT, goals_c.SELF, goals_c.FROM_INTEREST, 0.1)


def test_a_curiosity_that_gets_stuck_still_frustrates():
    """Bloquer reste bloquer : la règle ne touche que ce qui est mené au bout."""
    stuck = closed(goals_c.STUCK, **ORDINARY)
    assert _closed_felt(stuck, None).emotion is Emotion.FRUSTRATED
    s = SelfState(esteem=0.5, esteem_at=T0)
    assert _goal_closed(s, stuck, cx()).esteem < s.esteem
