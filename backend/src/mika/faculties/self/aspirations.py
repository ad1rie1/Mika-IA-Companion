"""Des aspirations sans catalogue, écrites et travaillées par sa propre voix (ADR 0417)."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from mika.contracts import expression as expression_c
from mika.contracts import memory as memory_c
from mika.contracts import runtime as rt
from mika.contracts import self_ as c
from mika.faculties.self.faculty import SELF, SelfState
from mika.faculties.self.records import Inner, Life
from mika.faculties.self.studies import Book
from mika.faculties.self.work_memory import Result, passage
from mika.faculties.self.writings import drawing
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
    parole: int = Field(default=0, ge=0, description=phrase("self.inner.fields.spoken"))
    decouverte: int = Field(default=0, ge=0, description=phrase("self.inner.fields.discovery"))
    extrait: str = Field(default="", max_length=240, description=phrase("self.inner.fields.excerpt"))
    bilan_essai: int = Field(default=0, ge=0, description=phrase("self.inner.fields.assessment"))
    bilan_projet: int = Field(default=0, ge=0, description=phrase("self.inner.fields.project_review"))
    ceder: int = Field(default=0, ge=0, description=phrase("self.inner.fields.donate"))
    relier: list[Annotated[int, Field(gt=0)]] = Field(default_factory=list, max_length=2,
                                                      description=phrase("self.inner.fields.connect"))
    abandonner: bool = Field(default=False, description=phrase("self.inner.fields.drop_aim"))
    cap: str = Field(default="", max_length=360, description=phrase("self.inner.fields.aim"))
    ebauche: str = Field(default="", max_length=600, description=phrase("self.inner.fields.sketch"))
    partage: str = Field(default="", max_length=200, description=phrase("self.inner.fields.opening"))
    question: str = Field(default="", max_length=300, description=phrase("self.inner.fields.question"))
    appui: str = Field(default="", max_length=600, description=phrase("self.inner.fields.support"))
    delai: int = Field(default=1, ge=1, le=90, description=phrase("self.inner.fields.delay"))
    jours: int = Field(default=30, ge=1, le=90, description=phrase("self.inner.fields.horizon"))
    souvenirs: list[Annotated[int, Field(gt=0)]] = Field(max_length=6,
                                                         description=phrase("self.inner.fields.aim_sources"))


class Reread(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    reprendre: int = Field(gt=0, description=phrase("self.inner.fields.resume"))
    lecture: int = Field(gt=0, description=phrase("self.inner.fields.reading"))
    attente: str = Field(min_length=1, max_length=300, description=phrase("self.inner.fields.expectation"))
    question: str = Field(default="", max_length=300, description=phrase("self.inner.fields.first_question"))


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
    transfer: c.Transfer | None = None
    maturation: c.Maturation | None = None


def private(text: str, names: list[str], *, layout: bool = False) -> Content | None:
    raw = visible(text)
    clean = untagged(raw)
    if layout:
        # Le nettoyage de la voix resserre les espaces. Ne restaurer que des blancs, jamais une balise.
        if raw.split() == clean.split():
            clean = raw
        clean = "\n".join(line.rstrip() for line in clean.splitlines()).strip("\n")
    else:
        clean = " ".join(clean.split())
    if not (any(ch.isalnum() for ch in clean) or layout and drawing(clean)) or mentions(" ".join(clean.split()), names):
        return None
    return Content.of(clean, level=int(Sensitivity.PERSONAL))


def _words(text: str) -> str:
    return " ".join(re.findall(r"\w+", fold(untagged(visible(text)))))


def excerpt_in(excerpt: str, *texts: str) -> bool:
    """Même exigence pour éclairer son parcours et pour en tirer une nouvelle direction."""
    return (len(excerpt) >= 8 and any(ch.isalnum() for ch in excerpt)
            and any(excerpt in " ".join(text.split()) for text in texts))


def discovery(a: c.AspirationRef, life: Life, review: c.Maturation) -> bool:
    """Le dernier bilan de cette version doit encore avoir sa trace dans le vécu de l’atelier."""
    last = a.comparison
    return bool(last and last.id == review.assessment and any(
        w.id == last.id and w.anchors == a.anchors and w.lineage == a.lineage and w.about == a.about
        and (w.finding or w.observation) and (w.finding, w.observation) == (last.finding, last.appraisal.observation)
        for w in life.work))


def can_lend(a: c.AspirationRef | None, review: c.Maturation) -> bool:
    """Un ancien constat reste utile même si sa version n’a plus la main sur le budget."""
    return bool(a and a.id == review.aspiration and a.comparison and a.comparison.id == review.assessment
                and not (a.pending_review or a.attempt or a.inquiry or a.withheld))


def can_redirect(a: c.AspirationRef, budget: int, due: int) -> bool:
    return not a.recall_budget and not a.deferred and a.attempts < a.limit(budget) and a.active(due)


def revisable(a: c.AspirationRef) -> c.ProjectExperience | None:
    """Seul le dernier bilan inédit de cette version peut changer son cap sans nouveau souvenir."""
    last = a.comparison
    if (isinstance(last, c.ProjectExperience) and last.aspiration == a.id and last.pending
            and not a.attempt and not a.inquiry):
        return last
    return None


def maturation(a: c.AspirationRef, budget: int) -> c.Maturation | None:
    """Une seule occasion de reconsidérer ce qui compte, au premier récit qui voit ce bilan."""
    last = a.comparison
    if not last or not last.pending or last.id <= a.id or not last.assessment or a.attempt or a.inquiry:
        return None
    return c.Maturation(aspiration=a.id, assessment=last.id, budget=budget)


def can_try(a: c.AspirationRef, budget: int, due: int) -> bool:
    return a.paused and a.attempts < a.limit(budget) and a.active(due)


def independent(works: tuple[c.AspirationRef, ...]) -> bool:
    """Deux fils, et non deux usages du même souvenir ni une idée et l'une de ses origines."""
    if len(works) != 2:
        return False
    a, b = works
    return set(a.roots).isdisjoint(b.roots) and set(a.anchors).isdisjoint(b.anchors)


def assessed_together(works: tuple[c.AspirationRef, ...]) -> bool:
    """Chaque bilan porte sur la version actuelle. Au moins un n'a pas encore été relu."""
    return (independent(works)
            and all((r := a.comparison) and r.id > a.id and r.assessment for a in works)
            and any(a.experiences[-1].pending for a in works))


def later(works: tuple[c.AspirationRef, ...], item: int, day: int) -> bool:
    return all(item > a.id and day > a.aim.day for a in works)


def transfers(works: tuple[c.AspirationRef, ...], budget: int,
              sleeping: tuple[c.AspirationRef, ...] = ()) -> dict[tuple[int, int], c.Transfer]:
    """Un nouveau bilan offre un choix entre deux versions disponibles, jamais une rallonge automatique."""
    if not budget:
        return {}
    donors, recipients = [], []
    for a in works:
        last = a.comparison
        if not last or last.id <= a.id or not last.assessment or a.attempt or a.inquiry or a.recall_budget or a.deferred:
            continue
        if a.paused and a.attempts < a.limit(budget):
            donors.append(a)
        elif a.question and a.attempts == a.limit(budget) and a.due and a.active(a.due):
            recipients.append(a)
    if len(works) < CAPACITY:
        recipients.extend(a for a in sleeping if a.unfinished and not a.deferred and a.attempts == a.limit(budget))
    choices = {}
    for donor in donors:
        for target in recipients:
            left, right = donor.experiences[-1], target.experiences[-1]
            recall = target in sleeping
            if recall and (not left.pending or left.id <= right.id or not independent((donor, target))):
                continue
            if left.pending or right.pending:
                choices[donor.id, target.id] = c.Transfer(donor=donor.id, recipient=target.id,
                                                         assessments=(left.id, right.id), budget=budget, recall=recall)
    return choices


def origin(inspiration: c.Inspiration, reason: str) -> str:
    if inspiration.encounter:
        return phrase("self.inner.from_encounter", text=reason)
    if inspiration.perspective:
        return phrase("self.inner.from_perspective", text=reason)
    if inspiration.discovery:
        return phrase("self.inner.from_discovery", text=reason)
    return phrase("self.inner.connection", text=reason)


def bearings(result: c.Comparison | c.Study | c.ProjectExperience | c.Deferral,
             show: Callable[[str], str]) -> list[str]:
    """Toujours relire le constat avec le type de pièce qui le fonde, y compris dans le récit."""
    lines = []
    if isinstance(result, c.Deferral):
        note = result
        lines.append(phrase("self.experiment.deferred", text=show(result.question)))
    else:
        note = result.appraisal
        if note.observation:
            text = show(note.observation)
            if isinstance(result, c.ProjectExperience):
                lines.append(phrase("self.experiment.on_file", number=result.artifact, text=text) if result.artifact
                             else phrase("self.experiment.on_report", text=text))
            elif isinstance(result, c.Study):
                lines.append(phrase("self.experiment.on_reading", text=text))
            elif result.medium == "drawing":
                lines.append(phrase("self.experiment.on_picture", text=text))
            elif result.medium == "calculation":
                lines.append(phrase("self.experiment.on_numbers", text=text))
            else:
                lines.append(phrase("self.experiment.on_pair", text=text))
    if note.hypothesis:
        lines.append(phrase("self.experiment.supposed", text=show(note.hypothesis)))
    if note.limitation:
        lines.append(phrase("self.experiment.missing", text=show(note.limitation)))
    return lines


@dataclass
class Workshop:
    """Ce qui lui a réellement été montré. Les textes en clair ne vivent que le temps de l'appel."""

    full: bool = False
    offered_message: int = 0
    offer_day: int = 0
    lines: list[str] = field(default_factory=list)
    shown: dict[int, c.AspirationRef] = field(default_factory=dict)
    resting: dict[int, c.AspirationRef] = field(default_factory=dict)
    unfinished: set[int] = field(default_factory=set)
    aims: dict[int, str] = field(default_factory=dict)
    assessments: dict[int, str] = field(default_factory=dict)
    reviews: dict[int, c.Maturation] = field(default_factory=dict)
    encounters: dict[int, str] = field(default_factory=dict)
    discoveries: dict[int, tuple[c.Maturation, tuple[str, ...], int]] = field(default_factory=dict)
    view_seen: int = 0
    displayed: dict[int, int] = field(default_factory=dict)  # bilan → fil où le constat a déjà été montré
    readings: dict[tuple[int, str, str], int] = field(default_factory=dict)
    reactions: dict[int, set[int]] = field(default_factory=dict)
    sketches: list[str] = field(default_factory=list)
    seen: list[int] = field(default_factory=list)
    offers: dict[Book, list[int]] = field(default_factory=dict)
    choices: dict[tuple[int, int], c.Transfer] = field(default_factory=dict)

    def show(self, a: c.AspirationRef, aim: str, sketch: str, replies: list[int]) -> None:
        self.shown[a.id] = a
        self.aims[a.id] = _words(aim)
        self.sketches.append(aim)
        self.lines.append(phrase("self.inner.prior_aim", id=a.id, text=quoted(neutral(aim))))
        if sketch:
            self.sketches.append(sketch)
            self.lines.append(phrase("self.inner.draft", text=quoted(neutral(sketch))))
        self.reactions[a.id] = set(replies)
        self.lines.extend(phrase("self.inner.after_aim", id=item, aim=a.id) for item in replies)

    def hesitation(self, a: c.AspirationRef, texts: dict[str, str]) -> None:
        if a.deferral:
            self.sketches.extend(texts[r] for r in a.deferral.private_refs())
            self.lines.extend(bearings(a.deferral, lambda r: quoted(neutral(texts[r]))))

    def reflect(self, a: c.AspirationRef, texts: dict[str, str]) -> tuple[str, ...]:
        """Renvoyer uniquement les passages du dernier bilan effectivement présentés à sa voix."""
        evidence = ()
        if a.kept:
            self.sketches.append(texts[a.kept.ref])
            if a.kept.program:
                self.sketches.append(texts[a.kept.program])
        if a.paused:
            self.lines.append(phrase("self.inner.paused", text=quoted(neutral(texts[a.experiences[-1].question]))))
        if a.inspiration:
            reason = texts[a.inspiration.reason]
            self.sketches.append(reason)
            self.lines.append(origin(a.inspiration, quoted(neutral(reason))))
        if a.support:
            self.sketches.append(texts[a.support])
            self.reason(texts[a.support])
        if a.investment:
            reason = texts[a.investment]
            self.sketches.append(reason)
            if a.comparison and a.comparison.question == a.funded_question:
                self.lines.append(phrase("self.inner.previous_investment", text=quoted(neutral(reason))))
        if a.question:
            self.sketches.append(texts[a.question])
            self.lines.append(phrase("self.inner.pending", text=quoted(neutral(texts[a.question]))))
        if a.inquiry:
            self.sketches.append(texts[a.inquiry.expectation])
            if a.inquiry.question:
                self.sketches.append(texts[a.inquiry.question])
        for result in a.experiences:
            self.sketches.extend(texts[r] for r in result.private_refs())
            if not result.pending and result != a.comparison:
                continue
            # Seuls les bilans présentés au récit sont acquittés. Une lecture identique n’est racontée qu’une fois.
            self.seen.append(result.id)
            assessment = _words(texts[result.assessment]) if result.assessment else ""
            if result == a.comparison and assessment:
                self.assessments[a.id] = assessment
            if isinstance(result, c.Study) and assessment:
                key = result.document, _words(texts[result.finding]) if result.finding else "", assessment
                prior = self.readings.setdefault(key, a.id)
                if prior != a.id:
                    self.lines.append(phrase("self.inner.same_observation", id=prior))
                    continue
            if isinstance(result, c.Comparison) and result.medium != "writing":
                self.lines.append(phrase(f"self.autobiography.methods.{result.medium}"))
            elif isinstance(result, c.Comparison) and result.version > 1:
                self.lines.append(phrase("self.inner.reworked", before=result.version - 1, after=result.version))
            self.displayed[result.id] = a.id
            if result == a.comparison:
                evidence = tuple(texts[r] for r in (result.finding, result.appraisal.observation) if r)
            self.lines.extend(bearings(result, lambda r: quoted(neutral(texts[r]))))
            if result.finding:
                finding = quoted(neutral(texts[result.finding]))
                if isinstance(result, c.Study):
                    self.lines.append(phrase("self.inner.after_reading", text=finding))
                else:
                    self.lines.append(phrase("self.inner.finding", text=finding))
            if result.assessment:
                self.lines.append(phrase("self.inner.assessment", text=quoted(neutral(texts[result.assessment]))))

        self.hesitation(a, texts)
        if a.withheld:
            self.lines.append(phrase("self.experiment.withheld"))
        if result := revisable(a):
            self.lines.append(phrase("self.inner.project_revision", aim=a.id, review=result.id))
        return evidence

    def recall(self, a: c.AspirationRef, texts: dict[str, str], *, personal: bool) -> None:
        """Une question reste reconnaissable sans devenir une tâche à exécuter."""
        last = a.experiences[-1]
        if a.id in self.resting:
            self.displayed[last.id] = a.id
            if a.paused:
                self.sketches.extend(texts.values())
                self.lines.append(phrase("self.inner.resting", id=a.id, text=quoted(neutral(texts[a.ref])),
                                         result=quoted(neutral(texts[last.assessment]))))
                self.lines.extend(bearings(last, lambda r: quoted(neutral(texts[r]))))
                if a.support:
                    self.reason(texts[a.support])
                return
            self.lines.append(phrase("self.inner.former", id=a.id, text=quoted(neutral(texts[a.ref]))))
            self.sketches.extend(texts.values())
            if a.support:
                self.reason(texts[a.support])
            self.lines.append(phrase("self.inner.pending", text=quoted(neutral(texts[a.question]))))
            self.lines.append(phrase("self.inner.assessment", text=quoted(neutral(texts[last.assessment]))))
            self.lines.extend(bearings(last, lambda r: quoted(neutral(texts[r]))))
            self.hesitation(a, texts)
            self.assessments[a.id] = _words(texts[last.assessment])
            self.seen.append(last.id)
        if personal:
            self.unfinished.add(a.id)
            self.lines.append(phrase("self.inner.return_to", id=a.id))

    def reason(self, text: str) -> None:
        self.lines.append(phrase("self.inner.reason", text=quoted(neutral(text))))

    def offer_review(self, a: c.AspirationRef, budget: int, now: int, life: Life, evidence: tuple[str, ...]) -> None:
        review = maturation(a, budget)
        if not review or review.assessment not in self.seen or a.id not in self.assessments:
            return
        self.reviews[a.id] = review
        self.lines.append(phrase("self.inner.mature", aim=a.id, review=review.assessment))
        if can_try(a, budget, now + DAY):
            days = (a.expires_at - now - 1) // DAY
            self.lines.append(phrase("self.inner.further", days=days))

        if evidence and not self.full and discovery(a, life, review):
            self.discoveries[review.assessment] = review, evidence, 0
            self.lines.append(phrase("self.inner.discover", review=review.assessment))
            self.funding(a, budget, now)

    def funding(self, a: c.AspirationRef | None, budget: int, now: int) -> None:
        if a and can_redirect(a, budget, now + DAY):
            self.lines.append(phrase("self.inner.redirect", aim=a.id, left=a.limit(budget) - a.attempts,
                                     days=(a.expires_at - now - 1) // DAY))
        else:
            self.lines.append(phrase("self.inner.idea_only"))

    def reconsider(self, review: c.Maturation, result: Result, day: str, now: int) -> None:
        """Le souhait n'entre jamais dans les extraits recevables. Pas de second acquittement du bilan."""
        self.sketches.extend(t for t in (result.text, result.observation, result.limitation) if t)
        self.lines.append(phrase("self.inner.dated", day=day, review=result.id))
        if shown := self.displayed.get(result.id):
            self.lines.append(phrase("self.inner.already_shown", aim=shown))
            # Une piste endormie a rendu le constat et sa limite, sans l’impression personnelle.
            if shown in self.resting and result.text:
                self.lines.append(phrase("self.autobiography.feeling", text=quoted(neutral(result.text))))
        else:
            self.lines.append(passage(result))
        if self.full:
            return
        evidence = tuple(t for t in (result.text, result.observation) if t)
        self.discoveries[result.id] = review, evidence, self.view_seen
        self.lines.append(phrase("self.inner.late", review=result.id))
        parent = self.shown.get(review.aspiration)
        self.funding(parent if can_lend(parent, review) else None, review.budget, now)

    def discover(self, note: Direction, names: list[str], now: int, today: int) -> Work:
        offered = self.discoveries.get(note.decouverte)
        own = self.encounters.get(note.decouverte)
        if (self.full or not (offered or own) or note.reprendre or note.bilan_essai or note.souvenirs or note.abandonner
                or note.relier or note.ceder or note.parole or note.bilan_projet
                or note.ebauche.strip() or note.partage.strip()):
            return Work()
        evidence = offered[1] if offered else (own or "",)
        if not excerpt_in(" ".join(note.extrait.split()), *evidence):
            return Work()
        aim, support = private(note.cap, names), private(note.appui, names)
        question = private(note.question, names)
        words = [t for t in (note.cap, note.appui, note.question) if t.strip()]
        if not aim or not support or len({_words(t) for t in words}) != len(words) or any(map(self.copied, words)):
            return Work()
        if not offered:
            if note.question.strip() and (not question or note.delai >= note.jours):
                return Work()
            meta = c.Aspiration(revisits=0, day=today, days=note.jours, sources=(), encounter=note.decouverte)
            return Work(meta, aim, question=question, delay=note.delai, support=support)
        review, _, perspective = offered
        parent = self.shown.get(review.aspiration)
        if note.question.strip() and (not question or note.delai >= note.jours or not parent
                                      or (perspective and not can_lend(parent, review))
                                      or not can_redirect(parent, review.budget, now + note.delai * DAY)):
            return Work()
        meta = c.Aspiration(revisits=0, day=today, days=note.jours, sources=(), discovery=review,
                            perspective=perspective)
        return Work(meta, aim, question=question, delay=note.delai, support=support)

    def mature(self, note: Direction, names: list[str], now: int) -> Work:
        review = self.reviews.get(note.reprendre)
        if (not review or note.bilan_essai != review.assessment or note.souvenirs or note.abandonner
                or note.relier or note.ceder or note.parole or note.bilan_projet
                or any(t.strip() for t in (note.cap, note.ebauche, note.partage))):
            return Work()
        reason = private(note.appui, names)
        if not reason or self.copied(note.appui):
            return Work()
        question = None
        if note.question.strip():
            a = self.shown[note.reprendre]
            question = private(note.question, names)
            if (not question or not can_try(a, review.budget, now + note.delai * DAY)
                    or self.copied(note.question) or _words(note.question) == _words(note.appui)):
                return Work()
        return Work(maturation=review, support=reason, question=question, delay=note.delai)

    def revise(self, note: Direction, names: list[str]) -> Work:
        prior = self.shown.get(note.reprendre)
        if (not prior or not (last := revisable(prior)) or last.id != note.bilan_projet or last.id not in self.seen
                or note.souvenirs or note.relier or note.ceder or note.abandonner
                or any(t.strip() for t in (note.ebauche, note.question, note.partage, note.appui))
                or self.copied(note.cap) or _words(note.cap) in self.aims.values()):
            return Work()
        aim = private(note.cap, names)
        if not aim:
            return Work()
        meta = c.Aspiration(revisits=prior.id, project_review=last.id, day=prior.aim.day,
                            days=prior.aim.days, sources=prior.aim.sources)
        return Work(meta, aim)

    def offer(self, a: c.AspirationRef, books: tuple[Book, ...]) -> None:
        if books and not a.paused:
            self.lines.append(phrase("self.inner.first_reading", id=a.id))
        for book in books:
            self.offers.setdefault(book, []).append(a.id)

    def reread(self, note: Reread, names: list[str]) -> Work:
        pair = note.reprendre, note.lecture
        support = private(note.attente, names)
        if not any(note.reprendre in ids and book.source.reading == note.lecture for book, ids in self.offers.items()):
            return Work()
        if not support or self.copied(note.attente):
            return Work()
        if self.shown[note.reprendre].paused:
            return Work() if note.question.strip() else Work(support=support, selected=pair)
        question = private(note.question, names)
        if not question or self.copied(note.question) or _words(note.question) == _words(note.attente):
            return Work()
        return Work(question=question, support=support, selected=pair)

    def copied(self, text: str) -> bool:
        """Filet contre une reprise littérale d'ébauche dans un champ qui sort de l'atelier."""
        if not text or not self.sketches:
            return False
        words = f" {_words(text)} "
        for draft in self.sketches:
            if any(ch.isalnum() for ch in draft):
                if (part := _words(draft)) and f" {part} " in words:
                    return True
            elif drawing(draft) and " ".join(draft.split()) in " ".join(text.split()):
                return True
        return False

    def distinct_assessments(self) -> bool:
        # Les textes effaçables sont comparés à la lecture, sans conserver d’empreinte au journal.
        return (assessed_together(tuple(self.shown.values()))
                and len({self.assessments.get(i) for i in self.shown if self.assessments.get(i)}) == 2)

    def consider(self, available: dict[tuple[int, int], c.Transfer], now: int) -> None:
        self.choices = {pair: choice for pair, choice in available.items() if all(i in self.assessments for i in pair)}
        if not self.choices:
            return
        self.lines.append(phrase("self.inner.invest"))
        for (donor, recipient), choice in sorted(self.choices.items()):
            source = self.shown[donor]
            target = self.resting[recipient] if choice.recall else self.shown[recipient]
            until = target.rest_until if choice.recall else target.expires_at
            self.lines.append(phrase("self.inner.transfer", donor=donor, recipient=recipient,
                                     remaining=source.limit(choice.budget) - source.attempts - 1,
                                     tried=target.attempts, days=(until - now + DAY - 1) // DAY))

    def invest(self, note: Direction, names: list[str]) -> Work:
        choice = self.choices.get((note.ceder, note.reprendre))
        if (not choice or note.souvenirs or note.relier or note.abandonner
                or any(t.strip() for t in (note.cap, note.ebauche, note.partage, note.question))):
            return Work()
        reason = private(note.appui, names)
        return Work(support=reason, transfer=choice) if reason else Work()

    def possibilities(self, days: dict[int, int]) -> None:
        # Un titre peut éclairer plusieurs pistes. Ne lui donner qu'une place dans le récit.
        groups: dict[tuple[int, ...], list[str]] = {}
        for book, ids in self.offers.items():
            groups.setdefault(tuple(ids), []).append(f"[{book.source.reading}] {book.title}")
            self.sketches.append(book.title)
        for group, titles in groups.items():
            self.lines.extend((phrase("self.inner.opportunity", ids=", ".join(map(str, group))), UNTRUSTED_NOTE, *titles))
        works = tuple(self.shown.values())
        if days and works and not self.full:
            self.lines.append(phrase("self.inner.distinguish"))
        if self.full or not independent(works):
            return
        a, b = (w.comparison for w in works)
        if isinstance(a, c.Study) and isinstance(b, c.Study) and (a.reading == b.reading or a.document == b.document):
            self.lines.append(phrase("self.inner.common_reading"))
        if any(later(works, i, day) for i, day in days.items()):
            self.lines.append(phrase("self.inner.connect"))
        elif self.distinct_assessments():
            self.lines.append(phrase("self.inner.connect_reviews"))

    def connect(self, note: Direction, days: dict[int, int], names: list[str], today: int) -> Work:
        works = tuple(self.shown.values())
        if (self.full or note.ceder or note.reprendre or note.abandonner or not independent(works)
                or set(note.relier) != set(self.shown) or note.ebauche.strip() or note.partage.strip()):
            return Work()
        sources = tuple(dict.fromkeys(note.souvenirs))
        if sources:
            if not all(later(works, i, days.get(i, 0)) for i in sources):
                return Work()
            day = max(days[i] for i in sources)
        else:
            if not self.distinct_assessments() or note.question.strip():
                return Work()
            day = today
        aim, support = private(note.cap, names), private(note.appui, names)
        question = private(note.question, names)
        if (not aim or not support or self.copied(note.cap) or self.copied(note.question)
                or _words(note.appui) in (_words(note.cap), _words(note.question))
                or (note.question.strip() and (not question or note.delai >= note.jours))):
            return Work()
        meta = c.Aspiration(revisits=0, day=day, days=note.jours, sources=sources, parents=tuple(note.relier))
        return Work(meta, aim, question=question, delay=note.delai, support=support)

    def develop(self, note: Direction | None, days: dict[int, int], personal: set[int], names: list[str]) -> Work:
        """Un retour tardif peut faire renoncer à son fil, sans le faire mûrir par simple relecture."""
        if not note or note.relier or note.ceder or not note.souvenirs or not set(note.souvenirs) <= personal:
            return Work()
        day = max(days.get(i, 0) for i in note.souvenirs)
        if note.parole:
            if (note.parole != self.offered_message or note.reprendre or note.abandonner or not note.question.strip()
                    or note.partage.strip()):
                return Work()
            day = self.offer_day
        dormant = self.resting.get(note.reprendre)
        prior = dormant or self.shown.get(note.reprendre)
        returning = note.reprendre in self.unfinished and not note.abandonner
        if dormant and (self.full or note.abandonner or note.partage.strip()
                        or (dormant.unfinished and not returning) or (not returning and not note.question.strip())):
            return Work()
        if not prior and (note.reprendre or self.full or note.abandonner):
            return Work()
        support = private(note.appui, names)
        if support and (Workshop(sketches=[note.ebauche]).copied(note.appui)
                        or _words(note.appui) in (_words(note.question), _words(note.cap))):
            support = None
        if note.parole and not support:
            return Work()
        if returning and (note.partage.strip() or note.delai >= note.jours):
            return Work()
        if prior and (returning or prior.paused and note.question.strip()):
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
        meta = c.Aspiration(revisits=note.reprendre, day=day, days=note.jours, drop=note.abandonner, utterance=note.parole,
                             continuation=prior.experiences[-1].id if returning and prior else 0,
                             sources=tuple(dict.fromkeys(note.souvenirs)))
        if note.abandonner:
            return Work(meta)

        aim = private(note.cap, names)
        question = private(note.question, names)
        # Le même cap peut mûrir dans son propre fil, sans ouvrir de nouvelles places ni de nouveaux budgets.
        direction = _words(note.cap)
        if (not aim or any(direction == cap for ident, cap in self.aims.items() if ident != note.reprendre)
                or (note.question.strip() and (not question or note.delai >= note.jours))):
            return Work()
        # Une piste neuve mûrit en privé avant toute tentative de partage. L'ouverture est toujours à réécrire.
        sketch = private(note.ebauche, names, layout=True) if prior else None
        opening = private(note.partage, names) if prior and not self.copied(note.partage) else None
        return Work(meta, aim, sketch, opening, question, note.delai, support)


def _retains(a: c.AspirationRef | c.SelfView, d: c.InnerNarrated) -> bool:
    return (set(a.lineage.sources) <= set(d.lineage.sources)
            and set(a.lineage.requirements) <= set(d.lineage.requirements)
            and set(a.about) <= set(d.about))


def _inspiration(works: tuple[c.AspirationRef, ...], d: c.InnerNarrated, meta: c.Aspiration) -> c.Inspiration | None:
    """Rejouer les deux filiations avant d'acquitter les bilans. Les mots restent dans le journal effaçable."""
    if (not independent(works) or set(meta.parents) != {a.id for a in works}
            or not d.support or not d.support.ref or d.opening or d.sketch or d.selected_reading
            or not all(_retains(a, d) for a in works)):
        return None
    if meta.sources:
        if not all(later(works, i, meta.day) for i in meta.sources):
            return None
    elif (d.question or not assessed_together(works)
          or any(a.experiences[-1].id not in d.comparisons_seen for a in works)):
        return None
    sources = tuple(dict.fromkeys([*meta.sources, *(i for a in works for i in a.anchors)]))
    until = min(a.expires_at for a in works)
    documents = () if meta.sources else tuple(sorted({key for a in works for key in a.known_documents}))
    return c.Inspiration(meta.parents, sources, d.support.ref, until, documents)


def _reviewed(a: c.AspirationRef, event: Any) -> c.AspirationRef:
    """Acquitter uniquement ce que ce récit a vu, même si Mika a choisi une autre piste."""
    d = event.data
    if a.moment:
        a = replace(a, moment=0)
    if a.pending_review and d.comparisons_seen:
        a = replace(a, experiences=tuple(
            replace(result, pending=False) if result.id in d.comparisons_seen else result
            for result in a.experiences))
    after = a.reading_after
    if not after or not d.offered_readings or not _retains(a, d):
        return a
    seen = a.offered_or_studied
    offered = [(goal, seq, key) for aim, goal, seq, key in d.offered_readings
               if aim == a.id and 0 < goal < seq < event.seq and seq > after and key and key not in seen]
    if not offered:
        return a
    a = replace(a, offered=(*a.offered, *((seq, key) for _, seq, key in offered))[-OFFERED:])
    if d.aspiration or d.transfer or not d.selected_reading or not d.support or not d.support.ref:
        return a
    question = (d.question.ref or "") if d.question else ""
    if (a.paused and d.question) or (not a.paused and question in ("", d.support.ref)):
        return a
    for goal, seq, key in offered:
        if d.selected_reading == (a.id, seq):
            q = c.Inquiry(event.seq, 0, d.support.ref, d.voice, a.expires_at,
                          goal=goal, readings=((seq, key),), local=True, question=question)
            return replace(a, inquiry=q, attempts=a.attempts + 1, lineage=d.lineage, about=d.about)
    return a


def _discovered(active: tuple[c.AspirationRef, ...], current: tuple[c.AspirationRef, ...], inner: Inner,
                event: Any, meta: c.Aspiration, review: c.Maturation) -> tuple[c.AspirationRef, ...]:
    """Une seule écriture pour la naissance et l’éventuel essai pris sur le fil d’origine."""
    d, life = event.data, inner.life
    parent = next((a for a in active if a.id == review.aspiration), None)
    if (len(active) >= CAPACITY or review.assessment >= event.seq
            or not d.aim or not d.aim.ref or not d.support or not d.support.ref or d.aim.ref == d.support.ref
            or d.opening or d.sketch or d.selected_reading):
        return current
    if meta.perspective:
        view, cited = life.view, inner.perspective(event.at)
        if (not view or not (meta.perspective == d.view_seen == view.revision < event.seq)
                or d.keeper != inner.keeper or not _retains(view, d) or d.keeper not in d.about
                or not any(w.id == review.assessment and w.aspiration == review.aspiration for w in cited)):
            return current
        if d.question and (not parent or not can_lend(parent, review) or not _retains(parent, d)
                           or not discovery(parent, life, review) or review.assessment not in d.comparisons_seen):
            return current
        roots = tuple(dict.fromkeys(i for w in cited for i in w.roots))
        until = parent.expires_at if parent and d.question else event.at + meta.days * DAY
        source = c.Inspiration(tuple(dict.fromkeys(w.aspiration for w in cited)), view.anchors, d.support.ref,
                               until, tuple(sorted({key for w in cited for key in w.documents})),
                               review.assessment, view.revision, tuple(w.id for w in cited))
    else:
        if (not parent or maturation(parent, review.budget) != review
                or not discovery(parent, life, review) or not _retains(parent, d)
                or review.assessment not in d.comparisons_seen):
            return current
        roots = parent.roots
        source = c.Inspiration((parent.id,), parent.anchors, d.support.ref, parent.expires_at,
                               tuple(sorted(parent.known_documents)), discovery=review.assessment)
    due, question = 0, ""
    if d.question:
        due = event.at + d.delay * DAY
        if (not parent or not d.question.ref or d.question.ref in (d.aim.ref, d.support.ref) or d.delay >= meta.days
                or not can_redirect(parent, review.budget, due)):
            return current
        question = d.question.ref
        current = tuple(replace(a, balance=a.balance - 1) if a.id == parent.id else a for a in current)
    child = c.AspirationRef(id=event.seq, ref=d.aim.ref, sketch="", opening="", at=event.at, aim=meta,
                            lineage=d.lineage, about=d.about, roots=roots, inspiration=source,
                            question=question, due=due, balance=int(bool(question)), funded_question=question)
    return (child, *current)


def _invested(active: tuple[c.AspirationRef, ...], current: tuple[c.AspirationRef, ...],
              d: c.InnerNarrated, choice: c.Transfer, sleeping: tuple[c.AspirationRef, ...]) -> tuple[c.AspirationRef, ...]:
    """Vérifier la paire avant acquittement et appliquer les deux écritures ensemble, y compris au rejeu."""
    pair = choice.donor, choice.recipient
    if (d.aspiration or d.selected_reading or d.question or d.aim or d.sketch or d.opening
            or not d.support or not d.support.ref or not set(choice.assessments) <= set(d.comparisons_seen)
            or transfers(active, choice.budget, sleeping).get(pair) != choice
            or not all(_retains(a, d) for a in (*active, *sleeping) if a.id in pair)):
        return current
    if choice.recall:
        former = next(a for a in sleeping if a.id == choice.recipient)
        current = (*current, replace(former, moment=0, opening="", opening_seen_at=0, opening_pending=0,
                                         recall_budget=choice.budget))
    changed = []
    for a in current:
        if a.id == choice.donor:
            a = replace(a, balance=a.balance - 1)
        elif a.id == choice.recipient:
            a = replace(a, balance=a.balance + 1, investment=d.support.ref, funded_question=a.question,
                        lineage=d.lineage, about=d.about)
        changed.append(a)
    return tuple(changed)


def resting(inner: Inner, now: int, keeper: str) -> tuple[c.AspirationRef, ...]:
    """Un bilan en pause ou une question sans suite reste reconnaissable pendant un seul horizon de plus."""
    if not keeper or inner.keeper != keeper:
        return ()
    return tuple(a for a in (*inner.aspirations, *inner.resting)
                 if (a.paused or a.unfinished) and not a.pending_review and not a.inquiry and not a.attempt
                 and a.expires_at <= now < a.rest_until)[:CAPACITY]


@SELF.fact(c.RESTING_FOR)
def _resting(s: SelfState, cx, person: str) -> tuple[c.AspirationRef, ...]:
    return resting(s.inner, cx.now, person)


def continued(state: SelfState, event: Any) -> tuple[c.AspirationRef, ...]:
    d, inner = event.data, state.inner
    active = tuple(a for a in inner.aspirations if inner.keeper == d.keeper and a.active(event.at))
    current = tuple(_reviewed(a, event) for a in active)
    if review := d.maturation:
        before = next((a for a in active if a.id == review.aspiration), None)
        due = event.at + d.delay * DAY
        if (not before or maturation(before, review.budget) != review or not _retains(before, d)
                or review.assessment not in d.comparisons_seen or review.assessment >= event.seq
                or d.transfer or d.aspiration or d.selected_reading or d.aim or d.sketch or d.opening
                or not d.support or not d.support.ref or (d.question and (
                    not d.question.ref or d.question.ref == d.support.ref or not can_try(before, review.budget, due)))):
            return current
        # Le même fil conserve son âge, ses tentatives et toute question déjà en cours.
        def clarify(a: c.AspirationRef) -> c.AspirationRef:
            previous, last = a.experiences[:-1], a.experiences[-1]
            return replace(a, support=d.support.ref, lineage=d.lineage, about=d.about,
                           experiences=(*previous, replace(last, matured_at=event.seq)),
                           question=d.question.ref if d.question else a.question, due=due if d.question else a.due)

        return tuple(clarify(a) if a.id == before.id else a for a in current)
    if d.transfer:
        return _invested(active, current, d, d.transfer, resting(inner, event.at, d.keeper))
    meta = d.aspiration
    if meta and meta.encounter:
        source = next((x for x in state.encounters if x.id == meta.encounter), None)
        if (not source or not 0 < source.id < event.seq or source.at > event.at
                or source.id not in d.encounters_seen or not d.keeper or d.keeper not in d.about
                or c.own_circle(d.keeper) not in d.lineage.requirements or d.lineage.internal_only
                or len(active) >= CAPACITY or d.selected_reading or d.sketch or d.opening
                or not d.aim or not d.aim.ref or not d.support or not d.support.ref or d.aim.ref == d.support.ref
                or d.question and (not d.question.ref or d.question.ref in (d.aim.ref, d.support.ref)
                                   or d.delay >= meta.days)):
            return current
        inspiration = c.Inspiration((), (), d.support.ref, event.at + meta.days * DAY,
                                    documents=tuple(key for _, key in source.readings),
                                    encounter=source.id, project=source.project, report=source.result)
        new = c.AspirationRef(id=event.seq, ref=d.aim.ref, sketch="", opening="", at=event.at, aim=meta,
                              lineage=d.lineage, about=d.about, roots=(event.seq,), inspiration=inspiration,
                              question=d.question.ref if d.question else "",
                              due=event.at + d.delay * DAY if d.question else 0)
        return (new, *current)
    if meta and meta.discovery:
        return _discovered(active, current, inner, event, meta, meta.discovery)
    if meta and meta.utterance and (meta.utterance != inner.last_offer or d.keeper != inner.keeper
            or meta.revisits or meta.drop or meta.parents or meta.project_review or d.opening
            or not d.support or not d.support.ref or not d.question or not d.question.ref):
        return current
    if meta and meta.project_review:
        # Relire ne doit acheter ni jour, ni essai, ni droit de partage supplémentaire.
        before = next((a for a in active if a.id == meta.revisits), None)
        if (not before or not (last := revisable(before)) or last.id != meta.project_review
                or last.id not in d.comparisons_seen or not _retains(before, d)
                or not d.aim or not d.aim.ref or d.sketch or d.opening or d.question or d.support or d.selected_reading
                or (meta.sources, meta.day, meta.days) != (before.aim.sources, before.aim.day, before.aim.days)):
            return current
        history = (before.id, *before.previous)[:HISTORY]
        return tuple(replace(a, id=event.seq, ref=d.aim.ref, aim=meta, previous=history, opening="",
                             opening_seen_at=0, opening_pending=0, shared_by=0, lineage=d.lineage, about=d.about) if a.id == before.id else a for a in current)
    if not meta or not set(meta.sources) <= set(d.sources).intersection(d.lineage.sources):
        return current
    prior = next((a for a in current if a.id == meta.revisits), None)
    if meta.revisits and not prior:
        prior = next((a for a in resting(inner, event.at, d.keeper) if a.id == meta.revisits), None)
        if (not prior or not d.support or not d.support.ref or meta.drop or d.opening or not _retains(prior, d)
                or (not meta.continuation and (prior.unfinished or not d.question or not d.question.ref))
                or not any(i > prior.experiences[-1].id for i in meta.sources)):
            return current
    if meta.continuation:
        if (not prior or not prior.unfinished or prior.experiences[-1].id != meta.continuation
                or meta.continuation not in d.comparisons_seen or not _retains(prior, d)
                or not d.support or not d.support.ref or d.opening or d.selected_reading or d.delay >= meta.days
                or (d.question and not d.question.ref)
                or not any(meta.continuation < i < event.seq for i in meta.sources)):
            return current
    others = tuple(a for a in current if a != prior)
    if meta.drop:
        return others
    if len(others) >= CAPACITY or not d.aim or not d.aim.ref:
        return current
    if prior and (meta.day <= prior.aim.day or not set(prior.lineage.sources) <= set(d.lineage.sources)):
        return current
    roots = prior.roots if prior else (event.seq,)
    inspiration = prior.inspiration if prior else None
    if meta.parents:
        inspiration = _inspiration(active, d, meta)
        if not inspiration:
            return current
        roots = tuple(i for a in active for i in a.roots)
    history = (prior.id, *prior.previous)[:HISTORY] if prior else ()
    sketch = (d.sketch.ref or "") if d.sketch else (prior.sketch if prior else "")
    opening = (d.opening.ref or "") if prior and d.opening else ""
    question = (d.question.ref or "") if d.question else ""
    earlier = ()
    if prior and meta.continuation:
        question = question or prior.question
        earlier = prior.anchors[:6]
    latest = c.AspirationRef(
        id=event.seq, ref=d.aim.ref, sketch=sketch, opening=opening, at=event.at, aim=meta,
        lineage=d.lineage, about=d.about, roots=roots, previous=history,
        question=question, due=event.at + d.delay * DAY if question else 0,
        experiences=prior.experiences if prior else (), kept=prior.kept if prior else None,
        documents=tuple(row for row in prior.documents if row[0] in history) if prior else (),
        support=d.support.ref if not meta.parents and d.support and d.support.ref else "",
        inspiration=inspiration, earlier=earlier, deferral=prior.deferral if prior else None,
        recalled=prior.recalled if prior else (),
    )
    return (latest, *others)


@SELF.reducer(memory_c.REMEMBERED)
def _new_moment(state: SelfState, event, cx) -> SelfState:
    """Un signal pour relire, sans présumer du lien. Les droits et la date seront contrôlés sur le souvenir."""
    inner, d = state.inner, event.data
    if (not (inner.aspirations or inner.resting) or not inner.keeper
            or not d.about == d.heard_by == d.told_by == (inner.keeper,)
            or d.lie or d.secret or d.internal_only or d.sensitivity >= Sensitivity.CONFIDENCE):
        return state
    pair = independent(tuple(a for a in inner.aspirations if a.active(event.at)))
    asleep = resting(inner, event.at, inner.keeper)

    def signal(a: c.AspirationRef) -> c.AspirationRef:
        if a in asleep or (a.active(event.at) and (a.awaiting_moment or pair)):
            return replace(a, moment=event.seq)
        return a

    updated = replace(inner, aspirations=tuple(map(signal, inner.aspirations)), resting=tuple(map(signal, inner.resting)))
    return replace(state, inner=updated) if updated != inner else state


@SELF.fact(c.ASPIRATIONS_FOR)
def active(s: SelfState, cx, person: str) -> tuple[c.AspirationRef, ...]:
    return tuple(a for a in s.inner.aspirations if s.inner.keeper == person and a.active(cx.now))


@SELF.reducer(rt.UTTERANCE)
def _considered(s: SelfState, e, cx) -> SelfState:
    """Une proposition lue peut attendre un nouveau contact. Seul le reçu clôt un partage."""
    d = e.data
    if not s.inner.aspirations or not d.visible:
        return s
    seen = {i for p in e.data.provenance if (i := memory_c.cited_item(p, c.ASPIRATION_PROVENANCE))}
    if not seen:
        return s
    proof = d.annotation(expression_c.ADDRESSED) if d.tracked and not d.unkept else None
    remaining = tuple(
        replace(a, opening_seen_at=e.at, opening_pending=e.seq if proof == memory_c.provenance_of(
            a.id, c.ASPIRATION_PROVENANCE) else 0)
        if a.id in seen and a.opening else a for a in s.inner.aspirations)
    return replace(s, inner=replace(s.inner, aspirations=remaining))
