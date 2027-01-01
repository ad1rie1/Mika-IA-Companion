"""Quelqu'un ne lui répond pas : ce que ça lui fait, c'est le modèle qui le dit (ADR 0393), par ses intentions.

- souvent rien, et rien ne naît ; sinon son émotion à elle — inquiète, frustrée —, pas une tristesse d'office ;
- une fois par silence, éveillée, sur des faits ; une réponse arrivée avant, et la question ne se pose plus ;
- un modèle en panne ne lui fait rien ressentir ; elle se le demande à la reprise, un jour au plus.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mika.contracts import affect as affect_c
from mika.contracts import attention as c
from mika.contracts import social as social_c
from mika.faculties.attention.faculty import (
    AttentionParams,
    AttentionState,
    Exchange,
    Late,
    _silence_weighs,
    _wrote_elsewhere,
    derive,
)
from mika.faculties.attention.silence import STALE_AFTER_US, Silence, observed, parse, silences
from mika.kernel.clock import DAY, HOUR, MINUTE, US
from mika.kernel.state import FrozenDict
from mika.ports.llm import LLMResponse, ToolCall
from mika.sim.clock import run_virtual
from mika.vocab import causes
from mika.vocab.temperament import Temperament
from tests.fixtures.mika import at_paris, befriend, boot, build, connect, said
from tests.fixtures.silence import asks, feels
from tests.unit.test_speaking_up import Script, events

P = AttentionParams()
NOON = at_paris(2026, 9, 28, 12, 0)


# ── constater le silence ──


def _state(ex: Exchange, late: Late | None = None) -> AttentionState:
    return AttentionState(exchanges=FrozenDict({"user_1": ex}), late=FrozenDict({"user_1": late} if late else {}))


def test_a_message_she_sent_herself_and_that_got_no_answer_is_a_silence_until_she_has_asked_herself():
    ex = Exchange(last_out=NOON - 3 * HOUR, unanswered=True, initiatives=1, ignored=1)
    late = Late(NOON - 3 * HOUR, NOON + DAY, missed=40, missed_at=NOON)
    assert silences(_state(ex, late), P, {}, NOON) == [Silence("user_1", NOON, False, 40)]
    assert silences(_state(replace(ex, felt=True, felt_at=NOON + MINUTE), late), P, {}, NOON + HOUR) == []
    assert silences(_state(replace(ex, unanswered=False), late), P, {}, NOON) == []  # il a répondu entre-temps
    assert silences(_state(ex, late), P, {}, NOON + STALE_AFTER_US + 1) == []  # trop tard pour en ressentir quelque chose
    # un second message resté sans réponse est un autre silence
    again = replace(late, missed_at=NOON + 5 * HOUR)
    assert silences(_state(replace(ex, felt=True, felt_at=NOON + MINUTE), again), P, {}, NOON + 5 * HOUR)


def test_a_question_is_left_hanging_only_by_someone_who_stayed_there():
    ex = Exchange(last_out=NOON, unanswered=True, asked=True)
    due = NOON + P.question_unanswered_us
    assert silences(_state(ex), P, {"user_1": NOON - HOUR}, NOON) == [Silence("user_1", due, True)]
    assert silences(_state(ex), P, {}, NOON) == []  # parti
    assert silences(_state(ex), P, {"user_1": NOON + HOUR}, NOON) == []  # revenu depuis
    assert silences(_state(replace(ex, asked=False)), P, {"user_1": NOON - HOUR}, NOON) == []
    assert silences(_state(replace(ex, owed=True)), P, {"user_1": NOON - HOUR}, NOON) == []


# ── ce que le modèle répond ──


def test_only_what_the_model_says_through_the_tool_counts():
    assert parse(feels()) == () and parse(feels(sad=0.4)) == (("sad", 0.4),)
    assert parse(feels(anxious=0.3, frustrated=0.6, lonely=0.2)) == (("frustrated", 0.6), ("anxious", 0.3))
    assert parse(LLMResponse("Elle est très triste.")) == ()  # rien n'est deviné dans son texte


# ── dans sa vie ──


def _left_without_a_word(tmp_path, silence, *, answers_after: int | None = None, hours: int = 9, elsewhere=False):
    """Adrien discute, elle lui pose une question, il reste connecté sans un mot. Rend ce qu'elle s'est demandé, ce
    qu'elle en a ressenti, ses pensées, son humeur après, et ce que le modèle a lu."""
    script = Script()

    def respond(req):
        if asks(req):
            asked.append(req)
            got = silence(len(asked)) if callable(silence) else silence
            if isinstance(got, Exception):
                raise got
            return got
        return script(req)

    asked: list = []
    kernel, clock, _llm, _ = build(tmp_path, respond, start=at_paris(2026, 9, 28, 10, 0))

    async def main():
        await boot(kernel)
        try:
            await befriend(kernel, "user_1", social_c.FRIEND)
            await connect(kernel, "user_1", "Adrien")
            await asyncio.sleep(90)
            for text in ("salut mika ! ça va ?", "bof, longue journée"):
                await (await kernel.perceive(said("user_1", text))).reply
                await asyncio.sleep(90)
            if elsewhere:
                await asyncio.sleep(P.envy_after_us / US)
                for text in ("Je propose un rendez-vous à 14 h.", "Salle Abricot"):
                    await kernel.perceive(said("user_1", text, room="comité", addressed=False))
                assert not events(kernel, c.ENVIED.name)
            if answers_after is not None:
                await asyncio.sleep(answers_after / US)
                script.reply = "ah, d'accord ! [EMOTION:happy:0.3]"
                await (await kernel.perceive(said("user_1", "pardon, j'étais au téléphone"))).reply
            await asyncio.sleep(hours * HOUR / US)
            felt = events(kernel, c.SILENCE_FELT.name)
            thoughts = [e for e in events(kernel, c.THOUGHT_BORN.name) if e.data.origin == c.UNANSWERED]
            marks = [m for m in kernel.mind.root.slices["affect"].mood.marks if m.cause == causes.UNANSWERED]
            return asked, felt, thoughts, marks, kernel.mind.frame().get(affect_c.STANCE("user_1"))
        finally:
            await kernel.stop()

    return run_virtual(clock, main)


def test_she_feels_what_the_model_says_and_not_a_sadness_by_default(tmp_path):
    asked, felt, thoughts, marks, _ = _left_without_a_word(tmp_path, feels(anxious=0.5), hours=7)
    assert len(asked) == 1 and [e.data.felt for e in felt] == [(("anxious", 0.5),)]
    assert [(e.data.emotion, e.data.text.text) for e in thoughts] == [("anxious", "Adrien n'a pas répondu à ma question.")]
    assert [m.emotion for m in marks] == ["anxious"]
    # il lit des faits : qui c'est, ce qu'ils se sont dit, depuis quand, qu'il est resté là
    read = asked[0].messages[-1].content
    assert "La personne : Adrien, quelqu'un avec qui elle est amie." in read and "bof, longue journée" in read
    assert "elle lui posait une question" in read and "devant son écran" in read
    assert "Mika" in asked[0].system_stable and "ça ne lui fait rien" in asked[0].system_stable


def test_most_silences_do_nothing_to_her_and_she_does_not_keep_asking(tmp_path):
    asked, felt, thoughts, marks, _ = _left_without_a_word(tmp_path, feels(), hours=9)
    questions = [e for e in felt if e.data.question]
    assert len(questions) == 1 and questions[0].data.felt == ()
    assert thoughts == [] and marks == []
    assert len(asked) == len(felt)  # un appel par silence, pas un de plus


def test_an_answer_that_comes_before_leaves_nothing_to_feel(tmp_path):
    asked, felt, thoughts, _marks, _ = _left_without_a_word(tmp_path, feels(sad=0.6), answers_after=3 * HOUR, hours=4)
    assert asked == [] and felt == [] and thoughts == []


def test_an_answer_that_comes_while_she_wonders_leaves_nothing_to_feel(tmp_path):
    asked: list = []

    async def slow(req):
        asked.append(req)
        await (await kernel.perceive(said("user_1", "pardon, j'étais au téléphone"))).reply
        return feels(sad=0.6)

    script = Script()
    kernel, clock, _llm, _ = build(tmp_path, lambda req: slow(req) if asks(req) else script(req),
                                   start=at_paris(2026, 9, 28, 10, 0))

    async def main():
        await boot(kernel)
        try:
            await befriend(kernel, "user_1", social_c.FRIEND)
            await connect(kernel, "user_1", "Adrien")
            await asyncio.sleep(90)
            await (await kernel.perceive(said("user_1", "salut mika ! ça va ?"))).reply
            while not asked:
                await asyncio.sleep(10 * MINUTE / US)
            await asyncio.sleep(MINUTE / US)
            return (events(kernel, c.SILENCE_FELT.name),
                    [e for e in events(kernel, c.THOUGHT_BORN.name) if e.data.origin == c.UNANSWERED])
        finally:
            await kernel.stop()

    assert run_virtual(clock, main) == ([], [])


def test_a_model_that_fails_makes_her_feel_nothing_and_she_asks_herself_later(tmp_path):
    def flaky(n):
        return RuntimeError("fournisseur en panne") if n == 1 else feels(frustrated=0.4)

    asked, felt, thoughts, _marks, _ = _left_without_a_word(tmp_path, flaky, hours=8)
    assert len(asked) >= 2
    assert [e.data.felt for e in felt][:1] == [(("frustrated", 0.4),)] and thoughts[0].data.emotion == "frustrated"


@pytest.mark.parametrize("abandonment,weight", [(0.0, 0.375), (0.5, 0.6), (1.0, 0.96)])
def test_the_fear_of_being_left_makes_a_silence_weigh_more(abandonment, weight):
    assert derive(Temperament(abandonment=abandonment)).silence_weight == pytest.approx(weight)


@pytest.mark.parametrize("toward", [None, False, True])
def test_elsewhere_is_only_a_private_cue_and_the_model_may_feel_nothing(tmp_path, toward):
    args = {"ressenti": [] if toward is None else [{"emotion": "jealous", "intensite": 0.9, "envers": toward}]}
    response = LLMResponse("", tool_calls=(ToolCall("1", "record_silence", args),))
    asked, felt, _, marks, _ = _left_without_a_word(tmp_path, response, hours=7, elsewhere=True)
    assert len(asked) == len(felt) == 1
    text = asked[0].messages[-1].content
    assert "a écrit ailleurs" in text and "Abricot" not in text and "comité" not in text
    event, = felt
    assert event.data.elsewhere
    effects = _silence_weighs(event, None)
    if toward is None:
        assert not event.data.felt and not marks and not effects
    else:
        assert event.data.felt[0][0] == "jealous" and 0 < event.data.felt[0][1] < 0.9
        assert [e.toward for e in effects] == ([None, "user_1"] if toward else [None])
        old = c.SILENCE_FELT.draft(**event.data.model_dump(exclude={"toward", "elsewhere"}))
        assert [e.toward for e in _silence_weighs(old, None)] == [None, "user_1"]


def test_a_partial_or_ambiguous_interpretation_cannot_create_an_emotion():
    answer = feels(jealous=0.8)
    assert not parse(replace(answer, truncated_tool_call=True))
    assert not parse(replace(answer, stop="refusal"))
    assert not parse(replace(answer, tool_calls=answer.tool_calls * 2))


def test_outside_activity_only_contributes_a_time_while_an_answer_is_expected():
    person = "user_1"
    x = Silence(person, NOON + HOUR, True)
    ex = Exchange(last_out=NOON, unanswered=True, asked=True)
    view = NS(now=x.due, get=lambda key: social_c.FRIEND)
    data = c.WroteElsewhere(person=person, wrote_at=NOON + DAY, source="service privé")
    early = _wrote_elsewhere(_state(ex), NS(at=NOON + MINUTE, data=data), None)
    assert not observed(x, early, view, P)
    state = _wrote_elsewhere(early, NS(at=x.due, data=data), None)
    assert observed(x, state, view, P)
    assert state.exchanges[person] == replace(ex, elsewhere_at=x.due)
    for skip in (replace(ex, unanswered=False), replace(ex, felt=True)):
        assert _wrote_elsewhere(_state(skip), NS(at=x.due, data=data), None) == _state(skip)
    unread = replace(state.exchanges[person], seen_upto=10, initiative_seq=12)
    assert not observed(x, _state(unread), view, P)
    assert not observed(x, state, NS(now=x.due, get=lambda key: social_c.STRANGER), P)
