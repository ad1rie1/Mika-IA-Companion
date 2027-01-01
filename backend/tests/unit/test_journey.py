"""Le trajet partagé aide à décider s'il faut écrire. Il ne propose aucun message."""

import asyncio
from dataclasses import replace

from mika.adapters.web import protocol
from mika.app.composition import policies
from mika.app.mindport import KernelPort
from mika.contracts import goals as goals_c
from mika.contracts import location as c
from mika.contracts import runtime as rt
from mika.faculties.identity import audience_for
from mika.kernel.arbitration import RowView
from mika.kernel.clock import HOUR, MINUTE
from mika.kernel.episode import Outcome
from mika.kernel.events import Origin
from mika.kernel.frame import EpisodeRef
from mika.plugins import location
from mika.ports.llm import LLMResponse, ToolCall
from mika.runtime.pipeline import EpisodeRequest
from mika.vocab.episodes import Kind
from mika.vocab.phrasebook import phrase
from tests.unit.test_location import LYON, live
from tests.unit.test_shares import call, journal


async def share(kernel, status):
    draft = c.GUIDANCE.draft(handle="user_1", person="user_1", status=status)
    await kernel.mind.append([draft], emitter=c.OWNER, correlation="test", origin=Origin.EXTERNAL)


def conversation(kernel, handle="user_1", kind=Kind.INITIATIVE, room=None):
    frame = kernel.mind.frame()
    aud = audience_for(frame, EpisodeRequest(kind=kind, target=handle, room=room))
    return frame.with_episode(EpisodeRef("test", kind, handle), aud)


def offered(kernel, frame):
    kind = frame.episode.kind
    return c.WHERE_TOOL in kernel.runner._tools(policies()[kind], kind, frame.audience, frame=frame)


def section(kernel, frame):
    return next((body.content for spec, body in kernel.runner._sections(frame, {}) if spec.key == "journey"), None)


def test_an_initiative_can_check_a_recent_position_and_shows_the_look(tmp_path):
    calls = []

    def respond(req):
        if req.role == "initiative":
            calls.append(req)
            if len(calls) == 1:
                return LLMResponse("", (ToolCall("c1", c.WHERE_TOOL, {}),), stop="tool_use")
        return LLMResponse("Bonne journée !")

    async def scenario(kernel, llm, deliveries):
        await KernelPort(kernel).locate("user_1", **LYON)
        old_client = conversation(kernel)
        assert not offered(kernel, old_client) and not section(kernel, old_client)
        seq = await KernelPort(kernel).locate("user_1", **LYON, ahead=True)
        frame = conversation(kernel)
        assert offered(kernel, frame)
        assert section(kernel, frame) == phrase("location.journey.fresh")
        assert not offered(kernel, frame.at(frame.now + 5 * MINUTE))
        assert not offered(kernel, conversation(kernel, "user_2"))
        room = conversation(kernel, kind=Kind.REPLY, room="salon")
        assert not offered(kernel, room) and not section(kernel, room)
        guard = location.initiative_guard(frame, "user_1", frame.audience)
        assert not guard.predicate(frame.at(frame.now + 5 * MINUTE).view)
        report = await kernel.lanes.submit(EpisodeRequest(kind=Kind.INITIATIVE, target="user_1", reason="envie",
                                                          priority=1))
        assert report.outcome.value == "done"
        assert [e.data.attachments for e in journal(kernel, rt.UTTERANCE) if e.data.attachments] == [(c.note_ref(seq),)]

    live(tmp_path, scenario, respond=respond)
    before = "\n".join(m.content or "" for m in calls[0].messages)
    assert phrase("location.journey.fresh") in before and phrase("expression.answer.before_asking") in before
    assert LYON["label"] not in before
    assert any(LYON["label"] in (m.content or "") for m in calls[1].messages if m.role == "tool")


def test_the_reply_can_look_back_only_while_a_point_is_shared(tmp_path):
    async def scenario(kernel, llm, deliveries):
        port = KernelPort(kernel)

        def in_reply():
            return offered(kernel, conversation(kernel, kind=Kind.REPLY))

        assert not in_reply()
        await port.locate("user_2", **LYON)
        assert not in_reply()
        await port.locate("user_1", **{**LYON, "age_ms": 4 * 3_600_000})
        assert in_reply()  # le dernier lieu peut répondre à une question sur le passé
        assert not offered(kernel, conversation(kernel))
        await port.unlocate("user_1")
        assert not in_reply()
        result = await call(kernel, c.WHERE_TOOL, "user_1")
        assert result.content == phrase("location.tools.where.unknown") and not result.attach
        await port.locate("user_1", **LYON)
        assert in_reply()

    live(tmp_path, scenario)


def test_consent_withdrawn_while_writing_prevents_sending(tmp_path):
    async def scenario(kernel, llm, deliveries):
        port = KernelPort(kernel)
        await port.locate("user_1", **LYON, ahead=True)
        before = conversation(kernel)
        guard = location.initiative_guard(before, "user_1", before.audience)
        await port.locate("user_1", **LYON, ahead=False)
        now = conversation(kernel)
        assert not guard.predicate(now.view)
        assert not offered(kernel, now) and not section(kernel, now)
        assert offered(kernel, conversation(kernel, kind=Kind.REPLY))

    live(tmp_path, scenario)


def test_a_departure_supersedes_even_an_initiative_still_in_the_queue(tmp_path):
    async def scenario(kernel, llm, deliveries):
        chosen = kernel.mind.frame()
        await share(kernel, "guiding")
        report = await kernel.lanes.submit(EpisodeRequest(kind=Kind.INITIATIVE, target="user_1", reason="envie",
                                                          basis=chosen.root))
        assert report.outcome == Outcome.SUPERSEDED
        assert not journal(kernel, rt.UTTERANCE)

    live(tmp_path, scenario)


def test_arrival_during_composition_discards_the_now_obsolete_question(tmp_path):
    async def scenario(kernel, llm, deliveries):
        writing = asyncio.Event()

        async def respond(req):
            if req.role == "initiative":
                writing.set()
                await asyncio.sleep(10)
                return LLMResponse("Tu es bien arrivé ?")
            return LLMResponse("D'accord.")

        llm.respond = respond
        pending = kernel.lanes.submit(EpisodeRequest(kind=Kind.INITIATIVE, target="user_1", reason="envie"))
        await asyncio.wait_for(writing.wait(), 30)
        await share(kernel, "arrived")
        assert (await pending).outcome == Outcome.SUPERSEDED
        assert not journal(kernel, rt.UTTERANCE)
        assert not [d for d in deliveries.items if d.target == "user_1" and d.text]

    live(tmp_path, scenario)


def test_four_hours_without_a_position_means_unknown(tmp_path):
    async def scenario(kernel, llm, deliveries):
        port = KernelPort(kernel)
        await port.locate("user_1", **{**LYON, "age_ms": 4 * 3_600_000}, ahead=True)
        frame = conversation(kernel)
        assert not offered(kernel, frame)
        assert section(kernel, frame) == phrase("location.journey.stale")
        assert phrase("location.journey.stale") in (await call(kernel, c.WHERE_TOOL, "user_1")).content
        await port.unlocate("user_1")
        assert section(kernel, conversation(kernel)) is None

    live(tmp_path, scenario)


def test_motion_needs_two_reliable_fixes_and_does_not_prove_arrival(tmp_path):
    a = protocol.Where(45.76, 4.83, 12, "", 0, ahead=True)
    b = replace(a, lat=45.765)
    assert protocol.where_motion(a, b, 60) == "moving"
    assert not protocol.where_motion(a, a, 60)
    assert not protocol.where_motion(a, replace(b, accuracy_m=0), 60)
    assert not protocol.where_motion(a, replace(b, accuracy_m=300), 60)
    assert not protocol.where_motion(a, replace(b, lat=48.8), 60)
    assert not protocol.where_motion(a, replace(b, age_ms=80_000), 60)
    assert not protocol.where_motion(a, b, 4 * 3600)
    assert not protocol.where_motion(a, replace(b, ahead=False), 60)

    async def scenario(kernel, llm, deliveries):
        port = KernelPort(kernel)
        frame = conversation(kernel)
        guard = location.initiative_guard(frame, "user_1", frame.audience)
        await port.locate("user_1", **LYON, ahead=True, motion="moving")
        moving = conversation(kernel)
        assert not guard.predicate(moving.view)
        row = RowView(Kind.INITIATIVE, "user_1", 10.0, ("envie",))
        assert location._let_drive(moving.state(c.OWNER), moving, row).veto == c.ON_THE_ROAD
        assert not offered(kernel, moving)
        assert section(kernel, moving) == phrase("location.journey.moving")
        later = moving.at(moving.now + 2 * MINUTE)
        assert later.get(c.JOURNEY("user_1")) is None and offered(kernel, later)
        await port.unlocate("user_1")
        assert not section(kernel, conversation(kernel))

    live(tmp_path, scenario)


def test_stability_can_support_an_arrival_only_with_a_known_destination(tmp_path):
    a = protocol.Where(45.76, 4.83, 12, "", 0, ahead=True)
    assert protocol.where_motion(a, replace(a, lat=45.7601), 100) == "steady"
    assert not protocol.where_motion(a, replace(a, accuracy_m=45), 100)
    assert not protocol.where_motion(a, replace(a, age_ms=100_000), 100)
    assert not protocol.where_motion(a, replace(a, lat=45.761), 100)
    assert not protocol.where_motion(a, a, 300)

    async def scenario(kernel, llm, deliveries):
        port = KernelPort(kernel)
        await port.locate("user_1", **{**LYON, "age_ms": 125_000}, ahead=True, motion="steady")
        assert phrase("location.journey.steady") not in (await call(kernel, c.WHERE_TOOL, "user_1")).content
        await port.locate("user_1", **LYON, ahead=True, motion="steady")
        assert not kernel.mind.frame().get(c.JOURNEY("user_1"))
        assert phrase("location.journey.steady") in (await call(kernel, c.WHERE_TOOL, "user_1")).content

    live(tmp_path, scenario)


def test_journey_defers_small_talk_until_arrival_interruption_or_expiry(tmp_path):
    def veto(frame, reason="envie"):
        row = RowView(Kind.INITIATIVE, frame.episode.target, 10.0, (reason,))
        return location._let_drive(frame.state(c.OWNER), frame, row).veto

    async def scenario(kernel, llm, deliveries):
        await share(kernel, "guiding")
        frame = conversation(kernel)
        assert veto(frame) == c.ON_THE_ROAD and not veto(frame, goals_c.REMIND)
        assert not veto(conversation(kernel, "user_2"))
        assert not veto(frame.at(frame.now + 3 * MINUTE))
        assert section(kernel, frame) == phrase("location.journey.guiding")
        assert section(kernel, conversation(kernel, kind=Kind.REPLY)) == phrase("location.journey.guiding")
        assert not section(kernel, conversation(kernel, "user_2"))
        guard = policies()[Kind.INITIATIVE].guard(frame, "user_1", frame.audience)
        await share(kernel, "guiding")
        assert guard.predicate(kernel.mind.frame().view)
        assert not guard.predicate(frame.at(frame.now + 3 * MINUTE).view)
        await share(kernel, "arrived")
        arrived = conversation(kernel)
        assert not guard.predicate(arrived.view)
        assert not veto(arrived) and arrived.get(c.JOURNEY("user_1")).status == "arrived"
        assert "2 h" in section(kernel, arrived.at(arrived.now + 2 * HOUR))
        assert not section(kernel, arrived.at(arrived.now + 3 * HOUR))
        await share(kernel, "off")
        assert not section(kernel, conversation(kernel))
        await share(kernel, "guiding")
        await kernel.mind.forget("user_1")
        assert not kernel.mind.frame().state(c.OWNER).journeys

    live(tmp_path, scenario)
