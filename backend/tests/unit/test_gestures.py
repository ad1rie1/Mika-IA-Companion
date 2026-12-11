"""Elle sait qu'on lui caresse la tête, et peut y répondre (ADR 0369), sur le vrai noyau composé.

- une caresse entre au journal (``perception.gesture``) et ouvre une réponse sans message : le modèle lit, en dernier,
  ce que la main a fait ; elle peut se taire ;
- pas deux fois de suite : la caresse suivante, dans les deux minutes, elle la relit seulement dans son fil ;
- un message de la personne supplante la réponse à la caresse, et la réponse au message lit la caresse à sa place ;
- une caresse pendant qu'une réponse s'écrit attend sa fin ; pendant qu'une réponse attend son tour, celle-ci la lit ;
- pendant que la personne écrit, une caresse n'ouvre rien ; endormie, elle ne la sent pas ;
- une série de caresses se relit en une ligne, et l'oubli de la personne atteint ses caresses ;
- un message pro n'est pas absorbé par une réponse à une caresse qui attend dans une autre voie ;
- elle n'est pas un message : le fil de la personne (``recent``) ne la montre pas.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from mika.contracts import body as body_c
from mika.contracts import presence as presence_c
from mika.contracts import runtime as rt
from mika.faculties import transcript
from mika.faculties.transcript.history import fold_gestures
from mika.kernel.clock import MINUTE, US
from mika.kernel.episode import Outcome
from mika.kernel.events import Origin
from mika.ports.llm import LLMResponse
from mika.runtime.lanes import Lanes
from mika.runtime.pipeline import EpisodeReport, EpisodeRequest
from mika.sim.clock import run_virtual
from tests.fixtures.mika import CHARACTER, at_paris, befriend, boot, build, connect, said

WHO = "user_1"
PET = rt.Gesture(handle=WHO, channel="web", gesture=rt.PET, seconds=6.0)
LINE = rt.gesture_line(rt.PET, 6.0)


class Script:
    """Ce qu'elle répond (``text``), et chaque appel de réponse reçu."""

    def __init__(self, text: str = "hihi [EMOTION:happy:0.5]") -> None:
        self.text = text
        self.replies: list = []

    def __call__(self, req):
        if req.role == "character":
            return LLMResponse(CHARACTER)
        if req.role in ("extract", "profile", "compact", "narrative", "read", "match"):
            return LLMResponse("{}")
        if req.role == "reply":
            self.replies.append(req)
        return LLMResponse(self.text)


def run(tmp_path, scenario, *, script=None, start=at_paris(2026, 9, 28, 15, 0), latency=0.0, **kw):
    script = script or Script()
    kernel, clock, llm, out = build(tmp_path, script, start=start, latency=latency, **kw)

    async def main():
        await boot(kernel)
        await befriend(kernel, WHO)
        await connect(kernel, WHO, "Adrien")
        try:
            return await scenario(kernel, out)
        finally:
            await kernel.stop()

    return run_virtual(clock, main), script


def started(kernel) -> list:
    mind = kernel.mind
    return [mind.decode(e).data for e in mind.store.read() if e.type == rt.EPISODE_STARTED.name]


def ended(kernel) -> list:
    mind = kernel.mind
    return [mind.decode(e).data for e in mind.store.read() if e.type == rt.EPISODE_ENDED.name]


def answered_gestures(kernel) -> list:
    return [s for s in started(kernel) if s.trigger.startswith(rt.GESTURE_TRIGGER)]


def last_user_text(req) -> str:
    return next(m.content for m in reversed(req.messages) if m.role == "user")


def everything_read(req) -> str:
    return "\n".join(m.content for m in req.messages)


def test_a_caress_opens_a_reply_without_a_message(tmp_path):
    async def scenario(kernel, out):
        seq = await kernel.gesture(PET)
        await asyncio.sleep(30)
        return seq, answered_gestures(kernel), [d.text for d in out.items]

    (seq, answers, delivered), script = run(tmp_path, scenario)
    assert seq is not None
    [answer] = answers
    assert answer.kind == "REPLY" and answer.target == WHO and answer.trigger == f"{rt.GESTURE_TRIGGER}{seq}"
    assert answer.reply_to is None
    [req] = script.replies
    assert LINE in last_user_text(req)
    assert any("hihi" in text for text in delivered)


def test_she_may_answer_a_caress_with_silence(tmp_path):
    async def scenario(kernel, out):
        await kernel.gesture(PET)
        await asyncio.sleep(30)
        return ended(kernel), [d.text for d in out.items if d.text]

    (ends, delivered), _ = run(tmp_path, scenario, script=Script("[SILENCE]"))
    assert [e.outcome for e in ends if e.kind == "REPLY"] == ["abstained"]
    assert not delivered


def test_not_twice_in_a_row_the_next_caress_waits_in_her_thread(tmp_path):
    async def scenario(kernel, out):
        await kernel.gesture(PET)
        await asyncio.sleep(30)
        await kernel.gesture(PET.model_copy(update={"seconds": 1.0}))  # dans les deux minutes : rien de plus
        await asyncio.sleep(30)
        once = len(answered_gestures(kernel))
        await asyncio.sleep(3 * 60)
        await kernel.gesture(PET.model_copy(update={"seconds": 20.0}))  # bien plus tard : elle peut y répondre
        await asyncio.sleep(30)
        return once, len(answered_gestures(kernel))

    (once, later), script = run(tmp_path, scenario)
    assert (once, later) == (1, 2)
    # la caresse d'un instant, à laquelle elle n'a pas répondu, est dans le fil que relit la seconde réponse
    assert rt.gesture_line(rt.PET, 1.0) in everything_read(script.replies[-1])
    assert rt.gesture_line(rt.PET, 20.0) in last_user_text(script.replies[-1])


def test_a_message_takes_the_place_of_the_answer_to_a_caress(tmp_path):
    async def scenario(kernel, out):
        await kernel.gesture(PET)
        await asyncio.sleep(1)  # sa réponse à la caresse attend le modèle
        p = await kernel.perceive(said(WHO, "tu fais quoi ?"))
        await p.reply
        await asyncio.sleep(30)
        return ended(kernel), [d.text for d in out.items if d.text]

    (ends, delivered), script = run(tmp_path, scenario, latency=5.0)
    outcomes = [e.outcome for e in ends if e.kind == "REPLY"]
    assert outcomes == ["superseded", "done"]
    assert len(delivered) == 1
    # la réponse au message lit la caresse, à sa place, avant lui
    text = everything_read(script.replies[-1])
    assert LINE in text and text.index(LINE) < text.index("tu fais quoi ?")


def test_a_caress_while_she_writes_waits_for_her_reply_then_she_may_answer_it(tmp_path):
    async def scenario(kernel, out):
        p = await kernel.perceive(said(WHO, "coucou"))
        await asyncio.sleep(1)  # sa réponse s'écrit
        await kernel.gesture(PET)
        await p.reply
        await asyncio.sleep(30)
        return ended(kernel), answered_gestures(kernel)

    (ends, answers), script = run(tmp_path, scenario, latency=5.0)
    assert [e.outcome for e in ends if e.kind == "REPLY"] == ["done", "done"]
    assert len(answers) == 1
    first, second = script.replies
    assert LINE not in everything_read(first)  # elle écrivait déjà
    # puis elle relit « coucou » et sa réponse, et la caresse en dernier
    assert LINE in last_user_text(second)
    assert "coucou" in everything_read(second)


def test_a_caress_while_her_reply_waits_its_turn_is_read_with_the_message(tmp_path):
    other = "user_2"

    async def scenario(kernel, out):
        await befriend(kernel, other)
        await connect(kernel, other, "Béa")
        busy = await kernel.perceive(said(other, "salut"))
        await asyncio.sleep(1)  # sa réponse à Béa s'écrit : la voie de la conversation est prise
        p = await kernel.perceive(said(WHO, "coucou"))  # sa réponse attend son tour
        await kernel.gesture(PET)
        await busy.reply
        await p.reply
        await asyncio.sleep(30)
        return answered_gestures(kernel)

    lanes = {"conversation": 1, "background": 2, "pro": 2}
    answers, script = run(tmp_path, scenario, latency=5.0, lanes=lanes)
    assert answers == []  # pas de réponse à part : la réponse au message l'a lue
    req = script.replies[-1]
    assert "coucou" in last_user_text(req) and LINE in everything_read(req)


def test_a_caress_while_the_person_is_typing_opens_nothing(tmp_path):
    async def scenario(kernel, out):
        await kernel.mind.append([presence_c.COMPOSE.draft(handle=WHO, connection=f"c-{WHO}", on=True)],
                                 emitter="presence", correlation="ws:c", origin=Origin.EXTERNAL)
        await kernel.gesture(PET)
        await asyncio.sleep(10)
        return answered_gestures(kernel)

    answers, _ = run(tmp_path, scenario)
    assert answers == []


def test_asleep_she_does_not_feel_a_caress(tmp_path):
    async def scenario(kernel, out):
        await asyncio.sleep(90 * MINUTE / US)
        asleep = kernel.mind.frame().get(body_c.SLEEP) != body_c.SleepPhase.AWAKE
        seq = await kernel.gesture(PET)
        await asyncio.sleep(30)
        journaled = [e for e in kernel.mind.store.read() if e.type == rt.PERCEPTION_GESTURE.name]
        return asleep, seq, journaled, answered_gestures(kernel)

    (asleep, seq, journaled, answers), _ = run(tmp_path, scenario, start=at_paris(2026, 9, 29, 2, 0))
    assert asleep  # contrôle : elle dort à cette heure-là
    assert seq is None and journaled == [] and answers == []


def test_forgetting_the_person_reaches_her_caresses(tmp_path):
    async def scenario(kernel, out):
        await kernel.gesture(PET.model_copy(update={"seconds": 1.0}))
        await asyncio.sleep(30)
        await kernel.forget(WHO)
        await asyncio.sleep(3 * 60)
        await kernel.gesture(PET.model_copy(update={"seconds": 20.0}))
        await asyncio.sleep(30)
        return len(answered_gestures(kernel))

    answers, script = run(tmp_path, scenario)
    assert answers == 2
    assert rt.gesture_line(rt.PET, 1.0) in last_user_text(script.replies[0])  # contrôle
    assert rt.gesture_line(rt.PET, 1.0) not in everything_read(script.replies[-1])


def test_a_run_of_caresses_reads_as_its_last():
    rows = [{"id": 1, "kind": "text"}, {"id": 2, "kind": "gesture"}, {"id": 3, "kind": "gesture"},
            {"id": 4, "kind": "text"}, {"id": 5, "kind": "gesture"}, {"id": 6, "kind": "gesture"}]
    assert [r["id"] for r in fold_gestures(rows)] == [1, 3, 4, 6]


async def test_a_pro_message_is_not_absorbed_by_a_caress_reply_waiting_in_another_lane():
    gate = asyncio.Event()
    ran: list[str] = []

    async def run_episode(req):
        ran.append(req.trigger)
        if req.trigger == "busy":
            await gate.wait()
        return EpisodeReport(req.trigger, req.kind, Outcome.DONE)

    runner = SimpleNamespace(policies={"R": SimpleNamespace(lane="conversation")},
                             modes={"pro": SimpleNamespace(lane="pro", kinds={"R"})}, run=run_episode)
    lanes = Lanes(runner, capacities={"conversation": 1, "pro": 1, "background": 1})  # type: ignore[arg-type]
    lanes.start()
    lanes.submit(EpisodeRequest(kind="R", target="other", trigger="busy", reply_to=1))
    await asyncio.sleep(0)  # la voie de la conversation est prise
    lanes.submit(EpisodeRequest(kind="R", target=WHO, trigger="gesture:2", gesture=2))
    lanes.submit(EpisodeRequest(kind="R", target=WHO, trigger="pro", reply_to=3, mode="pro"))
    # un message ordinaire, lui, prend la place de la réponse à la caresse (contrôle)
    lanes.submit(EpisodeRequest(kind="R", target="third", trigger="gesture:4", gesture=4))
    lanes.submit(EpisodeRequest(kind="R", target="third", trigger="message", reply_to=5))
    gate.set()
    await lanes.join()
    await lanes.stop()
    # le message pro a couru dans sa voie ; la réponse à la caresse aussi (dans le vrai noyau, sa garde la fait céder)
    assert sorted(ran) == ["busy", "gesture:2", "message", "pro"]


def test_a_caress_is_not_a_message_of_the_thread(tmp_path):
    async def scenario(kernel, out):
        p = await kernel.perceive(said(WHO, "coucou"))
        await p.reply
        await kernel.gesture(PET)
        await asyncio.sleep(30)
        return [r["role"] for r in transcript.recent(kernel.mind.store, WHO, 10)]

    roles, _ = run(tmp_path, scenario)
    assert roles == ["user", "assistant", "assistant"]  # « coucou », sa réponse, sa réponse à la caresse
