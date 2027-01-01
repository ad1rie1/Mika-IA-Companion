"""Des essais au regard sur soi, sans demander un nouveau message à sa propriétaire (ADR 0447)."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mika.contracts import memory as mc
from mika.contracts import runtime as rt
from mika.contracts import self_ as c
from mika.faculties.identity import IdentityParams
from mika.faculties.self import SelfParams
from mika.faculties.self import autobiography as a
from mika.faculties.self.experiments import Experiment
from mika.faculties.self.inner import _forgot_someone, _sources_withdrawn
from mika.faculties.self.inspect_evolution import _portrait
from mika.kernel.clock import DAY, HOUR
from mika.kernel.events import Content, Origin
from mika.ports.llm import LLMResponse
from mika.runtime.pipeline import EpisodeRequest
from mika.sim.clock import run_virtual
from mika.vocab.episodes import Kind
from tests.fixtures.memory import event
from tests.fixtures.mika import at_paris, boot, build, connect
from tests.fixtures.workshop import engage
from tests.unit.test_aspirations import idea
from tests.unit.test_inner_story import INES, tell
from tests.unit.test_personal_experiments import (
    ASSESSMENT,
    FINDING,
    FIRST,
    NEXT,
    PAIR,
    QUESTION,
    REVIEW,
    SECOND,
    apply,
    response,
    run,
    start,
)
from tests.unit.test_personal_readings import HOPE, PLAN, QUOTE, RESULT, TITLE, ready

LATER = dict(a="Le volet claque dans la cour vide.", b="La cour est vide. Un volet claque. Puis rien.")
OBSERVATION = "Dans la seconde version le claquement est suivi de deux mots."
LIMIT = "Je n'ai pas entendu ces phrases à voix haute."
FEELING = "Je me surprends à préférer le silence qui suit au bruit lui-même."
REVIEWED = dict(extrait_a="dans la cour vide", extrait_b="claque. Puis rien", impression=FEELING,
                constat=OBSERVATION, limite=LIMIT, bilan="Je m'arrête ici pour laisser reposer la question.")
BEFORE = "Je cherchais ce qui subsiste à la fin d'une scène."
NOW = "Je crois que j'aime ménager un silence après un son."


def reading():
    return dict(avant=dict(passage=2, extrait="la trace presque effacée", regard=BEFORE),
                maintenant=dict(passage=3, extrait="préférer le silence", regard=NOW))


async def pair_of_trials():
    frame, db, state = await start()
    for seq, pair, review in [(15, PAIR, REVIEW | dict(suite=NEXT, delai=21)), (18, LATER, REVIEWED)]:
        frame.now = frame.works[0].due
        _, (data,) = await run(Experiment(), frame, db, state, pair=pair, review=review, seq=seq)
        state = apply(state, db, frame, data, seq=seq + 1)
        frame.works = state.inner.aspirations
        if seq == 15:
            assert a.LookBack().next_due(state, frame, None) is None
            state, _ = await tell(frame, db, state, 17)
            frame.works = state.inner.aspirations
    return frame, db, state


async def test_two_real_trials_even_after_the_aspiration_has_expired():
    frame, db, state = await pair_of_trials()
    life = state.inner.life
    assert [w.id for w in life.work] == [16, 19] and life.episodes == (13,)
    frame.now += 75 * DAY
    frame.works = ()
    state, _ = await tell(frame, db, state, 20)
    assert not state.inner.aspirations and state.inner.life == life
    assert a.LookBack().next_due(state, frame, None) == frame.now
    seen = a.materials(life, INES, db, frame)
    prompt = a.request(frame, "a", seen, 0).messages[0].content
    assert all(t in prompt for t in (FINDING, FEELING, OBSERVATION, LIMIT))
    assert not any(t in prompt for t in (FIRST, SECOND, NEXT, QUESTION, ASSESSMENT, *LATER.values()))
    view = a.View.model_validate(reading())

    def accept(passages=seen, **proof):
        changed = view.model_copy(update={"maintenant": view.maintenant.model_copy(update=proof)})
        return a.interpret(changed, passages, 0, 14 * DAY, [])

    assert [i for i, _ in accept()] == [16, 19]
    assert accept(extrait="le claquement est suivi")
    assert not accept(extrait="à voix haute")
    assert not accept(extrait="dans la cour vide")
    assert not accept(regard=LIMIT)
    assert not accept([*seen[:2], replace(seen[2], sources=(seen[1].sources[1], "another"))])
    for key in ("document:151", "closing:99"):
        assert not accept([seen[0], *(replace(k, sources=(key,)) for k in seen[1:])])
    # La sélection reste commune aux deux origines. Une référence écartée ne devient jamais un souvenir.
    spread = life
    for i in range(60):
        work = replace(life.work[-1], id=100 + i)
        spread = spread.add(((work.id, frame.now + i * DAY),), work)
    assert len(spread.moments) == 12 and spread.episodes == (13,)
    assert set(dict(spread.moments)) == {13, *(w.id for w in spread.work)}
    assert not spread.without({13}).moments
    for key in ("observation", "limitation", "finding"):
        ref = getattr(life.work[-1], key)
        saved = db.texts.pop(ref)
        assert not a.materials(life, INES, db, frame)
        db.texts[ref] = saved
    # Une source de l'aspiration peut avoir quitté la sélection, ses droits restent nécessaires.
    independent = replace(life, moments=life.moments[1:])
    assert not independent.episodes and len(a.materials(independent, INES, db, frame)) == 2
    db.put(mc.RETRACTED.draft(item=13), 21, frame.now)
    assert not a.materials(independent, INES, db, frame)


async def test_no_assumption_about_a_stopped_empty_or_legacy_trial():
    frame, db, state = await start()
    frame.now += 2 * DAY
    _, (data,) = await run(Experiment(), frame, db, state)
    for change in (dict(drop=True), dict(anchors=()), dict(anchors=(44,)), dict(finding=None),
                   dict(assessment=None), dict(about=("someone_else",))):
        updated = apply(state, db, frame, data.model_copy(update=change), seq=16)
        assert not updated.inner.life.work
    updated = apply(state, db, frame, data, seq=16)
    assert len(updated.inner.life.work) == 1
    assert not _forgot_someone(updated, NS(data=NS(subject=INES)), None).inner.life.moments
    for i in data.about:
        assert not _forgot_someone(updated, NS(data=NS(subject=i)), None).inner.life.work
    for source in updated.inner.life.work[0].lineage.sources:
        corrected = _sources_withdrawn(updated, event(mc.RETRACTED.draft(item=source), 22), None)
        assert not corrected.inner.life.work


async def test_reading_does_not_expose_the_article_or_make_it_a_second_experiment():
    frame, db, state = await ready()
    _, (data,) = await run(Experiment(), frame, db, state, pair=PLAN, review=RESULT)
    updated = apply(state, db, frame, data, seq=16)
    life = updated.inner.life
    result, = life.work
    assert result.method == "reading" and result.pieces == ("document:151",)
    prompt = a.request(frame, "r", a.materials(life, INES, db, frame), 0).messages[0].content
    assert RESULT["impression"] in prompt and all(t not in prompt for t in (HOPE, TITLE, QUOTE))


@pytest.mark.parametrize("correct", [False, True])
def test_the_scheduler_can_review_her_own_work_in_silence_and_follows_its_sources(tmp_path, correct):
    who, moments = "user_1", []
    begun, release = asyncio.Event(), asyncio.Event()
    calls, prompts = [], []

    async def answer(req):
        if req.tools and req.tools[0].name == "choose_activity":
            return engage(req)
        if req.role == "reply":
            prompts.append("\n".join(m.content for m in req.messages))
            return LLMResponse("Je pensais aux fins qui laissent un peu de silence.")
        if req.role != "narrative" or not req.tools or not moments:
            return LLMResponse("[SILENCE]")
        name = req.tools[0].name
        calls.append(name)
        if name == "make_pair":
            return response(name, PAIR if calls.count(name) == 1 else LATER)
        if name == "compare_pair":
            return response(name, REVIEW | dict(suite=NEXT, delai=21) if calls.count(name) == 1 else REVIEWED)
        if name == a.TOOL:
            begun.set()
            await release.wait()
            return response(name, dict(parcours=reading()))
        if calls.count("record_story") == 1:
            return response(name, dict(recit="Je cherche encore.", aspiration=idea(moments[0], question=QUESTION)))
        return response(name, dict(recit="Les sons et les silences me plaisent."))

    kernel, clock, _, _ = build(tmp_path, answer, start=at_paris(2026, 10, 6, 10))
    mind = kernel.mind

    async def scenario():
        await boot(kernel)
        try:
            await kernel.set_params("identity", IdentityParams(owners=(who,)))
            await kernel.set_params("self", SelfParams(narrative_min_souvenirs=1, narrative_every_us=HOUR))
            draft = mc.REMEMBERED.draft(text=Content.of("Le matin sentait la brioche."), sensitivity=2,
                                        importance=0.8, heard_by=(who,), about=(who,), told_by=(who,))
            first = await mind.append([draft], emitter="memory", correlation="vécu", origin=Origin.GENESIS)
            moments.extend(first.seqs)
            await asyncio.sleep(90)
            for days in (1, 21):
                clock.advance_to(clock.now() + days * DAY)
                await asyncio.sleep(180)
            assert calls.count("compare_pair") == 2 and begun.is_set(), calls
            if correct:
                await mind.append([mc.RETRACTED.draft(item=moments[0])], emitter="memory",
                                  correlation="démenti", origin=Origin.GENESIS)
            release.set()
            await asyncio.sleep(60)
            frame = mind.frame()
            life = frame.state("self").inner.life
            if correct:
                assert not life.work and not life.view and not mind.store.latest([c.LOOKED_BACK.name], 1)
                return
            view = frame.get(c.SELF_VIEW(who))
            assert view and view.anchors == tuple(moments)
            assert [i for i, _ in view.citations] == [w.id for w in life.work]
            assert a.words(view, mind.store) == (BEFORE, NOW, "", "")
            card, = _portrait(frame, NS(store=mind.store), [], who)
            assert dict(card.pairs)["source avant"] == dict(card.pairs)["source maintenant"] == "Deux écrits"
            assert all(t not in repr(card) for t in (FIRST, FINDING, FEELING, LIMIT))
            await mind.rebuild(["self", "memory"])
            assert mind.frame().get(c.SELF_VIEW(who)) == view
            await connect(kernel, who, "Lou")
            await kernel.lanes.submit(EpisodeRequest(kind=Kind.REPLY, target=who, reason="need_social"))
            prompt, = prompts
            assert prompt.count(NOW) == 1 and all(t not in prompt for t in (FIRST, FINDING, LIMIT, FEELING))
            sent = mind.decode(mind.store.latest([rt.UTTERANCE.name], 1)[0])
            assert mc.provenance_of(view.revision, c.VIEW_PROVENANCE) in sent.data.provenance
            await kernel.forget(who)
            await mind.rebuild(["self", "memory"])
            assert not mind.frame().state("self").inner.life.work
            assert not mind.store.content([view.past]).get(view.past)
        finally:
            release.set()
            await kernel.stop()

    run_virtual(clock, scenario)
