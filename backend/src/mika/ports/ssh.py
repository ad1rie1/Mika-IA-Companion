"""Le port SSH du bastion (ADR 0331) : se connecter à une machine par une route, et ce qu'on y ouvre.

- **Une route** (``Route``) ne porte que des octets : « un flux vers tel hôte et tel port ». Le protocole SSH (le
  chiffrement, l'authentification, les canaux) se joue toujours dans le serveur de Mika, quelle que soit la route.
  Elle a la forme d'asyncio (``create_connection(fabrique, hôte, port)`` rend le transport et le protocole), celle que
  le client prend pour ouvrir sa connexion. La v1 en a deux : ``serveur`` (le TCP direct, sous la règle des adresses :
  ``adapters/ssh/routes.py``) et ``rebond:<machine>`` (un canal ``direct-tcpip`` d'une connexion déjà ouverte, comme
  ``ssh -J`` : ``SshConnection.through``). « Mika relaie » (``relais:<id>``) s'y branchera plus tard, sans rien
  changer d'autre : le nom de sa sorte est déjà là (``ROUTE_KINDS``), rien n'en est construit.
- **Le client** (``SshClient``) se connecte par une route avec un compte (``Login`` : un mot de passe ou une clé, que
  l'appelant ouvre au moment de s'en servir et qui ne s'écrit nulle part, ADR 0311). Il vérifie la clé d'hôte contre
  l'empreinte attendue : inconnue (aucune attendue) ou changée, il refuse en rendant l'empreinte vue
  (``HostKeyUnknown``, ``HostKeyChanged``) — une personne la confirme, jamais elle (ADR 0331).
- **Une connexion** (``SshConnection``) ouvre une commande (``run`` : un délai, une sortie bornée au début et à la fin,
  masquée avant d'être bornée), un shell avec pty (``Shell`` : redimensionnable), les fichiers par SFTP
  (``RemoteFiles`` : lire ; écrire en gardant l'ancien à côté, sur la machine), et une route de rebond par elle
  (``through`` : son canal de transit). Une connexion porte plusieurs canaux : le shell d'une personne et celui de Mika
  vivent côte à côte (ADR 0333).

Les erreurs (``SshError`` et ses filles) disent ce qui s'est passé en mots, sans jamais un secret ni la commande
envoyée (qui peut porter une valeur du coffre remplacée au moment d'envoyer, ADR 0332).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

# ── les routes ──────────────────────────────────────────────────────────────

#: d'où part le flux d'octets : du serveur de Mika (TCP direct) ; par une connexion déjà ouverte vers une machine de
#: rebond ; plus tard, par « Mika relaie », installé ailleurs (ADR 0331 — rien n'en est construit)
ROUTE_SERVER, ROUTE_JUMP, ROUTE_RELAY = "serveur", "rebond", "relais"
ROUTE_KINDS = (ROUTE_SERVER, ROUTE_JUMP, ROUTE_RELAY)
RouteKind = Literal["serveur", "rebond", "relais"]
ROUTE_WORDS = {ROUTE_SERVER: "par le serveur", ROUTE_JUMP: "par rebond", ROUTE_RELAY: "par un relais"}


def route_name(kind: str, via: str | int = "") -> str:
    """Le nom d'une route tel qu'une machine et une session le gardent : ``serveur``, ``rebond:<machine>`` (son
    numéro), ``relais:<id>``. ``ValueError`` pour une sorte inconnue, ou une route qui demande ce par quoi elle passe
    et ne l'a pas."""
    if kind not in ROUTE_KINDS:
        raise ValueError(f"route inconnue : « {str(kind)[:20]} »")
    via = str(via).strip()
    if kind == ROUTE_SERVER:
        return ROUTE_SERVER
    if not via or ":" in via or len(via) > 60:
        raise ValueError(f"une route « {kind} » dit par où elle passe")
    return f"{kind}:{via}"


def route_of(text: str) -> tuple[str, str] | None:
    """(sorte, ce par quoi elle passe) d'un nom de route ; ``None`` s'il n'en est pas un."""
    kind, _, via = (text or "").partition(":")
    try:
        return (kind, via) if route_name(kind, via) == text else None
    except ValueError:
        return None


# ── les bornes ──────────────────────────────────────────────────────────────

#: le délai d'une connexion et de son authentification (s)
CONNECT_S = 20.0
#: le délai d'une commande, par défaut (s) : au-delà, elle est interrompue et le dit
RUN_S = 120.0
#: ce qu'une commande rend au plus (caractères) : la moitié du début, la moitié de la fin
RUN_OUTPUT = 20_000
#: ce qu'un fichier lu ou écrit par SFTP fait au plus (octets)
FILE_MAX = 1_048_576
#: le terminal d'un shell, par défaut
TERM = "xterm-256color"


# ── ce qu'on lui donne, ce qu'il rend ───────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Target:
    """Une machine telle qu'on la joint : son hôte (un nom ou une adresse) et son port."""

    host: str
    port: int = 22


@dataclass(frozen=True, slots=True)
class Login:
    """Un compte sur une machine : son identifiant, et son secret — un mot de passe, ou une clé privée (le texte d'un
    fichier OpenSSH ou PEM) et sa phrase de passe. Ouverts du coffre par l'appelant au moment de se connecter, jamais
    dans un ``repr``, jamais gardés."""

    user: str
    password: str = field(default="", repr=False)
    key: str = field(default="", repr=False)
    passphrase: str = field(default="", repr=False)


@dataclass(frozen=True, slots=True)
class HostKeySeen:
    """La clé d'hôte qu'une machine a présentée : son algorithme (``ssh-ed25519``) et son empreinte
    (``SHA256:…``). Une connexion ouverte y ajoute ce qu'elle a dit d'elle-même en se connectant, sans qu'on lui ait
    rien demandé (ADR 0333) : sa bannière (``SSH-2.0-OpenSSH_9.2p1 Debian-2+deb12u3``) et l'adresse jointe (par la
    route serveur seulement ; vide par un rebond, où c'est la machine de rebond qui la résout)."""

    algorithm: str
    fingerprint: str
    banner: str = ""
    address: str = ""


@dataclass(frozen=True, slots=True)
class Ran:
    """Ce qu'une commande a rendu. ``output`` : la sortie (l'erreur standard mêlée à la sortie, comme un terminal la
    montre), masquée, bornée au début et à la fin ; ``total`` : combien de caractères elle faisait en entier ;
    ``exit_status`` : son code de sortie (``None`` : interrompue, ou tuée par un signal — ``signal`` le nomme) ;
    ``timed_out`` : le délai l'a interrompue."""

    exit_status: int | None
    output: str
    total: int = 0
    truncated: bool = False
    timed_out: bool = False
    duration_us: int = 0
    signal: str = ""


@dataclass(frozen=True, slots=True)
class Written:
    """Un fichier écrit par SFTP : son chemin, la copie de l'ancien gardée à côté (``kept`` ; vide : il n'y en avait
    pas, ou on ne l'a pas gardée), l'ancien contenu (``old`` : ``None`` s'il n'y en avait pas, ou s'il dépassait la
    borne) pour en rendre la différence, et la taille écrite."""

    path: str
    kept: str = ""
    old: bytes | None = field(default=None, repr=False)
    size: int = 0


# ── les refus ───────────────────────────────────────────────────────────────


class SshError(Exception):
    """Un échec du bastion SSH, en mots : jamais un secret, jamais la commande envoyée."""


class SshMissing(SshError):
    """Le paquet ``asyncssh`` (l'extra ``ssh``) n'est pas installé : le bastion ne se connecte nulle part."""


class RouteRefused(SshError):
    """La route refuse l'adresse : une adresse privée ou locale sans que la route le permette, la machine elle-même, le
    port où Mika écoute (ADR 0228, 0331). ``why`` : la raison (``adapters/addresses.py`` : ``private``, ``machine``,
    ``port``)."""

    def __init__(self, message: str, why: str = "") -> None:
        super().__init__(message)
        self.why = why


class Unreachable(SshError):
    """La machine ne répond pas : un nom qui ne se résout pas, une connexion refusée ou trop lente, un rebond qui
    n'ouvre pas son canal."""


class AuthFailed(SshError):
    """Le compte n'est pas accepté (le mot de passe, la clé), ou la clé ne s'ouvre pas avec sa phrase de passe."""


class HostKeyUnknown(SshError):
    """Aucune clé d'hôte n'est encore confirmée pour cette machine : la connexion est refusée, et ``seen`` dit celle
    qu'elle a présentée, pour qu'une personne la confirme."""

    def __init__(self, seen: HostKeySeen) -> None:
        super().__init__(f"clé d'hôte à confirmer : {seen.algorithm} {seen.fingerprint}")
        self.seen = seen


class HostKeyChanged(SshError):
    """La machine présente une autre clé que celle confirmée : la connexion est refusée en attendant qu'une personne
    confirme la nouvelle (``seen``) à la place de l'ancienne (``expected``)."""

    def __init__(self, expected: str, seen: HostKeySeen) -> None:
        super().__init__(f"la clé d'hôte a changé : {seen.algorithm} {seen.fingerprint} au lieu de {expected}")
        self.expected = expected
        self.seen = seen


class RemoteFileError(SshError):
    """Un fichier distant qu'on ne lit ou n'écrit pas : absent, un dossier, trop gros, refusé."""


# ── ce qu'on demande au dehors ──────────────────────────────────────────────


class Route(Protocol):
    """Une route : un flux d'octets vers un hôte et un port, d'où qu'il parte. ``name`` est ce qu'une session en garde
    (``serveur``, ``rebond:<machine>``) ; ``create_connection`` a la forme d'asyncio — la fabrique est celle du
    protocole du client SSH, que la route branche sur son flux, et elle rend (transport, protocole). Une route qui
    refuse l'adresse lève ``RouteRefused`` ; une machine injoignable, ``Unreachable``."""

    @property
    def name(self) -> str: ...

    async def create_connection(self, protocol_factory: Callable[[], Any], host: str,
                                port: int) -> tuple[Any, Any]: ...


class Shell(Protocol):
    """Un shell avec pty, ouvert sur une connexion. Ce qu'il rend est brut (des octets, tels que la machine les
    envoie) : le masque et l'enregistrement sont à qui le relaie (``contracts/bastion.py::StreamMask``,
    ``adapters/ssh/recorder.py``)."""

    async def read(self, size: int = 65_536) -> bytes:
        """Ce que la machine a envoyé depuis la dernière lecture ; ``b""`` quand le shell est fini."""
        ...

    def write(self, data: bytes | str) -> None:
        """Ce qu'on tape (une frappe, une valeur injectée)."""
        ...

    def resize(self, cols: int, rows: int) -> None: ...

    @property
    def exit_status(self) -> int | None: ...

    async def close(self) -> None: ...


class RemoteFiles(Protocol):
    """Les fichiers d'une machine, par SFTP."""

    async def read(self, path: str, *, limit: int = FILE_MAX) -> bytes:
        """Le contenu d'un fichier ; ``RemoteFileError`` s'il est absent, un dossier ou plus gros que ``limit``."""
        ...

    async def write(self, path: str, data: bytes, *, keep: bool = True, limit: int = FILE_MAX) -> Written:
        """Écrit un fichier entier (d'abord à côté, puis à sa place, ses droits gardés). ``keep`` : l'ancien reste à
        côté, sous un nom daté (``<chemin>.bastion-<AAAAMMJJ-HHMMSS>``), et son contenu revient s'il tient dans
        ``limit``."""
        ...

    async def close(self) -> None: ...


class SshConnection(Protocol):
    """Une connexion SSH ouverte, authentifiée, sa clé d'hôte vérifiée."""

    @property
    def host_key(self) -> HostKeySeen: ...

    @property
    def closed(self) -> bool: ...

    async def run(self, command: str, *, stdin: str = "", timeout_s: float = RUN_S, limit: int = RUN_OUTPUT,
                  hide: Sequence[str] = (), on_output: Callable[[str], None] | None = None) -> Ran:
        """Une commande, sans pty, sur son propre canal. Sa sortie passe d'abord par le masque — chaque valeur de
        ``hide`` sous ses formes, et les formes connues (``contracts/bastion.py``) — puis va, morceau par morceau, à
        ``on_output`` (l'enregistrement, le panneau « Mika » du terminal), et revient bornée à ``limit`` (le début et
        la fin). Au-delà de ``timeout_s``, elle est interrompue."""
        ...

    async def shell(self, *, cols: int = 80, rows: int = 24, term: str = TERM) -> Shell: ...

    async def files(self) -> RemoteFiles: ...

    def through(self, name: str) -> Route:
        """La route d'un rebond par cette connexion (``name`` : ``rebond:<machine>``) : un canal ``direct-tcpip`` vers
        une autre machine que celle-ci joint. Elle tombe quand cette connexion se ferme."""
        ...

    async def close(self) -> None: ...


class SshClient(Protocol):
    """Le client SSH du serveur de Mika (``adapters/ssh``)."""

    async def connect(self, target: Target, login: Login, route: Route, *, host_key: str = "",
                      timeout_s: float = CONNECT_S) -> SshConnection:
        """Une connexion à ``target`` par ``route``, avec ``login``. ``host_key`` : l'empreinte confirmée (vide :
        aucune) ; une autre, ou aucune, refuse (``HostKeyUnknown``, ``HostKeyChanged``) avant l'authentification."""
        ...


__all__ = ["CONNECT_S", "FILE_MAX", "ROUTE_JUMP", "ROUTE_KINDS", "ROUTE_RELAY", "ROUTE_SERVER", "ROUTE_WORDS", "RUN_OUTPUT",
           "RUN_S", "TERM", "AuthFailed", "HostKeyChanged", "HostKeySeen", "HostKeyUnknown", "Login", "Ran",
           "RemoteFileError", "RemoteFiles", "Route", "RouteKind", "RouteRefused", "Shell", "SshClient", "SshConnection",
           "SshError", "SshMissing", "Target", "Unreachable", "Written", "route_name", "route_of"]
