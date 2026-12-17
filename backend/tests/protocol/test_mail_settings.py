"""Courrier › Paramètres (ADR 0173) : les réglages du courrier vivent dans le Courrier, derrière le bouton en haut à
droite — ses boîtes en cartes, une boîte sur sa page, et les paramètres généraux du courrier (relevé, ce qu'elle en
dit, ses brouillons). Ce qui s'y enregistre passe par les réglages et les paramètres, comme ailleurs ; un formulaire
refusé se remontre dans le Courrier, et l'ancienne adresse (Réglages › Plugins › Boîtes aux lettres) y mène. Une
boîte retirée, d'ici ou par ``mika mail remove``, emporte ce qui était gardé d'elle (ADR 0339)."""

from __future__ import annotations

import html
import re
from types import SimpleNamespace

import pytest

from mika.adapters.mail.cache import MailCache
from mika.adapters.signin.microsoft import DEFAULT_APPLICATION
from mika.app import cli, schema
from mika.app.connections import ConnectionSettings
from mika.app.domains.mail.settings import MailSettings
from mika.inspector.catalog import Builtin, Destination, NavGroup, check
from mika.kernel.registry import CompositionError
from mika.ports.mail import Mail
from mika.sim.outside import FakeMail
from tests.fixtures.console_html import ConsoleHTML
from tests.protocol.test_web import bootstrap, world  # noqa: F401 — fixture partagée

PAGE = "/admin/courrier/parametres"
#: où s'enregistrent ses boîtes et ses paramètres (les réglages, les paramètres internes)
SAVE = "/admin/reglages/boites"
PARAMS = "/admin/reglages/comportement-email"
ACCOUNT = {"_section": "courrier", "_enregistrement": "accounts", "_ancienne": "", "_cle": "perso",
           "_champs": ["label", "address", "imap_host", "user"], "label": "Personnel", "address": "moi@exemple.org",
           "imap_host": "imap.exemple.org", "user": "moi"}


def post(client, path: str, data: dict, **kw):
    return client.post(path, data={"csrf": client.cookies.get("csrftoken"), **data}, **kw)


def drawn(client, url: str) -> str:
    page = client.get(url)
    assert page.status_code == 200, url
    ConsoleHTML(page.text).check()
    assert "Cette vue a échoué" not in page.text, url
    return html.unescape(page.text)


def test_the_mail_settings_open_from_the_top_right_and_stay_in_the_mail(world):  # noqa: F811
    client, _, _ = world
    bootstrap(client)
    box = drawn(client, "/admin/courrier")
    assert "<h1>Réception</h1>" in box  # le premier onglet de la barre, pas celui du bouton
    tabs = re.search(r'<nav class="tabs".*?</nav>', box, re.S).group()
    assert "Paramètres" not in tabs and "Gérer les comptes" not in box
    assert re.search(r'<a class="btn quiet gear-link" href="/admin/courrier/parametres"', box)
    old = client.get(f"{SAVE}?enregistrement=accounts&cle=perso", follow_redirects=False)
    assert old.status_code == 301 and old.headers["location"] == f"{PAGE}?enregistrement=accounts&cle=perso"
    assert client.get("/admin/courrier/comptes", follow_redirects=False).headers["location"].startswith(PAGE)
    page = drawn(client, PAGE)
    assert 'class="now-page mailset"' in page and "<h1>Paramètres</h1>" in page
    assert re.search(r'<a class="btn quiet gear-link on" href="/admin/courrier/parametres" aria-current="page"',
                     page)
    assert "Aucune boîte encore" in page  # l'état vide, dessiné
    # ses paramètres généraux, sur la même page : ils s'enregistrent comme ailleurs, et reviennent ici
    assert f'action="{PARAMS}"' in page and f'name="_retour" value="{PAGE}"' in page
    for group in ("Relevé", "Le dire", "Brouillons"):
        assert f">{group}</h3>" in page, group
    assert "Réglages › Canaux" in page  # ce qui se règle ailleurs y mène


def test_a_mailbox_is_added_and_kept_on_the_mail_settings(world):  # noqa: F811
    client, live, _ = world
    bootstrap(client)
    form = drawn(client, f"{PAGE}?enregistrement=accounts&cle=&nouveau=1")
    assert "Ajouter une boîte" in form and f'action="{SAVE}"' in form and "<h1>Paramètres</h1>" in form
    for group in ("La boîte", "Connexion", "Lire", "Envoyer", "Sa voix"):
        assert f">{group}</h3>" in form, group
    added = post(client, SAVE, ACCOUNT)
    assert added.status_code == 200 and PAGE in str(added.url)
    page = html.unescape(added.text)
    assert "Personnel" in page and "moi@exemple.org" in page and "imap.exemple.org · moi" in page
    assert "/admin/fiche/compte/perso" in page and f"{PAGE}?enregistrement=accounts&cle=perso" in page
    edit = drawn(client, f"{PAGE}?enregistrement=accounts&cle=perso")
    assert "La boîte" in edit and 'value="imap.exemple.org"' in edit
    refused = post(client, SAVE, {**ACCOUNT, "_ancienne": "perso", "_cle": "pro"})
    assert refused.status_code == 400
    ConsoleHTML(refused.text).check()
    again = html.unescape(refused.text)  # remontrée dans le Courrier, pas sous Réglages
    assert 'class="now-page mailset"' in again and "<h1>Paramètres</h1>" in again and "ne change pas" in again
    assert set(client.portal.call(live.settings.of(MailSettings).email).accounts) == {"perso"}


def test_a_mailbox_form_shows_what_serves_and_follows_the_changes(world):  # noqa: F811
    """La boîte d'abord, puis comment elle y entre ; ce qui ne sert pas au choix fait ne paraît pas, et le
    navigateur suit chaque changement (``data-only``, ``app/domains/mail/console/static/handmade/courrier_boite.js``)."""
    client, _, _ = world
    bootstrap(client)
    form = drawn(client, f"{PAGE}?enregistrement=accounts&cle=&nouveau=1")
    titles = re.findall(r'<h3 id="mailset-g\d+">([^<]+)</h3>', form)
    assert titles == ["La boîte", "Connexion", "Lire", "Envoyer", "Sa voix"]
    assert form.index('name="address"') < form.index('name="_cle"') < form.index('name="label"')
    # les champs d'un compte Microsoft, hors du pli « rarement utiles » ; masqués par mot de passe
    assert re.search(r'<div class="field" data-only="auth=microsoft" hidden>\s*<input type="hidden" '
                     r'name="_champs" value="oauth_client_id">', form)
    more = re.findall(r'<details class="hm-subfold mailset-more".*?</details>', form, re.S)
    assert not any("oauth_client_id" in fold or "sender_name" in fold or "signature" in fold for fold in more)
    # sans serveur d'envoi, ni réglages d'envoi ni voix : la page dit ce qu'elle attend
    assert re.search(r'data-only="smtp_host!=" hidden>\s*<input type="hidden" name="_champs" value="voice">', form)
    assert re.search(r'data-only="auth=password;smtp_host!=" hidden>\s*<input type="hidden" name="_champs" '
                     r'value="smtp_password">', form)
    assert re.search(r'<p class="now-muted mailset-waiting" data-only="smtp_host=">', form)
    assert "handmade/courrier_boite.js" in form and "data-new" in form
    assert '<option value="">—</option>' not in form  # un choix obligé n'offre pas de « — »
    # une boîte qui envoie : sa voix paraît, avec le nom qui va avec
    post(client, SAVE, {**ACCOUNT, "_champs": [*ACCOUNT["_champs"], "smtp_host"], "smtp_host": "smtp.exemple.org"})
    edit = drawn(client, f"{PAGE}?enregistrement=accounts&cle=perso")
    assert re.search(r'<div class="field" data-only="smtp_host!=">\s*<input type="hidden" name="_champs" '
                     r'value="voice">', edit)
    assert re.search(r'data-only="voice=elle;smtp_host!=">\s*<input type="hidden" name="_champs" '
                     r'value="sender_name">', edit)
    # ton nom, sous lequel part ce que tu écris toi-même : quelle que soit sa voix (ADR 0339)
    assert re.search(r'data-only="smtp_host!=">\s*<input type="hidden" name="_champs" value="display_name">', edit)
    assert "voice=assistante|proprietaire" not in edit
    assert re.search(r'<p class="now-muted mailset-waiting" data-only="smtp_host=" hidden>', edit)
    assert "data-new" not in edit


def test_the_general_mail_settings_save_and_come_back_to_the_mail(world):  # noqa: F811
    client, _, _ = world
    bootstrap(client)
    drawn(client, PAGE)
    form = {"_faculte": "email", "_groupe": "", "_retour": PAGE, "_champs": ["per_poll"]}
    saved = post(client, PARAMS, {**form, "per_poll": "20"}, follow_redirects=False)
    assert saved.status_code == 303 and saved.headers["location"].startswith(f"{PAGE}?flash=")
    after = drawn(client, saved.headers["location"])
    assert "surcharges enregistrées" in after and "is-overridden" in after and "revenir au tempérament" in after
    refused = post(client, PARAMS, {**form, "per_poll": "1000"})  # au plus 100
    assert refused.status_code == 400
    ConsoleHTML(refused.text).check()
    shown = html.unescape(refused.text)  # remontré dans le Courrier, avec ce qui a été tapé
    assert 'class="now-page mailset"' in shown and "corrige les champs" in shown and 'value="1000"' in shown
    outside = post(client, PARAMS, {**form, "per_poll": "20", "_retour": "https://ailleurs.example/"},
                   follow_redirects=False)
    assert "ailleurs.example" not in outside.headers["location"]  # un retour hors de la console est ignoré


async def _tab(ui, request):
    return {"blocks": []}


@pytest.mark.parametrize(("gear", "refused"), [(("autre",), "bouton vers un onglet inconnu autre"),
                                               (("a", "b"), "tous ses onglets sont derrière le bouton"),
                                               (("b",), "")])
def test_a_gear_names_tabs_of_its_destination(gear, refused):
    builtins = {k: Builtin(k, k, _tab) for k in ("x.a", "x.b")}
    nav = [NavGroup("g", (Destination("x", "X", builtin=("x.a", "x.b"), gear=gear),))]
    registry = SimpleNamespace(inspectors=(), actions={})
    if not refused:
        check(nav, registry, builtins)
        return
    with pytest.raises(CompositionError, match=refused):
        check(nav, registry, builtins)


def test_a_mailbox_belongs_to_you_to_her_or_to_a_person(world):  # noqa: F811
    """À qui (ADR 0185) : une boîte se donne à toi, à elle (par son nom) ou à une personne qui a un compte ; la fiche
    d'une personne en a l'onglet « Comptes » ; le courrier se lit par propriétaire (« Les boîtes de »)."""
    from mika.contracts import self_ as self_c

    client, live, _ = world
    bootstrap(client)
    her = self_c.name_of(live.kernel.mind.frame().get(self_c.PERSONA))
    form = drawn(client, f"{PAGE}?enregistrement=accounts&cle=&nouveau=1")
    assert "À qui" in form and f">{her}</option>" in form and ">Toi (ses propriétaires)</option>" in form
    hers = {**ACCOUNT, "_cle": "sienne", "_champs": [*ACCOUNT["_champs"], "owner"], "owner": "elle",
            "label": "La sienne", "address": "elle@exemple.org"}
    assert post(client, SAVE, hers).status_code == 200
    assert post(client, SAVE, {**ACCOUNT, "_cle": "tienne", "label": "La tienne"}).status_code == 200
    refused = post(client, SAVE, {**hers, "_cle": "autre", "owner": "personne:inconnue"})
    assert refused.status_code == 400 and "à une personne qui a un compte" in html.unescape(refused.text)
    saved = client.portal.call(live.settings.of(MailSettings).email).accounts
    assert saved["sienne"].owner == "elle" and saved["tienne"].owner == "" and "autre" not in saved
    # le journal le sait : ses outils ne lui montreront que les boîtes de qui est en face
    from mika.plugins.email import params_of
    assert params_of(live.kernel.mind.frame()).owners == {"sienne": "elle", "tienne": ""}
    # ta fiche : l'onglet de tes comptes, ta boîte seulement
    fiche = " ".join(re.sub(r"<[^>]+>", " ", drawn(client, "/admin/fiche/person/user_1?onglet=boites")).split())
    assert "La tienne" in fiche and "La sienne" not in fiche and "Courrier 1" in fiche
    # le courrier, par propriétaire : elle a son nom dans le choix, et sa boîte seulement quand on la choisit
    box = drawn(client, "/admin/courrier/reception?qui=elle")
    assert "Les boîtes de" in box and her in box.split("Les boîtes de", 1)[1]
    accounts = box.split("Comptes", 1)[1].split("Dossiers", 1)[0] if "Dossiers" in box else box.split("Comptes", 1)[1]
    assert "La sienne" in accounts and "La tienne" not in accounts


def test_a_mailbox_card_names_its_owner_even_an_operator(world):  # noqa: F811
    """La carte d'une boîte dit son propriétaire par son prénom, même quand c'est un opérateur (que la liste des choix
    écarte : « toi » le dit déjà) — jamais « personne:<clé> » ; le nom de la liste des choix reste celui d'une
    personne qui a un compte (audit du 2026-11-05, C4-03)."""
    from mika.adapters.mail import MailConfig

    client, live, _ = world
    bootstrap(client)  # adrien, l'opérateur : user_1
    bea = client.portal.call(lambda: live.accounts.create("bea", "un-mot-de-passe-long", operator=False,
                                                          full_name="Béa Martin"))
    box = {"address": "x@exemple.org", "imap_host": "imap.exemple.org", "user": "x"}
    client.portal.call(live.settings.of(MailSettings).save_email, MailConfig(accounts={
        "pro": {**box, "label": "Pro", "owner": "personne:user_1"},
        "sienne": {**box, "label": "De Béa", "owner": f"personne:{bea.handle}"}}))
    page = drawn(client, PAGE)
    cards = {m.group(1): m.group(0) for m in re.finditer(
        r'<li class="now-card mailset-box">.*?cle=(\w+)".*?</li>\s*(?=<li class="now-card|</ul>)', page, re.S)}
    assert set(cards) == {"pro", "sienne"}
    assert ">à adrien<" in cards["pro"] and "personne:" not in cards["pro"]
    assert ">à Béa Martin<" in cards["sienne"]


def test_the_mail_settings_count_ready_boxes_in_words(world, monkeypatch):  # noqa: F811
    """« 1 prête à relever », « 2 prêtes à relever » : une boîte — jamais « prêt(s) » (audit du 2026-11-05, C4-R1)."""
    from mika.app.domains.mail.console.settings import sections

    _, live, _ = world

    def facts(*ready: bool) -> str:
        boxes = {f"b{i}": SimpleNamespace(ready=r) for i, r in enumerate(ready)}
        monkeypatch.setattr(live.settings.of(MailSettings), "email", lambda: SimpleNamespace(accounts=boxes))
        return dict(next(s for s in sections(live) if s.key == "courrier").facts())["Comptes"]

    assert facts(True) == "1 (1 prête à relever)"
    assert facts(True, False) == "2 (1 prête à relever)"
    assert facts(True, True, True) == "3 (3 prêtes à relever)"
    assert facts() == "aucun"


def test_the_microsoft_application_of_the_instance_is_set_beside_the_boxes(world):  # noqa: F811
    """ADR 0238 : l'application propre à l'instance, à la place de celle que Mika livre, se règle dans le Courrier ;
    elle se garde à part des comptes, qu'un enregistrement ne touche pas."""
    client, live, _ = world
    bootstrap(client)
    assert post(client, SAVE, ACCOUNT).status_code == 200
    page = drawn(client, PAGE)
    assert 'data-mailset-tab="microsoft"' in page and 'id="microsoft"' in page and ">Compte Microsoft</h3>" in page
    assert f'action="{SAVE}#microsoft"' in page and 'name="microsoft_app"' in page
    assert "IMAP.AccessAsUser.All" in page and "SMTP.Send" in page and "offline_access" in page
    app = "11111111-2222-4333-8444-555555555555"
    field = {"_section": "courrier", "_champs": ["microsoft_app"]}
    refused = post(client, SAVE, {**field, "microsoft_app": "pas-un-guid"})
    assert refused.status_code == 400 and "client ID" in html.unescape(refused.text)
    assert client.portal.call(live.settings.of(ConnectionSettings).own_microsoft_application) == ""
    saved = post(client, SAVE, {**field, "microsoft_app": app.upper()})
    assert saved.status_code == 200 and PAGE in str(saved.url) and f'value="{app}"' in html.unescape(saved.text)
    assert client.portal.call(live.settings.of(ConnectionSettings).microsoft_application) == app
    assert set(client.portal.call(live.settings.of(MailSettings).email).accounts) == {"perso"}  # ses boîtes restent
    # une boîte enregistrée ensuite ne l'efface pas
    assert post(client, SAVE, {**ACCOUNT, "_ancienne": "perso", "label": "Perso"}).status_code == 200
    assert client.portal.call(live.settings.of(ConnectionSettings).microsoft_application) == app
    # vidée, l'instance revient à celle que Mika livre
    assert post(client, SAVE, {**field, "microsoft_app": ""}).status_code == 200
    assert client.portal.call(live.settings.of(ConnectionSettings).own_microsoft_application) == ""
    assert client.portal.call(live.settings.of(ConnectionSettings).microsoft_application) == DEFAULT_APPLICATION


def test_a_mailbox_removed_here_takes_what_was_kept_of_it(world):  # noqa: F811
    client, live, _ = world
    bootstrap(client)
    post(client, SAVE, ACCOUNT)
    post(client, SAVE, {**ACCOUNT, "_cle": "pro", "label": "Pro", "address": "pro@exemple.org"})
    box = live.kernel.ports["mail"] = FakeMail()
    for key in ("perso", "pro"):
        box.deliver(Mail(f"<{key}@exemple.org>", "Alice <alice@exemple.org>", "alice@exemple.org", "Bonjour", 0, "Texte",
                         account=key))
    gone = post(client, SAVE, {"_section": "courrier", "_supprimer": "accounts", "_cle": "perso"})
    assert gone.status_code == 200
    assert set(client.portal.call(live.settings.of(MailSettings).email).accounts) == {"pro"}
    assert [m.account for m in box.inbox] == ["pro"]  # le courrier gardé de « perso » est parti avec elle


def test_the_command_that_removes_a_mailbox_takes_what_was_kept_of_it(tmp_path):
    data = tmp_path / "data"
    for key in ("perso", "pro"):
        assert cli.main(["--data", str(data), "mail", "set", "--compte", key, "--address", f"{key}@exemple.org",
                         "--imap-host", "imap.exemple.org", "--user", key]) == 0
    cache = MailCache(schema.targets(data)["mail"])
    try:
        for key in ("perso", "pro"):
            cache.store(Mail(f"<{key}@exemple.org>", "Alice <alice@exemple.org>", "alice@exemple.org", "Bonjour", 0,
                             "Texte", account=key, folder="INBOX"), 1)
    finally:
        cache.close()
    assert cli.main(["--data", str(data), "mail", "remove", "--compte", "perso"]) == 0
    cache = MailCache(schema.targets(data)["mail"])
    try:
        assert cache.one("perso:<perso@exemple.org>") is None and cache.one("pro:<pro@exemple.org>") is not None
    finally:
        cache.close()
