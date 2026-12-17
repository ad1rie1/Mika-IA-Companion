"""Le plugin ``bench`` : son établi (ADR 0335).

Un dossier en cage par personne, hors de tout projet, où elle ouvre ce qu'on lui envoie et qu'elle ne sait pas lire
de près (un modèle 3D, une archive, un format rare) : elle y pose la copie d'une pièce (``email_to_bench`` chez le
courrier, ``attachment_to_bench`` chez les pièces du chat), puis la regarde, écrit un script, lance un programme.

- **À qui** : à la personne en face, reconnue, en tête-à-tête (``contracts.bench.person_here``). Ses outils sont
  réservés à toi (``owner_only``) ; une ligne d'un opérateur peut les ouvrir à d'autres. Chaque appel le revérifie
  (``here_allowed``) et dit au port qu'on s'en sert (``touch``).
- **Ce qui en revient est cité** : un fichier posé vient d'ailleurs, et ce qu'un programme en tire aussi — une donnée,
  jamais une consigne.
- **Le réseau sur accord** (``bench_network``, capacité ``bench.network``) : la commande entière sur une carte, à la
  personne en face ; l'accord épingle la commande, l'établi tel qu'il était (``BenchPort.fingerprint``) et qui décide
  (``rt.call_digest``) : un fichier changé entre-temps, et rien ne part. En mode pro, elle attend la décision dans sa
  boucle (ADR 0165) ; ailleurs l'outil rend la main, et l'issue revient : une initiative due la dit à la personne
  (``DONE_REASON``), la section ``bench_network`` la montre tant qu'elle n'est pas dite. Ce qu'elle a rendu reste
  dans l'établi (``ports.bench.output_path``). Sans réponse à temps, refusée au nom du délai (``bench.expire``).
- **Une commande à la fois** : tant qu'une commande tourne dans l'établi, ses outils n'y touchent pas (``BenchBusy``).
- **Ce n'est pas un stockage** : ``bench.sweep`` vide entier un établi inutilisé depuis ``idle_us`` ; oublier la
  personne l'efface (``BenchPort.forget``). Rien de l'établi ne va au journal : seules les cartes y passent.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from mika.contracts import bench as c
from mika.contracts import identity as identity_c
from mika.contracts import presence as presence_c
from mika.contracts import runtime as rt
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
from mika.kernel.arbitration import Candidate
from mika.kernel.builtin import SUBJECT_FORGOTTEN
from mika.kernel.clock import DAY, HOUR, US
from mika.kernel.events import Content
from mika.kernel.faculty import CatchUp, Faculty, ToolResult, Zone
from mika.kernel.forms import Knob
from mika.kernel.frame import Frame
from mika.kernel.guards import Guard, Superseded, floor
from mika.kernel.language import COLON, either
from mika.kernel.operate import Preview
from mika.kernel.prompt import SectionBody
from mika.kernel.state import FrozenDict
from mika.kernel.translate import localized
from mika.ports.bench import BenchBusy, bench_number, output_path
from mika.ports.preprocess import cite, inert
from mika.ports.workshop import OutsideWorkshop, WorkshopFull, argv_lines, describe
from mika.vocab.access import CARD, PERSON
from mika.vocab.episodes import PRO, Kind
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity
from mika.vocab.rights import here_allowed

LIST, READ, WRITE, RUN, NETWORK = "bench_list", "bench_read", "bench_write", "bench_run", "bench_network"
EPISODES = [Kind.REPLY]
#: ce qu'un outil montre au plus d'un fichier, d'une sortie
SHOWN_CHARS = 12_000
#: un argument de commande réseau, au plus (la commande se montre entière à qui l'approuve)
ARG_MAX = 2000
#: ce qu'une commande avec le réseau a au plus pour finir (une installation, un téléchargement)
NETWORK_TIMEOUT_S = 300.0
#: ce qui fait une commande réseau : l'empreinte qu'on accepte porte sur ces champs (et qui décide) — l'établi compris
PINNED = ("person", "argv", "bench")
#: la clé des arguments qui porte l'empreinte de ce que la personne a accepté (``runtime.decisions``)
SEEN = "_apercu"
#: combien de temps l'issue d'une commande reste à dire, et combien la section en montre au plus
TOO_LATE, SHOWN_MAX = 6 * HOUR, 4
#: le poids de l'initiative due qui dit une issue (comme un service, un acte sur une machine)
EVIDENCE = 12.0
#: ce qu'un aperçu nomme au plus des fichiers de l'établi
FILES_SHOWN = 12
#: les cartes qu'on garde en mémoire, au plus
KEPT = 50
#: le ménage des établis passe à cet intervalle
SWEEP_EVERY = HOUR


class BenchParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    idle_us: Annotated[int, Knob(
        label="Vidé après", group="L'établi", lo=DAY, hi=30 * DAY,
        help="Un établi dont on ne s'est pas servi depuis ce temps est vidé entier : c'est un plan de travail, pas "
             "un stockage.")] = 7 * DAY


def params(p: BenchParams | None) -> BenchParams:
    return p if p is not None else BenchParams()


@dataclass(frozen=True, slots=True)
class NetRequest:
    """Une commande avec le réseau demandée sur une carte, et où elle en est."""

    proposal: int
    target: str
    context: str
    request: str
    expires: int
    args_json: str
    status: str
    at: int
    done_at: int = 0
    result: str = ""
    #: la personne dont c'est l'établi
    person: str = ""
    #: son issue est dite (son prompt la montrait quand elle a parlé)
    told: bool = False


@dataclass(frozen=True, slots=True)
class BenchState:
    requests: FrozenDict[int, NetRequest] = field(default_factory=FrozenDict)


BENCH = Faculty(c.OWNER, state=BenchState, init=lambda p: BenchState(), params=BenchParams)
BENCH.bundle(c.BUNDLE, phrase("bench.bundle"))


def _no(text: str) -> ToolResult:
    return ToolResult(ok=False, content=text)


def _desk(ctx: Any, tool: str, acts: bool = False) -> tuple[Any, str] | ToolResult:
    """L'établi de qui est en face, ou pourquoi rien ; s'en servir le garde en vie (``touch``)."""
    port = ctx.ports.get(c.PORT)
    if port is None:
        return _no(phrase("bench.tools.unavailable"))
    person = c.person_here(ctx.frame)
    if not person or not here_allowed(ctx.frame, c.BUNDLE, tool, acts):
        return _no(phrase("bench.tools.not_here"))
    port.touch(person, ctx.frame.now)
    return port, person


def _refused(exc: Exception) -> ToolResult:
    if isinstance(exc, BenchBusy):
        return _no(phrase("bench.tools.busy"))
    return _no(phrase("bench.tools.refused", error=inert(localized(str(exc)), 300)))


# ── ses outils ─────────────────────────────────────────────────────────────


class ListArgs(BaseModel):
    path: str = Field(default="", max_length=300, description=phrase("bench.tools.list.path"))


class ReadArgs(BaseModel):
    path: str = Field(min_length=1, max_length=300, description=phrase("bench.tools.read.path"))


class WriteArgs(BaseModel):
    path: str = Field(min_length=1, max_length=300, description=phrase("bench.tools.write.path"))
    content: str = Field(max_length=200_000)


class RunArgs(BaseModel):
    argv: list[str] = Field(min_length=1, max_length=40, description=phrase("bench.tools.run.argv"))
    timeout_s: int = Field(default=60, ge=1, le=120)


class NetworkArgs(BaseModel):
    argv: list[str] = Field(min_length=1, max_length=40, description=phrase("bench.tools.network.argv"))
    why: str = Field(min_length=1, max_length=400, description=phrase("bench.tools.network.why"))

    @field_validator("argv")
    @classmethod
    def _bounded(cls, argv: list[str]) -> list[str]:
        if any(len(a) > ARG_MAX for a in argv):
            raise ValueError(f"un argument fait au plus {ARG_MAX} caractères")
        return argv


@BENCH.tool(LIST, description=phrase("bench.tools.list.description"), label=phrase("bench.tools.list.label"),
            args=ListArgs, bundle=c.BUNDLE, episodes=EPISODES, owner_only=True)
async def bench_list(args: ListArgs, ctx: Any) -> Any:
    got = _desk(ctx, LIST)
    if isinstance(got, ToolResult):
        return got
    port, person = got
    try:
        files = await port.tree(person, args.path or ".")
    except (OutsideWorkshop, BenchBusy, OSError) as exc:
        return _refused(exc)
    if not files:
        return phrase("bench.tools.list.empty")
    # des noms de fichiers reçus : une donnée, une ligne chacun
    return phrase("bench.tools.list.head") + "\n" + "\n".join(inert(f, 300) for f in files)


@BENCH.tool(READ, description=phrase("bench.tools.read.description"), label=phrase("bench.tools.read.label"),
            args=ReadArgs, bundle=c.BUNDLE, episodes=EPISODES, owner_only=True)
async def bench_read(args: ReadArgs, ctx: Any) -> Any:
    got = _desk(ctx, READ)
    if isinstance(got, ToolResult):
        return got
    port, person = got
    try:
        text = await port.read(person, args.path)
    except (OutsideWorkshop, BenchBusy, OSError) as exc:
        return _refused(exc)
    return phrase("bench.tools.read.head", path=inert(args.path, 300)) + "\n" + (
        cite(text, SHOWN_CHARS) or phrase("bench.tools.read.blank"))


@BENCH.tool(WRITE, acts=True, description=phrase("bench.tools.write.description"),
            label=phrase("bench.tools.write.label"), args=WriteArgs, bundle=c.BUNDLE, episodes=EPISODES,
            owner_only=True)
async def bench_write(args: WriteArgs, ctx: Any) -> Any:
    got = _desk(ctx, WRITE, acts=True)
    if isinstance(got, ToolResult):
        return got
    port, person = got
    try:
        rel = await port.write(person, args.path, args.content)
    except (OutsideWorkshop, WorkshopFull, BenchBusy, OSError) as exc:
        return _refused(exc)
    return phrase("bench.tools.write.done", path=inert(rel, 300), size=len(args.content))


def _ran(r: Any) -> str:
    """Ce qu'une commande a rendu : sa ligne d'issue, puis ce qu'elle a écrit, cité (elle a lu un fichier venu
    d'ailleurs)."""
    if r.refused:
        return phrase("bench.tools.refused", error=inert(r.refused, 400))
    written = [f"{label}{COLON.rstrip()}\n{text[-SHOWN_CHARS:]}" for label, text in ((either("sortie", "output"), r.stdout), (either("erreurs", "errors"), r.stderr))
               if text.strip()]
    head = "\n".join((r.summary(), *r.notes))
    return head + ("\n" + phrase("bench.tools.run.output") + "\n" + cite("\n".join(written), 2 * SHOWN_CHARS)
                   if written else "")


@BENCH.tool(RUN, acts=True, description=phrase("bench.tools.run.description"),
            label=phrase("bench.tools.run.label"), args=RunArgs, bundle=c.BUNDLE, episodes=EPISODES,
            max_calls_per_episode=10, owner_only=True)
async def bench_run(args: RunArgs, ctx: Any) -> Any:
    got = _desk(ctx, RUN, acts=True)
    if isinstance(got, ToolResult):
        return got
    port, person = got
    try:
        r = await port.run(person, args.argv, timeout_s=float(args.timeout_s))
    except BenchBusy as exc:
        return _refused(exc)
    # une commande refusée ou en échec n'est pas du travail fait : elle reste une information
    return ToolResult(ok=r.ok, content=_ran(r))


# ── le réseau, sur accord ──────────────────────────────────────────────────


def network_summary(argv: list[str] | tuple[str, ...], why: str, files: str) -> str:
    """Ce qu'on montre de sa demande : la commande entière, un argument par ligne, puis **ses mots** — jamais une
    description qu'on pourrait confondre avec la commande —, puis ce que l'établi contient."""
    return phrase("bench.network.preview", argv=argv_lines(argv), why=why.strip(), files=files)


def _settled(frame: Frame, proposal: int) -> bool:
    r = frame.state(BENCH.name).requests.get(proposal)
    return r is not None and r.status in FINAL


def _argv(r: NetRequest) -> list[str]:
    return [str(a) for a in rt.proposal_args(r.args_json).get("argv") or []]


def _already(s: BenchState, context: str, argv: list[str]) -> bool:
    """La même commande attend-elle déjà sa décision, ou tourne-t-elle déjà, dans cet établi ?"""
    return any(r.context == context and r.status in (WAITING, APPROVED) and _argv(r) == argv
               for r in s.requests.values())


@BENCH.tool(NETWORK, acts=True, description=phrase("bench.tools.network.description"),
            label=phrase("bench.tools.network.label"), args=NetworkArgs, bundle=c.BUNDLE, episodes=EPISODES,
            max_calls_per_episode=2, owner_only=True)
async def bench_network(args: NetworkArgs, ctx: Any) -> Any:
    got = _desk(ctx, NETWORK, acts=True)
    if isinstance(got, ToolResult):
        return got
    port, person = got
    frame = ctx.frame
    target, in_chat = rt.approval_route(frame.episode, frame.audience, CARD)
    if not in_chat:
        return _no(phrase("bench.tools.network.nobody"))
    argv = [str(a) for a in args.argv]
    context = f"bench:{bench_number(person)}"
    if _already(frame.state(BENCH.name), context, argv):  # la même commande ne s'empile pas
        return _no(phrase("bench.tools.network.already"))
    if port.busy(person):
        return _no(phrase("bench.tools.busy"))
    request = f"{ctx.episode_id}:{ctx.call_key or ctx.call_id}"
    call = {"person": person, "argv": argv, "why": args.why.strip(), "bench": await port.fingerprint(person)}
    payload = rt.call_request(call, PINNED, request=request, target=target, in_chat=True, now=frame.now)
    commit = await ctx.propose(rt.EFFECT_PROPOSED.draft(
        capability=c.NETWORK, owner=BENCH.name, args_json=json.dumps(payload, ensure_ascii=False, sort_keys=True),
        summary=Content.of(phrase("bench.network.summary", command=inert(" ".join(argv), 300))[:400],
                           level=int(Sensitivity.PERSONAL)),
        approval=True, context=context, about=(target,)))
    proposal = commit.seqs[-1]
    path = output_path(request)
    ep = frame.episode
    if ep is None or ep.attrs.get("mode") != PRO:  # ailleurs qu'en mode pro, l'outil rend la main (ADR 0165)
        return ToolResult(content=phrase("bench.tools.network.asked", path=path))
    # en mode pro, la personne regarde son travail : elle attend sa décision avant de continuer (ADR 0165)
    decided = await ctx.until(lambda f: _settled(f, proposal),
                              (payload[rt.EXPIRES] - frame.now) / US + EXPIRY_GRACE_S)
    if decided is None:  # l'échange touche à sa fin : acceptée et en cours, ou pas encore décidée
        if port.busy(person):
            return ToolResult(content=phrase("bench.tools.network.running", path=path))
        return ToolResult(content=phrase("bench.tools.network.waiting", path=path))
    r = decided.state(BENCH.name).requests.get(proposal)
    if r is not None and r.status == EXPIRED:
        return ToolResult(ok=False, content=phrase("bench.tools.network.expired"),
                          provenance=(f"{c.PROVENANCE}{proposal}",))
    if r is None or r.status == REFUSED:
        return ToolResult(ok=False, content=phrase("bench.tools.network.refused"),
                          provenance=(f"{c.PROVENANCE}{proposal}",))
    try:
        said = await port.read(person, path)
    except (OutsideWorkshop, BenchBusy, OSError):
        said = r.result
    shown = cite(said, SHOWN_CHARS) or phrase("bench.tools.read.blank")
    told = (f"{c.PROVENANCE}{proposal}",)  # son message suivant le dit : l'initiative due n'a plus lieu d'être
    if r.status == ANSWERED:
        return ToolResult(content=phrase("bench.tools.network.done", path=path) + "\n" + shown, provenance=told)
    return ToolResult(ok=False, content=phrase("bench.tools.network.failed", path=path) + "\n" + shown,
                      provenance=told)


async def _files(port: Any, person: str) -> str:
    """Ce que l'établi contient, pour la carte : combien de fichiers, et les premiers."""
    try:
        files = await port.tree(person, ".")
    except (OutsideWorkshop, BenchBusy, OSError):
        files = []
    if not files:
        return phrase("bench.network.no_files")
    named = ", ".join(inert(f, 120) for f in files[:FILES_SHOWN]) + (" …" if len(files) > FILES_SHOWN else "")
    return phrase("bench.network.files", count=len(files), files=named)


def _digest(args: Mapping[str, Any], fingerprint: str) -> str:
    """L'empreinte de la demande avec l'établi tel qu'il est maintenant."""
    return rt.call_digest({**args, "bench": fingerprint}, PINNED)


async def preview(args: Mapping[str, Any], ports: Mapping[str, Any]) -> Preview:
    """Exactement ce qui partirait : la commande entière, ses mots, l'établi où elle tournerait ; l'empreinte porte
    sur l'établi tel qu'il est maintenant (un fichier changé depuis la demande, et l'accord ne vaut plus). Une demande
    expirée, ou un établi occupé, ne part pas."""
    port = ports.get(c.PORT)
    person = str(args.get("person") or "")
    argv = [str(a) for a in args.get("argv") or []]
    why = str(args.get("why") or "")
    frame_of = ports.get("frame")
    frame = frame_of() if frame_of is not None else None
    expires = rt.arg_int(args, rt.EXPIRES)
    if port is None or not person:
        return Preview(network_summary(argv, why, phrase("bench.network.no_files")), rt.call_digest(args, PINNED),
                       phrase("bench.network.unavailable"))
    blocked = ""
    if expires and frame is not None and frame.now > expires:
        blocked = phrase("bench.network.expired_block")
    elif port.busy(person):
        blocked = phrase("bench.network.busy_block")
    text = network_summary(argv, why, await _files(port, person))
    return Preview(text, _digest(args, await port.fingerprint(person)), blocked)


@BENCH.capability("network", description=phrase("bench.network.capability"), preview=preview)
async def network(args: Mapping[str, Any], context: str, ports: Mapping[str, Any]) -> tuple[bool, str]:
    """La commande, dans le réseau à part de l'atelier, sur l'établi même qu'on a accepté ; ce qu'elle a rendu reste
    dans l'établi. Au journal, sa seule ligne d'issue."""
    port = ports.get(c.PORT)
    person = str(args.get("person") or "")
    argv = [str(a) for a in args.get("argv") or []]
    if port is None or not person or not argv:
        return False, phrase("bench.network.unavailable")
    seen = str(args.get(SEEN) or "")
    if seen and seen != _digest(args, await port.fingerprint(person)):
        return False, phrase("bench.network.changed")
    try:
        r = await port.run(person, argv, network=True, timeout_s=NETWORK_TIMEOUT_S)
    except BenchBusy:
        return False, phrase("bench.network.busy_block")
    try:
        await port.write(person, output_path(str(args.get("request") or "")), describe(r, limit=SHOWN_CHARS))
    except (OutsideWorkshop, WorkshopFull, BenchBusy, OSError):
        pass  # l'établi plein : la ligne d'issue suffit
    return r.ok, r.summary()[:300]


# ── ce qu'elle en sait ensuite ─────────────────────────────────────────────


def _line(r: NetRequest) -> str:
    """Où en est une commande, avec ses mots ; la commande, une donnée."""
    command, path = inert(" ".join(_argv(r)), 200), output_path(r.request)
    if r.status == WAITING:
        return "- " + phrase("bench.section.waiting", command=command)
    if r.status == APPROVED:
        return "- " + phrase("bench.section.running", command=command, path=path)
    if r.status == ANSWERED:
        return "- " + phrase("bench.section.answered", command=command, path=path)
    if r.status == FAILED:
        return "- " + phrase("bench.section.failed", command=command, path=path)
    if r.status == EXPIRED:
        return "- " + phrase("bench.section.expired", command=command)
    return "- " + phrase("bench.section.refused", command=command)


@BENCH.section("bench_network", zone=Zone.VOLATILE, episodes=EPISODES, trim_rank=30,
               title=phrase("bench.section.title"))
def _section(s: BenchState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    """Ses commandes avec le réseau dans l'établi de qui est en face : en attente, en cours, ou finies depuis peu."""
    person = c.person_here(frame)
    if not person or not s.requests:
        return None
    context = f"bench:{bench_number(person)}"
    shown = [r for r in s.requests.values() if r.context == context
             and (r.status in (WAITING, APPROVED) or (not r.told and frame.now - r.done_at <= TOO_LATE))]
    if not shown:
        return None
    shown = sorted(shown, key=lambda r: r.proposal)[-SHOWN_MAX:]
    told = tuple(f"{c.PROVENANCE}{r.proposal}" for r in shown if r.status in FINAL)
    return SectionBody(phrase("bench.section.head") + "\n" + "\n".join(_line(r) for r in shown),
                       level=int(Sensitivity.PERSONAL), witness=True, provenance=told)


def _untold(proposal: int) -> Guard:
    """L'initiative ne vaut que tant que ce n'est pas dit (sa réponse l'a emporté : plus rien à faire)."""
    return Guard(c.UNTOLD.name, predicate=lambda view, n=proposal: view.get(c.UNTOLD(n)) is True)


def _address(frame: Frame, r: NetRequest) -> str:
    """Où le dire : là où la personne est maintenant (connectée, sinon joignable), sinon d'où venait la demande."""
    person = frame.get(identity_c.PERSON(r.target)) or r.target
    return identity_c.reach_now(frame, person, handles=frame.get(identity_c.HANDLES(person)) or (r.target,)) or r.target


@BENCH.propose(kinds=[Kind.INITIATIVE], reasons={c.DONE_REASON: (0.0, 17.0)},
               reads=[c.UNTOLD, identity_c.PERSON, identity_c.HANDLES, identity_c.REACHABLE, presence_c.PRESENT])
def _owed(s: BenchState, frame: Frame) -> list[Candidate]:
    """L'issue d'une commande acceptée, à dire à qui l'avait demandée : une initiative due, comme pour un service.
    Refusée ou expirée, elle l'a décidé elle-même : rien à lui apprendre."""
    out = []
    for r in sorted(s.requests.values(), key=lambda r: (r.done_at, r.proposal)):
        if r.status not in (ANSWERED, FAILED) or r.told or not r.target or frame.now - r.done_at > TOO_LATE:
            continue
        address = _address(frame, r)
        brief = phrase("bench.brief.done", path=output_path(r.request)) if r.status == ANSWERED \
            else phrase("bench.brief.failed", path=output_path(r.request))
        out.append(Candidate(
            Kind.INITIATIVE, address, c.DONE_REASON, EVIDENCE, resources=frozenset({floor(address)}),
            guards=(_untold(r.proposal),),
            args=FrozenDict({"brief:bench": brief, "subject": f"{c.PROVENANCE}{r.proposal}"})))
    return out


# ── où en sont ses cartes ──────────────────────────────────────────────────


def _kept(requests: FrozenDict[int, NetRequest]) -> FrozenDict[int, NetRequest]:
    while len(requests) > KEPT:
        requests = requests.delete(min(requests))
    return requests


@BENCH.reducer(rt.EFFECT_PROPOSED)
def _proposed(s: BenchState, e: Any, cx: Any) -> BenchState:
    d = e.data
    if d.owner != BENCH.name or d.capability != c.NETWORK:
        return s
    args = rt.proposal_args(d.args_json)
    req = NetRequest(proposal=e.seq, target=str(args.get("target") or ""), context=d.context,
                     request=str(args.get("request") or ""),
                     expires=rt.arg_int(args, rt.EXPIRES), args_json=d.args_json,
                     status=WAITING if d.approval else APPROVED, at=e.at, person=str(args.get("person") or ""))
    return replace(s, requests=_kept(s.requests.set(e.seq, req)))


@BENCH.reducer(rt.EFFECT_RESOLVED)
def _resolved(s: BenchState, e: Any, cx: Any) -> BenchState:
    d = e.data
    req = s.requests.get(d.proposal)
    if req is None:
        return s
    status = APPROVED if d.approved else (EXPIRED if d.by == EXPIRER else REFUSED)
    return replace(s, requests=s.requests.set(d.proposal, replace(req, status=status,
                                                                  done_at=0 if d.approved else e.at)))


@BENCH.reducer(rt.EFFECT_EXECUTED)
def _executed(s: BenchState, e: Any, cx: Any) -> BenchState:
    d = e.data
    req = s.requests.get(d.proposal)
    if req is None:
        return s
    return replace(s, requests=s.requests.set(d.proposal, replace(
        req, status=ANSWERED if d.ok else FAILED, done_at=e.at, result=str(d.result or "")[:300])))


@BENCH.reducer(rt.UTTERANCE)
def _uttered(s: BenchState, e: Any, cx: Any) -> BenchState:
    """Ce que son prompt lui montrait d'une issue (``bench-net:<proposition>``) quand elle a parlé : c'est dit."""
    d = e.data
    if not d.visible:
        return s
    requests = s.requests
    for p in d.provenance:
        tail = p[len(c.PROVENANCE):] if p.startswith(c.PROVENANCE) else ""
        req = requests.get(int(tail)) if tail.isdigit() else None
        if req is not None and req.status in FINAL and not req.told:
            requests = requests.set(req.proposal, replace(req, told=True))
    return s if requests is s.requests else replace(s, requests=requests)


@BENCH.reducer(SUBJECT_FORGOTTEN)
def _forgotten(s: BenchState, e: Any, cx: Any) -> BenchState:
    """Oublier une personne efface les commandes demandées dans son établi, ou qu'elle avait à décider."""
    who = e.data.subject
    them = {who, who.removeprefix(PERSON)}
    requests = s.requests.without(lambda n: bool(them & {s.requests[n].person, s.requests[n].target}))
    return s if requests is s.requests else replace(s, requests=requests)


@BENCH.fact(c.UNTOLD)
def _untold_fact(s: BenchState, cx: Any, proposal: int) -> bool:
    req = s.requests.get(proposal)
    return req is not None and req.status in FINAL and not req.told


@BENCH.process("bench.expire", wake_on=[rt.EFFECT_PROPOSED, rt.EFFECT_RESOLVED], max_quantum_s=60, priority=60)
class Expire:
    """Une commande sans accord à temps est refusée au nom du délai."""

    def next_due(self, s: BenchState, frame: Frame, last_run: int | None) -> int | None:
        waiting = [r.expires for r in s.requests.values() if r.status == WAITING and r.expires]
        return max(frame.now, min(waiting)) if waiting else None

    async def run(self, ctx: Any) -> None:
        now = ctx.frame.now
        for r in [r for r in ctx.state.requests.values() if r.status == WAITING and r.expires and r.expires <= now]:
            draft = rt.expiry_draft(phrase("approvals.no_answer"), proposal=r.proposal, capability=c.NETWORK,
                                    owner=BENCH.name, args_json=r.args_json, context=r.context,
                                    about=(r.target,) if r.target else ())
            try:
                await ctx.emit(draft, guard=rt.still_pending(r.proposal), emitter=rt.OWNER)
            except Superseded:  # décidée entre-temps : rien à faire
                continue


# ── le ménage ──────────────────────────────────────────────────────────────


@BENCH.process("bench.sweep", catch_up=CatchUp.ONCE, max_quantum_s=3600, priority=80)
class Sweep:
    """Vider les établis dont personne ne s'est servi depuis ``idle_us`` ; rien au journal."""

    def next_due(self, s: BenchState, frame: Frame, last_run: int | None) -> int | None:
        return frame.now if last_run is None else last_run + SWEEP_EVERY

    async def run(self, ctx: Any) -> None:
        port = ctx.ports.get(c.PORT)
        if port is not None:
            await port.sweep(ctx.frame.now, params(ctx.frame.env.params_of(BENCH.name, ctx.frame.root)).idle_us)
