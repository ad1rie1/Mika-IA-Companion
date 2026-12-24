"""Le plugin ``bastion`` (ADR 0331–0334) : ce que Mika fait sur les machines de chacun — sans jamais en voir un
secret.

- **Le monde, pas sa vie** : les machines, leurs comptes, leurs sessions et leurs commandes vivent dans la base du
  bastion (le port ``bastion``, ``ports/bastion.py``), hors du journal. Rien d'un secret n'entre ici, ni la sortie
  entière d'une commande : sa vie ne garde que ce qu'elle a demandé (``requests``), un résumé borné de ce qu'elle a
  fait (``bastion.acted``, avec la référence de la session), les accords de 30 min (``grants``) et les procédures qui
  partent à heure fixe (``schedule``). Les secrets s'ouvrent côté ``app``, au dernier moment (le port
  ``bastion_hands``) : ce plugin n'y touche jamais (``tests/architecture/test_vault_unseal_stays_out``).
- **Ses droits** (``rights``) : une machine ne sert qu'à son propriétaire ou à qui l'a en partage, reconnus, en
  tête-à-tête ; puis son niveau (celui de la machine, la ligne par défaut du tableau ``serveurs``), sous les lignes
  fines du tableau réglé, serré par le canal et le plafond — rien dans un salon, rien devant une inconnue.
- **Ses outils** (``tools``, la famille ``bastion``) : la liste des machines et des sessions où rebondir, une
  commande, lire et écrire un fichier, l'historique d'une machine, proposer une procédure, en lancer une ; pinger et
  scanner par un relais (``relays``, ADR 0392).
- **Ses cartes** (``cards``) : un acte part après le commit (une capacité) ; sur accord s'il le faut — une carte chez
  le propriétaire de la machine, et lui seul (Administrer ne décide pas). Une carte normale offre « Accorder 30 min »
  (toute la machine, une demi-heure : ``actions``) ; une commande sensible a sa capacité à elle, dont la carte
  n'offre qu'Accorder ou Refuser. Une carte expire.
- **Ce qui lui revient** (``prompt``) : ce qu'elle a demandé, accordé ou non, et ce que l'acte a donné (la sortie,
  masquée, lue dans la base) ; dit, ou dû (une initiative, ``bastion_done``).
- **Les procédures** (``schedule``) : proposées par elle, validées par le propriétaire (``actions``), lancées à la
  demande ou à leur heure ; une commande changée se revalide. Pas de veille, pas d'alerte.
- **Le chat du terminal** (ADR 0343) : un fil de travail du mode pro lié à une machine pour une personne (``strands``,
  l'action ``lier_fil``) ; là, sa présence suffit (``presence``) : elle lit l'écran de son terminal ouvert et tape
  dans son shell (``terminal_tools``).
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict

from mika.contracts import bastion as bastion_c
from mika.contracts import runtime as rt
from mika.kernel.builtin import SUBJECT_FORGOTTEN
from mika.kernel.clock import DAY, HOUR, MINUTE
from mika.kernel.faculty import Faculty
from mika.kernel.forms import Knob
from mika.kernel.frame import Frame
from mika.kernel.state import FrozenDict
from mika.ports.bastion import CUT
from mika.vocab.access import PERSON
from mika.vocab.phrasebook import phrase

OWNER = bastion_c.OWNER
BUNDLE = bastion_c.BUNDLE
#: ce qu'on garde de ses demandes (les plus anciennes s'effacent)
REQUESTS_KEPT = 300


class BastionParams(BaseModel):
    """Ce que durent une demande d'accord et une commande, et ce qu'elle lit au plus de ce qui revient."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ask_us: Annotated[int, Knob(
        label="Une carte d'accord vaut", group="Accords", lo=MINUTE, hi=DAY,
        help="La carte chez le propriétaire de la machine, quand elle veut y faire quelque chose sur son accord : "
             "passé ce délai, refusée au nom du délai.")] = 10 * MINUTE
    run_s: Annotated[int, Knob(
        label="Une commande s'arrête après (s)", group="Commandes", lo=5, hi=900,
        help="Ce qu'elle attend une commande par défaut ; au-delà, la commande est arrêtée. Une commande longue part "
             "en arrière-plan.")] = 120
    background_s: Annotated[int, Knob(
        label="Une commande en arrière-plan s'arrête après (s)", group="Commandes", lo=60, hi=6 * 3600,
        help="Une commande qu'elle lance en arrière-plan, relue plus tard dans l'historique de la machine.")] = 3600
    shown_chars: Annotated[int, Knob(
        label="Ce qu'elle lit au plus d'une sortie (caractères)", group="Commandes", lo=1000, hi=20_000,
        help="Le début et la fin de ce qu'une commande a écrit, masqué ; la sortie entière reste à "
             "l'enregistrement de la session.")] = 6000
    late_us: Annotated[int, Knob(
        label="Une procédure à heure fixe part encore en retard de", group="Procédures", lo=MINUTE, hi=12 * HOUR,
        help="Un serveur arrêté à son heure : passé ce retard, elle attend le lendemain.")] = HOUR
    start: Annotated[tuple[str, ...], Knob(
        label="La liste de départ des commandes sensibles", group="Commandes", widget="lines", readonly=True,
        help="Réglée dans les paramètres des serveurs (Outils › Serveurs) : chaque machine part de cette liste, son "
             "propriétaire y ajoute ou en retire.")] = bastion_c.DEFAULT_START
    local: Annotated[str, Knob(
        label="Une adresse locale, par la route serveur", group="Réseau local", choices=bastion_c.LOCAL_MODES,
        readonly=True, help="Réglé dans les paramètres des serveurs (Outils › Serveurs).")] = bastion_c.LOCAL_OPERATORS


@dataclass(frozen=True, slots=True)
class Request:
    """Une demande du bastion (une de ses capacités proposées) et ce qu'elle est devenue : quoi (``capability``,
    ``op``), la machine, à qui elle est (``owner``), pour qui (``person``), qui l'a demandée (``target`` : l'adresse
    en face, vide pour une procédure à heure fixe), qui décide (``decider``), jusqu'à quand, où elle en est
    (``runtime.WAITING``…), qui l'a décidée (``by``), et, faite, la session et son code."""

    proposal: int
    capability: str
    machine: int
    owner: str
    at: int
    op: str = ""
    request: str = ""
    person: str = ""
    target: str = ""
    decider: str = ""
    approval: bool = True
    expires: int = 0
    status: str = rt.WAITING
    by: str = ""
    procedure: int = 0
    daily: bool = False
    background: bool = False
    args_json: str = "{}"
    context: str = ""
    done_at: int = 0
    session: int = 0
    command: int = 0
    exit_status: int | None = None
    #: un ping, un scan (ADR 0392), un échange (ADR 0395) : par quel relais (``machine`` vaut 0), et la mesure faite
    relay: int = 0
    measure: int = 0
    #: raté : pourquoi (un code de ``ports/bastion.py::REFUSALS``, jamais une sortie)
    why: str = ""
    summary_ref: str = ""
    told: bool = False


@dataclass(frozen=True, slots=True)
class Grant:
    """« Accorder 30 min » : la machine, son propriétaire, qui l'a accordée (sa clé), jusqu'à quand, et pour qui elle
    vaut (``person`` : la personne pour qui elle agissait ; un accord donné à l'une ne vaut pas pour une autre ;
    ``agent`` : l'agent dont c'était la carte, ADR 0394 — ni pour elle, ni pour un autre agent)."""

    machine: int
    owner: str
    by: str
    until: int
    person: str = ""
    agent: str = ""


@dataclass(frozen=True, slots=True)
class Daily:
    """Une procédure validée qui part chaque jour à ``daily_at`` (minutes après minuit, heure locale), telle qu'elle a
    été validée (``digest``) ; ``since`` : depuis quand elle est réglée ainsi ; ``last`` : son dernier départ."""

    procedure: int
    machine: int
    owner: str
    daily_at: int
    digest: str
    by: str
    since: int
    last: int = 0


@dataclass(frozen=True, slots=True)
class Bound:
    """Un fil de travail du mode pro lié à une machine (ADR 0343) : l'adresse de la personne, le fil, la machine, et
    quand il l'a été."""

    handle: str
    strand: str
    machine: int
    at: int


@dataclass(frozen=True, slots=True)
class BastionState:
    """Son monde est dans la base du bastion ; le journal garde ce qu'elle a demandé, les accords de 30 min (par la
    demande qui les a ouverts), les procédures à heure fixe, et les fils liés aux machines : par fil (``strands`` :
    ``strand_key``), et le dernier fil lié de chaque machine pour une adresse (``bound`` : ``machine_key``)."""

    requests: FrozenDict[int, Request] = field(default_factory=FrozenDict)
    grants: FrozenDict[int, Grant] = field(default_factory=FrozenDict)
    schedule: FrozenDict[int, Daily] = field(default_factory=FrozenDict)
    strands: FrozenDict[str, Bound] = field(default_factory=FrozenDict)
    bound: FrozenDict[str, str] = field(default_factory=FrozenDict)


def params(p: BastionParams | None) -> BastionParams:
    return p if p is not None else BastionParams()


def params_of(frame: Frame) -> BastionParams:
    return params(frame.env.params_of(OWNER, frame.root))


BASTION = Faculty(OWNER, state=BastionState, init=lambda p: BastionState(), params=BastionParams)
BASTION.bundle(BUNDLE, phrase("bastion.bundle"))
BASTION.declare(*bastion_c.ALL)


def _kept(items: FrozenDict[int, Any], kept: int) -> FrozenDict[int, Any]:
    while len(items) > kept:
        items = items.delete(min(items))
    return items


#: au plus tant d'accords de 30 min gardés (les plus anciens s'effacent : échus depuis longtemps)
GRANTS_KEPT = 100
#: au plus tant de fils liés à une machine (les plus anciens s'effacent)
STRANDS_KEPT = 500


def strand_key(handle: str, strand: str) -> str:
    """La clé d'un fil de travail dans ``BastionState.strands`` : son adresse et son identifiant (ADR 0164)."""
    return f"{handle}\n{strand}"


def machine_key(handle: str, machine: int) -> str:
    """La clé du fil d'une machine pour une adresse dans ``BastionState.bound``."""
    return f"{handle}\n{int(machine)}"


def granted(s: BastionState, machine: int, person: str, now: int, agent: str = "") -> Grant | None:
    """L'accord de 30 min qui vaut encore sur cette machine pour ce qu'elle y fait pour cette personne (sa clé), s'il
    y en a un ; ``agent`` : pour ce qu'y fait cet agent, par un accord donné sur une de ses cartes (ADR 0394)."""
    alive = [g for g in s.grants.values()
             if g.machine == machine and g.person == person and g.agent == agent and g.until > now]
    return max(alive, key=lambda g: g.until) if alive else None


# ── ses demandes ──


@BASTION.reducer(rt.EFFECT_PROPOSED)
def _proposed(s: BastionState, e: Any, cx: Any) -> BastionState:
    d = e.data
    if d.capability not in bastion_c.CAPABILITIES:
        return s
    args = rt.proposal_args(d.args_json)
    req = Request(proposal=e.seq, capability=d.capability, machine=rt.arg_int(args, "machine"),
                  owner=str(args.get("owner") or ""), at=e.at, op=str(args.get("op") or ""),
                  request=str(args.get("request") or ""), person=str(args.get("person") or ""),
                  target=str(args.get("target") or ""), decider=str(args.get(rt.DECIDER) or ""),
                  approval=d.approval, expires=rt.arg_int(args, rt.EXPIRES),
                  status=rt.WAITING if d.approval else rt.APPROVED, procedure=rt.arg_int(args, "procedure"),
                  daily=bool(args.get("daily")), background=bool(args.get("background")), args_json=d.args_json,
                  context=d.context, relay=rt.arg_int(args, "relay") if d.capability in bastion_c.BY_RELAY else 0)
    schedule = s.schedule
    daily = schedule.get(req.procedure) if req.daily else None
    if daily is not None:  # une procédure partie à son heure : la prochaine est demain
        schedule = schedule.set(req.procedure, replace(daily, last=e.at))
    return replace(s, requests=_kept(s.requests.set(e.seq, req), REQUESTS_KEPT), schedule=schedule)


@BASTION.reducer(rt.EFFECT_RESOLVED)
def _resolved(s: BastionState, e: Any, cx: Any) -> BastionState:
    d = e.data
    req = s.requests.get(d.proposal)
    if req is None or req.status != rt.WAITING:
        return s
    status = rt.APPROVED if d.approved else (rt.EXPIRED if d.by == rt.EXPIRER else rt.REFUSED)
    return replace(s, requests=s.requests.set(d.proposal, replace(
        req, status=status, by=d.by, done_at=0 if d.approved else e.at)))


@BASTION.reducer(rt.EFFECT_EXECUTED)
def _executed(s: BastionState, e: Any, cx: Any) -> BastionState:
    d = e.data
    req = s.requests.get(d.proposal)
    if req is None or req.status in rt.FINAL:
        return s
    got = bastion_c.result_of(d.result or "")
    # faite puis coupée (une commande tapée, partie avant la coupure, ADR 0343) : le code de la coupure reste dit
    why = (CUT if got.get(CUT) else "") if d.ok else str(d.result or "").partition(" ")[0][:40]
    # « fond=1 » : partie en arrière-plan, ou tapée dans un shell où elle tourne encore (ADR 0343)
    return replace(s, requests=s.requests.set(d.proposal, replace(
        req, status=rt.ANSWERED if d.ok else rt.FAILED, done_at=e.at, session=got.get("session", 0),
        command=got.get("commande", 0), exit_status=got.get("code"), why=why,
        measure=got.get("mesure", 0), procedure=got.get("procedure", req.procedure), background=req.background or bool(got.get("fond")))))


@BASTION.reducer(bastion_c.ACTED)
def _acted(s: BastionState, e: Any, cx: Any) -> BastionState:
    d = e.data
    req = s.requests.get(d.proposal)
    if req is None:
        return s
    return replace(s, requests=s.requests.set(d.proposal, replace(
        req, summary_ref=d.summary.ref or "", session=d.session or req.session)))


@BASTION.reducer(bastion_c.GRANTED)
def _granted(s: BastionState, e: Any, cx: Any) -> BastionState:
    d = e.data
    return replace(s, grants=_kept(s.grants.set(d.proposal, Grant(d.machine, d.owner, d.by, d.until, d.person,
                                                              d.agent)),
                                   GRANTS_KEPT))


@BASTION.reducer(bastion_c.SCHEDULED)
def _scheduled(s: BastionState, e: Any, cx: Any) -> BastionState:
    d = e.data
    if d.daily_at < 0:
        return replace(s, schedule=s.schedule.delete(d.procedure)) if d.procedure in s.schedule else s
    return replace(s, schedule=s.schedule.set(d.procedure, Daily(d.procedure, d.machine, d.owner, d.daily_at,
                                                                 d.digest, d.by, since=e.at)))


@BASTION.reducer(bastion_c.STRAND_BOUND)
def _strand_bound(s: BastionState, e: Any, cx: Any) -> BastionState:
    """Un fil lié à une machine : il la garde, et il devient le fil de la machine pour cette adresse."""
    d = e.data
    strands = s.strands.set(strand_key(d.handle, d.strand), Bound(d.handle, d.strand, d.machine, e.at))
    bound = s.bound.set(machine_key(d.handle, d.machine), d.strand)
    while len(strands) > STRANDS_KEPT:
        oldest = min(strands, key=lambda k: strands[k].at)
        gone = strands[oldest]
        strands = strands.delete(oldest)
        mk = machine_key(gone.handle, gone.machine)
        if bound.get(mk) == gone.strand:
            bound = bound.delete(mk)
    return replace(s, strands=strands, bound=bound)


@BASTION.reducer(rt.UTTERANCE)
def _uttered(s: BastionState, e: Any, cx: Any) -> BastionState:
    """Ce que son prompt lui montrait d'un acte (``bastion:<proposition>``) quand elle a parlé : c'est dit."""
    d = e.data
    if not d.visible:
        return s
    requests = s.requests
    for p in d.provenance:
        tail = p[len(bastion_c.PROVENANCE):] if p.startswith(bastion_c.PROVENANCE) else ""
        req = requests.get(int(tail)) if tail.isdigit() else None
        if req is not None and req.status in rt.FINAL and not req.told:
            requests = requests.set(req.proposal, replace(req, told=True))
    return s if requests is s.requests else replace(s, requests=requests)


@BASTION.reducer(SUBJECT_FORGOTTEN)
def _forgotten(s: BastionState, e: Any, cx: Any) -> BastionState:
    """Oublier une personne efface ce qu'elle a demandé pour elle et sur ses machines, ses accords de 30 min, ses
    procédures à heure fixe (ses machines partent de la base avec elle) et les fils de ses adresses liés aux machines
    (l'oubli d'une personne passe aussi par chacune de ses adresses)."""
    who = e.data.subject
    them = {who, who.removeprefix(PERSON)}
    requests = s.requests.without(lambda n: bool(them & {s.requests[n].owner, s.requests[n].person,
                                                         s.requests[n].target, s.requests[n].decider}))
    grants = s.grants.without(lambda n: bool(them & {s.grants[n].owner, s.grants[n].by, s.grants[n].person}))
    schedule = s.schedule.without(lambda n: bool(them & {s.schedule[n].owner, s.schedule[n].by}))
    strands = s.strands.without(lambda k: s.strands[k].handle in them)
    bound = s.bound.without(lambda k: k.partition("\n")[0] in them)
    if requests is s.requests and grants is s.grants and schedule is s.schedule and strands is s.strands \
            and bound is s.bound:
        return s
    return replace(s, requests=requests, grants=grants, schedule=schedule, strands=strands, bound=bound)


@BASTION.fact(bastion_c.UNTOLD)
def _untold(s: BastionState, cx: Any, proposal: int) -> bool:
    req = s.requests.get(proposal)
    return req is not None and req.status in rt.FINAL and not req.told


from mika.plugins.bastion import actions as actions  # noqa: E402 — s'enregistrent sur BASTION
from mika.plugins.bastion import cards as cards  # noqa: E402 — s'enregistrent sur BASTION
from mika.plugins.bastion import exchanges as exchanges  # noqa: E402 — s'enregistrent sur BASTION
from mika.plugins.bastion import inspect as inspect  # noqa: E402 — ses vues de la console
from mika.plugins.bastion import inspect_relays as inspect_relays  # noqa: E402 — ses vues des relais
from mika.plugins.bastion import presence as presence  # noqa: E402
from mika.plugins.bastion import prompt as prompt  # noqa: E402 — s'enregistrent sur BASTION
from mika.plugins.bastion import relays as relays  # noqa: E402 — s'enregistrent sur BASTION
from mika.plugins.bastion import rights as rights  # noqa: E402
from mika.plugins.bastion import schedule as schedule  # noqa: E402 — s'enregistre sur BASTION
from mika.plugins.bastion import terminal_tools as terminal_tools  # noqa: E402 — s'enregistrent sur BASTION
from mika.plugins.bastion import tools as tools  # noqa: E402 — s'enregistrent sur BASTION

__all__ = ["BASTION", "BUNDLE", "GRANTS_KEPT", "OWNER", "REQUESTS_KEPT", "STRANDS_KEPT", "BastionParams",
           "BastionState", "Bound", "Daily", "Grant", "Request", "granted", "machine_key", "params", "params_of",
           "strand_key"]
