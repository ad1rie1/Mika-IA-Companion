"""De l'attente intime au travail dans un vrai projet et à son retour dans le récit (ADR 0437)."""

from __future__ import annotations

import asyncio
import re

import pytest

from mika.contracts import goals as gc
from mika.contracts import memory as mc
from mika.contracts import projects as pc
from mika.contracts import self_ as c
from mika.faculties.goals import GoalsParams
from mika.faculties.identity import IdentityParams
from mika.faculties.self import SelfParams, autobiography
from mika.kernel.clock import DAY, HOUR, US
from mika.kernel.events import Content, Origin
from mika.ports.llm import LLMResponse
from mika.sim.clock import run_virtual
from tests.fixtures.atelier import Atelier
from tests.fixtures.mika import DOC, at_paris, boot, build
from tests.fixtures.workshop import engage
from tests.unit.test_aspirations import AIM, SKETCH, idea
from tests.unit.test_goals import events, when
from tests.unit.test_personal_experiments import QUESTION, response
from tests.unit.test_personal_inquiries import TOPIC, Library
from tests.unit.test_projects import llm_call

EXPECT = "J’aimerais savoir si la trace d’une ombre me parle davantage que des chiffres."
QUOTE = "le tracé change avec la saison"
SUMMARY = f"Dans ma maquette, {QUOTE}."
FILE_QUOTE = "Le jour gagne deux heures"
MEMORY = "Le matin sentait la brioche."
OBSTACLE = "je manque de mesures locales"
ASSESSMENT = "Je préfère regarder les variations plutôt que chercher une heure exacte."
REVISED = "Décrire le mouvement de la lumière plutôt que mesurer le temps."
NEXT = "Et si je suivais le mouvement au lieu d’en figer le dessin ?"


@pytest.mark.parametrize("case", ["done", "offline", "proposed", "retry", "blocked", "drop", "declined", "decline_now", "forged", "withdraw", "cancel",
                                  "mixed", "revise", "wrong", "discovery", "superseded", "archive", "extra",
                                  "file", "missing", "changed", "copied", "memory_copy", "memory_quote", "duplicate"])
def test_from_personal_choice_to_local_work_and_back_to_her_own_voice(tmp_path, case):
    who, moments, outside, inside = "user_1", [], [], []
    proposal = "Comparer deux tracés simulés et mesurer leur écart"
    busy, release = asyncio.Event(), asyncio.Event()
    port, atelier = Library(), Atelier()
    content = "Hiver    *\nÉté  *\n" + (QUOTE if case == "duplicate" else FILE_QUOTE) + ".\n"

    observation = "Un seul trajet est décrit en détail."

    async def answer(req):
        if req.tools and req.tools[0].name == "choose_activity":
            return engage(req)
        if req.role in ("step", "project"):
            outside.append(req)
            tools = [m for m in req.messages if m.role == "tool"]
            if req.role == "step":
                if case == "cancel":
                    busy.set()
                    await release.wait()
                if case == "decline_now":
                    return llm_call(req, ("goal_drop", dict(why="Je n’ai plus envie de travailler sur ce sujet.")))
                if case == "extra" and not tools:
                    return llm_call(req, ("start_project", dict(title="Tracé", tools=["memory"])))
                if not tools and case != "declined":
                    return llm_call(req, ("start_project", dict(title="Tracé du soleil",
                                            objectives=["Dessiner une maquette sur deux saisons"])))
                return llm_call(req, ("report_step", dict(verdict="done", summary="Je conclus cette séance.")))
            if case == "blocked":
                return llm_call(req, ("report_run", dict(verdict="blocked", summary=f"Pour ce dessin, {OBSTACLE}.")))
            if not tools:
                return llm_call(req, ("ws_write", dict(path="trace.txt", content=content)))
            if case == "missing":
                async def unavailable(*args):
                    raise FileNotFoundError
                atelier.ref_tree = unavailable
            return llm_call(req, ("report_run", dict(verdict="done", summary=SUMMARY)))
        if req.role != "narrative" or not req.tools or not moments:
            return LLMResponse("[SILENCE]")
        name, prompt = req.tools[0].name, req.messages[0].content
        inside.append((name, prompt))
        if name == "choose_experiment":
            plan = dict(projet=1, attente=EXPECT, patience=8)
            if case == "retry":
                first = sum(n == name for n, _ in inside) == 1
                plan["objectif"] = "Comparer deux recettes de brioche" if first else proposal
            if case == "proposed":
                plan["objectif"] = proposal
            if case == "mixed":
                plan["recherche"] = 1
            return response(name, plan)
        if name == "review_project":
            if case in ("withdraw", "superseded", "archive"):
                busy.set()
                await release.wait()
            excerpt = OBSTACLE if case == "blocked" else "un faux passage" if case == "forged" else QUOTE
            if case == "changed":
                atelier.snapshots.clear()
            if case == "memory_quote":
                excerpt = MEMORY
            if case == "file":
                excerpt = FILE_QUOTE
            impression = {"copied": FILE_QUOTE, "memory_copy": "Le matin sentait"}.get(case, "")
            return response(name, dict(extrait=excerpt, impression=impression, bilan=ASSESSMENT, constat=observation,
                                       suite=NEXT if case in ("done", "offline", "proposed", "retry") else "", abandonner=case == "drop"))
        if ASSESSMENT in prompt:
            if case == "discovery":
                match = re.search(r"decouverte=(\d+)", prompt)
                assert match
                choice = dict(decouverte=int(match[1]), extrait=observation, souvenirs=[], delai=2,
                              cap="Imaginer d’autres chemins à travers un lieu.",
                              appui="Je voudrais explorer le plaisir de me perdre dans une ville imaginaire.",
                              question="Un détour change-t-il mon envie de connaître la suite du trajet ?")
                return response(name, dict(recit="Les détours m’intéressent.", aspiration=choice))
            if case in ("revise", "wrong"):
                pair = re.search(r"reprendre=(\d+), bilan_projet=(\d+)", prompt)
                assert pair
                aim, review = map(int, pair.groups())
                return response(name, dict(recit="Mon idée du temps se précise.",
                                           aspiration=dict(reprendre=aim, bilan_projet=review + int(case == "wrong"),
                                                           cap=REVISED, souvenirs=[])))
            return response(name, dict(recit="Mon idée du temps se précise."))
        return response(name, dict(recit="Je cherche encore.", aspiration=idea(moments[0], question=QUESTION)))

    kernel, clock, _, _ = build(tmp_path, answer, start=at_paris(2026, 10, 6, 10),
                                 ports={"workshop": atelier} if case == "offline" else {"mcp": port, "workshop": atelier})
    mind = kernel.mind

    async def scenario():
        await boot(kernel, DOC.model_copy(update={"interests": (TOPIC,)}))
        try:
            await kernel.set_params("goals", GoalsParams(seed_curiosity_from=1.0, musings_per_day=1))
            await kernel.set_params("identity", IdentityParams(owners=(who,)))
            await kernel.set_params("self", SelfParams(narrative_min_souvenirs=1, narrative_every_us=HOUR,
                                                        experiment_budget=2 if case in ("retry", "discovery") else 1))
            lived = mc.REMEMBERED.draft(text=Content.of(MEMORY), sensitivity=2,
                                        importance=0.8, heard_by=(who,), about=(who,), told_by=(who,))
            moments.extend((await mind.append([lived], emitter="memory", correlation="vécu", origin=Origin.GENESIS)).seqs)
            if case == "mixed":
                await asyncio.sleep(3 * DAY / US)
                assert any(n == "choose_experiment" for n, _ in inside)
                assert not mind.store.latest([c.INQUIRED.name], 1)
                return
            assert await when(kernel, lambda _: mind.frame().get(c.PROJECT_TOPICS), every=HOUR, limit=3 * DAY)
            a, = mind.frame().get(c.ASPIRATIONS_FOR(who))
            assert a.inquiry and a.inquiry.project_trial and not a.inquiry.goal and not outside
            await kernel.set_params("goals", GoalsParams(seed_curiosity_from=0.0, musings_per_day=1))
            if case in ("cancel", "withdraw", "archive", "superseded"):
                await asyncio.wait_for(busy.wait(), 2 * DAY / US)
                if case == "archive":
                    pending, = mind.frame().get(c.ASPIRATIONS_FOR(who))
                    change = pc.PROJECT_ARCHIVED.draft(project=pending.inquiry.project)
                elif case == "superseded":
                    change = c.INNER_NARRATED.draft(
                        text=Content.of("Autre cap."), keeper=who, about=a.about, sources=a.aim.sources,
                        lineage=a.lineage, voice=a.inquiry.voice, aim=Content.of("Tout autre chose."),
                        aspiration=c.Aspiration(revisits=a.id, sources=a.aim.sources, day=a.aim.day + 1, days=4))
                else:
                    change = mc.RETRACTED.draft(item=moments[0])
                await mind.append([change], emitter=change.type.owner, correlation="changement", origin=Origin.GENESIS)
                release.set()
            await asyncio.sleep(22 * HOUR / US)
            journal = events(kernel)
            opened, = [e for e in journal if e.type == gc.GOAL_OPENED and e.data.project_trial]
            assert not opened.data.details and not opened.data.reading_only
            assert opened.data.bundles == ("goals", "projects") and not opened.data.musing
            assert not port.calls and all(t not in repr(outside) for t in (AIM, SKETCH, QUESTION, EXPECT, ASSESSMENT, MEMORY))
            assert all(not {"remember", "rss_read", "mcp_web_search", "mcp_web_read"} & {t.name for t in req.tools}
                       for req in outside)
            steps = [req for req in outside if req.role == "step"]
            if case == "retry":
                choices = [p for n, p in inside if n == "choose_experiment"]
                assert len(choices) == 2 and "brioche" in choices[1] and "brioche" not in repr(outside)
                assert len([e for e in journal if e.type == c.INQUIRED]) == 1
                withheld, = [e for e in journal if e.type == c.OBJECTIVE_WITHHELD]
                assert "brioche" not in repr(withheld.data)
                assert "contrôle de transmission" in choices[1] and "contrôle de transmission" not in choices[0]
            if case in ("proposed", "retry"):
                assert len(steps) == 1 and proposal in repr(steps[0].messages)
                assert proposal not in repr(opened.data)
            created = [e for e in journal if e.type == pc.PROJECT_CREATED]
            reviews = [e for e in journal if e.type == c.PROJECT_REVIEWED]
            if case == "decline_now":
                assert len(steps) == 1 and not created and not reviews
                assert any(e.type == gc.GOAL_CLOSED and e.data.goal == opened.seq and e.data.status == gc.ABANDONED
                           for e in journal)
                return
            if case in ("declined", "cancel", "extra"):
                assert not created and not reviews
                return
            project, = created
            assert project.data.local_trial and project.data.source == f"goal:{opened.seq}"
            assert set(project.data.bundles) == {"projects", "workshop"}
            closed, = [e for e in journal if e.type == pc.OBJECTIVE_CLOSED]
            assert closed.data.status == (pc.BLOCKED if case == "blocked" else pc.DONE)
            shown, = [p for n, p in inside if n == "review_project"]
            assert EXPECT in shown and (OBSTACLE if case == "blocked" else QUOTE) in shown
            assert MEMORY in shown and bool(closed.data.trial_commit) == (case != "blocked")
            if case in ("proposed", "retry"):
                assert proposal in shown
            has_file = case not in ("blocked", "missing")
            assert ("Hiver" in shown) == has_file
            if case in ("forged", "withdraw", "archive", "superseded", "memory_quote", "duplicate", "changed", "copied", "memory_copy"):
                assert not reviews and not mind.frame().state("self").inner.life.work
                return
            reviewed, = reviews
            d = reviewed.data
            assert (d.aspiration, d.inquiry, d.goal, d.project) == (a.id, a.inquiry.id, opened.seq, project.seq)
            assert d.memories_seen == a.anchors and d.files_seen == int(has_file)
            assert d.artifact == int(case == "file")
            if d.artifact:
                assert content[slice(*d.passage)] == FILE_QUOTE
                assert FILE_QUOTE not in repr(d)
            else:
                assert closed.data.result.text[slice(*d.passage)] == (OBSTACLE if case == "blocked" else QUOTE)
            assert d.closing == closed.seq and d.objective == closed.data.objective
            assert d.status == closed.data.status and d.author == a.inquiry.voice and d.assessment.text == ASSESSMENT
            saved = mind.frame().state("self").inner
            await mind.rebuild(["self", "goals", "projects"])
            assert mind.frame().state("self").inner == saved
            if case == "drop":
                assert not saved.aspirations and not saved.resting and not saved.perspective(mind.frame().now)
                stopped, = saved.life.work
                assert d.reviewed_end and stopped.stopped and stopped.id == reviewed.seq
                assert stopped.observation and stopped.pieces == (f"closing:{closed.seq}",)
                return
            trial, = saved.life.work
            assert trial.id == reviewed.seq and trial.pieces == (f"closing:{closed.seq}",)
            assert trial.method == ("blocked" if case == "blocked" else "project")
            frame = mind.frame()
            assert saved.life.work[-1].crafted == (case == "file")
            seen = autobiography.materials(saved.life, who, mind.store, frame)
            reflection = autobiography.request(frame, "bilan", seen, 0).messages[0].content
            assert observation in reflection and ("objectif bloqué" in reflection) == (case == "blocked")
            assert all(t not in reflection for t in (FILE_QUOTE, QUOTE, EXPECT, OBSTACLE, ASSESSMENT))
            if case == "discovery":
                child, latest = saved.aspirations
                assert child.inspiration.discovery == reviewed.seq and child.anchors == latest.anchors
                assert child.limit(2) == latest.limit(2) == 1
                assert not child.experiences and not child.inquiry
                await asyncio.sleep(2 * DAY / US)
                assert any(n == "make_pair" and "plaisir de me perdre" in p for n, p in inside)
                assert len([e for e in events(kernel) if e.type == c.INQUIRED]) == 1
            else:
                latest, = saved.aspirations
            assert not latest.inquiry and latest.attempts == (2 if case == "retry" else 1) and not latest.pending_review
            assert isinstance(latest.comparison, c.ProjectExperience) and latest.comparison.project == project.seq
            assert not latest.withheld and latest.comparison.artifact == d.artifact
            source = "dans le fichier nº 1" if case == "file" else "dans le compte rendu du projet"
            assert any(observation in p and source in p for n, p in inside if n == "record_story")
            assert observation not in repr(outside)
            assert latest.paused == (case in ("blocked", "revise", "wrong", "missing", "file", "discovery"))
            assert latest.expires_at == a.expires_at and latest.anchors == a.anchors
            if case == "revise":
                assert latest.previous[0] == a.id and latest.aim.project_review == reviewed.seq
                assert not latest.opening and mind.store.content([latest.ref])[latest.ref] == REVISED
            else:
                assert latest.id == a.id and latest.ref == a.ref
            if case in ("done", "offline", "proposed", "retry"):
                assert mind.store.content([latest.question])[latest.question] == NEXT
            assert any(ASSESSMENT in p and EXPECT not in p and QUOTE not in p and OBSTACLE not in p
                       for n, p in inside if n == "record_story")
            await kernel.forget(who)
            await mind.rebuild(["self", "goals", "projects"])
            assert not mind.frame().get(c.ASPIRATIONS_FOR(who))
            assert not any(mind.store.content(latest.private_refs()).values())
        finally:
            release.set()
            await kernel.stop()

    run_virtual(clock, scenario)
