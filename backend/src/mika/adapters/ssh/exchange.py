"""HTTP, TLS et telnet à travers une route (ADR 0395) : ce que ``ports/exchanges.py`` demande, joué sur la connexion TCP
qu'un relais ouvre (``relay.py``, ADR 0392). Le relais ne porte que des octets : c'est ici qu'un certificat se vérifie.

- **La ligne** (``Line``) : une adresse à joindre par cette route. ``near_only`` : l'adresse vraiment jointe doit être
  privée (``near_address``), vérifiée avant que rien ne parte. Chaque connexion repasse par elle : une requête en
  « digest » en ouvre deux.
- **TLS** : le certificat est reconnu par une autorité, ou son empreinte est celle qu'on attend. Sinon rien n'est
  envoyé, et ``Distrusted`` porte l'empreinte vue, de quoi la faire accepter par une personne.
- **HTTP** (``fetch``) : une requête, sa réponse bornée. Aucune redirection suivie : où aller ensuite se redemande.
- **Un dialogue** (``Talk``) : attendre, envoyer, écouter. Ce qu'une étape attend et qui ne vient pas arrête tout : un mot
  de passe ne part pas vers une autre question que la sienne. Ce qui a été entendu reste, même au délai. En telnet, chaque
  option proposée est refusée (``Telnet``) : l'appareil parle alors en texte simple.

Rien ne se journalise : ni une adresse, ni un octet.
"""

from __future__ import annotations

import asyncio
import hashlib
import ssl
import zlib
from collections import deque
from collections.abc import AsyncIterator, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

import httpcore
import httpx
from anyio import BrokenResourceError, ClosedResourceError, EndOfStream
from anyio.abc import ByteStream
from anyio.streams.tls import TLSAttribute, TLSStream

from mika.ports.exchanges import READ_MAX, near_address
from mika.ports.ssh import Route, SshError

#: comment un appareil la voit : le programme, jamais son nom
USER_AGENT = "mika-relaie"
#: ce qu'on garde au plus d'une connexion qu'on ne lit pas encore (octets), et où elle reprend
HIGH, LOW = 256 * 1024, 64 * 1024
#: une connexion chiffrée qui ne s'établit pas en ce temps ne s'établira pas (s) : l'appareil attend autre chose
SHAKE_S = 15.0
#: ce qu'une étape attend au plus le texte qu'elle veut lire (s)
STEP_S = 15.0
#: une étape qui n'attend rien : ce qu'on laisse à l'appareil pour parler d'abord, et le silence qui dit qu'il a fini
FIRST_S, QUIET_S = 1.5, 0.6
#: après la dernière étape : le silence qui dit qu'il a fini, et ce qu'on écoute au plus un appareil qui parle encore
LAST_QUIET_S, LAST_S = 2.0, 30.0
#: ce qu'on montre au plus d'octets qui ne sont pas du texte
HEX_MAX = 512


class NotNear(SshError):
    """L'adresse jointe n'est pas une adresse privée de ce réseau : rien n'a été envoyé."""


class Distrusted(SshError):
    """Un certificat qu'aucune autorité ne reconnaît, ou qui n'est pas celui qu'on attendait : rien n'a été envoyé."""

    def __init__(self, seen: str, why: str) -> None:
        super().__init__(why)
        self.seen = seen
        self.why = why


class TlsFailed(SshError):
    """La connexion chiffrée n'a pas pu s'établir (l'appareil ne parle pas TLS, ou une version trop vieille)."""


class NotHttp(SshError):
    """Ce qui a répondu ne parle pas HTTP, ou s'est tu avant la fin de ses en-têtes."""


# ── la connexion, vue d'anyio ───────────────────────────────────────────────


class _Wire(asyncio.Protocol):
    """Ce que la connexion d'une route a reçu, et si elle peut encore écrire."""

    def __init__(self) -> None:
        self.transport: Any = None
        self.got: deque[bytes] = deque()
        self.size = 0
        self.over = False
        self.fresh = asyncio.Event()
        self.free = asyncio.Event()
        self.free.set()

    def connection_made(self, transport: Any) -> None:
        self.transport = transport

    def data_received(self, data: bytes) -> None:
        self.got.append(bytes(data))
        self.size += len(data)
        self.fresh.set()
        if self.size > HIGH:
            self.transport.pause_reading()

    def eof_received(self) -> None:
        self.over = True
        self.fresh.set()

    def connection_lost(self, exc: Exception | None) -> None:
        self.over = True
        self.fresh.set()
        self.free.set()

    def pause_writing(self) -> None:
        self.free.clear()

    def resume_writing(self) -> None:
        self.free.set()


class RouteStream(ByteStream):
    """Une connexion d'une route, sous la forme qu'attend ``anyio`` (et son TLS)."""

    def __init__(self, wire: _Wire) -> None:
        self._wire = wire

    async def receive(self, max_bytes: int = 65536) -> bytes:
        wire = self._wire
        while not wire.got:
            if wire.over:
                raise EndOfStream
            wire.fresh.clear()
            await wire.fresh.wait()
        data = wire.got.popleft()
        if len(data) > max_bytes:
            wire.got.appendleft(data[max_bytes:])
            data = data[:max_bytes]
        wire.size -= len(data)
        if wire.size < LOW and not wire.over:
            wire.transport.resume_reading()
        return data

    async def send(self, item: bytes) -> None:
        if self._wire.over or self._wire.transport.is_closing():
            raise BrokenResourceError
        self._wire.transport.write(bytes(item))
        await self._wire.free.wait()

    async def send_eof(self) -> None:
        raise NotImplementedError  # une route ne ferme pas un seul sens

    async def aclose(self) -> None:
        self._wire.transport.close()


@dataclass(slots=True)
class Line:
    """Une adresse jointe par cette route. ``certificate`` : l'empreinte attendue (vide : une autorité doit le
    reconnaître). Après une connexion : ``address`` (l'adresse jointe), ``seen`` (l'empreinte du certificat vu)."""

    route: Route
    host: str
    port: int
    certificate: str = ""
    near_only: bool = False
    address: str = ""
    seen: str = ""

    async def dial(self) -> RouteStream:
        """La connexion nue. ``NotNear`` avant que rien ne parte si l'adresse jointe n'est pas de ce réseau."""
        transport, wire = await self.route.create_connection(_Wire, self.host, self.port)
        peer = transport.get_extra_info("peername")
        self.address = str(peer[0]) if peer else ""
        if self.near_only and not near_address(self.address):
            transport.abort()
            raise NotNear(self.address)
        return RouteStream(wire)

    async def secured(self, stream: RouteStream) -> TLSStream:
        """La même connexion, chiffrée, et son certificat jugé."""
        try:
            tls = await self._shake(stream, blind=bool(self.certificate))
        except ssl.SSLCertVerificationError as exc:
            await stream.aclose()
            raise Distrusted(await self._look(), str(exc.verify_message or exc.reason or "")) from None
        self.seen = _print_of(tls)
        if self.certificate and self.seen != self.certificate:
            await stream.aclose()
            raise Distrusted(self.seen, "")
        return tls

    async def _shake(self, stream: RouteStream, *, blind: bool) -> TLSStream:
        context = ssl.create_default_context()
        if blind:  # l'empreinte en juge, juste après
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
        try:
            async with asyncio.timeout(SHAKE_S):
                return await TLSStream.wrap(stream, hostname=self.host, ssl_context=context, standard_compatible=False)
        except ssl.SSLCertVerificationError:
            raise
        except (ssl.SSLError, TimeoutError, EndOfStream, BrokenResourceError, ClosedResourceError, UnicodeError) as exc:
            await stream.aclose()
            raise TlsFailed(str(getattr(exc, "reason", "") or "")) from exc

    async def _look(self) -> str:
        """L'empreinte d'un certificat refusé : une autre connexion, refermée sans rien y dire."""
        stream = await self.dial()
        try:
            self.seen = _print_of(await self._shake(stream, blind=True))
        finally:
            await stream.aclose()
        return self.seen


def _print_of(tls: TLSStream) -> str:
    raw = tls.extra(TLSAttribute.peer_certificate_binary, None)
    return hashlib.sha256(raw).hexdigest() if raw else ""


# ── une requête ─────────────────────────────────────────────────────────────


class _HttpStream(httpcore.AsyncNetworkStream):
    def __init__(self, line: Line, stream: Any) -> None:
        self._line = line
        self._stream = stream

    async def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        try:
            return await self._stream.receive(max_bytes)
        except EndOfStream:
            return b""
        except (BrokenResourceError, ClosedResourceError) as exc:
            raise httpcore.ReadError from exc

    async def write(self, buffer: bytes, timeout: float | None = None) -> None:
        if not buffer:
            return
        try:
            await self._stream.send(buffer)
        except (BrokenResourceError, ClosedResourceError) as exc:  # il répond parfois sans tout lire
            raise httpcore.WriteError from exc

    async def aclose(self) -> None:
        await self._stream.aclose()

    async def start_tls(self, ssl_context: ssl.SSLContext, server_hostname: str | None = None,
                        timeout: float | None = None) -> httpcore.AsyncNetworkStream:
        return _HttpStream(self._line, await self._line.secured(self._stream))

    def get_extra_info(self, info: str) -> Any:
        return None


class _Backend(httpcore.AsyncNetworkBackend):
    def __init__(self, line: Line) -> None:
        self._line = line

    async def connect_tcp(self, host: str, port: int, timeout: float | None = None, local_address: str | None = None,
                          socket_options: Iterable[Any] | None = None) -> httpcore.AsyncNetworkStream:
        return _HttpStream(self._line, await self._line.dial())

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)


class _Body(httpx.AsyncByteStream):
    def __init__(self, stream: Any) -> None:
        self._stream = stream

    async def __aiter__(self) -> AsyncIterator[bytes]:
        async for part in self._stream:
            yield part

    async def aclose(self) -> None:
        await self._stream.aclose()


class _Through(httpx.AsyncBaseTransport):
    """Le client HTTP sur cette ligne : ni mandataire, ni autre machine que la sienne."""

    def __init__(self, line: Line) -> None:
        self._pool = httpcore.AsyncConnectionPool(network_backend=_Backend(line), max_connections=2,
                                                  ssl_context=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT))

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        got = await self._pool.handle_async_request(httpcore.Request(
            method=request.method, headers=request.headers.raw, content=request.stream, extensions=request.extensions,
            url=httpcore.URL(scheme=url.raw_scheme, host=url.raw_host, port=url.port, target=url.raw_path)))
        return httpx.Response(got.status, headers=got.headers, stream=_Body(got.stream), extensions=got.extensions)

    async def aclose(self) -> None:
        await self._pool.aclose()


@dataclass(frozen=True, slots=True)
class Got:
    """Une réponse : son code, ses en-têtes, ses octets (décompressés, bornés) ; ``cut`` : il en restait."""

    status: int
    reason: str
    headers: tuple[tuple[str, str], ...]
    data: bytes
    charset: str = ""
    cut: bool = False


def _unpacked(data: bytes, encoding: str) -> tuple[bytes, bool]:
    """Une réponse compressée (des appareils compressent sans qu'on le demande), sans jamais en déplier plus que
    ``READ_MAX`` ; illisible, elle reste telle quelle."""
    if encoding.strip().lower() not in ("gzip", "x-gzip", "deflate") or not data:
        return data, False
    for bits in (47, -15):  # gzip ou zlib, puis « deflate » nu
        opened = zlib.decompressobj(bits)
        try:
            return opened.decompress(data, READ_MAX), bool(opened.unconsumed_tail)
        except zlib.error:
            continue
    return data, False


async def fetch(line: Line, method: str, url: str, headers: Sequence[tuple[str, str]] = (), body: bytes = b"",
                login: tuple[str, str] | None = None, *, digest: bool = False) -> Got:
    """Une requête par cette ligne, et sa réponse. ``login`` : (identifiant, mot de passe), en « basic », ou en
    « digest » (une première requête sans lui, dont la réponse dit comment le prouver). ``NotHttp``, ``Distrusted``,
    ``TlsFailed``, ``NotNear`` ; ce que la route lève passe tel quel. La durée est à l'appelant (``asyncio.timeout``)."""
    data, cut = bytearray(), False
    auth = None if login is None else httpx.DigestAuth(*login) if digest else httpx.BasicAuth(*login)
    sent = [(k.encode("ascii"), v.encode()) for k, v in headers]
    try:
        async with httpx.AsyncClient(transport=_Through(line), trust_env=False, follow_redirects=False, timeout=None,
                                     headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity",
                                              "Connection": "close"}) as client, \
                client.stream(method, url, headers=sent, content=body or None, auth=auth) as answer:
            async for part in answer.aiter_raw():
                data += part
                if len(data) > READ_MAX:
                    cut = True
                    break
            raw = bytes(data[:READ_MAX])
            plain, more = _unpacked(raw, answer.headers.get("content-encoding", ""))
            return Got(answer.status_code, answer.reason_phrase,
                       tuple((k.decode("latin-1"), v.decode("latin-1")) for k, v in answer.headers.raw), plain,
                       answer.charset_encoding or "", cut or more)
    except (httpcore.ProtocolError, httpcore.NetworkError, httpx.InvalidURL, httpx.ProtocolError) as exc:
        raise NotHttp(type(exc).__name__) from exc


# ── un dialogue ─────────────────────────────────────────────────────────────

_IAC, _SE, _SB, _WILL, _WONT, _DO, _DONT = 255, 240, 250, 251, 252, 253, 254
#: des refus envoyés au plus : deux appareils qui se répondraient sans fin s'arrêtent là
_REFUSALS_MAX = 128


class Telnet:
    """Les commandes telnet, ôtées de ce qui arrive ; chaque option proposée ou demandée est refusée. Une commande peut
    arriver en deux morceaux : le début attend la suite."""

    def __init__(self) -> None:
        self._rest = b""
        self._refused = 0

    def feed(self, data: bytes) -> tuple[bytes, bytes]:
        """(Le texte, ce qu'il faut répondre.)"""
        data = self._rest + data
        self._rest = b""
        out, reply = bytearray(), bytearray()
        i, n = 0, len(data)
        while i < n:
            at = data.find(_IAC, i)
            if at < 0:
                out += data[i:]
                break
            out += data[i:at]
            size = self._command(data, at, out, reply)
            if not size:
                self._rest = data[at:]
                break
            i = at + size
        return bytes(out).replace(b"\r\0", b"\r"), bytes(reply)

    def _command(self, data: bytes, at: int, out: bytearray, reply: bytearray) -> int:
        """Combien d'octets fait la commande qui commence là ; 0 : elle n'est pas toute là."""
        if at + 1 >= len(data):
            return 0
        code = data[at + 1]
        if code == _IAC:
            out.append(_IAC)
        elif code in (_WILL, _WONT, _DO, _DONT):
            if at + 2 >= len(data):
                return 0
            if code in (_WILL, _DO) and self._refused < _REFUSALS_MAX:
                self._refused += 1
                reply += bytes((_IAC, _DONT if code == _WILL else _WONT, data[at + 2]))
            return 3
        elif code == _SB:
            end = data.find(bytes((_IAC, _SE)), at + 2)
            if end >= 0:
                return end + 2 - at
            return 0 if len(data) - at < READ_MAX else len(data) - at
        return 2

    @staticmethod
    def sent(data: bytes) -> bytes:
        return data.replace(b"\xff", b"\xff\xff")


@dataclass(frozen=True, slots=True)
class Speech:
    """Une étape prête à partir : ce qu'elle attend, et ses octets (vide : elle ne fait qu'attendre)."""

    wait: bytes = b""
    send: bytes = field(default=b"", repr=False)


class Talk:
    """Un dialogue sur une ligne. Son état se lit même après un délai : ``heard`` (ce qui a été lu avant chaque étape, et
    après la dernière), ``sent`` (combien d'étapes sont passées), ``missed`` (ce qu'une étape attendait en vain)."""

    def __init__(self, line: Line, steps: Sequence[Speech], *, tls: bool = False, telnet: bool = False,
                 listen: float = 5.0) -> None:
        self.line = line
        self.steps = tuple(steps)
        self.heard: list[bytes] = []
        self.sent = 0
        self.missed = b""
        self.size = 0
        self.cut = False
        self._tls = tls
        self._telnet = Telnet() if telnet else None
        self._listen = listen
        self._stream: Any = None
        self._now = bytearray()
        self._over = False

    async def run(self) -> None:
        self._stream = await self.line.dial()
        try:
            if self._tls:
                self._stream = await self.line.secured(self._stream)
            for step in self.steps:
                if not await self._ready(step):
                    break
                self.heard.append(bytes(self._now))
                self._now.clear()
                if step.send:
                    await self._stream.send(Telnet.sent(step.send) if self._telnet else step.send)
                self.sent += 1
            else:
                await self._settle(self._listen, min(self._listen, LAST_QUIET_S), LAST_S)
        except (BrokenResourceError, ClosedResourceError):
            self._over = True
        finally:
            self.heard.append(bytes(self._now))
            await self._stream.aclose()

    async def _ready(self, step: Speech) -> bool:
        """Peut-on envoyer cette étape : ce qu'elle attend est venu, et la connexion tient encore."""
        if not step.wait:
            await self._settle(FIRST_S, QUIET_S, STEP_S)
            return not self._over
        wanted = step.wait.lower()
        end = asyncio.get_running_loop().time() + STEP_S
        while wanted not in bytes(self._now).lower():
            left = end - asyncio.get_running_loop().time()
            if left <= 0 or not await self._more(left):
                self.missed = step.wait
                return False
        return not self._over or not step.send

    async def _settle(self, first: float, quiet: float, longest: float) -> None:
        """Lire jusqu'à ce qu'il se taise : ``first`` pour commencer, puis ``quiet`` entre deux morceaux."""
        end = asyncio.get_running_loop().time() + longest
        wait = first
        while (left := end - asyncio.get_running_loop().time()) > 0 and await self._more(min(wait, left)):
            wait = quiet

    async def _more(self, seconds: float) -> bool:
        """Un morceau de plus ; faux : il se tait, il a fermé, ou on a assez lu."""
        if self._over or self.cut:
            return False
        try:
            async with asyncio.timeout(seconds):
                data = await self._stream.receive()
        except TimeoutError:
            return False
        except (EndOfStream, BrokenResourceError, ClosedResourceError, ssl.SSLError):
            self._over = True
            return False
        self.size += len(data)
        if self._telnet is not None:
            data, reply = self._telnet.feed(data)
            if reply:
                await self._stream.send(reply)
        self._now += data
        self.cut = self.size > READ_MAX
        return True


# ── ce qui se lit ───────────────────────────────────────────────────────────


def text_of(data: bytes, charset: str = "") -> str:
    """Des octets reçus, en texte : dans l'encodage qu'ils disent, sinon en UTF-8, sinon en latin-1 ; ce qui n'en est
    pas (une image, un protocole binaire) se montre en hexadécimal, au début seulement."""
    if not data:
        return ""
    control = sum(1 for b in data[:4096] if b < 32 and b not in (7, 8, 9, 10, 12, 13, 27))
    if control * 20 > min(len(data), 4096):
        # d'un seul tenant : une valeur du coffre s'y reconnaît, et se masque (``contracts/bastion.py::forms_of``)
        return "hex: " + data[:HEX_MAX].hex() + (" …" if len(data) > HEX_MAX else "")
    for name in (charset, "utf-8"):
        try:
            return data.decode(name) if name else data.decode("utf-8")
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("latin-1")


__all__ = ["Distrusted", "Got", "Line", "NotHttp", "NotNear", "RouteStream", "Speech", "Talk", "Telnet", "TlsFailed",
           "fetch", "text_of"]
