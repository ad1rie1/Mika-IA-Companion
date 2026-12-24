"""Les relais dans la console (ADR 0392), à travers le vrai serveur composé : Outils › Serveurs › Relais, la fiche d'un
relais et celle d'une mesure, déclarer un relais, prendre son zip.

- **Une clé ne sort qu'une fois** : dans le zip, dont l'empreinte est en base ; aucune page ne la montre, et un nouveau
  zip fait tomber l'ancienne.
- **Rien n'est déclaré ni changé par un refus** : une adresse en clair sur Internet, un programme pas construit, une
  personne inconnue, un jeton de formulaire absent, un http hors du réseau local.
- **Seul un opérateur y vient**, et chaque geste est à son nom dans le journal des gestes.
- **Ce qu'un appareil dit de lui** est du texte : ni lien, ni HTML.
"""

from __future__ import annotations

import html
import io
import json
import re
import secrets
import zipfile
from typing import Any

import pytest

from mika.adapters.web.gate import new_key, token_digest
from mika.app.domains.bastion import relay_kit
from mika.app.domains.bastion.console import relay_pages
from mika.contracts import identity as identity_c
from mika.contracts import runtime as rt
from mika.ports.bastion import ALONE, ASK, CERTIFICATE, GRANT_CARD, HER, RELAY_AWAY, MachineDraft
from mika.ports.exchanges import HTTP, TALK, TCP, Said, Step, Turn, http_ask, talk_ask
from mika.ports.relays import KEY_PREFIX, PING, SCAN, MeasureDraft, OpenPort, Seen
from tests.fixtures.console_html import ConsoleHTML
from tests.protocol.test_moi_mail import login, second_person
from tests.protocol.test_moi_relays import HELLO, plug, refused
from tests.protocol.test_web import bootstrap, world  # noqa: F401 — fixture partagée

LIST = "/admin/serveurs/relais"
NEW = f"{LIST}/nouveau"
ADDRESS = "https://mika.example.net"


@pytest.fixture
def relais(world, tmp_path, monkeypatch):  # noqa: F811
    """Adrien (l'opérateur) et Léa : le relais de Léa a une machine et trois mesures — un scan de Mika sur son accord,
    un ping sans réponse, un scan coupé — ; deux programmes « construits », Windows et Linux."""
    client, live, _ = world
    bootstrap(client)
    lea = second_person(client, live, "lea")
    store = live.kernel.ports["bastion"]
    adrien = next(a for a in client.portal.call(live.accounts.all) if a.username == "adrien")
    me = str(live.kernel.mind.frame().get(identity_c.PERSON(adrien.handle)) or adrien.handle)
    key = new_key(KEY_PREFIX)
    parents = store.add_relay(lea, "La maison des parents", token_digest(key), purpose="le NAS")
    nas = store.add_machine(lea, MachineDraft(name="NAS des parents", host="192.168.7.20", key="nas-parents",
                                              routes=(f"relais:{parents.id}",)))
    scan = store.open_measure(MeasureDraft(parents.id, SCAN, HER, ("192.168.7.0/24",), ports=(22, 80), person=lea,
                                           granted_by=lea, grant=GRANT_CARD))
    store.close_measure(scan.id, tried=254, seen=[
        Seen("192.168.7.20", name="nas.lan", mac="00:11:32:9a:4f:e2", ms=1.8, method="arp",
             ports=(OpenPort(22, "SSH-2.0-<script>alert(1)</script>"), OpenPort(80))),
        Seen("192.168.7.40", name="<b>thermostat</b>", ms=12.0, method="icmp")])
    ping = store.open_measure(MeasureDraft(parents.id, PING, me, ("imprimante.lan",)))
    store.close_measure(ping.id, seen=[Seen("192.168.7.9", host="imprimante.lan", sent=3)])
    cut = store.open_measure(MeasureDraft(parents.id, SCAN, me, ("192.168.7.0/24",), ports=(22,)))
    store.close_measure(cut.id, refused=RELAY_AWAY)
    dist = tmp_path / "dist"
    dist.mkdir()
    for system in ("windows", "linux"):
        (dist / relay_kit.SYSTEMS[system].built).write_bytes(b"programme " + system.encode())
    monkeypatch.setattr(relay_kit, "DIST", dist)
    monkeypatch.setattr(relay_pages, "secure_transport", lambda _request: True)
    return {"client": client, "live": live, "store": store, "me": me, "lea": lea, "parents": parents, "key": key,
            "nas": nas, "scan": scan, "ping": ping, "cut": cut}


def page(client, url: str, status: int = 200) -> str:
    r = client.get(url)
    assert r.status_code == status, (url, r.status_code, r.text[:400])
    ConsoleHTML(r.text).check()
    assert KEY_PREFIX not in r.text, url
    return html.unescape(r.text)


def fiche(kind: str, key: Any) -> str:
    return f"/admin/fiche/{kind}/{key}"


def csrf(text: str) -> str:
    found = re.search(r'name="csrf" value="([^"]+)"', text)
    assert found is not None
    return found.group(1)


def fields(c, **more) -> dict[str, str]:
    return {"csrf": csrf(page(c["client"], NEW)), "qui": c["lea"], "nom": "L'atelier", "sert": "la domotique",
            "systeme": "windows", "adresse": ADDRESS, "niveau": ASK, **more}


def unzipped(r) -> dict[str, Any]:
    """Le zip d'une réponse : la configuration que le programme lira."""
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip", r.text[:400]
    assert r.headers["cache-control"] == "no-store" and "attachment" in r.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        return json.loads(z.read(f"{relay_kit.FOLDER}/{relay_kit.CONFIG}"))


def gestures(live) -> list[tuple[str, str, str]]:
    mind = live.kernel.mind
    return [(e.action, e.by, e.subject) for e in (mind.decode(x).data for x in mind.store.latest([rt.OPERATED.name], 50))]


# ── ce qu'elles montrent ──


def test_the_list_says_whose_each_relay_is_and_what_it_reaches(relais):
    c = relais
    never = c["store"].add_relay(c["me"], "Le bureau", token_digest(new_key(KEY_PREFIX)), level=ALONE)
    text = page(c["client"], LIST)
    assert "La maison des parents" in text and "nas-parents" in text and "jamais branché" in text
    assert NEW in text and fiche("relais", never.id) in text
    hers = page(c["client"], f"{LIST}?qui={c['lea']}")
    assert "La maison des parents" in hers and "Le bureau" not in hers


def test_a_relay_sheet_lists_its_measures_and_measures_only_when_plugged(relais):
    c = relais
    c["store"].relay_said(c["parents"].id, hostname="PC-SALON", system="Windows", networks=("192.168.7.0/24",))
    away = page(c["client"], fiche("relais", c["parents"].id))
    assert "débranché" in away and "n'est pas branché" in away and 'name="sorte"' not in away
    assert "sur son accord" in away and "2 appareils sur 254" in away and "ne répond pas" in away
    assert "nas-parents" in away
    with plug(c["client"], c["key"]) as ws:
        ws.send_json(HELLO)
        ws.receive_json()
        on = page(c["client"], fiche("relais", c["parents"].id))
        assert 'name="sorte"' in on and "Depuis boitier" in on and "data-watch" not in on


def test_what_a_device_says_of_itself_is_only_text(relais):
    c = relais
    raw = c["client"].get(fiche("mesure", c["scan"].id)).text
    assert "<script>alert" not in raw and "<b>thermostat" not in raw and "&lt;script&gt;alert(1)" in raw
    text = page(c["client"], fiche("mesure", c["scan"].id))
    assert "déjà déclarée par Léa" in text and "nas-parents" in text and "sur 254 adresses" in text
    assert "nom" in page(c["client"], fiche("mesure", c["ping"].id))
    assert "le relais s'est débranché" in page(c["client"], fiche("mesure", c["cut"].id))


def test_a_mute_device_shows_no_time(relais):
    """Un appareil muet n'a rien à chronométrer : « 0,0 ms » le ferait passer pour le plus rapide du réseau."""
    c = relais
    scan = c["store"].open_measure(MeasureDraft(c["parents"].id, SCAN, c["me"], ("192.168.7.0/24",), ports=(22,)))
    c["store"].close_measure(scan.id, tried=254, seen=[
        Seen("192.168.7.51", mac="02:00:00:00:00:51", method="arp"),
        Seen("192.168.7.52", method="tcp:8080", ports=(OpenPort(8080),)), Seen("192.168.7.53", ms=0.4, method="icmp")])
    text = page(c["client"], fiche("mesure", scan.id))
    assert "vu, muet" in text and "répond" in text and "0,4 ms" in text and "0,0 ms" not in text


def test_the_same_address_on_another_network_is_not_her_machine(relais):
    c = relais
    store = c["store"]
    store.add_machine(c["lea"], MachineDraft(name="Un autre", host="192.168.7.40", key="autre"))  # par le serveur
    assert "autre" not in re.findall(r"<small>([\w-]+)</small></a>", page(c["client"], fiche("mesure", c["scan"].id)))


def test_a_running_measure_says_so_and_its_page_waits(relais):
    c = relais
    running = c["store"].open_measure(MeasureDraft(c["parents"].id, SCAN, c["me"], ("192.168.7.0/24",), ports=(22,)))
    text = page(c["client"], fiche("mesure", running.id))
    assert 'data-watch="en-cours"' in text and "En cours" in text and "Relancer" not in text


def test_an_exchange_shows_what_came_back_and_is_never_run_again_from_here(relais):
    """Une requête, un dialogue (ADR 0395) : la fiche dit la réponse, pas « Relancer » — la refaire serait la renvoyer."""
    c = relais
    store, mine = c["store"], c["parents"].id
    asked = http_ask("http://192.168.7.20/admin?cle=1", "POST", body="a=1")
    web = store.open_measure(MeasureDraft(mine, HTTP, HER, ("192.168.7.20:80",), person=c["lea"], granted_by=c["lea"],
                                          grant=GRANT_CARD, asked=asked))
    store.close_measure(web.id, said=Said("192.168.7.20", status=404, reason="<script>non", size=1_234,
                                          text="<script>alert(2)</script>"))
    refused_ = store.open_measure(MeasureDraft(mine, HTTP, HER, ("nas.lan:443",), person=c["lea"],
                                               asked=http_ask("https://nas.lan/")))
    store.close_measure(refused_.id, refused=CERTIFICATE, said=Said("192.168.7.20", certificate="ab" * 32))
    talk = store.open_measure(MeasureDraft(mine, TALK, HER, ("switch.lan:9000",), person=c["lea"],
                                           asked=talk_ask("switch.lan", 9000, TCP, [Step(send="x")])))
    store.close_measure(talk.id, said=Said("192.168.7.2", turns=(Turn("x", sent=True), Turn("bonjour")), size=7))
    raw = c["client"].get(fiche("mesure", web.id)).text
    assert "<script>alert" not in raw and "<script>non" not in raw
    text = page(c["client"], fiche("mesure", web.id))
    assert "404" in text and "1 234" in text and "192.168.7.20" in text and re.search(r"accordé par\s*(<[^>]+>\s*)*Léa", text)
    assert "certificat" in page(c["client"], fiche("mesure", refused_.id))
    assert "switch.lan:9000" in page(c["client"], fiche("mesure", talk.id))
    for m in (web, refused_, talk):
        assert "bastion.mesurer_relais" not in page(c["client"], fiche("mesure", m.id))
    store.relay_said(mine, hostname="PC-SALON", system="Windows", networks=("192.168.7.0/24",))
    listed = page(c["client"], fiche("relais", mine))
    assert "requête POST à 192.168.7.20:80" in listed and "dialogue tcp avec switch.lan:9000" in listed


# ── déclarer, prendre son zip ──


def test_a_new_relay_leaves_with_its_zip_and_its_key_is_nowhere_else(relais):
    c = relais
    client, store = c["client"], c["store"]
    r = client.post(NEW, data=fields(c))
    config = unzipped(r)
    made = store.relay_by_digest(token_digest(config["cle"]))
    assert (made.name, made.owner, made.purpose, made.level, made.packed_for) == \
        ("L'atelier", c["lea"], "la domotique", ASK, "windows")
    assert config["serveur"] == ADDRESS and config["pour"] == "Léa Martin"
    assert r.headers["content-location"] == fiche("relais", made.id)
    text = page(client, fiche("relais", made.id))
    assert f"Zip téléchargé : {relay_kit.filename(made, 'windows')}" in text and 'data-watch="attend"' in text
    assert "mika-relaie.exe" in text
    assert ("console.relais.creer", "user_1", str(made.id)) in gestures(c["live"])


@pytest.mark.parametrize(("wrong", "said"), [
    ({"nom": "  "}, "nom"),
    ({"adresse": "http://mika.example.net"}, "en clair"),
    ({"systeme": "mac"}, "pas construit"),
    ({"qui": "user_99"}, "à qui il est"),
    ({"niveau": "dieu"}, "niveau"),
])
def test_a_refused_relay_is_not_declared_and_keeps_what_was_typed(relais, wrong, said):
    c = relais
    r = c["client"].post(NEW, data=fields(c, **{"sert": "ce que j'ai tapé", **wrong}))
    text = html.unescape(r.text)
    ConsoleHTML(r.text).check()
    assert r.status_code == 400 and said in text and "ce que j'ai tapé" in text
    assert [x.name for x in c["store"].relays()] == ["La maison des parents"]


def test_a_new_zip_carries_a_new_key_and_the_old_one_falls(relais):
    c = relais
    client, store, mine = c["client"], c["store"], c["parents"].id
    form = page(client, f"{LIST}/{mine}/zip")
    assert "clé neuve" in form and 'name="nom"' not in form
    data = {"csrf": csrf(form), "systeme": "linux", "adresse": ADDRESS}
    assert client.post(f"{LIST}/{mine}/zip", data={**data, "systeme": "mac"}).status_code == 400
    assert store.relay_by_digest(token_digest(c["key"])) is not None  # un refus ne change pas la clé
    config = unzipped(client.post(f"{LIST}/{mine}/zip", data=data))
    assert store.relay_by_digest(token_digest(config["cle"])).id == mine
    assert refused(client, c["key"]) == 4401
    assert ("console.relais.zip", "user_1", str(mine)) in gestures(c["live"])
    assert client.get(f"{LIST}/999/zip").status_code == 404


def test_no_zip_without_the_form_token_nor_in_clear_nor_for_who_is_not_an_operator(relais, monkeypatch):
    c = relais
    client, store, mine = c["client"], c["store"], c["parents"].id
    data = fields(c)
    urls = (NEW, f"{LIST}/{mine}/zip")
    for url in urls:
        assert client.post(url, data={**data, "csrf": "faux"}).status_code == 403
    with monkeypatch.context() as m:
        m.setattr(relay_pages, "secure_transport", lambda _request: False)
        for url in urls:
            assert client.get(url).status_code == 403 and client.post(url, data=data).status_code == 403
    login(client, "lea")
    for url in (*urls, LIST, fiche("relais", mine)):
        assert client.get(url, follow_redirects=False).headers["location"] == "/admin/connexion"
    for url in urls:
        assert client.post(url, data=data, follow_redirects=False).headers["location"] == "/admin/connexion"
    assert [x.name for x in store.relays()] == ["La maison des parents"]
    assert store.relay_by_digest(token_digest(c["key"])) is not None


def test_without_a_built_program_the_page_says_how_to_get_one(relais, monkeypatch, tmp_path):
    c = relais
    monkeypatch.setattr(relay_kit, "DIST", tmp_path / "rien")
    assert "construire.sh" in page(c["client"], NEW)


# ── ce qu'un opérateur y règle ──


def act(c, action: str, subject: int, status: int = 303, **data) -> str:
    """Un geste, posté comme sa page le poste : la fiche doit dire quels champs elle montre, sinon rien n'est lu."""
    text = page(c["client"], fiche("relais", subject))
    form = next((f for f in re.findall(r"<form.*?</form>", text, re.S) if f"bastion.{action}" in f), "")
    shown = re.findall(r'name="_champs" value="(\w+)"', form) or list(data)
    assert set(data) <= set(shown)
    r = c["client"].post(f"/admin/action/bastion.{action}", follow_redirects=False, data={
        "csrf": csrf(text), "_op": secrets.token_urlsafe(9), "_retour": fiche("relais", subject), "_sujet": str(subject), "_champs": shown, **data})
    assert r.status_code == status, re.findall(r'class="error"[^>]*>([^<]+)|role="status">([^<]+)', r.text)
    return r.headers.get("location", "") or html.unescape(r.text)


def test_the_operator_names_it_sets_its_level_and_removes_it(relais):
    c = relais
    store, mine = c["store"], c["parents"].id
    act(c, "modifier_relais", mine, nom="Chez les parents", cle="", sert="tout")
    act(c, "niveau_relais", mine, niveau=ALONE)
    r = store.relay(mine)
    assert (r.name, r.key, r.purpose, r.level) == ("Chez les parents", "chez-les-parents", "tout", ALONE)
    assert act(c, "retirer_relais", mine).startswith(LIST)
    assert store.relay(mine) is None and store.machine(c["nas"].id).routes == ("serveur",)
    assert {a for a, by, _ in gestures(c["live"]) if by == "user_1"} >= {
        "bastion.modifier_relais", "bastion.niveau_relais", "bastion.retirer_relais"}


def test_the_operator_scans_from_the_network_of_the_relay(relais):
    c = relais
    store, mine = c["store"], c["parents"].id
    before = len(store.measures())
    assert act(c, "mesurer_relais", mine).startswith(fiche("relais", mine))
    assert len(store.measures()) == before  # débranché : rien ne part
    with plug(c["client"], c["key"]) as ws:
        ws.send_json(HELLO)
        ws.receive_json()
        went = act(c, "mesurer_relais", mine, sorte="scan", ou="", ports="22, 80", hotes="", fois="3")
        asked = ws.receive_json()
        assert (asked["type"], asked["hosts"], asked["ports"]) == ("scan", ["192.168.7.0/24"], [22, 80])
        assert went.startswith("/admin/fiche/mesure/")
        act(c, "mesurer_relais", mine, sorte="ping", ou="10.0.0.0/8", hotes="nas.lan 192.168.7.20",
            fois="2")
        asked = ws.receive_json()
        assert (asked["type"], asked["hosts"], asked["count"]) == ("ping", ["nas.lan", "192.168.7.20"], 2)
        n = len(store.measures())
        again = act(c, "mesurer_relais", mine, status=400, sorte="scan", ou="8.8.0.0/16", fois="3")
        assert "n'est pas un réseau privé" in again and 'value="8.8.0.0/16"' in again
        assert len(store.measures()) == n
    # « Relancer », sur la fiche d'une mesure : la même, au nom de l'opérateur
    text = page(c["client"], fiche("mesure", c["scan"].id))
    form = next(f for f in re.findall(r"<form.*?</form>", text, re.S) if "bastion.mesurer_relais" in f)
    assert 'name="ou" value="192.168.7.0/24"' in form and 'name="ports" value="22, 80"' in form
    assert store.measures()[0].who == c["me"]
