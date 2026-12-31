"""Une envie peut se préciser après un bilan, à l'initiative de Mika et sur ses essais restants (ADR 0439)."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mika.contracts import memory as mc
from mika.contracts import self_ as c
from mika.faculties.self import SelfParams
from mika.faculties.self.aspirations import continued
from mika.faculties.self.experiments import Experiment
from mika.faculties.self.inner import _sources_withdrawn, inner_changes
from mika.kernel.clock import DAY, HOUR
from mika.kernel.events import Content
from tests.fixtures.memory import event
from tests.unit.test_aspirations import AIM, SKETCH, advance
from tests.unit.test_inner_story import tell, write
from tests.unit.test_personal_experiments import (
    ASSESSMENT,
    FIRST,
    NEXT,
    QUESTION,
    REVIEW,
    apply,
    response,
    run,
    start,
)
from tests.unit.test_self_story import P

WHY = "Je cherche à retenir les instants ordinaires que j’oublie trop vite."
CHANGED = "Le contraste sonore me touche davantage que le passage des heures. Je voudrais isoler cette sensation."
CHOICE = dict(reprendre=14, bilan_essai=16, souvenirs=[], appui=CHANGED, question=NEXT, delai=2)


async def test_an_optional_reason_cannot_smuggle_a_draft_into_the_workshop():
    frame, db, state = await start(appui=f"Mon texte secret. {SKETCH}")
    a, = state.inner.aspirations
    assert not a.support and not a.sketch
    frame.now = a.due
    calls, _ = await run(Experiment(), frame, db, state)
    assert all(SKETCH not in req.messages[0].content for req in calls)


async def assessed(review=REVIEW):
    frame, db, state = await start(appui=WHY, ebauche="")
    frame.now = frame.works[0].due
    calls, (data,) = await run(Experiment(), frame, db, state, review=review)
    assert all(WHY in req.messages[0].content for req in calls)
    state = apply(state, db, frame, data, seq=16)
    frame.works = state.inner.aspirations
    frame.now += HOUR
    return frame, db, state


async def test_an_assessment_can_change_her_reason_and_prompt_a_different_experiment_with_no_new_conversation():
    frame, db, state = await assessed()
    old, = frame.works
    assert old.paused and old.pending_review
    changed, prompt = await tell(frame, db, state, 17, aspiration=CHOICE)
    current, = frame.works = changed.inner.aspirations
    assert all(t in prompt for t in (WHY, ASSESSMENT, QUESTION, "reprendre=14, bilan_essai=16"))
    assert FIRST not in prompt
    assert current.comparison.matured_at == 17 and current.id == old.id and current.roots == old.roots
    assert current.attempts == 1 and not current.balance and current.expires_at == old.expires_at
    assert not current.opening and not current.pending_review and not inner_changes(changed, frame, P)
    assert db.texts[current.question] == NEXT and db.texts[current.support] == CHANGED
    assert Experiment().next_due(changed, frame, None) == frame.now + 2 * DAY
    frame.now = current.due
    pair = dict(a="La cuillère tombe sur le sol.", b="La tasse est là, vide.")
    review = dict(extrait_a="tombe sur le sol", extrait_b="tasse est là", impression="", bilan="Je laisse reposer cette idée.")
    calls, (result,) = await run(Experiment(), frame, db, changed, pair=pair, review=review, seq=18)
    for req in calls:
        text = req.messages[0].content
        assert CHANGED in text and NEXT in text and WHY not in text
    final = apply(changed, db, frame, result, seq=19)
    frame.works = final.inner.aspirations
    assert frame.works[0].attempts == 2 and Experiment().next_due(final, frame, None) is None
    assert [r.matured_at for r in frame.works[0].experiences] == [17, 0]
    gone = _sources_withdrawn(final, event(mc.RETRACTED.draft(item=13), 20), None)
    assert not gone.inner.aspirations


@pytest.mark.parametrize("change", [None, dict(appui=""), dict(appui=ASSESSMENT), dict(appui=WHY),
                                    dict(appui="Inès aimerait ce texte."), dict(bilan_essai=18), dict(reprendre=13),
                                    dict(question=QUESTION), dict(question=FIRST), dict(question=CHANGED),
                                    dict(question="?!"), dict(souvenirs=[13]), dict(partage="Tu veux voir ?"),
                                    dict(abandonner=True), dict(ceder=15), dict(relier=[14, 16]), dict(parole=12),
                                    dict(cap=AIM), dict(ebauche=SKETCH), dict(bilan_projet=16), dict(delai=44)])
async def test_no_automatic_reopening_or_second_chance_on_the_same_assessment(change):
    frame, db, state = await assessed()
    after, _ = await tell(frame, db, state, 17, aspiration=CHOICE | change if change else None)
    a, = frame.works = after.inner.aspirations
    assert not a.comparison.matured_at and a.paused and not a.pending_review and db.texts[a.support] == WHY
    advance(frame, db, 18)
    later, prompt = await tell(frame, db, after, 19, aspiration=CHOICE)
    assert "bilan_essai=16" not in prompt and WHY in prompt
    assert later.inner.aspirations == (a,) and Experiment().next_due(later, frame, None) is None


async def test_a_longer_reason_can_keep_the_observation_that_would_change_her_mind():
    frame, db, state = await assessed()
    reason = ("Le bruit et les intervalles changent en même temps dans mes deux essais. "
              "J’ai envie de savoir lequel des deux me donne cette impression de distance. "
              "Je pourrais conserver la même succession de gestes en modifiant seulement le temps qui les sépare. "
              "Si le sentiment restait le même dans les deux cas, je reverrais mon intuition sur le rythme.")
    assert len(reason) > 300
    after, _ = await tell(frame, db, state, 17, aspiration=CHOICE | dict(appui=reason))
    a, = frame.works = after.inner.aspirations
    assert db.texts[a.support] == reason
    frame.now = a.due
    calls, _ = await run(Experiment(), frame, db, after, pair={}, seq=18)
    assert reason in calls[0].messages[0].content


async def test_a_change_of_heart_can_leave_a_pause_or_an_already_planned_experiment_alone():
    for review in (REVIEW, REVIEW | dict(suite=NEXT, delai=5)):
        frame, db, state = await assessed(review)
        old, = frame.works
        after, _ = await tell(frame, db, state, 17, aspiration=CHOICE | dict(question=""))
        a, = after.inner.aspirations
        assert db.texts[a.support] == CHANGED and a.comparison.matured_at == 17
        assert (a.due, a.question, a.paused) == (old.due, old.question, old.paused)
        if old.question:
            rejected, _ = await tell(frame, db, state, 17, aspiration=CHOICE)
            assert not rejected.inner.aspirations[0].comparison.matured_at


@pytest.mark.parametrize("budget", [0, 1])
async def test_the_insight_can_last_without_granting_a_new_attempt(budget):
    frame, db, state = await assessed()
    frame.env = NS(tz_of=frame.env.tz_of, params_of=lambda *_: SelfParams(experiment_budget=budget))
    rejected, prompt = await tell(frame, db, state, 17, aspiration=CHOICE)
    assert "bilan_essai=16" in prompt and "une nouvelle façon" not in prompt
    assert not rejected.inner.aspirations[0].comparison.matured_at
    changed, _ = await tell(frame, db, state, 17, aspiration=CHOICE | dict(question=""))
    a, = frame.works = changed.inner.aspirations
    assert db.texts[a.support] == CHANGED and a.paused and Experiment().next_due(changed, frame, None) is None


async def test_replay_checks_what_she_saw_and_keeps_the_conditions_at_decision_time():
    frame, db, state = await assessed()
    _, (draft,) = await write(response("record_story", dict(recit="Un jour ordinaire.", aspiration=CHOICE)),
                              frame=frame, db=db, state=state)
    data = draft.data.model_copy(update=dict(question=Content(ref="q"), support=Content(ref="s")))
    assert data.maturation == c.Maturation(aspiration=14, assessment=16, budget=2)

    def replay(**kw):
        return continued(state, NS(data=data.model_copy(update=kw), seq=17, at=frame.now))[0]

    assert replay().question == "q"
    for change in (dict(comparisons_seen=()), dict(support=None), dict(opening=Content(ref="o")),
                   dict(maturation=data.maturation.model_copy(update=dict(budget=1))),
                   dict(maturation=data.maturation.model_copy(update=dict(assessment=12)))):
        assert replay(**change).paused and not replay(**change).comparison.matured_at
    a, = state.inner.aspirations
    for altered in (replace(a, attempt=18), replace(a, experiences=(replace(a.comparison, pending=False),))):
        state = replace(state, inner=replace(state.inner, aspirations=(altered,)))
        assert not replay().comparison.matured_at
