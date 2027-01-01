"""Une occasion nouvelle peut rouvrir une question en pause, sans nouvelle aspiration (ADR 0431)."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mika.contracts import goals as gc
from mika.contracts import memory as mc
from mika.contracts import rss as rss_c
from mika.contracts import runtime as rt
from mika.contracts import self_ as c
from mika.faculties.goals import GoalsParams
from mika.faculties.identity import IdentityParams
from mika.faculties.self import SelfParams
from mika.faculties.self.experiments import Experiment
from mika.faculties.self.inner import _sources_withdrawn, gather, inner_changes
from mika.faculties.self.studies import opportunities
from mika.kernel.clock import DAY, HOUR, US
from mika.kernel.events import Content, Origin
from mika.ports.llm import LLMResponse
from mika.sim.clock import run_virtual
from mika.sim.outside import FakeFeeds
from mika.vocab.episodes import goal_target
from tests.fixtures.memory import event
from tests.fixtures.mika import DOC, at_paris, boot, build
from tests.fixtures.workshop import engage
from tests.unit.test_aspiration_connections import LINK, REASON, TRY
from tests.unit.test_aspirations import idea
from tests.unit.test_goals import when
from tests.unit.test_inner_story import remember, tell, write
from tests.unit.test_personal_experiments import (
    ASSESSMENT,
    FIRST,
    NEXT,
    PAIR,
    QUESTION,
    REVIEW,
    SECOND,
    apply,
    response,
    run,
)
from tests.unit.test_personal_readings import HOPE, RESULT, TEXT, TITLE, ready
from tests.unit.test_projects import llm_call
from tests.unit.test_self_story import INES, P
from tests.unit.test_senses import entry

CHOOSE = dict(reprendre=14, lecture=21, attente=HOPE)
MOMENT = "Sur le balcon, l’ombre a quitté la table quand le goûter s’est terminé."
SUPPORT = "Le mouvement de l’ombre me donne un repère à comparer au bruit de la maison."


async def paused():
    frame, db, state = await ready()
    _, (data,) = await run(Experiment(), frame, db, state, pair=PAIR, review=REVIEW)
    state = apply(state, db, frame, data, seq=16)
    frame.now += HOUR
    state, _ = await tell(frame, db, state, 17)
    frame.works = state.inner.aspirations
    a, = frame.works
    assert a.paused and not a.pending_review and not a.question
    frame.now += 20 * DAY
    return frame, db, state


def new_page(frame, db, seq=21, key=252):
    view, = frame.views
    step = replace(view.latest, goal=seq - 1, at=frame.now, readings=((seq, key),))
    frame.views = (replace(view, latest=step, documents=(*view.documents, key)),)
    item = mc.Reading(source="rss:dessin", ref="nouveau", depth="article", goal=step.goal, document=key,
                      title=Content(ref="title"), excerpt=Content(ref="body"))
    db.get_events = lambda ids: [NS(seq=seq, type=rss_c.READ.name, data=item.model_dump_json())] if seq in ids else []


async def test_an_unreadable_title_is_no_reason_to_repeatedly_call_the_model():
    frame, db, state = await paused()
    new_page(frame, db)
    db.texts.pop("title")
    assert inner_changes(state, frame, P) >= P.narrative_min_changes
    voice, events = await write(response("record_story", {}), frame=frame, db=db, state=state)
    assert not voice.requests and not events


async def test_a_second_topic_cannot_make_an_old_document_new_or_private_readings_eligible():
    frame, db, state = await paused()
    a, = frame.works
    former, = frame.views
    new_page(frame, db, key=151)
    current, = frame.views
    assert list(opportunities(frame, a, 2))
    frame.views = (former, current)
    assert not list(opportunities(frame, a, 2))
    for blocked in (replace(current, about=(INES,)), replace(current, documents=(151, 151)),
                    replace(current, latest=replace(current.latest, goal=0)),
                    replace(current, latest=replace(current.latest, withdrawal_readings=((25, 151),)))):
        frame.views = (blocked,)
        assert not list(opportunities(frame, a, 2))
    frame.views = (current,)
    assert not list(opportunities(frame, a, 1))


async def test_a_reading_after_three_weeks_can_unlock_the_exact_question_without_extending_its_life():
    frame, db, state = await paused()
    a, = frame.works
    assert not list(opportunities(frame, a, 2))
    before = inner_changes(state, frame, P)
    new_page(frame, db)
    assert inner_changes(state, frame, P) > before
    selected, prompt = await tell(frame, db, state, 22, relecture=CHOOSE)
    assert all(t in prompt for t in (TITLE, QUESTION, ASSESSMENT, "[21]"))
    assert not any(t in prompt for t in (TEXT, FIRST, SECOND, HOPE))
    b, = frame.works = selected.inner.aspirations
    assert b.inquiry and b.inquiry.local and b.inquiry.readings == ((21, 252),)
    assert (b.at, b.id, b.aim, b.attempts) == (a.at, a.id, a.aim, 2)
    assert not b.question and b.test_question == a.comparison.question
    assert Experiment().next_due(selected, frame, None) == frame.now
    calls, (data,) = await run(Experiment(), frame, db, selected, pair=RESULT, seq=23)
    assert [r.tools[0].name for r in calls] == ["review_reading"]
    assert all(t in calls[0].messages[0].content for t in (TEXT, HOPE, ASSESSMENT, QUESTION))
    assert data.inquiry == 22 and data.reading == 21 and not data.expectation
    after = apply(selected, db, frame, data, seq=24)
    latest, = after.inner.aspirations
    assert latest.attempts == 2 and latest.documents == ((14, 252),)
    assert latest.comparison.expectation == b.inquiry.expectation and not latest.inquiry
    assert not latest.comparison.searched
    assert Experiment().next_due(after, frame, None) is None
    assert not latest.active(a.at + a.aim.days * DAY)


@pytest.mark.parametrize("choice", [None, dict(lecture=8), dict(reprendre=13), dict(attente=""),
                                     dict(attente="Inès décidera."), dict(attente=TITLE), dict(lecture=True)])
async def test_no_choice_or_unjustified_choice_does_not_spend_a_slot_or_show_the_same_title_again(choice):
    frame, db, state = await paused()
    new_page(frame, db)
    selected, prompt = await tell(frame, db, state, 22, relecture=CHOOSE | choice if choice else None)
    a, = selected.inner.aspirations
    assert TITLE in prompt and a.offered == ((21, 252),)
    assert not a.inquiry and a.attempts == 1 and not list(opportunities(frame, a, 2))
    assert Experiment().next_due(selected, frame, None) is None
    new_page(frame, db, 26, 252)
    assert not list(opportunities(frame, a, 2))
    new_page(frame, db, 30, 600)
    assert [s.reading for s in opportunities(frame, a, 2)] == [30]


@pytest.mark.parametrize("stop", ["budget", "expired", "removed", "retraction", "invalid", "changed", "interrupt"])
async def test_a_local_choice_never_falls_back_to_another_experiment(stop):
    frame, db, state = await paused()
    new_page(frame, db)
    selected, _ = await tell(frame, db, state, 22, relecture=CHOOSE)
    frame.works = selected.inner.aspirations
    frame.env = NS(params_of=lambda *_: SelfParams(experiment_budget=1 if stop == "budget" else 4))
    if stop == "expired":
        frame.now += 30 * DAY
    elif stop == "removed":
        frame.views = ()
    elif stop == "retraction":
        selected = _sources_withdrawn(selected, event(mc.RETRACTED.draft(item=13), 23), None)
    elif stop == "changed":
        new_page(frame, db, 24, 444)
    calls, events = await run(Experiment(), frame, db, selected, pair=RESULT if stop == "interrupt" else {},
                              seq=25, withdraw=int(stop == "interrupt"))
    assert not events
    assert [r.tools[0].name for r in calls] == (["review_reading"] if stop in ("interrupt", "invalid") else [])
    frame.now += DAY
    assert Experiment().next_due(frame.reserved if calls else selected, frame, None) is None


async def test_a_quiet_new_moment_is_offered_with_its_source_and_reason_but_not_forced():
    frame, db, state = await paused()
    for seq in range(30, 36):
        remember(db, seq, "Un autre souvenir.", INES, at=state.inner.at - DAY, importance=0.9)
    remember(db, 40, MOMENT, INES, at=frame.now - HOUR, importance=0.1)
    assert 40 in {k.id for k in gather(frame, db, state, SelfParams(narrative_max_souvenirs=5), INES).told}
    for note in (None, idea(40, 14, question=NEXT), idea(13, 14, appui=SUPPORT, question=NEXT),
                 idea(40, 14, appui=MOMENT, question=NEXT), idea(40, 14, appui=ASSESSMENT, question=NEXT),
                 idea(40, 14, appui="Inès veut un cadran.", question=NEXT)):
        idle, _ = await tell(frame, db, state, 41, aspiration=note)
        assert idle.inner.aspirations == state.inner.aspirations
    revived, prompt = await tell(frame, db, state, 42,
                                 aspiration=idea(40, 14, appui=SUPPORT, question=NEXT, partage=SUPPORT))
    a, = frame.works = revived.inner.aspirations
    assert MOMENT in prompt and QUESTION in prompt and ASSESSMENT in prompt
    assert a.support and not a.opening and a.attempts == 0 and not a.paused and a.previous == (14,)
    frame.now = a.due
    calls, _ = await run(Experiment(), frame, db, revived, pair={}, seq=43)
    assert SUPPORT in calls[0].messages[0].content and MOMENT not in calls[0].messages[0].content
    for item in (13, 40):
        assert not _sources_withdrawn(revived, event(mc.RETRACTED.draft(item=item), 44), None).inner.aspirations


@pytest.mark.parametrize("route", ["reading", "intuition", "moment", "unrelated", "removed", "withdrawn", "budget", "cancel"])
def test_a_later_event_can_reach_the_workshop_without_requesting_another_search(tmp_path, route):
    who, moments, feeds, calls = "user_1", [], FakeFeeds(), []
    gid = 0
    busy, release = asyncio.Event(), asyncio.Event()

    async def answer(req):
        if req.tools and req.tools[0].name == "choose_activity":
            return engage(req)
        if req.role == "step" and req.meta.get("target") == goal_target(gid):
            if not any(m.role == "tool" for m in req.messages):
                return llm_call(req, ("rss_read", {"entry": "e1"}))
            return llm_call(req, ("report_step", dict(verdict="done", summary="Du temps sans aiguilles.",
                             evolution=dict(direction="settle", shareable=True))))
        if req.role != "narrative" or not req.tools or not moments:
            return LLMResponse("[SILENCE]")
        name = req.tools[0].name
        prompt = req.messages[0].content
        calls.append((name, prompt))
        if name == "make_pair":
            return response(name, {} if SUPPORT in prompt else PAIR)
        if name == "compare_pair":
            if len(moments) == 2:
                return response(name, REVIEW | dict(bilan="Une tasse vide suggère une présence."))
            return response(name, REVIEW)
        if name == "review_reading":
            if route in ("withdrawn", "budget"):
                busy.set()
                await release.wait()
            return response(name, RESULT)
        aims = mind.frame().get(c.ASPIRATIONS_FOR(who))
        story = dict(recit="Le temps me travaille.")
        if not aims and len(moments) == 1 and not gid:
            story["aspiration"] = idea(moments[0], question=QUESTION)
        elif route == "intuition" and len(moments) == 2 and len(aims) == 1:
            story["aspiration"] = idea(moments[-1], cap="Raconter une amitié en creux.", question=NEXT)
        elif route == "intuition" and len(aims) == 2 and all(v.paused for v in aims):
            story["aspiration"] = LINK | dict(relier=[v.id for v in aims], souvenirs=[], question="")
        elif aims and MOMENT in prompt and route == "moment":
            story["aspiration"] = idea(moments[-1], aims[0].id, question=NEXT, appui=SUPPORT)
        elif aims and TITLE in prompt and gid and not aims[0].inquiry:
            if route in ("removed", "cancel"):
                busy.set()
                await release.wait()
            reading = mind.store.latest([rss_c.READ.name], 1)[0].seq
            story["relecture"] = dict(reprendre=aims[0].id, lecture=reading, attente=HOPE)
            if route == "intuition":
                story["relecture"]["question"] = TRY
        return response(name, story)

    kernel, clock, _, _ = build(tmp_path, answer, start=at_paris(2026, 10, 6, 10), ports={"feeds": feeds})
    mind = kernel.mind

    async def lived(text):
        draft = mc.REMEMBERED.draft(text=Content.of(text), sensitivity=2, importance=0.1, heard_by=(who,),
                                    about=(who,), told_by=(who,))
        moments.extend((await mind.append([draft], emitter="memory", correlation="vécu", origin=Origin.GENESIS)).seqs)

    async def scenario():
        nonlocal gid
        await boot(kernel, DOC.model_copy(update={"interests": ("Les cadrans",)}))
        try:
            await kernel.set_params("goals", GoalsParams(seed_curiosity_from=1.0))
            await kernel.set_params("identity", IdentityParams(owners=(who,)))
            await kernel.set_params("self", SelfParams(narrative_min_souvenirs=1, narrative_every_us=HOUR))
            await lived("Le matin sentait la brioche.")
            assert await when(kernel, lambda _: mind.store.latest([c.COMPARED.name], 1), every=HOUR, limit=2 * DAY)
            await asyncio.sleep(3 * HOUR / US)
            a, = mind.frame().get(c.ASPIRATIONS_FOR(who))
            assert a.paused and not a.pending_review
            if route == "intuition":
                await lived("Il restait deux tasses vides à la terrasse.")
                assert await when(kernel, lambda _: len(mind.frame().get(c.ASPIRATIONS_FOR(who))) == 3,
                                  every=HOUR, limit=3 * DAY)
                a, *_ = mind.frame().get(c.ASPIRATIONS_FOR(who))
                assert a.inspiration and not a.test_question and not a.aim.sources
            await kernel.set_params("self", SelfParams(narrative_every_us=HOUR))
            if route in ("moment", "unrelated"):
                await lived(MOMENT if route == "moment" else "Mon pull a deux poches.")
                await asyncio.sleep(3 * HOUR / US)
                updated, = mind.frame().get(c.ASPIRATIONS_FOR(who))
                if route == "moment":
                    assert updated.previous == (a.id,) and not updated.paused and updated.support
                    await asyncio.sleep(DAY / US)
                    assert any(SUPPORT in p and MOMENT not in p for n, p in calls if n == "make_pair")
                else:
                    assert updated == a
                return

            feeds.publish(entry(1, TITLE, clock.now()), article=TEXT)
            feeds.handed.add("e1")
            opened = gc.GOAL_OPENED.draft(kind=gc.EXPLORATION, authority=gc.SELF, title=Content.of("Les cadrans"),
                                         bundles=("goals", "rss"), source="interest:Les cadrans", max_steps=3,
                                         sensitivity=0, desire=1.0, origin=gc.FROM_INTEREST)
            gid = (await mind.append([opened], emitter="goals", correlation="lecture", origin=Origin.GENESIS)).seqs[-1]
            if route in ("removed", "withdrawn", "budget", "cancel"):
                await asyncio.wait_for(busy.wait(), 6 * HOUR / US)
                if route in ("budget", "cancel"):
                    await kernel.set_params("self", SelfParams(experiment_budget=0))
                elif route == "removed":
                    await mind.append([c.PERSONA_REVISED.draft(persona=DOC.model_copy(update={"interests": ()}))],
                                      emitter="self", correlation="retrait", origin=Origin.GENESIS)
                else:
                    await mind.append([mc.RETRACTED.draft(item=moments[0])], emitter="memory",
                                      correlation="démenti", origin=Origin.GENESIS)
                release.set()
            await asyncio.sleep(5 * HOUR / US)
            assert not mind.store.latest([rt.PROCESS_FAILED.name], 1)
            assert len(mind.store.latest([rss_c.READ.name], 5)) == 1
            assert len(mind.store.latest([gc.GOAL_OPENED.name], 5)) == 1
            if route == "cancel":
                assert not mind.frame().get(c.ASPIRATIONS_FOR(who))[0].inquiry
            if route not in ("reading", "intuition"):
                assert not mind.store.latest([c.STUDIED.name], 1)
                return
            assert len(mind.store.latest([c.STUDIED.name], 5)) == 1
            assert any(TITLE in p and TEXT not in p and ASSESSMENT in p for n, p in calls if n == "record_story")
            assert [n for n, _ in calls].count("review_reading") == 1
            works = mind.frame().get(c.ASPIRATIONS_FOR(who))
            latest = works[0]
            assert latest.id == a.id and latest.attempts == len(latest.experiences) == a.attempts + 1
            refs = latest.private_refs()
            if route == "intuition":
                assert any(TRY in p and REASON in p and TEXT in p for n, p in calls if n == "review_reading")
                assert TRY in mind.store.content(refs).values() and not latest.opening
                assert not mind.store.latest([c.INQUIRED.name], 1)
                assert all(t not in e.data for e in mind.store.read() for t in (TRY, REASON, HOPE))
            assert HOPE in mind.store.content(refs).values()
            await mind.rebuild(["self", "goals", "memory"])
            assert mind.frame().get(c.ASPIRATIONS_FOR(who)) == works
            await kernel.forget(who)
            await mind.rebuild(["self", "memory"])
            assert not mind.frame().get(c.ASPIRATIONS_FOR(who)) and not any(mind.store.content(refs).values())
        finally:
            release.set()
            await kernel.stop()

    run_virtual(clock, scenario)
