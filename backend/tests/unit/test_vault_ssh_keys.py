"""La sorte « Clé SSH » du coffre et sa catégorie « Serveurs » (ADR 0332), sur SQLite, et sur MariaDB par
``--mariadb``.

- **générer** une clé (Ed25519) ou **en importer** une (OpenSSH, PEM, chiffrée ou non) : elle ne se tape pas ; sa clé
  publique se lit comme une ligne d'``authorized_keys``, son empreinte comme ``ssh-keygen -l`` ; sa clé privée et sa
  phrase de passe restent scellées, ne s'ouvrent que par ``unseal_ssh_key`` (une ligne d'historique) ;
- **« Serveurs »** naît au premier besoin, Mika « sur ton accord » ; une entrée ``root`` y naît invisible ; renommée,
  elle se retrouve ; supprimée, elle renaît ;
- **le coffre ne perd rien** : une base d'avant passe à la nouvelle révision, ses entrées intactes.
"""

from __future__ import annotations

import base64

import asyncssh
import pytest
import sqlalchemy as sa
from alembic import command
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from mika.adapters.vault import VaultStore, sshkeys
from mika.app import schema
from mika.app.settings import SecretBox
from mika.ports.vault import (
    ASK,
    CREATED,
    HEALTH_OLD,
    IMPORTED,
    INVISIBLE,
    KIND_WORDS,
    KINDS,
    OLD_US,
    SENT,
    SERVERS_ROLE,
    SSH_KEY,
    Act,
    EntryChange,
    EntryDraft,
    VaultError,
)
from tests.fixtures import backend

NOW = 1_795_000_000_000_000
ADRIEN = "user_1"
ME = Act(ADRIEN, "web")
BASTION = Act("elle", "bastion")
PHRASE = "phrase-de-passe-temoin-5"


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


def encrypted_pem() -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.BestAvailableEncryption(PHRASE.encode())).decode()


def test_a_generated_key_lands_in_servers_with_its_public_key_and_fingerprint(store):
    entry = store.generate_ssh_key(ADRIEN, "Clé du NAS", ME, login="admin")
    assert entry.kind == SSH_KEY and KIND_WORDS[SSH_KEY] == "Clé SSH" and SSH_KEY not in KINDS
    assert entry.public_key.startswith("ssh-ed25519 AAAA") and entry.public_key.endswith(" cle-du-nas")
    assert entry.fingerprint.startswith("SHA256:") and not entry.has_passphrase and entry.strength == ""
    servers = store.category(entry.category)
    assert (servers.name, servers.role, servers.level, servers.icon) == ("Serveurs", SERVERS_ROLE, ASK, "server")
    assert entry.level is None  # celui de « Serveurs » : sur ton accord
    assert "BEGIN" not in repr(entry)
    private, phrase = store.unseal_ssh_key(entry.id, BASTION, host="nas.maison.lan")
    assert phrase == "" and asyncssh.import_private_key(private).get_fingerprint("sha256") == entry.fingerprint
    used, made = store.history(entry.id)[:2]
    assert (used.action, used.host, used.who) == (SENT, "nas.maison.lan", "elle") and made.action == CREATED
    assert store.generate_ssh_key(ADRIEN, "Autre", ME, comment="mika@nas").public_key.endswith(" mika@nas")


def test_a_generated_key_may_be_rsa_and_carry_a_passphrase_sealed_beside_it(store, tmp_path):
    entry = store.generate_ssh_key(ADRIEN, "Vieille box", ME, login="admin", kind=sshkeys.RSA, passphrase=PHRASE)
    assert entry.public_key.startswith("ssh-rsa AAAA") and entry.public_key.endswith(" vieille-box")
    assert entry.has_passphrase
    private, phrase = store.unseal_ssh_key(entry.id, BASTION, host="box.lan")
    assert phrase == PHRASE and "BEGIN OPENSSH PRIVATE KEY" in private
    key = asyncssh.import_private_key(private, PHRASE)
    assert key.get_fingerprint("sha256") == entry.fingerprint and key.pyca_key.key_size == sshkeys.RSA_BITS
    with pytest.raises(asyncssh.KeyImportError):  # chiffrée : sans sa phrase, elle ne s'ouvre pas
        asyncssh.import_private_key(private)
    assert "RSA" in store.history(entry.id)[-1].detail.upper()
    plain = store.generate_ssh_key(ADRIEN, "Sans phrase", ME, kind=sshkeys.ED25519)
    assert not plain.has_passphrase and store.unseal_ssh_key(plain.id, BASTION, host="x.lan")[1] == ""
    with pytest.raises(VaultError):
        store.generate_ssh_key(ADRIEN, "DSA", ME, kind="dsa")
    if not backend.active():
        assert PHRASE.encode() not in (tmp_path / "vault.db").read_bytes()


def test_root_is_born_invisible_in_servers_unless_told_otherwise(store):
    root = store.generate_ssh_key(ADRIEN, "Root du NAS", ME, login="root")
    assert root.level == INVISIBLE
    told = store.generate_ssh_key(ADRIEN, "Root voulu", ME, login="root", level=ASK)
    assert told.level == ASK
    elsewhere = store.generate_ssh_key(ADRIEN, "Root ailleurs", ME, login="root", category=0)
    assert elsewhere.level is None and elsewhere.category == 0
    typed = store.create(ADRIEN, EntryDraft("Mot de passe root", login="root", secret="s3cret-root-42",
                                            category=root.category), ME)
    assert typed.level == INVISIBLE
    moved = store.create(ADRIEN, EntryDraft("Admin", login="admin", secret="s3cret-admin-42"), ME)
    assert store.edit(moved.id, EntryChange(category=root.category, login="root"), ME).level == INVISIBLE


def test_the_servers_category_is_found_again_renamed_and_reborn_when_dropped(store):
    store.seed_categories(ADRIEN)
    first = store.servers_category(ADRIEN)
    assert store.servers_category(ADRIEN).id == first.id
    store.edit_category(first.id, name="Mes machines")
    assert store.servers_category(ADRIEN).id == first.id
    store.drop_category(first.id)
    store.add_category(ADRIEN, "Serveurs")  # une catégorie à soi qui porte déjà le nom
    again = store.servers_category(ADRIEN)
    assert again.id != first.id and again.name == "Serveurs (2)" and again.role == SERVERS_ROLE
    assert sum(1 for c in store.categories(ADRIEN) if c.role == SERVERS_ROLE) == 1


def test_an_imported_key_keeps_its_passphrase_sealed(store, tmp_path):
    pem = encrypted_pem()
    entry = store.import_ssh_key(ADRIEN, "Clé RSA", pem, ME, passphrase=PHRASE, login="deploy")
    assert entry.has_passphrase and entry.public_key.startswith("ssh-rsa ")
    assert entry.fingerprint == asyncssh.import_private_key(pem, PHRASE).get_fingerprint("sha256")
    private, phrase = store.unseal_ssh_key(entry.id, BASTION, host="git.lan")
    assert phrase == PHRASE and private.strip() == pem.strip()
    assert set(store.unseal_to_mask(entry.id)) >= {private, PHRASE}
    assert store.unseal(entry.id, ME, part="passphrase") == PHRASE
    if backend.active():
        return
    data = (tmp_path / "vault.db").read_bytes()
    assert PHRASE.encode() not in data and b"PRIVATE KEY" not in data


def test_an_unreadable_key_writes_nothing(store):
    before = store.categories(ADRIEN)
    pem = encrypted_pem()
    small = rsa.generate_private_key(public_exponent=65537, key_size=1024).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    for text, phrase in ((pem, ""), (pem, "fausse"), ("pas une clé", ""), (small, ""),
                         ("-----BEGIN OPENSSH PRIVATE KEY-----\nAAAA\n-----END OPENSSH PRIVATE KEY-----", "")):
        with pytest.raises(VaultError):
            store.import_ssh_key(ADRIEN, "X", text, ME, passphrase=phrase)
    assert store.entries(ADRIEN) == [] and store.categories(ADRIEN) == before


def test_an_ec_key_is_imported_and_its_history_says_so(store):
    key = ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption()).decode()
    entry = store.import_ssh_key(ADRIEN, "Clé EC", key, ME)
    assert entry.public_key.startswith("ecdsa-sha2-nistp256 ") and not entry.has_passphrase
    [line] = store.history(entry.id)
    assert line.action == IMPORTED and line.detail == "clé SSH ecdsa-sha2-nistp256"


def test_a_key_is_not_typed_and_has_no_2fa(store):
    entry = store.generate_ssh_key(ADRIEN, "Clé", ME)
    with pytest.raises(VaultError):
        store.create(ADRIEN, EntryDraft("Clé tapée", kind=SSH_KEY, secret="-----BEGIN"), ME)
    with pytest.raises(VaultError):
        store.edit(entry.id, EntryChange(secret="une autre"), ME)
    with pytest.raises(VaultError):
        store.edit(entry.id, EntryChange(totp="JBSWY3DPEHPK3PXP"), ME)
    with pytest.raises(VaultError):
        store.unseal_ssh_key(store.create(ADRIEN, EntryDraft("Mdp", secret="x-12345678"), ME).id, BASTION)
    copy = store.duplicate(entry.id, ME)
    assert (copy.kind, copy.public_key, copy.fingerprint) == (SSH_KEY, entry.public_key, entry.fingerprint)
    renamed = store.edit(entry.id, EntryChange(name="Clé du NAS", login="admin"), ME)
    assert renamed.name == "Clé du NAS" and renamed.public_key == entry.public_key


def test_a_key_is_never_old_nor_weak_for_the_health_check(store, clock):
    entry = store.generate_ssh_key(ADRIEN, "Clé", ME)
    clock.t += OLD_US + 1
    assert HEALTH_OLD not in store.health(ADRIEN).get(entry.id, ())


def test_the_public_key_reads_like_ssh_keygen():
    made = sshkeys.generate("poste")
    assert sshkeys.fingerprint_of(made.public_key) == made.fingerprint
    assert sshkeys.load(made.private).fingerprint == made.fingerprint
    with pytest.raises(VaultError):
        sshkeys.fingerprint_of("ssh-ed25519")


@pytest.mark.sqlite_only
def test_a_vault_from_before_loses_nothing(tmp_path, box):
    target = backend.target(tmp_path, "vault")
    target.ensure()
    engine = target.engine()
    cfg = schema._config("vault")
    try:
        with engine.connect() as conn:
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "d41c7e9a2b58")
            conn.commit()
        categories = sa.table("categories", *(sa.column(c) for c in ("id", "owner", "name", "icon", "color", "level",
                                                                     "position", "created")))
        entries = sa.table("entries", *(sa.column(c) for c in (
            "id", "owner", "key", "kind", "name", "category", "login", "sites", "secret", "notes", "totp", "favorite",
            "level", "strength", "revision", "created", "updated", "changed", "twin", "icon")))
        with engine.begin() as conn:
            conn.execute(sa.insert(categories).values(id=1, owner=ADRIEN, name="Personnel", icon="user",
                                                      color="indigo", level="connait", position=1, created=1))
            conn.execute(sa.insert(entries).values(
                id=1, owner=ADRIEN, key="edf", kind="login", name="EDF", category=1, login="adrien", sites='["edf.fr"]',
                secret=box.seal("valeur-d-avant-77"), notes="", totp="", favorite=True, level="", strength="forte",
                revision=1, created=1, updated=1, changed=1, twin=0, icon="bolt"))
        schema.migrate("vault", engine)
        assert schema.differences("vault", engine) == []
    finally:
        engine.dispose()
    store = VaultStore(target, box, now=lambda: NOW)
    try:
        edf = store.by_key(ADRIEN, "edf")
        assert (edf.name, edf.login, edf.sites, edf.favorite, edf.icon) == ("EDF", "adrien", ("edf.fr",), True, "bolt")
        assert edf.public_key == "" and not edf.has_passphrase
        assert store.unseal(edf.id, ME) == "valeur-d-avant-77"
        assert [(c.name, c.role) for c in store.categories(ADRIEN)] == [("Personnel", "")]
        assert store.servers_category(ADRIEN).role == SERVERS_ROLE
    finally:
        store.close()


def _with_rounds(text: str, rounds: int) -> str:
    """La même clé OpenSSH chiffrée, l'en-tête réécrit pour demander ``rounds`` tours de bcrypt (rien n'est calculé)."""
    raw = bytearray(base64.b64decode("".join(line for line in text.splitlines() if not line.startswith("-----"))))
    at = len(b"openssh-key-v1\x00")
    for _ in range(2):  # le chiffrement, la dérivation
        at += 4 + int.from_bytes(raw[at:at + 4], "big")
    salt = int.from_bytes(raw[at + 4:at + 8], "big")
    raw[at + 8 + salt:at + 12 + salt] = rounds.to_bytes(4, "big")
    body = base64.b64encode(bytes(raw)).decode()
    lines = [body[i:i + 70] for i in range(0, len(body), 70)]
    return "\n".join(["-----BEGIN OPENSSH PRIVATE KEY-----", *lines, "-----END OPENSSH PRIVATE KEY-----", ""])


def test_a_key_that_would_take_too_long_to_open_is_refused_unopened(store):
    """Celui qui importe la clé choisit le coût de bcrypt (jusqu'à 2³²−1 tours) : au-delà du plafond, refusée avant
    de l'ouvrir — sur la boucle du serveur, elle l'aurait figé (relecture F, I2 des surfaces)."""
    key = ec.generate_private_key(ec.SECP256R1())
    text = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH,
                             serialization.BestAvailableEncryption(PHRASE.encode())).decode()
    with pytest.raises(VaultError, match="tours"):
        store.import_ssh_key(ADRIEN, "Clé lente", _with_rounds(text, sshkeys.BCRYPT_ROUNDS_MAX + 1), ME,
                             passphrase=PHRASE)
    assert store.entries(ADRIEN) == []
    assert store.import_ssh_key(ADRIEN, "Clé", text, ME, passphrase=PHRASE).has_passphrase
