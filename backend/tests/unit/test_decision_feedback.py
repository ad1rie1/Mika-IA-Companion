"""Les effets observés de ses réponses accompagnent le seul souvenir qui les justifie (ADR 0409)."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

import pytest

from mika.contracts import memory as c
from mika.contracts import others as others_c
from mika.contracts import runtime as rt
from mika.faculties.expression.faculty import ExpressionParams
from mika.faculties.memory import faculty, kept, recall, recall_sections, tools
from mika.faculties.memory.conversation import Conversation, Line, Speaker
from mika.faculties.memory.extraction import Extraction, XSouvenir
from mika.faculties.memory.faculty import MemoryState
from mika.faculties.memory.params import MemoryParams
from mika.faculties.memory.projections import Chunks, Items
from mika.faculties.memory.speakers import People
from mika.faculties.self import inner
from mika.faculties.transcript.faculty import TranscriptParams
from mika.kernel.arbitration import Row
from mika.kernel.clock import DAY, MINUTE
from mika.kernel.events import Content, Origin, VoiceProvenance
from mika.kernel.frame import Audience, EpisodeRef
from mika.kernel.state import FrozenDict
from mika.ports.llm import LLMResponse
from mika.runtime.pipeline import EpisodeRequest
from mika.sim.clock import run_virtual
from mika.vocab.episodes import PRO, Kind
from mika.vocab.phrasebook import phrase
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
    item = NS(id=4, status=c.ACTIVE_STATUS, kind=c.EPISODE_MEMORY, about=speakers, told_by=speakers,
              heard_by=speakers, constraints=(), secret=False, internal_only=False, sensitivity=1)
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
    for changes in (dict(status=c.RETRACTED_STATUS), dict(kind=c.BELIEF), dict(secret=True), dict(sensitivity=3),
                    dict(internal_only=True), dict(heard_by=(PERSON, "user_3")), dict(constraints=(1,))):
        assert not shown(recalled=replace(original, item=NS(**(vars(item) | changes))))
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
        item = NS(id=seq, status=c.ACTIVE_STATUS, kind=c.EPISODE_MEMORY, about=speakers, told_by=speakers,
                  heard_by=speakers, constraints=(), secret=False, internal_only=False, sensitivity=1)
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


def test_delayed_initiatives_and_opposite_reactions_share_a_memory_but_keep_their_own_evidence(tmp_path):
    other = "Cette fois, ta liste m’a aidée à commencer."
    positive = "Une liste a pu m’aider à rendre le début plus facile cette fois."
    shared = "On a discuté de la liste de préparation pour son entretien."
    subject = "moment:123"
    reason = "need_social"
    seen = []

    def extract(prompt):
        actions = seq_of(prompt, ACTION)
        for text, lesson in ((REACTION, LESSON), (other, positive)):
            reactions = seq_of(prompt, text)
            if actions and reactions:
                a, b = actions[-1], reactions[-1]
                seen.append((a, b))
                return {"souvenirs": [
                    memory(texte="J’ai déjà parlé d’une liste autrefois.", messages=[a], retour=None),
                    memory(texte=shared, messages=[a, b], retour=dict(action=a, reaction=b, extrait=text, piste=lesson))]}
        return None

    script = Script(extract, reply="Je vois.")
    kernel, clock, _, _ = build(tmp_path, script)

    async def main():
        await boot(kernel)
        mind = kernel.mind
        try:
            await connect(kernel, PERSON, "Alice")
            for n, response in enumerate((REACTION, other)):
                await chat(kernel, PERSON, ["Je prépare mon entretien."])
                stamp = dict(emitter="runtime", correlation=f"occasion-{n}", origin=Origin.KERNEL)
                voice = VoiceProvenance(call_id="x", persona_hash="", role="initiative", model="m")
                await mind.append([rt.EPISODE_STARTED.draft(kind=Kind.INITIATIVE, target=PERSON, reason=reason,
                                                             subject=subject)], **stamp)
                await mind.append([rt.UTTERANCE.draft(kind=Kind.INITIATIVE, text=Content.of(ACTION), target=PERSON,
                                                       channel="web", voice=voice)], **stamp)
                await mind.append([rt.EPISODE_ENDED.draft(kind=Kind.INITIATIVE, outcome="done", target=PERSON)], **stamp)
                await asyncio.sleep(12 * 60)
                assert ACTION in script.extracts()[-1]
                await chat(kernel, PERSON, [response])
                await asyncio.sleep(12 * 60)
                assert len(mind.frame().state("memory").feedback) == n + 1
            first, second = mind.frame().state("memory").feedback
            assert first.item == first.entry == second.item < second.entry and first.at < second.at
            assert [b for a, b in seen] == [first.reaction, second.reaction]
            assert first.scopes == second.scopes == faculty.initiative_scopes([reason], subject)
            assert len(mind.store.latest([c.REMEMBERED.name], 10)) == 1
            await mind.rebuild(["memory"])
            state = mind.frame().state("memory")
            assert state.feedback == (first, second)

            frame = mind.frame()
            for keeper in (PERSON, "user_3"):
                matter = inner.gather(frame, mind.store, frame.state("self"), inner.SelfParams(), keeper)
                prompt = inner.prompt_of(matter, frame, None)
                assert (LESSON in prompt) == (positive in prompt) == (keeper == PERSON)

            async def recall_and_search(kind=Kind.INITIATIVE, target=PERSON, **attrs):
                ep = EpisodeRef("test", kind, target, attrs=FrozenDict({"subject": subject, "reason": reason, **attrs}))
                aud = Audience(private_ok=True, public=False, person=target)
                frame = mind.frame(episode=ep, audience=aud)
                out = await recall._recall(state, frame, kernel.ports)
                if target == PERSON and not attrs:
                    section = recall_sections._body(out, frame, witness=False)
                    assert LESSON in section.content and positive in section.content
                    for note in (first, second):
                        assert c.provenance_of(note.reaction, c.FEEDBACK_PROVENANCE) in section.provenance
                ctx = NS(frame=frame, ports=kernel.ports, state=state)
                answer = await tools.memory_search(tools.SearchArgs(query=shared), ctx)
                return " ".join(r.lesson for r in out.memories), answer

            for kind in (Kind.INITIATIVE, Kind.REPLY):
                for shown in await recall_and_search(kind):
                    assert shown.count(LESSON) == shown.count(positive) == 1
                    assert shown.index(LESSON) < shown.index(positive)
            # Un renforcement est daté même si l'autre observation est sortie de l'index.
            state = replace(state, feedback=(second,))
            only, found = await recall_and_search(reasons=(reason,))
            for shown in (only, found):
                assert positive in shown and LESSON not in shown and c.age_words(second.at, frame.now) in shown
            state = replace(state, feedback=(first, second))
            for attrs in [dict(subject="moment:333"), dict(reason="other"), dict(target="user_3"),
                          dict(mode=PRO), dict(room="groupe"), dict(strand="work"),
                          dict(reasons=(reason, c.KEEP_PROMISE))]:
                for shown in await recall_and_search(**attrs):
                    assert LESSON not in shown and positive not in shown

            # Même si le lot ordinaire ne contient plus le souvenir, le bon sujet peut encore le rappeler.
            await kernel.set_params("memory", MemoryParams(max_person_items=1))
            people = (PERSON,)
            await mind.append([c.REMEMBERED.draft(text=Content.of(f"Sa collection de disques, volume {i}."),
                                                  importance=1, about=people, told_by=people, heard_by=people)
                               for i in range(45)], emitter="memory", correlation="collection", origin=Origin.GENESIS)
            assert positive in (await recall_and_search(reasons=(reason,)))[0]
            assert not (await recall_and_search(subject="moment:333"))[0]
            await kernel.set_params("memory", MemoryParams(max_person_items=0))
            automatic, deliberate = await recall_and_search(reasons=(reason,))
            assert not automatic and positive in deliberate
            await kernel.forget(PERSON)
            await mind.rebuild(["memory"])
            assert not mind.frame().state("memory").feedback
            assert not any(mind.store.content([first.ref, second.ref]).values())
        finally:
            await kernel.stop()

    run_virtual(clock, main)


def test_a_deferred_reaction_reaches_the_actual_initiative_prompt_once(tmp_path):
    attempts = []
    feedback = []

    def respond(req):
        if req.role == "initiative":
            return LLMResponse(ACTION if not feedback else "[SILENCE]")
        if req.role == "extract":
            prompt = req.messages[-1].content
            reactions = seq_of(prompt, REACTION)
            if reactions:
                actions = seq_of(prompt, ACTION)
                attempts.append((actions, reactions))
                if len(attempts) == 1:
                    return LLMResponse("illisible")
        return original(req)

    def extract(prompt):
        if not (actions := seq_of(prompt, ACTION)) or not (reactions := seq_of(prompt, REACTION)):
            return None
        a, b = actions[-1], reactions[-1]
        return {"souvenirs": [memory(messages=[a, b], retour=NOTE | dict(action=a, reaction=b))]}

    original = Script(extract, reply="D’accord.")
    kernel, clock, llm, _ = build(tmp_path, respond)

    async def main():
        await boot(kernel)
        mind = kernel.mind
        try:
            await kernel.set_params("memory", MemoryParams(retry_us=MINUTE))
            await kernel.set_params("expression", ExpressionParams(murmur_chance=0, murmur_charged_chance=0))
            await connect(kernel, PERSON, "Alice")
            await chat(kernel, PERSON, ["Je prépare mon entretien."])

            async def follow():
                reason, subject = others_c.FOLLOW_UP, "moment:123"
                args = FrozenDict({"brief:others": phrase("others.initiative.follow_up", who="Alice"),
                                   "subject": subject})
                selected = Row(Kind.INITIATIVE, PERSON, (("others", reason, 9.0),), 0.0, (), 9.0, 1.0, args=args)
                await kernel.lanes.submit(EpisodeRequest(kind=Kind.INITIATIVE, target=PERSON, reason=reason,
                                                         subject=subject, selected=selected))

            await follow()
            await asyncio.sleep(10 * 60)
            await chat(kernel, PERSON, [REACTION])
            await asyncio.sleep(12 * 60)
            feedback.extend(mind.frame().state("memory").feedback)
            note, = feedback
            assert len(attempts) == 2 and attempts[0] == attempts[1]
            queued = [json.loads(e.data) for e in mind.store.latest([c.EXTRACTION_DEFERRED.name], 10)]
            job, = [d for d in queued if d["status"] == c.RETRY_QUEUED]
            assert note.reaction in job["messages"] and attempts[0][0][0] not in job["messages"]
            assert note.item == note.entry
            await follow()
            prompts = [req for req in llm.calls if req.role == "initiative"]
            assert len(prompts) == 2
            assert sum(m.content.count(LESSON) for m in prompts[-1].messages) == 1
        finally:
            await kernel.stop()

    run_virtual(clock, main)
