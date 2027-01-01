"""De ses curiosités à son propre travail, sans conversation ni souvenir fabriqué (ADR 0450)."""

from __future__ import annotations

import asyncio
import re
from dataclasses import replace

import pytest

from mika.contracts import goals as gc
from mika.contracts import projects as pc
from mika.contracts import rss as rss_c
from mika.contracts import runtime as rt
from mika.contracts import self_ as c
from mika.faculties.goals.faculty import GoalsParams
from mika.faculties.identity import IdentityParams
from mika.faculties.self import SelfParams, autobiography, recollection
from mika.faculties.self.interests import _explored
from mika.faculties.self.narrative import story_ref
from mika.kernel.clock import DAY, HOUR, US
from mika.kernel.events import Content, Origin
from mika.ports.llm import LLMResponse
from mika.sim.clock import run_virtual
from mika.sim.outside import FakeFeeds
from tests.fixtures.atelier import Atelier
from tests.fixtures.mika import DOC, at_paris, boot, build
from tests.fixtures.workshop import engage
from tests.unit.test_inner_story import ROOM, private
from tests.unit.test_interests import cx, event, persona
from tests.unit.test_personal_experiments import FINDING, PAIR, QUESTION, REVIEW, response
from tests.unit.test_personal_readings import QUOTE, TEXT, TITLE
from tests.unit.test_projects import llm_call
from tests.unit.test_senses import entry

TOPIC = "Les cadrans"
REPORT = "La course du soleil rend visible le temps qui passe."
AIM = "Écrire des instants à travers les choses qu’on laisse derrière soi."
REASON = "Les petites traces me touchent, je voudrais comprendre pourquoi."
WHO = "user_1"


@pytest.mark.parametrize("case", ["reading", "project", "decline", "wrong", "removed", "archived", "followup"])
def test_from_her_own_work_without_a_conversation(tmp_path, case):
    feeds, calls = FakeFeeds(), []
    busy, release = asyncio.Event(), asyncio.Event()
    project = case in ("project", "archived")
    trial = case == "followup"
    objective = "Comparer deux tracés simulés et mesurer leur écart"
    assessment = "Le dessin fait ressortir les variations les plus discrètes."

    async def answer(req):
        if req.tools and req.tools[0].name == "choose_activity":
            return engage(req)
        used = any(m.role == "tool" for m in req.messages)
        if req.role == "step":
            if trial and "choose_experiment" in calls and not used:
                assert objective in repr(req.messages)
                assert all(t not in repr(req.messages) for t in (AIM, REASON, REPORT))
                return llm_call(req, ("start_project", dict(title="Tracé", objectives=[objective])))
            if project and not used:
                return llm_call(req, ("start_project", dict(title="Tracé du soleil",
                                 objectives=["Tracer les ombres d’un cadran"])))
            if not used:
                return llm_call(req, ("rss_read", {"entry": "e1"}))
            return llm_call(req, ("report_step", dict(verdict="done", summary=REPORT,
                             evolution=dict(direction="settle", shareable=True))))
        if req.role == "project":
            if not used:
                return llm_call(req, ("ws_write", dict(path="trace.txt", content="Hiver    *\nÉté  *\n")))
            summary = "La longueur du trait change avec la saison." if trial else REPORT
            return llm_call(req, ("report_run", dict(verdict="done", summary=summary)))
        if req.role != "narrative" or not req.tools:
            return LLMResponse("[SILENCE]")
        name, prompt = req.tools[0].name, req.messages[0].content
        if name == "choose_experiment" and trial:
            calls.append(name)
            return response(name, dict(projet=1, objectif=objective, patience=8,
                                       attente="J’espère découvrir ce que je remarque en premier."))
        if name == "review_project":
            calls.append(name)
            return response(name, dict(extrait="trait change avec la saison", impression="", bilan=assessment,
                                       constat="Les deux traits sont différents."))
        if name in ("make_pair", "choose_experiment", "compare_pair"):
            calls.append(name)
            assert QUOTE not in prompt and TITLE not in prompt
            return response(name, REVIEW if name == "compare_pair" else PAIR)
        if name != "record_story":
            return LLMResponse("[SILENCE]")
        if FINDING in prompt or assessment in prompt:
            calls.append("review")
            return response(name, dict(recit="Je préfère évoquer ce qui a disparu."))
        if not (match := re.search(r"Ton bilan nº (\d+)", prompt)):
            return LLMResponse("[SILENCE]")
        calls.append(name)
        assert REPORT in prompt and QUOTE not in prompt
        busy.set()
        await release.wait()
        story = dict(recit="La lumière me donne des idées de prose.")
        if case != "decline":
            story["aspiration"] = dict(decouverte=int(match[1]), souvenirs=[], cap=AIM, appui=REASON,
                                       extrait="un autre texte" if case == "wrong" else "course du soleil",
                                       question=QUESTION)
        return response(name, story)

    kernel, clock, _, _ = build(tmp_path, answer, start=at_paris(2026, 10, 6, 10),
                                 ports={"feeds": feeds, "workshop": Atelier()})
    mind = kernel.mind

    async def scenario():
        await boot(kernel, DOC.model_copy(update={"interests": (TOPIC,)}))
        try:
            if case != "reading":
                await kernel.set_params("goals", GoalsParams(seed_curiosity_from=1.0))
            await kernel.set_params("identity", IdentityParams(owners=(WHO,)))
            await kernel.set_params("self", SelfParams(narrative_every_us=HOUR, experiment_budget=1))
            feeds.publish(entry(1, TITLE, clock.now()), article=TEXT)
            feeds.handed.add("e1")
            notice = rss_c.NOTICED.draft(source="rss", kind="entry", summary=Content.of(TOPIC), pertinence=0.1,
                                         entry="e1", feed="Le Journal")
            await mind.append([notice], emitter="rss", correlation="titre", origin=Origin.GENESIS)
            if case != "reading":
                await kernel.set_params("goals", GoalsParams(seed_curiosity_from=0.0, musings_per_day=1))
            await asyncio.wait_for(busy.wait(), 2 * DAY / US)
            assert mind.frame().get(rss_c.HEADLINES)
            x, = mind.frame().get(c.ENCOUNTERS)
            assert bool(x.project) == project
            if case == "removed":
                change = c.PERSONA_REVISED.draft(persona=DOC.model_copy(update={"interests": ()}))
                await mind.append([change], emitter="self", correlation="personnage", origin=Origin.GENESIS)
            if case == "archived":
                await mind.append([pc.PROJECT_ARCHIVED.draft(project=x.project)], emitter="projects",
                                  correlation="archive", origin=Origin.GENESIS)
            if trial:
                await kernel.set_params("goals", GoalsParams(seed_curiosity_from=1.0, interest_rest_us=HOUR))
            release.set()
            if trial:
                await asyncio.sleep(30 * HOUR / US)
                assert mind.frame().get(c.PROJECT_TOPICS), calls
                await kernel.set_params("goals", GoalsParams(seed_curiosity_from=0.0, musings_per_day=1))
            await asyncio.sleep(2 * DAY / US)
            frame = mind.frame()
            assert not frame.get(rss_c.HEADLINES) and "e1" in frame.state("rss").noticed
            state = frame.state("self")
            inner = state.inner
            assert not mind.store.latest([rt.PROCESS_FAILED.name], 1)
            if case in ("removed", "archived"):
                assert not inner.text_ref and not inner.aspirations and calls == ["record_story"]
                return
            assert not state.encounters and not inner.sources and not inner.lineage.sources
            archived, = inner.life.archive
            assert archived.encounter == x and archived.observation == x.result and not archived.finding
            assert archived.about == (WHO,) and not archived.anchors and REPORT not in repr(archived)
            assert inner.text_ref and story_ref(state, WHO, private(WHO), frame) == inner.text_ref
            assert story_ref(state, WHO, ROOM, frame) != inner.text_ref
            assert story_ref(state, "user_2", private("user_2"), frame) != inner.text_ref
            if case in ("decline", "wrong"):
                assert calls == ["record_story"] and not inner.aspirations
                return
            a, = inner.aspirations
            assert a.inspiration.encounter == x.id and a.inspiration.project == x.project
            assert not recollection.eligible(archived, a, frame.now)
            other = replace(a, inspiration=None, documents=(), attempt=a.comparison.id + 1)
            earlier, = recollection.candidates((archived,), other, WHO, frame, mind.store, "Autre piste")
            assert earlier.observation == REPORT and not earlier.text
            assert a.known_documents == {key for _, key in x.readings}
            if trial:
                assert calls == ["record_story", "choose_experiment", "review_project", "review"]
                assert isinstance(a.comparison, c.ProjectExperience)
            else:
                assert calls == ["record_story", "make_pair", "compare_pair", "review"]
            assert not a.anchors and a.attempts == 1 and not a.comparison.pending
            assert inner.life.work[0].id == a.comparison.id and not inner.life.episodes
            assert not any(AIM in e.data or REASON in e.data for e in mind.store.read())
            await mind.rebuild(["self", "memory"])
            assert mind.frame().state("self").inner == inner
            if project:
                window, seen = autobiography.extended(inner.life, WHO, mind.store, frame)
                assert [v.id for v in seen] == [x.id, a.comparison.id] and seen[0].observation == REPORT
                voice = mind.decode(mind.store.latest([c.COMPARED.name], 1)[0]).data.voice
                draft = c.LOOKED_BACK.draft(
                    keeper=WHO, through=a.comparison.id, archived=(x.id,), results=tuple(w.id for w in window.work),
                    citations=window.moments, lineage=a.lineage, about=window.about, retired=0,
                    past=Content.of("J’observais une ombre."), present=Content.of("Je cherche une trace."),
                    influence=None, wish=None, voice=voice)
                await mind.append([draft], emitter="self", correlation="relecture", origin=Origin.GENESIS)
                assert mind.frame().get(c.SELF_VIEW(WHO)).reports == (x.id,)
                await mind.append([pc.PROJECT_ARCHIVED.draft(project=x.project)], emitter="projects",
                                  correlation="archive", origin=Origin.GENESIS)
                assert not mind.frame().get(c.SELF_VIEW(WHO))
                assert not recollection.read(archived, WHO, mind.frame(), mind.store)
            await kernel.forget(WHO)
            await mind.rebuild(["self", "memory"])
            assert not mind.frame().get(c.ASPIRATIONS_FOR(WHO)) and not mind.frame().get(c.WORK_HISTORY)
            assert not any(mind.store.content([a.ref, a.inspiration.reason]).values())
        finally:
            release.set()
            await kernel.stop()

    run_virtual(clock, scenario)


def test_only_new_independent_documents_count_across_interests():
    def close(state, topic, goal, **fields):
        data = dict(goal=goal, status=gc.ACHIEVED, kind=gc.EXPLORATION, authority=gc.SELF,
                    source=f"interest:{topic}", origin=gc.FROM_INTEREST, sensitivity=0,
                    title=Content.of(topic), result=Content(text=REPORT, ref=f"{goal}.result", level=0),
                    direction="settle", readings=((goal + 1, 123),))
        return _explored(state, event(gc.GOAL_CLOSED, seq=goal + 2, **(data | fields)), cx())

    s = persona(TOPIC, "Le ciel")
    for fields in ({}, {"independent": False}, {"independent": True, "direction": "pause"},
                   {"independent": True, "direction": "drop"}, {"independent": True, "owner": WHO},
                   {"independent": True, "readings": ((9, 123),)}, {"independent": True, "sensitivity": 2}):
        assert not close(s, TOPIC, 10, **fields).encounters
    s = close(s, TOPIC, 10, independent=True)
    assert [x.id for x in s.encounters] == [12]
    s = replace(s, encounters=())
    assert not close(s, "Le ciel", 20, independent=True).encounters
    assert not close(s, TOPIC, 20, independent=True, previous_goal=10).encounters
    assert close(s, TOPIC, 20, independent=True, previous_goal=10, readings=((21, 234),)).encounters
