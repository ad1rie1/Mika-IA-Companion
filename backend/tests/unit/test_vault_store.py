"""Le magasin du coffre (ADR 0329), sur SQLite, et sur MariaDB par la voie ``--mariadb``.

- **la base** passe à sa révision et y tient ses tables ; la sauvegarde la garde ;
- **le sceau** : ce qui est scellé s'ouvre par la famille ``unseal*`` seulement, et chaque ouverture s'inscrit à
  l'historique ; rien de ce qu'une entrée rend ne porte une valeur scellée ; une clé du serveur changée lève une
  erreur plutôt que de rendre du vide ; **aucune valeur scellée ne se lit en clair dans le fichier de la base** ;
- **les entrées** : une clé pour le code unique dans un coffre (tirée du nom au besoin), une catégorie du même coffre,
  des sites lisibles ; ce qu'on modifie se dit à l'historique ;
- **les versions** : une valeur neuve pousse l'ancienne, dix au plus ; en restaurer une la remet ;
- **l'historique** : ses filtres, sa purge au-delà de la durée donnée ;
- **supprimer** une entrée emporte ses champs, ses versions, son historique, ses liens, ses partages et ses cartes ;
- **les partages, les cartes, les liens** ; **la santé** (faible, réutilisé, ancien, 2FA possible) ; **les
  catégories** de départ.
"""

from __future__ import annotations

import base64

import pytest
from cryptography.fernet import Fernet

from mika.adapters.vault import VaultStore
from mika.app import backup, schema
from mika.app.settings import SecretBox
from mika.ports.vault import (
    ALONE,
    ASK,
    BY_CHANGES,
    BY_HER,
    BY_PEOPLE,
    CARD_US,
    CHANGED,
    CODE,
    COPIED,
    CREATED,
    EDIT,
    HEALTH_2FA,
    HEALTH_OLD,
    HEALTH_REUSED,
    HEALTH_WEAK,
    INVISIBLE,
    KEY,
    KNOWS,
    LEVEL,
    LINK_APP,
    LINK_SERVICE,
    NOTE,
    OK,
    OLD_US,
    PASSPHRASE,
    REFUSED,
    RESTORED,
    REVEALED,
    SENT,
    STARTERS,
    STRONG,
    USE,
    VALUE,
    VERSIONS_MAX,
    VIA_WEB,
    WEAK,
    Act,
    EntryChange,
    EntryDraft,
    ExtraDraft,
    Recipe,
    VaultError,
)
from tests.fixtures import backend

NOW = 1_795_000_000_000_000
DAY = 24 * 3600 * 1_000_000
ADRIEN, LEA = "user_1", "user_2"
ME = Act(ADRIEN, VIA_WEB)
HER = Act("elle", "app:releves-edf")
#: des valeurs qu'on cherchera dans les octets de la base
PASSWORD = "Kq7!vR2m#Lx9wT-motdepasse-temoin"
NOTES = "notes-temoin : le relevé se fait le 2"
SEED = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
PIN = "pin-temoin-4471"
OLD = "ancienne-valeur-temoin-0001"


class Clock:
    def __init__(self) -> None:
        self.t = NOW

    def now(self) -> int:
        return self.t


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def box() -> SecretBox:
    return SecretBox(Fernet.generate_key())


@pytest.fixture
def store(tmp_path, clock, box):
    found = VaultStore(backend.target(tmp_path, "vault"), box, now=clock.now)
    yield found
    found.close()


def edf(store, *, category: int = 0, **more) -> int:
    draft = EntryDraft(name="EDF", key="edf", category=category, login="compte@example.org", secret=PASSWORD,
                       sites=("edf.fr", "*.edf.fr"), notes=NOTES, totp=f"otpauth://totp/EDF:adrien?secret={SEED}",
                       fields=(ExtraDraft("N° de client", "6012345678"), ExtraDraft("Code confidentiel", PIN, True)),
                       **more)
    return store.create(ADRIEN, draft, ME).id


# ── la base ──


@pytest.mark.sqlite_only  # les fichiers d'un dossier ; sur un serveur, test_schema a sa variante
def test_the_base_reaches_its_revision_and_the_backup_keeps_it(tmp_path):
    schema.migrate_data(tmp_path)
    engine = schema.targets(tmp_path)["vault"].engine()
    try:
        assert schema.differences("vault", engine) == []
    finally:
        engine.dispose()
    rows = {r["nom"]: r for r in backup.place(tmp_path)}
    assert rows["vault.db"]["sauvegarde"] == "oui" and "coffre" in rows["vault.db"]["garde"]


# ── le sceau ──


def test_what_an_entry_says_carries_no_sealed_value(store):
    entry = store.entry(edf(store))
    assert entry.key == "edf" and entry.login == "compte@example.org" and entry.sites == ("edf.fr", "*.edf.fr")
    assert entry.has_secret and entry.has_notes and entry.has_totp
    assert [(f.name, f.sealed, f.value) for f in entry.fields] == [("N° de client", False, "6012345678"),
                                                                   ("Code confidentiel", True, "")]
    said = repr(entry) + repr(store.entries(ADRIEN)) + repr(store.versions(entry.id))
    for secret in (PASSWORD, NOTES, SEED, PIN):
        assert secret not in said
    assert entry.strength == STRONG and entry.revision == 1 and entry.versions == 0


def test_the_seal_opens_what_it_closed_and_each_opening_is_noted(store, clock):
    entry_id = edf(store)
    pin = store.entry(entry_id).fields[1].id
    assert store.unseal(entry_id, ME) == PASSWORD
    assert store.unseal(entry_id, ME, part="notes", action=COPIED) == NOTES
    assert SEED in store.unseal(entry_id, ME, part="totp")
    assert store.unseal_field(entry_id, pin, ME) == PIN
    assert store.unseal(entry_id, HER, action=SENT, host="https://espace-client.edf.fr/login?token=x") == PASSWORD
    clock.t += 1
    lines = store.history(entry_id)
    assert [(h.action, h.outcome) for h in lines[:5]] == [(SENT, OK), (REVEALED, ""), (REVEALED, ""),
                                                          (COPIED, ""), (REVEALED, "")]
    assert lines[0].host == "espace-client.edf.fr" and lines[0].who == "elle" and lines[0].via == "app:releves-edf"
    assert lines[1].detail == "Code confidentiel" and lines[-1].action == CREATED
    with pytest.raises(VaultError):
        store.unseal(entry_id, ME, part="ailleurs")


def test_a_changed_server_key_is_said_not_read_as_empty(tmp_path, clock, box):
    target = backend.target(tmp_path, "vault")
    first = VaultStore(target, box, now=clock.now)
    entry_id = edf(first)
    first.close()
    other = VaultStore(target, SecretBox(Fernet.generate_key()), now=clock.now)
    try:
        with pytest.raises(VaultError, match="ne s'ouvre plus"):
            other.unseal(entry_id, ME)
    finally:
        other.close()


def test_a_changed_server_key_loses_no_screen_and_a_value_typed_again_repairs_it(tmp_path, clock, box):
    """I3 (relecture du lot G) : la clé du serveur changée (``secret.key`` perdu, ``MIKA_SECRET_KEY`` changée, une
    sauvegarde sans sa clé) — la santé et les réutilisés sautent ce qui ne s'ouvre plus au lieu de tout faire tomber ;
    ressaisir la valeur la répare ; un champ scellé gardé tel quel ne bloque pas la modification."""
    target = backend.target(tmp_path, "vault")
    first = VaultStore(target, box, now=clock.now)
    entry_id = edf(first)
    first.create(ADRIEN, EntryDraft(name="Box", secret=PASSWORD), ME)
    fields = first.entry(entry_id).fields
    first.close()
    other = VaultStore(target, SecretBox(Fernet.generate_key()), now=clock.now)
    try:
        assert other.health(ADRIEN) == {} or all(HEALTH_REUSED not in f for f in other.health(ADRIEN).values())
        assert other.reused(ADRIEN) == []
        kept = tuple(ExtraDraft(f.name, None, f.sealed, id=f.id) for f in fields)
        repaired = other.edit(entry_id, EntryChange(secret="une-valeur-neuve-0042", fields=kept), ME)
        assert repaired.revision == 2
        assert other.unseal(entry_id, ME) == "une-valeur-neuve-0042"
        with pytest.raises(VaultError, match="ne s'ouvre plus"):
            other.unseal_field(entry_id, next(f.id for f in fields if f.sealed), ME)
    finally:
        other.close()


@pytest.mark.sqlite_only  # lit les octets du fichier SQLite
def test_no_sealed_value_is_readable_in_the_file(tmp_path, clock, box):
    path = tmp_path / "vault.db"
    store = VaultStore(path, box, now=clock.now)
    entry_id = edf(store)
    store.edit(entry_id, EntryChange(secret=OLD), ME)
    store.edit(entry_id, EntryChange(secret=PASSWORD + "-2"), ME)  # OLD et PASSWORD vont aux versions
    store.create(ADRIEN, EntryDraft(name="Portail", kind=NOTE, secret="note-temoin : 4 8 1 5 #"), ME)
    store.create(ADRIEN, EntryDraft(name="OVH", kind=KEY, secret="ovh-ak-cle-temoin-7d22"), ME)
    assert len(store.versions(entry_id)) == 2
    store.close()
    raw = b"".join(p.read_bytes() for p in tmp_path.glob("vault.db*"))
    assert b"compte@example.org" in raw  # l'identifiant est en clair : on lit bien le bon fichier
    seed_bytes = base64.b32decode(SEED)
    for secret in (PASSWORD, PASSWORD + "-2", OLD, NOTES, SEED, PIN, "note-temoin", "ovh-ak-cle-temoin"):
        assert secret.encode() not in raw, secret
    assert seed_bytes not in raw


# ── les entrées ──


def test_the_key_for_the_code_is_unique_in_a_vault(store):
    edf(store)
    with pytest.raises(VaultError, match="sert déjà"):
        store.create(ADRIEN, EntryDraft(name="EDF bis", key="edf"), ME)
    assert store.create(ADRIEN, EntryDraft(name="EDF"), ME).key == "edf-2"
    assert store.create(LEA, EntryDraft(name="EDF", key="edf"), Act(LEA)).key == "edf"  # un autre coffre
    assert store.by_key(ADRIEN, "edf").name == "EDF" and store.by_key(ADRIEN, "EDF").key == "edf"
    assert store.by_key(LEA, "inconnue") is None
    with pytest.raises(VaultError):
        store.create(ADRIEN, EntryDraft(name="X", key="Pas Une Clé"), ME)


def test_an_entry_refuses_what_does_not_hold(store):
    lea_cat = store.add_category(LEA, "À Léa")
    for draft in (EntryDraft(name=""), EntryDraft(name="X", kind="carte"), EntryDraft(name="X", sites=("edf..fr",)),
                  EntryDraft(name="X", category=lea_cat.id), EntryDraft(name="X", kind=NOTE, totp=SEED),
                  EntryDraft(name="X", totp="pas une clé"), EntryDraft(name="X", level="partout"),
                  EntryDraft(name="X", fields=(ExtraDraft("", "v"),))):
        with pytest.raises(VaultError):
            store.create(ADRIEN, draft, ME)
    assert store.entries(ADRIEN) == []


def test_the_server_draws_a_value_she_never_sees(store):
    entry = store.create(ADRIEN, EntryDraft(name="Wi-Fi", generate=Recipe(PASSPHRASE)), HER)
    value = store.unseal(entry.id, ME)
    assert value.count("-") == 5 and entry.strength == STRONG
    assert value not in repr(entry)


def test_what_changes_is_said_to_the_history(store):
    entry_id = edf(store)
    cat = store.add_category(ADRIEN, "Maison")
    store.edit(entry_id, EntryChange(name="EDF Tempo", category=cat.id, sites=("edf.fr",), favorite=True), ME)
    store.edit(entry_id, EntryChange(level=ALONE), ME)
    store.edit(entry_id, EntryChange(level=""), ME)
    entry = store.entry(entry_id)
    assert (entry.name, entry.category, entry.sites, entry.favorite, entry.level) == \
        ("EDF Tempo", cat.id, ("edf.fr",), True, None)
    said = [(h.action, h.detail) for h in store.history(entry_id, group=BY_CHANGES)]
    assert said[:3] == [(LEVEL, "categorie"), (LEVEL, ALONE), (CHANGED, "nom,categorie,sites,favori")]


def test_an_entry_keeps_the_icon_chosen_for_it_and_its_copy_too(store):
    entry_id = store.create(ADRIEN, EntryDraft(name="EDF", icon=" bolt "), ME).id
    assert store.entry(entry_id).icon == "bolt"
    store.edit(entry_id, EntryChange(icon="bulb"), ME)
    store.edit(entry_id, EntryChange(icon="bulb"), ME)  # la même : rien ne se dit
    assert store.entry(entry_id).icon == "bulb"
    assert store.duplicate(entry_id, ME).icon == "bulb"
    store.edit(entry_id, EntryChange(icon=""), ME)  # vide : ses initiales de nouveau
    assert store.entry(entry_id).icon == ""
    said = [h.detail for h in store.history(entry_id, group=BY_CHANGES) if h.action == CHANGED]
    assert said == ["icone", "icone"]
    assert len(store.entry(store.create(ADRIEN, EntryDraft(name="Long", icon="x" * 90), ME).id).icon) <= 40


def test_categories_take_the_order_given_and_the_others_follow(store):
    a, b, c, d = (store.add_category(ADRIEN, n).id for n in ("A", "B", "C", "D"))
    lea = store.add_category(LEA, "À Léa").id
    made = store.order_categories(ADRIEN, [c, a, lea, 99_999, c])
    assert [x.id for x in made] == [c, a, b, d] == [x.id for x in store.categories(ADRIEN)]
    assert [x.position for x in store.categories(ADRIEN)] == [1, 2, 3, 4]
    assert store.category(lea).position == 1  # celle d'une autre ne bouge pas


def test_extra_fields_keep_a_sealed_value_they_are_not_given(store):
    entry_id = edf(store)
    number, pin = store.entry(entry_id).fields
    store.edit(entry_id, EntryChange(fields=(ExtraDraft("Code", None, True, id=pin.id),
                                             ExtraDraft("N° de client", None, True, id=number.id),
                                             ExtraDraft("Question", "Nom du chat ?"))), ME)
    fields = store.entry(entry_id).fields
    assert [(f.name, f.sealed, f.value) for f in fields] == [("Code", True, ""), ("N° de client", True, ""),
                                                             ("Question", False, "Nom du chat ?")]
    assert store.unseal_field(entry_id, fields[0].id, ME) == PIN
    assert store.unseal_field(entry_id, fields[1].id, ME) == "6012345678"


def test_the_time_code_comes_from_the_store_clock(store, clock):
    rfc = base64.b32encode(b"12345678901234567890123456789012").decode().rstrip("=")
    entry = store.create(ADRIEN, EntryDraft(name="GitHub", totp=f"otpauth://totp/G:a?secret={rfc}&algorithm=SHA256"
                                                                f"&digits=8"), ME)
    assert store.unseal_code(entry.id, ME, at=59 * 1_000_000).code == "46119246"
    clock.t = 2_000_000_000 * 1_000_000  # après la création : l'historique reste dans l'ordre
    found = store.unseal_code(entry.id, HER, action=SENT, host="github.com")
    assert found.code == "90698825" and found.remaining == 30 - 2_000_000_000 % 30
    assert [h.action for h in store.history(entry.id)][:2] == [SENT, CODE]
    with pytest.raises(VaultError):
        store.unseal_code(store.create(ADRIEN, EntryDraft(name="Sans"), ME).id, ME)


# ── les versions ──


def test_at_most_ten_versions_and_one_comes_back(store, clock):
    entry_id = edf(store)
    for n in range(VERSIONS_MAX + 3):
        clock.t += DAY
        store.edit(entry_id, EntryChange(secret=f"valeur-{n}"), ME)
    store.edit(entry_id, EntryChange(secret=f"valeur-{VERSIONS_MAX + 2}"), ME)  # la même : rien ne change
    entry = store.entry(entry_id)
    versions = store.versions(entry_id)
    assert entry.revision == VERSIONS_MAX + 4 and entry.versions == len(versions) == VERSIONS_MAX
    assert [v.number for v in versions] == list(range(VERSIONS_MAX + 3, 3, -1))
    assert store.unseal_version(entry_id, versions[0].id, ME) == f"valeur-{VERSIONS_MAX + 1}"
    oldest = versions[-1]
    assert store.unseal_version(entry_id, oldest.id, ME) == "valeur-2"
    clock.t += DAY
    restored = store.restore(entry_id, oldest.id, ME)
    assert store.unseal(entry_id, ME) == "valeur-2" and restored.changed == clock.t
    assert store.versions(entry_id)[0].number == VERSIONS_MAX + 4
    assert len(store.versions(entry_id)) == VERSIONS_MAX
    said = [(h.action, h.detail) for h in store.history(entry_id, group=BY_CHANGES, limit=2)]
    assert said == [(RESTORED, "version 4"), (VALUE, f"version {VERSIONS_MAX + 4}")]
    with pytest.raises(VaultError):
        store.restore(entry_id, 999_999, ME)


# ── l'historique ──


def test_the_history_filters_and_purges(store, clock):
    entry_id = edf(store)
    store.unseal(entry_id, HER, action=SENT, host="espace-client.edf.fr")
    store.note(entry_id, HER, SENT, host="edf-releves.app", outcome=REFUSED, detail="pas un site de l'entrée")
    store.note(entry_id, Act("mcp:Factures", "mcp:factures"), SENT, host="factures.lan", outcome=OK)
    store.unseal(entry_id, Act(LEA, "android"))
    assert store.history_count(entry_id) == 5
    assert [h.who for h in store.history(entry_id, group=BY_HER)] == ["mcp:Factures", "elle", "elle"]
    assert [h.who for h in store.history(entry_id, group=BY_PEOPLE)] == [LEA]
    assert store.history_count(entry_id, group=BY_CHANGES) == 1
    assert [h.host for h in store.history(entry_id, limit=2, offset=1)] == ["factures.lan", "edf-releves.app"]
    assert [h.who for h in store.owner_history(ADRIEN, who="elle")] == ["elle", "elle"]
    with pytest.raises(VaultError):
        store.note(entry_id, ME, "inventee")
    with pytest.raises(VaultError):
        store.history(entry_id, group="autre")
    clock.t += 400 * DAY
    store.unseal(entry_id, ME)
    assert store.purge_history(365 * DAY) == 5
    assert store.history_count(entry_id) == 1


# ── supprimer ──


def test_deleting_an_entry_takes_all_it_carries(store, clock):
    entry_id = edf(store)
    other = store.create(ADRIEN, EntryDraft(name="Netflix"), ME).id
    store.edit(entry_id, EntryChange(secret="neuve"), ME)
    store.link(entry_id, LINK_APP, "Relevés EDF", ME)
    store.share(ADRIEN, LEA, USE, ME, entry=entry_id)
    store.give_card(entry_id, LEA, clock.t + CARD_US, HER)
    assert store.delete(entry_id) > 0
    assert store.entry(entry_id) is None and store.versions(entry_id) == [] and store.history(entry_id) == []
    assert store.links(entry_id) == [] and store.shares(entry=entry_id) == [] and store.cards(entry=entry_id) == []
    assert store.entry(other) is not None and store.history_count(other) == 1
    assert store.delete(entry_id) == 0


def test_a_person_gone_takes_her_vault_and_what_was_given_her(store, clock):
    mine = edf(store)
    hers = store.create(LEA, EntryDraft(name="Disney+"), Act(LEA)).id
    store.add_category(LEA, "Films")
    store.share(LEA, ADRIEN, USE, Act(LEA), entry=hers)
    store.share(ADRIEN, LEA, EDIT, ME, entry=mine)
    store.give_card(mine, LEA, clock.t + CARD_US, HER)
    assert store.drop_person(LEA) > 0
    assert store.entries(LEA) == [] and store.categories(LEA) == [] and store.shares() == []
    assert store.cards() == [] and store.entry(mine) is not None


# ── les partages, les cartes, les liens ──


def test_shares_of_an_entry_or_of_a_category(store):
    cat = store.add_category(ADRIEN, "Famille")
    wifi = store.create(ADRIEN, EntryDraft(name="Wi-Fi", category=cat.id), ME).id
    netflix = store.create(ADRIEN, EntryDraft(name="Netflix", category=cat.id), ME).id
    alone = edf(store)
    store.share(ADRIEN, LEA, USE, ME, category=cat.id)
    store.share(ADRIEN, LEA, EDIT, ME, entry=wifi)
    assert store.shared_level(wifi, LEA) == EDIT and store.shared_level(netflix, LEA) == USE
    assert store.shared_level(alone, LEA) == "" and store.shared_level(wifi, "user_9") == ""
    assert [e.name for e in store.shared_with(LEA)] == ["Netflix", "Wi-Fi"] and store.shared_with(ADRIEN) == []
    share = store.share(ADRIEN, "personne:" + LEA, USE, ME, entry=wifi)  # le niveau change, le partage reste
    assert share.level == USE and len(store.shares(person=LEA)) == 2
    assert [h.detail for h in store.history(wifi, group=BY_CHANGES)][:2] == [f"{LEA} {USE}", f"{LEA} {EDIT}"]
    assert store.unshare(share.id, ME) and not store.unshare(share.id, ME)
    for bad in (dict(entry=wifi, category=cat.id), dict(), dict(entry=store.create(LEA, EntryDraft(name="L"),
                                                                                    Act(LEA)).id)):
        with pytest.raises(VaultError):
            store.share(ADRIEN, LEA, USE, ME, **bad)
    with pytest.raises(VaultError):
        store.share(ADRIEN, ADRIEN, USE, ME, entry=wifi)
    with pytest.raises(VaultError):
        store.share(ADRIEN, LEA, "lire", ME, entry=wifi)
    assert store.drop_category(cat.id) > 0
    assert store.entry(wifi).category == 0 and store.shares(category=cat.id) == []


def test_a_card_lasts_until_its_end(store, clock):
    entry_id = edf(store)
    card = store.give_card(entry_id, LEA, clock.t + CARD_US, HER)
    assert [c.id for c in store.cards(person=LEA)] == [card.id]
    assert store.cards(person=LEA, at=clock.t + CARD_US) == []
    clock.t += CARD_US + 1
    assert store.cards(entry=entry_id) == [] and store.purge_cards() == 1
    again = store.give_card(entry_id, LEA, clock.t + CARD_US, HER)
    assert store.drop_card(again.id, ME) and not store.drop_card(again.id, ME)


def test_an_app_or_a_service_accepted_on_an_entry(store):
    entry_id = edf(store)
    app = store.link(entry_id, LINK_APP, "Relevés EDF", ME)
    assert store.link(entry_id, LINK_APP, "Relevés EDF", ME) == app
    store.link(entry_id, LINK_SERVICE, "Factures", ME)
    assert store.linked(entry_id, LINK_APP, "Relevés EDF") == app and store.linked(entry_id, LINK_APP, "x") is None
    assert [link.name for link in store.links(entry_id)] == ["Relevés EDF", "Factures"]
    assert store.unlink(app.id, ME) and store.drop_links(LINK_SERVICE, "Factures") == 1
    assert store.links(entry_id) == []
    with pytest.raises(VaultError):
        store.link(entry_id, "extension", "x", ME)


# ── la santé, les catégories ──


def test_health_sees_weak_reused_old_and_a_2fa_left_aside(store, clock):
    weak = store.create(ADRIEN, EntryDraft(name="leboncoin", secret="soleil2019", sites=("leboncoin.fr",)), ME).id
    amazon = store.create(ADRIEN, EntryDraft(name="Amazon", secret="Moreau.Lille59", sites=("www.amazon.fr",)),
                          ME).id
    fnac = store.create(ADRIEN, EntryDraft(name="Fnac", secret="Moreau.Lille59", sites=("fnac.com",)), ME).id
    github = store.create(ADRIEN, EntryDraft(name="GitHub", secret="Gh7$yT2k!Nm8vB", sites=("github.com",),
                                             totp=SEED), ME).id
    note = store.create(ADRIEN, EntryDraft(name="Note", kind=NOTE, secret="soleil2019"), ME).id
    store.create(LEA, EntryDraft(name="Ailleurs", secret="Moreau.Lille59"), Act(LEA))
    clock.t += OLD_US + DAY
    fresh = store.create(ADRIEN, EntryDraft(name="Neuve", secret="Lw4$hP0n!eZ2"), ME).id
    found = store.health(ADRIEN)
    assert found[weak] == (HEALTH_WEAK, HEALTH_OLD)
    assert found[amazon] == (HEALTH_REUSED, HEALTH_OLD, HEALTH_2FA)
    assert found[fnac] == (HEALTH_REUSED, HEALTH_OLD)
    assert found[github] == (HEALTH_OLD,)
    assert note not in found and fresh not in found
    assert store.entry(weak).strength == WEAK


def test_the_starting_categories_and_their_levels(store):
    made = store.seed_categories(ADRIEN)
    assert [(c.name, c.icon, c.color, c.level) for c in made] == list(STARTERS)
    assert store.seed_categories(ADRIEN) == made
    assert {c.name: c.level for c in made}["Banque et papiers"] == INVISIBLE
    new = store.add_category(ADRIEN, "Jeux", icon="game")
    assert new.level == KNOWS and new.position == len(STARTERS) + 1
    with pytest.raises(VaultError):
        store.add_category(ADRIEN, "jeux")
    assert store.edit_category(new.id, name="Jeux vidéo", level=ASK).level == ASK
    assert store.categories(LEA) == []


def test_entries_are_found_by_their_words(store):
    edf(store)
    store.create(ADRIEN, EntryDraft(name="Crédit Agricole", sites=("credit-agricole.fr",)), ME)
    assert [e.name for e in store.entries(ADRIEN, text="credit")] == ["Crédit Agricole"]
    assert [e.name for e in store.entries(ADRIEN, text="COMPTE@")] == ["EDF"]
    assert [e.name for e in store.entries(ADRIEN)] == ["Crédit Agricole", "EDF"]
    assert [e.name for e in store.entries(ADRIEN, category=0)] == ["Crédit Agricole", "EDF"]



# ── l'oubli d'une personne (relecture du lot G, I5 ; sa décision du 2026-12-02) ──


@pytest.mark.sqlite_only  # relit le fichier de la base
def test_forgetting_a_person_drops_her_vault_and_keeps_her_gestures_elsewhere_under_a_forgotten_one(store, tmp_path):
    """« Oublier Léa » (``Kernel.forget`` appelle ``forget`` sur chaque port) : son coffre part — entrées, versions,
    historique, catégories, partages et cartes donnés ou reçus ; dans le coffre d'Adrien, ses gestes restent, sous
    « une personne oubliée » (qui, et la personne d'un partage ou d'une carte). Aucune ligne ne la nomme plus."""
    import asyncio

    from sqlalchemy import create_engine, text

    from mika.ports.vault import CARD_GIVEN, FORGOTTEN, SHARED

    mine = edf(store)
    hers_cat = store.add_category(LEA, "Loisirs", level=KNOWS)
    hers = store.create(LEA, EntryDraft(name="Piscine", key="piscine", category=hers_cat.id, secret=OLD),
                        Act(LEA, VIA_WEB))
    store.edit(hers.id, EntryChange(secret="nouvelle-valeur-piscine"), Act(LEA, VIA_WEB))
    store.share(ADRIEN, LEA, USE, ME, entry=mine)
    store.share(LEA, ADRIEN, USE, Act(LEA, VIA_WEB), entry=hers.id)
    store.give_card(mine, LEA, NOW + DAY, ME)
    store.unseal(mine, Act(LEA, VIA_WEB))
    assert asyncio.run(store.forget("elle")) == 0 and asyncio.run(store.forget("mcp:factures")) == 0

    n = asyncio.run(store.forget(f"personne:{LEA}"))
    assert n > 0
    assert store.entries(LEA) == [] and store.categories(LEA) == [] and store.shared_with(ADRIEN) == []
    assert store.shares(person=LEA) == [] and store.shares(owner=LEA) == [] and store.cards(person=LEA) == []
    lines = store.history(mine)
    assert {x.who for x in lines} == {ADRIEN, FORGOTTEN}  # elle a révélé : la ligne reste, sans son nom
    about = {x.action: x.detail for x in lines if x.action in (SHARED, CARD_GIVEN)}
    assert about[SHARED].startswith(FORGOTTEN) and about[CARD_GIVEN] == FORGOTTEN
    assert asyncio.run(store.forget(LEA)) == 0  # déjà oubliée : plus rien d'elle
    store.close()
    engine = create_engine(f"sqlite:///{tmp_path / 'vault.db'}")
    with engine.connect() as c:
        for table in ("entries", "categories", "versions", "shares", "cards", "links", "history"):
            for row in c.execute(text(f"SELECT * FROM {table}")):
                assert LEA not in [str(v) for v in row] and not any(str(v).startswith(LEA + " ") for v in row), \
                    (table, row)
    engine.dispose()


def test_a_number_cited_by_the_journal_is_never_given_again(store):
    """I6 (relecture du lot G) : sous SQLite, sans ``AUTOINCREMENT``, la dernière entrée supprimée redonnait son numéro
    à la suivante — une vieille carte d'accord (``vault.link`` sur 42) aurait lié l'app à une autre entrée. Une entrée,
    une carte, une catégorie, un partage, un lien : un numéro neuf."""
    first = edf(store)
    store.delete(first)
    second = store.create(ADRIEN, EntryDraft(name="Banque", secret=PASSWORD), ME).id
    assert second != first
    card = store.give_card(second, LEA, NOW + DAY, ME)
    store.drop_card(card.id, ME)
    assert store.give_card(second, LEA, NOW + DAY, ME).id != card.id
    cat = store.add_category(ADRIEN, "Jeux")
    store.drop_category(cat.id)
    assert store.add_category(ADRIEN, "Jeux").id != cat.id
    share = store.share(ADRIEN, LEA, USE, ME, entry=second)
    store.unshare(share.id, ME)
    assert store.share(ADRIEN, LEA, USE, ME, entry=second).id != share.id
    link = store.link(second, LINK_APP, "releves", ME)
    store.unlink(link.id, ME)
    assert store.link(second, LINK_APP, "releves", ME).id != link.id


def test_the_mask_of_an_entry_keeps_its_old_values(store):
    """Après un changement, l'ancienne valeur peut traîner encore (une copie laissée sur une machine, un historique
    distant) : ce qui sert au masque la garde (relecture F du bastion, M10)."""
    entry_id = edf(store)
    store.edit(entry_id, EntryChange(secret=OLD), ME)
    assert {PASSWORD, OLD} <= set(store.unseal_to_mask(entry_id))
