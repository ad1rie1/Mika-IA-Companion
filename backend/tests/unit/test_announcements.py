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
from mika.kernel.clock import HOUR, MINUTE, US
from mika.kernel.events import Content, Origin
from mika.sim.clock import run_virtual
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
            asked = ((expression_c.QUESTION_ANNOTATION, "1"),) if question else ()
            told = await kernel.mind.append([rt.UTTERANCE.draft(
                kind="INITIATIVE", text=Content.of("Un mail de la banque est arrivé."), target="user_1", channel="web",
                voice=voice(), annotations=asked)], emitter="runtime", correlation="annonce", origin=Origin.GENESIS)
            at = kernel.mind.clock.now()
            mine = kernel.mind.frame().get(attention_c.AWAITING("user_1"))
            await asyncio.sleep(3 * HOUR / US)
            missed = [e for e in events(kernel, attention_c.EXPECTATION_MISSED.name) if e.data.since == at]
            felt = [e for e in events(kernel, attention_c.THOUGHT_BORN.name)
                    if e.data.origin == attention_c.UNANSWERED and e.data.source in {m.seq for m in missed}]
            assert told.seqs
            return missed, felt, mine, before, kernel.mind.frame().get(self_c.ESTEEM)
        finally:
            await kernel.stop()

    return run_virtual(clock, main)


@pytest.mark.parametrize("reason", [email_c.MENTION, projects_c.NEED, forge_c.APP_ALERT, forge_c.APP_NEWS])
def test_telling_someone_something_awaits_no_answer(tmp_path, reason):
    missed, felt, mine, _before, _after = _after_telling(tmp_path, reason)
    assert missed == [] and felt == []
    # ce qui ne presse pas compte encore : pas de nouvelles sans fin à qui ne répond plus (2026-10-19)
    assert mine.initiatives == (1 if reason in agency_c.WAITS_FOR_AN_ANSWER else 0)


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
