"""Deux machines SSH dans le processus des tests (asyncssh), pour éprouver le bastion sans réseau ni vraie machine.

- **A** écoute sur la boucle locale (``127.0.0.1``, un port libre). Elle accepte un mot de passe (``USER`` /
  ``PASSWORD``) et une clé (``client_key``). Elle ouvre SFTP sur un dossier du test (``root``, sa racine ``/``), et
  relaie un canal ``direct-tcpip`` vers ``b.interne:22`` — et vers rien d'autre.
- **B** n'est joignable que par A : son nom (``b.interne``) ne se résout pas, A seule sait où elle écoute.
- **Leurs commandes** (sans pty) sont un petit interprète : ``echo …``, ``cat`` (rend l'entrée standard),
  ``sortie <n>`` (sort avec ce code), ``erreur`` (écrit sur l'erreur standard, sort avec 2), ``dormir <s>``,
  ``bavard <n>`` (écrit ``n`` caractères), ``montre-secret`` (écrit ``PASSWORD`` brut, en base64 et en hexadécimal) ;
  une autre : « commande inconnue », 127. Chacune commence par dire sur quelle machine elle tourne
  (``[a]``, ``[b]``) sauf ``cat`` et ``bavard``. Comme un shell, il lit d'abord les valeurs qu'une commande prend sur
  son entrée standard (``IFS= read -r __bastion_1 && {…}``, ``contracts/bastion.py::substitute_command``) ; chaque
  commande reçue est gardée telle quelle (``Machines.received``).
- **Leur shell** (avec pty) dit son terminal et sa taille, renvoie ce qu'on tape (l'écho ; un retour arrière efface
  le dernier caractère), dit chaque changement de taille, écrit ``PASSWORD`` à la ligne ``secret`` et finit à
  ``exit``. Ses lignes : ``echo …``, ``dormir <s>`` (l'invite ne revient qu'après), ``lignes <n>`` (``n`` lignes),
  ``suite`` (une invite de continuation, ``> ``, jusqu'à la ligne suivante), ``lent`` (l'écho revient ensuite en
  retard, ``SLOW_ECHO_S``) ; chaque ligne lancée est gardée telle quelle (``Machines.entered``).

``serve_machines(dossier)`` les lance et les arrête (un gestionnaire asynchrone).
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import asyncssh

USER = "admin"
PASSWORD = "mot-de-passe-temoin-7Qz!"
JUMP_HOST, JUMP_PORT = "b.interne", 22
#: le retard de l'écho du shell, après la ligne ``lent`` (s)
SLOW_ECHO_S = 1.0


@dataclass
class Endpoint:
    """Une machine telle qu'on la joint : son hôte, son port, sa clé d'hôte (algorithme, empreinte)."""

    host: str
    port: int
    algorithm: str
    fingerprint: str


@dataclass
class Machines:
    a: Endpoint
    b: Endpoint
    #: la racine SFTP de A
    root: Path
    #: une clé privée (OpenSSH) acceptée par A et B, et sa ligne publique
    client_key: str = field(repr=False)
    client_public: str = ""
    #: chaque commande reçue, telle que la machine l'a reçue
    received: list[str] = field(default_factory=list)
    #: chaque ligne lancée dans un shell (Entrée), telle que le shell l'a lue
    entered: list[str] = field(default_factory=list)


class _Server(asyncssh.SSHServer):
    def __init__(self, accepted: asyncssh.SSHKey, forward_to: int | None) -> None:
        self._accepted = accepted
        self._forward_to = forward_to
        self._conn: Any = None

    def connection_made(self, conn: Any) -> None:
        self._conn = conn

    def begin_auth(self, username: str) -> bool:
        return True

    def password_auth_supported(self) -> bool:
        return True

    def validate_password(self, username: str, password: str) -> bool:
        return username == USER and password == PASSWORD

    def public_key_auth_supported(self) -> bool:
        return True

    def validate_public_key(self, username: str, key: asyncssh.SSHKey) -> bool:
        return username == USER and key.public_data == self._accepted.public_data

    def connection_requested(self, dest_host: str, dest_port: int, orig_host: str, orig_port: int) -> Any:
        if self._forward_to and dest_host == JUMP_HOST and dest_port == JUMP_PORT:
            return self._conn.forward_connection("127.0.0.1", self._forward_to)
        raise asyncssh.ChannelOpenError(asyncssh.OPEN_CONNECT_FAILED, "aucune route")


_HELD = re.compile(r"IFS= read -r (__bastion_\d+)")


async def _command(process: Any, name: str) -> None:
    command = process.command
    names = _HELD.findall(command.split("{\n", 1)[0]) if command.startswith("IFS= read -r ") else []
    if names:  # les valeurs, lues sur l'entrée standard, puis la commande entre accolades
        values = {n: (await process.stdin.readline()).rstrip("\n") for n in names}
        command = command.split("{\n", 1)[1].rsplit("\n}", 1)[0]
        command = re.sub(r'"?\$\{(__bastion_\d+)\}"?', lambda m: values[m.group(1)], command)
    words = command.split()
    head, rest = (words[0], words[1:]) if words else ("", [])
    say = process.stdout.write
    if head not in ("cat", "bavard"):
        say(f"[{name}] ")
    if head == "echo":
        say(" ".join(rest) + "\n")
        process.exit(0)
    elif head == "cat":
        say(await process.stdin.read())
        process.exit(0)
    elif head == "sortie":
        process.exit(int(rest[0]))
    elif head == "erreur":
        process.stderr.write("oups\n")
        process.exit(2)
    elif head == "dormir":
        await asyncio.sleep(float(rest[0]))
        say("réveillée\n")
        process.exit(0)
    elif head == "bavard":
        left = int(rest[0])
        while left > 0:
            piece = min(left, 4096)
            say("x" * piece)
            left -= piece
            await asyncio.sleep(0)
        process.exit(0)
    elif head == "montre-secret":
        raw = PASSWORD.encode()
        say(f"brut {PASSWORD}\nbase64 {base64.b64encode(raw).decode()}\nhex {raw.hex()}\n")
        process.exit(0)
    else:
        process.stderr.write("commande inconnue\n")
        process.exit(127)


async def _shell(process: Any, entered: list[str]) -> None:
    width, height, _pw, _ph = process.get_terminal_size()
    process.stdout.write(f"terminal {process.term_type} {width}x{height}\r\n$ ")
    line, slow, prompt = "", False, "$ "
    while True:
        try:
            data = await process.stdin.read(1024)
        except asyncssh.TerminalSizeChanged as exc:
            process.stdout.write(f"\r\nnouvelle taille {exc.width}x{exc.height}\r\n{prompt}")
            continue
        if not data:
            break
        if slow:
            await asyncio.sleep(SLOW_ECHO_S)
        for ch in data:
            if ch == "\x7f":  # un retour arrière : le dernier caractère de la ligne s'efface
                if line:
                    line = line[:-1]
                    process.stdout.write("\b \b")
                continue
            process.stdout.write(ch)
            line += ch
        while "\r" in line or "\n" in line:
            cut = min(i for i in (line.find("\r"), line.find("\n")) if i >= 0)
            typed, line = line[:cut].strip(), line[cut + 1:]
            entered.append(typed)
            prompt = "$ "
            if typed == "exit":
                process.stdout.write("\r\nau revoir\r\n")
                process.exit(0)
                return
            if typed == "secret":
                process.stdout.write(f"\r\n{PASSWORD}")
            if typed == "lent":  # l'écho revient désormais en retard
                slow = True
            if typed == "suite":  # une ligne qui continue : le shell attend la suite
                prompt = "> "
            if typed.startswith("echo "):  # ce qu'on lui demande d'écrire, sur sa ligne
                process.stdout.write("\r\n" + typed[5:])
            if typed.startswith("lignes "):
                process.stdout.write("".join(f"\r\nligne {i}" for i in range(1, int(typed.split()[1]) + 1)))
            if typed.startswith("dormir "):  # une commande qui tourne : l'invite ne revient qu'après
                process.stdout.write("\r\nje dors")
                await asyncio.sleep(float(typed.split()[1]))
            process.stdout.write(f"\r\n{prompt}")
    process.exit(0)


def _handler(name: str, tasks: set[asyncio.Task[Any]], received: list[str], entered: list[str]) -> Any:
    async def handle(process: Any) -> None:
        task = asyncio.current_task()
        if task is not None:
            tasks.add(task)
        try:
            if process.command:
                received.append(process.command)
                await _command(process, name)
            else:
                await _shell(process, entered)
        except (asyncssh.Error, OSError, asyncio.CancelledError):
            pass
    return handle


@contextlib.asynccontextmanager
async def serve_machines(folder: Path) -> AsyncIterator[Machines]:
    """A et B, lancées dans la boucle du test ; arrêtées à la sortie."""
    root = folder / "racine-a"
    root.mkdir(parents=True, exist_ok=True)
    client = asyncssh.generate_private_key("ssh-ed25519")
    key_a, key_b = asyncssh.generate_private_key("ssh-ed25519"), asyncssh.generate_private_key("ssh-ed25519")
    tasks: set[asyncio.Task[Any]] = set()
    received: list[str] = []
    entered: list[str] = []
    server_b = await asyncssh.create_server(lambda: _Server(client, None), "127.0.0.1", 0, server_host_keys=[key_b],
                                            process_factory=_handler("b", tasks, received, entered), line_editor=False)
    port_b = server_b.sockets[0].getsockname()[1]
    server_a = await asyncssh.create_server(lambda: _Server(client, port_b), "127.0.0.1", 0,
                                            server_host_keys=[key_a], process_factory=_handler("a", tasks, received, entered),
                                            sftp_factory=lambda chan: asyncssh.SFTPServer(chan, chroot=str(root)),
                                            line_editor=False)
    port_a = server_a.sockets[0].getsockname()[1]
    try:
        yield Machines(
            a=Endpoint("127.0.0.1", port_a, key_a.get_algorithm(), key_a.get_fingerprint("sha256")),
            b=Endpoint(JUMP_HOST, JUMP_PORT, key_b.get_algorithm(), key_b.get_fingerprint("sha256")),
            root=root, client_key=client.export_private_key("openssh").decode(),
            client_public=client.export_public_key("openssh").decode().strip(), received=received,
            entered=entered)
    finally:
        for server in (server_a, server_b):
            server.close()
        for task in tasks:
            if not task.done():
                task.cancel()
        for server in (server_a, server_b):
            await server.wait_closed()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


__all__ = ["JUMP_HOST", "JUMP_PORT", "PASSWORD", "SLOW_ECHO_S", "USER", "Endpoint", "Machines", "serve_machines"]
