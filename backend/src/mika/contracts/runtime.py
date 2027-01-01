"""Contrat du runtime : perceptions, épisodes, effets externes."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from mika.kernel.clock import DAY, MINUTE
from mika.kernel.codec import canonical_json
from mika.kernel.events import Content, Draft, Payload, VoiceProvenance, event_type
from mika.kernel.facts import FactFamily, FactKey
from mika.kernel.guards import Guard
from mika.kernel.language import either
from mika.vocab.access import CARD, can_approve
from mika.vocab.episodes import is_work_target
from mika.vocab.phrasebook import phrase

OWNER = "runtime"
#: dans les arguments d'un effet proposé (ADR 0064) : l'adresse de la personne qui en décide **dans le chat** (une
#: carte d'accord, à elle seule), et l'instant (µs) au-delà duquel la carte ne vaut plus
DECIDER = "_decider"
EXPIRES = "_expires"
NAMESPACES = ("perception", "episode", "effect", "runtime")


class AttachmentMeta(Payload):
    name: str
    kind: str
    mime: str = ""
    extracted: bool = False
    error: str | None = None
    #: la clé de ses octets, gardés (``contracts.attachments``, ADR 0106) ; ``None`` : pas gardée (rien pour la
    #: garder, ou un message d'avant)
    file: str | None = None


class PerceptionReceived(Payload):
    handle: str
    channel: str
    text: Content
    room: str | None = None
    authenticated: bool = False
    public: bool = False
    reply_ref: str | None = None
    client_msg_id: str | None = None
    display_name: str = ""
    attachments: tuple[AttachmentMeta, ...] = ()
    #: Adressé à elle ? Dans un salon, elle entend tout mais ne répond qu'à ce
    #: qui lui parle (son nom, une réponse à son message) ; en privé, toujours.
    addressed: bool = True
    #: Avec des pièces jointes : combien de caractères, au début de ``text``, la personne a tapés — la suite est
    #: ce que ses fichiers lui ont donné à percevoir (pour le prompt, jamais pour la bulle qu'elle relit).
    #: ``None`` : rien à séparer (pas de pièce jointe, ou un journal plus ancien, qui garde son affichage).
    typed_chars: int | None = None
    #: la façon de répondre qu'elle demande (``vocab.episodes.MODES`` : ``pro``, ADR 0116) ; ``""`` : la conversation
    #: ordinaire — et dans un journal plus ancien. Le transport ne la pose que pour une opératrice.
    mode: str = ""
    #: le fil de travail où le message est écrit (ADR 0164) : un identifiant opaque choisi par le client, propre à
    #: l'adresse ; ``None`` : son fil avec elle. Un fil de travail est un tour à lui (``TURN``) et a son historique.
    #: Le transport ne le pose qu'avec le mode pro.
    strand: str | None = None
    #: le terminal d'où le message est écrit, dans un fil de travail (ADR 0343) : le numéro de la session que le
    #: panneau du terminal porte ; 0 : d'ailleurs (le Chat, le téléphone). Un numéro opaque pour le runtime : son
    #: propriétaire le vérifie au moment d'agir, jamais sur la foi du client.
    terminal: int = 0


#: Les gestes qu'un écran peut lui faire sur son avatar (ADR 0369) : ``pet``, la main qui caresse sa tête.
PET = "pet"
GESTURES = frozenset({PET})
#: la plus longue durée qu'un geste dit (s) : au-delà, c'est la même caresse, longue
GESTURE_MAX_S = 600.0
#: le déclencheur d'une réponse à un geste, suivi de son ``seq`` (``gesture:812``)
GESTURE_TRIGGER = "gesture:"


class Gesture(Payload):
    """Un geste de la personne sur son avatar, que son écran a vu et lui dit quand il finit (ADR 0369) : lequel
    (``GESTURES``) et combien de temps. Pas un message : le fil ne le montre pas, et rien de ce qui lit un message ne
    le lit ; elle le relit dans son fil, à sa place, et il peut ouvrir une réponse sans message."""

    handle: str
    channel: str
    gesture: str
    seconds: float


#: la durée d'un geste, en mots, par palier (s)
_GESTURE_SHORT_S, _GESTURE_LONG_S = 3.0, 10.0


def gesture_line(gesture: str, seconds: float) -> str:
    """Ce qu'elle lit d'un geste, à sa place dans son fil, et quand il ouvre une réponse (ADR 0369) : ce qu'a fait la
    main de la personne, et combien de temps, en mots."""
    if seconds < _GESTURE_SHORT_S:
        length = phrase("transcript.thread.gesture.short")
    elif seconds < _GESTURE_LONG_S:
        length = phrase("transcript.thread.gesture.some")
    else:
        length = phrase("transcript.thread.gesture.long")
    # un seul geste pour l'instant (``GESTURES``, que l'adaptateur vérifie) : un geste de plus aura sa phrase, à côté
    # de celle-ci
    return phrase("transcript.thread.gesture.pet", length=length)


class EpisodeStarted(Payload):
    kind: str
    target: str | None = None
    trigger: str = ""
    reason: str = ""
    reply_to: int | None = None
    #: ce sur quoi porte l'épisode quand ce n'est pas sa cible (``goal:12`` pour
    #: un rappel adressé à quelqu'un) : son propriétaire le reconnaît
    subject: str | None = None
    #: le ``seq`` exact de l'événement ``kernel.selected`` qui a choisi cet épisode (une initiative, un pas) ;
    #: ``None`` pour ce que personne n'a choisi (une réponse) — et dans un journal plus ancien
    selected: int | None = None
    #: Sources qui ont changé le choix du sujet, y compris une réserve sur l'autre possibilité.
    choice_sources: tuple[tuple[int, int], ...] = ()


class ToolOutcome(Payload):
    name: str
    ok: bool


class FocusChange(Payload):
    """Références déjà admises que la voix a choisi de garder en tête ou de laisser aller."""

    basis: int
    linger: tuple[tuple[str, ...], ...] = ()
    release: tuple[tuple[str, ...], ...] = ()


class Utterance(Payload):
    kind: str
    text: Content
    voice: VoiceProvenance
    #: Une parole suivie attend la confirmation du transport. Faux pour les anciens journaux.
    tracked: bool = False
    target: str | None = None
    channel: str | None = None
    room: str | None = None
    reply_to: int | None = None
    visible: bool = True
    annotations: tuple[tuple[str, str], ...] = ()
    tools: tuple[ToolOutcome, ...] = ()
    sections: tuple[str, ...] = ()
    #: ce que le prompt lui montrait (souvenirs, contenus) : ``"memory:12"``…
    provenance: tuple[str, ...] = ()
    #: les messages que cet énoncé règle : tout le tour de la personne (ses messages encore sans réponse, de la
    #: même adresse et du même salon, jusqu'à ``reply_to`` compris — une rafale reçoit une seule réponse qui les
    #: a tous lus). Vide dans un journal plus ancien : l'énoncé ne réglait alors que ``reply_to``.
    answers: tuple[int, ...] = ()
    #: ce qui part avec ce message : des références opaques que ses outils ont posées (``ToolResult.attach`` — un
    #: fichier préparé pour la personne). Le runtime et le transport les portent sans savoir ce qu'elles désignent ;
    #: leur propriétaire les reconnaît (un fichier « est parti » avec ce message).
    attachments: tuple[str, ...] = ()
    #: les personnes que le texte peut nommer quand ``target`` n'en désigne aucune (un murmure qui pense à
    #: celle à qui elle va écrire) : l'oubli l'atteint. Vide dans un journal plus ancien.
    about: tuple[str, ...] = ()
    #: le mode dans lequel elle a répondu (``pro``, ADR 0116) ; ``""`` : la conversation ordinaire
    mode: str = ""
    #: le fil de travail où elle répond (``PerceptionReceived.strand``, ADR 0164) ; ``None`` : son fil avec la personne
    strand: str | None = None
    #: ce que vaut ce qu'elle a lu pour l'écrire (ADR 0128), le plus haut de ses outils et de son prompt : ce qu'on
    #: en tire ne se dit jamais en dessous de ``floor`` ; ``unkept`` : rien ne s'en garde (ni l'échange, ni ce qu'on
    #: en tirerait). Zéro et faux dans un journal plus ancien.
    floor: int = 0
    unkept: bool = False
    focus: FocusChange | None = None

    def annotation(self, key: str) -> str | None:
        for k, v in self.annotations:
            if k == key:
                return v
        return None


class EpisodeEnded(Payload):
    kind: str
    outcome: str
    #: L'autrice a explicitement choisi de ne réexaminer ce sujet qu'avec un élément nouveau.
    wait_for_change: bool = False
    target: str | None = None
    reply_to: int | None = None
    detail: str = ""
    guard: str | None = None
    changed: tuple[str, ...] = ()
    #: les messages que cette fin laisse sans réponse, pour de bon (elle a choisi de se taire, la réponse a
    #: échoué, les tentatives sont épuisées, il est trop tard) : une intention de la fin, pas un état
    #: recalculé. ``None`` dans un journal plus ancien : la règle d'alors (issue × tentatives) s'y applique.
    #: Le transport l'apprend par la file de sortie (``ports.delivery`` : ``reply_abstained`` si elle s'est
    #: tue, ``reply_failed`` sinon, pour le dernier message du tour).
    unanswered: tuple[int, ...] | None = None

    #: Seulement lors d’un silence explicite, sous la même garde que la parole.
    focus: FocusChange | None = None

    def leaves_unanswered(self, seq: int) -> bool:
        """Cette fin laisse-t-elle le message ``seq`` sans réponse pour de bon ? Dans un journal plus ancien
        (``unanswered`` absent) : si elle y répondait (``reply_to``) et l'a réglé sans parole — elle s'est tue, la
        réponse a échoué ou a pris trop longtemps."""
        if self.unanswered is not None:
            return seq in self.unanswered
        return self.reply_to == seq and self.outcome in ("abstained", "failed", "timeout")


class ProcessFailed(Payload):
    process: str
    error: str


class EffectProposed(Payload):
    capability: str
    owner: str
    args_json: str
    summary: Content
    approval: bool = True
    context: str = ""
    #: les personnes que le résumé peut citer (l'oubli l'atteint)
    about: tuple[str, ...] = ()


class EffectResolved(Payload):
    """Un accord ou un refus. La note de qui décide est un texte gardé à part : l'oubli l'atteint par les
    personnes de la proposition (``about``)."""

    proposal: int
    approved: bool
    note: Content | None = None
    by: str = ""
    #: recopiés de la proposition : l'exécuteur n'a pas à relire le journal
    capability: str = ""
    owner: str = ""
    args_json: str = "{}"
    context: str = ""
    #: les personnes de la proposition (``EffectProposed.about``), que la note peut citer
    about: tuple[str, ...] = ()
    #: avant la version 2, la note était gardée en clair (journal ancien)
    legacy_note: str = ""

    def said(self) -> str:
        """La note relue au journal : son texte, « (oublié) » une fois oubliée, en clair pour un journal ancien."""
        if self.note is None:
            return self.legacy_note
        return self.note.text if self.note.text is not None else either("(oublié)", "(forgotten)")


def _resolved_v1(raw: dict[str, Any]) -> dict[str, Any]:
    """v1 → v2 : la note passe en clair dans le champ d'héritage ; rien d'autre ne change."""
    raw = dict(raw)
    raw["legacy_note"] = str(raw.pop("note", "") or "")
    return raw


class EffectExecuted(Payload):
    proposal: int
    ok: bool
    result: str = ""


class Operated(Payload):
    """Une action d'opérateur passée par la console (l'audit) : laquelle, par qui,
    sur quel objet, ce qu'elle a écrit. Aucun contenu : l'oubli n'a rien à y chercher."""

    action: str
    by: str
    subject_kind: str = ""
    subject: str = ""
    seqs: tuple[int, ...] = ()
    #: ``done`` | ``refused`` | ``superseded`` | ``failed``
    outcome: str = "done"


PERCEPTION_RECEIVED = event_type(
    "perception.received", OWNER, PerceptionReceived, public=True, content=("text",), subjects=("handle",)
)
PERCEPTION_GESTURE = event_type("perception.gesture", OWNER, Gesture, public=True, subjects=("handle",))
EPISODE_STARTED = event_type("episode.started", OWNER, EpisodeStarted, public=True)
UTTERANCE = event_type(
    "episode.utterance", OWNER, Utterance, public=True, content=("text",), subjects=("target", "about"),
    authored=True
)
EPISODE_ENDED = event_type("episode.ended", OWNER, EpisodeEnded, public=True)
PROCESS_FAILED = event_type("runtime.process_failed", OWNER, ProcessFailed, public=True)
EFFECT_PROPOSED = event_type("effect.proposed", OWNER, EffectProposed, public=True, content=("summary",),
                             subjects=("about",))
EFFECT_RESOLVED = event_type("effect.resolved", OWNER, EffectResolved, version=2, public=True,
                             upcasters={1: _resolved_v1}, content=("note",), subjects=("about",))
EFFECT_EXECUTED = event_type("effect.executed", OWNER, EffectExecuted, public=True)

OPERATED = event_type("runtime.operated", OWNER, Operated, public=True)
ALL = (
    PERCEPTION_RECEIVED, PERCEPTION_GESTURE, EPISODE_STARTED, UTTERANCE, EPISODE_ENDED, PROCESS_FAILED,
    EFFECT_PROPOSED, EFFECT_RESOLVED, EFFECT_EXECUTED, OPERATED,
)

#: Les messages (``seq``) qui attendent encore leur réponse.
AWAITING = FactKey("runtime.awaiting", type=tuple, doc="perceptions sans réponse encore réglée")
#: Le tour en cours d'une adresse en un lieu, ``TURN((adresse, salon, fil))`` (salon ``None`` en privé ; fil de
#: travail ``None`` hors du mode pro, ADR 0164) : ses messages encore sans réponse, du plus ancien au plus récent.
#: Une réponse règle le tour entier ; un nouveau message du même tour supplante la réponse en train de s'écrire
#: (elle sera recomposée en le lisant) — un message d'un autre fil de travail, non.
TURN = FactFamily("runtime.turn", arg=tuple, type=tuple,
                  doc="les messages sans réponse d'un moyen de communication en un lieu (moyen de communication, "
                      "salon, fil de travail)")



@dataclass(frozen=True, slots=True)
class PendingEffectView:
    """Un effet externe qui attend l'accord d'un opérateur."""

    proposal: int
    capability: str
    owner: str
    context: str
    summary_ref: str
    at: int


#: Les effets proposés qui attendent un accord, du plus ancien au plus récent.
PENDING_EFFECTS = FactKey("runtime.pending_effects", type=tuple)

# ── L'appel sur accord et son échéance (ADR 0211) ─────────────────────────
# La part pure de ce que ``mcp`` et ``forge`` proposent, et du refus au nom du délai qu'ils partagent avec ``teams``.
# Ce qui agit (proposer, attendre la décision, émettre) reste à chacun : un contrat n'agit pas.

#: une carte d'accord dans la conversation vaut tant ; un accord de l'opérateur, tant
CARD_TTL = 10 * MINUTE
OPERATOR_TTL = DAY
#: en mode pro, l'attente d'une carte dans la boucle (ADR 0165) dure son délai, plus de quoi laisser passer le refus au
#: nom du délai
EXPIRY_GRACE_S = 60.0
#: qui signe un refus faute d'accord à temps
EXPIRER = "délai"
#: l'état d'une demande d'appel (une réponse Teams a les siens, ceux d'un brouillon : ADR 0211)
WAITING, APPROVED, REFUSED, EXPIRED, ANSWERED, FAILED = "attend", "acceptée", "refusée", "expirée", "rendue", "ratée"
FINAL = frozenset({REFUSED, EXPIRED, ANSWERED, FAILED})


def approval_route(episode: Any, audience: Any, level: str) -> tuple[str, bool]:
    """Où va un appel sur accord : à qui le dire, et si une carte le lui demande dans la conversation — à la personne
    en face (``carte``), ou à sa propriétaire quand c'est elle en face (``toi``). Sinon, l'opérateur décide ; au
    travail, la cible est un but ou un projet, pas une personne : rien à lui dire."""
    target = (episode.target if episode is not None else None) or ""
    target = "" if is_work_target(target) else target
    return target, bool(target) and can_approve(audience) and (level == CARD or bool(audience.owner))


def call_digest(args: Mapping[str, Any], pinned: Iterable[str]) -> str:
    """L'empreinte de ce qui partirait : ``pinned`` (ce qui fait l'appel, à chaque propriétaire le sien) et qui décide.
    C'est elle que la carte (ou l'opérateur) approuve : un argument changé n'est pas le même accord."""
    return hashlib.sha256(canonical_json({k: args.get(k) for k in (*pinned, DECIDER)}).encode()).hexdigest()[:32]


def call_request(call: Mapping[str, Any], pinned: Iterable[str], *, request: str, target: str, in_chat: bool,
                 now: int) -> dict[str, Any]:
    """Les arguments d'un appel proposé : ``call`` (ce qui est propre à son propriétaire), à qui le dire, qui en décide,
    jusqu'à quand, et l'empreinte de ce qui est montré (``_apercu``, ``runtime.decisions``)."""
    payload: dict[str, Any] = {
        **call, "request": request, "target": target, "approval": "conversation" if in_chat else "operateur",
        EXPIRES: now + (CARD_TTL if in_chat else OPERATOR_TTL)}
    if in_chat:
        payload[DECIDER] = target
    payload["_apercu"] = call_digest(payload, pinned)
    return payload


def proposal_args(args_json: str) -> dict[str, Any]:
    """Les arguments d'une proposition (``EffectProposed.args_json``), lus une fois pour tous ses lecteurs : ``{}``
    si le texte est vide, illisible ou n'est pas un objet JSON. Un réducteur qui les lit doit être total (ADR 0001) :
    une charge mal formée ne le fait jamais lever, elle se lit comme une proposition sans arguments."""
    try:
        data = json.loads(args_json or "{}")
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def arg_int(args: Mapping[str, Any], key: str) -> int:
    """Un argument entier (un brouillon, une échéance en µs) : 0 si la clé manque ou ne se lit pas en entier (``"abc"``,
    une liste, ``Infinity``). Totale pour la même raison que :func:`proposal_args`."""
    try:
        return int(args.get(key) or 0)
    except (TypeError, ValueError, OverflowError):
        return 0


def still_pending(proposal: int) -> Guard:
    """Le refus au nom du délai ne vaut que si personne n'a décidé entre-temps."""
    return Guard("encore en attente", reads=(PENDING_EFFECTS,),
                 predicate=lambda view, n=proposal: any(p.proposal == n for p in view.get(PENDING_EFFECTS)))


def expiry_draft(note: str, *, proposal: int, capability: str, owner: str, args_json: str, context: str,
                 about: tuple[str, ...] = ()) -> Draft[EffectResolved]:
    """Le refus au nom du délai, à émettre sous ``still_pending``. ``note`` : ce qu'on en lira (``approvals.no_answer``,
    une phrase de sa voix) ; une décision par proposition, celle-ci comme une autre (sa clé d'unicité)."""
    return EFFECT_RESOLVED.draft(proposal=proposal, approved=False, by=EXPIRER, note=Content.of(note),
                                 capability=capability, owner=owner, args_json=args_json, context=context,
                                 about=about, dedupe_key=f"décision:{proposal}")
