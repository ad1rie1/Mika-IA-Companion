"""Ce qui se tisse entre deux personnes (ADR 0443, 0444).

La fiche regarde l'autre. Ici, on relit des échanges où les deux voix sont attestées.
La relecture suivante retrouve les moments cités, jamais une ancienne déduction à recopier.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import self_ as self_c
from mika.contracts import social as c
from mika.faculties.social.faculty import SOCIAL, SocialState, params
from mika.faculties.social.profile import RECURRING_DAYS, read_record, situation_said
from mika.kernel.clock import local_date_of_night
from mika.kernel.events import Content
from mika.kernel.faculty import CatchUp, schema_of
from mika.kernel.frame import Frame
from mika.kernel.guards import Guard, Superseded
from mika.kernel.language import quoted
from mika.kernel.prompt import neutral
from mika.ports.llm import LLMRequest, Message, ToolDecl
from mika.vocab import affect as A
from mika.vocab.knowledge import knowns
from mika.vocab.lineage import admits
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity, private_to
from mika.vocab.words import fold

TOOL = "record_history"


class Evidence(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    passage: int
    extrait: str


class Reading(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    impression: str
    appuis: list[Evidence] = Field(max_length=4)


@dataclass(frozen=True)
class Moment:
    note: memory_c.ReactionRef
    day: date
    memory: str
    effect: str
    feeling: str = ""


@SOCIAL.reducer(c.HISTORY_REVISED)
def _revised(s: SocialState, e, cx) -> SocialState:
    d = e.data
    history = c.History(e.seq, e.at, d.through, d.thought.ref if d.thought else "", d.readings, d.citations)
    return replace(s, histories=s.histories.set(d.person, history),
                   comparisons=s.comparisons.delete(d.person),
                   choices=s.choices.delete(d.person))


@SOCIAL.reducer(*memory_c.WITHDRAWING)
def _withdrawn(s: SocialState, e, cx) -> SocialState:
    gone = {w.item for w in memory_c.withdrawals(e.type.name, e.data, e.seq)}
    if not gone:
        return s
    histories = s.histories.without(lambda person: any(i in gone for i, _ in s.histories[person].readings))
    return replace(s, histories=histories, comparisons=s.comparisons.without(lambda p: p not in histories),
                   choices=s.choices.without(lambda p: p not in histories))


@SOCIAL.fact(c.HISTORY_FOR, reads=[memory_c.HISTORY_INPUTS, c.CLOSENESS, identity_c.PERSON])
def _history(s: SocialState, cx, person: str) -> c.History | None:
    """Un nouveau retour, même tardif, suspend l'impression jusqu'à la prochaine lecture."""
    history = s.histories.get(person)
    if not history or not history.ref or cx.facts.get(identity_c.PERSON(person)) != person:
        return None
    if cx.facts.get(c.CLOSENESS(person)) not in (c.FRIEND, c.CLOSE):
        return None
    notes = cx.facts.get(memory_c.HISTORY_INPUTS(person))
    if not notes or max(f.entry for f in notes) != history.through:
        return None
    if not set(history.readings) <= {(f.item, f.reaction) for f in notes}:
        return None
    return history


def _window(notes: tuple[memory_c.ReactionRef, ...], previous: c.History | None,
            tz: Any) -> list[memory_c.ReactionRef]:
    """Les dates de conversation font foi. Garder de la place pour les sources et une reprise tardive."""
    cited = previous.citations if previous else ()
    first = local_date_of_night(notes[-1].at, tz)
    older = next((f for f in reversed(notes) if local_date_of_night(f.at, tz) != first), None)
    if not older:
        return []
    return list(memory_c.across_time(notes, (*cited, older.reaction)))


def moments(frame: Frame, store: Any, person: str, notes: list[memory_c.ReactionRef]) -> list[Moment]:
    ids = {f.item for f in notes}
    rows = store.query_mind(memory_c.select_known().where(memory_c.KNOWLEDGE.c.id.in_(sorted(ids))))
    floor, (resolve, presumed) = private_to(person), identity_c.resolvers(frame.get)
    safe = {k.id: k for k in knowns(rows, memory_c.KNOWN_COLUMNS)
            if k.text and memory_c.personal_episode(k, person)
            and admits(k.lineage, person, floor, resolve=resolve, presumed=presumed).ok}
    texts = store.content([f.ref for f in notes if f.item in safe])
    tz = frame.env.tz_of(frame.root)
    seen = []
    for f in notes:
        item = safe.get(f.item)
        if item is None or not texts.get(f.ref):
            continue
        # Une reprise n'a pas nécessairement suscité la même émotion que le souvenir d'origine.
        emotion = A.emotion_of(item.emotion) if f.entry == f.item else None
        seen.append(Moment(f, local_date_of_night(f.at, tz), item.text, texts[f.ref],
                           A.NOUN[emotion] if emotion else ""))
    return seen


def interpret(reading: Reading, seen: list[Moment]) -> tuple[str, tuple[int, ...]]:
    """Chaque extrait doit se lire dans le passage indiqué, sans compter deux fois une même réponse."""
    thought = " ".join(reading.impression.split())
    if not thought or len(thought) > 280 or neutral(thought) != thought:
        return "", ()
    cited: dict[int, Moment] = {}
    for proof in reading.appuis:
        excerpt = " ".join(proof.extrait.split())
        if not 1 <= proof.passage <= len(seen) or len(excerpt) < 8:
            return "", ()
        m = seen[proof.passage - 1]
        # Plusieurs dates sur un même souvenir ne suffisent pas à témoigner de deux réactions
        # si le modèle a simplement recopié deux fois le résumé du premier jour.
        repeated = any(other.note.item == m.note.item and other.note.reaction != m.note.reaction for other in seen)
        sources = (m.effect,) if repeated else (m.memory, m.effect)
        if not any(excerpt in " ".join(t.split()) for t in sources):
            return "", ()
        cited[m.note.reaction] = m
    if len({m.day for m in cited.values()}) < RECURRING_DAYS:
        return "", ()
    # Un même souvenir peut porter une nouvelle réaction qui change le sens de l'ancienne.
    items = {m.note.item for m in cited.values()}
    latest = {m.note.item: m.note.reaction for m in seen if m.note.item in items}
    notes = [fold(t) for m in cited.values() for t in (m.memory, m.effect)]
    if not set(latest.values()) <= cited.keys() or not situation_said(thought, notes):
        return "", ()
    return thought, tuple(sorted(cited))


def request(frame: Frame, call_id: str, seen: list[Moment]) -> LLMRequest:
    her = self_c.name_of(frame.get(self_c.PERSONA))
    lines = [phrase("social.history.today", day=frame.local().date().isoformat())]
    for i, m in enumerate(seen, 1):
        effect = phrase("memory.recall.requested", text=m.effect) if m.note.requested else m.effect
        lines.append(phrase("social.history.passage", number=i, day=m.day.isoformat(),
                            memory=quoted(neutral(m.memory)), effect=quoted(neutral(effect))))
        if m.feeling:
            lines[-1] += " " + phrase("social.history.feeling", feeling=m.feeling)
    return LLMRequest(role="profile", call_id=call_id, system_stable=phrase("social.history.system", name=her),
                      messages=(Message("user", "\n".join(lines)),),
                      tools=(ToolDecl(TOOL, phrase("social.history.tool"), schema_of(Reading)),),
                      max_tokens=650, lane="background", priority=3)


@SOCIAL.process("social.history", wake_on=[memory_c.CONSOLIDATED, memory_c.REMEMBERED, memory_c.REINFORCED],
                catch_up=CatchUp.ONCE, max_quantum_s=3600,
                reads=[memory_c.HISTORY_PENDING, memory_c.HISTORY_INPUTS, c.CLOSENESS, identity_c.PERSON])
class Revisit:
    """L'intervalle de la fiche borne les appels. Un seul lien à la fois, le plus ancien en premier."""

    def __init__(self) -> None:
        self.retry_at = 0

    def _next(self, state: SocialState, frame: Frame) -> tuple[int, str] | None:
        todo = []
        p = params(frame.env.params_of("social", frame.root))
        tz = frame.env.tz_of(frame.root)
        for person in frame.get(memory_c.HISTORY_PENDING):
            notes = frame.get(memory_c.HISTORY_INPUTS(person))
            old = state.histories.get(person)
            if len(notes) < RECURRING_DAYS or (old and max(f.entry for f in notes) <= old.through):
                continue
            if (frame.get(identity_c.PERSON(person)) != person
                    or frame.get(c.CLOSENESS(person)) not in (c.FRIEND, c.CLOSE)
                    or not _window(notes, old, tz)):
                continue
            due = old.at + p.profile_interval_us if old else notes[0].at
            todo.append((due, person))
        return min(todo, default=None)

    def next_due(self, state: SocialState, frame: Frame, last_run: int | None) -> int | None:
        todo = self._next(state, frame)
        return max(frame.now, self.retry_at, todo[0]) if todo else None

    async def run(self, ctx: Any) -> None:
        frame, state = ctx.frame, ctx.state
        todo = self._next(state, frame)
        if not todo or todo[0] > frame.now:
            return
        self.retry_at = frame.now + params(frame.env.params_of("social", frame.root)).profile_retry_us
        store = ctx.ports.get("store")
        if store is None or ctx.llm is None:
            return
        person = todo[1]
        notes = frame.get(memory_c.HISTORY_INPUTS(person))
        selected = _window(notes, state.histories.get(person), frame.env.tz_of(frame.root))
        seen = moments(frame, store, person, selected)
        text, citations, call_id, model = "", (), "", ""
        if len(seen) == len(selected) and len({m.day for m in seen}) >= RECURRING_DAYS:
            call_id = ctx.run_id
            response = await ctx.llm.call(request(frame, call_id, seen))
            model = response.model
            reading = read_record(response, TOOL, Reading)
            if reading is not None:
                text, citations = interpret(reading, seen)
        guard = Guard("échanges relus", reads=(identity_c.PERSON(person), c.CLOSENESS(person),
                                               memory_c.HISTORY_INPUTS(person), memory_c.WITHDRAWAL_SEQ))
        try:
            await ctx.emit(c.HISTORY_REVISED.draft(
                person=person, through=max(f.entry for f in notes), call_id=call_id, model=model,
                thought=Content.of(text, level=int(Sensitivity.PERSONAL)) if text else None,
                readings=tuple((m.note.item, m.note.reaction) for m in seen), citations=citations), guard=guard)
        except Superseded as exc:
            if not exc.changed:
                raise
