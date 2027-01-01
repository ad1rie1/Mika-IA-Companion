"""Ce que les sujets disponibles évoquent à Mika avec cette personne (ADR 0445)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from mika.contracts import attention as attention_c
from mika.contracts import goals as goals_c
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import needs as needs_c
from mika.contracts import self_ as self_c
from mika.contracts import social as c
from mika.faculties.social.faculty import SOCIAL, SocialState, params
from mika.faculties.social.history import Moment, moments
from mika.faculties.social.profile import read_record
from mika.kernel.faculty import CatchUp, schema_of
from mika.kernel.frame import Frame
from mika.kernel.guards import Guard, Superseded
from mika.kernel.language import quoted
from mika.kernel.prompt import neutral
from mika.ports.llm import LLMRequest, Message, ToolDecl
from mika.vocab.lineage import admits
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity, hearable, private_to

TOOL = "compare_topics"
DISCOVERIES_SHOWN = 4


class Link(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    sujet: int
    passage: int
    extrait_sujet: str
    extrait_retour: str
    preference: float = Field(ge=-1, le=1, allow_inf_nan=False)


class Reading(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    liens: list[Link] = Field(max_length=DISCOVERIES_SHOWN + 1)


@SOCIAL.reducer(c.TOPICS_COMPARED)
def _compared(s: SocialState, e, cx) -> SocialState:
    d = e.data
    history = s.histories.get(d.person)
    if not history or history.revision != d.revision:
        return s
    result = c.Comparison(e.seq, e.at, d.revision, d.topics, d.links)
    return replace(s, comparisons=s.comparisons.set(d.person, result))


@SOCIAL.fact(c.TOPICS, reads=[goals_c.DISCOVERIES, needs_c.MATTER, identity_c.PERSON, identity_c.IDENTITY,
                              identity_c.PRESUMED, identity_c.DISCLOSURE, attention_c.AWAITING, c.HISTORY_FOR])
def _topics(s: SocialState, cx, target: str) -> tuple[tuple[int, str], ...]:
    """Une comparaison n'a de sens qu'en présence d'une découverte à départager."""
    get = cx.facts.get
    person = get(identity_c.PERSON(target))
    if person not in s.histories or not get(c.HISTORY_FOR(person)):
        return ()
    discoveries = [(g, ref) for address, g, ref in get(goals_c.DISCOVERIES) if address == target]
    if not discoveries or get(attention_c.AWAITING(person)).initiatives:
        return ()
    rights = get(identity_c.DISCLOSURE((target, get(identity_c.IDENTITY(target)).channel, False)))
    if not rights.own_file or rights.level < Sensitivity.PERSONAL:
        return ()
    topics = discoveries[:DISCOVERIES_SHOWN]
    m = get(needs_c.MATTER(target))
    aud = private_to(person)
    if (m and m.ref and m.kind != needs_c.MOMENT_MATTER and not m.external
            and (not m.about or m.about == (person,))
            and hearable(m.about, m.sensitivity, person, aud.level, aud.witness_level, aud.private_ok)):
        resolve, presumed = identity_c.resolvers(get)
        if not m.lineage or admits(m.lineage, person, aud, resolve=resolve, presumed=presumed).ok:
            topics.append((0, m.ref))
    return tuple(topics)


@SOCIAL.fact(c.COMPARISON, reads=[identity_c.PERSON, c.TOPICS, c.HISTORY_FOR])
def _comparison(s: SocialState, cx, target: str) -> c.Comparison | None:
    person = cx.facts.get(identity_c.PERSON(target))
    result = s.comparisons.get(person)
    if not result or not result.links:
        return None
    h = cx.facts.get(c.HISTORY_FOR(person))
    if not h or h.revision != result.revision or result.topics != cx.facts.get(c.TOPICS(target)):
        return None
    return result


@SOCIAL.fact(c.CHOICE_FOR, reads=[c.HISTORY_FOR])
def _choice(s: SocialState, cx, person: str) -> tuple[int, ...]:
    """Les réactions qui ont fait pencher le dernier choix, tant que leur histoire tient."""
    choice = s.choices.get(person)
    history = cx.facts.get(c.HISTORY_FOR(person)) if choice else None
    return tuple(r for r in choice[1] if r in history.citations) if history else ()


def _excerpt(part: str, text: str) -> bool:
    quote = " ".join(part.split())
    return len(quote) >= 8 and quote in " ".join(text.split())


def interpret(reading: Reading, passages: list[Moment], subjects: list[tuple[int, str]]) -> tuple[tuple[int, int, float], ...]:
    """Une seule nuance par sujet, vérifiable des deux côtés. L'impression ne prouve rien à elle seule."""
    links = {}
    for link in reading.liens:
        if not (1 <= link.sujet <= len(subjects) and 1 <= link.passage <= len(passages)):
            return ()
        goal, text = subjects[link.sujet - 1]
        m = passages[link.passage - 1]
        if (goal in links or m.note.requested or not _excerpt(link.extrait_sujet, text)
                or not _excerpt(link.extrait_retour, m.effect)):
            return ()
        links[goal] = (goal, m.note.reaction, link.preference)
    return tuple(v for v in links.values() if v[2])


def request(frame: Frame, call_id: str, impression: str, passages: list[Moment],
            subjects: list[tuple[int, str]]) -> LLMRequest:
    lines = [phrase("social.connections.impression", text=quoted(neutral(impression)))]
    for i, m in enumerate(passages, 1):
        lines.append(phrase("social.connections.passage", number=i, day=m.day.isoformat(),
                            text=quoted(neutral(m.effect))))
    for i, (_, text) in enumerate(subjects, 1):
        lines.append(phrase("social.connections.subject", number=i, text=quoted(neutral(text))))
    name = self_c.name_of(frame.get(self_c.PERSONA))
    return LLMRequest(role="profile", call_id=call_id, system_stable=phrase("social.connections.system", name=name),
                      messages=(Message("user", "\n".join(lines)),),
                      tools=(ToolDecl(TOOL, phrase("social.connections.tool"), schema_of(Reading)),),
                      max_tokens=650, lane="background", priority=3)


@SOCIAL.process("social.connections", wake_on=[c.HISTORY_REVISED, goals_c.GOAL_CLOSED],
                catch_up=CatchUp.ONCE, max_quantum_s=3600,
                reads=[goals_c.DISCOVERIES, identity_c.PERSON, c.TOPICS, c.HISTORY_FOR, memory_c.HISTORY_INPUTS])
class Compare:
    """Aucun appel dans la boucle de tirage. Une abstention acquitte aussi la comparaison."""

    def __init__(self) -> None:
        self.retry_at = 0

    def _next(self, state: SocialState, frame: Frame) -> tuple[int, str] | None:
        if not state.histories:
            return None
        pending = []
        p = params(frame.env.params_of("social", frame.root))
        for target in sorted({address for address, _, _ in frame.get(goals_c.DISCOVERIES)}):
            topics = frame.get(c.TOPICS(target))
            if len(topics) < 2:
                continue
            person = frame.get(identity_c.PERSON(target))
            old = state.comparisons.get(person)
            if not old or old.topics != topics:
                pending.append((old.at + p.profile_retry_us if old else 0, target))
        return min(pending, default=None)

    def next_due(self, state: SocialState, frame: Frame, last_run: int | None) -> int | None:
        todo = self._next(state, frame)
        return max(frame.now, self.retry_at, todo[0]) if todo else None

    async def run(self, ctx: Any) -> None:
        frame = ctx.frame
        todo = self._next(ctx.state, frame)
        if not todo or todo[0] > frame.now:
            return
        self.retry_at = frame.now + params(frame.env.params_of("social", frame.root)).profile_retry_us
        store = ctx.ports.get("store")
        if store is None or ctx.llm is None:
            return
        target = todo[1]
        person = frame.get(identity_c.PERSON(target))
        h = frame.get(c.HISTORY_FOR(person))
        topics = frame.get(c.TOPICS(target))
        notes = [f for f in frame.get(memory_c.HISTORY_INPUTS(person)) if (f.item, f.reaction) in h.readings]
        seen = moments(frame, store, person, notes)
        texts = store.content([h.ref, *(ref for _, ref in topics)])
        subjects = [(g, " ".join(texts.get(ref, "").split())[:480]) for g, ref in topics]
        passages = [m for m in seen if m.note.reaction in h.citations and not m.note.requested]
        links, call_id, model = (), "", ""
        if (len(seen) == len(h.readings) and passages and texts.get(h.ref) and all(t for _, t in subjects)):
            call_id = ctx.run_id
            response = await ctx.llm.call(request(frame, call_id, texts[h.ref], passages, subjects))
            model = response.model
            reading = read_record(response, TOOL, Reading)
            if reading is not None:
                links = interpret(reading, passages, subjects)
        def current(view):
            return (view.get(identity_c.PERSON(target)) == person and view.get(c.HISTORY_FOR(person)) == h
                    and view.get(c.TOPICS(target)) == topics)

        guard = Guard("sujets encore actuels", predicate=current)
        try:
            await ctx.emit(c.TOPICS_COMPARED.draft(person=person, revision=h.revision, topics=topics, links=links,
                                                    call_id=call_id, model=model), guard=guard)
        except Superseded:
            # La prochaine passe relira l'ensemble courant.
            return
