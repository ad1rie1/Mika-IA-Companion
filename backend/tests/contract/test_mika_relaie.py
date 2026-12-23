"""« Mika relaie » de bout en bout (ADR 0392) : le vrai exécutable (Go) branché à la vraie porte ``/api/relais``, la
vraie base du bastion, et la machine SSH des tests jointe à travers lui. Sans ``go`` sur la machine, ils se sautent."""

from __future__ import annotations

import asyncio
import io
import os
import shutil
import zipfile

import pytest

from mika.adapters.bastion.store import BastionStore
from mika.adapters.ssh.client import AsyncSshClient
from mika.adapters.web.gate import new_key, token_digest
from mika.app.domains.bastion import relay_kit
from mika.app.domains.bastion.relays import Relays
from mika.ports.bastion import RELAY_AWAY
from mika.ports.relays import KEY_PREFIX, PING, SCAN, MeasureDraft, RelayAway
from mika.ports.ssh import Login, Target, Unreachable
from mika.sim.clock import SimClock
from tests.fixtures import backend
from tests.fixtures.mika import AFTERNOON
from tests.fixtures.relays import GO, relaie, running, served, until
from tests.fixtures.ssh_servers import PASSWORD, USER, serve_machines

pytestmark = pytest.mark.skipif(GO is None, reason="go n'est pas installé : l'exécutable ne se construit pas")
LEA = "user_2"


@pytest.fixture(scope="session")
def binary(tmp_path_factory):
    return relaie(tmp_path_factory.mktemp("relaie"))


@pytest.fixture
def store(tmp_path):
    clock = SimClock(AFTERNOON)
    s = BastionStore(backend.target(tmp_path, "bastion"), now=clock.now)
    yield s
    s.close()


def declared(store: BastionStore) -> tuple[int, str]:
    key = new_key(KEY_PREFIX)
    return store.add_relay(LEA, "Chez mes parents", token_digest(key)).id, key


async def test_the_program_connects_and_ssh_goes_through_it(tmp_path, store, binary):
    relay, key = declared(store)
    relays = Relays(store, SimClock(AFTERNOON))
    relays.watch(store)
    async with serve_machines(tmp_path / "ssh") as m, served(relays) as url, \
            running(binary, url, key, tmp_path / "home") as proc:
        await until(lambda: relays.since(relay))
        told = store.relay(relay)
        conn = await AsyncSshClient().connect(Target(m.a.host, m.a.port), Login(USER, password=PASSWORD),
                                              relays.route(relay), host_key=m.a.fingerprint)
        try:
            ran = await conn.run("echo bonjour")
            # bien plus que le crédit d'une connexion, dans chaque sens : il se rend en route, rien ne se perd
            files, data = await conn.files(), os.urandom(1_000_000)
            await files.write("/gros", data)
            back = await files.read("/gros")
            streams = relays.streams(relay)
        finally:
            await conn.close()
        await until(lambda: relays.streams(relay) == 0)
        with pytest.raises(Unreachable):
            await AsyncSshClient().connect(Target(m.a.host, 1), Login(USER, password=PASSWORD), relays.route(relay),
                                           host_key=m.a.fingerprint)
        assert proc.returncode is None
    assert "bonjour" in ran.output and ran.exit_status == 0
    assert back == data and streams == 1
    assert told.hostname and "/" in told.system and told.address == "127.0.0.1" and told.seen
    assert key not in repr(told)


async def test_it_pings_and_scans(tmp_path, store, binary):
    relay, key = declared(store)
    relays = Relays(store, SimClock(AFTERNOON))
    async with serve_machines(tmp_path / "ssh") as m, served(relays) as url, \
            running(binary, url, key, tmp_path / "home"):
        await until(lambda: relays.since(relay))
        ping = await relays.measure(MeasureDraft(relay, PING, LEA, ("127.0.0.1", "nulle-part.invalid"), count=2))
        scan = await relays.measure(MeasureDraft(relay, SCAN, LEA, ("127.0.0.1",), ports=(1, m.a.port)))
    here, nowhere = sorted(ping.seen, key=lambda h: h.host)
    assert not ping.refused and ping.ended
    assert here.address == "127.0.0.1" and here.sent == 2 and here.received == 2
    assert nowhere.host == "nulle-part.invalid" and nowhere.received == 0 and nowhere.why == "unknown_host"
    (host,) = scan.seen
    assert [p.port for p in host.ports] == [m.a.port] and host.ports[0].banner.startswith("SSH-2.0-")
    assert store.measures(relay=relay)[0] == scan and scan.tried == 1


async def test_a_removed_relay_is_cut_and_does_not_come_back(tmp_path, store, binary):
    relay, key = declared(store)
    relays = Relays(store, SimClock(AFTERNOON))
    relays.watch(store)
    async with served(relays) as url, running(binary, url, key, tmp_path / "home") as proc:
        await until(lambda: relays.since(relay))
        store.drop_relay(relay)
        code = await asyncio.wait_for(proc.wait(), 15)
        with pytest.raises(RelayAway):
            await relays.route(relay).create_connection(asyncio.Protocol, "127.0.0.1", 22)
    assert code == 2 and not relays.since(relay)


async def test_a_key_nobody_gave_is_refused(tmp_path, store, binary):
    relay, _ = declared(store)
    relays = Relays(store, SimClock(AFTERNOON))
    async with served(relays) as url, running(binary, url, new_key(KEY_PREFIX), tmp_path / "home") as proc:
        code = await asyncio.wait_for(proc.wait(), 15)
        away = await relays.measure(MeasureDraft(relay, PING, LEA, ("127.0.0.1",)))
    assert code == 2 and not (tmp_path / "home" / "config.json").exists()
    assert away.refused == RELAY_AWAY and away.ended


async def test_the_same_key_elsewhere_takes_the_place(tmp_path, store, binary):
    relay, key = declared(store)
    relays = Relays(store, SimClock(AFTERNOON))
    async with served(relays) as url, running(binary, url, key, tmp_path / "un") as first:
        await until(lambda: relays.since(relay))
        async with running(binary, url, key, tmp_path / "deux") as second:
            code = await asyncio.wait_for(first.wait(), 15)
            ping = await relays.measure(MeasureDraft(relay, PING, LEA, ("127.0.0.1",), count=1))
            assert second.returncode is None
    assert code == 3 and ping.seen and not ping.refused


async def test_the_kit_connects_by_itself(tmp_path, store, binary):
    """Le zip de la console ou de la commande, décompressé puis lancé sans rien taper : il lit sa configuration à côté."""
    dist, home = tmp_path / "dist", tmp_path / "home"
    dist.mkdir()
    shutil.copy(binary, dist / relay_kit.SYSTEMS["linux"].built)
    relay, key = declared(store)
    relays = Relays(store, SimClock(AFTERNOON))
    async with served(relays) as url:
        data = relay_kit.packed(store.relay(relay), key, system="linux", server=url, owner="Léa", her="Nour", dist=dist)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            z.extractall(tmp_path)
        program = tmp_path / relay_kit.FOLDER / "mika-relaie"
        program.chmod(0o755)  # ``extractall`` perd les droits ; ``unzip`` les rend
        proc = await asyncio.create_subprocess_exec(
            str(program), stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT, env={"HOME": str(home), "LANG": "fr_FR.UTF-8"})
        try:
            await until(lambda: relays.since(relay))
        finally:
            proc.terminate()
            said = (await proc.communicate())[0].decode()
    assert "Relais « Chez mes parents », pour Léa." in said and key not in said
    assert not home.exists()  # sa clé reste dans son dossier : rien n'est recopié dans le compte
