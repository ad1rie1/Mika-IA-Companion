"""Les relais dans l'API par personne (ADR 0392), à travers le vrai serveur composé : un relais n'est qu'à une personne
(un opérateur non plus ne voit pas celui d'un autre) ; sa clé n'est rendue qu'à la création et au changement, jamais en
http hors du réseau local, et ne se garde nulle part ; il se met sur une machine par ses routes ; une mesure ne part que
s'il est branché. La vraie porte (``/api/relais``) refuse une page web, une clé inconnue, une présentation illisible, et
ferme le fil d'un relais retiré ou dont la clé a changé. Le terminal s'ouvre à travers un relais, sans la règle du
réseau local, qui ne protège que celui du serveur."""

from __future__ import annotations

import asyncio
import json
import time

import pytest
from starlette.websockets import WebSocketDisconnect

from mika.adapters.web.gate import token_digest
from mika.app.domains.bastion import relay_door
from mika.app.domains.bastion.relays import REPLACED, UNKNOWN, Branch
from tests.protocol.test_moi_mail import API, login, post, second_person
from tests.protocol.test_moi_servers import machine, servers  # noqa: F401 — fixture partagée
from tests.protocol.test_moi_servers_terminal import declare, ssh, terminal  # noqa: F401 — fixture partagée
from tests.protocol.test_web import world  # noqa: F401 — fixture partagée

RELAYS = API + "/serveurs/relais"
DOOR = "wss://localhost:8001/api/relais"
HELLO = {"type": "hello", "version": "essai", "hostname": "boitier", "system": "linux/arm64",
         "networks": ["192.168.7.0/24"]}


def relay(client, name: str = "La maison", **more) -> tuple[dict, str]:
    r = post(client, "/serveurs/relais/creer", {"name": name, **more})
    assert r.status_code == 200, r.text
    return r.json()["relay"], r.json()["relay_key"]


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


def settled(client, relay_id: int, measure_id: int) -> dict:
    for _ in range(200):
        got = client.get(f"{RELAYS}/{relay_id}/mesures/{measure_id}").json()
        if got["ended"]:
            return got
        time.sleep(0.02)
    raise AssertionError("la mesure ne finit pas")


# ── à qui, et sa clé ──


def test_a_relay_belongs_to_one_person_and_its_key_is_shown_once(servers):  # noqa: F811
    client, live, store, _vault = servers
    made, key = relay(client, purpose="le réseau de la maison")
    assert key.startswith("mkr_") and made["level"] == "accord" and made["connected"] is False and made["seen"] == 0
    listed = client.get(RELAYS)
    assert [x["id"] for x in listed.json()["items"]] == [made["id"]] and listed.json()["secure"] is True
    assert key not in listed.text and key not in client.get(f"{RELAYS}/{made['id']}").text
    assert store.relay_by_digest("") is None

    # la même création redite : le même relais, sans sa clé (le serveur ne la retient pas)
    body = {"name": "Le bureau", "nonce": "deux-fois"}
    first, again = (post(client, "/serveurs/relais/creer", body).json() for _ in range(2))
    assert first["relay"]["id"] == again["relay"]["id"] and first["relay_key"] and again["relay_key"] == ""

    second_person(client, live)
    login(client, "lea")
    other = f"/serveurs/relais/{made['id']}"
    assert client.get(RELAYS).json()["items"] == [] and client.get(API + other).status_code == 404
    for path in ("/modifier", "/niveau", "/cle", "/supprimer", "/ping", "/scan"):
        assert post(client, other + path, {"name": "x", "level": "seule", "hosts": ["a"]}).status_code == 404, path
    assert store.relay(made["id"]).name == "La maison"


def test_a_key_never_travels_in_clear_outside_the_local_network(servers, monkeypatch):  # noqa: F811
    client, _live, store, _vault = servers
    made, key = relay(client)
    monkeypatch.setattr("mika.app.domains.bastion.api.relays.secure_transport", lambda _request: False)
    for path in ("/serveurs/relais/creer", f"/serveurs/relais/{made['id']}/cle"):
        r = post(client, path, {"name": "Autre"})
        assert r.status_code == 403 and r.json()["code"] == "insecure_transport" and "mkr_" not in r.text, path
    assert len(store.relays()) == 1 and client.get(RELAYS).json()["secure"] is False
    monkeypatch.setattr(relay_door, "secure_transport", lambda _ws: False)
    assert refused(client, key) == 4403


def test_what_it_describes_is_edited_and_its_level_apart(servers):  # noqa: F811
    client, _live, _store, _vault = servers
    made, _ = relay(client)
    path = f"/serveurs/relais/{made['id']}"
    got = post(client, path + "/modifier", {"name": "Chez moi", "key": "maison", "purpose": "le NAS"}).json()["relay"]
    assert (got["name"], got["key"], got["purpose"], got["level"]) == ("Chez moi", "maison", "le NAS", "accord")
    assert post(client, path + "/niveau", {"level": "seule"}).json()["relay"]["level"] == "seule"
    assert post(client, path + "/niveau", {"level": "tout"}).status_code == 400
    assert post(client, path + "/modifier", {"name": " "}).status_code == 400
    assert post(client, "/serveurs/relais/creer", {"name": ""}).status_code == 400


# ── sur une machine ──


def test_a_machine_takes_the_relay_of_its_owner_and_loses_it_with_the_relay(servers):  # noqa: F811
    client, live, _store, _vault = servers
    made, _ = relay(client)
    m = machine(client, routes=[f"relais:{made['id']}"])
    assert m["routes"] == [{"route": f"relais:{made['id']}", "kind": "relais", "label": "par le relais « La maison »",
                            "via": {"id": made["id"], "name": "La maison", "connected": False}}]
    page = client.get(f"{API}/serveurs/machines/{m['id']}").json()
    assert page["relays"] == [{"id": made["id"], "name": "La maison"}]
    assert client.get(f"{RELAYS}/{made['id']}").json()["machines"] == [{"id": m["id"], "name": "NAS"}]

    second_person(client, live)
    login(client, "lea")
    r = post(client, "/serveurs/machines/creer", {"name": "Pi", "host": "pi.example.org",
                                                  "routes": [f"relais:{made['id']}"]})
    assert r.status_code == 400 and "relais inconnu" in r.json()["error"]
    login(client, "adrien")
    assert post(client, f"/serveurs/relais/{made['id']}/supprimer", {}).status_code == 200
    after = client.get(f"{API}/serveurs/machines/{m['id']}").json()
    assert [r["route"] for r in after["routes"]] == ["serveur"] and after["relays"] == []


# ── mesurer ──


def test_a_measure_needs_a_connected_relay_and_reads_back_when_it_is_done(servers):  # noqa: F811
    client, _live, _store, _vault = servers
    made, key = relay(client)
    path = f"/serveurs/relais/{made['id']}"
    r = post(client, path + "/ping", {"hosts": ["nas.lan"]})
    assert r.status_code == 409 and "pas branché" in r.json()["error"]
    with plug(client, key) as ws:
        ws.send_json(HELLO)
        assert ws.receive_json() == {"type": "welcome", "name": "La maison", "language": "fr"}
        seen = client.get(f"{RELAYS}/{made['id']}").json()
        assert seen["connected"] and seen["since"] and seen["hostname"] == "boitier"
        assert seen["networks"] == ["192.168.7.0/24"]
        for bad in ({"hosts": []}, {"hosts": "nas"}, {"hosts": ["pas un hôte !"]}):
            assert post(client, path + "/ping", bad).status_code == 400, bad
        assert post(client, path + "/scan", {"targets": ["8.8.8.0/24"]}).status_code == 400

        started = post(client, path + "/scan", {"ports": "22,80"}).json()["measure"]  # rien de nommé : ses réseaux
        assert started["open"] and started["targets"] == ["192.168.7.0/24"] and started["ports"] == "22, 80"
        asked = ws.receive_json()
        assert asked["type"] == "scan" and asked["hosts"] == ["192.168.7.0/24"] and asked["ports"] == [22, 80]
        ws.send_json({"type": "host", "id": asked["id"], "address": "192.168.7.20", "name": "nas.lan\u001b[31m",
                      "mac": "aa:bb:cc:dd:ee:ff", "ms": 1.5, "method": "icmp",
                      "ports": [{"port": 22, "banner": "SSH-2.0-OpenSSH_9.9"}]})
        ws.send_json({"type": "done", "id": asked["id"], "tried": 254})
        done = settled(client, made["id"], started["id"])
        assert (done["tried"], done["answered"], done["stopped"], done["who"]["me"]) == (254, 1, "", True)
        host = done["hosts"][0]
        assert host["name"].startswith("nas.lan") and "\u001b" not in host["name"]
        assert host["ports"] == [{"port": 22, "service": "ssh", "banner": "SSH-2.0-OpenSSH_9.9"}]
        listed = client.get(f"{RELAYS}/{made['id']}/mesures").json()
        assert [x["id"] for x in listed["items"]] == [started["id"]] and "hosts" not in listed["items"][0]

        # débranché en pleine mesure : elle se ferme, et le dit
        cut = post(client, path + "/ping", {"hosts": ["nas.lan"]}).json()["measure"]
        assert ws.receive_json()["type"] == "ping"
    assert settled(client, made["id"], cut["id"])["stopped"] == "relais_absent"


# ── la porte ──


def test_the_door_refuses_who_is_not_a_relay(servers):  # noqa: F811
    client, _live, _store, _vault = servers
    _made, key = relay(client)
    assert refused(client, "mkr_" + "x" * 43) == UNKNOWN and refused(client, "") == UNKNOWN
    assert refused(client, key, origin="https://localhost:8001") == relay_door.FOREIGN  # une page web, même la nôtre
    for said in ("pas du json", json.dumps({"type": "open"}), "x" * (relay_door.HELLO_MAX + 1)):
        with plug(client, key) as ws:
            ws.send_text(said)
            with pytest.raises(WebSocketDisconnect) as closed:
                ws.receive_json()
        assert closed.value.code == relay_door.UNREADABLE


def test_too_many_wrong_keys_close_the_door_to_that_address(servers):  # noqa: F811
    client, _live, _store, _vault = servers
    _made, key = relay(client)
    codes = [refused(client, "mkr_faux") for _ in range(relay_door.FAILURES)]
    assert set(codes) == {UNKNOWN} and refused(client, key) == relay_door.TOO_MANY


def test_a_new_key_or_a_removal_unplugs_the_program(servers):  # noqa: F811
    client, _live, _store, _vault = servers
    made, key = relay(client)
    path = f"/serveurs/relais/{made['id']}"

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
            fresh = post(client, path + "/cle", {}).json()["relay_key"]
            assert fresh.startswith("mkr_") and fresh != key and closing(twin) == UNKNOWN
    assert refused(client, key) == UNKNOWN
    with plug(client, fresh) as ws:
        ws.send_json(HELLO)
        ws.receive_json()
        assert post(client, path + "/supprimer", {}).status_code == 200 and closing(ws) == UNKNOWN
    assert client.get(RELAYS).json()["items"] == []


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
    made, key = relay(client)
    found, a, _e = declare(client, m, confirmed=store)
    route = f"relais:{made['id']}"
    assert post(client, f"/serveurs/machines/{found['id']}/modifier", {"routes": [route]}).status_code == 200
    with terminal(client) as t:
        t.send(type="open", machine=found["id"], account=a)
        assert t.until("error")["code"] == "relais_absent"

    async def close(_code: int) -> None:
        return None

    relays = live.kernel.ports["bastion_relays"]
    client.portal.call(relays.join, Branch(made["id"], token_digest(key), Near(), close))
    assert client.portal.call(relays.recheck) == 0  # sa clé vaut : une écriture de la base ne le débranche pas
    with terminal(client) as t:
        t.send(type="open", machine=found["id"], account=a)
        ready = t.until("ready")
        assert ready["route"] == route
        t.shows("$ ")
        t.send(type="input", data="echo bonjour\r")
        t.shows("bonjour")
        t.send(type="close")
        assert t.until("closed")["reason"] == "terminal fermé"
    assert asked == []  # la route serveur n'a jamais servi
    listed = client.get(f"{API}/serveurs/sessions").json()["items"]
    assert listed[0]["route"]["label"] == "par le relais « La maison »"
