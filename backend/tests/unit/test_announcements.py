"""Informer n'est pas demander (ADR 0384).

- Une initiative qui ne fait que prévenir (un mail arrivé, un projet qui attend, ce qu'une app a trouvé) n'attend pas
  de réponse : qui ne répond pas ne l'ignore pas — ni pensée triste, ni estime qui baisse.
- La même, avec une question, en attend une ; un « tu fais quoi ? » aussi.
- Une nouvelle qui ne presse pas (une app) compte quand même parmi ce qu'elle lui a écrit d'elle-même : la suivante
  attend qu'il ait écrit. Un mail important, non : il ne l'empêche pas de lui parler d'autre chose.
"""

from __future__ import annotations

import asyncio

import pytest

from mika.contracts import agency as agency_c
from mika.contracts import attention as attention_c
from mika.contracts import email as email_c
from mika.contracts import expression as expression_c
from mika.contracts import forge as forge_c
from mika.contracts import projects as projects_c
from mika.contracts import runtime as rt
from mika.contracts import self_ as self_c
from mika.contracts import social as social_c
from mika.faculties.agency import AgencyParams, harassing
from mika.kernel.clock import HOUR, MINUTE, US
from mika.kernel.events import Content, Origin
from mika.sim.clock import run_virtual
from mika.vocab.affect import Declared, Emotion
from tests.fixtures.memory import Script, chat
from tests.fixtures.mika import at_paris, befriend, boot, build, connect
from tests.fixtures.silence import asks, feels
from tests.unit.test_time_of_others import events, voice

MORNING = at_paris(2026, 9, 28, 10, 0)


def _after_telling(tmp_path, reasons: str, *, question: bool = False):
    """Une initiative dite pour ces raisons, puis trois heures sans un mot de sa part : (les attentes déçues, les
    pensées de silence, ce qu'elle lui a écrit d'elle-même, le fil, son estime avant et après)."""
    script = Script()
    kernel, clock, _, _ = build(tmp_path, lambda req: feels(sad=0.4) if asks(req) else script(req), start=MORNING)

    async def main():
        await boot(kernel)
        try:
            await befriend(kernel, "user_1", social_c.CLOSE)
            await connect(kernel, "user_1", "Adrien")
            await chat(kernel, "user_1", ["salut !"])
            await asyncio.sleep(5 * MINUTE / US)
            before = kernel.mind.frame().get(self_c.ESTEEM)
            await kernel.mind.append([rt.EPISODE_STARTED.draft(kind="INITIATIVE", target="user_1", reason=reasons)],
                                     emitter="runtime", correlation="annonce", origin=Origin.GENESIS)
            previous = kernel.mind.frame()
            asked = ((expression_c.QUESTION_ANNOTATION, "1"),) if question else ()
            if reasons in agency_c.INFORMS and not question:
                asked += ((expression_c.EMOTION_ANNOTATION, Declared(Emotion.ANGRY, 0.8).encode()),)
            told = await kernel.mind.append([rt.UTTERANCE.draft(
                kind="INITIATIVE", text=Content.of("Un mail de la banque est arrivé."), target="user_1", channel="web",
                voice=voice(), annotations=asked, provenance=("matter:non-dit",))],
                emitter="runtime", correlation="annonce", origin=Origin.GENESIS)
            at = kernel.mind.clock.now()
            after = kernel.mind.frame()
            mine = after.get(attention_c.AWAITING("user_1"))
            assert after.get(social_c.CONTACT("user_1")).unanswered == mine.initiatives
            assert ("user_1" in after.state("others").awaiting) == bool(mine.initiatives)
            assert previous.get(agency_c.INTENT("annonce")).reasons == {reasons}
            assert not after.get(agency_c.INTENT("annonce")).reasons
            if reasons in agency_c.INFORMS and not question:
                assert after.state("affect").mood != previous.state("affect").mood
                assert after.state("affect").stances == previous.state("affect").stances
                assert after.state("needs").lonely_since == previous.state("needs").lonely_since
                assert "non-dit" not in after.state("needs").used
            if reasons == forge_c.APP_NEWS:
                assert harassing(after, "user_1", {forge_c.APP_NEWS}, AgencyParams()) == agency_c.UNANSWERED
                assert harassing(after, "user_1", {forge_c.APP_ALERT}, AgencyParams()) is None
            await asyncio.sleep(3 * HOUR / US)
            missed = [e for e in events(kernel, attention_c.EXPECTATION_MISSED.name) if e.data.since == at]
            felt = [e for e in events(kernel, attention_c.THOUGHT_BORN.name)
                    if e.data.origin == attention_c.UNANSWERED and e.data.source in {m.seq for m in missed}]
            assert told.seqs
            esteem = kernel.mind.frame().get(self_c.ESTEEM)
            if reasons == forge_c.APP_NEWS:
                await chat(kernel, "user_1", ["merci !"])
                assert not kernel.mind.frame().get(attention_c.AWAITING("user_1")).news_sent
            return missed, felt, mine, before, esteem
        finally:
            await kernel.stop()

    return run_virtual(clock, main)


@pytest.mark.parametrize("reason", [email_c.MENTION, projects_c.NEED, forge_c.APP_ALERT, forge_c.APP_NEWS])
def test_telling_someone_something_awaits_no_answer(tmp_path, reason):
    missed, felt, mine, _before, _after = _after_telling(tmp_path, reason)
    assert missed == [] and felt == []
    # ce qui ne presse pas compte encore : pas de nouvelles sans fin à qui ne répond plus (2026-10-19)
    assert mine.news_sent == (reason in agency_c.WAITS_FOR_AN_ANSWER)
    assert not mine.unanswered and not mine.initiatives


@pytest.mark.parametrize("reason,question", [(email_c.MENTION, True), (social_c.CHAT, False), (social_c.CHAT, True)])
def test_asking_or_starting_a_talk_still_awaits_one(tmp_path, reason, question):
    missed, felt, mine, before, after = _after_telling(tmp_path, reason, question=question)
    assert len(missed) == 1 and mine.initiatives == 1
    assert [e.data.emotion for e in felt] == ["sad"]  # ce que le modèle a dit de ce silence
    assert after < before


def test_the_rule_is_said_once():
    announces = agency_c.announces
    assert announces({email_c.MENTION}, asked=False) and announces({email_c.MENTION, social_c.CHAT}, asked=False)
    assert not announces({email_c.MENTION}, asked=True)
    assert not announces({social_c.CHAT}, asked=False) and not announces(set(), asked=False)
