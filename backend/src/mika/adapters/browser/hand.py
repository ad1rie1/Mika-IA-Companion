"""La main de la personne sur un onglet de son navigateur (ADR 0402) : l'onglet se voit d'ailleurs, et ce qu'elle y fait
(la souris, le clavier) y repart — pour passer elle-même un contrôle, ou se connecter, quand Mika est arrêtée.

- **À la personne seule** : rien d'ici n'est dans le port que lisent les outils ; Mika n'a ni les images, ni un clic.
- **Rien ne se garde** : une image remplace la précédente, une frappe passe et s'oublie ; ni l'une ni l'autre ne vont
  aux journaux.
- Ce que la personne envoie est relu champ par champ (``events_of``) : une position, un bouton, une touche, un texte.
"""

from __future__ import annotations

import asyncio
import json
import math
from collections import deque
from collections.abc import AsyncIterator, Mapping
from typing import Any

from mika.adapters.browser.link import count_of, text_of

#: l'en-tête d'une image : l'onglet (4 octets), la largeur et la hauteur de la page (2 et 2), son numéro (4) ; un JPEG
#: suit. Grand-boutiste.
HEADER = 12
JPEG = b"\xff\xd8"
#: ce qu'une trame porte de gestes, au plus ; ce qu'un texte collé pèse, au plus (caractères)
EVENTS_MAX, PASTE_MAX = 64, 4_000
#: une position dans la page, au plus (px) ; un tour de molette, au plus
SPOT_MAX, WHEEL_MAX = 20_000.0, 5_000.0
DOWN, UP, MOVE, WHEEL, KEY, TEXT = "down", "up", "move", "wheel", "key", "text"


def _spot(raw: Any, low: float = 0.0, high: float = SPOT_MAX) -> float | None:
    ok = isinstance(raw, (int, float)) and not isinstance(raw, bool) and math.isfinite(raw)
    return round(min(max(float(raw), low), high), 1) if ok else None


def _event(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    kind, mods = raw.get("t"), count_of(raw.get("m"), 15)
    if kind in (DOWN, UP, MOVE, WHEEL):
        x, y = _spot(raw.get("x")), _spot(raw.get("y"))
        if x is None or y is None:
            return None
        said = {"t": kind, "x": x, "y": y, "m": mods}
        if kind == WHEEL:
            dx, dy = (_spot(raw.get(k), -WHEEL_MAX, WHEEL_MAX) or 0.0 for k in ("dx", "dy"))
            return {**said, "dx": dx, "dy": dy}
        # le bouton tenu : 0 aucun (un simple passage), 1 gauche, 2 milieu, 3 droit
        return {**said, "b": count_of(raw.get("b"), 3), "n": max(1, count_of(raw.get("n"), 3))}
    if kind == KEY:
        key = text_of(raw.get("key"), 32)
        return {"t": KEY, "down": raw.get("down") is True, "key": key, "code": text_of(raw.get("code"), 32),
                "vk": count_of(raw.get("vk"), 255), "text": text_of(raw.get("text"), 8), "m": mods} if key else None
    if kind == TEXT:
        text = text_of(raw.get("text"), PASTE_MAX)
        return {"t": TEXT, "text": text} if text else None
    return None


def events_of(raw: Any) -> list[dict[str, Any]]:
    """Les gestes d'une trame de la personne, relus et bornés ; ce qui ne se lit pas tombe."""
    items = raw[:EVENTS_MAX] if isinstance(raw, list) else []
    return [e for e in map(_event, items) if e is not None]


class Hand:
    """La main de la personne, tant qu'elle la tient : ce qui part vers son écran."""

    def __init__(self) -> None:
        #: l'onglet qu'elle tient (0 : pas encore)
        self.tab = 0
        self._out: deque[Mapping[str, Any]] = deque()
        self._image: bytes | None = None
        self._wake = asyncio.Event()
        self._over = False

    def say(self, frame: Mapping[str, Any]) -> None:
        if not self._over:
            self._out.append(frame)
            self._wake.set()

    def image(self, raw: bytes) -> None:
        """Une image de son onglet ; celle qui n'était pas encore partie ne sert plus."""
        if self._over or len(raw) <= HEADER or raw[HEADER:HEADER + 2] != JPEG:
            return
        if int.from_bytes(raw[:4], "big") == self.tab:
            self._image = raw
            self._wake.set()

    def end(self, why: str) -> None:
        """Elle ne tient plus rien, et pourquoi."""
        if not self._over:
            self.say({"type": "end", "why": why})
            self._over = True
            self._image = None

    async def frames(self) -> AsyncIterator[str | bytes]:
        """Ce qui part vers son écran, jusqu'à la fin dite."""
        while True:
            await self._wake.wait()
            self._wake.clear()
            while self._out:
                yield json.dumps(self._out.popleft(), ensure_ascii=False)
            if self._over:
                return
            image, self._image = self._image, None
            if image is not None:
                yield image


__all__ = ["DOWN", "EVENTS_MAX", "HEADER", "KEY", "MOVE", "PASTE_MAX", "TEXT", "UP", "WHEEL", "Hand", "events_of"]
