"""Une nouvelle aspiration peut naître de deux fils qui gardent chacun leur histoire (ADR 0432)."""

from __future__ import annotations

import asyncio
from dataclasses import replace

import pytest

from mika.contracts import memory as mc
from mika.contracts import runtime as rt
from mika.contracts import self_ as c
from mika.faculties.identity import IdentityParams
from mika.faculties.self import SelfParams, SelfState
from mika.faculties.self.aspirations import independent
from mika.faculties.self.experiments import Experiment
from mika.faculties.self.inner import _sources_withdrawn, inner_changes
from mika.faculties.self.motivations import _opening
from mika.kernel.clock import DAY, HOUR, US
from mika.kernel.events import Content, Origin
from mika.ports.llm import LLMResponse
from mika.sim.clock import run_virtual
from tests.fixtures.memory import event
from tests.fixtures.mika import at_paris, boot, build
from tests.fixtures.workshop import engage
from tests.unit.test_aspirations import advance, idea
from tests.unit.test_goals import when
from tests.unit.test_inner_story import her_life, remember, tell, write
from tests.unit.test_personal_experiments import PAIR, QUESTION, REVIEW, Quiet, apply, response, run
from tests.unit.test_self_story import INES, P

FIRST = "Je veux faire un atlas des odeurs d’une ville, les yeux fermés."
SECOND = "Je veux raconter une amitié en laissant les personnages hors champ."
NEW = "J’aimerais écrire les portraits de lieux habités uniquement par les traces de ceux qui y passent."
REASON = "L’atlas et le récit me donnent deux façons de deviner une présence à partir de ce qui reste."
MOMENT = "J’ai reconnu le passage de mon voisin au parfum de café dans l’escalier, bien après son départ."
TRY = "Est-ce qu’une odeur dans une pièce vide suffit pour imaginer qui vient de partir ?"
LINK = dict(relier=[14, 16], cap=NEW, appui=REASON, souvenirs=[17], question=TRY, jours=30)


async def two(*, questions=False):
    frame, db, state = Quiet(), her_life(), SelfState()
    for seq, detail, aim in ((13, "J’ai suivi la piste du pain chaud dans la rue.", FIRST),
                             (15, "Il ne reste que deux chaises sur la photo de notre rencontre.", SECOND)):
        frame.now += 2 * DAY
        remember(db, seq, detail, INES, at=frame.now - HOUR)
        state, _ = await tell(frame, db, state, seq + 1,
                              aspiration=idea(seq, cap=aim, question=QUESTION if questions else ""))
    frame.works = state.inner.aspirations
    return frame, db, state


async def occasion():
    frame, db, state = await two()
    frame.now += 20 * DAY
    remember(db, 17, MOMENT, INES, at=frame.now - HOUR, importance=0.1)
    return frame, db, state


async def test_two_independent_paths_can_inspire_a_third_and_keep_their_own_histories():
    frame, db, state = await occasion()
    derived, prompt = await tell(frame, db, state, 18, aspiration=LINK)
    a, *originals = frame.works = derived.inner.aspirations
    assert all(t in prompt for t in (FIRST, SECOND, MOMENT, "relier"))
    assert tuple(originals) == state.inner.aspirations and not a.previous and not a.experiences
    assert a.aim.parents == (14, 16) and set(a.anchors) == {13, 15, 17}
    assert db.texts[a.inspiration.reason] == REASON and db.texts[a.ref] == NEW
    assert not a.opening and not await _opening(derived, frame, {"store": db})
    assert not inner_changes(derived, frame, P)
    frame.now = a.due
    calls, _ = await run(Experiment(), frame, db, derived, pair={}, seq=19)
    text = calls[0].messages[0].content
    assert all(t in text for t in (NEW, TRY, REASON)) and all(t not in text for t in (FIRST, SECOND, MOMENT))
    advance(frame, db, 20)
    nxt, prompt = await tell(frame, db, derived, 21, aspiration=idea(20, 18, cap=NEW, partage=REASON))
    current = nxt.inner.aspirations[0]
    assert REASON in prompt and current.inspiration == a.inspiration and not current.opening
    assert current.previous == (18,) and not set(current.previous).intersection(a.aim.parents)
    for seq in (13, 15, 17, 20):
        updated = _sources_withdrawn(nxt, event(mc.RETRACTED.draft(item=seq), 23), None)
        assert current not in updated.inner.aspirations


@pytest.mark.parametrize("change", [
    dict(relier=[14]), dict(relier=[14, 14]), dict(relier=[14, 99]), dict(relier=[14, True]),
    dict(relier=[14, 16, 18]), dict(reprendre=14), dict(abandonner=True), dict(souvenirs=[15]),
    dict(souvenirs=[]), dict(souvenirs=[17, 15]), dict(souvenirs=[10]), dict(appui="  "),
    dict(appui="Inès aimerait les deux."), dict(appui=MOMENT), dict(appui=FIRST), dict(cap=SECOND),
    dict(cap=REASON), dict(partage=NEW), dict(ebauche=NEW), dict(question=REASON),
])
async def test_an_unfounded_connection_never_replaces_or_renews_a_thread(change):
    frame, db, state = await occasion()
    updated, _ = await tell(frame, db, state, 18, aspiration=LINK | change)
    assert updated.inner.aspirations == state.inner.aspirations


async def test_a_missing_original_a_full_workshop_or_a_shared_memory_cannot_be_counted_as_two():
    frame, db, state = await occasion()
    full, _ = await tell(frame, db, state, 18, aspiration=idea(17, cap="Inventer des paysages."))
    advance(frame, db, 19)
    updated, _ = await tell(frame, db, full, 20, aspiration=LINK | dict(souvenirs=[19]))
    assert full.inner.aspirations == updated.inner.aspirations
    a, b = state.inner.aspirations
    duplicate = replace(a, aim=a.aim.model_copy(update={"sources": b.aim.sources}))
    repeated = replace(state, inner=replace(state.inner, aspirations=(duplicate, b)))
    updated, _ = await tell(frame, db, repeated, 20, aspiration=LINK)
    assert repeated.inner.aspirations == updated.inner.aspirations
    db.texts.pop(b.ref)
    updated, prompt = await tell(frame, db, state, 20, aspiration=LINK)
    assert FIRST not in prompt and updated.inner.aspirations == state.inner.aspirations


async def assessed():
    frame, db, state = await two(questions=True)
    frame.now += 2 * DAY
    for seq, assessment in ((17, "Une odeur familière laisse deviner la vie de la rue."),
                            (20, "Deux tasses vides racontent une amitié mieux que les prénoms.")):
        _, (result,) = await run(Experiment(), frame, db, state, pair=PAIR, review=REVIEW | dict(bilan=assessment),
                                 seq=seq, activity=14 if seq == 17 else 16)
        state = apply(state, db, frame, result, seq=seq + 1)
        frame.works = state.inner.aspirations
        if seq == 17:
            state, _ = await tell(frame, db, state, 19)
            frame.now += HOUR
            frame.works = state.inner.aspirations
    return frame, db, state


async def test_new_assessments_alone_can_suggest_a_private_direction_without_funding_another_experiment():
    frame, db, state = await assessed()
    proposal = LINK | dict(souvenirs=[], question="", jours=90)
    for invalid in (None, proposal | dict(question=TRY)):
        idle, _ = await tell(frame, db, state, 22, aspiration=invalid)
        assert [x.id for x in idle.inner.aspirations] == [16, 14]
        assert not inner_changes(idle, frame, P)
        again, _ = await tell(frame, db, idle, 23, aspiration=proposal)
        assert again.inner.aspirations == idle.inner.aspirations
    new, prompt = await tell(frame, db, state, 22, aspiration=proposal)
    a, *parents = frame.works = new.inner.aspirations
    assert all(t in prompt for t in ("Une odeur familière", "Deux tasses vides", FIRST, SECOND, "relier"))
    assert a.inspiration and not a.aim.sources and set(a.anchors) == {13, 15}
    assert not a.question and not a.opening and not a.experiences
    assert not a.active(min(p.at + p.aim.days * DAY for p in parents))
    assert Experiment().next_due(new, frame, None) is None
    assert all(p.attempts == 1 and not p.pending_review for p in parents)
    advance(frame, db, 23)
    next_state, prompt = await tell(frame, db, new, 24, aspiration=idea(23, 22, cap=NEW, question=TRY))
    mature = next_state.inner.aspirations[0]
    assert mature.previous == (22,) and mature.inspiration == a.inspiration
    assert mature.active(a.inspiration.until) and REASON in prompt and mature.question


async def test_a_revised_parent_remains_related_beyond_the_feedback_window():
    frame, db, state = await occasion()
    derived, _ = await tell(frame, db, state, 18, aspiration=LINK)
    advance(frame, db, 19, 1)
    state, _ = await tell(frame, db, derived, 20, aspiration=dict(reprendre=16, abandonner=True, souvenirs=[19]))
    parent = 14
    for seq in range(21, 47, 2):
        advance(frame, db, seq, 1)
        state, _ = await tell(frame, db, state, seq + 1, aspiration=idea(seq, parent, cap=FIRST))
        parent = seq + 1
    revised, child = state.inner.aspirations
    assert revised.id == parent and 14 not in revised.previous and child.id == 18
    assert not independent((revised, child))
    advance(frame, db, 47, 1)
    new, _ = await tell(frame, db, state, 48, aspiration=LINK | dict(
        relier=[parent, 18], souvenirs=[47], cap="Je voudrais écrire des traces dans la neige.",
        appui="La ville me mène à une autre idée de l’absence."))
    assert new.inner.aspirations == state.inner.aspirations


async def test_the_reason_and_the_new_direction_are_kept_out_of_the_shared_story():
    frame, db, state = await occasion()
    for secret in (NEW, REASON):
        _, events = await write(response("record_story", dict(recit=secret, aspiration=LINK)),
                                frame=frame, db=db, state=state)
        assert not events


@pytest.mark.parametrize("route", ["moment", "interrupt", "assessments"])
def test_a_connection_reaches_a_real_workshop_with_both_rights_and_can_be_retracted(tmp_path, route):
    interrupt, assessments = route == "interrupt", route == "assessments"
    who, moments, prompts = "user_1", [], []
    busy, release = asyncio.Event(), asyncio.Event()

    async def answer(req):
        if req.tools and req.tools[0].name == "choose_activity":
            return engage(req)
        if req.role != "narrative" or not req.tools or not moments:
            return LLMResponse("[SILENCE]")
        name = req.tools[0].name
        text = req.messages[0].content
        if name != "record_story":
            prompts.append(text)
            if assessments and REASON not in text:
                if name == "make_pair":
                    return response(name, PAIR)
                if name == "compare_pair":
                    return response(name, REVIEW | dict(bilan="Une odeur familière." if FIRST in text else "Deux tasses."))
            return response(name, {})
        works = mind.frame().get(c.ASPIRATIONS_FOR(who))
        data = dict(recit="Des détails me reviennent.")
        if len(works) < 2 and len(moments) == len(works) + 1:
            data["aspiration"] = idea(moments[-1], cap=(FIRST, SECOND)[len(works)],
                                      question=QUESTION if assessments else "")
        elif assessments and len(works) == 2 and "Une odeur familière." in text and "Deux tasses." in text:
            data["aspiration"] = LINK | dict(relier=[a.id for a in works], souvenirs=[], question="")
        elif assessments and len(works) == 3 and MOMENT in text and not works[0].previous:
            data["aspiration"] = idea(moments[-1], works[0].id, cap=NEW, question=TRY, partage="")
        elif len(works) == 2 and MOMENT in text and FIRST in text and SECOND in text:
            if interrupt:
                busy.set()
                await release.wait()
            data["aspiration"] = LINK | dict(relier=[a.id for a in works], souvenirs=[moments[-1]])
        return response(name, data)

    kernel, clock, _, _ = build(tmp_path, answer, start=at_paris(2026, 10, 6, 22))
    mind = kernel.mind

    async def scenario():
        await boot(kernel)
        try:
            await kernel.set_params("identity", IdentityParams(owners=(who,)))
            await kernel.set_params("self", SelfParams(narrative_every_us=HOUR, narrative_min_souvenirs=1))
            for text in ("J’ai suivi la piste du pain.", "La photo ne montre que les chaises.", MOMENT):
                if text == MOMENT:
                    await kernel.set_params("self", SelfParams(narrative_every_us=HOUR))
                    if assessments:
                        assert await when(kernel, lambda _: len(mind.frame().get(c.ASPIRATIONS_FOR(who))) == 3,
                                          every=HOUR, limit=3 * DAY)
                        provisional = mind.frame().get(c.ASPIRATIONS_FOR(who))[0]
                        assert provisional.inspiration and not provisional.question
                        await asyncio.sleep(DAY / US)
                        assert len(mind.store.latest([c.EXPERIMENT_STARTED.name], 5)) == 2
                draft = mc.REMEMBERED.draft(text=Content.of(text), sensitivity=2, importance=0.1,
                                            about=(who,), heard_by=(who,), told_by=(who,))
                record = await mind.append([draft], emitter="memory", correlation="vécu", origin=Origin.GENESIS)
                moments.append(record.seqs[0])
                if interrupt and text == MOMENT:
                    await asyncio.wait_for(busy.wait(), 4 * HOUR / US)
                    await mind.append([mc.RETRACTED.draft(item=moments[0])], emitter="memory",
                                      correlation="retrait", origin=Origin.GENESIS)
                    release.set()
                await asyncio.sleep(1.5 * HOUR / US)
            works = mind.frame().get(c.ASPIRATIONS_FOR(who))
            assert not mind.store.latest([rt.PROCESS_FAILED.name], 1)
            if interrupt:
                assert busy.is_set() and not any(a.inspiration for a in works)
                stories = mind.store.latest([c.INNER_NARRATED.name], 10)
                assert not any((a := c.InnerNarrated.model_validate_json(e.data).aspiration) and a.parents
                               for e in stories)
                return
            child, a, b = works
            assert child.inspiration.parents == (a.id, b.id) and set(child.anchors) == set(moments)
            if assessments:
                assert child.previous == (provisional.id,) and child.inspiration == provisional.inspiration
            refs = child.private_refs()
            assert REASON in mind.store.content(refs).values()
            assert all(t not in e.data for e in mind.store.read() for t in (NEW, REASON))
            await mind.rebuild(["self", "memory"])
            assert mind.frame().get(c.ASPIRATIONS_FOR(who)) == works
            await asyncio.sleep(2 * DAY / US)
            assert any(REASON in prompt and TRY in prompt and MOMENT not in prompt for prompt in prompts)
            await kernel.forget(who)
            await mind.rebuild(["self", "memory"])
            assert not mind.frame().get(c.ASPIRATIONS_FOR(who)) and not any(mind.store.content(refs).values())
        finally:
            release.set()
            await kernel.stop()

    run_virtual(clock, scenario)


@pytest.mark.parametrize("change", [dict(aspiration=LINK | dict(jours=91)),
                                    dict(aspiration=LINK, relecture=dict(reprendre=16, lecture=8, attente="Autre."))])
async def test_an_invalid_choice_cannot_export_its_private_fields(change):
    frame, db, state = await occasion()
    for private in (REASON, NEW, TRY):
        data = dict(recit=private, **change)
        _, drafts = await write(response("record_story", data), frame=frame, db=db, state=state)
        assert not drafts
        data.update(recit="Mon récit.", revisions=[dict(note=5, maintenant=private, souvenirs=[12])],
                    recul=dict(piste=private, souvenirs=[17]))
        _, (story,) = await write(response("record_story", data), frame=frame, db=db, state=state)
        assert not story.data.reflection and not story.data.aspiration


async def test_a_failed_story_leaves_both_assessments_for_the_next_successful_attempt():
    frame, db, state = await assessed()
    proposal = LINK | dict(souvenirs=[], question="")
    valid = response("record_story", dict(recit="Je revois ces deux expériences.", aspiration=proposal))
    for failure in (LLMResponse("Je ne peux pas.", stop="refusal"), LLMResponse("Je crois", stop="max_tokens"),
                    replace(valid, truncated_tool_call=True), replace(valid, stop="refusal"),
                    replace(valid, tool_calls=valid.tool_calls * 2), LLMResponse("...", stop="tool_use"),
                    response("record_story", dict(recit=["Un texte"], aspiration=proposal))):
        _, drafts = await write(failure, frame=frame, db=db, state=state)
        assert not drafts
    assert inner_changes(state, frame, P) > 0
    followup, _ = await tell(frame, db, state, 22, aspiration=proposal)
    assert followup.inner.aspirations[0].inspiration and all(not a.pending_review for a in followup.inner.aspirations)


async def test_a_different_route_cannot_duplicate_a_direction_but_its_author_can_keep_working_on_it():
    frame, db, state = await occasion()
    for proposal in (idea(17, cap=FIRST.upper().rstrip(".") + "!"), idea(17, 16, cap=FIRST),
                     idea(17, cap="…"), idea(17, question="?"), LINK | dict(appui="."), LINK | dict(question="…")):
        result, _ = await tell(frame, db, state, 18, aspiration=proposal)
        assert result.inner.aspirations == state.inner.aspirations
    renewed, _ = await tell(frame, db, state, 18, aspiration=idea(17, 14, cap=FIRST))
    assert renewed.inner.aspirations[0].previous == (14,)
    assert len(renewed.inner.aspirations) == 2


@pytest.mark.parametrize("distinct", [False, True])
async def test_two_readings_of_the_same_passage_must_contribute_different_assessments(distinct):
    from tests.unit.test_personal_readings import PLAN, RESULT, ready

    frame, db, state = await two(questions=True)
    reader, library, _ = await ready()
    frame.views = reader.views
    db.texts.update({r: library.texts[r] for r in ("title", "body")})
    db.get_events = library.get_events
    frame.now += 2 * DAY
    for seq in (17, 19):
        review = RESULT if not distinct or seq == 17 else RESULT | dict(bilan="Le vide réveille un souvenir précis.")
        _, (result,) = await run(Experiment(), frame, db, state, pair=PLAN, review=review, seq=seq,
                                 activity=14 if seq == 17 else 16)
        state = apply(state, db, frame, result, seq=seq + 1)
        frame.works = state.inner.aspirations
        frame.now += HOUR
    proposal = LINK | dict(souvenirs=[], question="")
    updated, prompt = await tell(frame, db, state, 21, aspiration=proposal)
    assert "même document" in prompt
    assert prompt.count(RESULT["impression"]) == (2 if distinct else 1)
    assert ("la même observation" in prompt) != distinct
    assert ("Ces deux bilans" in prompt) == distinct
    assert bool(updated.inner.aspirations[0].inspiration) == distinct
    assert all(not a.pending_review for a in updated.inner.aspirations)
