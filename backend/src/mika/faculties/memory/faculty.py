"""La faculté ``memory`` : sa tranche, ses réducteurs, ses faits ; ses réglages sont dans ``params.py``.

La tranche ne garde que des résumés (point de contrôle, messages pas encore
relus, promesses en cours et ce qu'elle a fait pour les tenir, moments de la
vie des autres à venir ou tout juste passés, situations en cours (et quand la
personne a dit qu'elles étaient finies), dates qui reviennent chaque année (jamais
évincées par l'âge : le fait ``LIFE_EVENTS`` les rend à leur prochaine
occurrence), la dernière
fois que quelque chose de grave a touché chacun) ; les
éléments retenus vivent dans la projection T0 ``memory_items`` et leurs
vecteurs dans l'index (un cache).

Qu'un moment ait été repris ne se déduit plus de ce qu'elle avait sous les
yeux : c'est un jugement enregistré (``moment_followed``, ``life.py``).
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, field, replace
from datetime import datetime, time
from zoneinfo import ZoneInfo

from mika.contracts import agency as agency_c
from mika.contracts import attention as attention_c
from mika.contracts import expression as expression_c
from mika.contracts import identity as identity_c
from mika.contracts import mcp as mcp_c
from mika.contracts import memory as c
from mika.contracts import others as others_c
from mika.contracts import rss as rss_c
from mika.contracts import runtime as rt
from mika.contracts import self_ as self_c
from mika.contracts import social as social_c
from mika.faculties.memory.params import MemoryParams, params
from mika.kernel.builtin import SUBJECT_FORGOTTEN
from mika.kernel.clock import DAY, HOUR, instant, local
from mika.kernel.codec import h64
from mika.kernel.faculty import Faculty
from mika.kernel.state import FrozenDict
from mika.vocab import causes
from mika.vocab.affect import Appraisal, Declared, Emotion, emotion_of, facets_valence, valence
from mika.vocab.episodes import Kind
from mika.vocab.people import is_identifiable, is_known_only
from mika.vocab.privacy import Sensitivity
from mika.vocab.reading import DISTRESS

PENDING_CAP = 500
#: les messages reçus ailleurs (son téléphone, ADR 0120) qui attendent d'être relus, au plus
RELAYED_CAP = 2000
#: les initiatives en cours qui tiennent une promesse (corrélation → promesse), au plus
KEEPING_KEPT = 16
#: les personnes que quelque chose de grave a touchées, retenues au plus (les plus récentes)
HARD_KEPT = 64
#: au plus tant de choses apprises d'un tiers gardées à la fois (``hearsay``, ADR 0362)
HEARSAY_KEPT = 64
#: les effets de ses réponses accompagnant encore un souvenir (ADR 0409)
FEEDBACK_KEPT = 64
#: au plus tant de retours sur elle-même en attente d'être notés (ADR 0391)
RECONSIDERED_KEPT = 8


@dataclass(frozen=True, slots=True)
class Keeping:
    """Ce qu'elle a fait pour tenir une promesse : les essais qui n'ont rien dit, et quand réessayer."""

    attempts: int = 0
    retry_at: int = 0


@dataclass(frozen=True, slots=True)
class Reconsideration:
    """Ce qu'elle pensait d'elle (``item``), revu à la lumière de ce qu'elle a vécu (``self_c.Reconsidered``)."""

    seq: int
    item: int
    text_ref: str
    context: tuple[int, ...]
    about: tuple[str, ...]
    refines: bool
    sensitivity: int
    told_by: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Feedback:
    entry: int
    item: int
    person: str
    reaction: int
    ref: str
    at: int
    scopes: tuple[int, ...]
    moment: int = 0
    requested: bool = False
    trial_shown: int = 0
    aspiration_shared: int = 0
    motivations_shown: tuple[int, ...] = ()
    pace: c.Pace | None = None


@dataclass(frozen=True, slots=True)
class Dialogue:
    """Références par personne (ADR 0444). Ni texte copié, ni rythme, ni crédit d'un essai passé."""

    reviewed: tuple[c.ReactionRef, ...] = ()
    pending: tuple[c.ReactionRef, ...] = ()

    def notes(self) -> tuple[c.ReactionRef, ...]:
        return tuple(sorted((*self.reviewed, *self.pending), key=lambda f: f.reaction))

    def add(self, note: Feedback) -> Dialogue:
        ref = c.ReactionRef(note.item, note.at, note.ref, note.requested, reaction=note.reaction,
                            entry=note.entry, scopes=note.scopes)
        # Avant la prochaine lecture, une précision sur un passage déjà lu peut arriver
        # bien avant les autres échanges de la journée. Garder la dernière sur ce souvenir.
        pending = (*self.pending, ref)
        latest = {f.item: f.reaction for f in sorted(pending, key=lambda f: f.reaction)}
        followups = tuple(latest[f.item] for f in self.reviewed if f.item in latest)
        return replace(self, pending=c.across_time(pending, followups))

    def without(self, gone: set[int]) -> Dialogue:
        return Dialogue(tuple(f for f in self.reviewed if f.item not in gone),
                        tuple(f for f in self.pending if f.item not in gone))


def initiative_scopes(reasons: Collection[str], subject: str | None) -> tuple[int, ...]:
    """Même motif autour du même sujet. Un envoi dû ou une annonce reste indépendant de ces interprétations."""
    if not reasons or (agency_c.OWED | agency_c.INFORMS).intersection(reasons):
        return ()
    motives = set(reasons) - agency_c.CARRIERS - {""}
    # L'envie générale de parler peut soutenir une attention précise sans en devenir le sujet.
    focused = motives.intersection(agency_c.FOCUS)
    return tuple(sorted(h64("initiative", reason, subject or "") for reason in focused or motives))


@dataclass(frozen=True, slots=True)
class MemoryState:
    checkpoint: int = 0
    #: le dernier passage inscrit à la file de reprises (``seq``, 0 : jamais) : la consolidation relit la file
    #: quand il change (une reprise demandée par un opérateur, un passage différé)
    deferred_seq: int = 0
    withdrawal_seq: int = 0
    life_seen: bool = False
    life_refreshed_at: int = 0
    #: messages de personnes pas encore relus (``seq``), les plus récents
    pending: tuple[int, ...] = field(default_factory=tuple)
    #: parmi eux, ceux qui ne lui étaient pas adressés (un salon : on parle entre soi)
    unaddressed: tuple[int, ...] = field(default_factory=tuple)
    last_message_at: int = 0
    items: int = 0
    index_revision: int = 0
    chunks: int = 0
    promises: FrozenDict[int, c.PendingPromise] = field(default_factory=FrozenDict)
    #: tenir une promesse au moment dit : les initiatives en cours (corrélation → (promesse, départ)), les essais,
    #: et les promesses qu'elle vient de tenir en le disant (le règlement suit, par ``memory.promises``)
    keeping: FrozenDict[str, tuple[int, int]] = field(default_factory=FrozenDict)
    tries: FrozenDict[int, Keeping] = field(default_factory=FrozenDict)
    kept: tuple[int, ...] = ()
    #: Promesse → parole en attente du transport. Une panne ne recrée pas une initiative.
    forwarding: FrozenDict[int, int] = field(default_factory=FrozenDict)
    #: les moments de la vie des autres, à venir ou passés depuis peu ; les situations en cours
    events: FrozenDict[int, c.LifeEvent] = field(default_factory=FrozenDict)
    #: le fil de chaque moment qui n'est pas le sien (reporté, redit, revenu : numéro → fil), et le numéro sous
    #: lequel chaque fil est noté maintenant (fil → numéro) (ADR 0079)
    threads: FrozenDict[int, int] = field(default_factory=FrozenDict)
    heads: FrozenDict[int, int] = field(default_factory=FrozenDict)
    #: personne → la dernière fois que quelque chose de grave l'a touchée (un deuil, une rupture…)
    hard: FrozenDict[str, int] = field(default_factory=FrozenDict)
    #: personne → la dernière fois qu'elle a dit aller très mal (des mots de détresse, ADR 0327)
    distress: FrozenDict[str, int] = field(default_factory=FrozenDict)
    #: ce qu'un tiers lui a appris de dur (ADR 0362) : élément → (quand, ses sujets moins ses conteurs, ses conteurs),
    #: les plus récents ; résolu à la lecture (``HEARD_OF``)
    hearsay: FrozenDict[int, tuple[int, tuple[str, ...], tuple[str, ...]]] = field(default_factory=FrozenDict)
    #: les pensées restées fortes à la dernière digestion, dont le souvenir n'est pas encore renforcé (ADR 0388)
    reflections: tuple[int, ...] = ()
    #: Les retours récents, uniquement leurs références. Chaque rappel revérifie son propre droit.
    feedback: tuple[Feedback, ...] = ()
    dialogues: FrozenDict[str, Dialogue] = field(default_factory=FrozenDict)
    #: ce qu'elle a revu d'elle-même et que sa mémoire n'a pas encore noté (``self.reconsidered``, ADR 0391)
    reconsidered: tuple[Reconsideration, ...] = ()
    #: ses mensonges pas encore retenus (le ``seq`` de l'énoncé) : chacun devient un souvenir (``memory.lies``)
    lies: tuple[int, ...] = ()
    sorted_night: str = ""
    #: sa dernière lecture (``seq`` : ``rss.read``, ``mcp.consulted``) et la dernière nuit relue (ADR 0085)
    readings_upto: int = 0
    reread_night: str = ""
    #: ce qu'elle a vu de chacun qui annonce des moments : (tenus, reportés ou annulés) ; et ses attentes par sorte
    #: d'annonce : (combien, somme des carrés des écarts) — ce qu'elle apprend de ce qui arrive (ADR 0086)
    track: FrozenDict[str, tuple[int, int]] = field(default_factory=FrozenDict)
    calibration: FrozenDict[str, tuple[int, float]] = field(default_factory=FrozenDict)
    #: la dernière relecture journalisée (``seq``, instant), et les fenêtres
    #: abandonnées après trop d'échecs (combien, la dernière) : pour l'inspecteur
    consolidated_seq: int = 0
    consolidated_at: int = 0
    given_up: int = 0
    given_up_seq: int = 0
    #: les messages reçus ailleurs qu'on lui montre (``Relayed``, ADR 0120) pas encore relus (``seq``), l'arrivée du
    #: plus ancien d'entre eux et celle du dernier
    relayed: tuple[int, ...] = ()
    relayed_since: int = 0
    relayed_at: int = 0


#: v4 : un moment repris est un jugement enregistré (``moment_followed``), plus « elle l'avait sous les yeux » ;
#: les situations en cours ; tenir une promesse au moment dit.
#: v5 : l'importance d'un moment, ce qui se fête, et ce qui touche gravement quelqu'un (ADR 0052).
#: v6 : une situation en cours prend fin quand la personne dit qu'elle est finie (``situation_ended``).
#: v7 : une date qui revient chaque année (``yearly``) n'est jamais évincée par l'âge, et a son propre plafond.
#: v10 : la file de reprises (``deferred_seq``) ; situations et dates archivées en SQL, la tranche en est le cache.
#: v11 : ses mensonges à retenir (``lies``, ADR 0076).
#: v12 : les fils des moments (``threads``, ``heads``) : reporté, redit, revenu, un moment reste le même (ADR 0079).
#: v16 : comment un moment a tourné (``outcome``), ce qu'elle apprend de qui annonce (``track``) et de ses attentes
#: (``calibration``) (ADR 0086).
#: v17 : l'oubli d'une personne emporte ce qu'elle lui avait promis et ce qui l'a touchée de grave ; un moment déplacé
#: compte à moitié dans ses attentes (``OUTCOME_VALUE``), comme dans la surprise.
#: v18 : les messages reçus ailleurs qui attendent d'être relus (``relayed``, ADR 0120).
#: v20 : ce qu'un tiers lui a appris de dur sur quelqu'un (``hearsay``, ADR 0362).
#: v21 : quand un moment a été noté (``LifeEvent.noted_at``, ADR 0364).
#: v24 : ce qu'elle a revu d'elle-même, à noter (``reconsidered``, ADR 0391).
#: v25 : une promesse datée tenue d'initiative garde sa référence dans l'énoncé (ADR 0405).
#: ``night_merge_similarity``, ``night_max_merges`` : la nuit ne fond plus un souvenir dans un autre (ADR 0386)
#: v27 : date et motif des retours, y compris les renforcements (ADR 0410).
#: v28 : dernier retrait d'une source, pour les reprises et les récits en cours (ADR 0411).
#: v29 : dernière consigne de suivi par occurrence (ADR 0412).
#: v30 : sujet effectivement abordé par l'initiative qui a reçu un retour (ADR 0413).
#: v31 : l'essai effectivement montré lors du choix qui a reçu une réaction (ADR 0414).
#: v32 : aspiration présente au moment du choix (ADR 0417).
#: v33 : versions des motivations lues avant la parole (ADR 0418).
#: v34 : engagements en attente du transport (ADR 0419).
#: v35 : la dernière demande de rythme reste attachée au retour qui la justifie.
#: v36 : les engagements et les mensonges du fil suivi attendent la transmission (ADR 0425).
#: v37 : personnes et sources effectivement présentées lors d’une révision intime.
MEMORY = Faculty("memory", state=MemoryState, init=lambda p: MemoryState(), params=MemoryParams, state_version=39,
                 retired_params=("night_merge_similarity", "night_max_merges"))
MEMORY.declare(*c.ALL)


@MEMORY.reducer(rt.PERCEPTION_RECEIVED)
def _perceived(s: MemoryState, e, cx) -> MemoryState:
    unaddressed = s.unaddressed if e.data.addressed else (*s.unaddressed, e.seq)[-PENDING_CAP:]
    return replace(s, pending=(*s.pending, e.seq)[-PENDING_CAP:], unaddressed=unaddressed, last_message_at=e.at)


@MEMORY.reducer(shapes=[c.Relayed])
def _relayed(s: MemoryState, e, cx) -> MemoryState:
    """Un message reçu ailleurs, que la personne lui montre (ADR 0120) : elle le relira avec sa conversation, une
    fois posée (``memory.relayed``)."""
    if e.seq in s.relayed:
        return s
    since = s.relayed_since if s.relayed else e.at
    return replace(s, relayed=(*s.relayed, e.seq)[-RELAYED_CAP:], relayed_since=since, relayed_at=e.at)


@MEMORY.reducer(c.RELAYED_READ)
def _relayed_read(s: MemoryState, e, cx) -> MemoryState:
    done = set(e.data.seqs)
    left = tuple(q for q in s.relayed if q not in done)
    return replace(s, relayed=left, relayed_since=s.relayed_since if left else 0)


def _marked(table: FrozenDict[str, int], person: str, at: int) -> FrozenDict[str, int]:
    """La table (personne → la dernière fois) avec cette personne notée à cet instant, bornée aux plus récentes."""
    if not is_identifiable(person) or table.get(person, 0) >= at:
        return table
    out = table.set(person, at)
    if len(out) > HARD_KEPT:
        out = FrozenDict(sorted(out.items(), key=lambda kv: (kv[1], kv[0]))[-HARD_KEPT:])
    return out


def _hard(s: MemoryState, person: str, at: int) -> MemoryState:
    """Quelque chose de grave touche cette personne, à cet instant."""
    hard = _marked(s.hard, person, at)
    return s if hard is s.hard else replace(s, hard=hard)


#: au plus tant de mensonges en attente d'être retenus ; la marque de leur souvenir (``call_id`` : ``mensonge:<seq>``)
LIES_KEPT, LIE_MARK = 20, "mensonge"


@MEMORY.reducer(rt.UTTERANCE, reads=[identity_c.PERSON])
def _uttered(s: MemoryState, e, cx) -> MemoryState:
    """Un échange de plus à indexer. Si elle a formulé sa promesse, le canal doit encore confirmer la prise en
    charge de cette parole avant que ``memory.promises`` la règle. Qu'elle ait repris un moment de la vie
    de la personne ne se lit pas ici : c'est un jugement sur ses mots (``life.py``). Quand elle répond, en privé,
    profondément triste pour quelqu'un, ce qu'il lui a confié est grave (« Pixel est parti » : aucun mot ne le
    nomme, sa peine le dit)."""
    d = e.data
    if not d.visible:
        return s
    keeping = s.keeping.get(e.correlation)
    if keeping is not None and c.provenance_of(keeping[0]) in d.provenance:
        s = replace(s, keeping=s.keeping.delete(e.correlation))
        pid = keeping[0]
        if pid in s.promises and pid not in s.kept and pid not in s.forwarding:
            proof = d.annotation(expression_c.ADDRESSED)
            if proof is None and not d.tracked:  # journal antérieur à 0419
                s = replace(s, kept=(*s.kept, pid))
            elif c.promise_of(proof) == pid:
                s = replace(s, forwarding=s.forwarding.set(pid, e.seq))
    if d.target and is_identifiable(d.target) and not d.tracked \
            and d.annotation(expression_c.LIE_ANNOTATION) is not None and e.seq not in s.lies:
        s = replace(s, lies=(*s.lies, e.seq)[-LIES_KEPT:])  # un mensonge : il deviendra un souvenir
    if d.kind == Kind.REPLY and d.target and d.room is None and is_identifiable(d.target):
        declared = Declared.decode(d.annotation(expression_c.EMOTION_ANNOTATION))
        floor = params(cx.params).hard_reply_from
        if declared is not None and any(e_ == Emotion.SAD.value and x >= floor for e_, x in declared.all):
            resolve, _ = identity_c.resolvers(cx.facts.get)
            s = _hard(s, resolve(d.target), e.at)
    return replace(s, last_message_at=e.at, chunks=s.chunks + (1 if d.target and d.reply_to else 0))


@MEMORY.reducer(expression_c.HANDED_OVER, reads=[attention_c.OUTGOING])
def _lie_transmitted(s: MemoryState, e, cx) -> MemoryState:
    seq = e.data.utterance
    msg = cx.facts.get(attention_c.OUTGOING(seq))
    if not msg or not msg.lied or seq >= e.seq or seq in s.lies:
        return s
    return replace(s, lies=(*s.lies, seq)[-LIES_KEPT:])


@MEMORY.reducer(expression_c.HANDED_OVER)
def _accepted(s: MemoryState, e, cx) -> MemoryState:
    pid = c.promise_of(e.data.subject)
    if not pid or pid not in s.promises or s.forwarding.get(pid) != e.data.utterance:
        return s
    return replace(s, forwarding=s.forwarding.delete(pid), kept=(*s.kept, pid))


@MEMORY.reducer(others_c.READ)
def _read_grave(s: MemoryState, e, cx) -> MemoryState:
    """Ce qu'elle a lu de grave dans un message (un deuil, une maladie, une rupture, une perte de travail, des mots
    de détresse) touche la personne qui l'a écrit ; des mots de détresse disent aussi qu'elle va très mal (ADR 0327)."""
    if not e.data.grave:
        return s
    s = _hard(s, e.data.person, e.at)
    if e.data.grave_kind != DISTRESS:
        return s
    distress = _marked(s.distress, e.data.person, e.at)
    return s if distress is s.distress else replace(s, distress=distress)


@MEMORY.reducer(rt.EPISODE_STARTED)
def _started(s: MemoryState, e, cx) -> MemoryState:
    """Une initiative part pour tenir une promesse (son sujet : ``promise:<id>``)."""
    d = e.data
    promise = c.promise_of(d.subject) if d.kind == Kind.INITIATIVE else None
    if promise is None or promise not in s.promises or c.KEEP_PROMISE not in d.reason.split(","):
        return s
    keeping = s.keeping.set(e.correlation, (promise, e.at))
    if len(keeping) > KEEPING_KEPT:  # des épisodes jamais réglés : les identifiants sont chronologiques
        keeping = FrozenDict(sorted(keeping.items())[-KEEPING_KEPT:])
    return replace(s, keeping=keeping)


@MEMORY.reducer(rt.EPISODE_ENDED, reads=[agency_c.RENOUNCED])
def _ended(s: MemoryState, e, cx) -> MemoryState:
    """L'initiative qui devait tenir une promesse finit sans l'avoir dite : un silence choisi, une panne sont un
    essai (réessayer plus tard, pas indéfiniment) ; devancée, interrompue, ou un murmure sans suite (elle s'est
    ravisée), ce n'en est pas un (``agency.tried``)."""
    keeping = s.keeping.get(e.correlation)
    if keeping is None:
        return s
    s = replace(s, keeping=s.keeping.delete(e.correlation))
    promise, started = keeping
    if promise not in s.promises:
        return s
    p = params(cx.params)
    t = s.tries.get(promise) or Keeping()
    renounced = cx.facts.get(agency_c.RENOUNCED(e.data.target)) if e.data.target else 0
    if agency_c.tried(e.data.outcome, started, renounced):
        n = t.attempts + 1
        t = Keeping(n, e.at + p.keep_retry_us * n)
    else:
        t = replace(t, retry_at=e.at + p.keep_retry_us)
    return replace(s, tries=s.tries.set(promise, t))


@MEMORY.reducer(c.MOMENT_GUIDED)
def _guided(s: MemoryState, e, cx) -> MemoryState:
    d = e.data
    ev = s.events.get(d.event) or s.events.get(s.heads.get(d.thread, 0))
    if ev is None:
        return s
    return replace(s, events=s.events.set(ev.id, ev.guided(d)))


@MEMORY.reducer(c.MOMENT_FOLLOWED)
def _followed(s: MemoryState, e, cx) -> MemoryState:
    """Un moment repris en mots, une fois passé : elle lui en a demandé des nouvelles, ou la personne lui en a
    parlé d'elle-même. Redit entre-temps (le même jour), le moment garde le suivi ; déplacé à une autre date, ce
    n'est plus l'occurrence reprise (ADR 0079)."""
    d = e.data
    ev = s.events.get(d.event)
    if ev is None:
        head = s.heads.get(d.thread or thread_of(s, d.event))
        ev = s.events.get(head) if head is not None else None
        if ev is None or (d.occurrence and ev.when != d.occurrence and not ev.yearly):
            return s
    return replace(s, events=s.events.set(ev.id, replace(ev, followed_at=e.at, followed_action=d.action)))


def thread_of(s: MemoryState, item: int) -> int:
    """Le fil d'un moment, d'après l'un de ses numéros."""
    ev = s.events.get(item)
    if ev is not None and ev.thread:
        return ev.thread
    return s.threads.get(item, item)


def moment_thread(s: MemoryState, cx, item: int) -> int:
    return thread_of(s, int(item))


MEMORY.fact(c.MOMENT_THREAD)(moment_thread)


@MEMORY.reducer(c.RESOLVED)
def _moment_resolved(s: MemoryState, e, cx) -> MemoryState:
    """Comment un moment a tourné (ADR 0086) : il le garde ; et elle en apprend — de qui l'avait annoncé (un report,
    une annulation de plus, ou un moment tenu) et de ce qu'elle en attendait (sa calibration). Un moment dont on n'a
    jamais su l'issue n'apprend rien ; un moment déjà tranché ne se retranche pas."""
    d = e.data
    ev = s.events.get(d.event)
    if ev is None and d.thread:
        head = s.heads.get(d.thread)
        ev = s.events.get(head) if head is not None else None
    if ev is not None and ev.outcome:
        return s
    events = s.events.set(ev.id, replace(ev, outcome=d.outcome, resolved_at=e.at)) if ev is not None else s.events
    if d.outcome == c.UNKNOWN:
        return replace(s, events=events)
    track = s.track
    if d.teller:
        kept, missed = track.get(d.teller, (0, 0))
        track = track.set(d.teller, (kept + 1, missed) if d.outcome == c.HAPPENED else (kept, missed + 1))
    calibration = s.calibration
    if d.likelihood is not None and d.nature:
        n, squares = calibration.get(d.nature, (0, 0.0))
        # ce qui est arrivé, comme pour la surprise : déplacé, il aura lieu — à moitié
        happened = c.OUTCOME_VALUE[d.outcome]
        calibration = calibration.set(d.nature, (n + 1, round(squares + (d.likelihood - happened) ** 2, 6)))
    return replace(s, events=events, track=track, calibration=calibration)


@MEMORY.appraisal(c.RESOLVED, reads=[social_c.WEIGHT])
def _moment_resolved_felt(e, cx) -> list[Appraisal] | None:
    """Ce que l'issue d'un moment lui fait (ADR 0086) : surprise quand elle s'écarte de ce qu'elle attendait (pesée
    par ce que le moment compte) ; un espoir déçu attriste, une crainte levée soulage, une attente comblée réjouit
    un peu — davantage quand c'est un moment de sa propriétaire (``social.WEIGHT``). Ne pas savoir ne fait rien."""
    d = e.data
    if d.outcome == c.UNKNOWN:
        return None
    p = params(cx.params)
    out: list[Appraisal] = []
    # le moment de quelqu'un (pas du monde) : ce que vivent les autres suit la contagion du tempérament (ADR 0100)
    rel = bool(d.about)
    if d.surprise >= p.surprise_from:
        out.append(Appraisal(Emotion.SURPRISED, round(min(p.surprise_max, d.surprise), 3), reason=causes.TURNED_OUT,
                             relational=rel))
    counts = max((cx.facts.get(social_c.WEIGHT(person)) for person in d.about), default=1.0)
    weight = round(min(p.disappointment_max, abs(d.valence) * d.importance * counts), 3)
    if weight > 0 and d.valence > 0 and d.outcome in (c.CANCELLED, c.MOVED):
        out.append(Appraisal(Emotion.SAD, weight, reason=causes.LET_DOWN, relational=rel))
    elif weight > 0 and d.valence < 0 and d.outcome == c.CANCELLED:
        out.append(Appraisal(Emotion.RELIEVED, weight, reason=causes.FEAR_LIFTED, relational=rel))
    elif weight > 0 and d.valence > 0 and d.outcome == c.HAPPENED:
        out.append(Appraisal(Emotion.HAPPY, round(weight / 2, 3), reason=causes.AWAITED, relational=rel))
    return out or None


@MEMORY.reducer(c.SITUATION_ENDED)
def _situation_ended(s: MemoryState, e, cx) -> MemoryState:
    """Une situation qui durait est finie, de la bouche de la personne (« on a fini le déménagement », « on a dû
    l'endormir ») : elle reste notée, mais n'est plus « en ce moment ». La première fin dite compte."""
    ev = s.events.get(e.data.event)
    if ev is None or not ev.ongoing or ev.ended_at:
        return s
    return replace(s, events=s.events.set(ev.id, replace(ev, ended_at=e.at)))


@MEMORY.reducer(c.EXTRACTION_DEFERRED)
def _deferred(s: MemoryState, e, cx) -> MemoryState:
    return replace(s, deferred_seq=e.seq)


@MEMORY.reducer(c.CONSOLIDATED)
def _consolidated(s: MemoryState, e, cx) -> MemoryState:
    upto = max(s.checkpoint, e.data.upto)
    s = replace(s, checkpoint=upto, pending=tuple(q for q in s.pending if q > upto),
                unaddressed=tuple(q for q in s.unaddressed if q > upto), consolidated_seq=e.seq, consolidated_at=e.at)
    return replace(s, given_up=s.given_up + 1, given_up_seq=e.seq) if e.data.failed else s


@MEMORY.reducer(c.EVENT_NOTED)
def _noted(s: MemoryState, e, cx) -> MemoryState:
    """Un moment de la vie de quelqu'un : gardé tant qu'il est à venir ou passé
    depuis peu ; une situation en cours jusqu'à sa fin explicite ; une date qui
    revient chaque année, toujours. Le même
    moment renoté à la même date (la personne l'a dit elle-même après un tiers)
    reste repris s'il l'était ; une date qui change repart de zéro. Une
    situation finie, renotée, reste finie."""
    d = e.data
    p = params(cx.params)
    old = s.events.get(d.replaces) if d.replaces is not None else None
    followed = old.followed_at if old is not None and old.when == d.when else 0
    ended = old.ended_at if old is not None and old.ongoing and d.ongoing else 0
    events = s.events.delete(d.replaces) if d.replaces is not None else s.events
    # le fil : celui de ce qu'il remplace (reporté, redit) ou de la situation qu'il rouvre ; sinon le sien
    origin = d.replaces if d.replaces is not None else d.recurs
    thread = thread_of(s, origin) if origin is not None else e.seq
    events = events.set(e.seq, c.life_event_of(e.seq, d, followed_at=followed, ended_at=ended, thread=thread,
                                               noted_at=e.at, previous=old))
    if d.recurs is not None:
        events = events.delete(d.recurs)  # la situation finie laisse la place à celle qui recommence
    threads = s.threads.set(e.seq, thread) if thread != e.seq else s.threads
    s = replace(s, threads=_newest(threads, THREADS_KEPT), heads=_newest(s.heads.set(thread, e.seq), THREADS_KEPT))
    for i in [ev.id for ev in events.values() if not cached(ev, e.at, p)]:
        events = events.delete(i)
    return replace(s, items=s.items + 1, life_seen=True, events=life_cache(events))


def cached(ev: c.LifeEvent, at: int, p: MemoryParams) -> bool:
    """Ce que la tranche garde d'un moment à l'instant ``at`` : une date qui revient chaque année, toujours ; une
    situation en cours, ou finie depuis moins de ``event_recent_days`` ; un moment à venir, ou passé depuis moins que
    ça (une période, à sa fin — ADR 0084). Le reste vit dans l'archive : la relecture de sa vie ne l'y remet pas, ou
    chaque nouveau moment noté l'en chasserait, et chaque message le ferait revenir dans le journal."""
    if ev.yearly:
        return True
    keep_until = at - round(p.event_recent_days * DAY)
    if ev.ongoing:
        return not ev.ended_at or ev.ended_at >= keep_until
    return ev.ends >= keep_until


# L'archive SQL conserve tout ; cette tranche est seulement la mémoire de travail.
LIFE_CACHE_CAP = 2048
#: les fils retenus au plus (les plus récents) : un moment plus ancien est son propre fil, ou l'archive le dit
THREADS_KEPT = 4096


def _newest(table: FrozenDict[int, int], cap: int) -> FrozenDict[int, int]:
    if len(table) <= cap:
        return table
    return FrozenDict(sorted(table.items(), key=lambda kv: (kv[1], kv[0]))[-cap:])


def life_cache(events: FrozenDict[int, c.LifeEvent], keep: frozenset[int] = frozenset()) -> FrozenDict[int, c.LifeEvent]:
    if len(events) <= LIFE_CACHE_CAP:
        return events
    return FrozenDict(sorted(events.items(), key=lambda pair: (pair[0] in keep, pair[0]))[-LIFE_CACHE_CAP:])


@MEMORY.reducer(c.UNSEALED)
def _unsealed(s: MemoryState, e, cx) -> MemoryState:
    """Des secrets que personne n'avait demandés sont levés (ADR 0385) : les moments de la tranche aussi."""
    opened = {i: replace(ev, secret=False) for i in e.data.items if (ev := s.events.get(i)) is not None and ev.secret}
    return replace(s, events=FrozenDict({**s.events, **opened})) if opened else s


@MEMORY.reducer(identity_c.EXPIRED)
def _expired(s: MemoryState, e, cx) -> MemoryState:
    person = e.data.person
    return replace(s, dialogues=s.dialogues.delete(person)) if person in s.dialogues else s


@MEMORY.reducer(SUBJECT_FORGOTTEN)
def _forget_life(s: MemoryState, e, cx) -> MemoryState:
    """Oublier quelqu'un : ses moments, ce qu'elle a appris de ses annonces — et ce qu'elle lui
    devait (une promesse dont le texte s'efface ne se tient plus d'elle-même), ce qui l'a touché de grave, et ce
    qu'elle a appris de dur par lui ou sur lui (ADR 0362)."""
    person = e.data.subject
    gone = {i for i, pr in s.promises.items() if pr.to == person}
    return replace(s, withdrawal_seq=e.seq, feedback=tuple(f for f in s.feedback if f.person != person),
                   dialogues=s.dialogues.delete(person) if person in s.dialogues else s.dialogues,
                   reconsidered=tuple(r for r in s.reconsidered if person not in r.about),
                   events=FrozenDict((i, item) for i, item in s.events.items()
                                        if person not in (*item.about, *item.told_by)),
                   track=s.track.delete(person) if person in s.track else s.track,
                   promises=FrozenDict((i, pr) for i, pr in s.promises.items() if i not in gone),
                   tries=FrozenDict((i, t) for i, t in s.tries.items() if i not in gone),
                   kept=tuple(k for k in s.kept if k not in gone),
                   forwarding=FrozenDict((i, n) for i, n in s.forwarding.items() if i not in gone),
                   keeping=FrozenDict((k, v) for k, v in s.keeping.items() if v[0] not in gone),
                   hard=s.hard.delete(person) if person in s.hard else s.hard,
                   distress=s.distress.delete(person) if person in s.distress else s.distress,
                   hearsay=FrozenDict((i, h) for i, h in s.hearsay.items() if person not in (*h[1], *h[2])))


@MEMORY.reducer(c.LIFE_RECALLED)
def _life_recalled(s: MemoryState, e, cx) -> MemoryState:
    events = s.events
    for item in e.data.items:
        events = events.delete(item.id).set(item.id, item)
        if item.thread and item.thread != item.id:
            s = replace(s, threads=s.threads.set(item.id, item.thread), heads=s.heads.set(item.thread, item.id))
    return replace(s, events=life_cache(events, frozenset(item.id for item in e.data.items)), life_refreshed_at=e.at if e.data.daily else s.life_refreshed_at)


@MEMORY.reducer(c.REMEMBERED, c.REINFORCED)
def _feedback(s: MemoryState, e, cx) -> MemoryState:
    d = e.data
    if isinstance(d, c.Remembered) and (not d.lived or d.lie or d.constraints or d.internal_only):
        return s
    if (not d.lesson or not d.lesson.ref or not d.exchange or d.secret or d.pieces
            or d.sensitivity is None or d.sensitivity >= Sensitivity.CONFIDENCE
            or len(d.about) != 1 or d.about != d.told_by or d.about != d.heard_by or not is_identifiable(d.about[0])):
        return s
    action, reaction = d.exchange
    dialogue = s.dialogues.get(d.about[0], Dialogue())
    if (not 0 < action < reaction < e.seq or not set(d.exchange) <= set(d.sources)
            or any(f.reaction == reaction for f in s.feedback) or any(f.reaction == reaction for f in dialogue.notes())):
        return s
    item = d.item if isinstance(d, c.Reinforced) else e.seq
    # Une question demandée peut avoir été posée au titre d'une promesse. Son effet peut éclairer un
    # suivi ultérieur, sans jamais soumettre l'engagement lui-même à ce rapprochement.
    moments = [ev for ev in s.events.values() if ev.followed_action == action and not ev.secret
               and ev.told_by == ev.about == d.about and ev.sensitivity < Sensitivity.CONFIDENCE]
    moment = moments[0] if len(moments) == 1 else None
    scopes = d.scopes
    requested = bool(moment and 0 < moment.guidance_source < action and not moment.wait_for_news)
    if moment and not scopes and requested:
        scopes = initiative_scopes((others_c.FOLLOW_UP,), f"{c.MOMENT_SUBJECT}{moment.key}")
    pace = d.pace
    # Une relance libre peut avoir bifurqué. Le rythme porte sur la parole, indépendamment du sujet.
    if pace and (not 0 < d.reaction_at <= e.at or not 0 < pace.duration_us <= 28 * DAY
                 or not -1 <= pace.shift <= 1 or (pace.pause and pace.shift > 0)):
        pace = None
    prior = s.feedback
    if pace:
        # La réaction, jamais l'ordre des reprises. Une révision même neutre retire l'effet précédent.
        # Une pause temporaire suspend le rythme de fond. Sa fin ne renouvelle pas la durée de ce dernier.
        previous = [f for f in prior if f.person == d.about[0] and f.pace]
        if any(f.reaction > reaction and (not f.pace.pause or pace.pause) for f in previous):
            pace = None
        else:
            superseded = {f.reaction for f in previous if f.reaction < reaction and (not pace.pause or f.pace.pause)}
            prior = tuple(replace(f, pace=None) if f.reaction in superseded else f for f in prior)
    note = Feedback(e.seq, item, d.about[0], reaction, d.lesson.ref, d.reaction_at or e.at, scopes,
                    moment.id if moment else 0, requested, d.trial_shown if 0 < d.trial_shown < action else 0,
                    d.aspiration_shared if 0 < d.aspiration_shared < action else 0,
                    d.motivations_shown if len(d.motivations_shown) == len(set(d.motivations_shown)) <= 2
                    and all(0 < i < action for i in d.motivations_shown) else (), pace)
    # Une reprise tardive conserve la place de l'expérience, même après un redémarrage.
    notes = sorted((*prior, note), key=lambda f: f.reaction)
    return replace(s, feedback=tuple(notes[-FEEDBACK_KEPT:]),
                   dialogues=s.dialogues.set(note.person, dialogue.add(note)))


@MEMORY.reducer(social_c.HISTORY_REVISED)
def _reviewed(s: MemoryState, e, cx) -> MemoryState:
    """Le dernier passage garde tous ses appuis jusqu'à la lecture suivante, même les non cités."""
    d = e.data
    dialogue = s.dialogues.get(d.person)
    if dialogue is None:
        return s
    sources = set(d.readings)
    # Les passages cités passent d'abord pour les reprises. notes() rend l'ordre du dialogue.
    seen = (f for f in dialogue.notes() if (f.item, f.reaction) in sources)
    reviewed = tuple(sorted(seen, key=lambda f: f.reaction not in d.citations))
    pending = tuple(f for f in dialogue.pending if f.entry > d.through)
    if not reviewed and not pending:
        return replace(s, dialogues=s.dialogues.delete(d.person))
    return replace(s, dialogues=s.dialogues.set(d.person, Dialogue(reviewed, pending)))


@MEMORY.reducer(*c.WITHDRAWING)
def _withdrawn(s: MemoryState, e, cx) -> MemoryState:
    gone = {w.item for w in c.withdrawals(e.type.name, e.data, e.seq)}
    if not gone:
        return s
    dialogues = s.dialogues
    for person, dialogue in s.dialogues.items():
        if any(f.item in gone for f in (*dialogue.reviewed, *dialogue.pending)):
            rest = dialogue.without(gone)
            dialogues = dialogues.set(person, rest) if rest.reviewed or rest.pending else dialogues.delete(person)
    return replace(s, withdrawal_seq=e.seq, dialogues=dialogues, feedback=tuple(f for f in s.feedback if f.item not in gone),
                   reconsidered=tuple(r for r in s.reconsidered if gone.isdisjoint(r.context)))


@MEMORY.reducer(c.REMEMBERED, c.BELIEVED)
def _retained(s: MemoryState, e, cx) -> MemoryState:
    """Un élément retenu de plus. Un souvenir ou une croyance marquant et douloureux pour la personne (un deuil vécu
    avec quelqu'un, un proche à l'hôpital) dit aussi que quelque chose de grave touche les personnes qu'il
    concerne, quel que soit qui l'a dit (ADR 0362). Son avis sur quelqu'un ne dit rien de tel : ce n'est pas ce que
    vit la personne (ADR 0361). Ce qu'un tiers lui apprend de dur, même sans être marquant, est gardé à part
    (``hearsay``) : une envie de prendre de ses nouvelles, chez ``others``."""
    d = e.data
    lies = tuple(seq for seq in s.lies if d.call_id != f"{LIE_MARK}:{seq}")
    s = replace(s, items=s.items + 1, lies=lies)
    p = params(cx.params)
    subjects = c.hearsay_subjects(d, at=e.at, importance=p.hearsay_importance, below=p.hearsay_below,
                                  recent_us=round(p.hearsay_days * DAY))
    if subjects:
        # ce qu'un tiers lui en a appris (ADR 0362) : qui c'est se résout à la lecture, pas ici
        hearsay = s.hearsay.set(e.seq, (e.at, subjects, tuple(d.told_by)))
        if len(hearsay) > HEARSAY_KEPT:  # les numéros d'élément sont chronologiques
            hearsay = FrozenDict(sorted(hearsay.items())[-HEARSAY_KEPT:])
        s = replace(s, hearsay=hearsay)
    if d.importance >= p.landmark_importance and getattr(d, "origin", None) not in c.OWN:
        # ce que la personne en ressent d'abord (« son père est à l'hôpital » : elle est inquiète), sinon, pour un
        # souvenir, ce qu'elle-même a ressenti en le vivant (ADR 0083)
        mine = emotion_of(d.emotion) if e.type.name == c.REMEMBERED.name else None
        weight = facets_valence(d.felt) if d.felt else (valence(mine) if mine is not None else 0.0)
        if weight < 0:
            for person in d.about:
                s = _hard(s, person, e.at)
    return s


@MEMORY.reducer(*c.WITHDRAWING)
def _hearsay_withdrawn(s: MemoryState, e, cx) -> MemoryState:
    """Ce qu'un tiers lui a appris s'en va avec l'élément qui le disait : remplacé, démenti, contesté, fini ; joint à
    un autre, il le suit. Devenu secret ou délicat, il reste : rien n'en est dit (ADR 0362)."""
    if not s.hearsay:
        return s
    hearsay = s.hearsay
    for w in c.withdrawals(e.type.name, e.data, e.seq):
        mark = hearsay.get(w.item)
        if mark is None or w.reason in c.PRIVATE_REASONS:
            continue
        hearsay = hearsay.delete(w.item)
        if w.reason == c.JOINED_TO and w.by is not None and w.by not in hearsay:
            hearsay = hearsay.set(w.by, mark)
    return s if hearsay is s.hearsay else replace(s, hearsay=hearsay)


@MEMORY.reducer(c.REINFORCED, c.NIGHT_SORTED, c.PROMISE_RESOLVED, c.SITUATION_ENDED, c.ATTESTED, c.JOINED,
                c.RETRACTED)
def _index_changed(s: MemoryState, e, cx) -> MemoryState:
    """Un élément a changé de statut ou de texte : l'index des vecteurs se remet à jour (un élément démenti par
    l'opératrice en sort, ADR 0230)."""
    return replace(s, index_revision=e.seq)


@MEMORY.reducer(attention_c.DIGESTED)
def _digested(s: MemoryState, e, cx) -> MemoryState:
    """Ce qui est resté fort toute la journée, repensé la nuit, renforce le souvenir d'où ça vient (ADR 0388). Celles de
    la nuit d'avant qui n'ont mené à aucun souvenir s'en vont."""
    return replace(s, reflections=tuple(i.thought for i in e.data.items if i.reflective))


@MEMORY.reducer(c.REINFORCED)
def _rethought(s: MemoryState, e, cx) -> MemoryState:
    """Ces pensées-là ont renforcé leur souvenir."""
    if not e.data.thoughts:
        return s
    return replace(s, reflections=tuple(t for t in s.reflections if t not in e.data.thoughts))


@MEMORY.reducer(self_c.RECONSIDERED)
def _reconsidered(s: MemoryState, e, cx) -> MemoryState:
    """Elle est revenue sur ce qu'elle pensait d'elle : sa mémoire doit le noter (``memory.reconsider``)."""
    d = e.data
    # Une révision antérieure sans contexte vérifiable ne peut pas ressusciter pendant le rejeu.
    if (not d.text.ref or not d.told_by or not d.secret or not set(d.told_by) <= set(d.about)
            or not d.because or not {d.item, *d.because} <= set(d.context)):
        return s
    new = Reconsideration(e.seq, d.item, d.text.ref, d.context, d.about, d.refines, d.sensitivity, d.told_by)
    return replace(s, reconsidered=(*s.reconsidered, new)[-RECONSIDERED_KEPT:])


@MEMORY.reducer(c.BELIEVED)
def _reconsideration_noted(s: MemoryState, e, cx) -> MemoryState:
    if e.data.reconsiders is None:
        return s
    return replace(s, reconsidered=tuple(r for r in s.reconsidered if r.seq != e.data.reconsiders))


@MEMORY.reducer(c.NIGHT_SORTED)
def _sorted(s: MemoryState, e, cx) -> MemoryState:
    return replace(s, sorted_night=e.data.night)


@MEMORY.reducer(rss_c.READ, mcp_c.CONSULTED)
def _read(s: MemoryState, e, cx) -> MemoryState:
    """Elle a lu quelque chose : la nuit le relira (ADR 0085)."""
    return replace(s, readings_upto=max(s.readings_upto, e.seq))


@MEMORY.reducer(c.REREAD)
def _reread(s: MemoryState, e, cx) -> MemoryState:
    return replace(s, reread_night=e.data.night)


@MEMORY.reducer(c.PROMISE_NOTICED)
def _promised(s: MemoryState, e, cx) -> MemoryState:
    """Une promesse sans échéance (le journal d'avant l'horizon des promesses
    vagues) reçoit celle d'une promesse vague : rien n'est dû pour toujours."""
    due, implicit = e.data.due, e.data.implicit_due
    if due is None:
        due, implicit = e.at + round(params(cx.params).promise_horizon_days * DAY), True
    promise = c.PendingPromise(e.seq, e.data.to, due, e.at, implicit, all_day=e.data.all_day and not implicit,
                               work=e.data.work, text_ref=e.data.text.ref or "", sensitivity=e.data.sensitivity,
                               conditional=e.data.conditional)
    return replace(s, items=s.items + 1, promises=s.promises.set(e.seq, promise))


@MEMORY.reducer(c.PROMISE_RESOLVED)
def _resolved(s: MemoryState, e, cx) -> MemoryState:
    promise = e.data.promise
    return replace(s, promises=s.promises.delete(promise), tries=s.tries.delete(promise),
                   forwarding=s.forwarding.delete(promise), kept=tuple(k for k in s.kept if k != promise))


def by_motive[T: (Feedback, c.ReactionRef)](notes: tuple[T, ...], reasons: Collection[str],
                                               subject: str | None) -> tuple[T, ...]:
    scopes = set(initiative_scopes(reasons, subject))
    matched = tuple(f for f in notes if not scopes.isdisjoint(f.scopes))
    if not matched or any(reason in agency_c.FOCUS for reason in reasons):
        return matched
    # Avant 0411, l'envie de bavarder pouvait être inscrite à côté de la véritable intention.
    focused = set(initiative_scopes(agency_c.FOR_THEM, subject))
    return tuple(f for f in matched if focused.isdisjoint(f.scopes))


def trial_proofs(trial: self_c.TrialRef, notes: tuple[Feedback, ...]) -> tuple[Feedback, ...]:
    """Les notes sont de la plus récente à la plus ancienne. Une seule preuve par souvenir."""
    ids = {i for i, _ in trial.observations}
    latest = {f.item: f for f in reversed(notes) if f.item in ids}
    if len(ids) != 2 or len(trial.observations) != 2 or latest.keys() != ids or not all(
            trial.matches(f.item, f.at, f.reaction) for f in latest.values()):
        return ()
    return tuple(latest.values())


@MEMORY.fact(c.TRIED, reads=[self_c.TRIAL_FOR])
def _tried(s: MemoryState, cx, query: tuple[str, tuple[str, ...], str | None]) -> tuple[int, ...]:
    """Essais encore étayés pour ce motif précis. Le choix et les droits restent à self."""
    person, reasons, subject = query
    if not s.feedback:
        return ()
    if key := c.moment_of(subject):
        ev = next((v for v in s.events.values() if v.key == key), None)
        if not ev or ev.guidance_source or not c.can_raise(ev, person):
            return ()
    notes = tuple(f for f in reversed(s.feedback) if f.person == person)
    return tuple(t.id for t in cx.facts.get(self_c.TRIAL_FOR(person))
                 if any(not f.requested for f in by_motive(trial_proofs(t, notes), reasons, subject)))


@MEMORY.fact(c.PACE_FOR, reads=[identity_c.PERSON, identity_c.IDENTITY, identity_c.DISCLOSURE])
def _pace(s: MemoryState, cx, target: str) -> c.PaceRef | None:
    """Le dernier retour explicite sur le rythme, borné à la personne et à la durée du retour."""
    if not s.feedback or not is_identifiable(target):
        return None
    person = cx.facts.get(identity_c.PERSON(target))
    note = next((f for f in reversed(s.feedback) if f.person == person and f.pace
                 and f.at <= cx.now < f.at + f.pace.duration_us), None)
    if not note or not note.pace:
        return None
    channel = cx.facts.get(identity_c.IDENTITY(target)).channel
    rights = cx.facts.get(identity_c.DISCLOSURE((target, channel, False)))
    if not rights.own_file or rights.level < Sensitivity.PERSONAL:
        return None
    return c.PaceRef(note.reaction, note.at, note.pace)


@MEMORY.fact(c.HISTORY_PENDING)
def _history_pending(s: MemoryState, cx) -> tuple[str, ...]:
    return tuple(sorted(who for who, link in s.dialogues.items() if link.pending
                        and (link.reviewed or len(link.pending) > 1)))


@MEMORY.fact(c.HISTORY_INPUTS)
def _history_inputs(s: MemoryState, cx, person: str) -> tuple[c.ReactionRef, ...]:
    link = s.dialogues.get(person)
    return link.notes() if link else ()


@MEMORY.fact(c.FEEDBACK_TO)
def _feedback_to(s: MemoryState, cx, person: str) -> tuple[c.ReactionRef, ...]:
    return tuple(c.ReactionRef(f.item, f.at, f.ref, f.requested, f.trial_shown, f.reaction, f.entry,
                               f.aspiration_shared, f.motivations_shown)
                 for f in s.feedback if f.person == person)


@MEMORY.fact(c.CHECKPOINT)
def _checkpoint(s: MemoryState, cx) -> int:
    return s.checkpoint


@MEMORY.fact(c.WITHDRAWAL_SEQ)
def _withdrawal_seq(s: MemoryState, cx) -> int:
    return s.withdrawal_seq


@MEMORY.fact(c.DEFERRED_SEQ)
def _deferred_seq(s: MemoryState, cx) -> int:
    return s.deferred_seq


def _speaks_for(cx, key: str, person: str) -> bool:
    """Une clé notée alors (une adresse, ``name:…``) désigne cette personne maintenant : une adresse reliée depuis à
    quelqu'un, un nom qu'un opérateur a relié à une personne parlent pour elle (ADR 0035, 0048)."""
    resolve, _ = identity_c.resolvers(cx.facts.get)
    return key == person or resolve(key) == person


@MEMORY.fact(c.PROMISES_TO, reads=[identity_c.PERSON])
def _promises_to(s: MemoryState, cx, person: str) -> tuple[c.PendingPromise, ...]:
    return tuple(p for p in s.promises.values() if _speaks_for(cx, p.to, person))


def day_of(t: int, tz: ZoneInfo) -> int:
    """Minuit (heure locale) du jour de cet instant."""
    return instant(datetime.combine(local(t, tz).date(), time(0, 0), tzinfo=tz))


def occurrence(ev: c.LifeEvent, now: int, tz: ZoneInfo, p: MemoryParams) -> c.LifeEvent:
    """Ce moment tel qu'il se présente à ``now`` : lui-même — sauf une date qui revient chaque année, passée depuis
    plus de ``event_recent_days`` : alors sa prochaine occurrence, le même jour à la même heure (un 29 février, le 28
    les autres années), jamais avant celle qui a été notée. L'avoir repris l'an dernier, ce n'est pas l'avoir repris
    cette année : ``followed_at`` d'avant le début de cette occurrence-là repart de zéro."""
    keep = round(p.event_recent_days * DAY)
    if not ev.yearly or now <= ev.when + keep:
        return ev
    first = local(ev.when, tz)
    for year in range(local(now, tz).year - 1, local(now, tz).year + 2):
        try:
            moment = first.replace(year=year)
        except ValueError:  # un 29 février, une année qui n'en a pas
            moment = first.replace(year=year, day=28)
        at = instant(moment)
        if at > ev.when and now <= at + keep:
            return replace(ev, when=at, followed_at=ev.followed_at if ev.followed_at >= day_of(at, tz) else 0,
                           wait_for_news=False, guidance_source=0, followed_action=0)
    return ev


def events_at(s: MemoryState, now: int, tz: ZoneInfo, p: MemoryParams) -> list[c.LifeEvent]:
    """Les moments notés, tels qu'ils se présentent à ``now`` (une date qui revient chaque année : sa prochaine
    occurrence)."""
    return [occurrence(ev, now, tz, p) for ev in s.events.values()]


@MEMORY.fact(c.LIFE_EVENTS, reads=[identity_c.PERSON])
def _life_events(s: MemoryState, cx, person: str) -> tuple[c.LifeEvent, ...]:
    p = params(cx.params)
    events = (occurrence(ev, cx.now, cx.tz, p) for ev in s.events.values()
              if any(_speaks_for(cx, k, person) for k in ev.about))
    return tuple(sorted(events, key=lambda ev: (ev.when, ev.id)))


@MEMORY.fact(c.AHEAD)
def _ahead(s: MemoryState, cx) -> tuple[c.LifeEvent, ...]:
    """Ce qu'elle voit venir (ADR 0084) : les moments du monde et ceux qu'elle vivra à travers quelqu'un, pas finis,
    jusqu'à la fin de leur jour (ou de leur période)."""
    p = params(cx.params)
    ahead = [ev for ev in events_at(s, cx.now, cx.tz, p)
             if (ev.scope == c.WORLD or ev.shared) and not ev.ended_at and not ev.yearly and over(ev) >= cx.now
             and ev.outcome not in (c.CANCELLED, c.MOVED)]
    return tuple(sorted(ahead, key=lambda ev: (ev.when, ev.id)))


@MEMORY.fact(c.UPCOMING)
def _upcoming(s: MemoryState, cx) -> tuple[c.LifeEvent, ...]:
    """Ce qui approche (ADR 0086) : tout moment daté, pas encore tranché, qui commence d'ici ``upcoming_days`` ou se
    déroule — de quelqu'un, du monde, partagé."""
    p = params(cx.params)
    horizon = cx.now + round(p.upcoming_days * DAY)
    near = [ev for ev in s.events.values() if not ev.ongoing and not ev.ended_at and not ev.outcome
            and not ev.yearly and ev.when <= horizon and over(ev) >= cx.now]
    return tuple(sorted(near, key=lambda ev: (ev.when, ev.id)))


@MEMORY.fact(c.TO_CHECK)
def _to_check(s: MemoryState, cx) -> tuple[c.LifeEvent, ...]:
    """Ce qu'elle voudrait vérifier (ADR 0086) : un moment du monde passé depuis moins de ``check_days``, dont elle
    ne sait pas comment il a tourné, et qui lui tient à cœur — important, ou attendu avec un sentiment."""
    p = params(cx.params)
    since = cx.now - round(p.check_days * DAY)
    due = [ev for ev in s.events.values() if ev.scope == c.WORLD and not ev.outcome and not ev.yearly
           and since <= over(ev) < cx.now and (ev.importance >= p.check_importance or ev.empathy)]
    return tuple(sorted(due, key=lambda ev: (-ev.importance, -ev.when, ev.id)))


def over(ev: c.LifeEvent) -> int:
    """Quand un moment est passé : la fin de sa période ; la fin de son jour (minuit, pour un jour noté à 18 h) ; son
    heure, quand elle est dite."""
    if ev.vague:
        return ev.ends
    return ev.when + 6 * HOUR if ev.all_day else ev.when


def hard_since(s: MemoryState, keys: Collection[str], now: int, p: MemoryParams, *,
               table: FrozenDict[str, int] | None = None) -> int:
    """Quand quelque chose de grave a touché cette personne (l'une des clés qui la désignent), s'il y a moins de
    ``hard_days`` ; 0 sinon. ``table`` : une autre table que ``hard`` (``distress``), sur la même durée."""
    marks = s.hard if table is None else table
    at = max((marks.get(k, 0) for k in keys), default=0)
    return at if at and 0 <= now - at <= round(p.hard_days * DAY) else 0


def heavy_day(s: MemoryState, cx, person: str, p: MemoryParams) -> int:
    """Le début de la journée, quand c'est aujourd'hui que revient une date lourde de cette personne (la date d'un
    deuil) qu'elle lui a confiée elle-même ; 0 sinon. La date qu'un tiers en a dite ne revient pas chaque année
    comme un jour difficile pour elle (ce qu'un tiers lui apprend de grave, sur le moment, compte : ADR 0362)."""
    today = day_of(cx.now, cx.tz)
    for ev in s.events.values():
        if not ev.yearly or not ev.told_by or not any(_speaks_for(cx, k, person) for k in ev.about) \
                or not all(_speaks_for(cx, t, person) for t in ev.told_by):
            continue
        this_year = occurrence(ev, cx.now, cx.tz, p)
        if c.heavy_date(this_year) and day_of(this_year.when, cx.tz) == today:
            return today
    return 0


@MEMORY.fact(c.HARD_TIMES, reads=[identity_c.PERSON])
def _hard_times(s: MemoryState, cx, person: str) -> int:
    p = params(cx.params)
    return max(hard_since(s, [k for k in s.hard if _speaks_for(cx, k, person)], cx.now, p),
               heavy_day(s, cx, person, p))


@MEMORY.fact(c.HEARD_OF, reads=[identity_c.PERSON])
def _heard_of(s: MemoryState, cx) -> tuple[c.HeardOf, ...]:
    """Ce que des tiers lui ont appris de dur ces derniers jours, par personne qui lui parle, résolu maintenant :
    un élément qui ne concerne qu'une seule d'entre elles une fois ses conteurs écartés, dont aucun conteur n'est
    elle (ADR 0362)."""
    if not s.hearsay:
        return ()
    span = round(params(cx.params).hearsay_days * DAY)
    resolve, _ = identity_c.resolvers(cx.facts.get)
    marks: dict[str, list[tuple[int, tuple[str, ...]]]] = {}
    for _item, (at, subjects, tellers) in sorted(s.hearsay.items()):
        if not 0 <= cx.now - at <= span:
            continue
        told = {resolve(t) for t in tellers}
        people = {resolve(k) for k in subjects}
        if told & people:
            continue  # un conteur est dans l'histoire : c'est la sienne, pas un on-dit
        speaking = {x for x in people if is_identifiable(x) and not is_known_only(x)}
        if len(speaking) == 1:
            marks.setdefault(next(iter(speaking)), []).append((at, tellers))
    return tuple(c.HeardOf(person, tuple(sorted(m))) for person, m in sorted(marks.items()))


@MEMORY.fact(c.DISTRESSED, reads=[identity_c.PERSON])
def _distressed(s: MemoryState, cx, person: str) -> int:
    return hard_since(s, [k for k in s.distress if _speaks_for(cx, k, person)], cx.now, params(cx.params),
                      table=s.distress)
