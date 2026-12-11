"""La trame ``gesture`` (ADR 0369), sur l'application réelle : l'écran dit qu'on lui a caressé la tête.

- une caresse valide entre au journal, à l'adresse du compte, sa durée bornée ;
- un geste inconnu, une durée qui n'est pas un nombre positif, sont ignorés ;
- au-delà de ``GESTURE_RATE`` par connexion, les suivants ne comptent pas ;
- une connexion en arrière-plan (personne ne regarde) n'en dit pas.

Le montage tourne sur l'horloge réelle : la nuit, elle dort et ne sent pas la caresse (``feels_gesture``). Il est
donc coupé ici, comme l'attente de son réveil : ce sont les tests de la trame, pas de son sommeil
(``tests/unit/test_gestures.py``).
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from starlette.testclient import TestClient

from mika.adapters.llm.config import LiveGateway
from mika.adapters.llm.gateway import Gateway
from mika.adapters.system import RealClock
from mika.adapters.vectors import HashEmbedder
from mika.adapters.web import protocol
from mika.adapters.web.app import WebConfig
from mika.app.server import build
from mika.contracts import runtime as rt
from mika.kernel.registry import ArbitrationPolicy
from mika.vocab.episodes import VOICE_ROLES
from tests.protocol.test_mobile_presence import CHAT, Ctx, headers, pong
from tests.protocol.test_web import Echo


@pytest.fixture
def ctx(tmp_path) -> Iterator[Ctx]:
    roles = {str(r): "fake" for r in VOICE_ROLES}
    gateway = LiveGateway(Gateway({"fake": Echo()}, roles, clock=RealClock(), voice_roles=frozenset(roles),
                                  slots={"fake": 1}))
    app, live = build(tmp_path / "data", web=WebConfig(), gateway=gateway, embedder=HashEmbedder(),
                      arbitration=ArbitrationPolicy(), reply_wait=None, feels_gesture=None)
    with TestClient(app, base_url="http://localhost:8001") as client:
        yield Ctx(client, live)


def test_a_caress_said_by_the_screen_enters_her_journal(ctx) -> None:
    token = ctx.phone()
    with ctx.client.websocket_connect(CHAT, headers=headers(token)) as ws:
        for bad in ({"type": "gesture", "gesture": "poke", "seconds": 2}, {"type": "gesture", "gesture": "pet"},
                    {"type": "gesture", "gesture": "pet", "seconds": "3"},
                    {"type": "gesture", "gesture": "pet", "seconds": True},
                    {"type": "gesture", "gesture": "pet", "seconds": 0},
                    {"type": "gesture", "gesture": "pet", "seconds": -4}):
            ws.send_json(bad)
        # NaN et l'infini (que le JSON de Python lit), ignorés
        for bad in ("NaN", "Infinity", "-Infinity"):
            ws.send_text(f'{{"type": "gesture", "gesture": "pet", "seconds": {bad}}}')
        ws.send_json({"type": "gesture", "gesture": "pet", "seconds": 4.5})
        ws.send_json({"type": "gesture", "gesture": "pet", "seconds": 99999})
        # un entier de quatre cents chiffres ne fait pas tomber la connexion : borné comme les autres
        ws.send_text('{"type": "gesture", "gesture": "pet", "seconds": 1' + "0" * 400 + "}")
        pong(ws, 1)
    gestures = [e.data for e in ctx.journal(rt.PERCEPTION_GESTURE)]
    assert [(g.handle, g.gesture, g.seconds) for g in gestures] == [
        ("user_1", rt.PET, 4.5), ("user_1", rt.PET, rt.GESTURE_MAX_S), ("user_1", rt.PET, rt.GESTURE_MAX_S)]


def test_past_its_rate_a_screen_says_no_more_caresses(ctx) -> None:
    token = ctx.phone()
    n, _window = protocol.GESTURE_RATE
    with ctx.client.websocket_connect(CHAT, headers=headers(token)) as ws:
        for _ in range(n + 3):
            ws.send_json({"type": "gesture", "gesture": "pet", "seconds": 2})
        pong(ws, 1)
    assert len(ctx.journal(rt.PERCEPTION_GESTURE)) == n


def test_a_screen_nobody_looks_at_says_no_caress(ctx) -> None:
    token = ctx.phone()
    with ctx.client.websocket_connect(CHAT, headers=headers(token, "away")) as ws:
        ws.send_json({"type": "sync", "after_id": 0})
        ws.send_json({"type": "gesture", "gesture": "pet", "seconds": 2})
        pong(ws, 1)
    assert ctx.journal(rt.PERCEPTION_GESTURE) == []
