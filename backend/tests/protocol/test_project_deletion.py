"""Supprimer un projet archivé (ADR 0341) : seulement archivé, par qui peut le restaurer ; il sort de l'état, ses
projections le retirent, ses textes et les traces de ses épisodes s'effacent, son atelier part, et les projets qui le
lisaient s'en détachent. Le journal garde ses enveloppes."""

from __future__ import annotations

import asyncio

from sqlalchemy import func, select

from mika.contracts import projects as c
from mika.faculties.projects import actions
from mika.faculties.projects.faculty import (
    Ask,
    Objective,
    Project,
    ProjectsState,
    Run,
    Stir,
    Tie,
    detached,
    names_project,
)
from mika.faculties.projects.tracker import items_table
from mika.kernel.state import FrozenDict
from tests.protocol.test_moi_mail import post
from tests.protocol.test_moi_project_activity import _life
from tests.protocol.test_moi_projects import P, _get, _project
from tests.protocol.test_web import world  # noqa: F401 — fixture partagée


def _rows(store, pid: int) -> int:
    t = items_table("")
    return int(store.query_mind(select(func.count()).select_from(t).where(t.c.project == pid))[0][0])


def test_an_archived_project_is_deleted_with_everything_it_kept(world):  # noqa: F811
    client, live, _ = world
    pid, rid = _life(client, live)
    kernel, store = live.kernel, live.kernel.mind.store
    assert post(client, f"/projets/{pid}/supprimer", {}).status_code == 404  # vivant : on l'archive d'abord
    p = _project(live, pid)
    reported = [f"{e.seq}.summary" for e in store.latest([c.RUN_REPORTED.name], 20, where=("project", pid))]
    assert reported and store.content(reported) and store.content([p.title_ref]) and _rows(store, pid) > 0
    assert pid in _project(live, rid).reads

    async def traced() -> None:  # la trace d'une de ses exécutions, écrite comme le runner l'écrit
        kernel.traces.record("ep-2", kernel.mind.clock.now(), "work", f"project:{pid}", {"prompt": "x"})
        await kernel.traces.flush()

    client.portal.call(traced)
    assert kernel.traces.get("ep-2") is not None
    atelier = kernel.ports["workshop"]
    client.portal.call(atelier.write, pid, "a.py", "x = 1\n")
    assert atelier.exists(pid)

    assert post(client, f"/projets/{pid}/archiver", {}).status_code == 200
    item = next(x for x in _get(client, "/archives")["items"] if x["id"] == pid)
    assert item["delete"] == {"can": True, "why": ""}
    r = post(client, f"/projets/{pid}/supprimer", {})
    assert r.status_code == 200, r.text

    s = kernel.mind.frame().state("projects")
    assert pid not in s.projects and pid not in s.projects[rid].reads
    assert all(t.target != pid for t in s.projects[rid].ties) and pid not in s.strands.values()
    # ses textes, son registre, les traces de ses épisodes : effacés ; le journal garde ses enveloppes
    assert not store.content(reported) and not store.content([p.title_ref]) and _rows(store, pid) == 0
    assert store.get_events([pid]) and store.latest([c.RUN_REPORTED.name], 20, where=("project", pid))
    assert kernel.traces.get("ep-2") is None
    for _ in range(200):  # son atelier part après le commit, par un effet
        if not atelier.exists(pid):
            break
        client.portal.call(asyncio.sleep, 0.02)
    assert not atelier.exists(pid)
    # il n'existe plus nulle part ; celui qui le lisait, si
    assert all(x["id"] != pid for x in _get(client, "/archives")["items"])
    assert client.get(f"{P}/{pid}").status_code == 404
    assert client.get(f"{P}/{rid}").status_code == 200
    assert post(client, f"/projets/{pid}/supprimer", {}).status_code == 404  # redit : il n'est plus là


def test_another_project_lets_go_of_a_deleted_one():
    """Ses liens, ses demandes, les déclencheurs et les causes qui le nommaient tombent ; un objectif « sur événement
    seulement » à qui il n'en reste aucun repasse à sa cadence ; le reste ne bouge pas."""
    o = Objective(id=1, text_ref="", kind=c.CONSTANT, on=("project:7:commit", "project:8:done", "app:veille"),
                  stirred=(Stir(1, "ask:7"), Stir(2, "project:8:commit")), only_on_event=True)
    only = Objective(id=2, text_ref="", kind=c.CONSTANT, on=("project:7:commit",), only_on_event=True)
    q = Project(id=9, title_ref="", authority=c.SELF, created_at=1, reads=(7, 8), plan_reads=(7,), ties=(Tie(7), Tie(8)), direct=(7,),
                asks=(Ask(7, "a"), Ask(8, "b")), objectives=(o, only))
    got = detached(q, 7)
    assert got.objectives[0].only_on_event and (got.objectives[1].on, got.objectives[1].only_on_event) == ((), False)
    assert (got.reads, got.plan_reads, got.direct) == ((8,), (), ())
    assert [t.target for t in got.ties] == [8] and [a.target for a in got.asks] == [8]
    assert got.objectives[0].on == ("project:8:done", "app:veille")
    assert [x.key for x in got.objectives[0].stirred] == ["project:8:commit"]
    assert detached(got, 7) is got  # plus rien de lui : le même projet
    assert names_project("project:7:commit", 7) and names_project("ask:7", 7)
    assert not names_project("project:17:commit", 7) and not names_project("app:veille", 7)


def test_a_project_still_at_work_or_hosting_an_app_is_not_deleted():
    """Seulement archivé, ni une exécution ni un fil pro dans son atelier, ni une app qui y vit."""

    class Frame:
        def __init__(self, apps=()):
            self.apps = apps

        def get(self, key):
            return self.apps

    class App:
        name, project = "veille", 3

    archived = Project(id=3, title_ref="", authority=c.SELF, created_at=1, status=c.ARCHIVED)
    s = ProjectsState(projects=FrozenDict({3: archived}))
    assert actions.deletion_refusal(s, Frame(), archived) == ""
    assert actions.deletion_refusal(s, Frame(), Project(id=3, title_ref="", authority=c.SELF, created_at=1)) == actions.NOT_ARCHIVED
    busy = ProjectsState(projects=s.projects, running=FrozenDict({"ep": Run(3, 1, "run")}))
    assert actions.deletion_refusal(busy, Frame(), archived) == actions.BUSY
    held = ProjectsState(projects=s.projects, holders=FrozenDict({3: "ep-pro"}))
    assert actions.deletion_refusal(held, Frame(), archived) == actions.BUSY
    assert "veille" in actions.deletion_refusal(s, Frame((App(),)), archived)
