"""Une lecture datée de son propre parcours (ADR 0446). Aucun ancien portrait ne sert de preuve."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import self_ as c
from mika.contracts import social as social_c
from mika.faculties.self.aspirations import Workshop
from mika.faculties.self.company import private_owner
from mika.faculties.self.faculty import SELF, SelfState
from mika.faculties.self.inner import keeper_of, recovered_personal, shared_with
from mika.faculties.self.narrative import complete, known_names, record_story, story_text
from mika.faculties.self.params import params
from mika.faculties.self.persona import persona_for
from mika.faculties.self.records import Life
from mika.kernel.events import Content, VoiceProvenance
from mika.kernel.faculty import CatchUp, Zone, schema_of
from mika.kernel.frame import Frame
from mika.kernel.guards import Guard
from mika.kernel.language import quoted
from mika.kernel.prompt import Fragment, SectionBody, neutral
from mika.ports.llm import LLMRequest, Message, ToolDecl
from mika.vocab.episodes import CONVERSATIONAL
from mika.vocab.knowledge import Known
from mika.vocab.lineage import merged
from mika.vocab.people import mentions
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity
from mika.vocab.words import fold

TOOL = "record_self_view"


@dataclass(frozen=True)
class Result:
    """Le bilan lui-même fait date. Ses motifs et les pièces de travail ne quittent pas l’atelier."""

    id: int
    born_at: int
    sources: tuple[str, ...]
    method: str
    text: str
    observation: str
    limitation: str


type Passage = Known | Result


class Glimpse(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    passage: int = Field(gt=0)
    extrait: str = Field(min_length=8, max_length=240)
    regard: str = Field(min_length=1, max_length=240)


class View(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    avant: Glimpse
    maintenant: Glimpse
    influence: Glimpse | None = None
    a_garder: str | None = Field(default=None, max_length=200)


class Reading(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    parcours: View | None


@SELF.fact(c.LIFE_MOMENTS)
def _moments(s: SelfState, cx) -> tuple[tuple[int, int], ...]:
    return s.inner.life.moments


@SELF.fact(c.SELF_VIEW, reads=[identity_c.OWNERS, identity_c.PERSON, social_c.CLOSENESS])
def _view(s: SelfState, cx, person: str) -> c.SelfView | None:
    if person and person == s.inner.keeper and s.inner.life.view and keeper_of(cx.facts) == person:
        return s.inner.life.view
    return None


@SELF.reducer(c.LOOKED_BACK)
def _looked_back(s: SelfState, e, cx) -> SelfState:
    d, life = e.data, s.inner.life
    if d.keeper != s.inner.keeper or d.through <= life.through:
        return s
    view = None
    if (d.past and d.present and d.past.ref and d.present.ref and len(d.citations) == (3 if d.influence else 2)
            and set(d.citations) <= set(life.moments) and set(d.lineage.sources) == life.sources
            and d.results == tuple(w.id for w in life.work) and d.about == life.about):
        view = c.SelfView(e.seq, e.at, d.past.ref, d.present.ref, d.influence.ref if d.influence else "",
                          d.wish.ref if d.wish else "", d.citations, d.lineage, life.anchors,
                          tuple((w.id, w.method) for w in life.work), d.about)
    return replace(s, inner=replace(s.inner, life=replace(life, view=view, through=d.through, at=e.at)))


def materials(life: Life, person: str, store: Any, frame: Frame) -> list[Passage]:
    """Les droits des souvenirs d’origine restent nécessaires, même hors des douze repères."""
    found = {k.id: k for k in recovered_personal(set(life.anchors), (), person, store) if k.text}
    if set(found) != set(life.anchors) or not all(shared_with(w.lineage, person, frame) for w in life.work):
        return []
    refs = {r for w in life.work for r in (w.finding, w.observation, w.limitation) if r}
    texts = store.content(sorted(refs)) if refs else {}
    if not all(texts.get(r) for r in refs):
        return []
    work = {w.id: w for w in life.work}
    seen: list[Passage] = []
    for i, at in life.moments:
        if w := work.get(i):
            seen.append(Result(i, at, w.pieces, w.method, texts.get(w.finding, ""),
                               texts.get(w.observation, ""), texts.get(w.limitation, "")))
        elif found[i].born_at == at:
            seen.append(replace(found[i], text=found[i].text[:800]))
        else:
            return []
    return seen


def _passage(k: Passage) -> str:
    if isinstance(k, Known):
        return quoted(neutral(k.text))
    lines = [phrase(f"self.autobiography.methods.{k.method}")]
    if k.observation:
        lines.append(phrase("self.autobiography.observation", text=quoted(neutral(k.observation))))
    if k.text:
        lines.append(phrase("self.autobiography.feeling", text=quoted(neutral(k.text))))
    if k.limitation:
        lines.append(phrase("self.autobiography.limit", text=quoted(neutral(k.limitation))))
    return "\n".join(lines)


def request(frame: Frame, call_id: str, seen: Sequence[Passage], through: int) -> LLMRequest:
    persona = persona_for(frame, "full")
    lines = [phrase("self.autobiography.passage", number=i, day=frame.local(k.born_at).date().isoformat(),
                    text=_passage(k), fresh=phrase("self.autobiography.fresh") if k.id > through else "")
             for i, k in enumerate(seen, 1)]
    system = phrase("self.autobiography.system")
    if any(isinstance(k, Result) for k in seen):
        system += "\n\n" + phrase("self.autobiography.work")
    return LLMRequest(role="narrative", call_id=call_id, persona=persona,
                      system_stable=f"{persona.text}\n\n{system}",
                      messages=(Message("user", "\n".join(lines)),),
                      tools=(ToolDecl(TOOL, phrase("self.autobiography.tool"), schema_of(Reading)),),
                      max_tokens=850, lane="background", priority=3)


def _same_passage(left: Passage, right: Passage) -> bool:
    def texts(k: Passage) -> set[str]:
        values = (k.text, k.observation) if isinstance(k, Result) else (k.text,)
        return {fold(t) for t in values if t}
    return bool(texts(left) & texts(right))


def interpret(view: View, seen: Sequence[Passage], through: int, span: int, names: list[str]) -> tuple[tuple[int, int], ...]:
    """La dernière observation doit être nouvelle. Une influence a son propre appui entre les deux."""
    evidence = [view.avant, view.maintenant]
    if view.influence:
        evidence.insert(1, view.influence)
    cited: list[Passage] = []
    excerpts: list[str] = []
    for proof in evidence:
        if proof.passage > len(seen):
            return ()
        k = seen[proof.passage - 1]
        excerpt = " ".join(proof.extrait.split())
        evidence_texts = (k.text, k.observation) if isinstance(k, Result) else (k.text,)
        if (len(excerpt) < 8 or not any(ch.isalnum() for ch in excerpt) or fold(excerpt) in excerpts
                or not any(excerpt in " ".join(t.split()) for t in evidence_texts)):
            return ()
        if cited and k.born_at <= cited[-1].born_at:
            return ()
        if any(set(k.sources).intersection(old.sources) or _same_passage(k, old) for old in cited):
            return ()
        cited.append(k)
        excerpts.append(fold(excerpt))
    if cited[-1].id <= through or cited[-1].born_at - cited[0].born_at < span:
        return ()
    private = [k.text for k in seen if k.text]
    private.extend(t for k in seen if isinstance(k, Result) for t in (k.observation, k.limitation) if t)
    copied = Workshop(sketches=private).copied
    for text in [*(p.regard for p in evidence), *([view.a_garder] if view.a_garder is not None else [])]:
        if (not text.strip() or neutral(text) != text or story_text(text) != text or mentions(text, names)
                or copied(text)):
            return ()
    return tuple((k.id, k.born_at) for k in cited)


@SELF.process("self.look_back", wake_on=[c.INNER_NARRATED, c.COMPARED, c.STUDIED, c.PROJECT_REVIEWED],
              catch_up=CatchUp.ONCE, max_quantum_s=6 * 3600)
class LookBack:
    def __init__(self) -> None:
        self.retry_at = 0

    def next_due(self, state: SelfState, frame: Frame, last_run: int | None) -> int | None:
        life = state.inner.life
        if len(life.moments) < 2 or max(dict(life.moments)) <= life.through:
            return None
        span = params(frame.env.params_of("self", frame.root)).narrative_lookback_us
        if (life.moments[-1][1] - life.moments[0][1] < span or not state.inner.keeper
                or keeper_of(frame) != state.inner.keeper):
            return None
        return max(frame.now, life.at + span, self.retry_at)

    async def run(self, ctx: Any) -> None:
        frame, inner, store = ctx.frame, ctx.state.inner, ctx.ports.get("store")
        due = self.next_due(ctx.state, frame, None)
        if due is None or due > frame.now or store is None or ctx.llm is None:
            return
        p = params(frame.env.params_of("self", frame.root))
        self.retry_at = frame.now + p.narrative_every_us
        life, person = inner.life, inner.keeper
        ids = set(dict(life.moments))
        seen = materials(life, person, store, frame)
        if not seen:
            return
        req = request(frame, ctx.run_id, seen, life.through)
        response = await ctx.llm.call(req)
        if not complete(response, TOOL) or not response.tool_calls:
            return
        try:
            view = Reading.model_validate(response.tool_calls[0].args).parcours
        except ValidationError:
            return
        citations = ()
        if view:
            names = [*known_names(frame), frame.get(identity_c.IDENTITY(person)).name]
            citations = interpret(view, seen, life.through, p.narrative_lookback_us, names)
            if not citations:
                view = None

        def private(text: str | None) -> Content | None:
            return Content.of(text, level=int(Sensitivity.PERSONAL)) if text else None

        await record_story(ctx, c.LOOKED_BACK.draft(
            keeper=person, through=max(ids), citations=citations, about=life.about,
            results=tuple(w.id for w in life.work),
            lineage=merged(*(k.lineage for k in seen if isinstance(k, Known)), *(w.lineage for w in life.work)),
            past=private(view.avant.regard if view else None), present=private(view.maintenant.regard if view else None),
            influence=private(view.influence.regard if view and view.influence else None),
            wish=private(view.a_garder if view else None),
            voice=VoiceProvenance(call_id=req.call_id, persona_hash=req.persona.hash, role=req.role, model=response.model)),
            guard=Guard("souvenirs comparés", reads=(c.LIFE_MOMENTS,), predicate=lambda v: keeper_of(v) == person))


def words(view: c.SelfView, store: Any) -> tuple[str, str, str, str] | None:
    refs = (view.past, view.present, view.influence, view.wish)
    texts = store.content([r for r in refs if r])
    if all(texts.get(r) for r in refs if r):
        return texts[view.past], texts[view.present], texts.get(view.influence, ""), texts.get(view.wish, "")
    return None


@SELF.enricher("autobiography", episodes=CONVERSATIONAL, deadline_ms=300,
               reads=[c.SELF_VIEW, identity_c.PERSON, identity_c.PRESUMED, identity_c.SPEAKS_AS_OWNER])
async def _personal(s: SelfState, frame: Frame, ports: Mapping[str, Any]) -> tuple[int, str] | None:
    ep, aud, store = frame.episode, frame.audience, ports.get("store")
    if (not s.inner.life.view or not private_owner(frame, s.inner.keeper) or store is None
            or not frame.get(identity_c.SPEAKS_AS_OWNER(ep.target)) or frame.get(identity_c.PERSON(ep.target)) != aud.person):
        return None
    view = frame.get(c.SELF_VIEW(aud.person))
    if not view or not view.allowed(aud.person, aud, *identity_c.resolvers(frame.get)):
        return None
    if not (texts := words(view, store)):
        return None
    past, present, influence, wish = (quoted(neutral(t)) if t else "" for t in texts)
    lines = [phrase("self.autobiography.context", day=frame.local(view.at).date().isoformat(), past=past, present=present)]
    if influence:
        lines.append(phrase("self.autobiography.influence", text=influence))
    if wish:
        lines.append(phrase("self.autobiography.wish", text=wish))
    return view.revision, "\n".join(lines)


@SELF.section("autobiography", zone=Zone.VOLATILE, episodes=CONVERSATIONAL, trim_rank=30,
              title=phrase("self.autobiography.title"))
def _section(s: SelfState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    data = enrich.get("autobiography")
    if (not data or not s.inner.life.view or data[0] != s.inner.life.view.revision
            or not private_owner(frame, s.inner.keeper)):
        return None
    revision, text = data
    sources = (memory_c.provenance_of(revision, c.VIEW_PROVENANCE),)
    return SectionBody(text, level=int(Sensitivity.PERSONAL), provenance=sources, fragments=(Fragment(text, sources),))
