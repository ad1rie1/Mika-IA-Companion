"""L'amour dans la console (ADR 0363), à travers le vrai serveur. Amoureuse d'adrien, sa propriétaire, chaque page le
dit : Postures (le bandeau, l'étiquette, la jauge), la fiche (l'étiquette de l'en-tête, sur chaque onglet ; la tuile
« amour » d'Affect), Personnes (« Son cœur », l'étiquette de la carte), Liens (la tuile « Amoureuse de », l'étiquette ;
l'amour sur la ligne du lien). Pas amoureuse, rien de cela n'y paraît. L'amour ne se montre que là où il peut naître :
Léa n'est pas sa propriétaire, son tempérament ne le permet pas. Tempérament dit ses deux curseurs et son quatrième
choix.

Rien n'est posé dans son état : des réponses où elle se déclare amoureuse (``in_love``) s'ajoutent au journal par
``Mind.append``, et l'amour monte par les réducteurs de l'affect. Une rafale ne compte que pour un élan
(``anchor_fold_interval_us``) : l'horloge du noyau avance de ``GAP`` entre deux, puis de trois jours. Ce qu'on regarde
est la console : les élans d'un même jour y comptent pleinement (``LOVE_SAME_DAY``, que ``test_love`` garde)."""

from __future__ import annotations

import html
import re

from mika.contracts import expression as expression_c
from mika.contracts import identity as identity_c
from mika.contracts import runtime as rt
from mika.faculties.affect import physics as ph
from mika.kernel.clock import DAY, US, Instant
from mika.kernel.events import Content, VoiceProvenance
from mika.vocab.affect import Declared, Emotion
from tests.protocol.test_console_diagnostics import stop
from tests.protocol.test_console_workflows import append
from tests.protocol.test_drawn_pages import drawn
from tests.protocol.test_now_page import chat
from tests.protocol.test_tabs_people import stranger
from tests.protocol.test_web import bootstrap, world  # noqa: F401 — fixture partagée

#: plus qu'une fonte de l'ancre (30 s) entre deux réponses
GAP = 35 * US
#: les élans qu'il faut, au pas par défaut, pour passer son seuil (50 %) : 1 − 0,98⁴⁰ ≈ 55 %
FOLDS = 40
LEA = "ext_7"


def _words(part: str) -> str:
    """Ce qu'un morceau de page donne à lire : sans ses balises, ses espaces resserrés."""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", part)).split())


def _meet(client, live) -> str:
    """adrien lui écrit (elle lui répond : une posture envers lui), Léa aussi, d'un canal extérieur ; la clé de Léa."""
    bootstrap(client)
    chat(client, "salut ! moi c'est Adrien")
    stranger(client, live, LEA, "Léa Martin")
    stop(client, live.kernel)
    return live.kernel.mind.frame().get(identity_c.PERSON(LEA))


def _fall_in_love(client, live, monkeypatch) -> None:
    """Elle se déclare amoureuse en répondant à adrien et à Léa, ``FOLDS`` fois, puis trois jours passent : amoureuse
    d'adrien depuis trois jours ; envers Léa, rien ne naît."""
    kernel = live.kernel
    monkeypatch.setattr(ph, "LOVE_SAME_DAY", 1.0)  # une soirée plutôt que des semaines : la console est ce qu'on lit
    clock = kernel.mind.clock
    real, ahead = clock.now, [0]
    monkeypatch.setattr(clock, "now", lambda: Instant(real() + ahead[0]))
    voice = VoiceProvenance(call_id="amour", persona_hash="fictive", role="reply", model="fake")
    tag = ((expression_c.EMOTION_ANNOTATION,
            Declared.of(((Emotion.IN_LOVE.value, 1.0), (Emotion.LOVE.value, 0.4))).encode()),)
    for _ in range(FOLDS):
        ahead[0] += GAP
        append(client, kernel, [rt.UTTERANCE.draft(kind="REPLY", target=who, voice=voice, annotations=tag,
                                                  text=Content.of("J'aime bien quand tu m'écris."))
                                for who in ("user_1", LEA)])
    ahead[0] += 3 * DAY


def _card(page: str, name: str) -> str:
    """La carte de Personnes qui porte ce nom, jusqu'à son pied compris."""
    head, foot = page.split(f">{name}</a></p>", 1)[1].split('class="people-card-foot"', 1)
    return head + foot.split("</div>", 1)[0]


def test_postures_say_she_is_in_love_and_only_then(world, monkeypatch):  # noqa: F811
    client, live, _ = world
    _meet(client, live)
    before = drawn(client, "/admin/vie/postures")
    assert "person-tab-note love" not in before and "now-tag love" not in before
    assert "Elle est amoureuse" not in before
    assert 'class="now-bar love"' in before  # la jauge envers adrien, vide : l'amour peut naître
    _fall_in_love(client, live, monkeypatch)
    page = drawn(client, "/admin/vie/postures")
    note = _words(page.split('class="person-tab-note love">', 1)[1].split("</p>", 1)[0])
    assert note.startswith("Elle est amoureuse d' adrien depuis 3 jours.")
    assert "elle lui en veut moins" in note and "rien de tout ça ne se voit dans les clients" in note
    adrien = page.split('class="vie-stance-head"><a href="/admin/fiche/person/user_1', 1)[1].split("</dl>", 1)[0]
    assert '<span class="now-tag love">amoureuse</span>' in adrien
    assert 'class="now-bar love"' in adrien and 'class="seuil"' in adrien  # la jauge, son seuil marqué
    lea = page.split(">Léa Martin</a>", 1)[1].split("</dl>", 1)[0]
    assert "now-tag love" not in lea and "now-bar love" not in lea
    assert "sa propriétaire seulement" in lea  # son tempérament ne le permet pas


def test_the_fiche_says_she_is_in_love_in_its_head_and_its_love_tile(world, monkeypatch):  # noqa: F811
    client, live, _ = world
    lea = _meet(client, live)
    url = "/admin/fiche/person/user_1?onglet=affect"
    before = drawn(client, url)
    assert "now-tag love" not in before and "amoureuse depuis" not in before
    assert "amoureuse au-delà de 50 %" in _words(before)  # sa jauge, vide : l'amour peut naître
    _fall_in_love(client, live, monkeypatch)
    page = drawn(client, url)
    head = page.split('class="person-tags"', 1)[1].split("</p>", 1)[0]
    assert '<span class="now-tag love">amoureuse</span>' in head
    tile = _words(page.split('<span class="person-tile-label">amour</span>', 1)[1].split("</li>", 1)[0])
    assert tile.endswith("amoureuse depuis 3 jours (au-delà de 50 %)")
    assert '<span class="meter love">' in page
    # l'étiquette de l'en-tête vaut pour chaque onglet de la fiche
    overview = drawn(client, "/admin/fiche/person/user_1")
    assert '<span class="now-tag love">amoureuse</span>' in overview.split('class="person-tags"', 1)[1].split("</p>", 1)[0]
    other = drawn(client, f"/admin/fiche/person/{lea}?onglet=affect")
    assert "now-tag love" not in other and "sa propriétaire seulement" in _words(other)


def test_her_heart_on_people_names_whom_she_loves_or_nobody(world, monkeypatch):  # noqa: F811
    client, live, _ = world
    _meet(client, live)
    before = drawn(client, "/admin/personnes")
    heart = _words(before.split('class="people-missed people-heart">', 1)[1].split("</div>", 1)[0])
    assert heart == "Son cœur Amoureuse de personne."
    assert "now-tag love" not in before
    _fall_in_love(client, live, monkeypatch)
    page = drawn(client, "/admin/personnes")
    heart = page.split('class="people-missed people-heart">', 1)[1].split("</div>", 1)[0]
    assert 'href="/admin/fiche/person/user_1"' in heart
    assert _words(heart) == "Son cœur Amoureuse d' adrien · depuis 3 jours"
    adrien = _card(page, "adrien")
    assert '<span class="now-tag love">amoureuse</span>' in adrien and "people-love" in adrien
    lea = _card(page, "Léa Martin")
    assert "now-tag love" not in lea and "people-love" not in lea  # chez Léa, l'amour ne peut pas naître


def test_links_say_whom_she_loves_and_love_only_where_it_can_arise(world, monkeypatch):  # noqa: F811
    client, live, _ = world
    _meet(client, live)
    before = drawn(client, "/admin/personnes/liens")
    assert "Amoureuse de" not in before and "now-tag love" not in before
    _fall_in_love(client, live, monkeypatch)
    page = drawn(client, "/admin/personnes/liens")
    tile = page.split('<span class="person-tile-label">Amoureuse de</span>', 1)[1].split("</li>", 1)[0]
    assert 'href="/admin/fiche/person/user_1"' in tile and _words(tile) == "adrien depuis 3 jours"
    adrien = page.split('href="/admin/fiche/person/user_1?onglet=lien">adrien</a>', 1)[1].split("pers-bond-foot", 1)[0]
    assert '<span class="now-tag love">amoureuse</span>' in adrien
    feel = _words(adrien.split('class="pers-feel"', 1)[1])
    assert feel.index("attachement") < feel.index("amour") < feel.index("chaleur")
    lea = page.split(">Léa Martin</a>", 1)[1].split("pers-bond-foot", 1)[0]
    assert "now-tag love" not in lea and "now-bar love" not in lea
    assert "attachement" in lea and "chaleur" in lea


def test_temperament_has_its_two_love_sliders_and_its_fourth_choice(world):  # noqa: F811
    client, _, _ = world
    bootstrap(client)
    page = drawn(client, "/admin/reglages/temperament")
    choices = _words(page.split('class="temper-choices"', 1)[1].split("</dl>", 1)[0])
    assert choices.endswith("Tombe amoureuse de sa propriétaire")
    assert "Ses 31 curseurs" in page
    labels = re.findall(r'<text class="temper-label"[^>]*>([^<]+)</text>', page)
    assert len(labels) == 31 and "Élans amoureux" in labels and "Fidélité" in labels
    assert 'name="love_for"' in page and 'name="romance"' in page and 'name="fidelity"' in page
