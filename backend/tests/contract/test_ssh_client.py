"""Le client SSH du bastion (ADR 0331), contre deux vraies machines SSH lancées dans le processus des tests
(``tests/fixtures/ssh_servers.py`` : asyncssh, sans réseau).

- **la clé d'hôte** : inconnue ou changée, la connexion est refusée et l'empreinte vue revient ; confirmée, elle passe ;
- **les routes** : ``serveur`` suit la règle des adresses (ADR 0228) et ne joint le réseau local que si on le lui
  permet ; ``rebond`` joint une machine qu'on ne voit que par une autre ;
- **les comptes** : un mot de passe, une clé ; un refus se dit sans le secret ;
- **une commande** : son code de sortie, l'erreur standard mêlée, l'entrée standard, son délai, sa sortie bornée au
  début et à la fin, et masquée avant tout (``hide``) ;
- **un shell** avec pty, redimensionné ; **SFTP** : lire, écrire en gardant l'ancien à côté, ses droits compris.
"""

from __future__ import annotations

import asyncio
import base64
import ipaddress
import logging
import stat
import time

import asyncssh
import pytest

from mika.adapters.ssh import client as ssh_client
from mika.adapters.ssh.client import KEPT_SUFFIX, AsyncSshClient, AsyncSshConnection, AsyncSshFiles
from mika.adapters.ssh.routes import ServerRoute
from mika.app.logs import configure_logging
from mika.contracts.bastion import MASK, reference, substitute_command
from mika.ports.ssh import (
    AuthFailed,
    HostKeyChanged,
    HostKeySeen,
    HostKeyUnknown,
    Login,
    RemoteFileError,
    RouteRefused,
    SshMissing,
    Target,
    Unreachable,
)
from tests.fixtures.ssh_servers import PASSWORD, USER, serve_machines

PUBLIC = ipaddress.ip_address("93.184.216.34")
PRIVATE = ipaddress.ip_address("10.0.0.7")


@pytest.fixture
async def machines(tmp_path):
    async with serve_machines(tmp_path) as found:
        yield found


def local_route() -> ServerRoute:
    """La route serveur, le réseau local permis (un opérateur), sans lire les adresses de cette machine."""
    return ServerRoute(local_ok=True, local=(), server_ports=())


async def open_a(m, *, host_key: str | None = None, login: Login | None = None):
    return await AsyncSshClient().connect(Target(m.a.host, m.a.port), login or Login(USER, password=PASSWORD),
                                          local_route(), host_key=m.a.fingerprint if host_key is None else host_key)


# ── la clé d'hôte ───────────────────────────────────────────────────────────


async def test_an_unknown_host_key_is_refused_and_the_key_seen_comes_back(machines):
    with pytest.raises(HostKeyUnknown) as caught:
        await open_a(machines, host_key="")
    assert caught.value.seen.fingerprint == machines.a.fingerprint
    assert caught.value.seen.algorithm == "ssh-ed25519"


async def test_a_confirmed_key_connects_and_a_changed_one_is_refused(machines):
    conn = await open_a(machines)
    assert conn.host_key.fingerprint == machines.a.fingerprint and not conn.closed
    await conn.close()
    old = machines.b.fingerprint  # une autre clé que celle de A : ce qui était confirmé avant
    with pytest.raises(HostKeyChanged) as caught:
        await open_a(machines, host_key=old)
    assert caught.value.expected == old and caught.value.seen.fingerprint == machines.a.fingerprint
    assert PASSWORD not in str(caught.value)


# ── les routes ──────────────────────────────────────────────────────────────


async def test_the_server_route_reaches_the_local_network_only_when_allowed(machines):
    closed = ServerRoute(local=(), server_ports=())
    with pytest.raises(RouteRefused) as caught:
        await AsyncSshClient().connect(Target(machines.a.host, machines.a.port), Login(USER, password=PASSWORD),
                                       closed, host_key=machines.a.fingerprint)
    assert caught.value.why == "private" and "opérateur" in str(caught.value)
    conn = await open_a(machines)
    assert conn.host_key.fingerprint == machines.a.fingerprint
    await conn.close()


async def test_the_server_route_keeps_the_public_rule():
    async def resolving(*ips):
        async def resolve(_host, _port):
            return list(ips)
        return resolve

    route = ServerRoute(resolver=await resolving(PUBLIC), local=(), server_ports=())
    assert await route.addresses("exemple.fr", 22) == [PUBLIC]
    for ips, local, ports, why in (((PUBLIC, PRIVATE), (), (), "private"), ((PUBLIC,), (PUBLIC,), (), "machine"),
                                   ((PUBLIC,), (), (22,), "port")):
        refused = ServerRoute(resolver=await resolving(*ips), local=local, server_ports=ports)
        with pytest.raises(RouteRefused) as caught:
            await refused.addresses("exemple.fr", 22)
        assert caught.value.why == why
        opened = ServerRoute(local_ok=True, resolver=await resolving(*ips), local=local, server_ports=ports)
        if why == "port":  # le port où Mika écoute reste refusé, même à un opérateur
            with pytest.raises(RouteRefused):
                await opened.addresses("exemple.fr", 22)
        else:
            assert await opened.addresses("exemple.fr", 22) == list(ips)


async def test_a_jump_reaches_the_machine_seen_only_from_the_first(machines):
    a = await open_a(machines)
    jump = a.through("rebond:1")
    assert jump.name == "rebond:1"
    with pytest.raises(HostKeyUnknown) as caught:
        await AsyncSshClient().connect(Target(machines.b.host, machines.b.port), Login(USER, password=PASSWORD), jump)
    assert caught.value.seen.fingerprint == machines.b.fingerprint
    b = await AsyncSshClient().connect(Target(machines.b.host, machines.b.port), Login(USER, key=machines.client_key),
                                       jump, host_key=machines.b.fingerprint)
    ran = await b.run("echo bonjour")
    assert ran.exit_status == 0 and ran.output == "[b] bonjour\n"
    with pytest.raises(Unreachable):
        await AsyncSshClient().connect(Target("c.interne", 22), Login(USER, password=PASSWORD), jump,
                                       host_key=machines.b.fingerprint)
    await b.close()
    await a.close()


# ── les comptes ─────────────────────────────────────────────────────────────


async def test_a_password_or_a_key_logs_in_and_a_refusal_says_no_secret(machines):
    by_key = await open_a(machines, login=Login(USER, key=machines.client_key))
    assert (await by_key.run("echo clé")).output == "[a] clé\n"
    await by_key.close()
    with pytest.raises(AuthFailed) as caught:
        await open_a(machines, login=Login(USER, password="mauvais-mot-de-passe"))
    assert "mauvais-mot-de-passe" not in str(caught.value) and USER in str(caught.value)
    with pytest.raises(AuthFailed):
        await open_a(machines, login=Login(USER, key="-----BEGIN OPENSSH PRIVATE KEY-----\nnimporte\n"))
    with pytest.raises(AuthFailed):
        await open_a(machines, login=Login(USER))


async def test_without_asyncssh_connecting_says_what_is_missing(machines, monkeypatch):
    monkeypatch.setattr(ssh_client, "asyncssh", None)
    with pytest.raises(SshMissing, match="asyncssh"):
        await open_a(machines)


# ── une commande ────────────────────────────────────────────────────────────


async def test_a_command_gives_its_exit_status_its_errors_and_reads_its_input(machines):
    conn = await open_a(machines)
    assert (await conn.run("sortie 3")).exit_status == 3
    failed = await conn.run("erreur")
    assert failed.exit_status == 2 and "oups" in failed.output
    echoed = await conn.run("cat", stdin="ligne une\nligne deux\n")
    assert echoed.exit_status == 0 and echoed.output == "ligne une\nligne deux\n"
    unknown = await conn.run("rien-de-tel")
    assert unknown.exit_status == 127 and "inconnue" in unknown.output
    await conn.close()


async def test_a_command_past_its_delay_is_interrupted(machines):
    conn = await open_a(machines)
    ran = await conn.run("dormir 30", timeout_s=0.3)
    assert ran.timed_out and ran.exit_status is None
    assert ran.duration_us < 10_000_000
    assert (await conn.run("echo encore")).exit_status == 0  # la connexion sert encore
    await conn.close()


async def test_a_long_output_keeps_its_beginning_and_its_end(machines):
    conn = await open_a(machines)
    seen: list[str] = []
    ran = await conn.run("bavard 50000", limit=1000, on_output=seen.append)
    assert ran.total == 50_000 and ran.truncated
    assert ran.output.startswith("x" * 500) and ran.output.endswith("x" * 500)
    assert "caractères coupés" in ran.output and len(ran.output) < 1100
    assert sum(len(s) for s in seen) == 50_000  # le panneau reçoit tout ; seul ce qui revient est borné
    await conn.close()


async def test_what_a_command_shows_of_a_secret_is_masked_everywhere(machines):
    conn = await open_a(machines)
    seen: list[str] = []
    ran = await conn.run("montre-secret", hide=[PASSWORD], on_output=seen.append)
    raw = PASSWORD.encode()
    for text in (ran.output, "".join(seen)):
        assert PASSWORD not in text and base64.b64encode(raw).decode() not in text and raw.hex() not in text
        assert text.count(MASK) == 3
    await conn.close()


# ── un shell ────────────────────────────────────────────────────────────────


async def read_until(shell, needle: str, *, limit: int = 50) -> str:
    got = ""
    for _ in range(limit):
        chunk = await shell.read()
        if not chunk:
            break
        got += chunk.decode()
        if needle in got:
            return got
    raise AssertionError(f"« {needle} » n'est pas venu : {got!r}")


async def test_a_shell_has_a_pty_that_resizes(machines):
    conn = await open_a(machines)
    shell = await conn.shell(cols=100, rows=30)
    assert "xterm-256color 100x30" in await read_until(shell, "$ ")
    shell.resize(120, 40)
    await read_until(shell, "nouvelle taille 120x40")
    shell.write("echo coucou\r")
    assert "echo coucou" in await read_until(shell, "$ ")
    shell.write(b"exit\r")
    await read_until(shell, "au revoir")
    await shell.close()
    await conn.close()


# ── SFTP ────────────────────────────────────────────────────────────────────


async def test_files_are_read_and_written_keeping_the_old_one(machines):
    etc = machines.root / "etc"
    etc.mkdir()
    (etc / "app.conf").write_text("ancien\n")
    (etc / "app.conf").chmod(0o640)
    conn = await open_a(machines)
    files = await conn.files()
    assert await files.read("/etc/app.conf") == b"ancien\n"
    written = await files.write("/etc/app.conf", b"nouveau\n")
    assert written.old == b"ancien\n" and written.size == 8
    assert written.kept.startswith("/etc/app.conf" + KEPT_SUFFIX)
    assert (etc / "app.conf").read_text() == "nouveau\n"
    assert stat.S_IMODE((etc / "app.conf").stat().st_mode) == 0o640
    assert (machines.root / written.kept.lstrip("/")).read_text() == "ancien\n"
    again = await files.write("/etc/app.conf", b"encore\n")  # dans la même seconde : un autre nom
    assert again.kept != written.kept and again.old == b"nouveau\n"
    fresh = await files.write("/etc/neuf.conf", b"neuf\n")
    assert fresh.kept == "" and fresh.old is None and (etc / "neuf.conf").read_text() == "neuf\n"
    assert not [p for p in etc.iterdir() if p.name.endswith(".bastion-neuf")]
    for path, limit in (("/etc/absent.conf", 100), ("/etc", 100), ("/etc/app.conf", 3)):
        with pytest.raises(RemoteFileError):
            await files.read(path, limit=limit)
    with pytest.raises(RemoteFileError):
        await files.write("/etc/gros.conf", b"x" * 10, limit=5)
    await files.close()
    await conn.close()


# ── relecture F : le journal, l'arrêt, les fichiers ─────────────────────────


async def test_nothing_of_her_work_lands_in_the_server_log(machines, caplog):
    """asyncssh écrit chaque commande au niveau INFO (« Command: … ») : son journal est ramené aux avertissements, au
    chargement du client comme par ``configure_logging`` ; et la commande ne porte aucune valeur du coffre — la
    machine la reçoit sans elle (relecture F, C1)."""
    assert logging.getLogger("asyncssh").getEffectiveLevel() >= logging.WARNING
    logging.getLogger("asyncssh").setLevel(logging.NOTSET)
    configure_logging()
    assert logging.getLogger("asyncssh").level == logging.WARNING
    caplog.set_level(logging.DEBUG)
    conn = await open_a(machines)
    sent = substitute_command(f"echo {reference('mdp')}", lambda _key: PASSWORD)
    ran = await conn.run(sent.text, stdin=sent.head, hide=[PASSWORD])
    await conn.close()
    assert ran.exit_status == 0 and MASK in ran.output and PASSWORD not in ran.output
    assert machines.received and all(PASSWORD not in c for c in machines.received)
    assert PASSWORD not in caplog.text


class _Silent:
    async def read(self, _size: int) -> bytes:
        await asyncio.Event().wait()
        return b""


class _Input:
    def write(self, _data: bytes) -> None: ...

    def write_eof(self) -> None: ...


class _Process:
    """Une commande qui ne finit pas et ne répond pas au premier signal."""

    def __init__(self) -> None:
        self.stdin, self.stdout = _Input(), _Silent()
        self.signals: list[str] = []
        self.ended = asyncio.Event()
        self.exit_signal, self.exit_status = None, None

    def send_signal(self, name: str) -> None:
        self.signals.append(name)

    def close(self) -> None:
        self.ended.set()

    async def wait_closed(self) -> None:
        await self.ended.wait()


class _Opens:
    def __init__(self, process: _Process) -> None:
        self.process = process

    async def create_process(self, *_args: object, **_kwargs: object) -> _Process:
        return self.process


async def test_cutting_her_stops_the_command_on_the_machine(monkeypatch):
    """« Couper Mika », une session fermée : l'annulation n'abandonne pas la commande distante — un signal, un second
    plus fort, le canal fermé, puis l'arrêt remonte (relecture F, I2)."""
    monkeypatch.setattr(ssh_client, "KILL_AFTER_S", 0.05)
    process = _Process()
    conn = AsyncSshConnection(_Opens(process), HostKeySeen("ssh-ed25519", "SHA256:x"), now=time.time,
                              monotonic=time.monotonic)
    task = asyncio.create_task(conn.run("dormir 600"))
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert process.signals == ["TERM", "KILL"] and process.ended.is_set()


async def test_only_ordinary_files_are_read_or_written(machines):
    """Un périphérique, un tube : la lecture ne finirait pas, l'écriture remplacerait le nœud (relecture F, M1)."""
    (machines.root / "zero").symlink_to("/dev/zero")
    conn = await open_a(machines)
    files = await conn.files()
    with pytest.raises(RemoteFileError, match="ordinaire"):
        await asyncio.wait_for(files.read("/zero"), 5)
    with pytest.raises(RemoteFileError, match="ordinaire"):
        await asyncio.wait_for(files.write("/zero", b"x"), 5)
    await files.close()
    await conn.close()


class _Chowns:
    """Le client SFTP réel, dont on note les changements de propriétaire."""

    def __init__(self, sftp: object) -> None:
        self._sftp = sftp
        self.chowns: list[tuple[str, int, int]] = []

    def __getattr__(self, name: str) -> object:
        return getattr(self._sftp, name)

    async def chown(self, path: str, uid: int, gid: int) -> None:
        self.chowns.append((path, uid, gid))
        await self._sftp.chown(path, uid, gid)


async def test_a_rewritten_file_keeps_its_owner(machines):
    """Écrit à côté puis renommé : le neuf reprend le propriétaire et le groupe de l'ancien (relecture F, M9)."""
    (machines.root / "app.conf").write_text("ancien\n")
    owner = (machines.root / "app.conf").stat()
    async with asyncssh.connect(machines.a.host, machines.a.port, username=USER, password=PASSWORD,
                                known_hosts=None) as raw:
        sftp = _Chowns(await raw.start_sftp_client())
        written = await AsyncSshFiles(sftp, now=time.time).write("/app.conf", b"neuf\n")
    assert written.old == b"ancien\n" and [(uid, gid) for _p, uid, gid in sftp.chowns] == [(owner.st_uid,
                                                                                               owner.st_gid)]
