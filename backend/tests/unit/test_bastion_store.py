"""La base du bastion (ADR 0331–0334, ``adapters/bastion/store.py``), sur SQLite, et sur MariaDB par ``--mariadb``.

- **la base** passe à sa révision et la sauvegarde la garde, avec le dossier de ses écrans ;
- **les machines** : une clé pour le code unique chez son propriétaire, un hôte lisible, des routes qui existent (un
  rebond par une machine à soi ou partagée ; un relais sans son numéro, non) ; retirée, elle emporte tout ce qu'elle porte et sa route
  de rebond quitte les autres ;
- **les comptes** (une entrée du coffre, jamais un secret), **les clés d'hôte** (à confirmer, confirmée, changée,
  remplacée — confirmée par une personne, jamais par elle), **les partages**, **les commandes sensibles** ;
- **les sessions et leurs commandes** (le chemin de l'écran, la recherche) ; **les procédures** (proposées, validées
  par une personne ; des commandes changées se revalident) ;
- **ce que la machine dit d'elle** (sa bannière SSH, l'adresse jointe : gardées sa clé d'hôte confirmée, lues en
  système sans rien lancer) ; **comment une commande a été accordée** ; **la place prise** ;
- **garder** : un an pour les sessions et leurs commandes, 90 jours pour les écrans ; **oublier une personne** : ses
  machines partent, ses sessions sur celles des autres restent sous « une personne oubliée ».
"""

from __future__ import annotations

import pytest

from mika.adapters.bastion import store as bastion_store
from mika.adapters.bastion.store import BastionStore
from mika.app import backup, schema
from mika.ports.bastion import (
    ADMIN,
    ALONE,
    ASK,
    CHANGED,
    CHAT,
    CONFIRMED,
    CONNECT,
    DAY_US,
    FORGOTTEN,
    GRANT_THIRTY,
    HER,
    PENDING,
    PROCEDURE,
    PROPOSED,
    REPLACED,
    SPOTTED,
    TERMINAL,
    VALIDATED,
    BastionError,
    CommandDraft,
    MachineChange,
    MachineDraft,
    ProcedureChange,
    ProcedureDraft,
    SessionDraft,
    system_of,
)
from tests.fixtures import backend

NOW = 1_795_000_000_000_000
ADRIEN, LEA = "user_1", "user_2"
FP_A = "SHA256:" + "A" * 43
FP_B = "SHA256:" + "B" * 43


class Clock:
    def __init__(self) -> None:
        self.t = NOW

    def now(self) -> int:
        return self.t


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def store(tmp_path, clock):
    found = BastionStore(backend.target(tmp_path, "bastion"), recordings=tmp_path / "bastion", now=clock.now)
    yield found
    found.close()


def nas(store, owner: str = ADRIEN, **more) -> int:
    return store.add_machine(owner, MachineDraft(name="NAS de la maison", host="NAS.maison.lan.", **more)).id


def session(store, machine: int, *, who: str = ADRIEN, recorded: bool = True, account: int = 0) -> int:
    return store.open_session(SessionDraft(machine=machine, who=who, account=account, user="admin", route="serveur",
                                           origin=TERMINAL, recorded=recorded)).id


@pytest.mark.sqlite_only
def test_the_base_reaches_its_revision_and_the_backup_keeps_it(tmp_path):
    schema.migrate_data(tmp_path)
    engine = schema.targets(tmp_path)["bastion"].engine()
    try:
        assert schema.differences("bastion", engine) == []
    finally:
        engine.dispose()
    assert "bastion.db" in [r["nom"] for r in backup.place(tmp_path)]
    assert "bastion" in backup.FOLDERS


# ── les machines ────────────────────────────────────────────────────────────


def test_a_machine_gets_a_free_key_a_readable_host_and_its_routes(store):
    first = store.machine(nas(store, port=2222, tags=("maison", "maison", " nas "), purpose="photos et sauvegardes"))
    assert (first.key, first.host, first.port, first.tags) == ("nas-de-la-maison", "nas.maison.lan", 2222,
                                                               ("maison", "nas"))
    assert first.routes == ("serveur",) and first.level == "invisible" and first.created == NOW
    second = store.machine(nas(store))
    assert second.key == "nas-de-la-maison-2"
    assert store.by_key(ADRIEN, "nas-de-la-maison").id == first.id
    behind = store.add_machine(ADRIEN, MachineDraft(name="Base", host="[fe80::1]", routes=(f"rebond:{first.id}",)))
    assert behind.host == "fe80::1" and behind.routes == (f"rebond:{first.id}",)
    for bad in (dict(host="ssh://nas"), dict(host="adrien@nas"), dict(host="nas:22"), dict(port=0),
                dict(key="Pas Bien"), dict(key="nas-de-la-maison"), dict(routes=("relais:poste",)),
                dict(routes=("rebond:999",)), dict(routes=()), dict(level="partout")):
        with pytest.raises(BastionError):
            store.add_machine(ADRIEN, MachineDraft(**{"name": "X", "host": "x.lan", **bad}))
    with pytest.raises(BastionError):  # un rebond par la machine d'une autre, qui ne la lui a pas partagée
        store.add_machine(LEA, MachineDraft(name="Y", host="y.lan", routes=(f"rebond:{first.id}",)))
    store.share(first.id, LEA, CONNECT, ADRIEN)
    assert store.add_machine(LEA, MachineDraft(name="Y", host="y.lan", routes=(f"rebond:{first.id}",))).id
    with pytest.raises(BastionError):
        store.edit_machine(first.id, MachineChange(routes=(f"rebond:{first.id}",)))  # par elle-même
    changed = store.edit_machine(first.id, MachineChange(level=ASK, purpose="", key=""))
    assert changed.level == ASK and changed.purpose == "" and changed.key == "nas-de-la-maison"
    assert [m.id for m in store.machines(owner=ADRIEN)] == sorted([first.id, second.id, behind.id],
                                                                   key=lambda i: (store.machine(i).name.casefold(), i))
    assert store.owners() == [ADRIEN, LEA]


def test_a_dropped_machine_takes_everything_and_leaves_the_others_routes(store, tmp_path):
    jump = nas(store)
    behind = store.add_machine(ADRIEN, MachineDraft(name="Base", host="db.lan",
                                                     routes=("serveur", f"rebond:{jump}"))).id
    only = store.add_machine(ADRIEN, MachineDraft(name="Seule", host="s.lan", routes=(f"rebond:{jump}",))).id
    account = store.add_account(jump, "admin", 12).id
    store.saw_host_key(jump, "ssh-ed25519", FP_A)
    store.share(jump, LEA, CONNECT, ADRIEN, account=account)
    store.add_sensitive(jump, "/srv/photos", ADRIEN)
    store.add_procedure(jump, ProcedureDraft("Mises à jour", ("apt update",)), HER)
    sid = session(store, jump)
    store.add_command(CommandDraft(sid, ADRIEN, "ls"))
    screen = store.recording_path(sid)
    screen.parent.mkdir(parents=True)
    screen.write_bytes(b"x")
    assert store.drop_machine(jump) >= 8
    assert store.machine(jump) is None and not screen.exists()
    assert store.accounts(jump) == [] and store.host_keys(jump) == [] and store.shares(machine=jump) == []
    assert store.sensitive_rules(jump) == [] and store.procedures(jump) == [] and store.sessions(machine=jump) == []
    assert store.machine(behind).routes == ("serveur",) and store.machine(only).routes == ("serveur",)
    assert nas(store) > max(jump, behind, only)  # un numéro ne sert qu'une fois


def test_the_local_network_is_opened_by_an_operator_and_closed_again(store):
    mid = nas(store)
    opened = store.open_local(mid, "user_9")
    assert opened.local_open and opened.local_by == "user_9" and opened.local_at == NOW
    closed = store.open_local(mid, "user_9", opened=False)
    assert not closed.local_open and closed.local_by == "" and closed.local_at == 0


# ── comptes, clés d'hôte, partages, commandes sensibles ─────────────────────


def test_accounts_point_to_a_vault_entry_and_are_unique_per_machine(store):
    mid = nas(store)
    admin = store.add_account(mid, "admin", 12, note="le compte de tous les jours")
    root = store.add_account(mid, "root", 13, people_only=True)
    assert (admin.user, admin.entry, root.people_only) == ("admin", 12, True)
    assert store.add_account(mid, "DOMAINE\\adrien", 14).user == "DOMAINE\\adrien"
    for bad in ("admin", "", "deux mots", "x" * 65):
        with pytest.raises(BastionError):
            store.add_account(mid, bad, 1)
    assert [a.id for a in store.accounts_using(12)] == [admin.id] and store.accounts_using(0) == []
    edited = store.edit_account(admin.id, entry=15, people_only=True)
    assert edited.entry == 15 and edited.people_only
    store.share(mid, LEA, CONNECT, ADRIEN, account=root.id)
    assert store.drop_account(root.id) == 2 and store.shares(machine=mid) == []


def test_host_keys_are_confirmed_by_a_person_and_a_new_one_waits(store, clock):
    mid = nas(store)
    assert store.expected_host_key(mid) == ""
    seen = store.saw_host_key(mid, "ssh-ed25519", FP_A)
    assert seen.state == PENDING and seen.seen == NOW
    with pytest.raises(BastionError):
        store.confirm_host_key(mid, FP_A, HER)
    with pytest.raises(BastionError):
        store.confirm_host_key(mid, FP_B, ADRIEN)  # jamais vue
    confirmed = store.confirm_host_key(mid, FP_A, ADRIEN)
    assert confirmed.state == CONFIRMED and confirmed.decided_by == ADRIEN and store.expected_host_key(mid) == FP_A
    clock.t += 10
    assert store.saw_host_key(mid, "ssh-ed25519", FP_A).last_seen == NOW + 10
    other = store.saw_host_key(mid, "ssh-ed25519", FP_B)
    assert other.state == CHANGED and store.expected_host_key(mid) == FP_A
    with pytest.raises(BastionError, match="propriétaire"):
        store.confirm_host_key(mid, FP_B, LEA)  # ADR 0331 : une clé d'hôte se confirme par son propriétaire seul
    store.confirm_host_key(mid, FP_B, ADRIEN)
    states = {k.fingerprint: k.state for k in store.host_keys(mid)}
    assert states == {FP_A: REPLACED, FP_B: CONFIRMED}
    assert store.saw_host_key(mid, "ssh-ed25519", FP_A).state == CHANGED  # l'ancienne qui revient : à confirmer
    assert store.reset_host_key(mid, ADRIEN) and store.expected_host_key(mid) == ""
    assert not store.reset_host_key(mid, ADRIEN)
    with pytest.raises(BastionError):
        store.saw_host_key(mid, "ssh-ed25519", "pas une empreinte")


def test_what_a_machine_says_of_itself_is_kept_once_its_host_key_is_confirmed(store):
    mid = nas(store)
    banner, address = "SSH-2.0-OpenSSH_9.2p1 Debian-2+deb12u3", "192.168.1.10"
    store.saw_host_key(mid, "ssh-ed25519", FP_A, banner=banner, address=address)
    assert (store.machine(mid).banner, store.machine(mid).address) == ("", "")  # pas encore confirmée
    store.confirm_host_key(mid, FP_A, ADRIEN)
    store.saw_host_key(mid, "ssh-ed25519", FP_A, banner=banner + "\x1b[2J", address=address)
    assert (store.machine(mid).banner, store.machine(mid).address) == (banner + "[2J", address)
    store.saw_host_key(mid, "ssh-ed25519", FP_B, banner="SSH-2.0-dropbear_2022.83", address="10.0.0.9")
    assert store.machine(mid).banner == banner + "[2J"  # une autre clé : rien de ce qu'elle dit n'est pris
    store.edit_machine(mid, MachineChange(port=2222))
    assert (store.machine(mid).banner, store.machine(mid).address) == ("", "")  # une autre machine, peut-être


def test_another_address_puts_its_host_keys_back_to_confirm_and_closes_the_local_network(store):
    """ADR 0331 : les secrets du propriétaire ne partent que vers l'hôte qu'il a confirmé. Une autre adresse ou un
    autre port remettent ses clés d'hôte à confirmer (confirmée comme changée) et referment l'ouverture au réseau
    local ; un nom, une description, le même hôte écrit autrement ne touchent à rien."""
    mid = nas(store)
    store.saw_host_key(mid, "ssh-ed25519", FP_A)
    store.confirm_host_key(mid, FP_A, ADRIEN)
    store.saw_host_key(mid, "ssh-ed25519", FP_B)  # changée, en attente
    store.open_local(mid, "user_9")
    store.edit_machine(mid, MachineChange(name="Le NAS", purpose="les photos", host="nas.maison.lan"))
    assert store.expected_host_key(mid) == FP_A and store.machine(mid).local_open
    store.edit_machine(mid, MachineChange(host="evil.example.net"))
    keys = {k.fingerprint: (k.state, k.decided_by) for k in store.host_keys(mid)}
    assert keys == {FP_A: (PENDING, ""), FP_B: (PENDING, "")} and store.expected_host_key(mid) == ""
    m = store.machine(mid)
    assert (m.local_open, m.local_by, m.local_at) == (False, "", 0)
    store.confirm_host_key(mid, FP_A, ADRIEN)
    store.open_local(mid, "user_9")
    store.edit_machine(mid, MachineChange(port=2222))
    assert store.expected_host_key(mid) == "" and not store.machine(mid).local_open


def test_a_procedure_goes_back_to_proposed_when_its_account_changes(store):
    """ADR 0333 : valider porte sur ses commandes et le compte sous lequel elle part. La validation fige ce compte ;
    changer son identifiant ou son secret, ou le retirer, ramène la procédure à « proposée »."""
    mid = nas(store)
    first = store.add_account(mid, "deploy", 12).id
    other = store.add_account(mid, "backup", 13).id
    proc = store.add_procedure(mid, ProcedureDraft("Sauvegarde", ("borg create",)), HER).id
    valid = store.validate_procedure(proc, ADRIEN, account=first)
    assert valid.state == VALIDATED and valid.account == first
    store.edit_account(other, user="sauvegarde")  # un autre compte : rien ne bouge
    store.edit_account(first, note="sudo limité")
    assert store.procedure(proc).state == VALIDATED
    store.edit_account(first, user="root")
    p = store.procedure(proc)
    assert p.state == PROPOSED and p.validated_by == "" and p.validated_at == 0
    store.validate_procedure(proc, ADRIEN, account=first)
    store.edit_account(first, entry=99)
    assert store.procedure(proc).state == PROPOSED
    store.validate_procedure(proc, ADRIEN, account=first)
    assert store.drop_account(first)
    assert store.procedure(proc).state == PROPOSED


@pytest.mark.parametrize("bad", ["NAS\x1b[2J", "NAS\x07", "NAS\u009b31m", "NAS\nclé d'hôte vérifiée"])
def test_a_control_character_has_no_place_in_what_others_read(store, bad):
    """Un nom, un compte, une raison passent dans le terminal d'autres personnes : aucun caractère de contrôle (une
    séquence effacerait ou réécrirait leur écran). Une description garde ses retours à la ligne."""
    with pytest.raises(BastionError, match="contrôle"):
        store.add_machine(ADRIEN, MachineDraft(name=bad, host="nas.lan"))
    mid = nas(store)
    with pytest.raises(BastionError, match="contrôle"):
        store.edit_machine(mid, MachineChange(name=bad))
    with pytest.raises(BastionError):
        store.add_account(mid, bad, 12)
    assert store.edit_machine(mid, MachineChange(purpose="les photos\nne pas toucher /srv")).purpose.count("\n") == 1


@pytest.mark.parametrize(("banner", "system"), [
    ("SSH-2.0-OpenSSH_9.2p1 Debian-2+deb12u3", "Debian 12"),
    ("SSH-2.0-OpenSSH_9.6p1 Ubuntu-3ubuntu13.5", "Ubuntu 24.04"),
    ("SSH-2.0-OpenSSH_9.2p1 Raspbian-2+deb12u3", "Raspberry Pi OS"),
    ("SSH-2.0-OpenSSH_9.9", "OpenSSH 9.9"),  # Fedora, Arch, Alpine : leur nom n'y est pas
    ("SSH-2.0-dropbear_2022.83", "Dropbear 2022.83"),
    ("SSH-2.0-OpenSSH_for_Windows_9.5", "Windows"),
    ("", ""),
    ("pas une bannière", ""),
])
def test_the_system_is_read_from_the_banner_alone(banner, system):
    assert system_of(banner) == system


def test_shares_and_sensitive_rules(store):
    mid = nas(store)
    with pytest.raises(BastionError):
        store.share(mid, ADRIEN, CONNECT, ADRIEN)
    with pytest.raises(BastionError):
        store.share(mid, LEA, "tout", ADRIEN)
    first = store.share(mid, LEA, CONNECT, ADRIEN)
    again = store.share(mid, f"personne:{LEA}", ADMIN, ADRIEN)
    assert again.id == first.id and store.shared_level(mid, LEA) == ADMIN and store.shared_level(mid, "x") == ""
    assert [s.machine for s in store.shares(person=LEA)] == [mid]
    assert store.unshare(first.id) and not store.unshare(first.id)
    added = store.add_sensitive(mid, "  podman   system reset ", ADRIEN, why="efface les conteneurs")
    assert added.pattern == "podman system reset" and not added.removed
    assert store.add_sensitive(mid, "podman system reset", ADRIEN).id == added.id
    removed = store.add_sensitive(mid, "reboot", ADRIEN, removed=True)
    assert removed.removed
    for bad, gone in (("", False), ("", True), ("x" * 201, True)):
        with pytest.raises(BastionError):
            store.add_sensitive(mid, bad, ADRIEN, removed=gone)
    assert [r.pattern for r in store.sensitive_rules(mid)] == ["podman system reset", "reboot"]
    assert store.drop_sensitive(added.id) and [r.pattern for r in store.sensitive_rules(mid)] == ["reboot"]


# ── sessions, commandes, procédures ─────────────────────────────────────────


def test_sessions_and_their_commands(store, clock, tmp_path):
    mid = nas(store)
    account = store.add_account(mid, "admin", 12).id
    sid = session(store, mid, account=account)
    opened = store.session(sid)
    assert opened.ended == 0 and opened.recording == f"2026/11/{sid}.cast.gz"
    assert store.recording_path(sid) == tmp_path / "bastion" / "2026" / "11" / f"{sid}.cast.gz"
    assert store.account(account).used == NOW
    rebound = store.open_session(SessionDraft(machine=mid, who=HER, account=account, user="admin", route="serveur",
                                              origin=CHAT, via_session=sid))
    assert rebound.via_session == sid and rebound.recording == "" and store.recording_path(rebound.id) is None
    for bad in (dict(origin="ailleurs"), dict(route="relais"), dict(account=999), dict(via_session=999),
                dict(user="deux mots")):
        with pytest.raises(BastionError):
            store.open_session(SessionDraft(**{"machine": mid, "who": ADRIEN, "account": 0, "user": "admin",
                                               "route": "serveur", "origin": TERMINAL, **bad}))
    clock.t += 1
    written = store.add_command(CommandDraft(sid, HER, "systemctl restart nginx", sensitive=("reboot",)))
    store.add_command(CommandDraft(sid, ADRIEN, "ls -la /srv", source=SPOTTED))
    done = store.finish_command(written.id, exit_status=0, duration_us=1500, output="x" * 70_000)
    assert done.exit_status == 0 and len(done.output) < 64_100 and "caractères coupés" in done.output
    assert [c.text for c in store.commands(session=sid)] == ["ls -la /srv", "systemctl restart nginx"]
    assert [c.text for c in store.commands(machine=mid, text="NGINX")] == ["systemctl restart nginx"]
    assert [c.text for c in store.commands(who=HER)] == ["systemctl restart nginx"]
    assert store.commands(text="50%_") == []
    closed = store.close_session(sid, exits=(0, 1), closed_by=ADRIEN, reason="fini")
    assert closed.ended == NOW + 1 and closed.exits == (0, 1) and closed.reason == "fini"
    assert store.close_session(sid, exits=(2,)).ended == NOW + 1
    assert [s.id for s in store.sessions(opened=True)] == [rebound.id]
    assert [s.id for s in store.sessions(machine=mid, opened=False)] == [sid]
    assert [s.id for s in store.sessions(who=HER)] == [rebound.id]


def test_procedures_are_validated_by_a_person_and_revalidated_when_changed(store):
    mid = nas(store)
    account = store.add_account(mid, "admin", 12).id
    proposed = store.add_procedure(mid, ProcedureDraft("Mises à jour", (" apt update ", "", "apt upgrade -y"),
                                                       daily_at=6 * 60, why="chaque matin"), HER)
    assert proposed.state == PROPOSED and proposed.proposed_by == HER and proposed.steps == ("apt update",
                                                                                             "apt upgrade -y")
    with pytest.raises(BastionError):
        store.validate_procedure(proposed.id, HER)
    valid = store.validate_procedure(proposed.id, ADRIEN)
    assert valid.state == VALIDATED and valid.validated_by == ADRIEN and valid.validated_at == NOW
    renamed = store.edit_procedure(proposed.id, ProcedureChange(name="MàJ", daily_at=-1), ADRIEN)
    assert renamed.state == VALIDATED and renamed.daily_at is None
    changed = store.edit_procedure(proposed.id, ProcedureChange(steps=("apt update", "reboot")), HER)
    assert changed.state == PROPOSED and changed.validated_by == "" and changed.proposed_by == HER
    store.validate_procedure(proposed.id, ADRIEN)
    assert store.edit_procedure(proposed.id, ProcedureChange(account=account), ADRIEN).state == PROPOSED
    store.validate_procedure(proposed.id, ADRIEN)
    assert store.withdraw_procedure(proposed.id, ADRIEN).state == PROPOSED
    for bad in (ProcedureDraft("", ("ls",)), ProcedureDraft("X", ()), ProcedureDraft("X", ("ls",), daily_at=1440),
                ProcedureDraft("X", ("ls",), account=999), ProcedureDraft("X", ("ls",) * 51)):
        with pytest.raises(BastionError):
            store.add_procedure(mid, bad, ADRIEN)
    assert [p.name for p in store.procedures(mid)] == ["MàJ"]
    assert store.drop_procedure(proposed.id) and store.procedure(proposed.id) is None


# ── garder, oublier ─────────────────────────────────────────────────────────


def test_sessions_are_kept_a_year_and_screens_ninety_days(store, clock):
    mid = nas(store)

    def screen(sid: int) -> None:
        path = store.recording_path(sid)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"ecran")

    old = session(store, mid)
    screen(old)
    store.add_command(CommandDraft(old, ADRIEN, "ls"))
    store.close_session(old)
    clock.t += 200 * DAY_US
    middle = session(store, mid)
    screen(middle)
    store.close_session(middle)
    clock.t += 10 * DAY_US
    never_closed = session(store, mid, recorded=False)
    clock.t += 200 * DAY_US
    recent = session(store, mid)
    screen(recent)
    old_path, middle_path, recent_path = (store.recording_path(i) for i in (old, middle, recent))
    purged = store.purge()
    assert (purged.sessions, purged.commands, purged.screens) == (1, 1, 2)
    assert store.session(old) is None and not old_path.exists() and store.commands(session=old) == []
    assert store.session(middle).recording == "" and not middle_path.exists()
    assert store.recording_path(middle) is None
    assert store.session(never_closed) is not None  # moins d'un an depuis son début
    assert store.session(recent).recording and recent_path.exists()
    clock.t += 200 * DAY_US
    assert store.purge().sessions == 2  # celle jamais fermée part un an après son début


def test_a_command_says_how_it_was_granted_and_the_room_taken_is_counted(store):
    mine, hers = nas(store), nas(store, LEA)
    sid = session(store, mine)
    path = store.recording_path(sid)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * 300)
    thirty = store.add_command(CommandDraft(sid, HER, "uptime", grant=GRANT_THIRTY))
    plain = store.add_command(CommandDraft(sid, ADRIEN, "ls", grant="n'importe"))
    store.finish_command(plain.id, exit_status=0, duration_us=1, output="12345")
    assert (thirty.grant, plain.grant) == (GRANT_THIRTY, "")
    session(store, hers, who=LEA, recorded=False)
    mine_used = store.footprint(owner=ADRIEN)
    assert (mine_used.sessions, mine_used.commands, mine_used.screens, mine_used.screens_bytes) == (1, 2, 1, 300)
    assert mine_used.rows_bytes >= len("uptime") + len("ls") + len("12345")
    every = store.footprint()
    assert (every.sessions, every.commands, every.screens) == (2, 2, 1)
    assert store.footprint(owner="personne").sessions == 0


def test_forgetting_a_person_takes_her_machines_and_keeps_her_sessions_elsewhere(store, tmp_path):
    hers = nas(store, LEA)
    lea_screen_session = session(store, hers, who=LEA)
    mine = nas(store, ADRIEN)
    store.share(mine, LEA, ADMIN, ADRIEN)
    store.share(hers, ADRIEN, CONNECT, LEA)
    store.open_local(mine, LEA)
    store.saw_host_key(mine, "ssh-ed25519", FP_A)
    store.confirm_host_key(mine, FP_A, ADRIEN)
    assert store.reset_host_key(mine, LEA)  # la remettre à confirmer : ce que fait l'opérateur, dans la console
    store.add_sensitive(mine, "/srv", LEA)
    proc = store.add_procedure(mine, ProcedureDraft("Sauvegarde", ("borg create",)), LEA).id
    store.validate_procedure(proc, LEA)
    sid = session(store, mine, who=LEA)
    store.add_command(CommandDraft(sid, LEA, "ls", granted_by=LEA))
    store.close_session(sid, closed_by=LEA)
    assert store.recording_path(lea_screen_session) is not None
    assert store.forget_now(LEA) > 0
    assert store.machine(hers) is None and store.sessions(machine=hers) == [] and store.shares(person=LEA) == []
    kept = store.session(sid)
    assert kept.who == FORGOTTEN and kept.closed_by == FORGOTTEN
    command = store.commands(session=sid)[0]
    assert command.who == FORGOTTEN and command.granted_by == FORGOTTEN
    assert store.machine(mine).local_by == FORGOTTEN
    assert store.host_keys(mine)[0].decided_by == FORGOTTEN
    assert store.sensitive_rules(mine)[0].actor == FORGOTTEN
    p = store.procedure(proc)
    assert p.proposed_by == FORGOTTEN and p.validated_by == FORGOTTEN
    assert store.forget_now(LEA) == 0 and store.forget_now(HER) == 0 and store.forget_now(FORGOTTEN) == 0



def test_forgetting_is_all_or_nothing(store, monkeypatch):
    """Une panne au milieu de l'oubli ne laisse pas un oubli à moitié fait : ses machines restent, à oublier de
    nouveau."""
    hers = nas(store, LEA)
    mine = nas(store, ADRIEN)
    store.share(mine, LEA, CONNECT, ADRIEN)

    def broken(*_a, **_k):
        raise RuntimeError("panne au milieu")

    monkeypatch.setattr(bastion_store, "update", broken)
    with pytest.raises(RuntimeError):
        store.forget_now(LEA)
    assert store.machine(hers) is not None and store.shares(person=LEA) != []

async def test_forget_runs_off_the_loop(store):
    nas(store, LEA)
    assert await store.forget(f"personne:{LEA}") >= 1 and store.machines(owner=LEA) == []


def test_the_level_of_a_machine_is_one_of_four(store):
    mid = nas(store, level=ALONE)
    assert store.machine(mid).level == ALONE
    session_id = store.open_session(SessionDraft(machine=mid, who=HER, account=0, user="admin", route="serveur",
                                                 origin=PROCEDURE)).id
    assert store.session(session_id).origin == PROCEDURE
