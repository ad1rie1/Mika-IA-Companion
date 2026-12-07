"""Dans le fil pro, sur un projet en pull requests, l'atelier se place sur la branche de travail du fil dès sa
première lecture (ADR 0336) : lire avant d'écrire montrait la base, ou la branche d'un objectif, et la première
retouche changeait alors le fichier sous ses yeux. Ailleurs qu'au fil pro, ou déjà placé : une lecture ne prend rien."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from mika.contracts import projects as c
from mika.faculties.projects import atelier
from mika.faculties.projects.faculty import Project
from mika.kernel.faculty import ToolResult


class _Shop:
    def __init__(self, branch: str) -> None:
        self.on = branch

    def exists(self, project: int) -> bool:
        return True

    async def branch(self, project: int) -> str:
        return self.on


def _read(monkeypatch, *, branch: str, strand: bool, flow: str = c.FLOW_PR, refused: ToolResult | None = None):
    taken: list[int] = []
    p = Project(id=7, title_ref="t", authority=c.USER, created_at=0, remote="https://github.com/moi/outils.git",
                flow=flow)
    shop = _Shop(branch)

    async def take(ctx, project, port):
        taken.append(project.id)
        if refused is None:
            port.on = atelier.branch_of(None)
        return refused

    monkeypatch.setattr(atelier, "running_project", lambda ctx: (p, None))
    monkeypatch.setattr(atelier, "pro_strand", lambda frame: ("user_1", "calc") if strand else None)
    monkeypatch.setattr(atelier, "take_atelier", take)
    async def in_turn():
        return None

    ctx = SimpleNamespace(frame=SimpleNamespace(), ports={"workshop": shop}, in_turn=in_turn)
    got = asyncio.run(atelier._eyes(ctx))
    return got, taken, shop.on


def test_a_first_read_in_the_thread_places_the_workshop_on_its_work_branch(monkeypatch):
    got, taken, on = _read(monkeypatch, branch="main", strand=True)
    assert isinstance(got, tuple) and taken == [7] and on == atelier.branch_of(None)


def test_a_read_takes_nothing_once_placed_outside_the_thread_or_on_a_direct_project(monkeypatch):
    assert _read(monkeypatch, branch=atelier.branch_of(None), strand=True)[1] == []
    assert _read(monkeypatch, branch="work/objective-3", strand=False)[1] == []  # une exécution tient sa branche
    assert _read(monkeypatch, branch="main", strand=True, flow=c.FLOW_DIRECT)[1] == []


def test_a_workshop_busy_elsewhere_says_why_instead_of_showing_another_branch(monkeypatch):
    busy = ToolResult(ok=False, content="occupé")
    got, taken, on = _read(monkeypatch, branch="work/objective-3", strand=True, refused=busy)
    assert got is busy and taken == [7] and on == "work/objective-3"
