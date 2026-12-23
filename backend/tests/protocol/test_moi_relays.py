"""Les relais vus d'une personne (ADR 0392), à travers le vrai serveur composé : dans son espace, elle ne voit que les
siens et n'en fait qu'une chose, les mettre sur une de ses machines — ni en déclarer, ni en régler, ni en mesurer un,
opérateur ou non. La vraie porte (``/api/relais``) refuse une page web, une clé inconnue, une présentation illisible, et
ferme le fil d'un relais retiré ou dont la clé a changé. Le terminal s'ouvre à travers un relais, sans la règle du
réseau local, qui ne protège que celui du serveur."""

from __future__ import annotations

import asyncio
import json

import pytest
from starlette.websockets import WebSocketDisconnect

from mika.adapters.web.gate import new_key, token_digest
from mika.app.domains.bastion import relay_door
from mika.app.domains.bastion.relays import REPLACED, UNKNOWN, Branch
from mika.ports.relays import KEY_PREFIX, SCAN, MeasureDraft
from tests.protocol.test_moi_mail import API, login, post, second_person
from tests.protocol.test_moi_servers import machine, me_of, servers  # noqa: F401 — fixture partagée
from tests.protocol.test_moi_servers_terminal import declare, ssh, terminal  # noqa: F401 — fixture partagée
from tests.protocol.test_web import world  # noqa: F401 — fixture partagée

RELAYS = API + "/serveurs/relais"
DOOR = "wss://localhost:8001/api/relais"
HELLO = {"type": "hello", "version": "essai", "hostname": "boitier", "system": "linux/arm64",
         "networks": ["192.168.7.0/24"]}


def relay(client, store, name: str = "La maison", **more) -> tuple[int, str]:
    """Un relais de la personne connectée, tel que la console ou la commande le déclare ; son numéro, sa clé."""
    key = new_key(KEY_PREFIX)
    return store.add_relay(me_of(client), name, token_digest(key), **more).id, key


def plug(client, key: str, **headers):
    """Se brancher comme le programme : sans origine (celle du navigateur est sur le client de test)."""
    mine = client.headers.pop("origin", None)
    try:
        return client.websocket_connect(DOOR, headers={"authorization": f"Bearer {key}", **headers})
    finally:
        if mine is not None:
            client.headers["origin"] = mine


def refused(client, key: str, **headers) -> int:
    """Le code par lequel la porte refuse."""
    with plug(client, key, **headers) as ws, pytest.raises(WebSocketDisconnect) as closed:
        ws.receive_json()
    return closed.value.code


# ── ce qu'elle en voit ──


def test_a_person_sees_her_relays_and_never_a_key(servers):  # noqa: F811
    client, live, store, _vault = servers
    mine, key = relay(client, store, purpose="le réseau de la maison")
    listed = client.get(RELAYS)
    assert listed.json() == {"items": [{
        "id": mine, "key": "la-maison", "name": "La maison", "purpose": "le réseau de la maison", "connected": False,
        "since": 0, "seen": 0, "networks": [], "machines": []}]}
    assert key not in listed.text and token_digest(key) not in listed.text
    with plug(client, key) as ws:
        ws.send_json(HELLO)
        assert ws.receive_json() == {"type": "welcome", "name": "La maison", "language": "fr"}
        (seen,) = client.get(RELAYS).json()["items"]
        assert seen["connected"] and seen["since"] and seen["networks"] == ["192.168.7.0/24"]
    second_person(client, live)
    login(client, "lea")
    assert client.get(RELAYS).json() == {"items": []}


def test_nothing_of_a_relay_is_managed_from_her_space(servers):  # noqa: F811
    """Même pour un opérateur, sur le sien : ça se fait dans la console."""
    client, _live, store, _vault = servers
    mine, _ = relay(client, store)
    for path in ("creer", *(f"{mine}{x}" for x in ("/modifier", "/niveau", "/cle", "/supprimer", "/ping", "/scan"))):
        r = post(client, f"/serveurs/relais/{path}", {"name": "x", "level": "seule", "hosts": ["a"]})
        assert r.status_code in (404, 405), path
    assert [(x.name, x.level) for x in store.relays()] == [("La maison", "accord")]


def test_a_key_never_travels_in_clear_outside_the_local_network(servers, monkeypatch):  # noqa: F811
    client, _live, store, _vault = servers
    _mine, key = relay(client, store)
    monkeypatch.setattr(relay_door, "secure_transport", lambda _ws: False)
    assert refused(client, key) == 4403


# ── sur une machine ──


def test_a_machine_takes_the_relay_of_its_owner_and_loses_it_with_the_relay(servers):  # noqa: F811
    client, live, store, _vault = servers
    mine, _ = relay(client, store)
    m = machine(client, routes=[f"relais:{mine}"])
    assert m["routes"] == [{"route": f"relais:{mine}", "kind": "relais", "label": "par le relais « La maison »",
                            "via": {"id": mine, "name": "La maison", "connected": False}}]
    page = client.get(f"{API}/serveurs/machines/{m['id']}").json()
    assert page["relays"] == [{"id": mine, "name": "La maison"}]
    assert client.get(RELAYS).json()["items"][0]["machines"] == [{"id": m["id"], "name": "NAS"}]

    second_person(client, live)
    login(client, "lea")
    r = post(client, "/serveurs/machines/creer", {"name": "Pi", "host": "pi.example.org", "routes": [f"relais:{mine}"]})
    assert r.status_code == 400 and "relais inconnu" in r.json()["error"]
    login(client, "adrien")
    store.drop_relay(mine)
    after = client.get(f"{API}/serveurs/machines/{m['id']}").json()
    assert [r["route"] for r in after["routes"]] == ["serveur"] and after["relays"] == []


# ── la porte ──


def test_the_door_refuses_who_is_not_a_relay(servers):  # noqa: F811
    client, _live, store, _vault = servers
    _mine, key = relay(client, store)
    assert refused(client, "mkr_" + "x" * 43) == UNKNOWN and refused(client, "") == UNKNOWN
    assert refused(client, key, origin="https://localhost:8001") == relay_door.FOREIGN  # une page web, même la nôtre
    for said in ("pas du json", json.dumps({"type": "open"}), "x" * (relay_door.HELLO_MAX + 1)):
        with plug(client, key) as ws:
            ws.send_text(said)
            with pytest.raises(WebSocketDisconnect) as closed:
                ws.receive_json()
        assert closed.value.code == relay_door.UNREADABLE


def test_too_many_wrong_keys_close_the_door_to_that_address(servers):  # noqa: F811
    client, _live, store, _vault = servers
    _mine, key = relay(client, store)
    codes = [refused(client, "mkr_faux") for _ in range(relay_door.FAILURES)]
    assert set(codes) == {UNKNOWN} and refused(client, key) == relay_door.TOO_MANY


def test_a_new_key_or_a_removal_unplugs_the_program(servers):  # noqa: F811
    client, _live, store, _vault = servers
    mine, key = relay(client, store)

    def closing(ws) -> int:
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        return closed.value.code

    with plug(client, key) as ws:
        ws.send_json(HELLO)
        ws.receive_json()
        with plug(client, key) as twin:  # la même clé ailleurs : la dernière garde la place
            twin.send_json(HELLO)
            twin.receive_json()
            assert closing(ws) == REPLACED
            fresh = new_key(KEY_PREFIX)
            store.rekey_relay(mine, token_digest(fresh))
            assert closing(twin) == UNKNOWN
    assert refused(client, key) == UNKNOWN
    with plug(client, fresh) as ws:
        ws.send_json(HELLO)
        ws.receive_json()
        store.drop_relay(mine)
        assert closing(ws) == UNKNOWN
    assert client.get(RELAYS).json()["items"] == []


def test_a_measure_goes_through_the_door_and_closes_with_the_line(servers):  # noqa: F811
    client, live, store, _vault = servers
    mine, key = relay(client, store)
    registry, me = live.kernel.ports["bastion_relays"], me_of(client)

    def begin(targets: tuple[str, ...]):
        async def there():
            return registry.begin(MeasureDraft(mine, SCAN, me, targets, ports=(22, 80)))
        return client.portal.call(there)

    async def ended(measure: int):
        for _ in range(500):
            if (got := store.measure(measure)).ended:
                return got
            await asyncio.sleep(0.02)
        raise AssertionError("la mesure ne finit pas")

    with plug(client, key) as ws:
        ws.send_json(HELLO)
        ws.receive_json()
        started = begin(("192.168.7.0/24",))
        asked = ws.receive_json()
        assert asked["type"] == "scan" and asked["hosts"] == ["192.168.7.0/24"] and asked["ports"] == [22, 80]
        ws.send_json({"type": "host", "id": asked["id"], "address": "192.168.7.20", "name": "nas.lan\u001b[31m",
                      "ports": [{"port": 22, "banner": "SSH-2.0-OpenSSH_9.9"}]})
        ws.send_json({"type": "done", "id": asked["id"], "tried": 254})
        done = client.portal.call(ended, started.id)
        assert (done.tried, len(done.seen), done.refused) == (254, 1, "")
        assert done.seen[0].name.startswith("nas.lan") and "\u001b" not in done.seen[0].name
        cut = begin(("192.168.7.20",))
        assert ws.receive_json()["type"] == "scan"
    assert client.portal.call(ended, cut.id).refused == "relais_absent"  # débranché en pleine mesure


# ── le terminal ──


class Near:
    """Le fil d'un relais qui serait sur la machine des tests : il y ouvre la connexion lui-même."""

    open_streams = 0

    async def open(self, factory, host: str, port: int):
        return await asyncio.get_running_loop().create_connection(factory, host, port)

    def lost(self) -> None:
        return None


def test_a_terminal_opens_through_a_relay_whatever_the_local_network_allows(ssh):  # noqa: F811
    client, live, store, m, asked = ssh
    second_person(client, live)
    login(client, "lea")  # pas opératrice : par la route serveur, cette adresse locale lui est refusée
    mine, key = relay(client, store)
    found, a, _e = declare(client, m, confirmed=store)
    route = f"relais:{mine}"
    assert post(client, f"/serveurs/machines/{found['id']}/modifier", {"routes": [route]}).status_code == 200
    with terminal(client) as t:
        t.send(type="open", machine=found["id"], account=a)
        assert t.until("error")["code"] == "relais_absent"

    async def close(_code: int) -> None:
        return None

    relays = live.kernel.ports["bastion_relays"]
    client.portal.call(relays.join, Branch(mine, token_digest(key), Near(), close))
    assert client.portal.call(relays.recheck) == 0  # sa clé vaut : une écriture de la base ne le débranche pas
    with terminal(client) as t:
        t.send(type="open", machine=found["id"], account=a)
        ready = t.until("ready")
        assert ready["route"] == route and ready["via"] is None and ready["relay"] == {"id": mine, "name": "La maison"}
        t.shows("$ ")
        t.send(type="input", data="echo bonjour\r")
        t.shows("bonjour")
        t.send(type="close")
        assert t.until("closed")["reason"] == "terminal fermé"
    assert asked == []  # la route serveur n'a jamais servi
    listed = client.get(f"{API}/serveurs/sessions").json()["items"]
    assert listed[0]["route"]["label"] == "par le relais « La maison »"
