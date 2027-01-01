"""Des goûts qui restent à l’épreuve du prochain essai (ADR 0452)."""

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
from mika.faculties.self import autobiography as auto
from mika.faculties.self.inner import _forgot_someone, _sources_withdrawn, affinity_text
from mika.faculties.self.inspect_evolution import _affinity
from mika.kernel.clock import DAY, HOUR
from mika.kernel.events import Content, Origin
from mika.ports.llm import LLMResponse
from mika.sim.clock import run_virtual
from tests.fixtures.memory import event
from tests.fixtures.mika import at_paris, boot, build
from tests.unit.test_aspirations import idea
from tests.unit.test_personal_experiments import NEXT, PAIR, QUESTION, REVIEW, response
from tests.unit.test_personal_studio import LEFT, RIGHT
from tests.unit.test_personal_studio import PAIR as PICTURE
from tests.unit.test_personal_studio import RESULT as JUDGMENT
from tests.unit.test_self_story import INES
from tests.unit.test_work_memory import FEELING, LATER, LIMIT, OBSERVATION, REVIEWED, pair_of_trials, reading

HINT = "Je me demande si je préfère parfois suggérer le passage du temps en retirant un détail."
NOTE = dict(avant=dict(passage=2, extrait="la trace presque effacée"),
            maintenant=dict(passage=3, extrait="préférer le silence"), nuance=HINT)


async def test_two_independent_feelings_and_a_personal_tentative_interpretation():
    frame, db, state = await pair_of_trials()
    seen = auto.materials(state.inner.life, INES, db, frame)

    def check(passages=seen, through=16, **changes):
        note = auto.Inclination.model_validate(NOTE | changes)
        return auto.support(note, passages, through, 14 * DAY, ["Inès"])

    valid = auto.StudioReading.model_validate(dict(parcours=reading(), affinite=NOTE | dict(maintenant={})))
    assert valid.parcours and valid.affinite is None
    assert check() == (16, 19)
    assert not check(through=19)
    assert not check(avant=dict(passage=1, extrait="petit déjeuner"))
    assert not check(avant=NOTE["maintenant"], maintenant=NOTE["avant"])
    for text in (OBSERVATION, LIMIT, "une citation inventée"):
        assert not check(maintenant=dict(passage=3, extrait=text))
    for text in (FEELING, "J’aime quand le dernier geste se", "Inès préfère cela.", "Je retiens la trace presque effacée.", "   "):
        assert not check(nuance=text)
    for change in (dict(sources=seen[1].sources), dict(born_at=seen[1].born_at + DAY),
                   dict(text=seen[1].text), dict(text="")):
        altered = [*seen[:-1], replace(seen[-1], **change)]
        assert not check(altered)
        assert "affinite" not in auto.request(frame, "a", altered, 16).tools[0].schema["properties"]
    assert "affinite" in auto.request(frame, "a", seen, 16).tools[0].schema["properties"]


async def test_anchors_and_subjects_follow_the_whole_reading_even_outside_the_window():
    frame, db, state = await pair_of_trials()
    life = state.inner.life
    db.texts["inclination"] = HINT
    lineage = life.work[-1].lineage
    data = NS(keeper=INES, through=19, results=(16, 19), about=life.about, past=None, lineage=lineage,
              affinity=Content(ref="inclination"), affinity_sources=(16, 19))

    def apply(**changes):
        e = NS(seq=20, at=frame.now, data=NS(**(vars(data) | changes)))
        return auto._looked_back(state, e, NS(params=SelfParams()))

    for change in (dict(results=(16,)), dict(about=("other",)), dict(affinity_sources=(16, 16)),
                   dict(affinity_sources=(13, 19)), dict(affinity_sources=(19, 16))):
        assert not apply(**change).inner.life.affinity
    updated = apply()
    inner = updated.inner
    a, = inner.aspirations
    note = inner.life.affinity
    assert note.fits(a) and not note.fits(replace(a, lineage=a.lineage.model_copy(update={"sources": ()})))
    assert not note.fits(replace(a, about=()))
    assert not inner.life.view
    assert affinity_text(inner, INES, db, frame) == HINT
    assert not affinity_text(inner, "other", db, frame)
    assert not affinity_text(replace(inner, stale=True), INES, db, frame)
    assert not _forgot_someone(updated, NS(data=NS(subject=INES)), None).inner.life.affinity
    assert not _sources_withdrawn(updated, event(mc.RETRACTED.draft(item=13), 21), None).inner.life.affinity
    spread = inner.life
    for i in range(50):
        spread = spread.add(((30 + i, frame.now + (i + 1) * DAY),))
    assert len(spread.moments) == 12 and spread.work == life.work
    assert not spread.without({13}).affinity
    db.texts.pop(life.work[-1].finding)
    assert not affinity_text(inner, INES, db, frame)


@pytest.mark.parametrize("outcome", ["drawing", "pause", "withdraw", "copy"])
def test_from_the_first_impression_to_the_next_choice_on_the_scheduler(tmp_path, outcome):
    who, moments, choices, reviews, readings = "user_1", [], [], [], []
    began, release = asyncio.Event(), asyncio.Event()

    async def answer(req):
        if req.role != "narrative" or not req.tools or not moments:
            return LLMResponse("[SILENCE]")
        name = req.tools[0].name
        prompt = req.messages[0].content
        if name == "make_pair":
            choices.append(prompt)
            if len(choices) == 3:
                began.set()
                await release.wait()
                if outcome == "pause":
                    return response(name, dict(a="", b="", limite="Je laisse venir la suite."))
                if outcome == "copy":
                    return response(name, dict(a=HINT, b="Une silhouette passe."))
                return response(name, PICTURE)
            return response(name, PAIR if len(choices) == 1 else LATER)
        if name == "compare_pair":
            reviews.append(prompt)
            return response(name, [REVIEW | dict(suite=NEXT, delai=21),
                                   REVIEWED | dict(suite="Et si je changeais la forme ?", delai=2),
                                   JUDGMENT | dict(suite="")][len(reviews) - 1])
        if name == auto.TOOL:
            readings.append(prompt)
            return response(name, dict(parcours=None, affinite=NOTE if len(readings) == 1 else None))
        if not choices:
            return response(name, dict(recit="Je cherche encore.", aspiration=idea(moments[0], question=QUESTION)))
        return response(name, dict(recit="Je poursuis mes essais."))

    kernel, clock, _, delivery = build(tmp_path, answer, start=at_paris(2026, 10, 6, 10))
    mind = kernel.mind

    async def scenario():
        await boot(kernel)
        try:
            await kernel.set_params("identity", IdentityParams(owners=(who,)))
            await kernel.set_params("self", SelfParams(narrative_min_souvenirs=1, narrative_every_us=HOUR,
                                                       experiment_budget=3))
            draft = mc.REMEMBERED.draft(text=Content.of("Le matin sentait la brioche."), sensitivity=2,
                                        importance=0.8, heard_by=(who,), about=(who,), told_by=(who,))
            first = await mind.append([draft], emitter="memory", correlation="vécu", origin=Origin.GENESIS)
            moments.extend(first.seqs)
            await asyncio.sleep(90)
            for days in (1, 21, 2):
                clock.advance_to(clock.now() + days * DAY)
                await asyncio.sleep(180)
            assert began.is_set() and len(choices) == 3 and choices[-1].count(HINT) == 1
            note = mind.frame().state("self").inner.life.affinity
            assert not note.consulted and mind.frame().get(c.AFFINITY_AVAILABLE) == note.revision
            assert all(HINT not in prompt for prompt in choices[:-1])
            if outcome == "withdraw":
                await mind.append([mc.RETRACTED.draft(item=moments[0])], emitter="memory",
                                  correlation="démenti", origin=Origin.GENESIS)
            release.set()
            await asyncio.sleep(180)
            assert not mind.store.latest([rt.PROCESS_FAILED.name], 1)
            assert not any(d.text or d.attachments for d in delivery.items)
            assert len(reviews) == (3 if outcome == "drawing" else 2)
            assert all(HINT not in prompt for prompt in reviews)
            assert all(t not in raw.data for raw in mind.store.read() for t in (HINT, LEFT, RIGHT))
            frame = mind.frame()
            saved = frame.state("self").inner.life
            if outcome == "withdraw":
                assert not saved.affinity and not saved.work
            elif outcome == "copy":
                assert saved.affinity == note
            else:
                assert saved.affinity.consulted and not frame.get(c.AFFINITY_AVAILABLE)
                card, = _affinity(frame.state("self"), frame, NS(store=mind.store), who)
                assert dict(card.pairs)["intuition"] == HINT and FEELING not in repr(card)
                event_type = c.COMPARED if outcome == "drawing" else c.EXPERIMENT_DEFERRED
                last = mind.decode(mind.store.latest([event_type.name], 1)[0])
                assert last.seq == saved.affinity.consulted and last.data.affinity_seen == note.revision
            await mind.rebuild(["self", "memory"])
            assert mind.frame().state("self").inner.life == saved
            if outcome == "drawing":
                clock.advance_to(clock.now() + 16 * DAY)
                await asyncio.sleep(180)
                assert len(readings) == 2 and HINT not in readings[-1]
                assert not mind.frame().state("self").inner.life.affinity
            await kernel.forget(who)
            await mind.rebuild(["self", "memory"])
            assert not mind.frame().state("self").inner.life.affinity
            assert not mind.store.content([note.ref]).get(note.ref)
        finally:
            release.set()
            await kernel.stop()

    run_virtual(clock, scenario)
