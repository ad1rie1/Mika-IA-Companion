"""Le fil pro (ADR 0336) : un projet se crée et se travaille dans un fil de travail du mode pro.

Un fil de travail du mode pro (ADR 0164) peut être **dans un projet** : elle y entre (``project_enter``, dans
``strands_tools.py``), ou elle l'y crée (``create_project`` et ``start_project``, en mode pro, y entrent d'office). Le
fil le garde (``projects.strand_entered``, réduit ici dans ``ProjectsState.strands``) jusqu'à ce qu'elle en sorte ou
en change.

Dans ce fil, chacune de ses réponses travaille ce projet comme une exécution sans objectif visé (un réveil par API,
ADR 0068) : la section du projet, l'arbre de son atelier, ses outils — l'atelier, la documentation, le registre, le
plan, son carnet et ses décisions. Elle enregistre ce qui tient (``ws_commit``) au lieu de conclure par
``report_run``. Que ces outils aient prise se lit d'ici (``holds``, la condition ``ToolSpec.here`` de chacun) : en
exécution, toujours ; en réponse, dans un fil de travail du mode pro — même sans projet encore, car elle peut le
créer ou y entrer au milieu de sa réponse, et l'offre d'un épisode se fixe à son départ : chacun résout le projet à
l'appel (``running_project``) et dit sinon d'y entrer d'abord. Ils ne sont en main (hors du catalogue) que dans un
fil déjà dans un projet à son départ (``strand_scope``). Un projet en pause s'y travaille aussi : la pause arrête le
travail de fond, pas celui qu'on lui demande.

**Ce qui ne se casse pas.**

- Seulement en mode pro, dans un fil de travail, en privé, et sur un projet vivant que la personne en face pilote en
  modification (``access.steering``) — relu à chaque offre et à chaque appel : un droit retiré, et le fil n'a plus
  prise sur lui.
- L'atelier n'a qu'un occupant : avant d'y écrire, d'y lancer un programme ou d'en faire sortir quelque chose, la
  réponse prend le bail d'une exécution du projet (``take_atelier``, ``ToolContext.hold``) et le garde jusqu'à son
  règlement — une exécution de fond en cours lui cède ; une autre réponse qui le tient ne cède pas, et l'outil le dit.
  Une exécution attend la fin de la réponse ; la file réseau et les récupérations aussi (``faculty.occupied``). Sur
  un projet en pull requests, l'atelier se place d'abord sur la branche de travail sans objectif, jamais la base.
- Ce qui sort de la machine reste une capacité, proposée après le commit. Dans ce fil, rien ne se met en file
  d'attente : la commande ou l'envoi est proposé tout de suite — sur accord, par une carte dans la conversation quand
  c'est l'une de ses propriétaires en face (``decider``), sinon par l'opérateur dans la console —, et l'outil attend
  dans la boucle ce qu'il est devenu (``settled``, comme un service : ADR 0165). Ce qui en revient est cité.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

from mika.contracts import projects as c
from mika.contracts import runtime as rt
from mika.faculties.projects.access import steering
from mika.faculties.projects.faculty import (
    NETWORK_OUT_KEPT,
    OUT_DONE,
    OUT_REFUSED,
    PROJECTS,
    Project,
    ProjectsState,
    branch_of,
    by_pulls,
    live,
    outgoing,
)
from mika.kernel.builtin import BOOT, LEASE_ACQUIRED, LEASE_RELEASED
from mika.kernel.clock import MINUTE, US
from mika.kernel.episode import EpisodeScope
from mika.kernel.events import Payload
from mika.kernel.faculty import ToolResult
from mika.kernel.frame import Frame
from mika.kernel.prompt import cited
from mika.kernel.state import FrozenDict
from mika.vocab.episodes import PRO, PROJECT_KINDS, Kind
from mika.vocab.phrasebook import phrase


def strand_key(handle: str, strand: str) -> str:
    """La clé d'un fil de travail dans ``ProjectsState.strands`` : son adresse et son identifiant (ADR 0164)."""
    return f"{handle}\n{strand}"


class StrandEntered(Payload):
    """Un fil de travail du mode pro entre dans un projet (``project`` : son numéro), ou en sort (0). Aucun texte :
    l'adresse et le fil, comme une connexion les porte."""

    handle: str
    strand: str
    project: int = 0


STRAND_ENTERED = PROJECTS.event("strand_entered", StrandEntered)


@PROJECTS.reducer(STRAND_ENTERED)
def _entered(s: ProjectsState, e, cx) -> ProjectsState:
    key = strand_key(e.data.handle, e.data.strand)
    if e.data.project:
        return replace(s, strands=s.strands.set(key, e.data.project))
    return replace(s, strands=s.strands.delete(key)) if key in s.strands else s


# Qui tient l'atelier (``ProjectsState.holders``, lu par ``faculty.occupied``) : le bail d'une exécution du projet, que
# prend aussi une réponse du fil qui y écrit (``take_atelier``). Lu des baux du noyau, rendu par celui qui le tient
# seulement ; un démarrage fait tomber les baux, et eux avec.

#: le début du nom du bail de l'atelier d'un projet (``c.run_lease``), suivi de son numéro
LEASE_HEAD = c.run_lease(0).removesuffix("0")


def lease_project(resource: str) -> int | None:
    """Le projet dont ``resource`` est le bail de l'atelier ; ``None`` pour tout autre bail."""
    tail = resource.removeprefix(LEASE_HEAD) if resource.startswith(LEASE_HEAD) else ""
    return int(tail) if tail.isdigit() else None


@PROJECTS.reducer(LEASE_ACQUIRED)
def _held(s: ProjectsState, e, cx) -> ProjectsState:
    pid = lease_project(e.data.resource)
    return replace(s, holders=s.holders.set(pid, e.data.holder)) if pid is not None else s


@PROJECTS.reducer(LEASE_RELEASED)
def _freed(s: ProjectsState, e, cx) -> ProjectsState:
    pid = lease_project(e.data.resource)
    if pid is None or s.holders.get(pid) != e.data.holder:
        return s
    return replace(s, holders=s.holders.delete(pid))


@PROJECTS.reducer(BOOT)
def _booted(s: ProjectsState, e, cx) -> ProjectsState:
    return replace(s, holders=FrozenDict()) if s.holders else s


def pro_strand(frame: Frame | None) -> tuple[str, str] | None:
    """L'adresse et le fil de travail où elle répond en mode pro, en privé ; ``None`` ailleurs (la conversation
    ordinaire, un salon, une initiative, une exécution, une console qui juge sans ce qu'elle vit)."""
    ep = frame.episode if frame is not None else None
    if ep is None or ep.kind != Kind.REPLY or not ep.target or ep.attrs.get("mode") != PRO:
        return None
    strand = ep.attrs.get("strand")
    if not strand or ep.attrs.get("room"):
        return None
    return ep.target, str(strand)


def works_on(p: Project, frame: Frame) -> bool:
    """La personne en face peut-elle y travailler depuis son fil : un projet vivant qu'elle pilote en modification
    (son propriétaire, qui s'occupe d'elle, ou une ligne d'accès « modification »)."""
    return live(p) and steering(p, frame.audience, Kind.REPLY, frame) == c.STEER_EDIT


def strand_project(s: ProjectsState, frame: Frame | None) -> Project | None:
    """Le projet du fil pro où elle répond, s'il en a un et que la personne en face peut toujours y travailler."""
    here = pro_strand(frame)
    if here is None or frame is None:
        return None
    pid = s.strands.get(strand_key(*here))
    p = s.projects.get(pid) if pid else None
    return p if p is not None and works_on(p, frame) else None


def in_strand(audience: Any, kind: str, frame: Any = None) -> bool:
    """Seulement en réponse, dans un fil de travail du mode pro (ADR 0336), qu'il soit déjà dans un projet ou non.

    ``ToolSpec.here`` de ``project_enter`` et de ``ws_commit`` (une exécution enregistre par son compte rendu). Sans
    ce qu'elle vit (une console qui juge), une réponse n'a pas de fil."""
    return kind == Kind.REPLY and pro_strand(frame) is not None


def holds(audience: Any, kind: str, frame: Any = None) -> bool:
    """Seulement pendant une exécution de projet, ou en réponse dans un fil de travail du mode pro (ADR 0336).

    ``ToolSpec.here`` d'un outil de travail sur un projet : dans le fil, il résout le projet à l'appel."""
    return kind in PROJECT_KINDS or in_strand(audience, kind, frame)


#: les sortes d'épisode d'un outil de travail sur un projet : ses exécutions, et la réponse du fil pro (``holds``)
WORKING = [*PROJECT_KINDS, Kind.REPLY]


#: les lots en main d'une réponse dans un fil qui travaille sur un projet : ceux d'une exécution, hors la mémoire, que
#: la réponse a déjà
IN_HAND = frozenset({"projects", "workshop"})


def strand_scope(frame: Frame, req: Any, audience: Any = None) -> EpisodeScope:
    """Ce qu'une réponse du fil pro tient en plus de sa politique (``pipeline.ScopeOf``, que la composition branche
    sur le runner) : ses outils de travail en main, quand son fil est dans un projet vivant que la personne en face
    pilote toujours en modification. Le bail de l'atelier, elle le prend en y écrivant (``take_atelier``)."""
    none = EpisodeScope()
    if getattr(req, "kind", None) != Kind.REPLY or getattr(req, "mode", "") != PRO or getattr(req, "room", None):
        return none
    handle, strand = getattr(req, "target", None), getattr(req, "strand", None)
    if not handle or not strand or audience is None:
        return none
    s: ProjectsState = frame.state("projects")
    pid = s.strands.get(strand_key(handle, strand))
    p = s.projects.get(pid) if pid else None
    if p is None or not live(p) or steering(p, audience, Kind.REPLY, frame) != c.STEER_EDIT:
        return none
    return EpisodeScope(in_hand=IN_HAND)


async def take_atelier(ctx: Any, p: Project, port: Any) -> ToolResult | None:
    """Avant qu'une réponse du fil pro écrive dans l'atelier, y lance un programme ou en fasse sortir quelque chose :
    rien ne doit déjà en sortir, elle en prend le bail (celui d'une exécution, gardé jusqu'à son règlement), et sur un
    projet en pull requests l'atelier se place sur la branche de travail sans objectif, jamais la base. ``None`` :
    c'est à elle ; sinon, pourquoi pas maintenant. Une exécution tient le sien depuis son départ : rien à faire."""
    if pro_strand(ctx.frame) is None:
        return None
    if outgoing(p, ctx.frame.now):
        return ToolResult(ok=False, content=phrase("projects.strand.outgoing"))
    if not await ctx.hold(c.run_lease(p.id)):
        return ToolResult(ok=False, content=phrase("projects.strand.busy"))
    if by_pulls(p) and port is not None and port.exists(p.id):
        placed = await port.work_on(p.id, branch_of(None), stow=phrase("projects.commit.stowed"))
        if not placed.branch:
            return ToolResult(ok=False, content=phrase("projects.strand.commit_refused", why=placed.why or "?"))
    return None


def decider(frame: Frame, p: Project) -> str:
    """L'adresse à qui une carte demande, dans la conversation, l'accord que ce projet exige pour ce qui sort de la
    machine : la personne en face dans le fil pro, quand c'est l'une de ses propriétaires qui peut accepter une carte
    (en tête-à-tête, reconnue) ; vide sinon — l'opérateur en décide dans la console, comme pour une exécution."""
    here = pro_strand(frame)
    if here is None or not p.approval:
        return ""
    target, in_chat = rt.approval_route(frame.episode, frame.audience, "")
    return target if in_chat and target == here[0] else ""


def _outcome(frame: Frame, proposal: int) -> bool:
    return proposal in frame.state("projects").outcomes


#: ce que l'outil attend l'issue de sa proposition dans la boucle, au plus (secondes) : sous le délai après lequel la
#: session de la CLI de Claude Code est fauchée faute de nouvelles (11 minutes) — au-delà, elle continue sans elle
SETTLE_WAIT_S = 8 * MINUTE / US


async def settled(ctx: Any, proposal: int, *, done: Callable[[str], str]) -> ToolResult | str:
    """Attendre dans la boucle ce qu'est devenue cette proposition (refusée, partie et réussie ou en échec), au plus
    ``SETTLE_WAIT_S`` : ce qu'elle a rendu — venu d'ailleurs, donc cité —, ou qu'elle attend encore sa décision, ou
    tourne encore (rien ne se perd : elle partira, ou reviendra, sans elle). ``done`` : ce qu'elle dit quand c'est
    parti et réussi, de ce qui est revenu."""
    frame = await ctx.until(lambda f: _outcome(f, proposal), SETTLE_WAIT_S)
    if frame is None:
        undecided = any(v.proposal == proposal for v in ctx.mind.frame().get(rt.PENDING_EFFECTS))
        return phrase("projects.strand.waiting") if undecided else phrase("projects.strand.running")
    state, out = frame.state("projects").outcomes[proposal]
    if state == OUT_REFUSED:
        return ToolResult(ok=False, content=phrase("projects.strand.refused"))
    said = cited(out, NETWORK_OUT_KEPT) if out.strip() else "—"
    if state == OUT_DONE:
        return done(said)
    return ToolResult(ok=False, content=phrase("projects.strand.failed", out=said))


def entering(frame: Frame, project: int) -> Any:
    """Le fait d'entrer dans ce projet (0 : d'en sortir) depuis le fil pro où elle répond ; ``None`` hors d'un fil."""
    here = pro_strand(frame)
    if here is None:
        return None
    return STRAND_ENTERED.draft(handle=here[0], strand=here[1], project=project)
