"""Son navigateur, par le vrai serveur composé (ADR 0402) : la porte ``/api/navigateur`` et son espace.

- la porte n'admet qu'une extension, avec la clé de sa personne, dans le premier message, en https (ou du réseau
  local) ; une page web, une clé inconnue, une présentation illisible ou en retard sont refusées par leur code ;
- une clé neuve ou retirée coupe le navigateur que l'ancienne avait branché ; la clé n'est montrée qu'à sa création ;
- chacun ne voit que le sien ; ce que l'extension redit se voit tout de suite, et le direct le dit à sa personne ;
- ses sites se règlent dans son espace, et l'extension les reçoit ; ce qui arrête Mika l'y attend ;
- la main sur un onglet : à une personne connectée, jamais en clair ni d'un autre site, sur son navigateur à elle ; la
  session finie, elle la perd ; rien de ce qui passe n'est gardé ;
- une demande de Mika fait l'aller-retour jusqu'à l'extension.
"""

from __future__ import annotations

import io
import json
import time
import zipfile

import pytest
from starlette.websockets import WebSocketDisconnect

from mika.app.domains.browser import door as door_module
from mika.app.domains.browser import hand as hand_module
from mika.contracts.browser import DESK, PORT
from mika.ports.browser import OPEN, READ
from tests.protocol.test_moi_changes import SETTLED_S, changes, lea_session, received
from tests.protocol.test_moi_mail import API, login, post, second_person
from tests.protocol.test_moi_servers import me_of
from tests.protocol.test_web import ORIGIN, WS, bootstrap, csrf, world  # noqa: F401 — fixture partagée

DOOR = "wss://localhost:8001/api/navigateur"
EXTENSION = "chrome-extension://abcdefghijklmnopabcdefghijklmnop"
HAND = "wss://localhost:8001/api/moi/navigateur/main"
HELLO = {"type": "hello", "version": "0.1.0", "browser": "Google Chrome 143", "paused": False}
SHOP = "https://boutique.fr/x"


@pytest.fixture
def you(world):  # noqa: F811
    client, live, _ = world
    bootstrap(client)
    return client, live


def fresh_key(client) -> str:
    r = post(client, "/navigateur/key", {})
    assert r.status_code == 200, r.text
    return r.json()["key"]


def plug(client, *, origin: str = EXTENSION, door: str = DOOR):
    return client.websocket_connect(door, headers={"origin": origin})


def code_of(ws) -> int:
    with pytest.raises(WebSocketDisconnect) as closed:
        ws.receive_json()
    return closed.value.code


def refused(client, first: object = None, **how) -> int:
    """Le code par lequel la porte refuse, une fois ``first`` envoyé."""
    with plug(client, **how) as ws:
        if first is not None:
            ws.send_text(first if isinstance(first, str) else json.dumps(first))
        return code_of(ws)


def state(client) -> dict:
    r = client.get(API + "/navigateur")
    assert r.status_code == 200, r.text
    return r.json()


def settled(client, seen) -> dict:
    """L'état, une fois que le serveur a lu ce que l'extension vient de dire."""
    for _ in range(200):
        got = state(client)
        if seen(got):
            return got
        time.sleep(0.01)
    raise AssertionError(got)


# ── la porte ──────────────────────────────────────────────────────────────


def test_an_extension_with_your_key_is_your_browser(you):
    client, live = you
    key = fresh_key(client)
    assert state(client)["browser"] is None
    with plug(client) as ws:
        ws.send_json({**HELLO, "key": key})
        welcome = ws.receive_json()
        assert welcome["type"] == "welcome" and welcome["name"] and welcome["language"] == "fr"
        assert welcome["sites"] == {"all": False, "hosts": []}
        seen = state(client)["browser"]
        assert (seen["version"], seen["browser"], seen["paused"]) == ("0.1.0", "Google Chrome 143", False)
        assert seen["since"] > 0
        ws.send_json({"type": "state", "paused": True})
        assert settled(client, lambda s: s["browser"]["paused"])["browser"]["version"] == "0.1.0"
    assert settled(client, lambda s: s["browser"] is None)["key"]["hint"] == key[:8]


def test_what_mika_asks_goes_to_the_extension_and_back(you):
    client, live = you
    key = fresh_key(client)
    person = me_of(client)
    assert post(client, "/navigateur/sites", {"all": True, "hosts": []}).status_code == 200
    with plug(client) as ws:
        ws.send_json({**HELLO, "key": key})
        ws.receive_json()
        asked = client.portal.start_task_soon(live.kernel.ports[PORT].ask, person, READ, {"tab": 3})
        frame = ws.receive_json()
        assert frame == {"type": "do", "id": 1, "action": "read", "args": {"tab": 3}}
        ws.send_json({"type": "done", "id": frame["id"], "ok": True, "page": {
            "tab": 3, "url": SHOP, "text": "Bonjour", "end": 7, "total": 7}})
        assert asked.result(timeout=5).page.text == "Bonjour"


@pytest.mark.parametrize("first, code", [
    ({**HELLO, "key": "mkn_" + "x" * 40}, 4401), ({**HELLO, "key": 12}, 4401), (HELLO, 4401),
    ({**HELLO, "key": "mkn_\ud800" + "x" * 40}, 4401), ("pas du json", 4400), ({"type": "done"}, 4400),
    ('{"type":"hello","x":"' + "x" * 70_000 + '"}', 4400)])
def test_a_stranger_is_refused_with_its_code(you, first, code):
    client, _live = you
    fresh_key(client)
    assert refused(client, first) == code


def test_a_web_page_is_refused_before_it_says_anything(you):
    client, _live = you
    assert refused(client, origin="http://localhost:8001") == 1008
    assert refused(client, origin="https://exemple.fr") == 1008


def test_it_never_goes_in_clear_over_the_internet(you, monkeypatch):
    client, _live = you
    monkeypatch.setattr(door_module, "secure_transport", lambda ws: False)
    assert refused(client) == 4403


def test_who_says_nothing_is_cut(you, monkeypatch):
    client, _live = you
    monkeypatch.setattr(door_module, "HELLO_S", 0.05)
    assert refused(client) == 4408


def test_too_many_wrong_keys_and_the_address_waits(you):
    client, _live = you
    wrong = {**HELLO, "key": "mkn_" + "x" * 40}
    assert [refused(client, wrong) for _ in range(door_module.FAILURES)] == [4401] * door_module.FAILURES
    assert refused(client, {**HELLO, "key": fresh_key(client)}) == 4429


def test_an_unreadable_frame_closes_the_line(you):
    client, _live = you
    key = fresh_key(client)
    for raw in ("pas du json", b"x" * (3 * 1024 * 1024 + 1)):
        with plug(client) as ws:
            ws.send_json({**HELLO, "key": key})
            ws.receive_json()
            ws.send_text(raw) if isinstance(raw, str) else ws.send_bytes(raw)
            assert code_of(ws) == 4400


# ── sa clé ────────────────────────────────────────────────────────────────


def test_a_new_key_cuts_what_the_old_one_had_opened(you):
    client, _live = you
    old = fresh_key(client)
    with plug(client) as ws:
        ws.send_json({**HELLO, "key": old})
        ws.receive_json()
        fresh = fresh_key(client)
        assert code_of(ws) == 4401
    assert refused(client, {**HELLO, "key": old}) == 4401
    with plug(client) as ws:
        ws.send_json({**HELLO, "key": fresh})
        assert ws.receive_json()["type"] == "welcome"
        assert post(client, "/navigateur/revoke", {}).status_code == 200
        assert code_of(ws) == 4401
    assert state(client)["key"] is None and post(client, "/navigateur/revoke", {}).status_code == 409


def test_a_second_browser_takes_the_place_of_the_first(you):
    client, _live = you
    key = fresh_key(client)
    with plug(client) as first:
        first.send_json({**HELLO, "key": key})
        first.receive_json()
        with plug(client) as second:
            second.send_json({**HELLO, "key": key, "browser": "Edge 143"})
            assert second.receive_json()["type"] == "welcome"
            assert code_of(first) == 4409
            assert state(client)["browser"]["browser"] == "Edge 143"


def test_the_key_is_shown_once_and_kept_nowhere(you, tmp_path):
    client, live = you
    key = fresh_key(client)
    assert key.startswith("mkn_") and key not in client.get(API + "/navigateur").text
    assert not any(key in str(live.kernel.mind.decode(e)) for e in live.kernel.mind.store.read())
    kept = [p for p in (tmp_path / "data").rglob("*") if p.is_file() and key.encode() in p.read_bytes()]
    assert kept == []


# ── à chacun le sien ──────────────────────────────────────────────────────


def test_each_person_sees_only_hers(you):
    client, live = you
    second_person(client, live)
    mine = fresh_key(client)
    with plug(client) as ws:
        ws.send_json({**HELLO, "key": mine})
        ws.receive_json()
        assert state(client)["owner"] is True
        login(client, "lea")
        hers = state(client)
        assert hers["browser"] is None and hers["key"] is None and hers["owner"] is False
        assert post(client, "/navigateur/revoke", {}).status_code == 409  # la clé d'un autre ne se touche pas
        theirs = fresh_key(client)
        with plug(client) as other:
            other.send_json({**HELLO, "key": theirs, "browser": "Brave 143"})
            other.receive_json()
            assert state(client)["browser"]["browser"] == "Brave 143"
            login(client, "adrien")
            assert state(client)["browser"]["browser"] == "Google Chrome 143"


def test_forgetting_someone_cuts_her_browser_and_drops_her_key(you):
    client, live = you
    key, person = fresh_key(client), me_of(client)
    post(client, "/navigateur/sites", {"all": False, "hosts": ["boutique.fr"]})
    with plug(client) as ws:
        ws.send_json({**HELLO, "key": key})
        ws.receive_json()
        gone = client.portal.call(live.kernel.forget, f"personne:{person}")
        assert code_of(ws) == 4401
    assert gone[PORT] + gone[DESK] >= 1
    assert refused(client, {**HELLO, "key": key}) == 4401
    assert live.kernel.ports[DESK].sites(person).hosts == ()


def test_it_needs_a_session(world):  # noqa: F811
    client, _live, _ = world
    bootstrap(client)
    client.cookies.clear()
    assert client.get(API + "/navigateur").status_code == 401
    assert client.get(API + "/navigateur/extension").status_code == 401


def test_the_live_wire_says_it_to_its_person_alone(you):
    client, live = you
    key = fresh_key(client)
    session = lea_session(client, live)
    with client.websocket_connect(WS) as page, \
            client.websocket_connect(WS, headers={"cookie": f"sessionid={session}"}) as lea:
        time.sleep(SETTLED_S)
        received(page, 1), received(lea, 1)
        with plug(client) as ws:
            ws.send_json({**HELLO, "key": key})
            ws.receive_json()
            time.sleep(SETTLED_S)
            his, hers = changes(received(page, 2)), changes(received(lea, 2))
    assert {"topic": "navigateur"} in his and hers == []


def test_the_extension_is_downloaded_as_the_server_has_it(you):
    client, _live = you
    r = client.get(API + "/navigateur/extension")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        manifest = json.loads(z.read("mika-navigateur/manifest.json"))
        assert not [n for n in z.namelist() if "/tests/" in n]
    assert manifest["version"] == state(client)["extension"]["version"]


# ── ses sites, et ce qui arrête Mika ──────────────────────────────────────


def test_your_sites_are_set_in_your_space_and_the_extension_learns_them(you):
    client, _live = you
    key = fresh_key(client)
    with plug(client) as ws:
        ws.send_json({**HELLO, "key": key})
        ws.receive_json()
        said = post(client, "/navigateur/sites", {"all": False, "hosts": [
            "https://www.boutique.fr/panier", "boutique.fr", "Autre.fr"]})
        assert said.json()["sites"] == {"all": False, "hosts": ["autre.fr", "boutique.fr"]} == state(client)["sites"]
        assert ws.receive_json() == {"type": "sites", "all": False, "hosts": ["autre.fr", "boutique.fr"]}
        assert post(client, "/navigateur/allow", {"host": "banque.fr"}).status_code == 200
        assert ws.receive_json()["hosts"] == ["autre.fr", "banque.fr", "boutique.fr"]
        assert post(client, "/navigateur/sites", {"all": True, "hosts": ["autre.fr"]}).status_code == 200
        assert ws.receive_json() == {"type": "sites", "all": True, "hosts": ["autre.fr"]}


@pytest.mark.parametrize("path, body", [
    ("sites", {"all": False, "hosts": ["boutique.fr", "pas un site"]}), ("sites", {"all": True}),
    ("sites", {"all": True, "hosts": ["a.fr"] * 201}), ("sites", {"all": True, "hosts": [4]}),
    ("allow", {}), ("allow", {"host": "localhost"})])
def test_an_unreadable_site_changes_nothing(you, path, body):
    client, _live = you
    post(client, "/navigateur/sites", {"all": False, "hosts": ["autre.fr"]})
    assert post(client, f"/navigateur/{path}", body).status_code == 400
    assert state(client)["sites"] == {"all": False, "hosts": ["autre.fr"]}


def test_what_stops_her_is_there_until_you_settle_it(you):
    client, live = you
    key = fresh_key(client)
    with plug(client) as ws:
        ws.send_json({**HELLO, "key": key})
        ws.receive_json()
        for host in ("banque.fr", "autre.fr"):
            client.portal.call(live.kernel.ports[PORT].ask, me_of(client), OPEN, {"url": f"https://{host}/"})
        first, second = state(client)["stuck"]
        assert (first["key"], first["kind"], first["host"], first["tab"]) == ("site:banque.fr", "site", "banque.fr", 0)
        assert first["since"] > 0
        post(client, "/navigateur/allow", {"host": "banque.fr"})
        assert state(client)["stuck"] == [second]
        post(client, "/navigateur/settle", {"key": second["key"]})
        assert state(client)["stuck"] == [] and state(client)["sites"]["hosts"] == ["banque.fr"]


# ── la main sur un onglet ─────────────────────────────────────────────────

PICTURE = (12).to_bytes(4, "big") + (800).to_bytes(2, "big") + (600).to_bytes(2, "big") + (1).to_bytes(4, "big") + \
    b"\xff\xd8\xff\xe0secret"


def take(client, **headers):
    """Sa fenêtre (l'origine est celle du client web)."""
    return client.websocket_connect(HAND, headers=headers)


def held(ws, page) -> None:
    """L'extension prête l'onglet 12 à la fenêtre de la personne."""
    frame = ws.receive_json()
    assert (frame["action"], frame["args"]) == ("hold", {"tab": 0})
    ws.send_json({"type": "holding", "tab": 12, "url": SHOP, "title": "La boutique", "tabs": []})
    ws.send_json({"type": "done", "id": frame["id"], "ok": True})
    assert page.receive_json()["tab"] == 12


def given_back(ws) -> None:
    frame = ws.receive_json()
    assert frame["action"] == "release"
    ws.send_json({"type": "done", "id": frame["id"], "ok": True})


def test_you_see_the_tab_and_act_in_it_from_anywhere(you, tmp_path):
    client, live = you
    key = fresh_key(client)
    with plug(client) as ws:
        ws.send_json({**HELLO, "key": key})
        ws.receive_json()
        with take(client) as page:
            page.send_json({"type": "open", "tab": 0})
            held(ws, page)
            ws.send_bytes(PICTURE)
            assert page.receive_bytes() == PICTURE
            page.send_json({"type": "seen", "seq": 1})
            page.send_json({"type": "hand", "tab": 12, "events": [{"t": "text", "text": "monmotdepasse"}, {"t": "eval"}]})
            page.send_json({"type": "hand", "events": "non"})
            page.send_json({"type": "go", "how": "https://ailleurs.fr"})
            page.send_json({"type": "go", "how": "back"})
            assert [ws.receive_json() for _ in range(3)] == [
                {"type": "seen", "seq": 1},
                {"type": "hand", "tab": 12, "events": [{"t": "text", "text": "monmotdepasse"}]},
                {"type": "go", "how": "back"}]
            page.close()
            given_back(ws)
    said = [str(live.kernel.mind.decode(e)) for e in live.kernel.mind.store.read()]
    assert not any("monmotdepasse" in s or "boutique.fr" in s for s in said)
    kept = [p for p in (tmp_path / "data").rglob("*") if p.is_file()
            and (b"monmotdepasse" in p.read_bytes() or b"\xff\xd8\xff\xe0secret" in p.read_bytes())]
    assert kept == []


def test_the_window_says_why_it_ends(you):
    client, _live = you
    with take(client) as page:
        page.send_json({"type": "open"})
        assert page.receive_json() == {"type": "end", "why": "away"}
    key = fresh_key(client)
    with plug(client) as ws:
        ws.send_json({**HELLO, "key": key})
        ws.receive_json()
        with take(client) as page:
            page.send_json({"type": "open", "tab": 0})
            held(ws, page)
            ws.send_json({"type": "dropped", "why": "cancelled"})
            assert page.receive_json() == {"type": "end", "why": "cancelled"}


def test_the_hand_goes_with_your_session(you, monkeypatch):
    client, live = you
    monkeypatch.setattr(hand_module, "CHECK_S", 0.02)
    key = fresh_key(client)
    with plug(client) as ws:
        ws.send_json({**HELLO, "key": key})
        ws.receive_json()
        with take(client) as page:
            page.send_json({"type": "open", "tab": 0})
            held(ws, page)
            assert client.get("/auth/logout", headers=csrf(client)).status_code == 200
            assert page.receive_json() == {"type": "end", "why": "signed_out"}
            given_back(ws)


def test_the_hand_is_refused_to_a_stranger_another_site_or_in_clear(you, monkeypatch):
    client, _live = you
    with pytest.raises(WebSocketDisconnect) as elsewhere, take(client, origin="https://exemple.fr"):
        pass
    assert elsewhere.value.code == 1008
    with monkeypatch.context() as m:
        m.setattr(hand_module, "secure_transport", lambda ws: False)
        with take(client) as page:
            assert code_of(page) == 4403
    client.headers.pop("Origin")
    with take(client) as page:  # une session sans origine : pas un navigateur
        assert code_of(page) == 4401
    client.headers["Origin"] = ORIGIN
    client.cookies.clear()
    with take(client) as page:
        assert code_of(page) == 4401


def test_nobody_holds_the_browser_of_someone_else(you):
    client, live = you
    second_person(client, live)
    key = fresh_key(client)
    with plug(client) as ws:
        ws.send_json({**HELLO, "key": key})
        ws.receive_json()
        login(client, "lea")
        with take(client) as page:
            page.send_json({"type": "open", "tab": 12})
            assert page.receive_json() == {"type": "end", "why": "away"}
