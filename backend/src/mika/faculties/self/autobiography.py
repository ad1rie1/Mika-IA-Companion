"""Une lecture datée de son propre parcours (ADR 0446). Aucun ancien portrait ne sert de preuve."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidatorFunctionWrapHandler,
    field_validator,
)

from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import projects as projects_c
from mika.contracts import self_ as c
from mika.contracts import social as social_c
from mika.faculties.self import encounters, recollection
from mika.faculties.self.aspirations import Workshop, excerpt_in
from mika.faculties.self.company import private_owner
from mika.faculties.self.experiments import write
from mika.faculties.self.faculty import SELF, SelfState
from mika.faculties.self.inner import affinity_text, keeper_of, recovered_personal, shared_with
from mika.faculties.self.narrative import complete, known_names, record_story, story_text
from mika.faculties.self.params import params
from mika.faculties.self.persona import persona_for
from mika.faculties.self.records import Affinity, Life
from mika.faculties.self.work_memory import Result, independent_results, passage, results, style_pair, words
from mika.kernel.clock import DAY
from mika.kernel.events import Content, VoiceProvenance
from mika.kernel.faculty import CatchUp, Zone, schema_of
from mika.kernel.frame import Frame
from mika.kernel.guards import Guard
from mika.kernel.language import quoted
from mika.kernel.prompt import UNTRUSTED_NOTE, Fragment, SectionBody, neutral
from mika.ports.llm import LLMRequest, Message, ToolDecl
from mika.vocab.episodes import CONVERSATIONAL
from mika.vocab.knowledge import Known
from mika.vocab.lineage import merged
from mika.vocab.people import mentions
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity
from mika.vocab.words import fold

TOOL = "record_self_view"


type Passage = Known | Result


class Quote(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    passage: int = Field(gt=0)
    extrait: str = Field(min_length=8, max_length=240)


class Glimpse(Quote):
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


class Inclination(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    avant: Quote
    maintenant: Quote
    nuance: str = Field(min_length=1, max_length=360)


class Gesture(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    constat_avant: str = Field(min_length=8, max_length=240)
    constat_maintenant: str = Field(min_length=8, max_length=240)
    maniere: str = Field(min_length=1, max_length=300)


class StudioReading(Reading):
    affinite: Inclination | None = None

    @field_validator("affinite", "geste", mode="wrap", check_fields=False)
    @classmethod
    def optional_evidence(cls, value: Any, handler: ValidatorFunctionWrapHandler) -> Inclination | Gesture | None:
        # Un extrait incomplet dans cette option ne doit pas faire perdre un portrait valide.
        try:
            return handler(value)
        except ValidationError:
            return None


class CreativeReading(StudioReading):
    geste: Gesture | None = None


@SELF.fact(c.AFFINITIES_AVAILABLE)
def _affinities(s: SelfState, cx) -> tuple[tuple[int, int], ...]:
    if s.inner.masked or s.inner.stale:
        return ()
    return tuple((note.revision, note.consulted) for note in s.inner.life.affinities if not note.consulted or note.style)


@SELF.fact(c.LIFE_MOMENTS)
def _moments(s: SelfState, cx) -> tuple[tuple[int, int], ...]:
    return s.inner.life.moments


@SELF.fact(c.SELF_VIEW, reads=[identity_c.OWNERS, identity_c.PERSON, social_c.CLOSENESS,
                              c.INTERESTS, projects_c.PERSONAL_RESULT])
def _view(s: SelfState, cx, person: str) -> c.SelfView | None:
    life = s.inner.life
    if (person and person == s.inner.keeper and life.view and keeper_of(cx.facts) == person
            and encounters.confirmed(life.archive, life.view.reports, cx.facts)):
        return life.view
    return None


@SELF.reducer(c.LOOKED_BACK)
def _looked_back(s: SelfState, e, cx) -> SelfState:
    d, life = e.data, s.inner.life
    if d.keeper != s.inner.keeper or d.through <= life.through:
        return s
    window = life.reading(d.archived)
    if window is None or any(w.at > e.at for w in window.work):
        return s
    reports = tuple(w.id for w in window.work if w.encounter)
    work, dates = {w.id: w for w in window.work}, dict(window.moments)
    grounded = (set(d.lineage.sources) == window.sources and d.results == tuple(work)
                and d.about == window.about and d.through == max(dates, default=0) < e.seq
                and all(set(w.lineage.requirements) <= set(d.lineage.requirements) for w in window.work))
    view = None
    if (grounded and d.past and d.present and d.past.ref and d.present.ref
            and len(d.citations) == (3 if d.influence else 2) and set(d.citations) <= set(window.moments)):
        view = c.SelfView(e.seq, e.at, d.past.ref, d.present.ref, d.influence.ref if d.influence else "",
                          d.wish.ref if d.wish else "", d.citations, d.lineage, window.anchors,
                          tuple((w.id, w.method) for w in window.work), d.about, reports)

    notes = life.affinities
    # Avant 0458 le journal remplaçait l’unique intuition même en cas d’abstention.
    if d.retired is None and any(w.id > life.through for w in life.work):
        notes = ()
    fresh = None
    if grounded and d.affinity and d.affinity.ref and len(d.affinity_sources) == 2:
        i, j = d.affinity_sources
        if (i in work and j in work and life.through < j <= d.through and i < j < e.seq
                and work[i].finding and work[j].finding and work[i].finding != work[j].finding
                and independent_results(work[i], work[j]) and set(work[i].pieces).isdisjoint(work[j].pieces)
                and dates[j] - dates[i] >= params(cx.params).narrative_lookback_us):
            style = d.style.ref if style_pair(work[i], work[j]) and d.style and d.style.ref else ""
            fresh = Affinity(e.seq, e.at, d.affinity.ref, (i, j), window.anchors, d.lineage, d.about,
                             style=style, reports=reports)
    if (grounded and d.retired and d.revision_voice and life.through < d.counterexample <= d.through
            and d.counterexample in work and work[d.counterexample].finding
            and (not d.affinity or fresh and d.counterexample == fresh.sources[-1])):
        notes = tuple(n for n in notes if n.revision != d.retired)
    if fresh:
        notes = (fresh, *notes)
    return replace(s, inner=replace(s.inner, life=replace(life, view=view, through=d.through,
                                                        at=e.at, affinities=notes)))


def materials(life: Life, person: str, store: Any, frame: Frame) -> list[Passage]:
    """Les droits des souvenirs d’origine restent nécessaires, même hors des douze repères."""
    found = {k.id: k for k in recovered_personal(set(life.anchors), (), person, store) if k.text}
    if set(found) != set(life.anchors) or not all(shared_with(w.lineage, person, frame) for w in life.work):
        return []
    work = results(life.work, dict(life.moments), store)
    if len(work) != len(life.work):
        return []
    seen: list[Passage] = []
    for i, at in life.moments:
        if i in work:
            seen.append(work[i])
        elif found[i].born_at == at:
            seen.append(replace(found[i], text=found[i].text[:800]))
        else:
            return []
    return seen


def _passage(k: Passage) -> str:
    if isinstance(k, Known):
        return quoted(neutral(k.text))
    return passage(k)


def reading_model(seen: Sequence[Passage], through: int, span: int) -> type[Reading]:
    eligible = affinity_pairs(seen, through, span)
    if any(style_pair(a, b) for a, b in eligible.values()):
        return CreativeReading
    return StudioReading if eligible else Reading


def request(frame: Frame, call_id: str, seen: Sequence[Passage], through: int) -> LLMRequest:
    persona = persona_for(frame, "full")
    lines = [phrase("self.autobiography.passage", number=i, day=frame.local(k.born_at).date().isoformat(),
                    text=_passage(k), fresh=phrase("self.autobiography.fresh") if k.id > through else "")
             for i, k in enumerate(seen, 1)]
    system = phrase("self.autobiography.system")
    if any(isinstance(k, Result) for k in seen):
        system += "\n\n" + phrase("self.autobiography.work")
    span = params(frame.env.params_of("self", frame.root)).narrative_lookback_us
    model = reading_model(seen, through, span)
    if model is not Reading:
        system += "\n\n" + phrase("self.autobiography.affinity", days=f"{span / DAY:g}")
    if model is CreativeReading:
        system += "\n\n" + phrase("self.autobiography.gesture")
        for i, k in enumerate(seen):
            if isinstance(k, Result) and k.crafted and k.observation:
                lines[i] += "\n" + (phrase("self.autobiography.guided") if k.style_seen else phrase("self.autobiography.made"))
                if k.drawing_change:
                    lines[i] += "\n" + phrase(f"self.autobiography.change.{k.drawing_change}")
    return LLMRequest(role="narrative", call_id=call_id, persona=persona,
                      system_stable=f"{persona.text}\n\n{system}",
                      messages=(Message("user", "\n".join(lines)),),
                      tools=(ToolDecl(TOOL, phrase("self.autobiography.tool"), schema_of(model)),),
                      max_tokens={Reading: 850, StudioReading: 1200, CreativeReading: 1500}[model],
                      lane="background", priority=3)


def _same_passage(left: Passage, right: Passage) -> bool:
    def texts(k: Passage) -> set[str]:
        values = (k.text, k.observation) if isinstance(k, Result) else (k.text,)
        return {fold(t) for t in values if t}
    return bool(texts(left) & texts(right))


def affinity_pairs(seen: Sequence[Passage], through: int, span: int) -> dict[tuple[int, int], tuple[Result, Result]]:
    """Deux impressions sur des pièces indépendantes. La fréquence d’une méthode ne compte pas."""
    notes = [(i, k) for i, k in enumerate(seen, 1) if isinstance(k, Result) and k.text and k.sources]
    return {(i, j): (a, b) for i, a in notes for j, b in notes
            if a.id < b.id and b.id > through and b.born_at - a.born_at >= span
            and independent_results(a, b) and set(a.sources).isdisjoint(b.sources) and not _same_passage(a, b)}


def _original(text: str, seen: Sequence[Passage], names: list[str]) -> bool:
    private = [k.text for k in seen if k.text]
    private.extend(t for k in seen if isinstance(k, Result) for t in (k.observation, k.limitation) if t)
    return (bool(text.strip()) and neutral(text) == text and story_text(text) == text and not mentions(text, names)
            and not Workshop(sketches=private).copied(text))


def support(note: Inclination, seen: Sequence[Passage], through: int, span: int, names: list[str]) -> tuple[int, ...]:
    pair = affinity_pairs(seen, through, span).get((note.avant.passage, note.maintenant.passage))
    if not pair or not note.nuance.rstrip().endswith((".", "!", "?", "…")) or not _original(note.nuance, seen, names):
        return ()
    left, right = (" ".join(p.extrait.split()) for p in (note.avant, note.maintenant))
    if (fold(left) == fold(right) or not excerpt_in(left, pair[0].text) or not excerpt_in(right, pair[1].text)
            or Workshop(sketches=[left, right]).copied(note.nuance)):
        return ()
    return pair[0].id, pair[1].id


def gesture_text(gesture: Gesture, note: Inclination, seen: Sequence[Passage], names: list[str]) -> str:
    """Préciser une affinité déjà validée avec les constats des deux mêmes essais."""
    a, b = seen[note.avant.passage - 1], seen[note.maintenant.passage - 1]
    if not isinstance(a, Result) or not isinstance(b, Result) or not style_pair(a, b):
        return ""
    left, right = (" ".join(t.split()) for t in (gesture.constat_avant, gesture.constat_maintenant))
    text = gesture.maniere.strip()
    if (fold(left) == fold(right) or not excerpt_in(left, a.observation) or not excerpt_in(right, b.observation)
            or excerpt_in(left, a.text) or excerpt_in(right, b.text)
            or not text.endswith((".", "!", "?", "…")) or not _original(text, seen, names)
            or Workshop(sketches=[left, right, note.nuance, note.avant.extrait, note.maintenant.extrait]).copied(text)):
        return ""
    return text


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
        if fold(excerpt) in excerpts or not excerpt_in(excerpt, *evidence_texts):
            return ()
        if cited and k.born_at <= cited[-1].born_at:
            return ()
        if any(set(k.sources).intersection(old.sources) or _same_passage(k, old) for old in cited):
            return ()
        cited.append(k)
        excerpts.append(fold(excerpt))
    if cited[-1].id <= through or cited[-1].born_at - cited[0].born_at < span:
        return ()
    for text in [*(p.regard for p in evidence), *([view.a_garder] if view.a_garder is not None else [])]:
        if not _original(text, seen, names):
            return ()
    return tuple((k.id, k.born_at) for k in cited)


class Decision(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    ancienne: int = Field(ge=0)
    preuve: Quote | None


class Revision(Decision):
    choix: Literal["distincte", "maintenir", "remplacer"]


class Reassessment(Decision):
    choix: Literal["distincte", "retirer"]


async def reconsider(ctx: Any, seen: Sequence[Passage], sources: tuple[int, ...], proposal: str,
                     style: str) -> tuple[bool, int, int, VoiceProvenance | None]:
    """La première lecture est déjà terminée. Seule la décision de conserver ou de réviser reste ouverte."""
    inner, store = ctx.state.inner, ctx.ports["store"]
    recent = [(i, k) for i, k in enumerate(seen, 1)
              if isinstance(k, Result) and k.text and k.id > inner.life.through]
    unchanged = (True, 0, 0, None)
    if not recent or not inner.life.affinities:
        return unchanged
    prior = [(n, text) for n in inner.life.affinities
             if (text := affinity_text(inner, inner.keeper, store, ctx.frame, n, include_both=True))]
    if not prior:
        return unchanged
    lines = [UNTRUSTED_NOTE]
    for i, (_, text) in enumerate(prior, 1):
        lines.append(phrase("self.autobiography.prior", number=i, text=quoted(neutral(text))))
    for i, k in recent:
        lines.append(phrase("self.autobiography.recent", number=i, text=passage(k)))
    if proposal:
        lines.append(phrase("self.autobiography.proposal", text=quoted(neutral(" ".join(filter(None, (proposal, style)))))))
    choice = await write(ctx, Revision if proposal else Reassessment, "revise_affinity",
                         phrase("self.autobiography.revise_tool"),
                         phrase("self.autobiography.revise") if proposal else phrase("self.autobiography.reassess"),
                         lines, optional=True)
    if choice:
        decision, voice = choice
        if 1 <= decision.ancienne <= len(prior):
            old = prior[decision.ancienne - 1][0]
            if decision.choix == "maintenir":
                return False, 0, 0, voice
            proof = decision.preuve
            if proof and decision.choix in ("remplacer", "retirer"):
                for i, k in recent:
                    if i != proof.passage or not excerpt_in(proof.extrait, k.text):
                        continue
                    if decision.choix == "retirer" or (sources and k.id == sources[-1]):
                        return True, old.revision, k.id, voice
    # Une formule identique ne suffit jamais à fabriquer une autre affinité.
    if proposal and any(fold(proposal) == fold(t) for _, text in prior for t in text.splitlines()):
        return False, 0, 0, None
    return unchanged


def extended(life: Life, person: str, store: Any, frame: Frame) -> tuple[Life, list[Passage]]:
    """Compléter les repères sans leur retirer une seule place. Chaque bilan est relu avec ses limites."""
    seen = materials(life, person, store, frame)
    if not life.archive or (life.moments and not seen):
        return life, seen
    occupied = {source for k in seen if isinstance(k, Result) for source in k.sources}
    pool = tuple(w for w in life.archive if w.at <= frame.now and occupied.isdisjoint(w.pieces))
    options = recollection.readable(pool, person, frame, store)
    topic = " ".join(_passage(k) for k in seen if k.id > life.through)
    extra = recollection.shortlist(list(options.values()), topic, 4)
    if not extra:
        return life, seen
    window = life.reading(tuple(w.id for w in extra))
    if window is None:
        return life, seen
    return window, sorted((*seen, *extra), key=lambda k: (k.born_at, k.id))


@SELF.process("self.look_back", wake_on=[c.INNER_NARRATED, c.COMPARED, c.STUDIED, c.PROJECT_REVIEWED],
              catch_up=CatchUp.ONCE, max_quantum_s=6 * 3600)
class LookBack:
    def __init__(self) -> None:
        self.retry_at = 0

    def next_due(self, state: SelfState, frame: Frame, last_run: int | None) -> int | None:
        life = state.inner.life
        dated = (*life.moments, *((w.id, w.at) for w in life.archive))
        if state.inner.masked or state.inner.stale or len(dated) < 2 or max(dict(dated)) <= life.through:
            return None
        span = params(frame.env.params_of("self", frame.root)).narrative_lookback_us
        dates = [at for _, at in dated]
        if (max(dates) - min(dates) < span or not state.inner.keeper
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
        person = inner.keeper
        life, seen = extended(inner.life, person, store, frame)
        ids = set(dict(life.moments))
        if (len(seen) < 2 or max(ids) <= life.through
                or seen[-1].born_at - seen[0].born_at < p.narrative_lookback_us):
            return
        req = request(frame, ctx.run_id, seen, life.through)
        response = await ctx.llm.call(req)
        if not complete(response, TOOL) or not response.tool_calls:
            return
        try:
            model = reading_model(seen, life.through, p.narrative_lookback_us)
            reading = model.model_validate(response.tool_calls[0].args)
            view = reading.parcours
        except ValidationError:
            return
        citations = sources = ()
        style = ""
        note = reading.affinite if isinstance(reading, StudioReading) else None
        if view or note:
            names = [*known_names(frame), frame.get(identity_c.IDENTITY(person)).name]
        if note:
            sources = support(note, seen, life.through, p.narrative_lookback_us, names)
            if sources and isinstance(reading, CreativeReading) and reading.geste:
                style = gesture_text(reading.geste, note, seen, names)
        if view:
            citations = interpret(view, seen, life.through, p.narrative_lookback_us, names)
            if not citations:
                view = None

        archived = tuple(w.id for w in life.work[len(inner.life.work):])
        reports = tuple(w.id for w in life.work if w.encounter)
        if inner.life.affinities:
            # La nouvelle base de la garde doit toujours correspondre à la première lecture.
            before = frame.get(memory_c.WITHDRAWAL_SEQ)
            current = await ctx.refresh()
            if (current.get(memory_c.WITHDRAWAL_SEQ) != before or ctx.state.inner != inner
                    or keeper_of(current) != person or not encounters.confirmed(inner.life.archive, reports, current, store)):
                return
        proposal = note.nuance if note and sources else ""
        accept, retired, counter, revision_voice = await reconsider(ctx, seen, sources, proposal, style)
        if not accept:
            sources, style = (), ""
        checked = tuple(dict.fromkeys((*reports, *(i for n in inner.life.affinities
                                                    if n.revision == retired for i in n.reports))))

        def private(text: str | None) -> Content | None:
            return Content.of(text, level=int(Sensitivity.PERSONAL)) if text else None

        await record_story(ctx, c.LOOKED_BACK.draft(
            keeper=person, through=max(ids), citations=citations, about=life.about,
            results=tuple(w.id for w in life.work), archived=archived, retired=retired,
            counterexample=counter, revision_voice=revision_voice,
            lineage=merged(*(k.lineage for k in seen if isinstance(k, Known)), *(w.lineage for w in life.work)),
            past=private(view.avant.regard if view else None), present=private(view.maintenant.regard if view else None),
            influence=private(view.influence.regard if view and view.influence else None),
            wish=private(view.a_garder if view else None),
            affinity=private(note.nuance if note and sources else None), affinity_sources=sources, style=private(style),
            voice=VoiceProvenance(call_id=req.call_id, persona_hash=req.persona.hash, role=req.role, model=response.model)),
            guard=Guard("souvenirs comparés", reads=(c.LIFE_MOMENTS, c.WORK_HISTORY),
                        predicate=lambda v: keeper_of(v) == person and encounters.confirmed(inner.life.archive, checked, v)))


@SELF.enricher("autobiography", episodes=CONVERSATIONAL, deadline_ms=300,
               reads=[c.SELF_VIEW, identity_c.PERSON, identity_c.PRESUMED, identity_c.SPEAKS_AS_OWNER,
                      c.INTERESTS, projects_c.PERSONAL_RESULT])
async def _personal(s: SelfState, frame: Frame, ports: Mapping[str, Any]) -> tuple[int, str] | None:
    ep, aud, store = frame.episode, frame.audience, ports.get("store")
    if (not s.inner.life.view or not private_owner(frame, s.inner.keeper) or store is None
            or not frame.get(identity_c.SPEAKS_AS_OWNER(ep.target)) or frame.get(identity_c.PERSON(ep.target)) != aud.person):
        return None
    view = frame.get(c.SELF_VIEW(aud.person))
    if (not view or not view.allowed(aud.person, aud, *identity_c.resolvers(frame.get))
            or not encounters.confirmed(s.inner.life.archive, view.reports, frame, store)):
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
