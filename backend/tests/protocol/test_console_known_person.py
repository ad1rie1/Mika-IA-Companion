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
from urllib.parse import parse_qs, quote, urlsplit

from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.kernel.clock import DAY
from mika.kernel.events import Content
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
    assert 'name="meme_q"' in panel
    assert " checked" not in panel  # aucun nom presque le même : rien n'est choisi d'avance
    form = form_of(page, "identity.reunir")
    assert form["_sujet"] == [MUM] and form["_champs"] == ["person"]
    data = {**form, "person": [LEA]}
    first = html.unescape(client.post("/admin/action/identity.reunir", data=data, follow_redirects=False).text)
    assert "« Maman » et Lea seront une seule personne pour elle" in first and "Je confirme" in first
    assert "« Détacher », dans « Ce qui l'identifie » de sa fiche, les sépare" in first
    assert LEA not in live.kernel.mind.frame().state("identity").names  # rien sans confirmer
    sure = client.post("/admin/action/identity.reunir",
                       data={**data, "_champs": ["person", "confirmed"], "confirmed": ["on"]}, follow_redirects=False)
    assert sure.status_code == 303, sure.text
    assert live.kernel.mind.frame().get(identity_c.KNOWN(MUM)) in (LEA, MUM)
    assert set(live.kernel.mind.frame().get(identity_c.KEYS(LEA)) or ()) | \
        set(live.kernel.mind.frame().get(identity_c.KEYS(MUM)) or ()) >= {MUM, LEA}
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
