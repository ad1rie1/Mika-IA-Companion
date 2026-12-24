"""Mika relaie (ADR 0392) : un programme posé sur une machine d'un autre réseau (``services/mika-relaie``), qui se
branche de lui-même au serveur et lui prête trois gestes depuis ce réseau — ouvrir une connexion TCP (la route
``relais:<numéro>`` d'une machine du bastion : des octets déjà chiffrés, ADR 0331 ; ou un échange de Mika avec un
appareil, ``ports/exchanges.py``, ADR 0395), pinger, chercher les appareils et leurs ports ouverts.

- **Un relais** (``Relay``) est à une personne : son nom, sa clé pour le code, à quoi il sert, le niveau de Mika
  dessus (les quatre d'une machine, ``ports/bastion.py::LEVELS`` ; « Sur ton accord » au départ), et ce qu'il a dit de
  lui à son dernier branchement (la machine, son système, ses réseaux). La base ne garde que l'empreinte de sa clé de
  branchement (``mkr_…``), jamais la clé.
- **Une mesure** (``Measure``) : un ping, un scan ou un échange, qui l'a demandé, pour qui, par quel accord, ce qui a répondu.
  Tout s'inscrit, comme une session (ADR 0334).
- **Ce qui se demande** se juge ici, avant de partir (``ping_targets``, ``scan_targets``, ``scan_ports``) : des
  adresses, des noms, des réseaux, bornés. Un réseau entier ne se balaie que s'il est privé : sur Internet, une
  adresse à la fois.
- **Le registre** (``RelaysPort``) tient les relais branchés (en mémoire) : la route d'une machine, une mesure.
"""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from mika.ports.bastion import ASK, BastionError, machine_host
from mika.ports.exchanges import EXCHANGES, HTTP, TALK, Ask, Said
from mika.ports.ssh import ROUTE_RELAY, ROUTE_SERVER, Route, Unreachable, route_name, route_of

#: une clé de branchement : ce préfixe, puis 32 octets tirés (``adapters/web/gate.py::new_key``)
KEY_PREFIX = "mkr_"
#: les deux mesures, et les deux échanges rangés avec elles (``ports/exchanges.py``, ADR 0395)
PING, SCAN = "ping", "scan"
KINDS = (PING, SCAN, *EXCHANGES)
KIND_WORDS = {PING: "Ping", SCAN: "Scan", HTTP: "Requête", TALK: "Dialogue"}

# ── les bornes ──────────────────────────────────────────────────────────────

RELAYS_MAX = 50
#: ce qu'on demande au plus d'un coup : des hôtes à pinger ; des adresses et des ports à scanner
PING_HOSTS_MAX = 64
SCAN_ADDRESSES_MAX = 1024
SCAN_TARGETS_MAX = 32
SCAN_PORTS_MAX = 1024
PINGS, PINGS_MAX = 3, 10
#: ce qu'on attend au plus d'une mesure (s) : le programme s'arrête lui-même un peu avant
MEASURE_S = 310.0
#: ce qu'on garde au plus de ce qu'un relais dit de lui, d'un service, d'un appareil (caractères)
HOSTNAME_MAX, SYSTEM_MAX, VERSION_MAX, BANNER_MAX, NAME_SEEN_MAX = 120, 60, 40, 200, 253
NETWORKS_MAX = 20

#: les services courants, par port : ce qu'un scan cherche quand on ne dit pas de ports, et leur nom
SERVICES = {
    21: "ftp", 22: "ssh", 23: "telnet", 25: "smtp", 53: "dns", 80: "http", 81: "http", 88: "kerberos", 110: "pop3",
    111: "rpcbind", 135: "msrpc", 139: "netbios", 143: "imap", 389: "ldap", 443: "https", 445: "smb", 465: "smtps",
    515: "lpd", 548: "afp", 554: "rtsp", 587: "submission", 631: "ipp", 636: "ldaps", 873: "rsync", 993: "imaps",
    995: "pop3s", 1080: "socks", 1433: "mssql", 1521: "oracle", 1723: "pptp", 1883: "mqtt", 2049: "nfs",
    2222: "ssh", 2375: "docker", 3000: "http", 3128: "proxy", 3260: "iscsi", 3306: "mysql", 3389: "rdp",
    5000: "http", 5001: "https", 5060: "sip", 5432: "postgresql", 5900: "vnc", 5985: "winrm", 6379: "redis",
    7000: "airplay", 8000: "http", 8006: "proxmox", 8008: "chromecast", 8080: "http", 8081: "http", 8123: "home-assistant",
    8443: "https", 8883: "mqtts", 8888: "http", 9000: "http", 9090: "http", 9100: "imprimante", 9200: "elasticsearch",
    10000: "webmin", 11211: "memcached", 27017: "mongodb", 32400: "plex", 62078: "iphone",
}


class RelayAway(Unreachable):
    """Le relais n'est pas branché, ou vient de se débrancher : rien ne passe par lui pour l'instant."""


# ── ce que la base garde ────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Relay:
    """Un relais déclaré : à qui, son nom, sa clé pour le code, à quoi il sert, le niveau de Mika dessus. ``seen`` : son
    dernier branchement (0 : jamais) ; ``hostname``, ``system``, ``version``, ``networks`` : ce qu'il a dit de lui ce
    jour-là ; ``address`` : d'où il s'est branché ; ``packed``, ``packed_for`` : quand le zip qui porte sa clé
    d'aujourd'hui a été fait (0 : aucun), et pour quel système."""

    id: int
    owner: str
    key: str
    name: str
    purpose: str = ""
    level: str = ASK
    created: int = 0
    updated: int = 0
    seen: int = 0
    hostname: str = ""
    system: str = ""
    version: str = ""
    networks: tuple[str, ...] = ()
    address: str = ""
    packed: int = 0
    packed_for: str = ""


@dataclass(frozen=True, slots=True)
class RelayChange:
    """Ce qui change d'un relais ; ``None`` : rien. ``key`` vide : tirée à nouveau du nom."""

    name: str | None = None
    key: str | None = None
    purpose: str | None = None
    level: str | None = None


@dataclass(frozen=True, slots=True)
class OpenPort:
    """Un port ouvert, et ce que le service a dit de lui-même en premier (vide : rien)."""

    port: int
    banner: str = ""


@dataclass(frozen=True, slots=True)
class Seen:
    """Un hôte mesuré : ce qu'on avait demandé (``host`` : un ping), son adresse, le nom que son réseau lui donne, son
    adresse matérielle (le même réseau seulement), son temps de réponse moyen (0 : pas mesuré), combien de pings partis
    et revenus, comment il a répondu (``icmp``, ``arp``, ``tcp:<port>``), ses ports ouverts (un scan) ; ``why`` :
    pourquoi rien (``unknown_host``)."""

    address: str
    host: str = ""
    name: str = ""
    mac: str = ""
    ms: float = 0.0
    sent: int = 0
    received: int = 0
    method: str = ""
    ports: tuple[OpenPort, ...] = ()
    why: str = ""


@dataclass(frozen=True, slots=True)
class MeasureDraft:
    """Une mesure à faire, déjà jugée : quoi, qui la demande (une personne, elle), pour qui, sur quoi, et l'accord qui
    la laisse partir (``ports/bastion.py::GRANTS``) ; ``asked`` : ce qu'un échange demande, masqué (ADR 0395)."""

    relay: int
    kind: str
    who: str
    targets: tuple[str, ...]
    ports: tuple[int, ...] = ()
    count: int = PINGS
    person: str = ""
    granted_by: str = ""
    grant: str = ""
    asked: Ask | None = None


@dataclass(frozen=True, slots=True)
class Measure:
    """Une mesure rangée : la demande, son début, sa fin (0 : en cours), combien d'adresses essayées, ce qui a répondu ;
    ``refused`` : pourquoi elle n'est pas allée au bout (``ports/bastion.py::REFUSALS``) ; ``asked``, ``said`` : ce
    qu'un échange a demandé et ce qu'il a rendu, masqués (``None`` : un ping, un scan)."""

    id: int
    relay: int
    kind: str
    who: str
    targets: tuple[str, ...]
    ports: tuple[int, ...] = ()
    person: str = ""
    granted_by: str = ""
    grant: str = ""
    started: int = 0
    ended: int = 0
    tried: int = 0
    seen: tuple[Seen, ...] = ()
    refused: str = ""
    asked: Ask | None = None
    said: Said | None = None


# ── des règles pures ────────────────────────────────────────────────────────


def relay_route(relay: int) -> str:
    """La route d'une machine jointe par ce relais (``relais:<numéro>``)."""
    return route_name(ROUTE_RELAY, relay)


def relay_of(route: str) -> int:
    """Le numéro du relais d'une route ``relais:<numéro>`` ; 0 pour une autre."""
    found = route_of(route)
    return int(found[1]) if found and found[0] == ROUTE_RELAY and found[1].isdigit() else 0


def relays_of(routes: Iterable[str]) -> tuple[int, ...]:
    """Les relais que nomment ces routes, dans l'ordre."""
    return tuple(n for n in (relay_of(r) for r in routes) if n)


def way_to(routes: Sequence[str], since: Callable[[int], int]) -> int | None:
    """Par où joindre une machine sans rebond : 0, la route serveur ; sinon le numéro du relais ; ``None`` : elle n'a
    que des rebonds. Ses routes valent dans leur ordre, un relais débranché (``since`` : 0) cédant la place à la
    suivante ; si tous le sont, le premier (qui dira qu'il n'est pas branché)."""
    direct = [relay_of(r) for r in routes if r == ROUTE_SERVER or relay_of(r)]
    return next((n for n in direct if not n or since(n)), direct[0] if direct else None)


def direct_route(relay: int) -> str:
    """Le nom d'une route sans rebond : par ce relais, ou la route serveur (0)."""
    return relay_route(relay) if relay else ROUTE_SERVER


def ping_targets(items: Sequence[str]) -> tuple[str, ...]:
    """Les hôtes d'un ping : des adresses ou des noms, sans doublon. ``BastionError`` sinon."""
    out = tuple(dict.fromkeys(machine_host(x) for x in items if (x or "").strip()))
    if not out:
        raise BastionError("il faut au moins une adresse ou un nom")
    if len(out) > PING_HOSTS_MAX:
        raise BastionError(f"trop d'hôtes à pinger ({len(out)}, au plus {PING_HOSTS_MAX})")
    return out


def scan_targets(items: Sequence[str]) -> tuple[str, ...]:
    """Ce qu'un scan parcourt : des adresses, des noms, des réseaux (``192.168.1.0/24``), sans doublon. Un réseau n'est
    permis que privé, et le tout tient en ``SCAN_ADDRESSES_MAX`` adresses. ``BastionError`` sinon."""
    out: dict[str, int] = {}
    for item in items:
        text = (item or "").strip()
        if not text:
            continue
        if "/" not in text:
            out[machine_host(text)] = 1
            continue
        try:
            net = ipaddress.ip_network(text, strict=False)
        except ValueError:
            raise BastionError(f"réseau illisible : « {text[:60]} »") from None
        if net.num_addresses > 1 and (net[0].is_global or net[-1].is_global):
            raise BastionError(f"« {net} » n'est pas un réseau privé : sur Internet, une adresse à la fois")
        out[str(net)] = net.num_addresses
    if not out:
        raise BastionError("il faut au moins une adresse, un nom ou un réseau")
    if len(out) > SCAN_TARGETS_MAX or sum(out.values()) > SCAN_ADDRESSES_MAX:
        raise BastionError(f"trop d'adresses à scanner d'un coup (au plus {SCAN_ADDRESSES_MAX}, un /22)")
    return tuple(out)


_SPAN = re.compile(r"(\d{1,5})(?:\s*-\s*(\d{1,5}))?")


def scan_ports(text: str) -> tuple[int, ...]:
    """Les ports d'un scan (« 22,80,8000-8100 ») ; vide : les services courants (``SERVICES``). ``BastionError`` s'ils
    sont illisibles, ou trop."""
    parts = [p.strip() for p in (text or "").split(",") if p.strip()]
    if not parts:
        return tuple(SERVICES)
    out: set[int] = set()
    for part in parts:
        found = _SPAN.fullmatch(part)
        first, last = (int(found[1]), int(found[2] or found[1])) if found else (0, 0)
        if not 0 < first <= last < 65536:
            raise BastionError(f"ports illisibles : « {part[:40]} » (22, 80, 8000-8100)")
        out.update(range(first, min(last, first + SCAN_PORTS_MAX) + 1))
        if len(out) > SCAN_PORTS_MAX:
            raise BastionError(f"trop de ports d'un coup (au plus {SCAN_PORTS_MAX})")
    return tuple(sorted(out))


def ports_text(ports: Sequence[int]) -> str:
    """Des ports tels qu'on les écrit (« 22, 80, 8000-8100 »)."""
    spans: list[list[int]] = []
    for port in sorted(set(ports)):
        if spans and port == spans[-1][1] + 1:
            spans[-1][1] = port
        else:
            spans.append([port, port])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in spans)


# ── ce qu'on demande au dehors ──────────────────────────────────────────────


class RelayRows(Protocol):
    """Ce que la base du bastion tient des relais (``adapters/bastion/relays.py``, une part de ``BastionStore``)."""

    def relays(self, *, owner: str | None = None) -> list[Relay]:
        """Les relais (d'une personne : ``owner``), par nom."""
        ...

    def relay(self, relay_id: int) -> Relay | None: ...

    def relay_by_digest(self, digest: str) -> Relay | None:
        """Le relais dont la clé de branchement a cette empreinte."""
        ...

    def add_relay(self, owner: str, name: str, digest: str, *, key: str = "", purpose: str = "",
                  level: str = ASK, packed_for: str = "") -> Relay:
        """Un relais déclaré, par l'empreinte de sa clé (``BastionError`` : un nom vide, une clé pour le code prise) ;
        ``packed_for`` : elle est partie dans un zip, pour ce système."""
        ...

    def edit_relay(self, relay_id: int, change: RelayChange) -> Relay: ...

    def rekey_relay(self, relay_id: int, digest: str, *, packed_for: str = "") -> Relay:
        """Une autre clé de branchement : l'ancienne ne vaut plus ; ``packed_for`` : elle est partie dans un zip, pour
        ce système."""
        ...

    def drop_relay(self, relay_id: int) -> int:
        """Un relais retiré, avec ses mesures ; sa route part des machines (celle qui n'en avait pas d'autre reprend la
        route serveur)."""
        ...

    def relay_said(self, relay_id: int, *, hostname: str = "", system: str = "", version: str = "",
                   networks: Sequence[str] = (), address: str = "") -> Relay:
        """Il vient de se brancher : ce qu'il dit de lui, d'où, et quand."""
        ...

    def relay_left(self, relay_id: int) -> None:
        """Il vient de se débrancher (un relais retiré entre-temps : rien)."""
        ...

    def open_measure(self, draft: MeasureDraft) -> Measure: ...

    def close_measure(self, measure_id: int, *, seen: Sequence[Seen] = (), tried: int = 0,
                      refused: str = "", said: Said | None = None) -> Measure: ...

    def measure(self, measure_id: int) -> Measure | None: ...

    def measures(self, *, relay: int | None = None, opened: bool | None = None, limit: int = 50,
                 offset: int = 0) -> list[Measure]:
        """Les mesures, la plus récente d'abord."""
        ...


class RelaysPort(Protocol):
    """Les relais branchés maintenant (un état d'exécution, en mémoire : ``app/domains/bastion/relays.py``)."""

    def since(self, relay_id: int) -> int:
        """Depuis quand il est branché (µs) ; 0 : il ne l'est pas."""
        ...

    def route(self, relay_id: int) -> Route:
        """La route ``relais:<numéro>`` : une connexion TCP ouverte depuis son réseau (``RelayAway`` s'il n'est pas
        branché)."""
        ...

    async def measure(self, draft: MeasureDraft) -> Measure:
        """Faire une mesure et la ranger, de bout en bout ; rien ne lève : un relais débranché, une panne sont une
        mesure ``refused``."""
        ...

    def begin(self, draft: MeasureDraft) -> Measure:
        """La même, sans l'attendre : la mesure rangée, encore ouverte ; elle se relit quand elle a fini."""
        ...


def service(port: int) -> str:
    """Le nom courant d'un port ; vide : aucun."""
    return SERVICES.get(port, "")


def seen_json(s: Seen) -> dict[str, Any]:
    """Un hôte mesuré, tel que la base le range et que l'API le rend."""
    return {"address": s.address, "host": s.host, "name": s.name, "mac": s.mac, "ms": s.ms, "sent": s.sent,
            "received": s.received, "method": s.method, "why": s.why,
            "ports": [{"port": p.port, "banner": p.banner} for p in s.ports]}


__all__ = ["BANNER_MAX", "HOSTNAME_MAX", "KEY_PREFIX", "KINDS", "KIND_WORDS", "MEASURE_S", "NAME_SEEN_MAX",
           "NETWORKS_MAX", "PING", "PINGS", "PINGS_MAX", "PING_HOSTS_MAX", "RELAYS_MAX", "SCAN", "SCAN_ADDRESSES_MAX",
           "SCAN_PORTS_MAX", "SCAN_TARGETS_MAX", "SERVICES", "SYSTEM_MAX", "VERSION_MAX", "Measure", "MeasureDraft",
           "OpenPort", "Relay", "RelayAway", "RelayChange", "RelayRows", "RelaysPort", "Seen", "direct_route", "ping_targets",
           "ports_text", "relay_of", "relay_route", "relays_of", "scan_ports", "scan_targets", "seen_json", "service",
           "way_to"]
