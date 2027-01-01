"""Le premier plan n'accorde aucun droit et ne change ni les sources ni le fil."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mika.contracts import attention as ac
from mika.contracts import memory as mc
from mika.contracts import social as sc
from mika.faculties.attention import AttentionParams
from mika.faculties.attention.focus import focus
from mika.inspector.pages.why import focus_blocks
from mika.kernel.events import Content, Origin
from mika.kernel.faculty import Zone
from mika.kernel.frame import Audience, EpisodeRef
from mika.kernel.prompt import ChatTurn, Fragment, SectionBody
from mika.kernel.registry import ArbitrationPolicy
from mika.kernel.state import FrozenDict
from mika.ports.llm import LLMRequest, LLMResponse, Message, ToolCall
from mika.runtime.focus import choices, highlight, mark
from mika.runtime.pipeline import EpisodeRequest
from mika.sim.clock import run_virtual
from mika.vocab.episodes import Kind, Role
from tests.fixtures.memory import Script
from tests.fixtures.mika import befriend, boot, build, connect, said
from tests.unit.test_prompt_budget import compose, spec

PERSON = "user_2"


def private(seconds=6):
    env = NS(params_of=lambda key, root: AttentionParams(focus_seconds=seconds))
    audience = Audience(persons=(PERSON,), private_ok=True, public=False)
    return NS(env=env, root=None, episode=EpisodeRef("test", Kind.REPLY, PERSON), audience=audience)


def reading():
    turns = (ChatTurn("assistant", "Et ton concert ?", id=10), ChatTurn("user", "Je te dirai.", id=11))
    parts = (Fragment("Souvenirs", heading=True), Fragment("La guitare de samedi", ("memory:1",)),
             Fragment("CACHÉ PAR LE FIL", ("memory:2",), (11,)), Fragment("À garder pour toi"))
    memory = SectionBody("\n".join(f.text for f in parts), fragments=parts, provenance=("memory:1", "memory:2"))
    blocks = [
        (spec("history", Zone.HISTORY), SectionBody(turns)),
        (spec("mood", Zone.VOLATILE, title="Humeur"), SectionBody("Curieuse")),
        (spec("thoughts", Zone.VOLATILE, title="Pensées"), SectionBody("Mon tableau\nMon frère au concert")),
        (spec("life", Zone.VOLATILE, title="Sa vie"), SectionBody("SECRET EXCLU", level=7)),
        (spec("memories", Zone.VOLATILE, title="Mémoire"), memory),
        (spec("promises", Zone.VOLATILE, title="Parole"), SectionBody("À 17 h, téléphoner.", provenance=("promise:4",))),
    ]
    return compose(blocks, message="Une des cordes a cassé.")


def test_only_rendered_options_can_be_selected_and_moving_attention_does_not_move_a_source():
    prompt, trace = reading()
    plan = focus(private(), prompt, trace)
    assert plan and "SECRET EXCLU" not in plan.question and "CACHÉ PAR LE FIL" not in plan.question
    assert "À garder pour toi" not in plan.question and "À 17 h" in plan.question
    assert "guitare" in plan.question and "cordes" in plan.question and "Et ton concert" in plan.question
    assert ("promises", 1) not in plan.options and ("memories", 1) not in plan.options
    chosen = [plan.options.index(k) + 1 for k in (("thoughts", 2), ("memories", 2))]
    new, weighed = mark(prompt, trace, plan, chosen)
    assert new.system_volatile.replace(plan.marker, "") == prompt.system_volatile
    assert new.history == prompt.history and new.message == prompt.message
    assert new.system_volatile.count(plan.marker) == 2 and plan.marker + "La guitare" in new.system_volatile
    assert weighed.provenance == trace.provenance == ("memory:1", "promise:4")
    assert weighed.chars == new.chars()
    for key, start in new.offsets:
        assert new.system_volatile[start:].startswith(dict(new.bodies)[key])
    assert sum(dict(weighed.sizes).values()) - sum(dict(trace.sizes).values()) == 2 * len(plan.marker)
    now, _ = mark(prompt, trace, plan, [])
    assert plan.alone[1] in now.system_volatile and plan.marker not in now.system_volatile


@pytest.mark.parametrize("text", ["", "{}", "[]", '{"focus":[0]}', '{"focus":[2,2]}', '{"focus":[true]}',
                                   '{"focus":[1,2,3]}', '{"focus":[4]}', '{"focus":["1"]}', '{"focus":{}}',
                                   '{"focus":[],"focus":[1]}', '{"focus":[1],"message":"bonjour"}'])
def test_untrusted_or_ambiguous_choice_cannot_write_into_the_prompt(text):
    assert choices(text, 3) is None


def test_private_scope_current_context_and_right_to_skip():
    prompt, trace = reading()
    assert focus(private(0), prompt, trace) is None
    frame = private()
    assert focus(frame, prompt, replace(trace, unkept=True)) is None
    assert focus(frame, prompt, replace(trace, trimmed=("thoughts",))) is None
    for changes in (dict(room="public"), dict(private_ok=False), dict(public=True), dict(persons=("user_3",))):
        assert focus(NS(**{**vars(frame), "audience": replace(frame.audience, **changes)}), prompt, trace) is None
    for key in ("strand", "room", "mode"):
        frame.episode = replace(frame.episode, attrs=FrozenDict({key: "x"}))
        assert focus(frame, prompt, trace) is None
    frame.episode = EpisodeRef("test", Kind.INITIATIVE, PERSON, attrs=FrozenDict({"reason": mc.KEEP_PROMISE}))
    assert focus(frame, prompt, trace) is None


async def test_bad_reply_timeout_and_too_tight_budget_leave_the_original_context_intact():
    prompt, trace = reading()
    plan = focus(private(), prompt, trace)
    req = LLMRequest(role="reply", call_id="0#0", system_stable="", messages=(Message("user", "Ici"),))
    for value, expected in ((None, "timeout"), (LLMResponse("invalide"), "invalid"),
                            (LLMResponse('{"focus":[1]}', stop="max_tokens"), "invalid"),
                            (LLMResponse('{"focus":[1]}', (ToolCall("x", "test", {}),)), "invalid")):
        released = []

        async def sample(read):
            if value is None:
                raise TimeoutError
            return value

        seen = {}
        gw = NS(call=sample, release=released.append)
        assert await highlight(gw, req, prompt, trace, plan, 10000, seen) is None
        assert seen["focus"]["status"] == expected and released == ["0#0-focus"]
        assert await highlight(gw, req, prompt, trace, plan, trace.chars, seen) is None
        assert seen["focus"]["status"] == "budget" and len(released) == 1


async def thoughts(kernel):
    notes = [ac.THOUGHT_BORN.draft(text=Content.of(text, level=2), emotion="happy", intensity=amount,
                                  origin=ac.EXCHANGE, about=(PERSON,))
             for text, amount in [("Le dessin au fusain", 0.8), ("Son retour au violon", 0.7)]]
    await kernel.mind.append(notes, emitter="attention", correlation="test", origin=Origin.GENESIS)


@pytest.mark.parametrize("initiative", [False, True])
def test_the_same_voice_can_focus_before_replying_or_starting_a_private_conversation(tmp_path, initiative):
    stub = Script()
    reads, written = [], []

    def respond(req):
        if req.role == Role.FOCUS:
            reads.append(req)
            rows = json.loads(req.messages[-1].content)["options"]
            chosen = next(i for i, _, text in rows if "violon" in text)
            return LLMResponse(json.dumps({"focus": [chosen]}))
        if req.role in (Role.REPLY, Role.INITIATIVE):
            written.append(req)
            return LLMResponse("Je t’écoute. [EN_FACE: rien]")
        return stub(req)

    k, clock, llm, out = build(tmp_path, respond, arbitration=ArbitrationPolicy())

    async def scenario():
        await boot(k)
        try:
            await connect(k, PERSON, "Alice")
            await befriend(k, PERSON)
            await thoughts(k)
            if initiative:
                report = await k.lanes.submit(EpisodeRequest(kind=Kind.INITIATIVE, target=PERSON, reason=sc.GREETING))
            else:
                report = await (await k.perceive(said(PERSON, "J’ai enfin repris l’archet !"))).reply
            await k.effects.drain()
            await asyncio.sleep(2)
            await k.traces.flush()
            assert len(reads) == len(written) == 1, [r.role for r in llm.calls]
            assert reads[0].persona == written[0].persona and reads[0].persona
            assert not reads[0].tools and reads[0].tool_choice == "none"
            final = written[0].messages[-1].content
            assert any("retient ton attention" in line and "violon" in line for line in final.splitlines()), final[-900:]
            assert final.count("violon") == 1 and "fusain" in final
            trace = k.traces.get(report.id)
            assert trace["messages"][-1]["content"] == final
            assert trace["focus"]["selected"] == [["thoughts", 2]]
            view = focus_blocks(NS(names=NS(section=str)), trace)
            assert "thoughts" in str(view) and "violon" not in str(view)
            assert "retient ton attention" not in str(out.items)
            await k.forget(PERSON)
            await k.traces.flush()
            assert k.traces.get(report.id) is None
        finally:
            await k.stop()

    run_virtual(clock, scenario)


def test_a_correction_during_selection_cancels_the_old_turn_before_writing(tmp_path):
    started = asyncio.Event()
    reads, written = [], []
    stub = Script()

    async def respond(req):
        if req.role == Role.FOCUS:
            reads.append(req)
            if len(reads) == 1:
                started.set()
                await asyncio.sleep(4)
                return LLMResponse('{"focus":[1]}')
            return LLMResponse('{"focus":[]}')
        if req.role == Role.REPLY:
            written.append(req)
            return LLMResponse("Je comprends.")
        return stub(req)

    k, clock, _, _ = build(tmp_path, respond, arbitration=ArbitrationPolicy())

    async def scenario():
        await boot(k)
        try:
            await connect(k, PERSON, "Alice")
            await befriend(k, PERSON)
            await thoughts(k)
            first = await k.perceive(said(PERSON, "On reparle du violon ?"))
            await asyncio.wait_for(started.wait(), 10)
            latest = await k.perceive(said(PERSON, "Finalement je préfère le silence."))
            await first.reply
            report = await latest.reply
            await k.traces.flush()
            assert len(reads) == 2 and len(written) == 1
            assert "je préfère le silence" in written[0].messages[-1].content
            assert "retient ton attention" not in written[0].messages[-1].content
            assert k.traces.get(report.id)["focus"]["status"] == "present"
        finally:
            await k.stop()

    run_virtual(clock, scenario)


def test_an_unavailable_selector_cannot_block_a_reply_or_issue_a_tool_call(tmp_path):
    stub = Script()
    calls = []

    def respond(req):
        if req.role == Role.FOCUS:
            raise ConnectionError("hors ligne")
        if req.role == Role.REPLY:
            calls.append(req)
            return LLMResponse("Je suis là.")
        return stub(req)

    k, clock, _, _ = build(tmp_path, respond, arbitration=ArbitrationPolicy())

    async def scenario():
        await boot(k)
        try:
            await connect(k, PERSON, "Alice")
            await befriend(k, PERSON)
            await thoughts(k)
            report = await (await k.perceive(said(PERSON, "Tu m’entends ?"))).reply
            await k.traces.flush()
            assert report.utterance_seq and k.traces.get(report.id)["focus"]["status"] == "unavailable"
            assert len(calls) == 1 and "violon" in calls[0].messages[-1].content
            assert "retient ton attention" not in calls[0].messages[-1].content
        finally:
            await k.stop()

    run_virtual(clock, scenario)


def test_a_long_detour_only_shortens_the_preparatory_view():
    prompt, trace = reading()
    turns = (ChatTurn("user", "Aparté " * 1500, id=8), *prompt.history)
    prompt = replace(prompt, history=turns)
    plan = focus(private(), prompt, trace)
    assert plan and "Aparté" not in plan.question and "Je te dirai." in plan.question
    assert "À 17 h" in plan.question and "cordes" in plan.question
    new, _ = mark(prompt, trace, plan, [])
    assert new.history == turns
    assert focus(private(), replace(prompt, message="Question " * 2000), trace) is None


def test_a_small_separate_model_never_receives_an_oversized_reading():
    prompt, trace = reading()
    plan = focus(private(), prompt, trace)
    req = LLMRequest(role="reply", call_id="0#0", system_stable="")
    seen = {}
    gateway = NS(budget=lambda role, tokens: NS(max_chars=128))
    assert asyncio.run(highlight(gateway, req, prompt, trace, plan, 10000, seen)) is None
    assert seen["focus"]["status"] == "budget"
