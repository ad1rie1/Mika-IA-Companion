"""L'inspecteur complet (M8) : chaque page s'ouvre, chaque vue de faculté se
rend, chaque formulaire exige son jeton, et les réglages font ce qu'ils disent
— persona et tempérament journalisés, surcharges validées, comptes sans
verrouillage, approbations, apps forgées configurées."""

from __future__ import annotations

import html
import json
import re

import pytest

from mika.app.console import NAVIGATION
from mika.contracts import runtime as rt
from mika.contracts import self_ as self_c
from mika.kernel.events import Content, Origin
from mika.ports.mail import Draft as MailDraft
from mika.runtime.inspection import Inspection
from mika.sim.outside import FakeMail
from tests.fixtures.console_html import ConsoleHTML
from tests.protocol.test_web import WS, bootstrap, recv_until, world  # noqa: F401 — fixture partagée


def html_of(r) -> str:
    return html.unescape(r.text)


def token(client) -> str:
    return client.cookies.get("csrftoken")


def post(client, path: str, **data: str):
    return client.post(path, data={"csrf": token(client), **data})


def every_page(client, url: str, limit: int = 50) -> str:
    """Une page et toutes celles qui la suivent (« → », « Plus anciens → ») : toute table est paginée."""
    out, seen = [], set()
    while url and url not in seen and len(seen) < limit:
        seen.add(url)
        page = html_of(client.get(url))
        out.append(page)
        nxt = re.search(r'<a href="([^"]+)" rel="next">', page)
        url = (url.split("?")[0] + nxt.group(1).replace("&amp;", "&")) if nxt else ""
    return "\n".join(out)


def converse(client) -> None:
    with client.websocket_connect(WS) as ws:
        ws.receive_json(), ws.receive_json()
        ws.send_json({"type": "chat", "message": "raconte-moi ta journée", "client_msg_id": "p1"})
        recv_until(ws, "speech")


def test_every_page_and_every_faculty_view_opens(world):  # noqa: F811
    client, live, _ = world
    bootstrap(client)
    converse(client)
    views = client.portal.call(Inspection(live.kernel).views)
    assert len(views) >= 20  # chaque faculté déclare les siennes
    for group in NAVIGATION:
        for d in group.items:
            base = f"/admin/{d.key}"
            r = client.get(base)
            assert r.status_code == 200 and d.label in html_of(r), (d.key, r.status_code)
            ConsoleHTML(r.text).check()
            slugs = [k.split(".", 1)[1] for k in d.builtin] + [v.name for v in views if v.section == d.key]
            if d.layout == "menu":  # chacune de ses pages (les réglages : leur annuaire)
                listing = html_of(client.get(f"{base}/apercu")) if d.key == "reglages" else html_of(r)
                found = re.findall(rf'href="({base}/[\w-]+)"', listing)
                slugs = list(dict.fromkeys(u.rsplit("/", 1)[1] for u in found))
                assert len(slugs) >= 5, (d.key, slugs)
            for slug in slugs:
                r = client.get(f"{base}/{slug}", follow_redirects=True)
                page = html_of(r)
                assert r.status_code == 200 and "Cette vue a échoué" not in page, (d.key, slug, r.status_code)
                ConsoleHTML(r.text).check()
    for v in views:
        r = client.get(f"/admin/facultes/{v.owner}/{v.name}")
        assert r.status_code == 200 and "Cette vue a échoué" not in html_of(r), (v.owner, v.name)
    listed = every_page(client, "/admin/systeme/vues")
    titles = [self_c.named(v.title, live.kernel.mind.frame().get(self_c.PERSONA)) for v in views]  # son nom à sa place
    assert self_c.NAME_SLOT not in listed and all(t in listed for t in titles), [t for t in titles if t not in listed]
    assert client.get("/admin/facultes/nobody/nothing").status_code == 404
    assert client.get("/admin/nulle-part").status_code == 404


def test_why_did_she_say_that(world):  # noqa: F811
    client, live, _ = world
    bootstrap(client)
    converse(client)
    ended = client.portal.call(lambda: live.kernel.mind.store.latest([rt.EPISODE_ENDED.name], 1))[0]
    said = html_of(client.get(f"/admin/episode/{ended.correlation}?onglet=dit"))
    assert "Ce qu'elle a dit" in said and "ce que le prompt lui montrait" in said
    decision = html_of(client.get(f"/admin/episode/{ended.correlation}?onglet=decision"))
    # le message auquel elle répond est en bulle dans « Ce qui l'a lancé », avec son lien : « En bref » ne le redit pas
    assert "Message déclencheur" in decision and "en réponse à" not in decision and "perception:" not in decision
    cause = re.search(r'/admin/evenement/(\d+)">message n°', decision)
    event = html_of(client.get(f"/admin/evenement/{cause.group(1)}"))
    assert "réduit par" in event and "Fil des conversations" in event and "Ce qu'il a déclenché" in event
    # son parcours dit aussi son type et l'état du journal qu'il a lu ; son origine se dit en mots
    assert "état lu" in event and "lu sur la tête" not in event and "origine : external" not in event
    assert client.get("/admin/evenement/999999").status_code == 404
    # un filtre qui ressemble à du SQL ne casse rien
    assert client.get("/admin/systeme/chronologie?type=%25'%20OR%201=1--&correlation=x").status_code == 200


def test_health_is_public_but_says_only_names_and_states(world):  # noqa: F811
    client, live, _ = world
    r = client.get("/health")
    body = r.json()
    assert r.status_code == 200 and body["ready"] is True and body["status"] in ("ok", "degraded")
    assert set(body["checks"]) >= {"journal", "slices", "loops", "projections", "processes", "outbox", "llm"}
    assert set(body["checks"].values()) <= {"ok", "degraded", "ko"}
    assert r.headers["cache-control"] == "no-store"
    bootstrap(client)
    detail = html_of(client.get("/admin/systeme/sante"))
    assert "Processus" in detail and "Sonde publique" in detail


def test_every_form_needs_its_token(world):  # noqa: F811
    client, live, _ = world
    # Le contrôle porte sur les POST refusés. Une note de lien social créée
    # en parallèle ne doit pas être prise pour une écriture de formulaire.
    async def stop_processes():
        live.kernel.scheduler.stop()
        await live.kernel.scheduler.cancel_all()

    client.portal.call(stop_processes)
    bootstrap(client)
    head = client.portal.call(lambda: live.kernel.mind.head)
    for path in ("modeles", "personnalite", "parametres", "canaux", "sens", "comptes"):
        r = client.post(f"/admin/reglages/{path}", data={"_section": "personnage", "_champs": "name",
                                                              "name": "Pirate", "action": "create"})
        assert r.status_code in (200, 403) and "Jeton de formulaire invalide" in html_of(r), path
    refused = client.post("/admin/approbations", data={"proposal": "1", "decision": "approve"})
    assert "Jeton de formulaire invalide" in html_of(refused)
    assert client.portal.call(lambda: live.kernel.mind.head) == head  # rien n'a été écrit
    assert client.portal.call(live.settings.persona_yaml) is None


def test_accounts_are_managed_without_ever_locking_out(world):  # noqa: F811
    client, live, _ = world
    bootstrap(client)
    client.get("/admin/reglages/comptes")
    weak = post(client, "/admin/reglages/comptes", action="create", username="bea", password="12345678")
    assert "numérique" in html_of(weak)
    created = post(client, "/admin/reglages/comptes", action="create", username="bea", password="longue-phrase-secrete")
    assert "Utilisateur ajouté" in html_of(created) and "user_2" in html_of(created)
    alone = post(client, "/admin/reglages/comptes", action="update", account="1", active="on")  # sans « opérateur »
    assert "dernier opérateur actif" in html_of(alone)
    accounts = client.portal.call(live.accounts.all)
    assert accounts[0].operator and not accounts[1].operator
    # créer et modifier un compte sont audités (sans contenu) et paraissent dans le journal des modifications
    post(client, "/admin/reglages/comptes", action="update", account="2", active="on", operator="on")
    ops = client.portal.call(lambda: live.kernel.mind.store.latest([rt.OPERATED.name], 20))
    actions = [json.loads(o.data)["action"] for o in ops]
    assert "console.comptes.creer" in actions and "console.comptes.modifier" in actions
    journal = html_of(client.get("/admin/reglages/journal"))
    assert "comptes.creer" in journal and "longue-phrase-secrete" not in journal
    # une page par geste : la liste, créer, modifier
    assert "Ajouter un utilisateur" in html_of(client.get("/admin/reglages/comptes?nouveau=1"))
    assert "Nouveau mot de passe" in html_of(client.get("/admin/reglages/comptes?compte=2"))


def test_connected_apps_are_listed_without_secret_and_revocable(world):  # noqa: F811
    """ADR 0062 : la page d'un compte montre ses applications connectées (jamais le secret) ; « révoquer » exige
    le jeton de formulaire, ferme le jeton, et s'audite."""
    client, live, _ = world
    bootstrap(client)
    # ce client est un navigateur (il pose une Origin) : le téléphone, lui, passe par POST /auth/token
    info, raw = client.portal.call(lambda: live.accounts.create_token(1, "Pixel d'Adrien", client="mobile",
                                                                      source="login"))
    token_id = info.id
    page = html_of(client.get("/admin/reglages/comptes?compte=1"))
    assert "Applications connectées" in page and "Pixel d'Adrien" in page and "Téléphone" in page
    assert raw not in page and raw[3:20] not in page  # le secret ne paraît jamais
    forged = client.post("/admin/reglages/comptes", data={"action": "revoke_token", "account": "1",
                                                              "token": str(token_id)})
    assert "Jeton de formulaire invalide" in html_of(forged)
    assert [t.revoked for t in client.portal.call(live.accounts.tokens, 1)] == [False]
    elsewhere = post(client, "/admin/reglages/comptes", action="revoke_token", account="2", token=str(token_id))
    assert "pas à ce compte" in html_of(elsewhere)
    done = post(client, "/admin/reglages/comptes", action="revoke_token", account="1", token=str(token_id))
    assert "Application révoquée" in html_of(done)
    assert [t.revoked for t in client.portal.call(live.accounts.tokens, 1)] == [True]
    ops = client.portal.call(lambda: live.kernel.mind.store.latest([rt.OPERATED.name], 20))
    assert "console.comptes.revoquer_jeton" in [json.loads(o.data)["action"] for o in ops]


def test_an_operator_approves_from_the_inspector(world):  # noqa: F811
    """Un mail proposé depuis un brouillon s'approuve depuis la page ; une proposition sans brouillon (la forme
    d'avant les brouillons) ne peut pas partir telle quelle."""
    client, live, _ = world
    bootstrap(client)
    kernel = live.kernel
    box = kernel.ports["mail"] = FakeMail()  # le montage n'a pas de boîte configurée : une boîte simulée
    mail = box.save_draft(MailDraft(id="", account="", to="alice@exemple.fr", subject="Coucou", body="Bonjour !"))

    def propose(args: dict) -> int:
        draft = rt.EFFECT_PROPOSED.draft(capability="email.send", owner="email", args_json=json.dumps(args),
                                         summary=Content.of("Envoyer à alice@exemple.fr : « Coucou »"),
                                         context="email")
        return client.portal.call(lambda: kernel.mind.append([draft], emitter="runtime", correlation="test",
                                                             origin=Origin.EXTERNAL)).seqs[-1]

    legacy = propose({"to": "alice@exemple.fr", "subject": "Coucou"})
    blocked = post(client, "/admin/approbations", proposal=str(legacy), decision="approve")
    assert "Ça ne peut pas partir tel quel" in html_of(blocked) and box.sent == []
    post(client, "/admin/approbations", proposal=str(legacy), decision="reject")
    proposal = propose({"draft": mail.id, "_apercu": box.preview(mail.id).digest})
    page = html_of(client.get("/admin/approbations"))
    assert "alice@exemple.fr" in page and "Approuver" in page  # ce qui partira, tel quel
    r = post(client, "/admin/approbations", proposal=str(proposal), decision="approve", note="ok")
    assert r.status_code == 200 and "Approuvé" in html_of(r) and "Rien n'attend ta décision" in html_of(r)
    resolved = client.portal.call(lambda: kernel.mind.store.latest([rt.EFFECT_RESOLVED.name], 5))
    assert resolved and json.loads(resolved[0].data)["by"] == "user_1"
    again = post(client, "/admin/approbations", proposal=str(proposal), decision="reject")
    assert "déjà décidée" in html_of(again)


def test_reports_are_listed_and_never_escape_their_folder(tmp_path):
    from starlette.testclient import TestClient

    from mika.adapters.llm.config import LiveGateway
    from mika.adapters.vectors import HashEmbedder
    from mika.adapters.web.app import WebConfig
    from mika.app.server import build
    from tests.protocol.test_web import ORIGIN

    reports = tmp_path / "rapports"
    reports.mkdir()
    (reports / "rapide.md").write_text("# Voie rapide\nS01 ✔", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("à ne pas lire", encoding="utf-8")
    app, _ = build(tmp_path / "data", web=WebConfig(), gateway=LiveGateway(), embedder=HashEmbedder(),
                   reports=reports)
    with TestClient(app, base_url="http://localhost:8001", headers={"Origin": ORIGIN}) as client:
        bootstrap(client)
        listing = html_of(client.get("/admin/systeme/simulations"))
        assert "rapide.md" in listing
        assert "S01" in html_of(client.get("/admin/systeme/simulations?fichier=rapide.md"))
        escaped = html_of(client.get("/admin/systeme/simulations?fichier=../secret.txt"))
        assert "à ne pas lire" not in escaped and "Fichier inconnu" in escaped
        # sans modèle : la santé le dit, elle répond quand même
        health = client.get("/health").json()
        assert health["status"] == "degraded" and health["checks"]["llm"] == "degraded"


def test_the_old_forge_settings_address_leads_to_the_apps(world):  # noqa: F811
    client, _, _ = world
    bootstrap(client)
    r = client.get("/admin/reglages/apps", follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "/admin/apps"
    assert client.get("/admin/forge", follow_redirects=False).headers["location"] == "/admin/apps"


def test_the_old_page_of_an_object_leads_to_its_fiche(world):  # noqa: F811
    """Les vues cachées gardées pour d'anciens liens sont devenues des redirections, dans la table centrale (ADR 0217)."""
    client, _, _ = world
    bootstrap(client)
    moved = {"/admin/facultes/identity/personne?handle=ext_5": "/admin/fiche/handle/ext_5",
             "/admin/facultes/identity/personne": "/admin/identites/annuaire",
             "/admin/facultes/forge/app?app=cafe": "/admin/fiche/app/cafe",
             "/admin/facultes/forge/app": "/admin/apps",
             "/admin/personnes/liens?person=user_2": "/admin/fiche/person/user_2?onglet=lien",
             # une clé qui ressemble à un chemin reste une clé
             "/admin/facultes/forge/app?app=../../etc": "/admin/fiche/app/..%2F..%2Fetc"}
    for old, new in moved.items():
        r = client.get(old, follow_redirects=False)
        assert r.status_code == 301 and r.headers["location"] == new, old
    # l'adresse d'avant la vue : l'onglet de la destination, puis la fiche
    via_view = client.get("/admin/facultes/social/liens?person=user_2", follow_redirects=False)
    assert via_view.status_code == 303 and via_view.headers["location"] == "/admin/personnes/liens?person=user_2"
    assert client.get("/admin/personnes/liens", follow_redirects=False).status_code == 200  # la liste reste


@pytest.mark.slow
def test_a_backup_taken_while_she_talks_is_consistent(world, tmp_path):  # noqa: F811
    import threading
    from pathlib import Path

    from mika.app import backup

    client, live, _ = world
    bootstrap(client)
    data = Path(live.kernel.mind.store.mind_path).parent
    done: list = []
    with client.websocket_connect(WS) as ws:
        ws.receive_json(), ws.receive_json()
        worker = threading.Thread(target=lambda: done.append(backup.backup(data, tmp_path / "archives")))
        for i in range(4):
            ws.send_json({"type": "chat", "message": f"message {i}", "client_msg_id": f"b{i}"})
            if i == 1:
                worker.start()
            recv_until(ws, "speech")
        worker.join(timeout=120)
    [made] = done
    head = client.portal.call(lambda: live.kernel.mind.head)
    assert 0 < made.head <= head  # une copie cohérente, prise en marche
    assert backup.verify(made.archive).state == made.state
