"""L'atelier privé de Mika, de la question choisie à son récit intime (ADR 0426)."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mika.contracts import affect as affect_c
from mika.contracts import body as body_c
from mika.contracts import memory as mc
from mika.contracts import runtime as rt
from mika.contracts import self_ as c
from mika.faculties.identity import IdentityParams
from mika.faculties.self import SelfParams, SelfState, recollection
from mika.faculties.self.autobiography import _affinities
from mika.faculties.self.experiments import Experiment, compared, started
from mika.faculties.self.inner import _sources_withdrawn, inner_changes
from mika.kernel.clock import DAY, HOUR, US
from mika.kernel.events import Content, Origin
from mika.kernel.guards import Superseded
from mika.ports.llm import LLMResponse, ToolCall
from mika.sim.clock import run_virtual
from mika.vocab.affect import Emotion
from tests.fixtures.memory import event
from tests.fixtures.mika import at_paris, boot, build
from tests.fixtures.workshop import engage
from tests.unit.test_aspirations import Workshop, advance, idea
from tests.unit.test_inner_story import her_life, remember, tell
from tests.unit.test_self_story import ALICE, INES, P

QUESTION = "Puis-je faire sentir le temps qui passe sans chiffre ?"
FIRST = "La croûte craque, le beurre fait une île sur la mie."
SECOND = "Deux miettes durcies sur la nappe et le bruit du balai."
PAIR = dict(a=FIRST, b=SECOND)
FINDING = "Je pensais aimer les débuts, mais la trace presque effacée me touche davantage."
ASSESSMENT = "Le contraste vient du son autant que des mots, je peux faire varier le silence."
REVIEW = dict(extrait_a="le beurre fait une île", extrait_b="le bruit du balai", impression=FINDING, bilan=ASSESSMENT)
NEXT = "Est-ce le silence après ce bruit qui me touche ?"


class Quiet(Workshop):
    asleep = busy = False
    withdrawals = 0

    def get(self, key):
        if key == affect_c.MOOD:
            return NS(felt=Emotion.CURIOUS, felt_intensity=0.4)
        if key == body_c.ENERGY:
            return 0.63
        if key == c.AFFINITIES_AVAILABLE:
            return _affinities(self.reserved, None)
        if key == c.WORK_HISTORY:
            return recollection.history(self.reserved, None)
        if key == c.EXPERIMENT_BUDGET:
            return self.env.params_of("self", self.root).experiment_budget
        if key == mc.WITHDRAWAL_SEQ:
            return self.withdrawals
        if key == body_c.SLEEP:
            return body_c.SleepPhase.REM if self.asleep else body_c.SleepPhase.AWAKE
        if key == rt.AWAITING:
            return (42,) if self.busy else ()
        return super().get(key)


async def start(**kw):
    frame, db = Quiet(), her_life()
    remember(db, 13, "Je me perds dans les odeurs du petit déjeuner.", INES, at=frame.now - HOUR)
    proposal = idea(13, **(dict(question=QUESTION, delai=2) | kw))
    state, _ = await tell(frame, db, SelfState(), 14, aspiration=proposal)
    frame.works = state.inner.aspirations
    return frame, db, state


def response(name, data):
    return LLMResponse("", tool_calls=(ToolCall("test", name, data),), stop="tool_use")


async def run(process, frame, db, state, *, pair=PAIR, review=REVIEW, interrupt=0, withdraw=0, seq=15, activity=None):
    calls, events = [], []
    ready = [a for due, a in process.pending(state, frame) if due <= frame.now]

    async def call(req):
        calls.append(req)
        if withdraw == len(calls):
            frame.withdrawals += 1
        if interrupt == len(calls):
            frame.works = ()
        name, = req.tools
        return response(name.name, pair if len(calls) == 1 else review)

    async def ask(req):
        if req.tools[0].name == "choose_activity":
            i, target = next((i, a) for i, a in enumerate(ready, 1) if a.id == activity or activity is None and len(ready) == 1)
            return response("choose_activity", dict(piste=i, extrait=db.texts[target.ref], affinite=0, minutes=1))
        # Ces scénarios isolent le choix et la comparaison. L’ancien bilan ne suggère rien.
        assert req.tools[0].name == "recall_work"
        return response("recall_work", dict(bilan=0, extrait=""))

    async def refresh():
        return frame

    async def emit(draft, *, guard):
        assert mc.WITHDRAWAL_SEQ in guard.reads
        if not guard.predicate(frame):
            raise Superseded("essai", "interrompu")
        if draft.type == c.EXPERIMENT_STARTED:
            frame.reserved = started(state, NS(data=draft.data, at=frame.now, seq=seq), None)
            frame.works = frame.reserved.inner.aspirations
            return NS(seqs=(seq,))
        events.append(draft.data)

    ctx = NS(frame=frame, state=state, ports={"store": db}, llm=NS(call=call), run_id="essai", emit=emit,
             refresh=refresh, ask=ask)
    await process.run(ctx)
    return calls, events


def apply(state, db, frame, data, *, seq=15):
    refs = {}
    for key in ("first", "second", "first_program", "second_program", "expectation", "finding", "assessment", "question",
                "hypothesis", "observation", "limitation"):
        if content := getattr(data, key, None):
            ref = f"{seq}.{key}"
            db.texts[ref] = content.text
            refs[key] = Content(ref=ref)
    e = NS(data=data.model_copy(update=refs), at=frame.now, seq=seq)
    assert compared(state, e, None) == state
    result = compared(frame.reserved, e, None)
    assert compared(result, e, None) == result
    return result


async def test_a_real_comparison_can_change_the_private_story_without_a_new_conversation():
    frame, db, state = await start()
    a, = frame.works
    process = Experiment()
    assert a.due == process.next_due(state, frame, None) == frame.now + 2 * DAY
    assert await run(process, frame, db, state) == ([], [])
    frame.now = a.due
    for attr in ("asleep", "busy", "owners"):
        setattr(frame, attr, (ALICE,) if attr == "owners" else True)
        assert process.next_due(state, frame, None) is None
        setattr(frame, attr, (INES,) if attr == "owners" else False)
    calls, (data,) = await run(process, frame, db, state, review=REVIEW | dict(suite=NEXT, delai=4))
    assert [r.tools[0].name for r in calls] == ["make_pair", "compare_pair"]
    assert QUESTION in calls[0].messages[0].content and FIRST not in calls[0].messages[0].content
    assert all(t in calls[1].messages[0].content for t in (FIRST, SECOND))
    assert all("odeurs du petit déjeuner" in req.messages[0].content for req in calls)
    assert data.voice.call_id != data.author.call_id and data.about == a.about
    for text, (start_at, end), key in zip((FIRST, SECOND), data.passages, ("extrait_a", "extrait_b"), strict=True):
        assert text[start_at:end] == REVIEW[key]
    updated = apply(state, db, frame, data)
    b, = updated.inner.aspirations
    assert b.at == a.at and b.aim == a.aim and b.due == frame.now + 4 * DAY
    assert not b.opening and inner_changes(updated, frame, P) >= P.narrative_min_changes
    frame.now += HOUR
    after, prompt = await tell(frame, db, updated, 16, aspiration=idea(13, 14))
    assert FINDING in prompt and NEXT in prompt and FIRST not in prompt and SECOND not in prompt
    assert not after.inner.aspirations[0].comparison.pending and inner_changes(after, frame, P) == 0
    advance(frame, db, 17)
    revised, _ = await tell(frame, db, after, 18, aspiration=idea(17, 14, partage=FINDING))
    latest, = revised.inner.aspirations
    assert not latest.opening and latest.comparison == after.inner.aspirations[0].comparison
    assert process.next_due(revised, frame, None) is None


async def test_appraisal_stays_attached_to_the_material_across_story_and_next_trial():
    frame, db, state = await start()
    frame.now += 2 * DAY
    insight = dict(hypothese="Le silence pourrait marquer la fin de la scène.",
                   constat="Le premier texte décrit le repas, le second passe au nettoyage.",
                   limite="Je ne connais pas la réaction du lecteur.")
    _, (data,) = await run(Experiment(), frame, db, state, review=REVIEW | insight | dict(suite=NEXT))
    updated = apply(state, db, frame, data, seq=16)
    a, = frame.works = updated.inner.aspirations
    note = a.comparison.appraisal
    assert {db.texts[r] for r in note.private_refs()} == set(insight.values())
    frame.now += HOUR
    after, prompt = await tell(frame, db, updated, 17)
    assert all(t in prompt for t in (*insight.values(), "dans mes deux écrits"))
    assert FIRST not in prompt and SECOND not in prompt
    frame.works = after.inner.aspirations
    frame.now = a.due
    calls, _ = await run(Experiment(), frame, db, after, pair={}, seq=18)
    assert all(t in calls[0].messages[0].content for t in (*insight.values(), "dans mes deux écrits"))
    db.texts.pop(note.limitation)
    frame.works = after.inner.aspirations
    assert await run(Experiment(), frame, db, after) == ([], [])


@pytest.mark.parametrize("detail", [
    dict(constat=FIRST), dict(hypothese=REVIEW["extrait_b"]), dict(limite="Je me perds dans les odeurs du petit déjeuner."),
    dict(constat="Une certitude.", extrait_a="absent"),
])
async def test_a_claim_does_not_replace_a_passage_or_copy_the_private_material(detail):
    frame, db, state = await start()
    frame.now += 2 * DAY
    calls, events = await run(Experiment(), frame, db, state, review=REVIEW | detail)
    assert len(calls) == 2 and not events


async def test_a_testimony_is_not_evidence_even_when_repeated_by_a_draft():
    frame, db, state = await start()
    frame.now += 2 * DAY
    text = "Je me perds dans les odeurs du petit déjeuner."
    calls, events = await run(Experiment(), frame, db, state, pair=PAIR | dict(a=text),
                              review=REVIEW | dict(extrait_a="odeurs du petit déjeuner", constat="Les odeurs sont fortes."))
    assert len(calls) == 2 and not events


async def test_a_delayed_comparison_remains_reviewable_without_recent_contact_and_retains_its_sources():
    frame, db, state = await start(delai=25)
    frame.now += 25 * DAY
    _, (data,) = await run(Experiment(), frame, db, state, review=REVIEW | dict(suite=QUESTION))
    updated = apply(state, db, frame, data)
    assert db.texts[updated.inner.aspirations[0].question] == QUESTION
    # Une réécriture concurrente au même instant n’a pas vu ce résultat.
    updated = replace(updated, inner=replace(updated.inner, at=frame.now))
    assert inner_changes(updated, frame, P) >= 1
    frame.now += HOUR
    after, prompt = await tell(frame, db, updated, 17)
    assert FINDING in prompt and not after.inner.aspirations[0].comparison.pending
    assert 13 not in after.inner.sources and 13 in after.inner.lineage.sources
    advance(frame, db, 20, days=30)
    later, prompt = await tell(frame, db, after, 21)
    assert not later.inner.aspirations and FINDING not in prompt
    assert 13 in later.inner.lineage.sources
    assert _sources_withdrawn(later, event(mc.RETRACTED.draft(item=13), 22), None).inner.masked


@pytest.mark.parametrize("changes", [
    dict(pair=dict(a=FIRST, b=FIRST.upper())), dict(pair=dict(a="", b=SECOND)),
    dict(pair=dict(a="Inès aime jouer.", b=SECOND)), dict(pair=dict(a=QUESTION, b=idea(13)["cap"])),
    dict(review=REVIEW | dict(extrait_a="passage inventé")), dict(review=REVIEW | dict(extrait_b=".")),
    dict(review=REVIEW | dict(abandonner=True, suite=NEXT)), dict(review=REVIEW | dict(suite="Inès peut-elle choisir ?")),
    dict(review=REVIEW | dict(impression=FIRST)), dict(review=REVIEW | dict(delai=0)),
    dict(interrupt=1), dict(interrupt=2),
])
async def test_refusal_copy_false_evidence_or_withdrawal_cannot_count_as_an_experience(changes):
    frame, db, state = await start()
    frame.now += 3 * DAY
    process = Experiment()
    calls, drafts = await run(process, frame, db, state, **changes)
    assert not drafts and 1 <= len(calls) <= 2
    if changes.get("interrupt"):
        assert len(calls) == changes["interrupt"]
    assert Experiment().next_due(frame.reserved, frame, None) == frame.now + DAY


@pytest.mark.parametrize("drop", [True, False])
async def test_pause_or_drop_does_not_schedule_another_attempt(drop):
    frame, db, state = await start()
    frame.now += 3 * DAY
    process = Experiment()
    _, (data,) = await run(process, frame, db, state, review=REVIEW | dict(abandonner=drop))
    updated = apply(state, db, frame, data)
    assert bool(updated.inner.aspirations) is not drop
    assert process.next_due(updated, frame, None) is None


async def test_failed_attempts_survive_restart_and_stop_at_the_configured_budget():
    frame, db, state = await start()
    for attempt in range(P.experiment_budget):
        frame.now += 3 * DAY
        calls, events = await run(Experiment(), frame, db, state, pair=dict(a=FIRST, b=""))
        assert len(calls) == 1 and not events
        state = frame.reserved
        assert state.inner.aspirations[0].attempts == attempt + 1
        assert not state.inner.aspirations[0].comparison
    frame.now += DAY
    assert Experiment().next_due(state, frame, None) is None
    advance(frame, db, 20)
    revised, _ = await tell(frame, db, state, 21, aspiration=idea(20, 14, question=NEXT))
    assert revised.inner.aspirations[0].attempts == 0
    assert Experiment().next_due(revised, frame, None) == frame.now + DAY
    frame.env = NS(params_of=lambda *_: SelfParams(experiment_budget=0))
    assert Experiment().next_due(revised, frame, None) is None


async def test_absent_sources_or_expiry_prevent_even_the_first_call():
    frame, db, state = await start(delai=45)
    assert not frame.works
    frame, db, state = await start()
    frame.now += 3 * DAY
    changed = replace(frame.works[0], aim=frame.works[0].aim.model_copy(update=dict(sources=(999,))))
    altered = replace(state, inner=replace(state.inner, aspirations=(changed,)))
    assert await run(Experiment(), frame, db, altered) == ([], [])
    db.texts.pop(frame.works[0].question)
    assert await run(Experiment(), frame, db, state) == ([], [])
    frame.now += 50 * DAY
    assert Experiment().next_due(state, frame, None) is None


@pytest.mark.parametrize("revise", [False, True])
@pytest.mark.parametrize("withdraw", [False, True])
def test_real_scheduler_replay_forgetting_and_withdrawal_during_review(tmp_path, withdraw, revise):
    rewrite = "Le bruit du balai. Puis une miette qui roule."
    who, moments, calls = "user_1", [], []
    started, release = asyncio.Event(), asyncio.Event()

    async def answer(req):
        if req.tools and req.tools[0].name == "choose_activity":
            return engage(req)
        if req.role != "narrative" or not req.tools or not moments:
            return LLMResponse("[SILENCE]")
        name = req.tools[0].name
        calls.append(name)
        prompt = req.messages[0].content
        if name == "make_pair":
            if revise and NEXT in prompt:
                assert SECOND in prompt
                return response(name, dict(reprendre=1, b=rewrite))
            return response(name, PAIR)
        if name == "compare_pair":
            if revise and rewrite not in prompt:
                return response(name, REVIEW | dict(garder="b", suite=NEXT))
            started.set()
            await release.wait()
            if revise:
                assert SECOND in prompt and FIRST not in prompt
                return response(name, REVIEW | dict(extrait_a="miettes durcies", extrait_b="qui roule", garder="b"))
            return response(name, REVIEW)
        if FINDING in prompt:
            assert FIRST not in prompt and SECOND not in prompt and rewrite not in prompt
            return response(name, dict(recit="Je découvre mon goût pour les fins ouvertes."))
        return response(name, dict(recit="Je cherche encore.", aspiration=idea(moments[0], question=QUESTION)))

    kernel, clock, _, _ = build(tmp_path, answer, start=at_paris(2026, 10, 6, 10))
    mind = kernel.mind

    async def scenario():
        await boot(kernel)
        try:
            await kernel.set_params("identity", IdentityParams(owners=(who,)))
            await kernel.set_params("self", SelfParams(narrative_min_souvenirs=1, narrative_every_us=HOUR))
            draft = mc.REMEMBERED.draft(text=Content.of("Le matin sentait la brioche."), sensitivity=2,
                                        importance=0.8, heard_by=(who,), about=(who,), told_by=(who,))
            result = await mind.append([draft], emitter="memory", correlation="vécu", origin=Origin.GENESIS)
            moments.extend(result.seqs)
            await asyncio.wait_for(started.wait(), (2 + int(revise)) * DAY / US)
            a, = mind.frame().get(c.ASPIRATIONS_FOR(who))
            refs = list(a.private_refs())
            if withdraw:
                await mind.append([mc.RETRACTED.draft(item=moments[0])], emitter="memory", correlation="démenti",
                                  origin=Origin.GENESIS)
            release.set()
            await asyncio.sleep(3 * HOUR / US)
            assert calls.count("make_pair") == calls.count("compare_pair") == 1 + int(revise)
            assert not mind.store.latest([rt.PROCESS_FAILED.name], 1)
            saved = mind.frame().state("self").inner
            if withdraw:
                assert not saved.aspirations
                assert len(mind.store.latest([c.COMPARED.name], 2)) == int(revise)
            else:
                work, = saved.aspirations
                refs.extend(work.comparison.private_refs())
                if revise:
                    original, revision = work.experiences
                    assert original.second == revision.first
                    assert work.kept == c.Writing(revision.second, 2)
                    assert mind.store.content(refs)[work.kept.ref] == rewrite
                    assert all(rewrite not in e.data for e in mind.store.read())
                assert mind.store.content([saved.text_ref])[saved.text_ref] == "Je découvre mon goût pour les fins ouvertes."
                assert set(mind.store.content(refs).values()) >= {QUESTION, FIRST, SECOND, FINDING, ASSESSMENT}
                assert all(t not in e.data for e in mind.store.read() for t in (QUESTION, FIRST, SECOND, FINDING, ASSESSMENT))
            await mind.rebuild(["self", "memory"])
            assert mind.frame().state("self").inner == saved
            await kernel.forget(who)
            await mind.rebuild(["self", "memory"])
            assert not mind.frame().get(c.ASPIRATIONS_FOR(who))
            assert not any(mind.store.content(refs).values())
        finally:
            release.set()
            await kernel.stop()

    run_virtual(clock, scenario)
