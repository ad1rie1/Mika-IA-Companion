"""Essais privés, puis un second regard sur pièces (ADR 0426, 0428 à 0430, 0437, 0451)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import replace
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from mika.contracts import body as body_c
from mika.contracts import goals as goals_c
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import projects as projects_c
from mika.contracts import runtime as rt
from mika.contracts import self_ as c
from mika.faculties.self import (
    activities,
    encounters,
    inquiries,
    project_review,
    recollection,
    studio,
    writings,
)
from mika.faculties.self.aspirations import Workshop, bearings, excerpt_in, origin, private
from mika.faculties.self.faculty import SELF, SelfState
from mika.faculties.self.inner import affinity_text, keeper_of, recovered_personal
from mika.faculties.self.narrative import known_names
from mika.faculties.self.params import params
from mika.faculties.self.persona import persona_for
from mika.faculties.self.records import Affinity, WorkMemory
from mika.faculties.self.studies import EXCERPT, Book, Source, books_from, shelf
from mika.faculties.self.work_memory import Result, passage
from mika.kernel.clock import DAY, HOUR
from mika.kernel.events import Content, VoiceProvenance
from mika.kernel.faculty import CatchUp, schema_of
from mika.kernel.frame import Frame
from mika.kernel.guards import Guard, Superseded
from mika.kernel.language import quoted
from mika.kernel.prompt import UNTRUSTED_NOTE, cited, neutral
from mika.ports.llm import Image, LLMRequest, Message, ToolDecl
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity
from mika.vocab.words import takes_up, words

# L’atelier peut comparer plusieurs essais sans charger tout le journal ni prolonger le budget.
RECENT_EXPERIENCES = 3
# Seuil déjà exigé à la relecture documentaire. Une preuve assez longue reste dans l’atelier.
MIN_QUOTE = 12


class Pair(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    hypothese: str = Field(default="", max_length=240, description=phrase("self.experiment.if_deferred"))
    limite: str = Field(default="", max_length=240, description=phrase("self.experiment.why_deferred"))
    reprendre: int = Field(default=0, ge=0, description=phrase("self.experiment.source"))
    programme: bool = Field(default=False, description=phrase("self.experiment.program_choice"))
    a: str = Field(default="", max_length=600)
    b: str = Field(max_length=600)


class Choice(Pair):
    b: str = Field(default="", max_length=600)
    lecture: int = Field(default=0, ge=0, description=phrase("self.experiment.index"))
    attente: str = Field(default="", max_length=300, description=phrase("self.experiment.expect"))


class InquiryChoice(Choice):
    patience: int = Field(default=3, ge=1, le=90, description=phrase("self.experiment.wait"))

    @property
    def topic(self) -> int:
        return getattr(self, "projet", 0) or getattr(self, "recherche", 0)


class SearchChoice(InquiryChoice):
    recherche: int = Field(default=0, ge=0, description=phrase("self.experiment.search_index"))


class ProjectChoice(InquiryChoice):
    objectif: str = Field(default="", max_length=200, description=phrase("self.experiment.objective"))
    projet: int = Field(default=0, ge=0, description=phrase("self.experiment.project_index"))


class EitherChoice(SearchChoice, ProjectChoice):
    """Les deux moyens existent. Une seule attente peut en naître."""


class Outcome(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    hypothese: str = Field(default="", max_length=240, description=phrase("self.experiment.conjecture"))
    constat: str = Field(default="", max_length=240, description=phrase("self.experiment.observed"))
    limite: str = Field(default="", max_length=240, description=phrase("self.experiment.limit"))
    impression: str = Field(max_length=360, description=phrase("self.experiment.insight"))
    bilan: str = Field(min_length=1, max_length=360, description=phrase("self.experiment.assess"))
    suite: str = Field(default="", max_length=300, description=phrase("self.experiment.follow"))
    delai: int = Field(default=1, ge=1, le=90, description=phrase("self.inner.fields.delay"))
    abandonner: bool = Field(default=False, description=phrase("self.experiment.drop"))

    def conclusions(self) -> tuple[str, ...]:
        return self.impression, self.bilan, self.suite, self.hypothese, self.constat, self.limite


class Review(Outcome):
    garder: c.Retention = Field(default="", description=phrase("self.experiment.keep"))
    extrait_a: str = Field(min_length=1, max_length=300)
    extrait_b: str = Field(min_length=1, max_length=300)


class ReadingReview(Outcome):
    extrait: str = Field(min_length=MIN_QUOTE, max_length=300, description=phrase("self.experiment.quote"))


@SELF.reducer(c.WORKSHOP_PAUSED)
def paused(s: SelfState, e, cx) -> SelfState:
    works = activities.postpone(s.inner.aspirations, e.data, 0, e.at)
    return replace(s, inner=replace(s.inner, aspirations=works)) if works else s


@SELF.reducer(c.EXPERIMENT_STARTED)
def started(s: SelfState, e, cx) -> SelfState:
    d, inner = e.data, s.inner
    a = next((v for v in inner.aspirations if v.id == d.aspiration), None)
    if not (a and not a.deferred and a.active(e.at) and a.test_question and a.test_question == d.question_ref):
        return s
    works = inner.aspirations
    if a.reconsider_at > e.at:
        return s
    if d.decision:
        works = activities.postpone(works, d.decision, a.id, e.at)
        if not works:
            return s
    # Une panne ou un redémarrage coûte aussi une tentative. Aucun rattrapage en rafale.
    if d.resume:
        q = a.inquiry
        if not (q and q.id == d.resume and q.ready and not q.reviewing and e.at < q.until):
            return s
        reserved = replace(a, inquiry=replace(q, reviewing=True), attempt=e.seq, due=e.at + DAY)
    elif a.question and a.due <= e.at:
        reserved = replace(a, attempts=a.attempts + 1, attempt=e.seq, due=e.at + DAY, inquiry=None, withheld=False)
    else:
        return s
    reserved = replace(reserved, reconsider_at=0)
    return replace(s, inner=replace(inner, aspirations=tuple(reserved if v == a else v for v in works)))


@SELF.reducer(c.EXPERIMENT_DEFERRED, c.OBJECTIVE_WITHHELD)
def stopped(s: SelfState, e, cx) -> SelfState:
    d, inner = e.data, s.inner
    a = next((v for v in inner.aspirations if v.id == d.aspiration), None)
    if (not a or a.inquiry or a.withheld or not a.active(e.at) or not a.question or a.question != d.question_ref
            or not a.attempt or a.attempt != d.attempt or not a.id < d.attempt < e.seq):
        return s
    if isinstance(d, c.ObjectiveWithheld):
        if a.question == a.funded_question:
            return s
        held = replace(a, withheld=True)
    else:
        if ((d.about or d.hypothesis or d.limitation) and d.about != a.about
                or any(t and not t.ref for t in (d.hypothesis, d.limitation))):
            return s
        hold = c.Deferral(a.id, a.question, d.hypothesis.ref if d.hypothesis else "",
                          d.limitation.ref if d.limitation else "")
        held = replace(a, attempt=0, deferral=hold)
        inner = replace(inner, life=inner.life.mark_affinity_seen(a, d.affinity_seen, e.seq))
    return replace(s, inner=replace(inner, aspirations=tuple(held if v == a else v for v in inner.aspirations)))


@SELF.reducer(c.COMPARED, c.STUDIED, c.PROJECT_REVIEWED)
def compared(s: SelfState, e, cx) -> SelfState:
    d, inner = e.data, s.inner
    a = next((v for v in inner.aspirations if v.id == d.aspiration), None)
    if not (a and a.active(e.at) and a.test_question and a.test_question == d.question_ref
            and not a.withheld and a.attempt and a.attempt == d.attempt
            and d.about == a.about) or (d.drop and d.question):
        return s
    finding = d.finding.ref if d.finding else ""
    assessment = d.assessment.ref if d.assessment else ""
    # Les anciens événements n'avaient que l'impression. Ne leur prêter aucune décision rétrospective.
    if finding is None or assessment is None or not (finding or assessment):
        return s
    if any(t and not t.ref for t in (d.hypothesis, d.observation, d.limitation)):
        return s
    appraisal = c.Appraisal(d.hypothesis.ref if d.hypothesis else "", d.observation.ref if d.observation else "",
                            d.limitation.ref if d.limitation else "")
    own = (not a.anchors and a.inspiration and (a.inspiration.encounter or a.inspiration.discovery)
           and c.own_circle(inner.keeper) in a.lineage.requirements)
    documents, kept = a.documents, a.kept
    if isinstance(d, c.ProjectReviewed):
        q = a.inquiry
        if (not q or not q.project_trial or not q.reviewing or not q.outcome or not assessment
                or e.at >= q.until or d.author != q.voice or d.inquiry != q.id or d.goal != q.goal
                or d.project != q.project or d.objective != q.outcome.objective or d.closing != q.outcome.closing
                or d.status != q.outcome.status or not (a.id < q.id < d.goal < d.project < d.closing < d.attempt)
                or d.artifact > d.files_seen or (d.files_seen and not (q.outcome.commit and (d.memories_seen or own)))
                or (d.memories_seen and d.memories_seen != project_review.anchors(a))
                or not 0 <= d.passage[0] <= d.passage[1] - MIN_QUOTE <= EXCERPT - MIN_QUOTE):
            return s
        result = c.ProjectExperience(e.seq, q.expectation, a.test_question, finding, assessment, a.id, q.goal,
                                     q.project, d.objective, d.closing, d.status, artifact=d.artifact)
    elif isinstance(d, c.Studied):
        if not (0 < d.reading < d.attempt and 0 <= d.passage[0] < d.passage[1] <= EXCERPT
                and d.document not in a.known_documents):
            return s
        if q := a.inquiry:
            if (not q.reviewing or d.inquiry != q.id or e.at >= q.until or d.author != q.voice
                    or d.expectation or (d.reading, d.document) not in q.readings):
                return s
            expectation = q.expectation
        elif d.inquiry or not d.expectation or not d.expectation.ref:
            return s
        else:
            expectation = d.expectation.ref
        documents = (*documents, (a.id, d.document))
        result = c.Study(e.seq, expectation, a.test_question, finding, assessment, d.reading, d.inquiry,
                         searched=bool(q and not q.local), document=d.document)
    else:
        if a.inquiry or not d.second.ref or (d.drop and d.keep in ("a", "b")):
            return s
        programmed = d.medium != "writing"
        if (programmed != bool(d.second_program) or (d.second_program and not d.second_program.ref)
                or programmed and (not assessment or any(not 0 <= start < end for start, end in d.passages))):
            return s
        if d.original_ref:
            original = next((w for w in a.writings if w.ref == d.original_ref), None)
            if (not original or original.medium != d.medium or d.first or d.first_program
                    or not assessment or original.ref == d.second.ref):
                return s
            first, version, program = original.ref, original.version + 1, original.program
        elif d.first and d.first.ref and d.first.ref != d.second.ref:
            if programmed != bool(d.first_program) or d.first_program and not d.first_program.ref:
                return s
            first, version, program = d.first.ref, 1, d.first_program.ref if d.first_program else ""
        else:
            return s
        result = c.Comparison(e.seq, first, d.second.ref, a.question, finding, assessment, version=version,
                              medium=d.medium, first_program=program,
                              second_program=d.second_program.ref if d.second_program else "")
        if d.keep:
            left, right = result.writings
            kept = {"a": left, "b": right, "aucune": None}[d.keep]
    life = inner.life.mark_affinity_seen(a, d.affinity_seen, e.seq)
    if d.drop:
        remaining = tuple(v for v in inner.aspirations if v != a)
    else:
        due = e.at + d.delay * DAY
        question = d.question.ref if d.question and a.active(due) else ""
        recent = (*a.experiences, replace(result, appraisal=appraisal))[-RECENT_EXPERIENCES:]
        updated = replace(a, experiences=recent, documents=documents, kept=kept, attempt=0, inquiry=None, deferral=None,
                          question=question or "", due=due if question else 0)
        remaining = tuple(updated if v == a else v for v in inner.aspirations)
    # Après validation de la version et des pièces seulement. L’acquittement du récit
    # et la rotation des derniers essais ne changent pas la date de cette expérience.
    if ((not d.drop or d.reviewed_end) and (d.anchors or own) and d.anchors == a.anchors and set(d.anchors) <= set(a.lineage.sources)
            and assessment and (finding or appraisal.observation) and d.attempt < e.seq):
        if isinstance(result, c.Comparison):
            method, pieces = result.medium, (result.first, result.second)
        elif isinstance(result, c.Study):
            method, pieces = "reading", (f"document:{result.document}",)
        else:
            method = "blocked" if result.status == projects_c.BLOCKED else "project"
            pieces = (f"closing:{result.closing}",)
        crafted = (isinstance(d, c.Compared) and all(0 <= start < end for start, end in d.passages)
                   or isinstance(d, c.ProjectReviewed) and d.status == projects_c.DONE and d.artifact > 0)
        guided = a.inquiry.style_seen if a.inquiry else life.style_at(e.seq)
        known_docs = replace(a, documents=documents).known_documents
        memory = WorkMemory(e.seq, method, pieces, finding, appraisal.observation, appraisal.limitation,
                            d.anchors, a.lineage, a.about, a.id, a.roots, tuple(sorted(known_docs)),
                            crafted=crafted, style_seen=guided, stopped=d.drop, recalled=a.recalled,
                            drawing_change=d.drawing_change if method == "drawing" else "")
        life = life.add(((e.seq, e.at),), memory)
    return replace(s, inner=replace(inner, aspirations=remaining, life=life))


def available(view: Any) -> bool:
    return view.get(body_c.SLEEP) == body_c.SleepPhase.AWAKE and not view.get(rt.AWAITING)


async def write[T: BaseModel](ctx: Any, model: type[T], name: str, purpose: str, instruction: str,
                              lines: list[str], *, images: tuple[Image, ...] = (), optional: bool = False) -> tuple[T, VoiceProvenance] | None:
    persona = persona_for(ctx.frame, "full")
    req = LLMRequest(role="narrative", call_id=f"{ctx.run_id}#{name}", persona=persona,
                     system_stable=f"{persona.text}\n\n{instruction}", messages=(Message("user", "\n".join(lines), images=images),),
                     tools=(ToolDecl(name, purpose, schema_of(model)),), max_tokens=1200, lane="background", priority=4)
    response = await ctx.ask(req) if optional else await ctx.llm.call(req)
    if (not response or response.truncated_tool_call or response.stop in ("refusal", "max_tokens")
            or len(response.tool_calls) != 1 or response.tool_calls[0].name != name):
        return None
    try:
        data = model.model_validate(dict(response.tool_calls[0].args))
    except ValidationError:
        return None
    return data, VoiceProvenance(call_id=req.call_id, persona_hash=persona.hash, role=req.role, model=response.model)


type Checked = tuple[Outcome, VoiceProvenance, dict[str, Any]]


async def study(ctx: Any, lines: list[str], books: tuple[Book, ...], store: Any, expectation: Content,
                inquiry: int = 0, *, local: bool = False) -> Checked | None:
    pieces = [(b, text) for b in books if (text := b.excerpt(store)).strip()]
    if not pieces or not expectation.text:
        return None
    searched = inquiry and not local
    lines.extend((phrase("self.experiment.expected", text=quoted(neutral(expectation.text))),
                  phrase("self.experiment.fresh") if searched else phrase("self.experiment.local"), UNTRUSTED_NOTE))
    shown = []
    for book, piece in pieces:
        shown.append(cited(piece, EXCERPT, note=False))
        lines.extend((book.title, shown[-1]))
    read = await write(ctx, ReadingReview, "review_reading", phrase("self.experiment.study"),
                       phrase("self.experiment.reflect") + "\n" + phrase("self.experiment.weigh"), lines)
    if not read:
        return None
    review, voice = read
    located = locate(review, expectation.text, [piece for _, piece in pieces], shown)
    if not located or any(b.excerpt(store) != raw for b, raw in pieces):
        return None
    i, span = located
    book = pieces[i][0]
    return review, voice, dict(expectation=None if inquiry else expectation, inquiry=inquiry,
                               reading=book.source.reading, document=book.source.document, passage=span)


def locate(review: ReadingReview, expectation: str, pieces: list[str], shown: list[str]) -> tuple[int, tuple[int, int]] | None:
    """L'extrait désigne un seul passage effectivement présenté. Seule sa position rejoint le journal."""
    quote = review.extrait.strip()
    matches = [i for i, piece in enumerate(pieces) if quote in piece]
    if len(quote) < MIN_QUOTE or len(matches) != 1:
        return None
    i, = matches
    piece = pieces[i]
    start = piece.index(quote)
    if (not any(ch.isalnum() for ch in quote) or quote in expectation
            or start != piece.rfind(quote) or quote not in shown[i]):
        return None
    span = start, start + len(quote)
    protected = Workshop(sketches=[expectation, quote])
    if any(protected.copied(t) or (t.strip() and any(t.strip() in raw for raw in pieces))
           for t in review.conclusions()):
        return None
    return i, span


def witnesses(a: c.AspirationRef, texts: dict[str, str], memories: list[str]) -> list[str]:
    """Un motif de reprise ou de rapprochement n’autorise pas à recopier les récits qui l’ont inspiré."""
    if not (a.earlier or a.recall_budget or a.inquiry and a.inquiry.outcome):
        if a.previous or a.inspiration:
            return []
        topic = f"{texts[a.ref]} {texts[a.test_question]}"
        memories = [text for text in memories if takes_up(text, topic)]
    if not memories:
        return []
    return [phrase("self.experiment.testimony"), UNTRUSTED_NOTE, *(cited(t, 480, note=False) for t in memories)]


async def review_project(ctx: Any, lines: list[str], a: c.AspirationRef, q: c.Inquiry, texts: dict[str, str],
                         valid: Callable[[], Awaitable[bool]]) -> Checked | None:
    result = q.outcome
    if not result:
        return None
    port = ctx.ports.get("workshop")
    anchors = project_review.anchors(a)
    expectation = texts[q.expectation]
    files = await project_review.pieces(port, q.project, result.commit)
    if not await valid():
        return None
    if q.objective:
        lines.extend((phrase("self.experiment.planned"), cited(texts[q.objective], 480)))
    pieces = [texts[result.result][:EXCERPT], *(f.text for f in files)]
    shown = [cited(piece, EXCERPT, note=False) for piece in pieces]
    verdict = phrase("self.experiment.completed") if result.status == projects_c.DONE else phrase("self.experiment.blocked")
    lines.extend((phrase("self.experiment.expected", text=quoted(neutral(expectation))),
                  verdict, UNTRUSTED_NOTE, shown[0]))
    for i, excerpt in enumerate(shown[1:], 1):
        lines.extend((phrase("self.experiment.artifact", number=i), UNTRUSTED_NOTE, excerpt))
    answer = await write(ctx, ReadingReview, "review_project", phrase("self.experiment.project_purpose"),
                         phrase("self.experiment.review_project") + "\n" + phrase("self.experiment.weigh"), lines)
    if not answer:
        return None
    review, voice = answer
    located = locate(review, expectation, pieces, shown)
    if not located:
        return None
    protected = Workshop(sketches=[line for f in files for line in f.text.splitlines()
                                   if len(line.strip()) >= MIN_QUOTE])
    if any(protected.copied(t) for t in review.conclusions()) or not await valid():
        return None
    if files and files != await project_review.pieces(port, q.project, result.commit):
        return None
    return review, voice, dict(inquiry=q.id, goal=q.goal, project=q.project, objective=result.objective,
                               closing=result.closing, status=result.status, passage=located[1],
                               artifact=located[0], files_seen=len(files), memories_seen=anchors)


async def compare(ctx: Any, lines: list[str], plan: Pair, names: list[str], texts: dict[str, str],
                  options: tuple[c.Writing, ...], kept: c.Writing | None) -> Checked | None:
    if plan.reprendre > len(options) or (plan.reprendre and plan.a.strip()):
        return None
    original = options[plan.reprendre - 1] if plan.reprendre else None
    if original and bool(original.program) != plan.programme:
        return None
    source = texts[original.program or original.ref] if original else plan.a
    first, second = private(source, names, layout=True), private(plan.b, names, layout=True)
    if not (first and first.text and second and second.text):
        return None
    x, y = first.text, second.text
    images = ()
    extra = {}
    if plan.programme:
        left, right = studio.render(x), studio.render(y)
        if (not left or not right or left.visual != right.visual or left.text == right.text
                or original and (source != x or left.text != texts[original.ref])):
            return None
        medium = "drawing" if left.visual else "calculation"
        if original and original.medium != medium:
            return None
        extra = dict(medium=medium, first_program=None if original else first, second_program=second,
                     drawing_change=studio.drawing_change(left, right))
        x, y = left.text, right.text
        if x in texts.values() and y in texts.values():
            return None
        if left.visual and params(ctx.frame.env.params_of("self", ctx.frame.root)).experiment_images:
            images = (left.image(), right.image())
        first = Content.of(x, level=int(Sensitivity.PERSONAL))
        second = Content.of(y, level=int(Sensitivity.PERSONAL))
    # Reprendre un témoin est légitime si la comparaison apporte bien une variante nouvelle.
    elif (original and x != source) or writings.equivalent(x, y) or all(
            any(writings.equivalent(t, old) for old in texts.values()) for t in (x, y)):
        return None
    if original and not plan.programme:
        lines.append(phrase("self.inner.reworked", before=original.version, after=original.version + 1))
    if kept:
        lines.append(phrase("self.experiment.kept_original") if kept == original else phrase("self.experiment.kept_other"))
    lines.extend((UNTRUSTED_NOTE, phrase("self.experiment.first", text=quoted(neutral(x))),
                  phrase("self.experiment.second", text=quoted(neutral(y)))))
    instruction = phrase("self.experiment.outputs") if plan.programme else phrase("self.experiment.read")
    if images:
        instruction += "\n" + phrase("self.experiment.previews")
    if original and not plan.programme:
        instruction += "\n" + phrase("self.experiment.revision")
    pair = await write(ctx, Review, "compare_pair", phrase("self.experiment.review"),
                       instruction + "\n" + phrase("self.experiment.weigh"), lines, images=images)
    if not pair:
        return None
    review, voice = pair
    evidence = studio.evidence if plan.programme else writings.evidence
    spans = evidence(x, y, review.extrait_a, review.extrait_b)
    if not spans or (review.abandonner and review.garder in ("a", "b")):
        return None
    protected = Workshop(sketches=[x, y, *writings.pieces(options, texts)])
    if plan.programme:
        protected.sketches.extend((source, plan.b))
        # Une ligne non citée du programme ou de la grille reste tout aussi privée.
        protected.sketches.extend(line.strip() for piece in (source, plan.b, x, y)
                                  for line in piece.splitlines() if len(line.strip()) >= MIN_QUOTE)
    protected.sketches.extend(q.strip() for q in (review.extrait_a, review.extrait_b) if len(q.strip()) >= MIN_QUOTE)
    if any(protected.copied(t) for t in review.conclusions()):
        return None
    return review, voice, dict(first=None if original else first, second=second, passages=spans,
                               original_ref=original.ref if original else "", keep=review.garder, **extra)


def experience_lines(a: c.AspirationRef, show: Callable[[str], str], options: tuple[c.Writing, ...] = ()) -> list[str]:
    """La même matière pour décider quoi tenter et pour juger ce que l'essai apporte."""
    lines = []
    indices = {w.ref: i for i, w in enumerate(options, 1)}
    for result in a.experiences:
        if isinstance(result, c.Comparison):
            if result.version > 1 and result.medium == "writing":
                lines.append(phrase("self.inner.reworked", before=result.version - 1, after=result.version))
            if result.medium == "drawing":
                lines.append(phrase("self.experiment.drew", text=show(result.question)))
            elif result.medium == "calculation":
                lines.append(phrase("self.experiment.calculated", text=show(result.question)))
            elif result.first in indices and result.second in indices:
                lines.append(phrase("self.experiment.compared", left=indices[result.first],
                                    right=indices[result.second], text=show(result.question)))
            else:
                lines.append(phrase("self.experiment.wrote", text=show(result.question)))
        elif isinstance(result, c.ProjectExperience):
            lines.append(phrase("self.experiment.tried_project", text=show(result.question)))
        elif result.searched:
            lines.append(phrase("self.experiment.explored", text=show(result.question)))
        else:
            lines.append(phrase("self.experiment.reread", text=show(result.question)))
        lines.extend(bearings(result, show))
        if result.finding:
            lines.append(phrase("self.experiment.past", text=show(result.finding)))
        if result.assessment:
            lines.append(phrase("self.experiment.decision", text=show(result.assessment)))
    if a.deferral:
        lines.extend(bearings(a.deferral, show))
    return lines


async def choose(ctx: Any, lines: list[str], books: tuple[Book, ...],
                 topics: tuple[inquiries.Topic, ...], drafts: list[str]) -> tuple[Pair, VoiceProvenance] | None:
    instruction = phrase("self.experiment.choose") if books or topics else phrase("self.experiment.make")
    instruction += "\n" + phrase("self.experiment.challenge") + "\n" + phrase("self.experiment.studio")
    if drafts:
        instruction += "\n" + phrase("self.experiment.revise")
        lines = [*lines, UNTRUSTED_NOTE, *drafts]
    if not books and not topics:
        return await write(ctx, Pair, "make_pair", phrase("self.experiment.pair"), instruction, lines)
    menu = [UNTRUSTED_NOTE, *(f"[{i}] {b.title}" for i, b in enumerate(books, 1))]
    schema = Choice
    if topics:
        first = topics[0]
        if first.searchable:
            instruction += "\n" + phrase("self.experiment.search")
            schema = SearchChoice
        if first.local:
            instruction += "\n" + phrase("self.experiment.project")
            schema = EitherChoice if first.searchable else ProjectChoice
        menu.extend((phrase("self.experiment.topics"), UNTRUSTED_NOTE))
        menu.extend(f"[{i}] {t.title}" for i, t in enumerate(topics, 1))
    return await write(ctx, schema, "choose_experiment",
                       phrase("self.experiment.choice"), instruction, [*lines, *menu])


def reflections(note: Pair | Outcome, names: list[str], sources: list[str]) -> dict[str, Content]:
    """Les précisions sont facultatives. Une hésitation, même inexploitable, reste un choix de différer."""
    values = {"hypothesis": note.hypothese, "limitation": note.limite}
    if isinstance(note, Outcome):
        values["observation"] = note.constat
    protected = Workshop(sketches=sources)
    result = {}
    for key, raw in values.items():
        text = private(raw, names) if raw.strip() else None
        if not text or not text.text or protected.copied(text.text):
            continue
        if any(text.text in s for s in sources) or any(writings.equivalent(text.text, t.text) for t in result.values()):
            continue
        result[key] = text
    return result


def vocabulary(sources: list[str]) -> list[str]:
    return sorted({word.removesuffix("s") for source in sources for word in words(source)})


def collisions(text: str, sources: list[str]) -> tuple[int, ...]:
    roots = {term[:6] for term in vocabulary([text])}
    return tuple(i for i, word in enumerate(vocabulary(sources)) if word[:6] in roots)


def proposal(text: str, names: list[str], sources: list[str], drafts: list[str]) -> Content | None:
    """Un objectif autonome. Les faits de la conversation et les écrits privés ne deviennent pas un cahier des charges."""
    candidate = private(text, names)
    if not candidate or not sources or candidate.text != text.strip() or neutral(text) != text:
        return None
    if not all(ch.isalpha() or ch in " ’'-,.?;" for ch in text) or len(set(words(text))) < 3:
        return None

    if collisions(text, sources):
        return None
    if Workshop(sketches=drafts).copied(text) or Workshop(sketches=[text]).copied(" ".join(drafts)):
        return None
    return Content.of(candidate.text, level=0)


def protected_texts(a: c.AspirationRef, keeper: str, store: Any) -> list[str]:
    """Les mots à protéger lors d’un passage de l’atelier privé vers un projet."""
    ids = set(a.lineage.sources)
    sources = recovered_personal(ids, (), keeper, store)
    if len(sources) != len(ids):
        return []
    texts = [k.text for k in sources]
    if a.inspiration and a.inspiration.encounter:
        ref = a.inspiration.report
        if not ref or not (report := store.content([ref]).get(ref)):
            return []
        texts.append(report)
    return texts


async def request_inquiry(ctx: Any, a: c.AspirationRef, topics: tuple[inquiries.Topic, ...], plan: InquiryChoice,
                          author: VoiceProvenance, names: list[str], current: Callable[[Any], bool],
                          rejected: dict[int, tuple[int, ...]], affinity_seen: int, hint: str) -> bool:
    if isinstance(plan, EitherChoice) and plan.projet and plan.recherche:
        return False
    if plan.lecture or plan.a.strip() or plan.b.strip() or not 1 <= plan.topic <= len(topics):
        return False
    trial = isinstance(plan, ProjectChoice) and bool(plan.projet)
    topic = topics[plan.topic - 1]
    expectation = private(plan.attente, names)
    if not expectation or topic not in inquiries.topics(ctx.frame, ctx.ports):
        return False
    objective = None
    if isinstance(plan, ProjectChoice) and plan.objectif.strip():
        store = ctx.ports["store"]
        texts = store.content(a.private_refs())
        personal = protected_texts(a, keeper_of(ctx.frame), store)
        if not trial or not personal or not all(texts.get(r) for r in a.private_refs()):
            return False
        objective = proposal(plan.objectif, names, [*personal, hint], [*texts.values(), plan.attente])
        if not objective:
            draft = c.OBJECTIVE_WITHHELD.draft(aspiration=a.id, question_ref=a.question, attempt=a.attempt)
            try:
                await ctx.emit(draft, guard=Guard("objectif non transmis", reads=(memory_c.WITHDRAWAL_SEQ,),
                                                  predicate=current))
            except Superseded:
                return False
            # Aucun texte refusé en mémoire de processus. Les indices ne valent que pour cet essai.
            rejected[a.attempt] = collisions(plan.objectif, personal)
            return False
    draft = c.INQUIRED.draft(aspiration=a.id, question_ref=a.question, attempt=a.attempt, objective=objective,
                             expectation=expectation, topic=topic.key, days=plan.patience,
                             project_trial=trial, affinity_seen=affinity_seen,
                             voice=author, about=a.about)
    options = goals_c.LOCAL_TOPICS if trial else goals_c.RESEARCH_TOPICS
    guard = Guard("attente privée", reads=(memory_c.WITHDRAWAL_SEQ, options, c.REQUESTED_TOPICS),
                  predicate=lambda v: current(v) and (not trial or v.get(projects_c.CAN_UNDERTAKE)))
    try:
        await ctx.emit(draft, guard=guard)
    except Superseded:
        return False
    return True


@SELF.fact(c.EXPERIMENT_BUDGET)
def _experiment_budget(s: SelfState, cx) -> int:
    return params(cx.params).experiment_budget


class AffinityChoice(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    numero: int = Field(ge=0)
    extrait: str = Field(max_length=360)


async def select_affinity(ctx: Any, a: c.AspirationRef, topic: str, *,
                          options: tuple[tuple[Affinity, str], ...] | None = None) -> tuple[Affinity | None, str]:
    if options is None:
        options = activities.affinities(ctx.state.inner, a, ctx.ports["store"], ctx.frame)
    if len(options) == 1:
        return options[0]
    if options:
        lines = [UNTRUSTED_NOTE, quoted(neutral(topic))]
        lines.extend(phrase("self.autobiography.prior", number=i, text=quoted(neutral(text)))
                     for i, (_, text) in enumerate(options, 1))
        choice = await write(ctx, AffinityChoice, "choose_affinity", phrase("self.experiment.select_tool"),
                             phrase("self.experiment.select_affinity"), lines, optional=True)
        if choice and 1 <= choice[0].numero <= len(options):
            note, text = options[choice[0].numero - 1]
            if excerpt_in(choice[0].extrait, text):
                return note, text
    return None, ""


@SELF.process("self.experiment", wake_on=[c.INNER_NARRATED, body_c.WOKE, c.COMPARED, c.STUDIED,
                                          c.PROJECT_REVIEWED, goals_c.GOAL_CLOSED, projects_c.OBJECTIVE_CLOSED],
              catch_up=CatchUp.ONCE,
              max_quantum_s=HOUR)
class Experiment:
    def __init__(self) -> None:
        self.retry: dict[int, int] = {}
        self.rejected: dict[int, tuple[int, ...]] = {}

    def pending(self, state: SelfState, frame: Frame) -> list[tuple[int, c.AspirationRef]]:
        inner = state.inner
        if not inner.aspirations or inner.keeper != keeper_of(frame) or not available(frame):
            return []
        return activities.schedule(inner.aspirations, frame, self.retry)

    def next_due(self, state: SelfState, frame: Frame, last_run: int | None) -> int | None:
        return min((max(frame.now, due) for due, _ in self.pending(state, frame)), default=None)

    async def run(self, ctx: Any) -> None:
        frame, state, store = ctx.frame, ctx.state, ctx.ports.get("store")
        ready = [a for due, a in self.pending(state, frame) if due <= frame.now]
        if not ready or store is None or ctx.llm is None:
            return
        self.retry = {v.id: self.retry[v.id] for v in state.inner.aspirations if v.id in self.retry}
        keeper = state.inner.keeper
        withdrawals = frame.get(memory_c.WITHDRAWAL_SEQ)
        budget = frame.get(c.EXPERIMENT_BUDGET)
        options = []
        for candidate in ready:
            # Éviter les boucles en cas de pièce absente ou d’appel interrompu avant réservation.
            self.retry[candidate.id] = frame.now + HOUR
            if option := activities.prepare(candidate, state.inner, store, frame):
                options.append(option)
        if not options:
            return
        decision = None
        note, hint = None, ""
        if len(options) == 1:
            selected = options[0]
            if not selected.resume:
                note, hint = await select_affinity(ctx, selected.work, selected.topic, options=selected.hints)
        else:
            # La mise en concurrence ne réserve rien. Un refus technique ne choisit pas à sa place.
            active = frame.get(c.ASPIRATIONS_FOR(keeper))
            offered = tuple(o.work.id for o in options)

            def unchanged(view):
                return (available(view) and keeper_of(view) == keeper
                        and view.get(memory_c.WITHDRAWAL_SEQ) == withdrawals
                        and view.get(c.EXPERIMENT_BUDGET) == budget
                        and view.get(c.ASPIRATIONS_FOR(keeper)) == active
                        and all(o.work.active(view.now) and activities.waiting(o.work, view) == o.resume
                                for o in options))

            response = await write(ctx, activities.Choice, "choose_activity", phrase("self.activity.tool"),
                                   phrase("self.activity.system"), activities.menu(options, frame), optional=True)
            if not response or not response[0].valid(options):
                return
            view = await ctx.refresh()
            if not unchanged(view) or any(activities.prepare(o.work, ctx.state.inner, store, view) != o for o in options):
                return
            choice, voice = response
            decision = c.ActivityDecision(options=offered, minutes=choice.minutes, voice=voice)
            if not choice.piste:
                try:
                    draft = c.WORKSHOP_PAUSED.draft(**decision.model_dump())
                    await ctx.emit(draft, guard=Guard("temps de réflexion", reads=(memory_c.WITHDRAWAL_SEQ,),
                                                      predicate=unchanged))
                except Superseded:
                    return
                for i in offered:
                    self.retry.pop(i, None)
                return
            selected = options[choice.piste - 1]
            if choice.affinite:
                note, hint = selected.hints[choice.affinite - 1]

        a, resume, texts, memories = selected.work, selected.resume, selected.texts, selected.memories
        refs = tuple(texts)
        topic = selected.topic
        affinity_seen = note.revision if note else 0
        book: Book | None = None
        past: Result | None = None
        source: WorkMemory | None = None

        def current(view):
            # Une arrivée à raconter plus tard ne modifie pas l'essai déjà lancé.
            same = any(replace(v, moment=a.moment) == a for v in view.get(c.ASPIRATIONS_FOR(keeper)))
            return (available(view) and keeper_of(view) == keeper and same
                    and view.get(memory_c.WITHDRAWAL_SEQ) == withdrawals
                    and view.get(c.EXPERIMENT_BUDGET) == budget
                    and (not note or (note.revision, note.consulted) in view.get(c.AFFINITIES_AVAILABLE)
                         and encounters.confirmed(state.inner.life.archive, note.reports, view))
                    and (not source or source in view.get(c.WORK_HISTORY)
                         and (not source.encounter or encounters.available(source.encounter, view)))
                    and (not resume or view.now < resume.until and inquiries.current(view, resume))
                    and (book is None or book.source.available(view)))

        try:
            draft = c.EXPERIMENT_STARTED.draft(aspiration=a.id, question_ref=a.test_question,
                                               resume=resume.id if resume else 0, decision=decision)
            commit = await ctx.emit(draft, guard=Guard("question privée", reads=(memory_c.WITHDRAWAL_SEQ,),
                                                       predicate=lambda v: current(v) and (not decision or unchanged(v))))
        except Superseded:
            return
        if decision:
            for i in decision.options:
                self.retry.pop(i, None)
        self.retry[a.id] = frame.now + DAY
        reserved = next((v for v in ctx.frame.get(c.ASPIRATIONS_FOR(keeper)) if v.attempt == commit.seqs[0]), None)
        if not reserved or activities.testimony(reserved, keeper, store, ctx.frame) != memories:
            return
        self.rejected = {v.attempt: self.rejected[v.attempt] for v in state.inner.aspirations
                         if v.attempt in self.rejected}
        blocked = self.rejected.pop(a.attempt, ())
        withheld = a.withheld
        retrying = a.attempt and not a.inquiry
        a = reserved

        async def valid() -> bool:
            view = await ctx.refresh()
            return (current(view) and store.content(refs) == texts
                    and (not note or affinity_text(state.inner, keeper, store, view, note) == hint)
                    and (not source or recollection.read(source, keeper, view, store) == past)
                    and activities.testimony(a, keeper, store, view) == memories)

        def show(ref: str) -> str:
            return quoted(neutral(texts[ref]))

        def context(options: tuple[c.Writing, ...] = ()) -> list[str]:
            return [phrase("self.experiment.aim", text=show(a.ref)), *experience_lines(a, show, options), *lines,
                    *witnesses(a, texts, memories)]

        lines = [phrase("self.experiment.question", text=show(a.test_question))]
        if a.inspiration:
            lines.append(origin(a.inspiration, show(a.inspiration.reason)))
        if a.support:
            lines.append(phrase("self.experiment.support", text=show(a.support)))
        funded = a.test_question == a.funded_question
        if funded and a.investment:
            lines.append(phrase("self.experiment.investment", text=show(a.investment)))

        # Le rapprochement précède seulement le choix, jamais le bilan ni une reprise d’enquête.
        echoes = []
        if not resume and not hint and not funded and (history := ctx.frame.get(c.WORK_HISTORY)):
            options = recollection.candidates(history, a, keeper, ctx.frame, store, topic)
            if options:
                association = await write(ctx, recollection.Recall, "recall_work", phrase("self.experiment.recall_tool"),
                                          phrase("self.experiment.recall"), recollection.menu(frame, topic, options),
                                          optional=True)
                if association and (past := association[0].match(options)):
                    source = next(w for w in history if w.id == past.id)
                if not await valid():
                    return
                if past and association:
                    link = c.WORK_RECALLED.draft(aspiration=a.id, attempt=a.attempt, source=past.id,
                                                  voice=association[1])
                    try:
                        await ctx.emit(link, guard=Guard("bilan retrouvé", reads=(memory_c.WITHDRAWAL_SEQ,),
                                                         predicate=current))
                    except Superseded:
                        return
                    revised = next((v for v in ctx.frame.get(c.ASPIRATIONS_FOR(keeper))
                                    if v.id == a.id and v.recalled_at == a.attempt and past.id in v.recalled), None)
                    if not revised:
                        return
                    a = revised
                    echoes = [text for text in (past.observation, past.text, past.limitation) if text]
        names = [*known_names(ctx.frame), ctx.frame.get(identity_c.IDENTITY(keeper)).name]
        books = ()
        topics = ()
        if not resume:
            books = shelf(ctx.frame, store, a)
            if not funded:
                topics = inquiries.topics(ctx.frame, ctx.ports)
            if retrying:
                if withheld:
                    lines.append(phrase("self.experiment.withheld"))
                lines.append(phrase("self.experiment.retry"))
                if blocked and topics and topics[0].local:
                    if personal := protected_texts(a, keeper, store):
                        terms = vocabulary(personal)
                        avoid = [terms[i] for i in blocked if i < len(terms) and private(terms[i], names)]
                        if avoid:
                            lines.extend((UNTRUSTED_NOTE, phrase("self.experiment.avoid",
                                                                terms=quoted(", ".join(avoid)))))
            options, drafts = writings.menu(a, texts)
            choice = context(options)
            if note and hint:
                day, text = frame.local(note.at).date().isoformat(), quoted(neutral(hint))
                suggestion = (phrase("self.experiment.style", day=day, text=text) if note.style
                              else phrase("self.experiment.affinity", day=day, text=text))
                choice.extend((UNTRUSTED_NOTE, suggestion))
            if past:
                day = frame.local(past.born_at).date().isoformat()
                choice.extend((UNTRUSTED_NOTE, phrase("self.experiment.recalled", day=day, text=passage(past))))
            made = await choose(ctx, choice, books, topics, drafts)
            if not made or not await valid():
                return
            plan, author = made
            protected = Workshop(sketches=[hint, *echoes])
            if any(protected.copied(value) for value in plan.model_dump().values() if isinstance(value, str)):
                return
            if plan.programme and (not plan.b.strip() or isinstance(plan, Choice) and (plan.lecture or plan.attente.strip())
                                   or isinstance(plan, InquiryChoice) and plan.topic):
                return
            if isinstance(plan, ProjectChoice) and plan.objectif.strip() and not plan.projet:
                return
            # Les deux champs vides font partie du choix proposé. Une réponse incomplète reste un échec.
            if ({"a", "b"} <= plan.model_fields_set and not plan.reprendre and not plan.a.strip() and not plan.b.strip()
                    and not (isinstance(plan, Choice) and (plan.lecture or plan.attente.strip()))
                    and not (isinstance(plan, InquiryChoice) and plan.topic)):
                reasons = reflections(plan, names, [*texts.values(), *memories])
                draft = c.EXPERIMENT_DEFERRED.draft(aspiration=a.id, attempt=a.attempt, question_ref=a.question,
                                                     voice=author, about=a.about, affinity_seen=affinity_seen, **reasons)
                try:
                    await ctx.emit(draft, guard=Guard("essai différé", reads=(memory_c.WITHDRAWAL_SEQ,), predicate=current))
                except Superseded:
                    return
                self.retry.pop(a.id, None)
                return
            if isinstance(plan, Choice):
                if plan.reprendre and (plan.lecture or plan.attente.strip()
                                       or isinstance(plan, InquiryChoice) and plan.topic):
                    return
                if Workshop(sketches=writings.pieces(options, texts)).copied(plan.attente):
                    return

        if resume and resume.outcome:
            author = resume.voice
            checked = await review_project(ctx, context(), a, resume, texts, valid)
            result = c.PROJECT_REVIEWED
        elif resume:
            author = resume.voice
            selected = (Source(resume.goal, seq, key) for seq, key in resume.readings)
            books = books_from(selected, store, a)
            expectation = private(texts[resume.expectation], names)
            if not expectation:
                return
            checked = await study(ctx, context(), books, store, expectation, resume.id, local=resume.local)
            result = c.STUDIED
        elif isinstance(plan, InquiryChoice) and plan.topic:
            if await request_inquiry(ctx, a, topics, plan, author, names, current, self.rejected, affinity_seen,
                                     " ".join((hint, *echoes))):
                self.retry.pop(a.id, None)
            return
        elif isinstance(plan, Choice) and plan.lecture:
            if plan.lecture > len(books) or plan.a.strip() or plan.b.strip():
                return
            book = books[plan.lecture - 1]
            expectation = private(plan.attente, names)
            if not (expectation and book.source.available(ctx.frame)):
                return
            checked = await study(ctx, context(), (book,), store, expectation)
            result = c.STUDIED
        else:
            # Sans lecture ni sujet choisi, une attente superflue ne quitte pas l'atelier.
            checked = await compare(ctx, context(), plan, names, texts, options, a.kept)
            result = c.COMPARED

        if not checked or not await valid():
            return
        review, voice, evidence = checked
        # Le témoignage oriente l’essai. Il ne peut pas en tenir lieu, même cité dans une variante.
        quotes = (review.extrait_a, review.extrait_b) if isinstance(review, Review) else (review.extrait,)
        if any(q.strip() in text for q in quotes if len(q.strip()) >= MIN_QUOTE for text in (*memories, *echoes)):
            return
        protected = Workshop(sketches=[*memories, hint, *echoes])
        if any(protected.copied(t) or (t.strip() and any(t.strip() in raw for raw in memories))
               for t in review.conclusions()):
            return
        finding, question = private(review.impression, names), private(review.suite, names)
        assessment = private(review.bilan, names)
        if (not assessment or (review.impression.strip() and not finding)
                or (review.suite.strip() and (review.abandonner or not question))):
            return
        detail = reflections(review, names, [*texts.values(), review.impression, review.bilan, review.suite])
        draft = result.draft(aspiration=a.id, question_ref=a.test_question, attempt=a.attempt, anchors=a.anchors,
                             author=author, voice=voice, finding=finding, assessment=assessment, question=question,
                             delay=review.delai, drop=review.abandonner, reviewed_end=review.abandonner,
                             about=a.about, affinity_seen=affinity_seen,
                             **detail, **evidence)
        try:
            await ctx.emit(draft, guard=Guard("essai privé", reads=(memory_c.WITHDRAWAL_SEQ,), predicate=current))
        except Superseded:
            return
        self.retry.pop(a.id, None)
