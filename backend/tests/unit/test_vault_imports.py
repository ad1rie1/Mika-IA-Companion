"""L'import du coffre (ADR 0329) : chaque lecteur sur un petit fichier d'exemple (``tests/fixtures/vault/``), un
``.kdbx`` fabriqué par ``pykeepass``, puis l'aperçu et l'import dans un coffre.

- **KeePass** : ses groupes, ses champs protégés scellés, son code 2FA ; la corbeille laissée ; un mauvais mot de
  passe refusé ; sans ``pykeepass``, l'import le dit ;
- **Bitwarden** (JSON) : ses dossiers, une note sécurisée, un champ caché scellé ; une carte et une identité
  laissées ; un export chiffré refusé ;
- **les CSV** (Chrome et Edge, Firefox, Bitwarden, KeePassXC, 1Password) reconnus à leur en-tête ; un CSV inconnu
  refusé ; seuls les sites ``http``, ``https`` ou sans schéma gardés ;
- **l'aperçu** dit les groupes, les doublons et les codes 2FA ; **l'import** range les groupes dans des catégories
  (existante, neuve, aucune, ou pas du tout), garde ou laisse les doublons, et pose le niveau de Mika voulu.
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from pykeepass import create_database

from mika.adapters.vault import KeePassMissing, VaultStore, imports
from mika.app.settings import SecretBox
from mika.ports.vault import (
    BITWARDEN,
    BITWARDEN_CSV,
    CHROME,
    FIREFOX,
    IMPORTED,
    INVISIBLE,
    KEEP_BOTH,
    KEEPASS,
    KEEPASSXC,
    KNOWS,
    NOTE,
    ONEPASSWORD,
    SHOW,
    SKIP,
    Act,
    EntryDraft,
    GroupPlan,
    ImportPlan,
    VaultError,
    effective_level,
)
from tests.fixtures import backend

FILES = Path(__file__).resolve().parents[1] / "fixtures" / "vault"
NOW = 1_795_000_000_000_000
ADRIEN = "user_1"
ME = Act(ADRIEN, "web")


def _file(name: str) -> bytes:
    return (FILES / name).read_bytes()


@pytest.fixture
def store(tmp_path):
    found = VaultStore(backend.target(tmp_path, "vault"), SecretBox(Fernet.generate_key()), now=lambda: NOW)
    yield found
    found.close()


def kdbx(password: str = "mot-de-passe-du-fichier") -> bytes:
    """Un petit fichier KeePass : un groupe « Banque », une entrée à la racine avec un code 2FA et des champs en plus,
    une entrée à la corbeille."""
    buf = io.BytesIO()
    kp = create_database(buf, password=password)
    bank = kp.add_group(kp.root_group, "Banque")
    kp.add_entry(bank, "Crédit Agricole", "81204977", "730519", url="https://www.credit-agricole.fr")
    entry = kp.add_entry(kp.root_group, "GitHub", "qwartz", "Gh7$yT2k!Nm8vB", url="https://github.com/login",
                         notes="clé de secours dans le tiroir",
                         otp="otpauth://totp/GitHub:qwartz?secret=JBSWY3DPEHPK3PXP&issuer=GitHub")
    entry.set_custom_property("Question", "Nom du chat ?")
    entry.set_custom_property("PIN", "4471", protect=True)
    gone = kp.add_entry(kp.root_group, "Ancien", "x", "y")
    kp.trash_entry(gone)
    out = io.BytesIO()
    kp.save(out)
    return out.getvalue()


# ── les lecteurs ──


def test_keepass_reads_its_groups_fields_and_code_and_leaves_the_bin():
    data = kdbx()
    batch = imports.read(data, password="mot-de-passe-du-fichier")
    assert batch.source == KEEPASS and batch.skipped == 1
    by_name = {e.name: e for e in batch.entries}
    assert set(by_name) == {"Crédit Agricole", "GitHub"}
    assert by_name["Crédit Agricole"].group == "Banque" and by_name["Crédit Agricole"].sites == ("www.credit-agricole.fr",)
    github = by_name["GitHub"]
    assert (github.group, github.login, github.secret, github.notes) == ("", "qwartz", "Gh7$yT2k!Nm8vB",
                                                                       "clé de secours dans le tiroir")
    assert github.totp.startswith("otpauth://totp/") and github.changed > 0
    assert {(f.name, f.value, f.sealed) for f in github.fields} == {("Question", "Nom du chat ?", False),
                                                                    ("PIN", "4471", True)}
    with pytest.raises(VaultError, match="refusé"):
        imports.read(data, password="pas le bon")


def test_a_keepass_file_that_asks_too_much_to_open_is_refused_before_it_is_opened(monkeypatch):
    """M6 (relecture du lot G, « à vérifier par un test ») : ``pykeepass`` dérive la clé avec les réglages du fichier —
    un ``.kdbx`` de quelques kilo-octets qui demande 4 Go à Argon2 aurait fait tuer le serveur. Son en-tête est lu
    d'abord, et ce qui dépasse les bornes est refusé sans rien calculer ; un fichier ordinaire passe."""
    data = kdbx()
    assert imports.kdf_costs(data)["M"] <= imports.ARGON2_MEMORY_MAX  # ce que pose KeePass d'ordinaire
    tag = bytes([0x05]) + (1).to_bytes(4, "little") + b"M" + (8).to_bytes(4, "little")
    at = data.index(tag) + len(tag)
    greedy = data[:at] + (4 * 1024 ** 3).to_bytes(8, "little") + data[at + 8:]
    opened: list[bool] = []
    monkeypatch.setattr(imports.pykeepass, "PyKeePass", lambda *a, **k: opened.append(True))
    with pytest.raises(VaultError, match="trop de calcul"):
        imports.read(greedy, password="mot-de-passe-du-fichier")
    assert opened == []
    tag = bytes([0x05]) + (1).to_bytes(4, "little") + b"I" + (8).to_bytes(4, "little")
    at = data.index(tag) + len(tag)
    with pytest.raises(VaultError, match="trop de calcul"):
        imports.read(data[:at] + (10 ** 6).to_bytes(8, "little") + data[at + 8:], password="x")


def test_without_pykeepass_the_import_says_so(monkeypatch):
    monkeypatch.setattr(imports, "pykeepass", None)
    with pytest.raises(KeePassMissing, match="pykeepass"):
        imports.read(imports.KDBX_SIGNATURE + b"\x00" * 64, password="x")


def test_bitwarden_reads_logins_and_notes_and_leaves_cards():
    batch = imports.read(_file("bitwarden.json"))
    assert batch.source == BITWARDEN and batch.skipped == 2
    edf, bank, note = batch.entries
    assert (edf.group, edf.name, edf.login, edf.secret, edf.favorite) == ("Perso/Maison", "EDF", "compte@example.org",
                                                                         "Kq7!vR2m#Lx9wT", True)
    assert edf.sites == ("espace-client.edf.fr",)  # l'application Android n'est pas un site
    assert edf.totp.startswith("otpauth://") and edf.notes == "Contrat Tempo" and edf.changed > 0
    assert [(f.name, f.sealed) for f in edf.fields] == [("N° de client", False), ("Code confidentiel", True)]
    assert (bank.group, bank.sites) == ("Banque", ("credit-agricole.fr",))
    assert (note.kind, note.secret, note.notes) == (NOTE, "4 8 1 5 #", "")
    with pytest.raises(VaultError, match="chiffré"):
        imports.read(b'{"encrypted": true, "items": []}')
    with pytest.raises(VaultError):
        imports.read(b'{"pas": "bitwarden"}')


def test_each_csv_is_known_by_its_header():
    chrome = imports.read(_file("chrome.csv"))
    assert chrome.source == CHROME and chrome.skipped == 1
    assert [(e.name, e.login, e.sites) for e in chrome.entries] == [
        ("github.com", "qwartz", ("github.com",)), ("www.amazon.fr", "compte@example.org", ("www.amazon.fr",))]
    assert chrome.entries[1].notes == "ancien compte"

    firefox = imports.read(_file("firefox.csv"))
    assert firefox.source == FIREFOX
    assert [(e.name, e.secret) for e in firefox.entries] == [("leboncoin.fr", "soleil2019"),
                                                             ("accounts.firefox.com", "Ff9#kL2p!Qz7")]
    assert firefox.entries[0].changed == 1_600_000_000_000_000

    bitwarden = imports.read(_file("bitwarden.csv"))
    assert bitwarden.source == BITWARDEN_CSV
    fnac, wifi = bitwarden.entries
    assert (fnac.group, fnac.favorite, fnac.sites) == ("Achats", True, ("www.fnac.com",))
    assert [(f.name, f.value) for f in fnac.fields] == [("Carte fidélité", "1234")]
    assert (wifi.kind, wifi.secret) == (NOTE, "mot-de-passe-du-wifi")

    keepassxc = imports.read(_file("keepassxc.csv"))
    assert keepassxc.source == KEEPASSXC
    assert [(e.group, e.name, bool(e.totp)) for e in keepassxc.entries] == [("Réseaux", "Instagram", True),
                                                                            ("", "LinkedIn", False)]

    onepassword = imports.read(_file("1password.csv"))
    assert onepassword.source == ONEPASSWORD
    assert [(e.group, e.name, e.favorite) for e in onepassword.entries] == [("Famille", "Netflix", True),
                                                                            ("", "Strava", False)]


def test_one_malformed_address_does_not_sink_the_whole_import(store):
    """M1 (relecture du lot G) : une URL abîmée (« https://[bad ») ou une graine 2FA malformée dans un export ne le
    fait pas échouer en entier : l'entrée vient sans le site, sans la graine."""
    data = (b"name,url,username,password,note,totp\n"
            b"Cassee,https://[bad,qwartz,Gh7$yT2k!Nm8vB,,otpauth://[x\n"
            b"Bonne,https://exemple.fr/login,adrien,Moreau.Lille59,,\n")
    batch = imports.read(data)
    assert [(e.name, e.sites) for e in batch.entries] == [("Cassee", ()), ("Bonne", ("exemple.fr",))]
    done = store.apply_import("user_1", batch, ImportPlan(), Act("user_1", "web"))
    assert len(done.created) == 2


def test_an_unknown_file_is_refused_in_words():
    for data in (b"a,b,c\n1,2,3\n", b"", b"\xff\xfe\x00garbage"):
        with pytest.raises(VaultError):
            imports.read(data)


# ── l'aperçu et l'import ──


def test_the_preview_says_groups_duplicates_and_codes(store):
    store.create(ADRIEN, EntryDraft(name="EDF déjà là", login="Compte@Example.org", sites=("espace-client.edf.fr",)),
                 ME)
    store.create(ADRIEN, EntryDraft(name="Code du portail", kind=NOTE, secret="autre"), ME)
    batch = imports.read(_file("bitwarden.json"))
    seen = store.preview_import(ADRIEN, batch)
    assert (seen.source, seen.total, seen.totp, seen.skipped) == (BITWARDEN, 3, 1, 2)
    assert [(g.name, g.count, g.totp) for g in seen.groups] == [("Perso/Maison", 1, 1), ("Banque", 1, 0), ("", 1, 0)]
    assert [(d.index, d.name) for d in seen.duplicates] == [(0, "EDF déjà là"), (2, "Code du portail")]
    assert "Kq7!vR2m#Lx9wT" not in repr(seen)


def test_the_import_follows_its_plan(store):
    perso = store.add_category(ADRIEN, "Personnel", level=KNOWS)
    twin = store.create(ADRIEN, EntryDraft(name="EDF déjà là", login="compte@example.org", sites=("edf.fr",
                                                                                                "espace-client.edf.fr")),
                        ME).id
    batch = imports.read(_file("bitwarden.json"))
    plan = ImportPlan(groups={"Perso/Maison": GroupPlan(category=perso.id), "Banque": GroupPlan(create="Banque"),
                              "": GroupPlan(skip=True)}, duplicates=SHOW, level=INVISIBLE)
    done = store.apply_import(ADRIEN, batch, plan, ME)
    assert len(done.created) == 2 and len(done.categories) == 1 and done.duplicates == 1 and done.skipped == 1
    edf, bank = (store.entry(i) for i in done.created)
    assert (edf.category, edf.twin, edf.favorite, edf.has_totp) == (perso.id, twin, True, True)
    assert effective_level(edf.level, perso.level) == INVISIBLE  # la catégorie la connaît, l'import la cache
    made = store.category(done.categories[0])
    assert (made.name, made.level, bank.category, bank.level) == ("Banque", INVISIBLE, made.id, None)
    assert [(h.action, h.detail) for h in store.history(edf.id)] == [(IMPORTED, BITWARDEN)]
    assert store.unseal(edf.id, ME) == "Kq7!vR2m#Lx9wT"
    assert [f.sealed for f in edf.fields] == [False, True]
    assert edf.changed < NOW  # la date de la source


def test_duplicates_are_skipped_or_kept_both(store):
    store.create(ADRIEN, EntryDraft(name="GitHub", login="qwartz", sites=("github.com",)), ME)
    batch = imports.read(_file("chrome.csv"))
    skipped = store.apply_import(ADRIEN, batch, ImportPlan(duplicates=SKIP), ME)
    assert len(skipped.created) == 1 and skipped.duplicates == 1
    both = store.apply_import(ADRIEN, batch, ImportPlan(duplicates=KEEP_BOTH), ME)
    assert len(both.created) == 2 and all(store.entry(i).twin == 0 for i in both.created)
    assert sorted(e.key for e in store.entries(ADRIEN)) == ["github", "github-com", "www-amazon-fr",
                                                            "www-amazon-fr-2"]
    with pytest.raises(VaultError):
        store.apply_import(ADRIEN, batch, ImportPlan(duplicates="fusionner"), ME)
