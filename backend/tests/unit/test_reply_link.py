"""La personne est revenue. Pour savoir à quoi elle a répondu, Mika relit ses mots."""
from __future__ import annotations

import asyncio
from datetime import datetime
from types import SimpleNamespace as NS

import pytest

from mika.contracts import attention as attention_c
from mika.contracts import expression as ex
from mika.contracts import identity as identity_c
from mika.contracts import memory as mc
from mika.contracts import others as oc
from mika.contracts import runtime as rt
from mika.faculties.expression.tags import parse
from mika.faculties.others import faculty as others
from mika.faculties.others.initiative import _follow_up
from mika.kernel.clock import HOUR, MINUTE, US
from mika.kernel.events import Content, Origin, VoiceProvenance
from mika.kernel.registry import ArbitrationPolicy
from mika.kernel.state import FrozenDict
from mika.ports.llm import LLMResponse
from mika.runtime.pipeline import EpisodeRequest
from mika.sim.clock import run_virtual
from mika.vocab.episodes import Kind
from mika.vocab.reading import Reading
from tests.fixtures.memory import Script, chat
from tests.fixtures.mika import at_paris, befriend, boot, build, connect

PERSON = "user_2"


@pytest.mark.parametrize("tag,expected", [
    ("EN_FACE: sad 0.6 | geste : merci | réponse : oui", True),
    ("FACING: none | answer: yes", True),
    ("EN_FACE: rien | réponse : oui peut-être", False),
    ("EN_FACE: rien | réponse : non | réponse : oui", False),
    ("EN_FACE: rien | réponse : non", False),
    ("EN_FACE: rien", False),
])
def test_optional_reading_is_specific_and_private(tag, expected):
    text, annotations = parse(f"Bien sûr. [{tag}]")
    assert text == "Bien sûr."
    their = Reading.decode(annotations[ex.READING_ANNOTATION])
    assert their.answered is expected
    if "merci" in tag:
        assert their.gesture == "thanked" and their.felt
    assert Reading.decode(";;") == Reading()


def test_a_detour_eases_the_wait_but_the_later_answer_dates_the_sample(tmp_path):
    script = Script(reply="D’accord. [EN_FACE: rien]")
    words = "Veux-tu que je te raconte la suite de mon dessin ?"

    def respond(req):
        if req.role == "initiative":
            return LLMResponse(words)
        return script(req)

    kernel, clock, _, _ = build(tmp_path, respond, start=at_paris(2026, 10, 6, 10), arbitration=ArbitrationPolicy())

    async def scenario():
        await boot(kernel)
        mind = kernel.mind
        try:
            await connect(kernel, PERSON, "Alice")
            await befriend(kernel, PERSON)
            report = await kernel.lanes.submit(EpisodeRequest(kind=Kind.INITIATIVE, target=PERSON, reason=oc.CHECK_IN))
            await kernel.effects.drain()
            await asyncio.sleep(1)
            invite = mind.frame().state("others").awaiting[PERSON]
            assert invite.seq == report.utterance_seq and invite.asked
            await asyncio.sleep(HOUR / US)
            await chat(kernel, PERSON, ["Au fait, tu sais où est mon PDF ?"], gap_s=5)
            frame = mind.frame()
            assert "réponse : oui" in script.replies(PERSON)[-1]
            assert not frame.get(oc.REPLY_DELAY((PERSON, "web"))).samples
            assert not frame.get(attention_c.AWAITING(PERSON)).initiatives
            script.reply = "Je te raconte ! [EN_FACE: happy 0.4 | réponse : oui]"
            await asyncio.sleep(30 * MINUTE / US)
            received = clock.now()
            await chat(kernel, PERSON, ["Pour ton dessin, oui, je veux bien."], gap_s=5)
            measured = mind.frame().get(oc.REPLY_DELAY((PERSON, "web")))
            assert measured.samples == 1 and measured.median_us == received - invite.since
            await chat(kernel, PERSON, ["Et après ?"], gap_s=5)
            assert "réponse : oui" not in script.replies(PERSON)[-1]
            assert mind.frame().get(oc.REPLY_DELAY((PERSON, "web"))) == measured
            before = mind.frame().state("others")
            await mind.rebuild(["others"])
            assert mind.frame().state("others") == before
            await kernel.forget(PERSON)
            assert not mind.frame().state("others").delays
        finally:
            await kernel.stop()

    run_virtual(clock, scenario)


@pytest.mark.parametrize("words,again", [
    ("J’ai terminé mon dessin de la mer.", True),
    ("Et ton entretien de recrutement chez Ubisoft ?", False),
])
def test_only_an_unfinished_follow_up_can_return_after_a_new_private_exchange(tmp_path, words, again):
    script = Script(reply="Je regarde.")
    kernel, clock, _, _ = build(tmp_path, lambda req: LLMResponse(words) if req.role == "initiative" else script(req),
                                start=at_paris(2026, 10, 6, 9), arbitration=ArbitrationPolicy())

    async def scenario():
        await boot(kernel)
        mind = kernel.mind
        try:
            await connect(kernel, PERSON, "Alice")
            await befriend(kernel, PERSON)
            await chat(kernel, PERSON, ["Bonjour"])
            when = clock.now() + HOUR
            event = mc.EVENT_NOTED.draft(text=Content.of("Son entretien de recrutement chez Ubisoft"), when=when,
                                         importance=0.9, about=(PERSON,), told_by=(PERSON,))
            seq, = (await mind.append([event], emitter="memory", correlation="test", origin=Origin.GENESIS)).seqs
            await asyncio.sleep(4 * HOUR / US)

            def offers():
                frame = mind.frame()
                return _follow_up(frame.state("others"), frame)

            offer, = offers()
            await kernel.lanes.submit(EpisodeRequest(kind=Kind.INITIATIVE, target=PERSON, reason=oc.FOLLOW_UP,
                                                     subject=offer.args["subject"]))
            await kernel.effects.drain()
            await asyncio.sleep(10)
            assert not offers()
            assert bool(mind.frame().state("memory").events[seq].followed_at) is not again
            await chat(kernel, PERSON, ["Tu peux retrouver mon PDF ?"], gap_s=5)
            assert not offers()
            await asyncio.sleep(3 * HOUR / US)
            assert bool(offers()) is again
            await mind.rebuild(["others"])
            assert bool(offers()) is again
        finally:
            await kernel.stop()

    run_virtual(clock, scenario)


def test_a_mark_without_the_right_turn_and_question_is_powerless():
    facts = {identity_c.PERSON(PERSON): PERSON, identity_c.PERSON("user_3"): "user_3"}
    cx = NS(facts=facts, params=others.OthersParams())
    invite = others.Invitation(10, HOUR, oc.SCREEN, True, 27, 2 * HOUR)
    s = others.OthersState(awaiting=FrozenDict({PERSON: invite}))
    data = rt.Utterance(kind=Kind.REPLY, target=PERSON, reply_to=27, tracked=True, text=Content.of("D’accord."),
                        voice=VoiceProvenance(call_id="call", persona_hash="", role="reply", model="test"),
                        provenance=(invite.mark,), annotations=((ex.READING_ANNOTATION, Reading(answered=True).encode()),))

    def apply(state, **kw):
        return others._wrote(state, NS(data=data.model_copy(update=kw), correlation="tour", seq=30, at=3 * HOUR), cx)

    for change in (dict(provenance=()), dict(provenance=("question:8:27",)), dict(target="user_3"),
                   dict(reply_to=26), dict(room="ailleurs"), dict(unkept=True), dict(mode="pro"),
                   dict(strand="travail"), dict(annotations=()), dict(visible=False)):
        assert apply(s, **change) == s
    counted = apply(s)
    assert counted.delays[f"{PERSON}|{oc.SCREEN}"] == (HOUR,)
    assert apply(counted) == counted


def test_a_tracked_question_reserves_the_occasion_until_the_exact_receipt():
    occasion = others.Occasion(PERSON, 1, 1, HOUR)
    s = others.OthersState(moments=FrozenDict({"appel": occasion}))
    data = rt.Utterance(kind=Kind.INITIATIVE, target=PERSON, tracked=True, text=Content.of("Ton entretien ?"),
                        voice=VoiceProvenance(call_id="call", persona_hash="", role="initiative", model="test"))
    pending = others._wrote(s, NS(data=data, seq=10, at=2 * HOUR, correlation="appel"), None)
    assert not pending.spoke and pending.tried_since(1, HOUR)
    msg = attention_c.Outgoing(person=PERSON, address=PERSON, channel="web", asked=True,
                               reply=False, expects=True, reasons=(), sections=(), service=False, due=False)
    facts = {attention_c.OUTGOING(10): msg, identity_c.PERSON(PERSON): PERSON}
    cx = NS(facts=facts, params=others.OthersParams(), local=lambda _: datetime(2026, 10, 6, 10))
    receipt = NS(seq=12, at=3 * HOUR, data=ex.HandedOver(utterance=10))
    delivered = others._accepted(pending, receipt, cx)
    assert delivered.spoke[1].at == 3 * HOUR and not delivered.sending
    assert delivered.awaiting[PERSON].since == 3 * HOUR
    assert others._without_person(pending, PERSON) == others.OthersState()
    assert others._without_person(delivered, PERSON) == others.OthersState()

    def incoming(state, at=4 * HOUR, **kw):
        message = rt.PerceptionReceived(handle=PERSON, channel="web", text=Content.of("Un autre sujet"), **kw)
        return others._answered(state, NS(data=message, seq=16, at=at), cx)

    for extra in (dict(mode="pro"), dict(room="salon"), dict(strand="projet"), dict(addressed=False)):
        public = incoming(delivered, **extra)
        assert public.tried_since(1, HOUR) and not public.awaiting[PERSON].turn
    assert not incoming(delivered).tried_since(1, HOUR)
    expired = incoming(delivered, at=3 * HOUR + cx.params.delay_max_us + 1)
    assert not expired.awaiting and not expired.delays
    intervened = incoming(pending)
    facts.clear()  # l’attention a annulé l’attente de ce reçu
    assert not intervened.sending and others._accepted(intervened, receipt, cx) == intervened
