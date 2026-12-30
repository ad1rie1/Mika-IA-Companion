"""Une question libre, deux réalisations privées, puis une relecture indépendante (ADR 0426)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from mika.contracts import body as body_c
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import runtime as rt
from mika.contracts import self_ as c
from mika.faculties.self.aspirations import Workshop, private
from mika.faculties.self.faculty import SELF, SelfState
from mika.faculties.self.inner import keeper_of, personal_sources
from mika.faculties.self.narrative import known_names
from mika.faculties.self.params import params
from mika.faculties.self.persona import persona_for
from mika.kernel.clock import DAY, HOUR
from mika.kernel.events import VoiceProvenance
from mika.kernel.faculty import CatchUp, schema_of
from mika.kernel.frame import Frame
from mika.kernel.guards import Guard, Superseded
from mika.kernel.language import quoted
from mika.kernel.prompt import neutral
from mika.ports.llm import LLMRequest, Message, ToolDecl
from mika.vocab.phrasebook import phrase
from mika.vocab.words import same_words


class Pair(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    a: str = Field(max_length=600)
    b: str = Field(max_length=600)


class Review(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    extrait_a: str = Field(min_length=1, max_length=300)
    extrait_b: str = Field(min_length=1, max_length=300)
    impression: str = Field(max_length=360, description=phrase("self.experiment.insight"))
    suite: str = Field(default="", max_length=300, description=phrase("self.experiment.follow"))
    delai: int = Field(default=1, ge=1, le=90, description=phrase("self.inner.fields.delay"))
    abandonner: bool = Field(default=False, description=phrase("self.experiment.drop"))


@SELF.reducer(c.EXPERIMENT_STARTED)
def started(s: SelfState, e, cx) -> SelfState:
    d, inner = e.data, s.inner
    a = next((v for v in inner.aspirations if v.id == d.aspiration), None)
    if not (a and a.active(e.at) and a.question and a.question == d.question_ref and a.due <= e.at):
        return s
    # Une panne ou un redémarrage coûte aussi une tentative. Aucun rattrapage en rafale.
    reserved = replace(a, attempts=a.attempts + 1, attempt=e.seq, due=e.at + DAY)
    return replace(s, inner=replace(inner, aspirations=tuple(reserved if v == a else v for v in inner.aspirations)))


@SELF.reducer(c.COMPARED)
def compared(s: SelfState, e, cx) -> SelfState:
    d, inner = e.data, s.inner
    a = next((v for v in inner.aspirations if v.id == d.aspiration), None)
    if not (a and a.active(e.at) and a.question and a.question == d.question_ref and a.attempt and a.attempt == d.attempt
            and d.about == a.about and d.first.ref and d.second.ref and d.finding.ref):
        return s
    if d.drop:
        remaining = tuple(v for v in inner.aspirations if v != a)
    else:
        result = c.Comparison(e.seq, d.first.ref, d.second.ref, d.finding.ref)
        due = e.at + d.delay * DAY
        question = d.question.ref if d.question and a.active(due) else ""
        updated = replace(a, comparison=result, attempt=0, question=question or "", due=due if question else 0)
        remaining = tuple(updated if v == a else v for v in inner.aspirations)
    return replace(s, inner=replace(inner, aspirations=remaining))


def available(view: Any) -> bool:
    return view.get(body_c.SLEEP) == body_c.SleepPhase.AWAKE and not view.get(rt.AWAITING)


def passage(piece: str, other: str, quote: str) -> tuple[int, int] | None:
    """L'extrait doit permettre de retrouver la production concernée."""
    quote = quote.strip()
    if not any(ch.isalnum() for ch in quote) or quote not in piece or quote in other:
        return None
    start = piece.index(quote)
    return start, start + len(quote)


async def write[T: BaseModel](ctx: Any, model: type[T], name: str, purpose: str, instruction: str,
                              lines: list[str]) -> tuple[T, VoiceProvenance] | None:
    persona = persona_for(ctx.frame, "full")
    req = LLMRequest(role="narrative", call_id=f"{ctx.run_id}#{name}", persona=persona,
                     system_stable=f"{persona.text}\n\n{instruction}", messages=(Message("user", "\n".join(lines)),),
                     tools=(ToolDecl(name, purpose, schema_of(model)),), max_tokens=1200, lane="background", priority=4)
    response = await ctx.llm.call(req)
    if (response.truncated_tool_call or response.stop in ("refusal", "max_tokens")
            or len(response.tool_calls) != 1 or response.tool_calls[0].name != name):
        return None
    try:
        data = model.model_validate(dict(response.tool_calls[0].args))
    except ValidationError:
        return None
    return data, VoiceProvenance(call_id=req.call_id, persona_hash=persona.hash, role=req.role, model=response.model)


@SELF.process("self.experiment", wake_on=[c.INNER_NARRATED, body_c.WOKE, c.COMPARED], catch_up=CatchUp.ONCE,
              max_quantum_s=HOUR)
class Experiment:
    def __init__(self) -> None:
        self.retry: dict[int, int] = {}

    def pending(self, state: SelfState, frame: Frame) -> tuple[int, c.AspirationRef] | None:
        inner = state.inner
        if not inner.aspirations or inner.keeper != keeper_of(frame) or not available(frame):
            return None
        budget = params(frame.env.params_of("self", frame.root)).experiment_budget
        return min(((max(a.due, self.retry.get(a.id, 0)), a) for a in inner.aspirations
                    if a.question and a.attempts < budget and a.active(frame.now)),
                   key=lambda pair: (pair[0], pair[1].id), default=None)

    def next_due(self, state: SelfState, frame: Frame, last_run: int | None) -> int | None:
        pending = self.pending(state, frame)
        return max(frame.now, pending[0]) if pending else None

    async def run(self, ctx: Any) -> None:
        frame, state, store = ctx.frame, ctx.state, ctx.ports.get("store")
        pending = self.pending(state, frame)
        if not pending or pending[0] > frame.now or store is None or ctx.llm is None:
            return
        _, a = pending
        self.retry = {v.id: self.retry[v.id] for v in state.inner.aspirations if v.id in self.retry}
        self.retry[a.id] = frame.now + DAY
        keeper = state.inner.keeper
        if not personal_sources(a.aim.sources, a.lineage, keeper, (), store, frame):
            return
        prior = a.comparison
        refs = a.private_refs()
        texts = store.content(refs)
        if not all(texts.get(r) for r in refs):
            return

        def current(view):
            return available(view) and keeper_of(view) == keeper and a in view.get(c.ASPIRATIONS_FOR(keeper))

        try:
            draft = c.EXPERIMENT_STARTED.draft(aspiration=a.id, question_ref=a.question)
            commit = await ctx.emit(draft, guard=Guard("question privée", reads=(memory_c.WITHDRAWAL_SEQ,),
                                                       predicate=current))
        except Superseded:
            return
        reserved = next((v for v in ctx.frame.get(c.ASPIRATIONS_FOR(keeper)) if v.attempt == commit.seqs[0]), None)
        if not reserved:
            return
        a = reserved

        def show(ref: str) -> str:
            return quoted(neutral(texts[ref]))

        lines = [phrase("self.experiment.aim", text=show(a.ref)),
                 phrase("self.experiment.question", text=show(a.question))]
        if a.sketch:
            lines.append(phrase("self.inner.draft", text=show(a.sketch)))
        made = await write(ctx, Pair, "make_pair", phrase("self.experiment.pair"), phrase("self.experiment.make"), lines)
        if not made or not current(await ctx.refresh()):
            return
        pair, author = made
        names = [*known_names(ctx.frame), ctx.frame.get(identity_c.IDENTITY(keeper)).name]
        first, second = private(pair.a, names), private(pair.b, names)
        if not (first and first.text and second and second.text):
            return
        x, y = first.text, second.text
        # Reprendre un témoin est légitime si la comparaison apporte bien une variante nouvelle.
        if same_words(x, y) or all(any(same_words(t, old) for old in texts.values()) for t in (x, y)):
            return
        lines.extend((phrase("self.experiment.first", text=quoted(neutral(x))),
                      phrase("self.experiment.second", text=quoted(neutral(y)))))
        if prior:
            lines.append(phrase("self.experiment.past", text=show(prior.finding)))
        read = await write(ctx, Review, "compare_pair", phrase("self.experiment.review"),
                           phrase("self.experiment.read"), lines)
        if not read:
            return
        review, voice = read
        left, right = passage(x, y, review.extrait_a), passage(y, x, review.extrait_b)
        finding, question = private(review.impression, names), private(review.suite, names)
        if not left or not right or not finding or Workshop(sketches=[x, y]).copied(review.impression):
            return
        if review.suite.strip() and (review.abandonner or not question):
            return
        draft = c.COMPARED.draft(aspiration=a.id, question_ref=a.question, attempt=a.attempt,
                                 first=first, second=second, author=author,
                                 voice=voice, passages=(left, right), finding=finding, question=question,
                                 delay=review.delai, drop=review.abandonner, about=a.about)
        try:
            await ctx.emit(draft, guard=Guard("essai privé", reads=(memory_c.WITHDRAWAL_SEQ,), predicate=current))
        except Superseded:
            return
        self.retry.pop(a.id, None)
