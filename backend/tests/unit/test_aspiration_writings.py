"""L'original appartient au même atelier, même après un autre jour vécu (ADR 0436)."""

from types import SimpleNamespace as NS

import pytest

from mika.contracts import self_ as c
from mika.faculties.self import SelfParams
from mika.faculties.self.experiments import Experiment, compared
from mika.faculties.self.writings import drawing, evidence
from mika.kernel.clock import HOUR
from mika.kernel.events import Content
from tests.unit.test_aspirations import SKETCH, advance, idea
from tests.unit.test_inner_story import tell
from tests.unit.test_personal_experiments import FIRST, NEXT, REVIEW, SECOND, apply, run, start
from tests.unit.test_personal_readings import PLAN, RESULT, ready

REORDERED = "Le beurre fait une île sur la mie, la croûte craque."
REVISE = dict(reprendre=1, b=REORDERED)
CHANGE = "Je découvre que la dernière image me reste, même sans verbe nouveau."
DECISION = "Je garde la fin sonore, moins douce que je ne l’imaginais."
READ = dict(extrait_a="craque, le beurre", extrait_b="mie, la croûte", impression=CHANGE, bilan=DECISION, garder="b")


@pytest.mark.parametrize("a, b", [("·  ·  ·  ◌", "◔  ◑  ◕  ◌"), ("·  ·   ·    ·", "·    ·   ·  ·")])
async def test_a_single_line_can_show_a_change_of_shape_or_spacing(a, b):
    frame, db, state = await start()
    frame.now = frame.works[0].due
    _, (d,) = await run(Experiment(), frame, db, state, pair=dict(a=a, b=b),
                        review=REVIEW | dict(extrait_a=a, extrait_b=b))
    assert d.passages == ((0, len(a)), (0, len(b)))


def test_a_line_of_a_map_can_be_evidence_but_a_separator_or_a_repeated_mark_cannot():
    for text in ("?!", "...", "───", "· · · ·", "—"):
        assert not drawing(text)
    left, right = "□\n   | ───── |\n♧", "□\n   |     ──|───\n♧"
    a, b = evidence(left, right, "   | — |", "   |     ──|—")
    assert left[slice(*a)] == "| ───── |" and right[slice(*b)] == "|     ──|───"
    assert not evidence(left, right, "|", "──|—")
    assert not evidence("◔ ◑ ◔ ◑", "◑ ◕", "◔ ◑", "◑ ◕")


async def written(*, books=False, keep="a"):
    frame, db, state = await (ready() if books else start())
    frame.now = frame.works[0].due
    _, (d,) = await run(Experiment(), frame, db, state, review=REVIEW | dict(garder=keep, suite=NEXT))
    updated = apply(state, db, frame, d, seq=16)
    a, = frame.works = updated.inner.aspirations
    frame.now = a.due
    return frame, db, updated


@pytest.mark.parametrize("keep", ["a", "b", "aucune", ""])
async def test_reorder_the_same_words_and_choose_either_version_or_neither(keep):
    frame, db, state = await written()
    calls, (d,) = await run(Experiment(), frame, db, state, pair=REVISE, review=READ | dict(garder=keep), seq=17)
    choice, reading = [req.messages[0].content for req in calls]
    assert choice.count(FIRST) == choice.count(SECOND) == 1
    assert "n° 1 (A)" in choice and "n° 2 (B)" in choice
    # Le schéma strict des appels ne permet pas de décrire un champ à côté d’un $ref.
    field = calls[1].tools[0].schema["properties"]["garder"]
    assert field["description"] and set(field["enum"]) == {"", "a", "b", "aucune"}
    assert FIRST in reading and REORDERED in reading and SECOND not in reading
    assert not d.first and d.original_ref == "16.first" and FIRST not in d.model_dump_json()
    assert FIRST[slice(*d.passages[0])] == READ["extrait_a"]
    assert REORDERED[slice(*d.passages[1])] == READ["extrait_b"]
    updated = apply(state, db, frame, d, seq=18)
    a, = frame.works = updated.inner.aspirations
    assert a.attempts == 2 and a.comparison.version == 2
    assert a.comparison.first == a.experiences[0].first
    assert a.private_refs().count(d.original_ref) == 1
    assert db.texts[d.original_ref] == FIRST
    assert a.kept == {"a": c.Writing("16.first"), "b": c.Writing("18.second", 2),
                      "aucune": None, "": c.Writing("16.first")}[keep]
    frame.now += HOUR
    _, story = await tell(frame, db, updated, 19)
    assert CHANGE in story and DECISION in story and "version 2" in story
    assert not any(t in story for t in (FIRST, SECOND, REORDERED))


async def test_only_the_chosen_work_crosses_a_new_lived_day_and_can_branch():
    frame, db, state = await written()
    _, (d,) = await run(Experiment(), frame, db, state, pair=REVISE, review=READ, seq=17)
    state = apply(state, db, frame, d, seq=18)
    advance(frame, db, 19, days=21)
    state, _ = await tell(frame, db, state, 20, aspiration=idea(19, 14, question=NEXT, partage=REORDERED,
                              appui="Cette autre odeur du soir me donne une fin à essayer."))
    a, = frame.works = state.inner.aspirations
    assert a.id == 20 and not a.opening and a.kept == c.Writing("18.second", 2)
    assert a.writings == (a.kept, c.Writing(a.sketch))
    frame.now = a.due
    new = REORDERED + " Un parfum de thym."
    calls, (d,) = await run(Experiment(), frame, db, state, pair=dict(reprendre=1, b=new), seq=21,
                            review=READ | dict(extrait_a="croûte craque.", extrait_b="parfum de thym"))
    choice, reading = [req.messages[0].content for req in calls]
    assert REORDERED in choice and SKETCH in choice and FIRST not in choice and SECOND not in choice
    assert new in reading and SKETCH not in reading and d.original_ref == "18.second"
    result, = apply(state, db, frame, d, seq=22).inner.aspirations
    assert result.kept == c.Writing("22.second", 3)
    assert result.comparison.writings == (a.kept, result.kept)


async def test_a_kept_text_survives_the_window_and_can_be_released():
    frame, db, state = await written()
    frame.env = NS(params_of=lambda *_: SelfParams(experiment_budget=5))
    for i in range(4):
        seq = 17 + 2 * i
        pair = dict(a=f"Petit matin {i}.", b=f"Grande nuit {i}.")
        review = dict(extrait_a="Petit", extrait_b="Grande", bilan=DECISION, impression="", suite=NEXT,
                      garder="aucune" if i == 3 else "")
        calls, (d,) = await run(Experiment(), frame, db, state, pair=pair, review=review, seq=seq)
        state = apply(state, db, frame, d, seq=seq + 1)
        a, = frame.works = state.inner.aspirations
        frame.now = a.due
        if i == 2:
            assert len(a.experiences) == 3 and "16.first" in a.private_refs() and "16.second" not in a.private_refs()
        if i == 3:
            assert FIRST in calls[0].messages[0].content and SECOND not in calls[0].messages[0].content
            assert not a.kept and "16.first" not in a.private_refs()


@pytest.mark.parametrize("pair,review", [
    (dict(reprendre=3), {}), (dict(reprendre=True), {}), (dict(a=FIRST), {}), (dict(b=FIRST.upper()), {}),
    (dict(b=SECOND), {}), (dict(b=""), {}), ({}, dict(extrait_a="la croûte")), ({}, dict(extrait_b="absent")),
    ({}, dict(impression="Je revois la jonction " + READ["extrait_b"])),
    ({}, dict(garder="c")), ({}, dict(abandonner=True)), ({}, dict(bilan=FIRST)), ({}, dict(suite=SECOND)),
])
async def test_no_fallback_to_a_new_pair_on_invalid_revision_or_review(pair, review):
    frame, db, state = await written()
    calls, events = await run(Experiment(), frame, db, state, pair=REVISE | pair, review=READ | review, seq=17)
    assert len(calls) == (1 if pair else 2) and not events
    assert Experiment().next_due(frame.reserved, frame, None) is None


@pytest.mark.parametrize("turn", [1, 2])
async def test_source_withdrawn_during_either_call(turn):
    frame, db, state = await written()
    calls, events = await run(Experiment(), frame, db, state, pair=REVISE, review=READ, withdraw=turn, seq=17)
    assert len(calls) == turn and not events


async def test_replay_rejects_another_threads_ref_a_second_original_or_an_undocumented_revision():
    frame, db, state = await written()
    _, (d,) = await run(Experiment(), frame, db, state, pair=REVISE, review=READ, seq=17)
    for change in (dict(original_ref="8.first"), dict(original_ref="16.question"), dict(first=Content(ref="18.first")),
                   dict(original_ref=""), dict(assessment=None)):
        event = NS(data=d.model_copy(update=dict(second=Content(ref="18.second"), finding=Content(ref="18.finding"),
                   assessment=Content(ref="18.assessment")) | change), seq=18, at=frame.now)
        assert compared(frame.reserved, event, None) == frame.reserved


@pytest.mark.parametrize("change", [{}, dict(reprendre=1), dict(attente=FIRST)])
async def test_reading_does_not_inherit_the_drafts_or_release_the_kept_piece(change):
    frame, db, state = await written(books=True)
    calls, events = await run(Experiment(), frame, db, state, pair=PLAN | change, review=RESULT, seq=17)
    assert FIRST in calls[0].messages[0].content
    if change:
        assert len(calls) == 1 and not events
    else:
        assert FIRST not in calls[1].messages[0].content
        result, = apply(state, db, frame, events[0], seq=18).inner.aspirations
        assert result.kept == c.Writing("16.first") and isinstance(result.comparison, c.Study)


def test_an_excerpt_must_pinpoint_a_single_change_including_when_shortening_a_text():
    assert not evidence("ici ici", "ailleurs", "ici", "ailleurs")
    assert not evidence(FIRST, FIRST + " Fin.", "le beurre", "Fin")
    assert evidence(FIRST, FIRST + " Fin.", "mie.", "Fin")[0] == (len(FIRST) - 4, len(FIRST))
    assert evidence(FIRST, "Début. " + FIRST, "La croûte", "Début")[0] == (0, 9)


def test_identical_excerpts_prove_a_reordering_only_if_their_order_really_changed():
    one, two = "Le seuil est gris.", "Le mur est blanc."
    x, y = f"{one} Puis {two}", f"{two} Puis {one}"
    assert evidence(x, y, one, two) == ((0, len(one)), (0, len(two)))
    assert evidence(x, y, two, one) == ((x.index(two), len(x)), (y.index(one), len(y)))
    assert not evidence(x, y, one, one)
    assert not evidence(x, y + " " + one, one, two)
    assert not evidence(x, f"{one} Après {two}", one, two)
    assert not evidence(x, y, "Le seuil est", "est gris.")


@pytest.mark.parametrize("when,started", [(1, 0), (2, 0), (3, 1), (4, 2)])
async def test_a_missing_original_blocks_choice_drafting_review_or_commit(when, started):
    frame, db, state = await written()
    content, reads = db.content, 0

    def forget(refs):
        nonlocal reads
        if "16.first" in refs:
            reads += 1
            if reads == when:
                db.texts.pop("16.first")
        return content(refs)

    db.content = forget
    calls, events = await run(Experiment(), frame, db, state, pair=REVISE, review=READ, seq=17)
    assert len(calls) == started and not events


def test_a_dotted_path_has_a_shape_even_when_it_uses_one_symbol():
    path = "· · ·\n      ·       ·\n     ·         ·"
    left = "chemin\n        " + path
    right = "chemin\n    ANCIEN\n    MOULIN"
    spans = evidence(left, right, path, "ANCIEN\n    MOULIN")
    assert spans and left[slice(*spans[0])] == path
    assert not evidence(left, right, "·", "MOULIN")
