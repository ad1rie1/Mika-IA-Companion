"""Ce qui s'est passé depuis leur échange et ce qui a vraiment été transmis."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC
from types import SimpleNamespace as NS

import pytest
from sqlalchemy import insert, select

from mika.app.composition import _initiative_sources, arbitration
from mika.contracts import attention as attention_c
from mika.contracts import expression as ex
from mika.contracts import goals as gc
from mika.contracts import identity as identity_c
from mika.contracts import memory as mc
from mika.contracts import needs as nc
from mika.contracts import runtime as rt
from mika.contracts import social as soc
from mika.contracts import transcript as tc
from mika.faculties.attention.silence import _lines
from mika.faculties.expression.faculty import ExpressionParams
from mika.faculties.expression.habits import _own_openings, _own_words
from mika.faculties.goals.faculty import Goal, GoalsParams, GoalsState
from mika.faculties.goals.prompt import _continuity, _texts, exchange_of
from mika.faculties.goals.tend import talk_subjects
from mika.faculties.goals.tools import DropArgs, ReportArgs, goal_drop, report_step
from mika.faculties.identity import IdentityParams
from mika.faculties.transcript import Thread
from mika.faculties.transcript.thread import private_thread, recent
from mika.kernel.arbitration import Candidate, pool
from mika.kernel.clock import DAY, HOUR, MINUTE, local
from mika.kernel.episode import Outcome
from mika.kernel.events import Content, Origin, VoiceProvenance
from mika.kernel.frame import Audience, EpisodeRef
from mika.kernel.state import FrozenDict
from mika.ports.llm import LLMResponse
from mika.runtime.pipeline import EpisodeRequest
from mika.sim.clock import run_virtual
from mika.vocab.episodes import Kind, goal_target
from tests.fixtures.memory import Script, chat, event
from tests.fixtures.mika import befriend, boot, build, connect
from tests.fixtures.sqldb import SqlDB
from tests.unit.test_projects import _context, live

ALICE = "user_1"
BOB = "user_2"
LAST = DAY * 32


class Conversation:
    def __init__(self, reason=nc.NEED_EXPRESSION, subject=None):
        self.episode = EpisodeRef("test", Kind.INITIATIVE, ALICE, attrs={"reason": reason, "subject": subject})
        self.audience = Audience(person=ALICE, private_ok=True, public=False, level=2)
        self.now, self.root, self.env = LAST + DAY, None, NS(params_of=lambda *a: None)
        self.unanswered = 0

    def get(self, ref):
        if ref.name == identity_c.THREAD.name:
            return (ALICE, "phone_1")
        if ref.name == identity_c.PERSON.name:
            return ALICE
        if ref.name == attention_c.AWAITING.name:
            return NS(initiatives=self.unanswered)
        if ref.name == soc.CLOSENESS.name:
            return soc.FRIEND
        if ref.name == mc.PACE_FOR.name:
            return None
        raise AssertionError(ref)

    def local(self, at):
        return local(at, UTC)


async def test_old_initiatives_and_recent_replies_are_private_bounded_and_confirmed():
    db = SqlDB()
    table = Thread()
    table.create(db, "")
    frame = Conversation()

    def add(i, kind=Kind.INITIATIVE, **fields):
        row = dict(id=i, at=LAST - (50 - i) * MINUTE, role="assistant", person=ALICE,
                   kind=kind, text=f"Message {i}", handed_at=LAST) | fields
        db.execute(insert(tc.thread_table()), [row])

    add(1, person="phone_1", text="Ma première gravure")
    for i in range(2, 45):
        add(i, Kind.REPLY)
    add(45, room="café")
    add(46, strand="travail")
    add(47, mode="pro")
    add(48, person=BOB)
    add(49, handed_at=None)
    add(50, kind="message", role="user", handed_at=None)
    result = await _own_openings(None, frame, {"store": db})
    assert result.through == LAST
    assert [text for _, text in result.shared] == ["Ma première gravure", "Message 43", "Message 44"]
    table.forget(db, "phone_1", "")
    result = await _own_openings(None, frame, {"store": db})
    assert all("gravure" not in text for _, text in result.shared)
    frame.audience = replace(frame.audience, private_ok=False)
    assert not (await _own_openings(None, frame, {"store": db})).shared


async def test_only_confirmed_and_quotable_words_return_even_after_rebuilding_the_thread():
    db, table = SqlDB(), Thread()
    voice = VoiceProvenance(call_id="call", persona_hash="", role="initiative", model="fake")

    def say(seq, **fields):
        draft = rt.UTTERANCE.draft(kind=Kind.INITIATIVE, text=Content.of(f"Récit {seq}"), voice=voice,
                                   target=ALICE, channel="web", **fields)
        return event(draft, seq, LAST + seq)

    def accepted(seq, word):
        return event(ex.HANDED_OVER.draft(utterance=word, subject="goal:7"), seq, LAST + seq)

    events = [say(1), accepted(2, 1), accepted(3, 1), say(4, floor=2), accepted(5, 4),
              say(6, unkept=True), accepted(7, 6), say(8, annotations=((ex.LIE_ANNOTATION, "0:4"),)),
              accepted(9, 8), say(10, floor=1), accepted(11, 10), say(12, visible=False), accepted(13, 12),
              accepted(14, 15), say(15), say(16, provenance=("veiled:3",)), accepted(17, 16)]
    for suffix in ("", "_rebuilt"):
        table.create(db, suffix)
        for batch in ([events] if suffix else [[e] for e in events]):
            table.apply(db, batch, suffix)
        t = tc.thread_table(suffix)
        rows = db.query_mind(select(t.c.id, t.c.handed_at).order_by(t.c.id))
        assert list(rows) == [(1, LAST + 2), (4, LAST + 5), (6, LAST + 7), (8, LAST + 9), (10, LAST + 11),
                              (15, None), (16, LAST + 17)]
    result = await _own_openings(None, Conversation(), {"store": db})
    assert result.through == LAST + 16 and result.shared == ((LAST + 1, "Récit 1"),)
    assert await _own_words(None, Conversation(), {"store": db}) == ((LAST + 1, "Récit 1"), (LAST + 15, "Récit 15"))
    table.forget(db, ALICE, "")
    assert not (await _own_openings(None, Conversation(), {"store": db})).shared


async def test_the_same_receipt_reaches_history_style_silence_and_exploration():
    db, table, frame = SqlDB(), Thread(), Conversation()
    table.create(db, "")
    frame.env.tz_of = lambda _: UTC
    frame.get = lambda ref: (ALICE,)
    voice = VoiceProvenance(call_id="call", persona_hash="", role="initiative", model="fake")
    sent = rt.UTTERANCE.draft(kind=Kind.INITIATIVE, text=Content.of("Le phare"), voice=voice,
                              target=ALICE, channel="web", tracked=True)
    table.apply(db, [event(sent, 1, LAST)], "")
    assert recent(db, ALICE, 3)[0]["text"] == "Le phare"  # archive brute du transport
    for received in (False, True):
        if received:
            table.apply(db, [event(ex.HANDED_OVER.draft(utterance=1), 2, LAST)], "")
        assert bool(private_thread(db, (ALICE,), 3)) is received
        assert bool(await _own_words(None, frame, {"store": db})) is received
        assert bool(_lines(frame, db, ALICE, "Alice", "Mika")) is received
        assert bool(exchange_of(db, frame, ALICE, LAST, False)) is received


@pytest.mark.parametrize("confirmation_first", [False, True])
async def test_a_late_acceptance_is_not_the_cause_of_a_previous_turn(confirmation_first):
    db, table = SqlDB(), Thread()
    table.create(db, "")
    voice = VoiceProvenance(call_id="call", persona_hash="", role="initiative", model="fake")
    sent = rt.UTTERANCE.draft(kind=Kind.INITIATIVE, text=Content.of("Le phare"), voice=voice,
                              target=ALICE, channel="web", tracked=True)
    receipt = ex.HANDED_OVER.draft(utterance=1)
    heard = rt.PERCEPTION_RECEIVED.draft(handle=ALICE, text=Content.of("Mon train est annulé"), channel="web")
    events = [sent, receipt, heard] if confirmation_first else [sent, heard, receipt]
    table.apply(db, [event(draft, seq, LAST) for seq, draft in enumerate(events, 1)], "")
    thread = await _own_openings(None, Conversation(), {"store": db})
    assert thread.received == ex.LastTurn(LAST, LAST if confirmation_first else 0)
    assert thread.shared == ((LAST, "Le phare"),)


def goal(i=1, **changes):
    return replace(Goal(i, gc.EXPLORATION, gc.SELF, f"title{i}", DAY, origin=gc.FROM_INTEREST, sensitivity=0,
                        bundles=("rss",), worked_at=LAST + MINUTE), **changes)


def compare(frame, *goals):
    state = GoalsState(goals=FrozenDict({g.id: g for g in goals}))
    thread = ex.Openings(through=LAST, shared=((DAY, "Ma première gravure"),))
    texts = {g.title_ref: f"Piste {g.id}" for g in goals}
    return _continuity(state, frame, {"own_openings": thread, "goals": {"texts": texts}})


def test_the_reaction_she_conveyed_decides_what_touched_her_in_any_language():
    db = SqlDB()
    Thread().create(db, "")
    frame = Conversation()

    def exchange(i, text, emotion, strength, **fields):
        common = dict(at=frame.now - MINUTE, person=ALICE)
        db.execute(insert(tc.thread_table()), [dict(**common, id=i, role="user", text=text)])
        row = dict(**common, id=i + 1, role="assistant", text="…", reply_to=i, emotion=emotion,
                   emotion_intensity=strength, tracked=True, handed_seq=i + 2, handed_at=frame.now) | fields
        db.execute(insert(tc.thread_table()), [row])

    exchange(1, "金継ぎ", "curious", 0.9)
    exchange(4, "Tu devrais écouter cet album ce soir", "curious", 0.6)
    exchange(7, "Je te conseille cette autre piste", "neutral", 0.9)
    exchange(10, "You should read this", "curious", 0.2)
    exchange(13, "Pas transmis", "excited", 1, handed_seq=None, handed_at=None)
    exchange(16, "Privé", "excited", 1, restricted=True)
    exchange(19, "Professionnel", "excited", 1, mode="pro")
    exchange(22, "  ", "excited", 1)
    assert [t.message for t in talk_subjects(GoalsState(), frame, db, GoalsParams())] == [1, 4]


def test_real_stops_leave_only_the_public_title_in_the_next_private_exchange(tmp_path):
    async def scenario(kernel, llm):
        frame = Conversation()
        thread = ex.Openings(through=kernel.mind.clock.now() - MINUTE)
        cases = [("Outil indisponible", {}), ("Piste bloquée", {}), ("Piste délaissée", {}),
                 ("Piste réservée", {"evolution": {"direction": "pause", "shareable": False}}),
                 ("Piste illisible", {"evolution": {"direction": "inconnue"}})]
        for title, notes in cases:
            draft = gc.GOAL_OPENED.draft(kind=gc.EXPLORATION, authority=gc.SELF, title=Content.of(title),
                bundles=("goals", "rss"), max_steps=3, source="interest:dessin", origin=gc.FROM_INTEREST, sensitivity=0)
            gid = (await kernel.mind.append([draft], emitter="goals", origin=Origin.GENESIS,
                                            correlation="recherche")).seqs[-1]
            if title == "Piste délaissée":
                ctx = _context(kernel, "goal_drop", Kind.STEP, goal_target(gid), Audience(owner=True))
                await goal_drop(DropArgs(why="motif intime"), ctx)
            else:
                ctx = _context(kernel, "report_step", Kind.STEP, goal_target(gid), Audience(owner=True))
                if title != "Outil indisponible":
                    ctx = replace(ctx, calls=(("rss_read", True),), proofs=(True,))
                await report_step(ReportArgs(verdict="blocked", summary="motif intime", **notes), ctx)
            assert not kernel.mind.frame().get(gc.SHARE_REFS(gid))
        frame.now = kernel.mind.clock.now()
        state = kernel.mind.frame().state("goals")
        loaded = await _texts(state, frame, kernel.ports)
        assert set(loaded["texts"].values()) == {"Piste bloquée", "Piste délaissée"}
        return _continuity(state, frame, {"own_openings": thread, "goals": loaded})

    text = live(tmp_path, scenario).content
    assert "difficulté" in text and "laissé cette piste" in text and "motif intime" not in text


def test_an_attempt_has_an_age_but_does_not_prove_a_discovery():
    frame = Conversation()
    body = compare(frame, goal(), goal(2, worked_at=LAST, last_step_at=LAST + MINUTE), goal(3, status=gc.STUCK, closed_at=LAST + HOUR),
                   goal(4, status=gc.ACHIEVED, closed_at=LAST + HOUR), goal(5, bundles=()), goal(6, owner=BOB),
                   goal(7, about=(BOB,)), goal(8, sensitivity=2), goal(9, shareable=False))
    assert "Ma première gravure" in body.content and "Piste 1" in body.content and "Piste 3" in body.content
    assert body.content.count("Piste") == 2 and "difficulté" in body.content
    assert body.provenance == (ex.EXCHANGE_PROVENANCE,)
    guard = _initiative_sources(frame, body.provenance)
    assert identity_c.THREAD(ALICE) in guard.reads and identity_c.PERSON(ALICE) in guard.reads
    assert identity_c.DISCLOSURE((ALICE, "", False)) in guard.reads
    assert rt.TURN((ALICE, None, None)) in guard.reads and rt.TURN(("phone_1", None, None)) in guard.reads
    assert rt.TURN((BOB, None, None)) not in guard.reads
    assert identity_c.THREAD(ALICE) not in _initiative_sources(frame, ()).reads


@pytest.mark.parametrize("offset,words", [(HOUR, "depuis"), (-HOUR, "avant")])
def test_the_chosen_discovery_is_dated_without_showing_another_result(offset, words):
    frame = Conversation(gc.DISCOVERY, "goal:1")
    body = compare(frame, goal(status=gc.ACHIEVED, closed_at=LAST + offset),
                   goal(2, status=gc.ACHIEVED, closed_at=LAST + HOUR))
    assert words in body.content and "Piste" not in body.content
    assert "découverte" not in compare(frame, goal(status=gc.ACHIEVED, closed_at=LAST, shareable=False)).content


def test_the_comparison_is_for_free_private_conversation_only():
    frame = Conversation()
    for audience in ({"person": BOB}, {"private_ok": False}, {"room": "café"}, {"public": True}):
        closed = Conversation()
        closed.audience = replace(frame.audience, **audience)
        assert compare(closed) is None
    for extra in ("mode", "room", "strand"):
        work = Conversation()
        work.episode = replace(work.episode, attrs={"reason": nc.NEED_SOCIAL, extra: "pro"})
        assert compare(work) is None
    assert compare(Conversation(gc.REMIND, "goal:1")) is None
    frame.unanswered = 1
    assert compare(frame) is None


@pytest.mark.parametrize("reply_to,accepted", [(2, True), (2, False), (1, True)])
async def test_their_turn_is_distinct_from_her_answer_even_in_the_same_instant(reply_to, accepted):
    frame, db = Conversation(), SqlDB()
    Thread().create(db, "")
    t = tc.thread_table()

    def add(i, **fields):
        row = dict(id=i, at=LAST, person=ALICE, role="assistant", kind=Kind.INITIATIVE,
                   text=f"Parole {i}", handed_at=LAST) | fields
        db.execute(insert(t), [row])

    add(1)
    add(2, role="user", kind="message", handed_at=None, person="phone_1", text="Mon sac dans le train")
    add(3, kind=Kind.REPLY, reply_to=reply_to, handed_at=LAST if accepted else None)
    for i, where in enumerate((dict(person=BOB), dict(room="café"), dict(mode="pro"), dict(strand="bureau")), 4):
        add(i, role="user", kind="message", at=LAST + MINUTE, handed_at=None, **where)
    thread = await _own_openings(None, frame, {"store": db})
    answered = accepted and reply_to == 2
    assert thread.received == ex.LastTurn(LAST, LAST, LAST if answered else 0)
    body = _continuity(GoalsState(), frame, {"own_openings": thread})
    assert "Son dernier message" in body.content and "Il suivait ton initiative" in body.content
    assert ("Tu as répondu" in body.content) is answered
    assert "Mon sac" not in body.content  # ses mots ne sont pas recopiés dans l'état interne

    add(8, role="user", kind="message", handed_at=None, text="En fait, je l’ai retrouvé")
    thread = await _own_openings(None, frame, {"store": db})
    assert thread.received == ex.LastTurn(LAST)
    body = _continuity(GoalsState(), frame, {"own_openings": thread})
    assert "Tu as répondu" not in body.content and "Il suivait ton initiative" not in body.content


@pytest.mark.parametrize("prior", [None, dict(handed_at=None), dict(restricted=True), dict(mode="pro")])
async def test_hearing_someone_does_not_require_a_previous_initiative_or_reveal_a_protected_one(prior):
    frame, db = Conversation(), SqlDB()
    Thread().create(db, "")
    t = tc.thread_table()
    if prior is not None:
        previous = dict(id=1, at=LAST, person=ALICE, role="assistant", kind=Kind.INITIATIVE,
                        text="Une parole confidentielle", handed_at=LAST)
        db.execute(insert(t), [previous | prior])
    db.execute(insert(t), [dict(id=2, at=LAST + MINUTE, person=ALICE, role="user", kind="message",
                                text="Je voulais te dire quelque chose.")])
    thread = await _own_openings(None, frame, {"store": db})
    assert not thread.shared and thread.received == ex.LastTurn(LAST + MINUTE)
    body = _continuity(GoalsState(), frame, {"own_openings": thread})
    assert "Son dernier message" in body.content and "confidentielle" not in body.content
    assert "initiative" not in body.content and "Tu as répondu" not in body.content
    assert body.provenance == (ex.EXCHANGE_PROVENANCE,)


@pytest.mark.parametrize("who,expected", [("ext_42", Outcome.SUPERSEDED), (BOB, Outcome.DONE)])
def test_a_correction_on_a_linked_address_supersedes_the_initiative_in_flight(tmp_path, who, expected):
    script = Script(reply="Je comprends.")

    def respond(req):
        if req.role == "initiative":
            return LLMResponse("Tu as retrouvé ton sac ?")
        return script(req)

    kernel, clock, llm, out = build(tmp_path, respond, latency=lambda req: 60 if req.role == "initiative" else 0)

    async def scenario():
        await boot(kernel)
        mind = kernel.mind
        try:
            kernel.scheduler.stop()
            await kernel.scheduler.cancel_all()
            await kernel.set_params("identity", IdentityParams(owners=(ALICE,)))
            await kernel.set_params("expression", ExpressionParams(murmur_chance=0, murmur_charged_chance=0))
            await befriend(kernel, ALICE, soc.CLOSE)
            await connect(kernel, ALICE, "Alice")
            await mind.append([identity_c.LINKED.draft(handle="ext_42", person=ALICE)], emitter="identity",
                              correlation="op", origin=Origin.EXTERNAL)
            await chat(kernel, ALICE, ["J’ai oublié mon sac dans le train."])
            await kernel.effects.drain()
            await asyncio.sleep(3600)
            row, = pool([("needs", Candidate(Kind.INITIATIVE, ALICE, nc.NEED_SOCIAL, 4, FrozenDict()))],
                        arbitration(), lambda view: [])
            future = kernel.lanes.submit(EpisodeRequest(kind=Kind.INITIATIVE, target=ALICE, reason=nc.NEED_SOCIAL,
                                                       selected=row))
            await asyncio.sleep(10)
            # L'arrivée seule, sans lancer une réponse qui interromprait elle-même l'initiative.
            incoming = rt.PERCEPTION_RECEIVED.draft(handle=who, channel="web", text=Content.of("Sac retrouvé !"))
            await mind.append([incoming], emitter="runtime", correlation="suite", origin=Origin.EXTERNAL)
            report = await future
            await kernel.effects.drain()
            assert report.outcome == expected, report
            sent = [d for d in out.items if "retrouvé" in d.text]
            assert bool(sent) is (expected == Outcome.DONE)
            if expected == Outcome.SUPERSEDED:
                assert "runtime.turn" in report.detail
            else:
                [call] = [c for c in llm.calls if c.role == "initiative"]
                assert "Son dernier message" in call.system_volatile or any(
                    "Son dernier message" in m.content for m in call.messages)
        finally:
            await kernel.stop()

    run_virtual(clock, scenario)
