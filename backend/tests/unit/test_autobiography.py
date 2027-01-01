"""Une interprétation datée et révocable, toujours distincte du récit qui lui a fourni ses repères."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mika.contracts import memory as mc
from mika.contracts import runtime as rt
from mika.contracts import self_ as c
from mika.contracts import social as sc
from mika.faculties.identity import IdentityParams
from mika.faculties.self import SelfParams, SelfState
from mika.faculties.self import autobiography as a
from mika.faculties.self.inner import _forgot_someone, _sources_withdrawn, recovered_personal
from mika.faculties.self.inspect_evolution import _portrait
from mika.faculties.self.records import Life
from mika.kernel.clock import DAY
from mika.kernel.episode import Outcome
from mika.kernel.events import Content, Origin
from mika.ports.llm import LLMResponse, ToolCall
from mika.runtime.pipeline import EpisodeRequest
from mika.sim.clock import run_virtual
from mika.vocab.episodes import Kind
from tests.fixtures.memory import event
from tests.fixtures.mika import befriend, boot, build, connect
from tests.unit.test_inner_story import ALICE, INES, NOW, Experience, her_life, remember, tell, told

FIRST = "J'ai déchiré ma première aquarelle à cause d'une tache."
SECOND = "J'ai inventé un poisson en suivant le bord de la tache."
LAST = "J'ai proposé de dessiner ensemble en partant de taches."
PAST = "Je ne supportais pas qu'un accident reste visible."
PRESENT = "J'aime laisser de la place aux accidents."
INFLUENCE = "La surprise d'y voir une forme a pu compter."
WISH = "Je voudrais garder ce plaisir de l'imprévu."


def reading():
    return dict(avant=dict(passage=1, extrait="déchiré ma première aquarelle", regard=PAST),
                maintenant=dict(passage=3, extrait="proposé de dessiner ensemble", regard=PRESENT),
                influence=dict(passage=2, extrait="inventé un poisson", regard=INFLUENCE), a_garder=WISH)


def answer(view):
    return LLMResponse("", tool_calls=(ToolCall("1", a.TOOL, {"parcours": view}),))


def test_two_periods_need_distinct_evidence_and_an_influence_needs_its_own():
    db = her_life()
    for seq, text in enumerate((FIRST, SECOND, LAST), 20):
        remember(db, seq, text, INES, at=NOW - (22 - seq) * 30 * DAY)
    seen = recovered_personal({20, 21, 22}, (), INES, db)
    data = reading()

    def check(items=seen, through=21, **kw):
        return a.interpret(a.View.model_validate({**data, **kw}), items, through, 14 * DAY, ["Inès"])

    assert len(check()) == 3
    assert len(check(influence=None, a_garder=None)) == 2
    assert not check(through=22)
    assert not check(avant={**data["avant"], "passage": 2})
    assert not check(maintenant={**data["maintenant"], "passage": 4})
    assert not check(influence={**data["influence"], "extrait": "dessiner ensemble"})
    assert not check(influence=data["avant"])
    assert not check(a_garder="Inès apprécie mon travail.")
    assert not check(a_garder=LAST)
    assert not check(a_garder="[EMOTION:happy:0.6]")
    assert not check([replace(seen[0], born_at=NOW - DAY), *seen[1:]], influence=None)
    assert not check([replace(k, sources=(8, 9)) for k in seen])


async def _life():
    state, frame, db = SelfState(), Experience(), her_life()
    for i, words in enumerate((FIRST, SECOND, LAST)):
        frame.now = NOW + i * 31 * DAY
        remember(db, 20 + i, words, INES, at=frame.now - 1)
        state, _ = await tell(frame, db, state, 40 + i)
    return state, frame, db


async def _read(state, frame, db, response, seq=70):
    sent = []

    async def emit(draft, guard):
        assert mc.WITHDRAWAL_SEQ in guard.reads and c.LIFE_MOMENTS in guard.reads
        assert guard.predicate(frame)
        sent.append(draft.data)

    async def respond(req):
        assert FIRST in req.messages[0].content and LAST in req.messages[0].content
        assert all(t not in repr(req) for t in (PAST, PRESENT, "CANARI", "Mon récit.", "marionnette"))
        return response

    await a.LookBack().run(NS(state=state, frame=frame, ports={"store": db}, llm=NS(call=respond),
                              run_id="life", emit=emit))
    if not sent:
        return state
    data, = sent
    refs = {}
    for key in ("past", "present", "influence", "wish"):
        if value := getattr(data, key):
            db.texts[ref := f"{seq}.{key}"] = value.text
            refs[key] = Content(ref=ref)
    return a._looked_back(state, NS(data=data.model_copy(update=refs), seq=seq, at=frame.now), None)


async def test_old_sources_survive_the_story_window_but_not_correction_or_forgetting():
    state, frame, db = await _life()
    assert 20 not in state.inner.sources
    kept = await _read(state, frame, db, answer(reading()))
    life = kept.inner.life
    assert a.words(life.view, db) == (PAST, PRESENT, INFLUENCE, WISH)
    assert a.LookBack().next_due(kept, frame, None) is None
    for change in (mc.RETRACTED.draft(item=20), mc.ATTESTED.draft(item=20, told_by=(INES,), secret=True)):
        altered = _sources_withdrawn(kept, event(change, 81), None)
        assert not altered.inner.life.view and 20 not in dict(altered.inner.life.moments)
    gone = _forgot_someone(kept, NS(data=NS(subject=INES)), None)
    assert gone.inner.life == Life()
    for i in range(100):
        life = life.add(((100 + i, frame.now + (i + 1) * DAY),))
    assert len(life.moments) == 12 and {20, 21, 22, 199} <= dict(life.moments).keys()
    assert not life.without({21}).view


async def test_no_secondhand_sources_other_owner_or_professional_context():
    frame, db = Experience(), her_life()
    remember(db, 20, FIRST, INES, at=NOW - 30 * DAY, importance=0.99)
    remember(db, 21, SECOND, INES, gist=Content.of("Le dessin qu'on m'a raconté"))
    remember(db, 22, LAST, INES)
    remember(db, 23, "Un secret.", INES, secret=True)
    state, _ = await tell(frame, db, SelfState(), 50)
    assert set(dict(state.inner.life.moments)) == {20, 22}
    assert a.LookBack().next_due(state, frame, None) == frame.now
    frame.owners = (ALICE,)
    assert a.LookBack().next_due(state, frame, None) is None
    remember(db, 51, FIRST, ALICE)
    changed, _ = await tell(frame, db, state, 52)
    assert set(dict(changed.inner.life.moments)) == {51}

    state, frame, db = await _life()
    kept = await _read(state, frame, db, answer({**reading(), "influence": None}))
    view = kept.inner.life.view
    assert len(view.citations) == 2 and 21 in view.lineage.sources
    assert not _sources_withdrawn(kept, event(mc.RETRACTED.draft(item=21), 81), None).inner.life.view
    frame.episode.target = INES
    frame.audience = replace(frame.audience, owner=True, person=INES, persons=(INES,), level=2)
    for attrs in ({"mode": "pro"}, {"room": "salon"}, {"strand": "projet"}):
        frame.episode.attrs = attrs
        assert not await a._personal(kept, frame, {"store": db})
    frame.episode.attrs = {}
    frame.audience = replace(frame.audience, public=True)
    assert not await a._personal(kept, frame, {"store": db})
    del db.texts[view.wish]
    assert a.words(view, db) is None


async def test_it_can_reconsider_without_seeing_the_old_conclusion_or_rereading_all_the_time():
    state, frame, db = await _life()
    kept = await _read(state, frame, db, answer(reading()))
    frame.now += DAY
    remember(db, 80, "Cette fois, j'ai voulu respecter chaque trait du dessin.", INES, at=frame.now - 1)
    updated, _ = await tell(frame, db, kept, 81)
    assert a.LookBack().next_due(updated, frame, None) > frame.now
    frame.now += 20 * DAY
    assert await _read(updated, frame, db, LLMResponse("Je pense que…")) == updated
    assert await _read(updated, frame, db, replace(answer(None), truncated_tool_call=True)) == updated
    abstained = await _read(updated, frame, db, answer(None), 82)
    assert not abstained.inner.life.view and a.LookBack().next_due(abstained, frame, None) is None
    assert not (await _read(updated, frame, db, answer(reading()), 82)).inner.life.view
    db.put(mc.RETRACTED.draft(item=20), 83, frame.now)
    assert await _read(updated, frame, db, answer(reading()), 84) == updated


@pytest.mark.parametrize("kind,withdraw", [(Kind.REPLY, False), (Kind.INITIATIVE, True)])
def test_from_the_story_to_a_private_conversation_and_back_through_replay(tmp_path, kind, withdraw):
    writing, release = asyncio.Event(), asyncio.Event()
    calls, prompts = [], []
    armed = asyncio.Event()

    async def respond(req):
        if req.tools and req.tools[0].name == a.TOOL:
            calls.append(req)
            return answer(reading())
        if req.role == "narrative" and req.tools:
            return told("Je m'attache à ce que je fais.")
        if req.role == kind.value.lower():
            prompt = "\n".join(m.content for m in req.messages)
            prompts.append(prompt)
            if PRESENT in prompt and armed.is_set():
                assert prompt.count(PRESENT) == 1 and WISH in prompt
                writing.set()
                await release.wait()
        return LLMResponse("Je pensais à toi.")

    kernel, clock, _, _ = build(tmp_path, respond)

    async def scenario():
        await boot(kernel)
        mind = kernel.mind
        try:
            await kernel.set_params("identity", IdentityParams(owners=(INES,)))
            await kernel.set_params("self", SelfParams(narrative_min_souvenirs=1))
            for person, name in [(INES, "Inès"), (ALICE, "Alice")]:
                await befriend(kernel, person, sc.CLOSE)
                await connect(kernel, person, name)
            for i, text in enumerate((FIRST, SECOND, LAST)):
                if i:
                    clock.advance_to(clock.now() + 10 * DAY)
                await mind.append([mc.REMEMBERED.draft(text=Content.of(text, level=2), heard_by=(INES,), about=(INES,),
                                   told_by=(INES,), sensitivity=2, importance=0.95, lived=True)],
                                  emitter="memory", correlation="life", origin=Origin.GENESIS)
                await asyncio.sleep(90)
            view = mind.frame().get(c.SELF_VIEW(INES))
            assert view and len(calls) == 1 and not mind.frame().get(c.SELF_VIEW(ALICE))
            assert a.words(view, mind.store) == (PAST, PRESENT, INFLUENCE, WISH)
            points = []
            card, = _portrait(mind.frame(), NS(store=mind.store), points, INES)
            assert dict(card.pairs)["souhait"] == WISH and points[0].before == PAST
            assert FIRST not in repr(card)
            assert all(PRESENT not in e.data for e in mind.store.read())
            await mind.rebuild(["self"])
            assert mind.frame().get(c.SELF_VIEW(INES)) == view
            before = len(prompts)
            await kernel.lanes.submit(EpisodeRequest(kind=kind, target=ALICE, reason="need_social"))
            assert len(prompts) == before + 1 and PRESENT not in prompts[-1]
            armed.set()
            pending = kernel.lanes.submit(EpisodeRequest(kind=kind, target=INES, reason="need_social"))
            await asyncio.wait_for(writing.wait(), 30)
            if withdraw:
                await mind.append([mc.RETRACTED.draft(item=view.citations[0][0])], emitter="memory",
                                  correlation="correction", origin=Origin.GENESIS)
                assert not mind.frame().get(c.SELF_VIEW(INES))
                assert not _portrait(mind.frame(), NS(store=mind.store), [], INES)
            release.set()
            result = await pending
            if withdraw:
                assert result.outcome == Outcome.SUPERSEDED and result.utterance_seq is None
            else:
                assert result.outcome == Outcome.DONE
                sent = mind.decode(mind.store.latest([rt.UTTERANCE.name], 1)[0])
                assert mc.provenance_of(view.revision, c.VIEW_PROVENANCE) in sent.data.provenance
            await kernel.forget(INES)
            await mind.rebuild(["self", "memory"])
            assert not mind.frame().get(c.SELF_VIEW(INES))
            assert not mind.store.content([view.past]).get(view.past)
        finally:
            release.set()
            await kernel.stop()

    run_virtual(clock, scenario)
