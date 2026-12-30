"""Ce qui s'est passé depuis leur échange et ce qui a vraiment été transmis."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC
from types import SimpleNamespace as NS

import pytest
from sqlalchemy import insert, select

from mika.app.composition import _initiative_sources
from mika.contracts import attention as attention_c
from mika.contracts import expression as ex
from mika.contracts import goals as gc
from mika.contracts import identity as identity_c
from mika.contracts import memory as mc
from mika.contracts import needs as nc
from mika.contracts import runtime as rt
from mika.contracts import transcript as tc
from mika.faculties.expression.habits import _own_openings, _own_words
from mika.faculties.goals.faculty import Goal, GoalsState
from mika.faculties.goals.prompt import _continuity
from mika.faculties.transcript import Thread
from mika.kernel.clock import DAY, HOUR, MINUTE, local
from mika.kernel.events import Content, VoiceProvenance
from mika.kernel.frame import Audience, EpisodeRef
from mika.kernel.state import FrozenDict
from mika.vocab.episodes import Kind
from tests.fixtures.memory import event
from tests.fixtures.sqldb import SqlDB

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
              accepted(14, 15), say(15)]
    for suffix in ("", "_rebuilt"):
        table.create(db, suffix)
        for batch in ([events] if suffix else [[e] for e in events]):
            table.apply(db, batch, suffix)
        t = tc.thread_table(suffix)
        rows = db.query_mind(select(t.c.id, t.c.handed_at).order_by(t.c.id))
        assert list(rows) == [(1, LAST + 2), (4, LAST + 5), (6, LAST + 7), (8, LAST + 9), (10, LAST + 11), (15, None)]
    result = await _own_openings(None, Conversation(), {"store": db})
    assert result.through == LAST + 10 and result.shared == ((LAST + 1, "Récit 1"),)
    assert await _own_words(None, Conversation(), {"store": db}) == ((LAST + 1, "Récit 1"), (LAST + 15, "Récit 15"))
    table.forget(db, ALICE, "")
    assert not (await _own_openings(None, Conversation(), {"store": db})).shared


def goal(i=1, **changes):
    return replace(Goal(i, gc.EXPLORATION, gc.SELF, f"title{i}", DAY, origin=gc.FROM_INTEREST, sensitivity=0,
                        bundles=("rss",), last_step_at=LAST + MINUTE), **changes)


def compare(frame, *goals):
    state = GoalsState(goals=FrozenDict({g.id: g for g in goals}))
    thread = ex.Openings(through=LAST, shared=((DAY, "Ma première gravure"),))
    texts = {g.title_ref: f"Piste {g.id}" for g in goals}
    return _continuity(state, frame, {"own_openings": thread, "goals": {"texts": texts}})


def test_an_attempt_has_an_age_but_does_not_prove_a_discovery():
    frame = Conversation()
    body = compare(frame, goal(), goal(2, last_step_at=LAST), goal(3, status=gc.STUCK, closed_at=LAST + HOUR),
                   goal(4, status=gc.ACHIEVED, closed_at=LAST + HOUR), goal(5, bundles=()), goal(6, owner=BOB),
                   goal(7, about=(BOB,)), goal(8, sensitivity=2), goal(9, shareable=False))
    assert "Ma première gravure" in body.content and "Piste 1" in body.content and "Piste 3" in body.content
    assert body.content.count("Piste") == 2 and "difficulté" in body.content
    assert body.provenance == (ex.EXCHANGE_PROVENANCE,)
    guard = _initiative_sources(frame, body.provenance)
    assert identity_c.THREAD(ALICE) in guard.reads and identity_c.PERSON(ALICE) in guard.reads
    assert identity_c.DISCLOSURE((ALICE, "", False)) in guard.reads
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
