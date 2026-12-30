"""Des choix motivés par l'expérience, sans échelle de réussite ni catalogue de sujets (ADR 0430)."""

from types import SimpleNamespace as NS

import pytest

from mika.contracts import memory as mc
from mika.contracts import self_ as c
from mika.faculties.self import SelfParams
from mika.faculties.self.experiments import Experiment
from mika.faculties.self.inner import _sources_withdrawn, inner_changes
from mika.kernel.clock import DAY, HOUR
from tests.fixtures.memory import event
from tests.unit.test_aspirations import advance, idea
from tests.unit.test_inner_story import tell
from tests.unit.test_personal_experiments import (
    ASSESSMENT,
    FINDING,
    FIRST,
    NEXT,
    QUESTION,
    REVIEW,
    SECOND,
    apply,
    run,
    start,
)
from tests.unit.test_personal_readings import HOPE, PLAN, QUOTE, RESULT, TEXT, ready
from tests.unit.test_self_story import P

LIMIT = "Il manque une heure de référence, je ne peux rien en tirer sur le rythme."
OTHER = "Comment évoquer le temps avec un seul bruit ?"


@pytest.mark.parametrize("follow", ["", OTHER])
async def test_an_inconclusive_reading_can_end_this_path_or_change_method_without_inventing_a_finding(follow):
    frame, db, state = await ready()
    review = RESULT | dict(impression="", bilan=LIMIT, suite=follow, delai=6)
    calls, (data,) = await run(Experiment(), frame, db, state, pair=PLAN, review=review)
    assert len(calls) == 2 and data.finding is None and data.assessment.text == LIMIT
    after = apply(state, db, frame, data, seq=16)
    a, = after.inner.aspirations
    assert a.attempts == 1 and not a.comparison.finding and a.documents == ((a.id, 151),)
    assert inner_changes(after, frame, P) >= 1
    frame.now += HOUR
    viewed, prompt = await tell(frame, db, after, 17)
    assert LIMIT in prompt and all(t not in prompt for t in (TEXT, HOPE, QUOTE, RESULT["impression"]))
    assert not viewed.inner.aspirations[0].pending_review
    if not follow:
        frame.now += 3 * DAY
        assert Experiment().next_due(viewed, frame, None) is None
        assert not a.question and not a.due
        return
    assert Experiment().next_due(viewed, frame, None) == a.due == frame.now - HOUR + 6 * DAY
    frame.now = a.due
    frame.works = viewed.inner.aspirations
    calls, (data,) = await run(Experiment(), frame, db, viewed, seq=18)
    assert [r.tools[0].name for r in calls] == ["make_pair", "compare_pair"]
    for request in calls:
        text = request.messages[0].content
        assert all(t in text for t in (QUESTION, LIMIT, OTHER))
        assert not any(t in text for t in (TEXT, HOPE, QUOTE))
    final = apply(viewed, db, frame, data, seq=19)
    a, = final.inner.aspirations
    assert [r.id for r in a.experiences] == [16, 19] and a.attempts == 2
    assert a.pending_review and not a.experiences[0].pending
    assert not _sources_withdrawn(final, event(mc.RETRACTED.draft(item=13), 20), None).inner.aspirations


async def test_a_revised_aspiration_remembers_why_it_stopped_before_choosing_what_to_try():
    frame, db, state = await start()
    frame.now += 2 * DAY
    _, (data,) = await run(Experiment(), frame, db, state)
    after = apply(state, db, frame, data, seq=16)
    assert Experiment().next_due(after, frame, None) is None
    advance(frame, db, 17, days=14)
    revised, prompt = await tell(frame, db, after, 18, aspiration=idea(17, 14, question=NEXT, partage=ASSESSMENT,
                                                                 appui="Le thym du soir me donne un nouveau repère."))
    a, = revised.inner.aspirations
    assert not a.opening and not a.attempts and a.id == 18 and not a.pending_review
    assert ASSESSMENT in prompt and FIRST not in prompt and SECOND not in prompt
    frame.works = (a,)
    frame.now = a.due
    calls, (data,) = await run(Experiment(), frame, db, revised, pair=dict(a="Les vitres tintent.", b="Le torchon glisse."),
                               review=dict(extrait_a="vitres", extrait_b="torchon", bilan=LIMIT,
                                           impression="", abandonner=True), seq=19)
    for request in calls:
        text = request.messages[0].content
        assert all(t in text for t in (QUESTION, NEXT, FINDING, ASSESSMENT))
        assert FIRST not in text and SECOND not in text
    assert not apply(revised, db, frame, data, seq=20).inner.aspirations


@pytest.mark.parametrize("change", [dict(bilan=" "), dict(bilan="Inès tranchera."), dict(bilan=FIRST),
                                    dict(bilan=SECOND), dict(bilan=None), dict(bilan=LIMIT, impression="Inès décidera."),
                                    dict(bilan=LIMIT, impression="", suite=NEXT, abandonner=True)])
async def test_a_new_decision_needs_a_private_assessment_and_consistent_intent(change):
    frame, db, state = await start()
    frame.now += 2 * DAY
    _, events = await run(Experiment(), frame, db, state, review=REVIEW | change)
    assert not events and not frame.reserved.inner.aspirations[0].experiences


@pytest.mark.parametrize("change", [dict(bilan=QUOTE), dict(bilan=TEXT), dict(bilan=HOPE),
                                    dict(bilan=LIMIT, impression="", extrait="Une phrase inventée")])
async def test_a_limit_still_needs_a_real_passage_without_copying_the_source(change):
    frame, db, state = await ready()
    _, events = await run(Experiment(), frame, db, state, pair=PLAN, review=RESULT | change)
    assert not events


async def test_legacy_journals_keep_the_impression_without_inventing_a_reason():
    frame, db, state = await start()
    frame.now += 2 * DAY
    _, (data,) = await run(Experiment(), frame, db, state, review=REVIEW | dict(suite=NEXT))
    old = c.Compared.model_validate_json(data.model_dump_json(exclude={"assessment"}))
    after = apply(state, db, frame, old, seq=16)
    a, = after.inner.aspirations
    assert not a.comparison.assessment and a.pending_review
    frame.works = (a,)
    frame.now = a.due
    calls, _ = await run(Experiment(), frame, db, after, seq=17)
    text = calls[0].messages[0].content
    assert FINDING in text and QUESTION in text and NEXT in text and ASSESSMENT not in text


async def test_a_month_of_experiments_has_bounded_context_and_only_shown_reviews_are_acknowledged():
    frame, db, state = await start()
    frame.env = NS(params_of=lambda *_: SelfParams(experiment_budget=5))
    for i in range(5):
        a, = frame.works = state.inner.aspirations
        frame.now = a.due
        pair = dict(a=f"Les tasses tintent {i} fois.", b=f"Le torchon tombe {i} fois.")
        review = dict(extrait_a="tasses", extrait_b="torchon", bilan=f"La piste {i} mérite un autre rythme.",
                      impression="", suite=NEXT, delai=7)
        calls, (data,) = await run(Experiment(), frame, db, state, pair=pair, review=review, seq=15 + i * 2)
        text = calls[0].messages[0].content
        assert [j for j in range(5) if f"La piste {j}" in text] == list(range(max(0, i - 3), i))
        state = apply(state, db, frame, data, seq=16 + i * 2)
    a, = state.inner.aspirations
    assert a.attempts == 5 and len(a.experiences) == 3 and Experiment().next_due(state, frame, None) is None
    frame.now += HOUR
    after, prompt = await tell(frame, db, state, 25)
    assert [i for i in range(5) if f"La piste {i}" in prompt] == [2, 3, 4]
    assert not after.inner.aspirations[0].pending_review
    assert inner_changes(after, frame, P) == 0
