"""Entrer dans un projet depuis un fil de travail du mode pro, ou en sortir (ADR 0336) : ``project_enter``.

Le fil garde le projet (``strands.py``) jusqu'à ce qu'elle en sorte ou en change. Elle ne peut y entrer que dans un
projet vivant que la personne en face pilote en modification ; le projet se nomme par son numéro, ou par les mots de
son titre quand un seul en partage le plus — jamais « le seul qu'il y a » : cela ne se devine pas.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from mika.faculties.projects.faculty import PROJECTS, ProjectsState
from mika.faculties.projects.strands import entering, in_strand, pro_strand, strand_key, works_on
from mika.faculties.projects.tool_common import contents_of, pointed
from mika.kernel.faculty import ToolResult
from mika.kernel.language import numbered, quoted
from mika.vocab.episodes import Kind
from mika.vocab.phrasebook import phrase

ENTER = "project_enter"
#: les projets qu'elle peut nommer, montrés quand elle n'en a nommé aucun : au plus tant
SHOWN = 12


class EnterArgs(BaseModel):
    project: str = Field(default="", max_length=200, description=phrase("projects.strand.enter_project"))


@PROJECTS.tool(ENTER, acts=True, description=phrase("projects.strand.enter"), label=phrase("projects.strand.enter_label"),
               args=EnterArgs, bundle="projects", episodes=[Kind.REPLY], here=in_strand)
async def project_enter(args: EnterArgs, ctx: Any) -> Any:
    frame = ctx.frame
    here = pro_strand(frame)
    if here is None:
        return ToolResult(ok=False, content=phrase("projects.strand.not_here"))
    s: ProjectsState = frame.state("projects")
    said = args.project.strip()
    if said in ("", "0"):
        if strand_key(*here) not in s.strands:
            return phrase("projects.strand.outside")
        await ctx.emit(entering(frame, 0))
        return phrase("projects.strand.left")
    options = sorted((p for p in s.projects.values() if works_on(p, frame)), key=lambda p: -p.id)
    texts = contents_of(ctx, [p.title_ref for p in options])
    rows = [(p.id, texts.get(p.title_ref, "")) for p in options]
    pid = pointed(said, rows)
    titles = dict(rows)
    if pid is None or pid not in titles:
        shown = "\n".join(f"- {numbered(i)} {quoted(t)}" for i, t in rows[:SHOWN]) or phrase("projects.strand.none_listed")
        return ToolResult(ok=False, content=phrase("projects.strand.unknown", said=said[:80], projects=shown))
    await ctx.emit(entering(frame, pid))
    return phrase("projects.strand.entered", id=pid, title=titles[pid])
