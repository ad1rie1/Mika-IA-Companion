"""Ce que les moments à deux changent à l'envie de converser (ADR 0416)."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mika.app.composition import _feedback_guard, arbitration
from mika.contracts import agency as agency_c
from mika.contracts import attention as attention_c
from mika.contracts import goals as goals_c
from mika.contracts import memory as mc
from mika.contracts import needs as needs_c
from mika.contracts import rss as rss_c
from mika.contracts import runtime as rt
from mika.contracts import self_ as c
from mika.contracts import social as social_c
from mika.faculties.identity import IdentityParams
from mika.faculties.needs import NeedsParams
from mika.faculties.self import SelfState
from mika.faculties.self.inner import _forgot_someone, _sources_withdrawn
from mika.faculties.self.motivations import _active, _choice, _feelings, _inclination, _preferences
from mika.kernel.arbitration import Anyone, Candidate, Modulation, RowView, pool
from mika.kernel.clock import DAY, HOUR, MINUTE, US
from mika.kernel.episode import Outcome
from mika.kernel.events import Content, Origin
from mika.kernel.state import FrozenDict
from mika.ports.llm import LLMResponse, ToolCall
from mika.runtime.pipeline import EpisodeRequest
from mika.sim.clock import run_virtual
from mika.vocab.episodes import Kind, goal_target
from tests.fixtures.memory import event
from tests.fixtures.mika import at_paris, befriend, boot, build, connect
from tests.unit.test_inner_story import Experience, her_life, private, remember, tell
from tests.unit.test_self_story import ALICE, INES, P

FEELING = "J’aime notre complicité et j’hésite à interrompre un moment de calme."
OTHER = "Je me retiens de raconter trop vite ce que je découvre."


def wish(item, **fields):
    return dict(besoin="social", ressenti=FEELING, envie=0.8, retenue=0.2, jours=14, souvenirs=[item]) | fields


class Together(Experience):
    allowed = True
    waiting = 0
    matter = None
    active = ()
    trials = ()
    drive = needs_c.TalkDrive(0, 0, 9)

    def __init__(self):
        super().__init__()
        self.audience = replace(private(INES), owner=True, person=INES)
        self.episode = NS(kind=Kind.INITIATIVE, target=INES, attrs={"reason": needs_c.NEED_SOCIAL})

    def get(self, key):
        if key.name == "identity.speaks_as_owner":
            return self.allowed
        if key.name == "identity.disclosure":
            return NS(own_file=True, level=3, witness_level=3, untied_level=3)
        if key.name == "identity.identity":
            return NS(name=super().get(key).name, channel="web")
        if key.name == "attention.awaiting":
            return attention_c.AwaitingReading(key.arg, initiatives=self.waiting)
        if key.name == "needs.matter":
            return self.matter
        if key == needs_c.TALK_DRIVE:
            return self.drive
        if key.name == mc.TRIED.name:
            return self.trials
        if key == c.MOTIVATIONS_FOR(INES):
            return self.active
        return super().get(key)


async def test_only_new_firsthand_experience_can_change_her_mind():
    frame, db = Together(), her_life()
    remember(db, 13, "On a parlé toute la soirée.", INES)
    state, _ = await tell(frame, db, SelfState(), 14, motivation=wish(13))
    first, = state.inner.motivations
    assert first.motive.sources == (13,) and db.texts[first.ref] == FEELING
    assert first.remaining(frame.now) == 1
    frame.now += 7 * DAY
    state, prompt = await tell(frame, db, state, 15, motivation=wish(13, envie=0, retenue=0))
    assert FEELING not in prompt and state.inner.motivations == (first,) and first.remaining(frame.now) == 0.5
    frame.now += 2 * HOUR
    remember(db, 16, "Notre conversation est tombée au mauvais moment.", INES, at=frame.now - HOUR)
    for bad in ({"souvenirs": ids} for ids in ([999], [13], [16, 10], [16, 11], [16, 12], [True], [])):
        same, _ = await tell(frame, db, state, 17, motivation=wish(16, **bad))
        assert same.inner.motivations == (first,)
    for bad in ({"jours": 43}, {"jours": 0}, {"besoin": "inconnu"}, {"envie": True}, {"retenue": -0.1},
                {"envie": 1.1}, {"envie": "1"}, {"ressenti": "Inès me manque."}, {"ressenti": "   "}):
        same, _ = await tell(frame, db, state, 17, motivation=wish(16, **bad))
        assert same.inner.motivations == (first,) and same.inner.text_ref
    revised, prompt = await tell(frame, db, state, 18, motivation=wish(16, envie=0.3, retenue=0.9))
    assert FEELING in prompt and "#16" in prompt
    changed, = revised.inner.motivations
    assert changed.id == 18 and changed.motive.restraint > changed.motive.pull
    dropped, _ = await tell(frame, db, state, 19, motivation=wish(16, envie=0, retenue=0))
    assert dropped.inner.motivations == ()
    frame.now += 7 * DAY
    assert not _active(state, frame, INES) and _active(revised, frame, INES) == (changed,)
    assert not _active(revised, frame, ALICE)


async def test_only_a_new_reply_to_this_version_can_revisit_the_same_need_without_a_new_moment():
    frame, db = Together(), her_life()
    remember(db, 13, "On a parlé toute la soirée.", INES)
    prior, _ = await tell(frame, db, SelfState(), 14, motivation=wish(13, jours=42))
    frame.now += 20 * DAY
    frame.add(db, 13, 16, HOUR, "Elle aurait aimé du calme.")
    frame.feedback[0] = replace(frame.feedback[0], motivations_shown=(14,))
    revised, prompt = await tell(frame, db, prior, 17, motivation=wish(13, envie=0.1, retenue=0.9))
    assert FEELING in prompt and "avant de parler dans le souvenir #13" in prompt
    current, = revised.inner.motivations
    assert current.id == 17 and current.motive.restraint == 0.9
    wrong, _ = await tell(frame, db, prior, 18, motivation=wish(13, besoin="expression"))
    assert wrong.inner.motivations == prior.inner.motivations
    repeat, prompt = await tell(frame, db, revised, 19, motivation=wish(13))
    assert FEELING not in prompt and repeat.inner.motivations == (current,)
    frame.now += DAY
    frame.add(db, 13, 21, HOUR, "Un autre retour sur l’ancienne version.")
    frame.feedback[-1] = replace(frame.feedback[-1], motivations_shown=(14,))
    late, prompt = await tell(frame, db, revised, 22, motivation=wish(13))
    assert FEELING not in prompt and late.inner.motivations == (current,)


async def test_two_reactions_on_one_memory_only_label_the_intervention_that_saw_a_motivation():
    frame, db = Together(), her_life()
    remember(db, 13, "On a parlé toute la soirée.", INES)
    prior, _ = await tell(frame, db, SelfState(), 14, motivation=wish(13))
    frame.now += DAY
    frame.add(db, 13, 16, 2 * HOUR, "Le premier message a fait plaisir.")
    frame.feedback[0] = replace(frame.feedback[0], motivations_shown=(14,))
    frame.add(db, 13, 18, HOUR, "Le deuxième a interrompu son travail.")
    _, prompt = await tell(frame, db, prior, 19)
    link = "avant de parler dans le souvenir #13"
    assert prompt.count(link) == 1
    assert prompt.index("Le premier message") < prompt.index(link) < prompt.index("Le deuxième")


async def test_same_memory_does_not_vote_twice_through_an_experiment_and_a_motivation():
    frame, db = Together(), her_life()
    remember(db, 13, "On a parlé toute la soirée.", INES)
    remember(db, 15, "On a repris le lendemain.", INES)
    state, _ = await tell(frame, db, SelfState(), 16, motivation=wish(13, retenue=0))
    wish_ref, = state.inner.motivations
    trial = c.TrialRef(16, "test", ((13, 1), (15, 2)), (), wish_ref.lineage, wish_ref.about, shift=0.65)
    row = RowView(Kind.INITIATIVE, INES, 3, (social_c.CHAT,))
    frame.trials = (16,)

    def shift(*trials):
        return _inclination(replace(state, inner=replace(state.inner, trials=trials)), frame, row).shift

    assert shift(trial) == shift() == 0.8
    assert shift(replace(trial, shift=-0.65)) == pytest.approx(0.15)
    frame.trials = (17, 16)
    assert shift(replace(trial, id=17, shift=0), replace(trial, shift=-0.65)) == 0.8
    frame.waiting = 1
    assert shift(trial) == 0
    frame.waiting = 0
    frame.trials = ()
    assert shift(replace(trial, shift=-0.65)) == 0.8


async def test_old_motivation_is_reviewed_with_all_its_rights_or_left_alone():
    frame, db = Together(), her_life()
    remember(db, 13, "On a parlé toute la soirée.", INES)
    state, _ = await tell(frame, db, SelfState(), 14, motivation=wish(13, jours=42))
    first, = state.inner.motivations
    frame.now += 21 * DAY
    remember(db, 15, "On a repris la conversation.", INES, at=frame.now - HOUR)
    newer, prompt = await tell(frame, db, state, 16)
    assert 13 not in newer.inner.sources and FEELING in prompt
    assert 13 in newer.inner.lineage.sources and newer.inner.motivations == (first,)
    # Une chaîne de révisions très longue reste hors du prochain récit, sans en rogner les restrictions.
    history = (*first.lineage.sources, *range(100, 101 + P.narrative_max_souvenirs))
    long = replace(first, lineage=first.lineage.model_copy(update={"sources": history}))
    prior = replace(state, inner=replace(state.inner, motivations=(long,)))
    newer, prompt = await tell(frame, db, prior, 17)
    assert FEELING not in prompt and newer.inner.motivations == (long,)
    # La motivation est absente, mais le récit précédent tient lui aussi du souvenir 13.
    assert 13 in newer.inner.lineage.sources and 13 not in newer.inner.sources
    unread = replace(prior, inner=replace(prior.inner, stale=True))
    without, prompt = await tell(frame, db, unread, 17)
    assert FEELING not in prompt and 13 not in without.inner.lineage.sources
    other_owner = replace(state, inner=replace(state.inner, keeper=ALICE))
    newer, prompt = await tell(frame, db, other_owner, 18)
    assert FEELING not in prompt and not newer.inner.motivations
    frame.now += 22 * DAY
    remember(db, 19, "On a pris le temps de discuter.", INES, at=frame.now - HOUR)
    newer, prompt = await tell(frame, db, state, 20)
    assert FEELING not in prompt and not newer.inner.motivations


async def test_competing_motives_reach_the_same_free_choice_and_keep_their_own_lifetime_and_rights():
    frame, db = Together(), her_life()
    remember(db, 13, "On a ri ensemble.", INES)
    first, _ = await tell(frame, db, SelfState(), 14, motivation=wish(13))
    frame.now += 2 * DAY
    remember(db, 15, "J'ai partagé une idée trop tôt.", INES, at=frame.now - HOUR)
    second = wish(15, besoin="expression", ressenti=OTHER, envie=0.1, retenue=0.9, jours=28)
    state, _ = await tell(frame, db, first, 16, motivation=second)
    row = RowView(Kind.INITIATIVE, INES, 2, (needs_c.NEED_SOCIAL,))

    def shift(**kw):
        return _inclination(state, frame, replace(row, **kw)).shift

    both = (needs_c.NEED_SOCIAL, needs_c.NEED_EXPRESSION, social_c.PRESENT_PERSON)
    assert shift() == pytest.approx(0.6 * 12 / 14)
    assert shift(reasons=(social_c.CHAT,)) == shift(reasons=(social_c.RECONTACT,)) == shift()
    assert shift(reasons=(*both, rss_c.FOR_FRIEND)) == shift(reasons=both)
    discovery = dict(reasons=(goals_c.DISCOVERY,), subject=goal_target(700))
    frame.drive = needs_c.TalkDrive(0, 3, 9)
    assert shift(**discovery) == pytest.approx(-0.8)
    frame.episode.attrs.update(discovery)
    assert await _feelings(state, frame, {"store": db}) == ((16, state.inner.at, OTHER),)
    frame.drive = needs_c.TalkDrive(4, 3, 9)
    assert shift(**discovery) == shift(reasons=both)
    assert shift(reasons=(goals_c.DISCOVERY,), subject="moment:700") == 0
    assert shift(reasons=(goals_c.SHARE,), subject=goal_target(700)) == 0
    frame.waiting = 1
    assert shift(**discovery) == shift(reasons=(social_c.RECONTACT,)) == 0
    assert not await _feelings(state, frame, {"store": db})
    frame.waiting = 0
    frame.episode.attrs.pop("subject")
    assert shift(reasons=(needs_c.NEED_EXPRESSION,)) == pytest.approx(-0.8)
    assert shift(reasons=both) == pytest.approx(0.8 * 12 / 14 - 0.9)
    assert shift(evidence=0.1) == pytest.approx(shift() / 10)
    assert shift(target=ALICE) == shift(evidence=0) == shift(awaited=True) == shift(subject="moment:123") == 0
    for reason in agency_c.NOT_SPEAKING_UP | agency_c.INFORMS | agency_c.FOR_THEM:
        assert shift(reasons=(*both, reason)) == 0
    frame.episode.attrs["reasons"] = both

    async def shown():
        return await _feelings(state, frame, {"store": db})

    body = _choice(state, frame, {"motivations": await shown()})
    assert len(body.fragments) == 1 and OTHER in body.content and FEELING in body.content
    assert mc.age_words(first.inner.at, frame.now) in body.content
    assert set(body.provenance) == {"motivation:14", "motivation:16"}
    frame.active = _active(state, frame, INES)
    guard = _feedback_guard(frame, body.provenance)
    assert guard.predicate(frame) and _feedback_guard(frame, ()) is None
    frame.matter = needs_c.Matter(needs_c.MOMENT_MATTER, "moment", frame.now, (INES,))
    assert shift() == 0 and not await shown()
    frame.matter = None
    ref = state.inner.motivations[0].ref
    content = db.texts.pop(ref)
    assert not await shown()
    db.texts[ref] = content
    frame.allowed = False
    assert shift() == 0 and not await shown() and not guard.predicate(frame)
    frame.allowed, frame.waiting = True, 1
    assert shift() == 0 and not await shown()
    frame.waiting = 0
    frame.audience = replace(frame.audience, public=True)
    assert not await shown()
    frame.audience = replace(frame.audience, public=False)
    frame.episode.kind = Kind.REPLY
    assert not await shown()
    frame.episode.kind = Kind.INITIATIVE
    frame.now += 13 * DAY
    frame.active = _active(state, frame, INES)
    assert not guard.predicate(frame)
    assert shift() == 0 and await shown() == ((16, state.inner.at, OTHER),)
    assert not _forgot_someone(state, NS(data=NS(subject=INES)), None).inner.motivations
    assert not _sources_withdrawn(state, event(mc.RETRACTED.draft(item=13), 17), None).inner.motivations
    last = _sources_withdrawn(state, event(mc.RETRACTED.draft(item=15), 17), None)
    assert last.inner.motivations == first.inner.motivations


@pytest.mark.parametrize("retract", [True, False])
def test_real_initiative_replay_revocation_during_writing_and_erasure(tmp_path, retract):
    who = "user_1"
    ids, prompts = [], []
    armed, writing, release = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def respond(req):
        if req.role == "narrative" and req.tools and ids:
            data = dict(recit="Mon récit.", motivation=wish(ids[-1]))
            return LLMResponse("", tool_calls=(ToolCall("1", "record_story", data),))
        if req.role == "initiative":
            if not armed.is_set():
                return LLMResponse("[SILENCE]")
            prompts.append("\n".join(m.content for m in req.messages))
            writing.set()
            await release.wait()
        return LLMResponse("Un instant ensemble.")

    kernel, clock, _, _ = build(tmp_path, respond, start=at_paris(2026, 10, 6, 14, 0))

    async def scenario():
        await boot(kernel)
        mind = kernel.mind
        try:
            await kernel.set_params("identity", IdentityParams(owners=(who,)))
            await befriend(kernel, who, social_c.CLOSE)
            await connect(kernel, who, "Inès")
            for moment in ("Nous avons ri.", "Nous avons parlé du jardin.", "On a discuté du soleil.",
                           "Je lui ai décrit un rêve.", "On a inventé une histoire ensemble."):
                draft = mc.REMEMBERED.draft(text=Content.of(moment), sensitivity=2, importance=0.8,
                                            heard_by=(who,), about=(who,), told_by=(who,))
                result = await mind.append([draft], emitter="memory", correlation="vécu", origin=Origin.GENESIS)
                ids.append(result.seqs[0])
            await asyncio.sleep(10 * MINUTE / US)
            await kernel.set_params("needs", NeedsParams(social_floor=0.0, expression_floor=1.0))
            frame = mind.frame()
            desire, = frame.get(c.MOTIVATIONS_FOR(who))
            assert mind.store.content([desire.ref])[desire.ref] == FEELING
            assert all(FEELING not in e.data for e in mind.store.read())
            natural, = (r for r in kernel.arbiter.rows(frame, record=False)
                        if r.kind == Kind.INITIATIVE and r.target == who)
            assert needs_c.NEED_SOCIAL in {reason for _, reason, _ in natural.parts}
            assert dict(natural.shifts).get("self", 0) > 0
            mod = next(m for m in mind.registry.modulators if m.fn is _inclination)
            proposal = ("needs", Candidate(Kind.INITIATIVE, who, needs_c.NEED_SOCIAL, 3))

            def influence(view):
                return [(mod.owner, mod.fn(frame.state("self"), frame, view))]

            plain, = pool([proposal], arbitration(), lambda view: [])
            actual, = pool([proposal], arbitration(), influence)
            vetoed, = pool([proposal], arbitration(), lambda view: [*influence(view), ("agency", Modulation(veto="x"))])
            assert actual.hazard > plain.hazard > vetoed.hazard == 0
            armed.set()
            pending = kernel.lanes.submit(EpisodeRequest(kind=Kind.INITIATIVE, target=who, reason=needs_c.NEED_SOCIAL,
                                                         selected=natural))
            await asyncio.wait_for(writing.wait(), 30)
            assert prompts[-1].count(FEELING) == 1
            await mind.append([mc.RETRACTED.draft(item=ids[-1] if retract else 99999)], emitter="memory",
                              correlation="correction", origin=Origin.GENESIS)
            release.set()
            report = await pending
            if retract:
                assert report.outcome == Outcome.SUPERSEDED and report.utterance_seq is None
                assert not mind.frame().get(c.MOTIVATIONS_FOR(who))
            else:
                assert report.outcome == Outcome.DONE
                sent = mind.decode(mind.store.latest([rt.UTTERANCE.name], 1)[0])
                assert f"motivation:{desire.id}" in sent.data.provenance
            saved = mind.frame().state("self").inner
            await mind.rebuild(["self", "memory"])
            assert mind.frame().state("self").inner == saved
            await kernel.forget(who)
            assert not mind.store.content([desire.ref]).get(desire.ref)
            assert not mind.frame().get(c.MOTIVATIONS_FOR(who))
        finally:
            release.set()
            await kernel.stop()

    run_virtual(clock, scenario)


@pytest.mark.parametrize("pull,restraint", [(0.8, 0.1), (0.1, 0.8)])
async def test_experience_can_choose_the_subject_before_the_single_draw(pull, restraint):
    frame, db = Together(), her_life()
    remember(db, 13, "J'ai partagé quelque chose de ma lecture.", INES)
    state, _ = await tell(frame, db, SelfState(), 14,
                          motivation=wish(13, besoin="expression", envie=pull, retenue=restraint))
    frame.drive = needs_c.TalkDrive(1, 1, 9)
    frame.matter = needs_c.Matter(needs_c.TOLD_MATTER, "elle", frame.now, need=needs_c.SOCIAL)
    natural = {needs_c.NEED_SOCIAL, needs_c.NEED_EXPRESSION}
    reading = Candidate(Kind.INITIATIVE, INES, goals_c.DISCOVERY, 2.1, FrozenDict({"subject": goal_target(8)}),
                        includes_any=frozenset(natural), optional_subject=True, resources=frozenset({"book"}))
    company = Candidate(Kind.INITIATIVE, INES, social_c.PRESENT_PERSON, 0, resources=frozenset({"floor"}))
    offers = [("needs", Candidate(Kind.INITIATIVE, Anyone.ANY, r, 1)) for r in sorted(natural)]
    offers += [("goals", reading), ("social", company)]

    def choose(proposals, veto=False):
        def mod(view):
            return [("self", _inclination(state, frame, view)), ("agency", Modulation(veto="pause" if veto else None))]
        row, = pool(proposals, arbitration(), mod)
        return row

    row = choose(offers)
    assert row == choose(offers[::-1])
    assert row.shift == pytest.approx(pull - restraint)
    assert row.score == pytest.approx(row.evidence + row.shift - row.threshold)
    assert choose(offers, veto=True).hazard == 0
    if pull > restraint:
        assert row.args == reading.args and row.evidence == 2.1 and row.resources == {"book", "floor"}
    else:
        assert not row.args and row.evidence == 2 and row.resources == {"floor"}
    due = Candidate(Kind.INITIATIVE, INES, goals_c.REMIND, 0.1, FrozenDict({"subject": goal_target(7)}))
    protected = choose([*offers, ("goals", due)])
    assert protected.args == due.args and protected.shift == 0
    cx = NS(now=frame.now, facts=frame)
    assert dict(_preferences(state, cx, INES))[needs_c.EXPRESSION] == pytest.approx(pull - restraint)
    assert not _preferences(state, cx, ALICE)
    frame.allowed = False
    assert choose(offers).args == reading.args and not _preferences(state, cx, INES)
    frame.allowed = True
    frame.waiting = 1
    assert not _preferences(state, cx, INES)
    frame.waiting = 0
    frame.now += 15 * DAY
    cx.now = frame.now
    assert not _preferences(state, cx, INES) and choose(offers).args == reading.args


async def test_an_experiment_can_change_which_specific_subject_wins_before_the_draw():
    class Alternatives(Together):
        def get(self, key):
            if key.name == mc.TRIED.name:
                return (16,) if key.arg[2] == goal_target(8) else ()
            return super().get(key)

    frame, db = Alternatives(), her_life()
    remember(db, 13, "J'ai partagé quelque chose de ma lecture.", INES)
    remember(db, 15, "On en a reparlé.", INES)
    state, _ = await tell(frame, db, SelfState(), 16, motivation=wish(13))
    source, = state.inner.motivations
    trial = c.TrialRef(16, "test", ((13, 1), (15, 2)), (), source.lineage, source.about, shift=0.65)
    a = Candidate(Kind.INITIATIVE, INES, goals_c.DISCOVERY, 3.2, FrozenDict({"subject": goal_target(7)}))
    b = replace(a, args=FrozenDict({"subject": goal_target(8)}), evidence=3.0)

    def winner(shift):
        memory = replace(state, inner=replace(state.inner, trials=(replace(trial, shift=shift),), motivations=()))
        row, = pool([("goals", a), ("goals", b)], arbitration(),
                    lambda view: [("self", _inclination(memory, frame, view))])
        return row

    assert winner(-0.65).args == winner(0).args == a.args
    assert winner(0.65).args == b.args
    assert winner(0.65).score == pytest.approx(3.0 + 0.65 - 9)
    frame.allowed = False
    assert winner(0.65).args == a.args
