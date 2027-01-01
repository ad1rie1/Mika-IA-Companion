"""Le pipeline d'épisode, fixe.

``admission → baux → départ gardé → enrichissements ∥ → composition → appel
(boucle d'outils) → analyse → seconde passe (runtime/second_pass.py) → prélude →
commit gardé → règlement``. Les règles du texte d'une réponse (le silence, la
redite, les passages à l'abri) sont dans ``runtime/reply_text.py``. Chaque
épisode composé laisse une trace (``runtime/traces.py``) : ce qui a été envoyé
au modèle, la composition, les outils et leurs résultats. Pendant tout
l'épisode, le Mind revérifie sa garde à chaque ajout d'autrui : si ce qu'il a
lu change (la personne a écrit entre-temps, un démenti d'identité est tombé…),
l'épisode est annulé et se règle en ``superseded`` — il n'est jamais livré en
retard. Les baux (la parole avec une personne, l'atelier d'un but) sont
rendus quoi qu'il arrive.

**Le tour de conversation.** Une réponse porte sur le tour de la personne
(ses messages encore sans réponse, au même endroit) et répond au dernier :
sa garde exige que ``reply_to`` soit toujours le dernier message du tour, si
bien qu'un nouveau message la supplante — elle sera recomposée en le lisant —
et son énoncé règle le tour entier (``answers``). Une rafale de trois messages
reçoit une seule réponse, qui les a tous lus ; une réponse ne part jamais en
retard sur une question dépassée.

**Toujours réglé, jamais un artefact.** Un épisode se règle une fois et une
seule (``episode.ended``), quoi qu'il arrive — une exception imprévue le règle
en ``failed``. Il ne livre jamais un marqueur de la boucle d'outils, ni un
silence déguisé (``[silence]``, ``**[SILENCE]**``, ``(silence)``…).

**Préemption.** Une réponse ne passe jamais derrière une initiative ou un
pas : la voie qui la reçoit annule l'épisode moins prioritaire en cours
(``preempted`` — l'arbitre le reproposera), tant qu'il n'écrit pas encore.

**Le prélude** (un murmure avant une initiative) passe *après* le départ
gardé de l'épisode principal et une fois sa réponse prête, sous la même
garde : si l'initiative est devancée avant de parler, le murmure ne part pas.

**Un mode** (``EpisodeRequest.mode``, le mode pro : ADR 0116) est choisi par
la personne pour un message, ou demandé par le candidat choisi (``mode`` dans
ses arguments : la relecture indépendante, ADR 0276) : il plie la politique de l'épisode (son rôle, sa
persona, ses étiquettes coupées, ses limites), peut taire la seconde passe,
ajoute sa consigne ; ``live`` : chaque moment de sa boucle
d'outils est montré en direct à la personne (le port ``activity``), puis la
fin de l'épisode. Rien de ce qui se montre n'est gardé.

**Où en est un épisode** (``EpisodeRunner.step_of``, ADR 0306) : il réfléchit
(il se compose, le modèle écrit), ou un outil tourne — lequel, depuis quand.
Tenu en mémoire pour chaque épisode en cours, lu par ceux qui attendent ce
qu'il produira (« Préremplir avec Mika ») ; ni journal, ni trace.

**Un fil de travail** (``EpisodeRequest.strand``, ADR 0164) est un tour à
lui : sa garde, sa file et la portée de ses écritures ne se mêlent pas à
celles du fil avec la personne, ni à celles d'un autre fil.

**L'effort de réflexion** d'un épisode (ADR 0287) est celui que demande le
candidat choisi (``effort`` dans ses arguments), sinon celui que la
composition lit pour lui (``effort`` : ce que la personne a forcé dans sa
conversation ou dans son fil) ; il part sur la requête (``LLMRequest.effort``)
et vaut pour toute sa boucle d'outils, pas pour la seconde passe. Rien de
demandé : le rôle décide (ADR 0285).
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

from mika.contracts import runtime as rt
from mika.contracts.runtime import EPISODE_ENDED, EPISODE_STARTED, UTTERANCE, ToolOutcome
from mika.kernel.arbitration import Row
from mika.kernel.builtin import LEASE, LEASE_ACQUIRED, LEASE_RELEASED
from mika.kernel.codec import canonical_json, to_plain
from mika.kernel.episode import EpisodeMode, EpisodePolicy, EpisodeScope, Outcome, Prelude
from mika.kernel.events import Content, Origin, VoiceProvenance
from mika.kernel.facts import FactView
from mika.kernel.frame import CLOSED, Audience, EpisodeRef, Frame
from mika.kernel.guards import Guard, Superseded, check, combine, floor
from mika.kernel.prompt import Budget, ChatPrompt, Composer, ComposeTrace, SectionBody
from mika.kernel.slots import PREEMPTED
from mika.kernel.state import FrozenDict, Root
from mika.ports.delivery import DONE, NOTE, TOOL_END, TOOL_START, Activity
from mika.ports.llm import (
    DEADLINE_AT,
    EFFORTS,
    Held,
    LLMGateway,
    LLMRequest,
    Message,
    PersonaRender,
    ToolDecl,
)
from mika.runtime.boundary import Failed, acall, call, describe
from mika.runtime.focus import highlight
from mika.runtime.reply_text import first_paragraphs, is_silence, repeats_last, shield, unshield
from mika.runtime.second_pass import AuthorOf, DraftPolisher, Polisher, Reannotator, SecondPass
from mika.runtime.state import RUNTIME, turn_upto, unanswered_at_end
from mika.runtime.tool_offer import acting, catalogue, declare, defers_tools, gate_of, offer
from mika.runtime.tools import (
    CONTEXT_FULL,
    DEADLINE_NEAR,
    FUTILE,
    LoopEvent,
    LoopResult,
    ToolContext,
    run_tool_loop,
)
from mika.runtime.traces import STABLE_KEY, EpisodeTraces
from mika.vocab import flows
from mika.vocab.episodes import CONVERSATIONAL, PREEMPTION_GUARD
from mika.vocab.phrasebook import phrase

if TYPE_CHECKING:
    from mika.runtime.mind import Mind

#: les issues d'une boucle d'outils qui n'a pas pu finir (plafond de tours, appel coupé ; sans plafond, sa fenêtre,
#: son échéance, des tours à vide : ADR 0336)
_UNFINISHED = frozenset({"max_turns", "truncated", CONTEXT_FULL, DEADLINE_NEAR, FUTILE})

PersonaProvider = Callable[[Frame, str], PersonaRender]
AudienceResolver = Callable[[Frame, "EpisodeRequest"], Audience]
#: ``(magasin, demande)`` → l'effort de réflexion que la composition lit pour cet épisode (ADR 0287) ; « » : aucun
EffortOf = Callable[[Any, "EpisodeRequest"], str]
#: ``(cadre, demande, audience)`` → ce qu'un épisode tient en plus de sa politique, que la composition lit au départ :
#: des lots en main (``EpisodeScope``, ADR 0336 : le projet où elle travaille dans un fil du mode pro)
ScopeOf = Callable[[Frame, "EpisodeRequest", Audience], EpisodeScope]
#: ``(texte, son nom)`` → (texte livrable, annotations) ; son nom vient de la persona rendue (vide : inconnu)
Parser = Callable[[str, str], tuple[str, Mapping[str, str]]]


@dataclass(frozen=True, slots=True)
class EpisodeRequest:
    kind: str
    target: str | None = None
    audience: Audience | None = None
    trigger: str = ""
    reply_to: int | None = None
    message: str = ""
    #: combien de caractères, au début de ``message``, la personne a tapés (la suite vient de ses pièces
    #: jointes) : le composeur coupe la suite d'abord ; ``None`` : rien à séparer
    typed_chars: int | None = None
    selected: Row | None = None
    reason: str = ""
    priority: int = 1
    extra_guard: Guard | None = None
    channel: str | None = None
    room: str | None = None
    #: L'état sur lequel la décision a été prise (une sélection de l'arbitre) :
    #: la garde se vérifie contre lui, pas contre l'état au démarrage — une
    #: initiative restée en file pendant que la personne écrivait est devancée.
    basis: Any = None
    #: ce sur quoi porte l'épisode quand ce n'est pas sa cible (``goal:12``)
    subject: str | None = None
    #: le ``seq`` de l'événement ``kernel.selected`` qui l'a choisi (journalisé dans ``episode.started``)
    selected_seq: int | None = None
    #: les personnes que son énoncé peut nommer sans les viser (``Utterance.about``) : la cible de
    #: l'épisode qu'un prélude précède
    about: tuple[str, ...] = ()
    #: la façon de répondre que la personne a demandée (``EpisodeRunner.modes``) ; ``""`` : l'ordinaire
    mode: str = ""
    #: le fil de travail où elle répond (``PerceptionReceived.strand``, ADR 0164) : un tour à lui, son historique à
    #: lui ; ``None`` : le fil avec la personne
    strand: str | None = None
    #: le terminal d'où le message est écrit (``PerceptionReceived.terminal``, ADR 0343) ; 0 : d'ailleurs
    terminal: int = 0
    #: l'effort de réflexion que demande le candidat choisi (``effort`` dans ses arguments, ADR 0287) ; ``""`` : ce
    #: que la composition lit pour lui (``EpisodeRunner.effort``), sinon le rôle
    effort: str = ""
    #: le geste de la personne auquel elle répond, sans message (``perception.gesture``, ADR 0369) : son ``seq``. Le
    #: fil la relit jusqu'à lui ; un message de la personne la supplante, ou s'y fond tant qu'elle attend son tour
    gesture: int | None = None


#: les étapes d'un épisode en cours (``EpisodeStep.phase``) : il réfléchit, ou un outil tourne
THINKING = "thinking"
TOOL = "tool"


@dataclass(frozen=True, slots=True)
class EpisodeStep:
    """Où en est un épisode en cours (ADR 0306) : ``THINKING`` (il se compose, le modèle écrit) ou ``TOOL`` (l'outil
    ``tool``, son libellé ``label``) ; ``started`` : le départ de l'épisode, ``since`` : celui de l'étape (µs)."""

    phase: str
    started: int
    since: int
    tool: str = ""
    label: str = ""


@dataclass(slots=True)
class EpisodeReport:
    id: str
    kind: str
    outcome: Outcome
    text: str | None = None
    detail: str = ""
    utterance_seq: int | None = None
    tools: list[tuple[str, bool]] = field(default_factory=list)
    trace: Any = None


@dataclass(slots=True)
class _Live:
    """Un épisode en cours : ce qu'il tient, ce qu'il a vu, où il en est."""

    id: str
    req: EpisodeRequest
    policy: EpisodePolicy
    frame0: Frame
    report: EpisodeReport
    task: asyncio.Task[Any] | None
    parent: str | None = None
    held: list[str] = field(default_factory=list)
    #: la trace de l'épisode, remplie au fil des phases (vide tant qu'il n'est pas composé)
    seen: dict[str, Any] = field(default_factory=dict)
    focus: rt.FocusChange | None = None
    loop: LoopResult = field(default_factory=lambda: LoopResult(text=""))
    settled: bool = False
    superseded: Superseded | None = None
    #: une annulation déjà demandée (``superseded`` ou ``preempted``) : jamais deux
    cancel: str | None = None
    #: il attend le modèle (ou ses outils) : une préemption l'interrompt sur-le-champ ; ailleurs elle est
    #: notée et prise au prochain passage (jamais une annulation au milieu d'un règlement)
    preemptible: bool = False
    #: il écrit son énoncé : plus rien ne l'interrompt
    committing: bool = False
    #: le mode qui plie sa politique (``None`` : l'ordinaire)
    mode: EpisodeMode | None = None
    #: l'échéance de l'épisode (``policy.deadline_s``), posée à son départ : une passe de plus s'y range
    deadline: asyncio.Timeout | None = None
    #: où il en est (ADR 0306) : réfléchir, ou un outil ; posé à son départ, suivi par son regard sur sa boucle
    step: EpisodeStep | None = None
    #: ce qu'il tient en plus de sa politique, lu au départ (``EpisodeRunner.scope``, ADR 0336)
    scope: EpisodeScope = field(default_factory=EpisodeScope)


@dataclass(frozen=True, slots=True)
class _Composed:
    """Ce que rend la composition d'un épisode (``EpisodeRunner._compose``)."""

    #: la requête du premier appel ; ``None`` : sans rôle, rien ne part au modèle
    request: LLMRequest | None
    #: les outils offerts, par nom (``tool_offer.offer``)
    tools: dict[str, Any]
    persona: PersonaRender | None
    prompt: ChatPrompt
    trace: ComposeTrace
    #: ce que tient son prompt, en caractères (le budget de son fournisseur) : la borne d'une boucle sans plafond
    room_chars: int = 0


class EpisodeRunner:
    def __init__(
        self,
        mind: Mind,
        gateway: LLMGateway | None,
        *,
        policies: Mapping[str, EpisodePolicy],
        persona: PersonaProvider | None = None,
        audience_of: AudienceResolver | None = None,
        parsers: Sequence[Parser] = (),
        polishers: Sequence[Polisher] = (),
        polished: Sequence[str] = (),
        reannotators: Sequence[Reannotator] = (),
        modes: Mapping[str, EpisodeMode] | None = None,
        composer: Composer | None = None,
        budget: Budget | None = None,
        lease_margin_s: float = 30.0,
        ports: Mapping[str, Any] | None = None,
        traces: EpisodeTraces | None = None,
        authors: AuthorOf | None = None,
        draft_polishers: Sequence[DraftPolisher] = (),
        effort: EffortOf | None = None,
        scope: ScopeOf | None = None,
    ) -> None:
        self.mind = mind
        self.ports = dict(ports or {})
        self.traces = traces
        self.gateway = gateway
        self.policies = dict(policies)
        self.persona = persona
        self.audience_of = audience_of
        self.parsers = list(parsers)
        #: la seconde passe sur sa parole et l'autrice d'un brouillon d'outil (``runtime/second_pass.py``)
        self.second = SecondPass(gateway, mind.clock, self._parse, polishers=polishers, polished=polished,
                                 reannotators=reannotators, authors=authors, draft_polishers=draft_polishers)
        #: les façons de répondre qu'un message peut demander, par nom (``EpisodeRequest.mode``)
        self.modes = dict(modes or {})
        self.composer = composer or Composer()
        self.budget = budget
        #: l'effort de réflexion lu pour un épisode qui n'en demande pas (``_effort``, ADR 0287) ; ``None`` : aucun
        self.effort = effort
        #: ce qu'un épisode tient en plus de sa politique, lu par la composition au départ (ADR 0336) ; ``None`` :
        #: rien
        self.scope = scope
        self.lease_margin_us = int(lease_margin_s * 1_000_000)
        #: ce que les facultés tirent d'un énoncé, journalisé juste après lui (``Bootstrap.interpret``) : ce que le
        #: modèle qui a répondu a lu de la personne (ADR 0093) ; ``None`` : personne n'interprète
        self.interpret: Callable[[int, str], Awaitable[None]] | None = None
        #: prévenu quand l'étape d'un épisode ouvert change (``step_of`` : un outil part, il réfléchit de nouveau) — ce
        #: que l'application pousse aux écrans (ADR 0308) ; ``None`` : personne. L'étape ne vit qu'en mémoire ; son
        #: départ et sa fin se disent au journal.
        self.on_step: Callable[[str], None] | None = None
        self._live: dict[str, _Live] = {}

    def yields(self, episode: str) -> bool:
        """Cet épisode cède son bail au premier plan (ADR 0306) : en cours ici, et pas lui-même au premier plan."""
        live = self._live.get(episode)
        return live is not None and live.req.priority > 0

    def step_of(self, episode: str) -> EpisodeStep | None:
        """Où en est cet épisode, s'il est en cours (ADR 0306) : il réfléchit, ou tel outil tourne depuis tel instant.
        ``None`` : il n'est pas (ou plus) en cours ici."""
        live = self._live.get(episode)
        return live.step if live is not None else None

    def _stepped(self, episode: str) -> None:
        """Son étape vient de changer : qui écoute le sait (``on_step``) ; une panne de l'écouteur se tait."""
        if self.on_step is not None:
            call(self.on_step, episode, label="étape d'un épisode")

    # ── préemption ──
    def holder_task(self, correlation: str) -> asyncio.Task[Any] | None:
        live = self._live.get(correlation)
        return live.task if live is not None else None

    def preempt(self, lane: str) -> bool:
        """Interrompt (``preempted``) l'épisode le moins prioritaire en cours dans ``lane`` — jamais une
        réponse, jamais un épisode qui écrit déjà son énoncé, jamais un prélude (son épisode principal porte
        la décision). S'il attend le modèle, tout de suite ; sinon dès qu'il y arrive (avant tout appel).
        Rend ``True`` si un épisode a été désigné ; l'arbitre le reproposera."""
        candidates = [
            ep for ep in self._live.values()
            if ep.policy.lane == lane and ep.req.priority > 0 and ep.cancel is None and not ep.committing
            and not ep.settled and ep.parent is None and ep.task is not None and not ep.task.done()
        ]
        if not candidates:
            return False
        victim = max(candidates, key=lambda ep: (ep.req.priority, ep.id))
        victim.cancel = "preempted"
        if victim.preemptible:
            assert victim.task is not None
            victim.task.cancel(PREEMPTED)
        return True

    async def run(self, req: EpisodeRequest, *, parent: str | None = None) -> EpisodeReport:
        policy = self.policies[req.kind]
        # un mode inconnu, ou qui ne concerne pas cette sorte d'épisode : l'ordinaire
        mode = self.modes.get(req.mode) if req.mode else None
        if mode is not None and req.kind not in mode.kinds:
            mode = None
        if mode is not None:
            policy = mode.applied(policy)
        mind = self.mind
        eid = mind.ids.new(mind.clock.now())
        ep = _Live(eid, req, policy, mind.frame(), EpisodeReport(eid, req.kind, Outcome.DONE),
                   asyncio.current_task(), parent=parent, mode=mode)
        now = mind.clock.now()
        ep.step = EpisodeStep(THINKING, now, now)
        self._live[eid] = ep
        # pas encore ouvert au journal : son départ se dit par ``runtime.episode_started`` (ADR 0308), pas ici
        try:
            got = await acall(self._run, ep, label=f"épisode {req.kind}")
            if isinstance(got, Failed):
                # une exception imprévue : l'épisode est réglé quand même (jamais laissé ouvert)
                await self._settle(ep, _failed(got.error), detail=describe(got.error))
        finally:
            self._live.pop(eid, None)
            mind.untrack(eid)
            if ep.seen:
                self._record(ep, settled=True)
            await self._release(eid, ep.held)
        return ep.report

    async def _run(self, ep: _Live) -> None:
        mind, req, policy = self.mind, ep.req, ep.policy
        eid, report, frame0 = ep.id, ep.report, ep.frame0

        # identification, au bord : toute panne → audience fermée
        audience = req.audience
        if audience is None and self.audience_of is not None:
            got = call(self.audience_of, frame0, req, label="résolution d'audience")
            audience = CLOSED if isinstance(got, Failed) else got
        audience = audience or CLOSED

        # ressources et garde
        resources = set(req.selected.resources) if req.selected else set()
        if policy.voice and policy.delivered and req.target:
            # la parole avec la personne ; un fil de travail du mode pro a la sienne (ADR 0336) : un long travail ne
            # tient ni sa conversation avec elle ni ses autres fils
            resources.add(floor(req.target, req.strand))
        if self.scope is not None:
            got = call(self.scope, frame0, req, audience, label="portée de l'épisode")
            ep.scope = got if isinstance(got, EpisodeScope) else ep.scope
        guard = combine(
            policy.guard(frame0, req.target, audience) if policy.guard else None,
            *(req.selected.guards if req.selected else ()),
            req.extra_guard,
            _turn_guard(req),
            Guard("baux", leases=tuple(sorted(resources))) if resources else None,
        )
        me = ep.task

        def on_supersede(failure: Superseded) -> None:
            ep.superseded = failure
            if ep.cancel is None and me is not None and not me.done():
                ep.cancel = "superseded"
                me.cancel()

        try:
            async with asyncio.timeout(policy.deadline_s) as deadline:
                ep.deadline = deadline
                await self._acquire(ep, sorted(resources))
                start = await mind.append(
                    [EPISODE_STARTED.draft(kind=req.kind, target=req.target, trigger=req.trigger,
                                           reason=req.reason, reply_to=req.reply_to, subject=req.subject,
                                           selected=req.selected_seq,
                                           choice_sources=req.selected.args.get("choice_sources", ()) if req.selected else ())],
                    emitter="runtime", correlation=eid, origin=Origin.KERNEL,
                    basis=req.basis if req.basis is not None else frame0.root, guard=guard, holder=eid,
                )
                mind.track(eid, guard, start.root, eid, on_supersede)
                scope = _scope(start.root, req, eid)
                attrs: dict[str, Any] = {"channel": req.channel or audience.channel, "reply_to": req.reply_to,
                                         "reason": req.reason, "room": req.room or audience.room,
                                         "subject": req.subject}
                if req.selected is not None:
                    attrs["reasons"] = tuple(sorted({p[1] for p in req.selected.parts}))
                    attrs["args"] = req.selected.args
                if ep.mode is not None:
                    attrs["mode"] = req.mode
                if req.strand is not None:
                    attrs["strand"] = req.strand
                if req.terminal:
                    attrs["terminal"] = req.terminal
                if req.gesture is not None:
                    attrs["gesture"] = req.gesture
                if req.kind in CONVERSATIONAL:
                    # la forme n'a qu'une maison, l'autrice du chat (ADR 0140) : ses codes passent en seconde passe,
                    # ou, quand aucune ne suivra, dans le premier jet (« COMMENT TU ÉCRIS ICI »)
                    polished = self.second.authored(req.kind) and (ep.mode is None or ep.mode.polished)
                    author = self.second.author(flows.CHAT)
                    attrs["second_pass"] = polished
                    attrs["form"] = "" if polished or author is None else author.codes
                episode = EpisodeRef(eid, req.kind, req.target, policy.muted_tags, FrozenDict(attrs))
                frame = Frame(start.root, mind.clock.now(), mind.registry, audience, episode)
                message = req.message
                if not message and policy.brief is not None:
                    got = call(policy.brief, frame, req, label=f"consigne {req.kind}")
                    message = "" if isinstance(got, Failed) else str(got or "")

                preludes = self._prelude_requests(ep, frame0)
                if any(pre.instead for pre in preludes):
                    # elle y pense, puis se ravise : la pensée part seule (sous la garde de l'épisode), l'épisode
                    # n'est pas composé ; ce que la pensée change (« elle s'est ravisée ») ne le supplante pas
                    mind.untrack(eid)
                    await self._preludes(ep, guard, [pre for pre in preludes if pre.instead])
                    await self._settle(ep, Outcome.ABSTAINED, detail="elle s'est ravisée")
                    return

                composed = await self._compose(ep, frame, audience, message)
                llm_req, tools, persona, prompt = composed.request, composed.tools, composed.persona, composed.prompt
                if llm_req is None:
                    # sans rôle, pas de modèle : l'épisode composé (sa trace le dit) se règle là
                    await self._settle(ep, Outcome.DONE)
                    return
                def protect(sources: tuple[str, ...]) -> None:
                    nonlocal guard
                    extra = policy.provenance_guard(frame, sources) if policy.provenance_guard else None
                    if extra:
                        # Un retrait a déjà pu survenir pendant l'enrichissement. La même garde protège ensuite
                        # l'appel en vol, ses éventuels préludes et l'écriture atomique de l'énoncé.
                        if failure := check(extra, holder=eid, basis_view=frame.view, head_view=mind.frame().view):
                            raise failure
                        guard = combine(guard, extra)
                        mind.track(eid, guard, start.root, eid, on_supersede)

                protect(composed.trace.provenance)

                def author_draft(flow: str, text: str, about: str) -> Awaitable[str]:
                    return self.second.author_draft(ep.seen, ep.deadline, eid, llm_req, flow, text, about)

                def make_ctx(spec: Any, call_id: str) -> ToolContext:
                    return ToolContext(mind, spec, call_id, eid, Frame(mind.root, mind.clock.now(),
                                       mind.registry, audience, episode), guard=None, ports=self.ports,
                                       shown_sources=(*composed.trace.provenance, *ep.loop.provenance),
                                       dedupe_scope=scope, authoring=author_draft,
                                       deadline_at=ep.deadline.when() if ep.deadline is not None else None,
                                       holding=lambda res: self._hold(ep, res))

                assert self.gateway is not None, "pas de passerelle LLM"
                gateway = self.gateway
                self._check_preempted(ep)  # désigné avant d'arriver au modèle : il ne l'appelle pas
                ep.preemptible = True
                if policy.focus is not None and ep.mode is None and not composed.trace.unkept:
                    plan = call(policy.focus, frame, prompt, composed.trace, label="choix du premier plan")
                    if plan is not None and not isinstance(plan, Failed):
                        picked = await acall(highlight, gateway, llm_req, prompt, composed.trace, plan,
                                             composed.room_chars, ep.seen, frame.seq, label="lecture du premier plan")
                        self._check_preempted(ep)
                        if picked is not None and not isinstance(picked, Failed):
                            prompt, trace, ep.focus = picked
                            report.trace = trace
                            llm_req = replace(llm_req, messages=tuple(
                                Message(m["role"], m["content"]) for m in prompt.chat_messages()))
                            composed = replace(composed, prompt=prompt, request=llm_req, trace=trace)
                            ep.seen["compose"] = to_plain(composed.trace)
                ep.seen.update(_request(llm_req))
                self._record(ep, settled=False)
                watch = self._watcher(ep, persona.name if persona is not None else "")
                room = composed.room_chars if policy.max_tool_turns is None else None
                loop = await acall(
                    lambda: run_tool_loop(gateway, llm_req, tools, make_ctx, max_turns=policy.max_tool_turns,
                                          clock=mind.clock.now, result=ep.loop, watch=watch,
                                          outside_max=policy.outside_chars, outside_calls=policy.outside_calls,
                                          capped=policy.tool_caps, room_chars=room,
                                          deadline_at=ep.deadline.when() if ep.deadline is not None else None),
                    label=f"appel du modèle ({policy.role})",
                )
                ep.preemptible = False
                if isinstance(loop, Failed):
                    await self._settle(ep, _failed(loop.error), detail=describe(loop.error))
                    return
                report.tools = loop.calls
                if loop.provenance:
                    # Un outil peut avoir retrouvé une source absente de la composition initiale.
                    protect(tuple(loop.provenance))
                if loop.stop == "refusal":
                    # un classifieur du fournisseur a arrêté la réponse (cyber, bio…) : une panne, dite avec sa
                    # catégorie — jamais un silence choisi, que l'arbitre et les hésitations liraient comme une
                    # abstention (ADR 0054) ; ce qu'il avait commencé à écrire n'est pas sa parole
                    category = loop.last.stop_detail if loop.last is not None else ""
                    ep.seen["refus"] = {"categorie": category, "texte": loop.text}
                    await self._settle(ep, Outcome.FAILED,
                                       detail=f"refus du modèle ({category or 'catégorie inconnue'})")
                    return
                text, annotations = self._parse(loop.text, persona.name if persona is not None else "",
                                                markdown=ep.mode is not None and ep.mode.markdown)
                if policy.max_paragraphs:
                    text = first_paragraphs(text, policy.max_paragraphs)
                silent = is_silence(text)
                if not text.strip() or silent:
                    outcome, detail = self._unspoken(ep, loop, tools)
                    wait = outcome == Outcome.ABSTAINED and loop.text.strip() == "[SILENCE] [WAIT]"
                    await self._settle(ep, outcome, detail=detail, wait_for_change=wait,
                                       silence=outcome == Outcome.ABSTAINED and silent and loop.stop == "end")
                    return
                # la seconde passe : le texte seul, rendu naturel au vu du fil, sans rien y ajouter ; ses balises
                # restent celles du premier jet (ce qu'elle ressent ne change pas), et ses outils ne se refont pas —
                # mais ce qui décrit la forme du texte (une question posée, le passage faux) suit le message envoyé.
                # Un mode peut la taire (le mode pro, ADR 0116)
                authored = (self.second.authored(req.kind) and policy.delivered
                            and (ep.mode is None or ep.mode.polished))
                if authored:
                    # ce que la personne vient d'écrire : la consigne d'une initiative (« personne ne vient de
                    # t'écrire… ») n'est pas une ligne du fil
                    polished = await self.second.polish(ep.seen, ep.deadline, eid, llm_req, text, req.message or "",
                                                        persona, dict(prompt.bodies))
                    if polished != text:
                        annotations = self.second.reannotate(text, annotations, polished)
                    text = polished
                # un message qui emporte un fichier n'est pas une redite, même s'il redit sa phrase (« tiens, la
                # voilà ») : se taire perdrait le fichier
                if policy.delivered and not _attached(ep.req, loop) and repeats_last(text, llm_req):
                    await self._settle(ep, Outcome.ABSTAINED, detail="elle allait redire son dernier message")
                    return
                if policy.review is not None:
                    refusal = call(policy.review, frame, text, composed.trace.provenance, mind.store.content, annotations,
                                   label=f"relecture {req.kind}")
                    if isinstance(refusal, Failed):
                        await self._settle(ep, Outcome.FAILED, detail="échec de la relecture")
                        return
                    if isinstance(refusal, Mapping):
                        annotations = {**annotations, **refusal}
                    elif refusal:
                        await self._settle(ep, Outcome.ABSTAINED, detail=refusal)
                        return
                # le prélude (un murmure) : après le départ gardé, la réponse prête, sous la même garde
                await self._preludes(ep, guard, preludes)
                if ep.superseded is not None:
                    raise ep.superseded
                self._check_preempted(ep)
                await self._commit(ep, llm_req, persona, composed.trace, loop, text, annotations,
                                   audience=audience, guard=guard, started=start.root)
        except Superseded as failure:
            await self._settle(ep, Outcome.SUPERSEDED, failure)
        except asyncio.CancelledError as exc:
            ep.preemptible = False
            if ep.superseded is not None:
                if me is not None:
                    me.uncancel()  # l'annulation venait de la supplantation : absorbée
                await self._settle(ep, Outcome.SUPERSEDED, ep.superseded)
                return
            if PREEMPTED in exc.args:
                if me is not None:
                    me.uncancel()
                await self._settle(ep, Outcome.PREEMPTED)
                return
            await self._settle(ep, Outcome.CANCELLED)
            raise
        except _Preempted:
            await self._settle(ep, Outcome.PREEMPTED)
        except TimeoutError:
            await self._settle(ep, Outcome.TIMEOUT)
        except _Busy as busy:
            await self._settle(ep, Outcome.SUPERSEDED, Superseded("baux", f"ressource occupée : {busy.resource}"))

    async def _compose(self, ep: _Live, frame: Frame, audience: Audience, message: str) -> _Composed:
        """La composition : enrichissements, sections, persona, outils offerts et prompt, puis la requête du premier
        appel, dont le relief peut encore changer avant enregistrement. Sans rôle (``policy.role``), pas de
        requête : la composition est tracée, rien ne part au modèle."""
        mind, req, policy = self.mind, ep.req, ep.policy
        eid, report = ep.id, ep.report
        enrich = await self._enrich(frame, policy)
        blocks = self._sections(frame, enrich)
        # ce qui part au modèle hors du composeur (persona, catalogue, outils) : le budget le réserve
        persona = self.persona(frame, policy.persona_depth) if (
            policy.role is not None and policy.voice and self.persona) else None
        rights, close = gate_of(self.mind.registry, frame)
        tools = self._tools(policy, req.kind, audience,
                            req.selected.args.get("bundles") if req.selected is not None else None, frame,
                            rights, close)
        offered = list(tools.values())
        core = _in_hand(policy, req)
        if core is not None and ep.scope.in_hand:
            core = core | ep.scope.in_hand  # ce que sa portée met en main (l'atelier du projet de son fil, ADR 0336)
        if core is not None and policy.role is not None and not defers_tools(self.gateway, policy.role):
            # un fournisseur sans recherche d'outils reçoit tout : le prompt ne parle pas d'outils à chercher
            core = None
        # une parole que quelqu'un lira : ses outils sont ses mains (faire, pas annoncer ni inventer)
        more = "\n\n".join(filter(None, (acting(offered) if policy.visible else "",
                                         catalogue(offered, core, mind.registry.bundles, rights),
                                         self._instruction(ep.mode))))
        declared = declare(offered, core, rights)
        provider_budget = getattr(self.gateway, "budget", None)
        budget = self.budget or (provider_budget(policy.role, policy.max_tokens) if (
            provider_budget is not None and policy.role is not None) else Budget(max_tokens=24_000))
        budget = replace(budget, message_overhead=round(16 * budget.chars_per_token))
        envelope = round((64 + 16 * 2) * budget.chars_per_token)
        prompt, trace = self.composer.compose(
            blocks, kind=req.kind, audience_level=audience.level, witness_level=audience.witness_level,
            tied_level=audience.tied_level, veiled_level=audience.veiled_level, muted_tags=policy.muted_tags,
            message=message, budget=budget,
            reserved=_reserved(persona, more, declared) + envelope if policy.role is not None else 0,
            typed_chars=req.typed_chars if message == req.message else None,
            # jamais un dernier tour utilisateur vide (une initiative sans consigne, tout le volatile coupé) :
            # l'API refuse une conversation qui finit sur un tour de l'assistant
            silence=phrase("llm.thread.silence"),
        )
        report.trace = trace
        ep.seen.update(_composition(req, audience, policy.role, message, trace, enrich),
                       at=mind.clock.now())
        if ep.mode is not None:
            ep.seen["mode"] = req.mode
        if req.strand is not None:
            ep.seen["strand"] = req.strand
        if policy.role is None:
            return _Composed(None, tools, persona, prompt, trace, budget.max_chars)
        stable = (persona.text + "\n\n" + prompt.system_stable).strip() if persona else prompt.system_stable
        llm_req = LLMRequest(
            role=policy.role, call_id=f"{eid}#0",
            system_stable=f"{stable}\n\n{more}".strip() if more else stable,
            # l'état volatil voyage dans le dernier tour utilisateur (après les
            # points de cache) : ne pas le répéter dans le système
            system_volatile="",
            messages=tuple(Message(m["role"], m["content"]) for m in prompt.chat_messages()),
            tools=declared, max_tokens=policy.max_tokens, persona=persona,
            lane=policy.lane, priority=req.priority,
            # l'effort demandé pour cet épisode (ADR 0287) ; vide : la passerelle pose celui du rôle (ADR 0285)
            effort=self._effort(req),
            # le délai de chaque appel : celui de l'épisode (le mode pro a quinze minutes, pas les deux de sa
            # voie), et jamais plus que ce qui lui reste (``DEADLINE_AT``)
            deadline_s=policy.deadline_s,
            meta={"episode": eid, "kind": req.kind, "target": req.target, "sections": trace.included,
                  "audience_level": audience.level, **_deadline_meta(ep)},
        )

        return _Composed(llm_req, tools, persona, prompt, trace, budget.max_chars)

    def _effort(self, req: EpisodeRequest) -> str:
        """L'effort de réflexion demandé pour cet épisode (ADR 0287) : celui que porte la demande (le candidat
        choisi), sinon celui que la composition lit (``effort`` : la conversation ou le fil où la personne a écrit).
        « » : rien — le rôle décide (ADR 0285). Une valeur inconnue, ou une lecture qui échoue, ne demande rien."""
        asked: Any = req.effort
        if not asked and self.effort is not None:
            asked = call(self.effort, self.mind.store, req, label="effort")
        return asked if isinstance(asked, str) and asked in EFFORTS else ""

    @staticmethod
    def _unspoken(ep: _Live, loop: LoopResult, tools: Mapping[str, Any]) -> tuple[Outcome, str]:
        """L'issue d'un épisode qui n'a rien dit (un texte vide, un silence), et son détail : ce que sa boucle
        d'outils a fait dit si c'est un travail fait, une boucle qui n'a pas pu finir ou un silence choisi. ``_run``
        la règle."""
        policy = ep.policy
        if loop.stop == "max_turns" and not policy.delivered and any(x.ends_loop for x in tools.values()):
            # une séance qui se conclut par un outil (une exécution, un pas) et ne l'a pas fait : au
            # plafond, elle n'a rien conclu — muette, pas en panne (ADR 0161 ; la CLI garde ses outils au
            # tour de clôture, et un appel y rend un texte vide)
            return Outcome.DONE, ""
        elif loop.stop in _UNFINISHED and not loop.text.strip():
            # elle n'a pas pu finir (trop d'appels d'outils) : ce n'est pas un silence choisi
            return Outcome.FAILED, f"pas de réponse au bout des outils ({loop.stop})"
        elif not policy.delivered and any(ok for _name, ok in loop.calls):
            # un travail pour elle seule fait par ses outils (le tri d'une file, un verdict) : c'est fait,
            # pas un silence choisi — il n'y avait rien à dire à personne
            return Outcome.DONE, ""
        else:
            return Outcome.ABSTAINED, ""

    async def _commit(self, ep: _Live, llm_req: LLMRequest, persona: PersonaRender | None, trace: ComposeTrace,
                      loop: LoopResult, text: str, annotations: Mapping[str, str], *, audience: Audience,
                      guard: Guard, started: Root) -> None:
        """L'énoncé et son règlement, à partir du point de non-retour : l'énoncé s'écrit sous la garde de l'épisode,
        sur la base où le Mind le suit (à défaut, ``started``, l'état de son départ gardé), et règle le tour qu'il clôt
        (``answers``) ; les facultés l'interprètent, puis l'épisode se règle ``done``."""
        mind, req, policy = self.mind, ep.req, ep.policy
        eid, report = ep.id, ep.report
        ep.committing = True  # point de non-retour : l'énoncé s'écrit
        answers = (turn_upto(mind.root.slices[RUNTIME.name], req.reply_to)
                   if req.reply_to is not None else ())
        inflight = mind.inflight(eid)
        basis = inflight.basis if inflight is not None else started
        voice = VoiceProvenance(
            call_id=llm_req.call_id, persona_hash=persona.hash if persona else "",
            role=policy.role, model=(loop.last.model if loop.last else ""),
        )
        commit = await mind.append(
            [UTTERANCE.draft(
                kind=req.kind, text=Content.of(text, level=0), voice=voice, target=req.target,
                channel=req.channel or audience.channel or None, room=req.room or audience.room,
                reply_to=req.reply_to, visible=policy.visible,
                tracked=bool(policy.visible and policy.delivered and req.target and not (
                    req.room or audience.room or ep.mode or req.strand)),
                annotations=tuple(sorted(annotations.items())),
                tools=tuple(ToolOutcome(name=n, ok=ok) for n, ok in loop.calls),
                sections=trace.included,
                provenance=tuple(dict.fromkeys((*trace.provenance, *loop.provenance))), answers=answers,
                attachments=_attached(req, loop), about=req.about,
                mode=req.mode if ep.mode is not None else "", strand=req.strand,
                floor=max(loop.floor, trace.floor), unkept=loop.unkept or trace.unkept,
                focus=None if loop.unkept or trace.unkept else ep.focus,
            )],
            emitter="runtime", correlation=eid, origin=Origin.KERNEL, basis=basis,
            guard=guard, holder=eid,
        )
        report.text = text
        report.utterance_seq = commit.seqs[-1]
        mind.untrack(eid)
        if self.interpret is not None:
            await self.interpret(commit.seqs[-1], eid)
        await self._settle(ep, Outcome.DONE)

    @staticmethod
    def _check_preempted(ep: _Live) -> None:
        """Une préemption désignée hors d'un appel de modèle est prise ici, avant tout appel."""
        if ep.cancel == "preempted":
            raise _Preempted

    def _record(self, ep: _Live, *, settled: bool) -> None:
        """La trace de l'épisode : à la composition (ce qui part au modèle, gardé
        même si l'appel ne revient jamais), puis au règlement (outils, appels,
        issue). Une trace ne retient jamais un épisode : l'écriture part en tâche."""
        if self.traces is None:
            return
        data = dict(ep.seen)
        at = int(data.pop("at", self.mind.clock.now()))
        data.update(_results(ep.loop))
        report = ep.report
        if settled:
            data.update(outcome=report.outcome.value, detail=report.detail, utterance_seq=report.utterance_seq)
        else:
            data.update(outcome="running")
        call(self.traces.record, ep.id, at, ep.req.kind, ep.req.target, data, label="trace d'épisode")

    # ── étapes ──
    async def _acquire(self, ep: _Live, resources: Sequence[str]) -> None:
        """Prend les baux un à un ; chacun est noté dès qu'il est pris (``ep.held``) : une panne en route
        les rend tous, jamais un bail oublié."""
        eid = ep.id
        until = self.mind.clock.now() + int(ep.policy.deadline_s * 1_000_000) + self.lease_margin_us
        for res in resources:
            for _attempt in range(40):
                lease = self.mind.view().get(LEASE(res))
                if lease is not None and lease.holder != eid:
                    if ep.policy.priority == 0 or ep.req.priority == 0:
                        # Premier plan : on supplante un détenteur moins prioritaire (une initiative
                        # vers quelqu'un qui vient d'écrire ; sa tâche d'elle-même sur la boîte que quelqu'un
                        # attend, ADR 0306), puis on attend qu'il rende.
                        holder = self._live.get(lease.holder)
                        inf = self.mind.inflight(lease.holder)
                        # jamais celui qui écrit déjà son énoncé : il rend son bail à son règlement, tout proche
                        if inf is not None and (holder is None or (holder.req.priority > 0 and not holder.committing)):
                            self.mind.untrack(lease.holder)
                            inf.on_supersede(Superseded(PREEMPTION_GUARD, f"{res} demandé au premier plan"))
                        await asyncio.sleep(0.05)
                        continue
                    raise _Busy(res)
                predicate_res = res

                def free(view: FactView, res: str = predicate_res) -> bool:
                    current = view.get(LEASE(res))
                    return current is None or current.holder == eid

                try:
                    await self.mind.append(
                        [LEASE_ACQUIRED.draft(resource=res, holder=eid, until=until)],
                        emitter="kernel", correlation=eid, origin=Origin.KERNEL,
                        guard=Guard("libre", predicate=free), holder=eid,
                    )
                except Superseded:
                    await asyncio.sleep(0.05)
                    continue
                ep.held.append(res)
                break
            else:
                raise _Busy(res)

    async def _hold(self, ep: _Live, resource: str) -> bool:
        """Un bail pris en route par un de ses outils (``ToolContext.hold``), rendu avec les autres à son règlement."""
        if resource in ep.held:
            return True
        try:
            await self._acquire(ep, [resource])
        except _Busy:
            return False
        return True

    async def _release(self, eid: str, held: Sequence[str]) -> None:
        if not held:
            return
        drafts = [LEASE_RELEASED.draft(resource=r, holder=eid) for r in held]
        await acall(
            lambda: self.mind.append(drafts, emitter="kernel", correlation=eid, origin=Origin.KERNEL),
            label="rendre les baux",
        )

    def _prelude_requests(self, ep: _Live, frame: Frame) -> list[Prelude]:
        """Les préludes de cet épisode, décidés une fois — sur l'état où l'épisode a été admis (``frame``) —
        et lus au départ gardé : leur sort ne dépend pas de l'instant où ils passent."""
        req, out = ep.req, []
        for spec in self.mind.registry.preludes:
            if req.kind not in spec.kinds:
                continue
            pre = call(spec.fn, frame, req, label=f"prélude {spec.owner}")
            if isinstance(pre, Failed) or pre is None or pre.kind not in self.policies or pre.kind == req.kind:
                continue
            out.append(pre)
        return out

    async def _preludes(self, ep: _Live, guard: Guard, preludes: Sequence[Prelude]) -> None:
        """Ce qui précède l'énoncé d'un épisode (un murmure avant de parler) : un épisode à part entière,
        mené jusqu'au bout avant l'énoncé, sous la garde de l'épisode principal (s'il est devancé, le
        prélude l'est aussi et ne part pas). Un prélude qui échoue n'empêche rien."""
        req = ep.req
        for pre in preludes:
            sub = EpisodeRequest(kind=pre.kind, message=pre.message, reason=pre.reason,
                                 trigger=f"prélude:{req.trigger}", priority=req.priority,
                                 extra_guard=_follows(ep, guard),
                                 about=(req.target,) if req.target else ())
            task = asyncio.ensure_future(self.run(sub, parent=ep.id))
            try:
                await task
            except asyncio.CancelledError:
                if not task.done():
                    task.cancel()
                raise
            # une supplantation demandée pendant le prélude a pu être absorbée par lui (il se règle) : elle
            # vaut toujours pour l'épisode principal
            if ep.cancel == "superseded" and ep.superseded is not None:
                if ep.task is not None and ep.task.cancelling():
                    ep.task.uncancel()  # l'annulation a été absorbée par le prélude : on la solde ici
                raise ep.superseded

    async def _enrich(self, frame: Frame, policy: EpisodePolicy) -> dict[str, Any]:
        specs = [s for s in self.mind.registry.enrichers if policy.kind in s.episodes]
        if not specs:
            return {}

        async def one(spec: Any) -> tuple[str, Any]:
            try:
                async with asyncio.timeout(spec.deadline_ms / 1000):
                    out = await acall(spec.fn, frame.state(spec.owner), frame, self.ports,
                                      label=f"enrichisseur {spec.key}")
            except TimeoutError:
                return spec.key, None
            return spec.key, None if isinstance(out, Failed) else out

        results = await asyncio.gather(*(one(s) for s in specs))
        return {k: v for k, v in results if v is not None}

    def _sections(self, frame: Frame, enrich: Mapping[str, Any]) -> list[tuple[Any, SectionBody]]:
        out = []
        kind = frame.episode.kind if frame.episode else ""
        for spec in self.mind.registry.sections:
            if kind not in spec.episodes:
                continue
            body = call(spec.fn, frame.state(spec.owner), frame, enrich, label=f"section {spec.key}")
            if isinstance(body, Failed) or body is None:
                continue
            if isinstance(body, str):
                body = SectionBody(body)
            out.append((spec, body))
        return out

    def _tools(self, policy: EpisodePolicy, kind: str, audience: Audience, only: Any = None,
               frame: Frame | None = None, rights: Any = None, close: Any = None) -> dict[str, Any]:
        """Les outils offerts (``tool_offer.offer``, la seule porte), avec ce que la porte lit du registre (ADR 0134)."""
        if rights is None:
            rights, close = gate_of(self.mind.registry, frame)
        return offer(self.mind.registry.tools, policy, kind, audience, only, frame, rights, close, self.ports)

    @staticmethod
    def _instruction(mode: EpisodeMode | None) -> str:
        """La consigne du mode (vide sans mode, ou sans consigne) ; une panne la tait."""
        if mode is None or mode.instruction is None:
            return ""
        got = call(mode.instruction, label="consigne du mode")
        return "" if isinstance(got, Failed) else str(got or "")

    def _watcher(self, ep: _Live, speaker: str) -> Callable[[LoopEvent], Awaitable[None]]:
        """Le regard sur sa boucle d'outils : il tient son étape à jour (``step_of``, ADR 0306) — un outil qui part,
        puis elle réfléchit de nouveau quand il a fini — et, pour un mode qui la montre en direct à la personne
        (``live``), envoie chaque moment au port ``activity`` : ce qu'elle écrit entre deux appels, sans ses
        balises."""
        port = self.ports.get("activity")
        target = ep.req.target
        shown = ep.mode is not None and ep.mode.live and port is not None and bool(target)
        tools = self.mind.registry.tools

        async def watch(event: LoopEvent) -> None:
            now = self.mind.clock.now()
            started = ep.step.started if ep.step is not None else now
            if event.phase == TOOL_START:
                spec = tools.get(event.name)
                ep.step = EpisodeStep(TOOL, started, now, event.name, (spec.label if spec is not None else "") or "")
                self._stepped(ep.id)
            elif event.phase == TOOL_END:
                ep.step = EpisodeStep(THINKING, started, now)
                self._stepped(ep.id)
            if not shown:
                return
            assert port is not None and target is not None
            if event.phase == NOTE:
                text = self._parse(event.text, speaker, markdown=ep.mode is not None and ep.mode.markdown)[0].strip()
                if text:
                    await port.activity(Activity(target, ep.id, NOTE, now, ep.req.reply_to, text=text,
                                                 strand=ep.req.strand))
                return
            rec = event.record
            await port.activity(Activity(
                target, ep.id, event.phase, now, ep.req.reply_to, call_id=event.call_id, name=event.name,
                args=rec.args_json if rec is not None else event.args, ok=rec.ok if rec is not None else None,
                result=rec.result if rec is not None else "", duration_us=rec.duration_us if rec is not None else 0,
                strand=ep.req.strand,
            ))

        return watch

    async def _show_done(self, ep: _Live, outcome: Outcome) -> None:
        """La fin de l'épisode, montrée à qui le regardait travailler (``live``) : plus rien ne tourne."""
        port = self.ports.get("activity")
        if ep.mode is None or not ep.mode.live or port is None or not ep.req.target:
            return
        await acall(port.activity, Activity(ep.req.target, ep.id, DONE, self.mind.clock.now(), ep.req.reply_to,
                                            outcome=outcome.value, strand=ep.req.strand),
                    label="fin de l'activité en direct")

    def _parse(self, text: str, speaker: str = "", *, markdown: bool = False) -> tuple[str, dict[str, str]]:
        """Le texte livrable et ce que les analyseurs en tirent. ``markdown`` : ses blocs de code, son code en ligne
        et l'indentation de ses lignes passent à l'abri (``reply_text.shield``)."""
        if markdown:
            shielded, kept = shield(text)
            out, annotations = self._parse(shielded, speaker)
            return unshield(out, kept), annotations
        annotations: dict[str, str] = {}
        for parser in self.parsers:
            got = call(parser, text, speaker, label="analyse de réponse")
            if isinstance(got, Failed):
                continue
            text, extra = got
            annotations.update(extra)
        return text, annotations

    async def _settle(self, ep: _Live, outcome: Outcome, failure: Superseded | None = None,
                      detail: str = "", *, wait_for_change: bool = False, silence: bool = False) -> None:
        """Le règlement, une fois et une seule : ``episode.ended`` — avec, pour une réponse, les messages
        qu'il laisse sans réponse pour de bon (``unanswered``)."""
        if ep.settled:
            return
        ep.settled = True
        ep.report.outcome = outcome
        ep.report.detail = str(failure) if failure else detail
        pending = self.mind.inflight(ep.id) if silence and ep.focus and not ep.loop.unkept and not ep.cancel else None
        self.mind.untrack(ep.id)
        req = ep.req
        unanswered = None
        if req.reply_to is not None:
            unanswered = unanswered_at_end(self.mind.root.slices[RUNTIME.name], req.reply_to, outcome.value)
        draft = EPISODE_ENDED.draft(
            kind=req.kind, outcome=outcome.value, target=req.target, reply_to=req.reply_to,
            detail=detail or (failure.reason if failure else ""),
            guard=failure.guard if failure else None, changed=failure.changed if failure else (),
            unanswered=unanswered, wait_for_change=wait_for_change,
        )

        async def finish() -> None:
            # Un silence voulu peut laisser une impression. Si la garde est tombée, régler le tour seul.
            if pending is not None:
                silent = replace(draft, data=draft.data.model_copy(update={"focus": ep.focus}))
                try:
                    await self.mind.append([silent], emitter="runtime", correlation=ep.id, origin=Origin.KERNEL,
                                           basis=pending.basis, guard=pending.guard, holder=pending.holder)
                    return
                except Superseded:
                    pass
            await self.mind.append([draft], emitter="runtime", correlation=ep.id, origin=Origin.KERNEL)

        await acall(finish, label="régler l'épisode")
        await self._show_done(ep, outcome)


def _turn_guard(req: EpisodeRequest) -> Guard | None:
    """La garde du tour : une réponse vaut tant que ``reply_to`` est le dernier message sans réponse de la
    personne, à cet endroit. Un nouveau message la supplante (elle sera recomposée en le lisant) ; une
    question déjà réglée ou abandonnée ne reçoit pas de réponse."""
    if req.reply_to is None or not req.target:
        return None
    key, reply_to = (req.target, req.room, req.strand), req.reply_to

    def latest(view: FactView) -> bool:
        turn = view.get(rt.TURN(key))
        return bool(turn) and turn[-1] == reply_to

    return Guard("tour", predicate=latest)


def _follows(main: _Live, guard: Guard) -> Guard:
    """La garde d'un prélude : celle de son épisode principal (ce qu'il a lu, son prédicat), ses baux
    toujours tenus par lui, et lui-même ni devancé ni désigné pour céder la place."""
    pred, leases = guard.predicate, guard.leases

    def holds(view: FactView) -> bool:
        if main.cancel is not None or main.settled:
            return False
        if pred is not None and not pred(view):
            return False
        for res in leases:
            lease = view.get(LEASE(res))
            if lease is None or lease.holder != main.id:
                return False
        return True

    return Guard(f"prélude de {main.id}", reads=guard.reads, predicate=holds)


def _scope(root: Any, req: EpisodeRequest, eid: str) -> str:
    """La portée du dédoublonnage des écritures d'outils : pour une réponse, son tour (le premier message
    sans réponse) — recomposée après une supplantation ou une panne, elle ne refait pas ce qui est fait ;
    sinon, l'épisode."""
    if req.reply_to is None or not req.target:
        return eid
    turn = turn_upto(root.slices[RUNTIME.name], req.reply_to)
    first = turn[0] if turn else req.reply_to
    return f"tour:{req.target}:{req.room or ''}:{req.strand or ''}:{first}"


def _attached(req: EpisodeRequest, loop: LoopResult) -> tuple[str, ...]:
    """Ce que son énoncé emporte (``Utterance.attachments``, des références opaques) : ce que ses outils réussis ont
    préparé (``ToolResult.attach``), puis ce que le candidat choisi apporte (``attach`` dans ses arguments : une carte
    du coffre passée sur l'accord de son propriétaire, qu'elle fait passer en écrivant, ADR 0329) — sans doublon. Rien
    ne part si elle ne dit rien : il n'y a pas d'énoncé."""
    brought = req.selected.args.get("attach") if req.selected is not None else None
    extra = tuple(str(x) for x in brought if x) if isinstance(brought, tuple | list) else ()
    return tuple(dict.fromkeys((*loop.attachments, *extra)))


def _in_hand(policy: EpisodePolicy, req: EpisodeRequest) -> frozenset[str] | None:
    """Les lots en main : ceux de la politique ; tous ceux qu'offre un candidat qui a choisi ses lots
    (``bundles`` : un pas sur un but, une exécution de projet — il les a choisis pour cette séance)."""
    if req.selected is not None and req.selected.args.get("bundles"):
        return None
    return policy.core_bundles


def _composition(req: EpisodeRequest, audience: Audience, role: str | None, message: str, trace: ComposeTrace,
                 enrich: Mapping[str, Any]) -> dict[str, Any]:
    """Ce qui a décidé du prompt : le déclencheur, l'audience, la composition."""
    return {
        "trigger": req.trigger, "reason": req.reason, "reply_to": req.reply_to, "subject": req.subject,
        "channel": req.channel or audience.channel, "room": req.room or audience.room,
        "audience": {"level": audience.level, "witness_level": audience.witness_level},
        "role": role, "message": message, "enrichments": sorted(enrich),
        "compose": to_plain(trace),
    }


def _request(llm_req: LLMRequest) -> dict[str, Any]:
    """Exactement ce qui part au modèle au premier tour."""
    persona = llm_req.persona
    return {
        STABLE_KEY: llm_req.system_stable,
        "system_volatile": llm_req.system_volatile,
        "messages": [{"role": m.role, "content": m.content} for m in llm_req.messages],
        "tools": [d.name for d in llm_req.tools],
        "persona": {"hash": persona.hash, "depth": persona.depth} if persona is not None else None,
        "call_id": llm_req.call_id, "max_tokens": llm_req.max_tokens, "lane": llm_req.lane,
        "priority": llm_req.priority, "deadline_s": llm_req.deadline_s,
        # l'effort demandé pour l'épisode (ADR 0287) ; vide : celui du rôle, que la passerelle pose
        "effort": llm_req.effort,
    }


def _deadline_meta(ep: _Live) -> dict[str, Any]:
    """L'instant où l'épisode s'arrête (``DEADLINE_AT``), pour que la passerelle ne donne à aucun appel plus que ce
    qui reste devant lui ; rien sans échéance posée."""
    when = ep.deadline.when() if ep.deadline is not None else None
    return {DEADLINE_AT: when} if when is not None else {}


def _results(loop: LoopResult) -> dict[str, Any]:
    """Ce que la boucle a fait : les appels de modèle, les outils avec leurs
    arguments et résultats (déjà bornés), le texte final s'il y en a un."""
    return {
        "llm_calls": loop.call_ids,
        "responses": [
            {"call_id": cid, "model": r.model, "stop": r.stop, "text": r.text,
             "tool_calls": [{"id": c.id, "name": c.name} for c in r.tool_calls],
             "usage": {"input": r.usage.input_tokens, "output": r.usage.output_tokens,
                       "cache_read": r.usage.cache_read, "cache_write": r.usage.cache_write}}
            for cid, r in loop.exchanges
        ],
        "tool_calls": [
            {"call_id": t.call_id, "name": t.name, "args": t.args_json, "ok": t.ok, "result": t.result,
             "duration_us": t.duration_us, "executed": t.executed}
            for t in loop.records
        ],
        # le texte final quand la boucle est allée au bout — même s'il n'a pas
        # été livré (supplanté, préempté) : ce qu'elle allait dire
        "reply": loop.text if loop.responses and loop.stop != "running" else None,
        "stop": loop.stop if loop.responses else None,
    }


def _reserved(persona: PersonaRender | None, more: str, tools: Sequence[ToolDecl]) -> int:
    """Les caractères qui partent au modèle hors du composeur : la persona, le
    catalogue, les déclarations d'outils — celles qui partent vraiment. Un outil
    à la demande (``ToolDecl.deferred``) ne part pas : le catalogue le nomme, sa
    déclaration ne se charge que s'il est cherché ; un fournisseur qui ne sait
    pas différer n'en a aucun (tout lui est déclaré en main, ``_compose``)."""
    return (len(persona.text) + 2 if persona else 0) + (len(more) + 2 if more else 0) + sum(
        len(d.name) + len(d.description) + len(canonical_json(d.schema)) for d in tools if not d.deferred)


def _failed(error: BaseException) -> Outcome:
    """L'issue d'un épisode arrêté par une erreur : un appel de fond refusé d'avance pour garder la réserve de la
    conversation (``Held``, le quota d'un abonnement) n'a rien tenté — le premier plan est passé devant, comme une
    préemption ; ce n'est pas une panne, qu'un but compterait jusqu'à se clore « en échec » (ADR 0127)."""
    return Outcome.PREEMPTED if isinstance(error, Held) else Outcome.FAILED


class _Preempted(Exception):
    """Préempté avant d'appeler le modèle (la demande est arrivée pendant qu'il se préparait)."""


class _Busy(Exception):
    def __init__(self, resource: str) -> None:
        self.resource = resource
        super().__init__(resource)
