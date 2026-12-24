"""« Mika relaie » et le réseau où il est, dans la boucle du test (ADR 0392, 0395) : l'autre bout du vrai protocole
(``adapters/ssh/relay.py::RelayLink`` : trames, crédits), et des appareils écrits en Python. Aucun socket : le monde de
test tourne à temps virtuel, où un vrai réseau arriverait toujours trop tard."""

from __future__ import annotations

import asyncio
import datetime
import hashlib
import json
import ssl
import tempfile
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from anyio import EndOfStream
from anyio.abc import ByteStream
from anyio.streams.tls import TLSStream
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from mika.adapters.ssh.relay import CHUNK, WINDOW, RelayLink


class Side(ByteStream):
    """Une connexion, vue de l'appareil."""

    def __init__(self, link: RelayLink, stream: int) -> None:
        self._link = link
        self._stream = stream
        self._in: asyncio.Queue[bytes] = asyncio.Queue()
        self._credit = WINDOW
        self._more = asyncio.Event()
        self.closed = False

    def got(self, data: bytes) -> None:
        self._in.put_nowait(data)

    def allow(self, size: int) -> None:
        self._credit += size
        self._more.set()

    async def receive(self, max_bytes: int = 65536) -> bytes:
        data = await self._in.get() if not (self.closed and self._in.empty()) else b""
        if not data:
            raise EndOfStream
        return data

    async def until(self, end: bytes) -> bytes:
        """Ce qui arrive jusqu'à ``end`` compris (un appareil qui lit ligne à ligne)."""
        data = b""
        while end not in data:
            data += await self.receive()
        return data

    async def send(self, item: bytes) -> None:
        while item and not self.closed:
            if self._credit <= 0:
                self._more.clear()
                await self._more.wait()
                continue
            part = item[:min(CHUNK, self._credit)]
            item = item[len(part):]
            self._credit -= len(part)
            self._link.feed(self._stream.to_bytes(4, "big") + part)

    async def send_eof(self) -> None:
        raise NotImplementedError

    async def aclose(self) -> None:
        if not self.closed:
            self.closed = True
            self._link.feed(json.dumps({"type": "close", "id": self._stream}))

    def hung_up(self) -> None:
        self.closed = True
        self._more.set()
        self._in.put_nowait(b"")


Device = Callable[[Any], Awaitable[None]]


@dataclass
class Program:
    """Le programme : ``devices`` dit, pour un nom et un port, l'adresse jointe et l'appareil qui y répond."""

    link: RelayLink
    devices: dict[tuple[str, int], tuple[str, Device]]
    opened: list[tuple[str, int]] = field(default_factory=list)
    _sides: dict[int, Side] = field(default_factory=dict)
    _tasks: set[asyncio.Task[Any]] = field(default_factory=set)

    def start(self) -> None:
        self._keep(self._run())

    def _keep(self, work: Any) -> None:
        task = asyncio.ensure_future(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _run(self) -> None:
        async for frame in self.link.frames():
            if isinstance(frame, bytes):
                stream = int.from_bytes(frame[:4], "big")
                if stream in self._sides:
                    self._sides[stream].got(frame[4:])
                    self._say(type="credit", id=stream, bytes=len(frame) - 4)
                continue
            said = json.loads(frame)
            if said["type"] == "open":
                self._open(said["id"], said["host"], said["port"])
            elif said["type"] == "credit" and said["id"] in self._sides:
                self._sides[said["id"]].allow(said["bytes"])
            elif said["type"] == "close" and said["id"] in self._sides:
                self._sides.pop(said["id"]).hung_up()

    def _say(self, **said: Any) -> None:
        self.link.feed(json.dumps(said))

    def _open(self, stream: int, host: str, port: int) -> None:
        self.opened.append((host, port))
        found = self.devices.get((host, port))
        if found is None:
            self._say(type="failed", id=stream, why="closed_port")
            return
        address, device = found
        side = self._sides[stream] = Side(self.link, stream)
        self._say(type="opened", id=stream, host=f"[{address}]:{port}" if ":" in address else f"{address}:{port}")
        self._keep(self._serve(device, side))

    @staticmethod
    async def _serve(device: Device, side: Side) -> None:
        try:
            await device(side)
        except (EndOfStream, ssl.SSLError):  # il a raccroché
            pass
        finally:
            await side.aclose()


@dataclass
class Web:
    """Un serveur web : ce qu'on lui a demandé (``asked`` : la tête et le corps de chaque requête), et ce que ``answer``
    lui fait rendre (code, en-têtes, corps). ``tls`` : son certificat."""

    answer: Callable[[str, str, bytes], tuple[int, dict[str, str], bytes]]
    tls: ssl.SSLContext | None = None
    asked: list[tuple[str, bytes]] = field(default_factory=list)

    async def __call__(self, side: Any) -> None:
        stream = side if self.tls is None else await TLSStream.wrap(side, server_side=True, ssl_context=self.tls,
                                                                    standard_compatible=False)
        data = b""
        while b"\r\n\r\n" not in data:
            data += await stream.receive()
        head, _, body = data.partition(b"\r\n\r\n")
        text = head.decode()
        size = next((int(x.split(":")[1]) for x in text.split("\r\n") if x.lower().startswith("content-length")), 0)
        while len(body) < size:
            body += await stream.receive()
        self.asked.append((text, body))
        method, path, _ = text.split(" ", 2)
        status, headers, out = self.answer(method, path, body)
        lines = [f"HTTP/1.1 {status} Voila", *(f"{k}: {v}" for k, v in headers.items()), f"Content-Length: {len(out)}"]
        await stream.send("\r\n".join(lines).encode() + b"\r\n\r\n" + (b"" if method == "HEAD" else out))


def self_signed(name: str) -> tuple[ssl.SSLContext, str]:
    """Un certificat qu'aucune autorité ne reconnaît, et son empreinte."""
    key = ec.generate_private_key(ec.SECP256R1())
    who = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, name)])
    start = datetime.datetime(2020, 1, 1, tzinfo=datetime.UTC)
    made = x509.CertificateBuilder().subject_name(who).issuer_name(who).public_key(key.public_key()).serial_number(7) \
        .not_valid_before(start).not_valid_after(start + datetime.timedelta(days=36_500)).sign(key, hashes.SHA256())
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "cert.pem"
        path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()) + made.public_bytes(serialization.Encoding.PEM))
        context.load_cert_chain(path)
    return context, hashlib.sha256(made.public_bytes(serialization.Encoding.DER)).hexdigest()


__all__ = ["Device", "Program", "Side", "Web", "self_signed"]
