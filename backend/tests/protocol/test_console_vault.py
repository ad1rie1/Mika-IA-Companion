"""La console du coffre (ADR 0329, lot D), à travers le vrai serveur composé : Outils › Coffres et ses onglets, sa
roue, la fiche d'une entrée et ses onglets, l'onglet « Coffre » de la fiche d'une personne, Réglages › Droits ›
Coffres et le tableau d'une catégorie, la file « À valider ».

- **Jamais une valeur, ni un identifiant** : aucune page, ni aucune vue servie à la console en MCP, ne porte la valeur
  d'une entrée, ses notes, un champ (scellé ou non), sa graine 2FA, ni son identifiant de connexion ; ni Révéler ni
  Copier. La clé pour le code, elle, se montre.
- **L'opérateur ne décide pas à la place du propriétaire** : une demande sur le coffre d'une autre se lit sans
  « Approuver » ; l'approuver ou la refuser est renvoyé, l'arrêter ne fait rien partir. Celle de son propre coffre, il
  la décide comme propriétaire (et peut la partager durablement).
- **Il ne fait que retirer** : une app d'une entrée, un partage, une carte ; ou rendre une entrée invisible à Mika.
  Chaque geste passe par le magasin, au nom de l'opérateur, par la console : l'historique le dit.
- **Il ne donne aucun accès** : une ligne du tableau d'une catégorie ne dépasse pas le niveau de son propriétaire.
"""

from __future__ import annotations

import html
import json
import re
from typing import Any
from urllib.parse import quote

import pytest

from mika.app.handmade import pages
from mika.app.mindport import KernelPort
from mika.contracts import identity as identity_c
from mika.contracts import runtime as rt
from mika.contracts import vault as vault_c
from mika.contracts.vault import category_resource
from mika.kernel.events import Content, Origin
from mika.ports.vault import (
    ALONE,
    APP_PREFIX,
    ASK,
    COPIED,
    INVISIBLE,
    KNOWS,
    LINK_APP,
    LINK_SERVICE,
    OK,
    REFUSED,
    SELF,
    SENT,
    SERVICE_PREFIX,
    USE,
    VIA_CONSOLE,
    VIA_WEB,
    Act,
    EntryDraft,
    ExtraDraft,
)
from mika.runtime.inspection import Inspection
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity
from tests.fixtures.console_html import ConsoleHTML
from tests.protocol.test_moi_mail import second_person
from tests.protocol.test_web import bootstrap, csrf, world  # noqa: F401 — fixture partagée

#: ce qui ne doit paraître nulle part : la valeur, les notes, un champ (scellé ou non), la graine, l'identifiant
MARK = "REPERE7C1D"
SECRET = f"Kq7!vR2m#{MARK}-valeur"
NOTES = f"contrat {MARK}-notes"
PIN = f"{MARK}-pin"
CLIENT_NO = f"{MARK}-client"
LOGIN = f"adrien.{MARK.lower()}-login"
SEED = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
FORBIDDEN = (MARK, MARK.lower(), SEED)
#: ni Révéler ni Copier : aucun bouton, aucun lien vers ce qui ouvre une valeur
OPENS = re.compile(r"<(?:button|a)\b[^>]*>\s*(?:Révéler|Copier)\s*</(?:button|a)>|/reveler|/coffre/cartes/")


def _page(client, url: str) -> str:
    r = client.get(url)
    assert r.status_code == 200, (url, r.status_code)
    ConsoleHTML(r.text).check()
    text = html.unescape(r.text)
    for word in FORBIDDEN:
        assert word not in text, (url, word)
    assert not OPENS.search(text), (url, OPENS.search(text))
    return text


@pytest.fixture
def coffres(world):  # noqa: F811
    """Adrien (l'opérateur) et Léa, leurs coffres : EDF d'Adrien (une app acceptée, un envoi, un refus, une demande
    d'une autre app), le Wi-Fi dans « Famille » partagée à Léa et tendu à Julien par une carte ; la piscine de Léa, que
    son app voudrait utiliser sur son accord."""
    client, live, _ = world
    bootstrap(client)
    lea = second_person(client, live, "lea")
    frame = live.kernel.mind.frame()
    adrien = next(a for a in client.portal.call(live.accounts.all) if a.username == "adrien")
    me = str(frame.get(identity_c.PERSON(adrien.handle)) or adrien.handle)
    store = live.kernel.ports["vault"]
    cats = {c.name: c for c in store.seed_categories(me)}
    famille = store.add_category(me, "Famille", color="orange", level=KNOWS)
    store.edit_category(cats["Développement"].id, level=ASK)
    act = Act(me, VIA_WEB)
    edf = store.create(me, EntryDraft(
        name="EDF", key="edf", category=cats["Personnel"].id, login=LOGIN, secret=SECRET, sites=("edf.fr", "*.edf.fr"),
        notes=NOTES, totp=f"otpauth://totp/EDF:adrien?secret={SEED}", level=ALONE,
        fields=(ExtraDraft("N° de client", CLIENT_NO, False), ExtraDraft("Code confidentiel", PIN, True))), act)
    wifi = store.create(me, EntryDraft(name="Wi-Fi maison", key="wifi", category=famille.id, login=LOGIN,
                                       secret=SECRET), act)
    ovh = store.create(me, EntryDraft(name="OVH", key="ovh", kind="cle", category=cats["Développement"].id,
                                      secret=SECRET, sites=("eu.api.ovh.com",)), act)
    store.link(edf.id, LINK_APP, "releves-edf", act)
    store.link(ovh.id, LINK_SERVICE, "factures", act)
    store.note(edf.id, Act(SELF, APP_PREFIX + "releves-edf"), SENT, host="espace-client.edf.fr", outcome=OK)
    store.note(edf.id, Act(SELF, APP_PREFIX + "releves-edf"), SENT, host="edf-releves.app", outcome=REFUSED,
               detail="pas un site de l'entrée")
    store.note(ovh.id, Act(SERVICE_PREFIX + "factures", SERVICE_PREFIX + "factures"), SENT, host="eu.api.ovh.com",
               outcome=OK)
    store.note(edf.id, act, COPIED)
    share = store.share(me, lea, USE, act, category=famille.id)
    card = store.give_card(wifi.id, "julien", live.kernel.mind.clock.now() + 3_600_000_000, act)
    lcats = {c.name: c for c in store.seed_categories(lea)}
    piscine = store.create(lea, EntryDraft(name="Piscines de Lille", key="piscine", category=lcats["Personnel"].id,
                                           login=LOGIN, secret=SECRET, sites=("reservation.lille.fr",)),
                           Act(lea, VIA_WEB))
    store.link(piscine.id, LINK_APP, "creneau-piscine", Act(lea, VIA_WEB))
    now = live.kernel.mind.clock.now()
    lea_handle = str((frame.get(identity_c.HANDLES(lea)) or (lea,))[0])
    asked = [vault_c.link_request(entry=edf.id, owner=me, name="EDF", app="suivi-conso", title="Suivi conso",
                                  decider=adrien.handle, expires=now + 3_600_000_000),
             vault_c.use_request(entry=piscine.id, owner=lea, name="Piscines de Lille", app="creneau-piscine",
                                 title="Créneau piscine", host="reservation.lille.fr", what="POST /api/creneaux",
                                 decider=lea_handle, expires=now + 3_600_000_000)]
    payload = {"entry": ovh.id, "owner": me, "person": lea, "handle": "", "code": False, "target": me,
               "approval": "conversation", rt.DECIDER: adrien.handle, rt.EXPIRES: now + 3_600_000_000}
    payload["_apercu"] = rt.call_digest(payload, vault_c.PINNED[vault_c.PASS])
    asked.append(rt.EFFECT_PROPOSED.draft(
        capability=vault_c.PASS, owner=vault_c.OWNER, args_json=json.dumps(payload, sort_keys=True),
        summary=Content.of(phrase("vault.cards.pass.title", name="OVH", who="Léa"), level=int(Sensitivity.PERSONAL)),
        approval=True, context=f"coffre:{ovh.id}", about=(adrien.handle,)))
    seqs = []
    for draft in asked:
        commit = client.portal.call(lambda d=draft: live.kernel.mind.append([d], emitter=rt.OWNER, correlation="coffre",
                                                                            origin=Origin.GENESIS))
        seqs += list(commit.seqs)
    return {"client": client, "live": live, "store": store, "me": me, "lea": lea, "edf": edf, "wifi": wifi,
            "ovh": ovh, "piscine": piscine, "share": share, "card": card, "famille": famille,
            "dev": cats["Développement"], "link": seqs[0], "use": seqs[1], "pass": seqs[2]}


def fiche(c: dict[str, Any], name: str, tab: str = "") -> str:
    e = c[name]
    return f"/admin/fiche/coffre/{quote(f'{e.owner}~{e.key}', safe='~')}" + (f"?onglet={tab}" if tab else "")


# ── jamais une valeur, ni un identifiant ──


def test_every_page_of_the_vault_shows_no_value_nor_login(coffres):
    c = coffres
    client = c["client"]
    urls = ["/admin/coffres", "/admin/coffres/entrees", "/admin/coffres/entrees?vue=revoir",
            "/admin/coffres/entrees?vue=partagees", f"/admin/coffres/entrees?qui={c['lea']}",
            "/admin/coffres/entrees?q=edf", "/admin/coffres/fait", "/admin/coffres/fait?periode=7j",
            "/admin/coffres/apps", "/admin/coffres/apps?sorte=services", "/admin/coffres/parametres",
            f"/admin/fiche/person/{c['lea']}?onglet=coffre", f"/admin/fiche/person/{c['me']}?onglet=coffre",
            "/admin/reglages/droits", f"/admin/reglages/droits?detail=coffre:{category_resource(c['dev'].id)}",
            f"/admin/reglages/droits?detail=coffre:{category_resource(c['dev'].id)}&regler=1",
            *(f"/admin/approbations/en_attente?demande={c[k]}" for k in ("link", "use", "pass"))]
    for name in ("edf", "wifi", "ovh", "piscine"):
        urls += [fiche(c, name), *(fiche(c, name, t) for t in ("qui", "partages", "historique", "droits"))]
    seen = {u: _page(client, u) for u in urls}
    # ce qu'elles montrent : la clé pour le code, les sites, les niveaux, les apps — sans rien d'ouvrable
    edf = seen[fiche(c, "edf")]
    assert "edf.fr" in edf and ">edf<" in edf.replace("<code>edf</code>", ">edf<") and "S'en sert seule" in edf
    assert "Identifiant" in edf and "en clair dans le coffre, pas montré ici" in edf and "Code confidentiel" in edf
    assert 'data-tab="coffre/ensemble"' in edf and "Régler ses droits" in edf
    assert "releves-edf" in seen[fiche(c, "edf", "qui")] and "suivi-conso" in seen[fiche(c, "edf", "qui")]
    assert "Léa Martin" in seen["/admin/coffres"]
    assert "Envoyé par l'app « releves-edf »" in seen[fiche(c, "edf", "historique")]
    assert "Famille" in seen[fiche(c, "wifi", "partages")] and "Retirer la carte" in seen[fiche(c, "wifi", "partages")]
    assert "Retirer" in seen["/admin/coffres/apps"] and "creneau-piscine" in seen["/admin/coffres/apps"]
    assert "Piscines de Lille" in seen[f"/admin/fiche/person/{c['lea']}?onglet=coffre"]
    assert 'id="d-coffres"' in seen["/admin/reglages/droits"]


def test_the_views_served_to_the_console_in_mcp_carry_no_value_nor_login(coffres):
    """La console en MCP sert les vues mêmes (``mika__vue``) : ni valeur ni identifiant dans leurs blocs."""
    c = coffres
    inspection = Inspection(c["live"].kernel)
    keys = [f"{c[n].owner}~{c[n].key}" for n in ("edf", "wifi", "ovh", "piscine")]
    shown = []
    for spec in [v for v in c["live"].kernel.registry.inspectors if v.owner == "vault"]:
        subjects = keys if spec.subject == "coffre" else [c["lea"], c["me"]] if spec.subject == "person" else [""]
        for subject in subjects:
            blocks = c["client"].portal.call(lambda s=spec, k=subject: inspection.arun(s, {}, str, subject=k))
            shown.append(repr(blocks))
    heads = [repr(inspection.head("coffre", k)) for k in keys]
    text = "\n".join(shown + heads)
    assert "EDF" in text and "edf.fr" in text
    for word in (MARK, MARK.lower(), SEED, LOGIN):
        assert word not in text, word


# ── qui décide d'une demande ──


def test_the_operator_never_decides_on_the_vault_of_someone_else(coffres):
    c = coffres
    client = c["client"]
    page = _page(client, f"/admin/approbations/en_attente?demande={c['use']}")
    assert "Attend Léa" in page and "Seul son propriétaire en décide : Léa" in page
    assert 'value="approve"' not in page and 'value="reject"' not in page and "Arrêter la demande" in page
    for decision in ("approve", "reject"):
        r = client.post("/admin/approbations", data={"csrf": _csrf(client, page), "proposal": str(c["use"]),
                                                     "decision": decision, "seen": ""}, follow_redirects=False)
        assert r.status_code == 303 and "fait=autre" in r.headers["location"]
    pending = {p.proposal for p in c["live"].kernel.mind.frame().get(rt.PENDING_EFFECTS)}
    assert c["use"] in pending  # rien n'a été décidé
    # l'arrêter : rien ne part, et la demande n'attend plus
    r = client.post("/admin/approbations", data={"csrf": _csrf(client, page), "proposal": str(c["use"]),
                                                 "decision": "stop"}, follow_redirects=False)
    assert r.status_code == 303 and "fait=arretee" in r.headers["location"]
    pending = {p.proposal for p in c["live"].kernel.mind.frame().get(rt.PENDING_EFFECTS)}
    assert c["use"] not in pending


def test_no_route_lets_an_operator_accept_a_request_on_the_vault_of_someone_else(coffres):
    """B2 (relecture du lot G) : la garde tient au port d'entrée (``KernelPort.resolve_effect``), pour toutes les
    routes — l'ancienne route des opérateurs (``POST /api/projects/pending/<n>/approve``) comprise. Accepter la demande
    de l'app de Léa sur sa piscine : 403, rien de décidé, aucune ligne « accord demandé, ok » à son historique ; la
    refuser (l'arrêter) reste permis."""
    c = coffres
    client, live, store = c["client"], c["live"], c["store"]
    r = client.post(f"/api/projects/pending/{c['use']}/approve", headers=csrf(client), json={})
    assert r.status_code == 403 and r.json()["status"] == "forbidden"
    pending = {p.proposal for p in live.kernel.mind.frame().get(rt.PENDING_EFFECTS)}
    assert c["use"] in pending
    assert not [h for h in store.history(c["piscine"].id) if h.outcome == OK]
    # le port le dit à toute route qui passe par lui
    port = KernelPort(live.kernel)
    adrien = next(a for a in client.portal.call(live.accounts.all) if a.username == "adrien")
    assert client.portal.call(lambda: port.resolve_effect(c["use"], True, by=adrien.handle)) == "forbidden"
    # la sienne, il l'accepte ; celle de Léa, il peut l'arrêter
    r = client.post(f"/api/projects/pending/{c['link']}/approve", headers=csrf(client), json={})
    assert r.status_code == 200 and r.json()["status"] == "approved"
    r = client.post(f"/api/projects/pending/{c['use']}/reject", headers=csrf(client), json={})
    assert r.status_code == 200 and r.json()["status"] == "rejected"


def test_its_owner_shares_for_good_from_the_card_of_his_chat(coffres):
    """« Partager durablement » depuis la carte du chat (la trame ``approval``, ``decision: "share"``) : la carte d'une
    demande « faire passer » le propose (``choices``) ; son propriétaire la choisit, l'entrée est partagée (Utiliser) et
    la demande acceptée. Une autre décision inconnue ne fait rien."""
    from tests.protocol.test_web import WS, recv_until

    c = coffres
    client, store = c["client"], c["store"]
    with client.websocket_connect(WS) as a:
        cards = next(f for f in recv_until(a, "approvals") if f["type"] == "approvals")["items"]
        card = next(x for x in cards if x["id"] == c["pass"])
        assert card["choices"] == ["share"]
        assert all(x["choices"] == [] for x in cards if x["id"] != c["pass"])
        a.send_json({"type": "approval", "id": c["pass"], "decision": "partout", "digest": card["digest"]})
        result = next(f for f in recv_until(a, "approval_result") if f["type"] == "approval_result")
        assert result["status"] == "invalid" and store.shared_level(c["ovh"].id, c["lea"]) == ""
        a.send_json({"type": "approval", "id": c["pass"], "decision": "share", "digest": card["digest"]})
        result = next(f for f in recv_until(a, "approval_result") if f["type"] == "approval_result")
        assert result["status"] == "approved"
    assert store.shared_level(c["ovh"].id, c["lea"]) == USE
    pending = {p.proposal for p in c["live"].kernel.mind.frame().get(rt.PENDING_EFFECTS)}
    assert c["pass"] not in pending


def test_the_operator_decides_on_his_own_vault_and_may_share_durably(coffres):
    c = coffres
    client = c["client"]
    own = _page(client, f"/admin/approbations/en_attente?demande={c['link']}")
    assert 'value="approve"' in own and "Attend" not in own.split("apv-reader", 1)[1].split("</header>", 1)[0]
    passing = _page(client, f"/admin/approbations/en_attente?demande={c['pass']}")
    assert "Partager durablement" in passing and "vault.partager_durablement" in passing
    # la ligne de la demande d'une autre se lit en retrait, « attend Léa »
    assert "attend Léa" in passing


# ── ce qu'il retire ──


def _csrf(client, page: str) -> str:
    found = re.search(r'name="csrf" value="([^"]+)"', page)
    assert found is not None
    return html.unescape(found.group(1))


def _act(client, page: str, action: str, field: str, value: int) -> str:
    r = client.post(f"/admin/action/vault.{action}", data={"csrf": _csrf(client, page), "_fixes": field,
                                                          field: str(value), "_retour": "/admin/coffres"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text[:500]
    return r.headers["location"]


def test_the_operator_removes_an_app_a_share_a_card_and_makes_an_entry_invisible(coffres):
    c = coffres
    client, store = c["client"], c["store"]
    page = _page(client, fiche(c, "edf", "qui"))
    assert 'action="/admin/action/vault.retirer_app"' in page
    link = store.links(c["edf"].id)[0]
    _act(client, page, "retirer_app", "lien", link.id)
    assert store.links(c["edf"].id) == []
    shares = _page(client, fiche(c, "wifi", "partages"))
    _act(client, shares, "retirer_partage", "partage", c["share"].id)
    assert store.shares(category=c["famille"].id) == []
    _act(client, shares, "retirer_carte", "carte", c["card"].id)
    assert store.cards(entry=c["wifi"].id) == []
    # rendre invisible : l'action de la fiche (sous « ⋯ »)
    head = _page(client, fiche(c, "edf"))
    assert "Rendre invisible pour elle" in head
    r = client.post("/admin/action/vault.rendre_invisible",
                    data={"csrf": _csrf(client, head), "_sujet": f"{c['me']}~edf", "_retour": fiche(c, "edf")},
                    follow_redirects=False)
    assert r.status_code == 303
    assert store.entry(c["edf"].id).level == INVISIBLE
    # chaque geste est à l'historique, au nom de l'opérateur, par la console
    gestures = [x for x in store.history(c["edf"].id, limit=50) if x.via == VIA_CONSOLE]
    assert {x.who for x in gestures} == {c["me"]} and len(gestures) >= 2
    assert any(x.via == VIA_CONSOLE for x in store.history(c["wifi"].id, limit=50))


def test_the_operator_gives_no_access_in_the_table_of_a_category(coffres):
    """Une ligne au-dessus du niveau choisi par son propriétaire (« Sur accord ») est refusée ; le baisser l'écrit dans
    son coffre."""
    c = coffres
    client = c["client"]
    key = f"coffre:{category_resource(c['dev'].id)}"
    page = _page(client, f"/admin/reglages/droits?detail={key}&regler=1")
    assert 'action="/admin/reglages/droits/coffre"' in page and "🔒" in page
    token = _csrf(client, page)
    r = client.post("/admin/reglages/droits/coffre", data={
        "csrf": token, "cle": key, "faire": "ajouter", "defaut_niveau": ASK}, follow_redirects=True)
    assert r.status_code == 200
    table = client.portal.call(lambda: c["live"].settings.named("vault").vault_tables())[category_resource(c["dev"].id)]
    assert len(table.lines) == 1 and table.lines[0].level == INVISIBLE
    r = client.post("/admin/reglages/droits/coffre", data={
        "csrf": token, "cle": key, "faire": "", "ligne.1": "1", "qui.1|proprietaire": "on", "toujours.1": "on",
        "niveau.1": ALONE, "defaut_niveau": ASK}, follow_redirects=True)
    assert "la console ne donne aucun accès" in html.unescape(r.text)
    table = client.portal.call(lambda: c["live"].settings.named("vault").vault_tables())[category_resource(c["dev"].id)]
    assert table.lines[0].level == INVISIBLE  # rien n'a changé
    r = client.post("/admin/reglages/droits/coffre", data={
        "csrf": token, "cle": key, "faire": "", "ligne.1": "1", "qui.1|proprietaire": "on", "toujours.1": "on",
        "niveau.1": KNOWS, "defaut_niveau": KNOWS}, follow_redirects=True)
    assert r.status_code == 200 and "Vaut dès son prochain épisode" in html.unescape(r.text), re.findall(
        r'(?:flash|role="(?:status|alert)")[^>]*>([^<]{0,300})', html.unescape(r.text))
    assert c["store"].category(c["dev"].id).level == KNOWS  # baissé : écrit dans son coffre
    r = client.post("/admin/reglages/droits/coffre", data={
        "csrf": token, "cle": key, "faire": "", "defaut_niveau": ALONE}, follow_redirects=True)
    assert "jamais le monter" in html.unescape(r.text)
    assert c["store"].category(c["dev"].id).level == KNOWS


# ── sa place dans la console ──


def test_its_shares_are_listed_with_the_others_and_lead_to_the_entry(coffres):
    c = coffres
    page = _page(c["client"], "/admin/reglages/droits")
    assert "catégorie « Famille »" in page and "sur sa fiche" in page
    # sur la fiche de Léa, l'onglet Coffre : ce qu'on lui partage, et de quoi le retirer
    person = _page(c["client"], f"/admin/fiche/person/{c['lea']}?onglet=coffre")
    assert "on lui partage" in person and "Famille" in person and "vault.retirer_partage" in person


def test_its_tabs_and_its_fiche_are_drawn():
    assert {"coffres/tous", "coffres/entrees", "coffres/fait", "coffres/apps"} <= set(pages.DRAWN)
    assert "coffre" in pages.OVERVIEWS


def _form_fields(page: str, form_id: str) -> tuple[str, list[tuple[str, str]]]:
    """L'adresse d'un formulaire de la page et ce qu'il enverrait tel quel (cases cochées, choix sélectionnés)."""
    from html.parser import HTMLParser

    class Reader(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.inside, self.action, self.fields, self.select, self.text = False, "", [], None, None

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            a = {k: v or "" for k, v in attrs}
            if tag == "form" and a.get("id") == form_id:
                self.inside, self.action = True, a.get("action", "")
            if not self.inside:
                return
            if tag == "input" and a.get("name") and (a.get("type") not in ("checkbox", "radio") or "checked" in a):
                self.fields.append((a["name"], a.get("value", "on")))
            elif tag == "select":
                self.select = a.get("name")
            elif tag == "option" and self.select and "selected" in a:
                self.fields.append((self.select, a.get("value", "")))
            elif tag == "textarea":
                self.text = (a.get("name"), "")

        def handle_data(self, data: str) -> None:
            if self.text is not None:
                self.text = (self.text[0], self.text[1] + data)

        def handle_endtag(self, tag: str) -> None:
            if tag == "form" and self.inside:
                self.inside = False
            elif tag == "select":
                self.select = None
            elif tag == "textarea" and self.text is not None:
                self.fields.append(self.text)
                self.text = None

    reader = Reader()
    reader.feed(page)
    return reader.action, reader.fields


def test_its_settings_save_from_its_gear(coffres):
    """La roue (Coffres › Paramètres) : les sources d'import sont des cases à cocher ; enregistrer garde les autres
    réglages tels quels."""
    c = coffres
    client = c["client"]
    page = client.get("/admin/coffres/parametres").text
    assert 'type="checkbox" name="sources" value="keepass"' in page and "Personnel" in page
    action, fields = _form_fields(page, "coffres")
    sent: dict[str, list[str]] = {}
    for k, v in [(k, v) for k, v in fields if k != "sources"] + [("sources", "keepass"), ("sources", "chrome")]:
        sent.setdefault(k, []).append(v)
    r = client.post(action, data=sent, follow_redirects=True)
    assert r.status_code == 200, r.status_code
    said = re.findall(r'class="(?:flash|error)[^"]*"[^>]*>([^<]{0,200})', html.unescape(r.text))
    # les réglages se relisent sur la boucle du serveur, comme il les lit
    options = client.portal.call(lambda: c["live"].settings.named("vault").options())
    assert options.sources == ("keepass", "chrome") and options.reveals_per_h == 20 and len(options.starters) == 6, said
