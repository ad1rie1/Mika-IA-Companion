"""De nouveaux appuis pour les aspirations, sans confusion entre parole, preuve et travail (ADR 0438)."""

import asyncio
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mika.contracts import memory as mc
from mika.contracts import needs as needs_c
from mika.contracts import self_ as c
from mika.contracts.social import ContactReading
from mika.faculties.identity import IdentityParams
from mika.faculties.self import SelfParams
from mika.faculties.self.aspirations import Workshop, _new_moment, resting
from mika.faculties.self.experiments import Experiment, proposal
from mika.faculties.self.inner import _sources_withdrawn, inner_changes
from mika.faculties.social.initiative import greeting_chance
from mika.kernel.clock import DAY, HOUR, MINUTE, US
from mika.kernel.events import Content, Origin
from mika.ports.llm import LLMResponse, ToolCall
from mika.runtime.pipeline import EpisodeRequest
from mika.sim.clock import run_virtual
from mika.vocab.episodes import Kind
from tests.fixtures.mika import at_paris, befriend, boot, build, connect
from tests.unit.test_aspirations import advance, idea
from tests.unit.test_inner_story import tell
from tests.unit.test_personal_experiments import ASSESSMENT, NEXT, apply, run, start
from tests.unit.test_self_story import ALICE, INES, P

SUPPORT = "Le contraste me donne envie de jouer sur la durée."


def test_only_a_real_drawing_is_protected_when_there_are_no_words():
    atelier = Workshop(sketches=[".", "?", "│  ┌───┐\n│  └───┘"])
    assert not atelier.copied("Je me demande. Et demain ?")
    assert atelier.copied("Mon dessin est │ ┌───┐ │ └───┘")


def test_workshop_receives_an_abstract_objective_or_nothing():
    draft = "Retrouver les couleurs de mon rêve"
    public = "Comparer deux tracés simulés et mesurer leur écart"

    def offer(text):
        return proposal(text, ["Inès"], ["Un dîner autour des lampes du jardin."], [draft])

    assert offer(public).text == public and offer(public).level == 0
    for private in (draft, "Ajouter une lampe mobile", "Dessiner la maison de Inès", "Me joindre au 123456",
                    "Ouvrir https://example.org", "Comparer\ndeux tracés", public + " " + draft):
        assert offer(private) is None
    assert proposal(public, [], [], []) is None


def test_a_greeting_depends_on_shared_rhythm_and_reciprocity():
    contact = ContactReading(INES, 3, 5, DAY, 5 * DAY, 5 * DAY, 3, True, 0, 0)
    normal = greeting_chance(contact, 0, 8 * DAY)
    assert 0 < greeting_chance(contact, 0, 5 * DAY + MINUTE) < normal < greeting_chance(contact, 0, 12 * DAY) < 1
    assert greeting_chance(replace(contact, rhythm_days=8), 0, 8 * DAY) < normal
    missed = replace(contact, last_out=6 * DAY, unanswered=1)
    assert (0 < greeting_chance(replace(missed, her_starts=5), 6 * DAY, 8 * DAY)
            < greeting_chance(missed, 6 * DAY, 8 * DAY) < normal)


async def test_paused_work_needs_a_later_memory_and_a_reason_to_return():
    frame, db, state = await start(jours=5)
    frame.now += 2 * DAY
    _, (data,) = await run(Experiment(), frame, db, state)
    compared = apply(state, db, frame, data, seq=16)
    frame.now += HOUR
    paused, _ = await tell(frame, db, compared, 17)
    old, = paused.inner.aspirations
    assert old.paused and not old.pending_review
    frame.now += 4 * DAY
    asleep, _ = await tell(frame, db, paused, 18)
    assert not asleep.inner.aspirations and asleep.inner.resting == (old,)
    assert not resting(asleep.inner, frame.now, ALICE)
    assert not resting(asleep.inner, old.expires_at + 5 * DAY, INES)
    assert Experiment().next_due(asleep, frame, None) is None
    withdrawal = NS(type=mc.RETRACTED, data=mc.RETRACTED.draft(item=13).data, seq=19)
    assert not _sources_withdrawn(asleep, withdrawal, None).inner.resting

    advance(frame, db, 19, days=1)
    memory = mc.REMEMBERED.draft(text=Content.of("Le soir."), sensitivity=2, importance=0.8,
                                 heard_by=(INES,), about=(INES,), told_by=(INES,))
    fresh = _new_moment(asleep, NS(seq=19, at=frame.now, data=memory.data), None)
    assert inner_changes(fresh, frame, P) >= P.narrative_min_changes
    note = idea(19, old.id, question=NEXT, appui=SUPPORT, partage="")
    for bad in (dict(appui=""), dict(souvenirs=[13]), dict(partage="Tu veux voir ?")):
        declined, _ = await tell(frame, db, fresh, 20, aspiration=note | bad)
        assert not declined.inner.aspirations and declined.inner.resting == (old,)
    renewed, prompt = await tell(frame, db, fresh, 20, aspiration=note)
    assert ASSESSMENT in prompt and not renewed.inner.resting
    work, = renewed.inner.aspirations
    assert work.previous == (old.id,) and work.roots == old.roots and work.experiences == old.experiences
    assert db.texts[work.support] == SUPPORT and not work.opening and {13, 19} <= set(work.lineage.sources)


@pytest.mark.parametrize("invented", [True, False])
def test_an_acknowledged_initiative_can_inspire_but_cannot_prove_an_idea(tmp_path, invented):
    who, moments, offered = "user_1", [], []
    words = "Je me demande si on peut raconter le temps avec les parfums."

    async def respond(req):
        if req.role == "narrative" and req.tools and req.tools[0].name == "record_story" and moments:
            data = dict(recit="Mon récit.")
            if words in req.messages[0].content:
                offer = kernel.mind.frame().get(c.LAST_OFFER)
                offered.append(offer)
                data["aspiration"] = idea(moments[0], parole=offer + int(invented), appui=SUPPORT,
                                          question=NEXT, partage="", ebauche="")
            return LLMResponse("", tool_calls=(ToolCall("1", "record_story", data),))
        if req.role == "initiative" and moments and not offered and kernel.mind.frame().state("self").inner.at:
            return LLMResponse(words)
        return LLMResponse("[SILENCE]")

    kernel, clock, _, _ = build(tmp_path, respond, start=at_paris(2026, 10, 6, 23, 30))
    mind = kernel.mind

    async def scenario():
        await boot(kernel)
        try:
            await kernel.set_params("identity", IdentityParams(owners=(who,)))
            await kernel.set_params("self", SelfParams(narrative_min_souvenirs=1, narrative_every_us=HOUR))
            await befriend(kernel, who)
            await connect(kernel, who, "Inès")
            draft = mc.REMEMBERED.draft(text=Content.of("Nous avons parlé du parfum du pain."), sensitivity=2,
                                        importance=0.8, heard_by=(who,), about=(who,), told_by=(who,))
            result = await mind.append([draft], emitter="memory", correlation="vécu", origin=Origin.GENESIS)
            moments.append(result.seqs[0])
            await asyncio.sleep((HOUR + MINUTE) / US)
            assert not mind.frame().get(c.LAST_OFFER)
            sent = await kernel.lanes.submit(EpisodeRequest(kind=Kind.INITIATIVE, target=who, reason=needs_c.NEED_SOCIAL))
            await asyncio.sleep((HOUR + MINUTE) / US)
            assert offered == [sent.utterance_seq] and not mind.frame().get(c.LAST_OFFER)
            saved = mind.frame().state("self").inner
            if invented:
                assert not saved.aspirations
            else:
                work, = saved.aspirations
                assert work.aim.utterance == sent.utterance_seq and work.aim.sources == tuple(moments)
                assert not work.experiences and not work.opening
            await mind.rebuild(["self", "memory"])
            assert mind.frame().state("self").inner == saved
            await kernel.forget(who)
            assert not mind.frame().get(c.ASPIRATIONS_FOR(who))
        finally:
            await kernel.stop()

    run_virtual(clock, scenario)
