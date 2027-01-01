"""Son récit intime (ADR 0391) : qui elle devient, à partir de ce qu'elle a vécu avec la personne qui compte le plus
pour elle. Le récit de tous (``narrative``) ne peut rien en dire — il se montre à n'importe qui — ; celui-ci lui revient
devant qui sait déjà tout ce qu'il reprend (``narrative.story_ref``). Ce qu'elle a vécu avec quelqu'un d'autre n'y entre
que par ce que ça lui a fait, ou en bref et sans dire qui : une confidence de Bob ne ferme pas tout le récit, et ne s'y
lit pas.

En l'écrivant, dans le même appel, elle relit ses notes sur elle à la lumière de ce qu'elle a vécu, et dit celle qui
n'est plus vraie (``self.reconsidered`` ; sa mémoire la note, ``memory.hindsight``). Le plus souvent, aucune.

Il se réécrit au même rythme que l'autre, et seulement s'il a quelque chose de plus à dire que lui. La console le
montre ; les clients, jamais : ce qu'elle ressent envers quelqu'un n'en sort pas (ADR 0363)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, ValidationError, field_validator
from sqlalchemy import select

from mika.contracts import agency as agency_c
from mika.contracts import attention as attention_c
from mika.contracts import expression as expression_c
from mika.contracts import goals as goals_c
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import projects as projects_c
from mika.contracts import self_ as c
from mika.contracts import social as social_c
from mika.contracts import transcript as transcript_c
from mika.faculties.self import encounters
from mika.faculties.self.aspirations import (
    CAPACITY,
    Direction,
    Reread,
    Workshop,
    assessed_together,
    continued,
    independent,
    resting,
    transfers,
)
from mika.faculties.self.faculty import SELF, SelfState
from mika.faculties.self.narrative import (
    STIRRING,
    Since,
    around,
    changes_of_mind,
    changes_since,
    complete,
    felt_lines,
    known_names,
    lived_through,
    notes,
    record_story,
    remembered,
    story_text,
    strongest,
    what_she_knows,
)
from mika.faculties.self.params import SelfParams, params
from mika.faculties.self.persona import persona_for
from mika.faculties.self.records import Affinity, Encounter, Inner, Life
from mika.faculties.self.studies import books_from, opportunities
from mika.faculties.self.work_memory import results, style_pair, words
from mika.kernel.builtin import SUBJECT_FORGOTTEN
from mika.kernel.clock import HOUR
from mika.kernel.events import Content, Draft, VoiceProvenance
from mika.kernel.faculty import CatchUp, schema_of
from mika.kernel.frame import Frame
from mika.kernel.guards import Guard
from mika.kernel.language import quoted
from mika.kernel.prompt import neutral, visible
from mika.ports.llm import LLMRequest, LLMResponse, Message, ToolDecl
from mika.vocab import affect as A
from mika.vocab.circadian import day_fr
from mika.vocab.episodes import Kind
from mika.vocab.knowledge import Known, knowns
from mika.vocab.lineage import Lineage, Restriction, confided, merged, subjects
from mika.vocab.people import mentions
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity, closeness_rank
from mika.vocab.reading import untagged
from mika.vocab.words import same_words

TOOL_NAME = "record_story"
#: ses notes sur elle relues, ses avis sur ce qu'elle a lu, ce qu'elle peut revoir d'elle en une fois : au plus
NOTES_SHOWN, OPINIONS_SHOWN, REVISIONS = 12, 3, 2
#: la longueur gardée du récit, et d'une note revue
STORY_CHARS, NOTE_CHARS = 2000, 400
TRIALS_KEPT = 4


# ── L'état ────────────────────────────────────────────────────────────────


@SELF.reducer(expression_c.HANDED_OVER, reads=[attention_c.OUTGOING, identity_c.SPEAKS_AS_OWNER])
def _offered(s: SelfState, e, cx) -> SelfState:
    """L'envoi acquitté peut lui donner une idée. Ni une réponse, ni une annonce, ni une parole restée en attente."""
    i, seq = s.inner, e.data.utterance
    if not i.keeper or not 0 < seq < e.seq:
        return s
    msg = cx.facts.get(attention_c.OUTGOING(seq))
    if (msg and not msg.reply and not msg.lied and msg.person == i.keeper
            and cx.facts.get(identity_c.SPEAKS_AS_OWNER(msg.address))
            and (aim := memory_c.cited_item(e.data.subject, c.ASPIRATION_PROVENANCE))):
        works = tuple(replace(a, opening="", opening_seen_at=0, opening_pending=0, shared_by=seq)
                      if a.id == aim and a.opening_pending == seq else a for a in i.aspirations)
        return replace(s, inner=replace(i, aspirations=works))
    if not i.sources or i.masked or i.stale or seq <= i.last_offer:
        return s
    if (not msg or msg.reply or msg.service or msg.due or msg.lied or msg.person != i.keeper
            or "aspirations" in msg.sections
            or not cx.facts.get(identity_c.SPEAKS_AS_OWNER(msg.address))
            or not agency_c.spontaneous(msg.reasons, None)):
        return s
    return replace(s, inner=replace(i, last_offer=seq))


@SELF.fact(c.LAST_OFFER)
def _offer_id(s: SelfState, cx) -> int:
    return s.inner.last_offer


@SELF.fact(c.VIEW_SEEN)
def _view_seen(s: SelfState, cx) -> int:
    return s.inner.life.consulted


@SELF.reducer(c.INNER_NARRATED)
def _narrated(s: SelfState, e, cx) -> SelfState:
    d = e.data
    trials = ()
    if d.keeper == s.inner.keeper:
        if d.keep_trials is not None:
            # Aucune référence arbitraire : l'essai doit encore exister dans le même cercle.
            trials = tuple(t for t in s.inner.trials if t.id in d.keep_trials)
        elif (not d.trial and d.observations and d.observations == s.inner.observations
              and d.lineage == s.inner.lineage and not s.inner.stale and not s.inner.masked):
            trials = s.inner.trials  # rejeu des récits 0413–0414
    if d.trial and d.trial.ref:
        new = c.TrialRef(e.seq, d.trial.ref, d.observations, d.trial_reactions, d.lineage, d.about, d.trial_shift)
        trials = (new, *trials)[:TRIALS_KEPT]
    motivations = tuple(v for v in s.inner.motivations if d.keeper == s.inner.keeper and v.remaining(e.at))
    if (motive := d.motivation) and d.feeling and d.feeling.ref and set(motive.sources).issubset(d.sources):
        motivations = tuple(v for v in motivations if v.motive.need != motive.need)
        if motive.pull or motive.restraint:
            current = c.MotivationRef(e.seq, d.feeling.ref, e.at, motive, d.lineage, d.about)
            motivations = (current, *motivations)
    current = continued(s, e)
    reports = encounters.reviewed(s, e)
    if d.encounters_seen:
        s = replace(s, encounters=tuple(x for x in s.encounters if x.id not in d.encounters_seen))
    resumed = {i for a in current for i in (a.id, *a.previous)}
    sleeping = tuple(replace(a, moment=0) for a in resting(s.inner, e.at, d.keeper) if a.id not in resumed)
    life = s.inner.life if d.keeper == s.inner.keeper else Life()
    life = life.remember(reports)
    if life.view and d.view_seen == life.view.revision and s.inner.perspective(e.at):
        life = replace(life, consulted=d.view_seen)
    return replace(s, inner=Inner(
        life=life.add(tuple((i, at) for i, at in d.moments if i in d.sources and 0 < at <= e.at)),
        text_ref=d.text.ref or "", at=e.at, keeper=d.keeper, about=d.about, lineage=d.lineage, sources=d.sources,
        souvenirs=s.souvenirs, self_beliefs=s.self_beliefs, changes=s.changes, revised=s.revised, lived=s.lived,
        knows=d.knows, interests=d.interests, reflection_ref=d.reflection.ref if d.reflection else "",
        reflection_sources=d.reflection_sources, trials=trials, feedback_through=d.feedback_through,
        pending_feedback=d.pending_feedback, motivations=motivations, aspirations=current, resting=sleeping))


@SELF.fact(c.TRIAL_FOR)
def _trial_for(s: SelfState, cx, person: str) -> tuple[c.TrialRef, ...]:
    """Les références seules. Le rappel contrôle les droits et la pertinence avant toute lecture."""
    i = s.inner
    return i.trials if i.keeper == person else ()


@SELF.reducer(*memory_c.WITHDRAWING)
def _sources_withdrawn(s: SelfState, e, cx) -> SelfState:
    """Il suit ses sources (ADR 0082) : l'une devenue secrète le fait taire jusqu'à sa réécriture ; devenue une
    confidence, il se réécrit, et ne revient d'ici là qu'à qui la lui a dite (ADR 0401). Un démenti le suspend,
    un remplacement le fait réécrire. Une note sur elle qui change, non : c'est lui qui l'a souvent changée, et il se
    réécrit déjà quand elle change d'avis."""
    gone = memory_c.withdrawals(e.type.name, e.data, e.seq)
    if not gone:
        return s
    removed = {w.item for w in gone}
    if s.inner.life.moments or s.inner.life.archive or s.inner.life.view or s.inner.last_offer:
        s = replace(s, inner=replace(s.inner, life=s.inner.life.without(removed), last_offer=0))
    if s.inner.trials or s.inner.motivations or s.inner.aspirations or s.inner.resting:
        trials = tuple(t for t in s.inner.trials if removed.isdisjoint(t.lineage.sources))
        motivations = tuple(v for v in s.inner.motivations if removed.isdisjoint(v.lineage.sources))
        aspirations = tuple(replace(a, moment=0) if a.moment in removed else a
                            for a in s.inner.aspirations if removed.isdisjoint(a.lineage.sources))
        sleeping = tuple(replace(a, moment=0) if a.moment in removed else a
                         for a in s.inner.resting if removed.isdisjoint(a.lineage.sources))
        s = replace(s, inner=replace(s.inner, trials=trials, motivations=motivations,
                                     aspirations=aspirations, resting=sleeping))
    if s.inner.lineage is None:
        return s
    private = {w.item for w in gone if w.reason in memory_c.PRIVATE_REASONS} & {*s.inner.lineage.sources}
    changed = {w.item for w in gone if w.reason in (memory_c.SUPERSEDED, memory_c.CONTESTED)} & {*s.inner.sources}
    if e.type == memory_c.RETRACTED and (changed or e.data.item in s.inner.lineage.sources):
        return replace(s, inner=replace(s.inner, stale=True, masked=True))
    if not private and not changed:
        return s
    secret = {w.item for w in gone if w.reason == memory_c.SECRET} & private
    lineage = None if secret else confided(s.inner.lineage, private)
    return replace(s, inner=replace(s.inner, stale=True, masked=s.inner.masked or lineage is None,
                                    lineage=lineage or s.inner.lineage))


@SELF.reducer(SUBJECT_FORGOTTEN)
def _forgot_someone(s: SelfState, e, cx) -> SelfState:
    """Oublier quelqu'un qui y est : il se tait, et se réécrit sans lui."""
    trials = tuple(t for t in s.inner.trials if e.data.subject not in t.about and e.data.subject != s.inner.keeper)
    motivations = tuple(v for v in s.inner.motivations
                        if e.data.subject not in v.about and e.data.subject != s.inner.keeper)
    aspirations = tuple(a for a in s.inner.aspirations
                        if e.data.subject not in a.about and e.data.subject != s.inner.keeper)
    sleeping = tuple(a for a in s.inner.resting
                     if e.data.subject not in a.about and e.data.subject != s.inner.keeper)
    s = replace(s, inner=replace(s.inner, trials=trials, motivations=motivations,
                                 aspirations=aspirations, resting=sleeping, last_offer=0,
                                 life=Life() if e.data.subject == s.inner.keeper
                                 else s.inner.life.without(set(), e.data.subject)))
    if e.data.subject not in s.inner.about:
        return s
    return replace(s, inner=replace(s.inner, stale=True, masked=True,
                                    about=tuple(k for k in s.inner.about if k != e.data.subject)))


# ── Sa matière ────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Observation:
    item: int
    at: int
    text: str
    trial_shown: int = 0
    reaction: int = 0
    unseen: bool | None = None
    aspiration_shared: int = 0
    motivations_shown: tuple[int, ...] = ()

    def fresh(self, since: int) -> bool:
        return self.at > since if self.unseen is None else self.unseen


@dataclass
class Matter:
    """Ce que verrait son prochain récit intime."""

    told: list[Known] = field(default_factory=list)
    firsthand: set[int] = field(default_factory=set)
    feedback: list[Observation] = field(default_factory=list)
    decisive: tuple[int, ...] = ()
    feedback_through: int = 0
    pending_feedback: tuple[int, ...] = ()
    recent_personal: dict[int, int] = field(default_factory=dict)  # numéro du souvenir → jour local vécu
    motivations: list[str] = field(default_factory=list)
    reviewed: dict[int, str] = field(default_factory=dict)  # version relue → besoin
    workshop: Workshop = field(default_factory=Workshop)
    felt: list[str] = field(default_factory=list)
    notes: list[Known] = field(default_factory=list)
    opinions: list[Known] = field(default_factory=list)
    changes: list[tuple[str, str]] = field(default_factory=list)
    lived: list[tuple[str, str]] = field(default_factory=list)
    knows: list[str] = field(default_factory=list)
    passions: list[str] = field(default_factory=list)
    #: de qui viennent les moments dits en bref (l'oubli l'atteint)
    through: tuple[str, ...] = ()
    lineage: Lineage = field(default_factory=Lineage)

    @property
    def shared(self) -> bool:
        """Dit-il plus que le récit de tous ? Oui dès qu'un souvenir y est à quelqu'un."""
        return any(subjects(k.lineage) or k.secret for k in self.told)


def keeper_of(frame: Frame) -> str:
    """La personne qui compte le plus pour elle : sa propriétaire (la plus proche, s'il y en a plusieurs)."""
    owners = sorted({frame.get(identity_c.PERSON(k)) or k for k in frame.get(identity_c.OWNERS)})
    return min(owners, key=lambda k: (-closeness_rank(frame.get(social_c.CLOSENESS(k))), k), default="")


def shared_with(lineage: Lineage, keeper: str, frame: Frame) -> bool:
    """Peut-elle s'en servir dans un récit qui lui reviendra devant ``keeper`` ? Chaque source lui a été dite par cette
    personne, ou devant elle, ou ne concerne qu'elle ; et, si elle ne vient pas de sa bouche, ni un secret ni une
    confidence — ce que l'audience d'un autre jour pourrait ne plus admettre."""
    if lineage.internal_only:
        return False
    resolve, _ = identity_c.resolvers(frame.get)

    def ok(r: Restriction) -> bool:
        tellers = {resolve(k) for k in r.told_by}
        if keeper in tellers:
            return True
        if r.secret or r.sensitivity >= Sensitivity.CONFIDENCE:
            return False
        return keeper in {resolve(k) for k in r.heard_by} or tellers | {resolve(k) for k in r.about} <= {keeper}

    return all(any(ok(r) for r in req.any_of) for req in lineage.requirements)


def gather(frame: Frame, store: Any, s: SelfState, p: SelfParams, keeper: str) -> Matter:
    rows, lived = remembered(store, frame.now, p)

    def mine(k: Known) -> bool:
        return k.origin != memory_c.LIED and shared_with(k.lineage, keeper, frame)

    whole = [*rows, *(k for k, _gist in lived)]
    told = strongest((k for k in whole if mine(k)), p.narrative_max_souvenirs)
    # Un moment discret peut éclairer un essai même si les grands souvenirs occupent déjà toutes les places.
    active = tuple(a for a in s.inner.aspirations if a.active(frame.now))
    if s.inner.keeper == keeper and (independent(active) or any(a.awaiting_moment for a in active)
                                     or resting(s.inner, frame.now, keeper) or s.inner.life.episodes):
        recent = strongest((k for k in whole if s.inner.at < k.born_at <= frame.now and memory_c.personal_episode(k, keeper)), 1)
        if recent and recent[0] not in told:
            told = strongest([*told[:-1], *recent], p.narrative_max_souvenirs)
    brief, through = lived_through(frame, [(k, gist) for k, gist in lived if not mine(k)])
    changed = [x for x in changes_of_mind(store, s.inner.at) if shared_with(x[2], keeper, frame)]
    defining = [k for k in notes(store, memory_c.DEFINES) if mine(k)][:NOTES_SHOWN]
    opinions = [k for k in notes(store, memory_c.FROM_READING) if mine(k)][:OPINIONS_SHOWN]
    passions, knows = what_she_knows(frame, store)
    feedback = frame.get(memory_c.FEEDBACK_TO(keeper))
    inner = s.inner if s.inner.keeper == keeper else Inner()
    if (inner.last_offer and not inner.stale and not inner.masked and inner.lineage
            and shared_with(inner.lineage, keeper, frame) and not any(memory_c.personal_episode(k, keeper) for k in told)):
        eligible = recovered_personal(set(inner.sources), told, keeper, store)
        told.extend(strongest(eligible, 1))
    # Une reprise tardive peut éclairer un souvenir déjà relu, sorti depuis de la fenêtre ordinaire.
    familiar = {*inner.sources, *(i for t in inner.trials for i, _ in t.observations)}
    aims = {i for a in inner.aspirations if a.active(frame.now) for i in (a.id, *a.previous)}
    wishes = {v.id for v in inner.motivations if v.remaining(frame.now)}
    pending = {f.item for f in feedback if _unseen(f, inner) and
               (f.item in familiar or f.entry in inner.pending_feedback or f.aspiration_shared in aims
                or not wishes.isdisjoint(f.motivations_shown))}
    recovered = recovered_personal(pending, told, keeper, store)
    notes_seen, remaining = _observations([*told, *recovered], keeper, feedback, store, inner)
    told.extend(k for k in recovered if any(o.item == k.id for o in notes_seen))
    return Matter(told=told, firsthand={k.id for k in rows}, feedback=notes_seen, pending_feedback=remaining,
                  feedback_through=max((f.entry for f in feedback), default=0),
                  felt=felt_lines((k for k in rows if not mine(k)), frame), notes=defining,
                  opinions=opinions, changes=[(was, now) for was, now, _ in changed], lived=brief, knows=knows,
                  passions=passions, through=through,
                  lineage=merged(*(k.lineage for k in (*told, *defining, *opinions)), *(x[2] for x in changed)))


def _unseen(f: memory_c.ReactionRef, inner: Inner) -> bool:
    if not f.entry or inner.feedback_through is None:
        return f.at > inner.at
    return f.entry > inner.feedback_through or f.entry in inner.pending_feedback


def recovered_personal(ids: set[int], told: Sequence[Known], keeper: str, store: Any) -> list[Known]:
    """Seulement les sources déjà connues, relues avec leurs droits actuels."""
    missing = ids - {k.id for k in told}
    if not missing:
        return []
    v = memory_c.KNOWLEDGE
    rows = store.query_mind(memory_c.select_known().where(v.c.id.in_(sorted(missing))).order_by(v.c.id))
    return [k for k in knowns(rows, memory_c.KNOWN_COLUMNS) if memory_c.personal_episode(k, keeper)]


def _observation(f: memory_c.ReactionRef, text: str, inner: Inner) -> Observation:
    return Observation(f.item, f.at, phrase("memory.recall.requested", text=text) if f.requested else text,
                       f.trial_shown, f.reaction, _unseen(f, inner) if f.entry else None, f.aspiration_shared,
                       f.motivations_shown)


def _observations(told: Sequence[Known], keeper: str, feedback: Sequence[memory_c.ReactionRef], store: Any,
                  inner: Inner) -> tuple[list[Observation], tuple[int, ...]]:
    """D'abord le retour d'une intervention qui a vu un essai, puis deux souvenirs distincts au total."""
    allowed = {k.id for k in told if memory_c.personal_episode(k, keeper)}
    notes = [f for f in feedback if f.item in allowed]
    texts = store.content([f.ref for f in notes]) if notes else {}
    notes = [f for f in notes if texts.get(f.ref)]
    trials = {t.id for t in inner.trials}
    # Un seul essai est relu à la fois. Un retour destiné à un autre attend sa propre comparaison.
    fresh = [f for f in reversed(notes) if _unseen(f, inner)]
    focus = next((f.trial_shown for f in fresh if f.trial_shown in trials), None)
    ranked = [f for f in fresh if f.trial_shown == focus]
    ranked.extend(f for f in fresh if f.trial_shown not in trials)
    ranked.extend(f for f in reversed(notes) if not _unseen(f, inner))
    chosen = {}
    for f in ranked:
        chosen.setdefault(f.item, f)
        if len(chosen) == 2:
            break
    # Deux impressions contraires sur un seul souvenir se relisent aussi, sans constituer deux expériences.
    selected = list(chosen.values()) if len(chosen) == 2 else ranked[:2]
    pending = tuple(f.entry for f in notes if f.entry and _unseen(f, inner) and f not in selected)
    return [_observation(f, texts[f.ref], inner) for f in notes if f in selected], pending


def inner_changes(s: SelfState, frame: Frame, p: SelfParams, *, include_readings: bool = True) -> float:
    """Ce qui l'a changée depuis son récit intime ; ce qu'elle y a revu d'elle n'en est pas : il se relancerait
    lui-même."""
    o = s.inner
    changes = changes_since(s, frame, p, Since(o.at, o.souvenirs, o.self_beliefs, o.changes + s.revised - o.revised,
                                               o.lived, o.knows, o.interests))
    # Un souvenir neuf compte déjà. Une nouvelle réaction peut aussi éclairer une source ou une aspiration.
    if (keeper := keeper_of(frame)) and (not o.keeper or o.keeper == keeper):
        if (o.last_offer or any(a.moment and a.active(frame.now) for a in o.aspirations)
                or any(a.moment for a in resting(o, frame.now, keeper))):
            changes = max(1.0, changes)
        changes += sum(1 for a in o.aspirations if a.active(frame.now) and a.pending_review)
        if include_readings and any(encounters.available(x, frame) for x in s.encounters):
            changes = max(1.0, changes)
        # La même lecture peut se présenter à plusieurs pistes. Une seule occasion de choisir.
        if include_readings and any(not a.pending_review and next(opportunities(frame, a, p.experiment_budget), None)
                                    for a in o.aspirations):
            changes += 1
        feedback = frame.get(memory_c.FEEDBACK_TO(keeper))
        aims = {i for a in o.aspirations if a.active(frame.now) for i in (a.id, *a.previous)}
        wishes = {v.id for v in o.motivations if v.remaining(frame.now)}
        changes += sum(1 for f in feedback if _unseen(f, o) and (
            f.item in o.sources or f.aspiration_shared in aims or not wishes.isdisjoint(f.motivations_shown)))
        # Deux expériences à confronter peuvent compter avant même d'avoir accumulé un lot de souvenirs.
        if len({f.item for f in feedback}) >= 2 and any(_unseen(f, o) for f in feedback):
            changes = max(changes, 1.0)
    return changes


def _fresh(m: Matter, since: int) -> set[int]:
    """Les mêmes preuves pour le texte montré et pour la question qui en revient."""
    return {k.id for k in m.told if k.born_at > since} | {f.item for f in m.feedback if f.fresh(since)}


def prompt_of(m: Matter, frame: Frame, previous: str | None, reflection: str | None = None,
              since: int = 0, trial: str | None = None, trial_id: int = 0) -> str:
    lines = [phrase("self.narrative.previous", previous=previous), ""] if previous else []
    if reflection:
        lines += [phrase("self.inner.reflection", text=quoted(neutral(reflection))), ""]
    if trial:
        lines += [phrase("self.inner.previous_trial", text=quoted(neutral(trial))), ""]
    if m.told:
        lines += [phrase("self.inner.lived"), *(_moment(k, frame) for k in m.told), ""]
    for f in m.feedback:
        lines.append(phrase("self.inner.feedback", id=f.item, age=memory_c.age_words(f.at, frame.now),
                            text=quoted(neutral(f.text))))
        if f.reaction in m.decisive:
            lines.append(phrase("self.inner.choice", id=f.item))
        if f.fresh(since):
            if trial and trial_id and f.trial_shown == trial_id:
                lines.append(phrase("self.inner.after_trial", id=f.item))
            # Deux retours distincts peuvent avoir renforcé le même souvenir. Annoter la bonne réaction.
            for version in f.motivations_shown:
                if need := m.reviewed.get(version):
                    lines.append(phrase("self.inner.after_wish", need=need, id=f.item))
    if since:
        recent = _fresh(m, since)
        fresh = ", ".join(f"#{k.id}" for k in m.told if k.id in recent)
        lines += [phrase("self.inner.fresh", ids=fresh) if fresh else phrase("self.inner.no_fresh"), ""]
    lines.extend(m.workshop.lines)
    lines.extend(m.motivations)
    if m.recent_personal:
        ids = ", ".join(f"#{i}" for i in m.recent_personal)
        lines += [phrase("self.inner.new_moments", ids=ids), ""]
    lines += around(changes=m.changes, passions=m.passions, knows=m.knows, lived=m.lived, felt=m.felt,
                    opinions=[k.text for k in m.opinions])
    if m.notes:
        lines += [phrase("self.inner.notes"), *(phrase("self.inner.note", id=k.id, text=k.text) for k in m.notes)]
    if m.recent_personal:
        lines += ["", phrase("self.inner.imagine")]
    return "\n".join(lines).rstrip()


def _moment(k: Known, frame: Frame) -> str:
    e = A.emotion_of(k.emotion)
    day = day_fr(frame.local(k.born_at).date())
    if e is None or e is A.Emotion.NEUTRAL:
        return phrase("self.inner.moment", id=k.id, day=day, text=k.text)
    return phrase("self.inner.moment_felt", id=k.id, day=day, text=k.text, feeling=A.FR[e])


# ── Ce que le modèle répond ───────────────────────────────────────────────


def _number(value: Any) -> int | None:
    """Un numéro, tel qu'un modèle l'écrit : 12, « 12 », « #12 »."""
    if isinstance(value, bool) or not isinstance(value, int | str):
        return None
    text = str(value).strip().lstrip("[#").rstrip("]")
    return int(text) if text.isdigit() else None


class XRevision(BaseModel):
    model_config = ConfigDict(extra="ignore")
    note: int = Field(description=phrase("self.inner.fields.note"))
    maintenant: str = Field(description=phrase("self.inner.fields.maintenant"))
    souvenirs: list[int] = Field(default_factory=list, description=phrase("self.inner.fields.souvenirs"))
    precise: bool = Field(default=False, description=phrase("self.inner.fields.precise"))

    @field_validator("note", mode="before")
    @classmethod
    def _one(cls, value: Any) -> Any:
        return _number(value)

    @field_validator("souvenirs", mode="before")
    @classmethod
    def _several(cls, value: Any) -> list[int]:
        return [n for n in map(_number, value if isinstance(value, list) else [value]) if n is not None]


class Reflection(BaseModel):
    piste: str = Field(max_length=280, description=phrase("self.inner.fields.piste"))
    souvenirs: list[Annotated[int, Field(strict=True, gt=0)]] = Field(
        min_length=1, max_length=6, description=phrase("self.inner.fields.causes"))


class Trial(BaseModel):
    tendance: str = Field(min_length=1, max_length=280, description=phrase("self.inner.fields.tendency"))
    repere: str = Field(default="", max_length=220, description=phrase("self.inner.fields.cue"))
    tentative: str = Field(min_length=1, max_length=280, description=phrase("self.inner.fields.attempt"))
    elan: float = Field(default=0.0, ge=-1, le=1, description=phrase("self.inner.fields.inclination"))
    souvenirs: list[Annotated[int, Field(strict=True, gt=0)]] = Field(min_length=2, max_length=2)

    @field_validator("elan", mode="before")
    @classmethod
    def _inclination(cls, value: Any) -> float:
        # Une nuance facultative illisible ne fait perdre ni l'essai ni son récit.
        if isinstance(value, bool) or not isinstance(value, int | float) or not -1 <= value <= 1:
            return 0.0
        return float(value)


class Wish(BaseModel):
    model_config = ConfigDict(strict=True)
    besoin: Literal["social", "expression"] = Field(description=phrase("self.inner.fields.need"))
    ressenti: str = Field(min_length=1, max_length=280, description=phrase("self.inner.fields.feeling"))
    envie: float = Field(ge=0, le=1, allow_inf_nan=False, description=phrase("self.inner.fields.pull"))
    retenue: float = Field(ge=0, le=1, allow_inf_nan=False, description=phrase("self.inner.fields.restraint"))
    jours: int = Field(ge=1, le=42, description=phrase("self.inner.fields.days"))
    souvenirs: list[Annotated[int, Field(gt=0)]] = Field(min_length=1, max_length=6,
                                                         description=phrase("self.inner.fields.moments"))


class Story(BaseModel):
    recit: str = Field(description=phrase("self.inner.fields.recit"))
    recul: Reflection | None = Field(default=None, description=phrase("self.inner.fields.recul"))
    abandonner_essai: bool = Field(default=False, description=phrase("self.inner.fields.drop_trial"))
    essai: Trial | None = Field(default=None, description=phrase("self.inner.fields.trial"))
    aspiration: Direction | None = Field(default=None, description=phrase("self.inner.fields.aspiration"))
    relecture: Reread | None = Field(default=None, description=phrase("self.inner.fields.reread"))
    motivation: Wish | None = Field(default=None, description=phrase("self.inner.fields.motivation"))
    revisions: list[XRevision] = Field(default_factory=list, description=phrase("self.inner.fields.revisions"))

    _private: tuple[str, ...] = PrivateAttr(default=())

    def keep_sketches_private(self, workshop: Workshop) -> None:
        """L'ébauche de ce tour est aussi privée que celles qu'elle vient de relire."""
        workshop.sketches.extend(self._private)
        copied = workshop.copied
        if self.recul and copied(self.recul.piste):
            self.recul = None
        if self.motivation and copied(self.motivation.ressenti):
            self.motivation = None
        if self.essai and any(map(copied, (self.essai.tendance, self.essai.repere, self.essai.tentative))):
            self.essai = None
        self.revisions = [r for r in self.revisions if not copied(r.maintenant)]


def tool() -> ToolDecl:
    return ToolDecl(TOOL_NAME, phrase("self.inner.tool"), schema_of(Story))


def parse(response: LLMResponse) -> Story | None:
    """Le texte libre reste admis quand l’appel est terminé sans outil."""
    if not complete(response, TOOL_NAME):
        return None
    if not response.tool_calls:
        return Story(recit=response.text or "")
    raw = response.tool_calls[0].args
    if not isinstance(raw.get("recit"), str):
        return None
    # Avant toute validation, même si deux choix incompatibles ou un délai invalide les font écarter.
    private = tuple(value for key in ("aspiration", "relecture")
                    if isinstance(part := raw.get(key), Mapping)
                    for name in ("cap", "ebauche", "question", "appui", "attente", "extrait")
                    if isinstance(value := part.get(name), str) and value)
    revisions = []
    for item in raw.get("revisions") if isinstance(raw.get("revisions"), list) else []:
        try:
            revisions.append(XRevision.model_validate(item))
        except ValidationError:
            continue
    try:
        reflection = Reflection.model_validate(raw["recul"]) if raw.get("recul") is not None else None
    except ValidationError:
        reflection = None
    try:
        trial = Trial.model_validate(raw["essai"]) if raw.get("essai") is not None else None
    except ValidationError:
        trial = None
    try:
        wish = Wish.model_validate(raw["motivation"]) if raw.get("motivation") is not None else None
    except ValidationError:
        wish = None
    try:
        aspiration = relecture = None
        if raw.get("aspiration") is not None and raw.get("relecture") is None:
            aspiration = Direction.model_validate(raw["aspiration"])
        elif raw.get("relecture") is not None and raw.get("aspiration") is None:
            relecture = Reread.model_validate(raw["relecture"])
    except ValidationError:
        pass
    story = Story(recit=raw["recit"], revisions=revisions, recul=reflection, essai=trial, motivation=wish,
                  aspiration=aspiration, relecture=relecture,
                  abandonner_essai=raw.get("abandonner_essai") is True and raw.get("essai") is None)
    story._private = private
    return story


def strangers(frame: Frame, m: Matter, keeper: str) -> list[str]:
    """Les noms de son cercle que ce récit ne doit pas porter : ceux dont la matière ne lui a rien dit."""
    resolve, _ = identity_c.resolvers(frame.get)
    there = {resolve(k) for k in (*subjects(m.lineage), keeper)}
    named = {frame.get(identity_c.IDENTITY(k)).name for k in there}
    others = (frame.get(identity_c.IDENTITY(k)).name for k in frame.get(social_c.CIRCLE) if k and resolve(k) not in there)
    return [n for n in others if n and n not in named]


def reconsidered(revisions: Iterable[XRevision], m: Matter, frame: Frame, keeper: str,
                 voice: VoiceProvenance) -> list[Draft[Any]]:
    """Ce qu'elle a revu d'elle : une de ses notes montrées, changée par au moins un souvenir montré, dite autrement et
    sans nommer personne. Une note née de ce qu'elle a vécu avec quelqu'un ne se dit qu'à qui le sait déjà."""
    shown, lived = {k.id: k for k in m.notes}, {k.id: k for k in m.told}
    names = known_names(frame)
    out: list[Draft[Any]] = []
    for r in revisions:
        was = shown.pop(r.note, None)  # une note ne se revoit qu'une fois
        causes = [lived[i] for i in dict.fromkeys(r.souvenirs) if i in lived]
        text = " ".join(untagged(r.maintenant).split())[:NOTE_CHARS]
        if was is None or not causes or not text or same_words(was.text, text) or mentions(text, names):
            continue
        # Le modèle explique ce qui l’a fait changer. Il ne peut pas réduire les droits de ce qu’il a lu.
        people = tuple(sorted({keeper, *m.through, *subjects(m.lineage)}))
        level = max([int(Sensitivity.PERSONAL), *(x.sensitivity for req in m.lineage.requirements for x in req.any_of)])
        out.append(c.RECONSIDERED.draft(
            item=was.id, text=Content.of(text, level=level), because=tuple(k.id for k in causes), refines=r.precise,
            context=m.lineage.sources, sensitivity=level, secret=True, told_by=(keeper,), about=people, voice=voice))
        if len(out) >= REVISIONS:
            break
    return out


def _reflection(note: Reflection | None, m: Matter, inner: Inner, frame: Frame,
                keeper: str) -> tuple[Content | None, tuple[int, ...]]:
    """Elle peut se poser une question, sans que la relire suffise à l'entretenir."""
    if not note:
        return None, ()
    shown = {k.id: k for k in m.told}
    sources = tuple(dict.fromkeys(note.souvenirs))
    if not set(sources) <= shown.keys() or not _fresh(m, inner.at).intersection(sources):
        return None, ()
    text = " ".join(untagged(visible(note.piste)).split())
    if not text or mentions(text, [*known_names(frame), frame.get(identity_c.IDENTITY(keeper)).name]):
        return None, ()
    level = max(int(Sensitivity.PERSONAL), *(shown[i].sensitivity for i in sources))
    return Content.of(text, level=level), sources


def _trial(note: Trial | None, m: Matter, inner: Inner, frame: Frame,
           keeper: str) -> tuple[Content | None, tuple[tuple[int, int], ...]]:
    """Deux souvenirs distincts éclairés par des retours montrés. Une question seule ne fait pas une preuve."""
    if not note:
        return None, ()
    ids = set(note.souvenirs)
    if len(ids) != 2 or not ids <= {k.id for k in m.told}:
        return None, ()
    observations = tuple((f.item, f.at) for f in m.feedback if f.item in ids)
    if len(observations) != 2 or {i for i, _ in observations} != ids or not any(
            f.fresh(inner.at) for f in m.feedback if f.item in ids):
        return None, ()
    # Une reprise tardive est bien une découverte. Si une réaction ultérieure éclaire déjà le même souvenir,
    # cette découverte peut nourrir le récit sans remplacer l'essai par une version déjà dépassée.
    latest = {f.item: f.reaction for f in frame.get(memory_c.FEEDBACK_TO(keeper))}
    if any(f.item in ids and f.reaction and f.reaction != latest.get(f.item) for f in m.feedback):
        return None, ()
    names = [*known_names(frame), frame.get(identity_c.IDENTITY(keeper)).name]
    fields = (note.tendance, note.repere, note.tentative) if note.repere else (note.tendance, note.tentative)
    parts = [" ".join(untagged(visible(t)).split()) for t in fields]
    if not all(parts) or mentions(" ".join(parts), names) or same_words(parts[0], parts[-1]):
        return None, ()
    return Content.of(" ".join(parts), level=int(Sensitivity.PERSONAL)), observations


def _still_personal(sources: tuple[int, ...], lineage: Lineage, keeper: str, m: Matter, store: Any,
                    frame: Frame, limit: int) -> bool:
    """Laisser de côté les mots avec leurs droits si leurs sources ne tiennent plus dans le budget."""
    return (len(set(m.lineage.sources).union(lineage.sources)) <= limit
            and personal_sources(sources, lineage, keeper, m.told, store, frame))


def personal_sources(sources: tuple[int, ...], lineage: Lineage, keeper: str, told: Sequence[Known],
                     store: Any, frame: Frame) -> bool:
    ids = set(sources)
    if not ids and (not keeper or c.own_circle(keeper) not in lineage.requirements):
        return False
    if not ids.issubset(lineage.sources) or not shared_with(lineage, keeper, frame):
        return False
    recovered = recovered_personal(ids, told, keeper, store)
    return ids <= {k.id for k in (*told, *recovered) if memory_c.personal_episode(k, keeper)}


def affinity_text(inner: Inner, keeper: str, store: Any, frame: Frame, note: Affinity,
                  *, include_both: bool = False) -> str:
    """Une seule piste pour le choix. Le geste, si attesté, précise la même intuition."""
    life = inner.life
    if (note not in life.affinities or inner.masked or inner.stale or not keeper or keeper != inner.keeper
            or not personal_sources(note.anchors, note.lineage, keeper, (), store, frame)):
        return ""
    if not encounters.confirmed(life.archive, note.reports, frame, store):
        return ""
    cited = tuple(w for w in life.history if w.id in note.sources)
    if len(cited) != 2 or not all(w.finding for w in cited):
        return ""
    read = results(cited, {w.id: w.at for w in cited}, store)
    if len(read) != 2 or note.style and not style_pair(*read.values()):
        return ""
    texts = store.content([note.ref, note.style] if note.style else [note.ref])
    if not texts.get(note.ref) or note.style and not texts.get(note.style):
        return ""
    return texts[note.ref] + "\n" + texts[note.style] if note.style and include_both else texts[note.style or note.ref]


def _weigh(inner: Inner, keeper: str, m: Matter, store: Any, frame: Frame, budget: int) -> None:
    """Seule la version effectivement montrée reçoit le retour, sans le confondre avec une approbation."""
    if inner.keeper != keeper:
        return
    # Une succession de révisions ne doit pas rattacher chaque nouveau récit à toute sa vie.
    # Au-delà d'une fenêtre supplémentaire de sources, on laisse les mots de côté avec leurs droits.
    limit = len(m.lineage.sources) + budget
    for v in inner.motivations:
        replies = [f for f in m.feedback if f.fresh(inner.at) and v.id in f.motivations_shown]
        if not (m.recent_personal or replies):
            continue
        left = v.remaining(frame.now)
        if not left or not _still_personal(v.motive.sources, v.lineage, keeper, m, store, frame, limit):
            continue
        if text := store.content([v.ref]).get(v.ref):
            m.motivations.append(phrase("self.inner.previous_wish", need=v.motive.need, text=quoted(neutral(text)),
                                        pull=round(v.motive.pull * left, 2), restraint=round(v.motive.restraint * left, 2)))
            m.reviewed[v.id] = v.motive.need
            m.lineage = merged(m.lineage, v.lineage)
            m.through = tuple(dict.fromkeys((*m.through, *v.about)))


def _encounters(s: SelfState, keeper: str, m: Matter, store: Any, frame: Frame) -> tuple[Encounter, ...]:
    """Une lecture déjà proposée à l’atelier ne lui donne pas en plus une nouvelle piste."""
    if not s.encounters:
        return ()
    shop = m.workshop
    offered = {book.source.document for book in shop.offers}
    names = [*known_names(frame), frame.get(identity_c.IDENTITY(keeper)).name]
    seen = []
    for x in s.encounters:
        if not encounters.available(x, frame):
            continue
        if any(key in offered for _, key in x.readings):
            seen.append(x)
            continue
        if len(shop.encounters) >= CAPACITY:
            continue
        text = neutral(encounters.report(x, store)).strip()
        if not text or mentions(text, names):
            continue
        seen.append(x)
        shop.encounters[x.id] = text
        shop.sketches.append(text)
        day = frame.local(x.at).date().isoformat()
        shop.lines.append(phrase("self.inner.own_project", id=x.id, day=day, text=quoted(text)) if x.project
                          else phrase("self.inner.own_reading", id=x.id, day=day, text=quoted(text)))
    if shop.encounters:
        if not shop.full:
            shop.lines.append(phrase("self.inner.encounter"))
        m.lineage = merged(m.lineage, Lineage(requirements=(c.own_circle(keeper),)))
        m.through = tuple(dict.fromkeys((*m.through, keeper)))
    return tuple(seen)


def _spoken(inner: Inner, keeper: str, m: Matter, store: Any, frame: Frame) -> None:
    if (not inner.last_offer or inner.keeper != keeper or inner.stale or inner.masked
            or not inner.lineage or not shared_with(inner.lineage, keeper, frame)):
        return
    anchors = [k.id for k in m.told if memory_c.personal_episode(k, keeper)]
    if not anchors:
        return
    t = transcript_c.thread_table()
    rows = store.query_mind(select(t.c.person, t.c.text, t.c.handed_at).where(
        t.c.id == inner.last_offer, t.c.role == "assistant", t.c.kind == Kind.INITIATIVE,
        t.c.room.is_(None), t.c.strand.is_(None), t.c.mode.is_(None), t.c.restricted.is_(False),
        t.c.handed_seq.is_not(None), t.c.handed_at > inner.at, t.c.handed_at <= frame.now))
    for handle, text, at in rows:
        if not (text and frame.get(identity_c.PERSON(handle)) == keeper
                and frame.get(identity_c.SPEAKS_AS_OWNER(handle))):
            continue
        m.workshop.offer_day = frame.local(at).date().toordinal()
        m.workshop.offered_message = inner.last_offer
        m.workshop.lines.append(phrase("self.inner.spoken", id=inner.last_offer, text=quoted(neutral(text[:600])),
                                       ids=", ".join(map(str, anchors))))
        m.workshop.sketches.append(text)
        m.lineage = merged(m.lineage, inner.lineage)
        m.through = tuple(dict.fromkeys((*m.through, *inner.about)))


def _workshop(inner: Inner, keeper: str, m: Matter, store: Any, frame: Frame, budget: int) -> None:
    """Ne lui rendre ses travaux qu'avec leurs droits, même après la sortie des souvenirs de la fenêtre usuelle."""
    if inner.keeper != keeper:
        return
    _spoken(inner, keeper, m, store, frame)
    active = tuple(a for a in inner.aspirations if a.active(frame.now))
    m.workshop.full = len(active) >= CAPACITY
    together = assessed_together(active)
    limit = len(m.lineage.sources) + CAPACITY * budget
    attempts = params(frame.env.params_of("self", frame.root)).experiment_budget
    sleeping = resting(inner, frame.now, keeper)
    choices = transfers(active, attempts, sleeping)
    eligible = {i for pair in choices for i in pair}
    # Lors d’un arbitrage, présenter les versions dans l’ordre du journal, sans priorité de stockage.
    ordered = sorted(active, key=lambda a: a.id) if choices else active
    for a in ordered:
        replies = [f for f in m.feedback if f.fresh(inner.at) and f.aspiration_shared in (a.id, *a.previous)]
        books = books_from(opportunities(frame, a, attempts), store, a)
        if not (m.recent_personal or replies or a.pending_review or books or together or a.id in eligible):
            continue
        if not _still_personal(a.anchors, a.lineage, keeper, m, store, frame, limit):
            continue
        refs = a.private_refs()
        texts = store.content(refs)
        if not all(texts.get(r) for r in refs):
            continue
        m.workshop.show(a, texts[a.ref], texts[a.sketch] if a.sketch else "", [f.item for f in replies])
        evidence = m.workshop.reflect(a, texts)
        if a.unfinished and (a.deferred or a.attempts >= a.limit(attempts)) and m.recent_personal:
            m.workshop.recall(a, texts, personal=True)
        m.workshop.offer_review(a, attempts, frame.now, inner.life, evidence)
        m.workshop.offer(a, books)
        m.lineage = merged(m.lineage, a.lineage)
        m.through = tuple(dict.fromkeys((*m.through, *a.about)))
    if not m.workshop.full:
        for a in sleeping:
            if not m.recent_personal and a.id not in eligible:
                continue
            if not _still_personal(a.anchors, a.lineage, keeper, m, store, frame, limit):
                continue
            refs = a.private_refs()
            texts = store.content(refs)
            if not all(texts.get(r) for r in refs):
                continue
            m.workshop.resting[a.id] = a
            m.workshop.recall(a, texts, personal=bool(m.recent_personal))
            m.lineage = merged(m.lineage, a.lineage)
            m.through = tuple(dict.fromkeys((*m.through, *a.about)))
    m.workshop.possibilities(m.recent_personal)
    m.workshop.consider(choices, frame.now)
    if m.workshop.full and m.recent_personal:
        m.workshop.lines.append(phrase("self.inner.full"))


def _perspective(inner: Inner, keeper: str, m: Matter, store: Any, frame: Frame, p: SelfParams) -> None:
    """Une lecture encore actuelle, dans un récit qui aurait eu lieu de toute façon."""
    life = inner.life
    view = life.view
    if (not view or inner.keeper != keeper or not (cited := inner.perspective(frame.now))
            or not encounters.confirmed(life.archive, view.reports, frame, store)):
        return
    limit = len(m.lineage.sources) + p.narrative_max_souvenirs
    if not _still_personal(view.anchors, view.lineage, keeper, m, store, frame, limit):
        return
    parts = words(view, store)
    read = results(cited, dict(view.citations), store)
    if not parts or len(read) != len(cited):
        return
    shop = m.workshop
    shop.view_seen = view.revision
    shop.sketches.extend(t for t in parts if t)
    shop.lines.append(phrase("self.inner.perspective", day=frame.local(view.at).date().isoformat(),
                             text=quoted(neutral(parts[3]))))
    if not shop.full:
        shop.lines.append(phrase("self.inner.perspective_choice"))
    for w in cited:
        item = read[w.id]
        review = c.Maturation(aspiration=w.aspiration, assessment=w.id, budget=p.experiment_budget)
        shop.reconsider(review, item, frame.local(item.born_at).date().isoformat(), frame.now)
    m.lineage = merged(m.lineage, view.lineage)
    m.through = tuple(dict.fromkeys((*m.through, *view.about, keeper)))


def _motivation(note: Wish | None, m: Matter, frame: Frame, keeper: str,
                since: int) -> tuple[c.Motivation | None, Content | None]:
    if not note:
        return None, None
    replies = {f.item for f in m.feedback if f.fresh(since)
               and any(m.reviewed.get(version) == note.besoin for version in f.motivations_shown)}
    if set(note.souvenirs).isdisjoint(set(m.recent_personal) | replies):
        return None, None
    if not set(note.souvenirs) <= {k.id for k in m.told if memory_c.personal_episode(k, keeper)}:
        return None, None
    text = " ".join(untagged(visible(note.ressenti)).split())
    if not text or mentions(text, [*known_names(frame), frame.get(identity_c.IDENTITY(keeper)).name]):
        return None, None
    motive = c.Motivation(need=note.besoin, pull=note.envie, restraint=note.retenue, days=note.jours,
                          sources=tuple(dict.fromkeys(note.souvenirs)))
    return motive, Content.of(text, level=int(Sensitivity.PERSONAL))


def _reread(inner: Inner, keeper: str, m: Matter, store: Any, frame: Frame,
            budget: int) -> tuple[str | None, str | None]:
    """La question ne revient qu'avec les souvenirs auxquels elle se rapporte, dans le même cadre intime."""
    if (inner.stale or inner.masked or inner.keeper != keeper or not inner.text_ref
            or inner.lineage is None or not shared_with(inner.lineage, keeper, frame)
            or len(set(inner.lineage.sources).difference(m.lineage.sources)) > budget):
        return None, None
    refs = [inner.text_ref]
    if inner.reflection_ref and inner.reflection_sources and set(inner.reflection_sources) <= {k.id for k in m.told}:
        refs.append(inner.reflection_ref)
    texts = store.content(refs)
    previous = texts.get(inner.text_ref)
    if previous:
        # Même longtemps après l’atelier, une impression transmise par le récit garde ses droits.
        m.lineage = merged(m.lineage, inner.lineage)
        m.through = tuple(dict.fromkeys((*m.through, *inner.about)))
    return previous, texts.get(inner.reflection_ref) if previous and len(refs) > 1 else None


def _revisit(inner: Inner, keeper: str, m: Matter, store: Any, frame: Frame) -> tuple[c.TrialRef | None, str | None]:
    """Un seul essai à la fois, ses deux preuves d'origine et au plus deux retours à leur confronter."""
    fresh = [f for f in m.feedback if f.fresh(inner.at)]
    if not fresh or not inner.trials or inner.keeper != keeper:
        return None, None
    feedback = frame.get(memory_c.FEEDBACK_TO(keeper))

    def relevance(t: c.TrialRef) -> tuple[bool, bool]:
        return (any(f.trial_shown == t.id for f in fresh),
                any(f.item == i for f in fresh for i, _ in t.observations))

    for trial in sorted(inner.trials, key=relevance, reverse=True):
        if not shared_with(trial.lineage, keeper, frame):
            continue
        ids = {i for i, _ in trial.observations}
        notes = [f for f in feedback if trial.matches(f.item, f.at, f.reaction)]
        if len(ids) != 2 or len(notes) != 2 or {f.item for f in notes} != ids:
            continue
        recovered = recovered_personal(ids, m.told, keeper, store)
        if not ids <= {k.id for k in (*m.told, *recovered) if memory_c.personal_episode(k, keeper)}:
            continue
        texts = store.content([trial.ref, *(f.ref for f in notes)])
        if not texts.get(trial.ref) or not all(texts.get(f.ref) for f in notes):
            continue
        # Le nouveau récit qui relit un essai hérite aussi de ses restrictions et de ses sujets d'oubli.
        m.told.extend(recovered)
        m.lineage = merged(m.lineage, trial.lineage)
        m.through = tuple(dict.fromkeys((*m.through, *trial.about)))
        latest = {f.item: _observation(f, texts[f.ref], inner) for f in notes}
        latest.update((f.item, f) for f in m.feedback)
        m.feedback = sorted(latest.values(), key=lambda f: (f.at, f.reaction))
        return trial, texts[trial.ref]
    return None, None


def _retained(inner: Inner, keeper: str, frame: Frame, prior: c.TrialRef | None, drop: bool,
              observations: tuple[tuple[int, int], ...], feedback: Sequence[Observation]) -> tuple[int, ...]:
    """Une absence de proposition ne vaut pas abandon. Une révision remplace seulement ce qu'elle réexamine."""
    if inner.keeper != keeper or not inner.trials:
        return ()
    notes = frame.get(memory_c.FEEDBACK_TO(keeper))
    cited = {i for i, _ in observations}
    kept = []
    for trial in inner.trials:
        ids = {i for i, _ in trial.observations}
        if not ids <= {f.item for f in notes if trial.matches(f.item, f.at, f.reaction)}:
            continue
        if ids == cited:
            continue
        if prior == trial and (drop or ids & cited or any(f.item in cited and f.trial_shown == trial.id for f in feedback)):
            continue
        kept.append(trial.id)
    return tuple(kept)


# ── Quand elle l'écrit ────────────────────────────────────────────────────


@SELF.process("self.confide", wake_on=[*STIRRING, memory_c.REINFORCED, c.COMPARED, c.STUDIED,
                                       c.PROJECT_REVIEWED, goals_c.GOAL_CLOSED, projects_c.OBJECTIVE_CLOSED,
                                       expression_c.HANDED_OVER],
              catch_up=CatchUp.ONCE,
              max_quantum_s=6 * 3600)
class Confide:
    def __init__(self) -> None:
        self.retry_at = 0

    def next_due(self, state: SelfState, frame: Frame, last_run: int | None) -> int | None:
        p = params(frame.env.params_of("self", frame.root))
        if not keeper_of(frame):
            return None
        if state.inner.stale:
            return max(frame.now, state.inner.at + p.narrative_stale_after_us, self.retry_at)
        if inner_changes(state, frame, p) < p.narrative_min_changes:
            return None
        return max(frame.now, state.inner.at + p.narrative_every_us if state.inner.at else 0, self.retry_at)

    async def run(self, ctx: Any) -> None:
        frame: Frame = ctx.frame
        state: SelfState = ctx.state
        store, keeper = ctx.ports.get("store"), keeper_of(frame)
        if store is None or ctx.llm is None or not keeper:
            return
        p = params(frame.env.params_of("self", frame.root))
        self.retry_at = frame.now + HOUR  # si l'appel lève : pas de rafale
        m = gather(frame, store, state, p, keeper)
        previous, question = _reread(state.inner, keeper, m, store, frame, p.narrative_max_souvenirs)
        reviewed, prior = _revisit(state.inner, keeper, m, store, frame)
        personal = {k.id: k for k in m.told if memory_c.personal_episode(k, keeper)}
        m.recent_personal = {i: frame.local(k.born_at).date().toordinal() for i, k in personal.items()
                             if state.inner.at < k.born_at <= frame.now}
        _weigh(state.inner, keeper, m, store, frame, p.narrative_max_souvenirs)
        _workshop(state.inner, keeper, m, store, frame, p.narrative_max_souvenirs)
        # Le choix d’un sujet ne crée pas une expérience de plus. Seuls les retours déjà
        # retenus pour ce récit peuvent retrouver la place qu'ils ont prise dans une décision.
        if m.feedback:
            decisive = frame.get(social_c.CHOICE_FOR(keeper))
            if any(f.reaction in decisive for f in m.feedback):
                m.decisive = decisive
        seen = tuple(m.workshop.seen)
        reports = _encounters(state, keeper, m, store, frame)
        # Un titre signalé par le parcours mais illisible dans le journal ne justifie pas un appel par jour.
        if (not seen and not reports and not state.inner.stale and not m.workshop.offers
                and any(next(opportunities(frame, a, p.experiment_budget), None) for a in state.inner.aspirations)
                and inner_changes(state, frame, p, include_readings=False) < p.narrative_min_changes):
            self.retry_at = frame.now + p.narrative_every_us
            return
        if not m.shared and not seen and not reports and not m.workshop.offers:
            self.retry_at = frame.now + p.narrative_every_us  # rien que le récit de tous ne dise déjà
            return
        _perspective(state.inner, keeper, m, store, frame, p)
        persona = persona_for(frame, "full")
        prompt = prompt_of(m, frame, previous, question, state.inner.at, prior, reviewed.id if reviewed else 0)
        request = LLMRequest(role="narrative", call_id=f"{ctx.run_id}#0", persona=persona,
                             system_stable=f"{persona.text}\n\n{phrase('self.inner.system')}",
                             messages=(Message("user", prompt),),
                             tools=(tool(),),
                             max_tokens=2200, lane="background", priority=4)
        response = await ctx.llm.call(request)
        story = parse(response)
        if story is None:
            return  # le délai est déjà armé, les bilans restent disponibles
        names = [*known_names(frame), frame.get(identity_c.IDENTITY(keeper)).name]
        copied = Workshop(sketches=[k.text for k in m.told]).copied
        chosen = None
        if reading := story.relecture:
            if not copied(reading.attente) and not copied(reading.question):
                chosen = m.workshop.reread(reading, names)
        note = story.aspiration
        if note and note.parole and (note.bilan_projet or note.ceder or note.relier):
            note = None
        if note and note.appui and (m.workshop.copied(note.appui) or copied(note.appui)):
            note = None  # le prochain essai reçoit son interprétation, pas la copie du souvenir
        if note and (note.decouverte or note.extrait):
            if not copied(note.cap) and not copied(note.question):
                chosen = m.workshop.discover(note, names, frame.now, frame.local(frame.now).date().toordinal())
            note = None
        elif note and note.bilan_essai:
            if not copied(note.question):
                chosen = m.workshop.mature(note, names, frame.now)
            note = None
        elif note and note.bilan_projet:
            chosen = m.workshop.revise(note, names)
        elif note and note.ceder:
            chosen = m.workshop.invest(note, names)
        elif note and note.relier:
            chosen = m.workshop.connect(note, m.recent_personal, names, frame.local(frame.now).date().toordinal())
        story.keep_sketches_private(m.workshop)
        text = story_text(story.recit)[:STORY_CHARS]
        if not text or m.workshop.copied(text) or mentions(text, strangers(frame, m, keeper)):
            # rien d'écrit, ou quelqu'un que la matière ne nommait pas : elle réessaiera demain
            self.retry_at = frame.now + p.narrative_every_us
            return
        voice = VoiceProvenance(call_id=request.call_id, persona_hash=persona.hash, role="narrative",
                                model=response.model)
        reflection, sources = _reflection(story.recul, m, state.inner, frame, keeper)
        trial, observations = _trial(story.essai, m, state.inner, frame, keeper)
        motivation, feeling = _motivation(story.motivation, m, frame, keeper, state.inner.at)
        days = m.recent_personal
        if note and note.abandonner:
            # Un retour récent ne vaut pas aussi comme vécu indépendant pour fermer une autre piste.
            reactions = {f.item for f in frame.get(memory_c.FEEDBACK_TO(keeper))}
            days = {i: day for i, day in days.items() if i not in reactions}
        work = chosen or m.workshop.develop(note, days, set(personal), names)
        offers = tuple((aid, book.source.goal, book.source.reading, book.source.document)
                       for book, ids in m.workshop.offers.items() for aid in ids)
        kept = _retained(state.inner, keeper, frame, reviewed, story.abandonner_essai, observations, m.feedback)
        reactions = tuple(f.reaction for f in m.feedback if (f.item, f.at) in observations)

        def current(view):
            return (keeper_of(view) == keeper
                    and all(x in view.get(c.ENCOUNTERS) and encounters.available(x, view) for x in reports)
                    and (not m.workshop.view_seen or view.get(c.SELF_VIEW(keeper)) == state.inner.life.view)
                    and (not work.aspiration or not work.aspiration.discovery
                         or view.get(c.EXPERIMENT_BUDGET) == work.aspiration.discovery.budget)
                    and (not m.decisive or view.get(social_c.CHOICE_FOR(keeper)) == m.decisive)
                    and (not state.inner.last_offer or view.get(c.LAST_OFFER) == state.inner.last_offer)
                    and all(a in view.get(c.ASPIRATIONS_FOR(keeper)) for a in m.workshop.shown.values())
                    and all(a in view.get(c.RESTING_FOR(keeper)) for a in m.workshop.resting.values())
                    and all(book.source.available(view) for book in m.workshop.offers))

        reads = (c.LAST_OFFER,)
        if offers or m.workshop.choices or m.workshop.reviews or m.workshop.unfinished or m.workshop.view_seen:
            reads += (c.EXPERIMENT_BUDGET,)
        if m.workshop.view_seen:
            reads += (c.VIEW_SEEN, c.LIFE_MOMENTS, c.SELF_VIEW(keeper))
        saved = await record_story(ctx,
            c.INNER_NARRATED.draft(
                view_seen=m.workshop.view_seen, encounters_seen=tuple(x.id for x in reports),
                personal_reports=tuple(m.workshop.encounters),
                reflection=reflection, reflection_sources=sources,
                motivation=motivation, feeling=feeling,
                aspiration=work.aspiration, aim=work.aim, sketch=work.sketch, opening=work.opening,
                question=work.question, delay=work.delay, comparisons_seen=seen, support=work.support,
                offered_readings=offers, selected_reading=work.selected, transfer=work.transfer,
                maturation=work.maturation,
                trial=trial, observations=observations, trial_reactions=reactions if all(reactions) else (),
                trial_shift=story.essai.elan if trial and story.essai else 0.0,
                keep_trials=kept, feedback_through=m.feedback_through, pending_feedback=m.pending_feedback,
                text=Content.of(text, level=int(Sensitivity.PERSONAL)), voice=voice, keeper=keeper,
                souvenirs=state.souvenirs,
                about=tuple(dict.fromkeys((*m.through, keeper))) if (
                    reflection or work.aspiration or work.selected or work.transfer or work.maturation) else m.through,
                lineage=m.lineage, sources=tuple(k.id for k in m.told),
                moments=tuple((i, k.born_at) for i, k in personal.items() if i in m.firsthand and k.born_at <= frame.now),
                reviewed=tuple(k.id for k in m.notes), knows=tuple(frame.get(c.KNOWS)),
                interests=tuple((i.key, i.level) for i in frame.get(c.INTERESTS))),
            *reconsidered(story.revisions, m, frame, keeper, voice),
            guard=Guard("atelier relu", reads=reads, predicate=current))
        # Une décision invalidée en vol garde le délai de reprise déjà armé.
        if saved:
            self.retry_at = 0
