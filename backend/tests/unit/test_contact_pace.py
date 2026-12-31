"""L'effet d'une demande de rythme reste attaché à la personne et à sa réaction vérifiée."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace as NS

import pytest

from mika.app.composition import _initiative_sources
from mika.contracts import agency as agency_c
from mika.contracts import goals as goals_c
from mika.contracts import identity as identity_c
from mika.contracts import memory as c
from mika.contracts import needs as needs_c
from mika.contracts import runtime as rt
from mika.contracts import social as social_c
from mika.faculties.memory import faculty, recall
from mika.faculties.memory.extraction import XRetour
from mika.faculties.memory.faculty import MemoryState
from mika.faculties.self import SelfState
from mika.faculties.self.motivations import _balance, _inclination
from mika.kernel.arbitration import Modulation, RowView
from mika.kernel.clock import DAY, HOUR, MINUTE
from mika.kernel.events import Content, Origin, VoiceProvenance
from mika.kernel.frame import Audience, EpisodeRef
from mika.kernel.state import FrozenDict
from mika.sim.clock import run_virtual
from mika.vocab.episodes import Kind
from tests.fixtures.memory import Script, chat, event, seq_of
from tests.fixtures.mika import befriend, boot, build, connect

ALICE, BOB = "user_2", "user_3"
SOCIAL = needs_c.NEED_SOCIAL
ASK = "Tes dessins me plaisent, mais écris-moi moins souvent cette semaine."
OPEN = "Je viens de finir mon dessin du phare."
LESSON = "Mon dessin lui avait plu, mais la fréquence de mes messages lui avait pesé."
PACE = dict(variation=-0.7, heures=168, citation="écris-moi moins souvent cette semaine")


@pytest.mark.parametrize("change", [{"heures": -2}, {"heures": 0}, {"heures": 9999}, {"variation": 1.1},
                                     {"variation": True}, {"pause": "oui"}, {"citation": ""}])
def test_an_invalid_pace_leaves_the_original_feedback_intact(change):
    note = XRetour(action=1, reaction=2, extrait=ASK, piste=LESSON, rythme=PACE | change)
    assert note.rythme is None and note.piste == LESSON


def note(state, reaction, at, shift, *, person=ALICE, pause=False, duration=DAY, seq=None):
    exchange = (reaction - 1, reaction)
    draft = c.REMEMBERED.draft(text=Content(ref="mem"), lesson=Content(ref="lesson"), exchange=exchange,
                               about=(person,), told_by=(person,), heard_by=(person,), lived=True, sources=exchange,
                               reaction_at=at, scopes=faculty.initiative_scopes([SOCIAL], None),
                               pace=c.Pace(shift=shift, duration_us=duration, pause=pause))
    return faculty._feedback(state, event(draft, seq or reaction + 1, at + MINUTE), None)


class Visit:
    def __init__(self, state, now):
        self.state, self.now, self.facts = state, now, self
        self.open = True
        self.episode = NS(kind=Kind.INITIATIVE, target=ALICE, attrs={"reason": SOCIAL})
        self.audience = Audience(person=ALICE, private_ok=True, public=False)

    def get(self, key):
        if key.name == identity_c.PERSON.name:
            return key.arg
        if key.name == identity_c.IDENTITY.name:
            return NS(channel="web")
        if key.name == identity_c.DISCLOSURE.name:
            return NS(own_file=self.open, level=2)
        if key.name == c.PACE_FOR.name:
            return faculty._pace(self.state, self, key.arg)
        raise AssertionError(key)

    def choice(self, who=ALICE, reason=SOCIAL, subject=None, **kw):
        view = RowView(Kind.INITIATIVE, who, 3.0, (reason,), subject=subject, **kw)
        return _inclination(SelfState(), self, view)


def test_pace_applies_across_topics_without_leaking_or_affecting_the_subject():
    state = note(MemoryState(), 4, DAY, -0.8)
    visit = Visit(note(state, 6, DAY, 0.6, person=BOB), DAY + 12 * HOUR)
    assert visit.choice() == Modulation(shift=-0.4)
    assert visit.choice(reason=goals_c.DISCOVERY, subject="goal:8") == visit.choice()
    assert visit.choice(BOB) == Modulation(shift=0.3)
    assert visit.choice("user_4") == visit.choice(awaited=True) == Modulation()
    assert _balance((), visit.now, -0.4, -0.4) == -0.4
    visit.open = False
    assert visit.choice() == Modulation()
    visit.open = True
    visit.now = 2 * DAY
    assert visit.choice() == Modulation()


def test_pause_expires_without_extending_the_earlier_request_or_silencing_obligations():
    state = note(MemoryState(), 3, DAY, 0.8)
    visit = Visit(state, DAY + HOUR)
    before = _initiative_sources(visit, ())
    visit.state = note(visit.state, 6, DAY + HOUR, 0.5, person=BOB)
    assert before.predicate(visit)
    visit.state = note(visit.state, 9, DAY + HOUR, -1, pause=True, duration=HOUR)
    assert not before.predicate(visit)
    assert not _initiative_sources(visit, ()).predicate(visit)
    assert visit.choice().veto == visit.choice(reason=goals_c.DISCOVERY, subject="goal:9").veto == agency_c.QUIET_REQUESTED
    visit.episode.attrs["reason"] = social_c.GREETING
    assert visit.choice(reason=social_c.GREETING).veto == agency_c.QUIET_REQUESTED
    assert not _initiative_sources(visit, ()).predicate(visit)
    visit.episode.attrs["reason"] = SOCIAL
    for reason in agency_c.OWED | agency_c.INFORMS:
        assert visit.choice(reason=reason) == Modulation()
    visit.now += HOUR
    assert visit.choice().shift == pytest.approx(0.8 * 22 / 24)
    visit.now = 2 * DAY
    assert visit.choice() == Modulation()


def test_a_late_extraction_or_a_withdrawal_never_restores_a_replaced_preference():
    state = note(MemoryState(), 3, DAY, -0.8)
    state = note(state, 12, DAY + HOUR, 0.0)
    state = note(state, 8, DAY + MINUTE, 0.5, seq=20)
    visit = Visit(state, DAY + 2 * HOUR)
    assert visit.choice() == Modulation()
    visit.state = faculty._withdrawn(state, event(c.RETRACTED.draft(item=13), 21), None)
    assert not visit.get(c.PACE_FOR(ALICE))


@pytest.mark.parametrize("quote,accepted", [(PACE["citation"], True), ("Pendant douze mois", False)])
@pytest.mark.parametrize("detour", [False, True])
def test_a_delayed_raw_return_reaches_another_subject_and_is_erased_with_its_source(tmp_path, quote, accepted, detour):
    def extract(prompt):
        actions, reactions = seq_of(prompt, OPEN), seq_of(prompt, ASK)
        if not (actions and reactions):
            return None
        a, b = actions[-1], reactions[-1]
        return dict(souvenirs=[dict(texte="J’ai montré mon dessin du phare et on a parlé du rythme de nos échanges.",
                                    personnes=["[P1]"], importance=3, messages=[a, b],
                                    retour=dict(action=a, reaction=b, extrait=ASK, piste=LESSON,
                                                rythme=PACE | {"citation": quote}))])

    kernel, clock, _, _ = build(tmp_path, Script(extract))

    async def scenario():
        await boot(kernel)
        mind = kernel.mind
        try:
            await connect(kernel, ALICE, "Alice")
            await befriend(kernel, ALICE)
            await chat(kernel, ALICE, ["Je suis rentrée."])
            stamp = dict(emitter="runtime", correlation="phare", origin=Origin.KERNEL)
            voice = VoiceProvenance(call_id="x", persona_hash="", role="initiative", model="m")
            choice = dict(reason=goals_c.DISCOVERY, subject="goal:8") if detour else dict(reason=SOCIAL)
            await mind.append([rt.EPISODE_STARTED.draft(kind=Kind.INITIATIVE, target=ALICE, **choice)], **stamp)
            await mind.append([rt.UTTERANCE.draft(kind=Kind.INITIATIVE, text=Content.of(OPEN), target=ALICE,
                                                   tracked=True, annotations=(("addressed", ""),) if detour else (),
                                                   channel="web", voice=voice)], **stamp)
            await mind.append([rt.EPISODE_ENDED.draft(kind=Kind.INITIATIVE, outcome="done", target=ALICE)], **stamp)
            await asyncio.sleep(15 * 60)
            await chat(kernel, ALICE, [ASK])
            await asyncio.sleep(12 * 60)
            state = mind.frame().state("memory")
            response, = state.feedback
            assert bool(response.scopes) is not detour
            assert bool(response.pace) is accepted
            if accepted:
                assert response.pace == c.Pace(shift=-0.7, duration_us=7 * DAY)
            await mind.rebuild(["memory"])
            assert mind.frame().state("memory").feedback == state.feedback
            attrs = FrozenDict({"reason": goals_c.DISCOVERY, "subject": "goal:8"})
            ep = EpisodeRef("test", Kind.INITIATIVE, ALICE, attrs=attrs)
            aud = Audience(private_ok=True, public=False, person=ALICE, persons=(ALICE,), level=2, channel="web")
            frame = mind.frame(episode=ep, audience=aud)
            called = await recall._recall(state, frame, kernel.ports)
            assert any(r.lesson == LESSON for r in called.memories) is accepted
            assert bool(frame.get(c.PACE_FOR(ALICE))) is accepted
            await kernel.forget(ALICE)
            assert not mind.frame().get(c.PACE_FOR(ALICE))
            assert not mind.frame().state("memory").feedback
        finally:
            await kernel.stop()

    run_virtual(clock, scenario)
