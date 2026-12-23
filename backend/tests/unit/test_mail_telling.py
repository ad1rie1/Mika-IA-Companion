"""Quand elle parle d'un mail important (ADR 0384).

- C'est sa lecture qui dit s'il est urgent, et elle lit dès que ça arrive : éveillée, une arrivée fait partir sa relève
  tout de suite ; endormie, elle lira au réveil.
- Un mail urgent se dit aussitôt, seul ; les autres mails importants se disent ensemble, le soir, en un message.
- Un mail dont elle a parlé en passant — une réponse, une initiative pour autre chose — ne s'annonce plus ; un mail
  qu'elle avait sous les yeux sans en parler reste à dire.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace as NS

import pytest

from mika.contracts import body as body_c
from mika.contracts import email as email_c
from mika.contracts import runtime as rt
from mika.kernel.clock import HOUR, MINUTE, US, local
from mika.kernel.events import Origin
from mika.kernel.state import FrozenDict
from mika.plugins.email import (
    ARRIVED,
    GATHERED_TITLE,
    MENTION_TITLE,
    TOLD,
    EmailParams,
    EmailState,
    Seen,
    announceable,
)
from mika.plugins.email.poll import Poll
from mika.plugins.email.told import names
from mika.ports.llm import LLMResponse
from mika.sim.llm.persona import PersonaSimLLM
from mika.sim.outside import FakeMail
from mika.vocab.words import stems
from tests.fixtures.mika import PARIS, at_paris, connect, said
from tests.unit.test_senses import mail, mentions, run

MORNING = at_paris(2026, 9, 28, 10, 0)
ROOF, QUOTE, SCHOOL = "<m1@exemple.fr>", "<m2@exemple.fr>", "<m3@exemple.fr>"


class Reader(PersonaSimLLM):
    """Le tri lit : tout est important, et seul « ce soir » dans un mail ne peut pas attendre. Ses réponses disent
    ``reply``, son humeur du moment."""

    reply = "Rien de spécial, je dessinais."

    async def complete(self, req):
        if req.role == "triage":
            self.calls.append(req)
            return LLMResponse(json.dumps({"importance": 0.85, "urgent": "ce soir" in req.messages[-1].content,
                                           "resume": "", "reponse": False, "emotion": "", "intensite": 0}))
        if req.role == "reply":
            self.calls.append(req)
            return LLMResponse(self.reply)
        return await super().complete(req)


class Talkative(Reader):
    reply = "Rien de grave : Alice t'a écrit pour le devis du toit, il est prêt."


def roof():
    return mail(1, "Fuite", "Le toit fuit, il faut couper l'eau avant ce soir.", sender="Bob <bob@exemple.fr>")


def quote():
    return mail(2, "Devis du toit", "Le devis est prêt, dis-moi ce que tu en penses.")


def school():
    return mail(3, "Réunion de rentrée", "La réunion est fixée au 15.", sender="Nadia Benali <nadia@ecole.fr>")


def _day(*mails, ask=""):
    """Adrien est là toute la journée ; le courrier arrive dans la matinée ; à midi, il lui écrit (``ask``)."""
    async def scenario(kernel, llm, box, feeds):
        await connect(kernel, "user_1", "Adrien", operator=True)
        await asyncio.sleep(20 * MINUTE / US)
        for m in mails:
            box.deliver(m)
        await asyncio.sleep(100 * MINUTE / US)
        if ask:
            await (await kernel.perceive(said("user_1", ask))).reply
        await asyncio.sleep(9 * HOUR / US)

    return scenario


def _said_mails(utterance) -> set[str]:
    return {ref.removeprefix("mail:") for ref in utterance.data.provenance if ref.startswith("mail:")}


def test_an_urgent_mail_is_said_at_once_and_the_rest_of_the_day_together_in_the_evening(tmp_path):
    r = run(tmp_path, _day(roof(), quote(), school()), start=MORNING, mail=FakeMail(), model=Reader)
    first, evening = mentions(r)
    assert _said_mails(first) == {ROOF} and local(first.at, PARIS).hour == 10
    assert _said_mails(evening) == {QUOTE, SCHOOL} and local(evening.at, PARIS).hour == EmailParams().gather_hour
    prompts = {e.correlation: c.messages[-1].content for e in (first, evening) for c in r.prompts("initiative")
               if c.call_id.startswith(e.correlation)}
    now, later = prompts[first.correlation], prompts[evening.correlation]
    assert MENTION_TITLE in now and GATHERED_TITLE not in now and "a l'air urgent" in now
    assert GATHERED_TITLE in later and MENTION_TITLE not in later and "en un seul message" in later


def test_what_she_said_in_passing_is_not_announced_and_what_she_only_saw_still_is(tmp_path):
    """À midi, il lui demande quoi de neuf : ses deux mails sont sous ses yeux, dits « pas encore parlé ». Elle parle
    du devis d'Alice : le soir, seule la réunion reste à dire. Contrôle : une réponse qui ne parle d'aucun."""
    def after(folder, model):
        folder.mkdir()
        return run(folder, _day(quote(), school(), ask="quoi de neuf ?"), start=MORNING, mail=FakeMail(), model=model)

    told = after(tmp_path / "elle en parle", Talkative)
    shown = told.prompts(target="user_1")[-1].messages[-1].content
    assert shown.count("(tu n'en as pas encore parlé)") == 2
    assert [e.data.mails for e in told.of(TOLD)] == [(QUOTE,)]
    assert [_said_mails(e) for e in mentions(told)] == [{SCHOOL}]
    silent = after(tmp_path / "elle n'en parle pas", Reader)
    assert silent.of(TOLD) == [] and [_said_mails(e) for e in mentions(silent)] == [{QUOTE, SCHOOL}]


@pytest.mark.parametrize("text,told", [
    ("Alice t'a envoyé un mail, je l'ai lu.", True),  # son expéditrice, et le courrier
    ("Le devis du toit est arrivé !", True),  # deux mots de son objet
    ("Alice propose un devis.", True),
    ("J'ai pensé à Alice ce matin.", False),  # elle parle d'Alice, pas de son mail
    ("Tu as du courrier.", False),  # duquel ? il reste à dire
    ("Il pleut sur le toit.", False),
])
def test_a_message_speaks_of_a_mail_by_two_clues_at_least(text, told):
    seen = Seen(1, "Alice <alice@exemple.fr>", "alice@exemple.fr", 0.9, False, 0, "r")
    assert names(stems(text, min_len=3), seen, "Un mail de Alice : « Devis du toit »") is told


def test_an_arrival_makes_her_read_at_once_awake_and_waits_for_the_morning_asleep(tmp_path):
    def due(phase, arrived):
        frame = NS(now=MORNING, get=lambda key: phase, root=None, env=NS(params_of=lambda owner, root: EmailParams()))
        return Poll().next_due(EmailState(arrived=arrived), frame, MORNING - MINUTE)

    awake, asleep = body_c.SleepPhase.AWAKE, body_c.SleepPhase.DEEP_SLEEP
    assert due(awake, MORNING - US) == MORNING  # arrivé depuis sa dernière relève : maintenant
    assert due(awake, MORNING - 2 * MINUTE) > MORNING  # déjà lu à la dernière : à son rythme
    assert due(asleep, MORNING - US) is None

    async def scenario(kernel, llm, box, feeds):
        await connect(kernel, "user_1", "Adrien", operator=True)
        await asyncio.sleep(21 * MINUTE / US)
        box.deliver(roof())
        at = kernel.mind.clock.now()
        await kernel.mind.append([ARRIVED.draft(account="", count=1)], emitter="email", correlation="email:direct",
                                 origin=Origin.EXTERNAL)
        await asyncio.sleep(MINUTE / US)
        return at

    r = run(tmp_path, scenario, start=MORNING, mail=FakeMail(), model=Reader)
    (noticed,) = r.of(email_c.NOTICED)
    assert noticed.data.urgent and noticed.at - r.result < 10 * US  # le temps de le lire


def test_an_urgent_mail_is_important_and_the_urgent_ones_speak_alone():
    """Ce que le tri juge urgent se dit, même s'il l'a noté peu important ; tant qu'un urgent est à dire, les autres
    attendent leur soir ; passé le délai, rien ne s'annonce plus."""
    at, evening = at_paris(2026, 9, 28, 15, 0), at_paris(2026, 9, 28, 19, 0)

    def seen(n, urgent=False, importance=0.85, when=at):
        return Seen(n, "Alice", "alice@exemple.fr", importance, False, when, "", urgent=urgent)

    p = EmailParams()
    state = EmailState(mails=FrozenDict({"a": seen(1), "b": seen(2, urgent=True), "c": seen(3, importance=0.5),
                                         "tard": seen(4, when=evening + HOUR)}))
    assert announceable(state, at, p, PARIS) == ("b",)
    late = EmailState(mails=state.mails.delete("b"))
    assert announceable(late, evening - 1, p, PARIS) == ()
    assert announceable(late, evening, p, PARIS) == ("a",)  # ni l'ordinaire, ni celui d'après l'heure du soir
    assert announceable(late, evening + p.mention_within_us + 1, p, PARIS) == ()


def test_the_triage_can_raise_an_urgent_mail_above_its_threshold(tmp_path):
    class Low(Reader):
        async def complete(self, req):
            if req.role == "triage":
                self.calls.append(req)
                return LLMResponse('{"importance": 0.4, "urgent": true, "resume": "", "reponse": false, "emotion": "", '
                                   '"intensite": 0}')
            return await super().complete(req)

    r = run(tmp_path, _day(quote()), start=MORNING, mail=FakeMail(), model=Low)
    (noticed,) = r.of(email_c.NOTICED)
    assert noticed.data.urgent and noticed.data.importance == EmailParams().mention_from
    assert [_said_mails(e) for e in mentions(r)] == [{QUOTE}]
    assert all(e.type.name != rt.UTTERANCE.name or e.at < MORNING + 2 * HOUR for e in mentions(r))
