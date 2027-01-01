"""Une expérience d’un autre fil peut éclairer le choix privé, jamais servir de preuve du nouvel essai."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from mika.contracts import self_ as c
from mika.faculties.self import encounters
from mika.faculties.self.faculty import SELF, SelfState
from mika.faculties.self.inner import personal_sources, recovered_personal
from mika.faculties.self.records import WorkMemory
from mika.faculties.self.work_memory import Result, passage, results
from mika.kernel.language import quoted
from mika.kernel.prompt import UNTRUSTED_NOTE, neutral
from mika.vocab.phrasebook import phrase
from mika.vocab.words import stems

SHOWN = 8


class Recall(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    bilan: int = Field(ge=0, le=SHOWN)
    extrait: str = Field(max_length=360)

    def match(self, options: tuple[Result, ...]) -> Result | None:
        if not 1 <= self.bilan <= len(options):
            return None
        item = options[self.bilan - 1]
        quote = self.extrait.strip()
        return item if len(quote) >= 12 and (quote in item.text or quote in item.observation) else None


@SELF.fact(c.WORK_HISTORY)
def history(s: SelfState, cx) -> tuple[WorkMemory, ...]:
    return () if s.inner.masked or s.inner.stale else s.inner.life.history


def eligible(w: WorkMemory, a: c.AspirationRef, now: int) -> bool:
    """Aucune dépendance ni personne nouvelle. Écarter les pièces du même fil et ses inspirations."""
    origin = a.inspiration
    if origin and w.id in (origin.encounter, origin.discovery, *origin.results):
        return False
    return (0 < w.at <= now and w.id not in a.recalled and w.id != a.id
            and not w.lineage.internal_only and bool(w.pieces) and bool(w.finding or w.observation)
            and set(w.roots).isdisjoint(a.roots) and set(w.documents).isdisjoint(a.known_documents)
            and set(w.lineage.sources) <= set(a.lineage.sources)
            and set(w.lineage.requirements) <= set(a.lineage.requirements)
            and set(w.about) <= set(a.about))


@SELF.reducer(c.WORK_RECALLED)
def recalled(s: SelfState, e, cx) -> SelfState:
    d, inner = e.data, s.inner
    a = next((work for work in inner.aspirations if work.id == d.aspiration), None)
    if (not a or not a.active(e.at) or a.inquiry or not a.test_question or not a.attempt
            or a.attempt != d.attempt or a.recalled_at == d.attempt or not 0 < d.source < d.attempt < e.seq
            or not any(w.id == d.source and eligible(w, a, e.at) for w in history(s, cx))):
        return s
    revised = replace(a, recalled=(*a.recalled, d.source)[-128:], recalled_at=d.attempt)
    return replace(s, inner=replace(inner, aspirations=tuple(revised if v == a else v for v in inner.aspirations)))


def readable(work: tuple[WorkMemory, ...], keeper: str, view: Any, store: Any) -> dict[int, Result]:
    ids = {i for w in work for i in w.anchors}
    known = recovered_personal(ids, (), keeper, store)
    present = {k.id for k in known}
    allowed = tuple(w for w in work if present.issuperset(w.anchors)
                    and personal_sources(w.anchors, w.lineage, keeper, known, store, view))
    trials = tuple(w for w in allowed if not w.encounter)
    found = results(trials, {w.id: w.at for w in trials}, store, partial=True)
    for w in allowed:
        if (x := w.encounter) and encounters.available(x, view) and (text := encounters.report(x, store)):
            found[w.id] = Result(w.id, w.at, w.pieces, w.method, "", text, "")
    return found


def read(w: WorkMemory, keeper: str, view: Any, store: Any) -> Result | None:
    return readable((w,), keeper, view, store).get(w.id)


def candidates(history: tuple[WorkMemory, ...], a: c.AspirationRef, keeper: str,
               view: Any, store: Any, topic: str) -> tuple[Result, ...]:
    """Des mots communs peuvent aider. Garder aussi des époques éloignées, même sans mot en commun."""
    pool = tuple(w for w in history if w.id < a.attempt and eligible(w, a, view.now))
    return shortlist(list(readable(pool, keeper, view, store).values()), topic, SHOWN)


def shortlist(options: list[Result], topic: str, limit: int) -> tuple[Result, ...]:
    wanted = stems(topic)
    options.sort(key=lambda i: (len(wanted & stems(i.text + " " + i.observation)), i.born_at, i.id), reverse=True)
    chosen: list[Result] = []
    used: set[str] = set()
    while options and len(chosen) < limit:
        if len(chosen) >= limit // 2:
            options.sort(key=lambda i: min(abs(i.born_at - p.born_at) for p in chosen), reverse=True)
        item = options.pop(0)
        if used.isdisjoint(item.sources):
            chosen.append(item)
            used.update(item.sources)
    return tuple(chosen)


def menu(frame: Any, topic: str, options: tuple[Result, ...]) -> list[str]:
    return [UNTRUSTED_NOTE, quoted(neutral(topic)), *(
        phrase("self.experiment.earlier", number=n, day=frame.local(item.born_at).date().isoformat(),
               text=passage(item)) for n, item in enumerate(options, 1))]
