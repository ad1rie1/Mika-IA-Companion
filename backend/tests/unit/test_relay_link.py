"""Le fil d'un relais, côté serveur (ADR 0392, ``adapters/ssh/relay.py``), sans programme en face : on lui donne les
trames qu'un relais enverrait et on lit celles qu'il dit.

- **le crédit** : on n'écrit que ce que l'autre bout peut recevoir, on lui rend ce qui a été lu ; un relais qui dépasse
  le sien voit sa connexion coupée, et elle seule ;
- **une connexion lente n'arrête qu'elle** ; ce qui reste se rend avant la fin ;
- **rien n'est cru** : une trame illisible ferme le fil, une trame d'une connexion inconnue s'ignore ;
- **débranché**, tout ce qui passait par lui tombe et le dit ; **une mesure** rend ce qui avait répondu au délai.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from typing import Any

import pytest

from mika.adapters.ssh.relay import CHUNK, JOBS_MAX, WINDOW, RelayBusy, RelayFault, RelayLink, RelayRoute
from mika.ports.relays import PING, SCAN, RelayAway
from mika.ports.ssh import Unreachable


class Far(asyncio.Protocol):
    """Ce qu'asyncssh serait : ce qu'il a reçu, ce qu'on lui a dit."""

    def __init__(self) -> None:
        self.data = bytearray()
        self.said: list[Any] = []

    def data_received(self, data: bytes) -> None:
        self.data += data

    def eof_received(self) -> None:
        self.said.append("fin")

    def pause_writing(self) -> None:
        self.said.append("attends")

    def resume_writing(self) -> None:
        self.said.append("reprends")

    def connection_lost(self, exc: Exception | None) -> None:
        self.said.append(type(exc).__name__ if exc else "fermée")


def told(link: RelayLink) -> list[Any]:
    """Ce que le fil a dit depuis la dernière fois : les trames de texte, lues, et le poids de celles d'octets."""
    out = []
    while not link._out.empty():
        frame = link._out.get_nowait()
        if frame is not None:
            out.append(json.loads(frame) if isinstance(frame, str) else (int.from_bytes(frame[:4], "big"),
                                                                       len(frame) - 4))
    return out


def feed(link: RelayLink, **said: Any) -> None:
    link.feed(json.dumps(said))


async def opened(link: RelayLink) -> tuple[Any, Far, int]:
    """Une connexion ouverte : son transport, ce qu'elle reçoit, son numéro."""
    waiting = asyncio.ensure_future(link.open(Far, "nas.lan", 22))
    await asyncio.sleep(0)
    asked = told(link)[-1]
    assert (asked["type"], asked["host"], asked["port"]) == ("open", "nas.lan", 22)
    feed(link, type="opened", id=asked["id"], host="192.168.7.20:22")
    transport, far = await waiting
    return transport, far, asked["id"]


def octets(stream: int, size: int) -> bytes:
    return stream.to_bytes(4, "big") + b"x" * size


async def test_nothing_is_sent_beyond_what_the_other_end_can_take():
    link = RelayLink()
    transport, far, stream = await opened(link)
    assert transport.get_extra_info("peername") == ("192.168.7.20", 22)
    transport.write(b"x" * (WINDOW + 200_000))
    sent = told(link)
    assert sum(n for _, n in sent) == WINDOW and max(n for _, n in sent) == CHUNK
    assert transport.get_write_buffer_size() == 200_000 and far.said == ["attends"]
    feed(link, type="credit", id=stream, bytes=200_000)
    assert sum(n for _, n in told(link)) == 200_000 and far.said == ["attends", "reprends"]
    feed(link, type="credit", id=stream, bytes=10**9)  # un crédit démesuré ne dépasse pas la fenêtre
    transport.write(b"x" * (WINDOW * 2))
    assert sum(n for _, n in told(link)) == WINDOW


async def test_what_was_read_is_given_back_and_a_slow_reader_stops_only_itself():
    link = RelayLink()
    slow, slow_far, a = await opened(link)
    _quick, quick_far, b = await opened(link)
    slow.pause_reading()
    for _ in range(WINDOW // CHUNK):
        link.feed(octets(a, CHUNK))
        link.feed(octets(b, CHUNK))
    given = [x for x in told(link) if x["type"] == "credit"]
    assert not slow_far.data and len(quick_far.data) == WINDOW and {x["id"] for x in given} == {b}
    assert sum(x["bytes"] for x in given) == WINDOW
    slow.resume_reading()
    await asyncio.sleep(0)
    assert len(slow_far.data) == WINDOW and sum(x["bytes"] for x in told(link)) == WINDOW


async def test_a_relay_that_exceeds_its_credit_loses_that_connection_only():
    link = RelayLink()
    slow, far, a = await opened(link)
    _other, other_far, _b = await opened(link)
    slow.pause_reading()
    for _ in range(WINDOW // CHUNK):
        link.feed(octets(a, CHUNK))
    link.feed(octets(a, 1))
    await asyncio.sleep(0)
    assert far.said == ["ConnectionResetError"] and told(link)[-1] == {"type": "close", "id": a, "abort": True}
    assert link.open_streams == 1 and other_far.said == []


async def test_the_rest_is_read_before_the_end_and_written_before_a_close():
    link = RelayLink()
    transport, far, stream = await opened(link)
    transport.pause_reading()
    link.feed(octets(stream, 10))
    feed(link, type="close", id=stream)
    assert far.said == [] and link.open_streams == 1
    transport.resume_reading()
    await asyncio.sleep(0.01)
    assert len(far.data) == 10 and far.said == ["fin", "fermée"] and link.open_streams == 0

    transport, far, stream = await opened(link)
    transport.write(b"x" * (WINDOW + 5))
    transport.close()
    transport.write(b"trop tard")
    told(link)
    assert far.said == [] and transport.is_closing()
    feed(link, type="credit", id=stream, bytes=100)
    assert told(link) == [(stream, 5), {"type": "close", "id": stream}]


async def test_an_open_that_fails_says_why_and_an_abandoned_one_is_closed():
    link = RelayLink()
    for why, said in (("closed_port", "refuse le port 22"), ("unknown_host", "ne se résout pas"),
                      ("n'importe quoi", "injoignable")):
        waiting = asyncio.ensure_future(link.open(Far, "nas.lan", 22))
        await asyncio.sleep(0)
        feed(link, type="failed", id=told(link)[-1]["id"], why=why)
        with pytest.raises(Unreachable, match=said):
            await waiting
    waiting = asyncio.ensure_future(link.open(Far, "nas.lan", 22))
    await asyncio.sleep(0)
    number = told(link)[-1]["id"]
    waiting.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await waiting
    feed(link, type="opened", id=number, host="192.168.7.20:22")
    assert told(link) == [{"type": "close", "id": number, "abort": True}] and link.open_streams == 0


@pytest.mark.parametrize("frame", ["pas du json", "[]", '{"type": "credit", "id": "x"}', "x" * 300_000, b"abc",
                                   b"\0\0\0\1" + b"x" * (CHUNK + 1), '{"type":"host","id":1,"ports":3}'])
async def test_a_frame_that_cannot_be_read_is_a_fault(frame):
    link = RelayLink()
    waiting = asyncio.ensure_future(link.measure(SCAN, ["192.168.7.0/24"], timeout_s=5))
    await asyncio.sleep(0)
    with pytest.raises(RelayFault):
        link.feed(frame)
    link.lost()
    with pytest.raises(RelayAway):
        await waiting


async def test_a_frame_for_nothing_we_know_is_ignored():
    link = RelayLink()
    link.feed(octets(9, 3))
    feed(link, type="close", id=9)
    feed(link, type="nouveauté", id=1)
    feed(link, type="done", id=9)
    assert told(link) == []


async def test_unplugged_everything_through_it_falls_and_says_so():
    link = RelayLink()
    _transport, far, _ = await opened(link)
    waiting = asyncio.ensure_future(link.open(Far, "nas.lan", 22))
    measuring = asyncio.ensure_future(link.measure(PING, ["nas.lan"], count=3, timeout_s=5))
    await asyncio.sleep(0)
    link.lost()
    link.lost()
    for task in (waiting, measuring):
        with pytest.raises(RelayAway):
            await task
    assert far.said == ["ConnectionResetError"] and link.open_streams == 0
    with pytest.raises(RelayAway):
        await link.open(Far, "nas.lan", 22)
    with pytest.raises(RelayAway):
        await RelayRoute(1, lambda: None).create_connection(Far, "nas.lan", 22)
    assert [x async for x in link.frames()][-1:] != [None]  # le fil se vide, puis finit


async def test_a_measure_keeps_what_answered_when_time_runs_out_and_a_relay_has_its_limit():
    link = RelayLink()
    task = asyncio.ensure_future(link.measure(SCAN, ["192.168.7.0/24"], ports=[22], timeout_s=0.05))
    await asyncio.sleep(0)
    number = told(link)[-1]["id"]
    feed(link, type="host", id=number, address="192.168.7.20", ports=[{"port": 22, "banner": "SSH-2.0-x"}])
    got = await task
    assert got.why == "timeout" and [h.address for h in got.seen] == ["192.168.7.20"]
    assert told(link) == [{"type": "stop", "id": number}]

    running = [asyncio.ensure_future(link.measure(PING, ["a"], timeout_s=5)) for _ in range(JOBS_MAX)]
    await asyncio.sleep(0)
    with pytest.raises(RelayBusy):
        await link.measure(PING, ["a"], timeout_s=5)
    feed(link, type="done", id=told(link)[0]["id"], why="busy")  # ou c'est lui qui le dit
    with pytest.raises(RelayBusy):
        await running[0]
    link.lost()
    await asyncio.gather(*running, return_exceptions=True)
