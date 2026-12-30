"""Une première question naît d'un texte plus récent que l'intuition (ADR 0434)."""

from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mika.contracts import memory as mc
from mika.faculties.self import SelfParams
from mika.faculties.self.experiments import Experiment
from mika.faculties.self.inner import _sources_withdrawn, gather, inner_changes
from mika.faculties.self.studies import opportunities, shelf
from mika.kernel.clock import DAY, HOUR
from tests.fixtures.memory import event
from tests.unit import test_aspiration_connections as connections
from tests.unit.test_aspiration_connections import FIRST, LINK, NEW, REASON, SECOND, TRY, assessed
from tests.unit.test_aspiration_resumption import new_page
from tests.unit.test_inner_story import tell, write
from tests.unit.test_knowledge_coherence import Store
from tests.unit.test_personal_experiments import NEXT, apply, response, run
from tests.unit.test_personal_readings import ASSESSMENT, HOPE, QUOTE, RESULT, TEXT, TITLE, ready
from tests.unit.test_self_story import INES, P

PICK = dict(reprendre=22, lecture=25, attente=HOPE, question=TRY)


async def intuition(*, inherited=()):
    frame, db, state = await assessed()
    if inherited:
        a, b = frame.works
        frame.works = (replace(a, documents=tuple((a.id, k) for k in inherited)), b)
        state = replace(state, inner=replace(state.inner, aspirations=frame.works))
    reader, _, _ = await ready()
    frame.views = reader.views
    state, _ = await tell(frame, db, state, 22, aspiration=LINK | dict(souvenirs=[], question="", jours=90))
    frame.works = state.inner.aspirations
    db.texts.update(title=TITLE, body=TEXT)
    frame.now += 21 * DAY
    return frame, db, state


async def test_one_title_for_three_paths_and_one_private_study_before_any_follow_up():
    frame, db, state = await intuition()
    a, *parents = frame.works
    assert a.reading_after == 22 and not a.test_question and not list(opportunities(frame, a, 2))
    assert not inner_changes(state, frame, P)
    new_page(frame, db, 25)
    assert inner_changes(state, frame, P) == 1
    selected, prompt = await tell(frame, db, state, 26, relecture=PICK)
    assert prompt.count(TITLE) == 1 and all(t in prompt for t in (FIRST, SECOND, NEW, REASON, "[25]"))
    assert not any(t in prompt for t in (TEXT, HOPE, TRY))
    b, *others = frame.works = selected.inner.aspirations
    assert all(v.offered == ((25, 252),) for v in frame.works)
    assert all(not v.inquiry and v.attempts == 1 for v in others)
    assert b.inquiry.local and b.inquiry.until == a.expires_at == min(v.expires_at for v in parents)
    assert b.attempts == 1 and not b.question and not b.opening and not b.aim.sources
    assert db.texts[b.test_question] == TRY and db.texts[b.inquiry.expectation] == HOPE
    assert (b.at, b.id, b.aim, b.anchors) == (a.at, a.id, a.aim, a.anchors)
    assert not list(opportunities(frame, b, 2))
    calls, (data,) = await run(Experiment(), frame, db, selected, pair=RESULT | dict(suite=NEXT), seq=27)
    assert [r.tools[0].name for r in calls] == ["review_reading"]
    body = calls[0].messages[0].content
    assert all(t in body for t in (NEW, REASON, TRY, HOPE, TEXT)) and FIRST not in body and SECOND not in body
    assert data.reading == 25 and TEXT[slice(*data.passage)] == QUOTE
    after = apply(selected, db, frame, data, seq=28)
    child, *_ = frame.works = after.inner.aspirations
    assert not child.inquiry and not child.opening and not child.comparison.searched
    assert child.comparison.question == b.test_question and child.comparison.expectation == b.inquiry.expectation
    assert child.attempts == 1 and child.expires_at == a.expires_at and child.documents == ((22, 252),)
    assert not child.reading_after and db.texts[child.question] == NEXT and not shelf(frame, db, child)
    frame.now += HOUR
    reviewed, prompt = await tell(frame, db, after, 29)
    assert NEXT in prompt and ASSESSMENT in prompt and TRY not in prompt and HOPE not in prompt
    frame.works = reviewed.inner.aspirations
    frame.now = child.due
    calls, (data,) = await run(Experiment(), frame, db, reviewed, seq=30)
    assert [r.tools[0].name for r in calls] == ["make_pair", "compare_pair"]
    resumed = apply(reviewed, db, frame, data, seq=31).inner.aspirations[0]
    assert resumed.paused and resumed.attempts == 2 and resumed.expires_at == a.expires_at
    new_page(frame, db, 33, 402)
    assert not list(opportunities(frame, resumed, 2))


async def test_the_intuition_can_stand_alone_after_the_original_memories_leave_the_window(monkeypatch):
    monkeypatch.setattr(connections, "her_life", Store)
    frame, db, state = await intuition()
    a, *_ = frame.works
    frame.works = (a,)
    state = replace(state, inner=replace(state.inner, aspirations=(a,)))
    assert not gather(frame, db, state, P, INES).shared
    new_page(frame, db, 25)
    selected, prompt = await tell(frame, db, state, 26, relecture=PICK)
    assert TITLE in prompt and NEW in prompt and FIRST not in prompt and SECOND not in prompt
    child, = selected.inner.aspirations
    assert child.inquiry and child.anchors == a.anchors
    assert set(a.lineage.requirements) <= set(child.lineage.requirements)
    db.put(mc.RETRACTED.draft(item=13), 27, frame.now)
    # Même avec un état du récit en retard, la source est réexaminée avant de montrer l’intuition.
    voice, drafts = await write(response("record_story", dict(recit="Un jour.", relecture=PICK)),
                                frame=frame, db=db, state=state)
    assert not voice.requests and not drafts


async def test_a_verified_pause_keeps_its_first_question_and_the_original_deadline():
    frame, db, state = await intuition()
    new_page(frame, db, 25)
    selected, _ = await tell(frame, db, state, 26, relecture=PICK)
    a, *_ = frame.works = selected.inner.aspirations
    _, (data,) = await run(Experiment(), frame, db, selected, pair=RESULT, seq=27)
    after = apply(selected, db, frame, data, seq=28)
    b, *_ = frame.works = after.inner.aspirations
    assert b.paused and b.reading_after == 28 and not b.test_question
    frame.now += DAY
    new_page(frame, db, 30, 600)
    second, prompt = await tell(frame, db, after, 31, relecture=dict(reprendre=22, lecture=30, attente="De quoi douter ?"))
    resumed, *_ = frame.works = second.inner.aspirations
    assert TRY in prompt and ASSESSMENT in prompt and not resumed.inquiry.question
    assert resumed.test_question == a.test_question and resumed.attempts == 2 and resumed.inquiry.until == a.expires_at
    _, (data,) = await run(Experiment(), frame, db, second, pair=RESULT | dict(suite=NEXT, delai=60), seq=32)
    final = apply(second, db, frame, data, seq=33)
    assert not final.inner.aspirations[0].question and Experiment().next_due(final, frame, None) is None


async def test_neither_an_old_title_nor_a_parent_document_can_fund_the_first_question():
    frame, db, _ = await intuition(inherited=(252,))
    a = frame.works[0]
    assert a.known_documents == {252}
    new_page(frame, db, 22, 381)
    assert not list(opportunities(frame, a, 2))
    new_page(frame, db, 25, 252)
    assert not list(opportunities(frame, a, 2)) and not shelf(frame, db, a)
    new_page(frame, db, 27, 419)
    assert not list(opportunities(frame, a, 0))
    assert [s.reading for s in opportunities(frame, a, 2)] == [27]
    frame.now = a.expires_at
    assert not list(opportunities(frame, a, 2))


@pytest.mark.parametrize("change", [None, dict(question=""), dict(question="?!"), dict(question=HOPE),
                                    dict(question=TITLE), dict(question=REASON), dict(question="Inès aimerait ?"),
                                    dict(attente=NEW), dict(reprendre=14), dict(lecture=24)])
async def test_the_first_question_cannot_be_imposed_or_replace_a_paused_one(change):
    frame, db, state = await intuition()
    new_page(frame, db, 25)
    after, _ = await tell(frame, db, state, 26, relecture=PICK | change if change else None)
    a, *parents = after.inner.aspirations
    assert a.offered == ((25, 252),) and not a.inquiry and not a.attempts
    assert not any(v.inquiry for v in parents) and not inner_changes(after, frame, P)
    assert Experiment().next_due(after, frame, None) is None


@pytest.mark.parametrize("stop", ["budget", "expired", "missing", "retraction", "invalid", "changed", "interrupt"])
async def test_a_failed_first_reading_cannot_turn_into_another_kind_of_experiment(stop):
    frame, db, state = await intuition()
    new_page(frame, db, 25)
    selected, _ = await tell(frame, db, state, 26, relecture=PICK)
    a, *_ = frame.works = selected.inner.aspirations
    if stop == "budget":
        frame.env = NS(params_of=lambda *_: SelfParams(experiment_budget=0))
    elif stop == "expired":
        frame.now = a.expires_at
    elif stop == "missing":
        db.texts.pop("body")
    elif stop == "retraction":
        selected = _sources_withdrawn(selected, event(mc.RETRACTED.draft(item=15), 27), None)
        assert a not in selected.inner.aspirations
    elif stop == "changed":
        new_page(frame, db, 28, 444)
    invalid = RESULT | dict(extrait="Une citation inventée.")
    calls, events = await run(Experiment(), frame, db, selected, pair=invalid if stop == "invalid" else RESULT,
                              seq=29, withdraw=int(stop == "interrupt"))
    assert not events
    assert [r.tools[0].name for r in calls] == (["review_reading"] if stop in ("interrupt", "invalid") else [])
    frame.now += DAY
    assert Experiment().next_due(frame.reserved if calls or stop == "missing" else selected, frame, None) is None


async def test_even_an_invalid_first_question_is_private():
    frame, db, state = await intuition()
    new_page(frame, db, 25)
    for proposal in (PICK, PICK | dict(lecture=0)):
        _, drafts = await write(response("record_story", dict(recit=TRY, relecture=proposal)),
                                frame=frame, db=db, state=state)
        assert not drafts
