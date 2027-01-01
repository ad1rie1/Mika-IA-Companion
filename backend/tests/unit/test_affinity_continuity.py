"""Des bilans sortis du récit à la révision ciblée d’une affinité (ADR 0458)."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mika.contracts import self_ as c
from mika.faculties.self import SelfParams, activities
from mika.faculties.self import autobiography as auto
from mika.faculties.self.inner import affinity_text
from mika.faculties.self.inspect_evolution import _affinity
from mika.kernel.clock import DAY
from mika.kernel.events import Content
from tests.unit.test_creative_affinity import HINT, NOTE
from tests.unit.test_personal_experiments import INES, response
from tests.unit.test_work_memory import pair_of_trials

OTHER = "Je me demande si je recherche le contraste entre deux voix dans mes scènes."
REPORT = "J’aime entendre un timbre grave derrière le tic-tac."
NEW = "Je préfère juxtaposer les bruits denses et les pauses courtes."
CHANGE = "Je crois maintenant que c’est le rythme qui me touche."


def add(state, frame, db, seq, feeling):
    frame.now += 23 * DAY
    life = state.inner.life
    key = f"impression-{seq}"
    db.texts[key] = feeling
    item = replace(life.work[-1], id=seq, pieces=(f"pièce-{seq}",), observation="", finding=key, limitation="")
    updated = life.add(((seq, frame.now),), item)
    return replace(state, inner=replace(state.inner, life=updated))


async def look(state, frame, db, seq, proposal=None, revision=None, portrait=None):
    sent, requests = [], []

    async def call(req):
        requests.append(req)
        assert req.tools[0].name == auto.TOOL
        assert all(t not in req.messages[0].content for t in (HINT, OTHER, CHANGE))
        return response(auto.TOOL, dict(parcours=portrait, affinite=proposal))

    async def ask(req):
        assert req.tools[0].name == "revise_affinity"
        requests.append(req)
        return response("revise_affinity", revision) if revision else None

    async def refresh():
        return frame

    async def emit(draft, *, guard):
        assert c.WORK_HISTORY in guard.reads and guard.predicate(frame)
        refs = {}
        for k in ("past", "present", "affinity", "style", "wish"):
            if text := getattr(draft.data, k):
                db.texts[key := f"{seq}.{k}"] = text.text
                refs[k] = Content(ref=key)
        sent.append(NS(data=draft.data.model_copy(update=refs), seq=seq, at=frame.now))

    await auto.LookBack().run(NS(state=state, frame=frame, ports={"store": db}, llm=NS(call=call),
                                 run_id=f"lecture-{seq}", emit=emit, ask=ask, refresh=refresh))
    event, = sent
    updated = auto._looked_back(state, event, NS(params=SelfParams()))
    assert updated == auto._looked_back(updated, event, NS(params=SelfParams()))
    return updated, event, requests


async def two():
    frame, db, state = await pair_of_trials()
    state, _, _ = await look(state, frame, db, 20, NOTE)
    first, = state.inner.life.affinities
    state = add(state, frame, db, 21, REPORT)
    state = add(state, frame, db, 22, NEW)
    proposal = dict(avant=dict(passage=4, extrait="un timbre grave"),
                    maintenant=dict(passage=5, extrait="les bruits denses"), nuance=OTHER)
    state, ev, calls = await look(state, frame, db, 23, proposal, dict(choix="distincte", ancienne=0, preuve=None))
    assert len(calls) == 2 and HINT in calls[1].messages[0].content and ev.data.retired == 0
    second, kept = state.inner.life.affinities
    assert kept == first and second.sources == (21, 22)
    return frame, db, state


@pytest.mark.parametrize("number", [0, 1, 2, 3])
async def test_two_independent_intuitions_and_only_the_selected_one_is_consulted(number):
    frame, db, state = await two()
    life = state.inner.life
    second, first = life.affinities
    cards = _affinity(state, frame, NS(store=db), INES)
    assert [dict(card.pairs)["intuition"] for card in cards] == [OTHER, HINT]
    db.texts["question"] = "Comment représenter un souvenir ?"
    a = replace(state.inner.aspirations[0], attempt=25, question="question")
    assert a and first.fits(a) and second.fits(a)

    option = activities.prepare(a, state.inner, db, frame)
    text = "\n".join(activities.menu([option], frame))
    assert HINT in text and OTHER in text
    quote = "deux voix" if number == 1 else "un détail" if number else ""
    choice = activities.Choice(piste=1, extrait=db.texts[a.ref], affinite=number, extrait_affinite=quote, minutes=1)
    assert choice.valid([option]) == (number <= 2)
    if number not in (1, 2):
        return
    selected, text = option.hints[choice.affinite - 1]
    assert selected == life.affinities[number - 1] and text == (OTHER, HINT)[number - 1]
    marked = life.mark_affinity_seen(a, selected.revision, 26)
    assert [n.revision for n in marked.affinities if n.consulted] == [selected.revision]
    assert marked.mark_affinity_seen(a, selected.revision, 27) == marked
    assert life.without({16}).affinities == (second,)
    assert not life.without({13}).affinities


@pytest.mark.parametrize("decision", ["retirer", "remplacer", "maintenir", "absent", "inventé", "ancien"])
async def test_only_a_supported_revision_can_replace_or_retire_its_target(decision):
    frame, db, state = await two()
    second, first = state.inner.life.affinities
    state = add(state, frame, db, 24, "Je regrette les silences et j'aimerais un flux continu.")
    proof = dict(passage=6, extrait="regrette les silences")
    proposal = None
    if decision in ("maintenir", "remplacer"):
        proposal = dict(avant=NOTE["avant"], maintenant=proof, nuance=CHANGE)
    change = dict(choix=decision, ancienne=2, preuve=proof)
    if decision == "inventé":
        change.update(choix="retirer", preuve=dict(passage=6, extrait="Une citation inventée"))
    if decision == "ancien":
        change.update(choix="retirer", preuve=NOTE["maintenant"])
    updated, event, _ = await look(state, frame, db, 25, proposal, None if decision == "absent" else change)
    notes = updated.inner.life.affinities
    if decision == "retirer":
        assert notes == (second,) and event.data.counterexample == 24
    elif decision == "remplacer":
        revised, kept = notes
        assert kept == second and revised.revision == 25 and db.texts[revised.ref] == CHANGE
    else:
        assert notes == (second, first)
    if decision == "absent":
        # Même abstention dans un journal enregistré avant 0458.
        legacy = replace(state, inner=replace(state.inner, life=replace(state.inner.life, affinities=(first,))))
        old = NS(seq=25, at=event.at, data=event.data.model_copy(update={"retired": None}))
        assert not auto._looked_back(legacy, old, NS(params=SelfParams())).inner.life.affinities


async def test_an_archived_assessment_can_support_the_portrait_and_an_affinity_without_moving_the_markers():
    frame, db, state = await pair_of_trials()
    life = state.inner.life
    older, current = life.work
    life = replace(life, archive=(older,), work=(current,), moments=tuple(m for m in life.moments if m[0] != older.id))
    state = replace(state, inner=replace(state.inner, life=life))
    view = dict(avant=NOTE["avant"] | dict(regard="Je guettais ce qui reste."),
                maintenant=NOTE["maintenant"] | dict(regard="Je m’attarde sur ce qui manque."))
    updated, event, _ = await look(state, frame, db, 20, NOTE, portrait=view)
    saved = updated.inner.life
    assert saved.moments == life.moments and saved.archive == life.archive
    assert event.data.archived == (16,) and dict(saved.view.citations).keys() == {16, 19}
    note, = saved.affinities
    assert affinity_text(updated.inner, INES, db, frame, note) == HINT
    assert not saved.without({13}).view and not saved.without({13}).archive
    db.texts.pop(older.finding)
    assert not affinity_text(updated.inner, INES, db, frame, note)
    assert not auto.extended(life, INES, db, frame)[0].reading((16, 16))
    assert older.id not in {x.id for x in auto.extended(life, INES, db, frame)[1]}


async def test_a_withdrawal_between_reading_and_revising_stops_the_second_call():
    frame, db, state = await two()
    state = add(state, frame, db, 24, "J’ai changé de préférence pendant cette comparaison.")
    calls = []

    async def call(req):
        calls.append(req.tools[0].name)
        return response(auto.TOOL, dict(parcours=None))

    async def refresh():
        frame.withdrawals += 1
        return frame

    async def forbidden(*args, **kwargs):
        pytest.fail("La source retirée ne doit plus alimenter aucun appel ni aucune écriture.")

    ctx = NS(state=state, frame=frame, ports={"store": db}, llm=NS(call=call),
             run_id="retrait", emit=forbidden, ask=forbidden, refresh=refresh)
    await auto.LookBack().run(ctx)
    assert calls == [auto.TOOL]
