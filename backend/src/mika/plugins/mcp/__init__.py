"""Le plugin ``mcp`` : les outils venus d'ailleurs (ADR 0064).

Rien ici ne parle à un serveur : le port ``mcp`` le fait. La faculté dit ce qu'est chaque outil **pour elle** — son
nom, son lot (``mcp.<serveur>``, décrit par ce que l'opérateur a écrit : à quoi il sert, quand s'en servir), pour
qui, quand — et ce qu'elle lit de sa réponse : une donnée venue d'ailleurs, désamorcée, citée, bornée.

Un outil sert selon les lignes d'accès de son service (ADR 0131), lues de haut en bas comme les règles d'un
pare-feu : la première qui le concerne (qui est en face, quand, ses outils) dit ce qu'elle en fait et ce qu'elle en
garde ; aucune, c'est la ligne par défaut. Jamais dans un salon ni avec une inconnue. Ce qu'elle en fait, décidé à
l'appel :

- *seule* : l'appel part dans la boucle, elle lit la réponse aussitôt ;
- *sur accord* (``carte`` : de la personne en face ; ``toi`` : de sa propriétaire quand c'est elle en face ; sans
  personne pour accepter, de l'opérateur) : l'outil **propose** l'appel (``mcp.call``, un effet) et rend la main —
  rien ne sort tant qu'on n'a pas accepté ce qui est montré. Exécuté, ce que le service a rendu revient comme un
  contenu (``mcp.answered``) qu'elle dit à la personne : dans sa réponse suivante si la personne a écrit, sinon par
  une initiative due (``calls``, ``prompt``). Refusé ou expiré, elle le sait aussi. En mode pro, la personne regarde
  son travail : une carte dans la conversation s'attend dans la boucle (ADR 0165) — l'outil rend la décision et ce
  que le service a rendu, et elle continue avec ; passé le délai de la carte, ou trop près de la fin de l'épisode,
  elle reprend comme ailleurs. Au travail, personne n'est en face (ADR 0255) : la demande garde d'où elle vient, la
  cible de l'épisode (``origin`` : un projet, un but, une tâche), et son issue revient au travail suivant sur cette
  cible — remise à son départ, lue quand il aboutit (``episode.started``, ``episode.ended``), puis plus.

Ce qu'elle garde de ce qu'un service rend (``keep``) suit tout ce qui en sort : la réponse porte son plancher
(``ToolResult.floor``, ``unkept``), et la mémoire le respecte.

Un PDF qu'un serveur du système rend tel quel (``mcp_web_read``) est lu ici et gardé comme une pièce reçue
(``files.py``, ADR 0347).

Elle relance de temps en temps les serveurs (ce qu'ils proposent a pu changer ; un serveur en panne a pu revenir) et
journalise leur état quand il change (``mcp.status`` : des noms et des nombres, pour la console).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from pydantic import BaseModel, ConfigDict

from mika.contracts import mcp as c
from mika.contracts import runtime as rt
from mika.contracts import social as social_c
from mika.contracts.runtime import (
    ANSWERED,
    APPROVED,
    EXPIRED,
    EXPIRER,
    EXPIRY_GRACE_S,
    FAILED,
    FINAL,
    REFUSED,
    WAITING,
)
from mika.kernel.clock import HOUR, MINUTE, US
from mika.kernel.episode import Outcome
from mika.kernel.events import Content, Payload
from mika.kernel.faculty import Faculty, ToolResult, ToolSpec
from mika.kernel.frame import Frame
from mika.kernel.language import quoted
from mika.kernel.state import FrozenDict
from mika.plugins.mcp.files import read_files
from mika.ports.preprocess import cite, inert, visible
from mika.vocab.access import ALONE, KEEP_FLOORS, KINDS_OF, NO

# où elle s'en servirait, qui une ligne désigne, quand elle vaut : la règle partagée (ADR 0131, 0133)
from mika.vocab.access import moment as moment
from mika.vocab.access import situation as situation
from mika.vocab.episodes import CONVERSATIONAL, WORKING, Kind, goal_of, is_work_target, waits_for_card
from mika.vocab.interests import document_key
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity
from mika.vocab.rights import Rights, grants_of, rights_of, tool_allowance

FAMILY = c.FAMILY
#: quand une famille d'épisodes d'un serveur sert (``vocab.access``) ; une tâche prend les lots qu'elle choisit — un
#: brouillon de mail ou de Teams n'en prend aucun
EPISODES: Mapping[str, frozenset[str]] = KINDS_OF
#: les serveurs sont rejoints et relistés à ce rythme (ce qu'ils proposent a pu changer)
WATCH_EVERY = 15 * MINUTE
FIRST_WATCH = MINUTE
RULE = ("seulement tant que son serveur répond et que l'outil est celui qui a été approuvé ; ce qu'elle y met part "
        "de la machine ; selon qui lui parle, l'appel part aussitôt ou attend un accord")
#: ce qui fait un appel : l'empreinte que la carte (ou l'opérateur) approuve porte sur ces champs
PINNED = ("server", "remote", "fingerprint", "args")
#: ce que la raison d'un échec montre d'elle, dans la boucle
WHY_CHARS = 300
#: ce qu'un service a rendu n'est plus annoncé passé ce délai (il reste dans la console)
TOO_LATE = 6 * HOUR
#: ce qu'on garde des demandes (les plus anciennes s'effacent)
REQUESTS_KEPT = 100
#: ce qu'on garde d'une réponse (le contenu journalisé)
ANSWER_KEPT = 8000
PROVENANCE = "mcp:"
#: au travail, un épisode reçoit au plus tant d'issues de ses demandes d'avant (les plus anciennes d'abord : les
#: autres attendent le travail suivant, ADR 0255)
BACK_MAX = 4


class ServerSeen(Payload):
    """Ce que la console doit pouvoir signaler d'un serveur sans le joindre : son état, ce qui attend l'opérateur."""

    name: str
    state: str
    #: des outils à regarder (nouveaux) ou à réapprouver (changés)
    review: int = 0
    #: les outils qu'elle a en main de lui
    offered: int = 0


class Status(Payload):
    """L'état des serveurs, journalisé quand il change (jamais un contenu : des noms et des nombres)."""

    servers: tuple[ServerSeen, ...] = ()


@dataclass(frozen=True, slots=True)
class Request:
    """Un appel qui demandait un accord, de la proposition à ce qu'elle en a dit."""

    proposal: int
    server: str
    remote: str
    #: l'adresse de la personne de l'épisode (à qui le dire) ; vide en travail
    target: str
    approval: str
    at: int
    expires: int
    request: str
    args_json: str = "{}"
    context: str = ""
    #: ce qu'elle garde de ce que le service rendra (``keep`` de la ligne d'accès qui a permis la demande)
    keep: str = ""
    status: str = WAITING
    by: str = ""
    done_at: int = 0
    text_ref: str = ""
    told: bool = False
    #: d'où vient une demande faite au travail : la cible de l'épisode (``project:12``, ``goal:7``, une tâche) — là
    #: où son issue reviendra (ADR 0255) ; vide en conversation
    origin: str = ""
    #: l'épisode de travail, parti sur cette cible après l'issue, dont le prompt la montre ; vide tant qu'aucun n'est
    #: parti, et de nouveau s'il n'a pas abouti
    shown_in: str = ""
    #: cet épisode a abouti : l'issue est lue, elle ne se remontre plus
    seen: bool = False


@dataclass(frozen=True, slots=True)
class McpState:
    servers: tuple[ServerSeen, ...] = ()
    requests: FrozenDict[int, Request] = field(default_factory=FrozenDict)


#: v2 : une demande faite au travail garde d'où elle vient, l'épisode qui montre son issue et si elle est lue
#:     (``origin``, ``shown_in``, ``seen`` : ADR 0255). L'état se reconstruit du journal ; une demande d'avant, qui
#:     ne disait pas d'où elle venait, ne revient à aucun travail.
MCP = Faculty("mcp", state=McpState, init=lambda p: McpState(), state_version=2)
MCP.declare(*c.ALL)
STATUS = MCP.event("status", Status)


@MCP.reducer(STATUS)
def _status(s: McpState, e: Any, cx: Any) -> McpState:
    return replace(s, servers=tuple(e.data.servers))


def _keep(requests: FrozenDict[int, Request]) -> FrozenDict[int, Request]:
    while len(requests) > REQUESTS_KEPT:
        requests = requests.delete(min(requests))
    return requests


@MCP.reducer(rt.EFFECT_PROPOSED)
def _proposed(s: McpState, e: Any, cx: Any) -> McpState:
    d = e.data
    if d.capability != c.CALL:
        return s
    args = rt.proposal_args(d.args_json)
    req = Request(proposal=e.seq, server=str(args.get("server") or ""), remote=str(args.get("remote") or ""),
                  target=str(args.get("target") or ""), approval=str(args.get("approval") or ""), at=e.at,
                  expires=rt.arg_int(args, rt.EXPIRES), request=str(args.get("request") or ""),
                  args_json=d.args_json, context=d.context, keep=str(args.get("keep") or ""),
                  status=WAITING if d.approval else APPROVED, origin=str(args.get("origin") or ""))
    return replace(s, requests=_keep(s.requests.set(e.seq, req)))


@MCP.reducer(rt.EFFECT_RESOLVED)
def _resolved(s: McpState, e: Any, cx: Any) -> McpState:
    d = e.data
    req = s.requests.get(d.proposal)
    if req is None:
        return s
    status = APPROVED if d.approved else (EXPIRED if d.by == EXPIRER else REFUSED)
    return replace(s, requests=s.requests.set(d.proposal, replace(
        req, status=status, by=d.by, done_at=0 if d.approved else e.at)))


@MCP.reducer(rt.EFFECT_EXECUTED)
def _executed(s: McpState, e: Any, cx: Any) -> McpState:
    d = e.data
    req = s.requests.get(d.proposal)
    if req is None or d.ok:
        return s  # réussi : ``mcp.answered`` suit, avec ce qu'il a rendu
    return replace(s, requests=s.requests.set(d.proposal, replace(req, status=FAILED, done_at=e.at)))


@MCP.reducer(c.ANSWERED)
def _answered(s: McpState, e: Any, cx: Any) -> McpState:
    d = e.data
    req = s.requests.get(d.proposal)
    if req is None:
        return s
    return replace(s, requests=s.requests.set(d.proposal, replace(
        req, status=ANSWERED if d.ok else FAILED, done_at=e.at, text_ref=d.text.ref or "")))


@MCP.reducer(rt.UTTERANCE)
def _uttered(s: McpState, e: Any, cx: Any) -> McpState:
    """Ce que son prompt lui montrait d'une réponse (``mcp:<proposition>``) quand elle a parlé : c'est dit."""
    d = e.data
    if not d.visible:
        return s
    requests = s.requests
    for p in d.provenance:
        if not p.startswith(PROVENANCE):
            continue
        try:
            n = int(p[len(PROVENANCE):])
        except ValueError:
            continue
        req = requests.get(n)
        if req is not None and req.status in FINAL and not req.told:
            requests = requests.set(n, replace(req, told=True))
    return s if requests is s.requests else replace(s, requests=requests)


def origin_of(episode: Any) -> str:
    """D'où vient une demande faite au travail : la cible de l'épisode quand ce n'est pas quelqu'un (un projet, un
    but, une tâche) — c'est là que son issue reviendra (ADR 0255). Vide quand une personne est en face : c'est à elle
    qu'elle le dira."""
    target = (episode.target if episode is not None else None) or ""
    return target if is_work_target(target) else ""


@MCP.reducer(rt.EPISODE_STARTED)
def _work_started(s: McpState, e: Any, cx: Any) -> McpState:
    """Un travail part sur une cible où elle avait fait des demandes : leurs issues déjà là, pas encore lues, sont
    pour lui — ``BACK_MAX`` au plus, les plus anciennes d'abord ; les autres attendent le suivant. Une issue remise à
    un épisode d'avant qui n'a rien réglé passe à celui-ci."""
    origin = e.data.target or ""
    if not is_work_target(origin):
        return s
    due = sorted((r for r in s.requests.values() if r.origin == origin and r.status in FINAL and not r.seen),
                 key=lambda r: r.proposal)[:BACK_MAX]
    requests = s.requests
    for r in due:
        if r.shown_in != e.correlation:
            requests = requests.set(r.proposal, replace(r, shown_in=e.correlation))
    return s if requests is s.requests else replace(s, requests=requests)


@MCP.reducer(rt.EPISODE_ENDED)
def _work_ended(s: McpState, e: Any, cx: Any) -> McpState:
    """Ce travail a abouti : les issues que son prompt montrait sont lues, elles ne se remontrent plus. En panne,
    devancé, interrompu ou muet, il n'a rien réglé : elles restent à lire, le travail suivant les reprend."""
    if not is_work_target(e.data.target):
        return s
    done = e.data.outcome == Outcome.DONE
    requests = s.requests
    for n, r in s.requests.items():
        if r.shown_in == e.correlation and not r.seen:
            requests = requests.set(n, replace(r, seen=True) if done else replace(r, shown_in=""))
    return s if requests is s.requests else replace(s, requests=requests)


@MCP.fact(c.UNTOLD)
def _untold(s: McpState, cx: Any, proposal: int) -> bool:
    req = s.requests.get(proposal)
    return req is not None and req.status in FINAL and not req.told


def summary(port: Any) -> tuple[ServerSeen, ...]:
    """Ce que le port dit de ses serveurs, réduit à ce que la console signale."""
    offered: dict[str, int] = {}
    for t in port.offered():
        offered[t.server] = offered.get(t.server, 0) + 1
    return tuple(ServerSeen(name=st.name, state=st.state, review=len(st.new) + len(st.changed),
                            offered=offered.get(st.name, 0)) for st in port.statuses())


def status_drafts(s: McpState, port: Any) -> tuple[Any, ...]:
    """Le brouillon de ``mcp.status`` s'il a changé (rien sinon : le journal n'écrit pas deux fois la même chose)."""
    now = summary(port)
    return (STATUS.draft(servers=now),) if now != s.servers else ()


class ExternalArgs(BaseModel):
    """Les arguments d'un outil venu d'ailleurs : son schéma les vérifie (``ToolSpec.schema``), pas ce modèle."""

    model_config = ConfigDict(extra="allow")


def access_for(tool: Any, audience: Any, kind: str, close: Any = None, rights: Rights | None = None) -> tuple[str, str]:
    """Ce qu'elle fait d'un outil devant cette audience, dans cette sorte d'épisode, et ce qu'elle garde de ce qu'il
    rend : la première de ses lignes d'accès qui les désigne (``close`` : qui est proche d'elle), sinon la ligne par
    défaut, serrée par le tableau du canal et par le plafond (ADR 0131, 0133, 0134 : ``rights``, ce que le registre
    donne). ``non`` sans personne."""
    got = tool_allowance(tool.access, tool.default, audience, kind, tool.nature != "lecture", rights or Rights(),
                         close=close, outside=True)
    return grants_of(got)


def bundle_line(tool: Any) -> str:
    """La ligne de son catalogue pour un serveur : à quoi il sert, quand s'en servir, d'où il vient."""
    where = phrase("mcp.bundle.local") if tool.local else phrase("mcp.bundle.remote")
    when = phrase("mcp.bundle.when", when=tool.when_to_use) if tool.when_to_use else ""
    return phrase("mcp.bundle.line", where=where, when=when, purpose=tool.purpose)


def label(server: str) -> str:
    return quoted(inert(server, 40))


def call_digest(args: Mapping[str, Any]) -> str:
    """L'empreinte de ce qui partirait : le serveur, l'outil approuvé (son empreinte), ses arguments, qui décide."""
    return rt.call_digest(args, PINNED)


#: ce qu'une consultation garde de sa réponse, pour la relecture de la nuit (ADR 0085)
CONSULTED_MAX = 2500


async def _call(t: Any, args: ExternalArgs, ctx: Any, keep: str) -> ToolResult:
    """L'appel part dans la boucle : elle lit la réponse aussitôt, avec ce qu'elle vaut (``keep``)."""
    port = ctx.ports.get("mcp")
    data = args.model_dump()
    result = await port.call(t.server, t.remote, data)
    text = result.text
    if result.ok and result.files:  # un PDF rendu tel quel : gardé comme une pièce, lu ici (ADR 0347)
        ok, text = await read_files(result.files, ctx, keep)
        result = replace(result, ok=ok)
    if not result.ok:
        return ToolResult(ok=False, content=phrase("mcp.tools.failed", server=label(t.server), text=inert(text, 600)))
    ep = ctx.frame.episode
    # ce qu'elle lit (une recherche, une page) se garde comme une lecture, relue la nuit (ADR 0085). En
    # conversation, c'est lu pour quelqu'un (ADR 0110) : ce qu'on cherchait (les arguments) est à lui et ne se
    # garde pas ; ce qu'elle a lu porte son nom, et la nuit n'en retient que les nouvelles et les faits publics
    asked_by = (ep.target or "") if ep is not None and ep.kind in CONVERSATIONAL else ""
    reads_world = keep == "public" and t.nature == "lecture"
    if reads_world and ep is not None and visible(text).strip() and (ep.kind in WORKING or asked_by):
        sought = inert(json.dumps(data, ensure_ascii=False, sort_keys=True), 200)
        goal = goal_of(ep.target) if ep.kind == Kind.STEP else None
        document = document_key(str(data.get("url") or "")) if goal and t.server == "web" and t.remote == "read" else 0
        await ctx.emit(c.CONSULTED.draft(
            source=f"mcp:{t.server}"[:200],
            document=document, goal=goal or 0,
            ref=f"{t.remote}:{call_digest({'server': t.server, 'remote': t.remote, 'args': data})}",
            title=Content.of(inert(t.remote if asked_by else f"{t.remote} {sought}", 250),
                             level=int(Sensitivity.ANODYNE)),
            excerpt=Content.of(inert(text, CONSULTED_MAX), level=int(Sensitivity.ANODYNE)), depth="page",
            asked_by=asked_by[:200]))
    # comment raconter ce qu'elle a lu a une seule maison, ses outils dans son prompt (runtime.tool_offer.acting) : la
    # réponse de l'outil n'y ajoute pas de consigne (ADR 0154 ; la sonde du 2026-10-14 l'entendait commenter la
    # page, « je n'ai lu que le début » — à surveiller au banc). Elle part entière, sans ses caractères invisibles :
    # la boucle la cite et la borne à ce que lit l'épisode, coupée à une frontière (ADR 0163)
    return ToolResult(content=phrase("mcp.tools.answered", server=label(t.server)) + "\n"
                              + (visible(text).strip() or phrase("approvals.nothing")),
                      floor=KEEP_FLOORS.get(keep, 0), unkept=keep == "rien")


async def _ask(t: Any, level: str, args: ExternalArgs, ctx: Any, keep: str) -> ToolResult:
    """Un appel qui demande un accord : il propose l'appel (rien ne part) et le dit. La carte va à la personne en
    face (``carte``), ou à sa propriétaire quand c'est elle en face (``toi``) ; sinon, l'opérateur décide. Au
    travail, la demande garde d'où elle vient (``origin``) : son issue reviendra au travail suivant, au même endroit."""
    ep = ctx.frame.episode
    target, in_chat = rt.approval_route(ep, ctx.frame.audience, level)
    origin = origin_of(ep)
    data = args.model_dump()
    call = {"server": t.server, "remote": t.remote, "args": data, "fingerprint": t.fingerprint, "keep": keep}
    if origin:
        call["origin"] = origin
    payload = rt.call_request(call, PINNED, request=f"{ctx.episode_id}:{ctx.call_key or ctx.call_id}",
                              target=target, in_chat=in_chat, now=ctx.frame.now)
    shown = inert(json.dumps(data, ensure_ascii=False, sort_keys=True), 300)
    commit = await ctx.propose(rt.EFFECT_PROPOSED.draft(
        capability=c.CALL, owner=c.OWNER, args_json=json.dumps(payload, ensure_ascii=False, sort_keys=True),
        summary=Content.of(phrase("mcp.calls.summary", tool=inert(t.remote, 80), server=inert(t.server, 40),
                                  args=shown)[:400], level=int(Sensitivity.PERSONAL)),
        approval=True, context=f"mcp:{t.server}", about=(target,) if target else ()))
    # en mode pro, la personne regarde son travail : elle attend sa décision avant de continuer (ADR 0165) ; un agent
    # à qui l'outil est prêté aussi (ADR 0394)
    if in_chat and waits_for_card(ep):
        proposal = commit.seqs[-1]
        decided = await ctx.until(lambda frame: _settled(frame, proposal),
                                  (payload[rt.EXPIRES] - ctx.frame.now) / US + EXPIRY_GRACE_S)
        if decided is not None:
            return _decided(decided.state(MCP.name).requests[proposal], ctx)
    if origin:  # au travail, c'est l'opérateur qui décide ; l'issue reviendra ici, au travail suivant
        return ToolResult(content=phrase("mcp.work.asked", who=phrase("approvals.operator")))
    who = phrase("approvals.in_chat") if in_chat else phrase("approvals.operator")
    return ToolResult(content=phrase("approvals.asked", who=who))


def _settled(frame: Frame, proposal: int) -> bool:
    req = frame.state(MCP.name).requests.get(proposal)
    return req is not None and req.status in FINAL


def _decided(req: Request, ctx: Any) -> ToolResult:
    """Ce qu'est devenue une demande attendue dans la boucle (ADR 0165) : ce que le service a rendu, ou pourquoi rien
    n'est parti. Son message suivant l'emporte comme dit (``mcp:<proposition>``) : l'initiative due ne le redit pas."""
    told = (f"{PROVENANCE}{req.proposal}",)
    store = ctx.ports.get("store")
    text = (store.content([req.text_ref]).get(req.text_ref) or "") if store is not None and req.text_ref else ""
    what = phrase("mcp.section.what", tool=inert(req.remote, 80), server=inert(req.server, 40))
    if req.status == ANSWERED:
        return ToolResult(content=phrase("mcp.tools.answered", server=label(req.server)) + "\n"
                          + (visible(text).strip() or phrase("approvals.nothing")),
                          floor=KEEP_FLOORS.get(req.keep, 0), unkept=req.keep == "rien", provenance=told)
    if req.status == FAILED:
        why = (phrase("approvals.section.failed_said", what=what) + "\n" + cite(text, WHY_CHARS) if text.strip()
               else phrase("approvals.section.failed", what=what))
        return ToolResult(ok=False, content=why, provenance=told)
    if req.status == EXPIRED:
        return ToolResult(ok=False, content=phrase("approvals.section.expired", what=what), provenance=told)
    return ToolResult(ok=False, content=phrase("approvals.section.refused", what=what), provenance=told)


def _handler(t: Any) -> Any:
    async def handler(args: ExternalArgs, ctx: Any) -> ToolResult:
        if ctx.ports.get("mcp") is None:
            return ToolResult(ok=False, content=phrase("mcp.unavailable"))
        ep = ctx.frame.episode
        level, keep = access_for(t, ctx.frame.audience, ep.kind if ep is not None else "", social_c.is_close(ctx.frame),
                                 rights_of(ctx.frame.env))
        if level == NO:
            return ToolResult(ok=False, content=phrase("mcp.tools.closed"))
        if level == ALONE:
            return await _call(t, args, ctx, keep)
        return await _ask(t, level, args, ctx, keep)

    return handler


def _gate(t: Any) -> Any:
    def served(audience: Any, kind: str, frame: Any = None) -> bool:
        """Seulement quand une ligne d'accès de son service le laisse servir devant cette personne, à ce moment-là.

        ADR 0131 : la première ligne qui la désigne décide, sinon la ligne par défaut ; jamais dans un salon ni avec
        une inconnue."""
        close = social_c.is_close(frame) if frame is not None else None
        return access_for(t, audience, kind, close, rights_of(frame.env) if frame is not None else None)[0] != NO

    return served


def specs_of(offered: Sequence[Any]) -> tuple[list[ToolSpec], dict[str, str]]:
    """Ses outils et leurs lots, d'après l'instantané approuvé du port."""
    tools: list[ToolSpec] = []
    bundles: dict[str, str] = {}
    for t in offered:
        episodes = frozenset().union(*(EPISODES.get(e, frozenset()) for e in t.episodes))
        if not episodes:
            continue
        bundle = f"{FAMILY}.{t.server}"
        bundles[bundle] = bundle_line(t)
        tools.append(ToolSpec(
            MCP.name, t.name, inert(t.description, 1024) or phrase("mcp.tool_fallback", server=t.server), ExternalArgs,
            _handler(t), bundle, episodes, max_calls_per_episode=t.max_calls, fits=_gate(t), rule=RULE,
            schema=dict(t.schema), in_hand=t.in_hand, outside=True,
            alone=t.nature != "lecture"))  # un outil qui agit ailleurs passe seul ; ceux qui lisent, ensemble (0346)
    return tools, bundles


@MCP.tool_source(FAMILY)
def _source(ports: Mapping[str, Any]) -> tuple[list[ToolSpec], dict[str, str]]:
    port = ports.get("mcp")
    if port is None:
        return [], {}
    return specs_of(port.offered())


@MCP.process("mcp.watch", max_quantum_s=300, priority=80)
class Watch:
    """Rejoindre et relister les serveurs actifs : un outil changé est suspendu, un serveur revenu reprend."""

    def __init__(self) -> None:
        #: le premier passage, fixé à la première lecture : « maintenant + une minute » relu à chaque réveil de
        #: l'ordonnanceur reculait sans cesse — il ne passait jamais, et un serveur tombé au démarrage ne revenait
        #: pas (sonde du 2026-10-13)
        self.first: int | None = None

    def next_due(self, s: McpState, frame: Frame, last_run: int | None) -> int | None:
        if last_run is None:  # le premier passage peu après le démarrage : les serveurs ont été joints entre-temps
            if self.first is None:
                self.first = frame.now + FIRST_WATCH
            return self.first
        return max(frame.now, last_run + WATCH_EVERY)

    async def run(self, ctx: Any) -> None:
        port = ctx.ports.get("mcp")
        if port is None:
            return
        await port.refresh()
        drafts = status_drafts(ctx.state, port)
        if drafts:
            await ctx.emit(*drafts)


from mika.plugins.mcp import calls as calls  # noqa: E402
from mika.plugins.mcp import inspect as inspect  # noqa: E402
from mika.plugins.mcp import prompt as prompt  # noqa: E402
