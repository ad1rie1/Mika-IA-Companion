"""Des bilans privés aux prochains essais. Aucun nouveau souvenir de conversation (ADR 0457)."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mika.contracts import memory as mc
from mika.contracts import runtime as rt
from mika.contracts import self_ as c
from mika.faculties.identity import IdentityParams
from mika.faculties.self import SelfParams, autobiography, recollection
from mika.faculties.self.experiments import Experiment
from mika.faculties.self.inner import _forgot_someone, _sources_withdrawn
from mika.faculties.self.work_memory import passage
from mika.kernel.clock import DAY, HOUR
from mika.kernel.events import Content, Origin
from mika.ports.llm import LLMResponse
from mika.sim.clock import run_virtual
from tests.fixtures.memory import event
from tests.fixtures.mika import at_paris, boot, build
from tests.fixtures.workshop import engage
from tests.unit.test_aspirations import idea
from tests.unit.test_inner_story import INES
from tests.unit.test_personal_experiments import (
    ASSESSMENT,
    FINDING,
    FIRST,
    PAIR,
    QUESTION,
    REVIEW,
    SECOND,
    apply,
    response,
    run,
    start,
)
from tests.unit.test_work_memory import LATER, LIMIT, OBSERVATION, REVIEWED


async def ended():
    frame, db, state = await start()
    frame.now = frame.works[0].due
    original = frame.works[0]
    _, (data,) = await run(Experiment(), frame, db, state, review=REVIEW | dict(abandonner=True, limite=LIMIT))
    assert data.drop and data.reviewed_end
    state = apply(state, db, frame, data, seq=16)
    assert not state.inner.aspirations and not state.inner.resting
    source, = state.inner.life.work
    other = replace(original, id=22, roots=(22,), attempt=23, at=frame.now, due=frame.now)
    return state, frame, db, source, other


async def test_stopping_ends_the_direction_but_preserves_the_observation_and_its_limits():
    state, frame, db, source, _ = await ended()
    assert source.stopped
    text = passage(autobiography.materials(state.inner.life, INES, db, frame)[-1])
    assert FINDING in text and LIMIT in text and "arrêté" in text
    assert all(t not in text for t in (QUESTION, FIRST, SECOND, ASSESSMENT))
    assert not state.inner.perspective(frame.now)


async def test_older_results_outside_the_twelve_markers_can_return_and_remain_revocable():
    state, frame, db, source, other = await ended()
    life = state.inner.life
    for i in range(60):
        work = replace(source, id=100 + i, roots=other.roots)
        life = life.add(((work.id, frame.now + (i + 1) * DAY),), work)
    assert source in life.archive and source not in life.work and len(life.moments) == 12
    assert len({w.id for w in life.history}) == len(life.history) == 61
    frame.now += 70 * DAY
    other = replace(other, attempt=201, at=frame.now, due=frame.now)
    items = recollection.candidates(life.history, other, INES, frame, db, "Une question entièrement nouvelle")
    assert [i.id for i in items] == [source.id]
    state = replace(state, inner=replace(state.inner, life=life))
    assert not _forgot_someone(state, NS(data=NS(subject=INES)), None).inner.life.history
    assert not _sources_withdrawn(state, event(mc.RETRACTED.draft(item=13), 200), None).inner.life.history
    db.texts.pop(source.limitation)
    assert not recollection.candidates(life.history, other, INES, frame, db, "Se souvenir")


async def test_a_recollection_is_a_choice_with_a_verifiable_excerpt_and_no_new_access():
    state, frame, db, w, a = await ended()
    for changed in (replace(a, recalled=(w.id,)), replace(a, roots=w.roots), replace(a, about=()),
                    replace(a, lineage=a.lineage.model_copy(update={"sources": ()}))):
        assert not recollection.eligible(w, changed, frame.now)
    items = recollection.candidates((w,), a, INES, frame, db, "Une question")
    assert recollection.Recall(bilan=1, extrait="trace presque effacée").match(items)
    for position, quote in ((0, ""), (1, LIMIT), (1, ASSESSMENT), (1, "trace"), (2, FINDING), (1, FIRST)):
        assert recollection.Recall(bilan=position, extrait=quote).match(items) is None
    masked = replace(state, inner=replace(state.inner, masked=True))
    assert not recollection.history(masked, None)


@pytest.mark.parametrize("case", ["kept", "declined", "withdrawn", "copy", "invalid", "changed", "offline"])
def test_from_abandoned_attempt_to_a_new_private_workshop_choice_on_the_scheduler(tmp_path, case):
    who, moments, plans, reviews, invitations = "user_1", [], [], [], []
    began, release = asyncio.Event(), asyncio.Event()

    async def answer(req):
        if req.tools and req.tools[0].name == "choose_activity":
            return engage(req)
        if req.role != "narrative" or not req.tools or not moments:
            return LLMResponse("[SILENCE]")
        name, prompt = req.tools[0].name, req.messages[0].content
        if name == "record_story":
            n = len(moments)
            aim = "Faire tenir une scène dans quelques silences." if n == 2 else "Étudier les traces du petit déjeuner."
            question = "Comment laisser deviner un bruit dans un décor vide ?" if n == 2 else QUESTION
            return response(name, dict(recit="Je cherche encore.", aspiration=idea(moments[-1], cap=aim, question=question)))
        if name == "recall_work":
            invitations.append(prompt)
            if case == "withdrawn":
                began.set()
                await release.wait()
            if case == "offline":
                raise ConnectionError("Rappel indisponible")
            if case == "declined":
                return response(name, dict(bilan=0, extrait=""))
            return response(name, dict(bilan=1, extrait=LIMIT if case == "invalid" else "la trace presque effacée"))
        if name == "make_pair":
            plans.append(prompt)
            if len(plans) == 1:
                return response(name, PAIR)
            if case == "changed":
                began.set()
                await release.wait()
            return response(name, LATER | (dict(a=FINDING) if case == "copy" else {}))
        if name == "compare_pair":
            reviews.append(prompt)
            return response(name, (REVIEW | dict(abandonner=True, limite=LIMIT)) if len(reviews) == 1 else REVIEWED | dict(limite="Je n’ai essayé que deux durées."))
        if name == autobiography.TOOL:
            return response(name, dict(parcours=None))
        return LLMResponse("[SILENCE]")

    kernel, clock, _, delivered = build(tmp_path, answer, start=at_paris(2026, 10, 6, 10))
    mind = kernel.mind

    async def scenario():
        await boot(kernel)
        try:
            await kernel.set_params("identity", IdentityParams(owners=(who,)))
            await kernel.set_params("self", SelfParams(narrative_min_souvenirs=1, narrative_every_us=HOUR))
            for text in ("Le matin sentait la brioche.", "Le vent a secoué les persiennes."):
                memory = mc.REMEMBERED.draft(text=Content.of(text), sensitivity=2, importance=0.9,
                                             heard_by=(who,), about=(who,), told_by=(who,))
                moments.extend((await mind.append([memory], emitter="memory", correlation="vécu",
                                                  origin=Origin.GENESIS)).seqs)
                await asyncio.sleep(90)
                clock.advance_to(clock.now() + DAY)
                await asyncio.sleep(180)
                if len(moments) == 1:
                    inner = mind.frame().state("self").inner
                    assert not inner.aspirations and inner.life.work[0].stopped
                    clock.advance_to(clock.now() + 2 * DAY)
            assert len(invitations) == 1, (len(plans), len(reviews), mind.frame().state("self").inner)
            assert FINDING in invitations[0] and LIMIT in invitations[0] and FIRST not in invitations[0]
            if case in ("withdrawn", "changed"):
                assert began.is_set()
                await mind.append([mc.RETRACTED.draft(item=moments[0])], emitter="memory",
                                  correlation="démenti", origin=Origin.GENESIS)
            release.set()
            await asyncio.sleep(180)
            assert not mind.store.latest([rt.PROCESS_FAILED.name], 1)
            assert not any(d.text or d.attachments for d in delivered.items)
            linked = case in ("kept", "copy", "changed")
            assert len(mind.store.latest([c.WORK_RECALLED.name], 3)) == int(linked)
            if case != "withdrawn":
                assert (FINDING in plans[-1]) == linked and (LIMIT in plans[-1]) == linked
            assert len(reviews) == (1 if case in ("withdrawn", "copy", "changed") else 2)
            assert all(FINDING not in r and LIMIT not in r for r in reviews)
            inner = mind.frame().state("self").inner
            if case == "kept":
                first, second = inner.life.work
                assert second.recalled == (first.id,) and second.observation
                assert inner.aspirations[0].attempts == 1
                assert OBSERVATION in mind.store.content([second.observation])[second.observation]
            await mind.rebuild(["self", "memory"])
            assert mind.frame().state("self").inner == inner
        finally:
            release.set()
            await kernel.stop()

    run_virtual(clock, scenario)


async def test_two_choices_guided_by_one_memory_do_not_confirm_a_taste_twice():
    _, frame, db, source, _ = await ended()
    first = recollection.read(source, INES, frame, db)
    later = replace(first, id=35, born_at=frame.now + 12 * DAY, text="Je préfère cet autre geste.",
                    sources=("other",))
    assert autobiography.affinity_pairs([first, later], 0, DAY)
    assert not autobiography.affinity_pairs([first, replace(later, recalled=(first.id,))], 0, DAY)
    assert not autobiography.affinity_pairs([replace(first, recalled=(3,)), replace(later, recalled=(3,))], 0, DAY)


async def test_the_index_stays_bounded_and_each_candidate_requires_its_own_complete_evidence():
    state, frame, db, w, a = await ended()
    earlier = tuple(replace(w, id=i, pieces=(str(i),), at=frame.now + i * DAY) for i in range(17, 208))
    life = state.inner.life.remember(earlier).remember(earlier[:1])
    assert len(life.archive) == 128 and life.archive[0].id == 80
    frame.now += 210 * DAY
    a = replace(a, attempt=212, at=frame.now)
    items = recollection.candidates(life.history, a, INES, frame, db, "Rien en commun")
    assert len(items) == 8 and w.id in {v.id for v in items}
    damaged = replace(w, limitation="manquante")
    assert [v.id for v in recollection.candidates((damaged, earlier[-1]), a, INES, frame, db, "Piste")] == [207]


async def test_old_journals_do_not_gain_evidence_when_they_are_rebuilt():
    frame, db, state = await start()
    frame.now = frame.works[0].due
    _, (stop,) = await run(Experiment(), frame, db, state, review=REVIEW | dict(abandonner=True))
    legacy = c.Compared.model_validate(stop.model_dump(exclude={"reviewed_end"}))
    after = apply(state, db, frame, legacy, seq=16)
    assert not after.inner.aspirations and not after.inner.life.history
