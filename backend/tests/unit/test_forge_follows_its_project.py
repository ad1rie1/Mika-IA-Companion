"""Une app suit son projet, et rallumée sans lui elle devient autonome (ADR 0396).

- son projet archivé, elle s'arrête ; rendu, elle repart — sauf si un opérateur l'avait arrêtée ;
- rallumée ou réécrite entre-temps, elle n'a plus de projet : ses outils servent de nouveau, et ce qu'elle trouve se
  dit encore à la personne qu'il concernait, jamais au premier venu ;
- son projet en pause, elle tourne ; si elle casse, la personne l'apprend.
"""

from __future__ import annotations

from types import SimpleNamespace

from mika.contracts import forge as forge_c
from mika.contracts import projects as c
from mika.kernel.events import Content, Origin
from mika.kernel.state import FrozenDict
from mika.plugins.forge import (
    BREAKAGE,
    SWITCHED,
    WRITTEN,
    App,
    concerns,
    outcomes,
    params,
    stopped,
    unattended,
)
from mika.plugins.forge.access import APP_VITAL, app_lines
from mika.plugins.forge.prompt import _news
from mika.plugins.forge.signals import told_to
from mika.runtime.operations import perform
from mika.vocab.access import ALONE, OWNER, PERSON, SELF
from mika.vocab.phrasebook import phrase
from tests.unit.test_projects import live


async def opened(kernel, *, owner: str = "", about: tuple[str, ...] = ("user_1",)) -> int:
    """Un projet à elle, ou confié par ``owner``, qui parle de ``about``."""
    done = await kernel.mind.append([c.PROJECT_CREATED.draft(
        title=Content.of("Veiller sur un cargo", level=2), authority=c.USER if owner else c.SELF, owner=owner or None,
        source="conversation", sensitivity=2, about=about)], emitter="projects", correlation="genese",
        origin=Origin.GENESIS)
    return done.seqs[-1]


async def say(kernel, emitter: str, *drafts, origin: Origin = Origin.GENESIS) -> None:
    await kernel.mind.append(list(drafts), emitter=emitter, correlation="genese", origin=origin)


def app(name: str, project: int = 0, version: int = 1):
    return WRITTEN.draft(app=name, version=version, title=name.title(), project=project, schedule="manual",
                         signals=(20, 5, 60))


def seen(kernel, name: str) -> App:
    return kernel.mind.frame().state("forge").apps[name]


def test_an_app_stops_with_its_project_and_comes_back_with_it(tmp_path):
    async def scenario(kernel, llm):
        pid = await opened(kernel)
        await say(kernel, "forge", app("veille", pid), app("retenue", pid), app("libre"))
        await say(kernel, "forge", SWITCHED.draft(app="retenue", state="disabled"), origin=Origin.EXTERNAL)
        archived = c.PROJECT_ARCHIVED.draft(project=pid, by="self", ending="dropped")
        await say(kernel, "projects", archived)
        closed = {n: seen(kernel, n) for n in ("veille", "retenue", "libre")}
        lines = app_lines(kernel.mind.frame(), closed["veille"])
        await say(kernel, "projects", archived)  # archivé deux fois : rien de plus
        await say(kernel, "projects", c.PROJECT_RESTORED.draft(project=pid))
        return pid, closed, lines, {n: seen(kernel, n) for n in closed}

    pid, closed, lines, back = live(tmp_path, scenario)
    assert not closed["veille"].enabled and closed["veille"].closed
    assert stopped(closed["veille"]) == phrase("forge.tools.stopped.closed")
    assert lines == ((), c.CLOSED)  # son projet archivé, elle n'est ouverte à personne
    assert closed["libre"].enabled and not closed["libre"].closed  # une app sans projet n'en sait rien
    assert back["veille"].enabled and back["veille"].project == pid and not back["veille"].closed
    assert not back["retenue"].enabled and back["retenue"].held  # arrêtée par un opérateur : elle le reste


def test_started_again_without_its_project_it_lives_alone_and_keeps_its_person(tmp_path):
    """Le 22 novembre 2026 : la veille archivée, puis son app rallumée dix minutes après pour autre chose. Ses outils
    étaient fermés à tous, et sa nouvelle partait vers la première propriétaire de la liste."""
    async def scenario(kernel, llm):
        pid = await opened(kernel, about=("alice",))
        await say(kernel, "forge", app("rallumee", pid), app("reecrite", pid), app("ailleurs", pid))
        await say(kernel, "projects", c.PROJECT_ARCHIVED.draft(project=pid, by="self", ending="dropped"))
        other = await opened(kernel)
        await say(kernel, "forge", SWITCHED.draft(app="rallumee", state="enabled"), app("reecrite", pid, 2),
                  app("ailleurs", other, 2))
        await say(kernel, "projects", c.PROJECT_RESTORED.draft(project=pid))  # il n'a plus d'app à rendre
        frame = kernel.mind.frame()
        return other, {n: (a := seen(kernel, n), app_lines(frame, a), told_to(frame, a)) for n in
                       ("rallumee", "reecrite", "ailleurs")}

    other, got = live(tmp_path, scenario)
    for name in ("rallumee", "reecrite"):
        one, (rows, _), told = got[name]
        assert one.enabled and not one.project and not one.closed
        assert rows == APP_VITAL  # le projet était à elle : ses propriétaires et elle seule
        assert told == (("alice",), 2)  # la personne et le niveau du projet, pas la première propriétaire
    one, _, told = got["ailleurs"]
    assert one.project == other and one.enabled and not one.kin and told[0] == ("user_1",)  # elle a emménagé


def test_an_app_from_a_confided_project_opens_to_that_person_only(tmp_path):
    async def scenario(kernel, llm):
        pid = await opened(kernel, owner="alice", about=("alice",))
        await say(kernel, "forge", app("comptes", pid))
        await say(kernel, "projects", c.PROJECT_ARCHIVED.draft(project=pid, by="user_1"))
        got = await perform(kernel, "forge.activer", {}, by="user_1", subject="comptes", nonce="a1")
        frame = kernel.mind.frame()
        return got, seen(kernel, "comptes"), app_lines(frame, seen(kernel, "comptes"))[0]

    got, one, rows = live(tmp_path, scenario)
    assert got.ok and "sans projet" in got.message
    assert one.enabled and not one.project
    assert [r.who for r in rows] == [(PERSON + "alice",), (SELF,)] and rows[0].read == ALONE
    assert not any(OWNER in r.who for r in rows)


def test_a_broken_app_whose_project_is_paused_is_told_to_its_person(tmp_path):
    async def scenario(kernel, llm):
        pid = await opened(kernel)
        await say(kernel, "forge", app("veille", pid))
        out = {}
        call = SimpleNamespace(ok=False, error="HTTP 503", emits=(), signals=())
        for status in (c.ACTIVE, c.PAUSED):
            frame = kernel.mind.frame()
            one = seen(kernel, "veille")
            p = params(frame.env.params_of("forge", frame.root)).model_copy(update={"breaker": 1})
            out[status] = outcomes("veille", one, [call], frame.now, p, concern=concerns(frame, one),
                                   tell=unattended(frame, one))
            if status == c.ACTIVE:
                got = await perform(kernel, "projects.pause", {}, by="user_1", subject=str(pid), nonce="p1")
                assert got.ok, got
        await say(kernel, "forge", *out[c.PAUSED])
        frame = kernel.mind.frame()
        state = frame.state("forge")
        await say(kernel, "forge", SWITCHED.draft(app="veille", state="enabled"))
        return out, state, _news(state, frame), kernel.mind.frame().state("forge").news

    out, state, said, mended = live(tmp_path, scenario)
    public = {k: next(d.data for d in v if d.type.name == forge_c.SIGNALED.name) for k, v in out.items()}
    assert public[c.ACTIVE].about == ()  # actif, son projet la répare : elle n'a rien à en dire
    assert public[c.PAUSED].about == ("user_1",) and public[c.PAUSED].sensitivity >= 2
    assert state.news["veille" + BREAKAGE].about == ("user_1",) and "veille" not in state.news
    [cand] = said
    assert cand.target == "user_1" and "en panne" in cand.args["brief:forge"] and "Veille" in cand.args["brief:forge"]
    assert mended == FrozenDict()  # relancée : ce n'est plus à dire
