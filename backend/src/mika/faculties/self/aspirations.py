"""Des aspirations sans catalogue, écrites et travaillées par sa propre voix (ADR 0417)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from mika.contracts import memory as memory_c
from mika.contracts import runtime as rt
from mika.contracts import self_ as c
from mika.faculties.self.faculty import SELF, SelfState
from mika.faculties.self.studies import Book, Source
from mika.kernel.clock import DAY
from mika.kernel.events import Content
from mika.kernel.language import quoted
from mika.kernel.prompt import UNTRUSTED_NOTE, neutral, visible
from mika.kernel.text import fold
from mika.vocab.people import mentions
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity
from mika.vocab.reading import untagged

CAPACITY = 3
HISTORY = 12
OFFERED = 64


class Direction(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    reprendre: int = Field(default=0, ge=0, description=phrase("self.inner.fields.revisit"))
    abandonner: bool = Field(default=False, description=phrase("self.inner.fields.drop_aim"))
    cap: str = Field(default="", max_length=360, description=phrase("self.inner.fields.aim"))
    ebauche: str = Field(default="", max_length=600, description=phrase("self.inner.fields.sketch"))
    partage: str = Field(default="", max_length=200, description=phrase("self.inner.fields.opening"))
    question: str = Field(default="", max_length=300, description=phrase("self.inner.fields.question"))
    appui: str = Field(default="", max_length=300, description=phrase("self.inner.fields.support"))
    delai: int = Field(default=1, ge=1, le=90, description=phrase("self.inner.fields.delay"))
    jours: int = Field(default=30, ge=1, le=90, description=phrase("self.inner.fields.horizon"))
    souvenirs: list[Annotated[int, Field(gt=0)]] = Field(min_length=1, max_length=6,
                                                         description=phrase("self.inner.fields.moments"))


class Reread(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    reprendre: int = Field(gt=0, description=phrase("self.inner.fields.resume"))
    lecture: int = Field(gt=0, description=phrase("self.inner.fields.reading"))
    attente: str = Field(min_length=1, max_length=300, description=phrase("self.inner.fields.expectation"))


@dataclass(frozen=True)
class Work:
    aspiration: c.Aspiration | None = None
    aim: Content | None = None
    sketch: Content | None = None
    opening: Content | None = None
    question: Content | None = None
    delay: int = 1
    support: Content | None = None
    selected: tuple[int, int] | None = None


def private(text: str, names: list[str]) -> Content | None:
    clean = " ".join(untagged(visible(text)).split())
    if not clean or mentions(clean, names):
        return None
    return Content.of(clean, level=int(Sensitivity.PERSONAL))


def _words(text: str) -> str:
    return " ".join(re.findall(r"\w+", fold(untagged(visible(text)))))


@dataclass
class Workshop:
    """Ce qui lui a réellement été montré. Les textes en clair ne vivent que le temps de l'appel."""

    full: bool = False
    lines: list[str] = field(default_factory=list)
    shown: dict[int, c.AspirationRef] = field(default_factory=dict)
    reactions: dict[int, set[int]] = field(default_factory=dict)
    sketches: list[str] = field(default_factory=list)
    seen: list[int] = field(default_factory=list)
    offers: dict[tuple[int, int], Source] = field(default_factory=dict)

    def show(self, a: c.AspirationRef, aim: str, sketch: str, replies: list[int]) -> None:
        self.shown[a.id] = a
        self.lines.append(phrase("self.inner.prior_aim", id=a.id, text=quoted(neutral(aim))))
        if sketch:
            self.sketches.append(sketch)
            self.lines.append(phrase("self.inner.draft", text=quoted(neutral(sketch))))
        self.reactions[a.id] = set(replies)
        self.lines.extend(phrase("self.inner.after_aim", id=item, aim=a.id) for item in replies)

    def reflect(self, a: c.AspirationRef, texts: dict[str, str]) -> None:
        if a.paused:
            self.lines.append(phrase("self.inner.paused", text=quoted(neutral(texts[a.experiences[-1].question]))))
        if a.support:
            self.sketches.append(texts[a.support])
        if a.question:
            self.sketches.append(texts[a.question])
            self.lines.append(phrase("self.inner.pending", text=quoted(neutral(texts[a.question]))))
        if a.inquiry:
            self.sketches.append(texts[a.inquiry.expectation])
        for result in a.experiences:
            self.sketches.extend(texts[r] for r in result.private_refs())
            if not result.pending and result != a.comparison:
                continue
            # Seuls les bilans présentés au récit sont acquittés. Les pièces restent dans l'atelier.
            if result.finding:
                finding = quoted(neutral(texts[result.finding]))
                if isinstance(result, c.Study):
                    self.lines.append(phrase("self.inner.after_reading", text=finding))
                else:
                    self.lines.append(phrase("self.inner.finding", text=finding))
            if result.assessment:
                self.lines.append(phrase("self.inner.assessment", text=quoted(neutral(texts[result.assessment]))))
            self.seen.append(result.id)

    def offer(self, a: c.AspirationRef, books: tuple[Book, ...]) -> None:
        if not books:
            return
        self.lines.extend((phrase("self.inner.opportunity", id=a.id), UNTRUSTED_NOTE))
        for book in books:
            self.offers[a.id, book.source.reading] = book.source
            self.lines.append(f"[{book.source.reading}] {book.title}")
            self.sketches.append(book.title)

    def reread(self, note: Reread, names: list[str]) -> Work:
        pair = note.reprendre, note.lecture
        support = private(note.attente, names)
        if pair not in self.offers or not support or self.copied(note.attente):
            return Work()
        return Work(support=support, selected=pair)

    def copied(self, text: str) -> bool:
        """Filet contre une reprise littérale d'ébauche dans un champ qui sort de l'atelier."""
        if not text or not self.sketches:
            return False
        words = f" {_words(text)} "
        return any(f" {part} " in words for draft in self.sketches if (part := _words(draft)))

    def develop(self, note: Direction | None, days: dict[int, int], personal: set[int], names: list[str]) -> Work:
        """Un retour tardif peut faire renoncer à son fil, sans le faire mûrir par simple relecture."""
        if not note or not set(note.souvenirs) <= personal:
            return Work()
        day = max(days.get(i, 0) for i in note.souvenirs)
        prior = self.shown.get(note.reprendre)
        if not prior and (note.reprendre or self.full or note.abandonner):
            return Work()
        support = None
        if prior and prior.paused and note.question.strip():
            support = private(note.appui, names)
            last = prior.experiences[-1]
            if not (support and any(i > last.id and days.get(i, 0) > prior.aim.day for i in note.souvenirs)):
                return Work()
        if note.abandonner and prior:
            if any(t.strip() for t in (note.cap, note.ebauche, note.partage, note.question)):
                return Work()
            if set(note.souvenirs).intersection(self.reactions[prior.id]):
                day = day or prior.aim.day
        if not day or (prior and day <= prior.aim.day and not note.abandonner):
            return Work()
        meta = c.Aspiration(revisits=note.reprendre, day=day, days=note.jours, drop=note.abandonner,
                             sources=tuple(dict.fromkeys(note.souvenirs)))
        if note.abandonner:
            return Work(meta)

        aim = private(note.cap, names)
        question = private(note.question, names)
        if not aim or (note.question.strip() and (not question or note.delai >= note.jours)):
            return Work()
        # Une piste neuve mûrit en privé avant toute tentative de partage. L'ouverture est toujours à réécrire.
        sketch = private(note.ebauche, names) if prior else None
        opening = private(note.partage, names) if prior and not self.copied(note.partage) else None
        return Work(meta, aim, sketch, opening, question, note.delai, support)


def continued(state: SelfState, event: Any) -> tuple[c.AspirationRef, ...]:
    d, inner = event.data, state.inner
    def reviewed(a: c.AspirationRef) -> c.AspirationRef:
        if a.moment:
            a = replace(a, moment=0)
        if a.pending_review and d.comparisons_seen:
            a = replace(a, experiences=tuple(
                replace(result, pending=False) if result.id in d.comparisons_seen else result
                for result in a.experiences))
        if not a.paused or not d.offered_readings or not set(a.lineage.sources) <= set(d.lineage.sources):
            return a
        offered = [(goal, seq, key) for aim, goal, seq, key in d.offered_readings
                   if aim == a.id and 0 < goal < seq < event.seq and seq > a.experiences[-1].id
                   and key and all(key != old for _, old in (*a.documents, *a.offered))]
        if not offered:
            return a
        a = replace(a, offered=(*a.offered, *((seq, key) for _, seq, key in offered))[-OFFERED:])
        if d.aspiration or not d.selected_reading or not d.support or not d.support.ref:
            return a
        for goal, seq, key in offered:
            if d.selected_reading == (a.id, seq):
                q = c.Inquiry(event.seq, 0, d.support.ref, d.voice, a.at + a.aim.days * DAY,
                              goal=goal, readings=((seq, key),), local=True)
                return replace(a, inquiry=q, attempts=a.attempts + 1, lineage=d.lineage, about=d.about)
        return a

    current = tuple(reviewed(a) for a in inner.aspirations if inner.keeper == d.keeper and a.active(event.at))
    meta = d.aspiration
    if not meta or not set(meta.sources) <= set(d.sources).intersection(d.lineage.sources):
        return current
    prior = next((a for a in current if a.id == meta.revisits), None)
    if meta.revisits and not prior:
        return current
    others = tuple(a for a in current if a != prior)
    if meta.drop:
        return others
    if len(others) >= CAPACITY or not d.aim or not d.aim.ref:
        return current
    if prior and (meta.day <= prior.aim.day or not set(prior.lineage.sources) <= set(d.lineage.sources)):
        return current
    history = (prior.id, *prior.previous)[:HISTORY] if prior else ()
    sketch = (d.sketch.ref or "") if d.sketch else (prior.sketch if prior else "")
    opening = (d.opening.ref or "") if prior and d.opening else ""
    question = (d.question.ref or "") if d.question else ""
    latest = c.AspirationRef(event.seq, d.aim.ref, sketch, opening, event.at, meta, d.lineage, d.about, history,
                             question, event.at + d.delay * DAY if question else 0, prior.experiences if prior else (),
                             documents=tuple(row for row in prior.documents if row[0] in history) if prior else (),
                             support=d.support.ref if d.support and d.support.ref else "")
    return (latest, *others)


@SELF.reducer(memory_c.REMEMBERED)
def _new_moment(state: SelfState, event, cx) -> SelfState:
    """Un signal pour relire, sans présumer du lien. Les droits et la date seront contrôlés sur le souvenir."""
    inner, d = state.inner, event.data
    if (not inner.aspirations or not inner.keeper or not d.about == d.heard_by == d.told_by == (inner.keeper,)
            or d.lie or d.secret or d.internal_only or d.sensitivity >= Sensitivity.CONFIDENCE):
        return state
    active = tuple(replace(a, moment=event.seq) if a.active(event.at) and a.paused else a
                   for a in inner.aspirations)
    return replace(state, inner=replace(inner, aspirations=active)) if active != inner.aspirations else state


@SELF.fact(c.ASPIRATIONS_FOR)
def active(s: SelfState, cx, person: str) -> tuple[c.AspirationRef, ...]:
    return tuple(a for a in s.inner.aspirations if s.inner.keeper == person and a.active(cx.now))


@SELF.reducer(rt.UTTERANCE)
def _considered(s: SelfState, e, cx) -> SelfState:
    """Une seule occasion par ouverture. La voir dans le contexte ne prouve pas qu'elle en a parlé."""
    if not s.inner.aspirations or not e.data.visible:
        return s
    seen = {i for p in e.data.provenance if (i := memory_c.cited_item(p, c.ASPIRATION_PROVENANCE))}
    if not seen:
        return s
    remaining = tuple(replace(a, opening="") if a.id in seen else a for a in s.inner.aspirations)
    return replace(s, inner=replace(s.inner, aspirations=remaining))
