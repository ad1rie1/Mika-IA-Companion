"""L'identifiant d'un compte du bastion vient de son entrée du coffre (ADR 0342) : la connexion le lit là, les comptes
suivent une entrée que le coffre vient d'écrire, et Mika ne part pas sur un identifiant que personne n'a revu."""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet

from mika.adapters.bastion.store import BastionStore
from mika.adapters.vault import VaultStore
from mika.app.domains.bastion.hands import Hands, Refusal
from mika.app.domains.bastion.sessions import MemorySessions
from mika.app.settings import SecretBox
from mika.ports.bastion import HER, NO_LOGIN, VALIDATED, MachineDraft, ProcedureDraft
from mika.ports.vault import VIA_WEB, Act, EntryChange, EntryDraft
from mika.sim.clock import SimClock
from tests.fixtures import backend

LEA = "user_2"
START = 1_795_000_000_000_000


@pytest.fixture
def world(tmp_path):
    clock = SimClock(START)
    vault = VaultStore(backend.target(tmp_path, "vault"), SecretBox(Fernet.generate_key()), now=clock.now)
    store = BastionStore(backend.target(tmp_path, "bastion"), recordings=tmp_path / "bastion", now=clock.now)
    hands = Hands(store, vault, MemorySessions(), clock, her=lambda: "Mika")
    yield store, vault, hands
    store.close()
    vault.close()


def _account(store, vault, login: str = "deploy"):
    me = Act(LEA, VIA_WEB)
    entry = vault.create(LEA, EntryDraft(name="Le VPS", key="vps", login=login, secret="mdp-du-vps-77"), me)
    machine = store.add_machine(LEA, MachineDraft(name="VPS", key="vps", host="vps.example.org"))
    return machine, store.add_account(machine.id, login, entry.id), entry


def test_the_connection_reads_the_login_in_the_vault(world):
    store, vault, hands = world
    machine, account, entry = _account(store, vault)
    assert hands.login(machine, account, Act(LEA, VIA_WEB)).user == "deploy"
    vault.edit(entry.id, EntryChange(login=""), Act(LEA, VIA_WEB))
    with pytest.raises(Refusal) as refused:  # une entrée sans identifiant ne connecte personne
        hands.login(machine, store.account(account.id), Act(LEA, VIA_WEB))
    assert refused.value.code == NO_LOGIN


def test_a_login_changed_while_no_one_listened_is_followed_but_not_by_her(world):
    """Le coffre changé sans que le bastion l'entende (serveur arrêté) : le reflet suit à la connexion, la procédure
    validée se revalide ; une personne se connecte avec le nouveau, Mika non."""
    store, vault, hands = world
    machine, account, entry = _account(store, vault)
    proc = store.add_procedure(machine.id, ProcedureDraft("Mises à jour", ("apt update",), account=account.id), LEA)
    assert store.validate_procedure(proc.id, LEA).state == VALIDATED
    vault.edit(entry.id, EntryChange(login="ops"), Act(LEA, VIA_WEB))
    with pytest.raises(Refusal) as refused:
        hands.login(machine, account, Act(HER, "bastion"))
    assert refused.value.code == NO_LOGIN
    assert store.account(account.id).user == "ops" and store.procedure(proc.id).state != VALIDATED
    assert hands.login(machine, store.account(account.id), Act(HER, "bastion")).user == "ops"  # revu : elle part

    vault.edit(entry.id, EntryChange(login="root"), Act(LEA, VIA_WEB))
    assert hands.login(machine, store.account(account.id), Act(LEA, VIA_WEB)).user == "root"


def test_the_accounts_of_a_written_entry_follow_its_login(world):
    store, vault, hands = world
    machine, account, entry = _account(store, vault)
    vault.edit(entry.id, EntryChange(login="ops"), Act(LEA, VIA_WEB))
    assert hands.follow_vault([entry.id]) == 1 and store.account(account.id).user == "ops"
    assert hands.follow_vault([entry.id]) == 0  # déjà suivi
    other = vault.create(LEA, EntryDraft(name="Sauvegarde", key="backup", login="backup", secret="mdp-de-backup-77"),
                         Act(LEA, VIA_WEB))
    store.add_account(machine.id, "backup", other.id)
    vault.edit(entry.id, EntryChange(login="backup"), Act(LEA, VIA_WEB))
    assert hands.follow_vault([entry.id]) == 0 and store.account(account.id).user == "ops"  # déjà pris sur la machine
