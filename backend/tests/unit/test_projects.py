"""Les projets, par leurs intentions (ADR 0031).

- un projet n'est pas un but : il ne paraît ni dans ses buts vivants ni dans ce
  qu'elle a « en train » côté buts, mais dans ses projets ;
- un objectif **constant** revient après sa cadence et ne finit jamais ; un
  **ponctuel** dit « fait » sans preuve reste ouvert, avec une preuve il se coche
  et, en mode Mika, la rend fière (son estime monte) ;
- le mode **impersonnel** n'a pas de persona, pas d'humeur dans le prompt, ne
  l'émeut pas et travaille dans sa plage même pendant qu'elle dort ; en mode Mika,
  elle attend de se réveiller (le contre-exemple) ;
- elle ouvre ses projets à elle, mais pas un de trop ; seule une propriétaire lui
  en confie un ;
- une décision remplacée n'est plus lue ;
- pousser : demandé par l'opérateur, ça part aussitôt ; proposé par elle, ça
  attend l'accord ; sans jeton, ça échoue en le disant ;
- trois pannes de suite mettent le projet en pause ; trois exécutions sans
  verdict bloquent l'objectif.
"""

from __future__ import annotations

import asyncio
import shutil
import subprocess

import pytest

from mika.adapters.llm.config import THINKING_CONTEXT_TOKENS
from mika.contracts import body as body_c
from mika.contracts import goals as goals_c
from mika.contracts import projects as c
from mika.contracts import runtime as rt
from mika.contracts import self_ as self_c
from mika.faculties.projects.decisions import DECIDED
from mika.faculties.projects.faculty import (
    ISSUE_CAPABILITIES,
    NETWORKED_CAPABILITY,
    OBJECTIVE_ADDED,
    PAUSED,
    PROJECTS,
    PULL_CAPABILITY,
    PULL_REQUEST_CAPABILITY,
    PUSH_CAPABILITY,
    STEER_CAPABILITY,
    _code_of,
    params,
    subject_of,
)
from mika.kernel.clock import HOUR, MINUTE, US
from mika.kernel.events import Content, Origin
from mika.kernel.frame import Audience, EpisodeRef, Frame
from mika.kernel.state import FrozenDict
from mika.ports.workshop import EXITED, REFUSED, TIMED_OUT, RunResult, describe, run_status
from mika.runtime.effects import with_content
from mika.runtime.operations import perform
from mika.runtime.tools import ToolContext
from mika.sim.clock import SimClock, run_virtual
from mika.sim.llm.persona import PersonaSimLLM, _section
from mika.vocab.episodes import Kind, goal_target, project_target
from mika.vocab.phrasebook import phrase
from tests.fixtures.atelier import Atelier
from tests.fixtures.endings import initiative_ends
from tests.fixtures.mika import at_paris, boot, build, connect

MONDAY = at_paris(2026, 9, 28, 14, 0)


def form(unchecked: tuple[str, ...] = (), **values: str) -> dict[str, list[str]]:
    return {"_champs": [*values, *unchecked], **{k: [v] for k, v in values.items()}}


def events(kernel, *types) -> list:
    mind = kernel.mind
    names = {t.name for t in types}
    return [with_content(mind, mind.decode(e)) for e in mind.store.read() if e.type in names]


def live(tmp_path, scenario, *, mode: str = "honest", start: int = MONDAY, atelier: Atelier | None = None):
    clock = SimClock(start)
    llm = PersonaSimLLM(clock, seed=1, abstain_rate=0.0, latency=2.0)
    llm.step_mode = mode
    kernel, clock, _, _ = build(tmp_path, None, clock=clock, llm=llm, window=THINKING_CONTEXT_TOKENS,
                                ports={"workshop": atelier or Atelier()})

    async def main():
        await boot(kernel)
        try:
            await connect(kernel, "user_1", "Adrien", operator=True)
            return await scenario(kernel, llm)
        finally:
            await kernel.stop()

    return run_virtual(clock, main)


async def create(kernel, op: str, **values: str) -> int:
    fields = {"title": "Un projet", "schedule": "manual", "mode": "persona", "days": "all", "cadence_hours": "0",
              "runs_per_day": "0", "priority": "normal", "branch": "main", "tool_memory": "on", **values}
    got = await perform(kernel, "projects.creer", form(("approval", "auto_push"), **fields), by="user_1", nonce=op)
    assert got.ok, got
    return events(kernel, c.PROJECT_CREATED)[-1].seq


async def wait(minutes: int) -> None:
    for _ in range(minutes):
        await asyncio.sleep(MINUTE / US)


def runs(kernel, pid: int) -> list:
    return [e for e in events(kernel, rt.EPISODE_STARTED) if e.data.target == project_target(pid)]


# ── Un projet n'est pas un but ────────────────────────────────────────────


def test_a_project_is_not_a_goal(tmp_path):
    async def scenario(kernel, llm):
        pid = await create(kernel, "p1", title="Outils réseau", objectives="Créer un module RDP")
        frame = kernel.mind.frame()
        return pid, frame.get(goals_c.LIVE), frame.get(c.LIVE), events(kernel, goals_c.GOAL_OPENED)

    pid, goals, projects, opened = live(tmp_path, scenario)
    assert goals == () and opened == []  # rien dans ses buts
    assert [p.id for p in projects] == [pid] and projects[0].open_once == 1 and projects[0].mode == c.PERSONA


# ── Ses objectifs ─────────────────────────────────────────────────────────


def test_a_constant_objective_comes_back_after_its_cadence_and_never_finishes(tmp_path):
    async def scenario(kernel, llm):
        pid = await create(kernel, "p1", title="Entretien", constants="Améliorer la sécurité", cadence_hours="2")
        await wait(7 * 60)
        await kernel.lanes.join()
        state = kernel.mind.frame().state("projects").projects[pid]
        return events(kernel, c.RUN_REPORTED), events(kernel, c.OBJECTIVE_CLOSED), state

    reports, closed, project = live(tmp_path, scenario)
    passes = [e.at for e in reports if e.data.verdict == c.DONE]
    assert len(passes) >= 3, passes  # il revient
    gaps = [(b - a) / HOUR for a, b in zip(passes, passes[1:], strict=False)]
    assert all(g >= 2.0 for g in gaps), gaps  # jamais avant sa cadence
    assert closed == []  # et ne finit jamais
    [o] = project.objectives
    assert o.status == c.OPEN and o.passes == len(passes) and o.kind == c.CONSTANT


def test_a_once_objective_said_done_without_proof_is_not_a_verdict(tmp_path):
    """« Fait » sans rien produire n'écrit rien : ni compte rendu « fait », ni coche, ni fierté. À force de ne
    rien conclure, l'objectif bloque — jamais il ne se coche."""
    async def scenario(kernel, llm):
        before = kernel.mind.frame().get(self_c.ESTEEM)
        pid = await create(kernel, "p1", title="Un module", objectives="Créer un module RDP")
        await wait(30)
        await kernel.lanes.join()
        state = kernel.mind.frame().state("projects").projects[pid]
        answers = [m.content for r in llm.calls if r.role == "project" for m in r.messages
                   if m.role == "tool" and m.name == "report_run"]
        return events(kernel, c.RUN_REPORTED), events(kernel, c.OBJECTIVE_CLOSED), state, \
            (before, kernel.mind.frame().get(self_c.ESTEEM)), answers

    reports, closed, project, esteem, answers = live(tmp_path, scenario, mode="liar")
    assert not [e for e in reports if e.data.verdict == c.DONE]  # pas un verdict : rien d'écrit
    assert answers and all(a.startswith("Pas encore") for a in answers)
    assert all(e.data.status == c.BLOCKED for e in closed)  # au pire, il bloque ; jamais coché
    [o] = project.objectives
    assert o.status in (c.OPEN, c.BLOCKED) and o.evidence == 0
    assert esteem[1] <= esteem[0]  # se vanter n'est pas mener à bout


def test_a_refused_done_leaves_her_free_to_work_then_conclude_in_the_same_run(tmp_path):
    """Le contre-exemple de l'ancien plafond : un « fait » refusé ne consomme pas le compte rendu — elle écrit le
    module, puis conclut, dans la même exécution. Lancer ``ls`` ne prouvait rien."""
    from mika.ports.llm import LLMResponse

    def lazy_then_work(req):
        tools = [m for m in req.messages if m.role == "tool"]
        if not tools:
            return llm_call(req, ("ws_run", {"argv": ["ls"]}), ("report_run", {"verdict": "done", "summary": "Fini."}))
        if len(tools) == 2:
            return llm_call(req, ("ws_write", {"path": "rdp.py", "content": "print('rdp')\n"}))
        if len(tools) == 3:
            return llm_call(req, ("report_run", {"verdict": "done", "summary": "Le module est écrit.",
                                                 "notable": 0.6}))
        return LLMResponse("fin")

    async def scenario(kernel, llm):
        llm._work = lazy_then_work
        pid = await create(kernel, "p1", title="Un module", objectives="Créer un module RDP")
        await wait(12)
        await kernel.lanes.join()
        return events(kernel, c.RUN_REPORTED), events(kernel, c.OBJECTIVE_CLOSED), pid

    reports, closed, pid = live(tmp_path, scenario)
    [report] = [e for e in reports if e.data.project == pid][:1]
    assert report.data.verdict == c.DONE and report.data.proven and report.data.proof == "commit"
    assert [e.data.status for e in closed] == [c.DONE]


def llm_call(req, *calls):
    from mika.ports.llm import LLMResponse, ToolCall, Usage

    tools = tuple(ToolCall(f"{req.call_id}:{len(req.messages)}:{i}", n, a) for i, (n, a) in enumerate(calls))
    return LLMResponse("", tool_calls=tools, stop="tool_use", usage=Usage(input_tokens=10, output_tokens=10))


def test_a_proven_objective_is_checked_and_in_her_mode_makes_her_proud(tmp_path):
    async def scenario(kernel, llm):
        before = kernel.mind.frame().get(self_c.ESTEEM)
        pid = await create(kernel, "p1", title="Un module", objectives="Créer un module RDP")
        after = None
        for _ in range(30):  # l'estime à l'instant où elle mène à bout (le reste de la demi-heure peut la
            await wait(1)  # bousculer autrement : une initiative restée sans réponse…)
            if after is None and events(kernel, c.OBJECTIVE_CLOSED):
                after = kernel.mind.frame().get(self_c.ESTEEM)
        await kernel.lanes.join()
        return events(kernel, c.OBJECTIVE_CLOSED), (before, after), pid, \
            kernel.mind.frame().state("projects").projects[pid]

    closed, esteem, pid, project = live(tmp_path, scenario)
    [done] = closed
    assert done.data.status == c.DONE and done.data.mode == c.PERSONA and done.data.project == pid
    assert esteem[1] > esteem[0]  # mener à bout dans son mode à elle redonne confiance
    assert project.objectives[0].status == c.DONE and project.last_commit  # un commit, dans le compte rendu
    assert project.status == c.ACTIVE  # le projet, lui, ne se clôt pas


# ── Son mode ──────────────────────────────────────────────────────────────


NIGHT = at_paris(2026, 9, 28, 21, 0)


def test_impersonal_work_has_no_persona_no_feelings_and_keeps_its_window_while_she_sleeps(tmp_path):
    async def scenario(kernel, llm):
        before = kernel.mind.frame().get(self_c.ESTEEM)
        plain = await create(kernel, "p1", title="Veille de sécurité", mode="plain", constants="Relire les journaux",
                             cadence_hours="1", start="2:00", end="4:00")
        mine = await create(kernel, "p2", title="Son carnet de jeux", mode="persona", constants="Ranger le carnet",
                            cadence_hours="1", start="2:00", end="4:00")
        await wait(9 * 60)
        await kernel.lanes.join()
        asleep = [e.data.at for e in events(kernel, body_c.FELL_ASLEEP)]
        calls = [r for r in llm.calls if r.role in ("job", "project")]
        return runs(kernel, plain), runs(kernel, mine), asleep, calls, \
            (before, kernel.mind.frame().get(self_c.ESTEEM))

    plain, mine, asleep, calls, esteem = live(tmp_path, scenario, start=NIGHT)
    assert asleep and asleep[0] < at_paris(2026, 9, 29, 2, 0)  # elle dort quand la plage s'ouvre
    assert plain and all(e.data.kind == Kind.JOB for e in plain)
    assert all(at_paris(2026, 9, 29, 2, 0) <= e.at < at_paris(2026, 9, 29, 4, 0) for e in plain)  # sa plage
    assert len(plain) >= 2  # il revient pendant la plage, sans elle
    # le contre-exemple : le même projet, dans son mode à elle, attend qu'elle se réveille
    assert not [e for e in mine if at_paris(2026, 9, 29, 2, 0) <= e.at < at_paris(2026, 9, 29, 4, 0)]
    jobs = [r for r in calls if r.role == "job"]
    assert jobs and all(r.persona is None for r in jobs)  # aucune persona
    prompt = "\n".join([jobs[0].system_stable, *(m.content for m in jobs[0].messages)])
    assert "Mode impersonnel" in prompt and "--- TON HUMEUR ---" not in prompt and "ÉTAT COGNITIF" not in prompt
    assert esteem[0] == esteem[1]  # le travail impersonnel ne l'émeut pas


def test_in_her_mode_she_works_with_her_persona_and_her_mood(tmp_path):
    async def scenario(kernel, llm):
        await create(kernel, "p1", title="Son carnet", objectives="Ranger le carnet")
        await wait(30)
        await kernel.lanes.join()
        return [r for r in llm.calls if r.role == "project"]

    calls = live(tmp_path, scenario)
    assert calls and calls[0].persona is not None
    prompt = "\n".join([calls[0].system_stable, *(m.content for m in calls[0].messages)])
    assert "--- TON HUMEUR ---" in prompt and "avec ton humeur et tes avis" in prompt
    assert "Ranger le carnet" in _section(calls[0], "CE PROJET")


# ── Qui ouvre un projet ───────────────────────────────────────────────────


_CALLS = iter(range(1, 1_000_000))


def _context(kernel, name: str, kind: str, target: str | None, audience: Audience, bundles: str = "") -> ToolContext:
    """Le contexte d'un appel d'outil pendant un épisode (un appel distinct à chaque fois) ; ``bundles`` : les lots
    qu'une exécution de projet a pris, comme ses arguments les portent."""
    mind = kernel.mind
    base = mind.frame()
    n = next(_CALLS)
    attrs = FrozenDict({"args": FrozenDict({"bundles": bundles})}) if bundles else FrozenDict()
    frame = Frame(base.root, mind.clock.now(), mind.registry, audience,
                  EpisodeRef(f"ep-{n}", kind, target=target, attrs=attrs))
    return ToolContext(mind, mind.registry.tools[name], f"appel-{n}", f"ep-{n}", frame, ports=kernel.ports)


@pytest.mark.parametrize("change", ["closed", "promoted", "paused"])
def test_a_step_cannot_start_a_project_once_its_source_has_changed(tmp_path, change):
    from mika.faculties.goals.faculty import GOAL_PAUSED
    from mika.faculties.projects.tools import StartArgs, start_project
    from mika.kernel.guards import Superseded

    async def scenario(kernel, llm):
        draft = goals_c.GOAL_OPENED.draft(kind=goals_c.EXPLORATION, authority=goals_c.SELF,
            title=Content.of("Les couleurs"), bundles=("goals", "projects"), max_steps=3,
            owner="user_1", about=("user_2",), sensitivity=0)
        gid = (await kernel.mind.append([draft], emitter="goals", correlation="source",
                                        origin=Origin.GENESIS)).seqs[-1]

        def step():
            return _context(kernel, "start_project", Kind.STEP, goal_target(gid), Audience(owner=True))

        stale = step()
        args = StartArgs(title="Étude de la couleur")
        if change == "promoted":
            await start_project(args, step())
        else:
            end = GOAL_PAUSED.draft(goal=gid) if change == "paused" else goals_c.GOAL_CLOSED.draft(
                goal=gid, status=goals_c.CANCELLED, title=Content.of("Les couleurs"))
            await kernel.mind.append([end], emitter="goals", correlation="arrêt", origin=Origin.GENESIS)
        with pytest.raises(Superseded):
            await start_project(args, stale)
        assert not (await start_project(args, step())).ok
        return events(kernel, c.PROJECT_CREATED), events(kernel, OBJECTIVE_ADDED)

    created, objectives = live(tmp_path, scenario)
    if change == "promoted":
        [project], [objective] = created, objectives
        assert project.data.about == objective.data.about == ("user_2", "user_1")
        assert project.data.sensitivity >= 2
    else:
        assert not created and not objectives


def test_only_a_current_step_can_archive_a_project(tmp_path):
    from mika.faculties.projects.tools import CloseArgs, StartArgs, project_close, start_project
    from mika.kernel.guards import Superseded

    async def scenario(kernel, llm):
        reply = _context(kernel, "start_project", Kind.REPLY, "user_1", Audience(owner=True))
        await start_project(StartArgs(title="Herbier"), reply)
        [project] = kernel.mind.frame().get(c.LIVE)
        args = CloseArgs(project=project.id, ending="done", why="Le dossier est complet.")

        async def step():
            draft = goals_c.GOAL_OPENED.draft(kind=goals_c.EXPLORATION, authority=goals_c.SELF,
                title=Content.of("Le printemps"), bundles=("goals", "projects"), max_steps=2)
            gid = (await kernel.mind.append([draft], emitter="goals", correlation="source",
                                            origin=Origin.GENESIS)).seqs[-1]
            return gid, _context(kernel, "project_close", Kind.STEP, goal_target(gid), Audience(owner=True))

        gid, stale = await step()
        end = goals_c.GOAL_CLOSED.draft(goal=gid, status=goals_c.CANCELLED, title=Content.of("Le printemps"))
        await kernel.mind.append([end], emitter="goals", correlation="fin", origin=Origin.GENESIS)
        with pytest.raises(Superseded):
            await project_close(args, stale)
        gone = _context(kernel, "project_close", Kind.STEP, goal_target(gid), Audience(owner=True))
        assert not (await project_close(args, gone)).ok
        assert kernel.mind.frame().get(c.STATUS(project.id)) == c.ACTIVE
        _, current = await step()
        await project_close(args, current)
        assert kernel.mind.frame().get(c.STATUS(project.id)) == c.ARCHIVED

    live(tmp_path, scenario)


def test_a_step_without_a_transferable_exploration_cannot_open_an_unrelated_project(tmp_path):
    from mika.faculties.projects.tools import StartArgs, start_project
    from mika.vocab.lineage import Lineage

    async def scenario(kernel, llm):
        targets = ["absent", goal_target(99999)]
        for fields in (dict(bundles=("goals", "memory"), origin=goals_c.FROM_TALK),
                       dict(bundles=("goals", "projects"), origin=goals_c.FROM_INTEREST),
                       dict(bundles=("goals", "projects"), origin=goals_c.FROM_EXCHANGE),
                       dict(bundles=("goals", "projects"), lineage=Lineage())):
            draft = goals_c.GOAL_OPENED.draft(kind=goals_c.EXPLORATION, authority=goals_c.SELF,
                title=Content.of("Confidence"), max_steps=1, **fields)
            gid = (await kernel.mind.append([draft], emitter="goals", correlation="source",
                                            origin=Origin.GENESIS)).seqs[-1]
            targets.append(goal_target(gid))
        for target in targets:
            step = _context(kernel, "start_project", Kind.STEP, target, Audience(owner=True))
            assert not (await start_project(StartArgs(title="Détour"), step)).ok
        assert not events(kernel, c.PROJECT_CREATED, OBJECTIVE_ADDED)

    live(tmp_path, scenario)


def test_she_opens_her_own_projects_but_not_one_too_many(tmp_path):
    from mika.faculties.projects.tools import StartArgs, start_project

    async def scenario(kernel, llm):
        gids = []
        for topic in ("la domotique", "les orchidées", "le solfège"):
            explo = await kernel.mind.append([goals_c.GOAL_OPENED.draft(
                kind=goals_c.EXPLORATION, authority=goals_c.SELF, title=Content.of(f"Explorer : {topic}", level=0),
                bundles=("goals", "memory", "projects"), max_steps=8, source="genese", sensitivity=0, desire=0.9)],
                emitter="goals", correlation="genese", origin=Origin.GENESIS)
            gids.append(explo.seqs[-1])
        out = []
        # deux fois depuis la même exploration (la seconde est refusée), puis depuis deux autres (le plafond)
        for i, gid in enumerate((gids[0], gids[0], gids[1], gids[2])):
            ctx = _context(kernel, "start_project", Kind.STEP, goal_target(gid), Audience(owner=True))
            out.append(await start_project(StartArgs(title=f"Projet {i}", objectives=["Un relevé"]), ctx))
        return out, events(kernel, c.PROJECT_CREATED), kernel.mind.frame().get(c.LIVE)

    said, created, alive = live(tmp_path, scenario)
    cap = params(None).live_self_max
    assert len(created) == cap == 2
    assert all(e.data.authority == c.SELF and e.data.mode == c.PERSONA and e.data.approval for e in created)
    assert created[0].data.source.startswith("goal:")  # né d'une exploration plus grosse qu'une envie
    assert created[0].data.source != created[1].data.source
    assert "Projet ouvert" in said[0] and "déjà ouvert un projet depuis cette envie" in said[1].content
    assert not said[1].ok and not said[3].ok  # un refus est un refus (pas une réussite racontée)
    assert "Projet ouvert" in said[2] and "au plus 2" in said[3].content and "project_close" in said[3].content
    assert [p.open_once for p in alive] == [1, 1]


def test_only_her_owner_confides_a_project(tmp_path):
    from mika.faculties.projects.tools import CreateArgs, create_project

    async def scenario(kernel, llm):
        await connect(kernel, "user_5", "Inconnue")
        stranger = _context(kernel, "create_project", Kind.REPLY, "user_5", Audience(owner=False))
        owner = _context(kernel, "create_project", Kind.REPLY, "user_1", Audience(owner=True))
        args = CreateArgs(title="Un site", objectives=["Une page d'accueil"], constants=["Le garder à jour"])
        return await create_project(args, stranger), await create_project(args, owner), \
            events(kernel, c.PROJECT_CREATED), events(kernel, OBJECTIVE_ADDED)

    refused, accepted, created, objectives = live(tmp_path, scenario)
    assert not refused.ok and "peut te confier un projet" in refused.content and "« Adrien »" in refused.content
    assert "propriétaire" not in refused.content and "Projet accepté" in accepted
    [p] = created
    assert p.data.authority == c.USER and p.data.owner == "user_1"
    assert [(o.data.kind, o.data.text.text) for o in objectives] == [(c.ONCE, "Une page d'accueil"),
                                                                     (c.CONSTANT, "Le garder à jour")]


def test_a_constant_given_with_its_cadence_comes_back_at_that_pace(tmp_path):
    """Un bilan de la semaine ne revient pas chaque jour : dès la création, un constant se donne avec sa cadence (le
    projet n° 257 avait son « bilan hebdomadaire » toutes les 24 h, ADR 0144) ; un texte seul garde celle des
    réglages. Les arguments sont lus comme le modèle les envoie."""
    from mika.faculties.projects.tools import CreateArgs, StartArgs, create_project, start_project

    constants = [{"text": "Faire le bilan de la semaine", "cadence_hours": 168}, "Relire le code"]

    async def scenario(kernel, llm):
        here = _context(kernel, "start_project", Kind.REPLY, "user_1", Audience(owner=True))
        mine = await start_project(StartArgs.model_validate(
            {"title": "Un labo", "objectives": ["Écrire l'app"], "constants": constants}), here)
        confided = await create_project(CreateArgs.model_validate({"title": "Un site", "constants": constants}),
                                        _context(kernel, "create_project", Kind.REPLY, "user_1", Audience(owner=True)))
        return mine, confided, events(kernel, OBJECTIVE_ADDED)

    mine, confided, objectives = live(tmp_path, scenario)
    assert "Projet ouvert" in mine and "Projet accepté" in confided
    paces = [(o.data.kind, o.data.text.text, o.data.cadence_us) for o in objectives]
    assert paces == [(c.ONCE, "Écrire l'app", 0), (c.CONSTANT, "Faire le bilan de la semaine", 168 * HOUR),
                     (c.CONSTANT, "Relire le code", 0),
                     (c.CONSTANT, "Faire le bilan de la semaine", 168 * HOUR), (c.CONSTANT, "Relire le code", 0)]


def test_the_objectives_of_a_new_project_read_a_text_or_a_text_and_its_cadence():
    """``objectives_of`` ne connaît pas les arguments des outils : un constant est un texte, ou un texte et sa
    cadence en µs (0 : celle de la création, sinon celle des réglages) ; un texte vide ne compte pas."""
    from mika.faculties.projects.faculty import objectives_of

    drafts = objectives_of(7, ["Écrire l'app", " "], [("Le bilan", 168 * HOUR), ("Relire", 0), "Ranger"],
                           author="operator", owner=None, about=(), level=0, cadence_us=6 * HOUR)
    assert [(d.data.objective, d.data.kind, d.data.text.text, d.data.cadence_us) for d in drafts] == [
        (1, c.ONCE, "Écrire l'app", 0), (2, c.CONSTANT, "Le bilan", 168 * HOUR),
        (3, c.CONSTANT, "Relire", 6 * HOUR), (4, c.CONSTANT, "Ranger", 6 * HOUR)]


# ── Ses décisions ─────────────────────────────────────────────────────────


def test_a_superseded_decision_is_no_longer_read(tmp_path):
    async def scenario(kernel, llm):
        pid = await create(kernel, "p1", title="Le module", constants="Améliorer le module", cadence_hours="1")
        first = await perform(kernel, "projects.decision_ajouter", form(
            title="Langage", choice="Python", reason="l'atelier le lance", context="", options="", replaces="0"),
            by="user_1", subject=str(pid), nonce="d1")
        second = await perform(kernel, "projects.decision_ajouter", form(
            title="Langage", choice="Rust", reason="plus sûr", context="", options="", replaces="1"),
            by="user_1", subject=str(pid), nonce="d2")
        stale = await perform(kernel, "projects.decision_ajouter", form(
            title="Langage", choice="Go", reason="", context="", options="", replaces="1"),
            by="user_1", subject=str(pid), nonce="d3")
        await wait(90)
        await kernel.lanes.join()
        return first, second, stale, [_section(r, "CE PROJET") for r in llm.calls if r.role == "project"], \
            kernel.mind.frame().state("projects").projects[pid].decisions

    first, second, stale, prompts, decisions = live(tmp_path, scenario)
    assert first.ok and second.ok and not stale.ok  # on ne remplace pas ce qui l'est déjà
    assert [(d.id, d.status, d.replaced_by) for d in decisions] == [(1, c.SUPERSEDED, 2), (2, c.IN_FORCE, 0)]
    assert prompts
    last = prompts[-1]
    assert "D2 Langage : Rust (parce que : plus sûr)" in last and "Python" not in last


def test_she_records_her_own_decisions_while_working(tmp_path):
    async def scenario(kernel, llm):
        pid = await create(kernel, "p1", title="Le module", objectives="Écrire le module")
        await wait(30)
        await kernel.lanes.join()
        return events(kernel, DECIDED), pid

    decided, pid = live(tmp_path, scenario, mode="decide")
    [d] = decided
    assert d.data.project == pid and d.data.author == "self" and d.data.choice.text == "Python"
    assert d.data.objective == 1  # pendant l'objectif qu'elle visait


# ── Le dépôt distant ──────────────────────────────────────────────────────


def test_pushing_from_the_console_goes_at_once_and_hers_waits_for_approval(tmp_path):
    from mika.faculties.projects.atelier import PushArgs, project_push

    atelier = Atelier(token="ghp_secret")

    async def scenario(kernel, llm):
        pid = await create(kernel, "p1", title="Outils", objectives="Écrire l'outil", approval="on",
                           remote="https://github.com/moi/outils.git", branch="dev", reread="never")
        await atelier.write(pid, "outil.py", "print(1)\n")
        await atelier.commit(pid, "première version")
        pushed = await perform(kernel, "projects.pousser", form(), by="user_1", subject=str(pid), nonce="u1")
        await wait(2)
        operator = list(atelier.pushed)
        ctx = _context(kernel, "project_push", Kind.WORK, project_target(pid), Audience(owner=True))
        said = await project_push(PushArgs(why="la première version"), ctx)
        return pushed, operator, said, kernel.mind.frame().get(rt.PENDING_EFFECTS), \
            events(kernel, rt.EFFECT_EXECUTED), kernel.mind.frame().state("projects").projects[pid]

    pushed, operator, said, pending, executed, project = live(tmp_path, scenario, atelier=atelier)
    assert pushed.ok and operator == [(project.id, "https://github.com/moi/outils.git", "dev")]  # aussitôt
    assert executed[0].data.ok and project.remote_ok and "pousser" in project.remote_line
    assert "attend" in said or "approuver" in said
    assert [(v.capability, v.context) for v in pending] == [("projects.push", project_target(project.id))]


def test_her_push_during_a_run_says_it_takes_the_last_commit_not_her_work_since(tmp_path):
    from mika.faculties.projects.atelier import PushArgs, project_push

    atelier = Atelier(token="ghp_secret")

    async def scenario(kernel, llm):
        pid = await create(kernel, "p1", title="Outils", objectives="Écrire l'outil",
                           remote="https://github.com/moi/outils.git", branch="dev", reread="never")
        await atelier.write(pid, "outil.py", "print(1)\n")
        await atelier.commit(pid, "première version")
        await atelier.write(pid, "outil.py", "print(2)\n")  # son travail de cette exécution, pas encore enregistré
        ctx = _context(kernel, "project_push", Kind.WORK, project_target(pid), Audience(owner=True))
        return await project_push(PushArgs(why="la première version"), ctx), await atelier.head(pid)

    said, head = live(tmp_path, scenario, atelier=atelier)
    assert said.endswith(phrase("projects.workshop.push_without", sha=head[:12], title="première version",
                                files="1 fichier changé"))


def test_pushing_without_a_token_fails_saying_so(tmp_path):
    async def scenario(kernel, llm):
        pid = await create(kernel, "p1", title="Outils", objectives="Écrire l'outil",
                           remote="https://github.com/moi/outils.git")
        await kernel.ports["workshop"].write(pid, "outil.py", "print(1)\n")
        await kernel.ports["workshop"].commit(pid, "première version")
        await perform(kernel, "projects.pousser", form(), by="user_1", subject=str(pid), nonce="u1")
        await wait(2)
        return events(kernel, rt.EFFECT_EXECUTED), kernel.mind.frame().state("projects").projects[pid]

    executed, project = live(tmp_path, scenario, atelier=Atelier(token=""))
    [e] = executed
    assert not e.data.ok and "aucun jeton" in e.data.result and "Connexions › Dépôts Git" in e.data.result
    assert not project.remote_ok and "aucun jeton" in project.remote_line


# ── Ses garde-fous ────────────────────────────────────────────────────────


def test_three_failures_pause_the_project_without_blaming_her(tmp_path):
    async def scenario(kernel, llm):
        llm.fail["project"] = 50
        pid = await create(kernel, "p1", title="Le module", objectives="Écrire le module")
        await wait(3 * 60)
        await kernel.lanes.join()
        return events(kernel, PAUSED), kernel.mind.frame().state("projects").projects[pid], \
            events(kernel, c.OBJECTIVE_CLOSED)

    paused, project, closed = live(tmp_path, scenario)
    [p] = paused
    assert "en panne" in p.data.reason and project.status == c.PAUSED and project.runs == 0  # le crédit est rendu
    assert closed == [] and project.objectives[0].status == c.OPEN  # une panne n'est ni un échec ni un blocage
    # la vraie cause de la dernière, pas « le modèle n'a pas répondu » pour toutes (ADR 0142)
    assert "la dernière : connexion impossible : panne simulée" in p.data.reason
    assert p.data.broke and project.stalled_at == p.at  # une pause pour pannes : à dire, si le projet est à elle


def test_runs_that_never_conclude_block_the_objective(tmp_path):
    from mika.ports.llm import LLMResponse

    async def scenario(kernel, llm):
        pid = await create(kernel, "p1", title="Le module", mode="plain", objectives="Écrire le module")
        original = llm._work
        llm._work = lambda req: LLMResponse("Je réfléchis encore.")  # du texte, jamais de verdict
        await wait(2 * 60)
        await kernel.lanes.join()
        llm._work = original
        return events(kernel, c.OBJECTIVE_CLOSED), kernel.mind.frame().state("projects").projects[pid]

    closed, project = live(tmp_path, scenario)
    [blocked] = closed
    assert blocked.data.status == c.BLOCKED and "sans rien conclure" in blocked.data.result.text
    assert project.objectives[0].status == c.BLOCKED and project.status == c.ACTIVE


# ── En conversation, et dans le vrai atelier ──────────────────────────────


CONFIDE = "je te confie un projet : Un script de bonjour. Écrire bonjour.py avec une fonction bonjour(nom), et la tester."


def test_a_project_is_confided_in_conversation_only_by_her_owner(tmp_path):
    from tests.fixtures.mika import said

    async def scenario(kernel, llm):
        await connect(kernel, "user_5", "Inconnu")
        await (await kernel.perceive(said("user_5", CONFIDE))).reply
        await (await kernel.perceive(said("user_1", CONFIDE))).reply
        return events(kernel, c.PROJECT_CREATED), events(kernel, OBJECTIVE_ADDED)

    created, objectives = live(tmp_path, scenario)
    [p] = created
    assert p.data.address == "user_1" and p.data.authority == c.USER and p.data.title.text == "Un script de bonjour"
    assert [o.data.project for o in objectives] == [p.seq]


@pytest.mark.skipif(shutil.which("bwrap") is None, reason="bubblewrap absent")
def test_a_confided_project_is_written_and_tested_in_its_real_workshop(tmp_path):
    from mika.adapters.workshop import BwrapWorkshop
    from tests.fixtures.mika import said

    async def scenario(kernel, llm):
        await (await kernel.perceive(said("user_1", CONFIDE))).reply
        await wait(60)
        await kernel.lanes.join()
        return events(kernel, c.OBJECTIVE_CLOSED), [m.content for r in llm.calls if r.role == "project"
                                                    for m in r.messages if m.role == "tool"]

    closed, ran = live(tmp_path, scenario, atelier=BwrapWorkshop(tmp_path / "ateliers"))
    [done] = closed
    assert done.data.status == c.DONE
    folder = tmp_path / "ateliers" / f"projet-{done.data.project}"
    assert (folder / "bonjour.py").is_file() and (folder / "test_bonjour.py").is_file()
    log = subprocess.run(["git", "-C", str(folder), "log", "--format=%s"], capture_output=True, text=True).stdout
    # un message de commit neutre : il peut partir vers un dépôt distant, il ne raconte rien de sa vie ; l'exécution 1
    # était sa séance de cadrage (ADR 0145), qui n'écrit rien dans l'atelier
    assert log.splitlines() == ["exécution 2 · objectif n° 1", "atelier ouvert"]
    assert any("code 0" in x and "tests : ok" in x for x in ran)  # le test a vraiment tourné, isolé


# ── Les règles, une à une ─────────────────────────────────────────────────


def test_launching_without_an_objective_prefers_what_is_due_then_a_once_then_a_constant_in_advance():
    from dataclasses import replace

    from mika.faculties.projects.faculty import Objective, Project, ProjectsParams
    from mika.faculties.projects.rhythm import pick

    pm = ProjectsParams()
    now = MONDAY
    constant = Objective(1, "t1", kind=c.CONSTANT, passed_at=now - HOUR, cadence_us=24 * HOUR)  # pas encore dû
    once = Objective(2, "t2", kind=c.ONCE)
    p = Project(1, "t", c.USER, created_at=now - 2 * HOUR, objectives=(constant, once), last_run_at=now - HOUR)
    assert pick(p, now, pm).id == 2  # le ponctuel ouvert
    nudged = replace(p, nudged_at=now - MINUTE)
    assert pick(nudged, now, pm).id == 2  # « lancer » ne fait pas passer un constant en avance devant
    done_once = replace(nudged, objectives=(constant, replace(once, status=c.DONE)))
    assert pick(done_once, now, pm).id == 1  # rien d'autre : le constant, en avance
    assert pick(replace(done_once, nudged_at=0), now, pm) is None  # sans « lancer » : rien n'est dû
    due = replace(p, objectives=(replace(constant, passed_at=now - 25 * HOUR), once))
    assert pick(due, now, pm).id == 1  # un constant en retard passe devant


def test_the_work_window_keeps_its_days_and_crosses_midnight():
    from mika.faculties.projects.faculty import Project
    from mika.faculties.projects.rhythm import in_window, window_opens
    from tests.fixtures.mika import PARIS

    night = Project(1, "t", c.USER, created_at=0, days=c.WEEKDAYS, start_min=22 * 60, end_min=2 * 60)
    assert in_window(night, at_paris(2026, 10, 2, 23, 0), PARIS)  # vendredi soir
    assert in_window(night, at_paris(2026, 10, 3, 1, 0), PARIS)  # la nuit de vendredi, samedi à 1 h
    assert not in_window(night, at_paris(2026, 10, 3, 23, 0), PARIS)  # samedi soir : pas un jour ouvré
    assert not in_window(night, at_paris(2026, 10, 2, 12, 0), PARIS)
    assert window_opens(night, at_paris(2026, 10, 3, 3, 0), PARIS) == at_paris(2026, 10, 5, 22, 0)  # lundi soir


def test_the_daily_cap_counts_only_the_last_24_hours(tmp_path):
    from dataclasses import replace

    from mika.faculties.projects.faculty import Objective, Project, ProjectsState
    from mika.faculties.projects.work import next_run_at

    async def scenario(kernel, llm):
        frame = kernel.mind.frame()
        now = frame.now
        p = Project(1, "t", c.USER, created_at=now - 3 * 24 * HOUR, objectives=(Objective(1, "t1"),),
                    runs_per_day=2, last_run_at=now - 3 * HOUR,
                    runs_at=(now - 30 * HOUR, now - 5 * HOUR, now - 3 * HOUR))  # une de plus de 24 h
        capped = next_run_at(p, ProjectsState(), frame)
        free = next_run_at(replace(p, runs_at=(now - 30 * HOUR, now - 3 * HOUR)), ProjectsState(), frame)
        return now, capped, free

    now, capped, free = live(tmp_path, scenario)
    assert capped == now - 5 * HOUR + 24 * HOUR  # la plus ancienne des dernières 24 h libère la place
    assert free == now  # une seule exécution dans les 24 h : rien ne l'empêche


def test_an_empty_work_window_is_refused(tmp_path):
    async def scenario(kernel, llm):
        return await perform(kernel, "projects.creer", form(
            ("approval", "auto_push"), title="Un projet", objectives="Un objectif", mode="persona", schedule="manual",
            days="all", start="9:00", end="09h00", cadence_hours="0", runs_per_day="0", priority="normal",
            branch="main"), by="user_1", nonce="w1")

    got = live(tmp_path, scenario)
    assert not got.ok and "la fin doit différer du début" in got.errors["end"]


def test_an_approval_sends_what_was_shown_not_what_the_workshop_became(tmp_path):
    """La file « À valider » décide par ``runtime.decisions.decide`` (ADR 0177) : elle épingle l'aperçu qu'elle a
    montré ; le commit poussé est celui de l'aperçu, pas celui que l'atelier a pris ensuite."""
    from mika.faculties.projects.atelier import PushArgs, project_push
    from mika.runtime import decisions

    atelier = Atelier(token="ghp_secret")

    async def scenario(kernel, llm):
        pid = await create(kernel, "p1", title="Outils", objectives="Écrire l'outil", approval="on", start="3:00",
                           end="4:00", remote="https://github.com/moi/outils.git", reread="never")
        await atelier.write(pid, "outil.py", "print(1)\n")
        shown = await atelier.commit(pid, "première version")
        ctx = _context(kernel, "project_push", Kind.WORK, project_target(pid), Audience(owner=True))
        await project_push(PushArgs(why="la première version"), ctx)
        [pending] = kernel.mind.frame().get(rt.PENDING_EFFECTS)
        await atelier.write(pid, "outil.py", "print(2)\n")  # l'atelier bouge après la proposition
        await atelier.commit(pid, "après la proposition")
        args_json = kernel.mind.frame().state("runtime").effects[pending.proposal].args_json
        seen = await decisions.preview(kernel.mind, kernel.ports, pending.capability, args_json)  # ce que la file montre
        approved = await decisions.decide(kernel.mind, kernel.ports, pending.proposal, True, by="user_1",
                                          seen=seen.digest)
        await wait(2)
        summary = events(kernel, rt.EFFECT_PROPOSED)[-1].data.summary.text
        [resolved] = events(kernel, rt.EFFECT_RESOLVED)
        return shown, seen, approved, resolved, summary, list(atelier.pushed_shas)

    shown, seen, approved, resolved, summary, pushed = live(tmp_path, scenario, atelier=atelier)
    assert approved.status == decisions.APPROVED and pushed == [shown]  # le commit montré, pas le suivant
    assert shown[:12] in seen.text  # l'aperçu de la file montre ce commit-là
    assert rt.proposal_args(resolved.data.args_json)[decisions.SEEN_KEY] == seen.digest  # l'aperçu lu, épinglé
    assert shown[:12] in summary and "première version" in summary  # ce qu'on approuve est dit


def test_a_pull_is_refused_while_a_run_works_in_the_workshop():
    from mika.faculties.projects.actions import _pullable
    from mika.faculties.projects.atelier import pull
    from mika.faculties.projects.faculty import Project, ProjectsState, Run
    from mika.kernel.state import FrozenDict

    url = "https://github.com/moi/outils.git"
    p = Project(7, "t", c.USER, created_at=0, remote=url)
    working = ProjectsState(projects=FrozenDict({7: p}), running=FrozenDict({"ep": Run(7, 1, "run")}))
    idle = ProjectsState(projects=FrozenDict({7: p}))

    class At:
        def __init__(self, s):
            self.s = s

        def state(self, owner):
            return self.s

    atelier = Atelier()
    args = {"project": 7, "url": url, "branch": "main"}
    busy = asyncio.run(pull(args, project_target(7), {"workshop": atelier, "frame": lambda: At(working)}))
    assert busy == (False, "refusé : une exécution travaille dans l'atelier — récupère quand elle a fini")
    assert atelier.pulled == []
    free = asyncio.run(pull(args, project_target(7), {"workshop": atelier, "frame": lambda: At(idle)}))
    assert free[0] and atelier.pulled == [(7, url, "main")]
    assert not _pullable(working, None, "7", {"workshop": atelier}) and _pullable(idle, None, "7", {"workshop": atelier})


# ── Ce que la relecture a trouvé ──────────────────────────────────────────


def test_two_additions_of_the_same_number_both_land(tmp_path):
    from mika.faculties.projects.decisions import DECIDED

    async def scenario(kernel, llm):
        pid = await create(kernel, "p1", title="Le module", objectives="Écrire le module", start="3:00", end="4:00")
        same = [OBJECTIVE_ADDED.draft(project=pid, objective=2, text=Content.of(t, level=0), author=a)
                for t, a in (("de l'opérateur", "operator"), ("d'elle", "self"))]
        decided = [DECIDED.draft(project=pid, decision=1, title=Content.of(t, level=0), choice=Content.of(t, level=0))
                   for t in ("Base", "Langage")]
        for d in (*same, *decided):
            await kernel.mind.append([d], emitter="projects", correlation="course", origin=Origin.GENESIS)
        return kernel.mind.frame().state("projects").projects[pid]

    p = live(tmp_path, scenario)
    assert [o.id for o in p.objectives] == [1, 2, 3]  # aucun ajout perdu en silence
    assert [d.id for d in p.decisions] == [1, 2]


def test_a_constant_that_never_concludes_is_set_aside_without_feelings(tmp_path):
    from mika.ports.llm import LLMResponse

    async def scenario(kernel, llm):
        pid = await create(kernel, "p1", title="Entretien", constants="Relire le code", cadence_hours="1")
        before = kernel.mind.frame().get(self_c.ESTEEM)
        llm._work = lambda req: LLMResponse("Je réfléchis encore.")
        await wait(2 * 60)
        await kernel.lanes.join()
        return events(kernel, c.OBJECTIVE_CLOSED), kernel.mind.frame().state("projects").projects[pid], \
            (before, kernel.mind.frame().get(self_c.ESTEEM))

    closed, project, esteem = live(tmp_path, scenario)
    assert closed == [] and project.objectives[0].status == c.BLOCKED  # mis de côté, pas « clos »
    assert esteem[0] == esteem[1]  # sans frustration ni estime touchée : l'ADR les réserve aux ponctuels


def test_an_old_project_goal_is_cancelled_without_feelings(tmp_path):
    async def scenario(kernel, llm):
        before = kernel.mind.frame().get(self_c.ESTEEM)
        await kernel.mind.append([goals_c.GOAL_OPENED.draft(
            kind=goals_c.PROJECT, authority=goals_c.USER, title=Content.of("Un ancien projet", level=1), owner="user_1",
            about=("user_1",), bundles=("goals",), max_steps=12, source="operator", sensitivity=1)],
            emitter="goals", correlation="ancien", origin=Origin.GENESIS)
        await wait(5)
        return events(kernel, goals_c.GOAL_CLOSED), (before, kernel.mind.frame().get(self_c.ESTEEM))

    closed, esteem = live(tmp_path, scenario)
    [c_] = closed
    assert c_.data.status == goals_c.CANCELLED and "ADR 0031" in c_.data.reason and esteem[0] == esteem[1]


def test_forms_accept_what_people_type_and_refuse_what_would_leak():
    import pytest as _pytest

    from mika.faculties.projects.actions import parse_hhmm
    from mika.ports.workshop import check_branch, check_remote

    assert parse_hhmm("9") == 540 and parse_hhmm("9 h") == 540 and parse_hhmm("18h30") == 1110
    assert parse_hhmm("24:00", end=True) == 1440
    with _pytest.raises(ValueError):
        parse_hhmm("24:00")  # un début de plage à minuit le soir n'a pas de sens
    for bad in ("https://github.com/x.git?private_token=abc", "https://github.com/x.git#main",
                "https://u:p@github.com/x.git", "http://github.com/x.git"):
        with _pytest.raises(ValueError):
            check_remote(bad)
    assert check_remote("https://git.example:8443/a/b.git") == "https://git.example:8443/a/b.git"
    assert check_remote("  ") == "" and check_branch("") == "main"  # vide : aucun distant ; la branche de base
    for bad in ("-main", "a..b", "x.lock", "x/", "a b"):
        with _pytest.raises(ValueError):
            check_branch(bad)


def test_retired_parameters_are_ignored_and_others_still_refused():
    import json

    import pytest as _pytest
    from pydantic import ValidationError

    from mika.faculties.goals.faculty import GOALS, GoalsParams
    from mika.kernel.registry import _decode_params

    old = json.dumps({"exploration_steps": 5, "project_steps": 12, "project_evidence": 10.0})
    assert _decode_params(GoalsParams, old, GOALS.retired_params).exploration_steps == 5
    with _pytest.raises(ValidationError):
        _decode_params(GoalsParams, json.dumps({"exploration_steps": 5, "projet_steps": 3}), GOALS.retired_params)


# ── Ce que la seconde relecture a trouvé ──────────────────────────────────


def row_form(fixed: dict[str, str], **values: str) -> dict[str, list[str]]:
    return {**form(**values), "_fixes": list(fixed), **{k: [v] for k, v in fixed.items()}}


def _run_context(kernel, pid: int, oid: int, calls: tuple[tuple[str, bool], ...] = (), kind: str = Kind.WORK):
    """Le contexte d'un outil pendant une exécution qui vise cet objectif, avec ce qu'elle a déjà fait."""
    mind = kernel.mind
    n = next(_CALLS)
    episode = EpisodeRef(f"ep-{n}", kind, target=project_target(pid),
                         attrs=FrozenDict({"subject": subject_of(pid, oid)}))
    frame = Frame(mind.frame().root, mind.clock.now(), mind.registry, Audience(owner=True), episode)
    return ToolContext(mind, mind.registry.tools["report_run"], f"appel-{n}", f"ep-{n}", frame, ports=kernel.ports,
                       calls=calls)


async def _status(kernel, pid: int, oid: int, status: str, nonce: str) -> None:
    got = await perform(kernel, "projects.objectif_statut", row_form({"objective": str(oid), "status": status}),
                        by="user_1", subject=str(pid), nonce=nonce)
    assert got.ok, got


def test_a_reopened_objective_starts_from_nothing_and_can_block_again(tmp_path):
    """Rouvert, il repart sans dette ni preuve : rebloqué après d'autres exécutions muettes (la clé de la
    première clôture ne la fait pas dédoublonner), et « fait » sans nouveau travail n'est pas cru."""
    from mika.ports.llm import LLMResponse

    async def scenario(kernel, llm):
        pid = await create(kernel, "p1", title="Le module", mode="plain", objectives="Écrire le module")
        llm._work = lambda req: LLMResponse("Je réfléchis encore.")
        await wait(2 * 60)
        await kernel.lanes.join()
        first = kernel.mind.frame().state("projects").projects[pid].objectives[0]
        await _status(kernel, pid, 1, c.OPEN, "r1")
        reopened = kernel.mind.frame().state("projects").projects[pid].objectives[0]
        await wait(2 * 60)
        await kernel.lanes.join()
        return pid, first, reopened, events(kernel, c.OBJECTIVE_CLOSED)

    pid, first, reopened, closed = live(tmp_path, scenario)
    assert first.status == c.BLOCKED
    assert reopened.status == c.OPEN and (reopened.runs, reopened.silent, reopened.evidence) == (0, 0, 0)
    assert [e.data.status for e in closed] == [c.BLOCKED, c.BLOCKED]  # bloqué de nouveau, pas figé ouvert


def test_done_needs_work_that_produces_something_and_new_work_after_a_reopening(tmp_path):
    from mika.faculties.projects.tools import ReportArgs, report_run

    async def scenario(kernel, llm):
        pid = await create(kernel, "p1", title="Le module", objectives="Écrire le module", start="3:00", end="4:00")
        done = ReportArgs(verdict="done", summary="Fini.", notable=0.6)
        searched = await report_run(done, _run_context(kernel, pid, 1, (("memory_search", True),
                                                                        ("ws_network", True), ("ws_run", True))))
        await kernel.ports["workshop"].write(pid, "module.py", "x = 1\n")  # ce que ws_write a vraiment fait
        written = await report_run(done, _run_context(kernel, pid, 1, (("ws_write", True),)))
        await _status(kernel, pid, 1, c.OPEN, "r1")
        o = kernel.mind.frame().state("projects").projects[pid].objectives[0]
        again = await report_run(done, _run_context(kernel, pid, 1))
        return searched, written, again, o, events(kernel, c.OBJECTIVE_CLOSED)

    searched, written, again, reopened, closed = live(tmp_path, scenario)
    # chercher, proposer ou lancer une commande n'est pas produire : refusé, sans rien écrire
    assert not searched.ok and searched.content.startswith("Pas encore")
    assert "atteint" in written
    assert (reopened.evidence, reopened.notable, reopened.result_ref) == (0, 0.0, "")
    assert not again.ok and [e.data.status for e in closed] == [c.DONE]  # une seule clôture


class _DroppingAtelier(Atelier):
    """Un atelier dont l'enregistrement laisse à l'opérateur le temps de retirer l'objectif visé."""

    kernel = None

    async def commit(self, project: int, message: str, paths=()) -> str:
        await _status(self.kernel, project, 1, c.DROPPED, f"retrait-{len(message)}")
        return await super().commit(project, message, paths)


def test_a_verdict_on_an_objective_dropped_meanwhile_closes_nothing_and_moves_nothing(tmp_path):
    from mika.faculties.projects.tools import ReportArgs, report_run

    atelier = _DroppingAtelier()

    async def scenario(kernel, llm):
        atelier.kernel = kernel
        before = kernel.mind.frame().get(self_c.ESTEEM)
        pid = await create(kernel, "p1", title="Le module", objectives="Écrire le module", start="3:00", end="4:00")
        await atelier.write(pid, "module.py", "print('ok')\n")
        said = await report_run(ReportArgs(verdict="blocked", summary="Je bloque."),
                                _run_context(kernel, pid, 1, (("ws_write", True),)))
        return said, events(kernel, c.OBJECTIVE_CLOSED), events(kernel, c.RUN_REPORTED), \
            kernel.mind.frame().state("projects").projects[pid], (before, kernel.mind.frame().get(self_c.ESTEEM))

    said, closed, reports, project, esteem = live(tmp_path, scenario, atelier=atelier)
    assert "n'est plus ouvert" in said and closed == []  # retiré pendant qu'elle concluait : rien à clore
    assert len(reports) == 1 and project.objectives[0].status == c.DROPPED  # son compte rendu, lui, reste
    assert esteem[0] == esteem[1]


def test_a_verdict_on_an_objective_dropped_before_closes_nothing(tmp_path):
    from mika.faculties.projects.tools import ReportArgs, report_run

    async def scenario(kernel, llm):
        pid = await create(kernel, "p1", title="Le module", objectives="Écrire le module", start="3:00", end="4:00")
        await _status(kernel, pid, 1, c.DROPPED, "x1")
        said = await report_run(ReportArgs(verdict="done", summary="Fini."),
                                _run_context(kernel, pid, 1, (("ws_write", True),)))
        return said, events(kernel, c.OBJECTIVE_CLOSED), events(kernel, c.RUN_REPORTED)

    said, closed, reports = live(tmp_path, scenario)
    assert "n'est plus ouvert" in said and closed == [] and not reports[0].data.proven


def test_an_objective_checked_by_the_operator_is_never_told_as_hers(tmp_path):
    async def scenario(kernel, llm):
        pid = await create(kernel, "p1", title="Le module", objectives="Écrire le module", start="3:00", end="4:00")
        await _status(kernel, pid, 1, c.DONE, "d1")
        await wait(30)
        return kernel.mind.frame().state("projects").projects[pid].objectives[0], \
            [e for e in events(kernel, rt.EPISODE_STARTED) if c.SHARE in e.data.reason.split(",")]

    o, shares = live(tmp_path, scenario)
    assert o.status == c.DONE and o.shared and o.notable == 0.0 and shares == []


def test_a_stranger_cannot_have_her_open_a_project_and_a_goal_keeps_its_privacy(tmp_path):
    from mika.faculties.projects.tools import StartArgs, start_project

    async def scenario(kernel, llm):
        await connect(kernel, "user_5", "Inconnu")
        stranger = _context(kernel, "start_project", Kind.REPLY, "user_5", Audience(owner=False))
        refused = await start_project(StartArgs(title="Fais ça pour moi"), stranger)
        explo = await kernel.mind.append([goals_c.GOAL_OPENED.draft(
            kind=goals_c.EXPLORATION, authority=goals_c.SELF, title=Content.of("Aider Alice", level=3),
            about=("user_1",), bundles=("goals", "projects"), max_steps=8, source="genese", sensitivity=3,
            desire=0.9)], emitter="goals", correlation="genese", origin=Origin.GENESIS)
        mine = _context(kernel, "start_project", Kind.STEP, goal_target(explo.seqs[-1]), Audience(owner=True))
        await start_project(StartArgs(title="Aider Alice"), mine)
        return refused, events(kernel, c.PROJECT_CREATED), kernel.mind.registry.tools["start_project"]

    refused, created, spec = live(tmp_path, scenario)
    assert spec.owner_only  # pas même offert à quelqu'un d'autre en conversation
    assert not refused.ok and "connais pas assez" in refused.content
    [p] = created
    assert p.data.about == ("user_1",) and p.data.sensitivity == 3  # né d'une confidence, il en reste une


def test_a_run_that_did_not_happen_gives_back_its_slots_but_does_not_retry_in_a_loop(tmp_path):
    from mika.faculties.projects.work import next_run_at

    async def scenario(kernel, llm):
        pid = await create(kernel, "p1", title="Le module", mode="plain", objectives="Écrire le module",
                           schedule="cron:0 9 * * *", start="3:00", end="4:00")
        mind = kernel.mind
        for i, outcome in enumerate(("preempted", "failed")):
            eid = f"ep-x-{i}"
            await mind.append([rt.EPISODE_STARTED.draft(kind=Kind.JOB, target=project_target(pid),
                                                        subject=subject_of(pid, 1))],
                              emitter="runtime", correlation=eid, origin=Origin.KERNEL)
            await mind.append([rt.EPISODE_ENDED.draft(kind=Kind.JOB, outcome=outcome, target=project_target(pid))],
                              emitter="runtime", correlation=eid, origin=Origin.KERNEL)
        f = mind.frame()
        s = f.state("projects")
        return s.projects[pid], s, next_run_at(s.projects[pid], s, f), f.now

    p, s, due, now = live(tmp_path, scenario, start=at_paris(2026, 9, 29, 9, 0))
    assert p.runs == 0 and p.runs_at == () and p.last_run_at == 0  # aucune n'a eu lieu
    assert len(s.runs_at) == 1  # la préemption rend sa place dans l'heure ; la panne, qui a coûté, non
    assert p.tried_at == now and p.failures == 1
    assert due is None or due >= p.tried_at + params(None).run_spacing_us  # pas de relance en boucle


def test_a_constant_cadence_counts_from_the_start_of_its_pass(tmp_path):
    from mika.faculties.projects.tools import ReportArgs, report_run

    async def scenario(kernel, llm):
        pid = await create(kernel, "p1", title="Entretien", constants="Relire le code", cadence_hours="2",
                           start="3:00", end="4:00")
        start = await kernel.mind.append([rt.EPISODE_STARTED.draft(
            kind=Kind.WORK, target=project_target(pid), subject=subject_of(pid, 1))],
            emitter="runtime", correlation="ep-pass", origin=Origin.KERNEL)
        await wait(20)  # le passage dure vingt minutes
        ctx = _run_context(kernel, pid, 1, (("ws_write", True),))
        ctx.episode_id = "ep-pass"
        await report_run(ReportArgs(verdict="done", summary="Relu."), ctx)
        return start, kernel.mind.frame().state("projects").projects[pid].objectives[0]

    start, o = live(tmp_path, scenario)
    began = start.root.at
    assert o.passed_at == began and o.passes == 1  # la cadence ne dérive pas de la durée du passage


def test_living_objectives_are_capped_not_the_history_and_decisions_in_force_are_kept(tmp_path):
    from mika.faculties.projects.faculty import DECISIONS_KEPT, OBJECTIVES_HISTORY, OBJECTIVES_KEPT

    async def scenario(kernel, llm):
        pid = await create(kernel, "p1", title="Le module", objectives="Écrire le module", start="3:00", end="4:00")
        drafts = []
        for i in range(2, OBJECTIVES_KEPT + 40):
            drafts.append(OBJECTIVE_ADDED.draft(project=pid, objective=i, text=Content.of(f"o{i}", level=0)))
        await kernel.mind.append(drafts[:OBJECTIVES_KEPT - 1], emitter="projects", correlation="o",
                                 origin=Origin.GENESIS)
        full = kernel.mind.frame().state("projects").projects[pid]
        for o in full.objectives[:30]:
            await _status(kernel, pid, o.id, c.DONE, f"d{o.id}")
        await kernel.mind.append(drafts[OBJECTIVES_KEPT - 1:], emitter="projects", correlation="o2",
                                 origin=Origin.GENESIS)
        decided = [DECIDED.draft(project=pid, decision=i, title=Content.of(f"d{i}", level=0),
                                 choice=Content.of("x", level=0)) for i in range(1, DECISIONS_KEPT + 2)]
        await kernel.mind.append(decided, emitter="projects", correlation="d", origin=Origin.GENESIS)
        return full, kernel.mind.frame().state("projects").projects[pid]

    full, after = live(tmp_path, scenario)
    assert len(full.objectives) == OBJECTIVES_KEPT
    living = [o for o in after.objectives if o.status == c.OPEN]
    assert len(living) == OBJECTIVES_KEPT and len(after.objectives) <= OBJECTIVES_HISTORY  # d'autres ont pu entrer
    assert len(after.decisions) == DECISIONS_KEPT and all(d.status == c.IN_FORCE for d in after.decisions)
    assert [d.id for d in after.decisions][:2] == [1, 2]  # aucune décision en vigueur n'est tombée


def test_her_mailbox_enters_a_run_only_when_the_project_has_it(tmp_path):
    from mika.plugins.email import for_owner

    def frame_of(kind: str, bundles: str) -> Frame:
        return Frame(None, 0, None, None, EpisodeRef("e", kind, target=project_target(1),
                                                     attrs=FrozenDict({"args": FrozenDict({"bundles": bundles})})))

    assert not for_owner(frame_of(Kind.WORK, "projects,workshop,memory"))
    assert not for_owner(frame_of(Kind.JOB, "projects,workshop"))
    assert for_owner(frame_of(Kind.JOB, "projects,workshop,email"))
    assert for_owner(Frame(None, 0, None, None, EpisodeRef("e", Kind.STEP, target="goal:1")))


def test_effects_of_an_archived_project_no_longer_run():
    from mika.faculties.projects.atelier import networked, push
    from mika.faculties.projects.faculty import Project, ProjectsState
    from mika.kernel.state import FrozenDict as FD

    archived = ProjectsState(projects=FD({7: Project(7, "t", c.USER, created_at=0, status=c.ARCHIVED)}))

    class At:
        def state(self, owner):
            return archived

    atelier = Atelier(token="jeton")
    ports = {"workshop": atelier, "frame": lambda: At()}
    ran = asyncio.run(networked({"project": 7, "argv": ["pip", "install", "x"]}, project_target(7), ports))
    sent = asyncio.run(push({"project": 7, "url": "https://github.com/a/b.git", "sha": "abc"}, project_target(7),
                            ports))
    assert ran == (False, "refusé : ce projet est archivé") and sent[0] is False and atelier.pushed == []


def test_a_paused_project_does_not_tell_what_it_finished(tmp_path):
    from mika.faculties.projects.work import _share

    async def scenario(kernel, llm):
        pid = await create(kernel, "p1", title="Le module", objectives="Écrire le module", start="3:00", end="4:00")
        await kernel.mind.append([c.OBJECTIVE_CLOSED.draft(project=pid, objective=1, status=c.DONE,
                                                           title=Content.of("Écrire le module", level=0),
                                                           notable=0.9, mode=c.PERSONA)],
                                 emitter="projects", correlation="fin", origin=Origin.GENESIS)
        f = kernel.mind.frame()
        active = _share(f.state("projects"), f)
        got = await perform(kernel, "projects.pause", form(), by="user_1", subject=str(pid), nonce="p")
        assert got.ok, got
        f = kernel.mind.frame()
        return active, _share(f.state("projects"), f)

    active, paused = live(tmp_path, scenario)
    assert len(active) == 1 and paused == []


def test_a_suspended_old_project_goal_is_cancelled_too(tmp_path):
    from mika.faculties.goals.faculty import GOAL_PAUSED

    async def scenario(kernel, llm):
        gid = kernel.mind.head + 1  # ouvert et suspendu d'un même commit : aucun processus ne passe entre les deux
        got = await kernel.mind.append([goals_c.GOAL_OPENED.draft(
            kind=goals_c.PROJECT, authority=goals_c.USER, title=Content.of("Un ancien projet", level=1),
            owner="user_1", about=("user_1",), bundles=("goals",), max_steps=12, source="operator", sensitivity=1),
            GOAL_PAUSED.draft(goal=gid)], emitter="goals", correlation="ancien", origin=Origin.GENESIS)
        assert got.seqs[0] == gid
        suspended = kernel.mind.frame().state("goals").goals[gid].paused_at > 0
        await wait(5)
        return suspended, events(kernel, goals_c.GOAL_CLOSED), kernel.mind.frame().get(goals_c.LIVE)

    suspended, closed, alive = live(tmp_path, scenario)
    assert suspended and [e.data.status for e in closed] == [goals_c.CANCELLED] and alive == ()


def test_resumed_after_a_breakdown_it_can_break_down_again(tmp_path):
    """Les pannes rendent leur crédit (la dernière exécution réelle ne bouge pas) : la seconde pause ne doit
    pas être prise pour la première (même clé, dédoublonnée) — le projet resterait actif, en échec."""

    async def scenario(kernel, llm):
        llm.fail["project"] = 500
        pid = await create(kernel, "p1", title="Le module", objectives="Écrire le module")
        await wait(3 * 60)
        await kernel.lanes.join()
        got = await perform(kernel, "projects.reprendre", form(), by="user_1", subject=str(pid), nonce="r")
        assert got.ok, got
        await wait(3 * 60)
        await kernel.lanes.join()
        return events(kernel, PAUSED), kernel.mind.frame().state("projects").projects[pid]

    paused, project = live(tmp_path, scenario)
    assert len(paused) == 2 and project.status == c.PAUSED and project.last_run_at == 0


def test_blocked_reopened_and_blocked_again_after_the_same_number_of_runs(tmp_path):
    """Le cas exact de la boucle : rouvert, il rebloque après autant d'exécutions muettes que la première fois
    (même nombre d'exécutions, mêmes silences) — la seconde clôture doit s'écrire."""

    async def silent_runs(kernel, pid: int, tag: str) -> None:
        for i in range(params(None).silent_before_blocked):
            eid = f"ep-{tag}-{i}"
            await kernel.mind.append([rt.EPISODE_STARTED.draft(kind=Kind.JOB, target=project_target(pid),
                                                               subject=subject_of(pid, 1))],
                                     emitter="runtime", correlation=eid, origin=Origin.KERNEL)
            await wait(1)
            await kernel.mind.append([rt.EPISODE_ENDED.draft(kind=Kind.JOB, outcome="done",
                                                             target=project_target(pid))],
                                     emitter="runtime", correlation=eid, origin=Origin.KERNEL)
        await wait(3)

    async def scenario(kernel, llm):
        pid = await create(kernel, "p1", title="Le module", mode="plain", objectives="Écrire le module",
                           start="3:00", end="4:00")  # hors de sa plage : seules nos exécutions comptent
        await silent_runs(kernel, pid, "a")
        first = kernel.mind.frame().state("projects").projects[pid].objectives[0]
        await _status(kernel, pid, 1, c.OPEN, "r1")
        await silent_runs(kernel, pid, "b")
        return first, kernel.mind.frame().state("projects").projects[pid].objectives[0], \
            events(kernel, c.OBJECTIVE_CLOSED)

    first, second, closed = live(tmp_path, scenario)
    assert first.status == c.BLOCKED and first.runs == second.runs  # le même compte, la même situation
    assert second.status == c.BLOCKED and len(closed) == 2



# ── Ce qui compte comme un essai (BUG-8, ADR 0044) ────────────────────────


@pytest.mark.parametrize("purpose", [c.NEED, c.SHARE])
@pytest.mark.parametrize("ending,counts,why", [
    (("superseded", None), False, "la personne a écrit pendant qu'elle composait"),
    (("preempted", None), False, "interrompue"),
    (("abstained", "after"), False, "elle s'est ravisée (« pas maintenant »)"),
    (("abstained", None), True, "elle a choisi de se taire"),
    (("failed", None), True, "une panne"),
])
def test_asking_for_help_or_telling_counts_only_real_tries(purpose, ending, counts, why):
    """« J'ai besoin de toi pour… » devancé deux fois (la personne écrit pendant qu'elle compose) reste à dire ;
    deux silences choisis, non."""
    from mika.faculties.projects.faculty import (
        Objective,
        Project,
        ProjectsState,
        _ended,
        _started,
        with_project,
    )

    # une demande porte sur un objectif qui bloque, un récit sur un objectif mené à bout (lu sur l'objectif)
    status = c.BLOCKED if purpose == c.NEED else c.DONE
    o = Objective(id=1, text_ref="o", status=status, closed_at=at_paris(2026, 9, 28, 14, 0), notable=0.9)
    p = Project(id=1, title_ref="t", authority=c.USER, created_at=0, owner="user_1", objectives=(o,))
    s = initiative_ends((_started, _ended), with_project(ProjectsState(), p), params(None), purpose, subject_of(1, 1),
                         ending)
    got = s.projects[1].objectives[0]
    attempts = got.ask_attempts if purpose == c.NEED else got.share_attempts
    assert attempts == (2 if counts else 0), why


def test_an_initiative_is_a_request_or_a_story_by_its_subject_not_by_the_reasons_of_its_line():
    """Une initiative porte un seul sujet ; la ligne qui l'a lancée porte aussi les raisons des autres candidats vers
    la même personne (sonde du 2026-10-13 : un récit et deux demandes). Son sujet est une demande : dite, l'objectif
    est « demandé » — il n'est pas pris pour un récit parce qu'un récit figurait sur la ligne, et l'objectif raconté,
    lui, attend son tour."""
    from types import SimpleNamespace

    from mika.faculties.projects.faculty import (
        Objective,
        Project,
        ProjectsState,
        _started,
        _uttered,
        with_project,
    )

    t = at_paris(2026, 10, 13, 16, 9)
    done = Objective(id=1, text_ref="o1", status=c.DONE, closed_at=t - HOUR, notable=0.9)
    need = Objective(id=2, text_ref="o2", status=c.OPEN, need_ref="n2")
    p = Project(id=1, title_ref="t", authority=c.USER, created_at=0, owner="user_1", objectives=(done, need))
    cx = SimpleNamespace(params=params(None), facts=SimpleNamespace(get=lambda key: None))
    s = _started(with_project(ProjectsState(), p), SimpleNamespace(correlation="c", at=t, data=rt.EpisodeStarted(
        kind="INITIATIVE", target="user_1", reason=f"{c.SHARE},{c.NEED},greeting", subject=subject_of(1, 2))), cx)
    s = _uttered(s, SimpleNamespace(correlation="c", at=t + US, data=SimpleNamespace()), cx)
    told, asked = s.projects[1].objectives
    assert asked.asked and asked.asked_to == "user_1"  # la demande est dite : elle attend sa réponse
    assert not told.shared  # le récit n'a pas été fait : il reviendra


def test_her_own_project_stopped_by_breakdowns_is_said_to_her_owner_once(tmp_path):
    """Son projet de trading s'est arrêté après trois pannes, et elle n'en disait rien (2026-10-27). Un projet à elle
    mis en pause pour pannes devient une demande à sa propriétaire, par le chemin de ses demandes d'aide : ce qui
    s'est arrêté, la cause telle que la machine la dit — des faits, que son brief ne double pas d'une conduite
    (« demande-lui », « tu n'as pas à t'en excuser » : ADR 0154). Dite, elle ne la redit pas ; repris, le projet
    n'attend plus rien (ADR 0143)."""
    from types import SimpleNamespace

    from mika.faculties.projects.faculty import RESUMED, _resumed, _started, _uttered, stall_subject
    from mika.faculties.projects.prompt import _share_section
    from mika.faculties.projects.tools import StartArgs, start_project
    from mika.faculties.projects.work import _need

    async def scenario(kernel, llm):
        reply = _context(kernel, "start_project", Kind.REPLY, "user_1", Audience(owner=True))
        await start_project(StartArgs(title="Trading fictif", objectives=["Relever les cours"], tools=["forge"]), reply)
        pid = events(kernel, c.PROJECT_CREATED)[-1].seq
        await kernel.mind.append([PAUSED.draft(project=pid, reason="en panne", broke=True)], emitter="projects",
                                 correlation="panne", origin=Origin.KERNEL)
        frame = kernel.mind.frame()
        # en tête-à-tête avec Adrien, sa propriétaire : il peut tout entendre de ses projets à elle
        private = Audience(persons=("user_1",), public=False, level=4, witness_level=4, private_ok=True,
                           person="user_1", owner=True)
        asking = _context(kernel, "start_project", Kind.INITIATIVE, "user_1", private)
        asking.frame = asking.frame.with_episode(EpisodeRef(asking.episode_id, Kind.INITIATIVE, target="user_1",
                                                            attrs=FrozenDict({"subject": stall_subject(pid)})),
                                                 asking.frame.audience)
        p = frame.state("projects").projects[pid]
        body = _share_section(frame.state("projects"), asking.frame,
                              {"projects": {"texts": {p.title_ref: "Trading fictif"}}})
        return pid, _need(frame.state("projects"), frame), body, frame.state("projects")

    pid, candidates, body, s = live(tmp_path, scenario)
    [cand] = candidates
    assert cand.target == "user_1" and cand.reason == c.NEED and cand.args["subject"] == f"stalled:{pid}"
    brief = cand.args["brief:projects"]
    assert "s'est arrêté tout seul" in brief and "le relance" in brief
    assert "excuser" not in brief and "demande-lui" not in brief  # un fait, pas une conduite
    # que ce soit la machine, pas elle, la section du sujet le dit (une fois)
    assert "« Trading fictif » s'est arrêté" in body.content and "la machine qui a lâché" in body.content

    cx = SimpleNamespace(params=params(None), facts=SimpleNamespace(get=lambda key: None))
    t = s.projects[pid].stalled_at + MINUTE
    said = _started(s, SimpleNamespace(correlation="i", at=t, data=rt.EpisodeStarted(
        kind="INITIATIVE", target="user_1", reason=f"{c.NEED},greeting", subject=stall_subject(pid))), cx)
    said = _uttered(said, SimpleNamespace(correlation="i", at=t + US, data=SimpleNamespace()), cx)
    assert said.projects[pid].stall_asked  # dit : elle ne le redira pas
    resumed = _resumed(said, SimpleNamespace(at=t + HOUR, data=RESUMED.payload(project=pid, by="user_1")), cx)
    assert resumed.projects[pid].status == c.ACTIVE and not resumed.projects[pid].stalled_at


@pytest.mark.parametrize("ending,counts", [(("superseded", None), False), (("failed", None), True)])
def test_saying_a_stopped_project_counts_only_real_tries(ending, counts):
    """Comme ses autres demandes : devancée, elle reste à dire ; essayée pour de vrai, elle compte (ADR 0143)."""
    from mika.faculties.projects.faculty import (
        Project,
        ProjectsState,
        _ended,
        _started,
        stall_subject,
        with_project,
    )

    p = Project(id=1, title_ref="t", authority=c.SELF, created_at=0, owner="user_1", status=c.PAUSED,
                stalled_at=at_paris(2026, 9, 28, 14, 0))
    s = initiative_ends((_started, _ended), with_project(ProjectsState(), p), params(None), c.NEED, stall_subject(1), ending)
    assert s.projects[1].stall_attempts == (2 if counts else 0) and not s.projects[1].stall_asked


def test_two_projects_waiting_on_the_same_person_make_one_wish_not_a_double_one(tmp_path):
    """Deux projets qui attendent quelque chose de la même personne : une seule demande à la fois vers elle. Leurs
    envies s'additionnaient (19 contre un seuil de 9) pour un message qui n'en porte qu'une, et la seconde partait
    huit secondes après la première (sonde du 2026-10-13)."""
    from mika.faculties.projects.tools import ReportArgs, StartArgs, report_run, start_project
    from mika.faculties.projects.work import _need

    async def scenario(kernel, llm):
        reply = _context(kernel, "start_project", Kind.REPLY, "user_1", Audience(owner=True))
        for title in ("Suivre la bourse", "Suivre l'air de Lyon"):
            await start_project(StartArgs(title=title, objectives=["Relever"], tools=["forge"]), reply)
            pid = events(kernel, c.PROJECT_CREATED)[-1].seq
            oid = kernel.mind.frame().state("projects").projects[pid].objectives[0].id
            run = _context(kernel, "report_run", Kind.WORK, project_target(pid), Audience(owner=True))
            run.frame = run.frame.with_episode(EpisodeRef(run.episode_id, Kind.WORK, target=project_target(pid),
                                                          attrs=FrozenDict({"subject": subject_of(pid, oid)})),
                                               run.frame.audience)
            await report_run(ReportArgs(verdict="wait", summary="Il me faut quelque chose de toi.",
                                        needs_you="une clé d'API"), run)
        frame = kernel.mind.frame()
        waiting = [o for p in frame.state("projects").projects.values() for o in p.objectives if o.need_ref]
        return waiting, _need(frame.state("projects"), frame)

    waiting, candidates = live(tmp_path, scenario)
    assert len(waiting) == 2  # deux besoins, bien réels
    assert [cand.target for cand in candidates] == ["user_1"]  # une seule envie de le lui dire


def test_a_consigne_given_while_she_waits_is_the_answer_she_waited_for():
    """« Tu es d'accord pour resserrer le filtre ? » — « Oui, resserre-le » devient une consigne du projet : c'est la
    réponse. Elle ne l'attend plus (l'attente qu'elle s'était donnée tombe), ne la redemande pas, et son exécution
    suivante le lit (sonde du 2026-10-13 : elle attendait encore). Un nouveau besoin, lui, se redira."""
    from types import SimpleNamespace

    from mika.faculties.projects.faculty import (
        AMENDED,
        Objective,
        Project,
        ProjectsState,
        _amended,
        with_project,
    )
    from mika.faculties.projects.work import _needy

    t = at_paris(2026, 10, 13, 17, 11)
    o = Objective(id=4, text_ref="o4", status=c.OPEN, need_ref="n4", waiting_until=t + 2 * HOUR)
    p = Project(id=1, title_ref="t", authority=c.USER, created_at=0, owner="user_1", objectives=(o,))
    cx = SimpleNamespace(params=params(None), facts=SimpleNamespace(get=lambda key: None))
    before = with_project(ProjectsState(), p)
    assert _needy(before.projects[1].objectives[0], t, params(None))  # elle allait le redemander
    steer = AMENDED.payload(project=1, instruction=Content(ref="385.instruction"), by="user_1")
    after = _amended(before, SimpleNamespace(at=t, seq=385, correlation="c", data=steer), cx)
    got = after.projects[1].objectives[0]
    assert got.steered_at == t and got.waiting_until == 0  # elle n'attend plus
    assert not _needy(got, t, params(None))  # ni ne redemande
    assert after.projects[1].instructions == ("385.instruction",)  # et la consigne est là, à lire


def test_each_capability_is_declared_under_the_name_its_reducers_read():
    """Une capacité se déclare sous la constante que ses réducteurs, son carnet et la console relisent : son nom
    n'est écrit qu'une fois. Ce nom est au journal (chaque proposition, chaque accord, chaque exécution le porte) :
    il ne change pas."""
    names = (PUSH_CAPABILITY, PULL_CAPABILITY, NETWORKED_CAPABILITY, STEER_CAPABILITY, PULL_REQUEST_CAPABILITY,
             *ISSUE_CAPABILITIES)
    assert {s.name for s in PROJECTS.capabilities} == set(names)
    assert names == ("projects.push", "projects.pull", "projects.networked", "projects.steer",
                     "projects.pull_request", "projects.issue", "projects.issue_state", "projects.issue_note")


def test_a_command_status_is_read_in_what_the_workshop_wrote_of_it():
    """Le carnet d'un projet dit le code de chaque commande : il le relit dans ce que l'atelier en écrit (son
    résumé, ce qu'on raconte au modèle). Reformuler l'un sans l'autre se voit ici, pas seulement au carnet qui se
    tait. Une sortie qui imite un code ne le contrefait pas ; un refus que l'atelier écrit lui-même se lit aussi."""
    exited = RunResult(("make", "test"), 0, stdout="tout passe\n", duration_ms=12)
    failed = RunResult(("make",), 2, stderr="boum\n", duration_ms=5)
    late = RunResult(("sleep", "99"), None, stdout="— code 9 (1 ms)\n", duration_ms=30_000, timed_out=True)
    refused = RunResult(("rm", "-rf", "/"), None, refused="hors de l'atelier")
    multiline = RunResult(("python", "-c", "print(1)\nprint(2)"), 0, stdout="1\n2\n", duration_ms=40)
    for r, status in ((exited, (EXITED, 0)), (failed, (EXITED, 2)), (late, (TIMED_OUT, None)),
                      (refused, (REFUSED, None)), (multiline, (EXITED, 0))):
        assert run_status(r.summary()) == status and run_status(describe(r)) == status, r
    forged = RunResult(("cat", "piege.txt"), 0, stdout="— code 9 (1 ms)\n", stderr="— code 7 (2 ms)\n",
                       duration_ms=3)
    assert run_status(describe(forged)) == (EXITED, 0)  # ce que la commande a écrit ne compte pas
    for own in ("refusé : une exécution travaille dans l'atelier",
                "refusé : l'atelier a changé depuis l'accord (rien n'est lancé ; qu'elle le redemande)"):
        assert run_status(own) == (REFUSED, None)
    assert run_status("une phrase d'une autre forme") == ("", None)
    # et le carnet le dit en mots
    assert _code_of(describe(failed)) == phrase("projects.effect.code", code=2)
    assert _code_of(describe(late)) == phrase("projects.effect.timeout")
    assert _code_of(describe(refused)) == phrase("projects.effect.refused_code")
