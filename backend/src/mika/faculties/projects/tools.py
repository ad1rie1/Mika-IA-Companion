"""Les outils des projets.

Pendant une exécution (``WORK`` ou ``JOB``) : ``report_run`` (le verdict, qui la
clôt), ``project_note`` (son carnet), ``project_decide`` (une décision
technique, qui peut en remplacer une autre), ``project_objective_add`` (un
objectif de plus). Son plan (``project_plan`` : ce qui conclut une séance de
cadrage, ou le revoir en cours de route — ADR 0145) vit dans
``framing_tools.py`` ; l'envoi au dépôt distant (``propose_push``), dans
``remote.py``. En conversation :
``create_project`` (un projet qu'on lui
confie — seulement quelqu'un qui s'occupe d'elle), ``start_project`` (un
projet à elle — aussi pendant une exploration qui s'avère plus grosse qu'une
envie). En conversation et dans un pas sur un but, jamais pendant une
exécution (ADR 0324 : découragée, une exécution conclut « blocked ») :
``project_close`` (clore un projet à elle). Le pilotage de
vive voix (``project_steer`` : un objectif de plus, une consigne, s'y mettre
maintenant, la pause, la reprise — jamais son cadre) vit dans ``steer.py``,
qui lit les aides d'ici (``their_words``…) et celles que partagent les outils (``tool_common.py`` : ``speaker``,
``contents_of``…).

**Ce qu'un projet lit des autres** (ADR 0257) se demande de deux façons :
``create_project`` le pose d'emblée (``reads`` : qui le confie en est le
propriétaire), et ``project_plan`` (``framing_tools.py``) le demande (``reads``) — le lien se pose
alors quand le propriétaire du projet valide le plan. Les règles sont dans
``links.py``.

**Ce qui déclenche un objectif constant** (ADR 0265) se donne avec lui :
``project_plan`` (ses étapes, ``framing_tools.py``), ``project_objective_add``, ``create_project`` et
``start_project`` (leurs constants) prennent ``on`` et ``only_on_event``,
vérifiés avant d'écrire (``triggers.accepted``) ; un refus dit pourquoi
(``bad_trigger``), un ajout dit ce qui le déclenche (``triggers.triggers_said``).

**« Fait » se prouve** : pour un objectif ponctuel, un commit non vide pendant
l'objectif (ce qu'elle a écrit dans l'atelier), ou un brouillon de mail, une
app forgée, un jalon que sa commande a vérifié (``milestone_reach``, ADR 0324).
Lancer ``ls`` elle-même, lire, noter, décider ou dire un jalon de sa parole ne
prouvent rien. Un « fait »
qui ne se prouve pas **n'est pas un verdict** : il est refusé sans rien écrire,
et elle peut encore conclure honnêtement (``report_run`` admet trois appels,
un seul verdict).

**Une branche par travail** (ADR 0274) : sur un projet qui passe par des pull
requests, ``report_run`` replace l'atelier sur la branche de ce que l'exécution
vise avant d'enregistrer (``Workshop.work_on`` — l'enrichisseur ``projects_tree``
l'y a déjà placé au départ), n'enregistre jamais sur la base, et dit sa branche
dans le compte rendu. L'envoi automatique (``remote.propose_push``) pousse cette branche, jamais la base ;
la pull request se propose ensuite d'elle-même (``pulls.py``).

**« Fait » attend ses jalons** (ADR 0273) : tant qu'un jalon de l'objectif visé
reste ouvert, ``report_run`` refuse « done » en disant lequel, avant tout commit.
Le plan pose les jalons grossiers de chaque étape (``framing_tools.PlanStep.milestones``) et
la liste de passage d'un constant (``each_pass``) ; leurs règles sont dans
``milestones.py``, les outils qui les tiennent pendant une exécution dans
``milestones_tools.py``.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Collection, Iterable
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select

from mika.contracts import goals as goals_c
from mika.contracts import identity as identity_c
from mika.contracts import projects as c
from mika.contracts import transcript as transcript_c
from mika.faculties.projects import links, milestones, triggers
from mika.faculties.projects.decisions import DECIDED
from mika.faculties.projects.faculty import (
    ARCHIVED,
    ASAP,
    BASE_BUNDLES,
    DECISIONS_KEPT,
    DEFAULT_BUNDLES,
    LINKS_MAX,
    LINKS_SET,
    NOTED,
    OBJECTIVE_ADDED,
    OBJECTIVES_KEPT,
    ON_DEMAND,
    PROJECTS,
    REFRAMED,
    SELF_BUNDLES,
    Constant,
    Objective,
    Project,
    ProjectsState,
    branch_of,
    by_pulls,
    check_schedule,
    decision_at,
    frame_of,
    in_force,
    inherited_for,
    live,
    living,
    objectives_of,
    open_milestones,
    opened,
    params,
    personal_objective,
    rereads,
    ticket_held,
    written,
    written_for,
)
from mika.faculties.projects.remote import propose_push
from mika.faculties.projects.rhythm import cadence
from mika.faculties.projects.strands import WORKING, entering, holds, pro_strand
from mika.faculties.projects.tool_common import (
    RUNS,
    caretaker,
    contents_of,
    gone_reply,
    pointed,
    running_project,
    speaker,
)
from mika.faculties.projects.triggers import triggers_said
from mika.kernel.clock import HOUR
from mika.kernel.events import Content, Draft
from mika.kernel.faculty import ToolResult, proving_tools
from mika.kernel.frame import Frame
from mika.kernel.guards import Guard, Superseded
from mika.kernel.translate import spoken
from mika.vocab.episodes import Kind, goal_of, goal_target
from mika.vocab.phrasebook import family, phrase
from mika.vocab.privacy import Sensitivity

REPORT, NOTE, DECIDE, OBJECTIVE_ADD = "report_run", "project_note", "project_decide", "project_objective_add"
EQUIP = "project_equip"
#: ce qui change quelque chose (le compte rendu le dit) : écrire, modifier, un programme qui a réussi, un
#: brouillon, une app forgée
#: l'outil qui ramène la base dans la branche de travail (ADR 0280 ; il vit dans ``atelier.py``), et les fichiers
#: en conflit qu'une réponse nomme, au plus
TAKE_BASE = "ws_take_base"
CONFLICTS_SHOWN = 12
CHANGING = frozenset({"ws_write", "ws_edit", "ws_run", TAKE_BASE, "email_draft", "forge_write", "forge_edit"})
#: hors de l'atelier (où c'est le commit), ce qui **prouve** qu'une exécution a produit se déclare sur l'outil
#: (``ToolResult.proof`` : un brouillon, une app essayée qui marche — ADR 0104) : aucun nom ici

PROJECTS.bundle("projects", phrase("projects.bundle"))


#: ce qu'on garde des mots de qui parle (ADR 0145) : ses derniers messages avant sa réponse, au plus
REQUEST_CHARS, REQUEST_LINES = 2000, 8


def their_words(ctx: Any) -> str:
    """Les mots de la personne à qui elle répond, tels quels : ses messages en privé depuis la dernière réponse de
    Mika, jusqu'à celui auquel elle répond, du plus ancien au plus récent — ce qu'un projet garde de sa demande, ce
    qu'une consigne garde de sa voix (ADR 0145). Rien hors d'une réponse, ni dans un salon."""
    store = ctx.ports.get("store")
    ep = ctx.frame.episode
    if store is None or ep is None or ep.kind != Kind.REPLY or not ep.target or ep.attrs.get("room"):
        return ""
    person = ctx.frame.get(identity_c.PERSON(ep.target))
    handles = list(ctx.frame.get(identity_c.HANDLES(person)) or ()) if person else []
    t = transcript_c.thread_table()
    query = select(t.c.role, t.c.text).where(t.c.person.in_(handles or [ep.target]), t.c.room.is_(None))
    upto = ep.attrs.get("reply_to")
    if isinstance(upto, int):
        query = query.where(t.c.id <= upto)
    said: list[str] = []
    for role, text in store.query_mind(query.order_by(t.c.id.desc()).limit(REQUEST_LINES * 2)):
        if role != "user":
            break  # sa dernière réponse : ce qui précède a déjà eu la sienne
        if str(text or "").strip():
            said.append(str(text).strip())
        if len(said) >= REQUEST_LINES:
            break
    return "\n".join(reversed(said))[-REQUEST_CHARS:]


#: ce qu'un projet garde de la conversation où il a été demandé (ADR 0161) : ses derniers messages, tant qu'ils se
#: suivent (une pause plus longue ouvre une autre conversation), et au plus tant de caractères
EXCHANGE_LINES, EXCHANGE_GAP, EXCHANGE_CHARS = 16, 2 * HOUR, 3000


def exchange(ctx: Any, person: str | None, handles: list[str], *, upto: int | None = None,
             upto_at: int | None = None) -> str:
    """La conversation en privé qui a mené à une demande, telle qu'elle s'est dite : les messages de la personne et
    les siens, du plus ancien au plus récent, jusqu'au message ``upto`` (ou à l'instant ``upto_at``) — une demande se
    précise souvent en plusieurs échanges, et son dernier message seul n'en garde qu'un bout (ADR 0161)."""
    store = ctx.ports.get("store")
    if store is None or not handles:
        return ""
    t = transcript_c.thread_table()
    query = select(t.c.role, t.c.text, t.c.at).where(t.c.person.in_(handles), t.c.room.is_(None))
    if upto is not None:
        query = query.where(t.c.id <= upto)
    if upto_at is not None:
        query = query.where(t.c.at <= upto_at)
    name = identity_c.person_name(ctx.frame, person or "") or phrase("projects.request.them")
    said: list[str] = []
    size, after = 0, None
    for role, text, at in store.query_mind(query.order_by(t.c.id.desc()).limit(EXCHANGE_LINES)):
        if after is not None and after - at > EXCHANGE_GAP:
            break
        after = at
        text = str(text or "").strip()
        if not text:
            continue
        who = name if role == "user" else phrase("projects.request.you")
        line = phrase("projects.request.line", who=who, text=text)
        if said and size + len(line) > EXCHANGE_CHARS:
            break
        said.append(line)
        size += len(line) + 1
    return "\n".join(reversed(said))[-EXCHANGE_CHARS:]


def their_request(ctx: Any) -> str:
    """Ce qu'un projet ouvert en réponse garde de sa demande : la conversation qui y a mené, jusqu'au message
    auquel elle répond (``exchange``) — rien hors d'une réponse, ni dans un salon."""
    ep = ctx.frame.episode
    if ep is None or ep.kind != Kind.REPLY or not ep.target or ep.attrs.get("room"):
        return ""
    person = ctx.frame.get(identity_c.PERSON(ep.target))
    handles = list(ctx.frame.get(identity_c.HANDLES(person)) or ()) if person else []
    upto = ep.attrs.get("reply_to")
    return exchange(ctx, person, handles or [ep.target], upto=upto if isinstance(upto, int) else None)


def framing_run(ctx: Any, p: Project) -> bool:
    """Cette exécution est-elle la séance de cadrage de ``p`` (ADR 0145) ?"""
    ep = ctx.frame.episode
    return ep is not None and p.plan_state == c.TO_FRAME and frame_of(ep.attrs.get("subject")) == p.id


def text_of(ctx: Any, ref: str, level: int, empty: str) -> Content:
    store = ctx.ports.get("store")
    text = store.content([ref]).get(ref) if store is not None and ref else None
    return Content.of(text or empty, level=level)


def named_projects(ctx: Any, s: ProjectsState, ids: tuple[int, ...]) -> str:
    """Des projets nommés à la suite (« n° 3 « Le produit », n° 5 « Le site » ») : ce qu'un lien pose (ADR 0257)."""
    found = [s.projects[i] for i in ids if i in s.projects]
    texts = contents_of(ctx, [t.title_ref for t in found])
    return ", ".join(phrase("projects.links.named", id=t.id,
                            title=texts.get(t.title_ref) or phrase("projects.run.no_title")) for t in found)


def refused_lines(refused: tuple[tuple[int, str], ...]) -> str:
    """Les projets qu'un lien ne peut pas viser, un par ligne, chacun avec sa raison (``links.refusal``)."""
    words = family("projects.links.refused")
    return "\n".join(phrase("projects.links.refused_line", id=t, why=words[why]) for t, why in refused)


def bad_trigger(exc: triggers.BadTrigger) -> str:
    """Pourquoi un déclencheur est refusé, en mots : ce qui était écrit, et la raison (``triggers.BadTrigger.why``)."""
    why = family("projects.triggers.refused")[exc.why]
    return phrase("projects.triggers.bad", text=exc.text, why=why) if exc.text else \
        phrase("projects.triggers.bad_bare", why=why)


def still_open(project: int, objective: int) -> Guard:
    """Une clôture ne vaut que pour un objectif encore ouvert (l'opérateur a pu le retirer entre-temps)."""
    return Guard("objectif ouvert", predicate=lambda view, k=(project, objective):
                 view.get(c.OBJECTIVE_STATUS(k)) == c.OPEN)


@dataclass(frozen=True, slots=True)
class Held:
    """Ce qu'un juge du compte rendu en retient (``REPORT_GATES``) : le verdict qui s'écrit — le sien, ou celui
    qu'il met à la place —, ce qui s'écrit avec le compte rendu, et ce qu'elle en lit (vide : rien à dire)."""

    verdict: str
    drafts: tuple[Draft[Any], ...] = ()
    said: str = ""


#: Ce qui juge le compte rendu d'une exécution qui vise un objectif né d'un ticket, avant qu'il s'écrive (ADR 0270 :
#: la borne d'un petit ticket, ``triage.small_gate``). Ce module ne peut pas importer qui s'y pose — c'est lui qui en
#: dépend. Un juge reçoit l'exécution, le projet, l'objectif, le verdict demandé, ce que l'atelier avait de changé
#: avant son commit et ce commit ; il rend ``None`` (rien à dire) ou ce qu'il retient (``Held``).
REPORT_GATES: list[Callable[..., Awaitable[Held | None]]] = []


class ReportArgs(BaseModel):
    verdict: Literal["continue", "done", "blocked", "wait"] = Field(
        description=phrase("projects.tools.report.verdict"))
    summary: str = Field(min_length=1, max_length=1500, description=phrase("projects.tools.report.summary"))
    notable: float = Field(default=0.5, ge=0.0, le=1.0, description=phrase("projects.tools.report.notable"))
    wait_minutes: int = Field(default=0, ge=0, le=1440)
    needs_you: str = Field(default="", max_length=600, description=phrase("projects.tools.report.needs_you"))
    how_met: str = Field(default="", max_length=600, description=phrase("projects.tools.report.how_met"))


#: l'outil qui dit un jalon atteint (il vit dans ``milestones_tools.py``, qui dépend de ce module) : réussi sur un
#: jalon vérifié par sa commande, il déclare une preuve (ADR 0324)
REACH = "milestone_reach"


def _proof(ctx: Any, sha: str, o: Objective | None = None) -> str:
    """Ce qui prouve que cette exécution a produit : un commit non vide, sinon un outil qui le déclare — un brouillon,
    une app réussie, un jalon que sa commande a vérifié (ADR 0324). Une réparation d'app (ADR 0104) ne se prouve que
    par l'app réécrite et essayée : ni un fichier de l'atelier ni une commande qui y tourne ne réparent rien."""
    proving = proving_tools(ctx.calls, getattr(ctx, "proofs", ()), lambda name: False)
    if o is not None and o.app:
        return "outil" if any(name != REACH for name in proving) else ""
    return "commit" if sha else "outil" if proving else ""


#: ce qui ne regarde rien de réel : tenir le projet, lister, lire un guide — un passage qui n'a fait que ça n'a rien
#: vu (ADR 0161). ``milestone_reach`` y reste : seul un ponctuel a des jalons, et un ponctuel ne se prouve pas par ce
#: qu'il a regardé mais par ce qu'il a produit — la commande vérifiée d'un jalon le dit par sa preuve déclarée
#: (``_proof``, ADR 0324), pas ici
BOOKKEEPING = frozenset({REPORT, NOTE, DECIDE, OBJECTIVE_ADD, EQUIP, "project_plan", "forge_help", "forge_list",
                         "ws_list", "items_add", "items_change", "items_note", "items_list", "project_ask",
                         "project_milestones", REACH})


def consulted(ctx: Any) -> bool:
    """Le passage a-t-il regardé quelque chose de réel (une base, une app, un fichier, le web) ?"""
    return any(ok and name not in BOOKKEEPING for name, ok in ctx.calls)


def _mode(ctx: Any) -> str:
    """Le mode de cette exécution : celui de son épisode — un réveil impersonnel sur un projet à elle n'est pas son
    travail à elle (ADR 0068)."""
    ep = ctx.frame.episode
    return c.PLAIN if ep is not None and ep.kind == Kind.JOB else c.PERSONA


def commit_message(p: Project, o: Objective | None) -> str:
    """Un message de commit neutre : il part peut-être vers un dépôt distant, il ne nomme personne et ne raconte
    rien (le compte rendu, lui, reste dans sa vie, là où l'oubli l'atteint)."""
    return phrase("projects.commit.run_objective", run=p.runs, objective=o.id) if o is not None else \
        phrase("projects.commit.run", run=p.runs)


@PROJECTS.tool(REPORT, acts=True, description=phrase("projects.tools.report.description"), label=phrase("projects.tools.report.label"), args=ReportArgs, bundle="projects", episodes=RUNS, max_calls_per_episode=3, ends_loop=True)
async def report_run(args: ReportArgs, ctx: Any) -> Any:
    got = running_project(ctx)
    if got is None:
        return gone_reply(ctx)
    if any(name == REPORT and ok for name, ok in ctx.calls):
        return ToolResult(ok=False, content=phrase("projects.tools.report.already"))
    p, o = got
    if framing_run(ctx, p):  # une séance de cadrage conclut par son plan (ADR 0145)
        return ToolResult(ok=False, content=phrase("projects.tools.report.framing"))
    how = args.how_met.strip()
    if args.verdict == c.DONE and o is not None and o.kind == c.ONCE and o.done_when_ref and not how:
        criterion = contents_of(ctx, [o.done_when_ref]).get(o.done_when_ref, "")
        return ToolResult(ok=False, content=phrase("projects.tools.report.how_met_missing", criterion=criterion))
    left = open_milestones(o) if args.verdict == c.DONE else ()
    if left:
        # « fait » attend ses jalons (ADR 0273) : pas un verdict — rien ne s'écrit, rien ne s'enregistre, et elle peut
        # encore dire un jalon atteint ou conclure honnêtement
        texts = contents_of(ctx, milestones.refs(o))
        listed = "\n".join("- " + milestones.line(m, texts, caretaker(ctx.frame)) for m in left)
        return ToolResult(ok=False, content=phrase("projects.tools.report.milestones_open", listed=listed))
    worked = tuple(sorted({name for name, ok in ctx.calls if ok and name in CHANGING}))
    summary = args.summary.strip()
    if how:
        summary = f"{summary}\n{phrase('projects.tools.report.met', how=how)}"[:2000]
    port = ctx.ports.get("workshop")
    sha = branch = unplaced = ""
    marked: list[str] = []
    held: Held | None = None
    if port is not None and port.exists(p.id):
        if by_pulls(p):
            # une branche par travail (ADR 0274) : l'atelier y est depuis le départ de l'exécution ; il s'y replace
            # ici, et rien ne s'enregistre s'il n'y est pas — la base ne reçoit jamais le travail d'un objectif
            placed = await port.work_on(p.id, branch_of(o), stow=phrase("projects.commit.stowed"))
            branch, unplaced = placed.branch, "" if placed.branch else placed.why or "?"
        gated = o is not None and bool(o.ticket) and bool(REPORT_GATES)
        pending = await port.pending(p.id) if gated else []
        # la base ramenée dans sa branche (ADR 0280) : tant qu'une marque de conflit reste dans un fichier, « fait »
        # se refuse — pas un verdict, elle peut encore résoudre ou conclure honnêtement —, et rien ne s'enregistre
        marked = await port.unresolved(p.id) if by_pulls(p) and not unplaced else []
        if marked and args.verdict == c.DONE:
            return ToolResult(ok=False, content=phrase("projects.tools.report.conflicts_left",
                                                       files=", ".join(marked[:CONFLICTS_SHOWN])))
        if not unplaced and not marked:
            sha = await port.commit(p.id, commit_message(p, o))  # un commit par exécution qui a changé quelque chose
        for gate in REPORT_GATES if gated else ():
            held = await gate(ctx, p, o, args.verdict, pending, sha)
            if held is not None:  # un « fait » retenu s'écrit sous un autre verdict : la suite le lit comme le sien
                args = args.model_copy(update={"verdict": held.verdict})
                break
    extra = held.drafts if held is not None else ()
    proof = _proof(ctx, sha, o)
    closed = o is not None and o.status != c.OPEN  # retiré ou clos pendant qu'elle y travaillait
    # un ponctuel se prouve par ce qu'il a produit, dans cette exécution ou une d'avant ; le passage d'un constant
    # (un bilan, une veille) par ce qu'il a regardé de réel dans celle-ci — son compte rendu est ce qu'il rend (ADR
    # 0161)
    earned = (o.evidence > 0 if o.kind == c.ONCE else consulted(ctx)) if o is not None else False
    proven = args.verdict == c.DONE and o is not None and not closed and (bool(proof) or earned)
    if args.verdict == c.DONE and o is not None and not closed and o.kind == c.ONCE and not proven:
        # pas un verdict : rien ne s'écrit, elle peut encore conclure honnêtement
        return ToolResult(ok=False, content=phrase("projects.tools.report.not_yet"))
    need = args.needs_you.strip()
    # le compte rendu d'un objectif né d'un ticket est au moins du niveau de ce ticket, et porte ses sujets (ADR 0272)
    level = written_for(p, o)
    report = c.RUN_REPORTED.draft(
        project=p.id, objective=o.id if o is not None else 0, verdict=args.verdict,
        summary=Content.of(summary, level=level), notable=args.notable, mode=_mode(ctx), proven=proven,
        tools=worked, commit=sha, branch=branch, proof=proof, wait_s=args.wait_minutes * 60, owner=p.owner,
        about=p.about,
        read_about=inherited_for(p, o), need=Content.of(need, level=level) if need else None)
    if o is not None and not closed and o.kind == c.ONCE and (proven or args.verdict == c.BLOCKED):
        try:
            await ctx.emit(report, closing(ctx, p, o, c.DONE if proven else c.BLOCKED, summary, args.notable, sha),
                           *extra, guard=still_open(p.id, o.id))
        except Superseded:  # l'objectif a changé entre-temps : le compte rendu reste, la clôture non
            if ctx.mind.frame().get(c.OBJECTIVE_STATUS((p.id, o.id))) == c.OPEN:
                raise  # c'est la garde de l'exécution qui a cédé (le projet n'est plus actif)
            await ctx.emit(report, *extra)
            closed = True
    else:
        await ctx.emit(report, *extra)
    pushed = ""
    if sha and p.auto_push and p.remote:
        sent = await propose_push(ctx, p, phrase("projects.tools.report.push_why"), branch=branch)
        pushed = phrase("projects.tools.report.push_proposed") if sent == "proposed" else \
            phrase("projects.tools.report.push_sent") if sent == "sent" else \
            phrase("projects.tools.report.push_pending") if sent == "pending" else \
            phrase("projects.tools.report.push_unreviewed") if sent == "unreviewed" else ""
    kept = phrase("projects.tools.report.kept", sha=sha[:12]) if sha else ""
    if unplaced:
        kept = phrase("projects.tools.report.unplaced", why=unplaced)
    elif marked:
        kept = phrase("projects.tools.report.conflicts_kept", files=", ".join(marked[:CONFLICTS_SHOWN]))
    elif sha and branch:
        kept += phrase("projects.tools.report.on_branch", branch=branch)
        if proven and o is not None and not closed:
            # sa pull request vient après sa relecture, quand le projet en demande une (ADR 0276)
            kept += phrase("projects.tools.report.review_coming") if rereads(p, o) else \
                phrase("projects.tools.report.pull_coming")
    asked = phrase("projects.tools.report.asked") if need else ""
    if closed:
        return phrase("projects.tools.report.gone", kept=kept, pushed=pushed)
    if held is not None and held.said:  # ce qu'un juge a retenu (un petit ticket qui a dépassé sa borne)
        return held.said + kept
    if o is None:
        return phrase("projects.tools.report.noted", kept=kept, pushed=pushed, asked=asked)
    if o.kind == c.CONSTANT:
        if args.verdict in (c.DONE, c.BLOCKED):
            pm = params(ctx.frame.env.params_of("projects", ctx.frame.root))
            hours = max(1, round(cadence(o, pm) / HOUR))
            unseen = phrase("projects.tools.report.unseen") if args.verdict == c.DONE and not proven else ""
            return phrase("projects.tools.report.constant", hours=hours, kept=kept, pushed=pushed,
                          asked=asked) + unseen
        return phrase("projects.tools.report.constant_continue", kept=kept, pushed=pushed, asked=asked)
    if proven:
        return phrase("projects.tools.report.done", id=o.id, kept=kept, pushed=pushed)
    if args.verdict == c.BLOCKED:
        return phrase("projects.tools.report.blocked", id=o.id, kept=kept, asked=asked)
    if args.verdict == c.WAIT:
        return phrase("projects.tools.report.wait", minutes=max(10, args.wait_minutes), kept=kept, asked=asked)
    return phrase("projects.tools.report.continue", kept=kept, pushed=pushed, asked=asked)


def closing(ctx: Any, p: Project, o: Objective, status: str, result: str, notable: float,
            commit: str = "") -> Draft[Any]:
    # ce qu'il en reste se dit au niveau du projet — et au moins à celui de ce qu'il a lu des autres (ADR 0257), et
    # du ticket dont il est né (ADR 0272)
    held = ticket_held(p, o)
    level = max(p.sensitivity, p.read_level, held.level if held is not None else 0)
    return c.OBJECTIVE_CLOSED.draft(
        project=p.id, objective=o.id, status=status, mode=p.mode, authority=p.authority,
        independent=status == c.DONE and personal_objective(p, o),
        trial_commit=(commit or o.commit) if p.local_trial else "",
        title=text_of(ctx, o.text_ref, level, phrase("projects.tools.report.forgotten")),
        result=Content.of(result, level=written_for(p, o)) if result else None, notable=notable if status == c.DONE
        else 0.0, owner=p.owner, about=p.about, read_about=inherited_for(p, o), sensitivity=level)


class NoteArgs(BaseModel):
    text: str = Field(min_length=1, max_length=2000, description=phrase("projects.tools.note.text"))


@PROJECTS.tool(NOTE, acts=True, description=phrase("projects.tools.note.description"), label=phrase("projects.tools.note.label"), args=NoteArgs, bundle="projects", episodes=WORKING, here=holds, max_calls_per_episode=4)
async def project_note(args: NoteArgs, ctx: Any) -> Any:
    got = running_project(ctx)
    if got is None:
        return gone_reply(ctx)
    p, o = got
    await ctx.emit(NOTED.draft(project=p.id, text=Content.of(args.text.strip(), level=written_for(p, o)),
                               owner=p.owner, about=p.about, read_about=inherited_for(p, o),
                               objective=o.id if o is not None else 0))
    return phrase("projects.tools.note.done")


class DecideArgs(BaseModel):
    title: str = Field(min_length=1, max_length=200, description=phrase("projects.tools.decide.title"))
    choice: str = Field(min_length=1, max_length=1500, description=phrase("projects.tools.decide.choice"))
    context: str = Field(default="", max_length=2000, description=phrase("projects.tools.decide.context"))
    options: str = Field(default="", max_length=2000, description=phrase("projects.tools.decide.options"))
    reason: str = Field(default="", max_length=1500, description=phrase("projects.tools.decide.reason"))
    replaces: int = Field(default=0, ge=0, description=phrase("projects.tools.decide.replaces"))


@PROJECTS.tool(DECIDE, acts=True, description=phrase("projects.tools.decide.description"), label=phrase("projects.tools.decide.label"), args=DecideArgs, bundle="projects", episodes=WORKING, here=holds, max_calls_per_episode=4)
async def project_decide(args: DecideArgs, ctx: Any) -> Any:
    got = running_project(ctx)
    if got is None:
        return gone_reply(ctx)
    p, o = got
    if args.replaces:
        old = decision_at(p, args.replaces)
        if old is None or old.status != c.IN_FORCE:
            return ToolResult(ok=False, content=phrase("projects.tools.decide.unknown", id=args.replaces))
    elif in_force(p) >= DECISIONS_KEPT:
        return ToolResult(ok=False, content=phrase("projects.tools.decide.full", count=DECISIONS_KEPT))
    level = written(p)

    def opt(text: str) -> Content | None:
        return Content.of(text.strip(), level=level) if text.strip() else None

    number = p.decision_seq + 1
    commit = await ctx.emit(DECIDED.draft(
        project=p.id, decision=number, title=Content.of(args.title.strip(), level=level),
        choice=Content.of(args.choice.strip(), level=level), context=opt(args.context), options=opt(args.options),
        reason=opt(args.reason), replaces=args.replaces, objective=o.id if o is not None else 0, author="self",
        owner=p.owner, about=p.about, read_about=p.read_about))
    more = phrase("projects.tools.decide.replaced", id=args.replaces) if args.replaces else ""
    return phrase("projects.tools.decide.done",
                               id=attributed(ctx, p.id, commit, "title", "decisions", number), more=more)


class ObjectiveArgs(BaseModel):
    text: str = Field(min_length=1, max_length=500, description=phrase("projects.tools.objective_add.text"))
    kind: Literal["once", "constant"] = Field(default="once", description=phrase("projects.tools.objective_add.kind"))
    cadence_hours: int = Field(default=0, ge=0, le=24 * 30,
                               description=phrase("projects.tools.objective_add.cadence_hours"))
    #: ce qui le déclenche en plus de sa cadence, et s'il n'a aucune cadence (ADR 0265)
    on: list[str] = Field(default_factory=list, max_length=triggers.TRIGGERS_MAX,
                          description=phrase("projects.tools.trigger.declared"))
    only_on_event: bool = Field(default=False, description=phrase("projects.tools.trigger.only_on_event"))
    #: un constant : son premier passage vient tout de suite, pas une cadence après (ADR 0280)
    at_once: bool = Field(default=False, description=phrase("projects.tools.constant.at_once"))


@PROJECTS.tool(OBJECTIVE_ADD, acts=True, description=phrase("projects.tools.objective_add.description"),
               label=phrase("projects.tools.objective_add.label"), args=ObjectiveArgs,
               bundle="projects", episodes=WORKING, here=holds, max_calls_per_episode=3)
async def project_objective_add(args: ObjectiveArgs, ctx: Any) -> Any:
    got = running_project(ctx)
    if got is None:
        return gone_reply(ctx)
    p, _ = got
    if p.local_trial:
        return ToolResult(ok=False, content=phrase("projects.tools.start.local_only"))
    if living(p) >= OBJECTIVES_KEPT:
        return ToolResult(ok=False, content=phrase("projects.tools.objective_add.full", count=OBJECTIVES_KEPT))
    try:  # ce qui le déclenche : un constant seulement, et un projet qu'il lit (ADR 0265)
        on = triggers.accepted(p.id, p.reads, args.kind == c.CONSTANT, args.on, args.only_on_event)
    except triggers.BadTrigger as exc:
        return ToolResult(ok=False, content=bad_trigger(exc))
    number = p.objective_seq + 1
    commit = await ctx.emit(OBJECTIVE_ADDED.draft(
        project=p.id, objective=number, text=Content.of(args.text.strip(), level=written(p)), kind=args.kind,
        cadence_us=args.cadence_hours * HOUR, author="self", owner=p.owner, about=p.about,
        read_about=p.read_about, on=on, only_on_event=args.only_on_event,
        at_once=args.at_once and args.kind == c.CONSTANT))
    number = attributed(ctx, p.id, commit, "text", "objectives", number)
    kind = phrase("projects.tools.objective_add.constant") if args.kind == c.CONSTANT else \
        phrase("projects.tools.objective_add.once")
    return phrase("projects.tools.objective_add.done", id=number, kind=kind) + triggers_said(on, args.only_on_event)


class EquipArgs(BaseModel):
    tool: SelfBundle = Field(description=phrase("projects.tools.equip.tool"))
    why: str = Field(min_length=1, max_length=300, description=phrase("projects.tools.equip.why"))


@PROJECTS.tool(EQUIP, acts=True, description=phrase("projects.tools.equip.description"),
               label=phrase("projects.tools.equip.label"), args=EquipArgs, bundle="projects",
               episodes=RUNS, max_calls_per_episode=2)
async def project_equip(args: EquipArgs, ctx: Any) -> Any:
    """Se donner un lot de plus, sur un projet à elle (``SELF_BUNDLES``) : en main à l'exécution suivante — les
    outils d'une exécution sont fixés quand elle commence. Un projet confié garde le cadre qu'on lui a donné : elle
    le demande (``needs_you``)."""
    got = running_project(ctx)
    if got is None:
        return gone_reply(ctx)
    p, _ = got
    if p.local_trial:
        return ToolResult(ok=False, content=phrase("projects.tools.start.local_only"))
    if p.authority != c.SELF:
        return ToolResult(ok=False, content=phrase("projects.tools.equip.confided"))
    words = family("projects.bundle_words")[args.tool]
    if args.tool in p.bundles:
        return ToolResult(ok=False, content=phrase("projects.tools.equip.already", what=words))
    level = written(p)
    await ctx.emit(REFRAMED.draft(project=p.id, bundles=(*p.bundles, args.tool), owner=p.owner, about=p.about,
                                  read_about=p.read_about),
                   NOTED.draft(project=p.id, owner=p.owner, about=p.about, read_about=p.read_about, text=Content.of(
                       phrase("projects.tools.equip.note", what=words, why=args.why.strip()), level=level)))
    return phrase("projects.tools.equip.done", what=words)


def attributed(ctx: Any, project: int, commit: Any, field: str, kind: str, asked: int) -> int:
    """Le numéro que le réducteur a vraiment donné (un ajout concurrent a pu prendre celui qu'on visait)."""
    seq = commit.seqs[-1] if commit is not None and commit.seqs else None
    p = ctx.frame.state("projects").projects.get(project)
    if seq is None or p is None:
        return asked
    ref = f"{seq}.{field}"
    found = next((x.id for x in getattr(p, kind) if (x.text_ref if kind == "objectives" else x.title_ref) == ref),
                 None)
    return found if found is not None else asked


# ── En conversation : créer un projet ─────────────────────────────────────


class ConstantArg(BaseModel):
    """Un constant et sa cadence, dès la création : un bilan de la semaine ne revient pas chaque jour (ADR 0144)."""
    text: str = Field(min_length=1, max_length=500, description=phrase("projects.tools.constant.text"))
    cadence_hours: int = Field(default=0, ge=0, le=24 * 30, description=phrase("projects.tools.constant.cadence_hours"))
    #: ce qui le déclenche en plus de sa cadence, et s'il n'a aucune cadence (ADR 0265)
    on: list[str] = Field(default_factory=list, max_length=triggers.TRIGGERS_MAX,
                          description=phrase("projects.tools.trigger.declared"))
    only_on_event: bool = Field(default=False, description=phrase("projects.tools.trigger.only_on_event"))
    #: son premier passage vient tout de suite, pas une cadence après (ADR 0280)
    at_once: bool = Field(default=False, description=phrase("projects.tools.constant.at_once"))


def _constants(xs: list[str | ConstantArg], reads: Collection[int] = ()) -> list[str | tuple[Any, ...]]:
    """Les constants d'un outil, tels que ``objectives_of`` les lit : un texte, ou un texte avec sa cadence en µs et
    ce qui le déclenche (ADR 0265), vérifié — ``triggers.BadTrigger`` sinon. Le projet n'existe pas encore : un
    déclencheur ne peut y nommer qu'un projet qu'on lui donne à lire en même temps (``reads`` : leurs numéros)."""
    out: list[str | tuple[Any, ...]] = []
    for x in xs:
        if isinstance(x, ConstantArg):
            on = triggers.accepted(0, reads, True, x.on, x.only_on_event)
            out.append(Constant(x.text, x.cadence_hours * HOUR, on, x.only_on_event, x.at_once))
        else:
            out.append(x)
    return out


def _numbered(asked: Iterable[int | str]) -> frozenset[int]:
    """Les projets qu'on nomme par leur numéro parmi ceux qu'un projet lira dès sa naissance."""
    found = (str(x).strip().lower().removeprefix("n°").removeprefix("#").strip() for x in asked)
    return frozenset(int(x) for x in found if x.isdecimal())


#: un lot qu'elle peut se donner (``SELF_BUNDLES``, dans le même ordre : un test les garde égaux)
SelfBundle = Literal["memory", "rss", "forge", "forge_apps"]


class CreateArgs(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000,
                             description=phrase("projects.tools.create.description_arg"))
    objectives: list[str] = Field(default_factory=list, max_length=12,
                                  description=phrase("projects.tools.create.objectives"))
    constants: list[str | ConstantArg] = Field(default_factory=list, max_length=12,
                                               description=phrase("projects.tools.create.constants"))
    mode: Literal["persona", "plain"] = Field(default="persona", description=phrase("projects.tools.create.mode"))
    schedule: str = Field(default="asap", description=phrase("projects.tools.create.schedule"))
    #: ce qu'il aura en main, choisi avec qui le confie — la Forge pour une app (ADR 0161)
    tools: list[SelfBundle] = Field(default_factory=list, max_length=4, description=phrase("projects.tools.create.tools"))
    #: ses autres projets que celui-ci lira (ADR 0257) : qui le confie en est le propriétaire, c'est lui qui pose le lien
    reads: list[int | str] = Field(default_factory=list, max_length=LINKS_MAX,
                                   description=phrase("projects.tools.create.reads"))


async def _read_from_birth(ctx: Any, project: int, person: str, asked: list[int | str]) -> str:
    """Ce qu'un projet confié lit dès sa naissance (ADR 0257) : qui le confie en est le propriétaire, et le demande
    en face. Un projet qu'on ne reconnaît pas, ou qui ne peut pas être lu, n'empêche pas le projet de naître : la
    réponse le dit, et le lien se pose plus tard sur sa fiche."""
    s: ProjectsState = ctx.frame.state("projects")
    p = s.projects.get(project)
    world = links.world_of(ctx.frame)
    if p is None or not links.may_link(p, person, world):
        return ""
    options = links.candidates(s, p, world)
    texts = contents_of(ctx, [t.title_ref for t in options])
    rows = [(t.id, texts.get(t.title_ref, "")) for t in options]
    found: list[int] = []
    unknown = ""
    for words in map(str, asked):
        target = pointed(words, rows)
        if target is None:
            unknown += phrase("projects.tools.create.link_unknown", said=words.strip()[:80])
        else:
            found.append(target)
    kept, refused = links.chosen(s, p, found, world)
    said = ""
    if kept:
        await ctx.emit(LINKS_SET.draft(project=p.id, reads=kept, by=person, owner=p.owner, about=p.about,
                                        read_about=p.read_about))
        said = phrase("projects.tools.create.linked", projects=named_projects(ctx, s, kept))
    if refused:
        said += phrase("projects.tools.create.link_refused", refused=refused_lines(refused))
    return said + unknown


@PROJECTS.tool("create_project", acts=True, description=phrase("projects.tools.create.description"), label=phrase("projects.tools.create.label"), args=CreateArgs, bundle="projects", episodes=[Kind.REPLY], max_calls_per_episode=1, owner_only=True)
async def create_project(args: CreateArgs, ctx: Any) -> Any:
    who = speaker(ctx.frame)
    if who is None or not owner_speaks(ctx.frame):
        return ToolResult(ok=False, content=phrase("projects.tools.create.not_owner", who=caretaker(ctx.frame)))
    handle, person = who
    try:
        rule = check_schedule(args.schedule)
    except ValueError as exc:
        return ToolResult(ok=False, content=phrase("projects.tools.create.bad_schedule", error=exc))
    # dans un fil de travail du mode pro (ADR 0336), il naît prêt — son plan se discute ici même — et ne travaille
    # pas en fond sans qu'on le demande : « dès que possible » y veut dire « ici, maintenant »
    here = pro_strand(ctx.frame) is not None
    rule = ON_DEMAND if here and rule == ASAP else rule
    try:  # ce qui déclenche ses constants (ADR 0265) : vérifié avant que le projet naisse
        constants = _constants(args.constants, _numbered(args.reads))
    except triggers.BadTrigger as exc:
        return ToolResult(ok=False, content=bad_trigger(exc))
    level = int(Sensitivity.PERSONAL)
    commit = await ctx.emit(opened(
        title=args.title, description=args.description, authority=c.USER, mode=args.mode, owner=person,
        address=handle, about=(person,), level=level, source="tool", schedule_rule=rule, request=their_request(ctx),
        asked_by=person, framing=not here, bundles=own_bundles(args.tools)))
    pid = commit.seqs[-1] if commit.seqs else None
    if pid is None:
        return ToolResult(ok=False, content=phrase("projects.tools.create.failed"))
    goals = args.objectives or ([] if args.constants else [args.title])
    await ctx.emit(*objectives_of(pid, goals, constants, author="owner", owner=person, about=(person,), level=level))
    reading = await _read_from_birth(ctx, pid, person, args.reads) if args.reads else ""
    if here:
        await ctx.emit(entering(ctx.frame, pid))
        born = phrase("projects.strand.on_demand") if rule == ON_DEMAND else phrase("projects.strand.scheduled",
                                                                                      rule=rule)
        return phrase("projects.strand.created", id=pid) + born + reading
    return phrase("projects.tools.create.done", id=pid) + reading


class StartArgs(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000, description=phrase("projects.tools.start.description_arg"))
    objectives: list[str] = Field(default_factory=list, max_length=12,
                                  description=phrase("projects.tools.start.objectives"))
    constants: list[str | ConstantArg] = Field(default_factory=list, max_length=12,
                                               description=phrase("projects.tools.start.constants"))
    tools: list[SelfBundle] = Field(default_factory=list, max_length=4, description=phrase("projects.tools.start.tools"))


def own_bundles(*sources: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    """Les lots d'un projet à elle : ceux de tout projet, plus ce qu'elle s'est donné parmi ``SELF_BUNDLES`` (ses
    outils, ceux de l'exploration d'où il naît) — rien d'autre ne passe."""
    wanted = {b for src in sources for b in src}
    return tuple(dict.fromkeys((*DEFAULT_BUNDLES, *(b for b in SELF_BUNDLES if b in wanted))))


def _own_live(s: ProjectsState) -> int:
    """Ses projets à elle qui l'occupent encore : vivants **et** avec un objectif ouvert (un projet dont tout est
    fait ne l'empêche pas d'en ouvrir un autre). Un projet qu'on lui a demandé n'en est pas un : ce plafond garde ses
    heures creuses de ses propres envies, jamais d'une demande de qui s'occupe d'elle (ADR 0161)."""
    return sum(1 for p in s.projects.values() if live(p) and p.authority == c.SELF and not p.asked_by
               and any(o.status == c.OPEN for o in p.objectives))


@PROJECTS.fact(c.CAN_UNDERTAKE)
def _can_undertake(s: ProjectsState, cx) -> bool:
    return _own_live(s) < params(cx.params).live_self_max


def owner_speaks(frame: Frame) -> bool:
    """Celle qui lui parle s'occupe-t-elle d'elle ? Jugé sur l'adresse qui parle et là où elle parle
    (``audience.owner`` : jamais dans un groupe public ni un salon) — l'offre des outils le filtre déjà, le
    gestionnaire le revérifie."""
    aud = frame.audience
    return aud is not None and aud.owner


def _requester(frame: Frame) -> str | None:
    """En conversation, elle ne s'engage (ou ne se dégage) que devant quelqu'un qui s'occupe d'elle."""
    who = speaker(frame)
    return who[1] if who and owner_speaks(frame) else None


def _project_step(frame: Frame) -> tuple[goals_c.GoalView, Guard] | None:
    """Vérifier l'exploration au départ et à l'écriture, même si sa séance n'est pas encore terminée."""
    ep = frame.episode
    gid = goal_of(ep.target) if ep is not None and ep.kind == Kind.STEP else None
    if gid is None:
        return None
    ref = goals_c.PROJECT_STEP(gid)
    goal = frame.get(ref)
    if goal is None:
        return None
    return goal, Guard("exploration encore disponible", predicate=lambda view: view.get(ref) == goal)


@PROJECTS.tool("start_project", acts=True, description=phrase("projects.tools.start.description"),
               label=phrase("projects.tools.start.label"), args=StartArgs, bundle="projects",
               episodes=[Kind.REPLY, Kind.STEP], max_calls_per_episode=1, owner_only=True)
async def start_project(args: StartArgs, ctx: Any) -> Any:
    frame: Frame = ctx.frame
    s: ProjectsState = frame.state("projects")
    pm = params(frame.env.params_of("projects", frame.root))
    ep = frame.episode
    asked_by = _requester(frame)
    asking = asked_by is not None
    inherited: tuple[str, ...] = ()
    local_trial = False
    guard = None
    if asked_by is not None:
        # La demande de la propriétaire reste attachée au cadrage (ADR 0145, 0161).
        source, request = "conversation", their_request(ctx)
        about, level = (asked_by,), int(Sensitivity.PERSONAL)
    else:
        if ep is None or ep.kind != Kind.STEP:
            return ToolResult(ok=False, content=phrase("projects.tools.start.stranger"))
        twin = next((p for p in s.projects.values() if live(p) and p.source == ep.target), None)
        if twin is not None:
            return ToolResult(ok=False, content=phrase("projects.tools.start.twin", id=twin.id))
        if (step := _project_step(frame)) is None:
            return ToolResult(ok=False, content=phrase("projects.tools.start.failed"))
        goal, guard = step
        local_trial = goal.project_trial
        if local_trial and (args.constants or args.tools or len(args.objectives) > 1 or goal.about or goal.owner
                            or goal.sensitivity or goal.origin != goals_c.FROM_INTEREST):
            return ToolResult(ok=False, content=phrase("projects.tools.start.local_only"))
        source, request = goal_target(goal.id), ""
        about = goal.about
        if goal.owner and goal.owner not in about:
            about = (*about, goal.owner)
        level = max(goal.sensitivity, int(Sensitivity.PERSONAL) if about else 0)
        inherited = goal.bundles
        if goal.origin == goals_c.FROM_PROMISE and goal.owner:
            # une promesse de travail faite à quelqu'un : il l'a demandé — à cadrer, avec la conversation qui y a
            # mené, comme en réponse (ADR 0161) ; une exploration à elle a déjà réfléchi
            handles = list(frame.get(identity_c.HANDLES(goal.owner)) or (goal.owner,))
            request = exchange(ctx, goal.owner, handles, upto_at=goal.origin_at or None)
            asked_by = goal.owner
    # dans un fil de travail du mode pro (ADR 0336) : prêt, travaillé ici, sur demande seulement
    here = asking and pro_strand(frame) is not None
    if asked_by is None and _own_live(s) >= pm.live_self_max:
        return ToolResult(ok=False, content=phrase("projects.tools.start.too_many", count=_own_live(s),
                                                   max=pm.live_self_max))
    if local_trial:
        guard = guard & Guard("place pour un projet", predicate=lambda v: v.get(c.CAN_UNDERTAKE))
    try:  # ce qui déclenche ses constants (ADR 0265) : il ne lit encore aucun projet
        constants = _constants(args.constants)
    except triggers.BadTrigger as exc:
        return ToolResult(ok=False, content=bad_trigger(exc))
    commit = await ctx.emit(opened(
        title=args.title, description=args.description, authority=c.SELF, mode=c.PERSONA, owner=None, address=None,
        about=about, level=level, source=source, bundles=BASE_BUNDLES if local_trial else own_bundles(args.tools, inherited),
        request=request, local_trial=local_trial,
        asked_by=asked_by, framing=asked_by is not None and not here,
        schedule_rule=ON_DEMAND if here else ""), guard=guard)
    pid = commit.seqs[-1] if commit.seqs else None
    if pid is None:
        return ToolResult(ok=False, content=phrase("projects.tools.start.failed"))
    goals = args.objectives or ([] if args.constants else [args.title])
    await ctx.emit(*objectives_of(pid, goals, constants, author="self", owner=None, about=about, level=level))
    if here:
        await ctx.emit(entering(frame, pid))
        return phrase("projects.strand.created", id=pid) + phrase("projects.strand.on_demand")
    more = "" if asking else phrase("projects.tools.start.from_goal")
    if local_trial:
        # L’exploration vient de devenir ce projet. Aucun verdict ne peut plus être rendu à l’ancien but.
        return ToolResult(ends=True, content=phrase("projects.tools.start.done", id=pid, more=more))
    if asked_by is None:
        return phrase("projects.tools.start.done", id=pid, more=more)
    return phrase("projects.tools.start.framing", id=pid) + more


class CloseArgs(BaseModel):
    project: int = Field(ge=1, description=phrase("projects.tools.close.project"))
    ending: Literal["done", "dropped"] = Field(description=phrase("projects.tools.close.ending"))
    why: str = Field(min_length=1, max_length=600, description=phrase("projects.tools.close.why"))


ENDING_REASON = spoken({"done": "clos par elle : il a fait son temps", "dropped": "clos par elle : elle y renonce"})


@PROJECTS.tool("project_close", acts=True, description=phrase("projects.tools.close.description"),
               label=phrase("projects.tools.close.label"), args=CloseArgs, bundle="projects",
               # jamais pendant une exécution (ADR 0324) : découragée, elle conclut « blocked », elle n'archive pas
               episodes=[Kind.REPLY, Kind.STEP],
               max_calls_per_episode=1, owner_only=True)
async def project_close(args: CloseArgs, ctx: Any) -> Any:
    frame: Frame = ctx.frame
    p = frame.state("projects").projects.get(args.project)
    if p is None or not live(p):
        return ToolResult(ok=False, content=phrase("projects.tools.close.unknown", id=args.project))
    if p.authority != c.SELF:
        return ToolResult(ok=False, content=phrase("projects.tools.close.confided"))
    guard = Guard("projet encore ouvert", reads=(c.STATUS(p.id),))
    if _requester(frame) is None:
        if (step := _project_step(frame)) is None:
            if frame.episode and frame.episode.kind == Kind.STEP:
                return ToolResult(ok=False, content=phrase("goals.tools.gone"))
            return ToolResult(ok=False, content=phrase("projects.tools.close.stranger"))
        if step[0].project_trial:
            return ToolResult(ok=False, content=phrase("projects.tools.start.local_only"))
        guard = guard & step[1]
    level = written(p)
    # sa raison va dans son carnet (un contenu, que l'oubli atteint) ; l'archivage n'en garde qu'une étiquette
    await ctx.emit(NOTED.draft(project=p.id, text=Content.of(phrase("projects.tools.close.note", why=args.why.strip()),
                                                             level=level),
                               owner=p.owner, about=p.about, read_about=p.read_about),
                   ARCHIVED.draft(project=p.id, reason=ENDING_REASON[args.ending], by="self", ending=args.ending,
                                  owner=p.owner, about=p.about), guard=guard)
    return phrase("projects.tools.close.done") if args.ending == "done" else phrase("projects.tools.close.dropped")
