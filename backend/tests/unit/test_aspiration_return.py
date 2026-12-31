"""Une question sans essai disponible peut retrouver une occasion, jamais se relancer seule (ADR 0441)."""

from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mika.contracts import memory as mc
from mika.faculties.self.aspirations import _new_moment, resting, transfers
from mika.faculties.self.experiments import Experiment, stopped
from mika.faculties.self.inner import _sources_withdrawn, gather, inner_changes
from mika.faculties.self.params import SelfParams
from mika.kernel.clock import DAY, HOUR
from mika.kernel.events import Content
from tests.fixtures.memory import event
from tests.unit.test_aspiration_investment import OPEN, OUTSIDE, QUIET, WHY
from tests.unit.test_aspirations import AIM, advance, idea
from tests.unit.test_inner_story import remember, tell
from tests.unit.test_personal_experiments import ASSESSMENT, NEXT, REVIEW, apply, run, start
from tests.unit.test_self_story import ALICE, INES, P

MOTIVE = "Le bruit de la porte me donne un nouvel intervalle à observer dans ce récit."
MOMENT = "La porte du four est restée ouverte toute la matinée."
RETURN = dict(reprendre=14, cap=AIM, appui=MOTIVE, souvenirs=[21], delai=2, jours=12)
INVEST = dict(ceder=22, reprendre=14, souvenirs=[], appui=WHY)


async def spent():
    frame, db, state = await start(jours=8)
    frame.now += 2 * DAY
    _, (first,) = await run(Experiment(), frame, db, state, review=REVIEW | dict(suite=NEXT))
    state = apply(state, db, frame, first, seq=16)
    frame.works = state.inner.aspirations
    frame.now += DAY
    _, (second,) = await run(Experiment(), frame, db, state, pair=QUIET, review=REVIEW | dict(suite=OPEN), seq=17)
    state = apply(state, db, frame, second, seq=18)
    frame.works = state.inner.aspirations
    frame.now += HOUR
    state, _ = await tell(frame, db, state, 19)
    a, = frame.works = state.inner.aspirations
    assert a.unfinished and not a.pending_review and a.attempts == a.limit(2)
    assert Experiment().next_due(state, frame, None) is None
    return frame, db, state


@pytest.mark.parametrize("asleep", [False, True])
async def test_a_real_new_day_restores_the_original_question_and_context_only_on_request(asleep):
    frame, db, state = await spent()
    old, = frame.works
    if asleep:
        frame.now = old.expires_at
        state, _ = await tell(frame, db, state, 20)
        assert not state.inner.aspirations and state.inner.resting == (old,)
        assert not resting(state.inner, frame.now, ALICE)
        assert not resting(state.inner, old.rest_until, INES)
    frame.now += 2 * DAY
    for i in range(7):
        remember(db, 100 + i, "Une autre rencontre.", INES, at=state.inner.at - HOUR, importance=0.9)
    remember(db, 21, MOMENT, INES, at=frame.now - HOUR, importance=0.1)
    memory = mc.REMEMBERED.draft(text=Content.of(MOMENT), sensitivity=2, importance=0.1, heard_by=(INES,),
                                 about=(INES,), told_by=(INES,))
    fresh = _new_moment(state, NS(seq=21, data=memory.data, at=frame.now), None)
    assert inner_changes(fresh, frame, P) >= 1
    assert 21 in {k.id for k in gather(frame, db, fresh, SelfParams(narrative_max_souvenirs=5), INES).told}
    for bad in (None, dict(appui=""), dict(souvenirs=[13]), dict(partage="Viens voir."), dict(appui=MOMENT),
                dict(delai=12), dict(reprendre=123), dict(bilan_essai=18)):
        same, _ = await tell(frame, db, fresh, 22, aspiration=RETURN | bad if bad else None)
        assert (same.inner.resting if asleep else same.inner.aspirations) == (old,)
        assert Experiment().next_due(same, frame, None) is None
    renewed, prompt = await tell(frame, db, fresh, 22, aspiration=RETURN)
    assert OPEN in prompt and ASSESSMENT in prompt and MOMENT in prompt
    a, = frame.works = renewed.inner.aspirations
    assert not renewed.inner.resting and not a.opening and a.previous == (old.id,)
    assert a.aim.continuation == 18 and a.question == old.question and a.anchors == (21, 13)
    assert a.experiences == old.experiences and not a.attempts and db.texts[a.support] == MOTIVE
    assert Experiment().next_due(renewed, frame, None) == frame.now + 2 * DAY
    frame.now = a.due
    calls, _ = await run(Experiment(), frame, db, renewed, pair={}, seq=23)
    assert all(t in calls[0].messages[0].content for t in (MOMENT, "odeurs du petit déjeuner", OPEN, MOTIVE))
    for source in (13, 21):
        assert not _sources_withdrawn(renewed, event(mc.RETRACTED.draft(item=source), 24), None).inner.aspirations


async def competition():
    frame, db, state = await spent()
    old, = frame.works
    frame.now = old.expires_at
    advance(frame, db, 21, days=1)
    state, _ = await tell(frame, db, state, 22, aspiration=idea(21, question=NEXT, cap="Construire un atlas des odeurs."))
    assert state.inner.resting == (old,)
    frame.works = state.inner.aspirations
    frame.now += DAY
    _, (data,) = await run(Experiment(), frame, db, state, seq=23)
    state = apply(state, db, frame, data, seq=24)
    frame.works = state.inner.aspirations
    frame.now += HOUR
    return frame, db, state


async def test_a_later_result_can_fund_one_private_attempt_during_the_unchanged_last_horizon(monkeypatch):
    frame, db, state = await competition()
    old, = state.inner.resting
    donor, = frame.works
    assert Experiment().next_due(state, frame, None) is None
    chosen, prompt = await tell(frame, db, state, 25, aspiration=INVEST)
    assert OPEN in prompt and "ceder=22" in prompt and "reprendre=14" in prompt
    other, a = frame.works = chosen.inner.aspirations
    assert not chosen.inner.resting and other.balance == -1 and a.balance == 1
    assert a.id == old.id and a.funded_question == a.question == old.question and not a.opening
    assert a.expires_at == old.rest_until and a.limit(12) == a.limit(2) == 3 and not a.limit(0)
    assert a.limit(2) + other.limit(2) == donor.limit(2) + old.limit(2)
    assert not inner_changes(chosen, frame, P)
    monkeypatch.setattr("mika.faculties.self.inquiries.topics", lambda *_: pytest.fail("essai local uniquement"))
    calls, (data,) = await run(Experiment(), frame, db, chosen, pair=OUTSIDE, review=REVIEW | dict(suite=NEXT), seq=26)
    assert len(calls) == 2 and WHY in calls[0].messages[0].content and OPEN in calls[0].messages[0].content
    done = apply(chosen, db, frame, data, seq=27)
    frame.works = done.inner.aspirations
    assert Experiment().next_due(done, frame, None) is None
    done, _ = await tell(frame, db, done, 28)
    assert not resting(done.inner, old.rest_until, INES)
    for source in (13, 21):
        gone = _sources_withdrawn(chosen, event(mc.RETRACTED.draft(item=source), 29), None)
        assert all(w.id != old.id for w in gone.inner.aspirations)


async def test_no_second_offer_or_revival_from_a_related_assessment_or_when_full():
    frame, db, state = await competition()
    old, = state.inner.resting
    donor, = frame.works
    assert not transfers((donor,), 0, (old,))
    assert not transfers((donor,), 2, (replace(old, roots=donor.roots),))
    assert not transfers((donor, replace(donor, id=31), replace(donor, id=32)), 2, (old,))
    for bad in (None, dict(appui=""), dict(ceder=123), dict(souvenirs=[21]), dict(question=NEXT)):
        passed, _ = await tell(frame, db, state, 25, aspiration=INVEST | bad if bad else None)
        assert passed.inner.resting == (old,) and len(passed.inner.aspirations) == 1
        assert not transfers(passed.inner.aspirations, 2, passed.inner.resting)
        assert not Experiment().next_due(passed, frame, None)
    frame.env = NS(params_of=lambda *_: SelfParams(experiment_budget=0))
    after, prompt = await tell(frame, db, state, 26, aspiration=INVEST)
    assert OPEN not in prompt and not after.inner.aspirations[0].balance


async def test_an_explicit_pass_is_not_a_failure_and_a_new_day_can_still_bring_something():
    frame, db, state = await start()
    frame.now += 3 * DAY
    _, (choice,) = await run(Experiment(), frame, db, state, pair=dict(a="", b=""), seq=15)
    hold = NS(data=choice, at=frame.now, seq=16)
    assert stopped(state, hold, None) == state
    wrong = choice.model_copy(update={"attempt": 14})
    assert stopped(frame.reserved, NS(data=wrong, at=frame.now, seq=16), None) == frame.reserved
    held = stopped(frame.reserved, hold, None)
    a, = frame.works = held.inner.aspirations
    assert a.deferred and not a.attempt and not a.comparison and a.attempts == 1
    assert not inner_changes(held, frame, P)
    assert stopped(held, hold, None) == held
    advance(frame, db, 17)
    assert Experiment().next_due(held, frame, None) is None
    renewed, _ = await tell(frame, db, held, 18, aspiration=idea(17, 14, question=NEXT, appui=MOTIVE))
    work, = renewed.inner.aspirations
    assert not work.deferred and work.due == Experiment().next_due(renewed, frame, None)


async def test_a_private_doubt_can_guide_a_later_attempt_without_becoming_a_result():
    frame, db, state = await start()
    frame.now += 3 * DAY
    hunch = "Un son lointain pourrait donner une idée de durée."
    limit = "Il me faudrait une écoute dans la pièce."
    choice = dict(a="", b="", hypothese=hunch, limite=limit)
    calls, (data,) = await run(Experiment(), frame, db, state, pair=choice)
    assert len(calls) == 1 and data.hypothesis.text == hunch and data.limitation.text == limit
    db.texts.update(hunch=hunch, limit=limit)
    held = data.model_copy(update={"hypothesis": Content(ref="hunch"), "limitation": Content(ref="limit")})
    wrong = held.model_copy(update={"about": (ALICE,)})
    assert stopped(frame.reserved, NS(data=wrong, at=frame.now, seq=16), None) == frame.reserved
    paused = stopped(frame.reserved, NS(data=held, at=frame.now, seq=16), None)
    a, = frame.works = paused.inner.aspirations
    assert a.deferred and not a.comparison and not inner_changes(paused, frame, P)
    advance(frame, db, 17)
    renewed, prompt = await tell(frame, db, paused, 18, aspiration=idea(17, 14, question=NEXT, appui=MOTIVE))
    work, = frame.works = renewed.inner.aspirations
    assert work.deferral == a.deferral and not work.deferred and hunch in prompt and limit in prompt
    frame.now = work.due
    calls, (data,) = await run(Experiment(), frame, db, renewed, seq=19)
    assert all(t in calls[0].messages[0].content for t in (hunch, limit, db.texts[a.question], NEXT))
    done = apply(renewed, db, frame, data, seq=20)
    assert not done.inner.aspirations[0].deferral


async def test_declining_cannot_create_a_finding_or_preserve_a_copied_memory():
    frame, db, state = await start()
    frame.now += 3 * DAY
    choice = dict(a="", b="", limite="Je me perds dans les odeurs du petit déjeuner.")
    _, events = await run(Experiment(), frame, db, state, pair=choice | dict(constat="Vérifié."))
    assert not events
    frame.works = state.inner.aspirations
    _, (data,) = await run(Experiment(), frame, db, state, pair=choice)
    assert not data.limitation and not data.hypothesis
