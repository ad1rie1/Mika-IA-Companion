"""La boucle d'outils — une seule, pour tous les fournisseurs.

Trois issues d'un appel d'outil, aucune ne remonte en exception : outil
inconnu, arguments illisibles, gestionnaire qui lève → un résultat d'erreur
rendu au modèle. Un appel d'outil coupé par la limite de jetons est rejoué une
fois avec une limite doublée — si le fournisseur enverrait vraiment plus
(``raised_cap`` : un modèle qui réfléchit a son plancher), sinon la boucle se
clôt sans payer un appel pour la même coupure. Un outil émet ses événements
tout de suite ; le suivant voit l'état à jour (il lit ses propres écritures).

Les appels d'un même message qui ne font que lire partent ensemble (ADR 0346) :
une suite d'appels consécutifs dont aucun n'agit, ne conclut ni ne se déclare
seul (``ToolSpec.alone``) s'exécute en même temps ; tout autre appel attend la
fin de ceux d'avant et passe seul, à son rang. Leurs résultats reviennent dans
l'ordre où le modèle les a écrits, et ce que l'un d'eux écrit en route dans sa
vie attend que ceux d'avant lui dans le lot aient fini (``ToolContext.in_turn``) :
le journal garde l'ordre du modèle, quelle que soit la vitesse de chacun.
Le résultat d'un outil venu d'ailleurs (``ToolSpec.outside`` : un service MCP,
une page web) entre dans le fil **cité** (``kernel.prompt.cited``) : il ne peut
ni fermer l'état interne ni imiter un titre de section, et il est borné
(``EpisodePolicy.outside_chars`` ; la coupe est notée dans sa trace,
``ToolRecord.cut``).

Jamais un marqueur interne comme sa parole : au plafond de tours, ou quand un
appel d'outil reste coupé, un **dernier tour sans appel d'outil**
(``tool_choice="none"`` : les outils restent déclarés, un fournisseur refuse
une conversation qui porte leurs appels sans eux) lui demande de répondre avec
ce qu'elle sait ; s'il ne rend toujours pas de texte, la boucle rend un texte
vide (l'épisode se règle en échec, rien n'est dit). Un refus du modèle
(``stop="refusal"``) traverse la boucle tel quel : c'est l'épisode qui le
règle, en panne dite — jamais en silence choisi.

Une écriture d'outil est dédoublonnée par ce qu'elle *est* dans l'épisode —
``portée:outil:empreinte des arguments:occurrence:rang`` — jamais par
l'identifiant d'appel du fournisseur (``call_0`` revient d'un épisode à
l'autre). La portée d'une réponse est son tour de conversation : quand elle
est supplantée puis recomposée, refaire le même appel ne refait pas l'écriture.

Chaque appel d'outil laisse un ``ToolRecord`` (arguments et résultat bornés,
durée lue sur l'horloge injectée) : de quoi répondre à « pourquoi a-t-elle dit
ça ? » sans rejouer l'épisode.

Qui regarde la boucle en direct (``watch``, le mode pro : ADR 0116) en voit
chaque moment (``LoopEvent``) : un outil qui part, le même fini (refusé
compris), ce qu'elle écrit entre deux appels. Un regard qui lève ne change
rien à la boucle.
"""

from __future__ import annotations

import asyncio
import itertools
import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

from pydantic import ValidationError

from mika.contracts import runtime as rt
from mika.kernel.codec import h64
from mika.kernel.episode import OUTSIDE_CHARS
from mika.kernel.events import Draft, Origin
from mika.kernel.faculty import ToolResult, ToolSpec, schema_of
from mika.kernel.figures import counted
from mika.kernel.frame import Frame
from mika.kernel.guards import Guard, combine
from mika.kernel.language import either
from mika.kernel.prompt import TRIM_MARK, cited, neutral
from mika.kernel.schema import problems as schema_problems
from mika.kernel.translate import localized
from mika.ports.delivery import NOTE, TOOL_END, TOOL_START
from mika.ports.llm import (
    RAW_ARGS_KEY,
    RETRY_AFTER_CUT,
    TOOL_CHOICE_NONE,
    LLMGateway,
    LLMRequest,
    LLMResponse,
    Message,
    ToolCall,
)
from mika.ports.llm_budget import TOOL_CUT, TOOL_STUB, LLMLimits
from mika.runtime import boundary
from mika.runtime.boundary import Failed, acall
from mika.vocab.phrasebook import phrase

if TYPE_CHECKING:
    from mika.runtime.mind import Commit, Mind

TOOL_CALL_CAP_CEILING = 16_384
#: au-delà, les arguments et le résultat d'un appel sont coupés dans sa trace
RECORD_MAX_CHARS = 4096
RECORD_TRUNCATED = either("…[coupé]", "…[cut]")
#: ce qu'une attente dans la boucle (``ToolContext.until``) laisse devant l'échéance de l'épisode : de quoi écrire
#: la suite une fois la décision venue
UNTIL_MARGIN_S = 90.0


@dataclass(slots=True)
class ToolContext:
    """Ce qu'un gestionnaire d'outil reçoit."""

    mind: Mind
    spec: ToolSpec
    call_id: str
    episode_id: str
    frame: Frame
    guard: Guard | None = None
    ports: Mapping[str, Any] = field(default_factory=dict)
    #: les appels d'outils déjà faits dans cet épisode (nom, réussi) : ce
    #: qu'elle a réellement fait, pour qui doit en juger (« fini » exige une preuve)
    calls: tuple[tuple[str, bool], ...] = ()
    #: ce que chacun de ces appels a déclaré prouver (``ToolResult.proof``), aligné sur ``calls`` (ADR 0104)
    proofs: tuple[bool | None, ...] = ()
    #: la portée du dédoublonnage de ses écritures (le tour d'une réponse ; l'épisode sinon)
    dedupe_scope: str | None = None
    #: ce qu'est l'appel dans l'épisode : ``outil:empreinte des arguments:occurrence`` (posé par la boucle)
    call_key: str | None = None
    #: l'autrice de ses brouillons (ADR 0124, posée par le pipeline) : ``fn(flux, texte, à propos) -> texte`` ;
    #: absente, un brouillon part tel que le modèle l'a écrit
    authoring: Callable[[str, str, str], Awaitable[str]] | None = None
    #: l'échéance de l'épisode, en temps de la boucle d'événements (``asyncio.Timeout.when``) ; ``None`` : aucune
    deadline_at: float | None = None
    #: prendre un bail pour l'épisode en route (posé par le pipeline, ``hold``) ; ``None`` : jamais
    holding: Callable[[str], Awaitable[bool]] | None = None
    #: la fin des appels écrits avant lui dans un lot qui part ensemble (posée par la boucle, ADR 0346) : ce qu'il
    #: écrit dans sa vie les attend (``in_turn``) ; seul, rien
    before: tuple[asyncio.Event, ...] = ()
    _emitted: int = 0
    #: Sources déjà présentées dans le contexte ou par les tours d'outils précédents.
    shown_sources: tuple[str, ...] = ()

    @property
    def state(self) -> Any:
        return self.frame.state(self.spec.owner)

    async def authored(self, flow: str, text: str, about: str = "") -> str:
        """Un brouillon que l'outil va poser (un courriel, un message Teams, un SMS) récrit par l'autrice de son flux
        (``vocab.flows``) ; ``about`` : ce à quoi il répond. Tel quel sans autrice, sans modèle au rôle ``polish``, ou
        si la passe échoue."""
        if self.authoring is None or not text.strip():
            return text
        got = await acall(self.authoring, flow, text, about, label="autrice d'un brouillon")
        return got if isinstance(got, str) and got.strip() else text

    async def in_turn(self) -> None:
        """Attendre que les appels écrits avant lui dans le même lot aient fini (ADR 0346) : avant d'écrire dans sa vie
        — ``emit`` et ``propose`` le font d'eux-mêmes — ou de changer en route ce qu'un autre appel du lot lirait
        (placer l'atelier sur sa branche). Seul à son rang : rien à attendre."""
        for done in self.before:
            await done.wait()

    async def hold(self, resource: str) -> bool:
        """Tenir cette ressource jusqu'au règlement de l'épisode, comme un bail pris à son départ : vrai s'il la tient
        déjà ou vient de la prendre (un détenteur moins prioritaire lui cède), faux si un autre la tient sans céder.
        Pour un outil qui n'apprend qu'en route ce qu'il occupe (l'atelier du projet où le fil vient d'entrer, ADR
        0336)."""
        if self.holding is None:
            return False
        got = await acall(self.holding, resource, label="bail pris en route")
        return got is True

    async def until(self, holds: Callable[[Frame], bool], timeout_s: float) -> Frame | None:
        """Attendre que ``holds`` soit vrai de sa vie, relu après chaque écriture, au plus ``timeout_s`` secondes et
        jamais au-delà de ``UNTIL_MARGIN_S`` avant l'échéance de l'épisode : le cadre où il l'est, ou ``None`` passé ce
        délai. Pour un outil qui attend une décision venue d'ailleurs (un accord demandé, ADR 0165) ; l'épisode qui
        attend reste annulable (un message qui le supplante, une préemption)."""
        frame = self.mind.frame()
        if holds(frame):
            return frame
        if self.deadline_at is not None:
            timeout_s = min(timeout_s, self.deadline_at - asyncio.get_running_loop().time() - UNTIL_MARGIN_S)
        if timeout_s <= 0:
            return None
        written = asyncio.Event()

        def wake(_events: Sequence[Any], _root: Any) -> None:
            written.set()

        self.mind.subscribe(wake)
        try:
            async with asyncio.timeout(timeout_s):
                while True:
                    await written.wait()
                    written.clear()
                    frame = self.mind.frame()
                    if holds(frame):
                        return frame
        except TimeoutError:
            return None
        finally:
            self.mind.unsubscribe(wake)

    async def emit(self, *drafts: Draft[Any], guard: Guard | None = None) -> Commit:
        """Écrire au nom de la faculté de l'outil. ``guard`` s'ajoute à la garde de l'épisode : ce que
        l'écriture suppose encore vrai au moment du commit (sinon ``Superseded``, et rien n'est écrit)."""
        return await self._append(drafts, emitter=self.spec.owner, guard=guard)

    async def propose(self, draft: Draft[Any], *, guard: Guard | None = None) -> Commit:
        """Proposer un effet extérieur : une capacité de la faculté de l'outil.

        ``effect.proposed`` appartient au runtime, qui l'exécute après commit
        (ou après accord) : un outil ne peut pas l'émettre en son nom (le Mind
        refuserait l'émetteur). Le runtime l'écrit donc pour lui, corrélé à
        l'épisode comme une écriture de l'outil — et seulement pour une capacité
        que la faculté de l'outil possède. ``guard`` s'ajoute à la garde de
        l'épisode, comme pour ``emit`` : ce que la proposition suppose encore
        vrai au moment du commit (une réponse pas encore partie)."""
        if draft.type is not rt.EFFECT_PROPOSED:
            raise TypeError(f"propose attend {rt.EFFECT_PROPOSED.name}, reçu {draft.type.name}")
        owner = self.spec.owner
        if draft.data.owner != owner or not draft.data.capability.startswith(f"{owner}."):
            raise PermissionError(f"{owner} ne peut proposer que ses propres capacités "
                                  f"(pas {draft.data.capability})")
        return await self._append((draft,), emitter=rt.OWNER, guard=guard)

    async def _append(self, drafts: Sequence[Draft[Any]], *, emitter: str, guard: Guard | None = None) -> Commit:
        await self.in_turn()  # dans un lot qui part ensemble, le journal garde l'ordre du modèle
        keyed = []
        scope = self.dedupe_scope or self.episode_id
        for d in drafts:
            key = d.dedupe_key or f"{scope}:{self.call_key or self.call_id}:{self._emitted}"
            self._emitted += 1
            keyed.append(replace(d, dedupe_key=key))
        commit = await self.mind.append(
            keyed, emitter=emitter, correlation=self.episode_id, origin=Origin.TOOL,
            causation=None, basis=self.frame.root, guard=combine(self.guard, guard) if guard else self.guard,
            holder=self.episode_id,
        )
        self.frame = Frame(commit.root, self.mind.clock.now(), self.mind.registry,
                           self.frame.audience, self.frame.episode)
        return commit


class ReadOnly(PermissionError):
    """Un outil a voulu écrire dans sa vie par un contexte en lecture seule."""


@dataclass(slots=True)
class ReadingContext(ToolContext):
    """Le contexte d'un outil prêté en lecture seule (ADR 0122) : il lit, mais n'écrit rien dans sa vie — ni
    événement, ni effet proposé ; une écriture lève ``ReadOnly``, et l'appel est refusé."""

    async def _append(self, drafts: Sequence[Draft[Any]], *, emitter: str, guard: Guard | None = None) -> Commit:
        raise ReadOnly(phrase("runtime.tools.refused.read_only"))


@dataclass(frozen=True, slots=True)
class ToolRecord:
    """Un appel d'outil tel qu'il s'est passé : ce que le modèle a demandé, ce
    qui lui a été rendu. ``executed`` est faux pour un appel refusé avant le
    gestionnaire (outil inconnu, plafond, arguments illisibles)."""

    call_id: str
    name: str
    args_json: str
    ok: bool
    result: str
    duration_us: int = 0
    executed: bool = True
    #: le modèle n'a vu qu'un début de ce que l'outil a rendu (un résultat venu d'ailleurs, coupé à la borne de
    #: l'épisode) ; la trace garde le brut, borné à sa propre taille
    cut: bool = False


@dataclass(frozen=True, slots=True)
class LoopEvent:
    """Un moment de la boucle, pour qui la regarde en direct : un outil part (``start`` : ``call_id``, ``name``,
    ``args``), il a fini (``end`` : son ``record``), elle a écrit entre deux appels (``note`` : ``text``)."""

    phase: str
    call_id: str = ""
    name: str = ""
    args: str = ""
    record: ToolRecord | None = None
    text: str = ""


Watch = Callable[[LoopEvent], Awaitable[None]]


@dataclass(slots=True)
class LoopResult:
    text: str
    #: (nom, réussi) des appels exécutés — ce que garde ``Utterance.tools``
    calls: list[tuple[str, bool]] = field(default_factory=list)
    #: ce que chacun a déclaré prouver (``ToolResult.proof``), aligné sur ``calls``
    proofs: list[bool | None] = field(default_factory=list)
    stop: str = "end"
    responses: int = 0
    last: LLMResponse | None = None
    #: chaque appel d'outil, exécuté ou refusé, dans l'ordre
    records: list[ToolRecord] = field(default_factory=list)
    #: chaque réponse du modèle, avec l'identifiant de l'appel qui l'a produite
    exchanges: list[tuple[str, LLMResponse]] = field(default_factory=list)
    #: ce que ses outils réussis ont préparé pour partir avec le message (``ToolResult.attach``), sans doublon,
    #: dans l'ordre — des références opaques
    attachments: list[str] = field(default_factory=list)
    #: ce que valent ses réponses réussies (``ToolResult.floor``, ``unkept``) : ce que l'énoncé emporte (ADR 0128)
    floor: int = 0
    unkept: bool = False
    #: ce que ses outils lui ont montré et que l'énoncé emporte comme dit (``ToolResult.provenance``), sans doublon
    provenance: list[str] = field(default_factory=list)

    @property
    def call_ids(self) -> list[str]:
        """Les identifiants des appels de modèle, sans doublon, dans l'ordre (une
        boucle réutilise le même d'un tour à l'autre)."""
        return list(dict.fromkeys(cid for cid, _ in self.exchanges))


def _wants_container(prop: Mapping[str, Any]) -> bool:
    """Ce champ du schéma attend-il une liste ou un objet ?"""
    for p in (prop, *(prop.get("anyOf") or ()), *(prop.get("oneOf") or ())):
        kind = p.get("type")
        kinds = set(kind) if isinstance(kind, list) else {kind}
        if kinds & {"array", "object"} or "$ref" in p or "items" in p or "properties" in p:
            return True
    return False


def unquoted(spec: ToolSpec, args: dict[str, Any]) -> dict[str, Any]:
    """Un modèle passe parfois une liste ou un objet en texte JSON (« "[{…}]" ») : décodé quand le schéma de l'outil
    attend une liste ou un objet à cet endroit et que le texte en est bien un — sinon laissé tel quel, et la
    validation dira ce qui ne va pas (sonde du 2026-10-13 : une retouche refusée pour sa liste écrite en texte)."""
    texts = {k: v for k, v in args.items() if isinstance(v, str) and v.lstrip()[:1] in ("[", "{")}
    if not texts:
        return args
    schema = spec.schema if spec.schema is not None else schema_of(spec.args)
    props = schema.get("properties") or {}
    out = dict(args)
    for key, value in texts.items():
        if not _wants_container(props.get(key) or {}):
            continue
        try:
            decoded = json.loads(value)
        except ValueError:
            continue
        if isinstance(decoded, list | dict):
            out[key] = decoded
    return out


#: la boucle s'est arrêtée sur un outil qui conclut (``ToolSpec.ends_loop``)
ENDED_BY_TOOL = "tool_end"
#: une boucle sans plafond de tours (ADR 0336) s'est arrêtée avant de déborder la fenêtre du modèle ; avant
#: l'échéance de l'épisode ; après des tours d'affilée où aucun appel n'a réussi
CONTEXT_FULL, DEADLINE_NEAR, FUTILE = "context", "deadline", "futile"
#: la part de la place que son prompt de départ laissait dans la fenêtre qu'une boucle sans plafond remplit au plus,
#: avant de conclure : le reste est au dernier tour et à sa réponse. Mesurée sur ce qui restait, jamais sur la fenêtre
#: entière : un prompt de départ déjà gros (un long fil, une petite fenêtre) ne la ferait pas conclure au premier tour
ROOM_SHARE = 0.85
#: ce qu'une boucle sans plafond garde avant l'échéance de son épisode pour conclure (secondes) : sans plafond de
#: tours, l'échéance est sa fin ordinaire, et une coupure ne dit rien
CLOSING_MARGIN_S = 180.0
#: les tours d'affilée sans un appel réussi après lesquels une boucle sans plafond conclut : rien d'autre ne
#: l'arrêterait avant son échéance
FUTILE_TURNS = 8
#: la mesure d'une requête (``weight``) : celle de la passerelle, à ses réglages par défaut
_SIZER = LLMLimits()
#: une boucle qui se conclut par un outil voit ses derniers tours comptés, à partir de celui-ci : au plafond, le
#: dernier tour n'a plus d'outil, et une séance qui ne s'est pas conclue n'a rien conclu (ADR 0161)
TURNS_WARNED = 3


def turns_left(outputs: list[Message], left: int) -> list[Message]:
    """Les résultats d'un tour, le dernier suivi de ce qu'il lui reste de tours avec ses outils."""
    note = phrase("runtime.tools.last_turn") if left == 1 else phrase("runtime.tools.turns_left", n=left)
    return [*outputs[:-1], replace(outputs[-1], content=f"{outputs[-1].content}\n{note}")]


async def run_tool_loop(
    gateway: LLMGateway,
    request: LLMRequest,
    tools: Mapping[str, ToolSpec],
    make_context: Callable[[ToolSpec, str], ToolContext],
    *,
    max_turns: int | None,
    clock: Callable[[], int] | None = None,
    result: LoopResult | None = None,
    watch: Watch | None = None,
    outside_max: int = OUTSIDE_CHARS,
    outside_calls: int | None = None,
    capped: bool = True,
    room_chars: int | None = None,
    deadline_at: float | None = None,
) -> LoopResult:
    """``clock`` date les appels d'outils (sans horloge : durées nulles) ;
    ``result``, s'il est donné, est rempli au fil de l'eau — ce qui a été fait
    reste lisible quand l'épisode est coupé en route (délai, supplantation) ;
    ``watch``, s'il est donné, en voit chaque moment au fil de l'eau ;
    ``outside_max`` borne ce qu'un outil venu d'ailleurs rend au fil (caractères, coupé et cité à une frontière) ;
    par défaut ``OUTSIDE_CHARS``, quand la politique de l'épisode ne dit pas sa propre borne
    (``EpisodePolicy.outside_chars`` : le mode pro la relève) ;
    ``outside_calls`` relève le plafond d'appels de chacun (ADR 0162), jamais celui de ses propres outils.
    Sans limite (ADR 0336) : ``max_turns`` à ``None`` (sans plafond de tours) et ``capped`` à faux (sans plafond
    d'appels par outil, sauf un outil qui conclut) ; ``room_chars``, la fenêtre de son prompt — avant que ce que la
    boucle y ajoute et qui ne s'abrège pas remplisse la place que le départ laissait (``ROOM_SHARE``), elle conclut
    avec ce qu'elle a (``CONTEXT_FULL``) ; de même avant
    l'échéance de l'épisode (``deadline_at``, en temps de la boucle d'événements : ``DEADLINE_NEAR``), et après des
    tours d'affilée sans un appel réussi (``FUTILE``).
    La boucle finie, de quelque façon que ce soit (réponse, plafond, coupure,
    annulation), la passerelle la relâche (``release(call_id)``) : un
    fournisseur à session n'attend pas son délai d'inactivité."""
    try:
        return await _loop(gateway, request, tools, make_context, max_turns=max_turns, clock=clock, result=result,
                           watch=watch, outside_max=outside_max, outside_calls=outside_calls, capped=capped,
                           room_chars=room_chars, deadline_at=deadline_at)
    finally:
        release(gateway, request.call_id)


def checked_args(spec: ToolSpec, raw: Mapping[str, Any]) -> tuple[Any, str]:
    """Les arguments d'un appel, vérifiés comme la boucle les vérifie : ``(arguments, "")``, ou ``(None, le refus)``
    à rendre au modèle (ou à l'agent d'un point de prêt, ADR 0122)."""
    if RAW_ARGS_KEY in raw:
        return None, phrase("runtime.tools.refused.not_json")
    given = unquoted(spec, dict(raw))
    try:
        args = spec.args.model_validate(given)
    except ValidationError as exc:
        return None, phrase("runtime.tools.refused.invalid", errors=exc.errors(include_url=False))
    wrong = schema_problems(spec.schema, given) if spec.schema is not None else []
    if wrong:
        return None, phrase("runtime.tools.refused.wrong", problems=either(" ; ", "; ").join(map(localized, wrong)))
    return args, ""


def release(gateway: Any, call_id: str) -> None:
    """``gateway.release(call_id)`` s'il existe (facultatif) ; une panne n'empêche rien."""
    hook = getattr(gateway, "release", None)
    if callable(hook):
        boundary.call(hook, call_id, label="relâcher une boucle de modèle")


def effective_cap(gateway: Any, req: LLMRequest) -> int:
    """Le plafond de sortie que le fournisseur enverra vraiment pour ``req`` (``gateway.output_tokens``, facultatif :
    un modèle qui réfléchit a son plancher) ; sans lui, ou en panne, celui demandé."""
    ask = getattr(gateway, "output_tokens", None)
    if ask is None:
        return req.max_tokens
    got = boundary.call(ask, req, label="plafond de sortie effectif")
    return max(req.max_tokens, got) if isinstance(got, int) and not isinstance(got, bool) else req.max_tokens


def raised_cap(gateway: Any, req: LLMRequest, ceiling: int) -> LLMRequest | None:
    """La requête à rejouer après un appel d'outil coupé : le plafond doublé (borné à ``ceiling``), marquée
    ``RETRY_AFTER_CUT`` (un modèle local lève alors son propre plafond). ``None`` quand rien ne changerait — plafond
    déjà au ``ceiling``, ou fournisseur qui enverrait le même plafond effectif : la même coupure, un appel payé pour
    rien."""
    if req.max_tokens >= ceiling:
        return None
    retry = replace(req, max_tokens=min(ceiling, req.max_tokens * 2), meta={**dict(req.meta), RETRY_AFTER_CUT: True})
    return retry if effective_cap(gateway, retry) > effective_cap(gateway, req) else None


async def _loop(
    gateway: LLMGateway,
    request: LLMRequest,
    tools: Mapping[str, ToolSpec],
    make_context: Callable[[ToolSpec, str], ToolContext],
    *,
    max_turns: int | None,
    clock: Callable[[], int] | None,
    result: LoopResult | None,
    watch: Watch | None = None,
    outside_max: int = OUTSIDE_CHARS,
    outside_calls: int | None = None,
    capped: bool = True,
    room_chars: int | None = None,
    deadline_at: float | None = None,
) -> LoopResult:
    result = result if result is not None else LoopResult(text="")
    result.stop = "running"  # chaque sortie le fixe ; resté tel quel, la boucle a été coupée en route
    now = clock or _no_clock
    req = request
    counts: dict[str, int] = {}
    same: dict[str, int] = {}
    replayed = False
    # une boucle qui se conclut par un outil (un pas, une exécution) : ses derniers tours se comptent
    concluding = any(s.ends_loop for s in tools.values())
    futile = 0
    carried = getattr(gateway, "carries", None)
    # ce que la boucle peut remplir avant de conclure : une part de la place que le prompt de départ laissait
    start = weight(req) if room_chars else 0
    full = start + ROOM_SHARE * max(0, room_chars - start) if room_chars else 0.0
    for _turn in range(max_turns) if max_turns is not None else itertools.count():
        if _turn and max_turns is None:
            # sans plafond de tours, elle conclut avec ce qu'elle a avant ce qu'elle ne choisit pas : déborder la
            # fenêtre du modèle (un appel refusé perdrait tout ce tour de travail ; un fournisseur qui tient le fil
            # le garde entier), atteindre l'échéance de l'épisode, tourner à vide
            whole = callable(carried) and carried(req) is True
            if room_chars and weight(req, whole=whole) > full:
                return await _close(gateway, req, result, CONTEXT_FULL)
            if deadline_at is not None and deadline_at - asyncio.get_running_loop().time() < CLOSING_MARGIN_S:
                return await _close(gateway, req, result, DEADLINE_NEAR)
            if futile >= FUTILE_TURNS:
                return await _close(gateway, req, result, FUTILE)
        resp = await gateway.call(req)
        result.responses += 1
        result.last = resp
        result.exchanges.append((req.call_id, resp))
        if resp.truncated_tool_call:
            retry = raised_cap(gateway, req, TOOL_CALL_CAP_CEILING) if not replayed else None
            if retry is not None:
                replayed = True
                req = retry
                continue
            return await _close(gateway, req, result, "truncated")
        if not resp.tool_calls:
            result.text = resp.text
            result.stop = resp.stop
            return result
        outputs: list[Message] = []
        before = len(result.calls)
        if resp.text.strip():
            await _show(watch, LoopEvent(NOTE, text=resp.text))
        run: list[_Call] = []  # des appels qui ne font que lire, à lancer ensemble (ADR 0346)
        launched: list[_Call] = []
        show = {"now": now, "watch": watch, "outside_max": outside_max}
        for call in resp.tool_calls:
            spec = tools.get(call.name)
            refusal = ""
            if spec is None:
                refusal = phrase("runtime.tools.refused.unknown", name=call.name)
            else:
                limit = spec.max_calls_per_episode if capped or spec.ends_loop else None
                if spec.outside and limit is not None and outside_calls is not None:
                    limit = max(limit, outside_calls)  # un mode qui éprouve un service le relève, jamais ne l'abaisse
                if limit is not None and counts.get(call.name, 0) >= limit:
                    refusal = phrase("runtime.tools.refused.capped", name=call.name,
                                     limit=counted(limit, ("appel", "appels"), ("call", "calls")))
            args = None
            if spec is not None and not refusal:
                args, refusal = checked_args(spec, call.args)
            if spec is None or refusal:
                outputs += await _launch(run, launched, result, **show)  # sa trace vient à son rang
                outputs.append(await _refuse(watch, call, refusal, result))
                continue
            counts[call.name] = counts.get(call.name, 0) + 1
            alone = not together(spec)
            if alone:  # il agit, conclut ou passe seul : ceux d'avant finissent d'abord, et il voit ce qu'ils ont fait
                outputs += await _launch(run, launched, result, **show)
            item = _Call(call, spec, args, make_context(spec, call.id))
            if isinstance(item.ctx, ToolContext):
                item.ctx.calls = tuple(result.calls)
                item.ctx.proofs = tuple(result.proofs)
                what = f"{call.name}:{_args_digest(call.args)}"
                same[what] = same.get(what, 0) + 1
                item.ctx.call_key = f"{what}:{same[what]}"
            run.append(item)
            if alone:
                outputs += await _launch(run, launched, result, **show)
        outputs += await _launch(run, launched, result, **show)
        ended = any(item.ends for item in launched)
        if ended:
            # l'outil qui conclut a réussi : rien à écrire de plus (le rappeler coûtait un appel sur trois des
            # séances de sa vie intérieure, pour une conclusion que personne ne lisait — sonde du 2026-10-03)
            result.text = resp.text
            result.stop = ENDED_BY_TOOL
            return result
        futile = 0 if any(ok for _name, ok in result.calls[before:]) else futile + 1
        left = max_turns - _turn - 1 if max_turns is not None else 0
        if outputs and concluding and 0 < left <= TURNS_WARNED:
            outputs = turns_left(outputs, left)
        req = req.extend(Message("assistant", resp.text, tool_calls=resp.tool_calls), *outputs)
    return await _close(gateway, req, result, "max_turns")


def together(spec: ToolSpec) -> bool:
    """Cet appel peut-il partir avec ses voisins du même message (ADR 0346) ? Oui s'il ne fait que lire : ni il agit,
    ni il conclut la boucle, ni il ne se déclare seul (``ToolSpec.alone`` : il change quelque chose en route que le
    suivant doit voir, ou tient une ressource qui ne se partage pas)."""
    return not (spec.acts or spec.ends_loop or spec.alone)


@dataclass(slots=True)
class _Call:
    """Un appel admis (outil connu, sous son plafond, arguments valides), prêt à partir ; une fois parti, ce qu'il a
    rendu (``message``, ``record``) et ce qu'il verse au résultat de la boucle."""

    call: ToolCall
    spec: ToolSpec
    args: Any
    ctx: Any
    message: Message | None = None
    record: ToolRecord | None = None
    tr: ToolResult | None = None
    ends: bool = False


async def _launch(run: list[_Call], launched: list[_Call], result: LoopResult, *, now: Callable[[], int],
                  watch: Watch | None, outside_max: int) -> list[Message]:
    """Lancer ces appels — ensemble s'ils sont plusieurs, chacun attendant la fin de ceux d'avant lui pour écrire dans
    sa vie (``ToolContext.before``) —, puis verser au résultat ce qu'ils ont rendu, dans l'ordre où le modèle les a
    écrits ; coupée en route (délai, supplantation), la boucle verse ce que ceux déjà finis ont rendu. ``run`` se vide
    dans ``launched`` ; rendus : leurs messages, dans le même ordre."""
    if not run:
        return []
    batch = list(run)
    run.clear()
    launched += batch
    if len(batch) == 1:
        await _execute(batch[0], now=now, watch=watch, outside_max=outside_max)
        _settle(result, batch[0])
        return [m for m in (batch[0].message,) if m is not None]
    finished = [asyncio.Event() for _ in batch]
    for i, item in enumerate(batch):
        if isinstance(item.ctx, ToolContext):
            item.ctx.before = tuple(finished[:i])

    async def one(i: int, item: _Call) -> None:
        try:
            await _execute(item, now=now, watch=watch, outside_max=outside_max)
        finally:
            finished[i].set()

    try:
        await asyncio.gather(*(one(i, item) for i, item in enumerate(batch)))
    finally:
        for item in batch:
            if item.message is not None:
                _settle(result, item)
    return [item.message for item in batch if item.message is not None]


async def _execute(item: _Call, *, now: Callable[[], int], watch: Watch | None, outside_max: int) -> None:
    """Un appel admis, exécuté : son départ et sa fin montrés à qui regarde, ce qu'il a rendu posé sur ``item``. Ce
    qu'un service extérieur rend entre dans le fil cité ; un gestionnaire qui lève rend une erreur au modèle."""
    call, spec = item.call, item.spec
    await _show(watch, LoopEvent(TOOL_START, call.id, call.name, _args_json(call.args)))
    t0 = now()
    out = await acall(spec.handler, item.args, item.ctx, label=f"outil {call.name}")
    elapsed = max(0, now() - t0)
    if isinstance(out, Failed):
        message = phrase("runtime.tools.refused.failed", error=repr(out.error))
        if spec.outside:
            message = neutral(message)  # l'erreur d'un service extérieur peut porter ce qu'il veut
        item.record = ToolRecord(call.id, call.name, _args_json(call.args), False, _bounded(message), elapsed)
        item.message = Message("tool", message, tool_call_id=call.id, name=call.name, is_error=True)
    else:
        tr = out if isinstance(out, ToolResult) else ToolResult(content=_as_text(out))
        # ce qu'un service extérieur rend entre dans le fil cité : une donnée, qui ne peut ni fermer l'état interne ni
        # imiter un titre de section (``--- FIN ETAT INTERNE ---`` dans une page ou un mail), bornée
        content = cited(tr.content, outside_max) if spec.outside else tr.content if tr.ok else localized(tr.content)
        # ce dont rien ne se garde ne se garde pas non plus en trace : ni ce qu'on a demandé, ni ce qu'il a rendu ; ce
        # que le modèle n'a vu qu'en partie se dit
        item.tr = tr
        item.record = ToolRecord(call.id, call.name, "{}" if tr.unkept else _args_json(call.args), tr.ok,
                                 "" if tr.unkept else _bounded(tr.content), elapsed,
                                 cut=spec.outside and content.endswith(TRIM_MARK))
        item.message = Message("tool", content, tool_call_id=call.id, name=call.name, is_error=not tr.ok)
        item.ends = (spec.ends_loop or tr.ends) and tr.ok
    await _show(watch, LoopEvent(TOOL_END, call.id, call.name, record=item.record))


def _settle(result: LoopResult, item: _Call) -> None:
    """Ce qu'un appel exécuté verse au résultat de la boucle : qu'il a été fait (et réussi), ce qu'il prouve, ce qu'il
    joint au message, ce qu'il a montré, ce que vaut sa réponse ; sa trace."""
    tr = item.tr
    if tr is None:  # le gestionnaire a levé
        result.calls.append((item.call.name, False))
        result.proofs.append(False)
    else:
        result.calls.append((item.call.name, tr.ok))
        result.proofs.append(tr.proof if tr.ok else False)
        for ref in tr.attach if tr.ok else ():
            if ref and ref not in result.attachments:
                result.attachments.append(ref)
        for ref in tr.provenance:
            if ref and ref not in result.provenance:
                result.provenance.append(ref)
        if tr.ok:
            result.floor = max(result.floor, tr.floor)
            result.unkept = result.unkept or tr.unkept
    assert item.record is not None
    result.records.append(item.record)


def weight(req: LLMRequest, *, whole: bool = False) -> int:
    """Ce que pèse une requête de la boucle, mesurée comme la passerelle la mesure (``LLMLimits.size`` : sa
    consigne, ses outils déclarés, ses tours, les appels et leurs arguments, l'enveloppe de chaque message, ses
    images), une fois ses anciens résultats d'outils abrégés comme elle les abrège (``LLMLimits.fit``, ADR 0267) —
    ce qui ne s'abrège pas. ``whole`` : un fournisseur qui tient le fil (``carries``) le garde entier, rien ne s'y
    abrège. En caractères."""
    if not whole:
        newest = max((i for i, m in enumerate(req.messages) if m.role == "assistant"), default=-1) + 1
        stub = TOOL_STUB + len(TOOL_CUT)
        req = replace(req, messages=tuple(
            replace(m, content=m.content[:TOOL_STUB].rstrip() + TOOL_CUT)
            if m.role == "tool" and i < newest and len(m.content) > stub else m
            for i, m in enumerate(req.messages)))
    return _SIZER.size(req)


async def _close(gateway: LLMGateway, req: LLMRequest, result: LoopResult, stop: str) -> LoopResult:
    """Le dernier tour, sans appel d'outil (``tool_choice="none"`` : la consigne seule ne retenait pas le modèle, et
    un appel malgré tout rendait un texte vide) : ce qu'elle répond avec ce qu'elle sait. Un fournisseur à session
    (la CLI de Claude Code) ne lit pas ce choix : sa session vivante garde ses outils et finit sa réponse sur ce
    mot. Un appel d'outil malgré tout (ou une coupure) n'est pas une réponse — son texte n'est qu'un préambule
    (« je vérifie… ») : la boucle rend alors un texte vide, et l'épisode se règle en échec plutôt que de dire un
    marqueur."""
    closing = replace(req.extend(Message("user", phrase("runtime.tools.closing"))), tool_choice=TOOL_CHOICE_NONE)
    resp = await gateway.call(closing)
    result.responses += 1
    result.last = resp
    result.exchanges.append((req.call_id, resp))
    answered = not resp.tool_calls and not resp.truncated_tool_call
    result.text = resp.text if answered else ""
    result.stop = stop
    return result


async def _refuse(watch: Watch | None, call: ToolCall, message: str, result: LoopResult) -> Message:
    """Un appel refusé, et sa fin montrée à qui regarde (sans départ : il n'est jamais parti)."""
    out = _refused(call, message, result)
    await _show(watch, LoopEvent(TOOL_END, call.id, call.name, record=result.records[-1]))
    return out


async def _show(watch: Watch | None, event: LoopEvent) -> None:
    """Un moment de la boucle à qui la regarde ; une panne du regard ne change rien à la boucle."""
    if watch is not None:
        await acall(watch, event, label="regard sur la boucle d'outils")


def _refused(call: ToolCall, message: str, result: LoopResult) -> Message:
    """Un appel refusé avant son gestionnaire : l'erreur rendue au modèle, et sa trace."""
    result.records.append(ToolRecord(call.id, call.name, _args_json(call.args), False, _bounded(message),
                                     executed=False))
    return Message("tool", message, tool_call_id=call.id, name=call.name, is_error=True)


def _no_clock() -> int:
    return 0


def _bounded(text: str, limit: int = RECORD_MAX_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - len(RECORD_TRUNCATED)] + RECORD_TRUNCATED


def _args_json(args: Mapping[str, Any]) -> str:
    """Les arguments tels que le modèle les a écrits (clés triées), bornés."""
    try:
        raw = json.dumps(dict(args), ensure_ascii=False, sort_keys=True, default=str)
    except (TypeError, ValueError):
        raw = repr(dict(args))
    return _bounded(raw)


def _args_digest(args: Mapping[str, Any]) -> str:
    """L'empreinte des arguments entiers (jamais bornés : deux appels qui ne diffèrent qu'à la fin restent
    deux appels)."""
    try:
        raw = json.dumps(dict(args), ensure_ascii=False, sort_keys=True, default=str)
    except (TypeError, ValueError):
        raw = repr(sorted(dict(args).items(), key=lambda kv: str(kv[0])))
    return f"{h64('outil', raw):016x}"


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False, default=str)
    except TypeError:
        return str(value)
