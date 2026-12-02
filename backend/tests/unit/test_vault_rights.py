"""Ce que Mika fait d'une entrée du coffre devant qui est en face (ADR 0329, 0316) : ``plugins/vault/rights.py``.

- **la première porte** : une entrée ne sert qu'à son propriétaire ou à qui l'a en partage, reconnus, en tête-à-tête ;
  à personne d'autre, quoi que disent ses lignes ;
- **la ligne par défaut est le niveau rangé dans la base** : celui de l'entrée, sinon de sa catégorie ; hors
  catégorie, invisible — « Invisible » ne la montre jamais ;
- **les lignes fines** du tableau réglé (de l'entrée, sinon de sa catégorie) passent avant ; le tableau réglé ne
  change pas la ligne par défaut ;
- **les plafonds** : rien dans un salon, rien devant une inconnue, rien sans personne hors du travail ; le canal
  serre (une ligne de canal qui ne laisse pas agir fait d'« elle s'en sert seule » un simple « elle le connaît ») ;
- **au travail** (une app de la Forge qui tourne seule) : la ligne « elle seule », sinon le niveau rangé.
"""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet

from mika.adapters.vault import VaultStore
from mika.app.settings import SecretBox
from mika.contracts.vault import RIGHTS_SORT, VaultRule, category_resource, entry_resource, resource_of
from mika.kernel.frame import Audience
from mika.plugins.vault.rights import OWNED, at_work, capped, here, level_here, offered, reach, table_of
from mika.ports.vault import ALONE, ASK, INVISIBLE, KNOWS, USE, VIA_WEB, Act, EntryChange, EntryDraft
from mika.vocab.access import SELF, Table
from mika.vocab.canals import CanalRule, Canals, CanalTable
from mika.vocab.episodes import Kind
from mika.vocab.privacy import ChannelTrust
from mika.vocab.rights import Rights
from tests.fixtures import backend

LEA, JULIEN, MARC = "user_2", "user_3", "user_4"


def face(person: str, *, owner: bool = False) -> Audience:
    """Une personne reconnue, en tête-à-tête, dans le chat web."""
    return Audience(persons=(person,), channel="web", public=False, trust=ChannelTrust.AUTHENTICATED.value,
                    person=person, owner=owner)


STRANGER = Audience(persons=("web_9",), channel="web", public=False, trust=ChannelTrust.ACCOUNT.value)
ROOM = Audience(persons=(LEA, JULIEN), channel="web", room="salon", public=True,
                trust=ChannelTrust.AUTHENTICATED.value, person=LEA)


@pytest.fixture
def store(tmp_path):
    found = VaultStore(backend.target(tmp_path, "vault"), SecretBox(Fernet.generate_key()))
    yield found
    found.close()


def entry(store, name: str, *, level: str | None = None, category: int = 0, owner: str = LEA):
    return store.create(owner, EntryDraft(name=name, secret="valeur-temoin", category=category, level=level),
                        Act(owner, VIA_WEB))


def level(store, e, audience: Audience, rights: Rights | None = None, kind: str = Kind.REPLY) -> str:
    cat = store.category(e.category) if e.category else None
    got = here(store, rights or Rights(), e, cat, audience, kind)
    return got.level if got is not None else INVISIBLE


def test_an_entry_serves_its_owner_and_whoever_has_it_shared_no_one_else(store):
    cat = store.add_category(LEA, "Maison", level=ALONE)
    wifi = entry(store, "Wi-Fi maison", category=cat.id)
    store.share(LEA, JULIEN, USE, Act(LEA, VIA_WEB), entry=wifi.id)
    assert reach(store, wifi, LEA) == OWNED and reach(store, wifi, JULIEN) == USE and reach(store, wifi, MARC) == ""
    assert level(store, wifi, face(LEA)) == ALONE
    assert level(store, wifi, face(JULIEN)) == ALONE  # un partage : la même entrée, le même niveau
    # une ligne qui ouvrirait à tout le monde ne passe pas la première porte
    everyone = Table[VaultRule](lines=(VaultRule(who=("tous",), level=ALONE),), default=VaultRule())
    rights = Rights(tables={RIGHTS_SORT: {entry_resource(wifi.id): everyone}})
    assert level(store, wifi, face(MARC), rights) == INVISIBLE


def test_the_default_line_is_the_level_kept_in_the_base(store):
    papers = store.add_category(LEA, "Banque et papiers", level=INVISIBLE)
    home = store.add_category(LEA, "Maison", level=KNOWS)
    bank = entry(store, "Banque", category=papers.id)
    wifi = entry(store, "Wi-Fi", category=home.id)
    ovh = entry(store, "OVH", category=home.id, level=ASK)  # son niveau à elle passe avant sa catégorie
    loose = entry(store, "Sans catégorie")
    assert level(store, bank, face(LEA)) == INVISIBLE  # « Invisible » : elle ignore qu'elle existe
    assert here(store, Rights(), bank, papers, face(LEA), Kind.REPLY) is None
    assert level(store, wifi, face(LEA)) == KNOWS and level(store, ovh, face(LEA)) == ASK
    assert level(store, loose, face(LEA)) == INVISIBLE  # hors catégorie, fermé par défaut
    # le tableau réglé ne garde que ses lignes : sa ligne par défaut n'y change rien
    stored = Table[VaultRule](lines=(), default=VaultRule(level=ALONE))
    rights = Rights(tables={RIGHTS_SORT: {entry_resource(bank.id): stored}})
    assert table_of(rights, bank, papers).default.level == INVISIBLE
    assert level(store, bank, face(LEA), rights) == INVISIBLE


def test_fine_lines_come_before_the_level_entry_first_then_its_category(store):
    home = store.add_category(LEA, "Maison", level=ALONE)
    wifi = entry(store, "Wi-Fi", category=home.id)
    box = entry(store, "Box", category=home.id)
    # sa catégorie : seulement le connaître dans l'app Android
    only_know = Table[VaultRule](lines=(VaultRule(who=(f"personne:{LEA}",), canal=("mobile",), level=KNOWS),),
                                 default=VaultRule())
    # l'entrée : rien quand elle prend la parole d'elle-même
    never_unasked = Table[VaultRule](lines=(VaultRule(who=(f"personne:{LEA}",), when=("initiative",),
                                                      level=INVISIBLE),), default=VaultRule())
    rights = Rights(tables={RIGHTS_SORT: {category_resource(home.id): only_know,
                                          entry_resource(wifi.id): never_unasked}})
    mobile = Audience(persons=(LEA,), channel="mobile", public=False, trust=ChannelTrust.AUTHENTICATED.value,
                      person=LEA)
    assert level(store, box, mobile, rights) == KNOWS and level(store, box, face(LEA), rights) == ALONE
    assert level(store, wifi, face(LEA), rights, Kind.INITIATIVE) == INVISIBLE
    assert level(store, wifi, face(LEA), rights) == ALONE
    assert level(store, wifi, mobile, rights) == ALONE  # sa ligne à elle passe avant celle de la catégorie
    got = level_here(rights, wifi, home, face(LEA), Kind.INITIATIVE)
    assert got is not None and got.why.startswith("ligne 1")


def test_an_owner_is_named_by_her_name_too(store):
    home = store.add_category("user_1", "Maison", level=ALONE)
    wifi = entry(store, "Wi-Fi", category=home.id, owner="user_1")
    closed = Table[VaultRule](lines=(VaultRule(who=("personne:user_1",), level=KNOWS),), default=VaultRule())
    rights = Rights(tables={RIGHTS_SORT: {entry_resource(wifi.id): closed}})
    assert level(store, wifi, face("user_1", owner=True), rights) == KNOWS


def test_nothing_in_a_room_before_a_stranger_or_with_no_one(store):
    home = store.add_category(LEA, "Maison", level=ALONE)
    wifi = entry(store, "Wi-Fi", category=home.id)
    everyone = Table[VaultRule](lines=(VaultRule(who=("tous",), level=ALONE),), default=VaultRule(level=ALONE))
    rights = Rights(tables={RIGHTS_SORT: {entry_resource(wifi.id): everyone}})
    assert level(store, wifi, ROOM, rights) == INVISIBLE
    assert level(store, wifi, STRANGER, rights) == INVISIBLE
    assert level_here(rights, wifi, home, ROOM, Kind.REPLY).level == INVISIBLE
    assert level_here(rights, wifi, home, STRANGER, Kind.REPLY).level == INVISIBLE
    nobody = Audience(persons=(), channel="web", public=False, trust=ChannelTrust.AUTHENTICATED.value)
    assert level_here(rights, wifi, home, nobody, Kind.REPLY) is None
    # ses outils : jamais offerts devant eux
    assert offered(face(LEA), Kind.REPLY, object()) and not offered(face(LEA), Kind.REPLY, None)
    assert not offered(ROOM, Kind.REPLY, object()) and not offered(STRANGER, Kind.REPLY, object())


def test_the_canal_narrows_using_it_to_knowing_it(store):
    home = store.add_category(LEA, "Maison", level=ALONE)
    wifi = entry(store, "Wi-Fi", category=home.id)
    canals = Canals(tables={"web": CanalTable(lines=(CanalRule(who=("tous",), read="seule", act="non"),))})
    got = level_here(Rights(canals=canals), wifi, home, face(LEA), Kind.REPLY)
    assert got is not None and got.level == KNOWS and "serré par le canal" in got.why
    asks = Canals(tables={"web": CanalTable(lines=(CanalRule(who=("tous",), read="seule", act="carte"),))})
    assert level_here(Rights(canals=asks), wifi, home, face(LEA), Kind.REPLY).level == ASK


def test_at_work_the_line_for_her_alone_then_the_kept_level(store):
    home = store.add_category(LEA, "Maison", level=ALONE)
    wifi = entry(store, "Wi-Fi", category=home.id)
    ovh = entry(store, "OVH", category=home.id)
    assert at_work(Rights(), wifi, home) == ALONE
    never_alone = Table[VaultRule](lines=(VaultRule(who=(SELF,), canal=("interne",), level=ASK),),
                                   default=VaultRule())
    rights = Rights(tables={RIGHTS_SORT: {entry_resource(wifi.id): never_alone}})
    assert at_work(rights, wifi, home) == ASK and at_work(rights, ovh, home) == ALONE


def test_a_resource_key_reads_back():
    assert resource_of(entry_resource(12)) == ("entree", 12)
    assert resource_of(category_resource(3)) == ("categorie", 3)
    assert resource_of("agenda:12") is None and resource_of("entree:0") is None and resource_of("entree:x") is None


def test_a_fine_line_never_outranks_the_level_its_owner_lowers_later(store):
    """B1 (relecture du lot G) : le plafond « au plus le niveau du propriétaire » tient au calcul, pas seulement à
    l'enregistrement du tableau — l'entrée rendue invisible, sa catégorie baissée, l'entrée déplacée ou remise à sa
    catégorie : une ligne réglée avant ne la sert plus au-dessus du niveau rangé."""
    dev = store.add_category(LEA, "Développement", level=ALONE)
    low = store.add_category(LEA, "Archives", level=KNOWS)
    github = entry(store, "GitHub", category=dev.id, level=ALONE)
    gitlab = entry(store, "GitLab", category=dev.id)
    alone = Table[VaultRule](lines=(VaultRule(who=(SELF,), canal=("interne",), level=ALONE),
                                    VaultRule(who=(f"personne:{LEA}",), canal=("web",), level=ALONE)),
                             default=VaultRule())
    rights = Rights(tables={RIGHTS_SORT: {entry_resource(github.id): alone, category_resource(dev.id): alone}})
    assert at_work(rights, github, dev) == ALONE and at_work(rights, gitlab, dev) == ALONE

    # son propriétaire la rend invisible (le web, « Rendre invisible » de la console) : ni au travail, ni devant elle
    github = store.edit(github.id, EntryChange(level=INVISIBLE), Act(LEA, VIA_WEB))
    assert at_work(rights, github, dev) == INVISIBLE
    assert level(store, github, face(LEA), rights) == INVISIBLE
    # remise « comme sa catégorie », baissée ensuite : le tableau de l'entrée reste, au niveau de la catégorie
    github = store.edit(github.id, EntryChange(level=""), Act(LEA, VIA_WEB))
    dev = store.edit_category(dev.id, level=ASK)
    assert at_work(rights, github, dev) == ASK and at_work(rights, gitlab, dev) == ASK
    assert level(store, gitlab, face(LEA), rights) == ASK
    # déplacée vers une catégorie plus basse : son tableau à elle la suit, au niveau de sa nouvelle catégorie
    github = store.edit(github.id, EntryChange(category=low.id), Act(LEA, VIA_WEB))
    assert at_work(rights, github, low) == KNOWS
    # une ligne plus basse que le niveau reste telle quelle
    line = VaultRule(who=(SELF,), level=KNOWS)
    assert capped(line, ALONE) is line and capped(VaultRule(level=ALONE), INVISIBLE).level == INVISIBLE
