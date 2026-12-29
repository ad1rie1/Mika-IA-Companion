"""Les effets observés de ses réponses accompagnent le seul souvenir qui les justifie (ADR 0409)."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

import pytest

from mika.contracts import memory as c
from mika.faculties.memory import faculty, kept, recall
from mika.faculties.memory.conversation import Conversation, Line, Speaker
from mika.faculties.memory.extraction import Extraction, XSouvenir
from mika.faculties.memory.faculty import MemoryState
from mika.faculties.memory.params import MemoryParams
from mika.faculties.memory.projections import Chunks, Items
from mika.faculties.memory.speakers import People
from mika.faculties.transcript.faculty import TranscriptParams
from mika.kernel.clock import DAY
from mika.kernel.events import Content
from mika.kernel.frame import Audience
from mika.sim.clock import run_virtual
from mika.vocab.episodes import PRO, Kind
from mika.vocab.privacy import Verdict
from tests.fixtures.memory import SIX, Script, chat, event, seq_of
from tests.fixtures.mika import boot, build, connect
from tests.fixtures.sqldb import SqlDB

PERSON = "user_2"
ACTION = "Tu préfères une liste pour préparer cet entretien ?"
REACTION = "Ta liste ne m’a pas aidée, je voulais juste parler de ma peur."
MEMORY = "Alice m’a dit que ma liste pour préparer son entretien lui avait pesé."
LESSON = "J’ai peut-être proposé un plan trop tôt."
NOTE = dict(action=101, reaction=102, extrait=REACTION, piste=LESSON)


def memory(**changes):
    return dict(texte=MEMORY, personnes=["[P1]"], importance=4, messages=[101, 102], retour=NOTE) | changes


@pytest.mark.parametrize("changes,line,thread,valid", [
    ({}, {}, {}, True), ({"retour": None}, {}, {}, False), ({"retour": 7}, {}, {}, False),
    ({"retour": NOTE | {"extrait": "aidée"}}, {}, {}, False),
    ({"retour": NOTE | {"reaction": 103}}, {}, {}, False),
    ({"retour": NOTE | {"action": 102, "reaction": 101}}, {}, {}, False),
    ({"retour": NOTE | {"piste": "Alice voulait une autre réponse."}}, {}, {}, False),
    ({"retour": NOTE | {"piste": REACTION}}, {}, {}, False),
    ({"messages": [102]}, {}, {}, False), ({"messages": []}, {}, {}, False),
    ({"secret": True}, {}, {}, False), ({"sensibilite": "confidence"}, {}, {}, False),
    ({}, {"work": True}, {}, False), ({}, {"lie": True}, {}, False), ({}, {"unkept": True}, {}, False),
    ({}, {"veiled": True}, {}, False), ({}, {"floor": 1}, {}, False), ({}, {"person": PERSON}, {}, False),
    ({}, {}, {"room": "salon"}, False), ({}, {}, {"relayed": PERSON}, False),
])
async def test_proof_is_optional_and_cannot_distort_the_memory(changes, line, thread, valid):
    db = SqlDB()
    try:
        Items().create(db, "")
        Chunks().create(db, "")
        frame = NS(now=DAY, root=None, get=lambda k: NS(name="Mika") if k.name == "self.persona" else (),
                   env=NS(tz_of=lambda root: ZoneInfo("Europe/Paris")))
        speakers = (Speaker("P1", PERSON, "Alice"),)
        lines = (Line(101, 1, "Mika", ACTION, **line), Line(102, 2, "Alice", REACTION, PERSON))
        conv = Conversation("private:user_2", speakers, lines, **thread)
        ex = Extraction(souvenirs=[XSouvenir(**memory(**changes))])
        people = People.of(speakers, {"alice": (PERSON,)}, "Mika")
        drafts = await kept._drafts(ex, frame, MemoryState(), db, conv, people, [], [], None, MemoryParams(), "x")
        d, = (draft.data for draft in drafts if draft.type == c.REMEMBERED)
        assert d.text.text == MEMORY
        assert d.exchange == ((101, 102) if valid else None)
        assert (d.lesson.text if d.lesson else None) == (LESSON if valid else None)
    finally:
        db.conn.close()


def test_feedback_is_scoped_to_the_permitted_memory_and_withdrawn_with_it():
    speakers = (PERSON,)
    draft = c.REMEMBERED.draft(text=Content(ref="mem"), lesson=Content(ref="note"), exchange=(2, 3),
                               about=speakers, told_by=speakers, heard_by=speakers, lived=True, sources=(2, 3))
    state = faculty._feedback(MemoryState(), event(draft, 4), None)
    assert len(state.feedback) == 1
    assert faculty._feedback(state, event(draft, 5), None) == state
    item = NS(id=4, about=speakers, told_by=speakers, heard_by=speakers, constraints=(), secret=False,
              internal_only=False, sensitivity=1)
    original = recall.Recalled(item, Verdict(True), MEMORY)
    private = Audience(private_ok=True, person=PERSON, public=False)

    def shown(aud=private, kind=Kind.REPLY, recalled=original, content=LESSON, **attrs):
        out = recall.Recall(memories=[recalled])
        frame = NS(episode=NS(kind=kind, target=PERSON, attrs=attrs), audience=aud, get=lambda _: PERSON)
        recall._feedback(state, frame, NS(content=lambda refs: {"note": content}), out)
        return out.memories[0].lesson

    assert shown() == LESSON
    assert not shown(mode=PRO) and not shown(strand="projet") and not shown(room="salon")
    assert not shown(kind=Kind.STEP) and not shown(content="")
    for changes in (dict(person="user_3"), dict(private_ok=False), dict(room="groupe"), dict(public=True)):
        assert not shown(replace(private, **changes))
    for verdict in (Verdict(False), Verdict(True, witness=True), Verdict(True, secret=True)):
        assert not shown(recalled=replace(original, verdict=verdict))
    assert not shown(recalled=replace(original, evidence=(4, 8)))
    hidden = c.DELICATE.draft(person=PERSON, items=(4,))
    assert not faculty._feedback_withdrawn(state, event(hidden, 6), None).feedback
    state = faculty._feedback_withdrawn(state, event(c.RETRACTED.draft(item=4), 6), None)
    assert not state.feedback and not shown()


def test_two_different_effects_stay_with_their_own_memories():
    speakers = (PERSON,)
    frame = NS(episode=NS(kind=Kind.REPLY, target=PERSON, attrs={}), get=lambda _: PERSON,
               audience=Audience(private_ok=True, person=PERSON, public=False))
    notes = {"a": LESSON, "b": "Cette fois, une liste a aidé à commencer."}
    state = MemoryState()
    items = []
    for seq, ref in [(4, "a"), (8, "b")]:
        sources = seq - 2, seq - 1
        draft = c.REMEMBERED.draft(text=Content(ref=f"mem{seq}"), lesson=Content(ref=ref), exchange=sources,
                                   about=speakers, told_by=speakers, heard_by=speakers, lived=True, sources=sources)
        state = faculty._feedback(state, event(draft, seq), None)
        item = NS(id=seq, about=speakers, told_by=speakers, heard_by=speakers, constraints=(), secret=False,
                  internal_only=False, sensitivity=1)
        items.append(recall.Recalled(item, Verdict(True), str(seq)))
    out = recall.Recall(memories=items)
    requests = []

    def content(refs):
        requests.append(set(refs))
        return {key: notes[key] for key in refs}

    recall._feedback(state, frame, NS(content=content), out)
    assert [r.lesson for r in out.memories] == [notes["a"], notes["b"]]
    selected = recall.Recall(memories=[replace(items[0], lesson="")])
    recall._feedback(state, frame, NS(content=content), selected)
    assert selected.memories[0].lesson == notes["a"]
    assert requests == [{"a", "b"}, {"a"}]


def test_real_private_exchange_recall_replay_and_forgetting(tmp_path):
    def extract(prompt):
        actions, reactions = seq_of(prompt, ACTION), seq_of(prompt, REACTION)
        if actions and reactions:
            a, b = actions[0], reactions[0]
            return {"souvenirs": [memory(messages=[a, b], retour=NOTE | dict(action=a, reaction=b))]}
        return None

    script = Script(extract, reply=lambda message: ACTION if "convoquée" in message else "Je vois.")
    kernel, clock, _, _ = build(tmp_path, script)

    async def main():
        await boot(kernel)
        try:
            await kernel.set_params("transcript", TranscriptParams(window=5, window_step=1))
            await connect(kernel, PERSON, "Alice")
            await chat(kernel, PERSON, ["Je suis convoquée à un entretien.", REACTION, *SIX[2:]])
            await asyncio.sleep(15 * 60)
            mind = kernel.mind
            note, = mind.frame().state("memory").feedback
            assert mind.store.content([note.ref])[note.ref] == LESSON
            await mind.rebuild(["memory"])
            assert mind.frame().state("memory").feedback == (note,)
            question = "Tu te souviens de la liste pour préparer mon entretien ?"
            await chat(kernel, PERSON, [question])
            prompt = script.replies(PERSON)[-1]
            assert REACTION not in prompt
            assert MEMORY in prompt and prompt.count(LESSON) == 1
            await connect(kernel, "user_3", "Bob")
            await chat(kernel, "user_3", [question])
            assert LESSON not in script.replies("user_3")[-1]
            await kernel.forget(PERSON)
            await mind.rebuild(["memory"])
            assert not mind.frame().state("memory").feedback
            assert not mind.store.content([note.ref]).get(note.ref)
        finally:
            await kernel.stop()

    run_virtual(clock, main)
