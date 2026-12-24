"""Les relais dans la base du bastion, ce qui se demande à l'un d'eux, et ``mika relais`` (ADR 0392).

- **la base** ne garde que l'empreinte d'une clé ; un relais n'est qu'à une personne, et seules ses machines passent par
  lui ; retiré (ou sa personne oubliée), sa route quitte les machines et ses mesures partent ; ce qu'un appareil dit de
  lui est nettoyé et borné ; une mesure se garde le temps d'une session ;
- **ce qui se demande** : des adresses, des noms, un réseau s'il est privé, bornés ;
- **par où passer** : les routes dans leur ordre, un relais débranché cède la place ;
- **la commande**, serveur arrêté : déclarer, changer la clé, attacher à une machine, détacher, retirer.
- **le zip** : le programme, sa configuration et un mode d'emploi, rien d'autre ; refusé avant tout geste si le
  programme n'est pas construit ou si l'adresse laisserait passer la clé en clair.
"""

from __future__ import annotations

import argparse
import io
import json
import zipfile

import pytest

from mika.adapters.bastion.store import BastionStore
from mika.adapters.web.gate import token_digest
from mika.app import cli, schema
from mika.app.cli.accounts import account_command
from mika.app.domains.bastion import relay_kit
from mika.app.domains.bastion.cli import relays_command
from mika.ports.bastion import (
    ALONE,
    ASK,
    CONNECT,
    CUT,
    DAY_US,
    FORGOTTEN,
    HER,
    BastionError,
    MachineChange,
    MachineDraft,
)
from mika.ports.relays import (
    KIND_WORDS,
    KINDS,
    PING,
    RELAYS_MAX,
    SCAN,
    SERVICES,
    MeasureDraft,
    OpenPort,
    RelayChange,
    Seen,
    ping_targets,
    ports_text,
    scan_ports,
    scan_targets,
    way_to,
)
from tests.fixtures.mika import build
from tests.unit.test_bastion_store import ADRIEN, LEA, NOW, clock, store  # noqa: F401 — fixtures partagées


def relay(store, owner: str = ADRIEN, name: str = "La maison", key: str = "mkr_a", **more) -> int:  # noqa: F811
    return store.add_relay(owner, name, token_digest(key), **more).id


def machine(store, owner: str = ADRIEN, name: str = "NAS", **more) -> int:  # noqa: F811
    return store.add_machine(owner, MachineDraft(name=name, host="nas.lan", **more)).id


# ── la base ──


def test_a_relay_is_found_by_the_digest_of_its_key_alone(store):  # noqa: F811
    first = store.relay(relay(store, purpose="le réseau de la maison"))
    assert (first.key, first.level, first.seen, first.created) == ("la-maison", ASK, 0, NOW)
    assert store.relay_by_digest(token_digest("mkr_a")).id == first.id
    assert store.relay_by_digest("mkr_a") is None and store.relay_by_digest("") is None
    store.rekey_relay(first.id, token_digest("mkr_b"))
    assert store.relay_by_digest(token_digest("mkr_a")) is None
    assert store.relay_by_digest(token_digest("mkr_b")).id == first.id
    second = store.relay(relay(store, key="mkr_c"))
    assert second.key == "la-maison-2" and store.relay(relay(store, LEA, key="mkr_d")).key == "la-maison"
    assert [r.id for r in store.relays(owner=ADRIEN)] == [first.id, second.id] and len(store.relays()) == 3
    edited = store.edit_relay(first.id, RelayChange(name="Chez moi", level=ALONE, key=""))
    assert (edited.name, edited.key, edited.level, edited.purpose) == ("Chez moi", "chez-moi", ALONE,
                                                                       "le réseau de la maison")
    for bad in (dict(name=" "), dict(level="partout"), dict(key="Pas Bien"), dict(key="la-maison-2")):
        with pytest.raises(BastionError):
            store.edit_relay(first.id, RelayChange(**bad))
    with pytest.raises(BastionError):
        store.edit_relay(999, RelayChange(name="x"))


def test_a_person_has_a_bounded_number_of_relays(store):  # noqa: F811
    for i in range(RELAYS_MAX):
        relay(store, key=f"mkr_{i}")
    with pytest.raises(BastionError, match="trop de relais"):
        relay(store, key="mkr_de_trop")
    assert relay(store, LEA, key="mkr_lea")


def test_a_machine_only_goes_through_a_relay_of_its_owner(store):  # noqa: F811
    mine, hers = relay(store), relay(store, LEA, key="mkr_lea")
    first = machine(store, routes=(f"relais:{mine}", "serveur"))
    assert store.machine(first).routes == (f"relais:{mine}", "serveur")
    only = machine(store, name="Pi", routes=(f"relais:{mine}",))
    for bad in (f"relais:{hers}", "relais:999", "relais:maison"):
        with pytest.raises(BastionError):
            store.edit_machine(first, MachineChange(routes=(bad,)))
    store.share(first, LEA, CONNECT, ADRIEN)
    store.drop_relay(mine)
    assert store.machine(first).routes == ("serveur",) and store.machine(only).routes == ("serveur",)
    assert store.drop_relay(mine) == 0 and store.relay(hers)


def test_a_relay_number_is_not_the_beginning_of_another(store):  # noqa: F811
    """Retirer le relais 1 ne touche pas une machine qui passe par le relais 10."""
    numbers = [relay(store, key=f"mkr_{i}") for i in range(12)]
    longer = next(n for n in numbers if any(str(n) != str(k) and str(n).startswith(str(k)) for k in numbers))
    shorter = next(k for k in numbers if k != longer and str(longer).startswith(str(k)))
    m = machine(store, routes=(f"relais:{longer}",))
    store.drop_relay(shorter)
    assert store.machine(m).routes == (f"relais:{longer}",)


def test_a_measure_keeps_clean_bounded_words_and_goes_with_its_relay(store, clock):  # noqa: F811
    r = relay(store)
    draft = MeasureDraft(relay=r, kind=SCAN, who=HER, person=ADRIEN, granted_by=ADRIEN, grant="carte",
                         targets=("192.168.7.0/24",), ports=(22, 80))
    opened = store.open_measure(draft)
    assert not opened.ended and [m.id for m in store.measures(opened=True)] == [opened.id]
    clock.t += 3_000_000
    seen = Seen("192.168.7.20", name="nas\u001b[2J\n" + "x" * 900, ms=-1, ports=(OpenPort(22, "SSH\u0000-2.0" + "y" * 900),))
    done = store.close_measure(opened.id, seen=[seen] * 2000, tried=254, refused="pas un code")
    assert (done.ended, done.tried, done.refused, done.who, done.grant) == (clock.t, 254, "", HER, "carte")
    assert len(done.seen) == 1024 and len(done.seen[0].name) <= 253 and len(done.seen[0].ports[0].banner) <= 200
    assert not any(c in done.seen[0].name + done.seen[0].ports[0].banner for c in "\u001b\n\u0000")
    assert done.seen[0].ms == 0 and store.measure(opened.id) == done
    with pytest.raises(BastionError):
        store.open_measure(MeasureDraft(relay=r, kind="traceroute", who=HER, targets=("a",)))
    store.drop_relay(r)
    assert store.measure(opened.id) is None and store.measures() == []
    with pytest.raises(BastionError):
        store.close_measure(opened.id)


def test_measures_are_kept_as_long_as_sessions(store, clock):  # noqa: F811
    r = relay(store)
    old = store.open_measure(MeasureDraft(relay=r, kind=PING, who=ADRIEN, targets=("a",)))
    store.close_measure(old.id, refused=CUT)
    clock.t += 300 * DAY_US
    new = store.open_measure(MeasureDraft(relay=r, kind=PING, who=ADRIEN, targets=("a",)))
    clock.t += 100 * DAY_US
    store.purge()
    assert [m.id for m in store.measures(relay=r)] == [new.id]


def test_forgetting_a_person_takes_her_relays_and_hides_her_elsewhere(store):  # noqa: F811
    hers, his = relay(store, LEA, key="mkr_lea"), relay(store)
    store.open_measure(MeasureDraft(relay=hers, kind=PING, who=LEA, targets=("a",)))
    kept = store.open_measure(MeasureDraft(relay=his, kind=PING, who=HER, person=LEA, granted_by=LEA, targets=("a",)))
    store.forget_now(LEA)
    assert [r.id for r in store.relays()] == [his] and [m.id for m in store.measures()] == [kept.id]
    assert (store.measure(kept.id).person, store.measure(kept.id).granted_by) == (FORGOTTEN, FORGOTTEN)


# ── ce qui se demande, et par où passer ──


def test_what_is_asked_is_judged_before_leaving():
    assert ping_targets(["NAS.lan.", "nas.lan", " 192.168.7.1 "]) == ("nas.lan", "192.168.7.1")
    assert scan_targets(["192.168.7.5/24", "8.8.8.8", "nas.lan", ""]) == ("192.168.7.0/24", "8.8.8.8", "nas.lan")
    assert scan_ports("80, 22,8000-8002") == (22, 80, 8000, 8001, 8002) and scan_ports("") == tuple(SERVICES)
    assert ports_text((22, 80, 8000, 8001, 8002)) == "22, 80, 8000-8002" and set(KIND_WORDS) == set(KINDS)
    for bad in ([], [" "], ["a b"], ["http://nas"], [f"h{i}" for i in range(65)]):
        with pytest.raises(BastionError):
            ping_targets(bad)
    # un réseau d'Internet, trop grand, illisible, ou trop d'un coup
    for bad in ([], ["8.8.8.0/24"], ["10.0.0.0/8"], ["192.168.7.0/33"], ["fe80::/10"], ["2001:4860::/120"],
                ["192.168.0.0/22", "192.168.9.1"], [f"h{i}" for i in range(33)]):
        with pytest.raises(BastionError):
            scan_targets(bad)
    for bad in ("0", "70000", "80-22", "http", "1-2000", "22;80"):
        with pytest.raises(BastionError):
            scan_ports(bad)


def test_a_disconnected_relay_gives_way_to_the_next_route():
    plugged = {3: 1}
    since = lambda n: plugged.get(n, 0)  # noqa: E731
    assert way_to(("relais:3", "serveur"), since) == 3 and way_to(("serveur", "relais:3"), since) == 0
    assert way_to(("relais:4", "serveur"), since) == 0 and way_to(("relais:4", "relais:3"), since) == 3
    assert way_to(("relais:4", "rebond:2"), since) == 4  # seul, il dira qu'il n'est pas branché
    assert way_to(("rebond:2",), since) is None


# ── la commande ──


def _parsed(monkeypatch, data, *argv: str) -> argparse.Namespace:
    """Ce que l'analyseur de ``mika`` comprend de ces mots."""
    caught: list[argparse.Namespace] = []
    monkeypatch.setattr("mika.app.domains.bastion.cli._run_relays", lambda args: caught.append(args) or 0)
    assert cli.main(["--data", str(data), "relais", *argv]) == 0
    return caught[0]


async def test_the_command_declares_attaches_and_removes(tmp_path, monkeypatch):
    kernel = build(tmp_path, lambda _req: "")[0]
    await kernel.mind.boot()
    await kernel.mind.close()

    async def run(*argv: str) -> dict:
        return await relays_command(tmp_path, _parsed(monkeypatch, tmp_path, *argv))

    assert (await run("creer", "personne", "La maison"))["error"] == "aucun compte « personne »"
    me = str((await account_command(tmp_path, argparse.Namespace(
        username="adrien", password="un-mot-de-passe-long", operator=True, full_name="")))["person_id"])
    made = await run("creer", "adrien", "La maison", "--niveau", "seule")
    key, number = made["clé de branchement"], made["relais"]["numéro"]
    assert key.startswith("mkr_") and made["relais"]["à"] == me and made["relais"]["niveau"] == "seule"
    base = BastionStore(schema.targets(tmp_path)["bastion"])
    try:
        assert base.relay_by_digest(token_digest(key)).id == number
        m = base.add_machine(me, MachineDraft(name="NAS", host="nas.lan"))
        assert key not in str(await run("lister"))
        assert (await run("attacher", str(number), "nas"))["routes"] == [f"relais:{number}", "serveur"]
        assert (await run("lister", "--compte", "adrien"))["relais"][0]["machines"] == ["nas"]
        assert (await run("detacher", str(number), "nas"))["routes"] == ["serveur"]
        assert (await run("attacher", str(number), "nas", "--seul"))["routes"] == [f"relais:{number}"]
        assert not (await run("detacher", str(number), "nas"))["ok"]
        assert not (await run("attacher", str(number), "inconnue"))["ok"]
        fresh = (await run("cle", str(number)))["clé de branchement"]
        assert base.relay_by_digest(token_digest(key)) is None and base.relay_by_digest(token_digest(fresh))
        assert (await run("retirer", str(number)))["ok"] and base.machine(m.id).routes == ("serveur",)
        assert not (await run("retirer", str(number)))["ok"]
    finally:
        base.close()


# ── le zip ──


@pytest.fixture
def built(tmp_path, monkeypatch):
    """Les programmes construits pour Windows et un PC Linux, pas pour un Mac."""
    folder = tmp_path / "dist"
    folder.mkdir()
    for system in ("windows", "linux"):
        (folder / relay_kit.SYSTEMS[system].built).write_bytes(f"programme {system}".encode())
    monkeypatch.setattr(relay_kit, "DIST", folder)
    return folder


def test_a_kit_holds_the_program_its_key_and_whose_it_is(store, built):  # noqa: F811
    mine = store.relay(relay(store))

    def opened(system: str) -> zipfile.ZipFile:
        return zipfile.ZipFile(io.BytesIO(relay_kit.packed(mine, "mkr_a", system=system, her="Nour", owner="Léa Martin",
                                                           server="https://mika.exemple.fr/chat")))

    z = opened("windows")
    assert z.namelist() == [f"mika-relaie/{x}" for x in ("mika-relaie.exe", "mika-relaie.json", "LISEZ-MOI.txt")]
    assert z.read("mika-relaie/mika-relaie.exe") == b"programme windows"
    assert json.loads(z.read("mika-relaie/mika-relaie.json")) == {
        "serveur": "https://mika.exemple.fr", "cle": "mkr_a", "relais": "La maison", "pour": "Léa Martin"}
    said = z.read("mika-relaie/LISEZ-MOI.txt").decode("utf-8-sig")
    assert "La maison — Léa Martin\r\n" in said and "Nour" in said and "mkr_a" not in said
    modes = {i.filename.split("/")[1]: i.external_attr >> 16 & 0o777 for i in opened("linux").infolist()}
    assert modes == {"mika-relaie": 0o755, "mika-relaie.json": 0o600, "LISEZ-MOI.txt": 0o644}
    assert relay_kit.filename(mine, "windows") == "mika-relaie-la-maison-windows.zip"


def test_a_kit_that_would_not_work_is_refused(built):
    assert relay_kit.available() == ("windows", "linux")
    assert relay_kit.ready("windows", "mika.exemple.fr:8443") == "https://mika.exemple.fr:8443"
    assert relay_kit.ready("linux", "http://192.168.1.4:8001") == "http://192.168.1.4:8001"
    assert relay_kit.ready("linux", "http://[::1]:8001/") == "http://[::1]:8001"
    for bad in ("", "https://", "ftp://mika.exemple.fr", "https://moi:secret@mika.exemple.fr", "https://a b", "https://a:x"):
        with pytest.raises(BastionError, match="se lit"):
            relay_kit.ready("windows", bad)
    with pytest.raises(BastionError, match="en clair"):
        relay_kit.ready("windows", "http://mika.exemple.fr")
    with pytest.raises(BastionError, match="pas construit"):
        relay_kit.ready("mac", "https://mika.exemple.fr")
    with pytest.raises(BastionError, match="inconnu"):
        relay_kit.ready("amiga", "https://mika.exemple.fr")


async def test_the_command_writes_a_kit_instead_of_showing_the_key(tmp_path, monkeypatch, built):
    kernel = build(tmp_path, lambda _req: "")[0]
    await kernel.mind.boot()
    await kernel.mind.close()
    await account_command(tmp_path, argparse.Namespace(username="adrien", password="un-mot-de-passe-long", operator=True,
                                                       full_name=""))

    async def run(*argv: str) -> dict:
        return await relays_command(tmp_path, _parsed(monkeypatch, tmp_path, *argv))

    out, again = tmp_path / "maison.zip", tmp_path / "neuve.zip"
    there = ("--serveur", "https://mika.exemple.fr")
    # refusé avant tout geste : aucun relais n'est déclaré
    assert not (await run("creer", "adrien", "La maison", "--zip", str(out)))["ok"]
    assert not (await run("creer", "adrien", "La maison", "--zip", str(out), "--systeme", "mac", *there))["ok"]
    assert (await run("lister"))["relais"] == [] and not out.exists()

    made = await run("creer", "adrien", "La maison", "--zip", str(out), *there)
    key = json.loads(zipfile.ZipFile(out).read("mika-relaie/mika-relaie.json"))["cle"]
    assert made["zip"] == str(out) and key.startswith("mkr_") and key not in str(made)
    assert out.stat().st_mode & 0o777 == 0o600
    number = str(made["relais"]["numéro"])
    assert not (await run("cle", number, "--zip", str(out), *there))["ok"]  # il existe déjà : la clé ne change pas
    base = BastionStore(schema.targets(tmp_path)["bastion"])
    try:
        assert base.relay_by_digest(token_digest(key))
        assert (await run("cle", number, "--zip", str(again), *there))["ok"]
        fresh = json.loads(zipfile.ZipFile(again).read("mika-relaie/mika-relaie.json"))["cle"]
        assert base.relay_by_digest(token_digest(key)) is None and base.relay_by_digest(token_digest(fresh))
    finally:
        base.close()
