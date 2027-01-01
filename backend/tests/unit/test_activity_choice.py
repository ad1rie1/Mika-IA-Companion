"""Choix de Mika entre les essais disponibles et reprise du calendrier privé (ADR 0459)."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mika.contracts import memory as mc
from mika.contracts import runtime as rt
from mika.contracts import self_ as c
from mika.faculties.identity import IdentityParams
from mika.faculties.self import SelfParams, activities
from mika.faculties.self.experiments import Experiment, paused, started
from mika.faculties.self.inspect_evolution import _stage
from mika.kernel.clock import DAY, HOUR, MINUTE, US
from mika.kernel.events import Content, Origin, VoiceProvenance
from mika.kernel.guards import Superseded
from mika.ports.llm import LLMResponse
from mika.sim.clock import run_virtual
from tests.fixtures.mika import at_paris, boot, build
from tests.unit.test_affinity_continuity import HINT, OTHER
from tests.unit.test_affinity_continuity import two as intuitions
from tests.unit.test_aspiration_connections import FIRST, SECOND, two
from tests.unit.test_aspirations import idea
from tests.unit.test_goals import when
from tests.unit.test_personal_experiments import PAIR, QUESTION, REVIEW, apply, response, run
from tests.unit.test_personal_readings import ready

CHOOSE = dict(piste=1, extrait=SECOND, affinite=0, minutes=180)
PAUSE = CHOOSE | dict(piste=0, extrait="")


async def workshop(reverse=False):
    frame, db, state = await two(questions=True)
    frame.now += 2 * DAY
    if reverse:
        frame.works = frame.works[::-1]
        state = replace(state, inner=replace(state.inner, aspirations=frame.works))
    return frame, db, state


async def decide(frame, db, state, answer, interrupt="", process=None, seq=17):
    requests, events = [], []
    process = process or Experiment()

    async def ask(req):
        name = req.tools[0].name
        assert name == "choose_activity"
        requests.append(req)
        if interrupt == "conversation":
            frame.busy = True
        if interrupt == "withdrawal":
            frame.withdrawals += 1
        if interrupt == "revised":
            frame.works = frame.works[:1]
        if interrupt == "erased":
            db.texts.pop(frame.works[-1].ref)
        return response(name, answer) if answer is not None else None

    async def call(req):
        name = req.tools[0].name
        requests.append(req)
        return response(name, {"make_pair": PAIR, "compare_pair": REVIEW}[name])

    async def refresh():
        return frame

    async def emit(draft, *, guard):
        assert mc.WITHDRAWAL_SEQ in guard.reads
        if interrupt == "commit":
            frame.withdrawals += 1
        if not guard.predicate(frame):
            raise Superseded("choix", "interrompu")
        events.append(draft)
        if draft.type in (c.EXPERIMENT_STARTED, c.WORKSHOP_PAUSED):
            reducer = paused if draft.type == c.WORKSHOP_PAUSED else started
            frame.reserved = reducer(state, NS(data=draft.data, at=frame.now, seq=seq), None)
            frame.works = frame.reserved.inner.aspirations
            return NS(seqs=(seq,))

    await process.run(NS(frame=frame, state=state, ports={"store": db}, llm=NS(call=call),
                         run_id="atelier", emit=emit, refresh=refresh, ask=ask))
    return requests, events


@pytest.mark.parametrize("reverse", [True, False])
async def test_newer_can_win_regardless_of_order_and_only_its_contents_reach_the_work(reverse):
    frame, db, state = await workshop(reverse)
    before = {a.id: a for a in frame.works}
    assert before[14].due < before[16].due <= frame.now
    reqs, events = await decide(frame, db, state, CHOOSE | dict(piste=2 if reverse else 1))
    choice, task, review = reqs
    assert all(t in choice.messages[0].content for t in (FIRST, SECOND, QUESTION, "63 %"))
    assert SECOND in task.messages[0].content
    assert all(FIRST not in req.messages[0].content for req in (task, review))
    reservation, result = events
    assert reservation.data.aspiration == result.data.aspiration == 16
    assert reservation.data.decision.options == tuple(before)
    assert reservation.data.decision.voice.call_id == choice.call_id
    assert all(t not in reservation.data.model_dump_json() for t in (FIRST, SECOND, QUESTION))
    later = next(a for a in frame.works if a.id == 14)
    assert later == replace(before[14], reconsider_at=frame.now + 3 * HOUR)
    assert Experiment().next_due(frame.reserved, frame, None) == later.reconsider_at
    badge, _, date = _stage(later, frame, 2)
    assert badge.text == "En attente" and date.at == later.reconsider_at
    frame.now = later.reconsider_at
    calls, (data,) = await run(Experiment(), frame, db, frame.reserved, seq=19)
    assert data.aspiration == 14 and FIRST in calls[0].messages[0].content


async def test_pause_survives_a_new_process_and_does_not_spend_or_extend_anything():
    frame, db, state = await workshop()
    reqs, (pause,) = await decide(frame, db, state, PAUSE)
    assert len(reqs) == 1 and pause.type == c.WORKSHOP_PAUSED
    later = frame.now + 3 * HOUR
    assert frame.works == tuple(replace(a, reconsider_at=later) for a in state.inner.aspirations)
    assert Experiment().next_due(frame.reserved, frame, None) == later
    assert await decide(frame, db, frame.reserved, CHOOSE) == ([], [])
    for ids in ((16, 16), (14, 92)):
        assert activities.postpone(state.inner.aspirations, pause.data.model_copy(update={"options": ids}), 0,
                                   frame.now) is None
    assert activities.postpone(state.inner.aspirations, pause.data, 91, frame.now) is None
    assert activities.postpone(state.inner.aspirations, pause.data, 0, state.inner.aspirations[0].due - 1) is None
    frame.now = later
    _, events = await decide(frame, db, frame.reserved, CHOOSE)
    assert events[0].data.aspiration == 16


@pytest.mark.parametrize("bad", [None, {}, dict(extrait=FIRST), dict(piste=3), dict(piste=0), dict(affinite=1),
                                 dict(minutes=0), dict(minutes=True), dict(minutes=129601), dict(extrait="Je")])
async def test_invalid_or_unavailable_answer_never_chooses_by_default(bad):
    frame, db, state = await workshop()
    engine = Experiment()
    calls, events = await decide(frame, db, state, CHOOSE | bad if bad else bad, process=engine)
    assert len(calls) == 1 and not events
    assert engine.next_due(state, frame, None) > frame.now
    assert Experiment().next_due(state, frame, None) == frame.now


@pytest.mark.parametrize("interrupt", ["conversation", "withdrawal", "revised", "erased", "commit"])
@pytest.mark.parametrize("answer", [PAUSE, CHOOSE])
async def test_an_interrupted_choice_leaves_no_reservation_or_personal_pause(interrupt, answer):
    frame, db, state = await workshop()
    calls, events = await decide(frame, db, state, answer, interrupt)
    assert len(calls) == 1 and not events


async def test_one_unreadable_option_neither_blocks_nor_influences_the_other():
    frame, db, state = await workshop()
    db.texts.pop(frame.works[0].test_question)
    reqs, events = await decide(frame, db, state, CHOOSE | dict(extrait=FIRST))
    assert all(SECOND not in r.messages[0].content for r in reqs)
    assert events[0].data.aspiration == 14 and events[0].data.decision.options == (14,)


async def test_an_already_paid_review_is_eligible_even_at_the_limit_and_keeps_its_deadline():
    frame, db, state = await workshop()
    reader, library, _ = await ready()
    frame.views = reader.views
    db.get_events = library.get_events
    db.texts.update({r: library.texts[r] for r in ("title", "body")})
    a, b = frame.works
    voice = VoiceProvenance(call_id="atelier", persona_hash="test", role="narrative", model="essai")
    q = c.Inquiry(15, frame.views[0].topic, a.ref, voice, frame.now + HOUR, goal=5, readings=((8, 151),))
    frame.works = (replace(a, inquiry=q, attempts=2, due=frame.now + DAY), b)
    state = replace(state, inner=replace(state.inner, aspirations=frame.works))
    calls, (_,) = await decide(frame, db, state, PAUSE)
    assert "déjà engagé" in calls[0].messages[0].content
    assert frame.works[0].reconsider_at == q.until - MINUTE
    frame.now = q.until - MINUTE
    assert Experiment().pending(frame.reserved, frame)[0] == (frame.now, frame.works[0])
    draft = c.EXPERIMENT_STARTED.draft(aspiration=a.id, question_ref=a.question, resume=q.id)
    result = started(frame.reserved, NS(data=draft.data, at=frame.now, seq=18), None)
    resumed = result.inner.aspirations[0]
    assert resumed.attempts == 2 and resumed.inquiry.reviewing and not resumed.reconsider_at


@pytest.mark.parametrize("rest", [True, False])
def test_choice_is_durable_on_the_real_scheduler_and_clears_on_forgetting(tmp_path, rest):
    who, moments, ballots, tasks = "user_1", [], [], []

    async def answer(req):
        if req.role != "narrative" or not req.tools or not moments:
            return LLMResponse("[SILENCE]")
        name, prompt = req.tools[0].name, req.messages[0].content
        if name == "record_story":
            works = mind.frame().get(c.ASPIRATIONS_FOR(who))
            data = dict(recit="Des détails me reviennent.")
            if len(works) < len(moments):
                data["aspiration"] = idea(moments[-1], cap=(FIRST, SECOND)[len(works)], question=QUESTION, delai=2)
            return response(name, data)
        if name == "choose_activity":
            ballots.append(prompt)
            return response(name, PAUSE if rest else CHOOSE)
        if name == "make_pair":
            tasks.append(prompt)
            return response(name, PAIR)
        if name == "compare_pair":
            return response(name, REVIEW)
        return response(name, {})

    kernel, clock, _, _ = build(tmp_path, answer, start=at_paris(2026, 10, 6, 12))
    mind = kernel.mind

    async def scenario():
        await boot(kernel)
        try:
            await kernel.set_params("identity", IdentityParams(owners=(who,)))
            await kernel.set_params("self", SelfParams(narrative_every_us=HOUR, narrative_min_souvenirs=1))
            for text in ("J’ai suivi la piste du pain.", "La photo ne montre que les chaises."):
                draft = mc.REMEMBERED.draft(text=Content.of(text), sensitivity=2, importance=0.1,
                                            about=(who,), heard_by=(who,), told_by=(who,))
                record = await mind.append([draft], emitter="memory", correlation="vécu", origin=Origin.GENESIS)
                moments.append(record.seqs[0])
                await asyncio.sleep(1.5 * HOUR / US)
            a, b = mind.frame().get(c.ASPIRATIONS_FOR(who))
            assert not ballots and not tasks
            clock.advance_to(max(a.due, b.due) + HOUR)
            assert await when(kernel, lambda _: ballots, limit=DAY)
            await asyncio.sleep(HOUR / US)
            assert not mind.store.latest([rt.PROCESS_FAILED.name], 1)
            assert len(ballots) == 1 and FIRST in ballots[0] and SECOND in ballots[0]
            assert not tasks if rest else len(tasks) == 1 and SECOND in tasks[0] and FIRST not in tasks[0]
            works = mind.frame().get(c.ASPIRATIONS_FOR(who))
            assert sum(a.attempts for a in works) == int(not rest)
            assert sum(a.reconsider_at > clock.now() for a in works) == 1 + rest
            assert bool(mind.store.latest([c.WORKSHOP_PAUSED.name], 1)) == rest
            await mind.rebuild(["self", "memory"])
            assert mind.frame().get(c.ASPIRATIONS_FOR(who)) == works
            await kernel.forget(who)
            await mind.rebuild(["self", "memory"])
            assert not mind.frame().get(c.ASPIRATIONS_FOR(who))
        finally:
            await kernel.stop()

    run_virtual(clock, scenario)

async def with_affinities(reverse=False):
    frame, db, state = await intuitions()
    base, = state.inner.aspirations
    db.texts.update(roman=SECOND, atlas=FIRST, question=QUESTION)
    novel = replace(base, id=25, at=frame.now, due=frame.now, ref="roman", experiences=(), attempts=0,
                    question="question", attempt=0, kept=None)
    other = replace(novel, id=27, ref="atlas", roots=(27,))
    frame.works = (other, novel) if reverse else (novel, other)
    frame.reserved = replace(state, inner=replace(state.inner, aspirations=frame.works))
    return frame, db, frame.reserved


@pytest.mark.parametrize("number, quote", [(2, "un détail"), (2, "deux voix"), (1, ""), (3, "un détail")])
async def test_only_a_grounded_intuition_may_follow_the_choice_to_the_work(number, quote):
    frame, db, state = await with_affinities()
    calls, events = await decide(frame, db, state, CHOOSE | dict(affinite=number, extrait_affinite=quote), seq=28)
    assert all(t in calls[0].messages[0].content for t in (OTHER, HINT))
    if quote != "un détail" or number != 2:
        assert len(calls) == 1 and not events
        return
    choice, task, review = calls
    assert HINT in task.messages[0].content and OTHER not in task.messages[0].content
    assert all(t not in review.messages[0].content for t in (OTHER, HINT))
    assert events[-1].data.affinity_seen == state.inner.life.affinities[1].revision
    result = apply(state, db, frame, events[-1].data, seq=29)
    assert [a.consulted for a in result.inner.life.affinities] == [0, 29]


@pytest.mark.parametrize("answer", [None, PAUSE, CHOOSE])
async def test_a_single_option_is_a_real_choice_before_any_spending(answer):
    frame, db, state = await workshop()
    option = frame.works[0]
    frame.works = (option,)
    state = replace(state, inner=replace(state.inner, aspirations=frame.works))
    calls, events = await decide(frame, db, state, answer)
    assert "Essais disponibles" in calls[0].messages[0].content
    assert "Piste 2" not in calls[0].messages[0].content
    if answer is None:
        assert len(calls) == 1 and not events
    elif answer == PAUSE:
        assert len(calls) == 1 and events[0].type == c.WORKSHOP_PAUSED
        assert events[0].data.options == (option.id,)
        assert frame.works == (replace(option, reconsider_at=frame.now + 3 * HOUR),)
        assert Experiment().next_due(frame.reserved, frame, None) == frame.now + 3 * HOUR
    else:
        assert [r.tools[0].name for r in calls] == ["choose_activity", "make_pair", "compare_pair"]
        assert events[0].data.decision.options == (option.id,)
        assert frame.works[0].attempts == option.attempts + 1
