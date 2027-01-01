"""Des pièces exécutées dans l’atelier privé, de leur preuve à leur reprise (ADR 0451)."""

from __future__ import annotations

import asyncio
import base64
import struct
import zlib
from types import SimpleNamespace as NS

import pytest

from mika.contracts import memory as mc
from mika.contracts import runtime as rt
from mika.contracts import self_ as c
from mika.faculties.identity import IdentityParams
from mika.faculties.self import SelfParams, studio
from mika.faculties.self.experiments import Experiment
from mika.faculties.self.inspect_evolution import _method
from mika.kernel.clock import DAY, HOUR, US
from mika.kernel.events import Content, Origin
from mika.ports.llm import LLMResponse
from mika.sim.clock import run_virtual
from tests.fixtures.mika import at_paris, boot, build
from tests.fixtures.workshop import engage
from tests.unit.test_aspirations import idea
from tests.unit.test_inner_story import tell
from tests.unit.test_personal_experiments import NEXT, REVIEW, apply, response, run, start

LEFT = "rect(2,2,6,6,5)\nline(0,10,31,10,1)"
RIGHT = "disk(5,5,3,5)\nline(0,10,31,10,1)"
CIRCLE = "y02|00000500000000000000000000000000"
SQUARE = "y02|00555555000000000000000000000000"
PAIR = dict(programme=True, a=LEFT, b=RIGHT)
FINDING = "La forme ronde me paraît moins pesante."
SEEN = "La première forme commence par un bord plus long."
ASSESSMENT = "Je préfère vérifier cette impression en déplaçant les masses."
RESULT = dict(extrait_a=SQUARE, extrait_b=CIRCLE, impression=FINDING,
              constat=SEEN, bilan=ASSESSMENT, garder="b", suite=NEXT)


def test_drawing_and_calculations_are_real_and_the_preview_encodes_the_same_pixels():
    result = studio.render("for i in range(3):\n print(i,round(sin(i*pi/2)))\n dot(i,0,i+1)")
    assert result.visual and result.text.splitlines()[:3] == ["n00|0 0", "n01|1 1", "n02|2 0"]
    assert result.text.splitlines()[3] == "y00|123" + "0" * 29
    png = base64.b64decode(result.image().data)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    width, height = struct.unpack(">II", png[16:24])
    assert (width, height) == (384, 240)
    offset = png.index(b"IDAT") + 4
    pixels = zlib.decompress(png[offset:])
    assert len(pixels) == (1 + width * 3) * height
    assert pixels[1:109] == b"".join(bytes.fromhex(studio.PALETTE[i]) * 12 for i in [1, 2, 3])
    assert studio.render("print(sqrt(25), 6%4, -2+9//3)").text == "n00|5 2 1"


@pytest.mark.parametrize("source", [
    "print(0) # note", "import math\nprint(0)", "print('x')", "print(a)", "while True: print(0)",
    "print((1).real)", "print(2**16)", "print(1/0)", "print(1e80)", "x=2",
    "for i in range(25): print(i)", "for i in range(100): rect(0,0,32,20,1)",
    "for i in range(3):\n for j in range(2):\n  for k in range(2): print(k)",
    "dot(1,2,10)", "disk(0,0,-1,1)", "line(1,2,3,4,0.5)", "x=1\n" * 160,
    "print(0)\nprint(1/0)", "print(0)\nopen('test')",
])
def test_bad_inputs_and_excess_work_yield_no_partial_result(source):
    assert studio.render(source) is None


async def test_draw_keep_rework_and_tell_without_disclosing_the_program_or_pixels():
    frame, db, state = await start()
    frame.now += 2 * DAY
    frame.env = NS(params_of=lambda *_: SelfParams(experiment_images=True), tz_of=frame.env.tz_of)
    calls, (data,) = await run(Experiment(), frame, db, state, pair=PAIR, review=RESULT)
    assert len(calls) == 2 and not calls[0].messages[0].images
    shown = calls[1].messages[0]
    assert shown.images == (studio.render(LEFT).image(), studio.render(RIGHT).image())
    assert SQUARE in shown.content and CIRCLE in shown.content and LEFT not in shown.content
    assert data.medium == "drawing" and data.second_program.text == RIGHT
    for missing in ("first_program", "second_program"):
        incomplete = data.model_copy(update={missing: None})
        assert apply(state, db, frame, incomplete, seq=16) == frame.reserved
    assert data.first.text[slice(*data.passages[0])] == SQUARE
    updated = apply(state, db, frame, data, seq=16)
    a, = updated.inner.aspirations
    assert a.kept == a.comparison.writings[1] and db.texts[a.kept.program] == RIGHT
    assert _method(a.comparison).text == "Dessin"
    assert updated.inner.life.work[-1].method == "drawing"
    frame.now += HOUR
    after, prompt = await tell(frame, db, updated, 17)
    assert SEEN in prompt and FINDING in prompt
    assert all(t not in prompt for t in (SQUARE, CIRCLE, LEFT, RIGHT))
    frame.works = after.inner.aspirations
    frame.now = a.due
    new = RIGHT.replace("5,5", "6,5")
    revised = RESULT | dict(extrait_a=CIRCLE, extrait_b="y02|00000050000000000000000000000000", suite="")
    calls, (again,) = await run(Experiment(), frame, db, after, pair=dict(programme=True, reprendre=1, a="", b=new),
                                review=revised, seq=18)
    assert RIGHT in calls[0].messages[0].content and CIRCLE not in calls[0].messages[0].content
    assert not again.first_program and not again.first and again.original_ref == a.kept.ref
    final = apply(after, db, frame, again, seq=19)
    b, = final.inner.aspirations
    assert b.comparison.first_program == a.kept.program and b.kept.version == 2
    assert db.texts[b.kept.program] == new and b.attempts == 2
    assert again.drawing_change == final.inner.life.work[-1].drawing_change == "geometry"
    assert final.inner.life.work[0].pieces[1] == final.inner.life.work[1].pieces[0]


def test_only_isolated_changes_to_executed_drawing_commands_are_attributed():
    fixed = studio.render("for i in range(2): rect(i*5,2,4,4,3)")
    for body, expected in [
        ("rect(0,2,4,4,3)\nrect(5,2,4,4,7)", "color"),
        ("for j in range(2): rect(j*6,2,4,4,3)", "geometry"),
        ("for j in range(2): rect(j*6,2,4,4,7)", ""),
        ("for j in range(2): disk(j*5,2,2,3)", ""),
        ("rect(0,2,4,4,3)", ""),
        ("for j in range(2): rect(j*5,2,4,4,3)", ""),
    ]:
        assert studio.drawing_change(fixed, studio.render(body)) == expected


async def test_numeric_comparison_uses_computed_values_without_requiring_vision():
    frame, db, state = await start()
    frame.now += 2 * DAY
    pair = dict(programme=True, a="for i in range(3): print(i*i)", b="for i in range(3): print(2*i)")
    review = REVIEW | dict(extrait_a="n01|1", extrait_b="n01|2")
    calls, (data,) = await run(Experiment(), frame, db, state, pair=pair, review=review)
    assert not calls[-1].messages[0].images and "n01|2" in calls[-1].messages[0].content
    updated = apply(state, db, frame, data, seq=16)
    assert updated.inner.life.work[-1].method == "calculation"
    assert _method(updated.inner.aspirations[0].comparison).text == "Calcul"


@pytest.mark.parametrize("changes,review,expected", [
    ({"a": "x=1"}, {}, 1), ({"a": "print(1)"}, {}, 1),
    ({"a": RIGHT + "\nx=1"}, {}, 1), ({"a": "", "b": ""}, {}, 1),
    ({}, {"bilan": "Je garde " + LEFT.splitlines()[0]}, 2),
    ({}, {"constat": "Regarde " + studio.render(LEFT).text.splitlines()[3]}, 2),
    ({}, {"extrait_a": LEFT}, 2), ({}, {"extrait_b": SQUARE}, 2),
    ({}, {"extrait_b": "y00|" + "0" * 32}, 2), ({}, {"bilan": RIGHT}, 2),
    ({}, {"extrait_a": "y00|" + "0" * 32, "extrait_b": "y00|" + "0" * 32}, 2),
])
async def test_no_claim_from_a_plan_identical_outputs_or_an_unrelated_observation(changes, review, expected):
    frame, db, state = await start()
    frame.now += 2 * DAY
    calls, events = await run(Experiment(), frame, db, state, pair=PAIR | changes, review=RESULT | review)
    assert len(calls) == expected and not events and not calls[-1].messages[0].images
    assert frame.reserved.inner.aspirations[0].attempts == 1


@pytest.mark.parametrize("interruption", [{"withdraw": 1}, {"withdraw": 2}, {"interrupt": 2}])
async def test_a_withdrawal_or_change_of_aim_also_cancels_the_drawing(interruption):
    frame, db, state = await start()
    frame.now += 2 * DAY
    _, events = await run(Experiment(), frame, db, state, pair=PAIR, review=RESULT, **interruption)
    assert not events


def test_private_drawing_through_scheduler_rebuild_and_forgetting(tmp_path):
    who, moments, reviews = "user_1", [], []

    async def answer(req):
        if req.tools and req.tools[0].name == "choose_activity":
            return engage(req)
        if req.role != "narrative" or not req.tools or not moments:
            return LLMResponse("[SILENCE]")
        name = req.tools[0].name
        if name == "make_pair":
            return response(name, PAIR)
        if name == "compare_pair":
            reviews.append(req.messages[0])
            return response(name, RESULT | dict(suite=""))
        if FINDING in req.messages[0].content:
            return response(name, dict(recit="Mon regard s’attarde sur les contours."))
        return response(name, dict(recit="Je cherche encore.", aspiration=idea(
            moments[0], question="Est-ce qu’une forme ronde me semble plus légère ?")))

    kernel, clock, _, delivery = build(tmp_path, answer, start=at_paris(2026, 1, 1, 11))
    mind = kernel.mind

    async def scenario():
        await boot(kernel)
        try:
            await kernel.set_params("identity", IdentityParams(owners=(who,)))
            await kernel.set_params("self", SelfParams(narrative_min_souvenirs=1, narrative_every_us=HOUR,
                                                       experiment_budget=1, experiment_images=True))
            draft = mc.REMEMBERED.draft(text=Content.of("Le matin sentait la brioche."), sensitivity=2,
                                        importance=0.8, heard_by=(who,), about=(who,), told_by=(who,))
            result = await mind.append([draft], emitter="memory", correlation="matin", origin=Origin.GENESIS)
            moments.extend(result.seqs)
            await asyncio.sleep(40 * HOUR / US)
            assert not mind.store.latest([rt.PROCESS_FAILED.name], 1)
            shown, = reviews
            assert shown.images == (studio.render(LEFT).image(), studio.render(RIGHT).image())
            assert not any(d.text or d.attachments for d in delivery.items)
            saved = mind.frame().state("self").inner
            work, = saved.aspirations
            refs = work.private_refs()
            words = mind.store.content(refs)
            assert words[work.kept.program] == RIGHT
            assert set(words.values()) >= {LEFT, RIGHT, studio.render(LEFT).text, studio.render(RIGHT).text}
            assert all(t not in e.data for e in mind.store.read() for t in (LEFT, RIGHT, SQUARE, CIRCLE))
            await mind.rebuild(["self", "memory"])
            assert mind.frame().state("self").inner == saved
            await kernel.forget(who)
            await mind.rebuild(["self", "memory"])
            assert not mind.frame().get(c.ASPIRATIONS_FOR(who))
            assert not any(mind.store.content(refs).values())
        finally:
            await kernel.stop()

    run_virtual(clock, scenario)
