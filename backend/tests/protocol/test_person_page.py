"""La vue d'ensemble d'une personne (``app/handmade/person/``), à travers le vrai serveur : le premier onglet de sa fiche,
ouvert par défaut, qui croise ce qu'elle vit avec elle — son ressenti, leur histoire, ce qu'elle sait, leurs derniers
mots — ; l'en-tête, les actions et les onglets de la fiche restent ; une lecture qui échoue tait sa carte, jamais la
fiche."""

from __future__ import annotations

import html
import re

from sqlalchemy import func, select

from mika.app.handmade import person
from mika.app.handmade.person import knowledge
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import others as others_c
from mika.contracts import social as social_c
from mika.contracts import transcript as transcript_c
from mika.kernel.clock import DAY
from mika.kernel.events import Content, Origin
from tests.fixtures.console_html import ConsoleHTML
from tests.protocol.test_moi_mail import post as moi_post
from tests.protocol.test_moi_mcp import SERVICE
from tests.protocol.test_now_page import THOUGHT, chat, think
from tests.protocol.test_web import bootstrap, world  # noqa: F401 — fixture partagée

PAGE = "/admin/fiche/person/user_1"
MOMENT = "Son concert de guitare, jeudi soir"
SOUVENIR = "Il a calé l'intro du concert après trois répétitions"


def note(client, live) -> None:
    async def go():
        now = live.kernel.mind.clock.now()
        await live.kernel.mind.append([
            memory_c.EVENT_NOTED.draft(text=Content.of(MOMENT), when=now + 2 * DAY, about=("user_1",),
                                       told_by=("user_1",), importance=0.8),
            # un souvenir n'a pas d'origine (seuls ceux nés d'un mensonge en ont une) : il se montre quand même
            memory_c.REMEMBERED.draft(text=Content.of(SOUVENIR), about=("user_1",), told_by=("user_1",), secret=True)],
            emitter="memory", origin=Origin.GENESIS, correlation="test-une-personne")
    client.portal.call(go)


def test_only_an_operator_sees_a_person(world):  # noqa: F811
    client, live, _ = world
    page = client.get(PAGE, follow_redirects=False)
    assert page.status_code == 303 and page.headers["location"].endswith("/admin/connexion")
    assert client.get(f"{person.FRAGMENT}/user_1").status_code == 401
    assert client.get(f"{person.BASE}/user_1", follow_redirects=False).headers["location"].endswith("/connexion")
    async def guest():
        account = await live.accounts.create("bea", "un-autre-mot-de-passe", operator=False)
        return await live.accounts.open_session(account)
    client.cookies.set("sessionid", client.portal.call(guest))
    assert client.get(PAGE, follow_redirects=False).status_code == 303


def test_the_page_crosses_what_she_lives_with_a_person(world):  # noqa: F811
    client, live, _ = world
    bootstrap(client)
    chat(client, "salut ! je reviens d'un concert")
    think(client, live)
    note(client, live)
    page = client.get(PAGE)
    assert page.status_code == 200
    assert "script-src 'self'" in page.headers["content-security-policy"]
    ConsoleHTML(page.text).check()
    text = html.unescape(page.text)
    assert "<h1>adrien</h1>" in text
    # la vue d'ensemble est le premier onglet, ouvert ; les onglets des facultés suivent, l'en-tête et ses actions
    # restent (la proximité, l'oubli)
    tabs = re.findall(r'<a class="tab( on)?" href="([^"]+)"[^>]*>([^<]+)<', text)
    assert tabs[0] == (" on", PAGE, "Vue d'ensemble") and ("", f"{PAGE}?onglet=echanges", "Échanges") in tabs
    # ce qu'elle résume est rangé au bout de la barre, « Le détail »
    assert not any("onglet=lien" in href for _, href, _ in tabs)
    more = re.search(r'<details class="tabs-more">.*?</details>', text, re.S).group()
    assert all(f"onglet={tab}" in more for tab in ("synthese", "lien", "devine", "affect", "pensees_personne"))
    assert "Fixer la proximité" in text and "Retape « adrien » pour confirmer" in text
    # l'en-tête est dessiné : son nom, ce qu'elle est pour elle, par où elles se parlent, ce qu'elle ferait envers
    # elle — plus les clés et les certitudes en vrac
    assert 'class="person-head' in text and 'class="person-avatar"' in text
    assert "1 moyen de communication · web, vérifiée" in text and "Que ferait-elle envers adrien maintenant ?" in text
    assert "canal principal" not in text and "vue pour la première fois" not in text
    assert re.search(r'<a class="nav-item on nav-head" href="/admin/personnes"', text)
    assert " style=" not in text and not re.search(r"<script(?![^>]*\bsrc=)", text)
    assert "/static/handmade/person.css" in text
    assert f'data-now-live="{person.FRAGMENT}/user_1"' in text
    # qui elle est pour elle : sa propriétaire, ce qu'elle ressent envers elle
    assert '<span class="now-tag owner">propriétaire</span>' in text and "Ce qu'elle ressent envers adrien" in text
    # leur histoire : aujourd'hui, ils ont échangé (la case du jour est pleine)
    assert re.search(r'<rect class="cal l1[^"]* today"', text)
    # ce qu'elle sait : le moment de sa vie qui vient ; ce qui reste en suspens : la pensée qu'elle a pour lui
    assert MOMENT in text and THOUGHT in text
    assert SOUVENIR in text and '<span class="danger">secret</span>' in text
    # « de », « que » s'élident devant son nom
    assert "Ce qu'elle sait d'adrien" in text
    # leurs derniers mots, dans l'ordre, et le pourquoi de sa réponse
    assert text.index("salut ! je reviens d'un concert") < text.index('href="/admin/parole/')
    assert "Impossible de lire" not in text


def test_the_other_tabs_stay_as_they_were(world):  # noqa: F811
    client, _, _ = world
    bootstrap(client)
    tab = client.get(f"{PAGE}?onglet=synthese")
    assert tab.status_code == 200
    ConsoleHTML(tab.text).check()
    # un onglet replié s'ouvre toujours ; le menu « Le détail » dit lequel
    assert '<summary class="tab on">Le détail · Synthèse' in html.unescape(tab.text)
    # l'en-tête dessiné reste sur chaque onglet ; la vue d'ensemble, non
    assert 'class="person-head' in tab.text and "now-hero" not in tab.text
    # l'adresse courte d'une personne mène à sa fiche
    short = client.get(f"{person.BASE}/user_1", follow_redirects=False)
    assert short.status_code == 303 and short.headers["location"] == PAGE


def test_an_unknown_address_has_no_overview(world):  # noqa: F811
    client, _, _ = world
    bootstrap(client)
    assert client.get(f"{person.FRAGMENT}/personne-inconnue").status_code == 404


def test_the_fragment_is_the_body_alone(world):  # noqa: F811
    client, live, _ = world
    bootstrap(client)
    think(client, live)
    fragment = client.get(f"{person.FRAGMENT}/user_1")
    assert fragment.status_code == 200
    assert "<html" not in fragment.text and "<h1" not in fragment.text
    assert "data-now-stamp" in fragment.text and THOUGHT in html.unescape(fragment.text)


def test_a_failing_reading_silences_its_card_not_the_page(world, monkeypatch):  # noqa: F811
    client, _, _ = world
    bootstrap(client)

    def broken(look, who):
        raise RuntimeError("lecture cassée")

    monkeypatch.setattr(person, "PARTS", tuple((k, broken if k == "knows" else fn) for k, fn in person.PARTS))
    page = client.get(PAGE)
    assert page.status_code == 200
    ConsoleHTML(page.text).check()
    assert "Impossible de lire sa mémoire" in html.unescape(page.text)
    assert page.text.count("Impossible de lire") == 1


def test_a_failing_overview_falls_back_on_the_tabs(world, monkeypatch):  # noqa: F811
    client, _, _ = world
    bootstrap(client)

    def broken(self, ui, key):
        raise RuntimeError("vue cassée")

    monkeypatch.setattr(person.PersonOverview, "render", broken)
    page = client.get(PAGE)
    assert page.status_code == 200
    ConsoleHTML(page.text).check()
    assert '<summary class="tab on">Le détail · Synthèse' in html.unescape(page.text)


def test_the_head_leads_to_her_account_and_her_rights(world):  # noqa: F811
    """Un de ses moyens de communication est un compte : l'en-tête mène à sa page et à ses droits exacts, par son chat
    web en privé (C3-05) — sa propriétaire s'y lit « toi »."""
    client, _, _ = world
    bootstrap(client)
    text = html.unescape(client.get(PAGE).text)
    links = text.split('class="person-head-links"', 1)[1].split("</p>", 1)[0]
    assert re.search(r'href="/admin/reglages/comptes\?compte=\d+">Modifier le compte</a>'
                     r'<span aria-hidden="true">·</span>'
                     r'<a href="/admin/reglages/droits\?qui=toi&canal=web%3Aprive">Ses droits</a>', links)


def tab_counts(text: str) -> dict[str, int]:
    """Le compte que chaque onglet de la barre dit, par son nom (``onglet=…``)."""
    return {tab: int(n) for tab, n in re.findall(
        rf'<a class="tab(?: on)?" href="{re.escape(PAGE)}\?onglet=([a-z_]+)"[^>]*>[^<]+<span class="tab-n now-num">(\d+)</span>',
        text)}


def test_each_tab_says_its_count(world):  # noqa: F811
    """La vue d'un objet dit le compte de ses onglets (C3-16) : ses moyens de communication, ses messages, ce qu'elle
    sait d'elle — le compte que l'onglet montre, un souvenir démenti compris (il y reste, « démenti ») ; la bande de
    chiffres de sa Mémoire s'accorde au nombre (C3-17)."""
    client, live, _ = world
    bootstrap(client)
    chat(client)
    note(client, live)
    store, t, v = live.kernel.ports["store"], transcript_c.thread_table(), memory_c.LEDGER

    async def retract():  # le dernier souvenir noté, celui de ``note`` (sur le fil du serveur, qui tient la base)
        item = store.query_mind(select(v.c.id).where(v.c.kind == memory_c.EPISODE_MEMORY).order_by(v.c.id.desc()))[0][0]
        await live.kernel.mind.append([memory_c.RETRACTED.draft(item=item)], emitter="memory", origin=Origin.GENESIS,
                                      correlation="test-un-dementi")

    async def count():
        return store.query_mind(select(func.count()).select_from(t).where(t.c.person == "user_1"))[0][0]
    client.portal.call(retract)
    counts = tab_counts(html.unescape(client.get(PAGE).text))
    assert counts["adresses"] == 1
    messages = client.portal.call(count)
    assert messages >= 2 and counts["echanges"] == messages
    memory = html.unescape(client.get(f"{PAGE}?onglet=memoire").text)
    said = dict((label, int(n)) for n, label in re.findall(r'<span class="now-num">(\d+)</span> ([^<]+)</li>', memory))
    assert said["moment de sa vie"] == 1 and "moments de sa vie" not in said
    kinds = [n for label, n in said.items() if label.startswith(("souvenir", "croyance", "promesse", "moment"))]
    assert len(kinds) == 4 and counts["memoire"] == sum(kinds) >= 2
    # un onglet replié sous « Le détail » n'en dit pas ; Fichiers non plus (deux facultés, deux tables)
    assert "fichiers" not in counts and not {"synthese", "lien", "devine", "affect"} & set(counts)


def test_her_accounts_tab_counts_its_panes_and_cites_no_adr(world):  # noqa: F811
    """Comptes : son compte dans la barre est celui de ses sous-onglets (son compte Teams, le service qu'elle a
    branché) ; ses phrases élident « que » devant son nom et ne citent aucun numéro d'ADR (C3-19)."""
    client, _, _ = world
    bootstrap(client)
    assert moi_post(client, "/mcp/plug", SERVICE).status_code == 200
    tab = html.unescape(client.get(f"{PAGE}?onglet=boites").text)
    panes = [int(n) for n in re.findall(r'<span class="hm-count">(\d+)</span>', tab)]
    assert sum(panes) >= 2 and tab_counts(tab)["boites"] == sum(panes)
    assert "Ce qu'adrien a branché depuis son espace" in tab and "Les services d'adrien" in tab
    assert "(ADR" not in tab


def test_exchanges_are_a_conversation(world):  # noqa: F811
    """Échanges, dessiné : la conversation dans l'ordre, sa réponse à droite avec son pourquoi, le message reçu à
    gauche avec ce qu'il est devenu — les données de la faculté du fil, une autre forme."""
    client, _, _ = world
    bootstrap(client)
    chat(client, "salut ! je reviens d'un concert")
    tab = client.get(f"{PAGE}?onglet=echanges")
    assert tab.status_code == 200
    ConsoleHTML(tab.text).check()
    text = html.unescape(tab.text)
    assert 'class="tab on" href="/admin/fiche/person/user_1?onglet=echanges"' in text
    assert 'class="now-card person-chat"' in text and 'class="person-day"' in text
    theirs = text.index('<li class="theirs')
    mine = text.index('<li class="mine')
    assert mine < theirs  # les plus récents en premier (ADR 0181) : sa réponse, puis son message
    assert "salut ! je reviens d'un concert" in text[theirs:] and "répondue → n°" in text[theirs:]
    assert re.search(r'href="/admin/parole/\d+">pourquoi \?</a>', text[mine:theirs])
    # rien de la table d'origine : la même donnée, une autre forme
    assert '<table class="tbl">' not in text


def test_memory_is_four_cards(world):  # noqa: F811
    """Mémoire, dessinée : les moments de sa vie, ses promesses, ce qu'elle croit, ses souvenirs — chaque élément avec
    ce qu'il est (un secret) et son détail ; la recherche de la faculté reste."""
    client, live, _ = world
    bootstrap(client)
    note(client, live)
    tab = client.get(f"{PAGE}?onglet=memoire")
    assert tab.status_code == 200
    ConsoleHTML(tab.text).check()
    text = html.unescape(tab.text)
    for kind in ("moments", "promesses", "croyances", "souvenirs"):
        assert f"person-list kind-{kind}" in text, kind
    moments, souvenirs = text.index("kind-moments"), text.index("kind-souvenirs")
    assert MOMENT in text[moments:souvenirs] and SOUVENIR in text[souvenirs:]
    assert '<span class="now-tag danger">secret</span>' in text[souvenirs:] and "Le détail" in text[souvenirs:]
    assert 'name="q"' in text and '<table class="tbl">' not in text
    nothing = html.unescape(client.get(f"{PAGE}?onglet=memoire&q=rien-de-tel").text)
    assert "aucun résultat pour cette recherche" in nothing and SOUVENIR not in nothing


def test_the_origin_of_a_belief_stays_a_fact_in_words(world):  # noqa: F811
    """L'origine d'une croyance est une étiquette dans la vue de la mémoire (sa clé, que lit l'onglet Mémoire de la
    console) ; sur la fiche, elle reste un fait en mots, comme ses voisins — pas une pastille sans ton."""
    client, live, _ = world
    bootstrap(client)

    async def go():
        await live.kernel.mind.append([memory_c.BELIEVED.draft(
            text=Content.of("Il préfère le café serré."), about=("user_1",), origin=memory_c.TOLD, source="user_1",
            confidence=0.8)], emitter="memory", origin=Origin.GENESIS, correlation="test-une-croyance")
    client.portal.call(go)
    text = html.unescape(client.get(f"{PAGE}?onglet=memoire").text)
    beliefs = text[text.index("kind-croyances"):text.index("kind-souvenirs")]
    assert "Il préfère le café serré." in beliefs
    fact = re.search(r'<span class="k">origine</span> (.*?)</span>', beliefs)
    assert fact is not None and fact.group(1).startswith("on le lui a dit (")
    assert 'class="badge' not in fact.group(1)


def test_every_list_tab_is_drawn(world):  # noqa: F811
    """Adresses, Fichiers, Buts, Projets : des cartes, plus de tableau — les données de leur faculté, vides comprises
    (leur phrase d'absence)."""
    client, live, _ = world
    bootstrap(client)
    chat(client)
    for tab, expected in (("adresses", "Ses moyens de communication"), ("fichiers", "elle ne lui a encore envoyé aucun fichier"),
                          ("buts", "rien d'entrepris pour cette personne ni à son sujet"),
                          ("projets", "aucun projet pour cette personne ni à son sujet")):
        page = client.get(f"{PAGE}?onglet={tab}")
        assert page.status_code == 200, tab
        ConsoleHTML(page.text).check()
        text = html.unescape(page.text)
        assert 'class="now-page person-tab"' in text and '<table class="tbl">' not in text, tab
        assert expected in text, tab
    # ce qui l'identifie (ADR 0298) : une tuile par moyen de communication, sa sorte, sa valeur vers sa fiche
    addresses = html.unescape(client.get(f"{PAGE}?onglet=adresses").text)
    assert re.search(r'<p class="id-value"><a href="/admin/fiche/handle/user_1">', addresses)
    assert "Identifiant de compte" in addresses and "lui parle" in addresses


def test_files_tab_carries_what_she_received_and_what_she_sent(world):  # noqa: F811
    """Fichiers réunit les pièces reçues (``attachments``) et les fichiers envoyés (``shares``), en deux sous-onglets,
    les reçues d'abord (ADR 0179) : « Pièces reçues » quitte la barre, son adresse mène à Fichiers, ouvert sur elles ;
    chaque liste a sa propre pagination."""
    client, live, _ = world
    bootstrap(client)
    chat(client)
    page = client.get(f"{PAGE}?onglet=fichiers")
    assert page.status_code == 200
    ConsoleHTML(page.text).check()
    text = html.unescape(page.text)
    assert "onglet=pieces" not in text and '<table class="tbl">' not in text
    assert 'class="hm-subtabs" data-subtabs' in text
    received, sent = text.index('<section id="pieces"'), text.index('<section id="fichiers"')
    assert received < sent and "elle ne lui a encore rien envoyé" in text[received:sent] and "Sa place" in text[received:sent]
    assert "elle ne lui a encore envoyé aucun fichier" in text[sent:]
    old = client.get(f"{PAGE}?onglet=pieces&page_recues=2", follow_redirects=False)
    assert old.status_code == 303
    assert old.headers["location"] == f"{PAGE}?onglet=fichiers&page_recues=2#pieces"


def test_folded_tabs_are_drawn_and_keep_their_forms(world):  # noqa: F811
    """Le détail (Synthèse, Lien, Ce qu'elle devine, Affect, Pensées) : bloc par bloc dans le vocabulaire des pages
    dessinées ; « Fixer la proximité » est dans la barre de titre seule, avec son jeton — plus en bas de Lien
    (C3-07)."""
    client, live, _ = world
    bootstrap(client)
    chat(client)
    think(client, live)
    for tab in ("synthese", "lien", "devine", "affect", "pensees_personne"):
        page = client.get(f"{PAGE}?onglet={tab}")
        assert page.status_code == 200, tab
        ConsoleHTML(page.text).check()
        assert 'class="now-page person-tab"' in page.text, tab
    link = client.get(f"{PAGE}?onglet=lien").text
    assert 'name="csrf"' in link and "social.proximite" in link
    assert link.rindex("social.proximite") < link.index('class="now-page person-tab"')
    assert THOUGHT in html.unescape(client.get(f"{PAGE}?onglet=pensees_personne").text)


def test_the_head_counts_the_messages_addressed_to_her(world):  # noqa: F811
    """L'en-tête dit ce que compte la faculté sociale, les messages qui lui étaient adressés — Échanges compte tous
    ceux qui sont arrivés, « reçus » : deux nombres, jamais sous le même mot (C3-10)."""
    client, _, _ = world
    bootstrap(client)
    chat(client)
    facts = re.search(r'<p class="person-head-facts">(.*?)</p>', html.unescape(client.get(PAGE).text), re.S).group(1)
    assert "1 message adressé à elle" in facts and "reçu" not in facts


def test_one_message_read_and_one_day_of_contact_are_said_in_the_singular(world):  # noqa: F811
    """Ce qu'elle devine (les messages lus) et ce qu'elle ressent (les jours de contact de l'ancre) : chaque compte
    s'accorde à son nombre (C2-09)."""
    client, live, _ = world
    bootstrap(client)
    chat(client)

    async def read():
        await live.kernel.mind.append([others_c.READ.draft(person="user_1", handle="user_1", message=1, valence=0.3,
                                                          arousal=0.4)],
                                      emitter="others", origin=Origin.GENESIS, correlation="test-une-personne")
    client.portal.call(read)
    guessed = html.unescape(client.get(f"{PAGE}?onglet=devine").text)
    assert "1 message lu" in guessed and "message(s)" not in guessed
    felt = html.unescape(client.get(f"{PAGE}?onglet=affect").text)
    assert "1 jour de contact" in felt and "jour(s)" not in felt


def entourage(client) -> list[dict]:
    """Les entrées de la carte « L'entourage » : qui chacune relie à la personne (nom en minuscules → sortes), sa
    phrase, son pied (qui l'a dite, sa sensibilité, quand) et l'adresse de la croyance."""
    text = html.unescape(client.get(PAGE).text)
    found = re.search(r'<ul class="person-entries dense person-circle">(.*?)</ul>', text, re.S)
    entries = []
    for li in re.findall(r"<li>(.*?)</li>", found.group(1), re.S) if found else ():
        people = {name.strip().lower(): re.findall(r'<span class="now-tag">([^<]+)</span>', rest)
                  for name, rest in re.findall(r'<span class="person-circle-one">.*?<b>([^<]+)</b>(.*?)</span>(?=<span '
                                               r'class="person-circle-one">|</p>)', li, re.S)}
        entries.append({"people": people,
                        "text": re.search(r'<div class="person-entry-text">(.*?)</div>', li, re.S).group(1).strip(),
                        "foot": re.sub(r"<[^>]+>", "", re.search(r'<p class="person-entry-facts">(.*?)</p>', li,
                                                                 re.S).group(1)),
                        "href": re.search(r'<a href="([^"]+)">La croyance', li).group(1)})
    return entries


def in_her_circle(client) -> set[str]:
    return {name for e in entourage(client) for name in e["people"]}


def test_her_circle_follows_the_registry_and_reads_a_tie_both_ways(world):  # noqa: F811
    """L'entourage d'une personne (ADR 0357) : un lien qu'on a raconté d'elle sous un nom qu'on lui a relié compte,
    et un lien dont elle est l'autre bout aussi. Avant, la carte ne lisait que les liens rangés sous sa clé exacte,
    dont elle était le sujet : « Léa, l'amie d'Adrien », dit par Léa, n'était dans l'entourage de personne."""
    client, live, _ = world
    bootstrap(client)
    told, hugo, lea, karim, clara = (f"name:salon:{n}" for n in ("adri", "hugo", "lea", "karim", "clara"))

    def tie(text, subject, other, kind, told_by):
        return memory_c.BELIEVED.draft(text=Content.of(text), about=(subject, other), told_by=(told_by,),
                                       relations=(memory_c.Relation(subject=subject, other=other, kind=kind,
                                                                    status="active"),))

    async def go():
        await live.kernel.mind.append([identity_c.NAME_BOUND.draft(name=told, person="user_1")], emitter="identity",
                                      origin=Origin.GENESIS, correlation="test-entourage")
        await live.kernel.mind.append([
            tie("Adrien a un fils, Hugo.", "user_1", hugo, "family", "user_1"),
            tie("Léa est une amie d'Adrien.", lea, "user_1", "friend", lea),
            tie("Adri travaille avec Karim.", told, karim, "colleague", lea),
            tie("Clara est la mère d'Hugo.", clara, hugo, "family", "user_1"),
            tie("Adri, c'est Adrien.", told, "user_1", "acquaintance", lea)],
            emitter="memory", origin=Origin.GENESIS, correlation="test-entourage")
    client.portal.call(go)
    entries = entourage(client)
    # un nom raconté se dit tel qu'un élément de sa mémoire l'écrit (« Léa »), jamais par sa forme repliée (ADR 0359)
    assert {e["text"]: e["people"] for e in entries} == {
        "Adrien a un fils, Hugo.": {"hugo": ["famille"]}, "Léa est une amie d'Adrien.": {"léa": ["amitié"]},
        "Adri travaille avec Karim.": {"karim": ["travail"]}}, entries


def said(text, by, *ties, **more):
    """Une croyance dite par ``by``, et les liens qu'elle dit : ``(sujet, autre, sorte, état)``."""
    return memory_c.BELIEVED.draft(
        text=Content.of(text), about=tuple(dict.fromkeys(k for tie in ties for k in tie[:2])), told_by=(by,),
        relations=tuple(memory_c.Relation(subject=subject, other=other, kind=kind, status=status)
                        for subject, other, kind, status in ties), **more)


def test_her_circle_is_one_entry_per_belief_that_says_a_tie(world):  # noqa: F811
    """L'entourage se montre par la croyance qui dit le lien (ADR 0358), pas par personne : une phrase qui relie deux
    personnes à elle fait une entrée, les deux en tête ; quelqu'un que trois phrases relient à elle paraît trois fois,
    chaque fois sous ses mots ; famille et couple d'abord, puis la plus récente ; chaque entrée dit qui l'a dite, ce
    qu'elle a de secret, et mène à la croyance."""
    client, live, _ = world
    bootstrap(client)
    hugo, lea, karim = (f"name:salon:{n}" for n in ("hugo", "lea", "karim"))
    asso, son = "Adrien connaît Karim et Léa par l'asso de jeux.", "Adrien a un fils, Hugo."
    ex, draws = "Léa et Adrien ont été ensemble deux ans.", "Léa dessine le jeu d'Adrien."
    tea = "Adrien préfère le thé au café."  # une croyance qui ne dit aucun lien

    async def go():
        for belief in (
                said(asso, "user_1", ("user_1", karim, "acquaintance", "active"),
                     ("user_1", lea, "acquaintance", "active")),
                said(son, "user_1", ("user_1", hugo, "family", "active")),
                said(ex, lea, (lea, "user_1", "partner", "ended")),
                said(draws, "user_1", (lea, "user_1", "colleague", "active"), secret=True),
                memory_c.BELIEVED.draft(text=Content.of(tea), about=("user_1",), told_by=("user_1",))):
            await live.kernel.mind.append([belief], emitter="memory", origin=Origin.GENESIS,
                                          correlation="test-entourage")
    client.portal.call(go)
    entries = entourage(client)
    assert [e["text"] for e in entries] == [ex, son, draws, asso], "famille et couple d'abord, puis la plus récente"
    assert [e["people"] for e in entries] == [
        {"léa": ["en couple (fini)"]}, {"hugo": ["famille"]}, {"léa": ["travail · secret"]},
        {"karim": ["connaissance"], "léa": ["connaissance"]}]
    feet = {e["text"]: e["foot"].lower() for e in entries}
    assert all("dit par" in foot and "quand" in foot for foot in feet.values()), feet
    assert "léa" in feet[ex] and "secret" in feet[draws] and "secret" not in feet[son]
    assert len({e["href"] for e in entries}) == 4
    assert all(re.fullmatch(r"/admin/evenement/\d+", e["href"]) for e in entries), entries
    assert draws in html.unescape(client.get(entries[2]["href"]).text), "le lien mène à la croyance"
    page = html.unescape(client.get(PAGE).text)
    card = page[page.index('aria-labelledby="person-circle-title"'):page.index('aria-labelledby="person-thread-title"')]
    assert '<span class="person-count now-num">4</span>' in card and "et 1 autre" not in card
    # une phrase, un seul endroit : ce qui dit un lien ne se répète pas dans « Ce qu'elle croit », le reste y demeure
    above = page[:page.index('aria-labelledby="person-circle-title"')]
    assert tea in above and tea not in card and not any(text in above for text in (asso, son, ex, draws))
    # la carte quitte la colonne de droite : en pleine largeur, entre les deux colonnes et leurs derniers mots
    assert page.index('id="person-pending-title"') < page.index('id="person-circle-title"') \
        < page.index('id="person-thread-title"')


def test_her_circle_shows_twelve_entries_and_counts_the_rest(world):  # noqa: F811
    """Douze entrées au plus, et le compte du reste (ADR 0358) : la carte tient dans un écran."""
    client, live, _ = world
    bootstrap(client)

    async def go():
        await live.kernel.mind.append(
            [said(f"Adrien joue avec Ami{i} le jeudi.", "user_1", ("user_1", f"name:salon:ami{i}", "friend", "active"))
             for i in range(14)], emitter="memory", origin=Origin.GENESIS, correlation="test-entourage")
    client.portal.call(go)
    assert len(entourage(client)) == knowledge.CIRCLE_SHOWN == 12
    page = html.unescape(client.get(PAGE).text)
    card = page[page.index('aria-labelledby="person-circle-title"'):page.index('aria-labelledby="person-thread-title"')]
    assert '<span class="person-count now-num">14</span>' in card and "et 2 autres" in card


def test_her_circle_names_everyone_who_said_the_belief(world):  # noqa: F811
    """Le graphe range une ligne par témoin : quand quelqu'un redit la croyance en y ajoutant son lien, l'entrée le
    montre sous tous ceux qui l'ont dite. Avant, le lien du second témoin se lisait « dit par » le premier seul."""
    client, live, _ = world
    bootstrap(client)
    hugo, clara = "name:salon:hugo", "name:salon:clara"
    t = social_c.relations_table()

    async def learn():
        await live.kernel.mind.append([said("Adrien a un fils, Hugo.", "user_1", ("user_1", hugo, "family", "active"))],
                                      emitter="memory", origin=Origin.GENESIS, correlation="test-entourage")

    async def retell(item: int):
        await live.kernel.mind.append([memory_c.ATTESTED.draft(
            item=item, told_by=("user_2",), about=("user_1", clara),
            relations=(memory_c.Relation(subject="user_1", other=clara, kind="partner", status="ended"),))],
            emitter="memory", origin=Origin.GENESIS, correlation="test-entourage")

    client.portal.call(learn)
    (entry,) = entourage(client)
    assert entry["people"] == {"hugo": ["famille"]} and "user_2" not in entry["foot"]
    ((item,),) = live.kernel.mind.store.query_mind(select(t.c.item).where(t.c.other == hugo))
    client.portal.call(retell, int(item))
    (entry,) = entourage(client)
    assert entry["people"] == {"hugo": ["famille"], "clara": ["en couple (fini)"]}
    assert "dit par" in entry["foot"] and "user_2" in entry["foot"], entry["foot"]
    assert "pour elle" not in entry["foot"] and "pas encore de lien" not in html.unescape(client.get(PAGE).text).split(
        'aria-labelledby="person-circle-title"')[1].split('aria-labelledby="person-thread-title"')[0]


def test_her_circle_says_a_phone_showed_it_never_that_the_sender_said_it(world):  # noqa: F811
    """Une croyance qu'un téléphone lui a montrée (une clé du téléphone dans ``told_by``) se dit « montré par » la
    personne du téléphone, jamais « dit par » l'expéditeur (ADR 0120, 0359) ; un expéditeur que le téléphone ne nomme
    que par son numéro ne paraît pas sous sa clé brute."""
    client, live, _ = world
    bootstrap(client)
    mum, nameless = "phone:a1b2c3d4e5f6:Maman", "phone:5f4303dc856e:"
    shown = "Adrien appelle sa mère tous les dimanches."

    async def go():
        await live.kernel.mind.append([memory_c.BELIEVED.draft(
            text=Content.of(shown), about=("user_1", mum), told_by=(mum, "user_1"),
            relations=(memory_c.Relation(subject="user_1", other=mum, kind="family", status="active"),)),
            memory_c.BELIEVED.draft(
            text=Content.of("Adrien prête sa voiture à un voisin."), about=("user_1", nameless),
            told_by=(nameless, "user_1"),
            relations=(memory_c.Relation(subject="user_1", other=nameless, kind="acquaintance", status="active"),))],
            emitter="memory", origin=Origin.GENESIS, correlation="test-entourage")
    client.portal.call(go)
    entries = {e["text"]: e for e in entourage(client)}
    foot = entries[shown]["foot"].lower()
    assert entries[shown]["people"] == {"maman": ["famille"]}
    assert "montré par" in foot and "dit par" not in foot and "maman" not in foot, foot
    assert all("montré par" in e["foot"] for e in entries.values())
    assert nameless not in html.unescape(client.get(PAGE).text)


def test_her_circle_drops_a_tie_whose_belief_was_denied(world):  # noqa: F811
    """L'entourage se lit dans le graphe durable, tant que sa mémoire tient la croyance d'où vient le lien (ADR
    0357) : l'opératrice dément « Adrien travaille avec Karim », Karim quitte l'entourage ; Hugo y reste."""
    client, live, _ = world
    bootstrap(client)
    hugo, karim = "name:salon:hugo", "name:salon:karim"

    def tie(text, other, kind):
        return memory_c.BELIEVED.draft(text=Content.of(text), about=("user_1", other), told_by=("user_1",),
                                       relations=(memory_c.Relation(subject="user_1", other=other, kind=kind,
                                                                    status="active"),))

    async def learn():
        await live.kernel.mind.append([tie("Adrien a un fils, Hugo.", hugo, "family"),
                                       tie("Adrien travaille avec Karim.", karim, "colleague")],
                                      emitter="memory", origin=Origin.GENESIS, correlation="test-entourage")

    async def deny():
        (item,) = live.kernel.mind.store.query_mind(
            select(social_c.relations_table().c.item).where(social_c.relations_table().c.other == karim))[0]
        await live.kernel.mind.append([memory_c.RETRACTED.draft(item=int(item))], emitter="memory",
                                      origin=Origin.GENESIS, correlation="test-entourage")

    client.portal.call(learn)
    assert in_her_circle(client) == {"hugo", "karim"}
    client.portal.call(deny)
    assert in_her_circle(client) == {"hugo"}


def test_her_circle_leaves_out_a_tie_whose_belief_is_no_longer_held(world):  # noqa: F811
    """Le graphe peut garder un lien dont sa mémoire ne tient plus la croyance : « Adrien travaille avec Karim » est
    remplacée, puis quelqu'un la redit — le témoignage repose le lien sous l'ancienne, qui reste remplacée. L'entourage
    ne montre que ce que sa mémoire tient encore (ADR 0357)."""
    client, live, _ = world
    bootstrap(client)
    hugo, karim = "name:salon:hugo", "name:salon:karim"
    t = social_c.relations_table()
    works = memory_c.Relation(subject="user_1", other=karim, kind="colleague", status="active")

    def tied_to(other: str) -> list[int]:
        return [int(i) for (i,) in live.kernel.mind.store.query_mind(select(t.c.item).where(t.c.other == other))]

    async def learn():
        await live.kernel.mind.append([
            memory_c.BELIEVED.draft(text=Content.of("Adrien a un fils, Hugo."), about=("user_1", hugo),
                                    told_by=("user_1",), relations=(memory_c.Relation(
                                        subject="user_1", other=hugo, kind="family", status="active"),)),
            memory_c.BELIEVED.draft(text=Content.of("Adrien travaille avec Karim."), about=("user_1", karim),
                                    told_by=("user_1",), relations=(works,))],
            emitter="memory", origin=Origin.GENESIS, correlation="test-entourage")

    async def replace_then_retell(old: int):
        await live.kernel.mind.append([memory_c.BELIEVED.draft(
            text=Content.of("Adrien a changé de travail en novembre."), about=("user_1",), told_by=("user_1",),
            replaces=old)], emitter="memory", origin=Origin.GENESIS, correlation="test-entourage")
        await live.kernel.mind.append([memory_c.ATTESTED.draft(item=old, told_by=("user_2",), about=("user_1", karim),
                                                               relations=(works,))],
                                      emitter="memory", origin=Origin.GENESIS, correlation="test-entourage")

    client.portal.call(learn)
    (old,) = tied_to(karim)
    assert "karim" in in_her_circle(client)
    client.portal.call(replace_then_retell, old)
    assert tied_to(karim) == [old], "le graphe a repris le lien, sous la croyance remplacée"
    assert in_her_circle(client) == {"hugo"}


def test_what_she_thinks_of_someone_who_talks_has_its_card_under_her_feeling(world):  # noqa: F811
    """Ses avis sur quelqu'un qui lui parle (ADR 0361) : une carte « Ce qu'elle pense d'adrien », sous le bandeau du
    ressenti, seulement s'il y en a. Chacun son degré — « forgé » quand ils se sont parlé (né de leurs conversations),
    « préliminaire » né de ce qu'en dit Béa —, jamais « secret » ; « dit à adrien » quand une de ses répliques est
    parmi ses sources, sinon « pensé, jamais dit » ; la version d'avant d'un avis revu. Ni l'un ni l'autre dans « Ce
    qu'elle sait ». Avant, la fiche ne les montrait nulle part."""
    client, live, _ = world
    bootstrap(client)
    chat(client, "salut ! je reviens d'un concert")
    assert "Ce qu'elle pense" not in html.unescape(client.get(PAGE).text)  # sans avis, pas de carte
    bea = client.portal.call(lambda: live.accounts.create("bea", "un-autre-mot-de-passe", operator=False)).handle
    t = transcript_c.thread_table()
    rows = client.portal.call(lambda: live.kernel.mind.store.query_mind(
        select(t.c.id, t.c.role).where(t.c.person == "user_1").order_by(t.c.id)))
    said = [int(i) for i, role in rows if role == "user"]
    hers = [int(i) for i, role in rows if role == "assistant"]
    assert said and hers

    def view(text, origin, by, sources, **more):
        closed = origin == memory_c.OWN_PRELIMINARY
        level = 3 if closed else 2
        return memory_c.BELIEVED.draft(text=Content.of(text, level=level), about=("user_1",), told_by=(by,),
                                       heard_by=(by,), origin=origin, knowledge_kind="opinion", secret=closed,
                                       sensitivity=level, sources=tuple(sources), **more)

    async def go():
        heard = await live.kernel.mind.append(
            [view("Adrien a l'air distant, d'après Béa.", memory_c.OWN_PRELIMINARY, bea, ())],
            emitter="memory", origin=Origin.GENESIS, correlation="test-avis")
        await live.kernel.mind.append([
            view("Je trouve Adrien chaleureux et drôle.", memory_c.OWN_FORMED, "user_1", (said[0], hers[0]),
                 replaces=heard.seqs[0]),
            view("Adrien travaille trop, d'après ce qu'en dit Béa.", memory_c.OWN_PRELIMINARY, bea, ())],
            emitter="memory", origin=Origin.GENESIS, correlation="test-avis")
    client.portal.call(go)
    page = client.get(PAGE)
    ConsoleHTML(page.text).check()
    text = html.unescape(page.text)
    assert text.index("Ce qu'elle ressent envers adrien") < text.index("Ce qu'elle pense d'adrien") \
        < text.index("Leur histoire")
    found = re.search(r'<ul class="person-entries dense person-views">(.*?)</ul>', text, re.S)
    entries = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", li)).strip()
               for li in re.findall(r"<li>(.*?)</li>", found.group(1), re.S)]
    assert len(entries) == 2, entries  # le remplacé n'a pas d'entrée à lui
    assert entries[0].startswith("préliminaire Adrien travaille trop"), entries
    assert "né de ce qu'en dit bea" in entries[0] and "pensé, jamais dit" in entries[0]
    assert entries[1].startswith("forgé Je trouve Adrien chaleureux"), entries
    assert "né de leurs conversations" in entries[1] and "dit à adrien" in entries[1]
    assert "sensibilité personnel" in entries[1]
    assert "Avant : « Adrien a l'air distant, d'après Béa. » — préliminaire, revu" in entries[1]
    assert '<span class="now-tag ok">forgé</span>' in found.group(1) and "secret" not in found.group(1)
    knows = text[text.index('id="person-knows-title"'):]
    assert "chaleureux" not in knows[:knows.index("</section>")] and "travaille trop" not in knows


def test_what_comes_back_is_drawn_under_what_he_says_of_himself(world, monkeypatch):  # noqa: F811
    """Ce qui revient chez quelqu'un (ADR 0377) : un bloc de « Ce qu'elle sait », seulement s'il y a une tendance ;
    chacune dit combien de notes la montrent et sur quels jours, et les garde repliées — leur jour, leur texte, le
    lien vers l'événement où le souvenir est né. La lecture elle-même (les notes qui tiennent encore) a ses tests
    dans ``tests/unit/test_what_comes_back.py``."""
    client, _, _ = world
    bootstrap(client)
    chat(client, "salut ! je reviens d'un concert")
    assert "Ce qui revient" not in html.unescape(client.get(PAGE).text)
    trend = {"text": "Il lui écrit surtout le lundi soir.", "count": 2, "since": "5 oct.", "until": "12 oct.",
             "notes": [{"day": "lundi 5 oct.", "text": "Il rentre tard du travail le lundi.", "href": "/admin/evenement/12"},
                       {"day": "lundi 12 oct.", "text": "Encore un lundi fini à 21 h.", "href": "/admin/evenement/40"}]}

    def knows(look, who):
        return {**knowledge.knows(look, who), "recurring": [trend]}

    monkeypatch.setattr(person, "PARTS", tuple((k, knows if k == "knows" else fn) for k, fn in person.PARTS))
    page = client.get(PAGE)
    assert page.status_code == 200
    ConsoleHTML(page.text).check()
    text = html.unescape(page.text)
    block = re.search(r'<ul class="person-known person-recurring">(.*?)</ul>\s*<details class="person-list-help">',
                      text, re.S)
    assert block is not None and text.index("Ce qui revient") < block.start()
    assert "Il lui écrit surtout le lundi soir." in block.group(1)
    # repliées : le ``<details>`` n'est pas ouvert
    folded = re.search(r'<details class="person-seen"><summary>(.*?)</summary>(.*?)</details>', block.group(1), re.S)
    assert folded is not None
    assert re.sub(r"<[^>]+>", "", folded.group(1)) == "2 notes · du 5 oct. au 12 oct."
    assert re.findall(r"<time>(.*?)</time>", folded.group(2)) == ["lundi 5 oct.", "lundi 12 oct."]
    assert re.findall(r'href="([^"]+)"', folded.group(2)) == ["/admin/evenement/12", "/admin/evenement/40"]


def test_their_story_shows_the_current_impression_with_folded_evidence(world, monkeypatch):  # noqa: F811
    client, _, _ = world
    bootstrap(client)
    chat(client, "salut, je reviens du concours")
    assert "Son regard sur leur lien" not in html.unescape(client.get(PAGE).text)
    impression = {"text": "Nos classements sont devenus un jeu.", "when": "vendredi 16 oct.",
                  "decision": "/admin/evenement/65", "discovery": True,
                  "notes": [{"day": "lundi 5 oct.", "text": "Il a repris ma blague.", "feeling": "joie", "decisive": True, "href": "/admin/evenement/12"},
                            {"day": "mercredi 14 oct.", "text": "Il a proposé un prix.", "feeling": "", "decisive": False, "href": "/admin/evenement/40"}]}
    monkeypatch.setattr(person, "shared_history", lambda look, who: impression)
    page = client.get(PAGE)
    ConsoleHTML(page.text).check()
    text = html.unescape(page.text)
    part = text[text.index("Leur histoire"):text.index('id="person-knows-title"')]
    assert part.count(impression["text"]) == 1
    assert part.count("Son ressenti à l’époque · joie") == 1
    assert part.count("A compté dans ce choix") == 1 and impression["decision"] in part
    assert '<details class="person-seen">' in part and "vendredi 16 oct. · 2 échanges" in part
    assert all(n["text"] in part and n["href"] in part for n in impression["notes"])
