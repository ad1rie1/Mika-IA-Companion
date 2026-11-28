"""L'API par personne, Apps (ADR 0322) : à travers le vrai serveur. Chacune ne voit que les apps qu'on lui ouvre ; un
écran est rendu pour elle (l'app sait son nom, rien d'autre) ; un geste passe par l'action de la console, en son nom,
dédoublonné par sa clé d'envoi, et rend l'écran relu ; une image ne se sert que par son adresse signée ; ce qu'une app
écrit dans sa base part sur le ``/ws`` de qui l'ouvre, et de personne d'autre."""

from __future__ import annotations

import shutil
import time

import pytest

from mika.app.domains.forge.api import STOPPED, STOPPED_WORDS
from mika.contracts import projects as c
from mika.contracts import runtime as rt
from mika.faculties.projects.faculty import ACCESS_SET
from mika.kernel.events import Origin
from mika.plugins.forge import SWITCHED, written_draft
from mika.plugins.forge.tools import who_tries
from mika.vocab.access import ALONE, PERSON
from tests.protocol.test_moi_changes import SETTLED_S, changes, lea_session, received
from tests.protocol.test_moi_mail import API, append, journal, login, second_person
from tests.protocol.test_tabs_projects import _create, _life
from tests.protocol.test_web import WS, bootstrap, csrf, world  # noqa: F401 — fixture partagée

pytestmark = pytest.mark.skipif(shutil.which("bwrap") is None, reason="bubblewrap absent")

MANIFEST = """\
title: Liste
description: Une liste partagée.
interface:
  icon: cart
  color: green
  nav: bar
  screens:
    - key: liste
      label: Liste
      params: [{key: tri, label: Tri, kind: select, choices: [nom, date]}]
      actions:
        - {key: ajouter, label: Ajouter, fields: [{key: nom, type: text, required: true, max_length: 20}, {key: image, type: url}]}
        - {key: vider, label: Vider, danger: true, confirm: "Tout retirer ?"}
    - {key: article, label: Article, parent: liste, params: [{key: nom, label: Article}]}
    - {key: moi, label: Moi}
"""
CODE = '''\
def screen_liste(api, params):
    items = api.kv_get("liste", [])
    return {"ui": 1, "subtitle": api.user["name"] + " · " + str(params.get("tri")), "blocks": [
        {"type": "image", "src": "https://images.exemple.org/panier.png"},
        {"type": "list", "items": [{"title": n, "href": {"screen": "article", "params": {"nom": n}}} for n in items]},
        {"type": "form", "action": "ajouter"},
        {"type": "buttons", "items": [{"label": "Le panier", "action": "ajouter",
                                       "args": {"nom": "Panier", "image": "https://images.exemple.org/panier.png"}}]}]}

def screen_moi(api, params):
    return {"ui": 1, "title": api.user["key"], "blocks": []}

def screen_article(api, params):
    return {"ui": 1, "title": params.get("nom") or "?", "blocks": []}

def action_liste_ajouter(api, data):
    api.kv_set("liste", api.kv_get("liste", []) + [data["nom"]])
    return {"ok": True, "message": data["nom"] + " par " + api.user["name"]}

def action_liste_vider(api, data):
    api.kv_set("liste", [])
    return {"ok": True, "message": "vidé", "go": {"screen": "article", "params": {"nom": "rien"}}}
'''
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def install(client, live, project: int = 0) -> None:
    forge, kernel = live.kernel.ports["forge"], live.kernel

    async def go():
        await forge.write("liste", MANIFEST, CODE)
        await kernel.mind.append([written_draft(forge.info("liste"), project=project)], emitter="forge",
                                 correlation="t", origin=Origin.GENESIS)

    client.portal.call(go)


def gesture(client, action: str, body: dict, key: str = ""):
    headers = {**csrf(client), **({"Idempotency-Key": key} if key else {})}
    return client.post(f"{API}/apps/liste/liste/{action}", json=body, headers=headers)


def test_she_lists_opens_and_uses_an_app_that_is_hers(world):  # noqa: F811
    client, live, _ = world
    bootstrap(client)  # Adrien : une des propriétaires ; une app sans projet est à elles
    install(client, live)
    items = client.get(API + "/apps").json()["items"]
    assert [(a["name"], a["icon"], a["color"], a["nav"], a["first"], a["mine"], a["can"], a["state"]) for a in items] \
        == [("liste", "cart", "green", "bar", "liste", True, {"act": True}, "ok")]
    assert items[0]["screens"] == [{"key": "liste", "label": "Liste"},
                                   {"key": "article", "label": "Article", "parent": "liste"},
                                   {"key": "moi", "label": "Moi"}]
    # la clé de sa personne : celle que forge_test présente à l'app quand Mika essaie l'écran pour elle
    assert client.get(API + "/apps/liste/moi").json()["page"]["title"] == who_tries(live.kernel.mind.frame())["key"]
    shown = client.get(API + "/apps/liste/liste?tri=nom").json()
    assert shown["page"]["subtitle"] == "adrien · nom"  # son nom, tel que l'app le lit
    assert shown["params"][0] | {"choices": []} == {"key": "tri", "label": "Tri", "kind": "select", "choices": [],
                                                   "default": "", "value": "nom"}
    assert set(shown["actions"]) == {"ajouter", "vider"} and shown["can"] == {"act": True}
    assert [b["type"] for b in shown["page"]["blocks"]] == ["image", "list", "form", "buttons"]
    # ce qu'un geste porte n'est pas une image à servir, même à la même adresse (relecture du 2026-11-28)
    assert shown["page"]["blocks"][3]["items"][0]["args"]["image"] == "https://images.exemple.org/panier.png"

    r = gesture(client, "ajouter", {"values": {"nom": "Lait"}, "params": {"tri": "date"}}, key="un")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["message"] == "Lait par adrien" and body["go"] is None
    assert body["screen"]["page"]["blocks"][1]["items"][0]["title"] == "Lait"  # l'écran relu : un aller-retour
    assert body["screen"]["page"]["subtitle"] == "adrien · date"
    again = gesture(client, "ajouter", {"values": {"nom": "Lait"}}, key="un").json()
    assert again["deduped"]  # la même clé d'envoi : rien de plus
    items = client.get(API + "/apps/liste/liste").json()["page"]["blocks"][1]["items"]
    assert [i["title"] for i in items] == ["Lait"]
    audited = [(e.data.action, e.data.by, e.data.subject, e.data.outcome) for e in journal(live, rt.OPERATED)]
    assert audited == [("moi.forge.agir", "user_1", "liste", "done")]  # une seule fois, depuis son espace

    refused = gesture(client, "ajouter", {"values": {"nom": ""}})
    assert refused.status_code == 400 and refused.json()["fields"] == {"nom": "valeur requise"}
    unconfirmed = gesture(client, "vider", {})
    assert unconfirmed.status_code == 400 and "confirmer" in unconfirmed.json()["fields"]
    went = gesture(client, "vider", {"confirmer": True}).json()
    assert went["go"] == {"screen": "article", "params": {"nom": "rien"}} and went["screen"] is None
    assert client.get(API + "/apps/liste/nulle_part").status_code == 404
    assert client.post(f"{API}/apps/liste/liste/envoyer", json={}, headers=csrf(client)).status_code == 404


def test_an_app_that_is_not_hers_does_not_exist(world):  # noqa: F811
    client, live, _ = world
    bootstrap(client)
    install(client, live)
    lea_session(client, live)
    login(client, "lea")
    assert client.get(API).json()["username"] == "lea"
    assert client.get(API + "/apps").json()["items"] == []
    assert client.get(API + "/apps/liste/liste").status_code == 404
    assert gesture(client, "ajouter", {"values": {"nom": "Pain"}}).status_code == 404


def test_an_image_is_served_by_its_signed_address_only(world):  # noqa: F811
    client, live, _ = world
    bootstrap(client)
    install(client, live)
    asked: list[str] = []

    def net(method, url, headers, body):
        asked.append(url)
        return {"status": 200, "url": url, "headers": {"Content-Type": "text/html"}, "body": PNG}

    live.kernel.ports["forge"]._net = net
    src = client.get(API + "/apps/liste/liste").json()["page"]["blocks"][0]["src"]
    assert src.startswith(API + "/apps/liste/image?") and "exemple.org" in src  # jamais l'adresse nue
    got = client.get(src)
    assert got.status_code == 200 and got.headers["content-type"] == "image/png"  # sa sorte, lue à ses octets
    assert got.headers["x-content-type-options"] == "nosniff" and got.content == PNG
    assert asked == ["https://images.exemple.org/panier.png"]
    client.get(src)
    assert len(asked) == 1  # gardée
    forged = src.replace("panier.png", "autre.png")
    assert client.get(forged).status_code == 404  # une adresse qu'aucun écran n'a donnée
    assert client.get(src.split("&s=")[0] + "&s=%C3%A9").status_code == 404  # une signature hors ASCII : pas un 500


def test_what_an_app_writes_reaches_the_screens_of_who_opens_it_and_no_one_else(world):  # noqa: F811
    client, live, _ = world
    bootstrap(client)
    install(client, live)
    session = lea_session(client, live)
    with client.websocket_connect(WS) as adrien, \
            client.websocket_connect(WS, headers={"cookie": f"sessionid={session}"}) as lea:
        time.sleep(SETTLED_S)
        received(adrien, 1), received(lea, 1)
        assert gesture(client, "ajouter", {"values": {"nom": "Lait"}}).status_code == 200
        time.sleep(SETTLED_S)
        his, hers = changes(received(adrien, 2)), changes(received(lea, 2))
    assert {"topic": "apps", "apps": ["liste"]} in his
    assert not [c for c in hers if c["topic"] == "apps"]  # une app qui ne lui est pas ouverte n'existe pas pour elle


def test_a_shared_app_tells_her_only_what_she_may_know(world):  # noqa: F811
    """Une app de projet ouverte à Léa en lecture (``liste_ecrans``), sans qu'elle voie le projet : le direct lui dit
    que la liste a changé quand on la lui ouvre ; elle ne lit ni le titre du projet, ni l'erreur de l'app ou ce qu'on
    dit à Mika pour la réparer ; Adrien, à qui est le projet, si (relecture du 2026-11-28)."""
    client, live, _ = world
    kernel = _life(client, live)
    pid = _create(client, kernel, "Maison", "Tenir la liste")
    install(client, live, project=pid)
    lea = second_person(client, live)
    login(client, "lea")
    assert client.get(API + "/apps").json()["items"] == []  # un projet aux accès non réglés : ses apps aux siens
    with client.websocket_connect(WS) as ws:
        time.sleep(SETTLED_S)
        received(ws, 1)
        # sa ligne d'abord (la première qui la désigne vaut), puis celles d'un projet aux accès non réglés
        rows = (c.ProjectAccess(who=(PERSON + lea,), see=False, read=ALONE, tools=("liste_ecrans",)), *c.UNSET)
        append(client, live, [ACCESS_SET.draft(project=pid, rows=rows, default=c.UNSET_DEFAULT, by="user_1")],
               "projects")
        time.sleep(SETTLED_S)
        assert {"topic": "apps"} in changes(received(ws, 2))
    items = client.get(API + "/apps").json()["items"]
    assert [(a["name"], a["project"], a["can"], a["mine"]) for a in items] == [("liste", None, {"act": False}, False)]
    append(client, live, [SWITCHED.draft(app="liste", state="disabled", reason="")], "forge")
    item = client.get(API + "/apps").json()["items"][0]
    said = STOPPED_WORDS[item["state"]]  # éteinte, ou mise de côté (sa vie est arrêtée ici) : des mots simples
    assert item["why"] == said
    assert client.get(API + "/apps/liste/liste").json()["error"] == STOPPED.format(why=said)
    login(client, "adrien")
    mine = client.get(API + "/apps").json()["items"][0]
    assert mine["project"] == {"id": pid, "title": "Maison"} and mine["why"] and mine["why"] != said
