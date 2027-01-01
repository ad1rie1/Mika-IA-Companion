"""Des goûts qui restent à l’épreuve du prochain essai (ADR 0452)."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mika.contracts import memory as mc
from mika.contracts import runtime as rt
from mika.contracts import self_ as c
from mika.faculties.goals import GoalsParams
from mika.faculties.identity import IdentityParams
from mika.faculties.self import SelfParams
from mika.faculties.self import autobiography as auto
from mika.faculties.self.inner import _forgot_someone, _sources_withdrawn, affinity_text
from mika.faculties.self.inspect_evolution import _affinity
from mika.kernel.clock import DAY, HOUR, US
from mika.kernel.events import Content, Origin
from mika.ports.llm import LLMResponse
from mika.sim.clock import run_virtual
from tests.fixtures.atelier import Atelier
from tests.fixtures.memory import event
from tests.fixtures.mika import DOC, at_paris, boot, build
from tests.fixtures.workshop import engage
from tests.unit.test_aspirations import idea
from tests.unit.test_personal_experiments import NEXT, PAIR, QUESTION, REVIEW, response
from tests.unit.test_personal_studio import LEFT, RIGHT
from tests.unit.test_personal_studio import PAIR as PICTURE
from tests.unit.test_personal_studio import RESULT as JUDGMENT
from tests.unit.test_projects import llm_call
from tests.unit.test_self_story import INES
from tests.unit.test_work_memory import FEELING, LATER, LIMIT, OBSERVATION, REVIEWED, pair_of_trials, reading

HINT = "Je me demande si je préfère parfois suggérer le passage du temps en retirant un détail."
MOVE = "J’efface un détail pour attirer le regard sur ce qui reste."
OBSERVED = "Le second texte fait disparaître le bruit de la croûte et garde deux miettes."
GESTURE = dict(constat_avant="fait disparaître le bruit de la croûte", constat_maintenant="le claquement est suivi",
               maniere=MOVE)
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
              affinity=Content(ref="inclination"), affinity_sources=(16, 19), archived=(), retired=None)

    def apply(**changes):
        e = NS(seq=20, at=frame.now, data=NS(**(vars(data) | changes)))
        return auto._looked_back(state, e, NS(params=SelfParams()))

    for change in (dict(results=(16,)), dict(about=("other",)), dict(affinity_sources=(16, 16)),
                   dict(affinity_sources=(13, 19)), dict(affinity_sources=(19, 16))):
        assert not apply(**change).inner.life.affinities
    updated = apply()
    inner = updated.inner
    a, = inner.aspirations
    note, = inner.life.affinities
    assert note.fits(a) and not note.fits(replace(a, lineage=a.lineage.model_copy(update={"sources": ()})))
    assert not note.fits(replace(a, about=()))
    assert not inner.life.view
    assert affinity_text(inner, INES, db, frame, note) == HINT
    assert not affinity_text(inner, "other", db, frame, note)
    assert not affinity_text(replace(inner, stale=True), INES, db, frame, note)
    assert not _forgot_someone(updated, NS(data=NS(subject=INES)), None).inner.life.affinities
    assert not _sources_withdrawn(updated, event(mc.RETRACTED.draft(item=13), 21), None).inner.life.affinities
    spread = inner.life
    for i in range(50):
        spread = spread.add(((30 + i, frame.now + (i + 1) * DAY),))
    assert len(spread.moments) == 12 and spread.work == life.work
    assert not spread.without({13}).affinities
    db.texts.pop(life.work[-1].finding)
    assert not affinity_text(inner, INES, db, frame, note)


async def test_style_requires_two_observations_on_creations_and_never_justifies_itself():
    frame, db, state = await pair_of_trials()
    seen = auto.materials(state.inner.life, INES, db, frame)
    seen[1] = replace(seen[1], observation=OBSERVED)
    seen[2] = replace(seen[2], method="drawing")
    assert auto.reading_model(seen, 16, 14 * DAY) is auto.CreativeReading
    assert "geste" in auto.request(frame, "style", seen, 16).tools[0].schema["properties"]
    note = auto.Inclination.model_validate(NOTE)

    def style(items=seen, **overrides):
        return auto.gesture_text(auto.Gesture.model_validate(GESTURE | overrides), note, items, ["Inès"])

    assert style() == MOVE
    assert not style(constat_avant=GESTURE["constat_maintenant"])
    assert not style(constat_maintenant=NOTE["maintenant"]["extrait"])
    assert not style(constat_maintenant=LIMIT)
    assert not style(maniere=HINT)
    assert not style(maniere="Inès aimerait ce geste.")
    assert not style(maniere=OBSERVED)
    bad = auto.CreativeReading.model_validate(dict(parcours=None, affinite=NOTE, geste=dict(maniere=MOVE)))
    assert bad.geste is None and bad.affinite == note
    # Une lecture, un blocage ou le seul compte rendu de projet n’attestent aucun geste.
    for method in ("reading", "blocked", "project"):
        items = [*seen[:2], replace(seen[2], method=method, crafted=False)]
        assert auto.reading_model(items, 16, 14 * DAY) is auto.StudioReading
        assert not style(items)
    guided = [seen[0], replace(seen[1], style_seen=3), replace(seen[2], style_seen=4)]
    assert not style(guided) and auto.reading_model(guided, 16, 14 * DAY) is auto.StudioReading
    assert style([*seen[:2], replace(seen[2], method="project", style_seen=7)]) == MOVE


@pytest.mark.parametrize("outcome", ["drawing", "pause", "withdraw", "copy", "style", "style_withdraw"])
def test_from_the_first_impression_to_the_next_choice_on_the_scheduler(tmp_path, outcome):
    styled = outcome in ("style", "style_withdraw")
    draws = outcome in ("style", "drawing")
    who, moments, choices, reviews, readings = "user_1", [], [], [], []
    began, release = asyncio.Event(), asyncio.Event()

    async def answer(req):
        if req.tools and req.tools[0].name == "choose_activity":
            return engage(req, HINT, MOVE)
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
            return response(name, [REVIEW | dict(suite=NEXT, delai=21, constat=OBSERVED if styled else ""),
                                   REVIEWED | dict(suite="Et si je changeais la forme ?", delai=2),
                                   JUDGMENT | dict(suite="")][len(reviews) - 1])
        if name == auto.TOOL:
            readings.append(prompt)
            answer = dict(parcours=None, affinite=NOTE if len(readings) == 1 else None)
            if styled and len(readings) == 1:
                answer["geste"] = GESTURE
            return response(name, answer)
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
            assert began.is_set() and len(choices) == 3 and choices[-1].count(MOVE if styled else HINT) == 1
            assert not styled or HINT not in choices[-1]
            note, = mind.frame().state("self").inner.life.affinities
            assert not note.consulted and mind.frame().get(c.AFFINITIES_AVAILABLE) == ((note.revision, 0),)
            assert all(HINT not in prompt for prompt in choices[:-1])
            if outcome in ("withdraw", "style_withdraw"):
                await mind.append([mc.RETRACTED.draft(item=moments[0])], emitter="memory",
                                  correlation="démenti", origin=Origin.GENESIS)
            release.set()
            await asyncio.sleep(180)
            assert not mind.store.latest([rt.PROCESS_FAILED.name], 1)
            assert not any(d.text or d.attachments for d in delivery.items)
            assert len(reviews) == (3 if draws else 2)
            assert all(HINT not in prompt and MOVE not in prompt for prompt in reviews)
            assert all(t not in raw.data for raw in mind.store.read() for t in (HINT, MOVE, LEFT, RIGHT))
            frame = mind.frame()
            saved = frame.state("self").inner.life
            if outcome in ("withdraw", "style_withdraw"):
                assert not saved.affinities and not saved.work
            elif outcome == "copy":
                assert saved.affinities[0] == note
            else:
                assert saved.affinities[0].consulted and bool(frame.get(c.AFFINITIES_AVAILABLE)) == styled
                if styled:
                    work, = frame.state("self").inner.aspirations
                    assert not saved.affinities[0].fits(work)
                    assert not saved.affinities[0].fits(replace(work, id=900, roots=(*work.roots, 900)))
                    assert saved.affinities[0].fits(replace(work, id=900, roots=(900,)))
                    assert saved.work[-1].style_seen == note.revision and saved.work[-1].method == "drawing"
                card, = _affinity(frame.state("self"), frame, NS(store=mind.store), who)
                assert dict(card.pairs)["intuition"] == HINT and FEELING not in repr(card)
                if styled:
                    assert dict(card.pairs)["geste"] == MOVE and dict(card.pairs)["essais"] == "Dessin"
                event_type = c.COMPARED if draws else c.EXPERIMENT_DEFERRED
                last = mind.decode(mind.store.latest([event_type.name], 1)[0])
                assert last.seq == saved.affinities[0].consulted and last.data.affinity_seen == note.revision
            await mind.rebuild(["self", "memory"])
            assert mind.frame().state("self").inner.life == saved
            if draws:
                clock.advance_to(clock.now() + 16 * DAY)
                await asyncio.sleep(180)
                assert len(readings) == 2 and HINT not in readings[-1] and MOVE not in readings[-1]
                assert mind.frame().state("self").inner.life.affinities == saved.affinities
            await kernel.forget(who)
            await mind.rebuild(["self", "memory"])
            assert not mind.frame().state("self").inner.life.affinities
            assert not any(mind.store.content([note.ref, note.style] if note.style else [note.ref]).values())
        finally:
            release.set()
            await kernel.stop()

    run_virtual(clock, scenario)


def test_a_style_can_inform_a_local_project_without_leaving_the_private_workshop(tmp_path):
    who, moments, plans, outside, reports = "user_1", [], [], [], []
    objective = "Comparer deux tracés simulés et mesurer leur écart"
    line = "Le jour gagne deux heures"
    expectation = "Une forme discontinue suffit-elle à rendre sensible une durée ?"

    async def answer(req):
        if req.tools and req.tools[0].name == "choose_activity":
            return engage(req, HINT, MOVE)
        if req.role in ("step", "project"):
            outside.append(req)
            if req.role == "step":
                if not any(m.role == "tool" for m in req.messages):
                    return llm_call(req, ("start_project", dict(title="Tracé du soleil", objectives=[objective])))
                return llm_call(req, ("report_step", dict(verdict="done", summary="Je conclus cette séance.")))
            if not any(m.role == "tool" for m in req.messages):
                return llm_call(req, ("ws_write", dict(path="trace.txt", content="Hiver *\nÉté * *\n" + line)))
            return llm_call(req, ("report_run", dict(verdict="done", summary="Les durées varient dans la maquette.")))
        if req.role != "narrative" or not req.tools or not moments:
            return LLMResponse("[SILENCE]")
        name = req.tools[0].name
        if name == "choose_experiment":
            plans.append(req.messages[0].content)
            if len(plans) <= 2:
                return response(name, PAIR if len(plans) == 1 else LATER)
            return response(name, dict(projet=1, objectif=objective, attente=expectation, patience=8))
        if name == "compare_pair":
            return response(name, REVIEW | dict(suite=NEXT, delai=21, constat=OBSERVED) if len(plans) == 1
                            else REVIEWED | dict(suite="Et sur un tracé ?", delai=2))
        if name == "review_project":
            reports.append(req.messages[0].content)
            return response(name, dict(extrait=line, impression="Je préfère la ligne plus courte.",
                                       constat="Les deux traits ont des longueurs différentes.", bilan="Je laisse reposer."))
        if name == auto.TOOL:
            return response(name, dict(parcours=None, affinite=NOTE, geste=GESTURE))
        if not plans:
            return response(name, dict(recit="Je cherche encore.", aspiration=idea(moments[0], question=QUESTION)))
        return response(name, dict(recit="Je poursuis ma recherche."))

    kernel, clock, _, _ = build(tmp_path, answer, start=at_paris(2026, 10, 6, 10), ports={"workshop": Atelier()})
    mind = kernel.mind

    async def scenario():
        await boot(kernel, DOC.model_copy(update={"interests": ("Les cadrans solaires",)}))
        try:
            await kernel.set_params("goals", GoalsParams(seed_curiosity_from=1.0, musings_per_day=1))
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
            assert len(plans) == 3 and plans[2].count(MOVE) == 1 and HINT not in plans[2]
            pending, = mind.frame().get(c.ASPIRATIONS_FOR(who))
            note, = mind.frame().state("self").inner.life.affinities
            assert pending.inquiry and pending.inquiry.style_seen == note.revision and note.consulted == pending.inquiry.id
            await kernel.set_params("goals", GoalsParams(seed_curiosity_from=0.0, musings_per_day=1))
            await asyncio.sleep(22 * HOUR / US)
            assert outside and objective in repr(outside)
            assert all(t not in repr(outside) for t in (MOVE, HINT, expectation, OBSERVED))
            assert len(reports) == 1 and MOVE not in reports[0] and expectation in reports[0]
            saved = mind.frame().state("self").inner
            latest = saved.life.work[-1]
            assert latest.method == "project" and latest.crafted and latest.style_seen == note.revision
            await mind.rebuild(["self", "goals", "projects"])
            assert mind.frame().state("self").inner == saved
        finally:
            await kernel.stop()

    run_virtual(clock, scenario)
