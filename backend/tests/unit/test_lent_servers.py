"""Un agent se sert de ses outils SSH par un point de prêt (ADR 0394), dans le vrai noyau composé, sur un client SSH
factice (``tests/fixtures/bastion_world``).

- **Sur accord, l'appel attend la carte** : acceptée, ce que la commande a donné revient dans le même appel ; refusée,
  l'agent le sait ; pas décidée à temps, l'appel rend la main avant que Claude Code l'abandonne et dit où relire ;
- **on sait que c'est lui** : la carte le nomme, la session et l'historique aussi — jamais « Chat » ni « Mika voudrait » ;
- **Mika ne se l'attribue pas** : ni initiative pour dire ce qui est revenu, ni ligne dans ce qu'elle a fait ;
- **« Accorder 30 min »** sur la carte d'un agent n'ouvre rien à Mika, ni l'inverse.
"""

from __future__ import annotations

import asyncio
from typing import Any

from mika.adapters.bastion.models import WORD
from mika.adapters.web.gate import token_digest
from mika.app.domains.tools.lending import ANSWER_WITHIN_S, Lending
from mika.contracts import runtime as rt
from mika.inspector.pages.tools import CLIENT_TIMEOUT_MS
from mika.kernel.registry import ArbitrationPolicy
from mika.plugins.bastion.inspect import sessions_wanted
from mika.ports.bastion import AGENT, ORIGIN_MAX, agent_of, agent_origin, origin_kind, origin_words
from mika.vocab.episodes import Kind, lent_episode, lent_point
from mika.vocab.phrasebook import phrase
from tests.fixtures.bastion_world import LEA, World, ask, last_request, live, no_secret, pending, run
from tests.unit.test_lent_tools import TOKEN, _rpc

POINT = "claude-code"
TOOLS = ["server_list", "server_run", "server_read", "server_history"]
#: une Mika prompte à parler : une initiative due partirait dans les minutes qui suivent
EAGER = ArbitrationPolicy(thresholds={Kind.INITIATIVE: 9.0}, max_rates={Kind.INITIATIVE: 1.0})


def lent(w: World) -> Any:
    entry = {"digest": token_digest(TOKEN), "by": LEA, "tools": TOOLS, "writes": True}
    return Lending(w.kernel, lambda: {POINT: entry}).app()


async def call(app: Any, tool: str, **args: Any) -> tuple[str, bool]:
    """Un appel de l'agent : ce qu'il lit, et si c'est une erreur."""
    status, got = await _rpc(app, "tools/call", {"name": tool, "arguments": args}, point=POINT)
    assert status == 200
    return got["result"]["content"][0]["text"], bool(got["result"]["isError"])


async def decide(w: World, approved: bool = True) -> dict[str, Any]:
    """La carte qui attend, décidée par Léa ; la carte telle qu'elle l'a lue."""
    (card,) = await w.port.approval_cards(LEA)
    await w.port.decide_card(LEA, card["id"], approved, card["digest"])
    return card


def of_machines(w: World) -> list[str]:
    """Ce que ses prompts ont dit de ce qu'elle aurait fait sur les machines : la section, ou l'initiative due."""
    prompts = ["\n".join([r.system_stable, r.system_volatile, *(str(m.content) for m in r.messages)])
               for r in w.llm.calls]
    return [p for p in prompts if "CE QUE TU AS FAIT SUR SES MACHINES" in p or phrase("bastion.brief.done") in p]


def test_the_call_waits_for_the_card_and_returns_what_the_command_gave(tmp_path):
    async def scenario(w: World):
        app = lent(w)
        asking = asyncio.ensure_future(call(app, "server_run", machine="web", command="uptime"))
        await asyncio.sleep(60)
        waiting, sent = not asking.done(), list(w.ssh.sent)
        card = await decide(w)
        said = await asking
        req = last_request(w.kernel)
        history = await call(app, "server_history", machine="web")
        await asyncio.sleep(20 * 60)
        await ask(w, LEA, "ça va ?")
        return w, waiting, sent, card, said, w.store.session(req.session), history, of_machines(w)

    w, waiting, sent, card, (said, wrong), session, (history, _), claimed = live(tmp_path, scenario, arbitration=EAGER)
    assert waiting and not sent  # rien ne part avant l'accord
    assert "up 3 days" in said and not wrong and w.ssh.sent == [("web.example.org", "uptime", "")]
    assert card["title"] == f"L'agent « {POINT} » voudrait lancer une commande sur « Serveur web »"
    assert f"Demandé par l'agent « {POINT} »" in card["text"] and "Mika voudrait" not in card["title"]
    assert session.origin == f"{AGENT}:{POINT}" and session.person == LEA
    assert f"Agent « {POINT} »" in history
    assert not claimed  # ni initiative, ni ligne « ce que tu as fait »
    no_secret(said, history, card["text"])


def test_alone_it_runs_at_once_and_mika_does_not_report_it(tmp_path):
    async def scenario(w: World):
        said = await call(lent(w), "server_run", machine="nas", command="uptime")
        session = w.store.session(last_request(w.kernel).session)
        await asyncio.sleep(20 * 60)
        return said, session, of_machines(w)

    (said, wrong), session, claimed = live(tmp_path, scenario, arbitration=EAGER)
    assert "up 3 days" in said and not wrong
    assert agent_of(session.origin) == POINT and not claimed


def test_refused_the_agent_knows_and_nothing_leaves(tmp_path):
    async def scenario(w: World):
        asking = asyncio.ensure_future(call(lent(w), "server_run", machine="web", command="uptime"))
        await asyncio.sleep(5)
        await decide(w, approved=False)
        return w, await asking

    w, (said, wrong) = live(tmp_path, scenario)
    assert wrong and "Refusé" in said and not w.ssh.sent


def test_a_card_left_waiting_gives_the_call_back_and_the_history_has_the_rest(tmp_path):
    async def scenario(w: World):
        app, loop = lent(w), asyncio.get_running_loop()
        began = loop.time()
        said = await call(app, "server_run", machine="web", command="uptime")
        took = loop.time() - began
        await decide(w)
        await asyncio.sleep(2)
        req = last_request(w.kernel)
        return took, said, req, await call(app, "server_history", machine="web", command=req.command)

    took, (said, wrong), req, (history, _) = live(tmp_path, scenario)
    assert took <= ANSWER_WITHIN_S + 1 and took * 1_000 < CLIENT_TIMEOUT_MS  # avant que l'agent ne raccroche
    assert not wrong and "rien n'est encore parti" in said and "server_history" in said
    assert "votre conversation" not in said  # c'est l'agent qui lit, il n'est pas dans le chat
    assert req.status == rt.ANSWERED and "up 3 days" in history


def test_thirty_minutes_given_to_an_agent_are_not_given_to_her_nor_the_reverse(tmp_path):
    async def thirty(w: World) -> None:
        (card,) = await w.port.approval_cards(LEA)
        await w.port.choose_card(LEA, card["id"], "trente", card["digest"])

    async def scenario(w: World):
        app = lent(w)
        first = asyncio.ensure_future(call(app, "server_run", machine="web", command="uptime"))
        await asyncio.sleep(5)
        await thirty(w)
        await first
        again = await call(app, "server_run", machine="web", command="echo encore")
        await run(w, LEA, "web", "echo elle")
        hers = [a["command"] for a in pending(w.kernel).values()]
        return again, hers

    async def reverse(w: World):
        await run(w, LEA, "web", "uptime")
        await thirty(w)
        await asyncio.sleep(2)
        asking = asyncio.ensure_future(call(lent(w), "server_run", machine="web", command="echo agent"))
        await asyncio.sleep(5)
        waiting = [a["command"] for a in pending(w.kernel).values()]
        await decide(w, approved=False)
        await asking
        return waiting

    (again, wrong), hers = live(tmp_path / "a", scenario)
    assert "encore" in again and not wrong and hers == ["echo elle"]
    assert live(tmp_path / "b", reverse) == ["echo agent"]


def test_an_origin_names_its_agent_and_fits_the_base(tmp_path):
    long = agent_origin("un-agent-au-nom-vraiment-tres-long")
    assert len(long) == ORIGIN_MAX <= WORD and origin_kind(long) == AGENT and agent_of(long).endswith("…")
    assert origin_words(agent_origin(POINT)) == f"Agent « {POINT} »" and origin_words("chat") == "Chat"
    assert not origin_kind("ailleurs") and not agent_of("chat")
    assert lent_point(lent_episode(POINT, "ab12")) == lent_point(f"{lent_episode(POINT, 'ab12')}:server_run:1") == POINT
    assert not lent_point("ep-12") and not lent_point("pret:") and not lent_point(None)

    async def scenario(w: World):
        await call(lent(w), "server_run", machine="nas", command="uptime")
        await run(w, LEA, "nas", "uptime")
        frame = w.kernel.mind.frame()
        return [[s.origin for s in sessions_wanted(w.store, frame, origin=k)] for k in (AGENT, "chat")]

    assert live(tmp_path, scenario) == [[agent_origin(POINT)], ["chat"]]  # la console filtre tous les agents ensemble
