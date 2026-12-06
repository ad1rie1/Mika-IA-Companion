"""Le terminal web (ADR 0331–0334) de bout en bout : le vrai serveur composé, son WebSocket
``/api/moi/serveurs/terminal``, ses vraies mains et le vrai client SSH, contre la machine lancée dans le processus des
tests (``tests/fixtures/ssh_servers.py`` : asyncssh, sans réseau).

- une clé d'hôte inconnue se montre et se confirme telle qu'elle a été vue, par qui administre la machine ;
- on tape, on lit, on change la taille ; une commande tapée se repère à l'écran ;
- Injecter tape la valeur d'une entrée du coffre côté serveur : rien de ce que le client reçoit ni l'enregistrement ne
  la porte ;
- Mika rebondit sur la session (son panneau, un repère à l'écran), « Couper Mika » le lui retire, la fermeture aussi ;
- le propriétaire ferme la session d'une autre personne ; en http hors du réseau local, refusé avant tout.
"""

from __future__ import annotations

import base64
import contextlib
import json
import time
from collections.abc import Iterator
from typing import Any

import pytest
from starlette.testclient import WebSocketDenialResponse
from starlette.websockets import WebSocketDisconnect

from mika.adapters.ssh.recorder import read_cast
from mika.adapters.ssh.routes import ServerRoute
from mika.contracts import runtime as rt
from mika.contracts.bastion import MASK, OP_RUN
from mika.ports.bastion import CONFIRMED, ON_SESSION, Order
from mika.ports.llm import LLMRequest, LLMResponse, ToolCall
from tests.fixtures.ssh_servers import PASSWORD, USER, Machines, serve_machines
from tests.protocol.test_moi_mail import API, login, post, second_person
from tests.protocol.test_moi_servers import account, entry, machine, me_of, servers  # noqa: F401 — fixture
from tests.protocol.test_web import WS, world  # noqa: F401 — fixture partagée

TERMINAL = "wss://localhost:8001" + API + "/serveurs/terminal"
#: le secret du compte sous les formes où il pourrait revenir
FORMS = (PASSWORD, base64.b64encode(PASSWORD.encode()).decode(), PASSWORD.encode().hex())


@pytest.fixture
def ssh(servers, tmp_path) -> Iterator[tuple[Any, Any, Any, Machines, list[bool | str]]]:  # noqa: F811
    """La machine SSH de test, sur la boucle du serveur ; la route serveur de ses mains ne refuse pas son port, et
    garde ce qu'on lui a permis du réseau local (``local_ok`` : ``"tout"``, ``"prive"`` ou rien)."""
    client, live, store, _vault = servers
    asked: list[bool | str] = []

    def route(ok: bool | str) -> ServerRoute:
        asked.append(ok)
        return ServerRoute(local_ok=ok, server_ports=())

    live.kernel.ports["bastion_hands"].route = route
    with client.portal.wrap_async_context_manager(serve_machines(tmp_path / "ssh")) as m:
        yield client, live, store, m, asked


def declare(client, m: Machines, *, level: str = "seule", confirmed: Any = None) -> tuple[dict, int, dict]:
    """La machine A, son compte (le mot de passe de la machine, dans le coffre) ; sa clé d'hôte confirmée d'avance si
    ``confirmed`` est la base."""
    e = entry(client, name="Compte de la machine", key="machine", secret=PASSWORD, login=USER)
    found = machine(client, name="Machine témoin", key="temoin", host=m.a.host, port=m.a.port, level=level)
    a = account(client, found, e)
    if confirmed is not None:
        confirmed.saw_host_key(found["id"], m.a.algorithm, m.a.fingerprint)
        confirmed.confirm_host_key(found["id"], m.a.fingerprint, me_of(client))
    return found, a, e


class Screen:
    """Ce qu'un terminal reçoit, gardé en entier (pour y chercher un secret), et lu jusqu'à une trame ou un texte."""

    def __init__(self, ws: Any) -> None:
        self.ws = ws
        self.frames: list[dict[str, Any]] = []

    def next(self) -> dict[str, Any]:
        frame = self.ws.receive_json()
        self.frames.append(frame)
        return frame

    def until(self, kind: str, limit: int = 400) -> dict[str, Any]:
        for _ in range(limit):
            frame = self.next()
            if frame["type"] == kind:
                return frame
        raise AssertionError(f"pas de trame {kind} : {[f['type'] for f in self.frames[-20:]]}")

    def shows(self, text: str, limit: int = 400) -> str:
        """L'écran reçu depuis maintenant, jusqu'à ce qu'il montre ``text``."""
        seen = ""
        for _ in range(limit):
            frame = self.next()
            if frame["type"] == "output":
                seen += frame["data"]
                if text in seen:
                    return seen
        raise AssertionError(f"l'écran ne montre pas {text!r} : {seen[-300:]!r}")

    def send(self, **frame: Any) -> None:
        self.ws.send_json(frame)

    def text(self) -> str:
        return json.dumps(self.frames, ensure_ascii=False)


@contextlib.contextmanager
def terminal(client, **headers: str) -> Iterator[Screen]:
    with client.websocket_connect(TERMINAL, headers=dict(headers)) as ws:
        yield Screen(ws)


def clean(*texts: str) -> None:
    for text in texts:
        for form in FORMS:
            assert form not in text


def recording(store, session: int) -> str:
    return json.dumps(read_cast(store.recording_path(session)).events, ensure_ascii=False)


# ── ouvrir, taper, lire, injecter, fermer ──


def test_a_terminal_confirms_the_host_key_then_types_reads_resizes_injects_and_closes(ssh):
    client, _live, store, m, asked = ssh
    found, a, e = declare(client, m)
    with terminal(client) as t:
        t.send(type="open", machine=found["id"], account=a, cols=100, rows=30)
        key = t.until("host_key")
        assert key["fingerprint"] == m.a.fingerprint and key["can_confirm"] and key["state"] == "a_confirmer"
        t.send(type="host_key", machine=found["id"], fingerprint="SHA256:" + "Z" * 43)
        assert t.until("error")["code"] == "empreinte"  # pas celle montrée : rien n'est confirmé
        t.send(type="host_key", machine=found["id"], fingerprint=key["fingerprint"])
        ready = t.until("ready")
        session = ready["session"]
        assert ready["account"] == {"id": a, "user": USER} and ready["route"] == "serveur"
        assert ready["host_key"]["fingerprint"] == m.a.fingerprint and ready["mika"]["level"] == "seule"
        assert store.host_keys(found["id"])[0].state == CONFIRMED
        assert "terminal xterm-256color 100x30" in t.shows("$ ")

        t.send(type="input", data="echo bonjour\r")
        t.shows("bonjour")
        t.send(type="resize", cols=120, rows=40)
        t.shows("nouvelle taille 120x40")

        t.send(type="entries")
        items = t.until("entries")["items"]
        assert [(i["id"], i["name"]) for i in items] == [(e["id"], "Compte de la machine")]
        t.send(type="inject", entry=e["id"])
        assert t.until("injected") == {"type": "injected", "entry": e["id"], "name": "Compte de la machine"}
        t.send(type="input", data="\r")
        t.send(type="input", data="secret\r")  # la machine écrit le mot de passe en clair à l'écran
        assert MASK in t.shows(MASK + "\r\n$ ")
        t.send(type="inject", entry=999_999)
        assert t.until("error")["code"] == "entree"

        t.send(type="input", data="exit\r")
        closed = t.until("closed")
        with pytest.raises(WebSocketDisconnect):
            t.next()
    assert closed == {"type": "closed", "session": session, "reason": "fin du shell", "by": None, "exit_status": 0}
    assert asked == ["tout", "tout"]  # Adrien est opérateur : le réseau local permis, avant la clé confirmée et après
    s = store.session(session)
    assert s.ended and s.exits == (0,) and s.origin == "terminal" and s.recording
    spotted = [c.text for c in store.commands(session=session, limit=20)]
    # la ligne injectée puis Entrée se repère aussi, masquée ; « secret », tapée d'avance, sous l'invite connue
    assert spotted == ["exit", "secret", MASK, "echo bonjour"]
    assert all(c.source == "reperee" for c in store.commands(session=session))
    screen = recording(store, session)
    assert "nouvelle taille 120x40" in screen and "Compte de la machine" in screen
    clean(t.text(), screen, client.get(API + f"/serveurs/sessions/{session}").text,
          client.get(API + f"/serveurs/sessions/{session}/ecran").text)
    replay = client.get(API + f"/serveurs/sessions/{session}/ecran").json()
    assert replay["complete"] and not replay["open"] and replay["header"]["width"] == 100
    assert any(kind == "r" and data == "120x40" for _t, kind, data in replay["events"])
    used = client.get(API + f"/coffre/entrees/{e['id']}/historique").json()["items"]
    assert any(i["action"] == "envoyee" and i["host"] == m.a.host for i in used)  # l'usage, à son historique


# ── Mika rebondit, on la coupe ──


def test_mika_bounces_on_the_session_is_cut_given_back_and_loses_it_when_it_closes(ssh):
    client, live, store, m, _asked = ssh
    found, a, _e = declare(client, m, confirmed=ssh[2])
    hands, registry = live.kernel.ports["bastion_hands"], live.kernel.ports["bastion_sessions"]

    def her(session: int) -> Any:
        order = Order(machine=found["id"], op=OP_RUN, account=a, origin=ON_SESSION, person=me_of(client),
                      command="echo coucou", via_session=session, approved=True)
        return client.portal.call(hands.act, live.kernel.mind.frame(), order)

    with terminal(client) as t:
        t.send(type="open", machine=found["id"], account=a, cols=80, rows=24)
        session = t.until("ready")["session"]
        t.shows("$ ")
        assert registry.get(session) is not None and not registry.get(session).cut
        done = her(session)
        assert done.ok and done.exit_status == 0
        started, finished = t.until("panel")["line"], t.until("panel")["line"]
        assert started["command"] == finished["command"] and started["text"] == "echo coucou" and not started["done"]
        assert finished["done"] and finished["exit_status"] == 0 and "coucou" in finished["output"]
        hers = store.session(started["session"])
        assert hers.who == "elle" and hers.via_session == session and hers.origin == ON_SESSION

        t.send(type="mika", cut=True)
        assert t.until("mika")["cut"]
        assert registry.get(session).cut and not her(session).ok
        t.send(type="mika", cut=False)
        assert not t.until("mika")["cut"]
        assert her(session).ok
        t.send(type="close")
        assert t.until("closed")["reason"] == "terminal fermé"
    assert registry.get(session) is None and not her(session).ok  # la session fermée ne lui prête plus rien
    screen = recording(store, session)
    assert "echo coucou" in screen  # le repère de son rebond, sur l'écran de la personne
    assert store.session(session).ended


# ── qui ouvre, qui ferme ──


def test_a_share_connects_without_confirming_a_key_and_the_owner_closes_its_session(ssh):
    client, live, store, m, asked = ssh
    lea = second_person(client, live)
    found, a, _e = declare(client, m)
    post(client, f"/serveurs/machines/{found['id']}/partager", {"person": lea, "level": "connecter"})
    cookie = client.portal.call(lambda: live.accounts.open_session(live.accounts.by_name("lea")[0]))
    with terminal(client, cookie=f"sessionid={cookie}") as t:
        t.send(type="open", machine=found["id"], account=a)
        key = t.until("host_key")
        assert not key["can_confirm"] and key["owner"]["key"] == me_of(client)  # « à confirmer par » lui
        assert t.until("error")["code"] == "cle_inconnue"
    assert store.sessions(machine=found["id"]) == []

    store.confirm_host_key(found["id"], m.a.fingerprint, me_of(client))
    with terminal(client, cookie=f"sessionid={cookie}") as t:
        t.send(type="open", machine=found["id"], account=a)
        session = t.until("ready")["session"]
        t.shows("$ ")
        login(client, "lea")
        mine = client.get(API + "/serveurs").json()["open"]
        assert [o["session"] for o in mine] == [session]
        login(client, "adrien")
        opened = client.get(API + f"/serveurs/machines/{found['id']}").json()["open_sessions"]
        assert [(o["session"], o["who"]["key"]) for o in opened] == [(session, lea)]
        live_screen = client.get(API + f"/serveurs/sessions/{session}/ecran").json()  # ADR 0334 : relue ouverte
        assert live_screen["open"] and not live_screen["complete"]
        assert "terminal xterm-256color 80x24" in "".join(d for _t, k, d in live_screen["events"] if k == "o")
        closed = post(client, f"/serveurs/sessions/{session}/fermer", {"reason": "maintenance"})
        assert closed.status_code == 200, closed.text
        said = t.until("closed")
    assert said["reason"] == "maintenance" and said["by"]["key"] == me_of(client)
    s = store.session(session)
    assert s.ended and s.who == lea and s.closed_by == me_of(client)
    assert asked[-1] == "tout"  # la machine d'un opérateur : le réseau local permis à qui elle est partagée


def test_only_the_owner_confirms_a_host_key_even_for_who_administers_it(ssh):
    """ADR 0331 : les secrets du propriétaire ne partent que vers l'hôte qu'il a confirmé — qui administre voit la
    clé « à confirmer par » lui, et sa confirmation est refusée."""
    client, live, store, m, _asked = ssh
    lea = second_person(client, live)
    found, a, _e = declare(client, m)
    post(client, f"/serveurs/machines/{found['id']}/partager", {"person": lea, "level": "administrer"})
    cookie = client.portal.call(lambda: live.accounts.open_session(live.accounts.by_name("lea")[0]))
    with terminal(client, cookie=f"sessionid={cookie}") as t:
        t.send(type="open", machine=found["id"], account=a)
        key = t.until("host_key")
        assert not key["can_confirm"] and key["owner"]["key"] == me_of(client)
        t.send(type="host_key", machine=found["id"], fingerprint=key["fingerprint"])
        assert t.until("error")["code"] in ("cle_inconnue", "cle_hote")
    assert store.expected_host_key(found["id"]) == "" and store.sessions(machine=found["id"]) == []


def test_a_terminal_closes_when_its_access_goes(ssh):
    """Un terminal ouvert ne survit pas à l'accès qui l'a ouvert : un partage retiré, un compte retiré, une
    déconnexion (revérifiée au rythme du direct) ferment la session aussitôt, avec leur raison."""
    client, live, store, m, _asked = ssh
    lea = second_person(client, live)
    found, a, _e = declare(client, m, confirmed=store)
    terminals = live.kernel.ports["bastion_terminals"]

    def opened(cookie: str) -> Any:
        return terminal(client, cookie=f"sessionid={cookie}")

    def lea_cookie() -> str:
        return client.portal.call(lambda: live.accounts.open_session(live.accounts.by_name("lea")[0]))

    post(client, f"/serveurs/machines/{found['id']}/partager", {"person": lea, "level": "connecter"})
    with opened(lea_cookie()) as t:
        t.send(type="open", machine=found["id"], account=a)
        t.until("ready")
        post(client, f"/serveurs/machines/{found['id']}/partager", {"person": lea, "level": ""})
        assert t.until("closed")["reason"] == "accès retiré"

    post(client, f"/serveurs/machines/{found['id']}/partager", {"person": lea, "level": "administrer"})
    with opened(lea_cookie()) as t:
        t.send(type="open", machine=found["id"], account=a)
        t.until("ready")
        store.drop_account(a)  # une écriture de la base, d'où qu'elle vienne (la console comprise)
        assert t.until("closed")["reason"] == "accès retiré"

    a = account(client, found, entry(client, name="Encore", key="encore", secret=PASSWORD, login=USER))
    cookie = lea_cookie()
    with opened(cookie) as t:
        t.send(type="open", machine=found["id"], account=a)
        t.until("ready")
        client.portal.call(lambda: live.accounts.close_session(cookie))
        client.portal.call(lambda: terminals.recheck(credentials=True))  # ce que fait sa veille toutes les 10 s
        assert t.until("closed")["reason"] == "compte déconnecté"
    assert all(s.ended for s in store.sessions(machine=found["id"]))


def test_the_local_network_is_refused_to_a_machine_no_operator_opened(ssh):
    client, live, store, m, asked = ssh
    second_person(client, live)
    login(client, "lea")
    found, a, _e = declare(client, m, confirmed=store)
    with terminal(client) as t:
        t.send(type="open", machine=found["id"], account=a)
        assert t.until("error")["code"] == "route"
    assert asked == [""]
    other = machine(client, name="Autre", key="autre")
    with terminal(client) as t:  # une machine qu'elle n'a pas, un compte qui n'est pas d'elle
        t.send(type="open", machine=other["id"] + 1000, account=a)
        assert t.until("error")["code"] == "machine"
    with terminal(client) as t:
        t.send(type="open", machine=other["id"], account=a)
        assert t.until("error")["code"] == "compte"
    with terminal(client) as t:
        t.send(type="input", data="ls\r")
        assert t.until("error")["code"] == "illisible"


# ── le transport ──


def test_http_outside_the_local_network_is_refused_before_anything(ssh):
    client, *_ = ssh
    with pytest.raises(WebSocketDenialResponse) as refused:
        with client.websocket_connect(TERMINAL.replace("wss://", "ws://")):
            pass
    assert refused.value.status_code == 403 and refused.value.json()["code"] == "insecure_transport"
    with pytest.raises(WebSocketDisconnect) as foreign:
        with client.websocket_connect(TERMINAL, headers={"origin": "https://ailleurs.example"}):
            pass
    assert foreign.value.code == 1008
    origin = client.headers.pop("Origin")
    try:  # un cookie sans ``Origin`` ne vient pas d'un navigateur : il ne vaut rien (CSWSH)
        with client.websocket_connect(TERMINAL) as ws, pytest.raises(WebSocketDisconnect) as no_origin:
            ws.receive_json()
    finally:
        client.headers["Origin"] = origin
    assert no_origin.value.code == 4401
    client.cookies.delete("sessionid")
    with client.websocket_connect(TERMINAL) as ws, pytest.raises(WebSocketDisconnect) as nobody:
        ws.receive_json()
    assert nobody.value.code == 4401


# ── ses demandes d'accord, dans le terminal ──


def waiting(client, session: int, backend: Any, limit_s: float = 20.0) -> int:
    """Sa demande d'accord qui passe par cette session, une fois là (le modèle répond sur la boucle du serveur)."""
    for _ in range(int(limit_s / 0.1)):
        items = client.get(API + f"/serveurs/accords?session={session}").json()["items"]
        if items:
            return items[0]["id"]
        time.sleep(0.1)
    calls = [(c.role, [x.role for x in c.messages][-3:], [getattr(tl, "name", tl) for tl in (c.tools or ())][:40])
             for c in backend.calls]
    raise AssertionError(f"aucune demande d'accord : {calls}")


def test_her_request_through_the_session_shows_in_the_terminal_and_only_the_owner_decides(ssh, world):  # noqa: F811
    client, live, store, m, _asked = ssh
    backend = world[2]
    lea = second_person(client, live)
    found, a, _e = declare(client, m, level="accord", confirmed=store)
    post(client, f"/serveurs/machines/{found['id']}/partager", {"person": lea, "level": "administrer"})
    with terminal(client) as t:
        t.send(type="open", machine=found["id"], account=a)
        session = t.until("ready")["session"]
        assert t.until("accords")["items"] == []  # juste après ``ready`` : rien n'attend encore
        t.shows("$ ")

        async def scripted(req: LLMRequest) -> LLMResponse:
            backend.calls.append(req)
            if req.role in ("reply", "pro") and not any(x.role == "tool" for x in req.messages):
                call = ToolCall("t1", "server_run", {"machine": "temoin", "command": "echo accord", "session": session})
                return LLMResponse("", tool_calls=(call,), stop="tool_use")
            return LLMResponse("Je te le demande. [EMOTION:happy:0.3]")

        backend.complete = scripted
        with client.websocket_connect(WS) as chat:
            chat.send_json({"type": "chat", "message": "lance echo sur la machine", "client_msg_id": "m1"})
            asked = waiting(client, session, backend)
        (item,) = t.until("accords")["items"]
        assert item["id"] == asked
        assert item["via_session"] == session and item["mine"] and item["choices"] == ["accept", "trente", "refuse"]
        assert "echo accord" in item["text"] and item["machine"]["id"] == found["id"]
        listed = client.get(API + f"/serveurs/accords?session={session}").json()["items"]
        assert [x["id"] for x in listed] == [item["id"]]
        assert client.get(API + "/serveurs").json()["todo"][0]["kind"] == "accord"

        login(client, "lea")  # elle administre la machine : un accord reste au propriétaire
        assert client.get(API + "/serveurs/accords").json()["items"] == []
        assert post(client, f"/serveurs/accords/{item['id']}/decider",
                    {"decision": "accept", "seen": item["digest"]}).status_code == 404
        login(client, "adrien")
        assert post(client, f"/serveurs/accords/{item['id']}/decider", {"decision": "accept"}).status_code == 400
        mark = len(t.frames)
        done = post(client, f"/serveurs/accords/{item['id']}/decider", {"decision": "accept", "seen": item["digest"]})
        assert done.status_code == 200 and done.json()["status"] == "approved", done.text
        line = t.until("panel")["line"]
        assert line["text"] == "echo accord"
        if not any(f["type"] == "accords" for f in t.frames[mark:]):
            t.until("accords")
        assert [f["items"] for f in t.frames[mark:] if f["type"] == "accords"] == [[]]  # la carte part du terminal

        with client.websocket_connect(WS) as chat:  # elle redemande ; « Couper Mika » refuse ce qu'elle attendait
            chat.send_json({"type": "chat", "message": "lance encore", "client_msg_id": "m2"})
            again = waiting(client, session, backend)
        assert again != item["id"]
        mark = len(t.frames)
        t.send(type="mika", cut=True)
        assert t.until("mika")["cut"]
        if not any(f["type"] == "accords" and not f["items"] for f in t.frames[mark:]):
            t.until("accords")
        assert client.get(API + "/serveurs/accords").json()["items"] == []
        refused = live.kernel.mind.frame().state("bastion").requests[again]
        assert refused.status != rt.WAITING
        t.send(type="close")
        t.until("closed")
    clean(t.text())
