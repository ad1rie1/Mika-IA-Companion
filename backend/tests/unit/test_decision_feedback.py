"""Les effets observés de ses réponses accompagnent le seul souvenir qui les justifie (ADR 0409)."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

import pytest

from mika.contracts import agency as agency_c
from mika.contracts import expression as ec
from mika.contracts import memory as c
from mika.contracts import others as others_c
from mika.contracts import runtime as rt
from mika.contracts import self_ as self_c
from mika.contracts import social as social_c
from mika.faculties.expression.faculty import ExpressionParams
from mika.faculties.memory import faculty, kept, recall, recall_sections, tools
from mika.faculties.memory.conversation import Conversation, Line, Speaker
from mika.faculties.memory.extraction import Extraction, XCroyance, XEvenement, XRetour, XSouvenir
from mika.faculties.memory.faculty import MemoryState
from mika.faculties.memory.hearing import items_by_id
from mika.faculties.memory.inspect import KeptLine, _detail
from mika.faculties.memory.params import MemoryParams
from mika.faculties.memory.projections import Chunks, Items
from mika.faculties.memory.speakers import People
from mika.faculties.others.initiative import _follow_up
from mika.faculties.self import inner
from mika.faculties.transcript.faculty import TranscriptParams
from mika.kernel.arbitration import Row
from mika.kernel.clock import DAY, HOUR, MINUTE
from mika.kernel.codec import h64
from mika.kernel.events import Content, Origin, VoiceProvenance
from mika.kernel.frame import Audience, EpisodeRef
from mika.kernel.state import FrozenDict
from mika.ports.llm import LLMResponse
from mika.runtime.operations import FIXED_FIELD, perform
from mika.runtime.pipeline import EpisodeRequest
from mika.sim.clock import run_virtual
from mika.vocab.episodes import PRO, Kind
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Verdict
from tests.fixtures.memory import SIX, Script, chat, event, seq_of
from tests.fixtures.mika import at_paris, befriend, boot, build, connect
from tests.fixtures.sqldb import SqlDB
from tests.unit.test_memory_privacy import tie

PERSON = "user_2"
ACTION = "Tu préfères une liste pour préparer cet entretien ?"
REACTION = "Ta liste ne m’a pas aidée, je voulais juste parler de ma peur."
MEMORY = "Alice m’a dit que ma liste pour préparer son entretien lui avait pesé."
LESSON = "J’ai peut-être proposé un plan trop tôt."
NOTE = dict(action=101, reaction=102, extrait=REACTION, piste=LESSON)


def test_feedback_and_future_events_give_different_meanings_to_sharing():
    passage = XRetour.model_fields["partage"].description
    assert "passage exact" in passage and "ton" in passage
    assert passage != XEvenement.model_fields["partage"].description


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


async def test_a_promised_question_can_teach_a_later_follow_up_after_the_calendar_has_moved_on():
    from tests.unit.test_knowledge_coherence import Frame, Store

    db, frame = Store(), Frame(Audience(private_ok=True, public=False, person=PERSON, level=2))
    speakers = (PERSON,)
    title = "Son entretien à la librairie"
    draft = c.EVENT_NOTED.draft(text=Content.of(title), when=frame.now - 6 * DAY,
                                about=speakers, told_by=speakers, guidance_source=1)
    state = faculty._noted(MemoryState(), db.put(draft, 2, frame.now - 7 * DAY), NS(params=None))
    taken = c.MOMENT_FOLLOWED.draft(event=2, thread=2, occurrence=draft.data.when, action=3)
    state = faculty._followed(state, db.put(taken, 4, frame.now - 6 * DAY), None)
    reaction = c.REMEMBERED.draft(text=Content.of(MEMORY), lesson=Content(ref="note"), exchange=(3, 5),
                                  about=speakers, told_by=speakers, heard_by=speakers, lived=True, sources=(3, 5))
    state = faculty._feedback(state, db.put(reaction, 6, frame.now - 6 * DAY), None)
    note, = state.feedback
    assert note.requested and note.moment == 2
    assert faculty._feedback_to(state, None, PERSON) == (c.ReactionRef(6, note.at, "note", requested=True,
                                                                      reaction=5, entry=6),)
    assert note.scopes == faculty.initiative_scopes([others_c.FOLLOW_UP], "moment:2")
    current = c.EVENT_NOTED.draft(text=Content.of(title), when=frame.now, about=speakers, told_by=speakers)
    state = faculty._noted(state, db.put(current, 7, frame.now), NS(params=None))
    assert 2 not in state.events
    frame.episode = NS(kind=Kind.INITIATIVE, target=PERSON, attrs=dict(subject="moment:7", reason=others_c.FOLLOW_UP))
    assert await recall.feedback_for(state, frame, {"store": db}) == (note,)
    frame.episode.attrs["reason"] = next(iter(agency_c.OWED))
    assert not await recall.feedback_for(state, frame, {"store": db})
    frame.episode.attrs["reason"] = others_c.FOLLOW_UP
    assert not await recall.feedback_for(replace(state, feedback=(replace(note, at=frame.now - 40 * DAY),)),
                                         frame, {"store": db})
    db.conn.close()


@pytest.mark.parametrize("versions", [(0,), (3,), (-1,), (1, 1), (1, 2, 3)])
def test_an_invalid_motivation_reference_cannot_credit_a_reaction(versions):
    speakers = (PERSON,)
    draft = c.REMEMBERED.draft(text=Content(ref="mem"), lesson=Content(ref="note"), exchange=(3, 4),
                               about=speakers, told_by=speakers, heard_by=speakers, lived=True, sources=(3, 4),
                               motivations_shown=versions)
    note, = faculty._feedback(MemoryState(), event(draft, 5), None).feedback
    assert not note.motivations_shown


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
    for verdict in (Verdict(False), Verdict(True, witness=True), Verdict(True, secret=True), Verdict(True, level=3)):
        assert not shown(recalled=replace(original, verdict=verdict))
    assert not shown(recalled=replace(original, evidence=(4, 8)))
    for changes in (dict(status=c.RETRACTED_STATUS), dict(kind=c.BELIEF), dict(secret=True), dict(sensitivity=3),
                    dict(internal_only=True), dict(heard_by=(PERSON, "user_3")), dict(constraints=(1,))):
        assert not shown(recalled=replace(original, item=NS(**(vars(item) | changes))))
    hidden = c.DELICATE.draft(person=PERSON, items=(4,))
    assert not faculty._withdrawn(state, event(hidden, 6), None).feedback
    state = faculty._withdrawn(state, event(c.RETRACTED.draft(item=4), 6), None)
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


@pytest.mark.parametrize("confirmed,quote,credit", [
    ("", ACTION, 0), ("aspiration:1", ACTION, 0), ("aspiration:2", None, 0),
    ("aspiration:2", "une autre liste", 0), ("aspiration:2", "une liste pour préparer", 2),
])
def test_delayed_reactions_share_a_memory_but_keep_their_own_evidence(tmp_path, confirmed, quote, credit):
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
                    memory(texte=shared, messages=[a, b], retour=dict(action=a, reaction=b, extrait=text,
                                                                    piste=lesson, partage=quote))]}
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
                shown = (c.provenance_of(1, c.TRIAL_PROVENANCE), c.provenance_of(2, self_c.ASPIRATION_PROVENANCE),
                         c.provenance_of(4, self_c.MOTIVATION_PROVENANCE), c.provenance_of(3, self_c.MOTIVATION_PROVENANCE))
                proof = "aspiration:2"
                marks = ((ec.ADDRESSED, proof), (ec.TOLD, f"0:{len(ACTION)}"))
                utterance = rt.UTTERANCE.draft(kind=Kind.INITIATIVE, text=Content.of(ACTION), target=PERSON,
                                                provenance=shown if n else (), tracked=bool(n and confirmed),
                                                annotations=marks if n and confirmed else (), channel="web", voice=voice)
                said = await mind.append([utterance], **stamp)
                if n and confirmed:
                    receipt = ec.HANDED_OVER.draft(utterance=said.seqs[0], subject=confirmed)
                    await mind.append([receipt], emitter="expression", correlation=stamp["correlation"], origin=Origin.KERNEL)
                await mind.append([rt.EPISODE_ENDED.draft(kind=Kind.INITIATIVE, outcome="done", target=PERSON)], **stamp)
                await asyncio.sleep(12 * 60)
                assert ACTION in script.extracts()[-1]
                await chat(kernel, PERSON, [response])
                await asyncio.sleep(12 * 60)
                assert len(mind.frame().state("memory").feedback) == n + 1
            first, second = mind.frame().state("memory").feedback
            assert not first.trial_shown and second.trial_shown == 1
            assert [r.trial_shown for r in mind.frame().get(c.FEEDBACK_TO(PERSON))] == [0, 1]
            assert [r.aspiration_shared for r in mind.frame().get(c.FEEDBACK_TO(PERSON))] == [0, credit]
            assert [r.motivations_shown for r in mind.frame().get(c.FEEDBACK_TO(PERSON))] == [(), (3, 4)]
            assert first.item == first.entry == second.item < second.entry and first.at < second.at
            assert [b for a, b in seen] == [first.reaction, second.reaction]
            assert first.scopes == second.scopes == faculty.initiative_scopes([reason], subject)
            assert len(mind.store.latest([c.REMEMBERED.name], 10)) == 1
            await mind.rebuild(["memory"])
            state = mind.frame().state("memory")
            assert state.feedback == (first, second)

            frame = mind.frame()
            kept_item = items_by_id(mind.store, [first.item])[first.item]
            fields = _detail(KeptLine(kept_item, (), None), frame, {PERSON: "Alice"}, state.feedback)[1]
            labels = [label for label, _ in fields.pairs]
            assert labels.count("réaction") == labels.count("interprétation liée à une initiative") == 2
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


@pytest.mark.parametrize("reply,waiting", [("[SILENCE]", False), ("[SILENCE] [WAIT]", True)])
def test_she_can_choose_to_wait_for_new_evidence_about_just_this_event(tmp_path, reply, waiting):
    kernel, clock, _, _ = build(tmp_path, lambda req: LLMResponse(reply), start=at_paris(2026, 10, 5, 14))

    async def main():
        await boot(kernel)
        mind = kernel.mind
        try:
            await connect(kernel, PERSON, "Alice")
            await befriend(kernel, PERSON)
            await chat(kernel, PERSON, ["Bonjour"])
            when = clock.now() + HOUR
            draft = c.EVENT_NOTED.draft(text=Content.of("Son entretien"), when=when, importance=0.8,
                                       about=(PERSON,), told_by=(PERSON,))
            result = await mind.append([draft], emitter="memory", correlation="test", origin=Origin.GENESIS)
            thread, = result.seqs

            def available():
                frame = mind.frame(now=when + 4 * HOUR)
                return _follow_up(frame.state("others"), frame)

            offer, = available()
            await kernel.lanes.submit(EpisodeRequest(kind=Kind.INITIATIVE, target=PERSON, reason=others_c.FOLLOW_UP,
                                                     subject=offer.args["subject"]))
            await asyncio.sleep(10)
            assert bool(available()) != waiting
            ev = mind.frame().state("memory").events[thread]
            assert not ev.followed_at and not ev.wait_for_news and not ev.outcome
            before = mind.frame().state("others")
            assert not before.moments and not before.spoke
            await mind.rebuild(["others"])
            assert mind.frame().state("others") == before
            update = c.MOMENT_GUIDED.draft(event=thread, thread=thread, by=PERSON, occurrence=when,
                                          source=thread + 1, wait_for_news=False)
            await mind.append([update], emitter="memory", correlation="changement", origin=Origin.GENESIS)
            assert available()
            await kernel.forget(PERSON)
            assert not mind.frame().state("others").waiting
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

            async def moment(name, *, secret=False):
                result = await mind.append([c.EVENT_NOTED.draft(text=Content.of(name), about=(PERSON,),
                                            told_by=(PERSON,), when=clock.now(), secret=secret)],
                                           emitter="memory", correlation=name, origin=Origin.GENESIS)
                return f"moment:{result.seqs[0]}"

            async def follow(subject):
                reason = others_c.FOLLOW_UP
                args = FrozenDict({"brief:others": phrase("others.initiative.follow_up", who="Alice"),
                                   "subject": subject})
                selected = Row(Kind.INITIATIVE, PERSON, (("others", reason, 9.0),), 0.0, (), 9.0, 1.0, args=args)
                await kernel.lanes.submit(EpisodeRequest(kind=Kind.INITIATIVE, target=PERSON, reason=reason,
                                                         subject=subject, selected=selected))

            first = await moment("Son entretien pour un poste de libraire")
            await follow(first)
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
            await follow(first)
            prompts = [req for req in llm.calls if req.role == "initiative"]
            assert len(prompts) == 2
            assert sum(m.content.count(LESSON) for m in prompts[-1].messages) == 1
            for name, secret, expected in (("Nouvel entretien pour un poste de libraire", False, True),
                                           ("Son départ en vacances", False, False),
                                           ("Son entretien pour un poste de libraire", True, False)):
                await follow(await moment(name, secret=secret))
                prompt = [req for req in llm.calls if req.role == "initiative"][-1]
                assert any(LESSON in m.content for m in prompt.messages) == expected

            # Deux formulations sans mots communs. La recherche ne doit comparer que les fils autorisés.
            title = "Une candidate rencontre un recruteur en boutique"
            subject = await moment(title)
            ep = EpisodeRef("test", Kind.INITIATIVE, PERSON,
                            attrs=FrozenDict({"subject": subject, "reason": others_c.FOLLOW_UP}))
            frame = mind.frame(episode=ep, audience=Audience(private_ok=True, public=False, person=PERSON))
            state = frame.state("memory")

            async def search(query, k, **kwargs):
                if kwargs.get("document") and kwargs.get("kinds") == {c.EVENT}:
                    assert query == title and kwargs["keys"] == [c.moment_of(first)]
                    return [(c.moment_of(first), score)]
                return await kernel.ports["vectors"].search(query, k, **kwargs)

            ports = {**kernel.ports, "vectors": NS(search=search)}
            for score, expected in ((0.1, False), (0.98, True)):
                out = await recall._recall(state, frame, ports)
                assert any(LESSON in r.lesson for r in out.memories) == expected
                ctx = NS(frame=frame, ports=ports, state=state)
                answer = await tools.memory_search(tools.SearchArgs(query=MEMORY), ctx)
                assert (LESSON in answer) == expected
        finally:
            await kernel.stop()

    run_virtual(clock, main)


@pytest.mark.parametrize("correction", ["aucune", "dementir", "secret", "secret_reconnu_a_la_reprise"])
def test_partial_retry_respects_corrections_and_recovers_only_the_missing_fact(tmp_path, correction):
    """Le texte peut changer, la réaction reste la même. La deuxième information doit pouvoir être récupérée."""
    missed = "Je travaille maintenant à Nantes dans une librairie."
    known = "Alice est gênée par les listes pour son entretien."
    other = "Alice travaille dans une librairie à Nantes."
    rewritten = "Elle s’est sentie pressée en voyant mon plan de travail."
    attempts = []

    def extract(prompt):
        if seq_of(prompt, "garde-le pour toi"):
            return {"confidentiel": seq_of(prompt.split("Les messages :")[0], known)}
        if not (refs := seq_of(prompt, missed)):
            return None
        attempts.append(prompt)
        if len(attempts) == 1:
            a, b = seq_of(prompt, ACTION)[0], seq_of(prompt, REACTION)[0]
            return {"souvenirs": [memory(messages=[a, b], importance=2,
                                         retour=NOTE | dict(action=a, reaction=b))],
                    "croyances": [dict(texte=known, personnes=["[P1]"], messages=[b]), {}]}
        a, b = seq_of(attempts[0], ACTION)[0], seq_of(attempts[0], REACTION)[0]
        # Même une sortie qui invente une citation masquée ne doit pas passer.
        return {"souvenirs": [memory(texte=rewritten, messages=[a, b, *refs],
                                     retour=NOTE | dict(action=a, reaction=b)),
                              memory(messages=[a, b], retour=None, secret=correction == "secret_reconnu_a_la_reprise")],
                "croyances": [dict(texte=other, personnes=["[P1]"], messages=refs)]}

    script = Script(extract, reply=lambda msg: ACTION if "Je prépare" in msg else "D’accord.")
    kernel, clock, _, _ = build(tmp_path, script)

    async def main():
        await boot(kernel)
        mind = kernel.mind
        try:
            await kernel.set_params("expression", ExpressionParams(murmur_chance=0, murmur_charged_chance=0))
            await connect(kernel, PERSON, "Alice")
            await connect(kernel, "user_3", "Bob")
            await befriend(kernel, "user_3", "close")
            await tie(kernel, PERSON, "user_3")
            await chat(kernel, PERSON, ["Je prépare mon entretien.", REACTION, missed])
            await asyncio.sleep(12 * 60)
            note, = mind.frame().state("memory").feedback
            job = mind.decode(mind.store.latest([c.EXTRACTION_DEFERRED.name], 1)[0]).data
            assert job.status == c.RETRY_REVIEW
            if correction == "dementir":
                done = await perform(kernel, "memory.dementir", {FIXED_FIELD: ["item"], "item": [str(note.item)]},
                                     by="user_1")
                assert done.ok
            elif correction == "secret":
                await chat(kernel, PERSON, ["Ce que j’ai dit sur les listes pour mon entretien, garde-le pour toi."])
                await asyncio.sleep(12 * 60)
            before = items_by_id(mind.store, [note.item])[note.item]
            assert before.secret == (correction == "secret")
            assert (before.status == c.RETRACTED_STATUS) == (correction == "dementir")
            done = await perform(kernel, "memory.reprendre", {FIXED_FIELD: ["key"], "key": [str(job.key)]},
                                 by="user_1")
            assert done.ok
            await asyncio.sleep(12 * 60)
            await mind.rebuild(["memory"])
            assert len(attempts) == 2
            assert bool(seq_of(attempts[1], REACTION)) == (correction in ("aucune", "secret_reconnu_a_la_reprise"))
            assert mind.frame().state("memory").feedback == ((note,) if correction == "aucune" else ())
            assert [e.seq for e in mind.store.latest([c.REMEMBERED.name], 10)] == [note.item]
            after = items_by_id(mind.store, [note.item])[note.item]
            assert (after.touched_at, after.importance) == (before.touched_at, before.importance)
            assert after.secret == (correction in ("secret", "secret_reconnu_a_la_reprise"))
            beliefs = items_by_id(mind.store, [e.seq for e in mind.store.latest([c.BELIEVED.name], 10)])
            assert other in [it.text for it in beliefs.values()]
            await chat(kernel, "user_3", ["Tu as des nouvelles d’Alice et de son entretien ?"])
            prompt = script.replies("user_3")[-1]
            assert rewritten not in prompt and LESSON not in prompt
            if correction != "aucune":
                assert MEMORY not in prompt
        finally:
            await kernel.stop()

    run_virtual(clock, main)


def test_guards_and_supporting_urges_are_not_a_shared_motive_even_for_old_records():
    guards = (social_c.PRESENT_PERSON, agency_c.SECOND_THOUGHTS)
    subject = "moment:123"
    assert not faculty.initiative_scopes(guards, subject)
    assert faculty.initiative_scopes((*guards, social_c.CHAT, others_c.CHEER), subject) == (
        h64("initiative", others_c.CHEER, subject),)
    for former, current, key in [(others_c.CHEER, others_c.FOLLOW_UP, subject),
                                 (others_c.CHECK_IN, social_c.CHAT, None)]:
        scopes = tuple(h64("initiative", reason, key or "") for reason in (*guards, former, social_c.CHAT))
        note = faculty.Feedback(5, 5, PERSON, 3, "ref", DAY, scopes)
        state = MemoryState(feedback=(note,))
        frame = NS(get=lambda _: PERSON, audience=Audience(public=False, private_ok=True, person=PERSON),
                   episode=NS(kind=Kind.INITIATIVE, target=PERSON, attrs={"subject": key, "reasons": (*guards, current)}))
        assert not recall._matching(state, frame)
        frame.episode.attrs["reasons"] = (*guards, former)
        assert recall._matching(state, frame) == (note,)


async def test_citing_a_previous_question_does_not_discard_the_new_answer():
    db = SqlDB()
    try:
        Items().create(db, "")
        Chunks().create(db, "")
        frame = NS(now=DAY, root=None, get=lambda k: NS(name="Mika") if k.name == "self.persona" else (),
                   env=NS(tz_of=lambda root: ZoneInfo("Europe/Paris")))
        speakers = (Speaker("P1", PERSON, "Alice"),)
        conv = Conversation("private:user_2", speakers, (Line(102, 2, "Alice", "Je travaille à Nantes.", PERSON),),
                            previous=Line(101, 1, "Mika", "Où travailles-tu ?"))
        people = People.of(speakers, {"alice": (PERSON,)}, "Mika")
        for refs in ([101], [101, 999], [101, 102]):
            ex = Extraction(croyances=[XCroyance(texte="Alice travaille à Nantes.", personnes=["[P1]"], messages=refs)])
            ds = await kept._drafts(ex, frame, MemoryState(), db, conv, people, [], [], None, MemoryParams(), "x")
            assert [d.data.sources for d in ds if d.type == c.BELIEVED] == ([(102,)] if 102 in refs else [])
    finally:
        db.conn.close()


def test_two_reactions_with_the_same_summary_in_a_single_reading_are_both_recalled(tmp_path):
    other = "Cette fois, ta liste m’a aidée à commencer."
    positive = "Une liste a pu m’aider à rendre le début plus facile cette fois."
    shared = "On a discuté de la liste de préparation pour son entretien."

    def extract(prompt):
        actions = seq_of(prompt, ACTION)
        if len(actions) != 2 or not seq_of(prompt, other):
            return None
        found = []
        for a, text, lesson in zip(actions, (REACTION, other), (LESSON, positive), strict=True):
            b = seq_of(prompt, text)[0]
            found.append(memory(texte=shared, messages=[a, b],
                                retour=dict(action=a, reaction=b, extrait=text, piste=lesson)))
        return {"souvenirs": [*found, found[0]]}

    script = Script(extract, reply=lambda msg: ACTION if "Je prépare" in msg else "D’accord.")
    kernel, clock, _, _ = build(tmp_path, script)

    async def main():
        await boot(kernel)
        mind = kernel.mind
        try:
            await kernel.set_params("expression", ExpressionParams(murmur_chance=0, murmur_charged_chance=0))
            await connect(kernel, PERSON, "Alice")
            await chat(kernel, PERSON, ["Je prépare le premier entretien.", REACTION,
                                        "Je prépare le second entretien.", other], gap_s=10)
            await asyncio.sleep(12 * 60)
            await mind.rebuild(["memory"])
            state = mind.frame().state("memory")
            first, second = state.feedback
            assert first.reaction < second.reaction
            frame = mind.frame(episode=EpisodeRef("test", Kind.REPLY, PERSON),
                               audience=Audience(private_ok=True, public=False, person=PERSON))
            out = await recall._recall(state, frame, kernel.ports)
            assert {r.lesson for r in out.memories if r.lesson} == {LESSON, positive}
            assert {n for r in out.memories for n in r.reactions} == {first.reaction, second.reaction}
        finally:
            await kernel.stop()

    run_virtual(clock, main)
