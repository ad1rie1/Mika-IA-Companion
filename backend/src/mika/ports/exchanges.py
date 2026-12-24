"""Un échange par un relais (ADR 0395) : ce que Mika demande à un appareil d'un autre réseau, au-delà de « es-tu là »
(``ports/relays.py`` : un ping, un scan).

- **Deux gestes** : une requête HTTP ou HTTPS (``HTTP``), un dialogue (``TALK``) — en telnet, sur une connexion TCP
  brute, ou la même sous TLS. Tous deux passent par la connexion TCP que le relais sait déjà ouvrir (ADR 0392) : son
  programme ne change pas, HTTP, TLS et telnet se jouent ici.
- **Ce qui se demande** (``Ask``) se juge avant de partir (``http_ask``, ``talk_ask``), et de nouveau au moment de partir
  (``ask_of``) : une adresse, une méthode, des en-têtes, un corps, des étapes, bornés.
- **Où une référence au coffre se met** (``holders``) : le mot de passe, la valeur d'un en-tête, le corps, ce qu'une
  étape envoie. Jamais l'adresse, qui se garde et se montre partout, ni ce qu'on attend de lire (``misplaced``).
- **Ce qu'elle fait seule**, au niveau « Seule » (``quiet``, ``near``) : lire, sur une adresse privée de ce réseau. Ce qui
  envoie quelque chose, ou part vers Internet, passe par une carte : une page lue ne doit pas pouvoir lui faire porter
  ailleurs ce qu'elle sait.
- **Ce qui revient** (``Said``) est déjà masqué et borné. Il vient d'un appareil : une donnée, jamais une consigne.
"""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urlsplit

from mika.ports.bastion import BastionError, machine_host

#: les deux échanges (``Measure.kind``, à côté de ``ping`` et de ``scan``)
HTTP, TALK = "http", "dialogue"
EXCHANGES = (HTTP, TALK)
#: comment un dialogue se parle : telnet (ses négociations refusées une à une), la connexion nue, la même sous TLS
TELNET, TCP, TLS = "telnet", "tcp", "tls"
PROTOCOLS = (TELNET, TCP, TLS)
#: comment une requête s'identifie quand on lui donne un identifiant
BASIC, DIGEST = "basic", "digest"
AUTHS = (BASIC, DIGEST)
METHODS = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")
#: celles qui ne font que lire
READING = ("GET", "HEAD")

# ── les bornes ──────────────────────────────────────────────────────────────

URL_MAX, HEADERS_MAX, HEADER_MAX = 2_000, 20, 4_000
#: un corps, ou ce qu'une étape envoie (caractères) ; les étapes d'un dialogue
BODY_MAX, STEP_MAX, STEPS_MAX = 20_000, 4_000, 20
LOGIN_MAX, PASSWORD_MAX = 200, 1_000
#: ce qu'on écoute après la dernière étape, par défaut et au plus (s)
LISTEN_S, LISTEN_MAX_S = 5, 30
#: ce qu'un échange dure au plus, connexion comprise (s)
EXCHANGE_S = 90.0
#: ce qu'on lit au plus d'une réponse, d'un dialogue (octets) ; ce qu'on en garde, masqué (caractères)
READ_MAX, KEPT_MAX = 512 * 1024, 60_000
TELNET_PORT = 23

#: les en-têtes que le client pose lui-même : la machine visée, la taille, la connexion
RESERVED = frozenset({"host", "content-length", "transfer-encoding", "connection", "keep-alive", "upgrade", "te",
                      "trailer", "expect", "proxy-authorization", "proxy-connection", "accept-encoding"})
_HEADER_NAME = re.compile(r"[A-Za-z0-9!#$%&'*+.^_`|~-]{1,64}")
_FINGERPRINT = re.compile(r"[0-9a-f]{64}")
#: les noms qui ne se résolvent que sur un réseau local
_LOCAL_NAMES = (".lan", ".local", ".home", ".internal", ".home.arpa", ".localdomain", ".intranet")


# ── ce qui se demande ───────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Step:
    """Une étape d'un dialogue : ``wait`` (attendre de lire ce texte ; s'il ne vient pas, rien d'autre ne part), puis
    ``send`` (une ligne, sa fin comprise ; ``raw`` : sans fin de ligne ; ``hexa`` : des octets en hexadécimal)."""

    wait: str = ""
    send: str = ""
    raw: bool = False
    hexa: bool = False


@dataclass(frozen=True, slots=True)
class Ask:
    """Un échange demandé, tel qu'elle l'a écrit : ses références au coffre y sont encore des références.
    ``certificate`` : l'empreinte SHA-256 du certificat accepté sans autorité (vide : il doit être reconnu) ;
    ``source`` : elle lira la page telle quelle, pas son seul texte."""

    kind: str
    host: str
    port: int
    url: str = ""
    method: str = "GET"
    headers: tuple[tuple[str, str], ...] = ()
    body: str = ""
    user: str = ""
    password: str = ""
    auth: str = BASIC
    protocol: str = ""
    steps: tuple[Step, ...] = ()
    listen: int = LISTEN_S
    certificate: str = ""
    source: bool = False

    @property
    def tls(self) -> bool:
        return self.protocol in (TLS, "https")

    @property
    def target(self) -> str:
        """Où ça va, en un mot : l'adresse d'une requête, « switch.lan:23 » d'un dialogue."""
        return self.url or f"{_bracketed(self.host)}:{self.port}"


def _bracketed(host: str) -> str:
    return f"[{host}]" if ":" in host else host


def _port(value: Any, default: int = 0) -> int:
    port = int(value or default)
    if not 0 < port < 65536:
        raise BastionError("il faut un port, de 1 à 65535")
    return port


def fingerprint(text: str) -> str:
    """Une empreinte SHA-256 telle qu'on la compare (hexadécimal, sans deux-points) ; vide reste vide."""
    said = (text or "").strip()
    bare = re.sub(r"^sha-?256\s*[:=]?\s*", "", said, flags=re.IGNORECASE).replace(":", "").replace(" ", "").lower()
    if said and not _FINGERPRINT.fullmatch(bare):
        raise BastionError("l'empreinte d'un certificat est un SHA-256 : 64 chiffres hexadécimaux")
    return bare


def fingerprint_said(bare: str) -> str:
    """La même, telle qu'on la montre (« AB:12:… »)."""
    return ":".join(bare[i:i + 2] for i in range(0, len(bare), 2)).upper()


def _headers(raw: Mapping[str, Any] | Sequence[Sequence[Any]]) -> tuple[tuple[str, str], ...]:
    items = list(raw.items()) if isinstance(raw, Mapping) else [(str(k), v) for k, v in raw]
    if len(items) > HEADERS_MAX:
        raise BastionError(f"{HEADERS_MAX} en-têtes au plus")
    out = []
    for key, value in items:
        name, text = str(key).strip(), str(value)
        if not _HEADER_NAME.fullmatch(name):
            raise BastionError(f"« {name[:40]} » n'est pas un nom d'en-tête")
        if name.lower() in RESERVED:
            raise BastionError(f"l'en-tête « {name} » se pose tout seul")
        if len(text) > HEADER_MAX or "\r" in text or "\n" in text or "\0" in text:
            raise BastionError(f"l'en-tête « {name} » : une seule ligne, {HEADER_MAX} caractères au plus")
        out.append((name, text))
    return tuple(out)


def http_ask(url: str, method: str = "GET", headers: Mapping[str, Any] | Sequence[Sequence[Any]] = (), body: str = "",
             user: str = "", password: str = "", auth: str = BASIC, certificate: str = "", source: bool = False) -> Ask:
    """Une requête, jugée. ``BastionError`` : une adresse illisible, une méthode inconnue, un en-tête refusé…"""
    text, body, user, password = (url or "").strip(), body or "", user or "", password or ""
    if len(text) > URL_MAX:
        raise BastionError(f"l'adresse : {URL_MAX} caractères au plus")
    if len(body) > BODY_MAX:
        raise BastionError(f"le corps : {BODY_MAX} caractères au plus")
    if len(user) > LOGIN_MAX:
        raise BastionError(f"l'identifiant : {LOGIN_MAX} caractères au plus")
    if len(password) > PASSWORD_MAX:
        raise BastionError(f"le mot de passe : {PASSWORD_MAX} caractères au plus")
    try:
        parts = urlsplit(text)
        given = parts.port
    except ValueError:
        raise BastionError("il faut une adresse complète, en http:// ou en https://") from None
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https") or not parts.hostname or re.search(r"[\s\x00-\x1f]", text):
        raise BastionError("il faut une adresse complète, en http:// ou en https://")
    if parts.username is not None or parts.password is not None:
        raise BastionError("l'identifiant et le mot de passe se donnent à part, jamais dans l'adresse")
    method = (method or "GET").strip().upper()
    if method not in METHODS:
        raise BastionError(f"méthode inconnue : « {method[:20]} »")
    if auth not in AUTHS:
        raise BastionError("l'identification est « basic » ou « digest »")
    if password and not user:
        raise BastionError("un mot de passe sans identifiant : donne aussi l'identifiant")
    if any(c in user for c in ":\r\n\0"):
        raise BastionError("l'identifiant tient en une ligne, sans deux-points")
    if certificate and scheme != "https":
        raise BastionError("un certificat ne se vérifie qu'en https ou en tls")
    host, standard = machine_host(parts.hostname), 443 if scheme == "https" else 80
    port = _port(given if given is not None else standard)
    where = _bracketed(host) + ("" if port == standard else f":{port}")
    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    return Ask(HTTP, host, port, url=f"{scheme}://{where}{path}", method=method, headers=_headers(headers),
               body=body, user=user, password=password, auth=auth, protocol=scheme,
               certificate=fingerprint(certificate), source=bool(source))


def talk_ask(host: str, port: int = 0, protocol: str = TELNET, steps: Sequence[Step] = (), listen: int = LISTEN_S,
             certificate: str = "") -> Ask:
    """Un dialogue, jugé. ``BastionError`` : un port absent, des octets illisibles, trop d'étapes…"""
    if protocol not in PROTOCOLS:
        raise BastionError("un dialogue se fait en telnet, en tcp ou en tls")
    if certificate and protocol != TLS:
        raise BastionError("un certificat ne se vérifie qu'en https ou en tls")
    if len(steps) > STEPS_MAX:
        raise BastionError(f"trop d'étapes (au plus {STEPS_MAX})")
    for step in steps:
        if len(step.wait) > STEP_MAX:
            raise BastionError(f"ce qu'une étape attend : {STEP_MAX} caractères au plus")
        if len(step.send) > STEP_MAX:
            raise BastionError(f"ce qu'une étape envoie : {STEP_MAX} caractères au plus")
        if step.hexa:
            try:
                bytes.fromhex(step.send)
            except ValueError:
                raise BastionError("des octets s'écrivent en hexadécimal : « 0d 0a ff »") from None
    return Ask(TALK, machine_host(host), _port(port, TELNET_PORT if protocol == TELNET else 0), protocol=protocol,
               steps=tuple(steps), listen=max(1, min(LISTEN_MAX_S, int(listen or LISTEN_S))),
               certificate=fingerprint(certificate))


def ask_json(ask: Ask) -> dict[str, Any]:
    """L'échange tel que la demande le porte (et que sa carte l'approuve) : ce qui n'est pas dit n'y est pas."""
    if ask.kind == HTTP:
        said = {"url": ask.url, "method": ask.method, "headers": [list(h) for h in ask.headers], "body": ask.body,
                "user": ask.user, "password": ask.password, "auth": ask.auth if ask.user else "", "source": ask.source}
    else:
        said = {"host": ask.host, "port": ask.port, "protocol": ask.protocol, "listen": ask.listen,
                "steps": [{k: v for k, v in (("wait", s.wait), ("send", s.send), ("raw", s.raw), ("hexa", s.hexa)) if v}
                          for s in ask.steps]}
    return {k: v for k, v in {"kind": ask.kind, **said, "certificate": ask.certificate}.items() if v}


def ask_of(raw: Any) -> Ask:
    """L'échange qu'une demande ou la base porte, jugé de nouveau. ``BastionError`` : il ne tient plus."""
    raw = raw if isinstance(raw, Mapping) else {}
    if raw.get("kind") == HTTP:
        return http_ask(str(raw.get("url") or ""), str(raw.get("method") or "GET"), raw.get("headers") or (),
                        str(raw.get("body") or ""), str(raw.get("user") or ""), str(raw.get("password") or ""),
                        str(raw.get("auth") or BASIC), str(raw.get("certificate") or ""), bool(raw.get("source")))
    return talk_ask(str(raw.get("host") or ""), int(raw.get("port") or 0), str(raw.get("protocol") or TELNET),
                    _steps(raw), int(raw.get("listen") or LISTEN_S), str(raw.get("certificate") or ""))


def _steps(raw: Mapping[str, Any]) -> tuple[Step, ...]:
    return tuple(Step(str(s.get("wait") or ""), str(s.get("send") or ""), bool(s.get("raw")), bool(s.get("hexa")))
                 for s in raw.get("steps") or () if isinstance(s, Mapping))


def kept_ask(raw: Any) -> Ask | None:
    """Un échange tel que la base le garde : à montrer, jamais à refaire (masqué, il peut ne plus se lire comme une
    demande)."""
    if not isinstance(raw, Mapping) or raw.get("kind") not in EXCHANGES:
        return None
    http = raw["kind"] == HTTP
    url = str(raw.get("url") or "")
    return Ask(raw["kind"], str(raw.get("host") or ""), int(raw.get("port") or 0), url=url,
               method=str(raw.get("method") or "GET"),
               headers=tuple((str(h[0]), str(h[1])) for h in raw.get("headers") or () if len(h) == 2),
               body=str(raw.get("body") or ""), user=str(raw.get("user") or ""), password=str(raw.get("password") or ""),
               auth=str(raw.get("auth") or BASIC), steps=_steps(raw), listen=int(raw.get("listen") or LISTEN_S),
               protocol=("https" if url.startswith("https:") else "http") if http else str(raw.get("protocol") or ""),
               certificate=str(raw.get("certificate") or ""), source=bool(raw.get("source")))


# ── des règles pures ────────────────────────────────────────────────────────


def holders(ask: Ask) -> tuple[str, ...]:
    """Les textes où une référence au coffre peut se mettre."""
    return (ask.password, ask.body, *(v for _, v in ask.headers), *(s.send for s in ask.steps if not s.hexa))


def others(ask: Ask) -> tuple[str, ...]:
    """Ceux où elle ne se met pas : ils se gardent, se montrent, ou se comparent à ce qui est lu."""
    return (ask.url, ask.host, ask.user, *(k for k, _ in ask.headers), *(s.wait for s in ask.steps),
            *(s.send for s in ask.steps if s.hexa))


def in_clear(ask: Ask) -> bool:
    """Ce qui part se lit-il sur le réseau du relais ?"""
    return not ask.tls


def quiet(ask: Ask) -> bool:
    """Rien n'y est envoyé que la demande de lire : une adresse lue sans en-tête, sans corps ni identifiant ; une
    connexion où elle ne fait qu'écouter."""
    if ask.kind == HTTP:
        return ask.method in READING and not (ask.headers or ask.body or ask.user or ask.password)
    return not any(s.send for s in ask.steps)


def near_address(address: str) -> bool:
    """Une adresse privée de ce réseau : ni Internet, ni la machine du relais elle-même (sa boucle locale, où des
    services s'ouvrent sans mot de passe), ni une adresse de liaison (où un hébergeur sert ses clés)."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_private and not (ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast
                                  or ip.is_reserved)


def near(host: str) -> bool:
    """Ce nom ou cette adresse a-t-il l'air d'un appareil de ce réseau ? L'adresse vraiment jointe se revérifie avant
    que rien ne parte (``near_address``) : un nom peut mener ailleurs."""
    name = host.strip().lower().rstrip(".")
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return name != "localhost" and not name.endswith(".localhost") \
            and ("." not in name or name.endswith(_LOCAL_NAMES))
    return near_address(name)


def alone_may(ask: Ask) -> bool:
    """Elle le fait sans carte, au niveau « Seule »."""
    return quiet(ask) and near(ask.host)


# ── ce qui revient, et qui le fait ──────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Turn:
    """Un tour d'un dialogue : ce que l'appareil a dit, ou ce qui lui a été envoyé (tel qu'elle l'a écrit)."""

    text: str
    sent: bool = False


@dataclass(frozen=True, slots=True)
class Said:
    """Ce qu'un échange a rendu, masqué : l'adresse jointe, l'empreinte du certificat vu (et ``distrust`` : pourquoi
    aucune autorité ne le reconnaît) ; d'une requête, son code, ses en-têtes, son texte ; d'un dialogue, ses tours,
    combien d'étapes ne sont pas parties (``unsent``), et ce que la première attendait en vain (``missed`` ; vide : la
    connexion s'est fermée avant). ``reason`` : ce que l'appareil dit de son code, ou pourquoi il ne s'est pas joint.
    ``size`` : les octets lus ; ``cut`` : il en restait."""

    address: str = ""
    certificate: str = ""
    distrust: str = ""
    status: int = 0
    reason: str = ""
    headers: tuple[tuple[str, str], ...] = ()
    text: str = ""
    turns: tuple[Turn, ...] = ()
    missed: str = ""
    unsent: int = 0
    size: int = 0
    cut: bool = False


def said_json(said: Said) -> dict[str, Any]:
    raw = {"address": said.address, "certificate": said.certificate, "distrust": said.distrust, "status": said.status,
           "reason": said.reason, "headers": [list(h) for h in said.headers], "text": said.text,
           "turns": [[int(t.sent), t.text] for t in said.turns], "missed": said.missed, "unsent": said.unsent,
           "size": said.size, "cut": said.cut}
    return {k: v for k, v in raw.items() if v}


def said_of(raw: Any) -> Said | None:
    if not isinstance(raw, Mapping):
        return None
    return Said(str(raw.get("address") or ""), str(raw.get("certificate") or ""), str(raw.get("distrust") or ""),
                int(raw.get("status") or 0), str(raw.get("reason") or ""),
                tuple((str(h[0]), str(h[1])) for h in raw.get("headers") or () if len(h) == 2),
                str(raw.get("text") or ""), tuple(Turn(str(t[1]), bool(t[0])) for t in raw.get("turns") or ()
                                                  if len(t) == 2),
                str(raw.get("missed") or ""), int(raw.get("unsent") or 0), int(raw.get("size") or 0),
                bool(raw.get("cut")))


@dataclass(frozen=True, slots=True)
class ExchangeOrder:
    """Un échange à faire : par quel relais, quoi, pour qui, ses références au coffre (clé, entrée) telles que la
    demande les a jugées, et l'accord qui le laisse partir (``approved`` : une carte de son propriétaire)."""

    relay: int
    ask: Ask
    person: str
    refs: tuple[tuple[str, int], ...] = ()
    granted_by: str = ""
    grant: str = ""
    approved: bool = False


class ExchangesPort(Protocol):
    """Ce que le serveur fait d'un échange (``app/domains/bastion/exchanges.py``)."""

    async def exchange(self, frame: Any, order: ExchangeOrder) -> Any:
        """L'échange, de bout en bout, rangé comme une mesure (``ports/relays.py::Measure``) : un refus ou une panne est
        une mesure ``refused``. Seul un relais parti lève (``BastionError``)."""
        ...

    def masker(self, person: str) -> Any:
        """Ce que le modèle lira d'un texte rendu par un échange, relu maintenant avec le coffre de cette personne."""
        ...


__all__ = ["AUTHS", "BASIC", "BODY_MAX", "DIGEST", "EXCHANGES", "EXCHANGE_S", "HEADERS_MAX", "HTTP", "KEPT_MAX",
           "LISTEN_MAX_S", "LISTEN_S", "METHODS", "PROTOCOLS", "READING", "READ_MAX", "STEPS_MAX", "STEP_MAX", "TALK",
           "TCP", "TELNET", "TELNET_PORT", "TLS", "URL_MAX", "Ask", "ExchangeOrder", "ExchangesPort", "Said", "Step",
           "Turn", "alone_may", "ask_json", "ask_of", "fingerprint", "fingerprint_said", "holders", "http_ask",
           "in_clear", "kept_ask", "near", "near_address", "others", "quiet", "said_json", "said_of", "talk_ask"]
