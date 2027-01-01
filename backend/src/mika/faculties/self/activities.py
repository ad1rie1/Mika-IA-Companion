"""Disponibilité, choix et temps de réflexion de l’atelier privé (ADR 0459)."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from mika.contracts import affect as affect_c
from mika.contracts import body as body_c
from mika.contracts import self_ as c
from mika.faculties.self import inquiries, project_review
from mika.faculties.self.aspirations import CAPACITY, excerpt_in
from mika.faculties.self.inner import affinity_text, personal_sources, recovered_personal
from mika.faculties.self.records import Affinity, Inner
from mika.kernel.clock import MINUTE
from mika.kernel.frame import Frame
from mika.kernel.language import quoted
from mika.kernel.prompt import UNTRUSTED_NOTE, neutral
from mika.vocab.affect import FR
from mika.vocab.phrasebook import phrase


def waiting(a: c.AspirationRef, frame: Frame) -> c.Inquiry | None:
    q = a.inquiry
    return q if q and not q.reviewing and frame.now < q.until and inquiries.current(frame, q) else None


def schedule(works: tuple[c.AspirationRef, ...], frame: Frame, retry: dict[int, int]) -> list[tuple[int, c.AspirationRef]]:
    """Le calendrier donne des disponibilités. L’ordre ne départage jamais deux essais prêts."""
    budget = frame.get(c.EXPERIMENT_BUDGET)
    options = []
    for a in works:
        if a.deferred or not a.test_question or not a.active(frame.now) or not budget:
            continue
        q = waiting(a, frame)
        limit = a.limit(budget)
        if q and q.ready and a.attempts <= limit:
            due = frame.now  # la deuxième moitié de l’essai est déjà payée
        elif a.question and a.attempts < limit:
            due = max(a.due, q.until) if q else a.due
        else:
            continue
        ready = max(due, a.reconsider_at, retry.get(a.id, 0))
        if ready < a.expires_at:
            options.append((ready, a))
    return options


def testimony(a: c.AspirationRef, keeper: str, store: Any, view: Any) -> list[str] | None:
    anchors = project_review.anchors(a)
    known = recovered_personal(set(anchors), (), keeper, store)
    if not personal_sources(a.anchors, a.lineage, keeper, known, store, view):
        return None
    by_id = {k.id: k.text for k in known}
    return [by_id[i] for i in anchors] if all(by_id.get(i) for i in anchors) else None


def affinities(inner: Inner, a: c.AspirationRef, store: Any, frame: Frame) -> tuple[tuple[Affinity, str], ...]:
    return tuple((n, text) for n in inner.life.affinities if n.fits(a)
                 and (text := affinity_text(inner, inner.keeper, store, frame, n)))


@dataclass(frozen=True)
class Option:
    work: c.AspirationRef
    resume: c.Inquiry | None
    texts: dict[str, str]
    memories: list[str]
    hints: tuple[tuple[Affinity, str], ...]

    @property
    def topic(self) -> str:
        return self.texts[self.work.ref] + "\n" + self.texts[self.work.test_question]

    def lines(self, index: int, frame: Frame) -> list[str]:
        a, q = self.work, self.resume

        def show(ref: str) -> str:
            return quoted(neutral(self.texts[ref]))

        until = min(a.expires_at, q.until) if q else a.expires_at
        lines = [phrase("self.activity.option", number=index, aim=show(a.ref), question=show(a.test_question),
                        until=frame.local(until).isoformat(timespec="minutes"))]
        if q:
            lines.append(phrase("self.activity.project") if q.project_trial else phrase("self.activity.reading"))
        else:
            remaining = a.limit(frame.get(c.EXPERIMENT_BUDGET)) - a.attempts
            lines.append(phrase("self.activity.remaining", count=remaining))
        if a.support:
            lines.append(phrase("self.experiment.support", text=show(a.support)))
        if a.investment and a.funded_question == a.test_question:
            lines.append(phrase("self.experiment.investment", text=show(a.investment)))
        if last := a.comparison:
            if last.finding:
                lines.append(phrase("self.experiment.past", text=show(last.finding)))
            if last.assessment:
                lines.append(phrase("self.experiment.decision", text=show(last.assessment)))
            if last.appraisal.limitation:
                lines.append(phrase("self.experiment.missing", text=show(last.appraisal.limitation)))
        lines.extend(phrase("self.autobiography.prior", number=i, text=quoted(neutral(text)))
                     for i, (_, text) in enumerate(self.hints, 1))
        return lines


def prepare(a: c.AspirationRef, inner: Inner, store: Any, frame: Frame) -> Option | None:
    memories = testimony(a, inner.keeper, store, frame)
    if memories is None:
        return None
    resume = waiting(a, frame)
    refs = a.private_refs()
    if resume and resume.outcome:
        refs = (*refs, resume.outcome.result)
        if resume.objective:
            refs = (*refs, resume.objective)
    texts = store.content(refs)
    if not all(texts.get(r) for r in refs):
        return None
    return Option(a, resume, texts, memories, () if resume else affinities(inner, a, store, frame))


def menu(options: list[Option], frame: Frame) -> list[str]:
    mood = frame.get(affect_c.MOOD)
    lines = [phrase("self.activity.now", time=frame.local(frame.now).isoformat(timespec="minutes"),
                    feeling=FR[mood.felt], intensity=round(100 * mood.felt_intensity),
                    energy=round(100 * frame.get(body_c.ENERGY))), UNTRUSTED_NOTE]
    for i, option in enumerate(options, 1):
        lines.extend(option.lines(i, frame))
    return lines


class Choice(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    piste: int = Field(ge=0, le=CAPACITY)
    extrait: str = Field(max_length=300)
    affinite: int = Field(ge=0)
    extrait_affinite: str = Field(default="", max_length=360)
    minutes: int = Field(ge=1, le=90 * 24 * 60)

    def valid(self, options: list[Option]) -> bool:
        if bool(self.affinite) != bool(self.extrait_affinite.strip()):
            return False
        if self.piste == 0:
            return not self.extrait.strip() and not self.affinite
        if self.piste > len(options):
            return False
        option = options[self.piste - 1]
        a = option.work
        exact = self.extrait.strip()
        evidence = (option.texts[a.ref], option.texts[a.test_question])
        if not excerpt_in(exact, *evidence) or self.affinite > len(option.hints):
            return False
        return not self.affinite or excerpt_in(self.extrait_affinite, option.hints[self.affinite - 1][1])


def postpone(works: tuple[c.AspirationRef, ...], decision: c.ActivityDecision, chosen: int,
             now: int) -> tuple[c.AspirationRef, ...] | None:
    """Reporter exclusivement les versions vues. Une nouvelle piste reste libre de se présenter."""
    ids = set(decision.options)
    if len(ids) != len(decision.options) or chosen and chosen not in ids:
        return None
    seen = [a for a in works if a.id in ids]
    if len(seen) != len(ids):
        return None
    revised = {}
    for a in seen:
        if not a.active(now) or a.deferred or not a.test_question or a.reconsider_at > now:
            return None
        q = a.inquiry
        review = q and q.ready and not q.reviewing and now < q.until
        if not review and (not a.question or a.due > now):
            return None
        if a.id == chosen:
            continue
        limit = min(a.expires_at, q.until) if q and review else a.expires_at
        # Laisser une occasion de reprendre les bilans encore recevables avant leur échéance.
        requested = now + decision.minutes * MINUTE
        until = min(requested, limit - MINUTE) if limit - now > MINUTE else limit
        revised[a.id] = replace(a, reconsider_at=until)
    return tuple(revised.get(a.id, a) for a in works)
