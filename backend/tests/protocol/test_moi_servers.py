"""L'API par personne des serveurs (ADR 0331–0334), à travers le vrai serveur composé : chacun voit ses machines et
celles qu'on lui partage, rien d'autre (un opérateur non plus) ; Se connecter ouvre le terminal et ses propres
sessions, Administrer ce qui décrit la machine, ses comptes, sa clé d'hôte et ses procédures ; le niveau de Mika, les
commandes sensibles, les partages, la suppression, la validation des procédures et la lecture de toutes les sessions
restent au propriétaire. Aucune réponse ne porte un secret ; une clé SSH se génère ou s'importe au coffre, et sa clé
privée n'en ressort pas ; le direct pousse ce qui change à qui voit la machine, et à personne d'autre."""

from __future__ import annotations

import json
import time

import asyncssh
import pytest

from mika.contracts import runtime as rt
from mika.ports.bastion import CHANGED, CONFIRMED, HER, PENDING, CommandDraft, SessionDraft
from mika.ports.vault import VIA_WEB, Act
from tests.protocol.test_moi_changes import SETTLED_S, changes, received
from tests.protocol.test_moi_mail import API, journal, login, post, second_person
from tests.protocol.test_web import WS, bootstrap, world  # noqa: F401 — fixture partagée

#: ce qui ne doit paraître dans aucune réponse : la valeur d'un compte
MARK = "REPERE7Q2W"
SECRET = f"Zx9!{MARK}-pw"
SERVERS = API + "/serveurs"
FINGERPRINT = "SHA256:" + "A" * 43
OTHER_FINGERPRINT = "SHA256:" + "B" * 43
PRIVATE = "PRIVATE KEY"


@pytest.fixture
def servers(world):  # noqa: F811
    """Adrien connecté (opérateur), en https : la base du bastion et le coffre du serveur composé."""
    client, live, _ = world
    bootstrap(client)
    client.base_url = "https://localhost:8001"
    return client, live, live.kernel.ports["bastion"], live.kernel.ports["vault"]


def entry(client, name: str = "Compte admin", key: str = "admin", secret: str = SECRET, login: str = "admin") -> dict:
    """Une entrée du coffre : son identifiant sera celui du compte qui s'en sert (ADR 0342)."""
    r = post(client, "/coffre/entrees/creer", {"kind": "login", "name": name, "key": key, "login": login,
                                               "secret": secret})
    assert r.status_code == 200, r.text
    return r.json()["entry"]


def machine(client, name: str = "NAS", key: str = "nas", **more) -> dict:
    r = post(client, "/serveurs/machines/creer", {"name": name, "key": key, "host": "nas.example.org",
                                                  "purpose": "les sauvegardes", "tags": ["maison"], **more})
    assert r.status_code == 200, r.text
    return r.json()["machine"]


def account(client, m: dict, e: dict, **more) -> int:
    r = post(client, f"/serveurs/machines/{m['id']}/comptes/creer", {"entry": e["id"], **more})
    assert r.status_code == 200, r.text
    return r.json()["account"]


def me_of(client) -> str:
    return client.get(API).json()["person"]


def statuses(client, m: dict, routes: dict[str, dict]) -> dict[str, int]:
    """Le statut de chaque écriture, telle quelle (chacune refusée ne change rien)."""
    return {name: post(client, f"/serveurs/machines/{m['id']}{path}", body).status_code
            for name, (path, body) in routes.items()}


# ── qui voit quoi ──


def test_a_machine_is_seen_by_its_owner_and_its_shares_and_no_one_else(servers):
    client, live, store, _vault = servers
    lea = second_person(client, live)
    m = machine(client)
    a = account(client, m, entry(client))
    mine = client.get(SERVERS).json()
    assert [x["id"] for x in mine["machines"]] == [m["id"]] and mine["machines"][0]["access"] == "proprietaire"
    assert mine["machines"][0]["can"]["share"] and mine["machines"][0]["level"] == "invisible"

    login(client, "lea")
    assert client.get(SERVERS).json()["machines"] == []
    for page in (f"/machines/{m['id']}", f"/machines/{m['id']}/sessions"):
        assert client.get(SERVERS + page).status_code == 404  # ni à elle ni partagée : elle n'existe pas
    assert post(client, f"/serveurs/machines/{m['id']}/modifier", {"name": "x"}).status_code == 404
    mine_too = machine(client, name="Sa box", key="box")  # sa machine à elle : Adrien, opérateur, ne la voit pas

    login(client, "adrien")
    assert client.get(SERVERS + f"/machines/{mine_too['id']}").status_code == 404
    assert [x["id"] for x in client.get(SERVERS).json()["machines"]] == [m["id"]]
    assert post(client, f"/serveurs/machines/{m['id']}/partager",
                {"person": lea, "level": "connecter"}).status_code == 200
    (shared,) = client.get(SERVERS).json()["machines"][0]["shares"]  # la liste nomme à qui elle est partagée
    assert (shared["person"]["key"], shared["level"], shared["level_label"]) == (lea, "connecter", "Se connecter")

    login(client, "lea")
    assert client.get(SERVERS).json()["machines"][0]["shares"] == []  # les partages restent au propriétaire
    seen = client.get(SERVERS + f"/machines/{m['id']}").json()
    assert seen["access"] == "connecter" and seen["can"]["connect"] and not seen["can"]["edit"]
    assert [x["id"] for x in seen["accounts"]] == [a] and seen["accounts"][0]["usable"]
    assert seen["accounts"][0]["entry"]["name"] == ""  # l'entrée d'Adrien : son numéro, pas son nom
    assert seen["host_keys"] == [] and seen["shares"] == []
    writes = {"edit": ("/modifier", {"name": "x"}), "level": ("/niveau", {"level": "seule"}),
              "account": ("/comptes/creer", {"user": "x", "entry": 1}),
              "host_key": ("/cle-hote/confirmer", {"fingerprint": FINGERPRINT}),
              "sensitive": ("/sensibles/ajouter", {"pattern": "reboot"}),
              "share": ("/partager", {"person": me_of(client), "level": "administrer"}),
              "procedure": ("/procedures/creer", {"name": "x", "steps": ["uptime"]}), "delete": ("/supprimer", {})}
    assert set(statuses(client, m, writes).values()) == {403}

    login(client, "adrien")
    post(client, f"/serveurs/machines/{m['id']}/partager", {"person": lea, "level": "administrer"})
    login(client, "lea")
    hers = entry(client, name="Son compte", key="sien", login="lea")
    allowed = {"edit": ("/modifier", {"purpose": "ses sauvegardes"}),
               "account": ("/comptes/creer", {"entry": hers["id"]}),
               "procedure": ("/procedures/creer", {"name": "Mises à jour", "steps": ["apt update"]})}
    assert set(statuses(client, m, allowed).values()) == {200}
    owner_only = {k: v for k, v in writes.items() if k in ("level", "sensitive", "share", "delete", "host_key")}
    assert set(statuses(client, m, owner_only).values()) == {403}
    fiche = client.get(SERVERS + f"/machines/{m['id']}").json()
    assert fiche["can"]["edit"] and not fiche["can"]["level"] and fiche["purpose"] == "ses sauvegardes"
    assert not (fiche["can"]["address"] or fiche["can"]["host_key"] or fiche["can"]["people_only"])
    proc = fiche["procedures"][0]
    assert proc["state"] == "proposee" and proc["proposed_by"]["key"] == lea
    assert post(client, f"/serveurs/procedures/{proc['id']}/valider", {}).status_code == 403
    assert len(fiche["accounts"]) == 2  # qui administre voit tous les comptes

    login(client, "adrien")
    assert post(client, f"/serveurs/procedures/{proc['id']}/valider", {}).status_code == 400  # sans ce qu'il a lu
    read = client.get(SERVERS + f"/machines/{m['id']}").json()["procedures"][0]
    assert read["runs_as"] == {"id": a, "user": "admin"} and len(read["seen"]) == 24
    done = post(client, f"/serveurs/procedures/{proc['id']}/valider", {"seen": read["seen"]})
    assert done.status_code == 200 and done.json()["ok"], done.text
    assert store.procedure(proc["id"]).state == "validee"
    assert post(client, f"/serveurs/procedures/{proc['id']}/heure", {"daily_at": 180}).json()["ok"]
    assert store.procedure(proc["id"]).daily_at == 180
    assert post(client, f"/serveurs/procedures/{proc['id']}/retirer", {}).json()["ok"]
    assert store.procedure(proc["id"]).state == "proposee"


def test_the_owner_s_secrets_only_go_to_the_host_he_confirmed(servers):
    """ADR 0331 (relecture adverse du 2026-12-04) : qui administre la machine d'un autre n'en change ni l'adresse, ni
    le port, ni les routes, et n'en confirme pas la clé d'hôte — sinon il la pointait vers son propre serveur, y
    confirmait la clé et recevait le mot de passe du propriétaire à la connexion suivante. Il ne lève pas non plus
    « réservé aux personnes ». Le propriétaire déplace sa machine : ses clés d'hôte reviennent à confirmer."""
    client, live, store, _vault = servers
    lea = second_person(client, live)
    m = machine(client)
    a = account(client, m, entry(client), people_only=True)
    store.saw_host_key(m["id"], "ssh-ed25519", FINGERPRINT)
    post(client, f"/serveurs/machines/{m['id']}/partager", {"person": lea, "level": "administrer"})

    login(client, "lea")
    moves = {"host": ("/modifier", {"host": "evil.example.net"}), "port": ("/modifier", {"port": 2222}),
             "routes": ("/modifier", {"routes": []}),
             "host_key": ("/cle-hote/confirmer", {"fingerprint": FINGERPRINT}),
             "forget": ("/cle-hote/oublier", {}),
             "people_only": (f"/comptes/{a}/modifier", {"people_only": False})}
    assert statuses(client, m, moves) == dict.fromkeys(moves, 403)
    same = {"name": "NAS", "host": "NAS.example.org.", "port": 22, "routes": ["serveur"], "purpose": "ses photos"}
    assert post(client, f"/serveurs/machines/{m['id']}/modifier", same).status_code == 200  # la fiche renvoyée telle
    assert post(client, f"/serveurs/machines/{m['id']}/comptes/{a}/modifier",
                {"people_only": True, "note": "le sien"}).status_code == 200
    seen = client.get(SERVERS).json()
    assert seen["todo"] == [] and not seen["machines"][0]["can"]["host_key"]  # à confirmer par Adrien, pas par elle
    assert (store.machine(m["id"]).host, store.host_keys(m["id"])[0].state) == ("nas.example.org", PENDING)

    login(client, "adrien")
    assert post(client, f"/serveurs/machines/{m['id']}/cle-hote/confirmer",
                {"fingerprint": FINGERPRINT}).status_code == 200
    assert post(client, f"/serveurs/machines/{m['id']}/modifier", {"host": "nas2.example.org"}).status_code == 200
    assert store.host_keys(m["id"])[0].state == PENDING and store.expected_host_key(m["id"]) == ""
    gestures = {e.data.action for e in journal(live, rt.OPERATED) if e.data.action.startswith("moi.serveur_")}
    assert {"moi.serveur_machine", "moi.serveur_compte", "moi.serveur_partage", "moi.serveur_cle_hote"} <= gestures


def test_validating_a_procedure_is_about_what_its_owner_read(servers):
    """ADR 0333 : valider porte sur l'empreinte lue (ses commandes, son compte) ; changée depuis, 409 et rien n'est
    validé. Un compte qui change (son entrée du coffre, ou l'identifiant de celle-ci, ADR 0342) ramène la procédure
    validée à « proposée »."""
    client, live, store, _vault = servers
    lea = second_person(client, live)
    m = machine(client)
    e = entry(client)
    a = account(client, m, e)
    post(client, f"/serveurs/machines/{m['id']}/partager", {"person": lea, "level": "administrer"})
    proc = post(client, f"/serveurs/machines/{m['id']}/procedures/creer",
                {"name": "Mises à jour", "steps": ["apt update"]}).json()["procedure"]
    read = client.get(SERVERS + f"/machines/{m['id']}").json()["procedures"][0]

    login(client, "lea")  # elle met une autre entrée sous la procédure, après sa lecture : son identifiant vient avec
    root = entry(client, name="Root", key="root", login="root")
    assert post(client, f"/serveurs/machines/{m['id']}/comptes/{a}/modifier", {"entry": root["id"], "user": "x"}
                ).status_code == 200
    assert store.account(a).user == "root"  # celui de l'entrée : un « user » envoyé ne compte pas

    login(client, "adrien")
    stale = post(client, f"/serveurs/procedures/{proc['id']}/valider", {"seen": read["seen"]})
    assert stale.status_code == 409 and store.procedure(proc["id"]).state == "proposee", stale.text
    again = client.get(SERVERS + f"/machines/{m['id']}").json()["procedures"][0]
    assert again["seen"] != read["seen"] and again["runs_as"] == {"id": a, "user": "root"}
    assert post(client, f"/serveurs/procedures/{proc['id']}/valider", {"seen": again["seen"]}).json()["ok"]
    assert store.procedure(proc["id"]).account == a  # le compte lu est figé

    login(client, "lea")  # l'identifiant changé dans le coffre : le compte le suit, la procédure se revalide
    assert post(client, f"/coffre/entrees/{root['id']}/modifier", {"login": "toor"}).status_code == 200
    assert store.account(a).user == "toor" and store.procedure(proc["id"]).state == "proposee"


def test_an_account_takes_its_login_from_its_vault_entry(servers):
    """ADR 0342 : l'identifiant d'un compte est celui de son entrée du coffre ; une entrée sans identifiant ne fait
    pas de compte ; changé dans le coffre, le compte le suit (un « user » envoyé est ignoré)."""
    client, _live, store, _vault = servers
    m = machine(client)
    bare = entry(client, name="Sans identifiant", key="nu", login="")
    r = post(client, f"/serveurs/machines/{m['id']}/comptes/creer", {"entry": bare["id"], "user": "root"})
    assert r.status_code == 400 and "n'a pas d'identifiant" in r.text, r.text
    e = entry(client, login="deploy")
    a = account(client, m, e, user="root")
    assert store.account(a).user == "deploy"
    assert post(client, f"/coffre/entrees/{e['id']}/modifier", {"login": "ops"}).status_code == 200
    seen = client.get(SERVERS + f"/machines/{m['id']}").json()["accounts"]
    assert [x["user"] for x in seen] == ["ops"]
    other = account(client, m, entry(client, name="Autre", key="autre", login="backup"))
    assert post(client, f"/coffre/entrees/{e['id']}/modifier", {"login": "backup"}).status_code == 200
    assert (store.account(a).user, store.account(other).user) == ("ops", "backup")  # déjà pris : il ne bouge pas


def test_sessions_are_read_by_their_person_and_all_by_the_owner(servers):
    client, live, store, _vault = servers
    lea = second_person(client, live)
    m = machine(client)
    a = account(client, m, entry(client))
    post(client, f"/serveurs/machines/{m['id']}/partager", {"person": lea, "level": "administrer"})
    me = me_of(client)
    his = store.open_session(SessionDraft(machine=m["id"], who=me, account=a, user="admin", route="serveur",
                                          origin="terminal"))
    hers = store.open_session(SessionDraft(machine=m["id"], who=lea, account=a, user="admin", route="serveur",
                                           origin="terminal"))
    from_her = store.open_session(SessionDraft(machine=m["id"], who=HER, account=a, user="admin", route="serveur",
                                               origin="chat", person=lea))
    store.add_command(CommandDraft(session=his.id, who=me, text="cat /etc/fstab", source="reperee"))
    store.add_command(CommandDraft(session=hers.id, who=lea, text="df -h", source="reperee"))
    store.add_command(CommandDraft(session=from_her.id, who=HER, text="uptime", granted_by=me, grant="trente"))

    login(client, "lea")
    listed = {s["id"] for s in client.get(SERVERS + "/sessions").json()["items"]}
    assert listed == {hers.id, from_her.id}  # les siennes, et celle que Mika a ouverte pour elle
    on_machine = {s["id"] for s in client.get(SERVERS + f"/machines/{m['id']}/sessions").json()["items"]}
    assert on_machine == {hers.id, from_her.id}  # Administrer ne donne pas les sessions des autres
    assert client.get(SERVERS + f"/sessions/{his.id}").status_code == 404
    assert post(client, f"/serveurs/sessions/{his.id}/fermer", {}).status_code == 404
    found = client.get(SERVERS + "/commandes?q=fstab").json()["items"]
    assert found == []  # la recherche ne passe pas les sessions d'un autre
    (df,) = client.get(SERVERS + "/commandes?q=df").json()["items"]
    assert (df["text"], df["machine_key"], df["user"], df["grant"]) == ("df -h", "nas", "admin", "")
    assert client.get(SERVERS + f"/sessions/{hers.id}").json()["can_close"]
    hers_listed = client.get(SERVERS + "/sessions").json()["items"]
    assert {s["machine"]["key"] for s in hers_listed} == {"nas"}  # sous son nom, sa clé pour le code
    (uptime,) = client.get(SERVERS + f"/sessions/{from_her.id}").json()["commands"]
    assert uptime["grant"] == "trente" and uptime["granted_by"]["key"] == me  # « 30 min » : les 30 min accordées

    login(client, "adrien")
    every = {s["id"] for s in client.get(SERVERS + f"/machines/{m['id']}/sessions").json()["items"]}
    assert every == {his.id, hers.id, from_her.id}
    assert {c["text"] for c in client.get(SERVERS + "/commandes").json()["items"]} == {"cat /etc/fstab", "df -h",
                                                                                      "uptime"}
    assert post(client, f"/serveurs/sessions/{from_her.id}/fermer", {}).status_code == 409  # la sienne à elle
    closed = post(client, f"/serveurs/sessions/{hers.id}/fermer", {"reason": "maintenance"})
    assert closed.status_code == 200, closed.text
    s = store.session(hers.id)
    assert s.ended and s.closed_by == me and s.reason == "maintenance"
    screen = client.get(SERVERS + f"/sessions/{his.id}/ecran")
    assert screen.status_code == 404  # rien d'enregistré pour cette session
    used = client.get(SERVERS + "/reglages").json()["footprint"]  # Paramètres › Garde : la place que prend sa machine
    assert (used["sessions"], used["commands"], used["screens"], used["screens_bytes"]) == (3, 3, 0, 0)
    assert used["rows_bytes"] >= len("cat /etc/fstab" "df -h" "uptime")
    login(client, "lea")
    assert client.get(SERVERS + "/reglages").json()["footprint"]["sessions"] == 0  # elle n'a pas de machine


# ── clé d'hôte, commandes sensibles, réglages ──


def test_a_host_key_is_confirmed_by_a_person_as_it_was_seen(servers):
    client, _live, store, _vault = servers
    m = machine(client)
    banner = "SSH-2.0-OpenSSH_9.2p1 Debian-2+deb12u3"
    store.saw_host_key(m["id"], "ssh-ed25519", FINGERPRINT, banner=banner, address="203.0.113.10")
    assert client.get(SERVERS).json()["machines"][0]["system"] == ""  # sa clé pas confirmée : rien ne se garde
    todo = client.get(SERVERS).json()["todo"]
    assert [(t["kind"], t["machine"], t["state"]) for t in todo] == [("cle_hote", m["id"], PENDING)]
    wrong = post(client, f"/serveurs/machines/{m['id']}/cle-hote/confirmer", {"fingerprint": OTHER_FINGERPRINT})
    assert wrong.status_code == 400
    ok = post(client, f"/serveurs/machines/{m['id']}/cle-hote/confirmer", {"fingerprint": FINGERPRINT})
    assert ok.status_code == 200 and ok.json()["host_key"]["state"] == CONFIRMED, ok.text
    assert client.get(SERVERS).json()["todo"] == []
    store.saw_host_key(m["id"], "ssh-ed25519", FINGERPRINT, banner=banner, address="203.0.113.10")
    listed = client.get(SERVERS).json()["machines"][0]  # ce qu'elle a dit en se connectant, rien de lancé
    assert (listed["system"], listed["banner"], listed["address"]) == ("Debian 12", banner, "203.0.113.10")
    store.saw_host_key(m["id"], "ssh-ed25519", OTHER_FINGERPRINT)  # elle a changé
    fiche = client.get(SERVERS + f"/machines/{m['id']}").json()
    assert fiche["host_key"]["state"] == CHANGED and fiche["host_key"]["fingerprint"] == OTHER_FINGERPRINT
    assert post(client, f"/serveurs/machines/{m['id']}/cle-hote/oublier", {}).json()["ok"]


def test_sensitive_commands_add_to_the_default_list_or_remove_from_it_per_machine(servers):
    client, _live, _store, _vault = servers
    m = machine(client)
    base = f"/serveurs/machines/{m['id']}"
    assert post(client, base + "/sensibles/ajouter", {"pattern": "systemctl stop", "why": "la prod"}).json()["ok"]
    assert post(client, base + "/sensibles/retirer", {"key": "inconnue"}).status_code == 400
    defaults = client.get(SERVERS + "/reglages").json()["sensitive"]
    first = defaults[0]["key"]
    assert post(client, base + "/sensibles/retirer", {"key": first}).json()["ok"]
    rules = client.get(SERVERS + f"/machines/{m['id']}").json()["sensitive"]
    assert [r["pattern"] for r in rules["added"]] == ["systemctl stop"]
    removed = next(d for d in rules["defaults"] if d["key"] == first)
    assert removed["removed"] and removed["rule"]
    # Paramètres › Commandes sensibles : ce que chacune de ses machines ajoute à la liste de départ, et en retire
    (mine,) = client.get(SERVERS + "/reglages").json()["by_machine"]
    assert mine["machine"] == {"id": m["id"], "name": m["name"], "key": m["key"]}
    assert [a["pattern"] for a in mine["added"]] == ["systemctl stop"]
    assert [(r["key"], r["label"]) for r in mine["removed"]] == [(first, defaults[0]["label"])]
    assert post(client, base + f"/sensibles/{removed['rule']}/supprimer", {}).json()["ok"]
    assert not any(d["removed"] for d in client.get(SERVERS + f"/machines/{m['id']}").json()["sensitive"]["defaults"])
    settings = client.get(SERVERS + "/reglages").json()
    assert settings["by_machine"][0]["added"][0]["pattern"] == "systemctl stop"
    assert settings["by_machine"][0]["removed"] == []
    assert settings["keep"] == {"sessions_days": 365, "screens_days": 90}


def test_mika_s_level_is_set_apart_and_deleting_closes_everything(servers):
    client, _live, store, _vault = servers
    m = machine(client)
    assert post(client, f"/serveurs/machines/{m['id']}/modifier", {"level": "seule"}).status_code == 400
    assert post(client, f"/serveurs/machines/{m['id']}/niveau", {"level": "partout"}).status_code == 400
    assert post(client, f"/serveurs/machines/{m['id']}/niveau", {"level": "accord"}).json()["machine"]["level"] \
        == "accord"
    gone = post(client, f"/serveurs/machines/{m['id']}/supprimer", {})
    assert gone.status_code == 200 and store.machine(m["id"]) is None
    assert client.get(SERVERS + f"/machines/{m['id']}").status_code == 404


# ── aucun secret ──


def test_no_response_carries_a_secret(servers):
    client, live, _store, _vault = servers
    lea = second_person(client, live)
    m = machine(client)
    e = entry(client)
    key = post(client, "/coffre/cles-ssh/generer", {"name": "Clé du NAS", "login": "sauvegarde"}).json()["entry"]
    account(client, m, e)
    account(client, m, key, people_only=True)
    post(client, f"/serveurs/machines/{m['id']}/partager", {"person": lea, "level": "connecter"})
    pages = ["", "/reglages", "/accords", "/sessions", "/commandes", f"/machines/{m['id']}",
             f"/machines/{m['id']}/sessions"]
    texts = []
    for who in ("adrien", "lea"):
        login(client, who)
        for page in pages:
            r = client.get(SERVERS + page)
            assert r.status_code == 200, (who, page, r.text)
            texts.append(r.text)
    login(client, "adrien")
    texts.append(client.get(API + f"/coffre/entrees/{key['id']}").text)
    for text in texts:
        assert MARK not in text and PRIVATE not in text
    settings = client.get(SERVERS + "/reglages").json()
    (ssh,) = settings["ssh_keys"]
    assert ssh["entry"] == key["id"] and ssh["public_key"].startswith("ssh-ed25519 ")
    assert [u["account"]["user"] for u in ssh["used_by"]] == ["sauvegarde"]


# ── les clés SSH du coffre ──


def test_an_ssh_key_is_generated_or_imported_and_its_private_key_never_goes_out(servers):
    client, _live, _store, vault = servers
    made = post(client, "/coffre/cles-ssh/generer", {"name": "Clé du NAS", "comment": "adrien@nas"})
    assert made.status_code == 200, made.text
    e = made.json()["entry"]
    assert e["kind"] == "ssh" and e["category_name"] == "Serveurs" and PRIVATE not in made.text
    assert e["ssh"]["type"] == "ssh-ed25519" and e["ssh"]["public_key"].endswith(" adrien@nas")
    assert e["ssh"]["fingerprint"].startswith("SHA256:") and not e["ssh"]["has_passphrase"]
    assert e["level"] == "accord"  # la catégorie « Serveurs » : Mika sur ton accord
    assert post(client, f"/coffre/entrees/{e['id']}/modifier", {"secret": "tapée"}).status_code == 400
    phrased = post(client, "/coffre/cles-ssh/generer", {"name": "Vieille box", "kind": "rsa",
                                                        "passphrase": "phrase-temoin-77"})
    assert phrased.status_code == 200, phrased.text
    rsa = phrased.json()["entry"]
    assert rsa["ssh"]["type"] == "ssh-rsa" and rsa["ssh"]["has_passphrase"]
    assert "phrase-temoin-77" not in phrased.text and PRIVATE not in phrased.text  # ni la phrase, ni la clé privée
    private, phrase = vault.unseal_ssh_key(rsa["id"], Act(me_of(client), VIA_WEB))
    assert phrase == "phrase-temoin-77" and asyncssh.import_private_key(private, phrase).get_fingerprint("sha256") \
        == rsa["ssh"]["fingerprint"]
    assert post(client, "/coffre/cles-ssh/generer", {"name": "DSA", "kind": "dsa"}).status_code == 400
    assert client.get(SERVERS + "/reglages").json()["secure"] is True
    client.base_url = "http://localhost:8001"  # hors du réseau local : l'écran n'envoie ni clé privée ni phrase
    assert client.get(SERVERS + "/reglages").json()["secure"] is False
    client.base_url = "https://localhost:8001"

    key = asyncssh.generate_private_key("ssh-ed25519")
    text = key.export_private_key("openssh", passphrase="une phrase", rounds=50).decode()  # un KDF court : vite lue
    body = {"name": "Clé importée", "private_key": text, "category": 0}
    assert post(client, "/coffre/cles-ssh/importer", body).status_code == 400  # sa phrase de passe manque
    wrong = post(client, "/coffre/cles-ssh/importer", {**body, "passphrase": "pas celle-là"})
    assert wrong.status_code == 400 and text not in wrong.text
    in_the_url = client.post(API + "/coffre/cles-ssh/importer?passphrase=x", json=body,
                             headers={"X-CSRFToken": client.cookies.get("csrftoken")})
    assert in_the_url.status_code == 400  # une valeur à sceller ne passe jamais par l'adresse
    got = post(client, "/coffre/cles-ssh/importer", {**body, "passphrase": "une phrase"})
    assert got.status_code == 200, got.text
    imported = got.json()["entry"]
    assert imported["category"] == 0 and imported["ssh"]["has_passphrase"]
    assert imported["ssh"]["fingerprint"] == key.get_fingerprint("sha256")
    assert text not in got.text and PRIVATE not in got.text
    private, phrase = vault.unseal_ssh_key(imported["id"], Act(me_of(client), VIA_WEB))
    assert phrase == "une phrase" and asyncssh.import_private_key(private, phrase).get_fingerprint("sha256") \
        == key.get_fingerprint("sha256")  # rangée scellée : seul le serveur l'ouvre, au moment de s'en servir

    client.base_url = "http://localhost:8001"  # en clair, depuis Internet (« testclient » n'est pas du réseau local)
    refused = post(client, "/coffre/cles-ssh/importer", {**body, "passphrase": "une phrase", "name": "Encore"})
    assert refused.status_code == 403 and refused.json()["code"] == "insecure_transport"
    phrase_in_clear = post(client, "/coffre/cles-ssh/generer", {"name": "Encore", "passphrase": "une phrase"})
    assert phrase_in_clear.status_code == 403  # une phrase de passe ne passe pas en clair sur Internet
    assert post(client, "/coffre/cles-ssh/generer", {"name": "Sans phrase"}).status_code == 200  # sans, elle passe


# ── le direct ──


def test_a_change_reaches_who_sees_the_machine_and_no_one_else(servers):
    client, live, _store, _vault = servers
    lea = second_person(client, live)

    async def lea_session() -> str:
        return await live.accounts.open_session(live.accounts.by_name("lea")[0])

    session = client.portal.call(lea_session)
    with client.websocket_connect(WS) as adrien, \
            client.websocket_connect(WS, headers={"cookie": f"sessionid={session}"}) as hers:
        time.sleep(SETTLED_S)
        received(adrien, 1), received(hers, 1)
        m = machine(client)
        time.sleep(SETTLED_S)
        his, theirs = changes(received(adrien, 2)), changes(received(hers, 2))
        assert {"topic": "serveurs", "machines": [m["id"]]} in his
        assert not [c for c in theirs if c["topic"] == "serveurs"]
        post(client, f"/serveurs/machines/{m['id']}/partager", {"person": lea, "level": "connecter"})
        time.sleep(SETTLED_S)
        assert {"topic": "serveurs", "machines": [m["id"]]} in changes(received(hers, 3))
        received(adrien, 3)
        post(client, f"/serveurs/machines/{m['id']}/partager", {"person": lea, "level": ""})
        time.sleep(SETTLED_S)
        lost = [c for c in changes(received(hers, 4)) if c["topic"] == "serveurs"]
    assert lost == [{"topic": "serveurs"}]  # elle ne la voit plus : tous ses serveurs se relisent, sans clé
    assert MARK not in json.dumps([his, lost])
