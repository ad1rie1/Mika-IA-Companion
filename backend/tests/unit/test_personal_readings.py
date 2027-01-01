"""Une aspiration peut changer à la lumière d'une lecture, sans la republier (ADR 0428)."""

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
from mika.faculties.goals.faculty import GoalsParams
from mika.faculties.identity import IdentityParams
from mika.faculties.self import SelfParams
from mika.faculties.self.experiments import Experiment
from mika.faculties.self.studies import EXCERPT, TITLES, shelf
from mika.kernel.clock import DAY, HOUR, US
from mika.kernel.events import Content, Origin
from mika.ports.llm import LLMResponse
from mika.sim.clock import run_virtual
from mika.sim.outside import FakeFeeds
from mika.vocab.episodes import goal_target
from mika.vocab.interests import Exploration
from tests.fixtures.mika import DOC, at_paris, boot, build
from tests.fixtures.workshop import engage
from tests.unit.test_aspirations import advance, idea
from tests.unit.test_goals import when
from tests.unit.test_inner_story import tell
from tests.unit.test_personal_experiments import NEXT, PAIR, QUESTION, REVIEW, apply, response, run, start
from tests.unit.test_projects import llm_call
from tests.unit.test_self_story import DRAWING, INES
from tests.unit.test_senses import entry

TITLE = "Les cadrans solaires"
QUOTE = "la longueur des ombres"
TEXT = f"Dans les jardins, {QUOTE} change au fil des saisons."
HOPE = "Je m'attends à retrouver la régularité des horloges."
FINDING = "Je préfère peut-être les traces qui varient avec les saisons."
PLAN = dict(lecture=1, attente=HOPE)
ASSESSMENT = "La variation saisonnière me donne envie de changer ce que je mesure."
RESULT = dict(extrait=QUOTE, impression=FINDING, bilan=ASSESSMENT)


async def ready(**changes):
    frame, db, state = await start()
    frame.now += 2 * DAY
    step = Exploration(5, frame.now - DAY, "2026-10-04", "result", "settle", ((8, 151),))
    frame.views = (replace(DRAWING, latest=step),)
    data = mc.Reading(**(dict(source="rss:dessin", ref="article", depth="article", goal=5, document=151,
                             title=Content(ref="title"), excerpt=Content(ref="body")) | changes))
    db.texts.update(title=TITLE, body=TEXT)
    db.get_events = lambda ids: [NS(seq=8, type=rss_c.READ.name, data=data.model_dump_json())] if 8 in ids else []
    return frame, db, state


async def test_reading_is_a_choice_with_a_prior_expectation_and_no_second_discovery():
    frame, db, state = await ready()
    observation = "Ce passage évoque une suite de gestes brefs."
    review = RESULT | dict(suite=NEXT, delai=3, constat=observation)
    calls, (data,) = await run(Experiment(), frame, db, state, pair=PLAN, review=review)
    assert [r.tools[0].name for r in calls] == ["choose_experiment", "review_reading"]
    before, after = [req.messages[0].content for req in calls]
    assert TITLE in before and QUESTION in before and QUOTE not in before
    assert HOPE in after and TEXT in after and data.expectation.text == HOPE
    assert isinstance(data, c.Studied) and (data.reading, data.document, data.aspiration) == (8, 151, 14)
    assert data.author.call_id != data.voice.call_id and data.about == frame.works[0].about
    assert TEXT[slice(*data.passage)] == QUOTE and QUOTE not in data.model_dump_json()
    updated = apply(state, db, frame, data)
    b, = updated.inner.aspirations
    assert b.documents == ((14, 151),) and b.attempts == 1 and b.due == frame.now + 3 * DAY
    assert b.comparison.pending and not b.opening and not shelf(frame, db, b)
    frame.now += HOUR
    reviewed, prompt = await tell(frame, db, updated, 16)
    assert FINDING in prompt and NEXT in prompt and all(t not in prompt for t in (TITLE, QUOTE, HOPE))
    assert observation in prompt and "dans le passage lu" in prompt
    assert not reviewed.inner.aspirations[0].comparison.pending
    advance(frame, db, 17)
    revised, _ = await tell(frame, db, reviewed, 18, aspiration=idea(17, 14, question=NEXT, partage=FINDING))
    latest, = revised.inner.aspirations
    assert not latest.opening and latest.attempts == 0 and not shelf(frame, db, latest)


@pytest.mark.parametrize("plan", [{}, dict(lecture=0), dict(lecture=2, attente=HOPE),
                                  dict(lecture=1), PLAN | PAIR, dict(attente=HOPE), PLAN | dict(lecture=True)])
async def test_no_document_is_opened_on_abstention_or_ambiguous_choice(plan):
    frame, db, state = await ready()
    content = db.content

    def titles_only(refs):
        assert "body" not in refs
        return content(refs)

    db.content = titles_only
    calls, events = await run(Experiment(), frame, db, state, pair=plan)
    assert len(calls) == 1 and not events
    assert frame.reserved.inner.aspirations[0].attempts == 1


@pytest.mark.parametrize("invalid", [
    dict(asked_by=INES), dict(goal=0), dict(goal=None), dict(goal=6), dict(depth="headline"),
    dict(document=152), dict(excerpt=None), dict(ref=""), dict(title=Content(ref="title", level=2)),
])
async def test_only_attested_documents_from_her_own_public_work_are_candidates(invalid):
    frame, db, state = await ready(**invalid)
    assert not shelf(frame, db, frame.works[0])
    calls, (data,) = await run(Experiment(), frame, db, state)
    assert isinstance(data, c.Compared) and all(TITLE not in req.messages[0].content for req in calls)


async def test_one_prolific_interest_cannot_fill_the_whole_selection():
    frame, db, state = await ready()
    item, = frame.views
    readings = tuple((n, 150 + n) for n in range(1, TITLES + 1))
    other = replace(item.latest, goal=6, readings=((9, 159),))
    frame.views = (replace(item, latest=replace(item.latest, readings=readings)),
                   replace(item, key="cinema", latest=other))

    def event(seq):
        db.texts[f"t{seq}"] = f"Document {seq}"
        d = mc.Reading(source="rss:arts", ref=str(seq), depth="article", goal=6 if seq == 9 else 5,
                       document=150 + seq, title=Content(ref=f"t{seq}"), excerpt=Content(ref="body"))
        return NS(seq=seq, type=rss_c.READ.name, data=d.model_dump_json())

    db.get_events = lambda ids: [event(seq) for seq in sorted(ids)]
    books = shelf(frame, db, frame.works[0])
    assert len(books) == TITLES and [b.source.goal for b in books[:3]] == [5, 6, 5]


async def test_local_web_and_rss_copies_count_once_and_a_resting_interest_is_left_alone():
    frame, db, state = await ready()
    item, = frame.views
    aim, = frame.works
    frame.views = (replace(item, follow=0.0), replace(item, about=(INES,)))
    assert not shelf(frame, db, aim)
    article, = db.get_events([8])
    page = mc.Reading(source="mcp:web", ref="read:abc", title=Content(ref="title"),
                      excerpt=Content(ref="body"), depth="page", goal=5, document=151)
    db.get_events = lambda ids: [article, NS(seq=9, type=mcp_c.CONSULTED.name, data=page.model_dump_json())]
    frame.views = (replace(item, latest=replace(item.latest, readings=((8, 151), (9, 151)))),)
    book, = shelf(frame, db, aim)
    assert book.source.reading == 9
    calls, (pair,) = await run(Experiment(), frame, db, state, pair=PAIR, review=REVIEW)
    assert [r.tools[0].name for r in calls] == ["choose_experiment", "compare_pair"]
    assert isinstance(pair, c.Compared) and all(QUOTE not in req.messages[0].content for req in calls)
    assert TITLE not in calls[1].messages[0].content


@pytest.mark.parametrize("body,review", [
    (None, RESULT), (TEXT, RESULT | dict(extrait="Un texte inventé")),
    ("a" * 13, RESULT | dict(extrait="a" * 12)),
    ("a" * EXCERPT + QUOTE, RESULT), (TEXT * 2, RESULT), (TEXT, RESULT | dict(extrait=" " * 22)),
    (TEXT, RESULT | dict(impression=QUOTE)), (TEXT, RESULT | dict(suite=QUOTE)),
    (TEXT, RESULT | dict(impression=HOPE)), (TEXT, RESULT | dict(impression="", bilan="")),
    (TEXT, RESULT | dict(suite=NEXT, abandonner=True)),
])
async def test_a_missing_ambiguous_or_copied_passage_leaves_no_finding(body, review):
    frame, db, state = await ready()
    db.texts["body"] = body
    calls, events = await run(Experiment(), frame, db, state, pair=PLAN, review=review)
    assert not events and len(calls) == (2 if body else 1)


@pytest.mark.parametrize("interrupt", [1, 2])
async def test_the_same_aspiration_must_survive_both_calls(interrupt):
    frame, db, state = await ready()
    calls, events = await run(Experiment(), frame, db, state, pair=PLAN, review=RESULT, interrupt=interrupt)
    assert len(calls) == interrupt and not events


@pytest.mark.parametrize("withdraw", [1, 2])
async def test_a_withdrawal_survives_refresh_even_if_the_aspiration_still_looks_current(withdraw):
    frame, db, state = await ready()
    calls, events = await run(Experiment(), frame, db, state, pair=PLAN, review=RESULT, withdraw=withdraw)
    assert len(calls) == withdraw and not events


@pytest.mark.parametrize("drop", [True, False])
async def test_a_reading_can_be_the_last_attempt_or_end_the_whole_aspiration(drop):
    frame, db, state = await ready()
    _, (data,) = await run(Experiment(), frame, db, state, pair=PLAN, review=RESULT | dict(abandonner=drop))
    updated = apply(state, db, frame, data)
    assert bool(updated.inner.aspirations) is not drop
    if not drop:
        assert updated.inner.aspirations[0].comparison.pending
    assert Experiment().next_due(updated, frame, None) is None


@pytest.mark.parametrize("stop", ["", "choose_experiment", "review_reading"])
def test_from_a_real_reading_to_a_private_aspiration_then_replay_and_erasure(tmp_path, stop):
    """Le moteur et les outils sont réels. Le flux et les réponses sont fictifs."""
    feeds, who, topic = FakeFeeds(), "user_1", "Les cadrans"
    calls, moments = [], []
    busy, release = asyncio.Event(), asyncio.Event()
    gid = 0

    async def answer(req):
        if req.tools and req.tools[0].name == "choose_activity":
            return engage(req)
        if req.role == "step" and req.meta.get("target") == goal_target(gid):
            if not any(m.role == "tool" for m in req.messages):
                return llm_call(req, ("rss_read", {"entry": "e1"}))
            return llm_call(req, ("report_step", dict(verdict="done", summary="Le soleil dessine un rythme.",
                             evolution=dict(direction="settle", shareable=True))))
        if req.role != "narrative" or not req.tools or not moments:
            return LLMResponse("[SILENCE]")
        name = req.tools[0].name
        calls.append(name)
        if name == (stop or "review_reading"):
            busy.set()
            await release.wait()
        prompt = req.messages[0].content
        if name == "choose_experiment":
            assert TITLE in prompt and QUOTE not in prompt
            return response(name, PLAN)
        if name == "review_reading":
            assert HOPE in prompt and QUOTE in prompt
            return response(name, RESULT)
        if FINDING in prompt:
            assert HOPE not in prompt and QUOTE not in prompt
            return response(name, dict(recit="Mon regard sur le temps change."))
        return response(name, dict(recit="Je cherche encore.", aspiration=idea(moments[0], question=QUESTION)))

    kernel, clock, _, _ = build(tmp_path, answer, start=at_paris(2026, 10, 6, 10), ports={"feeds": feeds})
    mind = kernel.mind

    async def persona(*interests):
        doc = DOC.model_copy(update={"interests": interests})
        await mind.append([c.PERSONA_REVISED.draft(persona=doc)], emitter="self",
                          correlation="persona", origin=Origin.GENESIS)

    async def scenario():
        nonlocal gid
        await boot(kernel)
        try:
            await kernel.set_params("goals", GoalsParams(seed_curiosity_from=1.0))
            await kernel.set_params("identity", IdentityParams(owners=(who,)))
            await kernel.set_params("self", SelfParams(narrative_min_souvenirs=1, narrative_every_us=HOUR))
            await persona(topic)
            feeds.publish(entry(1, TITLE, clock.now()), article=TEXT)
            feeds.handed.add("e1")
            opened = gc.GOAL_OPENED.draft(kind=gc.EXPLORATION, authority=gc.SELF, title=Content.of(topic),
                bundles=("goals", "rss"), source=f"interest:{topic}", max_steps=3,
                sensitivity=0, desire=1.0, origin=gc.FROM_INTEREST)
            gid = (await mind.append([opened], emitter="goals", correlation="but", origin=Origin.GENESIS)).seqs[-1]
            assert await when(kernel, lambda _: mind.frame().get(gc.STATUS(gid)) == gc.ACHIEVED, limit=3 * HOUR)
            path = mind.frame().state("self").interests[topic].path
            (reading, document), = path[-1].readings
            feeds.articles.clear()
            feeds.entries.clear()
            draft = mc.REMEMBERED.draft(text=Content.of("Le matin sentait la brioche."), sensitivity=2,
                                        importance=0.8, heard_by=(who,), about=(who,), told_by=(who,))
            moments.extend((await mind.append([draft], emitter="memory", correlation="vécu",
                                              origin=Origin.GENESIS)).seqs)
            await asyncio.wait_for(busy.wait(), 2 * DAY / US)
            if stop:
                await persona()
            release.set()
            await asyncio.sleep(3 * HOUR / US)
            saved = mind.frame().state("self").inner
            assert not mind.store.latest([rt.PROCESS_FAILED.name], 1)
            assert calls.count("choose_experiment") == 1
            assert calls.count("review_reading") == int(stop != "choose_experiment")
            assert len(mind.store.latest([rss_c.READ.name], 5)) == 1
            if stop:
                assert not mind.store.latest([c.STUDIED.name], 1)
                return
            a, = saved.aspirations
            assert a.documents == ((a.id, document),) and a.comparison.reading == reading
            assert not a.comparison.pending and not a.opening and not a.question
            assert mind.frame().state("self").interests[topic].path == path
            refs = a.comparison.private_refs()
            assert set(mind.store.content(refs).values()) == {HOPE, QUESTION, FINDING, ASSESSMENT}
            assert mind.store.content([saved.text_ref])[saved.text_ref] == "Mon regard sur le temps change."
            assert all(t not in e.data for e in mind.store.read() for t in (QUESTION, QUOTE, HOPE, FINDING, ASSESSMENT))
            await mind.rebuild(["self", "memory"])
            assert mind.frame().state("self").inner == saved
            await kernel.forget(who)
            await mind.rebuild(["self", "memory"])
            assert not mind.frame().get(c.ASPIRATIONS_FOR(who))
            assert not any(mind.store.content(refs).values())
        finally:
            release.set()
            await kernel.stop()

    run_virtual(clock, scenario)


async def test_two_visual_answers_keep_their_layout_even_with_an_unused_expectation():
    frame, db, state = await ready()
    x = "      maison\n        │\n  parc──○──gare\n        │\n      rivière"
    y = x.replace("──gare", "   gare")
    calls, (data,) = await run(Experiment(), frame, db, state,
                               pair=dict(a=x, b=y, attente="Comment rendre une absence perceptible ?"),
                               review=REVIEW | dict(extrait_a="parc──○──gare", extrait_b="parc──○   gare"))
    assert [r.tools[0].name for r in calls] == ["choose_experiment", "compare_pair"]
    assert x in calls[1].messages[0].content and y in calls[1].messages[0].content
    assert (data.first.text, data.second.text) == (x, y)
    assert data.passages[0][0] == x.index("parc")


async def test_symbol_only_drawings_are_read_as_shown_but_indexed_in_the_original():
    x, y = "  │\n  ├───○\n  │", "  │\n  └───△\n  │"
    frame, db, state = await ready()
    calls, (data,) = await run(Experiment(), frame, db, state, pair=dict(a=x, b=y),
                               review=REVIEW | dict(extrait_a="│\n  ├—○", extrait_b="│\n  └—△"))
    assert "├—○" in calls[1].messages[0].content and "├───○" not in calls[1].messages[0].content
    assert x[slice(*data.passages[0])] == "│\n  ├───○"
    assert y[slice(*data.passages[1])] == "│\n  └───△"
    frame, db, state = await ready()
    calls, events = await run(Experiment(), frame, db, state, pair=dict(a=x, b=x.replace("───", "────")))
    assert len(calls) == 1 and not events
