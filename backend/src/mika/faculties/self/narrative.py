"""Le récit qu'elle fait d'elle-même (« Je suis quelqu'un qui… »), réécrit par sa propre voix au plus une fois par
jour, quand elle a changé assez — ce qui l'a marquée (importance, émotion — pas l'ordre d'arrivée), mais aussi ce
qu'elle sait d'elle maintenant (ADR 0090) : ses goûts et ses avis qui la définissent, ses changements d'avis, ce qui
la passionne, ses tendances (tenir parole, mener au bout, voir venir), et ce qu'elle a vécu à travers les autres —
en bref, sans dire qui, seulement ce que la personne est pour elle. De ce qui ne peut pas se raconter, seulement ce
que ça lui a fait. Il est montré à tout le monde : jamais un prénom (ADR 0053, 0078). Il suit ses sources : l'une
devenue secrète, il se tait ; remplacée, contestée, ou une personne oubliée, il se réécrit (ADR 0082). Devant qui sait
déjà ce qu'elle a vécu avec lui, son récit intime (``inner``, ADR 0391) prend sa place dans son prompt."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from mika.contracts import goals as goals_c
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import self_ as c
from mika.contracts import social as social_c
from mika.faculties.self.company import already_knows, listener
from mika.faculties.self.faculty import SELF, SelfState
from mika.faculties.self.lines import KNOWN_LINES, changes_from, interest_labels, journey, passion_lines
from mika.faculties.self.params import SelfParams, params
from mika.faculties.self.persona import persona_for
from mika.faculties.self.records import Dream
from mika.kernel.builtin import SUBJECT_FORGOTTEN
from mika.kernel.clock import HOUR
from mika.kernel.events import Content, Draft, VoiceProvenance
from mika.kernel.faculty import CatchUp, Zone
from mika.kernel.frame import Audience, Frame
from mika.kernel.guards import Guard, Superseded
from mika.kernel.prompt import neutral
from mika.ports.llm import LLMRequest, LLMResponse, Message
from mika.vocab import affect as A
from mika.vocab.episodes import CONVERSATIONAL
from mika.vocab.knowledge import Known, knowns
from mika.vocab.lineage import Lineage, admits, confided, subjects, without_whom
from mika.vocab.people import mentions
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import PUBLIC_FLOOR, Sensitivity
from mika.vocab.reading import untagged
from mika.vocab.tag import SILENCE_TOKEN


@SELF.reducer(memory_c.REMEMBERED)
def _lived(s: SelfState, e, cx) -> SelfState:
    """Un souvenir de plus ; vécu à travers quelqu'un et dicible en bref, un vécu de plus (ADR 0090)."""
    return replace(s, souvenirs=s.souvenirs + 1, lived=s.lived + (1 if e.data.gist is not None else 0))


@SELF.reducer(memory_c.BELIEVED, memory_c.ATTESTED)
def _said_of_herself(s: SelfState, e, cx) -> SelfState:
    """Ce qu'elle dit d'elle qui la définit, et ses changements d'avis : de quoi la faire changer (ADR 0090)."""
    d = e.data
    if not d.about_self:
        return s
    revised = getattr(d, "reconsiders", None) is not None
    if memory_c.provisional_preference(d):
        return s
    # un avis sur une nouvelle ne la change pas (ADR 0391) ; ce qu'elle a revu d'elle est un changement, pas un goût neuf
    defines = d.durable and not getattr(d, "from_reading", False) and not revised
    return replace(s, self_beliefs=s.self_beliefs + (1 if defines else 0), revised=s.revised + (1 if revised else 0),
                   changes=s.changes + (1 if d.replaces is not None else 0))


@SELF.reducer(c.NARRATED)
def _narrated(s: SelfState, e, cx) -> SelfState:
    d = e.data
    # Un ancien récit de tous a pu relire une révision aux sources incomplètes, puis se recopier.
    if s.revised and not d.protected_revisions:
        return replace(s, narrative_ref="", narrative_stale=True, narrative_masked=True)
    return replace(s, narrative_ref=d.text.ref or "", narrated_at=e.at, narrated_souvenirs=d.souvenirs,
                   narrative_about=d.about, narrative_sources=d.sources, narrative_stale=False,
                   narrative_masked=False, narrated_self_beliefs=s.self_beliefs, narrated_changes=s.changes,
                   narrated_lived=s.lived, narrated_knows=d.knows, narrated_interests=d.interests)


@SELF.reducer(*memory_c.WITHDRAWING)
def _sources_withdrawn(s: SelfState, e, cx) -> SelfState:
    """Ce qu'elle a écrit à partir de ce qu'elle sait suit ses sources (ADR 0082) : un souvenir devenu secret fait
    taire le récit (jusqu'à sa réécriture), le rêve et la version intime du journal qui le reprenaient ; devenu une
    confidence (un sujet délicat, ADR 0099), il fait taire le récit de tous, et ferme le rêve et le journal à qui ne
    la tient pas de sa bouche — pas à qui la lui a dite (ADR 0401) ; remplacé, contesté, joint, il fait réécrire le
    récit — un rêve, une journée écrite, restent ce qu'ils étaient."""
    gone = memory_c.withdrawals(e.type.name, e.data, e.seq)
    if not gone:
        return s
    private = {w.item for w in gone if w.reason in memory_c.PRIVATE_REASONS}
    # joint à la même croyance, une situation finie : ce qu'il disait reste vrai
    every = {w.item for w in gone if w.reason in (*memory_c.PRIVATE_REASONS, memory_c.SUPERSEDED, memory_c.CONTESTED)}
    if set(s.narrative_sources) & every:
        masked = s.narrative_masked or e.type == memory_c.RETRACTED or bool(set(s.narrative_sources) & private)
        s = replace(s, narrative_stale=True, narrative_masked=masked)
    if not private:
        return s
    secret = {w.item for w in gone if w.reason == memory_c.SECRET}

    def after(text):
        """Un rêve, un journal, une fois ses sources devenues privées."""
        if text.lineage is None or not {*text.lineage.sources} & private:
            return text
        closed = None if {*text.lineage.sources} & secret else confided(text.lineage, private)
        if closed is None:
            return replace(text, masked=True)
        if isinstance(text, Dream):
            return replace(text, lineage=closed, sensitivity=max(text.sensitivity, int(Sensitivity.CONFIDENCE)))
        return replace(text, lineage=closed)

    journals = s.journals
    for day, j in s.journals.items():
        if (now := after(j)) is not j:
            journals = journals.set(day, now)
    return replace(s, dreams=tuple(after(d) for d in s.dreams), journals=journals)


@SELF.reducer(SUBJECT_FORGOTTEN)
def _forgot_someone(s: SelfState, e, cx) -> SelfState:
    """Oublier une personne d'où vient une part du récit (ce qu'elle a vécu à travers elle) : il se tait, et se
    réécrit sans elle (ADR 0090)."""
    if e.data.subject not in s.narrative_about:
        return s
    return replace(s, narrative_stale=True, narrative_masked=True,
                   narrative_about=tuple(p for p in s.narrative_about if p != e.data.subject))


#: ce qui fait qu'un souvenir a marqué : son importance, et la force de ce qu'il fait ressentir (sa valence)
SALIENCE_EMOTION = 0.3
#: ce qui l'a marquée sans pouvoir se raconter, dit sans qui ni quoi : au plus tant de lignes
FELT_SHOWN = 4
#: les souvenirs relus, au plus (on garde les plus marquants)
NARRATIVE_ROWS = 400
#: ses notes sur elle qui la définissent, ses changements d'avis, ce qu'elle a vécu à travers les autres, ses avis sur
#: ce qu'elle a lu : au plus
BELIEFS_SHOWN, CHANGES_SHOWN, LIVED_SHOWN, OPINIONS_SHOWN = 8, 3, 4, 3
#: ses notes parmi lesquelles choisir
NOTES_ROWS = 40
#: ce qui l'a marquée pour de bon : à partir de cette importance, un souvenir plus ancien que la période relue y reste,
#: et au plus tant (ADR 0391)
LANDMARK_FROM, LANDMARKS = 0.8, 12
#: ce que le récit peut dire en bref d'un moment vécu à travers quelqu'un, sans dire qui (ADR 0087)
LIVED_CEILING = int(Sensitivity.PERSONAL)


def salience(importance: float | None, emotion: str | None) -> float:
    """Ce qu'un souvenir a marqué : son importance, plus la force de ce qu'il a fait ressentir."""
    e = A.emotion_of(emotion)
    return float(importance or 0.0) + (SALIENCE_EMOTION * abs(A.valence(e)) if e is not None else 0.0)


def material(rows: list[Known], frame: Frame, shown: int) -> tuple[list[Known], list[str]]:
    """Ses souvenirs à elle, choisis par saillance et non par ordre d'arrivée (ADR 0053 ; sonde réelle du
    2026-10-03 : « QUI TU ES DEVENUE » réécrit à partir de « allez j'y vais » la semaine où le chat d'un ami est
    mort) : ceux qui ne concernent personne d'autre, du plus marquant au moins marquant — le récit est montré à tout
    le monde, et ne nomme personne (ADR 0090). Ce qui l'a marquée sans pouvoir se raconter (une confidence, la peine
    de quelqu'un) : seulement ce que ça lui a fait, et si c'était avec quelqu'un qui compte — jamais qui, ni quoi
    (audit du 2026-10-09)."""
    told, closed = [], []
    resolve, presumed = identity_c.resolvers(frame.get)
    for k in rows:
        hers = not k.about and not k.told_by and not k.secret and not k.lineage.internal_only and not k.holder
        if hers:
            told.append(k)
        elif not admits(k.lineage, None, PUBLIC_FLOOR, resolve=resolve, presumed=presumed).ok:
            closed.append(k)
    return strongest(told, shown), felt_lines(closed, frame)


def strongest(rows: Iterable[Known], shown: int) -> list[Known]:
    """Les plus marquants d'abord."""
    return sorted(rows, key=lambda k: -salience(k.importance, k.emotion))[:shown]


def felt_lines(closed: Iterable[Known], frame: Frame) -> list[str]:
    """Ce qui l'a marquée sans pouvoir se raconter : ce que ça lui a fait, jamais qui, ni quoi."""
    groups: dict[tuple[str, bool], list[float]] = {}
    for k in closed:
        e = A.emotion_of(k.emotion)
        if e is None or e is A.Emotion.NEUTRAL:
            continue  # ce qui ne lui a rien fait ressentir ne dit rien d'elle sans son contenu
        dear = any(frame.get(social_c.CLOSENESS(x)) in (social_c.FRIEND, social_c.CLOSE) for x in k.about)
        groups.setdefault((e.value, dear), []).append(salience(k.importance, k.emotion))
    felt = []
    for (name, dear), values in sorted(groups.items(), key=lambda kv: (-max(kv[1]), -len(kv[1]), kv[0]))[:FELT_SHOWN]:
        e = A.emotion_of(name)
        if e is None:
            continue
        whom = phrase("self.narrative.with_dear") if dear else phrase("self.narrative.with_someone")
        line = phrase("self.narrative.felt_often", feeling=A.FR[e], whom=whom) if len(values) > 1 else \
            phrase("self.narrative.felt_once", feeling=A.FR[e], whom=whom)
        felt.append(f"- {line}")
    return felt


@dataclass
class Material:
    """Ce que verrait son prochain récit (ADR 0090) ; ``about`` : de qui viennent ses vécus (l'oubli l'atteint)."""

    told: list[Known] = field(default_factory=list)
    felt: list[str] = field(default_factory=list)
    beliefs: list[str] = field(default_factory=list)
    opinions: list[str] = field(default_factory=list)
    changes: list[tuple[str, str]] = field(default_factory=list)
    lived: list[tuple[str, str]] = field(default_factory=list)
    knows: list[str] = field(default_factory=list)
    passions: list[str] = field(default_factory=list)
    journey: list[str] = field(default_factory=list)
    about: tuple[str, ...] = ()


def whom(frame: Frame, persons: tuple[str, ...]) -> tuple[int, str]:
    """Ce qu'une personne est pour elle, en mots épicènes — jamais qui (son rang : sa propriétaire d'abord)."""
    keys = [frame.get(identity_c.PERSON(p)) or p for p in persons]
    if any(frame.get(identity_c.IS_OWNER(k)) for k in keys):
        return 0, phrase("self.narrative.who.owner")
    ranks = {frame.get(social_c.CLOSENESS(k)) for k in keys}
    if social_c.CLOSE in ranks:
        return 1, phrase("self.narrative.who.close")
    if social_c.FRIEND in ranks:
        return 2, phrase("self.narrative.who.friend")
    return 3, phrase("self.narrative.who.someone")


def remembered(store: Any, now: int, p: SelfParams) -> tuple[list[Known], list[tuple[Known, str]]]:
    """Ses souvenirs de la période relue et, d'avant elle, ceux qui l'ont marquée pour de bon ; puis, à part, ceux
    qu'elle a vécus à travers quelqu'un, avec leur « en bref »."""
    since = now - p.narrative_lookback_us

    def rows(view: Any, *more: Any) -> list[Any]:
        base = memory_c.select_known(view).where(view.c.kind == memory_c.EPISODE_MEMORY,
                                                 view.c.status == memory_c.ACTIVE_STATUS).add_columns(*more)
        # départagés par l'élément : la même liste sur les deux moteurs
        return [*store.query_mind(base.where(view.c.born_at >= since).order_by(view.c.id.desc()).limit(NARRATIVE_ROWS)),
                *store.query_mind(base.where(view.c.born_at < since, view.c.importance >= LANDMARK_FROM)
                                  .order_by(view.c.importance.desc(), view.c.id.desc()).limit(LANDMARKS))]

    lived = [(knowns([row[:-1]], memory_c.KNOWN_COLUMNS)[0], str(row[-1] or ""))
             for row in rows(memory_c.LIVED, memory_c.LIVED.c.gist)]
    through = {k.id for k, _gist in lived}
    known = knowns(rows(memory_c.KNOWLEDGE), memory_c.KNOWN_COLUMNS)
    return [k for k in known if k.id not in through], lived


def notes(store: Any, sort: int) -> list[Known]:
    """Ses notes sur elle : ce qui la définit (``DEFINES``), de ce qui pèse le plus — redit, ça pèse davantage — au plus
    léger ; ou ses avis sur ce qu'elle a lu (``FROM_READING``), les derniers d'abord. Jamais ce qu'elle a dit en
    mentant."""
    v = memory_c.KNOWLEDGE
    order = (v.c.importance.desc(), v.c.touched_at.desc()) if sort == memory_c.DEFINES else (v.c.touched_at.desc(),)
    return [k for k in knowns(store.query_mind(
        memory_c.select_known().where(v.c.kind == memory_c.BELIEF, v.c.status == memory_c.ACTIVE_STATUS,
                                      v.c.about_self == sort)
        .order_by(*order, v.c.id.desc()).limit(NOTES_ROWS)), memory_c.KNOWN_COLUMNS) if k.origin != memory_c.LIED]


def changes_of_mind(store: Any, since: int) -> list[tuple[str, str, Lineage]]:
    """Ce sur quoi elle a changé d'avis depuis : avant, maintenant, et ce qu'exigent l'un et l'autre pour se dire."""
    return [(ch.was_text, ch.text, ch.lineage) for ch in changes_from(store, since + 1, CHANGES_SHOWN)]


def lived_through(frame: Frame, lived: Iterable[tuple[Known, str]]) -> tuple[list[tuple[str, str]], tuple[str, ...]]:
    """Ce qu'elle a vécu à travers les autres, en bref et sans dire qui ; et de qui ça vient (l'oubli l'atteint)."""
    found = []
    for k, gist in lived:
        if gist and without_whom(k.lineage, LIVED_CEILING):
            rank, word = whom(frame, k.about)
            found.append((rank, gist, word, k.about))
    found = sorted(found, key=lambda r: r[0])[:LIVED_SHOWN]
    return [(gist, word) for _rank, gist, word, _about in found], \
        tuple(sorted({a for *_x, about in found for a in about}))


def what_she_knows(frame: Frame, store: Any) -> tuple[list[str], list[str]]:
    """Ce qui la passionne, ce qu'elle sait d'elle : en mots."""
    views = frame.get(c.INTERESTS)
    return passion_lines(views, interest_labels(views, store)), \
        [KNOWN_LINES[k]() for k in frame.get(c.KNOWS) if k in KNOWN_LINES]


def gather(frame: Frame, store: Any, s: SelfState, p: SelfParams, *, floor: Audience = PUBLIC_FLOOR) -> Material:
    """La matière de son récit, devant ``floor`` (tout le monde) : rien qu'une audience quelconque ne pourrait
    entendre, rien qui la nomme ni nomme quelqu'un."""
    rows, lived = remembered(store, frame.now, p)
    told, felt = material(rows, frame, p.narrative_max_souvenirs)
    resolve, presumed = identity_c.resolvers(frame.get)

    def sayable(lineage: Lineage) -> bool:
        return admits(lineage, None, floor, resolve=resolve, presumed=presumed).ok

    def said(sort: int, shown: int) -> list[str]:
        return [k.text for k in notes(store, sort) if not k.secret and sayable(k.lineage)][:shown]

    through, about = lived_through(frame, lived)
    recent = [phrase("self.narrative.confirmed", subject=subject) if key == "confirmed" else
               phrase("self.narrative.reconsidered", subject=subject) if key == "reconsidered" else
               phrase("self.narrative.returned", subject=subject) for _, key, subject in journey(s, s.narrated_at)]
    passions, knows = what_she_knows(frame, store)
    return Material(told=told, felt=felt, beliefs=said(memory_c.DEFINES, BELIEFS_SHOWN),
                    opinions=said(memory_c.FROM_READING, OPINIONS_SHOWN),
                    changes=[(was, now) for was, now, lineage in changes_of_mind(store, s.narrated_at)
                             if sayable(lineage)],
                    lived=through, about=about, passions=passions, knows=knows, journey=recent)


@dataclass(frozen=True, slots=True)
class Since:
    """Où en était ce qui la fait changer, à son dernier récit — celui de tous, ou l'intime."""

    at: int
    souvenirs: int
    self_beliefs: int
    changes: int
    lived: int
    knows: tuple[str, ...]
    interests: tuple[tuple[str, str], ...]


def changes_since(s: SelfState, frame: Frame, p: SelfParams, since: Since | None = None) -> float:
    """Ce qui a changé depuis son dernier récit (ADR 0090) : ses souvenirs (tant valent un), ce qu'elle a dit d'elle
    qui la définit, ses changements d'avis, ce qu'elle a vécu à travers les autres — et, comptant double, ce qu'elle
    sait d'elle et ce qui la passionne. ``since`` : son récit intime, sinon celui de tous."""
    o = since or Since(s.narrated_at, s.narrated_souvenirs, s.narrated_self_beliefs, s.narrated_changes,
                       s.narrated_lived, s.narrated_knows, s.narrated_interests)
    lived = ((s.souvenirs - o.souvenirs) / max(1, p.narrative_min_souvenirs) + (s.self_beliefs - o.self_beliefs)
             + (s.changes - o.changes) + (s.lived - o.lived))
    if since is None:
        lived += len(journey(s, o.at))
    if not o.at:
        return lived  # son premier récit attend qu'elle ait vécu quelque chose : sa persona seule ne se raconte pas
    knows = set(frame.get(c.KNOWS))
    interests = {(i.key, i.level) for i in frame.get(c.INTERESTS)}
    moved = {key for key, _level in interests ^ set(o.interests)}
    return lived + 2 * len(knows ^ set(o.knows)) + 2 * len(moved)


def known_names(frame: Frame) -> list[str]:
    """Les noms que son récit ne doit pas porter : ceux de son cercle."""
    return [n for n in (frame.get(identity_c.IDENTITY(k)).name for k in frame.get(social_c.CIRCLE) if k) if n]


def prompt_of(m: Material, previous: str | None) -> str:
    lines = [phrase("self.narrative.previous", previous=previous), ""] if previous else []
    if m.beliefs:
        lines += [phrase("self.narrative.beliefs"), *(f"- {b}" for b in m.beliefs), ""]
    lines += around(changes=m.changes, passions=[*m.passions, *m.journey], knows=m.knows, lived=m.lived, felt=m.felt,
                    opinions=m.opinions)
    lines += [phrase("self.narrative.lived")] + [f"- {k.text}" for k in m.told]
    return "\n".join(lines)


def around(*, changes: Sequence[tuple[str, str]], passions: Sequence[str], knows: Sequence[str],
           lived: Sequence[tuple[str, str]], felt: Sequence[str], opinions: Sequence[str]) -> list[str]:
    """Ce que ses deux récits lisent pareil, un bloc par sorte."""
    lines: list[str] = []
    if changes:
        lines += [phrase("self.narrative.changes"),
                  *(f"- {phrase('self.narrative.change', was=was, now=now)}" for was, now in changes), ""]
    if passions or knows:
        lines += [phrase("self.narrative.knows"), *(f"- {x}" for x in (*passions, *knows)), ""]
    if lived:
        lines += [phrase("self.narrative.lived_through"),
                  *(f"- {phrase('self.narrative.lived_one', gist=gist, whom=word)}" for gist, word in lived), ""]
    if felt:
        lines += [phrase("self.narrative.felt"), *felt, ""]
    if opinions:
        lines += [phrase("self.narrative.opinions"), *(f"- {o}" for o in opinions), ""]
    return lines


def complete(response: LLMResponse, tool: str = "") -> bool:
    """N’acquitter le vécu qu’après une réponse terminée, sans ambiguïté sur l’appel reçu."""
    if response.truncated_tool_call or response.stop not in ("end", "tool_use"):
        return False
    if not response.tool_calls:
        return response.stop == "end"
    return bool(tool and len(response.tool_calls) == 1 and response.tool_calls[0].name == tool)


def story_text(text: str) -> str:
    cleaned = untagged(text).strip()
    return cleaned if cleaned != SILENCE_TOKEN and any(ch.isalnum() for ch in cleaned) else ""


async def record_story(ctx: Any, *drafts: Draft[Any], guard: Guard | None = None) -> bool:
    """Une source retirée pendant la rédaction annule le récit et les révisions qui en dépendent."""
    try:
        sources = Guard("sources du récit", reads=(memory_c.WITHDRAWAL_SEQ,))
        await ctx.emit(*drafts, guard=sources & guard if guard else sources)
    except Superseded as exc:
        if not exc.changed and not guard:
            raise
        return False
    return True


#: ce qui peut la faire changer assez pour qu'elle se raconte de nouveau
STIRRING = (memory_c.REMEMBERED, memory_c.BELIEVED, memory_c.ATTESTED, memory_c.RETRACTED, c.INTEREST_BORN, c.REFLECTED,
            memory_c.PROMISE_RESOLVED, memory_c.RESOLVED)


@SELF.process("self.narrate", wake_on=[*STIRRING, goals_c.GOAL_CLOSED], catch_up=CatchUp.ONCE, max_quantum_s=6 * 3600)
class Narrate:
    def __init__(self) -> None:
        self.retry_at = 0

    def next_due(self, state: SelfState, frame: Frame, last_run: int | None) -> int | None:
        p = params(frame.env.params_of("self", frame.root))
        if state.narrative_stale:
            # un souvenir qu'il reprenait a changé : il se réécrit, sans attendre de nouveaux souvenirs (ADR 0082)
            return max(frame.now, state.narrated_at + p.narrative_stale_after_us, self.retry_at)
        if changes_since(state, frame, p) < p.narrative_min_changes:
            return None
        due = state.narrated_at + p.narrative_every_us if state.narrated_at else frame.now
        return max(frame.now, due, self.retry_at)

    async def run(self, ctx: Any) -> None:
        frame: Frame = ctx.frame
        state: SelfState = ctx.state
        store = ctx.ports.get("store")
        if store is None or ctx.llm is None:
            return
        p = params(frame.env.params_of("self", frame.root))
        self.retry_at = frame.now + HOUR  # si l'appel lève : pas de rafale
        m = gather(frame, store, state, p)
        if not (m.told or m.felt or m.beliefs or m.changes or m.lived or m.journey):
            self.retry_at = frame.now + p.narrative_every_us  # rien de vécu à raconter : pas un récit de rien
            return
        # ce qu'il disait ne se redonne pas à recopier quand une de ses sources a changé (ADR 0082)
        previous = store.content([state.narrative_ref]).get(state.narrative_ref) \
            if state.narrative_ref and not state.narrative_stale else None
        persona = persona_for(frame, "full")
        request = LLMRequest(role="narrative", call_id=f"{ctx.run_id}#0", persona=persona,
                             system_stable=f"{persona.text}\n\n{phrase('self.narrative.system')}",
                             messages=(Message("user", prompt_of(m, previous)),), max_tokens=500, lane="background",
                             priority=4)
        response = await ctx.llm.call(request)
        # le texte seul : une balise que sa voix y aurait posée par habitude se montrerait dans la console et lui
        # reviendrait sous « QUI TU ES DEVENUE »
        text = story_text(response.text or "") if complete(response) else ""
        if not text:
            return
        if mentions(text, known_names(frame)):
            # il est montré à tout le monde : un prénom de son cercle, et il ne s'écrit pas (elle réessaiera demain)
            self.retry_at = frame.now + p.narrative_every_us
            return
        self.retry_at = 0
        await record_story(ctx, c.NARRATED.draft(
            text=Content.of(text[:1200], level=0), souvenirs=state.souvenirs, about=m.about, protected_revisions=True,
            sources=tuple(k.id for k in m.told), knows=tuple(frame.get(c.KNOWS)),
            interests=tuple((i.key, i.level) for i in frame.get(c.INTERESTS)),
            voice=VoiceProvenance(call_id=request.call_id, persona_hash=persona.hash, role="narrative",
                                  model=response.model)))


def story_ref(s: SelfState, person: str | None, aud: Audience | None, frame: Frame) -> str:
    """Lequel de ses deux récits elle a en tête devant cette personne : l'intime, en privé, à qui sait déjà tout ce
    qu'il reprend (ADR 0391) ; sinon celui de tous. ``""`` : aucun (un de ses souvenirs est devenu secret : il se tait
    jusqu'à sa réécriture)."""
    inner = s.inner
    if inner.text_ref and not inner.masked and inner.lineage is not None \
            and already_knows(inner.lineage, subjects(inner.lineage), person, aud, frame):
        return inner.text_ref
    return "" if s.narrative_masked else s.narrative_ref


@SELF.enricher("narrative", episodes=CONVERSATIONAL, deadline_ms=300, reads=[identity_c.PERSON, identity_c.PRESUMED])
async def _narrative_text(s: SelfState, frame: Frame, ports: Mapping[str, Any]) -> str | None:
    store = ports.get("store")
    ref = story_ref(s, listener(frame), frame.audience, frame) if store is not None else ""
    return store.content([ref]).get(ref) if ref else None


@SELF.section("narrative", zone=Zone.STABLE, episodes=CONVERSATIONAL, trim_rank=85,
              title=phrase("self.narrative.title"))
def _narrative(s: SelfState, frame: Frame, enrich: Mapping[str, Any]) -> str | None:
    """« QUI TU ES DEVENUE » : un texte écrit par le modèle, dans la zone stable que le composeur ne désamorce pas (elle
    est écrite par ses facultés) — désamorcé ici, comme un texte cité (ADR 0152)."""
    text = enrich.get("narrative")
    return neutral(text) if text else None
