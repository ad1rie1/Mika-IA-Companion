"""La fiche de l'annuaire d'une personne qu'elle connaît seulement (ADR 0359), à travers le vrai serveur : « Maman »,
un expéditeur du téléphone d'adrien, à qui sont reliés deux noms qu'adrien lui a racontés — l'un d'office (une même
fiche les réunissait), l'autre par un opérateur. Sa fiche est sa page : ce que sa mémoire en garde sous toutes ses
clés (« sous », « montré par » ou « dit par », la mise en garde du téléphone), ses clés et leur « Détacher » par
l'identité, « C'est la même personne que… » qui envoie ``identity.reunir``, et « Oublier » qui atteint toutes ses
clés. Une fiche dont la mémoire mène à quelqu'un qui lui parle le dit, sans montrer sa mémoire ; sur la fiche de
quelqu'un qui lui parle, une clé de sa mémoire se détache aussi par l'identité."""

from __future__ import annotations

import html
import re
from types import SimpleNamespace
from urllib.parse import parse_qs, quote, unquote, urlsplit

from sqlalchemy import select

from mika.app.domains.contacts.console.known import elsewhere, known_of
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import transcript as transcript_c
from mika.kernel.clock import DAY
from mika.kernel.events import Content
from mika.plugins.contacts.inspect import held_keys, shown_of
from mika.ports.contacts import PHONE_APP, PHONE_SOURCE, TOLD, TOLD_NAME, Observation
from tests.protocol.test_console_annuaire import HOUR, fiche
from tests.protocol.test_drawn_fiches import append, drawn, form_of
from tests.protocol.test_now_page import chat
from tests.protocol.test_web import bootstrap, world  # noqa: F401 — fixture partagée

ADRIEN = "user_1"
DIGEST = "a1b2c3d4e5f6"
MUM = f"phone:{DIGEST}:Maman"
TOLD_MUM, MOTHER = "name:user_1:maman", "name:user_1:ma mere"
LEA = "name:user_1:lea"
DUO = "abcdefabcdefabcd"
SHOWN = "Elle écrit surtout le soir, après vingt heures."
SAID = "Adrien dit qu'elle s'inquiète quand il ne répond pas le soir."
MOMENT = "Ses soixante ans, au printemps."


def seed(client, live) -> dict[str, int]:
    """Maman sur le WhatsApp d'adrien ; « Maman » et « ma mère », qu'adrien lui a racontés ; Léa, dont il lui a parlé
    aussi. La fiche de Maman tient son expéditeur et « Maman » ; « ma mère » a la sienne."""
    bootstrap(client)
    chat(client, "salut ! moi c'est Adrien")
    store = live.kernel.ports["contacts"]
    now = live.kernel.mind.frame().now
    client.portal.call(lambda: store.observe([
        Observation(PHONE_APP, f"whatsapp:{DIGEST}", PHONE_SOURCE, ADRIEN, "Maman", 49, now - 90 * HOUR,
                    now - 2 * HOUR, thread=DUO),
        Observation(TOLD_NAME, TOLD_MUM, TOLD, ADRIEN, "Maman", 4, now - 50 * HOUR, now - 20 * HOUR),
        Observation(TOLD_NAME, MOTHER, TOLD, ADRIEN, "ma mère", 2, now - 40 * HOUR, now - 30 * HOUR),
        Observation(TOLD_NAME, LEA, TOLD, ADRIEN, "Léa", 3, now - 30 * HOUR, now - 6 * HOUR),
    ]))
    ids = {"mum": store.contact_of(PHONE_APP, f"whatsapp:{DIGEST}"), "told": store.contact_of(TOLD_NAME, TOLD_MUM),
           "mother": store.contact_of(TOLD_NAME, MOTHER), "lea": store.contact_of(TOLD_NAME, LEA)}
    assert store.merge(ids["mum"], ids["told"])
    append(client, live, [identity_c.NAME_BOUND.draft(name=TOLD_MUM, person=MUM, by=identity_c.BY_DIRECTORY),
                          identity_c.NAME_BOUND.draft(name=MOTHER, person=MUM, by="operator")],
           identity_c.OWNER, "liaisons")
    append(client, live, [
        memory_c.BELIEVED.draft(text=Content.of(SHOWN), about=(MUM,), told_by=(MUM, ADRIEN)),
        memory_c.REMEMBERED.draft(text=Content.of(SAID), about=(TOLD_MUM,), told_by=(ADRIEN,)),
        memory_c.EVENT_NOTED.draft(text=Content.of(MOMENT), when=now + 90 * DAY, about=(MOTHER,)),
        memory_c.BELIEVED.draft(text=Content.of("Léa déménage à Lyon."), about=(LEA,), told_by=(ADRIEN,)),
    ], memory_c.OWNER, "souvenirs")
    return ids


def test_her_sheet_is_the_page_of_the_person_she_knows(world):  # noqa: F811
    client, live, _ = world
    ids = seed(client, live)
    page = drawn(client, fiche(ids["mum"]))
    head = page.split('class="tabs', 1)[0]
    assert "<h1>Maman</h1>" in head and "dans sa mémoire" in head
    assert "3 clés · WhatsApp, 2 noms racontés" in head
    # « C'est la même personne que… » remplace « Réunir avec… » ; ses candidats ne se calculent qu'ouvert
    assert "C'est la même personne que…" in head and "?meme=1" in head
    assert 'action="/admin/action/contacts.reunir"' not in page
    body = page.split('class="tabs', 1)[1]
    assert "Ce qu'elle sait de Maman" in body
    assert SHOWN in body and SAID in body and MOMENT in body
    assert "montré par" in body and "Lu sur le téléphone d'adrien : jamais dit comme les mots de Maman." in body
    assert "WhatsApp « Maman »" in body and "nom raconté par adrien" in body
    assert 'class="key-list"' in body and "reliée par l'annuaire, d'office" in body
    assert "reliée par un opérateur" in body
    assert "L'entourage de Maman" in body
    assert "ne se dit qu'à" not in body  # une règle de sa mémoire ne se dit pas en un mot (ADR 0358)
    assert MUM not in re.sub(r'(href|value)="[^"]*"', "", body)  # ses clés se disent, jamais brutes


def test_her_keys_say_who_tied_them_and_detach_through_the_identity(world):  # noqa: F811
    client, live, _ = world
    ids = seed(client, live)
    tab = drawn(client, fiche(ids["mum"], "identifiants"))
    assert "Les clés sous lesquelles elle la connaît" in tab
    assert "La clé à laquelle les autres se rattachent." in tab
    assert "Reliée par l'annuaire, d'office" in tab and "Reliée par un opérateur" in tab
    assert "Ce que ce téléphone a montré reste à adrien, et ne passe jamais pour les mots de Maman." in tab
    assert 'action="/admin/action/contacts.detacher"' not in tab  # ses clés se détachent par l'identité
    forms = re.findall(r'<form[^>]+action="/admin/action/identity.denommer".*?</form>', tab, re.S)
    assert len(forms) == 2 and not any(f'value="{MUM}"' in f.split('name="_sujet"')[0] for f in forms)
    detach = form_of(tab, "identity.denommer", having=MOTHER)
    assert detach["_sujet"] == [MUM] and detach["key"] == [MOTHER] and "data-confirm" in tab
    done = client.post("/admin/action/identity.denommer", data=detach, follow_redirects=False)
    assert done.status_code == 303, done.text
    assert MOTHER not in live.kernel.mind.frame().state("identity").names
    after = drawn(client, fiche(ids["mum"], "identifiants"))
    assert "Tenues à part" in after and "détachée par un opérateur" in after
    assert 'action="/admin/action/identity.reunir"' in after  # « Relier de nouveau », tant qu'elle est libre


def test_what_she_knows_of_her_is_read_under_all_her_keys(world):  # noqa: F811
    client, live, _ = world
    ids = seed(client, live)
    tab = drawn(client, fiche(ids["mum"], "savoir"))
    counts = re.search(r'<ul class="person-counts">(.*?)</ul>', tab, re.S).group(1)
    assert "1</span> souvenir" in counts and "1</span> croyance" in counts and "1</span> moment de sa vie" in counts
    assert "montrés par adrien" not in counts and "montré par adrien" in counts and "dit par adrien" in counts
    assert "seulement" not in counts
    assert SHOWN in tab and SAID in tab and MOMENT in tab and "Léa déménage" not in tab
    assert tab.count("Voir l'origine →") == 3
    assert "Ses souvenirs" in tab and "Ce qu'elle croit" in tab and "Les moments de sa vie" in tab


def test_the_same_person_panel_sends_the_identity_and_confirms_first(world):  # noqa: F811
    client, live, _ = world
    ids = seed(client, live)
    page = drawn(client, fiche(ids["mum"]) + "?meme=1")
    panel = re.search(r'<details class="action-pop same-pop".*?</details>', page, re.S).group(0)
    assert "Qu'elle connaît de loin" in panel and ">Léa</b>" in panel and "Qui lui parlent" in panel
    assert "Cela n'ouvre rien" in panel and "ce qu'adrien lui a raconté reste à adrien" in panel
    # avec quelqu'un qui lui parle, ce que cela change exactement : ses noms racontés deviennent sa vie (0048), ce
    # qu'un téléphone a montré reste à qui l'a montré (0120), une clé reliée d'office ne suit pas (0355)
    told = _text(panel)
    assert "Avec quelqu'un qui lui parle, ses clés deviennent les siennes" in told
    assert "Ce qu'on lui a raconté sous « ma mère » devient sa vie à elle, sauf les secrets" in told
    assert "Ce qu'un téléphone a montré reste à qui l'a montré" in told
    assert "La clé « Maman », reliée d'office, ne suit pas" in told
    assert 'name="meme_q"' in panel
    assert " checked" not in panel  # aucun nom presque le même : rien n'est choisi d'avance
    form = form_of(page, "identity.reunir")
    assert form["_sujet"] == [MUM] and form["_champs"] == ["person"]
    data = {**form, "person": [LEA]}
    asked = client.post("/admin/action/identity.reunir", data=data, follow_redirects=False)
    first = html.unescape(asked.text)
    # nommée comme l'annuaire l'écrit (« Léa »), jamais par la forme repliée de sa clé
    assert "« Maman » et Léa seront une seule personne pour elle" in first and "Je confirme" in first
    assert "« Détacher », dans « Ce qui l'identifie » de sa fiche, les sépare" in first
    assert MUM not in live.kernel.mind.frame().state("identity").names  # rien sans confirmer
    # la page de confirmation a son propre jeton d'opération : renvoyer l'ancien ne referait rien
    again = form_of(asked.text, "identity.reunir")
    sure = client.post("/admin/action/identity.reunir", follow_redirects=False,
                       data={**again, "person": [LEA], "_champs": ["person", "confirmed"], "confirmed": ["on"]})
    assert sure.status_code == 303, sure.text
    # le registre : Maman, et tout ce qui la suivait, est désormais Léa
    frame = live.kernel.mind.frame()
    assert frame.state("identity").names[MUM] == LEA and frame.get(identity_c.KNOWN(MUM)) == LEA
    assert frame.get(identity_c.KNOWN(MOTHER)) == LEA and frame.get(identity_c.KNOWN(TOLD_MUM)) == LEA
    assert set(frame.get(identity_c.KEYS(LEA)) or ()) == {LEA, MUM, TOLD_MUM, MOTHER}
    # l'annuaire : le geste n'a touché aucune fiche (la collecte suivra) ; la fiche de Maman lit déjà ce qu'elle sait
    # de Léa, et la fiche de l'identité de Maman mène à celle de Léa, qui tient sa racine
    store = live.kernel.ports["contacts"]
    assert store.contact_of(TOLD_NAME, LEA) == ids["lea"] and store.contact_of(TOLD_NAME, TOLD_MUM) == ids["mum"]
    assert store.sheet(ids["mum"]).person == "" and store.sheet(ids["lea"]).person == ""
    assert "Léa déménage à Lyon." in drawn(client, fiche(ids["mum"], "savoir"))
    moved = client.get(f"/admin/fiche/person/{quote(MUM, safe='')}", follow_redirects=False)
    assert urlsplit(moved.headers["location"]).path == urlsplit(fiche(ids["lea"])).path
    # la recherche rouvre le panneau ; ses paramètres ne passent pas dans les liens d'onglets
    searched = drawn(client, fiche(ids["mum"]) + "?meme=1&meme_q=zzz")
    tabs = searched.split('class="tabs', 1)[1].split("</nav>", 1)[0]
    assert "meme" not in tabs


def test_forgetting_her_sheet_forgets_every_key_of_the_person(world):  # noqa: F811
    client, live, _ = world
    ids = seed(client, live)
    page = drawn(client, fiche(ids["mum"]))
    form = re.search(r'<form[^>]+action="(/admin/oublier/contact/[^"]+)".*?</form>', page, re.S)
    data = {name: [html.unescape(value)] for name, value in
            re.findall(r'<input[^>]*type="hidden"[^>]*name="([^"]+)"[^>]*value="([^"]*)"', form.group(0))}
    store = live.kernel.ports["contacts"]
    reached: list[str] = []
    original = store.forget

    async def spy(subject: str) -> int:
        reached.append(subject)
        return await original(subject)

    store.forget = spy
    try:
        done = client.post(form.group(1), data={**data, "_confirmer": ["Maman"]}, follow_redirects=False)
    finally:
        store.forget = original
    assert done.status_code == 303
    assert {MUM, TOLD_MUM, MOTHER} <= set(reached) and LEA not in reached and ADRIEN not in reached


def test_a_sheet_whose_memory_leads_to_someone_who_talks_says_so(world):  # noqa: F811
    client, live, _ = world
    ids = seed(client, live)
    append(client, live, [identity_c.NAME_BOUND.draft(name=LEA, person=ADRIEN, by="operator")],
           identity_c.OWNER, "liaisons")
    page = drawn(client, fiche(ids["lea"]))
    assert "Pour sa mémoire, c'est" in page and 'href="/admin/fiche/person/user_1"' in page
    assert "Léa déménage" not in page and "?meme=1" not in page


def test_on_the_sheet_of_someone_who_talks_a_memory_key_detaches_through_the_identity(world):  # noqa: F811
    client, live, _ = world
    ids = seed(client, live)
    append(client, live, [identity_c.NAME_BOUND.draft(name=LEA, person=ADRIEN, by="operator")],
           identity_c.OWNER, "liaisons")
    live.kernel.ports["contacts"].link(ids["lea"], ADRIEN)  # ce que la collecte fait de cette décision
    tab = drawn(client, "/admin/fiche/person/user_1?onglet=adresses")
    detach = form_of(tab, "identity.denommer", having=LEA)
    assert detach["_sujet"] == [ADRIEN]
    done = client.post("/admin/action/identity.denommer", data=detach, follow_redirects=False)
    assert done.status_code == 303, done.text
    assert LEA not in live.kernel.mind.frame().state("identity").names
    back = urlsplit(done.headers["location"])
    assert back.path == "/admin/fiche/person/user_1" and parse_qs(back.query).get("onglet") == ["adresses"]


def test_her_identity_sheet_leads_to_her_directory_sheet(world):  # noqa: F811
    """La fiche de l'identité d'une personne qu'elle connaît seulement mène à sa fiche de l'annuaire, qui est sa page :
    sa vue d'ensemble, sa mémoire, ce qui l'identifie ; la Synthèse reste servie ; une clé qu'aucune fiche ne tient
    garde sa fiche."""
    client, live, _ = world
    ids = seed(client, live)
    base = f"/admin/fiche/person/{quote(MUM, safe='')}"
    for asked, there in (("", ""), ("?onglet=ensemble", ""), ("?onglet=memoire", "savoir"),
                         ("?onglet=adresses", "identifiants")):
        r = client.get(base + asked, follow_redirects=False)
        assert r.status_code == 303, asked
        got, want = urlsplit(r.headers["location"]), urlsplit(fiche(ids["mum"], there))
        assert got.path == want.path and parse_qs(got.query) == parse_qs(want.query), asked
    landed = client.get(f"/admin/fiche/person/{quote(MOTHER, safe='')}?onglet=memoire")
    assert landed.status_code == 200 and urlsplit(str(landed.url)).path == urlsplit(fiche(ids["mum"])).path
    assert client.get(base + "?onglet=synthese", follow_redirects=False).status_code == 200
    secret = "name:user_1:la voisine"
    append(client, live, [memory_c.BELIEVED.draft(text=Content.of("La voisine arrose ses plantes."), about=(secret,),
                                                  told_by=(ADRIEN,))], memory_c.OWNER, "souvenirs")
    assert client.get(f"/admin/fiche/person/{quote(secret, safe='')}", follow_redirects=False).status_code == 200


def test_her_panel_opens_with_the_person_chosen_beforehand(world):  # noqa: F811
    """Un rapprochement accepté avec la fiche de quelqu'un qui lui parle mène au panneau « C'est la même personne
    que… » de sa fiche, cette personne choisie (``?meme=<clé>``, ADR 0359) : rien ne se relie avant le bouton."""
    client, live, _ = world
    ids = seed(client, live)
    store = live.kernel.ports["contacts"]
    page = drawn(client, fiche(ids["mum"]) + f"?meme={ADRIEN}")
    chosen = re.search(r'<input type="radio" name="person" value="user_1"[^>]*>', page).group(0)
    assert "checked" in chosen
    assert store.sheet(ids["mum"]).person == ""


def _detach(client, ids, key: str) -> None:
    tab = drawn(client, fiche(ids["mum"], "identifiants"))
    done = client.post("/admin/action/identity.denommer", data=form_of(tab, "identity.denommer", having=key),
                       follow_redirects=False)
    assert done.status_code == 303, done.text


def test_a_phone_key_sharing_its_identifier_with_another_does_not_detach_alone(world):  # noqa: F811
    """« Maman » renommée « Mum » sur le même téléphone : deux clés, un seul identifiant de l'annuaire, qui ne saurait
    pas les séparer — ni l'une ni l'autre n'a « Détacher »."""
    client, live, _ = world
    ids = seed(client, live)
    renamed = f"phone:{DIGEST}:Mum"
    append(client, live, [identity_c.NAME_BOUND.draft(name=renamed, person=MUM, by="operator")], identity_c.OWNER,
           "liaisons")
    append(client, live, [memory_c.BELIEVED.draft(text=Content.of("Elle signe « Mum » depuis l'été."), about=(renamed,),
                                                  told_by=(renamed, ADRIEN))], memory_c.OWNER, "souvenirs")
    tab = drawn(client, fiche(ids["mum"], "identifiants"))
    assert '<p class="id-value">Mum</p>' in tab
    assert "Elle partage son identifiant de téléphone avec une autre de ses clés" in tab
    forms = re.findall(r'<form[^>]+action="/admin/action/identity.denommer".*?</form>', tab, re.S)
    assert len(forms) == 2 and not any(renamed in f or MUM in f.split('name="_sujet"')[0] for f in forms)


def test_forgetting_her_sheet_spares_a_key_the_registry_files_under_someone_else(world):  # noqa: F811
    """La fiche tient encore « Maman » d'adrien, qu'un opérateur vient de relier à Léa (la collecte n'est pas
    repassée) : l'oubli de Maman ne l'atteint pas, ni Léa."""
    client, live, _ = world
    ids = seed(client, live)
    append(client, live, [identity_c.NAME_BOUND.draft(name=TOLD_MUM, person=LEA, by="operator")], identity_c.OWNER,
           "liaisons")
    page = drawn(client, fiche(ids["mum"]))
    form = re.search(r'<form[^>]+action="(/admin/oublier/contact/[^"]+)".*?</form>', page, re.S)
    data = {name: [html.unescape(value)] for name, value in
            re.findall(r'<input[^>]*type="hidden"[^>]*name="([^"]+)"[^>]*value="([^"]*)"', form.group(0))}
    store = live.kernel.ports["contacts"]
    reached: list[str] = []
    original = store.forget

    async def spy(subject: str) -> int:
        reached.append(subject)
        return await original(subject)

    store.forget = spy
    try:
        done = client.post(form.group(1), data={**data, "_confirmer": ["Maman"]}, follow_redirects=False)
    finally:
        store.forget = original
    assert done.status_code == 303
    assert {MUM, MOTHER} <= set(reached) and TOLD_MUM not in reached and LEA not in reached


def test_on_the_sheet_of_someone_who_talks_a_key_filed_under_another_does_not_detach(world):  # noqa: F811
    """Une fiche reliée à adrien tient « Léa », que le registre range sous Maman : « Détacher » ne se pose pas sur la
    fiche d'adrien (ce n'est pas sa clé à lui) ; une clé rangée sous lui, si."""
    client, live, _ = world
    ids = seed(client, live)
    append(client, live, [identity_c.NAME_BOUND.draft(name=LEA, person=MUM, by="operator")], identity_c.OWNER,
           "liaisons")
    live.kernel.ports["contacts"].link(ids["lea"], ADRIEN)
    tab = drawn(client, "/admin/fiche/person/user_1?onglet=adresses")
    assert "Léa" in tab
    forms = re.findall(r'<form[^>]+action="/admin/action/identity.denommer".*?</form>', tab, re.S)
    assert not any(f'value="{LEA}"' in f for f in forms)


def test_linking_a_sheet_her_memory_already_files_under_someone_who_talks(world):  # noqa: F811
    """« Réunir avec… » sur une fiche que sa mémoire range déjà sous adrien : vers adrien, la fiche de la personne
    (jamais un panneau que la fiche ne montre pas) ; vers une autre, un refus qui dit quoi faire."""
    client, live, _ = world
    ids = seed(client, live)
    append(client, live, [identity_c.NAME_BOUND.draft(name=LEA, person=ADRIEN, by="operator")], identity_c.OWNER,
           "liaisons")
    merge = form_of(drawn(client, fiche(ids["lea"])), "contacts.reunir")
    done = client.post("/admin/action/contacts.reunir", data={**merge, "personne": [ADRIEN], "fiche": [""]},
                       follow_redirects=False)
    assert done.status_code == 303, done.text
    assert urlsplit(done.headers["location"]).path == "/admin/fiche/person/user_1"
    merge = form_of(drawn(client, fiche(ids["lea"])), "contacts.reunir")
    r = client.post("/admin/action/contacts.reunir", data={**merge, "personne": [MUM], "fiche": [""]},
                    follow_redirects=False)
    assert r.status_code == 303 and unquote(urlsplit(r.headers["location"]).path) == unquote(fiche(ids["lea"]))
    refused = html.unescape(client.get(r.headers["location"]).text)  # le refus, posé sur la fiche
    assert "pas Maman" in refused and "« Détacher un nom », sur la fiche d'adrien" in refused
    assert live.kernel.ports["contacts"].sheet(ids["lea"]).person == ""


def test_relinking_sends_the_key_back_to_the_one_it_was_detached_from(world):  # noqa: F811
    """« ma mère » était reliée à « Maman » d'adrien, elle-même reliée à l'expéditeur : détachée, « Relier de
    nouveau » la rend à « Maman » d'adrien (celle qu'on avait notée), et la mise à part se lève."""
    client, live, _ = world
    ids = seed(client, live)
    append(client, live, [identity_c.NAME_BOUND.draft(name=MOTHER, person=TOLD_MUM, by="operator")], identity_c.OWNER,
           "liaisons")
    _detach(client, ids, MOTHER)
    s = live.kernel.mind.frame().state("identity")
    assert MOTHER not in s.names and TOLD_MUM in s.dismissed.get(MOTHER, ())
    tab = drawn(client, fiche(ids["mum"], "identifiants"))
    assert "Tenues à part" in tab
    relink = form_of(tab, "identity.reunir", having=MOTHER)
    assert relink["_sujet"] == [MOTHER] and relink["person"] == [TOLD_MUM]
    sure = client.post("/admin/action/identity.reunir",
                       data={**relink, "_champs": ["person", "confirmed"], "confirmed": ["on"]}, follow_redirects=False)
    assert sure.status_code == 303, sure.text
    frame = live.kernel.mind.frame()
    assert frame.state("identity").names[MOTHER] == TOLD_MUM and frame.get(identity_c.KNOWN(MOTHER)) == MUM
    assert MOTHER not in frame.state("identity").dismissed
    assert "Tenues à part" not in drawn(client, fiche(ids["mum"], "identifiants"))


def test_uniting_again_clears_what_was_held_apart(world):  # noqa: F811
    """« ma mère » détachée, puis réunie de nouveau par le panneau : plus rien n'est tenu à part, ni d'un côté ni de
    l'autre."""
    client, live, _ = world
    ids = seed(client, live)
    _detach(client, ids, MOTHER)
    assert "Tenues à part" in drawn(client, fiche(ids["mother"], "identifiants"))
    page = drawn(client, fiche(ids["mother"]) + f"?meme={quote(MUM, safe='')}")
    form = form_of(page, "identity.reunir")
    sure = client.post("/admin/action/identity.reunir",
                       data={**form, "person": [MUM], "_champs": ["person", "confirmed"], "confirmed": ["on"]},
                       follow_redirects=False)
    assert sure.status_code == 303, sure.text
    assert live.kernel.mind.frame().get(identity_c.KNOWN(MOTHER)) == MUM
    assert "Tenues à part" not in drawn(client, fiche(ids["mum"], "identifiants"))


def test_her_panel_search_finds_someone_held_apart_and_someone_nameless(world):  # noqa: F811
    """Les groupes du panneau taisent qui est tenu à part ; la recherche le retrouve, dit tel. Un expéditeur que le
    téléphone ne nomme que par son numéro y paraît, nommé par sa fiche."""
    client, live, _ = world
    ids = seed(client, live)
    store = live.kernel.ports["contacts"]
    now = live.kernel.mind.frame().now
    nameless = "phone:0f1e2d3c4b5a:"
    client.portal.call(lambda: store.observe([
        Observation(PHONE_APP, "messages:0f1e2d3c4b5a", PHONE_SOURCE, ADRIEN, "06 11 22 33 44", 2, now - 9 * HOUR,
                    now - 8 * HOUR, thread="3c4d5e6f7a8b9c0d")]))
    append(client, live, [memory_c.BELIEVED.draft(text=Content.of("Le plombier passe mardi."), about=(nameless,),
                                                  told_by=(nameless, ADRIEN))], memory_c.OWNER, "souvenirs")
    _detach(client, ids, MOTHER)
    panel = re.search(r'<details class="action-pop same-pop".*?</details>',
                      drawn(client, fiche(ids["mum"]) + "?meme=1"), re.S).group(0)
    assert "ma mère" not in panel and "06 11 22 33 44" in panel
    found = re.search(r'<details class="action-pop same-pop".*?</details>',
                      drawn(client, fiche(ids["mum"]) + "?meme=1&meme_q=" + quote("mère")), re.S).group(0)
    assert "ma mère" in found and "tenue à part" in found


def test_one_rule_picks_the_person_a_sheet_shows(world):  # noqa: F811
    """La page, l'oubli et le renvoi choisissent la personne d'une fiche par la même règle (``shown_person``) : la
    fiche de Maman tient « Maman » d'adrien, qu'un opérateur a reliée à Léa — elle reste Maman, et cette clé est à
    part ; la fiche de Léa est la page de Léa."""
    client, live, _ = world
    ids = seed(client, live)
    append(client, live, [identity_c.NAME_BOUND.draft(name=TOLD_MUM, person=LEA, by="operator")], identity_c.OWNER,
           "liaisons")
    store, frame = live.kernel.ports["contacts"], live.kernel.mind.frame()
    ui = SimpleNamespace(kernel=live.kernel)
    ctx = SimpleNamespace(store=live.kernel.ports["store"])
    for name in ("mum", "mother", "lea"):
        sheet = store.sheet(ids[name])
        known = known_of(ui, sheet)
        _keys, root = shown_of(ctx, frame, sheet)
        assert known is not None and known.root == root, name
        assert set(held_keys(ctx, frame, sheet)) == set(known.mine), name
    assert known_of(ui, store.sheet(ids["mum"])).root == MUM
    assert known_of(ui, store.sheet(ids["mum"])).elsewhere == (TOLD_MUM,)
    assert elsewhere(ui, MOTHER, "") == fiche(ids["mum"]) and elsewhere(ui, TOLD_MUM, "") == fiche(ids["lea"])


def test_her_tiles_count_what_the_header_counts_and_her_promises_and_lies_have_cards(world):  # noqa: F811
    """Une croyance de son entourage et un mensonge sur Maman : ni l'en-tête ni ses tuiles ne les comptent (« dans
    sa mémoire » : ce qu'elle sait d'elle). Ses promesses et ce qu'elle a menti ont leur carte, après ses listes, sans
    changer ses chiffres."""
    client, live, _ = world
    ids = seed(client, live)
    append(client, live, [
        memory_c.BELIEVED.draft(text=Content.of("Maman est la sœur de Léa."), about=(MUM, LEA), told_by=(ADRIEN,),
                                relations=(memory_c.Relation(subject=MUM, other=LEA, kind="family", status="active"),)),
        memory_c.REMEMBERED.draft(text=Content.of("Elle lui a dit qu'adrien dormait déjà."), about=(MUM,),
                                  told_by=(ADRIEN,), heard_by=(ADRIEN,), lie=True),
        memory_c.PROMISE_NOTICED.draft(text=Content.of("Lui rappeler l'anniversaire d'adrien."), to=MUM),
    ], memory_c.OWNER, "souvenirs")
    page = drawn(client, fiche(ids["mum"]))
    assert '<span class="now-num">3</span>dans sa mémoire' in page
    tab = drawn(client, fiche(ids["mum"], "identifiants"))
    counted = [int(n) for n in re.findall(r'<span class="k">dans sa mémoire</span>(\d+)', tab)]
    assert sorted(counted) == [1, 1, 1], counted
    known = drawn(client, fiche(ids["mum"], "savoir"))
    counts = re.search(r'<ul class="person-counts">(.*?)</ul>', known, re.S).group(1)
    assert "1</span> souvenir" in counts and "1</span> croyance" in counts
    assert "Ses promesses" in known and "Lui rappeler l'anniversaire" in known
    assert "Ce qu'elle a menti" in known and "adrien dormait déjà" in known
    assert known.index("Les moments de sa vie") < known.index("Ses promesses") < known.index("Ce qu'elle a menti")


def test_each_teller_has_his_word(world):  # noqa: F811
    """Un élément montré par le téléphone d'adrien puis redit par Léa : « montré par adrien », « dit par Léa » —
    jamais « montré par » pour tous. De même sur la fiche de quelqu'un qui lui parle, où rien ne dit plus « confié
    par »."""
    client, live, _ = world
    ids = seed(client, live)
    append(client, live, [
        memory_c.REMEMBERED.draft(text=Content.of("Elle part en cure en mars."), about=(MUM,),
                                  told_by=(MUM, ADRIEN, LEA)),
        memory_c.REMEMBERED.draft(text=Content.of("Adrien a repeint sa cuisine."), about=(ADRIEN,),
                                  told_by=(MUM, ADRIEN)),
    ], memory_c.OWNER, "souvenirs")
    known = drawn(client, fiche(ids["mum"], "savoir"))
    entry = _text(known[known.index("Elle part en cure en mars."):].split("</li>", 1)[0])
    assert "montré par adrien" in entry and "dit par Léa" in entry and "montré par Léa" not in entry
    person = drawn(client, "/admin/fiche/person/user_1")
    mine = _text(person[person.index("Adrien a repeint sa cuisine."):].split("</li>", 1)[0])
    assert "montré par adrien" in mine and "confié par" not in person


def thread_of(client, live, handle: str) -> tuple[list[int], list[int]]:
    """Le fil avec cette personne : ses messages, puis les répliques d'elle (leurs numéros)."""
    t = transcript_c.thread_table()
    rows = client.portal.call(lambda: live.kernel.mind.store.query_mind(
        select(t.c.id, t.c.role).where(t.c.person == handle).order_by(t.c.id)))
    return [int(i) for i, role in rows if role == "user"], [int(i) for i, role in rows if role == "assistant"]


def own_view(text: str, about: str, born_of: str, sources, **more):
    """Son avis préliminaire sur ``about`` (ADR 0361) : né de ce qu'en dit ``born_of``, son secret, une confidence."""
    return memory_c.BELIEVED.draft(text=Content.of(text, level=3), about=(about,), told_by=(born_of,),
                                   heard_by=(born_of,), origin=memory_c.OWN_PRELIMINARY, knowledge_kind="opinion",
                                   secret=True, sensitivity=3, sources=tuple(sources), **more)


def card(page: str, title: str) -> str:
    """La carte de ce titre, telle qu'elle est dessinée."""
    start = page.index(f'aria-label="{title}"')
    return page[start:page.index("</section>", start)]


def test_what_she_thinks_of_her_has_its_card_and_leads_her_overview(world):  # noqa: F811
    """Ses avis sur Maman (ADR 0361) : « Ce qu'elle en pense », en tête de la colonne de droite de « Ce qu'elle en
    sait », compté à part (« 2 avis ») et jamais dans ce que chacun lui a dit ; chacun son degré (« préliminaire »),
    jamais « secret », de quoi il est né, « dit à » qui ou « pensé, jamais dit » (une de ses répliques parmi ses
    sources), sa sensibilité, sa réserve s'il l'a mal vécu, et la version qu'il a remplacée. Le dernier en tête de la vue d'ensemble, « son avis »,
    et compté dans sa mémoire. Avant, ses avis n'étaient nulle part sur sa fiche."""
    client, live, _ = world
    ids = seed(client, live)
    said, hers = thread_of(client, live, ADRIEN)
    assert said and hers
    first = append(client, live, [own_view("Maman a l'air sévère, d'après adrien.", TOLD_MUM, ADRIEN, said[:1])],
                   memory_c.OWNER, "avis")[0]
    append(client, live, [
        own_view("Je trouve Maman attachante : elle s'inquiète pour adrien le soir.", TOLD_MUM, ADRIEN,
                 (said[0], hers[0]), replaces=first),
        own_view("Maman veut tout régenter, d'après ce qu'en dit adrien.", MOTHER, ADRIEN, said[:1],
                 empathy=(("frustrated", 0.4),)),
    ], memory_c.OWNER, "avis")
    known = drawn(client, fiche(ids["mum"], "savoir"))
    counts = _text(re.search(r'<ul class="person-counts">(.*?)</ul>', known, re.S).group(1))
    assert "1 croyance 2 avis 1 moment de sa vie" in counts, counts
    assert "1 dit par adrien" in counts and "dits par adrien" not in counts  # son avis n'est pas ce qu'on lui a dit
    # la colonne de droite : ses avis d'abord, puis ce qu'elle croit
    assert known.index("Ses souvenirs") < known.index("Ce qu'elle en pense") < known.index("Ce qu'elle croit")
    views = card(known, "Ce qu'elle en pense")
    assert "régenter" in views and "attachante" in views and "régenter" not in card(known, "Ce qu'elle croit")
    assert views.count('<span class="now-tag far">préliminaire</span>') == 2 and "secret" not in views
    entries = [_text(li) for li in re.findall(r"<li>(.*?)</li>", views, re.S)]
    fond = next(e for e in entries if "attachante" in e)
    assert "né de ce qu'en dit adrien" in fond and "dit à adrien" in fond and "jamais dit" not in fond
    assert "sensibilité confidence" in fond and "Voir l'origine" in fond
    assert "Avant : « Maman a l'air sévère, d'après adrien. » — préliminaire, revu" in fond
    bossy = next(e for e in entries if "régenter" in e)
    assert "pensé, jamais dit" in bossy and "dit à" not in bossy and "Avant" not in bossy
    # l'avis qui l'agace la laisserait un peu sur la réserve si Maman lui écrivait (à l'essai) ; l'autre, non
    assert "Un peu réservée : si Maman lui écrit" in bossy and "réservée" not in fond
    assert "jamais à Maman" in views  # sa règle, en une phrase sous la carte
    # la vue d'ensemble : le dernier en tête de ce qu'elle sait, « son avis » ; il compte dans sa mémoire
    page = drawn(client, fiche(ids["mum"]))
    memory = page[page.index('id="c-memory"'):]
    memory = memory[:memory.index("</section>")]
    head = _text(re.findall(r"<li>(.*?)</li>", memory, re.S)[0])
    assert head.startswith("son avis préliminaire") and "régenter" in head, head
    assert "attachante" not in memory  # un seul avis en tête, le dernier
    assert '<span class="now-num">5</span>dans sa mémoire' in page and "Les 5 →" in page


def _text(page: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page))).strip()
