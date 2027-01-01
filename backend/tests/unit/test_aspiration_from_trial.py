"""Une aspiration peut venir d'un seul essai, sans conversation ni allocation supplémentaire (ADR 0448)."""

from __future__ import annotations

import asyncio
import re
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mika.contracts import memory as mc
from mika.contracts import self_ as c
from mika.faculties.identity import IdentityParams
from mika.faculties.self import SelfParams
from mika.faculties.self.aspirations import continued, independent
from mika.faculties.self.experiments import Experiment
from mika.faculties.self.inner import _sources_withdrawn, inner_changes
from mika.faculties.self.inspect_evolution import evolution
from mika.kernel.clock import DAY, HOUR
from mika.kernel.events import Content, Origin
from mika.kernel.inspect import InspectContext
from mika.ports.llm import LLMResponse
from mika.sim.clock import run_virtual
from mika.vocab.lineage import Lineage
from tests.fixtures.memory import event
from tests.fixtures.mika import at_paris, boot, build
from tests.fixtures.workshop import engage
from tests.unit.test_aspiration_maturation import assessed
from tests.unit.test_aspirations import AIM, advance, idea
from tests.unit.test_inner_story import tell, write
from tests.unit.test_personal_experiments import (
    ASSESSMENT,
    FINDING,
    FIRST,
    NEXT,
    PAIR,
    REVIEW,
    apply,
    response,
    run,
)
from tests.unit.test_personal_readings import PLAN, QUOTE, RESULT, TITLE, ready
from tests.unit.test_self_story import P
from tests.unit.test_work_memory import LATER, LIMIT, OBSERVATION, REVIEWED

WISH = "J’aimerais réunir des portraits de lieux par les signes d’un départ."
REASON = "Ce qui reste sur place me fait imaginer une vie ailleurs. Je me demande si ça tient sans personnage."
ASK = "Un son suffit-il pour deviner que quelqu’un vient de partir ?"
CHOICE = dict(decouverte=16, extrait="la trace presque effacée", souvenirs=[], cap=WISH, appui=REASON,
              question=ASK, delai=21, jours=90)


@pytest.mark.parametrize("planned", [False, True])
async def test_one_result_can_redirect_an_available_attempt_without_any_new_message(planned):
    frame, db, state = await assessed(REVIEW | dict(suite=NEXT, delai=3) if planned else REVIEW)
    parent, = frame.works
    changed, prompt = await tell(frame, db, state, 17, aspiration=CHOICE)
    child, old = frame.works = changed.inner.aspirations
    assert "decouverte=16" in prompt and FINDING in prompt and FIRST not in prompt
    assert not child.aim.sources and child.anchors == parent.anchors and child.roots == parent.roots
    assert child.inspiration.parents == (14,) and child.inspiration.discovery == 16
    assert child.expires_at == parent.expires_at and child.funded_question == child.question
    assert not independent((child, old)) and not child.opening and not child.previous and not child.experiences
    assert child.limit(2) == child.limit(12) == old.limit(2) == 1 and child.limit(0) == 0
    assert old.question == parent.question and old.attempts == 1 and not old.pending_review
    assert not inner_changes(changed, frame, P) and Experiment().next_due(changed, frame, None) == frame.now + 21 * DAY
    frame.now = child.due
    calls, (data,) = await run(Experiment(), frame, db, changed, pair=LATER, review=REVIEWED, seq=18)
    for req in calls:
        text = req.messages[0].content
        assert all(t in text for t in (WISH, REASON, ASK)) and all(t not in text for t in (FIRST, FINDING, AIM))
        assert req.tools[0].name in ("make_pair", "compare_pair")
    updated = apply(changed, db, frame, data, seq=19)
    assert [w.id for w in updated.inner.life.work] == [16, 19]
    assert Experiment().next_due(updated, frame, None) is None
    gone = _sources_withdrawn(updated, event(mc.RETRACTED.draft(item=13), 20), None)
    assert not gone.inner.aspirations and not gone.inner.life.work


@pytest.mark.parametrize("budget", [0, 1, 2])
async def test_a_wish_alone_does_not_spend_or_create_attempts_even_later(budget):
    frame, db, state = await assessed()
    frame.env = NS(tz_of=frame.env.tz_of, params_of=lambda *_: SelfParams(experiment_budget=budget))
    if budget < 2:
        refused, prompt = await tell(frame, db, state, 17, aspiration=CHOICE)
        assert len(refused.inner.aspirations) == 1 and "sans essai disponible" in prompt
    changed, _ = await tell(frame, db, state, 17, aspiration=CHOICE | dict(question=""))
    child, old = frame.works = changed.inner.aspirations
    assert not child.limit(12) and not old.balance and not child.question
    assert Experiment().next_due(changed, frame, None) is None
    advance(frame, db, 18)
    later, prompt = await tell(frame, db, changed, 19, aspiration=CHOICE)
    assert "decouverte=16" not in prompt and later.inner.aspirations == frame.works
    revived, _ = await tell(frame, db, later, 20, aspiration=idea(18, 17, cap=WISH, question=ASK))
    assert revived.inner.aspirations[0].id == 17  # ce souvenir a déjà été examiné
    advance(frame, db, 21)
    revived, _ = await tell(frame, db, later, 22, aspiration=idea(21, 17, cap=WISH, question=ASK))
    active = revived.inner.aspirations[0]
    assert active.id == 22 and active.limit(2) == 2 and set(active.anchors) == {13, 21}


@pytest.mark.parametrize("change", [None, dict(extrait=""), dict(extrait="trace"), dict(extrait=ASSESSMENT),
                                    dict(extrait="Une fausse observation"), dict(extrait=FIRST), dict(cap=AIM),
                                    dict(cap=ASK), dict(appui=""), dict(appui=FINDING), dict(question=FINDING),
                                    dict(decouverte=15), dict(bilan_essai=16), dict(bilan_projet=16),
                                    dict(souvenirs=[13]), dict(partage="Viens voir."), dict(ebauche="Un départ."),
                                    dict(ceder=14), dict(reprendre=14), dict(relier=[14, 15]), dict(abandonner=True),
                                    dict(parole=12), dict(delai=45), dict(jours=21)])
async def test_nothing_chosen_invented_or_ambiguous_never_spends_an_attempt(change):
    frame, db, state = await assessed()
    after, _ = await tell(frame, db, state, 17, aspiration=CHOICE | change if change else None)
    parent, = after.inner.aspirations
    assert not parent.balance and parent.paused and not parent.pending_review


async def test_a_reading_can_inspire_another_direction_without_becoming_a_fresh_document():
    frame, db, state = await ready()
    review = RESULT | dict(constat=OBSERVATION, limite=LIMIT)
    _, (data,) = await run(Experiment(), frame, db, state, pair=PLAN, review=review)
    state = apply(state, db, frame, data, seq=16)
    frame.works = state.inner.aspirations
    frame.now += HOUR
    for excerpt in (LIMIT, QUOTE, TITLE):
        ignored, _ = await tell(frame, db, state, 17, aspiration=CHOICE | dict(extrait=excerpt))
        assert len(ignored.inner.aspirations) == 1
    chosen, _ = await tell(frame, db, state, 17, aspiration=CHOICE | dict(extrait=OBSERVATION))
    child, parent = chosen.inner.aspirations
    assert child.known_documents == parent.known_documents == {151}


async def test_replay_needs_the_actual_pending_result_its_sources_and_the_budget_at_the_time():
    frame, db, state = await assessed()
    _, (draft,) = await write(response("record_story", dict(recit="Un jour ordinaire.", aspiration=CHOICE)),
                              frame=frame, db=db, state=state)
    data = draft.data.model_copy(update=dict(aim=Content(ref="a"), question=Content(ref="q"), support=Content(ref="s")))
    assert data.aspiration.discovery == c.Maturation(aspiration=14, assessment=16, budget=2)
    assert CHOICE["extrait"] not in data.model_dump_json()

    def replay(before=state.inner, **kw):
        return continued(replace(state, inner=before), NS(data=data.model_copy(update=kw), seq=17, at=frame.now))

    assert replay()[0].question == "q"
    for change in (dict(comparisons_seen=()), dict(support=None), dict(opening=Content(ref="o")),
                   dict(selected_reading=(14, 16)), dict(delay=45), dict(about=()), dict(lineage=Lineage())):
        parent, = replay(**change)
        assert not parent.balance
    for change in (dict(assessment=12), dict(aspiration=13), dict(budget=1)):
        altered = data.aspiration.discovery.model_copy(update=change)
        parent, = replay(aspiration=data.aspiration.model_copy(update=dict(discovery=altered)))
        assert not parent.balance
    inner = state.inner
    a, = inner.aspirations
    for altered in (replace(a, attempt=18), replace(a, experiences=(replace(a.comparison, pending=False),))):
        assert len(replay(replace(inner, aspirations=(altered,)))) == 1
    assert len(replay(replace(inner, life=replace(inner.life, work=())))) == 1
    full = replace(inner, aspirations=(a, replace(a, id=12), replace(a, id=13)))
    assert len(replay(full)) == 3 and not replay(full)[0].balance
    frame.works = full.aspirations
    _, prompt = await tell(frame, db, replace(state, inner=full), 17, aspiration=CHOICE)
    assert "decouverte=16" not in prompt


@pytest.mark.parametrize("interrupt", ["", "retrait", "budget"])
def test_a_month_on_the_scheduler_including_a_change_during_generation(tmp_path, interrupt):
    who, moments = "user_1", []
    begun, release = asyncio.Event(), asyncio.Event()
    calls = []

    async def answer(req):
        if req.tools and req.tools[0].name == "choose_activity":
            return engage(req)
        if req.role != "narrative" or not req.tools or not moments:
            return LLMResponse("[SILENCE]")
        name = req.tools[0].name
        calls.append(name)
        if name == "make_pair":
            return response(name, PAIR if calls.count(name) == 1 else LATER)
        if name == "compare_pair":
            return response(name, REVIEW if calls.count(name) == 1 else REVIEWED)
        if name != "record_story":
            return LLMResponse("[SILENCE]")
        if calls.count(name) == 1:
            return response(name, dict(recit="Je cherche encore.", aspiration=idea(moments[0], question=NEXT)))
        if calls.count(name) == 2:
            match = re.search(r"decouverte=(\d+)", req.messages[0].content)
            assert match
            begun.set()
            await release.wait()
            choice = CHOICE | dict(decouverte=int(match[1]))
            return response(name, dict(recit="J'aime imaginer des vies possibles.", aspiration=choice))
        return response(name, dict(recit="Je prends mon temps."))

    kernel, clock, _, _ = build(tmp_path, answer, start=at_paris(2026, 10, 6, 10))
    mind = kernel.mind

    async def scenario():
        await boot(kernel)
        try:
            await kernel.set_params("identity", IdentityParams(owners=(who,)))
            settings = SelfParams(narrative_min_souvenirs=1, narrative_every_us=HOUR)
            await kernel.set_params("self", settings)
            draft = mc.REMEMBERED.draft(text=Content.of("Le matin sentait la brioche."), sensitivity=2,
                                        importance=0.8, heard_by=(who,), about=(who,), told_by=(who,))
            first = await mind.append([draft], emitter="memory", correlation="vécu", origin=Origin.GENESIS)
            moments.extend(first.seqs)
            await asyncio.sleep(90)
            clock.advance_to(clock.now() + DAY)
            await asyncio.sleep(180)
            assert begun.is_set(), calls
            if interrupt == "retrait":
                await mind.append([mc.RETRACTED.draft(item=moments[0])], emitter="memory",
                                  correlation="démenti", origin=Origin.GENESIS)
            if interrupt == "budget":
                await kernel.set_params("self", settings.model_copy(update=dict(experiment_budget=1)))
            release.set()
            await asyncio.sleep(120)
            for days in (21, 8):
                clock.advance_to(clock.now() + days * DAY)
                await asyncio.sleep(180)
            frame = mind.frame()
            works = frame.get(c.ASPIRATIONS_FOR(who))
            if interrupt:
                assert len(works) == int(interrupt == "budget") and calls.count("compare_pair") == 1
                assert not any(a.balance for a in works)
                return
            child, parent = works
            assert calls.count("compare_pair") == 2 and child.attempts == parent.attempts == 1
            assert child.inspiration.discovery == parent.comparison.id and child.anchors == tuple(moments)
            points = []
            blocks = evolution(frame.state("self"), frame, InspectContext(store=mind.store, ports={}), points)
            assert f"Découverte personnelle · bilan nº {parent.comparison.id}" in repr(blocks)
            assert "Aspiration née d’un essai" in repr(points) and FIRST not in repr(blocks)
            await mind.rebuild(["self", "memory"])
            assert mind.frame().get(c.ASPIRATIONS_FOR(who)) == works
            await kernel.forget(who)
            await mind.rebuild(["self", "memory"])
            assert not mind.frame().state("self").inner.aspirations
            assert not any(mind.store.content([child.ref, child.inspiration.reason, child.question]).values())
        finally:
            release.set()
            await kernel.stop()

    run_virtual(clock, scenario)
