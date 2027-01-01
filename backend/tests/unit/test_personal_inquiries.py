"""Une aspiration peut orienter une vraie séance de lecture sans lui donner accès au texte privé (ADR 0429)."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mika.contracts import goals as gc
from mika.contracts import mcp as mcp_c
from mika.contracts import memory as mc
from mika.contracts import rss as rss_c
from mika.contracts import runtime as rt
from mika.contracts import self_ as c
from mika.contracts import web as web_c
from mika.faculties.goals import GoalsParams, GoalsState
from mika.faculties.goals.tend import Seed, _topics
from mika.faculties.identity import IdentityParams
from mika.faculties.self import SelfParams, inquiries
from mika.faculties.self.experiments import Experiment, started, study
from mika.kernel.clock import DAY, HOUR, US
from mika.kernel.events import Content, Origin, VoiceProvenance
from mika.kernel.state import FrozenDict
from mika.plugins.web import WebParams
from mika.ports.llm import LLMResponse
from mika.ports.mcp import CallResult
from mika.sim.clock import run_virtual
from mika.sim.outside import FakeFeeds
from tests.fixtures.mika import DOC, at_paris, boot, build
from tests.fixtures.workshop import engage
from tests.unit.test_aspirations import AIM, SKETCH, idea
from tests.unit.test_goals import events, when
from tests.unit.test_interests import event, persona
from tests.unit.test_personal_experiments import FIRST, PAIR, QUESTION, REVIEW, SECOND, response, run
from tests.unit.test_personal_readings import ASSESSMENT, FINDING, HOPE, QUOTE, RESULT, TEXT, ready
from tests.unit.test_projects import llm_call
from tests.unit.test_senses import entry
from tests.unit.test_web_pdf_pieces import WebPort, web_read

TOPIC = "Les cadrans solaires"
URL = "https://example.org/cadrans"
PLAN = dict(recherche=1, attente=HOPE, patience=3)


class Library(WebPort):
    def __init__(self):
        super().__init__()
        self.tools.insert(0, replace(web_read(), remote="search", name="mcp_web_search",
                           schema={"type": "object", "properties": {"query": {"type": "string"}}}))

    def statuses(self):
        return []

    async def call(self, server, remote, args, *, timeout_s=None):
        self.calls.append((server, remote, dict(args)))
        return CallResult(True, URL if remote == "search" else TEXT)


@pytest.mark.parametrize("stop", ["", "rss", "search", "review", "refused", "disabled", "removed", "links",
                                  "budget", "unrelated", "redirect"])
def test_the_private_reason_never_reaches_a_real_step_and_only_its_new_reading_returns(tmp_path, stop):
    port, who, moments = Library(), "user_1", []
    feeds = FakeFeeds() if stop == "rss" else None
    calls, steps = [], []
    redirect = stop == "redirect"
    budget = 2 if redirect else 1
    limit = "Comparer des phrases ne me montre pas comment une ombre varie, il me faut une observation."
    follow = "Comment la longueur d’une ombre change-t-elle au fil des saisons ?"
    busy, release = asyncio.Event(), asyncio.Event()

    async def answer(req):
        if req.tools and req.tools[0].name == "choose_activity":
            return engage(req)
        if req.role == "step":
            steps.append(req)
            if feeds:
                if not any(m.role == "tool" for m in req.messages):
                    return llm_call(req, ("rss_read", {"entry": "e1"}))
            elif not port.calls:
                if stop in ("search", "disabled", "removed", "budget"):
                    busy.set()
                    await release.wait()
                return llm_call(req, ("mcp_web_search", {"query": TOPIC}))
            if len(port.calls) == 1 and stop != "links":
                return llm_call(req, ("mcp_web_read", {"url": URL}))
            return llm_call(req, ("report_step", dict(verdict="done", summary="Le soleil dessine un rythme.",
                             evolution=dict(direction="settle", shareable=stop != "refused"))))
        if req.role != "narrative" or not req.tools or not moments:
            return LLMResponse("[SILENCE]")
        name = req.tools[0].name
        prompt = req.messages[0].content
        calls.append((name, prompt))
        if name == "choose_experiment":
            if redirect and limit not in prompt:
                return response(name, PAIR)
            return response(name, PLAN)
        if name == "compare_pair":
            return response(name, REVIEW | dict(impression="", bilan=limit, suite=follow))
        if name == "review_reading":
            if stop == "review":
                busy.set()
                await release.wait()
            return response(name, RESULT)
        if FINDING in prompt or limit in prompt:
            return response(name, dict(recit="Mon regard sur le temps change."))
        return response(name, dict(recit="Je cherche encore.", aspiration=idea(moments[0], question=QUESTION)))

    ports = {"feeds": feeds} if feeds else {"mcp": port}
    kernel, clock, _, _ = build(tmp_path, answer, start=at_paris(2026, 10, 6, 10), ports=ports)
    mind = kernel.mind

    async def scenario():
        await boot(kernel, DOC.model_copy(update={"interests": (TOPIC,)}))
        try:
            await kernel.set_params("goals", GoalsParams(seed_curiosity_from=1.0, musings_per_day=1))
            await kernel.set_params("identity", IdentityParams(owners=(who,)))
            await kernel.set_params("self", SelfParams(narrative_min_souvenirs=1, narrative_every_us=HOUR,
                                                        experiment_budget=budget))
            if feeds:
                await kernel.set_params("web", WebParams(enabled=False))
                feeds.publish(entry(1, TOPIC, clock.now()), article=TEXT)
                feeds.handed.add("e1")
                notice = rss_c.NOTICED.draft(source="rss", kind="entry", summary=Content.of(TOPIC), pertinence=0.1,
                                            entry="e1", feed="Le Journal")
                await mind.append([notice], emitter="rss", correlation="titre", origin=Origin.GENESIS)
            draft = mc.REMEMBERED.draft(text=Content.of("Le matin sentait la brioche."), sensitivity=2,
                                        importance=0.8, heard_by=(who,), about=(who,), told_by=(who,))
            moments.extend((await mind.append([draft], emitter="memory", correlation="vécu",
                                              origin=Origin.GENESIS)).seqs)
            assert await when(kernel, lambda _: mind.frame().get(c.REQUESTED_TOPICS), every=HOUR, limit=3 * DAY)
            a, = mind.frame().get(c.ASPIRATIONS_FOR(who))
            assert a.inquiry and not a.inquiry.goal and not steps and not port.calls
            assert a.attempts == budget and mind.frame().get(c.REQUESTED_TOPICS) == (a.inquiry.topic,)
            if stop == "unrelated":
                # Seule une source de cette aspiration doit pouvoir annuler l'attente entre deux séances.
                unrelated = mc.REMEMBERED.draft(text=Content.of("Le train était en avance."), sensitivity=1,
                                                importance=0.1, heard_by=(who,), about=(who,), told_by=(who,))
                other, = (await mind.append([unrelated], emitter="memory", correlation="autre",
                                            origin=Origin.GENESIS)).seqs
                await mind.append([mc.RETRACTED.draft(item=other)], emitter="memory", correlation="correction",
                                  origin=Origin.GENESIS)
                assert mind.frame().get(c.REQUESTED_TOPICS) == (a.inquiry.topic,)
            await mind.rebuild(["self", "goals"])
            assert mind.frame().get(c.ASPIRATIONS_FOR(who)) == (a,)
            await kernel.set_params("goals", GoalsParams(seed_curiosity_from=0.0, musings_per_day=1))
            interrupted = stop in ("search", "disabled", "removed", "budget")
            if interrupted or stop == "review":
                await asyncio.wait_for(busy.wait(), DAY / US)
                assert mind.frame().get(c.AWAITED_READINGS) or stop == "review"
                if stop == "disabled":
                    await kernel.set_params("web", WebParams(enabled=False))
                elif stop == "removed":
                    doc = DOC.model_copy(update={"interests": ()})
                    await mind.append([c.PERSONA_REVISED.draft(persona=doc)], emitter="self",
                                      correlation="retrait", origin=Origin.GENESIS)
                elif stop == "budget":
                    await kernel.set_params("self", SelfParams(experiment_budget=0))
                else:
                    await mind.append([mc.RETRACTED.draft(item=moments[0])], emitter="memory", correlation="démenti",
                                      origin=Origin.GENESIS)
                release.set()
            await asyncio.sleep(6 * HOUR / US)
            assert not mind.store.latest([rt.PROCESS_FAILED.name], 1)
            if interrupted or feeds:
                assert not port.calls
            elif stop == "links":
                assert port.calls == [("web", "search", {"query": TOPIC})]
            else:
                assert port.calls == [("web", "search", {"query": TOPIC}), ("web", "read", {"url": URL})]
            assert all(t not in repr(steps) for t in (QUESTION, AIM, SKETCH, HOPE, FINDING, ASSESSMENT,
                                                         FIRST, SECOND, limit, follow))
            assert all(not {"start_project", "remember"} & {t.name for t in req.tools} for req in steps)
            saved = mind.frame().state("self").inner
            journal = events(kernel)
            opened, = [e for e in journal if e.type == gc.GOAL_OPENED]
            assert opened.data.bundles == ("goals", "rss" if feeds else "mcp.web") and not opened.data.details
            assert not mind.frame().get(c.REQUESTED_TOPICS)
            assert not mind.frame().get(gc.PROJECT_STEP(opened.seq))
            assert not mind.frame().state("goals").goals[opened.seq].shareable
            if interrupted:
                assert mind.frame().get(gc.STATUS(opened.seq)) == gc.CANCELLED
            if stop and stop not in ("unrelated", "rss", "redirect"):
                assert not mind.store.latest([c.STUDIED.name], 1)
                assert [n for n, _ in calls].count("review_reading") == int(stop == "review")
                return
            studied, = [e for e in journal if e.type == c.STUDIED]
            consulted = rss_c.READ if feeds else mcp_c.CONSULTED
            reading, = [e for e in journal if e.type == consulted and e.data.document]
            assert a.inquiry.id == studied.data.inquiry < opened.seq == reading.data.goal
            assert reading.seq == studied.data.reading < studied.data.attempt
            assert not studied.data.expectation and studied.data.author == a.inquiry.voice
            choices = [p for n, p in calls if n == "choose_experiment"]
            assert len(choices) == budget
            before = choices[-1]
            after, = [p for n, p in calls if n == "review_reading"]
            if redirect:
                assert limit not in choices[0]
                for text in (before, after):
                    assert limit in text and follow in text
                assert FIRST in before and SECOND in before
                assert FIRST not in after and SECOND not in after
            assert TOPIC in before and QUOTE not in before and HOPE in after and TEXT in after
            assert any(FINDING in p and QUOTE not in p and HOPE not in p for n, p in calls if n == "record_story")
            latest, = saved.aspirations
            assert latest.attempts == len(latest.experiences) == budget and not latest.inquiry and not latest.pending_review
            assert latest.documents == ((a.id, reading.data.document),)
            question = follow if redirect else QUESTION
            assert set(mind.store.content(latest.comparison.private_refs()).values()) == {
                HOPE, question, FINDING, ASSESSMENT}
            refs = latest.private_refs()
            if redirect:
                assert {QUESTION, FIRST, SECOND, limit, follow} <= set(mind.store.content(refs).values())
                assert not latest.experiences[0].finding
            await mind.rebuild(["self", "memory", "goals"])
            assert mind.frame().state("self").inner == saved
            await kernel.forget(who)
            await mind.rebuild(["self", "memory", "goals"])
            assert not mind.frame().get(c.ASPIRATIONS_FOR(who)) and not any(mind.store.content(refs).values())
        finally:
            release.set()
            await kernel.stop()

    run_virtual(clock, scenario)


async def test_only_topics_already_available_to_the_curiosity_draw_can_be_selected():
    frame, db, _ = await ready()
    base, = frame.views
    free = replace(base, key=TOPIC, line=TOPIC, born_seq=123, latest=None)
    other = replace(free, key="autre", line="Un autre thème")
    frame.views = (other, free, replace(free, key="repos", follow=0.0),
                   replace(free, key="confidence", about=("user_1",)))
    g = GoalsState(explored=FrozenDict({other.source: frame.now - HOUR}))
    p = GoalsParams()
    cx = NS(now=frame.now, facts=frame, params=p)
    get = frame.get
    flags = {web_c.AVAILABLE: False, rss_c.HEADLINES: ()}

    def resolve(key):
        if key == gc.RESEARCH_TOPICS:
            return _topics(g, cx)
        return flags[key] if key in flags else get(key)

    frame.get = resolve
    assert not _topics(g, cx)
    flags[web_c.AVAILABLE] = True
    assert _topics(g, cx) == (free,)
    assert not _topics(g, NS(now=frame.now, facts=frame, params=GoalsParams(musings_per_day=0)))
    assert not inquiries.topics(frame, {"store": db, "mcp": WebPort()})  # lire sans savoir chercher
    port = Library()
    selected, = inquiries.topics(frame, {"store": db, "mcp": port})
    assert selected.key == free.topic and TOPIC in selected.title
    assert Seed()._interest(GoalsState(), frame, p, (selected.key,)) == free
    # Si seule la demande est au repos, le tirage ordinaire reste libre.
    assert Seed()._interest(g, frame, p, (other.topic,)) == Seed()._interest(g, frame, p) != other
    flags.update({web_c.AVAILABLE: False, rss_c.HEADLINES: ("e1",)})
    assert inquiries.topics(frame, {"store": db, "feeds": object()}) == (selected,)
    assert not port.calls


@pytest.mark.parametrize("change", [dict(query=QUESTION), dict(recherche=2), dict(lecture=1), dict(a=SKETCH),
                                    dict(reprendre=1),
                                    dict(attente="  "), dict(patience=0), dict(patience=91)])
async def test_a_request_needs_one_existing_topic_and_a_private_expectation(monkeypatch, change):
    frame, db, state = await ready()
    monkeypatch.setattr(inquiries, "topics", lambda frame, ports: (inquiries.Topic(123, TOPIC),))
    calls, results = await run(Experiment(), frame, db, state, pair=PLAN | change)
    assert [r.tools[0].name for r in calls] == ["choose_experiment"]
    assert not results


async def waiting_for_reading():
    frame, db, state = await ready()
    a, = state.inner.aspirations
    item = persona(TOPIC).interests[TOPIC]
    base, = frame.views
    view = replace(base, key=item.key, line=item.line, born_seq=item.born_seq, latest=None)
    frame.views = (view,)
    voice = VoiceProvenance(call_id="atelier", role="narrative", model="essai", persona_hash="v")
    state = replace(state, interests=state.interests.set(item.key, item))
    state = started(state, event(c.EXPERIMENT_STARTED, frame.now, 15, aspiration=a.id, question_ref=a.question), None)
    d = event(c.INQUIRED, frame.now, 16, aspiration=a.id, question_ref=a.question, attempt=15, voice=voice,
              topic=view.topic, expectation=Content(ref="16.expectation"), days=2, about=a.about)
    state = inquiries.inquired(state, d, None)
    assert inquiries.inquired(state, d, None) == state
    return frame, state, a, db


def book_goal(frame, **changes):
    return event(gc.GOAL_OPENED, frame.now, 17, **(dict(kind=gc.EXPLORATION, authority=gc.SELF,
                 title=Content(ref="17.title"), source=f"interest:{TOPIC}", sensitivity=0,
                 origin=gc.FROM_INTEREST, reading_only=True, bundles=("goals", "rss")) | changes))


def book_result(frame, **changes):
    return event(gc.GOAL_CLOSED, frame.now, 20, **(dict(kind=gc.EXPLORATION, authority=gc.SELF, goal=17,
                 title=Content(ref="20.title"), source=f"interest:{TOPIC}", sensitivity=0,
                 origin=gc.FROM_INTEREST, status=gc.ACHIEVED, readings=((18, 123),),
                 result=Content(ref="20.result")) | changes))


@pytest.mark.parametrize("changes", [dict(reading_only=False), dict(musing=True), dict(about=("user_1",)),
                                     dict(source="interest:autre"), dict(authority=gc.USER), dict(sensitivity=2),
                                     dict(bundles=("goals", "memory", "rss")), dict(bundles=("goals",))])
async def test_an_ordinary_or_more_powerful_session_cannot_claim_an_expectation(changes):
    frame, state, _, _ = await waiting_for_reading()
    assert inquiries.opened(state, book_goal(frame, **changes), None) == state


@pytest.mark.parametrize("changes", [dict(readings=()), dict(readings=((14, 123),)), dict(direction="pause"),
                                     dict(about=("user_1",)), dict(source="autre"), dict(status=gc.STUCK),
                                     dict(readings=((21, 123),)), dict(readings=None), dict(sensitivity=2)])
async def test_a_failed_or_ineligible_result_ends_the_wait_without_a_finding(changes):
    frame, state, _, _ = await waiting_for_reading()
    opened = inquiries.opened(state, book_goal(frame), None)
    assert opened.inner.aspirations[0].inquiry.goal == 17
    assert inquiries.returned(opened, book_result(frame, goal=12), None) == opened
    after = inquiries.returned(opened, book_result(frame, **changes), None)
    a, = after.inner.aspirations
    assert not a.inquiry and not a.comparison and a.attempts == 1
    assert inquiries.returned(after, book_result(frame), None) == after


async def test_deadline_replacement_and_replay_cannot_revive_a_request_or_repeat_the_second_call():
    frame, state, aim, _ = await waiting_for_reading()
    a, = state.inner.aspirations
    assert Experiment().next_due(state, frame, None) == a.inquiry.until
    assert inquiries.current(frame, a.inquiry)
    view, = frame.views
    frame.views = (replace(view, born_seq=view.born_seq + 1),)
    assert not inquiries.current(frame, a.inquiry)
    frame.views = (view,)
    opened = inquiries.opened(state, book_goal(frame), None)
    result = inquiries.returned(opened, book_result(frame), None)
    assert Experiment().next_due(result, frame, None) == frame.now
    resume = event(c.EXPERIMENT_STARTED, frame.now, 21, aspiration=aim.id, question_ref=aim.question, resume=16)
    resumed = started(result, resume, None)
    assert resumed.inner.aspirations[0].attempts == 1 and resumed.inner.aspirations[0].inquiry.reviewing
    assert started(resumed, resume, None) == resumed
    assert Experiment().next_due(resumed, frame, None) == frame.now + DAY
    frame.now += 2 * DAY
    assert inquiries.opened(state, book_goal(frame), None) == state
    assert not inquiries.returned(opened, book_result(frame), None).inner.aspirations[0].inquiry
    assert started(result, resume, None) == resumed  # le rejeu utilise la date de l'événement
    assert started(result, NS(data=resume.data, at=frame.now, seq=22), None) == result


async def test_a_previously_seen_document_is_excluded_and_the_excerpt_must_identify_one_article():
    from mika.faculties.self.studies import Book, Source
    from mika.vocab.interests import Exploration

    frame, state, _, db = await waiting_for_reading()
    item = state.interests[TOPIC]
    past = Exploration(5, frame.now - DAY, "2026-10-04", "result", "settle", ((8, 123),))
    state = replace(state, interests=state.interests.set(TOPIC, replace(item, path=(past,))))
    opened = inquiries.opened(state, book_goal(frame), None)
    after = inquiries.returned(opened, book_result(frame, readings=((18, 123), (19, 456))), None)
    assert after.inner.aspirations[0].inquiry.readings == ((19, 456),)
    books = (Book(Source(17, 18, 123), "a", "body"), Book(Source(17, 19, 456), "b", "second"))

    async def call(req):
        return response("review_reading", RESULT)

    db.texts["second"] = TEXT
    ctx = NS(llm=NS(call=call), frame=frame, run_id="essai")
    assert not await study(ctx, [], books, db, Content.of(HOPE), 16)
    db.texts["body"] = "D’autres observations."
    _, _, proof = await study(ctx, [], books, db, Content.of(HOPE), 16)
    assert proof["reading"] == 19 and proof["document"] == 456 and proof["inquiry"] == 16
