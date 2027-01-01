"""Une tentative inutilisée peut changer de piste, jamais se dédoubler (ADR 0435)."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mika.contracts import memory as mc
from mika.contracts import runtime as rt
from mika.contracts import self_ as c
from mika.faculties.identity import IdentityParams
from mika.faculties.self import SelfParams
from mika.faculties.self.aspirations import transfers
from mika.faculties.self.experiments import Experiment
from mika.faculties.self.inner import _sources_withdrawn, inner_changes
from mika.faculties.self.studies import opportunities
from mika.kernel.clock import DAY, HOUR, US
from mika.kernel.events import Content, Origin
from mika.ports.llm import LLMResponse
from mika.sim.clock import run_virtual
from tests.fixtures.memory import event
from tests.fixtures.mika import at_paris, boot, build
from tests.fixtures.workshop import engage
from tests.unit.test_aspiration_connections import FIRST, NEW, SECOND, two
from tests.unit.test_aspiration_discovery import PICK, intuition
from tests.unit.test_aspiration_resumption import new_page
from tests.unit.test_aspirations import advance, idea
from tests.unit.test_goals import when
from tests.unit.test_inner_story import tell, write
from tests.unit.test_personal_experiments import NEXT, PAIR, QUESTION, REVIEW, apply, response, run
from tests.unit.test_personal_readings import PLAN, RESULT, TEXT
from tests.unit.test_self_story import P

OPEN = "Les objets peuvent-ils dessiner une pièce sans phrase qui l’explique ?"
WHY = "La carte peut attendre une autre odeur. J’ai deux façons de retirer la voix du narrateur à comparer maintenant."
QUIET = PAIR | dict(b="Dans la pièce vide, le bruit du balai.")
OUTSIDE = PAIR | dict(b="Le volet claque. Dans la cour, le bruit du balai.")
CHOICE = dict(ceder=14, reprendre=22, souvenirs=[], appui=WHY)


async def competing():
    frame, db, state = await two(questions=True)
    advance(frame, db, 17)
    state, _ = await tell(frame, db, state, 18, aspiration=idea(17, cap=NEW, question=QUESTION))
    frame.works = state.inner.aspirations
    frame.now += 20 * DAY
    # Les deux questions deviennent disponibles entre deux récits. Aucun ordre de priorité imposé.
    for seq, target, assessment, follow in (
        (19, 14, "Je sais situer cette rue à l’odeur. Il me manque une autre ville.", ""),
        (21, 16, "Un couvert vide me fait deviner une amitié.", NEXT),
        (23, 18, "Le dessin de la pièce suggère une présence.", NEXT),
        (25, 16, "Je ne peux pas savoir comment deux amis recevraient mon texte sans leur retour.",
         "Que ressentiront deux personnes en lisant cette histoire ?"),
        (27, 18, "La phrase de conclusion pourrait tout expliquer à la place des objets.", OPEN),
    ):
        due, a = next((when, v) for when, v in Experiment().pending(state, frame) if v.id == target)
        frame.now = max(frame.now, due)
        answer = REVIEW | dict(bilan=assessment, suite=follow)
        _, (data,) = await run(Experiment(), frame, db, state, pair=PAIR if not a.attempts else QUIET,
                               review=answer, seq=seq, activity=target)
        state = apply(state, db, frame, data, seq=seq + 1)
        frame.works = state.inner.aspirations
    frame.now += HOUR
    return frame, db, state


@pytest.mark.parametrize("recipient", [16, 18])
async def test_two_questions_compete_for_one_attempt_without_a_priority_order(recipient):
    frame, db, state = await competing()
    prompts = []
    for works in (frame.works, frame.works[::-1]):
        frame.works = works
        available = replace(state, inner=replace(state.inner, aspirations=works))
        after, prompt = await tell(frame, db, available, 29, aspiration=CHOICE | dict(reprendre=recipient))
        prompts.append(prompt)
        assert prompt.count("ceder=14") == 2 and OPEN in prompt and "deux personnes" in prompt
        chosen = next(a for a in after.inner.aspirations if a.id == recipient)
        assert sum(a.limit(2) for a in after.inner.aspirations) == 6 and chosen.limit(2) == 3
        assert Experiment().pending(after, frame) == [(chosen.due, chosen)]
        assert not transfers(after.inner.aspirations, 2)
    assert prompts[0] == prompts[1]


async def exhausted():
    frame, db, state = await intuition()
    new_page(frame, db, 25)
    chosen, _ = await tell(frame, db, state, 26, relecture=PICK)
    frame.works = chosen.inner.aspirations
    _, (data,) = await run(Experiment(), frame, db, chosen, pair=RESULT | dict(suite=NEXT), seq=27)
    state = apply(chosen, db, frame, data, seq=28)
    frame.works = state.inner.aspirations
    frame.now += HOUR
    state, _ = await tell(frame, db, state, 29)
    frame.works = state.inner.aspirations
    frame.now += DAY
    _, (data,) = await run(Experiment(), frame, db, state, review=REVIEW | dict(suite=OPEN, delai=3), seq=30)
    state = apply(state, db, frame, data, seq=31)
    frame.works = state.inner.aspirations
    frame.now += HOUR
    assert Experiment().next_due(state, frame, None) is None
    return frame, db, state


async def test_real_choice_after_three_weeks_preserves_total_deadlines_questions_and_both_histories(monkeypatch):
    frame, db, state = await exhausted()
    before = frame.works
    chosen, prompt = await tell(frame, db, state, 32, aspiration=CHOICE)
    assert all(t in prompt for t in (NEW, FIRST, SECOND, OPEN, "ceder=14", "ceder=16", "reprendre=22"))
    assert "après ce choix : 0" in prompt and "essais déjà faits : 2" in prompt
    a, untouched, donor = frame.works = chosen.inner.aspirations
    assert [v.limit(2) for v in frame.works] == [3, 2, 1]
    assert [v.attempts for v in frame.works] == [2, 1, 1]
    assert untouched == before[1] and donor == replace(before[2], balance=-1)
    assert a.id == 22 and a.question == a.funded_question == before[0].question
    assert not a.opening and a.investment in a.private_refs() and db.texts[a.investment] == WHY
    assert a.expires_at == before[0].expires_at and a.due == before[0].due
    assert Experiment().next_due(chosen, frame, None) == a.due
    assert not transfers(frame.works, 2) and not inner_changes(chosen, frame, P)
    frame.now = a.due

    def unexpected(*args):
        pytest.fail("La répartition des essais ne peut lancer une recherche.")

    monkeypatch.setattr("mika.faculties.self.inquiries.topics", unexpected)
    calls, (data,) = await run(Experiment(), frame, db, chosen, pair=QUIET, review=REVIEW | dict(suite=NEXT), seq=33)
    for req in calls:
        text = req.messages[0].content
        assert WHY in text and OPEN in text and FIRST not in text and SECOND not in text
    state = apply(chosen, db, frame, data, seq=34)
    frame.works = state.inner.aspirations
    assert frame.works[0].attempts == 3 and Experiment().next_due(state, frame, None) is None
    assert set(transfers(frame.works, 2)) == {(16, 22)}
    frame.now += HOUR
    second, prompt = await tell(frame, db, state, 35, aspiration=CHOICE | dict(ceder=16, appui="Je peux isoler le rythme."))
    assert WHY in prompt and "essais déjà faits : 3" in prompt and "ceder=14" not in prompt
    frame.works = second.inner.aspirations
    assert [v.limit(2) for v in frame.works] == [4, 1, 1]
    frame.now += DAY
    _, (data,) = await run(Experiment(), frame, db, second, pair=OUTSIDE, review=REVIEW | dict(suite=OPEN), seq=36)
    final = apply(second, db, frame, data, seq=37)
    assert sum(v.attempts for v in final.inner.aspirations) == 6
    assert not transfers(final.inner.aspirations, 2) and Experiment().next_due(final, frame, None) is None
    new_page(frame, db, 41, 501)
    assert not list(opportunities(frame, donor, 2)) and list(opportunities(frame, untouched, 2))


@pytest.mark.parametrize("change", [None, dict(appui=""), dict(appui=OPEN), dict(appui=FIRST), dict(appui="?!"),
                                    dict(appui="Je demande à Inès."), dict(ceder=True), dict(ceder=22),
                                    dict(ceder=45), dict(reprendre=16), dict(souvenirs=[13]), dict(abandonner=True),
                                    dict(partage="En parler."), dict(question=NEXT), dict(relier=[14, 16])])
async def test_no_transfer_by_default_or_on_an_invalid_choice_and_no_replay_of_the_offer(change):
    frame, db, state = await exhausted()
    after, _ = await tell(frame, db, state, 32, aspiration=CHOICE | change if change else None)
    frame.works = after.inner.aspirations
    assert all(not a.balance and not a.investment for a in frame.works)
    assert not transfers(frame.works, 2) and Experiment().next_due(after, frame, None) is None
    again, prompt = await tell(frame, db, after, 33, aspiration=CHOICE)
    assert "ceder=14" not in prompt and again.inner.aspirations == frame.works


@pytest.mark.parametrize("stop", ["off", "lower", "expired", "withdrawn", "interrupted", "failure"])
async def test_a_transfer_never_overrides_limits_or_pays_for_a_failed_attempt_twice(stop):
    frame, db, state = await exhausted()
    selected, _ = await tell(frame, db, state, 32, aspiration=CHOICE)
    a, *_ = frame.works = selected.inner.aspirations
    frame.now = a.due
    if stop in ("off", "lower"):
        frame.env = NS(params_of=lambda *_: SelfParams(experiment_budget=int(stop == "lower")))
    elif stop == "expired":
        frame.now = a.expires_at
    elif stop == "withdrawn":
        selected = _sources_withdrawn(selected, event(mc.RETRACTED.draft(item=13), 33), None)
        assert a not in selected.inner.aspirations
    calls, events = await run(Experiment(), frame, db, selected, pair={} if stop == "failure" else PAIR,
                              withdraw=int(stop == "interrupted"), seq=34)
    assert not events and len(calls) == int(stop in ("interrupted", "failure"))
    if calls:
        assert frame.reserved.inner.aspirations[0].attempts == 3
        assert not transfers(frame.reserved.inner.aspirations, 2)
        assert Experiment().next_due(frame.reserved, frame, None) is None


async def test_a_transferred_attempt_can_use_a_local_reading_and_keeps_the_same_deduplication():
    frame, db, state = await exhausted()
    selected, _ = await tell(frame, db, state, 32, aspiration=CHOICE)
    target, *_ = frame.works = selected.inner.aspirations
    frame.now = target.due
    new_page(frame, db, 34, 659)
    db.texts["body"] = f"Un autre article. {TEXT}"
    calls, (data,) = await run(Experiment(), frame, db, selected, pair=PLAN, review=RESULT, seq=35)
    assert [r.tools[0].name for r in calls] == ["choose_experiment", "review_reading"]
    assert all(WHY in r.messages[0].content for r in calls)
    after = apply(selected, db, frame, data, seq=36)
    current = after.inner.aspirations[0]
    assert current.comparison.reading == 34 and not current.comparison.searched
    assert current.known_documents == {252, 659} and current.paused and current.attempts == 3
    assert not list(opportunities(frame, current, 2)) and not Experiment().pending(after, frame)


async def test_hidden_donor_and_its_private_reason_cannot_escape_through_the_story():
    frame, db, state = await exhausted()
    db.texts.pop(frame.works[-1].ref)
    rejected, prompt = await tell(frame, db, state, 32, aspiration=CHOICE)
    assert "ceder=14" not in prompt and "ceder=16" in prompt
    assert not any(a.balance for a in rejected.inner.aspirations)
    _, drafts = await write(response("record_story", dict(recit=WHY, aspiration=CHOICE)),
                            frame=frame, db=db, state=state)
    assert not drafts


@pytest.mark.parametrize("stop", ["", "retraction", "budget"])
def test_scheduler_replay_and_forgetting_of_a_private_transfer(tmp_path, stop):
    who, moments, paid = "user_1", [], []
    busy, release = asyncio.Event(), asyncio.Event()

    async def answer(req):
        if req.tools and req.tools[0].name == "choose_activity":
            return engage(req)
        if req.role != "narrative" or not req.tools or not moments:
            return LLMResponse("[SILENCE]")
        name = req.tools[0].name
        prompt = req.messages[0].content
        if name == "make_pair":
            if WHY in prompt:
                paid.append(prompt)
                return response(name, OUTSIDE)
            return response(name, QUIET if NEXT in prompt else PAIR)
        if name == "compare_pair":
            if FIRST in prompt or WHY in prompt:
                return response(name, REVIEW)
            return response(name, REVIEW | dict(suite=OPEN if NEXT in prompt else NEXT))
        works = mind.frame().get(c.ASPIRATIONS_FOR(who))
        data = dict(recit="Des détails me reviennent.")
        if len(works) < len(moments):
            data["aspiration"] = idea(moments[-1], cap=(FIRST, SECOND)[len(works)], question=QUESTION)
        elif len(works) == 2 and f"ceder={works[1].id}" in prompt:
            if stop:
                busy.set()
                await release.wait()
            data["aspiration"] = CHOICE | dict(ceder=works[1].id, reprendre=works[0].id)
        return response(name, data)

    kernel, clock, _, _ = build(tmp_path, answer, start=at_paris(2026, 10, 6, 10))
    mind = kernel.mind

    async def scenario():
        await boot(kernel)
        try:
            await kernel.set_params("identity", IdentityParams(owners=(who,)))
            await kernel.set_params("self", SelfParams(narrative_every_us=HOUR, narrative_min_souvenirs=1))
            for text in ("La ville sent le pain.", "Deux chaises vides dans la cuisine."):
                draft = mc.REMEMBERED.draft(text=Content.of(text), sensitivity=2, importance=0.1,
                                            about=(who,), heard_by=(who,), told_by=(who,))
                record = await mind.append([draft], emitter="memory", correlation="vécu", origin=Origin.GENESIS)
                moments.extend(record.seqs)
                await asyncio.sleep(2 * HOUR / US)
            if stop:
                await asyncio.wait_for(busy.wait(), 4 * DAY / US)
                if stop == "budget":
                    await kernel.set_params("self", SelfParams(experiment_budget=1))
                else:
                    await mind.append([mc.RETRACTED.draft(item=moments[0])], emitter="memory",
                                      correlation="démenti", origin=Origin.GENESIS)
                release.set()
                await asyncio.sleep(2 * DAY / US)
                assert not paid and not any(a.balance for a in mind.frame().get(c.ASPIRATIONS_FOR(who)))
                assert not mind.store.latest([rt.PROCESS_FAILED.name], 1)
                return
            assert await when(kernel, lambda _: any(a.balance for a in mind.frame().get(c.ASPIRATIONS_FOR(who))),
                              every=HOUR, limit=4 * DAY)
            before = mind.frame().get(c.ASPIRATIONS_FOR(who))
            assert [a.limit(2) for a in before] == [3, 1] and not paid
            await mind.rebuild(["self", "memory"])
            assert mind.frame().get(c.ASPIRATIONS_FOR(who)) == before
            await asyncio.sleep(3 * DAY / US)
            assert len(paid) == 1 and OPEN in paid[0] and not mind.store.latest([rt.PROCESS_FAILED.name], 1)
            final = mind.frame().get(c.ASPIRATIONS_FOR(who))
            assert [a.attempts for a in final] == [3, 1]
            refs = final[0].private_refs()
            assert WHY in mind.store.content(refs).values() and all(WHY not in e.data for e in mind.store.read())
            await mind.rebuild(["self", "memory"])
            assert mind.frame().get(c.ASPIRATIONS_FOR(who)) == final
            await kernel.forget(who)
            await mind.rebuild(["self", "memory"])
            assert not mind.frame().get(c.ASPIRATIONS_FOR(who)) and not any(mind.store.content(refs).values())
        finally:
            release.set()
            await kernel.stop()

    run_virtual(clock, scenario)
