"""Des aspirations sans catégorie, de leur apparition au retour d'une conversation (ADR 0417)."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mika.app.composition import _feedback_guard
from mika.contracts import attention as attention_c
from mika.contracts import expression as ec
from mika.contracts import memory as mc
from mika.contracts import needs as needs_c
from mika.contracts import runtime as rt
from mika.contracts import self_ as c
from mika.faculties.agency.commitments import review
from mika.faculties.identity import IdentityParams
from mika.faculties.self import SelfParams, SelfState
from mika.faculties.self.aspirations import _considered, active
from mika.faculties.self.inner import _forgot_someone, _sources_withdrawn, inner_changes, tool
from mika.faculties.self.motivations import _opening, _possibility
from mika.kernel.clock import DAY, HOUR, MINUTE, US
from mika.kernel.episode import Outcome
from mika.kernel.events import Content, Origin
from mika.ports.llm import LLMResponse, ToolCall
from mika.runtime.pipeline import EpisodeRequest
from mika.sim.clock import run_virtual
from mika.vocab.episodes import Kind
from tests.fixtures.memory import Script, chat, event, seq_of
from tests.fixtures.mika import at_paris, befriend, boot, build, connect
from tests.unit.test_inner_story import her_life, remember, tell
from tests.unit.test_motivations import Together, wish
from tests.unit.test_self_story import ALICE, INES, P

AIM = "J’aimerais construire une horloge dont les heures seraient des odeurs."
SKETCH = "Sept heures moins le pain, midi et trois brins de thym."
OPENING = "Je m’amuse à mesurer le temps autrement."


def idea(item, prior=0, **changes):
    return dict(cap=AIM, reprendre=prior, jours=45, souvenirs=[item], ebauche=SKETCH, partage=OPENING) | changes


class Workshop(Together):
    works = ()
    contact = 0

    def get(self, key):
        if key == attention_c.AWAITING(INES):
            return replace(super().get(key), last_in=self.contact)
        if key == c.ASPIRATIONS_FOR(INES):
            return self.works
        return super().get(key)


async def start():
    frame, db = Workshop(), her_life()
    remember(db, 13, "Nous avons parlé du parfum du pain.", INES, at=frame.now - HOUR)
    state, _ = await tell(frame, db, SelfState(), 14, aspiration=idea(13))
    return frame, db, state


def advance(frame, db, item, days=2):
    frame.now += days * DAY
    remember(db, item, "J'ai associé le soir à l'odeur du thym.", INES, at=frame.now - HOUR)


async def test_an_open_ended_idea_needs_another_lived_day_and_a_real_reference_to_grow():
    frame, db, state = await start()
    first, = state.inner.aspirations
    assert not state.inner.motivations and not first.sketch and not first.opening
    assert db.texts[first.ref] == AIM and not await _opening(state, frame, {"store": db})
    assert "aspiration" in tool().schema["properties"]
    frame.now += 2 * HOUR
    remember(db, 15, "On a reparlé du pain.", INES, at=frame.now - HOUR)
    same, _ = await tell(frame, db, state, 16, aspiration=idea(15, 14))
    assert same.inner.aspirations == (first,)
    advance(frame, db, 17)
    for proposal in (idea(17, 18), idea(13, 14), idea(17, 14, souvenirs=[17, 10]), idea(17, 14, besoin="social"),
                     idea(17, 14, cap="Inès aimerait ceci."), idea(17, 14, jours=91), idea(17, 14, reprendre=True),
                     idea(17, 14, souvenirs=[999]), idea(17, 14, cap="  "), None):
        same, _ = await tell(frame, db, state, 18, aspiration=proposal)
        assert same.inner.aspirations == (first,) and same.inner.text_ref
    new, prompt = await tell(frame, db, state, 18, aspiration=idea(17, 14, partage=""))
    assert AIM in prompt and SKETCH not in prompt
    revised, = new.inner.aspirations
    assert revised.previous == (14,) and db.texts[revised.sketch] == SKETCH
    assert not await _opening(new, frame, {"store": db})
    advance(frame, db, 19, 22)
    third, prompt = await tell(frame, db, new, 20, aspiration=idea(19, 18, ebauche=""))
    assert SKETCH in prompt and 13 not in third.inner.sources and 13 in third.inner.lineage.sources
    assert third.inner.aspirations[0].sketch == revised.sketch
    assert not active(third, frame, ALICE)
    assert not _forgot_someone(third, NS(data=NS(subject=INES)), None).inner.aspirations
    assert not _sources_withdrawn(third, event(mc.RETRACTED.draft(item=13), 21), None).inner.aspirations
    advance(frame, db, 21)
    last, _ = await tell(frame, db, third, 22, aspiration=dict(reprendre=20, abandonner=True, souvenirs=[21]))
    assert not last.inner.aspirations
    db.texts.pop(revised.sketch)
    same, prompt = await tell(frame, db, third, 23, aspiration=idea(21, 20))
    assert AIM not in prompt and same.inner.aspirations == third.inner.aspirations
    frame.now += 45 * DAY
    assert not active(third, frame, INES)


async def test_only_her_chosen_opening_is_considered_once_and_the_response_follows_the_right_revision():
    frame, db, state = await start()
    advance(frame, db, 15)
    state, _ = await tell(frame, db, state, 16, aspiration=idea(15, 14))
    frame.works = active(state, frame, INES)

    async def shown():
        return await _opening(state, frame, {"store": db})

    body = _possibility(state, frame, {"aspirations": await shown()})
    assert OPENING in body.content and AIM not in body.content and SKETCH not in body.content
    assert body.provenance == ("aspiration:16",) and body.fragments[0].provenance == body.provenance
    guard = _feedback_guard(frame, body.provenance)
    assert guard.predicate(frame)
    frame.waiting = 1
    assert not await shown()
    frame.waiting = 0
    frame.allowed = False
    assert not await shown() and not guard.predicate(frame)
    frame.allowed = True
    frame.audience = replace(frame.audience, public=True)
    assert not await shown()
    frame.audience = replace(frame.audience, public=False)
    for key, value in (("subject", "moment:123"), ("args", {"subject": "moment:123"}), ("room", "salon"),
                       ("mode", "pro"), ("strand", "travail")):
        frame.episode.attrs[key] = value
        assert not await shown()
        del frame.episode.attrs[key]
    frame.episode.kind = Kind.REPLY
    assert not await shown()
    frame.episode.kind = Kind.INITIATIVE
    before = state
    state = _considered(state, NS(data=NS(visible=False, provenance=body.provenance)), None)
    assert state == before and await shown()
    state = _considered(state, NS(data=NS(visible=True, tracked=False, provenance=body.provenance), at=frame.now, seq=17), None)
    frame.works = active(state, frame, INES)
    assert not await shown() and not guard.predicate(frame)
    assert not _possibility(state, frame, {"aspirations": ()})
    advance(frame, db, 17)
    state, _ = await tell(frame, db, state, 18, aspiration=idea(17, 16, partage=""))
    advance(frame, db, 19)
    frame.add(db, 19, 21, HOUR, "Elle préfère ne plus recevoir mes jeux de mots.")
    frame.feedback[0] = replace(frame.feedback[0], aspiration_shared=16)
    state, prompt = await tell(frame, db, state, 22)
    assert "cette aspiration (18)" in prompt and "retour sur #19" in prompt
    assert not state.inner.aspirations[0].opening


async def test_a_new_direction_cannot_silently_displace_another_or_extend_its_life():
    frame, db, state = await start()
    for item in (15, 17, 19):
        advance(frame, db, item)
        state, _ = await tell(frame, db, state, item + 1, aspiration=idea(item, cap=f"Je voudrais inventer {item}."))
    assert [a.id for a in state.inner.aspirations] == [18, 16, 14]
    advance(frame, db, 21, 40)
    state, _ = await tell(frame, db, state, 22, aspiration=idea(21, cap="Je lirais les vitres comme une carte."))
    assert [a.id for a in state.inner.aspirations] == [22, 18, 16]


async def test_a_late_reaction_can_close_the_thread_but_cannot_renew_it():
    frame, db, state = await start()
    advance(frame, db, 15)
    state, _ = await tell(frame, db, state, 16, aspiration=idea(15, 14))
    advance(frame, db, 17, 20)
    state, _ = await tell(frame, db, state, 18)
    assert 15 not in state.inner.sources
    frame.now += DAY
    frame.add(db, 15, 20, HOUR, "Elle ne souhaite plus que je lui en parle.")
    frame.feedback[0] = replace(frame.feedback[0], aspiration_shared=16)
    assert inner_changes(state, frame, P) >= 1
    same, prompt = await tell(frame, db, state, 21, aspiration=idea(15, 16))
    assert SKETCH in prompt and "retour sur #15" in prompt
    assert same.inner.aspirations == state.inner.aspirations
    assert inner_changes(same, frame, P) == 0
    last, _ = await tell(frame, db, state, 22, aspiration=dict(reprendre=16, abandonner=True, souvenirs=[15]))
    assert not last.inner.aspirations


async def test_a_private_sketch_cannot_be_copied_into_an_opening_or_a_motivation():
    frame, db, state = await start()
    advance(frame, db, 15)
    state, _ = await tell(frame, db, state, 16, aspiration=idea(15, 14, partage=SKETCH.upper()),
                          motivation=wish(15, ressenti="J’y tiens. " + SKETCH))
    work, = state.inner.aspirations
    assert work.sketch and not work.opening and not state.inner.motivations
    advance(frame, db, 17)
    revised, _ = await tell(frame, db, state, 18, aspiration=idea(17, 16, ebauche="", partage=SKETCH))
    assert not revised.inner.aspirations[0].opening
    ambiguous, _ = await tell(frame, db, state, 18, aspiration=idea(17, 16, abandonner=True))
    assert ambiguous.inner.aspirations == (work,)


@pytest.mark.parametrize("retract,share,about", [
    (True, True, False), (False, False, True), (False, True, False), (False, True, True),
])
def test_private_work_survives_replay_but_never_enters_a_conversation(tmp_path, retract, share, about):
    who, moments, prompts = "user_1", [], []
    writing, release = asyncio.Event(), asyncio.Event()
    ready = False
    detour = "Un instant ensemble."
    action = OPENING if share else detour
    reaction = "Ton idée de mesurer le temps m’intéresse." if about else "J’ai trouvé ton ton un peu froid."

    def extract(prompt):
        actions, replies = seq_of(prompt, action), seq_of(prompt, reaction)
        if not actions or not replies:
            return {}
        x, y = actions[0], replies[0]
        note = dict(action=x, reaction=y, extrait=reaction, partage=action if about else None,
                    piste="La forme de ma phrase a pu compter.")
        return {"souvenirs": [dict(texte="Nous avons parlé de la manière de raconter une idée.",
                                   personnes=["[P1]"], importance=4, messages=[x, y], retour=note)]}

    narrator = Script(extract, reply="Je comprends mieux.")

    async def respond(req):
        if req.role in ("extract", "reply"):
            return narrator(req)
        if req.role == "narrative" and req.tools and moments:
            current = kernel.mind.frame().get(c.ASPIRATIONS_FOR(who))
            data = dict(recit="Mon récit.", aspiration=idea(moments[-1], current[0].id if current else 0))
            return LLMResponse("", tool_calls=(ToolCall("1", "record_story", data),))
        if req.role == "initiative":
            if not ready:
                return LLMResponse("[SILENCE]")
            prompts.append("\n".join(m.content for m in req.messages))
            writing.set()
            await release.wait()
            if share:
                return LLMResponse(f"{OPENING}\n[RACONTÉ: {OPENING}]")
        return LLMResponse(detour)

    kernel, clock, _, _ = build(tmp_path, respond, start=at_paris(2026, 10, 6, 23, 30))
    mind = kernel.mind

    async def scenario():
        nonlocal ready
        await boot(kernel)
        try:
            await kernel.set_params("identity", IdentityParams(owners=(who,)))
            await kernel.set_params("self", SelfParams(narrative_min_souvenirs=1, narrative_every_us=HOUR))
            await befriend(kernel, who)
            await connect(kernel, who, "Inès")
            for moment in ("Nous avons parlé du parfum du pain.", "Nous avons parlé du parfum du thym."):
                draft = mc.REMEMBERED.draft(text=Content.of(moment), sensitivity=2, importance=0.8,
                                            heard_by=(who,), about=(who,), told_by=(who,))
                result = await mind.append([draft], emitter="memory", correlation="vécu", origin=Origin.GENESIS)
                moments.append(result.seqs[0])
                await asyncio.sleep((HOUR + MINUTE) / US)
            work, = mind.frame().get(c.ASPIRATIONS_FOR(who))
            refs = [work.ref, work.sketch, work.opening]
            assert set(mind.store.content(refs).values()) == {AIM, SKETCH, OPENING}
            assert all(t not in e.data for e in mind.store.read() for t in (AIM, SKETCH, OPENING))
            assert not mind.frame().get(c.MOTIVATIONS_FOR(who))
            ready = True
            pending = kernel.lanes.submit(EpisodeRequest(kind=Kind.INITIATIVE, target=who, reason=needs_c.NEED_SOCIAL))
            await asyncio.wait_for(writing.wait(), 30)
            assert OPENING in prompts[-1] and AIM not in prompts[-1] and SKETCH not in prompts[-1]
            if retract:
                await mind.append([mc.RETRACTED.draft(item=moments[0])], emitter="memory",
                                  correlation="correction", origin=Origin.GENESIS)
            release.set()
            report = await pending
            if retract:
                assert report.outcome == Outcome.SUPERSEDED and report.utterance_seq is None
                assert not mind.frame().get(c.ASPIRATIONS_FOR(who))
            else:
                assert report.outcome == Outcome.DONE
                sent = mind.decode(mind.store.latest([rt.UTTERANCE.name], 1)[0])
                assert f"aspiration:{work.id}" in sent.data.provenance
                await asyncio.sleep(10)
                work = mind.frame().get(c.ASPIRATIONS_FOR(who))[0]
                assert not work.opening_pending
                if share:
                    assert dict(sent.data.annotations)[ec.ADDRESSED] == f"aspiration:{work.id}"
                    assert not work.opening and work.shared_by == sent.seq
                else:
                    assert work.opening and work.opening_seen_at
                ready = False
                await chat(kernel, who, [reaction])
                await asyncio.sleep(13 * MINUTE / US)
                response, = mind.frame().get(mc.FEEDBACK_TO(who))
                assert response.aspiration_shared == (work.id if share and about else 0)
            saved = mind.frame().state("self").inner
            feedback = mind.frame().get(mc.FEEDBACK_TO(who))
            await mind.rebuild(["self", "memory"])
            assert mind.frame().state("self").inner == saved
            assert mind.frame().get(mc.FEEDBACK_TO(who)) == feedback
            await kernel.forget(who)
            await mind.rebuild(["self", "memory"])
            assert not mind.frame().get(c.ASPIRATIONS_FOR(who))
            assert not any(mind.store.content(refs).values())
        finally:
            release.set()
            await kernel.stop()

    run_virtual(clock, scenario)


@pytest.mark.parametrize("linked", [0, 7, 16])
async def test_a_recent_reaction_is_not_independent_evidence_to_drop_an_unrelated_aspiration(linked):
    frame, db, state = await start()
    advance(frame, db, 15)
    state, _ = await tell(frame, db, state, 16, aspiration=idea(15, 14))
    advance(frame, db, 17)
    frame.add(db, 17, 19, HOUR, "Le moment était mal choisi.")
    frame.feedback[0] = replace(frame.feedback[0], aspiration_shared=linked)
    end = dict(reprendre=16, abandonner=True, souvenirs=[17])
    result, _ = await tell(frame, db, state, 20, aspiration=end)
    assert bool(result.inner.aspirations) == (linked != 16)


async def test_each_opening_has_its_own_proof_and_a_new_contact_can_reopen_a_detour():
    frame, db, state = await start()
    advance(frame, db, 15)
    state, _ = await tell(frame, db, state, 16, aspiration=idea(15, 14))
    a, = state.inner.aspirations
    book = "Le roman avance avec un personnage inattendu."
    db.texts["roman"] = book
    b = replace(a, id=19, opening="roman", previous=(17,))
    for order in ((a, b), (b, a)):
        frame.works = order
        state = replace(state, inner=replace(state.inner, aspirations=order))
        shown = await _opening(state, frame, {"store": db})
        body = _possibility(state, frame, {"aspirations": shown})
        assert body.provenance == ("aspiration:16", "aspiration:19")
        assert len(body.fragments) == 2

        def proof(text):
            return review(frame, text, body.provenance, db.content, {ec.TOLD: f"0:{len(text)}"})

        assert proof(book) == {ec.ADDRESSED: "aspiration:19"}
        assert not proof("On se parle dans cinq minutes ?")
        assert not proof("Tu as le temps de discuter ?")
        assert not proof(OPENING + " " + book)
        draft = NS(visible=True, provenance=body.provenance, tracked=True, unkept=False, annotation=proof(book).get)
        marked = _considered(state, NS(data=draft, at=frame.now, seq=20), None)
        assert {w.id: w.opening_pending for w in marked.inner.aspirations} == {16: 0, 19: 20}
        assert not await _opening(marked, frame, {"store": db})
        frame.contact = frame.now + 1
        frame.now += MINUTE
        assert await _opening(marked, frame, {"store": db}) == shown
        frame.contact = 0
