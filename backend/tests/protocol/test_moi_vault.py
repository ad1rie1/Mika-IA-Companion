"""L'API par personne du coffre (ADR 0329), à travers le vrai serveur composé : aucune réponse de liste ni de fiche ne
porte une valeur scellée ; révéler demande la session et le CSRF, s'inscrit à l'historique et a sa cadence ; une
personne ne lit l'entrée d'une autre que par un partage, à son niveau ; une carte ne s'ouvre qu'à son destinataire, tant
qu'elle vaut ; l'import montre son aperçu puis applique son plan ; le direct pousse ce qui change à qui le voit, et à
personne d'autre."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

import pytest

from mika.adapters.vault import VaultStore
from mika.adapters.vault.imports import KDBX_SIGNATURE
from mika.app.domains.vault.settings import VaultOptions, VaultSettings
from mika.app.domains.vault.sharing import SHARING
from mika.app.me import sharing as frame_sharing
from mika.contracts import identity as identity_c
from mika.ports.vault import Act
from tests.fixtures import backend
from tests.protocol.test_moi_changes import SETTLED_S, changes, received
from tests.protocol.test_moi_mail import API, login, post, second_person
from tests.protocol.test_web import WS, bootstrap, csrf, world  # noqa: F401 — fixture partagée

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "vault"
#: ce qui ne doit paraître dans aucune liste ni aucune fiche : la valeur, les notes, un champ scellé, la graine 2FA
MARK = "REPERE9F3A"
SECRET = f"Kq7!vR2m#{MARK}-pw"
NOTES = f"contrat Tempo {MARK}-notes"
PIN = f"{MARK}-pin"
SEED = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
VAULT = API + "/coffre"


@pytest.fixture
def vault(world, tmp_path):  # noqa: F811
    """Adrien connecté, et le coffre du serveur (posé par son câblage ; un magasin du test s'il manque). En https : en
    http, le client de test (« testclient », pas une adresse du réseau local) ne recevrait aucune valeur."""
    client, live, _ = world
    bootstrap(client)
    client.base_url = "https://localhost:8001"
    store = live.kernel.ports.get("vault")
    if store is None:
        store = live.kernel.ports["vault"] = VaultStore(backend.target(tmp_path, "vault"), live.settings.box)
        store.on_change(live.changes.touch)
    return client, live, store


def create(client, **more) -> dict:
    body = {"kind": "login", "name": "EDF", "key": "edf", "login": "compte@example.org", "secret": SECRET,
            "sites": ["edf.fr", "*.edf.fr"], "notes": NOTES, "totp": f"otpauth://totp/EDF:adrien?secret={SEED}",
            "fields": [{"name": "N° de client", "value": "6012345678"}, {"name": "Code", "value": PIN, "sealed": True}],
            **more}
    r = post(client, "/coffre/entrees/creer", body)
    assert r.status_code == 200, r.text
    return r.json()["entry"]


def entry_url(e: dict, tail: str = "") -> str:
    return f"/coffre/entrees/{e['id']}{tail}"


def me_of(client) -> str:
    return client.get(API).json()["person"]


def as_lea(client, live) -> str:
    """Le compte de Léa, sans droits d'opérateur ; la session reste à Adrien."""
    return second_person(client, live, "lea")


def native(client, live, username: str) -> tuple[str, str]:
    """Un jeton de téléphone pour ce compte : ce que l'application présente, sans ``Origin``."""
    account = client.portal.call(live.accounts.by_name, username)[0]
    return client.portal.call(lambda: live.accounts.create_token(account.id, "Pixel", client="mobile"))[1], \
        str(account.id)


# ── aucune valeur ──


def test_lists_and_fiches_carry_no_sealed_value(vault):
    client, live, _store = vault
    e = create(client)
    pages = ["", "/entrees", "/entrees?vue=sante", "/entrees?vue=partages", "/entrees?q=edf", "/entrees?vue=favoris",
             f"/entrees?vue=categorie&categorie={e['category']}", f"/entrees/{e['id']}",
             f"/entrees/{e['id']}/partages", f"/entrees/{e['id']}/historique", "/cartes", f"/cartes/e{e['id']}"]
    for page in pages:
        r = client.get(VAULT + page)
        assert r.status_code == 200, (page, r.text)
        assert MARK not in r.text and SEED not in r.text, page
    fiche = client.get(VAULT + f"/entrees/{e['id']}").json()
    assert fiche["has_secret"] and fiche["has_notes"] and fiche["has_totp"] and fiche["login"] == "compte@example.org"
    assert [(f["name"], f["sealed"], f["value"]) for f in fiche["fields"]] == [("N° de client", False, "6012345678"),
                                                                             ("Code", True, "")]
    assert fiche["mine"] and fiche["access"] == "proprietaire" and fiche["can"]["share"]
    listed = client.get(VAULT + "/entrees?q=edf").json()
    assert [x["id"] for x in listed["items"]] == [e["id"]] and listed["total"] == 1 and not listed["more"]


# ── révéler ──


def test_revealing_takes_the_session_and_the_csrf_and_is_noted(vault):
    client, live, _store = vault
    e = create(client)
    url = API + entry_url(e, "/reveler")
    assert client.get(url).status_code == 405  # jamais un GET
    assert client.post(url, json={"part": "secret"}).status_code == 403  # sans CSRF
    session = client.cookies.get("sessionid")
    client.cookies.delete("sessionid")
    try:
        assert client.post(url, json={"part": "secret"}, headers=csrf(client)).status_code == 401
    finally:
        client.cookies.set("sessionid", session)
    got = post(client, entry_url(e, "/reveler"), {"part": "secret"}).json()
    assert got == {"value": SECRET, "hide_after_s": 30}
    assert post(client, entry_url(e, "/reveler"), {"part": "notes", "action": "copiee"}).json()["value"] == NOTES
    pin = next(f for f in client.get(API + entry_url(e)).json()["fields"] if f["sealed"])
    assert post(client, entry_url(e, "/reveler"), {"part": "field", "field": pin["id"]}).json()["value"] == PIN
    code = post(client, entry_url(e, "/code"), {}).json()
    assert re.fullmatch(r"\d{6}", code["code"]) and 0 < code["remaining"] <= 30 and code["period"] == 30
    assert post(client, entry_url(e, "/reveler"), {"part": "tout"}).status_code == 400
    lines = client.get(API + entry_url(e, "/historique")).json()["items"]
    assert [x["action"] for x in lines[:4]] == ["code", "revelee", "copiee", "revelee"]
    assert {x["via"] for x in lines[:4]} == {"web"} and lines[0]["who_kind"] == "moi"
    personnes = client.get(API + entry_url(e, "/historique?filtre=personnes")).json()
    assert personnes["total"] == 4 and client.get(API + entry_url(e, "/historique?filtre=x")).status_code == 400
    # le téléphone : son jeton, sans Origin ; l'historique dit par où
    token, _ = native(client, live, "adrien")
    origin = client.headers.pop("origin")
    try:
        r = client.post(url, json={"part": "secret", "action": "copiee"}, headers={"Authorization": f"Bearer {token}"})
    finally:
        client.headers["origin"] = origin
    assert r.status_code == 200 and r.json()["value"] == SECRET
    assert client.get(API + entry_url(e, "/historique")).json()["items"][0]["via"] == "android"


def test_revealing_has_its_ceiling_per_hour(vault):
    client, live, _store = vault
    client.portal.call(live.settings.of(VaultSettings).save_options, VaultOptions(reveals_per_h=2))
    e = create(client)
    assert post(client, entry_url(e, "/reveler"), {}).status_code == 200
    assert post(client, entry_url(e, "/code"), {}).status_code == 200
    late = post(client, entry_url(e, "/reveler"), {})
    assert late.status_code == 429 and "Trop" in late.json()["error"]


# ── ce qu'une personne voit d'une autre ──


def test_a_person_reads_an_entry_of_another_only_by_a_share_at_its_level(vault):
    client, live, store = vault
    e = create(client)
    lea = as_lea(client, live)
    login(client, "lea")
    for page in ("", "/partages", "/historique"):
        assert client.get(API + entry_url(e, page)).status_code == 404
    assert post(client, entry_url(e, "/reveler"), {}).status_code == 404
    assert client.get(VAULT + f"/cartes/e{e['id']}").status_code == 404
    assert client.get(VAULT + "/entrees").json()["items"] == [] and client.get(VAULT + "/entrees?vue=recus").json()[
        "items"] == []
    login(client, "adrien")
    assert post(client, entry_url(e, "/partager"), {"person": lea, "level": "utiliser"}).status_code == 200
    login(client, "lea")
    [got] = client.get(VAULT + "/entrees?vue=recus").json()["items"]
    assert got["access"] == "utiliser" and got["owner_name"] and not got["mine"] and got["category"] == 0
    assert MARK not in client.get(API + entry_url(e)).text
    fiche = client.get(API + entry_url(e)).json()
    assert not fiche["can"]["edit"] and fiche["versions_list"] == [] and fiche["can"]["quit"]
    assert post(client, entry_url(e, "/reveler"), {}).json()["value"] == SECRET
    assert post(client, entry_url(e, "/code"), {}).status_code == 200
    for path, body in (("/modifier", {"name": "Volé"}), ("/partager", {"person": me_of(client), "level": "utiliser"}),
                       ("/niveau", {"level": "seule"}), ("/carte", {"person": lea}), ("/supprimer", {}),
                       ("/favori", {"favorite": True})):
        assert post(client, entry_url(e, path), body).status_code == 403, path
    mine = client.get(API + entry_url(e, "/historique")).json()["items"]
    assert mine and {x["who"] for x in mine} == {lea}  # ses gestes à elle, pas ceux du propriétaire
    login(client, "adrien")
    assert post(client, entry_url(e, "/partager"), {"person": lea, "level": "modifier"}).status_code == 200
    login(client, "lea")
    assert post(client, entry_url(e, "/modifier"), {"secret": "Nouvelle-valeur-42!"}).status_code == 200
    assert post(client, entry_url(e, "/modifier"), {"sites": ["ailleurs.example"]}).status_code == 403
    fiche = client.get(API + entry_url(e)).json()
    assert fiche["can"]["edit"] and [v["number"] for v in fiche["versions_list"]] == [1]
    [given] = client.get(API + entry_url(e, "/partages")).json()["received"]
    assert post(client, f"/coffre/partages/{given['id']}/quitter", {}).status_code == 200
    assert client.get(API + entry_url(e)).status_code == 404
    login(client, "adrien")
    actions = [x["action"] for x in client.get(API + entry_url(e, "/historique")).json()["items"]]
    assert actions[0] == "partage_retire" and "valeur" in actions
    assert store.entry(e["id"]).revision == 2


def test_a_category_shared_whole_and_mika_s_level_stored_in_the_base(vault):
    client, live, store = vault
    summary = client.get(VAULT).json()
    assert [c["name"] for c in summary["categories"]][:2] == ["Personnel", "Travail"]  # un coffre neuf
    made = post(client, "/coffre/categories/creer", {"name": "Jeux", "color": "violet", "level": "accord"}).json()
    jeux = made["category"]["id"]
    e = create(client, category=jeux)
    assert e["level"] == "accord" and e["level_own"] == ""
    assert post(client, entry_url(e, "/niveau"), {"level": "seule"}).json()["entry"]["level"] == "seule"
    assert store.entry(e["id"]).level == "seule"
    assert post(client, f"/coffre/categories/{jeux}/regler", {"level": "invisible"}).status_code == 200
    assert post(client, entry_url(e, "/niveau"), {"level": ""}).json()["entry"]["level"] == "invisible"
    lea = as_lea(client, live)
    assert post(client, f"/coffre/categories/{jeux}/partager", {"person": lea, "level": "utiliser"}).status_code == 200
    shared = [s["person"] for c in client.get(VAULT).json()["categories"] if c["id"] == jeux for s in c["shares"]]
    assert shared == [lea]
    login(client, "lea")
    assert [x["id"] for x in client.get(VAULT + "/entrees?vue=recus").json()["items"]] == [e["id"]]
    assert post(client, f"/coffre/categories/{jeux}/regler", {"name": "À moi"}).status_code == 404
    login(client, "adrien")
    assert post(client, f"/coffre/categories/{jeux}/supprimer", {}).status_code == 200
    assert client.get(API + entry_url(e)).json()["category"] == 0
    login(client, "lea")
    assert client.get(API + entry_url(e)).status_code == 404


def test_an_entry_shows_its_icon_and_who_may_edit_it_changes_it(vault):
    client, live, store = vault
    e = create(client, icon="bolt")
    assert e["icon"] == "bolt" and client.get(VAULT + "/entrees?q=edf").json()["items"][0]["icon"] == "bolt"
    assert post(client, entry_url(e, "/modifier"), {"icon": "bulb"}).json()["entry"]["icon"] == "bulb"
    assert post(client, entry_url(e, "/modifier"), {"name": "EDF Tempo"}).json()["entry"]["icon"] == "bulb"
    lea = as_lea(client, live)
    assert post(client, entry_url(e, "/partager"), {"person": lea, "level": "modifier"}).status_code == 200
    login(client, "lea")
    assert client.get(API + entry_url(e)).json()["icon"] == "bulb"  # celle de son propriétaire
    assert post(client, entry_url(e, "/modifier"), {"icon": ""}).json()["entry"]["icon"] == ""
    login(client, "adrien")
    assert store.entry(e["id"]).icon == ""


def test_categories_are_put_in_order_by_their_owner_only(vault):
    client, live, _store = vault
    ids = [c["id"] for c in client.get(VAULT).json()["categories"]]
    wanted = [ids[-1], *ids[:-1]]
    r = post(client, "/coffre/categories/ordre", {"order": wanted[:2]})
    assert r.status_code == 200, r.text
    assert [c["id"] for c in r.json()["categories"]] == wanted
    assert [c["id"] for c in client.get(VAULT).json()["categories"]] == wanted
    for bad in ({}, {"order": "1,2"}, {"order": [True]}, {"order": ["1"]}):
        assert post(client, "/coffre/categories/ordre", bad).status_code == 400, bad
    as_lea(client, live)
    login(client, "lea")
    assert post(client, "/coffre/categories/ordre", {"order": [ids[0]]}).status_code == 404
    login(client, "adrien")
    assert [c["id"] for c in client.get(VAULT).json()["categories"]] == wanted


# ── les cartes ──


def test_a_card_opens_for_its_holder_only_and_no_longer_once_ended(vault):
    client, live, store = vault
    e = create(client)
    lea, julien = as_lea(client, live), second_person(client, live, "julien")
    ref = post(client, entry_url(e, "/carte"), {"person": lea}).json()["ref"]
    assert client.get(VAULT + f"/cartes/{ref}").status_code == 404  # à Léa seule, pas à qui la donne
    [given] = client.get(VAULT + "/cartes").json()["given"]
    assert given["ref"] == ref and given["person"] == lea
    login(client, "lea")
    card = client.get(VAULT + f"/cartes/{ref}").json()
    assert card["name"] == "EDF" and card["login"] == "compte@example.org" and card["access"] == "carte"
    assert MARK not in client.get(VAULT + f"/cartes/{ref}").text
    assert post(client, f"/coffre/cartes/{ref}/reveler", {}).json()["value"] == SECRET
    assert post(client, f"/coffre/cartes/{ref}/reveler", {"part": "version", "version": 1}).status_code == 403
    assert post(client, f"/coffre/cartes/{ref}/code", {}).status_code == 200
    assert client.get(API + entry_url(e)).status_code == 404  # une carte n'ouvre pas les routes d'une entrée
    assert [x["card"]["ref"] for x in client.get(VAULT + "/entrees?vue=recus").json()["items"]] == [ref]
    login(client, "julien")
    assert client.get(VAULT + f"/cartes/{ref}").status_code == 404
    assert post(client, f"/coffre/cartes/{ref}/reveler", {}).status_code == 404
    # une carte échue ne s'ouvre plus ; une carte du code n'ouvre que lui
    ended = store.give_card(e["id"], julien, time.time_ns() // 1000 - 1, Act(lea))
    assert client.get(VAULT + f"/cartes/c{ended.id}").status_code == 404
    login(client, "adrien")
    code_ref = post(client, entry_url(e, "/carte"), {"person": julien, "code": True}).json()["ref"]
    login(client, "julien")
    shown = client.get(VAULT + f"/cartes/{code_ref}").json()
    assert shown["login"] == "" and shown["fields"] == [] and not shown["can"]["reveal"] and shown["can"]["code"]
    assert post(client, f"/coffre/cartes/{code_ref}/reveler", {}).status_code == 403
    assert re.fullmatch(r"\d{6}", post(client, f"/coffre/cartes/{code_ref}/code", {}).json()["code"])
    login(client, "adrien")
    assert post(client, f"/coffre/cartes/{ref}/retirer", {}).status_code == 200
    login(client, "lea")
    assert client.get(VAULT + f"/cartes/{ref}").status_code == 404


def test_the_owner_opens_her_own_entry_by_its_chat_reference(vault):
    client, _live, _store = vault
    e = create(client)
    card = client.get(VAULT + f"/cartes/e{e['id']}").json()
    assert card["name"] == "EDF" and card["access"] == "proprietaire" and card["can"]["code"]
    assert post(client, f"/coffre/cartes/e{e['id']}/reveler", {}).json()["value"] == SECRET
    assert client.get(VAULT + "/cartes/zz12").status_code == 404


# ── l'import ──


def upload(client, path: str, data: bytes, **fields: str):
    return client.post(API + path, files={"file": ("export", data, "application/octet-stream")}, data=fields,
                       headers=csrf(client))


def test_an_import_shows_its_preview_then_applies_its_plan(vault, monkeypatch):
    client, _live, store = vault
    create(client, name="Amazon", key="amazon", sites=["www.amazon.fr"], login="compte@example.org", totp="")
    data = (FIXTURES / "chrome.csv").read_bytes()
    seen = upload(client, "/coffre/import/apercu", data).json()
    assert seen["source"] == "chrome" and seen["total"] == 2 and [d["name"] for d in seen["duplicates"]] == ["Amazon"]
    assert len(store.entries(me_of(client))) == 1  # rien n'est importé à l'aperçu
    plan = json.dumps({"duplicates": "ignorer", "level": "invisible", "groups": {}})
    done = upload(client, "/coffre/import/appliquer", data, plan=plan).json()
    assert done["created"] == 1 and done["duplicates"] == 1
    names = {x["name"]: x for x in client.get(VAULT + "/entrees").json()["items"]}
    assert set(names) == {"Amazon", "github.com"} and names["github.com"]["level"] == "invisible"
    assert "Gh7$yT2k" not in client.get(VAULT + "/entrees").text  # ce qui arrive est scellé comme le reste
    assert post(client, "/coffre/import/apercu", {}).status_code == 400  # pas de fichier
    assert upload(client, "/coffre/import/appliquer", data, plan="{").status_code == 400
    monkeypatch.setattr("mika.app.domains.vault.api.importing.FILE_MAX", 10)
    assert upload(client, "/coffre/import/apercu", data).status_code == 413
    monkeypatch.setattr("mika.adapters.vault.imports.pykeepass", None)
    missing = upload(client, "/coffre/import/apercu", KDBX_SIGNATURE + b"\0", password="x")
    assert missing.status_code == 503 and "pykeepass" in missing.json()["error"]


# ── générer, la santé ──


def test_generating_and_what_the_review_says(vault):
    client, _live, _store = vault
    phrase = client.get(VAULT + "/generer?kind=phrase&words=4&digits=0&separator=.").json()
    assert len(phrase["value"].split(".")) == 4 and phrase["strength"]
    assert len(client.get(VAULT + "/generer?length=32").json()["value"]) == 32
    assert client.get(VAULT + "/generer?length=4").status_code == 400
    assert client.get(VAULT + "/generer?kind=autre").status_code == 400
    weak = create(client, name="leboncoin", key="lbc", secret="soleil2019", sites=["leboncoin.fr"], totp="")
    twin = create(client, name="Fnac", key="fnac", secret="soleil2019", sites=["fnac.com"], totp="")
    summary = client.get(VAULT).json()
    assert summary["health"]["faible"] == 2 and summary["health"]["reutilise"] == 2 and summary["counts"]["review"] == 2
    review = client.get(VAULT + "/entrees?vue=sante").json()["items"]
    assert {x["id"] for x in review} == {weak["id"], twin["id"]} and review[0]["health"][0] == "faible"
    assert client.get(API + entry_url(weak)).json()["reused_with"] == [{"id": twin["id"], "name": "Fnac"}]
    edited = post(client, entry_url(weak, "/modifier"), {"generate": {"kind": "caracteres", "length": 24}}).json()
    assert edited["entry"]["strength"] == "forte" and edited["entry"]["versions"] == 1


# ── le direct ──


def lea_with_session(client, live) -> tuple[str, str]:
    async def make() -> tuple[str, str]:
        account = await live.accounts.create("lea", "un-mot-de-passe-long", operator=False, full_name="Léa Martin")
        return await live.accounts.open_session(account), account.handle

    session, handle = client.portal.call(make)
    return session, str(live.kernel.mind.frame().get(identity_c.PERSON(handle)) or handle)


def test_each_write_reaches_who_sees_the_entry_and_no_one_else(vault):
    client, live, _store = vault
    session, lea = lea_with_session(client, live)
    with client.websocket_connect(WS) as adrien, \
            client.websocket_connect(WS, headers={"cookie": f"sessionid={session}"}) as hers:
        time.sleep(SETTLED_S)
        received(adrien, 1), received(hers, 1)
        e = create(client)
        time.sleep(SETTLED_S)
        his, theirs = changes(received(adrien, 2)), changes(received(hers, 2))
        assert {"topic": "coffre", "entries": [e["id"]]} in his and not [c for c in theirs if c["topic"] == "coffre"]
        post(client, entry_url(e, "/partager"), {"person": lea, "level": "utiliser"})
        time.sleep(SETTLED_S)
        assert {"topic": "coffre", "entries": [e["id"]]} in changes(received(hers, 3))
        received(adrien, 3)
        post(client, entry_url(e, "/reveler"), {})
        time.sleep(SETTLED_S)
        said = changes(received(adrien, 4))
        assert {"topic": "coffre", "entries": [e["id"]]} in said
        received(hers, 4)
        post(client, entry_url(e, "/partager"), {"person": lea, "level": ""})
        time.sleep(SETTLED_S)
        lost = [c for c in changes(received(hers, 5)) if c["topic"] == "coffre"]
    assert lost == [{"topic": "coffre"}]  # elle ne voit plus l'entrée : tout son coffre se relit, sans clé
    assert MARK not in json.dumps([his, said, lost])


# ── sa part des partages ──


def test_its_share_part_reads_its_base_and_its_own_levels(vault, monkeypatch):
    """La part du coffre dans Paramètres › Partages, posée à la main dans les sortes du cadre (elle s'y inscrit avec la
    console du coffre, au lot D) : ses partages viennent de sa base, ses niveaux sont les siens."""
    client, live, _store = vault
    parts = {**frame_sharing.parts(), SHARING.kind: SHARING}
    monkeypatch.setattr(frame_sharing, "parts", lambda: parts)
    monkeypatch.setattr(frame_sharing, "KINDS", (*frame_sharing.KINDS, SHARING.kind))
    e = create(client)
    lea, adrien = as_lea(client, live), me_of(client)
    key = f"entree:{e['id']}"
    wrong = post(client, "/shares/set", {"kind": "coffre", "key": key, "person": lea, "level": "servir"})
    assert wrong.status_code == 400 and "utiliser ou modifier" in wrong.json()["error"]
    done = post(client, "/shares/set", {"kind": "coffre", "key": key, "person": lea, "level": "modifier"})
    assert done.status_code == 200, done.text
    given = [s for s in client.get(API + "/shares").json()["given"] if s["kind"] == "coffre"]
    assert given == [{"kind": "coffre", "key": key, "title": "EDF", "person": lea, "name": "Léa Martin",
                      "level": "modifier", "level_label": "Modifier",
                      "levels": [{"code": "utiliser", "label": "Utiliser"}, {"code": "modifier", "label": "Modifier"}]}]
    login(client, "lea")
    [got] = [s for s in client.get(API + "/shares").json()["received"] if s["kind"] == "coffre"]
    assert got["key"] == key and got["level"] == "modifier" and got["owner_name"]
    assert [x["code"] for x in got["levels"]] == ["utiliser", "modifier"] and got["level_label"] == "Modifier"
    # qui l'a en partage ne la partage pas plus loin
    assert post(client, "/shares/set", {"kind": "coffre", "key": key, "person": adrien,
                                        "level": "utiliser"}).status_code == 403
    login(client, "adrien")
    assert post(client, "/shares/set", {"kind": "coffre", "key": key, "person": lea, "level": ""}).status_code == 200
    assert not [s for s in client.get(API + "/shares").json()["given"] if s["kind"] == "coffre"]


# ── jamais en clair sur Internet ──


def test_in_http_outside_the_local_network_no_value_travels(vault):
    """Sa décision du 2026-12-02 : en http, le coffre refuse hors de la boucle locale et du réseau local — révéler,
    copier, le code 2FA, une carte, générer, créer ou modifier une valeur, importer répondent 403
    ``insecure_transport`` ; ce qui ne porte aucune valeur (lire, renommer) passe ; le résumé le dit d'avance."""
    client, live, store = vault
    e = create(client)
    card = store.give_card(e["id"], me_of(client), live.kernel.mind.clock.now() + 3_600_000_000,
                           Act("lea", "web"))
    client.base_url = "http://localhost:8001"  # « testclient » : ni la machine, ni le réseau local
    refused = [
        post(client, entry_url(e, "/reveler"), {}), post(client, entry_url(e, "/reveler"), {"action": "copiee"}),
        post(client, entry_url(e, "/code"), {}), post(client, f"/coffre/cartes/c{card.id}/reveler", {}),
        post(client, f"/coffre/cartes/c{card.id}/code", {}), client.get(VAULT + "/generer"),
        post(client, "/coffre/entrees/creer", {"name": "Neuve", "secret": "une-valeur"}),
        post(client, "/coffre/entrees/creer", {"name": "Tirée", "generate": True}),
        post(client, entry_url(e, "/modifier"), {"secret": "autre-valeur"}),
        post(client, entry_url(e, "/modifier"), {"notes": "d'autres notes"}),
        upload(client, "/coffre/import/apercu", b"name,url,username,password\nA,https://a.fr,a,b\n"),
    ]
    for r in refused:
        assert r.status_code == 403, r.text
        assert r.json()["code"] == "insecure_transport" and "https" in r.json()["error"]
    assert SECRET not in json.dumps([r.json() for r in refused])
    summary = client.get(VAULT).json()
    assert summary["secure"] is False and summary["history_days"] == 365
    assert client.get(VAULT + "/entrees/" + str(e["id"])).status_code == 200
    assert post(client, entry_url(e, "/modifier"), {"name": "EDF (maison)"}).status_code == 200
    assert post(client, "/coffre/entrees/creer", {"name": "Sans valeur", "kind": "note"}).status_code == 200
    client.base_url = "https://localhost:8001"
    assert client.get(VAULT).json()["secure"] is True
    assert post(client, entry_url(e, "/reveler"), {}).json()["value"] == SECRET


@pytest.mark.parametrize(("scheme", "host", "ok"), [
    ("https", "81.250.12.34", True), ("http", "127.0.0.1", True), ("http", "::1", True), ("http", "localhost", True),
    ("http", "192.168.1.20", True), ("http", "10.0.0.4", True), ("http", "fd12::4", True), ("http", "fe80::1%eth0", True),
    ("http", "100.101.102.103", True), ("http", "::ffff:192.168.1.20", True),
    ("http", "81.250.12.34", False), ("http", "2a01:cb05::1", False), ("http", "testclient", False), ("http", "", False),
    # un tunnel IPv6 vient d'Internet, même quand ``ipaddress`` le dit « non global » (6to4, Teredo, NAT64)
    ("http", "2002:5db8:d822::1", False), ("http", "2002:c0a8:114::1", False),
    ("http", "2001:0:4136:e378:8000:63bf:3fff:fdd2", False), ("http", "64:ff9b::a00:4", False),
    ("http", "64:ff9b:1::a00:4", False),
])
def test_what_counts_as_a_safe_transport(scheme, host, ok):
    from types import SimpleNamespace

    from mika.app.domains.vault.reach import secure_transport

    request = SimpleNamespace(url=SimpleNamespace(scheme=scheme), client=SimpleNamespace(host=host) if host else None)
    assert secure_transport(request) is ok


def test_behind_a_declared_proxy_the_scheme_and_address_of_the_client_count():
    """Derrière Caddy (``serve --behind-proxy`` : uvicorn croit ``X-Forwarded-Proto`` et ``X-Forwarded-For`` d'un
    mandataire local), une requête en https passe ; en http depuis Internet, refusée ; un en-tête venu d'ailleurs
    qu'un mandataire local n'est pas cru."""
    from starlette.applications import Starlette
    from starlette.responses import JSONResponse
    from starlette.routing import Route
    from starlette.testclient import TestClient
    from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

    from mika.app.domains.vault.reach import secure_transport

    async def probe(request):
        return JSONResponse({"secure": secure_transport(request)})

    app = ProxyHeadersMiddleware(Starlette(routes=[Route("/", probe)]), trusted_hosts="127.0.0.1,::1")
    caddy = TestClient(app, base_url="http://localhost:8001", client=("127.0.0.1", 40000))
    https = {"X-Forwarded-Proto": "https", "X-Forwarded-For": "81.250.12.34"}
    assert caddy.get("/", headers=https).json()["secure"] is True
    assert caddy.get("/", headers={"X-Forwarded-Proto": "http", "X-Forwarded-For": "81.250.12.34"}).json() == \
        {"secure": False}
    outsider = TestClient(app, base_url="http://localhost:8001", client=("81.250.12.99", 40000))
    assert outsider.get("/", headers=https).json()["secure"] is False


def test_a_changed_server_key_keeps_the_screens_and_says_the_value_is_lost(vault):
    """I3 : la clé du serveur changée, le résumé, la liste et la fiche répondent (sans santé pour ce qui ne s'ouvre
    plus) ; révéler dit en mots que la valeur ne s'ouvre plus (409) ; la ressaisir la répare."""
    from cryptography.fernet import Fernet

    from mika.app.settings import SecretBox

    client, _live, store = vault
    e = create(client)
    create(client, name="Box", key="box", sites=[], totp="", notes="", fields=[])
    store._sealer = SecretBox(Fernet.generate_key())  # noqa: SLF001 — une autre clé, comme un secret.key perdu
    assert client.get(VAULT).status_code == 200
    assert client.get(VAULT + "/entrees").status_code == 200
    assert client.get(VAULT + "/entrees?vue=sante").status_code == 200
    assert client.get(VAULT + f"/entrees/{e['id']}").status_code == 200
    r = post(client, entry_url(e, "/reveler"), {})
    assert r.status_code == 409 and "ne s'ouvre plus" in r.json()["error"]
    assert post(client, entry_url(e, "/modifier"), {"secret": "ressaisie-0042"}).status_code == 200
    assert post(client, entry_url(e, "/reveler"), {}).json()["value"] == "ressaisie-0042"


def test_a_received_card_tells_nothing_of_its_owner_s_categories_and_the_list_says_to_whom(vault):
    """M9 et M10 (relecture du lot G) : une carte reçue ne dit ni le nom, ni l'icône, ni la couleur de la catégorie de
    son propriétaire ; la liste du propriétaire dit à qui chaque entrée est partagée ou tendue (``recipients``) — sans
    relire ses partages entrée par entrée."""
    client, live, store = vault
    famille = post(client, "/coffre/categories/creer", {"name": "Famille", "color": "orange", "icon": "home"}).json()
    e = create(client, category=famille["category"]["id"])
    other = create(client, name="Box", key="box", sites=[], totp="", notes="", fields=[])
    lea, julien = as_lea(client, live), second_person(client, live, "julien")
    post(client, entry_url(e, "/partager"), {"person": lea, "level": "utiliser"})
    ref = post(client, entry_url(e, "/carte"), {"person": julien}).json()["ref"]
    items = {x["name"]: x for x in client.get(VAULT + "/entrees").json()["items"]}
    assert {r["person"]: r["card"] for r in items["EDF"]["recipients"]} == {lea: False, julien: True}
    assert all(r["name"] for r in items["EDF"]["recipients"])
    assert items["Box"]["recipients"] == [] and other["recipients"] == []
    login(client, "julien")
    card = client.get(VAULT + f"/cartes/{ref}").json()
    received = client.get(VAULT + "/entrees?vue=recus").json()["items"][0]
    for shown in (card, received):
        assert (shown["category_name"], shown["category_icon"], shown["category_color"]) == ("", "", "")
    login(client, "lea")
    shared = client.get(VAULT + "/entrees?vue=recus").json()["items"][0]
    assert shared["category_name"] == "Famille"  # un partage, lui, montre la catégorie qu'on partage


def test_duplicating_copies_sealed_to_sealed_on_the_server(vault):
    """M10 : « Dupliquer » — une route du serveur, au propriétaire seul : la copie garde la valeur, les notes, la graine
    et les champs scellés sans qu'aucun ne passe par l'écran, ni ses versions, partages ou historique."""
    client, live, store = vault
    e = create(client)
    post(client, entry_url(e, "/modifier"), {"secret": "une-autre-valeur"})
    lea = as_lea(client, live)
    post(client, entry_url(e, "/partager"), {"person": lea, "level": "modifier"})
    r = post(client, entry_url(e, "/dupliquer"), {})
    assert r.status_code == 200 and MARK not in r.text
    copy = r.json()["entry"]
    assert copy["name"] == "EDF (copie)" and copy["key"] != e["key"] and copy["versions"] == 0
    assert copy["recipients"] == [] and copy["has_totp"] and copy["has_notes"]
    assert post(client, entry_url(copy, "/reveler"), {}).json()["value"] == "une-autre-valeur"
    assert post(client, entry_url(copy, "/reveler"), {"part": "notes"}).json()["value"] == NOTES
    pin = next(f for f in client.get(API + entry_url(copy)).json()["fields"] if f["sealed"])
    assert post(client, entry_url(copy, "/reveler"), {"part": "field", "field": pin["id"]}).json()["value"] == PIN
    assert [h["action"] for h in client.get(API + entry_url(copy, "/historique")).json()["items"]][-1] == "creee"
    login(client, "lea")  # elle peut la modifier, pas la copier dans un coffre
    assert post(client, entry_url(e, "/dupliquer"), {}).status_code == 403
