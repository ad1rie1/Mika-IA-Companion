"""Le client SSH du serveur de Mika (ADR 0331), par asyncssh — l'extra ``ssh`` : sans lui, se connecter le dit
(``SshMissing``).

- **La connexion** passe par une route (``adapters/ssh/routes.py``) : asyncssh lui demande son flux d'octets
  (``tunnel=``), et joue le protocole ici. Rien n'est lu de la machine qui l'héberge : ni ``~/.ssh/config``, ni
  ``known_hosts``, ni un agent, ni une clé à soi, ni GSSAPI.
- **La clé d'hôte** est jugée avant l'authentification : l'empreinte vue doit être celle confirmée. Aucune confirmée,
  ou une autre : la connexion est refusée et l'empreinte vue revient (``HostKeyUnknown``, ``HostKeyChanged``). Une
  connexion ouverte rend aussi la bannière que la machine a envoyée d'elle-même, et l'adresse jointe par la route
  serveur (``HostKeySeen``) : rien n'est lancé pour les savoir (ADR 0333).
- **Une commande** (``run``) a son canal, sans pty ; l'erreur standard se mêle à la sortie. La sortie passe par le
  masque (``contracts/bastion.py::StreamMask``) morceau par morceau, va à ``on_output``, et revient bornée — la moitié
  du début, la moitié de la fin. Au-delà du délai, elle est interrompue (un signal, puis le canal fermé).
- **Les fichiers** (SFTP) : lire, borné ; écrire d'abord à côté, puis à sa place d'un renommage, les droits de
  l'ancien gardés et l'ancien lui-même gardé à côté sous un nom daté (un lien dur, sinon une copie).
- **Un shell** (pty) rend ses octets bruts : le masque et l'enregistrement sont à qui le relaie.
- **Rien du travail ne va au journal du serveur** : asyncssh y écrirait chaque commande (« Command: … ») au niveau
  INFO ; son journal est ramené aux avertissements dès le chargement (``app/logs.py`` aussi). Une commande ne porte
  d'ailleurs aucune valeur du coffre (``contracts/bastion.py::substitute_command``).
- **Arrêtée** (« Couper », une session fermée, le serveur qui s'arrête) : la commande reçoit un signal, puis un second
  plus fort, et son canal se ferme, avant que l'arrêt ne remonte.
"""

from __future__ import annotations

import asyncio
import codecs
import logging
import stat
import time
from collections.abc import Callable, Sequence
from typing import Any

from mika.adapters.ssh.routes import JumpRoute
from mika.adapters.vault.sshkeys import check_cost
from mika.contracts.bastion import StreamMask
from mika.kernel.language import either
from mika.ports.ssh import (
    CONNECT_S,
    FILE_MAX,
    ROUTE_SERVER,
    RUN_OUTPUT,
    RUN_S,
    TERM,
    AuthFailed,
    HostKeyChanged,
    HostKeySeen,
    HostKeyUnknown,
    Login,
    Ran,
    RemoteFileError,
    Route,
    SshError,
    SshMissing,
    Target,
    Unreachable,
    Written,
)
from mika.ports.vault import VaultError

try:  # l'extra « ssh » (backend/pyproject.toml) : sans lui, le bastion ne se connecte nulle part, et le dit
    import asyncssh
except ImportError:  # pragma: no cover - dépend de l'installation
    asyncssh = None

#: asyncssh écrit chaque commande lancée au niveau INFO (« Command: … ») : son journal ne dit que les avertissements
ASYNCSSH_LOG_LEVEL = logging.WARNING
logging.getLogger("asyncssh").setLevel(ASYNCSSH_LOG_LEVEL)

#: ce qu'on lit d'un coup d'une sortie (octets)
READ_CHUNK = 65_536
#: l'attente d'un canal qui se ferme après un signal (s)
CLOSE_S = 2.0
#: arrêtée de force : l'attente entre le premier signal (TERM) et le second (KILL) (s)
KILL_AFTER_S = 1.0
#: le suffixe de l'ancien contenu d'un fichier écrit, et du fichier neuf avant son renommage
KEPT_SUFFIX = ".bastion-"
NEW_SUFFIX = ".bastion-neuf"


def missing() -> SshMissing:
    return SshMissing("le bastion SSH demande le paquet asyncssh, absent de ce serveur (pip install -e \".[ssh]\")")


def _need() -> Any:
    if asyncssh is None:
        raise missing()
    return asyncssh


class _Bounded:
    """Une sortie gardée bornée : la moitié de ``limit`` du début, la moitié de la fin, et combien il y en avait."""

    def __init__(self, limit: int) -> None:
        self._head_max = max(0, limit // 2)
        self._tail_max = max(0, limit - self._head_max)
        self._head = ""
        self._tail = ""
        self.total = 0

    def add(self, text: str) -> None:
        self.total += len(text)
        room = self._head_max - len(self._head)
        if room > 0:
            self._head, text = self._head + text[:room], text[room:]
        if text:
            self._tail = (self._tail + text)[-self._tail_max:] if self._tail_max else ""

    @property
    def truncated(self) -> bool:
        return self.total > len(self._head) + len(self._tail)

    def text(self) -> str:
        if not self.truncated:
            return self._head + self._tail
        cut = self.total - len(self._head) - len(self._tail)
        return f"{self._head}\n… ({cut} {either('caractères coupés', 'characters cut')}) …\n{self._tail}"


class AsyncSshShell:
    """Un shell avec pty (``ports.ssh.Shell``)."""

    def __init__(self, process: Any) -> None:
        self._process = process

    async def read(self, size: int = READ_CHUNK) -> bytes:
        try:
            return await self._process.stdout.read(size)
        except (asyncssh.Error, OSError):  # le canal est tombé : le shell est fini
            return b""

    def write(self, data: bytes | str) -> None:
        self._process.stdin.write(data.encode("utf-8") if isinstance(data, str) else data)

    def resize(self, cols: int, rows: int) -> None:
        self._process.change_terminal_size(max(1, int(cols)), max(1, int(rows)))

    @property
    def exit_status(self) -> int | None:
        return self._process.exit_status

    async def close(self) -> None:
        self._process.close()
        try:
            await asyncio.wait_for(self._process.wait_closed(), CLOSE_S)
        except (TimeoutError, asyncssh.Error, OSError):
            pass


def _kept_name(path: str, at: float) -> str:
    return f"{path}{KEPT_SUFFIX}{time.strftime('%Y%m%d-%H%M%S', time.localtime(at))}"


class AsyncSshFiles:
    """Les fichiers d'une machine par SFTP (``ports.ssh.RemoteFiles``)."""

    def __init__(self, sftp: Any, *, now: Callable[[], float]) -> None:
        self._sftp = sftp
        self._now = now

    async def _stat(self, path: str) -> Any | None:
        try:
            return await self._sftp.stat(path)
        except asyncssh.SFTPNoSuchFile:
            return None

    async def read(self, path: str, *, limit: int = FILE_MAX) -> bytes:
        try:
            attrs = await self._stat(path)
            if attrs is None:
                raise RemoteFileError(f"« {path[:200]} » n'existe pas")
            if attrs.type == asyncssh.FILEXFER_TYPE_DIRECTORY:
                raise RemoteFileError(f"« {path[:200]} » est un dossier")
            if not _regular(attrs):
                raise RemoteFileError(f"« {path[:200]} » n'est pas un fichier ordinaire (périphérique, tube…)")
            if attrs.size is not None and attrs.size > limit:
                raise RemoteFileError(f"« {path[:200]} » est trop gros ({attrs.size} octets, au plus {limit})")
            async with self._sftp.open(path, "rb") as f:
                data = await f.read(limit + 1)
        except asyncssh.SFTPError as exc:
            raise RemoteFileError(f"« {path[:200]} » ne se lit pas : {exc.reason or 'refusé'}") from exc
        if len(data) > limit:
            raise RemoteFileError(f"« {path[:200]} » est trop gros (au plus {limit} octets)")
        return bytes(data)

    async def _free(self, name: str) -> str:
        candidate, n = name, 2
        while await self._stat(candidate) is not None:
            candidate, n = f"{name}-{n}", n + 1
        return candidate

    async def _keep(self, path: str) -> str:
        """L'ancien gardé à côté, sous un nom daté : un lien dur (rien n'est recopié), sinon une copie."""
        kept = await self._free(_kept_name(path, self._now()))
        try:
            await self._sftp.link(path, kept)
        except asyncssh.SFTPError:
            await self._sftp.copy(path, kept, preserve=True)
        return kept

    async def write(self, path: str, data: bytes, *, keep: bool = True, limit: int = FILE_MAX) -> Written:
        if len(data) > limit:
            raise RemoteFileError(f"trop gros pour être écrit ({len(data)} octets, au plus {limit})")
        if not path or path.endswith("/"):
            raise RemoteFileError("un chemin de fichier, pas un dossier")
        try:
            target = path
            attrs = await self._stat(path)
            if attrs is not None:
                if attrs.type == asyncssh.FILEXFER_TYPE_DIRECTORY:
                    raise RemoteFileError(f"« {path[:200]} » est un dossier")
                if not _regular(attrs):
                    raise RemoteFileError(f"« {path[:200]} » n'est pas un fichier ordinaire (périphérique, tube…)")
                target = await self._sftp.realpath(path)  # un lien symbolique : on écrit ce qu'il désigne
            old: bytes | None = None
            if attrs is not None and (attrs.size is None or attrs.size <= limit):
                async with self._sftp.open(target, "rb") as f:
                    got = await f.read(limit + 1)
                old = bytes(got) if len(got) <= limit else None
            fresh = await self._free(f"{target}{NEW_SUFFIX}")
            async with self._sftp.open(fresh, "wb") as f:
                await f.write(data)
            if attrs is not None and attrs.permissions is not None:
                await self._sftp.chmod(fresh, attrs.permissions & 0o7777)
            if attrs is not None and attrs.uid is not None and attrs.gid is not None:
                try:  # son propriétaire et son groupe gardés (root peut les rendre ; un autre compte, rarement)
                    await self._sftp.chown(fresh, attrs.uid, attrs.gid)
                except asyncssh.SFTPError:
                    pass
            kept = await self._keep(target) if keep and attrs is not None else ""
            await self._replace(fresh, target)
        except asyncssh.SFTPError as exc:
            raise RemoteFileError(f"« {path[:200]} » ne s'écrit pas : {exc.reason or 'refusé'}") from exc
        return Written(path=target, kept=kept, old=old if keep else None, size=len(data))

    async def _replace(self, fresh: str, target: str) -> None:
        try:
            await self._sftp.posix_rename(fresh, target)
        except asyncssh.SFTPOpUnsupported:
            if await self._stat(target) is not None:
                await self._sftp.remove(target)
            await self._sftp.rename(fresh, target)

    async def close(self) -> None:
        self._sftp.exit()
        try:
            await asyncio.wait_for(self._sftp.wait_closed(), CLOSE_S)
        except (TimeoutError, asyncssh.Error, OSError):
            pass


class AsyncSshConnection:
    """Une connexion ouverte (``ports.ssh.SshConnection``)."""

    def __init__(self, conn: Any, host_key: HostKeySeen, *, now: Callable[[], float],
                 monotonic: Callable[[], float]) -> None:
        self._conn = conn
        self._host_key = host_key
        self._now = now
        self._monotonic = monotonic

    @property
    def host_key(self) -> HostKeySeen:
        return self._host_key

    @property
    def closed(self) -> bool:
        return self._conn.is_closed()

    async def run(self, command: str, *, stdin: str = "", timeout_s: float = RUN_S, limit: int = RUN_OUTPUT,
                  hide: Sequence[str] = (), on_output: Callable[[str], None] | None = None) -> Ran:
        mask = StreamMask(hide)
        kept = _Bounded(limit)
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        started = self._monotonic()

        def out(text: str) -> None:
            if text:
                kept.add(text)
                if on_output is not None:
                    on_output(text)

        try:
            process = await self._conn.create_process(command, encoding=None, stderr=asyncssh.STDOUT)
        except asyncssh.ChannelOpenError as exc:
            raise SshError(f"la machine n'ouvre pas de canal : {exc.reason}") from exc
        timed_out = False
        try:
            if stdin:
                process.stdin.write(stdin.encode("utf-8"))
            process.stdin.write_eof()
            async with asyncio.timeout(timeout_s):
                while True:
                    chunk = await process.stdout.read(READ_CHUNK)
                    if not chunk:
                        break
                    out(mask.feed(decoder.decode(chunk)))
                await process.wait_closed()
        except TimeoutError:
            timed_out = True
            await self._stop(process)
        except asyncio.CancelledError:  # « Couper », une session fermée : la commande s'arrête sur la machine aussi
            await asyncio.shield(self._stop(process, kill=True))
            raise
        except (asyncssh.Error, OSError):  # le canal est tombé en route : ce qu'on a lu reste
            pass
        out(mask.feed(decoder.decode(b"", final=True)))
        out(mask.flush())
        signal = process.exit_signal[0] if process.exit_signal else ""
        return Ran(exit_status=None if timed_out else process.exit_status, output=kept.text(), total=kept.total,
                   truncated=kept.truncated, timed_out=timed_out,
                   duration_us=int((self._monotonic() - started) * 1_000_000), signal=signal)

    @staticmethod
    async def _stop(process: Any, *, kill: bool = False) -> None:
        """Un signal (TERM) ; avec ``kill``, un second (KILL) si elle n'a pas fini peu après ; puis le canal
        fermé."""
        try:
            process.send_signal("TERM")
        except (asyncssh.Error, OSError):
            pass
        if kill:
            try:
                await asyncio.wait_for(process.wait_closed(), KILL_AFTER_S)
            except (TimeoutError, asyncssh.Error, OSError):
                try:
                    process.send_signal("KILL")
                except (asyncssh.Error, OSError):
                    pass
        process.close()
        try:
            await asyncio.wait_for(process.wait_closed(), CLOSE_S)
        except (TimeoutError, asyncssh.Error, OSError):
            pass

    async def shell(self, *, cols: int = 80, rows: int = 24, term: str = TERM) -> AsyncSshShell:
        try:
            process = await self._conn.create_process(term_type=term or TERM, term_size=(max(1, cols), max(1, rows)),
                                                      encoding=None, stderr=asyncssh.STDOUT)
        except asyncssh.ChannelOpenError as exc:
            raise SshError(f"la machine n'ouvre pas de shell : {exc.reason}") from exc
        return AsyncSshShell(process)

    async def files(self) -> AsyncSshFiles:
        try:
            sftp = await self._conn.start_sftp_client()
        except (asyncssh.Error, OSError) as exc:
            raise SshError("la machine n'ouvre pas SFTP") from exc
        return AsyncSshFiles(sftp, now=self._now)

    def through(self, name: str) -> Route:
        return JumpRoute(name, self._conn, asyncssh.ChannelOpenError)

    async def close(self) -> None:
        self._conn.close()
        try:
            await asyncio.wait_for(self._conn.wait_closed(), CLOSE_S)
        except (TimeoutError, asyncssh.Error, OSError):
            pass


def _regular(attrs: Any) -> bool:
    """Un fichier ordinaire (ou dont la machine ne dit pas la sorte) : ni périphérique, ni tube, ni socket."""
    if attrs.permissions is not None:
        return stat.S_ISREG(attrs.permissions) or not stat.S_IFMT(attrs.permissions)
    return attrs.type in (asyncssh.FILEXFER_TYPE_REGULAR, asyncssh.FILEXFER_TYPE_UNKNOWN)


def _key(login: Login) -> Any:
    """La clé du compte, ouverte (hors de la boucle : une clé chiffrée coûte, plafonné par ``check_cost``)."""
    try:
        check_cost(login.key)
        return asyncssh.import_private_key(login.key, login.passphrase or None)
    except VaultError as exc:
        raise AuthFailed(f"la clé privée ne s'ouvre pas : {exc}") from exc
    except (asyncssh.KeyImportError, asyncssh.KeyEncryptionError) as exc:
        raise AuthFailed("la clé privée ne s'ouvre pas (illisible, ou sa phrase de passe est fausse)") from exc


class AsyncSshClient:
    """Le client SSH (``ports.ssh.SshClient``). ``now`` et ``monotonic`` : les horloges (le nom daté d'un ancien
    fichier gardé, la durée d'une commande)."""

    def __init__(self, *, now: Callable[[], float] = time.time,
                 monotonic: Callable[[], float] = time.monotonic) -> None:
        self._now = now
        self._monotonic = monotonic

    async def connect(self, target: Target, login: Login, route: Route, *, host_key: str = "",
                      timeout_s: float = CONNECT_S) -> AsyncSshConnection:
        lib = _need()
        if not login.user:
            raise AuthFailed("un compte sans identifiant")
        if not (login.password or login.key):
            raise AuthFailed("un compte sans mot de passe ni clé")
        expected = host_key.strip()
        seen: list[HostKeySeen] = []

        class _Client(lib.SSHClient):
            def validate_host_public_key(self, host: str, addr: str, port: int, key: Any) -> bool:
                seen.append(HostKeySeen(key.get_algorithm(), key.get_fingerprint("sha256")))
                return bool(expected) and seen[-1].fingerprint == expected

        options: dict[str, Any] = {"username": login.user, "tunnel": route, "client_factory": _Client,
                                   "known_hosts": lambda _h, _a, _p: ([], [], []), "config": None,
                                   "agent_path": None, "gss_host": None, "x509_trusted_certs": None,
                                   "pkcs11_provider": None, "connect_timeout": timeout_s,
                                   "login_timeout": timeout_s}
        if login.key:
            options |= {"client_keys": [await asyncio.to_thread(_key, login)], "password": None, "password_auth": False,
                        "kbdint_auth": False}
        else:
            options |= {"client_keys": None, "password": login.password}
        try:
            async with asyncio.timeout(timeout_s):
                conn = await lib.connect(target.host, int(target.port), **options)
        except lib.HostKeyNotVerifiable as exc:
            if not seen:
                raise SshError("la machine n'a pas présenté de clé d'hôte lisible") from exc
            if expected:
                raise HostKeyChanged(expected, seen[-1]) from exc
            raise HostKeyUnknown(seen[-1]) from exc
        except lib.PermissionDenied as exc:
            raise AuthFailed(f"le compte « {login.user[:64]} » est refusé") from exc
        except SshError:
            raise
        except (lib.Error, OSError, TimeoutError) as exc:
            raise Unreachable(f"« {target.host[:80]} » ne répond pas ({type(exc).__name__})") from exc
        return AsyncSshConnection(conn, _told(conn, seen[-1], route), now=self._now, monotonic=self._monotonic)


#: ce qu'on garde d'une bannière et d'une adresse (caractères) : une bannière SSH fait 255 octets au plus (RFC 4253)
BANNER_MAX, ADDRESS_MAX = 255, 64


def _told(conn: Any, seen: HostKeySeen, route: Route) -> HostKeySeen:
    """La clé vue, avec ce que la connexion a dit d'elle-même : la bannière de la machine, et l'adresse jointe — par la
    route serveur seulement (par un rebond, le pair est la machine de rebond)."""
    banner = "".join(ch for ch in str(conn.get_extra_info("server_version") or "") if ch.isprintable())
    peer = conn.get_extra_info("peername") if route.name == ROUTE_SERVER else None
    address = str(peer[0]) if isinstance(peer, tuple | list) and peer else ""
    return HostKeySeen(seen.algorithm, seen.fingerprint, banner=banner[:BANNER_MAX], address=address[:ADDRESS_MAX])


__all__ = ["ADDRESS_MAX", "ASYNCSSH_LOG_LEVEL", "BANNER_MAX", "CLOSE_S", "KEPT_SUFFIX", "KILL_AFTER_S", "NEW_SUFFIX",
           "READ_CHUNK", "AsyncSshClient", "AsyncSshConnection", "AsyncSshFiles", "AsyncSshShell", "missing"]
