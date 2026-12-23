"""La route ``relais:<numéro>`` et le fil qui la porte (ADR 0392) : le bout serveur du protocole de « Mika relaie »
(``backend/docs/moteur/relais.md``, l'autre bout est ``services/mika-relaie/link.go``).

- **Le fil** (``RelayLink``) : un relais branché. Il ne connaît pas la WebSocket — la porte
  (``app/domains/bastion/relays.py``) lui donne chaque trame reçue (``feed``) et envoie celles qu'il a à dire
  (``frames``). Il y ouvre des connexions TCP (``open``) et y demande des mesures (``measure``).
- **Une connexion** (``RelayTransport``) est un transport d'asyncio, tel qu'asyncssh en prend un : on n'écrit que ce
  que l'autre bout a dit pouvoir recevoir (son crédit), on ne lui rend du crédit que pour ce qui a été lu, et un
  relais qui dépasse le sien voit sa connexion coupée.
- **La route** (``RelayRoute``) : l'adresse est jointe depuis le réseau du relais, comme par un rebond — la règle des
  adresses de ce serveur-ci ne la regarde pas (ADR 0331). Il ne voit passer que des octets déjà chiffrés.

Ce qu'un relais envoie n'est jamais cru : une trame illisible ferme le fil (``RelayFault``), et ce qu'il dit d'un hôte
est borné. Rien ici ne se journalise : ni une cible, ni un octet.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from mika.ports.relays import SCAN_ADDRESSES_MAX, SCAN_PORTS_MAX, OpenPort, RelayAway, Seen, relay_route
from mika.ports.ssh import SshError, Unreachable

#: le crédit de départ d'une connexion, dans chaque sens, et une trame d'octets au plus (``link.go`` : les mêmes)
WINDOW, CHUNK = 256 * 1024, 32 * 1024
#: on rend du crédit par paquets : une trame par lecture ferait autant de trames que de données
CREDIT_EVERY = 64 * 1024
#: ce qu'on garde à envoyer avant de demander à asyncssh d'attendre, et où il reprend
HIGH, LOW = 128 * 1024, 32 * 1024
#: les connexions ouvertes en même temps par un relais, les mesures (le programme a les mêmes bornes)
STREAMS_MAX, JOBS_MAX = 128, 4
#: ce qu'une ouverture attend au plus (le programme, lui, attend la machine 10 s), et une fermeture qui vide son reste
OPEN_S, CLOSE_S = 15.0, 5.0
#: une trame de texte au plus (octets)
TEXT_MAX = 256 * 1024

_FAILED = {"unknown_host": "« {host} » ne se résout pas depuis le relais",
           "closed_port": "« {host} » refuse le port {port}",
           "timeout": "« {host} » ne répond pas sur le port {port}",
           "refused": "le relais n'ouvre pas d'autre connexion pour l'instant"}
_AWAY = "le relais n'est pas branché"


class RelayFault(SshError):
    """Le relais ne parle pas le protocole : le fil se ferme."""


class RelayBusy(SshError):
    """Le relais fait déjà tout ce qu'il peut faire à la fois."""


@dataclass(slots=True)
class _Opening:
    factory: Callable[[], Any]
    done: asyncio.Future[tuple[Any, Any]]
    host: str
    port: int


@dataclass(slots=True)
class _Job:
    done: asyncio.Future[str]
    seen: list[Seen] = field(default_factory=list)
    tried: int = 0


@dataclass(frozen=True, slots=True)
class Measured:
    """Ce qu'une mesure a rendu : les hôtes, combien d'adresses essayées, et ``why`` (vide : allée au bout ;
    ``timeout``, ``busy``)."""

    seen: tuple[Seen, ...] = ()
    tried: int = 0
    why: str = ""


def _peer(text: str) -> tuple[str, int] | None:
    """L'adresse jointe (« 192.168.1.10:22 », « [fe80::1]:22 »), telle qu'asyncio la donne."""
    host, _, port = text.rpartition(":")
    try:
        return str(ipaddress.ip_address(host.strip("[]").split("%", 1)[0])), int(port)
    except ValueError:
        return None


class RelayTransport(asyncio.Transport):
    """Une connexion TCP ouverte par un relais, vue d'asyncio."""

    def __init__(self, link: RelayLink, stream: int, peer: tuple[str, int] | None) -> None:
        super().__init__({"peername": peer} if peer else {})
        self._link = link
        self._stream = stream
        self._loop = asyncio.get_running_loop()
        self._protocol: Any = None
        self._out = bytearray()
        self._credit = WINDOW
        self._high, self._low = HIGH, LOW
        self._told_to_wait = False
        self._in: list[bytes] = []
        self._room = WINDOW  # ce que le relais peut encore envoyer
        self._owed = 0  # ce qui a été lu et ne lui est pas encore rendu
        self._paused = False
        self._ending = False  # l'autre bout a fermé : rendre ce qui reste, puis finir
        self._closing = False
        self._gone = False
        self._late: asyncio.TimerHandle | None = None

    # ── ce qu'asyncssh en demande ──
    def set_protocol(self, protocol: Any) -> None:
        self._protocol = protocol

    def get_protocol(self) -> Any:
        return self._protocol

    def is_closing(self) -> bool:
        return self._closing or self._gone

    def can_write_eof(self) -> bool:
        return False

    def get_write_buffer_size(self) -> int:
        return len(self._out)

    def get_write_buffer_limits(self) -> tuple[int, int]:
        return self._low, self._high

    def set_write_buffer_limits(self, high: int | None = None, low: int | None = None) -> None:
        self._high = HIGH if high is None else max(0, int(high))
        self._low = min(self._high, self._high // 4 if low is None else max(0, int(low)))

    def write(self, data: Any) -> None:
        if self.is_closing() or not data:
            return
        self._out += data
        self._flush()
        if len(self._out) > self._high and not self._told_to_wait:
            self._told_to_wait = True
            self._protocol.pause_writing()

    def _flush(self) -> None:
        while self._out and self._credit > 0:
            part = bytes(self._out[:min(CHUNK, self._credit)])
            del self._out[:len(part)]
            self._credit -= len(part)
            self._link.say_bytes(self._stream, part)
        if self._told_to_wait and len(self._out) <= self._low:
            self._told_to_wait = False
            self._protocol.resume_writing()
        if self._closing and not self._out and not self._gone:
            self._end(None, tell=True)

    def pause_reading(self) -> None:
        self._paused = True

    def resume_reading(self) -> None:
        if self._paused:
            self._paused = False
            self._loop.call_soon(self._drain)

    def is_reading(self) -> bool:
        return not self._paused and not self._gone

    def close(self) -> None:
        if self.is_closing():
            return
        self._closing = True
        if not self._out:
            self._end(None, tell=True)
        else:  # vider d'abord ; une machine qui ne lit plus ne le retient pas longtemps
            self._late = self._loop.call_later(CLOSE_S, self.abort)

    def abort(self) -> None:
        self._out.clear()
        self._end(None, tell=True, abort=True)

    # ── ce que le relais en dit ──
    def got(self, data: bytes) -> None:
        self._room -= len(data)
        if self._room < 0:  # il a dépassé son crédit : ce n'est plus notre protocole
            self._end(ConnectionResetError("le relais a envoyé plus que son crédit"), tell=True, abort=True)
            return
        self._in.append(data)
        if not self._paused:
            self._drain()

    def allowed(self, size: int) -> None:
        self._credit = min(WINDOW, self._credit + max(0, size))
        self._flush()

    def ended(self) -> None:
        self._ending = True
        if not self._paused:
            self._drain()

    def lost(self, exc: Exception) -> None:
        """Le fil est tombé, et cette connexion avec."""
        self._end(exc, tell=False)

    def _drain(self) -> None:
        while self._in and not self._paused and not self._gone:
            data = self._in.pop(0)
            self._protocol.data_received(data)
            self._owed += len(data)
            if self._owed >= CREDIT_EVERY and not self._gone and not self._ending:
                self._room += self._owed
                self._link.say({"type": "credit", "id": self._stream, "bytes": self._owed})
                self._owed = 0
        if self._ending and not self._in and not self._gone:
            self._protocol.eof_received()
            self._end(None, tell=False)

    def _end(self, exc: Exception | None, *, tell: bool, abort: bool = False) -> None:
        if self._gone:
            return
        self._gone = self._closing = True
        self._in.clear()
        self._out.clear()
        if self._late is not None:
            self._late.cancel()
        self._link.forget(self._stream)
        if tell:
            self._link.say({"type": "close", "id": self._stream, **({"abort": True} if abort else {})})
        self._loop.call_soon(self._protocol.connection_lost, exc)


class RelayLink:
    """Un relais branché : ses connexions, ses mesures. À n'employer que dans la boucle qui l'a créé."""

    def __init__(self) -> None:
        self._out: asyncio.Queue[str | bytes | None] = asyncio.Queue()
        self._openings: dict[int, _Opening] = {}
        self._streams: dict[int, RelayTransport] = {}
        self._jobs: dict[int, _Job] = {}
        self._last = 0
        self._down = False

    # ── vers le relais ──
    def say(self, message: dict[str, Any]) -> None:
        if not self._down:
            self._out.put_nowait(json.dumps(message, ensure_ascii=False))

    def say_bytes(self, stream: int, data: bytes) -> None:
        if not self._down:
            self._out.put_nowait(stream.to_bytes(4, "big") + data)

    async def frames(self) -> AsyncIterator[str | bytes]:
        """Ce qu'il a à dire, dans l'ordre, jusqu'à la coupure : du texte (JSON) ou des octets."""
        while (frame := await self._out.get()) is not None:
            yield frame

    def _number(self) -> int:
        self._last = self._last % 0xFFFFFFFF + 1
        return self._last

    def forget(self, stream: int) -> None:
        self._streams.pop(stream, None)

    @property
    def open_streams(self) -> int:
        """Combien de connexions passent par lui maintenant."""
        return len(self._streams)

    # ── depuis le relais ──
    def feed(self, frame: str | bytes) -> None:
        """Une trame reçue. ``RelayFault`` si elle est illisible ; une trame d'une sorte inconnue, ou d'une connexion
        déjà fermée ici, s'ignore."""
        if isinstance(frame, bytes):
            if len(frame) < 4 or len(frame) > CHUNK + 4:
                raise RelayFault("une trame d'octets illisible")
            stream = self._streams.get(int.from_bytes(frame[:4], "big"))
            if stream is not None and len(frame) > 4:
                stream.got(frame[4:])
            return
        if len(frame) > TEXT_MAX:
            raise RelayFault("une trame trop longue")
        try:
            said = json.loads(frame)
            number = int(said.get("id") or 0)
            handle = {"opened": self._opened, "failed": self._failed, "close": self._closed, "credit": self._credited,
                      "ping": self._pinged, "host": self._found, "done": self._done}.get(str(said.get("type")))
            if handle is not None:
                handle(number, said)
        except (ValueError, TypeError, AttributeError, OverflowError) as exc:
            raise RelayFault("une trame illisible") from exc

    def _opened(self, number: int, said: dict[str, Any]) -> None:
        opening = self._openings.pop(number, None)
        if opening is None or opening.done.done():  # on n'en veut plus
            self.say({"type": "close", "id": number, "abort": True})
            return
        transport = RelayTransport(self, number, _peer(str(said.get("host") or "")))
        self._streams[number] = transport
        protocol = opening.factory()
        transport.set_protocol(protocol)
        protocol.connection_made(transport)
        opening.done.set_result((transport, protocol))

    def _failed(self, number: int, said: dict[str, Any]) -> None:
        opening = self._openings.pop(number, None)
        if opening is not None and not opening.done.done():
            text = _FAILED.get(str(said.get("why")), "« {host} » est injoignable depuis le relais")
            opening.done.set_exception(Unreachable(text.format(host=opening.host[:80], port=opening.port)))

    def _closed(self, number: int, said: dict[str, Any]) -> None:
        if number in self._streams:
            self._streams[number].ended()

    def _credited(self, number: int, said: dict[str, Any]) -> None:
        if number in self._streams:
            self._streams[number].allowed(int(said.get("bytes") or 0))

    def _pinged(self, number: int, said: dict[str, Any]) -> None:
        self._note(number, Seen(address=str(said.get("address") or ""), host=str(said.get("host") or ""),
                                ms=float(said.get("avg_ms") or 0.0), sent=int(said.get("sent") or 0),
                                received=int(said.get("received") or 0), method=str(said.get("method") or ""),
                                why=str(said.get("why") or "")))

    def _found(self, number: int, said: dict[str, Any]) -> None:
        ports = [OpenPort(int(p.get("port") or 0), str(p.get("banner") or ""))
                 for p in list(said.get("ports") or [])[:SCAN_PORTS_MAX]]
        self._note(number, Seen(address=str(said.get("address") or ""), name=str(said.get("name") or ""),
                                mac=str(said.get("mac") or ""), ms=float(said.get("ms") or 0.0),
                                method=str(said.get("method") or ""), ports=tuple(ports)))

    def _note(self, number: int, seen: Seen) -> None:
        job = self._jobs.get(number)
        if job is not None and len(job.seen) < SCAN_ADDRESSES_MAX:
            job.seen.append(seen)

    def _done(self, number: int, said: dict[str, Any]) -> None:
        job = self._jobs.get(number)
        if job is not None and not job.done.done():
            job.tried = int(said.get("tried") or 0)
            job.done.set_result(str(said.get("why") or "")[:20])

    def lost(self) -> None:
        """Le relais s'est débranché : ses connexions tombent, ses mesures s'arrêtent où elles en étaient."""
        if self._down:
            return
        self._down = True
        self._out.put_nowait(None)
        for opening in list(self._openings.values()):
            if not opening.done.done():
                opening.done.set_exception(RelayAway(_AWAY))
        for transport in list(self._streams.values()):
            transport.lost(ConnectionResetError("le relais s'est débranché"))
        for job in list(self._jobs.values()):
            if not job.done.done():
                job.done.set_exception(RelayAway(_AWAY))

    # ── ce qu'on lui demande ──
    async def open(self, factory: Callable[[], Any], host: str, port: int) -> tuple[Any, Any]:
        """Une connexion TCP ouverte depuis son réseau : (transport, protocole). ``Unreachable`` si la machine ne
        répond pas, ``RelayAway`` s'il se débranche."""
        if self._down:
            raise RelayAway(_AWAY)
        if len(self._streams) + len(self._openings) >= STREAMS_MAX:
            raise Unreachable(_FAILED["refused"])
        number = self._number()
        opening = _Opening(factory, asyncio.get_running_loop().create_future(), host, int(port))
        self._openings[number] = opening
        self.say({"type": "open", "id": number, "host": host, "port": int(port)})
        try:
            async with asyncio.timeout(OPEN_S):
                return await opening.done
        except TimeoutError as exc:
            raise Unreachable(_FAILED["timeout"].format(host=host[:80], port=int(port))) from exc
        finally:  # abandonnée avant sa réponse : « opened » la refermera (``_opened``)
            self._openings.pop(number, None)

    async def measure(self, kind: str, hosts: Sequence[str], *, ports: Sequence[int] = (), count: int = 0,
                      timeout_s: float) -> Measured:
        """Un ping (``ping``) ou un scan (``scan``) depuis son réseau. ``RelayBusy`` s'il en fait déjà trop,
        ``RelayAway`` s'il se débranche en route ; au bout du délai, ce qui a répondu jusque-là."""
        if self._down:
            raise RelayAway(_AWAY)
        if len(self._jobs) >= JOBS_MAX:
            raise RelayBusy("le relais fait déjà d'autres mesures")
        number, job = self._number(), _Job(asyncio.get_running_loop().create_future())
        self._jobs[number] = job
        self.say({"type": kind, "id": number, "hosts": list(hosts), **({"ports": list(ports)} if ports else {}),
                  **({"count": int(count)} if count else {})})
        why = "timeout"
        try:
            async with asyncio.timeout(timeout_s):
                why = await job.done
        except TimeoutError:
            pass
        finally:
            self._jobs.pop(number, None)
            if not job.done.done() or job.done.cancelled():
                self.say({"type": "stop", "id": number})
        if why == "busy":
            raise RelayBusy("le relais fait déjà d'autres mesures")
        return Measured(tuple(job.seen), job.tried, why)


class RelayRoute:
    """La route ``relais:<numéro>`` ; ``link`` rend le fil du relais au moment de s'en servir (``None`` : il n'est pas
    branché)."""

    def __init__(self, relay: int, link: Callable[[], RelayLink | None]) -> None:
        self._relay = relay
        self._link = link

    @property
    def name(self) -> str:
        return relay_route(self._relay)

    async def create_connection(self, protocol_factory: Callable[[], Any], host: str, port: int) -> tuple[Any, Any]:
        link = self._link()
        if link is None:
            raise RelayAway(_AWAY)
        return await link.open(protocol_factory, host, int(port))


__all__ = ["CHUNK", "JOBS_MAX", "STREAMS_MAX", "WINDOW", "Measured", "RelayBusy", "RelayFault", "RelayLink",
           "RelayRoute", "RelayTransport"]
