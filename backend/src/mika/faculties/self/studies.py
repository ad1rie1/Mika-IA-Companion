"""Relire localement un extrait attesté, sans ouvrir de page ni faire de requête (ADR 0428)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from itertools import zip_longest
from typing import Any

from pydantic import ValidationError

from mika.contracts import mcp as mcp_c
from mika.contracts import memory as memory_c
from mika.contracts import rss as rss_c
from mika.contracts import self_ as c
from mika.kernel.prompt import cited
from mika.vocab.interests import reading_key
from mika.vocab.privacy import Sensitivity

# Une place par document. On borne aussi les lectures du journal avant de préparer le contexte.
TITLES = 8
EXCERPT = 1800


@dataclass(frozen=True, slots=True)
class Source:
    goal: int
    reading: int
    document: int

    def available(self, view: Any) -> bool:
        return self in sources(view)


@dataclass(frozen=True, slots=True)
class Book:
    source: Source
    title: str
    excerpt_ref: str

    def excerpt(self, store: Any) -> str:
        # Les positions de la preuve sont relatives au texte original conservé.
        return (store.content([self.excerpt_ref]).get(self.excerpt_ref) or "")[:EXCERPT]


def sources(view: Any) -> Iterator[Source]:
    """Une lecture par intérêt avant d'en proposer une deuxième du même bilan."""
    steps = [i.latest for i in view.get(c.INTERESTS) if i.follow and not i.about and i.latest]
    for row in zip_longest(*(reversed(step.readings) for step in steps)):
        for step, reading in zip(steps, row, strict=True):
            if reading:
                yield Source(step.goal, *reading)


def opportunities(view: Any, aim: c.AspirationRef, budget: int) -> Iterator[Source]:
    """Une lecture personnelle, postérieure à cette pause ou intuition et inédite pour ce fil."""
    after = aim.reading_after
    if not after or aim.attempts >= aim.limit(budget) or not aim.active(view.now):
        return
    if aim.inquiry and not aim.inquiry.reviewing and any(
            Source(aim.inquiry.goal, seq, key).available(view) for seq, key in aim.inquiry.readings):
        return
    seen = aim.offered_or_studied
    for interest in view.get(c.INTERESTS):
        # Le parcours inclut le dernier bilan. Seules ses lectures postérieures à ce point de départ sont candidates.
        if last := interest.latest:
            count = len(last.readings) + len(last.withdrawal_readings)
            seen.update(interest.documents[:-count] if count else interest.documents)
            seen.update(key for seq, key in last.readings if seq <= after)
            seen.update(key for _, key in last.withdrawal_readings)
    for source in sources(view):
        if (0 < source.goal < source.reading and source.reading > after
                and source.document and source.document not in seen):
            yield source


def shelf(view: Any, store: Any, aim: c.AspirationRef) -> tuple[Book, ...]:
    """Le premier appel ne reçoit que les titres. L'extrait est lu après le choix et l'attente de Mika."""
    return books_from(sources(view), store, aim)


def books_from(candidates: Iterator[Source], store: Any, aim: c.AspirationRef | None = None) -> tuple[Book, ...]:
    used = aim.known_documents if aim else set()
    choices = {}
    for source in candidates:
        if source.document in used:
            continue
        choices[source.reading] = source
        if len(choices) >= TITLES * 3:
            break
    if not choices:
        return ()
    valid = {}
    for event in store.get_events(tuple(choices)):
        if event.type not in (rss_c.READ.name, mcp_c.CONSULTED.name):
            continue
        try:
            d = memory_c.Reading.model_validate_json(event.data)
        except ValidationError:
            continue
        source = choices[event.seq]
        if (d.goal != source.goal or not d.title.ref or not d.personal_document(rss=event.type == rss_c.READ.name)
                or max(d.title.level, d.excerpt.level) > Sensitivity.ANODYNE
                or reading_key(d.source, d.ref, d.document) != source.document):
            continue
        valid[event.seq] = d.title.ref, d.excerpt.ref
    titles = store.content([title for title, _ in valid.values()]) if valid else {}
    books = []
    for seq, source in choices.items():
        if seq not in valid or source.document in used:
            continue
        title_ref, excerpt_ref = valid[seq]
        if title := (titles.get(title_ref) or "").strip():
            books.append(Book(source, cited(title, 180, note=False), excerpt_ref))
            used.add(source.document)
            if len(books) == TITLES:
                break
    return tuple(books)
