"""Un crédit épuisé est une retenue, pas une panne à réessayer, et la santé lit les appels de tous les rôles
(ADR 0325).

Le 2026-11-26, le crédit de l'API d'Anthropic s'est épuisé : plus de 550 appels de fond ont échoué en trois jours,
chacun en 0,3 s, et la santé disait « modèles branchés » — elle ne lisait que « répondre », et personne n'écrivait."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import anthropic
import pytest

from mika.adapters.llm.claude import ClaudeBackend
from mika.adapters.llm.config import LiveGateway
from mika.adapters.llm.gateway import CREDIT_RECHECK_US, CreditHeld, Gateway
from mika.kernel.clock import MINUTE, ManualClock
from mika.kernel.episode import Outcome
from mika.ports.llm import Held, LLMRequest, LLMResponse, Message, OutOfCredit
from mika.runtime import health
from mika.runtime.pipeline import _failed
from tests.contract.test_llm_backends import FakeAnthropic, bad_request, claude_reply, text

#: l'erreur telle que l'instance réelle l'a reçue, à chaque appel, depuis le 2026-11-26
CREDIT_ERROR = ("Error code: 400 - {'type': 'error', 'error': {'type': 'invalid_request_error', 'message': 'Your "
                "credit balance is too low to access the Anthropic API. Please go to Plans & Billing to upgrade or "
                "purchase credits.'}, 'request_id': 'req_011CVZ'}")


def ask(role: str = "match", priority: int = 2, n: int = 0) -> LLMRequest:
    return LLMRequest(role=role, call_id=f"{role}-{n}#0", system_stable="Tu es Mika.",
                      messages=(Message("user", "x"),), priority=priority,
                      lane="background" if priority else "conversation")


def spent() -> Exception:
    return bad_request(anthropic, CREDIT_ERROR)


class Scripted:
    """Un fournisseur qui rend (ou lève) ce qu'on lui a donné, dans l'ordre."""

    def __init__(self, name: str, *outcomes: Any) -> None:
        self.name = name
        self.outcomes = list(outcomes)

    async def complete(self, req: LLMRequest) -> LLMResponse:
        out = self.outcomes.pop(0)
        if isinstance(out, BaseException):
            raise out
        return out


def served(clock: ManualClock, backends: dict[str, Any], routes: dict[str, str]) -> LiveGateway:
    """La passerelle en service, qui garde les traces que la santé relit (comme le serveur, ``Live.trace``)."""
    live = LiveGateway()
    live.set(Gateway(backends, routes, clock=clock, on_trace=live.traces.append))
    return live


def llm_check(live: LiveGateway, clock: ManualClock) -> health.Check:
    return health._llm(SimpleNamespace(deps=SimpleNamespace(gateway=live), mind=SimpleNamespace(clock=clock)))


# ── l'adaptateur reconnaît le crédit épuisé ──


async def test_the_api_saying_the_credit_is_spent_is_an_out_of_credit_not_a_hold():
    fake = FakeAnthropic(spent())
    with pytest.raises(OutOfCredit) as got:
        await ClaudeBackend("k", "claude-sonnet-4-6", client=fake, name="api").complete(ask(priority=0))
    assert isinstance(got.value.__cause__, anthropic.BadRequestError)
    assert not isinstance(got.value, Held)  # la conversation qui l'essuie a échoué : une panne, qui se voit
    assert len(fake.create.calls) == 1  # ni rejouée, ni envoyée ailleurs


# ── la passerelle retient le fond, la conversation essaie toujours ──


async def test_the_gateway_holds_the_background_of_a_provider_without_credit_then_probes_it():
    clock = ManualClock(0)
    fake = FakeAnthropic(spent(), spent(), spent(), claude_reply(text("revenue")))
    gateway = Gateway({"api": ClaudeBackend("k", "claude-sonnet-4-6", client=fake, name="api")},
                      {"reply": "api", "match": "api", "extract": "api"}, clock=clock)
    # le premier refus est tenté, puis rendu en retenue : l'épisode se règle en « preempted », un but ne le compte pas
    with pytest.raises(CreditHeld) as first:
        await gateway.call(ask())
    assert isinstance(first.value.__cause__, OutOfCredit) and _failed(first.value) is Outcome.PREEMPTED
    assert gateway.held("match", 2) == "crédit épuisé" and gateway.held("reply", 0) == ""
    assert gateway.holding() == [("api", "crédit épuisé")] and gateway.out_of_credit() == [("api", 0)]
    # retenu : plus rien ne part, au lieu de centaines d'appels perdus
    clock.advance(10 * MINUTE)
    for n in range(1, 50):
        with pytest.raises(CreditHeld):
            await gateway.call(ask(n=n))
    assert len(fake.create.calls) == 1
    # la conversation essaie toujours, et son échec reste une panne (ni retenue, ni repli) ; il réarme la retenue
    with pytest.raises(OutOfCredit):
        await gateway.call(ask("reply", 0))
    assert len(fake.create.calls) == 2
    # la retenue finie, l'appel de fond suivant resonde : refusé, il la réarme
    clock.advance(CREDIT_RECHECK_US)
    assert gateway.held("match", 2) == "" and gateway.out_of_credit() == [("api", 0)]
    with pytest.raises(CreditHeld):
        await gateway.call(ask(n=50))
    assert len(fake.create.calls) == 3 and gateway.held("match", 2) == "crédit épuisé"
    # le crédit rechargé : le premier appel qui passe lève tout
    clock.advance(CREDIT_RECHECK_US)
    assert (await gateway.call(ask(n=51))).text == "revenue"
    assert gateway.out_of_credit() == [] and gateway.holding() == [] and gateway.held("match", 2) == ""
    outcomes = [t.outcome for t in gateway.traces]
    assert outcomes == ["error:OutOfCredit", *["held:CreditHeld"] * 49, "error:OutOfCredit", "error:OutOfCredit",
                        "ok"]


async def test_health_says_the_credit_is_spent_and_what_to_do():
    clock = ManualClock(0)
    fake = FakeAnthropic(spent(), claude_reply(text("revenue")))
    live = served(clock, {"api": ClaudeBackend("k", "claude-sonnet-4-6", client=fake, name="api")},
                  {"reply": "api", "match": "api", "extract": "api"})
    with pytest.raises(CreditHeld):
        await live.call(ask())
    clock.advance(2 * 60 * MINUTE)
    check = llm_check(live, clock)
    assert check.state == health.DEGRADED
    assert check.summary.startswith("crédit épuisé chez « api » depuis 2 h : elle ne peut plus répondre")
    assert "recharge le crédit du compte" in check.summary
    assert (await live.call(ask("extract", 0))).text == "revenue"
    assert llm_check(live, clock).state == health.OK


# ── la santé lit tous les rôles ──


async def test_health_degrades_when_only_the_background_calls_a_provider_and_they_all_fail():
    """Le cas de l'instance réelle : personne n'écrit, le fond échoue à chaque appel. Un échec isolé (un délai, une
    surcharge) ne suffit pas ; trois d'affilée, si — et un succès le lève."""
    clock = ManualClock(0)
    down = Scripted("api", *[ConnectionError("injoignable")] * 3, LLMResponse("enfin"))
    live = served(clock, {"api": down}, {"reply": "api", "match": "api", "extract": "api"})
    for n in range(2):
        with pytest.raises(ConnectionError):
            await live.call(ask(n=n))
    assert llm_check(live, clock).state == health.OK
    clock.advance(5 * MINUTE)
    with pytest.raises(ConnectionError):
        await live.call(ask(n=2))
    check = llm_check(live, clock)
    assert check.state == health.DEGRADED
    assert check.summary == ("le fournisseur « api » ne répond plus (connexion impossible) depuis 5 min : ses 3 "
                             "derniers appels ont échoué, quel que soit le rôle — « répondre » ne l'a pas appelé "
                             "depuis : elle ne pourra sans doute pas répondre non plus")
    await live.call(ask(n=3))
    assert llm_check(live, clock).state == health.OK


async def test_a_failing_background_provider_names_the_one_that_still_answers():
    clock = ManualClock(0)
    live = served(clock, {"local": Scripted("local", *[ConnectionError("arrêté")] * 3), "cc": Scripted("cc")},
                  {"reply": "cc", "match": "local"})
    for n in range(3):
        with pytest.raises(ConnectionError):
            await live.call(ask(n=n))
    check = llm_check(live, clock)
    assert check.state == health.DEGRADED and "« local » ne répond plus" in check.summary
    assert check.summary.endswith("elle répond par « cc », mais ne fait plus ce qu'il sert")


async def test_a_refusal_made_in_advance_is_not_a_failure_of_its_provider():
    """Un quota retenu (ADR 0127) : le fond est refusé sans rien tenter. La santé le dit comme une retenue, jamais
    comme un fournisseur qui ne répond plus."""
    clock = ManualClock(0)
    quota = Scripted("cc", *[Held("abonnement entamé à 93% (five_hour)")] * 5)
    quota.holds = lambda priority: "abonnement entamé à 93% (five_hour)" if priority else ""
    live = served(clock, {"cc": quota}, {"reply": "cc", "match": "cc"})
    for n in range(5):
        with pytest.raises(Held):
            await live.call(ask(n=n))
    assert {t.outcome for t in live.traces} == {"held:Held"}
    assert live.failing_backends(clock.now(), health.FAILING_WINDOW_US) == []
    check = llm_check(live, clock)
    assert check.state == health.DEGRADED and check.summary.startswith("appels de fond retenus : « cc »")
