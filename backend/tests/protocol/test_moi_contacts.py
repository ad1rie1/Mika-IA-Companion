"""L'API par personne, Contacts (ADR 0298) : à travers le vrai serveur. Chacune ne voit que ses contacts — ceux de ses
comptes, de ceux qu'on lui partage, de son téléphone, de ce qu'elle a raconté, et ceux d'un compte qui n'est à
personne —, jamais de qui d'autre ils sont le contact, ni la valeur d'une clé du téléphone ou d'un nom raconté ; un
contact d'une autre n'existe pas (le même 404) ; elle n'oublie que ce qui ne vient que de ses comptes. Sa fiche dit
aussi ce que sa mémoire garde de la personne — seulement ce que tu lui as confié ou montré toi-même (ADR 0356)."""

from __future__ import annotations

from sqlalchemy import select

from mika.adapters.teams import TeamsAccount, TeamsConfig
from mika.app.domains.teams.settings import TeamsSettings
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import runtime as rt
from mika.contracts import social as social_c
from mika.kernel.events import Content, Origin
from mika.plugins.email import EmailParams
from mika.ports.contacts import (
    COMPANY,
    EMAIL,
    MAIL,
    PHONE,
    PHONE_APP,
    PHONE_SOURCE,
    TEAMS,
    TEAMS_ID,
    TOLD,
    TOLD_NAME,
    Observation,
)
from mika.ports.mail import AccountInfo, Mail
from mika.ports.teams import InboxBatch, InboxConversation, InboxMessage, conversation_key
from mika.sim.outside import FakeMail
from mika.vocab.privacy import Sensitivity
from tests.fixtures.courrier import NOW, PERSO, PRO
from tests.protocol.test_moi_mail import API, journal, login, post, second_person
from tests.protocol.test_now_page import chat
from tests.protocol.test_web import bootstrap, csrf, world  # noqa: F401 — fixture partagée

HOUR = 3_600_000_000
HERS = AccountInfo("siens", "Mika", "mika@example.test", ready=True, can_send=True)
ALICE = "8:orgid:a"
DM = "19:alice_adrien@unq.gbl.spaces"
#: son tête-à-tête avec Adrien, dans le compte Teams « equipe »
ALICE_DM = conversation_key("equipe", DM)
DIGEST = "abc123def"
TOLD_KEY = "name:p1:ines"


def seed(world):  # noqa: F811
    """Adrien (opératrice, une des propriétaires) : le compte Teams « Équipe » et la boîte « Personnel » sont à
    lui ; « Atelier » est à Léa ; « Mika » est à elle (à tout le monde). Alice (Teams, son profil : e-mail, numéro,
    Nordis), Bob (vu chez Adrien comme chez Léa, sous deux noms), Camille (chez Léa), G. Rousseau (dans la boîte de
    Mika), Maman (le WhatsApp d'Adrien), Inès (qu'Adrien lui a racontée), Léa (qui lui parle : reliée), et la fiche
    d'Adrien lui-même."""
    client, live, _ = world
    bootstrap(client)
    adrien = client.get(API).json()["person"]
    lea = second_person(client, live)
    client.portal.call(lambda: live.settings.of(TeamsSettings).save_teams(TeamsConfig(accounts={"equipe": TeamsAccount(
        label="Équipe")})))
    # l'historique d'il y a trois jours, rangé déjà lu : rien n'est remarqué, la collecte de l'annuaire ne passe pas
    old = NOW // 1000 - 3 * 24 * 3_600_000
    client.portal.call(live.kernel.ports["teams"].store_batch, "equipe", InboxBatch(
        "8:orgid:adrien", "Adrien", (InboxConversation(DM, "", "dm"),),
        tuple(InboxMessage(f"m{i}", DM, "Alice", ALICE, old + i, "On se voit à 14 h ?") for i in range(2)),
        history=True), NOW)
    box = FakeMail(boxes=[PERSO, PRO, HERS], now=lambda: NOW)
    box.deliver(Mail("<rando@example.net>", "Bob Martin <bob.martin@gmail.com>", "bob.martin@gmail.com", "Rando dimanche",
                     NOW - HOUR, "On part à 8 h 30.", account="perso", to=PERSO.address))
    box.deliver(Mail("<devis@example.net>", "Robert Martin <bob.martin@gmail.com>", "bob.martin@gmail.com", "Le devis",
                     NOW - 2 * HOUR, "Le devis signé.", account="pro", to=PRO.address))
    live.kernel.ports["mail"] = box
    client.portal.call(live.kernel.set_params, "email", EmailParams(owners={"pro": "personne:" + lea,
                                                                            "siens": "elle"}))
    store = live.kernel.ports["contacts"]
    now = live.kernel.mind.frame().now
    teams, perso, pro, hers = (TEAMS, "equipe"), (MAIL, "perso"), (MAIL, "pro"), (MAIL, "siens")
    client.portal.call(lambda: store.observe([
        Observation(TEAMS_ID, ALICE, *teams, "Alice Durand", 2, now - 9 * HOUR, now - HOUR // 2,
                    title="Cheffe de projet"),
        Observation(EMAIL, "alice@nordis.fr", *teams, "Alice Durand", 0, now - HOUR, now - HOUR,
                    joins=(TEAMS_ID, ALICE), proof=True),
        Observation(PHONE, "+33612345678", *teams, "Alice Durand", 0, now - HOUR, now - HOUR, joins=(TEAMS_ID, ALICE)),
        Observation(COMPANY, "Nordis", *teams, "Nordis", 0, now - HOUR, now - HOUR, joins=(TEAMS_ID, ALICE)),
        Observation(TEAMS_ID, "8:orgid:adrien", *teams, "Adrien", 0, now - HOUR, now - HOUR, own=True),
        Observation(EMAIL, "bob.martin@gmail.com", *perso, "Bob Martin", 2, now - 5 * HOUR, now - HOUR),
        Observation(EMAIL, "bob.martin@gmail.com", *pro, "Robert Martin", 5, now - 9 * HOUR, now - 2 * HOUR),
        Observation(EMAIL, "camille.roux@gmail.com", *pro, "Camille Roux", 3, now - 9 * HOUR, now - 3 * HOUR),
        Observation(EMAIL, "g.rousseau@gmail.com", *hers, "G. Rousseau", 4, now - 9 * HOUR, now - 4 * HOUR),
        Observation(EMAIL, "lea.martin@laposte.net", *perso, "Léa Martin", 1, now - 9 * HOUR, now - 5 * HOUR),
        Observation(PHONE_APP, f"whatsapp:{DIGEST}", PHONE_SOURCE, adrien, "Maman", 4, now - 9 * HOUR,
                    now - 6 * HOUR, thread="t1"),
        Observation(TOLD_NAME, TOLD_KEY, TOLD, adrien, "Inès", 2, now - 9 * HOUR, now - 7 * HOUR),
    ]))
    ids = {name: store.contact_of(kind, value) for name, kind, value in (
        ("alice", TEAMS_ID, ALICE), ("adrien", TEAMS_ID, "8:orgid:adrien"), ("bob", EMAIL, "bob.martin@gmail.com"),
        ("camille", EMAIL, "camille.roux@gmail.com"), ("rousseau", EMAIL, "g.rousseau@gmail.com"),
        ("lea", EMAIL, "lea.martin@laposte.net"), ("maman", PHONE_APP, f"whatsapp:{DIGEST}"), ("ines", TOLD_NAME, TOLD_KEY),
        ("nordis", COMPANY, "nordis"))}
    assert all(ids.values()), ids
    assert store.link(ids["adrien"], adrien) and store.link(ids["lea"], lea)
    return client, live, ids, adrien, lea


def listed(client, query: str = "") -> dict:
    got = client.get(API + "/contacts" + query)
    assert got.status_code == 200, got.text
    return got.json()


def names(client, query: str = "") -> set[str]:
    return {c["name"] for c in listed(client, query)["items"]}


def sheet(client, cid: int):
    return client.get(API + f"/contacts/fiche?id={cid}")


# ── à qui ──


def test_each_person_sees_her_own_contacts_and_those_of_nobody(world):  # noqa: F811
    client, live, ids, _adrien, _lea = seed(world)
    got = listed(client)
    mine = {c["name"]: c for c in got["items"]}
    assert set(mine) == {"Alice Durand", "Bob Martin", "G. Rousseau", "Léa Martin", "Maman", "Inès", "Nordis"}
    assert got["total"] == 7 and got["counts"] == {"all": 7, "person": 6, "org": 1}
    alice = mine["Alice Durand"]
    assert alice["kind"] == "person" and alice["title"] == "Cheffe de projet" and not alice["linked"]
    assert alice["organisation"] == {"id": ids["nordis"], "name": "Nordis"}
    assert alice["sources"] == [{"source": "teams", "label": "Teams", "count": 2}]
    assert {"kind": "email", "value": "alice@nordis.fr"} in alice["identifiers"]
    assert mine["Nordis"]["kind"] == "org" and mine["Nordis"]["members"] == 1
    assert mine["Nordis"]["identifiers"] == [{"kind": "domain", "value": "nordis.fr"}]  # l'entreprise est son nom
    assert mine["Léa Martin"]["linked"]  # elle parle aussi à Mika
    assert mine["Maman"]["sources"] == [{"source": "whatsapp", "label": "WhatsApp", "count": 4}]
    assert mine["Inès"]["sources"] == [{"source": "told", "label": "Raconté", "count": 2}]
    # Bob : dans sa boîte à lui seulement, sous le nom qu'elle y lit
    assert mine["Bob Martin"]["sources"] == [{"source": "mail", "account": "perso", "label": "Personnel", "count": 2}]
    # le plus récent d'abord
    order = [c["name"] for c in got["items"]]
    assert order[0] == "Alice Durand" and order[-4:] == ["G. Rousseau", "Léa Martin", "Maman", "Inès"]

    login(client, "lea")
    theirs = names(client)
    assert theirs == {"Robert Martin", "Camille Roux", "G. Rousseau"}  # sa fiche à elle (Léa Martin) n'y est pas
    assert listed(client)["counts"] == {"all": 3, "person": 3, "org": 0}


def test_a_shared_box_brings_its_contacts_but_never_her_own_sheet(world):  # noqa: F811
    client, live, ids, _adrien, lea = seed(world)
    client.portal.call(live.kernel.set_params, "email", EmailParams(
        owners={"pro": "personne:" + lea, "siens": "elle"}, shares={"perso": {"personne:" + lea: "lire"}}))
    login(client, "lea")
    got = {c["id"]: c for c in listed(client)["items"]}
    assert ids["bob"] in got and ids["lea"] not in got  # Léa Martin, c'est elle
    assert {s["account"] for s in got[ids["bob"]]["sources"]} == {"perso", "pro"}
    assert ids["maman"] not in got and ids["ines"] not in got and ids["alice"] not in got
    assert sheet(client, ids["lea"]).status_code == 404


def test_nothing_says_whose_contact_it_is_besides_you(world):  # noqa: F811
    client, live, ids, _adrien, lea = seed(world)
    for text in (client.get(API + "/contacts").text, sheet(client, ids["bob"]).text):
        assert "Robert" not in text and "Atelier" not in text and "personne:" not in text and lea not in text
    bob = sheet(client, ids["bob"]).json()
    assert bob["name"] == "Bob Martin" and [s["label"] for s in bob["sources"]] == ["Personnel"]
    assert [i["where"] for i in bob["identifiers"]] == [["Personnel"]]
    # jugé sur ce qu'il voit : rien ne laisse deviner que Bob est aussi le contact d'une autre (relecture I3)
    assert bob["privacy"] == "mine" and bob["forget"] == {"allowed": True, "reason": ""}
    assert sheet(client, ids["rousseau"]).json()["privacy"] == "shared"  # la boîte de Mika
    login(client, "lea")
    robert = sheet(client, ids["bob"])
    assert robert.status_code == 200 and "Bob Martin" not in robert.text and "Personnel" not in robert.text


def test_a_phone_key_or_a_told_name_never_shows(world):  # noqa: F811
    client, live, ids, _adrien, _lea = seed(world)
    maman, ines = sheet(client, ids["maman"]), sheet(client, ids["ines"])
    for text in (client.get(API + "/contacts").text, maman.text, ines.text):
        assert DIGEST not in text and TOLD_KEY not in text and "whatsapp:" not in text
    assert maman.json()["identifiers"] == [{"kind": "phone_app", "label": "Contact WhatsApp", "value": "",
                                            "name": "Maman", "where": ["ton téléphone"], "generic": False}]
    assert maman.json()["places"] == [{"source": "phone", "conversation": "whatsapp|t1", "app": "whatsapp",
                                       "app_name": maman.json()["places"][0]["app_name"], "title": "",
                                       "group": False, "count": 4, "last": maman.json()["places"][0]["last"]}]
    assert maman.json()["message"] == "whatsapp|t1" and maman.json()["write"] is None
    assert ines.json()["identifiers"] == [] and ines.json()["places"] == []
    assert names(client, f"?q={DIGEST}") == set() and names(client, "?q=p1") == set()


def test_a_contact_of_someone_else_does_not_exist(world):  # noqa: F811
    client, live, ids, _adrien, _lea = seed(world)
    unknown = sheet(client, 999_999)
    assert unknown.status_code == 404 and unknown.json() == {"error": "Introuvable."}
    assert sheet(client, ids["adrien"]).status_code == 404  # sa propre fiche n'est pas un de ses contacts
    assert client.get(API + "/contacts/fiche?id=abc").status_code == 404
    login(client, "lea")
    for name in ("alice", "maman", "ines", "nordis"):
        r = sheet(client, ids[name])
        assert r.status_code == 404 and r.json() == unknown.json(), name
    assert post(client, "/contacts/forget", {"id": ids["alice"]}).status_code == 404


def test_search_and_kinds(world):  # noqa: F811
    client, live, ids, _adrien, _lea = seed(world)
    assert names(client, "?q=alice%40nordis") == {"Alice Durand"}
    assert names(client, "?q=06%2012%2034%2056%2078") == {"Alice Durand"}  # un numéro, comme il se range
    assert names(client, "?q=durand") == {"Alice Durand"}
    assert names(client, "?kind=org") == {"Nordis"}
    assert "Nordis" not in names(client, "?kind=person")
    assert listed(client, "?q=durand")["counts"]["all"] == 7  # les choix comptent sans la recherche
    assert client.get(API + "/contacts?kind=groupe").status_code == 400
    first, second = listed(client, "?size=4&page=1"), listed(client, "?size=4&page=2")
    assert first["total"] == second["total"] == 7 and len(first["items"]) == 4 and len(second["items"]) == 3
    assert not {c["id"] for c in first["items"]} & {c["id"] for c in second["items"]}


# ── la fiche ──


def test_a_sheet_says_what_identifies_them_what_she_knows_and_where_you_meet(world):  # noqa: F811
    client, live, ids, _adrien, _lea = seed(world)
    alice = sheet(client, ids["alice"]).json()
    kinds = {i["kind"]: i for i in alice["identifiers"]}
    assert set(kinds) == {"teams", "email", "phone"}
    assert kinds["email"]["value"] == "alice@nordis.fr" and kinds["email"]["where"] == ["son profil Teams"]
    assert kinds["teams"]["where"] == ["Teams"] and kinds["teams"]["label"] == "Identifiant Teams"
    assert [(f["kind"], f["value"]) for f in alice["facts"]] == [("title", "Cheffe de projet"),
                                                                 ("organisation", "Nordis")]
    assert alice["facts"][1]["from"] == "son adresse e-mail"
    conversations = [p for p in alice["places"] if p["source"] == "teams"]
    assert [p["conversation"] for p in conversations] == [ALICE_DM] and conversations[0]["kind"] == "dm"
    assert conversations[0]["count"] == 2 and conversations[0]["title"] == "Alice" and alice["teams"] == ALICE_DM
    assert alice["write"] == {"address": "alice@nordis.fr", "name": "Alice Durand"}  # sa boîte envoie
    assert alice["forget"] == {"allowed": True, "reason": ""}
    bob = sheet(client, ids["bob"]).json()
    [mail] = bob["places"]
    assert mail["source"] == "mail" and mail["box"] == "perso" and mail["box_name"] == "Personnel"
    assert mail["ref"].startswith("perso:") and mail["subject"] == "Rando dimanche"  # jamais celui de l'Atelier
    rousseau = sheet(client, ids["rousseau"]).json()
    assert rousseau["places"] == [] and rousseau["identifiers"][0]["where"] == ["Mika"]  # sa boîte : dite, sans y mener
    nordis = sheet(client, ids["nordis"]).json()
    assert nordis["kind"] == "org" and nordis["members_total"] == 1
    # son entreprise est rangée repliée (« nordis ») : elle se dit sous le nom de la fiche
    assert {(i["kind"], i["value"]) for i in nordis["identifiers"]} == {("domain", "nordis.fr"), ("company", "Nordis")}
    assert [(m["id"], m["name"], m["title"]) for m in nordis["members"]] == [(ids["alice"], "Alice Durand",
                                                                              "Cheffe de projet")]
    assert sheet(client, ids["lea"]).json()["linked"] is True


# ── oublier ──


def test_forgetting_reaches_only_what_comes_from_your_accounts_and_says_nothing_of_the_rest(world):  # noqa: F811
    """Relecture I3 : Adrien ne connaît Bob que par sa boîte ; Bob est aussi dans la boîte de Léa. Avant, la fiche
    disait ``privacy: mine`` et ``forget.allowed: false`` (« ne vient pas que de tes comptes ») : Adrien en déduisait
    qu'une autre le connaît. L'oubli se juge maintenant sur ce qu'il voit ; il n'efface que sa part quand le reste est
    ailleurs, avec la même réponse — Léa garde son contact. Ce qui vient d'un compte à Mika se refuse, sans autre
    motif que ce que la fiche montre déjà."""
    client, live, ids, _adrien, _lea = seed(world)
    assert client.post(API + "/contacts/forget", json={"id": ids["maman"]}).status_code == 403  # sans CSRF
    done = post(client, "/contacts/forget", {"id": ids["maman"]})
    assert done.status_code == 200 and done.json()["ok"] and "Maman" in done.json()["message"]
    assert sheet(client, ids["maman"]).status_code == 404 and "Maman" not in names(client)
    audited = [(e.data.action, e.data.by, e.data.subject) for e in journal(live, rt.OPERATED)]
    assert ("moi.oublier.contact", "user_1", f"contact:{ids['maman']}") in audited
    bob = post(client, "/contacts/forget", {"id": ids["bob"]})  # vu aussi chez Léa : sa part seulement
    assert bob.status_code == 200 and set(bob.json()) == set(done.json()) == {"ok", "message"}
    assert bob.json()["message"] == done.json()["message"].replace("Maman", "Bob Martin")
    assert sheet(client, ids["bob"]).status_code == 404 and "Bob Martin" not in names(client)
    assert ("moi.oublier.contact", "user_1", f"contact:{ids['bob']}") in [
        (e.data.action, e.data.by, e.data.subject) for e in journal(live, rt.OPERATED)]
    refused = post(client, "/contacts/forget", {"id": ids["rousseau"]})  # dans la boîte de Mika
    assert refused.status_code == 403 and "ses comptes à elle" in refused.json()["error"]
    rousseau = sheet(client, ids["rousseau"]).json()
    assert rousseau["forget"] == {"allowed": False, "reason": refused.json()["error"]}
    assert post(client, "/contacts/forget", {"id": ids["adrien"]}).status_code == 404
    login(client, "lea")
    robert = sheet(client, ids["bob"])  # pour Léa, rien n'a changé
    assert robert.status_code == 200 and robert.json()["name"] == "Robert Martin"
    assert [s["account"] for s in robert.json()["sources"]] == ["pro"]


def test_the_mail_correspondents_stay_for_writing(world):  # noqa: F811
    """Mail › Contacts quitte l'écran, pas l'API : écrire propose encore ses correspondants (web et Android)."""
    client, live, _ids, _adrien, _lea = seed(world)
    got = client.get(API + "/mail/contacts?q=bob", headers=csrf(client))
    assert got.status_code == 200 and [c["address"] for c in got.json()["items"]] == ["bob.martin@gmail.com"]


def test_linked_says_she_talks_to_mika_only_when_she_wrote_to_her(world):  # noqa: F811
    """Relecture, mineur 1 : « parle aussi à Mika » se disait de toute fiche reliée à une personne de l'identité —
    Adrien apprenait que sa collègue est une interlocutrice de Mika même quand elle n'a qu'un compte. ``talks`` ne
    vaut que si elle lui a écrit."""
    client, live, ids, _adrien, _lea = seed(world)
    lea = {c["name"]: c for c in listed(client)["items"]}["Léa Martin"]
    assert lea["linked"] and not lea["talks"]  # un compte, jamais un mot à Mika
    assert sheet(client, ids["lea"]).json()["talks"] is False
    assert not {c["name"]: c for c in listed(client)["items"]}["Alice Durand"]["talks"]
    login(client, "lea")
    chat(client, "bonjour Mika")
    login(client, "adrien")
    assert {c["name"]: c for c in listed(client)["items"]}["Léa Martin"]["talks"]
    assert sheet(client, ids["lea"]).json()["talks"] is True


# ── ce que sa mémoire en garde (ADR 0356) ──


def remember(client, live, *drafts) -> None:
    """Des souvenirs et des croyances, tels que sa mémoire les note au journal."""
    client.portal.call(lambda: live.kernel.mind.append(list(drafts), emitter=memory_c.OWNER, correlation="souvenirs",
                                                       origin=Origin.GENESIS))


def kept(got: dict) -> set[tuple[str, str]]:
    return {(f["value"], f["from"]) for f in got["facts"] if f["kind"] == "memory"}


def test_a_sheet_says_what_her_memory_keeps_of_what_you_confided_or_showed(world):  # noqa: F811
    """Avant, la fiche de quelqu'un dont on lui a parlé, ou qu'un téléphone lui a montré, ne disait rien de plus que
    ce qui l'identifie, quand sa mémoire en gardait des souvenirs."""
    client, live, ids, adrien, lea = seed(world)
    maman = f"phone:{DIGEST}:Maman"
    mine = {"told_by": (adrien,), "heard_by": (adrien,)}
    remember(
        client, live,
        memory_c.REMEMBERED.draft(text=Content.of("Inès cherche un covoiturage pour samedi.", level=2),
                                  about=(TOLD_KEY,), sensitivity=2, **mine),
        memory_c.BELIEVED.draft(text=Content.of("Inès est une amie de Léa.", level=2), about=(TOLD_KEY,), **mine),
        # un secret, même le sien : un écran ne le montre pas
        memory_c.REMEMBERED.draft(text=Content.of("Inès a raté son permis, garde-le pour toi.", level=3),
                                  about=(TOLD_KEY,), secret=True, **mine),
        # ce qu'une autre a confié, même anodin : un écran n'arbitre pas
        memory_c.REMEMBERED.draft(text=Content.of("Inès aime le jazz.", level=1), about=(TOLD_KEY,),
                                  sensitivity=int(Sensitivity.ANODYNE), told_by=(lea,), heard_by=(lea,)),
        # ce qu'elle garde pour elle
        memory_c.REMEMBERED.draft(text=Content.of("Je trouve Inès envahissante.", level=2), about=(TOLD_KEY,),
                                  internal_only=True, **mine),
        # ce que son téléphone a montré : confié par l'expéditrice et par lui
        memory_c.REMEMBERED.draft(text=Content.of("J'ai lu que Maman l'attend dimanche midi.", level=2),
                                  about=(maman,), told_by=(maman, adrien), heard_by=(adrien,)),
        # ce qu'il lui raconte de quelqu'un que son téléphone lui a fait connaître : elle ne l'a pas lu
        memory_c.REMEMBERED.draft(text=Content.of("Maman est née à Lille.", level=1), about=(maman,), **mine))
    ines = sheet(client, ids["ines"])
    assert kept(ines.json()) == {("Inès cherche un covoiturage pour samedi.", "raconté par toi"),
                                 ("Inès est une amie de Léa.", "raconté par toi")}
    assert ines.json()["kept_more"] == 0
    assert all(f["at"] > 0 and f["label"] == "" for f in ines.json()["facts"] if f["kind"] == "memory")
    their = sheet(client, ids["maman"])
    assert kept(their.json()) == {("J'ai lu que Maman l'attend dimanche midi.", "lu dans WhatsApp"),
                                  ("Maman est née à Lille.", "raconté par toi")}
    for text in (ines.text, their.text):  # la clé de sa mémoire ne se dit toujours pas
        assert DIGEST not in text and TOLD_KEY not in text
    # une fiche sans rien dans sa mémoire ne change pas ; une organisation n'en a pas
    assert kept(sheet(client, ids["alice"]).json()) == set() and sheet(client, ids["nordis"]).json()["kept_more"] == 0


def test_what_another_confided_never_shows_even_once_the_two_names_are_one_person(world):  # noqa: F811
    """Léa lui a aussi parlé d'Inès ; un opérateur a dit que c'est la même personne (ADR 0351). Relier n'ouvre rien :
    la fiche de Léa ne dit que ce que Léa a confié — ni le personnel, ni même l'anodin qu'Adrien a raconté."""
    client, live, ids, adrien, lea = seed(world)
    hers = "name:p2:ines"
    store = live.kernel.ports["contacts"]
    now = live.kernel.mind.frame().now
    client.portal.call(lambda: store.observe([Observation(TOLD_NAME, hers, TOLD, lea, "Inès", 1, now - HOUR,
                                                          now - HOUR)]))
    client.portal.call(lambda: live.kernel.mind.append(
        [identity_c.NAME_BOUND.draft(name=hers, person=TOLD_KEY)], emitter=identity_c.OWNER, correlation="relier",
        origin=Origin.GENESIS))
    remember(
        client, live,
        memory_c.REMEMBERED.draft(text=Content.of("Inès cherche un covoiturage pour samedi.", level=2),
                                  about=(TOLD_KEY,), sensitivity=2, told_by=(adrien,), heard_by=(adrien,)),
        memory_c.REMEMBERED.draft(text=Content.of("Inès habite Lille.", level=1), about=(TOLD_KEY,),
                                  sensitivity=int(Sensitivity.ANODYNE), told_by=(adrien,), heard_by=(adrien,)),
        memory_c.REMEMBERED.draft(text=Content.of("Inès aime le jazz.", level=1), about=(hers,),
                                  sensitivity=int(Sensitivity.ANODYNE), told_by=(lea,), heard_by=(lea,)))
    # Adrien : ce qu'il a confié, sous ses deux noms — pas ce que Léa a dit
    assert kept(sheet(client, ids["ines"]).json()) == {("Inès cherche un covoiturage pour samedi.", "raconté par toi"),
                                                       ("Inès habite Lille.", "raconté par toi")}
    login(client, "lea")
    mine = store.contact_of(TOLD_NAME, hers)
    assert kept(sheet(client, mine).json()) == {("Inès aime le jazz.", "raconté par toi")}


def test_only_the_most_important_show_and_the_rest_is_counted(world):  # noqa: F811
    client, live, ids, adrien, _lea = seed(world)
    remember(client, live, *(
        memory_c.REMEMBERED.draft(text=Content.of(f"Souvenir numéro {i}.", level=2), about=(TOLD_KEY,),
                                  importance=0.9 if i == 0 else 0.2, told_by=(adrien,), heard_by=(adrien,))
        for i in range(11)))
    got = sheet(client, ids["ines"]).json()
    shown = [f["value"] for f in got["facts"] if f["kind"] == "memory"]
    assert len(shown) == 8 and "Souvenir numéro 0." in shown and got["kept_more"] == 3


def test_what_says_who_she_is_to_someone_shows_before_what_weighs_more(world):  # noqa: F811
    """Dix souvenirs plus importants, et une croyance qui porte un lien (ADR 0357) : « Inès est la sœur de Léa » est
    des huit montrés — qui elle est pour qui passe d'abord. Les mêmes éléments, dans un autre ordre : le compte de
    ce qui reste ne change pas."""
    client, live, ids, adrien, _lea = seed(world)
    sister = "name:p1:lea"
    remember(client, live, *(
        memory_c.REMEMBERED.draft(text=Content.of(f"Souvenir numéro {i}.", level=2), about=(TOLD_KEY,),
                                  importance=0.9, told_by=(adrien,), heard_by=(adrien,))
        for i in range(10)),
        memory_c.BELIEVED.draft(text=Content.of("Inès est la sœur de Léa.", level=2), about=(TOLD_KEY, sister),
                                importance=0.2, told_by=(adrien,), heard_by=(adrien,),
                                relations=(memory_c.Relation(subject=TOLD_KEY, other=sister, kind="family",
                                                             status="active"),)))
    got = sheet(client, ids["ines"]).json()
    shown = [f["value"] for f in got["facts"] if f["kind"] == "memory"]
    # la croyance qui dit le lien est dans son entourage, et plus parmi ce qu'elle en sait (ADR 0358)
    assert [t["value"] for t in got["ties"]] == ["Inès est la sœur de Léa."]
    assert len(shown) == 8 and "Inès est la sœur de Léa." not in shown and got["kept_more"] == 2


# ── son entourage (ADR 0358) ──


def tie(subject: str, other: str, kind: str = "family", status: str = "active") -> memory_c.Relation:
    return memory_c.Relation(subject=subject, other=other, kind=kind, status=status)


def believed(text: str, about: tuple[str, ...], by: str, *relations: memory_c.Relation, **more):
    return memory_c.BELIEVED.draft(text=Content.of(text, level=2), about=about, relations=relations,
                                   **{"told_by": (by,), "heard_by": (by,), **more})


def circle(got: dict) -> list[tuple[str, list[tuple[str, str, str]]]]:
    """L'entourage d'une fiche : chaque phrase, et qui elle relie (« toi » ou son nom, la sorte, l'état)."""
    return [(t["value"], [("toi" if w["you"] else w["name"], w["label"], w["state"]) for w in t["people"]])
            for t in got["ties"]]


def test_her_circle_is_one_entry_per_belief_that_says_a_tie(world):  # noqa: F811
    """Avant, la fiche ne disait de l'entourage de quelqu'un que des phrases mêlées à ce qu'elle en sait. Une entrée
    par croyance : qui elle relie à la personne — toi, un de tes contacts (sa fiche), un nom seul —, la sorte du lien
    et son état ; une phrase qui relie à deux personnes les nomme toutes les deux, et ne se répète pas."""
    client, live, ids, adrien, _lea = seed(world)
    tom = "name:p1:tom"
    maman = f"phone:{DIGEST}:Maman"
    remember(
        client, live,
        believed("Inès est une amie d'Adrien ; ils se sont connus à la fac.", (TOLD_KEY, adrien), adrien,
                 tie(adrien, TOLD_KEY, "friend")),
        believed("Inès est la nièce de Maman ; son frère s'appelle Tom.", (TOLD_KEY, maman, tom), adrien,
                 tie(TOLD_KEY, maman), tie(tom, TOLD_KEY)),
        believed("Inès et Tom ne se parlent plus.", (TOLD_KEY, tom), adrien, tie(TOLD_KEY, tom, "hostile", "uncertain"),
                 importance=0.9),
        believed("Inès cherche un covoiturage pour samedi.", (TOLD_KEY,), adrien))
    got = sheet(client, ids["ines"]).json()
    # la famille d'abord, puis le dernier dit ; « toi » en tête d'une entrée
    assert circle(got) == [
        ("Inès est la nièce de Maman ; son frère s'appelle Tom.", [("Maman", "famille", ""), ("Tom", "famille", "")]),
        ("Inès et Tom ne se parlent plus.", [("Tom", "en froid", "incertain")]),
        ("Inès est une amie d'Adrien ; ils se sont connus à la fac.", [("toi", "amitié", "")]),
    ]
    assert got["ties_more"] == 0 and all(t["from"] == "raconté par toi" and t["at"] > 0 for t in got["ties"])
    people = {w["name"]: w["id"] for t in got["ties"] for w in t["people"]}
    assert people == {"Maman": ids["maman"], "Tom": None, "": None}  # un contact mène à sa fiche, un nom seul non
    # une phrase, un seul endroit
    assert kept(got) == {("Inès cherche un covoiturage pour samedi.", "raconté par toi")} and got["kept_more"] == 0
    # le lien se lit dans les deux sens : la fiche de Maman le dit aussi, sous le nom du contact
    assert circle(sheet(client, ids["maman"]).json()) == [
        ("Inès est la nièce de Maman ; son frère s'appelle Tom.", [("Inès", "famille", "")])]
    for text in (sheet(client, ids["ines"]).text, sheet(client, ids["maman"]).text):
        assert DIGEST not in text and TOLD_KEY not in text and tom not in text


def test_her_circle_shows_only_what_you_said_yourself_and_never_a_secret(world):  # noqa: F811
    """Ce qu'une autre a confié de l'entourage de quelqu'un ne se montre pas, même une fois les deux noms réunis ; ni
    une croyance secrète."""
    client, live, ids, adrien, lea = seed(world)
    hers, tom = "name:p2:ines", "name:p1:tom"
    store = live.kernel.ports["contacts"]
    now = live.kernel.mind.frame().now
    client.portal.call(lambda: store.observe([Observation(TOLD_NAME, hers, TOLD, lea, "Inès", 1, now - HOUR,
                                                          now - HOUR)]))
    client.portal.call(lambda: live.kernel.mind.append(
        [identity_c.NAME_BOUND.draft(name=hers, person=TOLD_KEY)], emitter=identity_c.OWNER, correlation="relier",
        origin=Origin.GENESIS))
    remember(
        client, live,
        believed("Inès est la cousine de Léa.", (hers, lea), lea, tie(hers, lea)),
        believed("Inès sort avec Tom, garde-le pour toi.", (TOLD_KEY, tom), adrien, tie(TOLD_KEY, tom, "partner"),
                 secret=True),
        believed("Inès est la sœur de Tom.", (TOLD_KEY, tom), adrien, tie(TOLD_KEY, tom)))
    got = sheet(client, ids["ines"]).json()
    assert circle(got) == [("Inès est la sœur de Tom.", [("Tom", "famille", "")])]
    assert "cousine" not in sheet(client, ids["ines"]).text
    # une organisation, une fiche sans lien : rien
    assert sheet(client, ids["nordis"]).json()["ties"] == [] and sheet(client, ids["alice"]).json()["ties"] == []
    login(client, "lea")
    assert circle(sheet(client, store.contact_of(TOLD_NAME, hers)).json()) == [
        ("Inès est la cousine de Léa.", [("toi", "famille", "")])]


def test_her_circle_keeps_to_the_ties_you_said_when_another_witness_adds_theirs(world):  # noqa: F811
    """Le graphe range une ligne par lien et par témoin. Léa redit la croyance d'Adrien en y ajoutant son lien — un
    autre nom, un autre état : sur la fiche d'Inès, Adrien ne lit que le lien qu'il a dit. Avant, l'entrée montrait
    aussi « Paul Durand », « fini » : ce que Léa seule avait confié."""
    client, live, ids, adrien, lea = seed(world)
    hers, paul, durand = "name:p2:ines", "name:p1:paul", "name:p2:paul durand"
    store = live.kernel.ports["contacts"]
    now = live.kernel.mind.frame().now
    client.portal.call(lambda: store.observe([Observation(TOLD_NAME, hers, TOLD, lea, "Inès", 1, now - HOUR,
                                                          now - HOUR)]))
    client.portal.call(lambda: live.kernel.mind.append(
        [identity_c.NAME_BOUND.draft(name=hers, person=TOLD_KEY)], emitter=identity_c.OWNER, correlation="relier",
        origin=Origin.GENESIS))
    remember(client, live, believed("Inès est la cousine de Paul.", (TOLD_KEY, paul), adrien, tie(TOLD_KEY, paul)))
    t = social_c.relations_table()
    ((item,),) = live.kernel.mind.store.query_mind(select(t.c.item).where(t.c.other == paul))
    remember(client, live, memory_c.ATTESTED.draft(
        item=int(item), told_by=(lea,), heard_by=(lea,), about=(hers, durand),
        relations=(tie(hers, durand, "family", "ended"),)))
    assert len(live.kernel.mind.store.query_mind(select(t.c.other).where(t.c.item == int(item)))) == 2, "deux témoins"
    page = sheet(client, ids["ines"])
    assert circle(page.json()) == [("Inès est la cousine de Paul.", [("Paul", "famille", "")])]
    assert "Durand" not in page.text and "fini" not in page.text


def test_her_circle_never_says_which_sheet_an_account_is_tied_to_before_someone_who_owns_nothing(world):  # noqa: F811
    """Le bout d'un lien qui est quelqu'un qui lui parle : devant une propriétaire, sa fiche reliée, sous le nom
    qu'elle lui voit ; devant une autre, son nom seul — la fiche qu'on lui a reliée ne se dit pas (comme
    ``memory_keys``). Avant, Léa lisait « Camille Roux », et sa fiche, pour une phrase qui nomme Adrien."""
    client, live, ids, adrien, lea = seed(world)
    store = live.kernel.ports["contacts"]
    assert client.portal.call(lambda: store.link(ids["camille"], adrien))  # une fiche de la boîte de Léa, reliée à lui
    rousseau = "mail:g.rousseau@gmail.com"
    remember(client, live,
             believed("G. Rousseau est le cousin d'Adrien.", (rousseau, adrien), lea, tie(rousseau, adrien)),
             believed("Inès est une amie de Léa.", (TOLD_KEY, lea), adrien, tie(TOLD_KEY, lea, "friend")))
    # la propriétaire : la fiche reliée à Léa, qu'il voit dans sa boîte
    got = sheet(client, ids["ines"]).json()
    assert [(w["name"], w["id"]) for entry in got["ties"] for w in entry["people"]] == [("Léa Martin", ids["lea"])]
    login(client, "lea")
    page = sheet(client, ids["rousseau"])
    ends = [(w["name"], w["id"]) for entry in page.json()["ties"] for w in entry["people"]]
    assert [cid for _name, cid in ends] == [None] and "Camille" not in page.text, ends
    assert "G. Rousseau est le cousin d'Adrien." in page.text  # sa phrase, dans l'entourage ou parmi ce qu'elle en sait


def test_her_circle_never_shows_a_bare_key_and_your_own_sheet_is_you(world):  # noqa: F811
    """Qui est au bout d'un lien se nomme par ce que tu vois : une de tes propres fiches est « toi » ; une adresse ne
    se nomme que par une fiche que tu vois ; une clé que rien ne nomme ne se montre pas — sa phrase reste parmi ce
    qu'elle en sait. Avant, la clé nue (« mail:… », « teams:… ») s'affichait comme un nom."""
    client, live, ids, adrien, _lea = seed(world)
    camille, me, bob = "mail:camille.roux@gmail.com", "teams:8:orgid:adrien", "mail:bob.martin@gmail.com"
    remember(client, live,
             believed("Inès travaille avec Camille.", (TOLD_KEY, camille), adrien, tie(TOLD_KEY, camille, "colleague")),
             believed("Inès est une amie d'Adrien, sur Teams.", (TOLD_KEY, me), adrien, tie(TOLD_KEY, me, "friend")),
             believed("Inès connaît quelqu'un du club.", (TOLD_KEY, "user_x"), adrien,
                      tie(TOLD_KEY, "user_x", "acquaintance")),
             believed("Inès connaît Bob.", (TOLD_KEY, bob), adrien, tie(TOLD_KEY, bob, "acquaintance")))
    page = sheet(client, ids["ines"])
    got = page.json()
    assert {text: [(who, w["id"]) for who, w in zip([p[0] for p in people], entry["people"], strict=True)]
            for (text, people), entry in zip(circle(got), got["ties"], strict=True)} == {
        "Inès est une amie d'Adrien, sur Teams.": [("toi", None)],
        "Inès connaît Bob.": [("Bob Martin", ids["bob"])]}
    # une boîte qu'il ne lit pas, une clé sans nom : leur phrase n'est pas perdue, leur clé ne se lit nulle part
    assert kept(got) == {("Inès travaille avec Camille.", "raconté par toi"),
                         ("Inès connaît quelqu'un du club.", "raconté par toi")}
    assert not any(key in page.text for key in ("mail:", "teams:", "user_x", "camille.roux", "orgid"))


def test_her_circle_shows_twelve_entries_and_counts_the_rest(world):  # noqa: F811
    client, live, ids, adrien, _lea = seed(world)
    remember(client, live, *(
        believed(f"Inès connaît Ami {i}.", (TOLD_KEY, f"name:p1:ami{i}"), adrien,
                 tie(TOLD_KEY, f"name:p1:ami{i}", "acquaintance")) for i in range(14)))
    got = sheet(client, ids["ines"]).json()
    assert len(got["ties"]) == 12 and got["ties_more"] == 2 and kept(got) == set() and got["kept_more"] == 0
