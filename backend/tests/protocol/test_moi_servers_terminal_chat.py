"""Le chat du terminal (ADR 0343) de bout en bout : le vrai serveur composé, son WebSocket ``/api/moi/serveurs/terminal``
et le vrai client SSH, contre la machine lancée dans le processus des tests (``tests/fixtures/ssh_servers.py``).

- un fil de travail se lie à une machine (``POST …/machines/<id>/fil``) et le terminal le relit à l'ouverture
  (``ready.strand``) ; qui n'est pas opérateur, une machine où elle est Invisible, un fil mal formé : refusés ;
- « Tout accepter » se règle dans le terminal (``trust``), se relit au registre, et retombe quand on lui rend la main ;
- elle lit l'écran (la trame ``read`` le dit) et tape à l'invite libre du shell de la session : sa ligne s'écrit, son
  écho se relit, puis l'Entrée ; rangée comme écrite par elle, jamais repérée une seconde fois ; elle attend qu'une
  commande finisse, qu'une ligne continuée se ferme ou que la personne ait fini de taper, et la personne retire ce
  qu'elle attend (``cancel_typing``, par sa demande) ; une frappe pendant son écho efface sa ligne, rien ne part ;
  coupée après l'Entrée, sa ligne se clôt sur ce que l'écran a montré ;
- un message écrit dans le panneau porte son terminal (``terminal`` de la trame ``chat``) : la carte de ce qu'elle y
  tape va à la personne du shell — la trame ``accords`` dit la commande et les règles qu'elle touche ; la
  carte du chat dit son ``op`` ; le propriétaire de la machine n'en décide pas, et « 30 min » n'existe pas.
"""

from __future__ import annotations

import time
from typing import Any

from mika.contracts import identity as identity_c
from mika.contracts.bastion import OP_TYPE
from mika.ports.bastion import BUSY, CANCELLED, CUT, HER, SPOTTED, WRITTEN
from mika.ports.llm import LLMRequest, LLMResponse, ToolCall
from tests.protocol.test_moi_mail import login, post, second_person
from tests.protocol.test_moi_servers import machine, servers  # noqa: F401 — fixture
from tests.protocol.test_moi_servers_terminal import (  # noqa: F401 — fixture
    declare,
    recording,
    ssh,
    terminal,
    waiting,
)
from tests.protocol.test_web import WS, world  # noqa: F401 — fixture partagée

STRAND = "fil-temoin"


def bind(client, machine_id: int, strand: str = STRAND) -> Any:
    return post(client, f"/serveurs/machines/{machine_id}/fil", {"strand": strand})


def typing_frames(t: Any, until: str) -> list[dict[str, Any]]:
    """Les trames ``typing`` reçues jusqu'à celle de cet état."""
    seen: list[dict[str, Any]] = []
    while not seen or seen[-1]["state"] != until:
        seen.append(t.until("typing"))
    return seen


# ── le fil d'une machine ──


def test_a_strand_binds_to_a_machine_and_the_terminal_reads_it_back(ssh):  # noqa: F811
    client, live, store, m, _asked = ssh
    found, a, _e = declare(client, m, confirmed=store)
    with terminal(client) as t:
        t.send(type="open", machine=found["id"], account=a)
        assert t.until("ready")["strand"] == ""
        t.send(type="close")
        t.until("closed")

    done = bind(client, found["id"])
    assert done.status_code == 200 and done.json() == {"strand": STRAND}, done.text
    assert bind(client, found["id"], "pas un fil !").status_code == 400
    assert bind(client, found["id"] + 1000).status_code == 404
    hidden = machine(client, name="Cachée", key="cachee", level="invisible")
    refused = bind(client, hidden["id"])
    assert refused.status_code == 409 and refused.json()["code"] == "invisible"

    lea = second_person(client, live)
    post(client, f"/serveurs/machines/{found['id']}/partager", {"person": lea, "level": "connecter"})
    login(client, "lea")
    refused = bind(client, found["id"])
    assert refused.status_code == 403 and refused.json()["code"] == "pro_only"
    login(client, "adrien")

    with terminal(client) as t:
        t.send(type="open", machine=found["id"], account=a)
        assert t.until("ready")["strand"] == STRAND
        t.send(type="close")
        t.until("closed")


# ── son écran, son shell ──


def test_she_reads_the_screen_and_types_at_a_free_prompt_in_the_persons_shell(ssh):  # noqa: F811
    client, live, store, m, _asked = ssh
    found, a, _e = declare(client, m, confirmed=store)
    registry = live.kernel.ports["bastion_sessions"]
    with terminal(client) as t:
        t.send(type="open", machine=found["id"], account=a)
        ready = t.until("ready")
        session = ready["session"]
        assert ready["mika"]["trust"] is False
        t.shows("$ ")

        t.send(type="trust", on=True)
        assert t.until("mika")["trust"] is True and registry.get(session).trust
        t.send(type="trust", on=False)
        assert t.until("mika")["trust"] is False and not registry.get(session).trust

        screen = client.portal.call(lambda: registry.screen(session, 20))
        assert "terminal xterm-256color" in screen.text and not screen.alt and screen.lines == 2
        assert t.until("read")["lines"] == 2  # la personne voit qu'elle a lu son écran

        typed = client.portal.call(lambda: registry.type(session, "echo bonjour", 10, proposal=7, grant="carte"))
        assert typed.output == "bonjour" and not typed.running and not typed.refused
        said = typing_frames(t, "done")
        assert [f["state"] for f in said] == ["typing", "done"]
        assert said[0]["proposal"] == 7 and said[0]["command"] == "echo bonjour"

        t.send(type="trust", on=True)
        assert t.until("mika")["trust"] is True
        t.send(type="mika", cut=True)
        assert t.until("mika")["cut"]
        assert client.portal.call(lambda: registry.type(session, "echo non", 10)).refused == CUT
        assert client.portal.call(lambda: registry.screen(session, 20)) is None
        t.send(type="mika", cut=False)  # rendue : de nouveau « Un par un »
        given_back = t.until("mika")
        assert not given_back["cut"] and given_back["trust"] is False and not registry.get(session).trust
        t.send(type="close")
        t.until("closed")

    rows = store.commands(session=session, limit=20)
    hers = [c for c in rows if c.who == HER]
    assert [(c.text, c.source, c.grant) for c in hers] == [("echo bonjour", WRITTEN, "carte")]
    assert hers[0].output == "bonjour" and hers[0].id == typed.command
    assert not [c for c in rows if c.source == SPOTTED and "bonjour" in c.text]  # sa ligne ne se repère pas
    assert "(tapé) : echo bonjour" in recording(store, session)
    assert m.entered.count("echo bonjour") == 1 and "echo non" not in m.entered


def test_she_waits_for_a_free_prompt_and_the_person_withdraws_what_she_waits_to_type(ssh):  # noqa: F811
    client, live, store, m, _asked = ssh
    found, a, _e = declare(client, m, confirmed=store)
    registry = live.kernel.ports["bastion_sessions"]
    with terminal(client) as t:
        t.send(type="open", machine=found["id"], account=a)
        session = t.until("ready")["session"]
        t.shows("$ ")

        t.send(type="input", data="dormir 1\r")  # une commande qui tourne : elle attend que l'invite revienne
        t.shows("je dors")
        later = client.portal.start_task_soon(lambda: registry.type(session, "echo après", 10, proposal=8))
        said = typing_frames(t, "done")
        assert [f["state"] for f in said] == ["waiting", "typing", "done"] and said[0]["why"] == "busy"
        assert later.result(10).output == "après"

        t.send(type="input", data="suite\r")  # une ligne continuée : « > » n'est pas l'invite de son shell
        t.shows("> ")
        continued = client.portal.start_task_soon(lambda: registry.type(session, "echo ensuite", 10, proposal=10))
        waiting = t.until("typing")
        assert waiting["state"] == "waiting" and waiting["why"] == "busy"
        t.send(type="input", data="fin\r")
        assert typing_frames(t, "done")[-1]["state"] == "done"
        assert continued.result(10).output == "ensuite"

        t.send(type="input", data="ec")  # la personne tape : sa ligne n'est pas libre
        t.shows("ec")
        withdrawn = client.portal.start_task_soon(lambda: registry.type(session, "echo jamais", 10, proposal=9))
        waiting = t.until("typing")
        assert waiting["state"] == "waiting" and waiting["why"] == "typing" and waiting["proposal"] == 9
        t.send(type="cancel_typing", proposal=8)  # une autre demande : sans effet
        t.send(type="cancel_typing", proposal=9)
        assert t.until("typing") == {**waiting, "state": "cancelled"}
        assert withdrawn.result(10).refused == CANCELLED
        t.send(type="close")
        t.until("closed")

    hers = [c.text for c in store.commands(session=session, who=HER, limit=20)]
    assert sorted(hers) == ["echo après", "echo ensuite"]  # retirée, rien n'est tapé
    assert m.entered == ["dormir 1", "echo après", "suite", "fin", "echo ensuite"]


def test_a_keystroke_of_the_person_while_her_line_echoes_erases_her_line_and_nothing_runs(ssh):  # noqa: F811
    client, live, store, m, _asked = ssh
    found, a, _e = declare(client, m, confirmed=store)
    registry = live.kernel.ports["bastion_sessions"]
    with terminal(client) as t:
        t.send(type="open", machine=found["id"], account=a)
        session = t.until("ready")["session"]
        t.shows("$ ")
        t.send(type="input", data="lent\r")  # l'écho de ce shell revient désormais en retard
        t.shows("\n$ ")

        later = client.portal.start_task_soon(lambda: registry.type(session, "echo jamais", 10, proposal=5))
        assert t.until("typing")["state"] == "typing"  # sa ligne est écrite, sans Entrée ; son écho n'est pas revenu
        t.send(type="input", data="x")  # la personne tape pendant ce temps
        assert typing_frames(t, "cancelled")[-1]["proposal"] == 5
        typed = later.result(10)
        assert typed.refused == BUSY and not typed.command
        t.send(type="close")
        t.until("closed")

    assert store.commands(session=session, who=HER, limit=20) == []
    assert m.entered == ["lent"]  # aucune Entrée de sa part : rien n'est parti


def test_cut_after_her_line_left_it_is_closed_on_what_the_screen_showed_and_may_still_run(ssh):  # noqa: F811
    client, live, store, m, _asked = ssh
    found, a, _e = declare(client, m, confirmed=store)
    registry = live.kernel.ports["bastion_sessions"]
    with terminal(client) as t:
        t.send(type="open", machine=found["id"], account=a)
        session = t.until("ready")["session"]
        t.shows("$ ")
        later = client.portal.start_task_soon(lambda: registry.type(session, "dormir 5", 30, proposal=6))
        t.shows("je dors")
        t.send(type="mika", cut=True)
        typed = later.result(10)
        assert typed.lost and typed.running and typed.command and not typed.refused and typed.output == "je dors"
        assert typing_frames(t, "done")[-1]["proposal"] == 6
        t.send(type="close")
        t.until("closed")

    (row,) = store.commands(session=session, who=HER, limit=20)
    assert row.id == typed.command and row.text == "dormir 5" and row.output == "je dors" and row.duration_us > 0


# ── le message du panneau, sa carte, qui en décide ──


def operator_person(client, live, username: str = "lea") -> str:
    """Un deuxième compte, opérateur (le mode pro) ; rend la clé de sa personne. La session reste la première."""
    account = client.portal.call(lambda: live.accounts.create(username, "un-mot-de-passe-long", operator=True,
                                                              full_name="Léa Martin"))
    return str(live.kernel.mind.frame().get(identity_c.PERSON(account.handle)) or account.handle)


def test_what_she_would_type_from_the_panel_goes_on_a_card_to_the_person_of_the_shell(ssh, world):  # noqa: F811
    client, live, store, m, _asked = ssh
    backend = world[2]
    found, a, _e = declare(client, m, level="accord", confirmed=store)
    lea = operator_person(client, live)
    post(client, f"/serveurs/machines/{found['id']}/partager", {"person": lea, "level": "connecter"})
    login(client, "lea")
    assert bind(client, found["id"]).status_code == 200
    with terminal(client) as t:
        t.send(type="open", machine=found["id"], account=a)
        ready = t.until("ready")
        session = ready["session"]
        assert ready["strand"] == STRAND
        t.shows("$ ")

        async def scripted(req: LLMRequest) -> LLMResponse:
            backend.calls.append(req)
            if req.role in ("reply", "pro") and not any(x.role == "tool" for x in req.messages):
                call = ToolCall("t1", "terminal_type", {"command": "reboot"})
                return LLMResponse("", tool_calls=(call,), stop="tool_use")
            return LLMResponse("Je te le demande. [EMOTION:happy:0.3]")

        backend.complete = scripted
        with client.websocket_connect(WS) as chat:
            chat.send_json({"type": "chat", "message": "redémarre-la", "client_msg_id": "m1", "mode": "pro",
                            "strand": STRAND, "terminal": session})
            asked = waiting(client, session, backend)
        item = next_accord(t)
        with client.websocket_connect(WS) as chat:  # une connexion qui s'ouvre reçoit ses cartes
            cards = next_approvals(chat)
        assert item["id"] == asked
        assert item["op"] == OP_TYPE and item["via_session"] == session and item["mine"]
        assert item["choices"] == ["accept", "refuse"]
        assert item["command"] == "reboot" and item["sensitive"] == ["reboot"]
        assert [c["op"] for c in cards] == [OP_TYPE] and cards[0]["id"] == asked

        thirty = post(client, f"/serveurs/accords/{item['id']}/decider", {"decision": "trente", "seen": item["digest"]})
        assert thirty.status_code == 400
        login(client, "adrien")  # le propriétaire de la machine : pas son shell, pas sa décision
        owner = post(client, f"/serveurs/accords/{item['id']}/decider", {"decision": "accept", "seen": item["digest"]})
        assert owner.status_code == 403
        login(client, "lea")
        refused = post(client, f"/serveurs/accords/{item['id']}/decider", {"decision": "refuse"})
        assert refused.status_code == 200, refused.text
        t.send(type="close")
        t.until("closed")
    assert "reboot" not in " ".join(m.entered)


def next_accord(t: Any, limit_s: float = 20.0) -> dict[str, Any]:
    """La première demande que la trame ``accords`` du terminal montre."""
    deadline = time.monotonic() + limit_s
    while time.monotonic() < deadline:
        items = t.until("accords")["items"]
        if items:
            return items[0]
    raise AssertionError("aucune demande dans la trame accords")


def next_approvals(chat: Any, limit: int = 50) -> list[dict[str, Any]]:
    """Les cartes que la trame ``approvals`` du chat montre."""
    for _ in range(limit):
        frame = chat.receive_json()
        if frame.get("type") == "approvals" and frame.get("items"):
            return frame["items"]
    raise AssertionError("aucune carte dans la trame approvals")
