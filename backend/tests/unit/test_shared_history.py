"""La mémoire d'un lien se révise à deux, sans choisir d'elle-même de reprendre contact (ADR 0443)."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import date, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from mika.app.handmade import Look
from mika.app.handmade.person.knowledge import shared_history
from mika.contracts import memory as mc
from mika.contracts import runtime as rt
from mika.contracts import social as c
from mika.faculties.memory.faculty import FEEDBACK_KEPT, Dialogue, Feedback, initiative_scopes
from mika.faculties.memory.params import MemoryParams
from mika.faculties.social import SocialParams
from mika.faculties.social.history import TOOL, Moment, Reading, _window, interpret
from mika.kernel.clock import DAY, HOUR, US
from mika.kernel.episode import Outcome
from mika.kernel.events import Content, Origin
from mika.ports.llm import LLMResponse, ToolCall
from mika.runtime.pipeline import EpisodeRequest
from mika.sim.clock import run_virtual
from mika.vocab.episodes import Kind
from tests.fixtures.memory import chat
from tests.fixtures.mika import at_paris, befriend, boot, build, connect

PERSON = "user_2"
OTHER = "user_3"
FIRST = "Elle a renchéri sur mon histoire de concours."
SECOND = "Elle a décerné le carton à sa tarte brûlée."
THIRD = "Elle a précisé que le jeu la blesse quand elle ne le lance pas."
SHARED = "Nos médailles absurdes me semblent une façon de rire ensemble de nos ratés."
CHANGED = "Je pensais que les médailles nous amusaient toujours, mais il compte aussi qui lance le jeu."


def reading(text=SHARED, *pairs):
    return {"impression": text, "appuis": [{"passage": i, "extrait": quote}
                                           for i, quote in (pairs or [(1, FIRST), (2, SECOND)])]}


def moment(i, text):
    return Moment(mc.ReactionRef(i, i * DAY, str(i), reaction=10 * i, entry=10 * i + 1),
                  date(2026, 1, 1) + timedelta(days=i), "Le concours.", text)


def test_two_different_dates_and_verbatim_evidence_even_when_a_memory_was_reinforced():
    a, b, d = (moment(i, text) for i, text in enumerate((FIRST, SECOND, THIRD), 1))
    same = replace(d, note=replace(d.note, item=b.note.item))
    original = Reading.model_validate(reading())
    empty = "", ()
    assert interpret(original, [a, b]) == (SHARED, (10, 20))
    assert interpret(original, [a, replace(b, day=a.day)]) == empty
    assert interpret(original, [a, b, same]) == empty
    revised = Reading.model_validate(reading(CHANGED, (1, FIRST), (3, THIRD)))
    assert interpret(revised, [a, b, same]) == (CHANGED, (10, 30))
    duplicated = Reading.model_validate(reading(SHARED, (2, "Le concours."), (3, "Le concours.")))
    assert interpret(duplicated, [a, b, same]) == empty
    for pairs in [[(1, FIRST), (1, FIRST)], [(1, FIRST), (2, FIRST)], [(1, FIRST), (4, THIRD)],
                  [(1, FIRST), (2, SECOND), (3, "citation inventée")]]:
        assert interpret(Reading.model_validate(reading(SHARED, *pairs)), [a, b, d]) == empty
    assert interpret(Reading.model_validate(reading("Elle est mariée.")), [a, b]) == empty
    assert interpret(Reading(impression="", appuis=[]), [a, b]) == empty


def test_window_retains_prior_evidence_and_late_arrivals_in_lived_order():
    notes = [moment(i, "x").note for i in range(1, 30)]
    notes[2] = replace(notes[2], entry=999)
    previous = c.History(10, DAY, 50, "r", (), (10, 20))
    tz = ZoneInfo("Europe/Paris")
    kept = _window(tuple(notes), previous, tz)
    assert len(kept) == mc.HISTORY_WINDOW and kept[:3] == notes[:3] and kept[-1] == notes[-1]
    assert _window(tuple(replace(f, at=DAY) for f in notes), previous, tz) == []


async def remember(mind, text, days_ago, person=PERSON, *, emotion=None):
    action = mind.frame().seq - 1
    pair = action, action + 1
    draft = mc.REMEMBERED.draft(text=Content.of("Le concours de médailles. " + text),
                                lesson=Content.of(text), lived=True, scopes=initiative_scopes(["need_social"], None),
                                sensitivity=2, importance=0.8, heard_by=(person,), about=(person,),
                                told_by=(person,), exchange=pair, sources=pair,
                                reaction_at=mind.clock.now() - days_ago * DAY, emotion=emotion)
    last = await mind.append([draft], emitter="memory", correlation="retour", origin=Origin.GENESIS)
    return last.seqs[0]


@pytest.mark.parametrize("kind", [Kind.REPLY, Kind.INITIATIVE])
@pytest.mark.parametrize("correct", [False, True])
@pytest.mark.parametrize("overflow", [False, True])
def test_history_reaches_a_private_exchange_and_follows_both_sources_through_delivery(tmp_path, kind, correct, overflow):
    inputs, prompts = [], []
    writing, release = asyncio.Event(), asyncio.Event()

    async def respond(req):
        if req.tools and req.tools[0].name == TOOL:
            inputs.append(req.messages[-1].content)
            return LLMResponse("", tool_calls=(ToolCall("1", TOOL, reading()),))
        if req.role in ("initiative", "reply"):
            prompts.append("\n".join(m.content for m in req.messages))
            if SHARED in prompts[-1]:
                writing.set()
                await release.wait()
        return LLMResponse("Je pensais à toi.")

    kernel, clock, _, _ = build(tmp_path, respond, start=at_paris(2026, 12, 12, 14, 0))

    async def scenario():
        await boot(kernel)
        mind = kernel.mind
        try:
            for person, name in [(PERSON, "Lou"), (OTHER, "Marc")]:
                await befriend(kernel, person)
                await connect(kernel, person, name)
            source = await remember(mind, FIRST, 35)
            await remember(mind, "Son propre souvenir privé.", 21, OTHER)
            await remember(mind, SECOND, 7)
            await asyncio.sleep(90)
            assert len(inputs) == 1 and FIRST in inputs[0] and SECOND in inputs[0] and "propre souvenir" not in inputs[0]
            kept = mind.frame().get(c.HISTORY_FOR(PERSON))
            assert kept and not mind.frame().get(c.HISTORY_FOR(OTHER))
            assert mind.store.content([kept.ref])[kept.ref] == SHARED
            if overflow:
                await flood(mind)
                assert not mind.frame().get(mc.FEEDBACK_TO(PERSON))
                assert mind.frame().get(c.HISTORY_FOR(PERSON)) == kept

            def inspect():
                frame = mind.frame()
                return shared_history(Look(SimpleNamespace(kernel=kernel), frame, frame.now, 0,
                                           None, mind.store.content, None), PERSON)

            assert [n["text"] for n in inspect()["notes"]] == [FIRST, SECOND]
            assert all(SHARED not in e.data for e in mind.store.read())
            await mind.rebuild(["social", "memory"])
            assert mind.frame().get(c.HISTORY_FOR(PERSON)) == kept
            await kernel.lanes.submit(EpisodeRequest(kind=kind, target=OTHER, reason="need_social"))
            assert SHARED not in prompts[-1]
            pending = kernel.lanes.submit(EpisodeRequest(kind=kind, target=PERSON, reason="need_social"))
            await asyncio.wait_for(writing.wait(), 30)
            assert prompts[-1].count(SHARED) == 1
            if correct:
                await mind.append([mc.RETRACTED.draft(item=source)], emitter="memory",
                                  correlation="correction", origin=Origin.GENESIS)
                assert not mind.frame().get(c.HISTORY_FOR(PERSON)) and not inspect()
            release.set()
            result = await pending
            if correct:
                assert result.outcome == Outcome.SUPERSEDED and result.utterance_seq is None
            else:
                assert result.outcome == Outcome.DONE
                sent = mind.decode(mind.store.latest([rt.UTTERANCE.name], 1)[0])
                assert mc.provenance_of(kept.revision, c.HISTORY_PROVENANCE) in sent.data.provenance
            await kernel.forget(PERSON)
            await mind.rebuild(["social", "memory"])
            assert PERSON not in mind.frame().state("social").histories
            assert not mind.frame().get(mc.HISTORY_INPUTS(PERSON))
            assert not mind.store.content([kept.ref]).get(kept.ref)
        finally:
            release.set()
            await kernel.stop()

    run_virtual(clock, scenario)


def test_new_reactions_suspend_revise_then_retire_the_history_without_self_confirmation(tmp_path):
    inputs = []
    answers = [reading(), reading(CHANGED, (1, FIRST), (3, THIRD)), {"impression": "", "appuis": []}]

    async def respond(req):
        if req.tools and req.tools[0].name == TOOL:
            inputs.append(req.messages[-1].content)
            return LLMResponse("", tool_calls=(ToolCall("1", TOOL, answers[len(inputs) - 1]),))
        return LLMResponse("Un mot.")

    kernel, clock, _, _ = build(tmp_path, respond, start=at_paris(2026, 12, 12, 14, 0))

    async def scenario():
        await boot(kernel)
        mind = kernel.mind
        try:
            await kernel.set_params("social", SocialParams(profile_interval_us=HOUR))
            await befriend(kernel, PERSON)
            await connect(kernel, PERSON, "Lou")
            await remember(mind, FIRST, 35)
            await asyncio.sleep(90)
            assert not inputs
            await remember(mind, SECOND, 28)
            await asyncio.sleep(90)
            before = mind.frame().get(c.HISTORY_FOR(PERSON))
            assert before and len(inputs) == 1
            await remember(mind, THIRD, 7)
            assert not mind.frame().get(c.HISTORY_FOR(PERSON))
            await asyncio.sleep(HOUR / US + 90)
            after = mind.frame().get(c.HISTORY_FOR(PERSON))
            assert after and after.revision != before.revision
            assert mind.store.content([after.ref])[after.ref] == CHANGED
            assert FIRST in inputs[-1] and THIRD in inputs[-1] and SHARED not in inputs[-1]
            await remember(mind, "Elle me demande de laisser tomber ces médailles.", 0)
            await asyncio.sleep(3 * HOUR / US)
            assert len(inputs) == 3 and CHANGED not in inputs[-1]
            assert not mind.frame().get(c.HISTORY_FOR(PERSON))
            assert not mind.frame().state("social").histories[PERSON].ref
            await mind.rebuild(["social", "memory"])
            assert not mind.frame().get(c.HISTORY_FOR(PERSON))
        finally:
            await kernel.stop()

    run_virtual(clock, scenario)


def test_a_withdrawal_while_the_model_reads_prevents_storing_the_impression(tmp_path):
    writing, release = asyncio.Event(), asyncio.Event()

    async def respond(req):
        if req.tools and req.tools[0].name == TOOL:
            writing.set()
            await release.wait()
            return LLMResponse("", tool_calls=(ToolCall("1", TOOL, reading()),))
        return LLMResponse("Un mot.")

    kernel, clock, _, _ = build(tmp_path, respond)

    async def scenario():
        await boot(kernel)
        mind = kernel.mind
        try:
            await befriend(kernel, PERSON)
            await connect(kernel, PERSON, "Lou")
            source = await remember(mind, FIRST, 7)
            await remember(mind, SECOND, 0)
            await asyncio.wait_for(writing.wait(), 30)
            await mind.append([mc.RETRACTED.draft(item=source)], emitter="memory",
                              correlation="correction", origin=Origin.GENESIS)
            release.set()
            await asyncio.sleep(90)
            assert not mind.store.latest([c.HISTORY_REVISED.name], 1)
            assert not mind.frame().get(c.HISTORY_FOR(PERSON))
        finally:
            release.set()
            await kernel.stop()

    run_virtual(clock, scenario)


async def flood(mind, person=OTHER):
    for n in range(FEEDBACK_KEPT + 2):
        await remember(mind, f"Son propre souvenir privé numéro {n}.", 0, person)


def test_an_old_cue_survives_other_conversations_a_restart_and_a_new_interpretation(tmp_path):
    inputs, prompts = [], []

    def respond(req):
        if req.tools and req.tools[0].name == TOOL:
            inputs.append(req.messages[-1].content)
            result = reading(CHANGED, (1, FIRST), (3, THIRD)) if THIRD in inputs[-1] else reading()
            return LLMResponse("", tool_calls=(ToolCall("1", TOOL, result),))
        if req.role == "reply":
            prompts.append("\n".join(m.content for m in req.messages))
        return LLMResponse("Un mot.")

    kernel, clock, llm, _ = build(tmp_path, respond, start=at_paris(2026, 1, 21, 14, 0))

    async def first():
        await boot(kernel)
        mind = kernel.mind
        try:
            await befriend(kernel, PERSON)
            await connect(kernel, PERSON, "Lou")
            await remember(mind, FIRST, 9, emotion="happy")
            await flood(mind)
            await remember(mind, SECOND, 0)
            await asyncio.sleep(90)
            assert len(inputs) == 1 and FIRST in inputs[0] and "propre souvenir" not in inputs[0]
            assert inputs[0].count("Ce que j'avais ressenti alors") == 1
            await flood(mind)
            assert not mind.frame().get(mc.FEEDBACK_TO(PERSON))
            assert mind.frame().get(c.HISTORY_FOR(PERSON))
            assert len(mind.frame().get(mc.HISTORY_INPUTS(OTHER))) <= mc.HISTORY_WINDOW
        finally:
            await kernel.stop()

    run_virtual(clock, first)
    clock.advance_to(at_paris(2026, 9, 21, 14, 0))
    again, _, _, _ = build(tmp_path, respond, clock=clock, llm=llm)

    async def second():
        await boot(again)
        mind = again.mind
        try:
            await connect(again, PERSON, "Lou", connection="retour")
            await asyncio.sleep(60)
            assert len(inputs) == 1
            assert mind.frame().get(c.HISTORY_FOR(PERSON))
            await chat(again, PERSON, ["Tu te souviens du concours de médailles et de ma tarte brûlée ?"])
            assert prompts[-1].count(SHARED) == 1
            await remember(mind, THIRD, 0)
            assert not mind.frame().get(c.HISTORY_FOR(PERSON))
            await asyncio.sleep(90)
            assert len(inputs) == 2 and THIRD in inputs[-1] and FIRST in inputs[-1] and SHARED not in inputs[-1]
            assert "2026-01-12" in inputs[-1] and "2026-09-21" in inputs[-1]
            after = mind.frame().get(c.HISTORY_FOR(PERSON))
            assert after and mind.store.content([after.ref])[after.ref] == CHANGED
            await mind.rebuild(["memory", "social"])
            assert mind.frame().get(c.HISTORY_FOR(PERSON)) == after
        finally:
            await again.stop()

    run_virtual(clock, second)


def test_a_busy_day_keeps_the_older_date_and_the_last_word_on_each_memory():
    earlier = moment(1, FIRST).note
    today = [replace(moment(i, SECOND).note, at=100 * DAY + i, item=i % 6 + 2) for i in range(2, 102)]
    kept = (earlier,)
    for f in today:
        kept = mc.across_time((*kept, f))
        assert len(kept) <= mc.HISTORY_WINDOW
    assert earlier in kept
    delayed = replace(moment(103, THIRD).note, entry=2000, at=50 * DAY, reaction=15, item=today[-1].item)
    kept = mc.across_time((*kept, delayed), anchors=tuple(f.reaction for f in today))
    assert len(kept) == mc.HISTORY_WINDOW
    assert delayed in kept and today[-1] in kept
    last = {note.item: note for note in today}
    assert all(last[f.item] in kept for f in kept if f.item in last)


def test_a_correction_to_a_reviewed_memory_survives_a_busy_day_before_the_next_reading():
    earlier = moment(1, FIRST).note
    link = Dialogue(reviewed=(earlier,))
    for i in range(2, 60):
        item = earlier.item if i <= 3 else i
        link = link.add(Feedback(10 * i + 1, item, PERSON, 10 * i, str(i), 2 * DAY, ()))
    assert len(link.pending) == mc.HISTORY_WINDOW
    assert [f.reaction for f in link.pending if f.item == earlier.item] == [30]


@pytest.mark.parametrize("automatic,withdraw", [(False, False), (False, True), (True, False)])
def test_deliberate_search_recovers_the_same_reading_once_under_the_delivery_guard(tmp_path, automatic, withdraw):
    prompts = []
    writing, release = asyncio.Event(), asyncio.Event()

    async def respond(req):
        if req.tools and req.tools[0].name == TOOL:
            return LLMResponse("", tool_calls=(ToolCall("1", TOOL, reading()),))
        if req.role == "reply":
            prompts.append("\n".join(m.content for m in req.messages))
            if not any(m.role == "tool" for m in req.messages):
                args = {"query": "concours de médailles", "quand": "décembre 2026"}
                return LLMResponse("", tool_calls=(ToolCall("s1", "memory_search", args),), stop="tool_use")
            writing.set()
            await release.wait()
        return LLMResponse("Un mot.")

    kernel, clock, _, _ = build(tmp_path, respond, start=at_paris(2026, 12, 12, 14, 0))

    async def scenario():
        await boot(kernel)
        mind = kernel.mind
        try:
            if not automatic:
                await kernel.set_params("memory", MemoryParams(max_person_items=0))
            await befriend(kernel, PERSON)
            await connect(kernel, PERSON, "Lou")
            source = await remember(mind, FIRST, 10)
            await remember(mind, SECOND, 1)
            await asyncio.sleep(90)
            await flood(mind)
            history = mind.frame().get(c.HISTORY_FOR(PERSON))
            assert history and not mind.frame().get(mc.FEEDBACK_TO(PERSON))
            pending = kernel.lanes.submit(EpisodeRequest(kind=Kind.REPLY, target=PERSON, reason="need_social"))
            await asyncio.wait_for(writing.wait(), 30)
            assert (SHARED in prompts[0]) is automatic
            assert prompts[-1].count(SHARED) == 1
            if withdraw:
                await mind.append([mc.RETRACTED.draft(item=source)], emitter="memory",
                                  correlation="correction", origin=Origin.GENESIS)
            release.set()
            result = await pending
            if withdraw:
                assert result.outcome == Outcome.SUPERSEDED and result.utterance_seq is None
            else:
                assert result.outcome == Outcome.DONE
                sent = mind.decode(mind.store.latest([rt.UTTERANCE.name], 1)[0])
                assert mc.provenance_of(history.revision, c.HISTORY_PROVENANCE) in sent.data.provenance
        finally:
            release.set()
            await kernel.stop()

    run_virtual(clock, scenario)
