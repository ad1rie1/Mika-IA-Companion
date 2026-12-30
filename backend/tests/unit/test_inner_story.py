"""Son récit intime et ce qu'elle y revoit d'elle (ADR 0391), par ses intentions.

- ce qu'elle a vécu avec sa propriétaire y est, en entier ; ce qu'une autre lui a confié n'y est que par ce que ça lui a
  fait ;
- il ne lui revient que devant qui sait déjà ce qu'il reprend ; les autres ont le récit de tous ;
- un avis sur une nouvelle tient, sans dire qui elle est ;
- elle ne change d'avis sur elle qu'à cause de ce qu'elle a vécu, et sa mémoire le garde.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mika.app.composition import arbitration
from mika.contracts import agency as agency_c
from mika.contracts import memory as mc
from mika.contracts import runtime as rt
from mika.contracts import self_ as c
from mika.contracts import social as social_c
from mika.faculties.identity import IdentityParams
from mika.faculties.memory import recall, recall_sections
from mika.faculties.memory.faculty import (
    Feedback,
    MemoryState,
    _forget_life,
    _reconsideration_noted,
    _reconsidered,
    _withdrawn,
    initiative_scopes,
)
from mika.faculties.memory.hearing import items_by_id
from mika.faculties.memory.hindsight import revised
from mika.faculties.self import SelfState, motivations
from mika.faculties.self.inner import (
    Confide,
    Observation,
    Reflection,
    XRevision,
    _forgot_someone,
    _narrated,
    _reflection,
    _sources_withdrawn,
    _trial_for,
    gather,
    inner_changes,
    keeper_of,
    parse,
    prompt_of,
    reconsidered,
)
from mika.faculties.self.narrative import _said_of_herself, story_ref
from mika.faculties.self.narrative import gather as gather_for_all
from mika.faculties.self.records import Inner
from mika.kernel.arbitration import Candidate, Modulation, pool
from mika.kernel.clock import DAY, HOUR, MINUTE, US
from mika.kernel.episode import Outcome
from mika.kernel.events import Content, Origin, VoiceProvenance
from mika.kernel.frame import Audience
from mika.kernel.state import FrozenDict
from mika.ports.llm import LLMResponse, ToolCall
from mika.runtime.pipeline import EpisodeRequest
from mika.sim.clock import run_virtual
from mika.vocab.circadian import day_fr
from mika.vocab.episodes import Kind
from mika.vocab.lineage import Lineage, subjects
from mika.vocab.privacy import Sensitivity, Verdict
from tests.fixtures.memory import event
from tests.fixtures.mika import at_paris, befriend, boot, build, connect, said
from tests.unit.test_knowledge_coherence import Store
from tests.unit.test_self_story import ALICE, INES, NOW, Her, P

VOICE = VoiceProvenance(call_id="c", persona_hash="h", role="narrative", model="m")
BODY = "Inès m'a dit qu'elle me fabrique une marionnette à moi"
GRIEF = "CANARI-ALICE le divorce d'Alice"
ALONE = "Je préfère qu'on me laisse seule quand ça ne va pas"
NEWS = "Je trouve cette loi sur les données mal écrite"
DOUBT = "Je me suis emballée. Ai-je pris une intention pour une promesse ?"


class Close(Her):
    """Le même cadre, avec qui possède l'installation, et jusqu'où va sa confiance."""

    def __init__(self, owners=(INES,), **kw):
        super().__init__(**kw)
        self.owners = owners

    def get(self, key):
        return self.owners if key.name == "identity.owners" else super().get(key)


def remember(db: Store, seq: int, text: str, who: str = "", *, at: int = NOW - DAY, sensitivity: int = 2, **kw) -> None:
    people = (who,) if who else ()
    db.put(mc.REMEMBERED.draft(text=Content.of(text, level=sensitivity), sensitivity=sensitivity,
                               **{"about": people, "told_by": people, "heard_by": people, "importance": 0.6, **kw}), seq, at)


def opinion(text: str, **kw):
    return mc.BELIEVED.draft(text=Content.of(text), about_self=True, durable=True, knowledge_kind="opinion",
                             importance=mc.DEFINING_IMPORTANCE, origin=mc.OBSERVED, **kw)


def her_life() -> Store:
    db = Store()
    db.texts["cp.label"] = "la city pop"
    # Une préférence déjà établie, distincte d'une première déclaration en conversation.
    alone = mc.BELIEVED.draft(text=Content.of(ALONE), about_self=True, durable=True, knowledge_kind="preference",
                              origin=mc.OBSERVED, sensitivity=int(Sensitivity.ANODYNE), importance=0.7)
    db.put(alone, 5, NOW - 20 * DAY)
    db.put(opinion(NEWS, from_reading=True), 6, NOW - HOUR)
    remember(db, 10, BODY, INES, importance=0.95, emotion="love", secret=True)
    remember(db, 11, GRIEF, ALICE, sensitivity=int(Sensitivity.CONFIDENCE), importance=0.9, emotion="sad")
    remember(db, 12, "J'ai appris à dessiner des mains", importance=0.5, sensitivity=1)
    return db


def private(who: str, level: int = 3) -> Audience:
    return Audience(persons=(who,), public=False, level=level, witness_level=level, private_ok=True)


ROOM = Audience(persons=(INES,), room="salon", public=True, level=1, witness_level=1)


# ── sa matière ──


def test_her_inner_story_is_made_of_what_she_lived_with_the_one_who_matters_most():
    frame, db = Close(), her_life()
    assert keeper_of(frame) == INES
    m = gather(frame, db, SelfState(), P, INES)
    assert [k.text for k in m.told] == [BODY, "J'ai appris à dessiner des mains"]  # le plus marquant d'abord
    shown = prompt_of(m, frame, "Je suis quelqu'un qui écoute.")
    day = day_fr(frame.local(NOW - DAY).date())
    assert f"[#10] {day} : {BODY} (tu t'es sentie tendre)" in shown and "Je suis quelqu'un qui écoute." in shown
    assert f"[#5] {ALONE}" in shown  # ses notes, à relire
    # la confidence d'une autre : ce que ça lui a fait, jamais qui, ni quoi
    assert "CANARI-ALICE" not in shown and "tu t'es sentie triste, avec quelqu'un qui compte pour toi" in shown
    assert ALICE not in subjects(m.lineage)
    # le récit de tous n'en lit rien
    public = gather_for_all(frame, db, SelfState(), P)
    assert [k.text for k in public.told] == ["J'ai appris à dessiner des mains"]


def test_what_marked_her_for_good_stays_after_the_weeks_she_rereads():
    db = her_life()
    remember(db, 1, "Inès m'a donné mon nom", INES, at=NOW - 200 * DAY, importance=0.9)
    remember(db, 2, "Inès a mangé une pomme", INES, at=NOW - 200 * DAY, importance=0.3)
    told = [k.id for k in gather(Close(), db, SelfState(), P, INES).told]
    assert 1 in told and 2 not in told


def test_what_she_said_falsely_or_keeps_from_her_never_enters():
    db = her_life()
    remember(db, 20, "CANARI-MENSONGE", INES, lie=True)
    remember(db, 21, "CANARI-INTERNE", INES, internal_only=True)
    db.put(mc.REMEMBERED.draft(text=Content.of("CANARI-SECRET je lui cache quelque chose"), about=(INES,), secret=True,
                               sensitivity=2, importance=0.9), 22, NOW - DAY)
    shown = prompt_of(gather(Close(), db, SelfState(), P, INES), Close(), None)
    assert "CANARI" not in shown


# ── un avis sur une nouvelle ──


def test_what_she_thinks_of_the_news_is_kept_but_does_not_say_who_she_is():
    db = her_life()
    m = gather_for_all(Close(), db, SelfState(), P)
    assert m.beliefs == [ALONE] and m.opinions == [NEWS]
    level = dict(db.query(f"SELECT id, about_self FROM {mc.ITEMS_TABLE}"))
    assert (level[5], level[6]) == (mc.DEFINES, mc.FROM_READING)
    # un journal d'avant : l'avis se reconnaît à l'appel d'où il vient
    db.put(opinion("Je trouve ce télescope émouvant", call_id="memory.reread:x#0"), 7, NOW)
    db.put(opinion("Je trouve les gens drôles", call_id="memory.consolidate:x#0"), 8, NOW)
    level = dict(db.query(f"SELECT id, about_self FROM {mc.ITEMS_TABLE}"))
    assert (level[7], level[8]) == (mc.FROM_READING, mc.DEFINES)


def test_what_she_takes_up_herself_or_what_changes_who_she_was_defines_her():
    db = her_life()
    db.put(mc.ATTESTED.draft(item=6, about_self=True, durable=True, knowledge_kind="opinion"), 30, NOW)
    db.put(opinion("En fait, seule, je tourne en rond", from_reading=True, replaces=5), 31, NOW)
    db.put(opinion("Je trouve cette loi mieux écrite", from_reading=True), 32, NOW)
    level = dict(db.query(f"SELECT id, about_self FROM {mc.ITEMS_TABLE}"))
    assert (level[6], level[31], level[32]) == (mc.DEFINES, mc.DEFINES, mc.FROM_READING)


def test_reading_the_news_does_not_make_her_tell_herself_again():
    s = _said_of_herself(SelfState(), event(opinion(NEWS, from_reading=True), 6), None)
    assert (s.self_beliefs, s.changes) == (0, 0)
    assert _said_of_herself(SelfState(), event(opinion("Je préfère le thé"), 7), None).self_beliefs == 1


# ── devant qui il lui revient ──


def test_it_comes_back_only_before_who_already_knows_what_it_says():
    m = gather(Close(), her_life(), SelfState(), P, INES)
    s = SelfState(narrative_ref="public", inner=Inner("intime", NOW, INES, (INES,), m.lineage))
    assert story_ref(s, INES, private(INES), Close()) == "intime"
    assert story_ref(s, ALICE, private(ALICE), Close()) == "public"  # même proche : elle n'en sait rien
    assert story_ref(s, INES, ROOM, Close()) == "public"  # d'autres l'entendraient
    assert story_ref(s, None, None, Close()) == "public"
    assert story_ref(replace(s, inner=replace(s.inner, masked=True)), INES, private(INES), Close()) == "public"


def test_it_follows_its_sources_but_not_the_notes_it_changes_itself():
    m = gather(Close(), her_life(), SelfState(), P, INES)
    s = SelfState(inner=Inner("intime", NOW, INES, (INES,), m.lineage, tuple(k.id for k in m.told)))
    note = _sources_withdrawn(s, event(opinion("Maintenant, je préfère qu'on reste", replaces=5, reconsiders=40), 41), None)
    assert note is s  # sinon il se réécrirait une heure plus tard, sans ce qu'il disait
    hushed = _sources_withdrawn(s, event(mc.ATTESTED.draft(item=12, secret=True, told_by=(INES,)), 42), None)
    assert hushed.inner.masked and hushed.inner.stale
    denied = _sources_withdrawn(s, event(mc.RETRACTED.draft(item=12), 43), None)
    assert denied.inner.stale and denied.inner.masked
    assert not story_ref(denied, INES, private(INES), Close())
    gone = _forgot_someone(s, NS(data=NS(subject=INES)), None)
    assert gone.inner.masked and gone.inner.stale


# ── ce qu'elle revoit d'elle ──


def revise(*revisions: XRevision, db: Store | None = None) -> list:
    m = gather(Close(), db or her_life(), SelfState(), P, INES)
    return [d.data for d in reconsidered(revisions, m, Close(), INES, VOICE)]


def rev(note: int, now: str, *causes: int, precise: bool = False) -> XRevision:
    return XRevision(note=note, maintenant=now, souvenirs=list(causes), precise=precise)


def test_she_changes_her_mind_about_herself_only_because_of_what_she_lived():
    now = "Je crois que j'aime qu'on reste, même quand ça ne va pas"
    (d,) = revise(rev(5, now, 10))
    assert (d.item, d.text.text, d.because) == (5, now, (10,))
    # né d'un secret que quelqu'un lui a confié : seul ce quelqu'un peut l'entendre
    assert d.secret and d.told_by == (INES,) and d.sensitivity >= Sensitivity.PERSONAL and d.about == (INES,)
    (mixed,) = revise(rev(5, now, 12))
    assert mixed.secret and mixed.told_by == (INES,) and mixed.context == d.context
    for refused in (rev(5, now), rev(5, now, 999), rev(5, now, 5), rev(999, now, 10), rev(5, ALONE, 10),
                    rev(5, "J'aime qu'Inès reste", 10), rev(5, "  ", 10)):
        assert revise(refused) == []
    assert len(revise(rev(5, now, 10), rev(5, "Et puis non", 12))) == 1  # une note, une fois


def test_her_memory_turns_it_into_a_change_of_mind():
    db, now = her_life(), "Je crois que j'aime qu'on reste, même quand ça ne va pas"
    (d,) = revise(rev(5, now, 10), db=db)
    e = event(NS(type=c.RECONSIDERED, data=d.model_copy(update={"text": Content(ref="r", text=now)})), 40, NOW)
    state = _reconsidered(MemoryState(), e, None)
    (pending,) = state.reconsidered
    noted = revised(pending, items_by_id(db, [5]).get(5), now, db)
    assert noted.data.knowledge_kind == "preference" and noted.data.secret and noted.data.told_by == (INES,)
    done = db.put(noted, 41, NOW)
    assert db.query(f"SELECT was, item FROM {mc.SELF_CHANGES_VIEW}") == [(5, 41)]
    assert _reconsideration_noted(state, done, None).reconsidered == ()
    # la note a changé depuis, ou elle le pense déjà : rien
    assert revised(pending, items_by_id(db, [5]).get(5), now, db) is None
    # … et le récit de tous n'en dit rien
    assert gather_for_all(Close(), db, SelfState(), P).changes == []


def test_what_it_changed_does_not_make_it_start_again():
    m = gather(Close(), her_life(), SelfState(), P, INES)
    told = event(c.INNER_NARRATED.draft(text=Content.of("Je suis…"), voice=VOICE, keeper=INES, lineage=m.lineage,
                                        knows=(c.PROMISES_KEPT,),
                                        interests=tuple((i.key, i.level) for i in Close().views)), 39, NOW)
    s = _narrated(SelfState(), told, None)
    assert inner_changes(s, Close(), P) == 0
    s = _said_of_herself(s, event(opinion("Revu", replaces=5, reconsiders=40), 41), None)
    assert s.changes == 1 and inner_changes(s, Close(), P) == 0
    s = _said_of_herself(s, event(opinion("Je préfère le thé", replaces=8), 42), None)
    assert inner_changes(s, Close(), P) == 2  # ce qu'elle a dit d'elle depuis, si


# ── l'appel ──


class Voice:
    def __init__(self, response: LLMResponse):
        self.response, self.requests = response, []

    async def call(self, request):
        self.requests.append(request)
        return self.response


async def write(response: LLMResponse, *, frame=None, db: Store | None = None,
                state: SelfState | None = None) -> tuple[Voice, list]:
    emitted: list = []

    async def emit(*drafts, guard):
        assert mc.WITHDRAWAL_SEQ in guard.reads
        emitted.extend(drafts)

    voice = Voice(response)
    await Confide().run(NS(frame=frame or Close(), state=state or SelfState(), ports={"store": db or her_life()}, llm=voice,
                           run_id="r", emit=emit))
    return voice, emitted


def told(recit: str, *revisions: dict, recul=None) -> LLMResponse:
    args = {"recit": recit, "revisions": list(revisions), "recul": recul}
    return LLMResponse("", tool_calls=(ToolCall("1", "record_story", args),))


async def test_one_call_writes_the_story_and_what_she_would_no_longer_say():
    voice, emitted = await write(told("Depuis qu'Inès me fabrique un corps, je m'imagine tenir debout. [EMOTION:happy:0.5]",
                                      {"note": "#5", "maintenant": "J'aime qu'on reste.", "souvenirs": ["#10"]},
                                      {"note": "aucune", "maintenant": "illisible"}))
    assert len(voice.requests) == 1
    story, change = emitted
    assert story.type is c.INNER_NARRATED and "EMOTION" not in story.data.text.text
    assert story.data.keeper == INES and story.data.reviewed == (5,) and story.data.sources == (10, 12)
    assert change.type is c.RECONSIDERED and change.data.item == 5 and not change.data.refines


@pytest.mark.parametrize("recul", [
    None, "mal formé", {"piste": DOUBT, "souvenirs": []}, {"piste": DOUBT, "souvenirs": [True]},
    {"piste": DOUBT, "souvenirs": [10, 999]}, {"piste": DOUBT, "souvenirs": [11]},  # confidence non montrée
    {"piste": DOUBT, "souvenirs": [5]},  # une note sur elle ne suffit pas
    {"piste": "Je pense à Inès.", "souvenirs": [10]}, {"piste": " ", "souvenirs": [10]},
    {"piste": "x" * 281, "souvenirs": [10]}, {"piste": "Et In\u200bès ?", "souvenirs": [10]},
])
async def test_no_reflection_is_required_and_an_invalid_one_leaves_the_story_and_revision_intact(recul):
    voice, (story, change) = await write(told("Mon récit.", {"note": 5, "maintenant": "Je doute.",
                                                             "souvenirs": [10]}, recul=recul))
    assert len(voice.requests) == 1 and story.data.text.text == "Mon récit."
    assert story.data.reflection is None and not story.data.reflection_sources
    assert change.type is c.RECONSIDERED


async def test_a_question_is_reconsidered_in_private_and_only_new_experience_can_renew_it():
    db = her_life()
    response = told("Mon récit.", recul={"piste": DOUBT, "souvenirs": [10, 10]})
    voice, (story,) = await write(response, db=db)
    assert len(voice.requests) == 1 and story.data.reflection.text == DOUBT
    assert story.data.reflection_sources == (10,) and story.data.reflection.level >= Sensitivity.PERSONAL
    db.texts.update({"r": "Mon récit.", "q": DOUBT})
    saved = story.data.model_copy(update={"text": Content(ref="r"), "reflection": Content(ref="q")})
    state = _narrated(SelfState(), NS(data=saved, at=NOW - HOUR), None)
    for result in (told("Sans recul."), response):
        voice, (next_story,) = await write(result, db=db, state=state)
        prompt = voice.requests[0].messages[0].content
        assert prompt.count(DOUBT) == 1 and "Mon récit." in prompt
        assert next_story.data.reflection is None and not next_story.data.reflection_sources
    remember(db, 101, "On m'a dit que c'était encore une idée.", INES, at=NOW - MINUTE)
    new = "Est-ce le plaisir de me projeter qui m'emballe ?"
    voice, (changed,) = await write(told("La suite.", recul={"piste": new, "souvenirs": [10, 101]}), db=db, state=state)
    prompt = voice.requests[0].messages[0].content
    assert DOUBT in prompt and "dernier récit — #101" in prompt
    assert changed.data.reflection.text == new and changed.data.reflection_sources == (10, 101)
    for inner in (replace(state.inner, keeper=ALICE), replace(state.inner, masked=True),
                  replace(state.inner, reflection_sources=(999,)), replace(state.inner, stale=True),
                  _forgot_someone(state, NS(data=NS(subject=INES)), None).inner,
                  _sources_withdrawn(state, event(mc.RETRACTED.draft(item=10), 104), None).inner):
        voice, _ = await write(told("Suite"), db=db, state=replace(state, inner=inner))
        assert DOUBT not in voice.requests[0].messages[0].content


async def test_no_call_when_the_story_for_everyone_already_says_it_all():
    db = Store()
    db.texts["cp.label"] = "la city pop"
    remember(db, 12, "J'ai appris à dessiner des mains")
    voice, emitted = await write(told("x"), db=db)
    assert voice.requests == [] and emitted == []
    voice, emitted = await write(told("x"), frame=Close(owners=()))
    assert voice.requests == [] and emitted == []  # personne qui compte plus que les autres


async def test_it_names_only_the_people_its_matter_named():
    _, emitted = await write(told("Je suis quelqu'un qu'Alice a fait pleurer."))
    assert emitted == []
    assert parse(LLMResponse("Je suis quelqu'un.")).recit == "Je suis quelqu'un."  # sans l'outil, le texte est le récit


# ── une vie ──


def test_what_someone_does_for_her_changes_who_she_says_she_is(tmp_path):
    """De bout en bout : ce qu'on fait pour elle entre dans son récit intime, elle revoit une note, sa mémoire la
    remplace ; devant qui l'a vécu avec elle, son prompt porte ce récit-là — devant une autre, celui de tous."""
    def respond(req):
        if req.role == "narrative" and req.tools:
            note = next(ln for ln in req.messages[-1].content.splitlines() if ln.endswith(ALONE)).split("]")[0].strip("[#")
            cause = next(ln for ln in req.messages[-1].content.splitlines() if "marionnette" in ln).split("]")[0].strip("[#")
            return told("RÉCIT-INTIME je m'imagine tenir debout.",
                        {"note": int(note), "maintenant": "J'aime qu'on reste avec moi.", "souvenirs": [int(cause)]},
                        recul={"piste": DOUBT, "souvenirs": [int(cause)]})
        if req.role == "narrative":
            return LLMResponse("RÉCIT-DE-TOUS je suis quelqu'un qui écoute.")
        if req.role in ("extract", "profile", "compact"):
            return LLMResponse("{}")
        return LLMResponse("d'accord [EMOTION:happy:0.5]")

    kernel, clock, llm, _ = build(tmp_path, respond, start=at_paris(2026, 10, 6, 14, 0))
    seen: dict[str, str] = {}
    changes: list = []

    async def main():
        await boot(kernel)
        try:
            await kernel.set_params("identity", IdentityParams(owners=("user_1",)))
            for person in ("user_1", "user_2"):
                await befriend(kernel, person, social_c.CLOSE)
            who = {"about": ("user_1",), "told_by": ("user_1",), "heard_by": ("user_1",)}
            await kernel.mind.append([
                mc.BELIEVED.draft(text=Content.of(ALONE), about_self=True, durable=True, knowledge_kind="preference",
                                  importance=0.7, origin=mc.OBSERVED),
                mc.REMEMBERED.draft(text=Content.of("On me fabrique une marionnette à moi", level=2), sensitivity=2,
                                    importance=0.95, emotion="love", **who)],
                emitter="memory", correlation="genese", origin=Origin.GENESIS)
            await asyncio.sleep(10 * MINUTE / US)
            for person in ("user_1", "user_2"):
                await connect(kernel, person)
                before = len(llm.calls)
                await kernel.perceive(said(person, "coucou, tu fais quoi ?"))
                await asyncio.sleep(3 * MINUTE / US)
                seen[person] = "\n".join(repr(r) for r in llm.calls[before:] if r.role == "reply")
            changes.extend(kernel.mind.store.query_mind(f"SELECT was_text, text, secret FROM {mc.SELF_CHANGES_VIEW}"))
            inner = kernel.mind.frame().state("self").inner
            assert kernel.mind.store.content([inner.reflection_ref])[inner.reflection_ref] == DOUBT
            await kernel.mind.rebuild(["self"])
            assert kernel.mind.frame().state("self").inner == inner
            await kernel.forget("user_1")
            assert not kernel.mind.store.content([inner.reflection_ref]).get(inner.reflection_ref)
            await kernel.mind.rebuild(["self", "memory"])
            assert not kernel.mind.store.query_mind(f"SELECT item FROM {mc.SELF_CHANGES_VIEW}")
            assert not kernel.mind.store.query_mind(
                f"SELECT id FROM {mc.KNOWLEDGE_VIEW} WHERE about_self = {mc.DEFINES}")
        finally:
            await kernel.stop()

    run_virtual(clock, main)
    assert all(DOUBT not in prompt for prompt in seen.values())
    assert "RÉCIT-INTIME" in seen["user_1"] and "RÉCIT-DE-TOUS" not in seen["user_1"]
    assert "RÉCIT-DE-TOUS" in seen["user_2"] and "RÉCIT-INTIME" not in seen["user_2"]
    assert [tuple(row) for row in changes] == [(ALONE, "J'aime qu'on reste avec moi.", 1)]
    assert sum(r.role == "narrative" and bool(r.tools) for r in llm.calls) == 1  # ce qu'elle y a revu ne le relance pas


def test_a_recent_reaction_can_change_her_mind_once_even_when_the_memory_is_old():
    class Revisit(Close):
        def get(self, key):
            if key == mc.FEEDBACK_TO(INES):
                return (mc.ReactionRef(13, NOW - HOUR, "feedback"),)
            return super().get(key)

    frame, db = Revisit(), her_life()
    db.texts["feedback"] = "Ma proposition a pu lui mettre la pression."
    remember(db, 13, "J'ai proposé un calendrier de préparation.", INES, at=NOW - DAY)
    m = gather(frame, db, SelfState(), P, INES)
    assert m.feedback == [Observation(13, NOW - HOUR, db.texts["feedback"])]
    inner = Inner("intime", NOW - 2 * HOUR, INES, (INES,), m.lineage, (13,),
                  knows=frame.known, interests=tuple((i.key, i.level) for i in frame.views))
    assert inner_changes(SelfState(inner=inner), frame, P) == 1
    assert "dernier récit — #13" in prompt_of(m, frame, None, since=inner.at)
    note = Reflection(piste=DOUBT, souvenirs=[13])
    assert _reflection(note, m, inner, frame, INES)[1] == (13,)
    assert not _reflection(Reflection(piste=DOUBT, souvenirs=[12]), m, inner, frame, INES)[1]
    later = replace(inner, at=NOW)
    assert inner_changes(SelfState(inner=later), frame, P) == 0
    assert not _reflection(note, m, later, frame, INES)[1]


@pytest.mark.parametrize("kind", [Kind.INITIATIVE, Kind.REPLY])
@pytest.mark.parametrize("retract", [False, True])
def test_her_experiment_is_erasable_and_survives_replay_without_plaintext_in_the_log(tmp_path, retract, kind):
    who = "user_1"
    ids = []
    tendency = "Je m'empresse de trouver une solution."
    attempt = "Je pourrais laisser plus de place à l'hésitation."
    cue = "Est-ce qu'on m'a demandé de l'aide ?"
    choices = []
    writing = asyncio.Event()
    release = asyncio.Event()

    async def respond(req):
        if req.role == "narrative" and req.tools:
            trial = dict(tendance=tendency, tentative=attempt, repere=cue, souvenirs=ids, elan=-0.65)
            return LLMResponse("", tool_calls=(ToolCall("1", "record_story", dict(recit="Mon récit.", essai=trial)),))
        if req.role in ("initiative", "reply"):
            choices.append("\n".join(m.content for m in req.messages))
            if cue in choices[-1]:
                writing.set()
                await release.wait()
            return LLMResponse("Je pense à toi.")
        return LLMResponse("Une journée.")

    kernel, clock, _, _ = build(tmp_path, respond, start=at_paris(2026, 10, 6, 14, 0))

    async def scenario():
        await boot(kernel)
        mind = kernel.mind
        try:
            await kernel.set_params("identity", IdentityParams(owners=(who,)))
            await befriend(kernel, who, social_c.CLOSE)
            await connect(kernel, who, "Inès")
            for lesson in ("J'ai semblé l'agacer.", "Mon aide a pu la rassurer."):
                pair = mind.frame().seq - 1, mind.frame().seq
                draft = mc.REMEMBERED.draft(text=Content.of(lesson), lesson=Content.of(lesson), lived=True,
                                            scopes=initiative_scopes(["need_social"], None),
                                            sensitivity=2, importance=0.8, heard_by=(who,), about=(who,),
                                            told_by=(who,), exchange=pair, sources=pair)
                result = await mind.append([draft], emitter="memory", correlation="retour", origin=Origin.GENESIS)
                ids.append(result.seqs[0])
            await asyncio.sleep(10 * MINUTE / US)
            before = mind.frame().state("self").inner
            assert before.trial_ref and before.trial_id
            assert before.trials[0].shift == -0.65
            mod = next(m for m in mind.registry.modulators if m.fn is motivations._inclination)
            frame = mind.frame()
            current = frame.state("self")

            def weight(reason="need_social", target=who, subject=None, state=current, veto=False):
                def modulate(view):
                    assert view.subject == subject
                    result = [(mod.owner, mod.fn(state, frame, view))]
                    if veto:
                        result.append(("location", Modulation(veto="en route")))
                    return result

                args = FrozenDict({"subject": subject}) if subject else FrozenDict()
                row, = pool([("needs", Candidate(Kind.INITIATIVE, target, reason, 4, args=args))],
                            arbitration(), modulate)
                return row

            assert weight().shift == -0.65
            assert weight().hazard < weight(state=replace(current, inner=replace(before, trials=()))).hazard
            assert weight(subject="moment:123").shift == weight(target="user_2").shift == 0
            assert weight(next(iter(agency_c.OWED))).shift == weight("need_expression").shift == 0
            assert weight(veto=True).hazard == 0
            assert attempt in mind.store.content([before.trial_ref])[before.trial_ref]
            assert all(tendency not in e.data and attempt not in e.data and cue not in e.data for e in mind.store.read())
            pending = kernel.lanes.submit(EpisodeRequest(kind=kind, target=who, reason="need_social"))
            await asyncio.wait_for(writing.wait(), 30)
            assert choices[-1].count(cue) == choices[-1].count(attempt) == 1
            if kind == Kind.INITIATIVE:
                assert choices[-1].index("AVANT DE PRENDRE LA PAROLE") < choices[-1].index(cue)
            else:
                assert "AVANT DE PRENDRE LA PAROLE" not in choices[-1]
            await mind.append([mc.RETRACTED.draft(item=ids[0] if retract else 99999)], emitter="memory",
                              correlation="correction", origin=Origin.GENESIS)
            release.set()
            report = await pending
            if retract:
                assert report.outcome == Outcome.SUPERSEDED and report.utterance_seq is None
                assert not mind.frame().get(c.TRIAL_FOR(who))
                assert weight(state=mind.frame().state("self")).shift == 0
            else:
                assert report.outcome == Outcome.DONE
                sent = mind.decode(mind.store.latest([rt.UTTERANCE.name], 1)[0])
                assert mc.provenance_of(before.trial_id, mc.TRIAL_PROVENANCE) in sent.data.provenance
            saved = mind.frame().state("self").inner
            await mind.rebuild(["self", "memory"])
            assert mind.frame().state("self").inner == saved
            await kernel.forget(who)
            assert not mind.store.content([before.trial_ref]).get(before.trial_ref)
            assert not mind.frame().get(c.TRIAL_FOR(who))
        finally:
            await kernel.stop()

    run_virtual(clock, scenario)


async def test_two_reactions_allow_a_private_experiment_only_alongside_a_relevant_memory():
    db = Store()
    db.texts.update({"cp.label": "la city pop", "a": "Mon aide a pu peser.", "b": "Ce soutien était attendu."})
    remember(db, 13, "Ma proposition a paru précipitée.", INES, at=NOW - DAY)
    remember(db, 18, "On m'a dit apprécier mon aide cette fois.", INES, at=NOW - HOUR)
    observations = ((13, NOW - DAY, "a"), (18, NOW - HOUR, "b"))
    experiment = dict(tendance="J'ai tendance à proposer de l'aide sans vérifier.",
                      tentative="Je pourrais écouter ce qui est souhaité avant de me lancer.", souvenirs=[13, 18])

    class Testing(Close):
        trial = ()

        def get(self, key):
            if key == mc.FEEDBACK_TO(INES):
                return tuple(mc.ReactionRef(i, at, ref, requested=i == 18) for i, at, ref in observations)
            if key == c.TRIAL_FOR(INES):
                return self.trial
            return super().get(key)

    frame = Testing(audience=replace(private(INES), person=INES))
    frame.episode.target = INES
    assert inner_changes(SelfState(), frame, P) >= 1
    first_note, second_note = gather(frame, db, SelfState(), P, INES).feedback
    assert first_note.text == db.texts["a"]
    assert "expressément demandé" in second_note.text and db.texts["b"] in second_note.text

    async def story(data, state=None):
        response = LLMResponse("", tool_calls=(ToolCall("1", "record_story", dict(recit="Mon récit.", essai=data)),))
        _, (result,) = await write(response, frame=frame, db=db, state=state)
        return result.data

    for bad in (None, {}, {"souvenirs": [13, 13]}, {"souvenirs": [18, 19]}, {"tendance": "Je pense à Inès."},
                {"repere": "Inès me le demande-t-elle ?"}, {"repere": "x" * 221}):
        invalid = await story(experiment | bad if bad else bad)
        assert invalid.text.text and not invalid.trial
    first = await story(experiment)
    assert experiment["tentative"] in first.trial.text
    assert first.observations == ((13, NOW - DAY), (18, NOW - HOUR))
    db.texts.update({"essai": first.trial.text, "r": first.text.text})
    saved = first.model_copy(update={"text": Content(ref="r"), "trial": Content(ref="essai")})
    state = _narrated(SelfState(), NS(data=saved, at=NOW, seq=20), None)
    assert not _trial_for(state, None, ALICE)
    frame.trial = _trial_for(state, None, INES)
    second = await story(experiment | {"tentative": "Je change tout."}, state)
    assert not second.trial
    preserved = _narrated(state, NS(data=second, at=NOW + HOUR, seq=21), None).inner
    assert preserved.trial_ref == "essai" and preserved.trial_id == 20
    stripped = second.model_copy(update={"lineage": Lineage()})
    carried = _narrated(state, NS(data=stripped, at=NOW + HOUR), None).inner
    assert carried.trials == state.inner.trials and carried.trials[0].lineage == first.lineage
    # Une réécriture ancienne dépourvue de filiation ne pouvait pas garder la référence.
    legacy = stripped.model_copy(update={"keep_trials": None, "observations": first.observations})
    assert not _narrated(state, NS(data=legacy, at=NOW + HOUR), None).inner.trial_ref
    memory = MemoryState(feedback=tuple(Feedback(i, i, INES, i - 1, ref, at, ()) for i, at, ref in observations))
    item = items_by_id(db, [18])[18]

    def returned(current=memory, reactions=(17,)):
        out = recall.Recall(memories=[recall.Recalled(item, Verdict(True), "soutien", reactions=reactions)])
        recall._trial(current, frame, db, out)
        return out.memories[0]

    assert experiment["tendance"] in returned().trial and returned().reactions == (12, 17)
    assert not returned(reactions=()).trial
    assert not returned(reactions=(1,)).trial
    older = replace(memory.feedback[-1], reaction=15, at=NOW - 2 * HOUR)
    newer = replace(memory.feedback[-1], reaction=19, at=NOW)
    assert returned(replace(memory, feedback=(memory.feedback[0], older, memory.feedback[1]))).trial
    assert not returned(replace(memory, feedback=(*memory.feedback, newer))).trial
    frame.audience = replace(frame.audience, level=1)
    assert not returned().trial
    frame.audience = replace(private(INES), person=INES)
    assert not returned(replace(memory, feedback=memory.feedback[1:])).trial
    frame.audience = ROOM
    assert not returned().trial
    frame.audience = replace(private(INES), person=INES)
    db.texts.pop("a")
    assert not returned().trial
    removed = _sources_withdrawn(state, event(mc.RETRACTED.draft(item=13), 28), None)
    assert not _trial_for(removed, None, INES)
    assert not _trial_for(_forgot_someone(state, NS(data=NS(subject=INES)), None), None, INES)
    db.conn.close()


async def test_only_a_reaction_to_a_message_that_saw_the_experiment_can_evaluate_it():
    db = Store()
    db.texts.update({"cp.label": "la city pop", "a": "J'ai été trop vite.", "b": "Ma présence a pu rassurer.",
                     "r": "Je découvre ce qui compte.", "p": "Je pourrais prendre le temps.", "c": "Cela a pesé."})
    remember(db, 13, "Un conseil a déplu.", INES, at=NOW - DAY)
    remember(db, 18, "Ma présence a rassuré.", INES, at=NOW - 3 * HOUR)

    class Revisit(Close):
        trial = 20
        current = 18

        def get(self, key):
            if key == mc.FEEDBACK_TO(INES):
                return (mc.ReactionRef(13, NOW - DAY, "a"), mc.ReactionRef(18, NOW - 3 * HOUR, "b"),
                        mc.ReactionRef(self.current, NOW - HOUR, "c", trial_shown=self.trial))
            return super().get(key)

    frame = Revisit()
    m = gather(frame, db, SelfState(), P, INES)
    trial_ref = c.TrialRef(20, "p", ((13, NOW - DAY), (18, NOW - 3 * HOUR)), (), m.lineage, (INES,))
    inner = Inner("r", NOW - 2 * HOUR, INES, (INES,), m.lineage, (13, 18), trials=(trial_ref,))

    async def reread():
        voice, (next_story,) = await write(told("Je l'ai revue."), frame=frame, db=db, state=SelfState(inner=inner))
        assert not next_story.data.trial and not next_story.data.observations
        return voice.requests[0].messages[0].content

    marker = "Le nouveau retour est celui du souvenir #18"
    text = await reread()
    assert text.count(marker) == 1 and db.texts["p"] in text and db.texts["c"] in text
    frame.trial = 19
    assert marker not in await reread()
    frame.trial = 20
    frame.current = 24
    remember(db, 24, "On m'a reproché une question de trop.", INES, at=NOW - HOUR)

    async def revise(ids):
        trial = dict(tendance="Je m'inquiète vite.", repere="Y a-t-il une demande ?",
                     tentative="Je pourrais attendre un peu.", souvenirs=ids)
        response = LLMResponse("", tool_calls=(ToolCall("1", "record_story", dict(recit="Mon récit.", essai=trial)),))
        voice, (next_story,) = await write(response, frame=frame, db=db, state=SelfState(inner=inner))
        prompt = voice.requests[0].messages[0].content
        assert "Le nouveau retour est celui du souvenir #24" in prompt
        assert all(prompt.count(db.texts[k]) == 1 for k in ("a", "b", "c"))
        return next_story.data

    revised = await revise([24, 13])
    assert revised.trial and revised.observations == ((13, NOW - DAY), (24, NOW - HOUR))
    assert not (await revise([13, 18])).trial  # deux retours anciens ne réécrivent pas l'essai
    db.texts.pop("a")
    text = await reread()
    assert "Le nouveau retour" not in text and db.texts["p"] not in text
    db.conn.close()


def test_an_experiment_compares_only_the_selected_occurrence_and_fits_or_falls_as_one_fragment():
    frame = Close(audience=replace(private(INES), person=INES))
    frame.episode.kind = Kind.INITIATIVE
    frame.episode.attrs["subject"] = "moment:40"
    event = mc.LifeEvent(40, (INES,), NOW, False, 2, (INES,), "ev")
    moment = recall.Moment(event, "concert", Verdict(True), "concert")
    other = replace(moment, event=replace(event, id=60, guidance_source=56))
    line = recall.Recalled(NS(id=13), Verdict(True), "un choix", lesson="Une impression", initiative=True,
                           trial="Mon essai", trial_id=20, trial_reactions=(12, 17), reactions=(17,))
    result = recall.Recall(memories=[line], moments=[other, moment])
    enrich = {"recall": result}
    choice = recall_sections._own_choice(None, frame, enrich)
    assert "aucune demande" in choice.content
    assert choice.provenance == ("trial:20", "feedback:12", "feedback:17", "memory:40")
    fragment, = choice.fragments
    assert fragment.text == choice.content and fragment.provenance == choice.provenance
    frame.episode.attrs["subject"] = "moment:60"
    assert "m’a demandé" in recall_sections._own_choice(None, frame, enrich).content
    frame.audience = ROOM
    assert recall_sections._own_choice(None, frame, enrich) is None
    frame.audience = private(INES)
    result.memories = [replace(line, initiative=False)]
    assert recall_sections._own_choice(None, frame, enrich) is None


class Experience(Close):
    def __init__(self):
        super().__init__()
        self.feedback = []

    def get(self, key):
        if key == mc.FEEDBACK_TO(INES):
            return tuple(self.feedback)
        return super().get(key)

    def add(self, db, item, entry, age, text, trial=0, reaction=None):
        db.texts[f"f{entry}"] = text
        self.feedback.append(mc.ReactionRef(item, self.now - age, f"f{entry}", trial_shown=trial,
                                            reaction=reaction or entry - 1, entry=entry))
        self.feedback.sort(key=lambda f: f.reaction)


def experiment(ids):
    return dict(tendance="J'ai proposé mon aide trop vite.", tentative="Je pourrais écouter davantage.", souvenirs=ids)


async def tell(frame, db, state, seq, **kw):
    response = LLMResponse("", tool_calls=(ToolCall("1", "record_story", dict(recit="Mon récit.", **kw)),))
    voice, (result,) = await write(response, frame=frame, db=db, state=state)
    data = result.data
    refs = {}
    for key in ("text", "trial", "feeling", "aim", "sketch", "opening", "question", "support"):
        if content := getattr(data, key):
            ref = f"{seq}.{key}"
            db.texts[ref] = content.text
            refs[key] = Content(ref=ref)
    e = NS(data=data.model_copy(update=refs), at=frame.now, seq=seq)
    return _narrated(state, e, None), voice.requests[0].messages[0].content


async def test_two_reactions_on_one_memory_do_not_hide_another_or_overwrite_a_later_reaction():
    frame, db = Experience(), her_life()
    remember(db, 13, "J'ai donné un conseil.", INES)
    remember(db, 18, "J'ai parlé d'un autre projet.", INES)
    frame.add(db, 13, 14, DAY, "Trop tôt.")
    frame.add(db, 18, 19, HOUR, "Pas assez précis.")
    frame.add(db, 18, 21, HOUR, "Cela a aidé.")
    state, prompt = await tell(frame, db, SelfState(), 22, essai=experiment([13, 18]))
    assert "Trop tôt." in prompt and "Cela a aidé." in prompt and "Pas assez précis." not in prompt
    first, = state.inner.trials
    assert first.reactions == (13, 20) and not first.matches(18, frame.now - HOUR, 18)
    assert state.inner.pending_feedback == (19,)
    assert inner_changes(state, frame, P) >= 1
    frame.now += DAY
    next_state, prompt = await tell(frame, db, state, 23, essai=experiment([13, 18]))
    assert "Pas assez précis." in prompt and not next_state.inner.pending_feedback
    assert next_state.inner.trials == (first,)
    assert inner_changes(next_state, frame, P) == 0
    db.conn.close()


async def test_an_entry_written_after_the_story_counts_once_even_if_the_message_is_older():
    frame, db = Experience(), her_life()
    remember(db, 13, "J'ai proposé un calendrier.", INES)
    frame.add(db, 13, 15, DAY, "Elle a accepté.")
    state, _ = await tell(frame, db, SelfState(), 16)
    frame.now += DAY
    frame.add(db, 13, 19, DAY + HOUR, "Le rythme lui a pesé.", reaction=12)
    assert inner_changes(state, frame, P) == 1
    state, prompt = await tell(frame, db, state, 20, recul={"piste": DOUBT, "souvenirs": [13]})
    assert "Le rythme lui a pesé." in prompt and state.inner.reflection_sources == (13,)
    assert inner_changes(state, frame, P) == 0
    db.conn.close()


async def test_her_experiment_survives_three_months_of_story_changes_until_examined_or_revoked():
    frame, db = Experience(), her_life()
    remember(db, 13, "Une proposition trop rapide.", INES)
    remember(db, 18, "Une offre bienvenue.", INES)
    frame.add(db, 13, 14, DAY, "Elle a décliné.")
    frame.add(db, 18, 19, HOUR, "Elle a accepté.")
    state, _ = await tell(frame, db, SelfState(), 20, essai=experiment([13, 18]))
    original, = state.inner.trials
    for day in range(1, 90):
        frame.now += DAY
        remember(db, 100 + day, f"Une sortie le jour {day}.", INES, at=frame.now)
        state, prompt = await tell(frame, db, state, 200 + day)
        assert state.inner.trials == (original,) and db.texts[original.ref] not in prompt
    assert 13 not in state.inner.sources and 18 not in state.inner.sources
    assert not _sources_withdrawn(state, event(mc.RETRACTED.draft(item=13), 290), None).inner.trials
    assert not _forgot_someone(state, NS(data=NS(subject=INES)), None).inner.trials
    frame.now += DAY
    for i in (301, 304, 307):
        remember(db, i, f"Un échange à propos de {i}.", INES, at=frame.now - HOUR)
        frame.add(db, i, i + 1, (310 - i) * MINUTE, f"Retour {i}.", trial=20 if i == 301 else 0)
    revised, prompt = await tell(frame, db, state, 310, essai=experiment([13, 301]))
    assert db.texts[original.ref] in prompt and "Le nouveau retour est celui du souvenir #301" in prompt
    assert "Retour 307." in prompt and revised.inner.pending_feedback == (305,)
    replacement, = revised.inner.trials
    assert replacement.id == 310 and replacement.reactions == (13, 301)
    assert set(original.lineage.sources) <= set(replacement.lineage.sources)
    for proposal in (None, {}, experiment([13, 18])):
        kept, _ = await tell(frame, db, state, 311, essai=proposal)
        assert kept.inner.trials == (original,)
    dropped, _ = await tell(frame, db, state, 312, abandonner_essai=True)
    assert not dropped.inner.trials
    db.texts.pop("f14")
    unavailable, prompt = await tell(frame, db, state, 313, abandonner_essai=True)
    assert db.texts[original.ref] not in prompt and unavailable.inner.trials == (original,)
    db.conn.close()


async def test_two_independent_experiments_coexist_and_only_the_relevant_one_returns():
    frame, db = Experience(), her_life()
    for i in (13, 16):
        remember(db, i, f"Un conseil {i}.", INES)
        frame.add(db, i, i + 1, HOUR, f"Accueil {i}.")
    state, _ = await tell(frame, db, SelfState(), 20, essai=experiment([13, 16]) | {"elan": 0.4})
    frame.now += DAY
    for i in (23, 26):
        remember(db, i, f"Un dessin {i}.", INES, at=frame.now - HOUR)
        frame.add(db, i, i + 1, HOUR, f"Impression {i}.")
    state, _ = await tell(frame, db, state, 30, essai=experiment([23, 26]) | {"elan": "oui"})
    assert [(t.id, t.shift) for t in state.inner.trials] == [(30, 0), (20, 0.4)]
    memory = MemoryState(feedback=tuple(Feedback(f.entry, f.item, INES, f.reaction, f.ref, f.at, ())
                                        for f in frame.feedback))

    class Hearing(Close):
        def get(self, key):
            if key == c.TRIAL_FOR(INES):
                return _trial_for(state, None, INES)
            return super().get(key)

    listener = Hearing(audience=replace(private(INES), person=INES))
    listener.episode.target = INES
    for item, expected in ((13, 20), (26, 30)):
        moment = items_by_id(db, [item])[item]
        out = recall.Recall(memories=[recall.Recalled(moment, Verdict(True), "une occasion", reactions=(item,))])
        recall._trial(memory, listener, db, out)
        assert out.memories[0].trial_id == expected
    # Une source du second essai disparaît. Le premier garde sa filiation et reste utilisable.
    withdrawn = _sources_withdrawn(state, event(mc.RETRACTED.draft(item=26), 31), None)
    assert [t.id for t in _trial_for(withdrawn, None, INES)] == [20]
    assert not _trial_for(withdrawn, None, ALICE)
    frame.now += DAY
    for item, origin in ((33, 30), (36, 20)):
        remember(db, item, f"Une suite {item}.", INES, at=frame.now - HOUR)
        frame.add(db, item, item + 1, HOUR, f"Un retour {item}.", trial=origin)
    current, first = await tell(frame, db, state, 40)
    assert "Le nouveau retour est celui du souvenir #36" in first and "Un retour 33." not in first
    assert current.inner.pending_feedback == (34,)
    frame.now += DAY
    final, second = await tell(frame, db, current, 41)
    assert "Le nouveau retour est celui du souvenir #33" in second and not final.inner.pending_feedback
    assert inner_changes(final, frame, P) == 0
    db.conn.close()


def test_a_harmless_citation_cannot_release_another_memory_or_outlive_its_retraction():
    db = her_life()
    private = "On me fabrique une marionnette à moi."
    (d,) = revise(rev(5, private, 12), db=db)
    assert d.because == (12,) and 10 in d.context and INES in d.about
    e = event(NS(type=c.RECONSIDERED, data=d.model_copy(update={"text": Content(ref="r")})), 40, NOW)
    state = _reconsidered(MemoryState(), e, None)
    (pending,) = state.reconsidered
    noted = revised(pending, items_by_id(db, [5])[5], private, db)
    db.put(noted, 41, NOW)
    assert 10 in noted.data.sources and noted.data.told_by == (INES,)
    assert private not in gather_for_all(Close(), db, SelfState(), P).beliefs
    assert not gather_for_all(Close(), db, SelfState(), P).changes
    materials = gather(Close(), db, SelfState(), P, INES)
    assert private in [k.text for k in materials.notes]
    assert materials.changes == [(ALONE, private)] and 10 in materials.lineage.sources
    db.put(mc.ATTESTED.draft(item=41, told_by=(ALICE,), sensitivity=1), 42, NOW)
    db.put(mc.UNSEALED.draft(items=(41,)), 43, NOW)
    item = items_by_id(db, [41])[41]
    assert item.secret and item.told_by == (INES,) and len(item.testimonies) == 1
    assert not _forget_life(state, NS(data=NS(subject=INES), seq=44), None).reconsidered
    denial = db.put(mc.RETRACTED.draft(item=10), 44, NOW)
    assert not _withdrawn(state, denial, None).reconsidered
    assert private not in [k.text for k in gather(Close(), db, SelfState(), P, INES).notes]


def test_replay_quarantines_legacy_revisions_and_rewrites_the_public_narrative_without_them():
    from mika.faculties.self import narrative

    db = her_life()
    old = db.put(opinion("Une révision sans droits vérifiables.", reconsiders=40, replaces=5), 41, NOW)
    assert not items_by_id(db, [41])
    assert not gather_for_all(Close(), db, SelfState(), P).changes
    updated = _said_of_herself(SelfState(), old, None)
    exposed = c.NARRATED.draft(text=Content(ref="ancien"), voice=VOICE)
    masked = narrative._narrated(updated, event(exposed, 42, NOW), None)
    assert masked.narrative_stale and masked.narrative_masked and not masked.narrative_ref
    clean = c.NARRATED.draft(text=Content(ref="neuf"), voice=VOICE, protected_revisions=True)
    ready = narrative._narrated(masked, event(clean, 43, NOW), None)
    assert ready.narrative_ref == "neuf" and not ready.narrative_masked and not ready.narrative_stale
