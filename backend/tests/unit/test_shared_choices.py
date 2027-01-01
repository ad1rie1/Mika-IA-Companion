"""Quand une expérience à deux change le sujet d'une initiative libre (ADR 0445)."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from types import SimpleNamespace

import pytest

from mika.app.composition import arbitration
from mika.app.handmade import Look
from mika.app.handmade.person.knowledge import shared_history
from mika.contracts import affect as affect_c
from mika.contracts import agency as agency_c
from mika.contracts import goals as gc
from mika.contracts import memory as mc
from mika.contracts import needs as nc
from mika.contracts import social as sc
from mika.faculties.goals import work
from mika.faculties.identity import IdentityParams
from mika.faculties.memory.faculty import MemoryState
from mika.faculties.needs import NeedsParams
from mika.faculties.self import SelfState, inner
from mika.faculties.self.motivations import _inclination
from mika.faculties.social import SocialParams, connections, history
from mika.kernel.arbitration import Anyone, Candidate, Modulation, RowView, pool
from mika.kernel.clock import MINUTE
from mika.kernel.episode import Outcome
from mika.kernel.events import Content, Origin
from mika.kernel.state import FrozenDict
from mika.ports.llm import LLMResponse, ToolCall
from mika.runtime.pipeline import EpisodeRequest
from mika.sim.clock import run_virtual
from mika.vocab.episodes import Kind, goal_target
from tests.fixtures.mika import befriend, boot, build, connect
from tests.unit.test_contact_pace import ALICE, DAY, Visit, note
from tests.unit.test_motivations import INES, Together, her_life, tell, wish
from tests.unit.test_motivations import remember as experience
from tests.unit.test_shared_history import FIRST, OTHER, PERSON, SECOND, SHARED, moment, reading, remember

PRIZE = "Un artisan fabrique des trophées pour les gâteaux ratés."
RIVER = "La rivière change de lit en traversant la vallée."


def link(**kwargs):
    return {"sujet": 2, "passage": 2, "extrait_sujet": "des trophées", "extrait_retour": "le carton",
            "preference": 0.9} | kwargs


def test_each_side_must_be_grounded_once_and_a_requested_gesture_has_no_weight():
    a, b = moment(1, FIRST), moment(2, SECOND)

    def evaluate(*links, second=b):
        report = connections.Reading.model_validate({"liens": list(links)})
        return connections.interpret(report, [a, second], [(1, RIVER), (2, PRIZE)])

    assert evaluate(link()) == ((2, 20, 0.9),)
    assert evaluate(link(preference=-0.6)) == ((2, 20, -0.6),)
    assert not evaluate() and not evaluate(link(preference=0))
    assert not evaluate(link(), link(preference=-1))
    assert not evaluate(link(), second=replace(b, note=replace(b.note, requested=True)))
    for bad in (link(sujet=1), link(passage=1), link(passage=3), link(sujet=0), link(extrait_retour="Je suppose"),
                link(extrait_sujet="trop")):
        assert not evaluate(bad)


async def discover(mind, text, **kw):
    info = dict(kind=gc.EXPLORATION, authority=gc.SELF, title=Content.of(text), origin=gc.FROM_INTEREST)
    opened = gc.GOAL_OPENED.draft(**info, bundles=("goals", "rss"), **kw)
    gid = (await mind.append([opened], emitter="goals", correlation="but", origin=Origin.GENESIS)).seqs[0]
    closed = gc.GOAL_CLOSED.draft(**info, goal=gid, status=gc.ACHIEVED, notable=0.95, result=Content.of(text))
    await mind.append([closed], emitter="goals", correlation="bilan", origin=Origin.GENESIS)
    return gid


def choose(frame, offers, *, enabled=True, veto=False):
    def influence(row):
        if not enabled:
            row = replace(row, competing=False)
        return [("self", _inclination(frame.state("self"), frame, row)),
                ("agency", Modulation(veto="pause" if veto else None))]
    row, = pool(offers, arbitration(), influence)
    return row


@pytest.mark.parametrize("negative,withdraw", [(False, ""), (False, "withdraw"), (True, "withdraw"),
                                              (True, "correction"), (False, "unrelated")])
def test_comparison_changes_a_real_choice_and_checks_the_losing_subject_too(tmp_path, negative, withdraw):
    inputs, prompts = [], []
    armed = asyncio.Event()
    writing, release = asyncio.Event(), asyncio.Event()

    async def respond(req):
        name = req.tools[0].name if req.tools else ""
        if name == history.TOOL:
            return LLMResponse("", tool_calls=(ToolCall("1", name, reading()),))
        if name == connections.TOOL:
            inputs.append(req.messages[-1].content)
            proof = link(sujet=1, extrait_sujet="La rivière", preference=-0.9) if negative else link()
            return LLMResponse("", tool_calls=(ToolCall("2", name, {"liens": [proof]}),))
        if req.role == "initiative":
            if not armed.is_set():
                return LLMResponse("[SILENCE]")
            prompts.append("\n".join(m.content for m in req.messages))
            writing.set()
            await release.wait()
            return LLMResponse(PRIZE)
        return LLMResponse("Un mot.")

    kernel, clock, _, _ = build(tmp_path, respond)

    async def scenario():
        await boot(kernel)
        mind = kernel.mind
        try:
            await kernel.set_params("identity", IdentityParams(owners=(PERSON,)))
            await connect(kernel, PERSON, "Lou")
            await befriend(kernel, PERSON, sc.CLOSE)
            source = await remember(mind, FIRST, 56)
            await remember(mind, SECOND, 28)
            await asyncio.sleep(65)
            assert mind.frame().get(sc.HISTORY_FOR(PERSON))
            first = await discover(mind, PRIZE)
            second = await discover(mind, RIVER)
            await discover(mind, "Une confidence de Marc.", about=(OTHER,))
            await discover(mind, "Lecture privée de Mika.", reading_only=True)
            await asyncio.sleep(75)
            await kernel.set_params("needs", NeedsParams(social_floor=0.0, expression_floor=0.0))
            frame = mind.frame()
            assert len(inputs) == 1, (frame.get(gc.DISCOVERIES), frame.get(sc.TOPICS(PERSON)))
            assert SHARED in inputs[0] and PRIZE in inputs[0] and RIVER in inputs[0]
            assert "Marc" not in inputs[0] and "Lecture privée" not in inputs[0]
            compared = frame.get(sc.COMPARISON(PERSON))
            assert compared and not frame.get(sc.COMPARISON(OTHER))
            offers = [("goals", c) for c in work._share(frame.state("goals"), frame) if c.target == PERSON]
            assert len(offers) == 2
            plain = choose(frame, offers, enabled=False)
            picked = choose(frame, offers)
            assert plain.args["subject"] == goal_target(second)
            assert picked.args["subject"] == goal_target(first)
            assert picked.hazard == plain.hazard and picked.shift == plain.shift
            assert picked.args["choice_sources"] == ((compared.seq, compared.links[0][1]),)
            natural, = (r for r in kernel.arbiter.rows(frame, record=False)
                        if r.kind == Kind.INITIATIVE and r.target == PERSON)
            assert natural.args["subject"] == picked.args["subject"]
            assert natural.args["choice_sources"] == picked.args["choice_sources"]
            assert choose(frame, offers[::-1]) == picked
            assert choose(frame, offers, veto=True).hazard == 0
            assert not choose(frame, offers[:1]).args.get("choice_sources")
            due = Candidate(Kind.INITIATIVE, PERSON, gc.REMIND, 0.1, args=FrozenDict({"subject": goal_target(240)}))
            assert choose(frame, [*offers, ("goals", due)]).args["subject"] == goal_target(240)
            await mind.rebuild(["social"])
            assert mind.frame().get(sc.COMPARISON(PERSON)) == compared
            armed.set()
            reasons = ",".join(reason for _, reason, _ in natural.parts)
            pending = kernel.lanes.submit(EpisodeRequest(kind=Kind.INITIATIVE, target=PERSON, reason=reasons,
                                                         selected=natural, subject=goal_target(first)))
            await asyncio.wait_for(writing.wait(), 30)
            assert prompts[-1].count(SHARED) == (0 if negative else 1)
            now = mind.frame()
            detail = shared_history(Look(SimpleNamespace(kernel=kernel), now, now.now, 0, None, mind.store.content, None), PERSON)
            assert detail["decision"] and [n["decisive"] for n in detail["notes"]] == [False, True]
            active = now.get(sc.CHOICE_FOR(PERSON))
            assert active == (compared.links[0][1],)
            note = inner.Observation(12, now.now, SECOND, reaction=active[0])
            private = inner.prompt_of(inner.Matter(feedback=[note], decisive=active), now, None)
            assert "a pesé dans mon choix" in private and private.count(SECOND) == 1
            if withdraw == "withdraw":
                await mind.append([mc.RETRACTED.draft(item=source)], emitter="memory",
                                  correlation="correction", origin=Origin.GENESIS)
            elif withdraw == "correction":
                await remember(mind, "Je me suis trompée sur son envie de jouer.", 0)
            elif withdraw == "unrelated":
                await befriend(kernel, OTHER)
            invalid = withdraw in ("withdraw", "correction")
            if invalid:
                assert not mind.frame().get(sc.COMPARISON(PERSON))
                assert not mind.frame().get(sc.CHOICE_FOR(PERSON))
            release.set()
            result = await pending
            assert result.outcome == (Outcome.SUPERSEDED if invalid else Outcome.DONE)
            if invalid:
                assert not result.utterance_seq
            await kernel.forget(PERSON)
            await mind.rebuild(["social"])
            state = mind.frame().state("social")
            assert PERSON not in state.comparisons and PERSON not in state.choices
        finally:
            release.set()
            await kernel.stop()

    run_virtual(clock, scenario)


async def test_one_pull_per_side_and_a_free_topic_can_win_without_adding_a_reason():
    class Alternatives(Together):
        links = ()

        def get(self, key):
            if key == sc.COMPARISON(INES):
                return sc.Comparison(45, self.now, 40, ((8, "one"), (0, "two")), self.links)
            return super().get(key)

    frame, db = Alternatives(), her_life()
    experience(db, 13, "J'ai partagé quelque chose de ma lecture.", INES)
    state, _ = await tell(frame, db, SelfState(), 14,
                          motivation=wish(13, besoin="expression", envie=0.8, retenue=0.2))
    frame.drive = nc.TalkDrive(1, 1, 9)
    frame.matter = nc.Matter(nc.TOLD_MATTER, "two", frame.now, need=nc.SOCIAL)
    row = RowView(Kind.INITIATIVE, INES, 2.0, (gc.DISCOVERY,), subject=goal_target(8), competing=True)
    before = _inclination(state, frame, row)
    frame.links = ((8, 21, 0.6),)
    assert before == _inclination(state, frame, row)
    frame.links = ((8, 21, -0.5),)
    after = _inclination(state, frame, row)
    assert after.shift == before.shift
    assert after.preference == pytest.approx(0.8 - 0.5)
    assert not _inclination(state, frame, replace(row, awaited=True)).comparison
    assert not _inclination(state, frame, replace(row, reasons=(gc.REMIND,))).comparison
    frame.links = ((0, 22, 0.8),)
    reading = Candidate(Kind.INITIATIVE, INES, gc.DISCOVERY, 2.1, FrozenDict({"subject": goal_target(8)}),
                        includes_any=frozenset({nc.NEED_SOCIAL}), optional_subject=True)
    company = Candidate(Kind.INITIATIVE, INES, sc.PRESENT_PERSON, 0)
    proposals = [("needs", Candidate(Kind.INITIATIVE, Anyone.ANY, nc.NEED_SOCIAL, 2)), ("social", company),
                 ("goals", reading)]

    def pick(candidates):
        row, = pool(candidates, arbitration(), lambda r: [("self", _inclination(SelfState(), frame, r))])
        return row

    picked = pick(proposals)
    assert not picked.args.get("subject") and picked.args["choice_sources"] == ((45, 22),)
    assert picked.hazard == pick(proposals[:-1]).hazard
    frame.links = ((0, 22, 0.05),)
    assert pick(proposals).args == reading.args


def test_late_feedback_during_rereading_is_revisited_and_abstention_stays_neutral(tmp_path):
    started, release = asyncio.Event(), asyncio.Event()
    histories, comparisons = [], []

    async def respond(req):
        name = req.tools[0].name if req.tools else ""
        if name == history.TOOL:
            histories.append(req.messages[-1].content)
            if len(histories) == 1:
                started.set()
                await release.wait()
            return LLMResponse("", tool_calls=(ToolCall("1", name, reading()),))
        if name == connections.TOOL:
            comparisons.append(req.messages[-1].content)
            return LLMResponse("", tool_calls=(ToolCall("2", name, {"liens": []}),))
        return LLMResponse("[SILENCE]")

    kernel, clock, _, _ = build(tmp_path, respond)

    async def scenario():
        await boot(kernel)
        mind = kernel.mind
        try:
            await kernel.set_params("identity", IdentityParams(owners=(PERSON,)))
            await kernel.set_params("social", SocialParams(profile_retry_us=MINUTE))
            await befriend(kernel, PERSON, sc.CLOSE)
            await connect(kernel, PERSON, "Lou")
            await remember(mind, FIRST, 60)
            await remember(mind, SECOND, 30)
            await asyncio.wait_for(started.wait(), 30)
            extra = "Elle préfère choisir elle-même le sujet."
            await remember(mind, extra, 1)
            release.set()
            await asyncio.sleep(10)
            assert not mind.frame().get(sc.HISTORY_FOR(PERSON))
            await asyncio.sleep(65)
            assert len(histories) == 2 and extra in histories[-1]
            assert len(mind.frame().get(sc.HISTORY_FOR(PERSON)).readings) == 3
            await discover(mind, PRIZE)
            await discover(mind, RIVER)
            await asyncio.sleep(130)
            assert len(comparisons) == 1
            assert not mind.frame().get(sc.COMPARISON(PERSON))
            assert PERSON not in mind.frame().state("social").choices
        finally:
            release.set()
            await kernel.stop()

    run_virtual(clock, scenario)


def test_pride_does_not_override_a_requested_break_or_turn_an_alert_into_a_free_choice():
    frame = Visit(note(MemoryState(), 4, DAY, 0, pause=True), DAY)
    row = RowView(Kind.INITIATIVE, ALICE, 3.0, (gc.DISCOVERY, affect_c.MOOD_OVERFLOW), subject=goal_target(8))
    assert _inclination(SelfState(), frame, row).veto == agency_c.QUIET_REQUESTED
    assert not agency_c.voluntary_talk((affect_c.MOOD_OVERFLOW,), None)
    for reason in agency_c.OWED | agency_c.INFORMS:
        assert not agency_c.voluntary_talk((*row.reasons, reason), row.subject)


def test_a_new_topic_while_comparing_cancels_the_old_reading(tmp_path):
    started, release = asyncio.Event(), asyncio.Event()
    comparisons = []

    async def respond(req):
        name = req.tools[0].name if req.tools else ""
        if name == history.TOOL:
            return LLMResponse("", tool_calls=(ToolCall("1", name, reading()),))
        if name == connections.TOOL:
            comparisons.append(req.messages[-1].content)
            if len(comparisons) == 1:
                started.set()
                await release.wait()
            proof = link(sujet=2 if len(comparisons) == 1 else 3)
            return LLMResponse("", tool_calls=(ToolCall("2", name, {"liens": [proof]}),))
        return LLMResponse("[SILENCE]")

    kernel, clock, _, _ = build(tmp_path, respond)

    async def scenario():
        await boot(kernel)
        mind = kernel.mind
        try:
            await kernel.set_params("identity", IdentityParams(owners=(PERSON,)))
            await kernel.set_params("social", SocialParams(profile_retry_us=MINUTE))
            await befriend(kernel, PERSON, sc.CLOSE)
            await connect(kernel, PERSON, "Lou")
            await remember(mind, FIRST, 60)
            await remember(mind, SECOND, 30)
            await asyncio.sleep(65)
            prize = await discover(mind, PRIZE)
            await discover(mind, RIVER)
            await asyncio.wait_for(started.wait(), 30)
            third = "Le bois de cet arbre ne flotte pas."
            await discover(mind, third)
            release.set()
            await asyncio.sleep(5)
            assert PERSON not in mind.frame().state("social").comparisons
            await asyncio.sleep(70)
            assert len(comparisons) == 2 and third not in comparisons[0] and third in comparisons[1]
            current = mind.frame().get(sc.COMPARISON(PERSON))
            assert current and current.links[0][0] == prize
            assert not kernel.scheduler.last_error
        finally:
            release.set()
            await kernel.stop()

    run_virtual(clock, scenario)
