"""L’attention persiste par choix de la voix, et seulement devant ses sources présentes."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mika.contracts import attention as ac
from mika.contracts import memory as mc
from mika.contracts import social as sc
from mika.faculties.attention import AttentionParams, AttentionState
from mika.faculties.attention.faculty import Lingering, lingering
from mika.faculties.attention.focus import focus
from mika.inspector.pages.why import focus_summary
from mika.kernel.clock import HOUR
from mika.kernel.events import Content, Origin
from mika.kernel.registry import ArbitrationPolicy
from mika.ports.llm import LLMRequest, LLMResponse
from mika.runtime import pipeline
from mika.runtime.focus import highlight
from mika.sim.clock import run_virtual
from mika.vocab.episodes import Kind, Role
from tests.fixtures.memory import Script
from tests.fixtures.mika import befriend, boot, build, connect, said
from tests.unit.test_selective_attention import PERSON, private, reading, thoughts


def choice(now=(), keep=(), drop=()):
    return LLMResponse(json.dumps({"focus": now, "linger": keep, "release": drop}))


def context(*, age=0, person=PERSON, sources=("memory:1",)):
    frame = private()
    frame.audience = replace(frame.audience, person=person)
    frame.now = age
    frame.state = lambda key: AttentionState(lingering=(Lingering(PERSON, sources, 0),))
    return frame


def test_a_source_can_resurface_without_other_memories_but_cannot_replace_the_current_one():
    prompt, trace = reading()
    trace = replace(trace, trimmed=("thoughts",))
    for age, strength in [(0, 100), (6 * HOUR, 50), (12 * HOUR, 25)]:
        plan = focus(context(age=age), prompt, trace)
        data = json.loads(plan.question)
        n = plan.options.index(("memories", 2)) + 1
        assert data["lingering"] == [[n, strength]] and data["eligible"] == [n]
        assert "memory:1" not in plan.question
    assert focus(context(age=24 * HOUR), prompt, trace) is None
    assert focus(context(person="user_3"), prompt, trace) is None
    assert focus(context(sources=("memory:2",)), prompt, trace) is None
    assert focus(context(), prompt, replace(trace, trimmed=("memories", "thoughts"))) is None


@pytest.mark.parametrize("bad", [
    choice([1], [1]), choice([], [2]), choice([2], [2], [2]), choice([2], [], [1]),
    choice([2], ["2"]), choice([2], [True]), choice([2], [2, 2]), choice([2], [9]),
    LLMResponse('{"focus":[2],"linger":[],"linger":[2],"release":[]}'),
    LLMResponse('{"focus":[2],"linger":[2]}'),
])
async def test_a_selector_cannot_persist_an_unselected_or_unanchored_option_or_drop_a_stranger(bad):
    prompt, trace = reading()
    plan = focus(context(), prompt, replace(trace, trimmed=("thoughts",)))
    assert plan.anchors == ((), ("memory:1",))
    req = LLMRequest(role="reply", call_id="0#0", system_stable="")
    async def sample(read):
        return bad

    seen = {}
    assert await highlight(NS(call=sample), req, prompt, trace, plan, 10000, seen) is None
    assert seen["focus"]["status"] == "invalid"


def test_replay_drift_rekindling_and_release_follow_the_thought_even_when_its_line_changes(tmp_path):
    stub = Script()
    reads = []
    views = []

    def respond(req):
        if req.role == Role.FOCUS:
            data = json.loads(req.messages[-1].content)
            reads.append(data)
            n = next(i for i, _, text in data["options"] if "violon" in text)
            assert n in data["eligible"]
            return [choice([n], [n]), choice([n]), choice([n], [n]), choice([], [], [n]), choice()][len(reads) - 1]
        if req.role == Role.REPLY:
            return LLMResponse(f"Réponse {len(reads)}.")
        return stub(req)

    k, clock, _, _ = build(tmp_path, respond, arbitration=ArbitrationPolicy())
    def state():
        return k.mind.frame().state("attention")

    async def exchange(message):
        report = await (await k.perceive(said(PERSON, message))).reply
        await k.effects.drain()
        await k.traces.flush()
        assert report.utterance_seq, report.detail
        views.append(k.traces.get(report.id)["focus"])

    async def scenario():
        await boot(k)
        try:
            await k.set_params("attention", AttentionParams())
            await connect(k, PERSON, "Alice")
            await befriend(k, PERSON)
            await thoughts(k)
            await exchange("J’ai retrouvé le violon de ma mère.")
            saved = state().lingering
            assert len(saved) == 1 and "violon" not in repr(saved)
            await k.mind.rebuild(["attention"])
            assert state().lingering == saved
            assert not lingering(state(), "user_3", clock.now(), AttentionParams())
            extra = ac.THOUGHT_BORN.draft(text=Content.of("Le tirage photo", level=2), emotion="happy",
                                           intensity=0.95, origin=ac.EXCHANGE, about=(PERSON,))
            await k.mind.append([extra], emitter="attention", correlation="test", origin=Origin.GENESIS)
            clock.advance_to(clock.now() + 6 * HOUR)
            await exchange("C’est bien celui-là.")
            assert state().lingering == saved
            assert views[0]["linger"] == [["thoughts", 2]]
            assert views[1]["lingering"] == [["thoughts", 3, 50]]
            await exchange("J’ai réussi à en tirer quelques notes !")
            assert state().lingering[0].at > saved[0].at
            assert views[2]["lingering"] == [["thoughts", 3, 50]]
            await exchange("En fait je préfère passer à autre chose.")
            assert views[3]["lingering"] == [["thoughts", 3, 100]]
            assert views[3]["release"] == [["thoughts", 3]]
            summary = focus_summary(NS(names=NS(section=str)), {"focus": views[3]})
            assert "100 %" in summary and "laisse" in summary and "violon" not in summary
            assert not state().lingering
            await exchange("Tu as pris une photo ?")
            assert not reads[-1]["lingering"]
            await k.mind.rebuild(["attention"])
            assert not state().lingering
        finally:
            await k.stop()

    run_virtual(clock, scenario)


@pytest.mark.parametrize("ending", ["silence", "blank", "failure", "withdrawn", "closed", "forgotten"])
def test_a_living_situation_can_stay_with_her_after_a_deliberate_silence_only_while_allowed(tmp_path, ending):
    stub = Script()
    started = asyncio.Event()
    reads = []

    async def respond(req):
        if req.role == Role.FOCUS:
            data = json.loads(req.messages[-1].content)
            reads.append(data)
            n = next(i for i, _, text in data["options"] if "déménagement" in text)
            return choice([n], [n])
        if req.role == Role.REPLY:
            started.set()
            await asyncio.sleep(1)
            if ending == "failure":
                return LLMResponse("non", stop="refusal")
            return LLMResponse({"silence": "[SILENCE]", "blank": ""}.get(ending, "Je comprends."))
        return stub(req)

    k, clock, _, outbox = build(tmp_path, respond, arbitration=ArbitrationPolicy())

    async def scenario():
        await boot(k)
        try:
            await connect(k, PERSON, "Alice")
            await befriend(k, PERSON)
            await thoughts(k)
            event = mc.EVENT_NOTED.draft(text=Content.of("Son déménagement", level=2), ongoing=True,
                                         when=clock.now(), about=(PERSON,), importance=0.95, told_by=(PERSON,))
            seq = (await k.mind.append([event], emitter="memory", correlation="test", origin=Origin.GENESIS)).seqs[0]
            async def close():
                await k.mind.append([mc.SITUATION_ENDED.draft(event=seq)], emitter="memory", correlation="fin",
                                    origin=Origin.GENESIS)

            exchange = await k.perceive(said(PERSON, "Le déménagement me prend tout mon temps."))
            await asyncio.wait_for(started.wait(), 10)
            if ending == "withdrawn":
                await close()
            report = await exchange.reply
            await k.effects.drain()
            await k.traces.flush()
            state = k.mind.frame().state("attention")
            assert reads and k.traces.get(report.id)["focus"]["linger"] == [["life", 1]]
            if ending in ("blank", "failure", "withdrawn"):
                assert not state.lingering
                return
            assert len(state.lingering) == 1 and state.lingering[0].sources == (mc.provenance_of(seq),)
            if ending == "silence":
                assert report.outcome.value == "abstained" and not report.utterance_seq
                assert not any(item.text for item in outbox.items)
                return
            if ending == "closed":
                await close()
            else:
                await k.forget(PERSON)
            assert not k.mind.frame().state("attention").lingering
            await k.mind.rebuild(["attention"])
            assert not k.mind.frame().state("attention").lingering
        finally:
            await k.stop()

    run_virtual(clock, scenario)


@pytest.mark.parametrize("mode", ["interrupted", "protected", "protected_silence", "initiative"])
def test_only_the_completed_private_decision_survives(tmp_path, monkeypatch, mode):
    stub = Script()
    writing = asyncio.Event()
    calls = []

    async def respond(req):
        if req.role == Role.FOCUS:
            data = json.loads(req.messages[-1].content)
            calls.append(data)
            n = next(i for i, _, text in data["options"] if "violon" in text)
            return choice([n], [n]) if len(calls) == 1 else choice()
        if req.role in (Role.REPLY, Role.INITIATIVE):
            if mode == "interrupted" and len(calls) == 1:
                writing.set()
                await asyncio.sleep(4)
            return LLMResponse("[SILENCE]" if mode == "protected_silence" else "Je pense à toi.")
        return stub(req)

    if mode.startswith("protected"):
        execute = pipeline.run_tool_loop

        async def unkept(*args, **kwargs):
            result = await execute(*args, **kwargs)
            result.unkept = True  # résultat d’un outil privé découvert après la sélection
            return result
        monkeypatch.setattr(pipeline, "run_tool_loop", unkept)

    k, clock, _, _ = build(tmp_path, respond, arbitration=ArbitrationPolicy())

    async def scenario():
        await boot(k)
        try:
            await connect(k, PERSON, "Alice")
            await befriend(k, PERSON)
            await thoughts(k)
            if mode == "initiative":
                report = await k.lanes.submit(pipeline.EpisodeRequest(kind=Kind.INITIATIVE, target=PERSON,
                                                                       reason=sc.GREETING))
            else:
                first = await k.perceive(said(PERSON, "Le violon me manque."))
                if mode == "interrupted":
                    await asyncio.wait_for(writing.wait(), 10)
                    following = await k.perceive(said(PERSON, "Oublie ça."))
                    assert not (await first.reply).utterance_seq
                    report = await following.reply
                    assert len(calls) == 2 and not calls[1]["lingering"]
                else:
                    report = await first.reply
            assert calls and (report.outcome.value == "abstained" if mode == "protected_silence" else report.utterance_seq)
            assert bool(k.mind.frame().state("attention").lingering) == (mode == "initiative")
        finally:
            await k.stop()

    run_virtual(clock, scenario)
