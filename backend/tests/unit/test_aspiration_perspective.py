"""Une envie peut se préciser bien après son premier bilan, sans se donner elle-même raison (ADR 0449)."""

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
from tests.unit.test_aspiration_from_trial import ASK, CHOICE, REASON, WISH
from tests.unit.test_aspirations import advance, idea
from tests.unit.test_inner_story import tell, write
from tests.unit.test_personal_experiments import (
    ASSESSMENT,
    FINDING,
    FIRST,
    NEXT,
    PAIR,
    QUESTION,
    REVIEW,
    response,
    run,
)
from tests.unit.test_self_story import P
from tests.unit.test_work_memory import (
    BEFORE,
    FEELING,
    LATER,
    LIMIT,
    NOW,
    OBSERVATION,
    REVIEWED,
    pair_of_trials,
    reading,
)

KEEP = "Je voudrais préserver le plaisir que me donne une fin silencieuse."
LATE = CHOICE | dict(decouverte=19, extrait="préférer le silence", question="", delai=2)


async def after(budget=2, *, elapsed=2):
    frame, db, state = await pair_of_trials()
    state, _ = await tell(frame, db, state, 20)
    frame.works = state.inner.aspirations
    life = state.inner.life
    db.texts.update(then=BEFORE, now=NOW, wish=KEEP)
    view = c.SelfView(21, frame.now, "then", "now", "", "wish", life.moments[1:],
                      life.work[-1].lineage, life.anchors, tuple((w.id, w.method) for w in life.work), life.about)
    state = replace(state, inner=replace(state.inner, life=replace(life, view=view, through=19, at=frame.now)))
    assert not inner_changes(state, frame, P)
    advance(frame, db, 22, elapsed)
    frame.env = NS(tz_of=frame.env.tz_of, params_of=lambda *_: SelfParams(experiment_budget=budget))
    return frame, db, state


async def test_an_expired_direction_can_inspire_one_private_wish_without_a_budget():
    frame, db, state = await after(elapsed=100)
    frame.works = ()
    changed, prompt = await tell(frame, db, state, 23, aspiration=LATE)
    assert all(t in prompt for t in (KEEP, FINDING, FEELING, LIMIT, OBSERVATION, "decouverte=16", "decouverte=19"))
    assert not any(t in prompt for t in (FIRST, NEXT, ASSESSMENT, *LATER.values()))
    wish, = changed.inner.aspirations
    assert changed.inner.life.consulted == wish.aim.perspective == 21
    assert wish.inspiration.discovery == 19 and wish.inspiration.results == (16, 19)
    assert wish.roots == (14,) and wish.anchors == (13,) and not wish.aim.sources
    assert not wish.limit(12) and not wish.opening and not wish.question and not wish.experiences
    assert Experiment().next_due(changed, frame, None) is None
    blocked, _ = await tell(frame, db, state, 23, aspiration=LATE | dict(question=ASK))
    assert not blocked.inner.aspirations
    frame.works = (wish,)
    advance(frame, db, 24)
    later, prompt = await tell(frame, db, changed, 25, aspiration=idea(24, 23, cap=WISH, question=ASK))
    assert KEEP not in prompt and "decouverte=19" not in prompt
    revised, = later.inner.aspirations
    assert revised.previous == (23,) and revised.limit(2) == 2 and revised.inspiration == wish.inspiration
    gone = _sources_withdrawn(later, event(mc.RETRACTED.draft(item=13), 26), None)
    assert not gone.inner.aspirations and not gone.inner.life.view


@pytest.mark.parametrize("change", [None, dict(extrait=KEEP), dict(extrait=LIMIT), dict(extrait=NOW),
                                    dict(extrait=FINDING), dict(decouverte=21), dict(ceder=14),
                                    dict(question=ASK), dict(cap=FEELING), dict(appui=KEEP), dict(souvenirs=[22])])
async def test_abstention_or_invalid_evidence_never_spends_or_prompts_twice(change):
    frame, db, state = await after()
    later, prompt = await tell(frame, db, state, 23, aspiration=LATE | change if change else None)
    assert prompt.count(KEEP) == prompt.count(FEELING) == 1
    assert later.inner.life.consulted == 21 and later.inner.aspirations == frame.works
    advance(frame, db, 24)
    again, prompt = await tell(frame, db, later, 25, aspiration=LATE)
    assert KEEP not in prompt and "decouverte=19" not in prompt and again.inner.aspirations == frame.works


@pytest.mark.parametrize("missing", ["wish", "limit", "episode", "view", "lineage", "old_snapshot"])
async def test_unavailable_evidence_cannot_bring_the_wish_back(missing):
    frame, db, state = await after()
    life = state.inner.life
    if missing == "wish":
        del db.texts["wish"]
    if missing == "limit":
        del db.texts[life.work[-1].limitation]
    if missing == "episode":
        db.put(mc.RETRACTED.draft(item=13), 22, frame.now)
    if missing == "view":
        life = replace(life, view=None)
    if missing == "lineage":
        life = replace(life, view=replace(life.view, lineage=Lineage()))
    if missing == "old_snapshot":
        life = replace(life, work=tuple(replace(w, aspiration=0, roots=()) for w in life.work))
    later, prompt = await tell(frame, db, replace(state, inner=replace(state.inner, life=life)), 23, aspiration=LATE)
    assert not later.inner.life.consulted and KEEP not in prompt and not any(a.inspiration for a in later.inner.aspirations)


async def test_only_the_free_attempt_of_the_cited_current_version_can_pay():
    frame, db, state = await after(budget=3)
    blocked, _ = await tell(frame, db, state, 23, aspiration=CHOICE | dict(delai=2))
    assert blocked.inner.aspirations == frame.works
    chosen, prompt = await tell(frame, db, state, 23, aspiration=LATE | dict(question=ASK))
    child, old = frame.works = chosen.inner.aspirations
    assert (child.balance, old.balance) == (1, -1) and not independent((child, old))
    assert child.limit(3) == 1 and child.limit(0) == 0 and old.limit(3) == old.attempts == 2
    assert child.expires_at == old.expires_at and child.funded_question == child.question
    assert prompt.count(FEELING) == 1 and prompt.count(KEEP) == 1
    frame.now = child.due
    calls, _ = await run(Experiment(), frame, db, chosen, pair=PAIR, review=REVIEW, seq=24)
    assert [req.tools[0].name for req in calls] == ["make_pair", "compare_pair"]
    for req in calls:
        text = req.messages[0].content
        assert all(t in text for t in (WISH, REASON, ASK)) and all(t not in text for t in (KEEP, FEELING, LIMIT))


async def test_replay_checks_what_was_read_and_the_rights_of_all_sources():
    frame, db, state = await after(budget=3)
    reply = response("record_story", dict(recit="Un jour ordinaire.", aspiration=LATE | dict(question=ASK)))
    _, (draft,) = await write(reply, frame=frame, db=db, state=state)
    data = draft.data.model_copy(update=dict(aim=Content(ref="a"), question=Content(ref="q"), support=Content(ref="s")))
    assert data.view_seen == data.aspiration.perspective == 21 and LATE["extrait"] not in data.model_dump_json()

    def replay(life=state.inner.life, **changes):
        before = replace(state, inner=replace(state.inner, life=life))
        return continued(before, NS(data=data.model_copy(update=changes), at=frame.now, seq=23))

    assert len(replay()) == 2
    assert not replay(keeper="autre", about=(*data.about, "autre"), question=None)
    for changes in (dict(about=()), dict(lineage=Lineage()), dict(view_seen=0), dict(comparisons_seen=()),
                    dict(aspiration=data.aspiration.model_copy(update=dict(perspective=8)))):
        assert replay(**changes) == frame.works
    life = state.inner.life
    for changes in (dict(view=None), dict(consulted=21), dict(work=life.work[:1]), dict(work=life.work[1:]), dict(moments=())):
        assert replay(replace(life, **changes)) == frame.works


@pytest.mark.parametrize("interrupt", ["", "retrait", "budget", "abstention"])
def test_a_month_on_the_scheduler_including_a_change_while_she_is_thinking(tmp_path, interrupt):
    who, moments = "user_1", []
    calls, offers = [], []
    begun, release = asyncio.Event(), asyncio.Event()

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
            return response(name, REVIEW | dict(suite=NEXT, delai=21) if calls.count(name) == 1 else REVIEWED)
        if name == "record_self_view":
            return response(name, dict(parcours=reading() | dict(a_garder=KEEP)))
        if calls.count("record_story") == 1:
            return response(name, dict(recit="Un premier pas.", aspiration=idea(moments[0], question=QUESTION)))
        text = req.messages[0].content
        if KEEP in text:
            offers.append(text)
            begun.set()
            await release.wait()
            selected = int(re.findall(r"decouverte=(\d+)", text)[-1])
            return response(name, dict(recit="J’ai encore des doutes.", aspiration=LATE | dict(decouverte=selected)))
        return response(name, dict(recit="Je cherche encore."))

    kernel, clock, _, _ = build(tmp_path, answer, start=at_paris(2026, 10, 6, 10))
    mind = kernel.mind

    async def remember(text):
        draft = mc.REMEMBERED.draft(text=Content.of(text), sensitivity=2, importance=0.8,
                                    heard_by=(who,), about=(who,), told_by=(who,))
        change = await mind.append([draft], emitter="memory", correlation="vécu", origin=Origin.GENESIS)
        moments.extend(change.seqs)

    async def scenario():
        await boot(kernel)
        try:
            await kernel.set_params("identity", IdentityParams(owners=(who,)))
            settings = SelfParams(narrative_min_souvenirs=1, narrative_every_us=HOUR)
            await kernel.set_params("self", settings)
            await remember("Le matin sentait la brioche.")
            await asyncio.sleep(90)
            for days in (1, 21, 2):
                clock.advance_to(clock.now() + days * DAY)
                await asyncio.sleep(180)
            view = mind.frame().get(c.SELF_VIEW(who))
            assert view and view.wish and not offers and calls.count("compare_pair") == 2, calls
            await remember("La rue est ouverte.")
            clock.advance_to(clock.now() + DAY)
            await asyncio.sleep(180)
            assert begun.is_set() and len(offers) == 1, (str(calls), mind.frame().state("self").inner.life)
            if interrupt == "retrait":
                await mind.append([mc.RETRACTED.draft(item=moments[0])], emitter="memory",
                                  correlation="démenti", origin=Origin.GENESIS)
            if interrupt == "budget":
                await kernel.set_params("self", settings.model_copy(update=dict(experiment_budget=1)))
            if interrupt == "abstention":
                original = mind.decode(mind.store.latest([c.LOOKED_BACK.name], 1)[0]).data
                draft = c.LOOKED_BACK.draft(keeper=who, through=moments[-1], citations=(),
                                            lineage=original.lineage, past=None, present=None, influence=None,
                                            wish=None, voice=original.voice)
                await mind.append([draft], emitter="self", correlation="relecture", origin=Origin.GENESIS)
            release.set()
            await asyncio.sleep(120)
            frame = mind.frame()
            state = frame.state("self")
            works = frame.get(c.ASPIRATIONS_FOR(who))
            if interrupt:
                assert len(offers) == 1
                assert not any(w.inspiration for w in works) and not state.inner.life.consulted
                return
            child, parent = works
            assert view.revision == child.aim.perspective == state.inner.life.consulted
            assert child.inspiration.results == tuple(i for i, _ in view.citations)
            assert not child.limit(2) and not parent.balance
            points = []
            blocks = evolution(state, frame, InspectContext(store=mind.store, ports={}), points)
            assert f"Relecture nº {view.revision}" in repr(blocks) and "Aspiration née avec le recul" in repr(points)
            assert FIRST not in repr(blocks) and "Souhait relu avant de choisir" in repr(blocks)
            await mind.rebuild(["self", "memory"])
            assert mind.frame().state("self").inner == state.inner
            await kernel.forget(who)
            await mind.rebuild(["self", "memory"])
            assert not mind.frame().state("self").inner.aspirations
            assert not any(mind.store.content([child.ref, child.inspiration.reason, view.wish]).values())
        finally:
            release.set()
            await kernel.stop()

    run_virtual(clock, scenario)


async def test_sleeping_work_keeps_its_observation_and_limit_once_and_cannot_lend():
    frame, db, state = await after(budget=3, elapsed=30)
    assert frame.works[0].expires_at <= frame.now < frame.works[0].rest_until
    frame.works = ()
    later, prompt = await tell(frame, db, state, 23, aspiration=LATE | dict(question=ASK))
    assert all(prompt.count(t) == 1 for t in (KEEP, FINDING, OBSERVATION, LIMIT, FEELING))
    assert not later.inner.aspirations and not later.inner.resting[0].balance


async def test_a_full_workshop_can_question_the_wish_without_displacing_a_direction():
    frame, db, state = await after()
    parent, = frame.works
    frame.works = (parent, replace(parent, id=8), replace(parent, id=9))
    full = replace(state, inner=replace(state.inner, aspirations=frame.works))
    after_choice, prompt = await tell(frame, db, full, 23, aspiration=LATE)
    assert KEEP in prompt and "decouverte=19" not in prompt
    assert after_choice.inner.aspirations == frame.works


async def test_a_view_with_a_second_root_keeps_its_sources_and_documents_after_the_work_has_expired():
    frame, db, state = await after(elapsed=100)
    frame.works = ()
    life = state.inner.life
    first, last = life.work
    first = replace(first, roots=(11,), aspiration=11, documents=(151,))
    last = replace(last, documents=(152,))
    before = replace(state, inner=replace(state.inner, life=replace(life, work=(first, last))))
    later, _ = await tell(frame, db, before, 23, aspiration=LATE)
    child, = later.inner.aspirations
    assert child.roots == (11, 14) and child.known_documents == {151, 152}
    assert child.inspiration.parents == (11, 14)
