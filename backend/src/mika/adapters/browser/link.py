"""Le fil avec l'extension d'un navigateur (ADR 0402) : une demande part (``do``), sa réponse revient (``done``), par
la WebSocket que tient la porte (``app/domains/browser/door.py``). Le protocole : ``docs/moteur/navigateur.md``.

- **Rien de ce qui vient du navigateur n'est cru sur sa forme** : chaque champ est relu, borné, et une trame qui ne se
  lit pas ferme le fil (``BrowserFault``). Une réponse à une demande qu'on n'attend plus est ignorée.
- ``ask`` ne lève jamais : coupé en route, pas de réponse à temps reviennent avec leur raison.
- Une trame binaire est une image de l'onglet dont la personne a la main (``hand.py``).
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator, Callable, Mapping
from typing import Any
from urllib.parse import urlsplit

from mika.ports.browser import (
    AWAY,
    BUSY,
    GESTURES,
    HOST_MAX,
    LABEL_MAX,
    LATE,
    LEFT,
    NEAR_MAX,
    REFUSALS,
    STEPS_MAX,
    TABS_MAX,
    TEXT_MAX,
    TITLE_MAX,
    TOKEN_MAX,
    UNREADABLE,
    URL_MAX,
    VALUE_MAX,
    WALLS,
    Answer,
    Page,
    Plan,
    Step,
    Tab,
)

#: une trame du navigateur, au plus (caractères)
FRAME_MAX = 512 * 1024
#: une image d'un onglet, au plus (octets)
IMAGE_MAX = 3 * 1024 * 1024
#: les demandes en cours d'un navigateur, au plus
ASKS_MAX = 8
#: un signe de vie part quand rien ne part pendant ce temps (s) : il garde aussi l'extension éveillée
PING_S = 20.0
#: un site : des étiquettes de lettres, de chiffres et de tirets (punycode compris), sans port ni chemin
HOST = re.compile(r"(?=.{1,253}\Z)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+\Z")


class BrowserFault(Exception):
    """Ce que le navigateur a envoyé ne se lit pas : le fil se ferme."""


def text_of(raw: Any, limit: int) -> str:
    """Un texte reçu, borné ; vide si ce n'en est pas un."""
    return raw[:limit] if isinstance(raw, str) else ""


def count_of(raw: Any, high: int = 1 << 53) -> int:
    """Un compte reçu, borné ; 0 si ce n'en est pas un."""
    return min(max(raw, 0), high) if isinstance(raw, int) and not isinstance(raw, bool) else 0


def host_of(raw: Any) -> str:
    """Un site tel qu'on le garde (en minuscules, sans point final), ou vide s'il ne se lit pas."""
    host = raw.strip().lower().rstrip(".") if isinstance(raw, str) else ""
    return host if len(host) <= HOST_MAX and HOST.match(host) else ""


def host_in(url: Any) -> str:
    """Le site d'une adresse, ou vide."""
    try:
        return host_of(urlsplit(url).hostname) if isinstance(url, str) else ""
    except ValueError:
        return ""


def tab_of(raw: Any) -> Tab | None:
    if not isinstance(raw, dict) or not count_of(raw.get("tab")):
        return None
    return Tab(count_of(raw.get("tab")), text_of(raw.get("url"), URL_MAX), text_of(raw.get("title"), TITLE_MAX),
               raw.get("lent") is True)


def page_of(raw: Any) -> Page | None:
    tab = tab_of(raw)
    if tab is None:
        return None
    text = text_of(raw.get("text"), TEXT_MAX)
    start = count_of(raw.get("start"))
    frames = raw.get("frames") if isinstance(raw.get("frames"), list) else []
    wall = raw.get("wall")
    found = raw.get("found")
    return Page(tab, text, start, max(start, count_of(raw.get("end"))), count_of(raw.get("total")),
                wall if wall in WALLS else "", tuple(dict.fromkeys(h for h in map(host_of, frames[:10]) if h)),
                count_of(found) if isinstance(found, int) and not isinstance(found, bool) and found >= 0 else -1)


def step_of(raw: Any) -> Step | None:
    if not isinstance(raw, dict) or not count_of(raw.get("ref")) or raw.get("do") not in GESTURES:
        return None
    return Step(count_of(raw.get("ref")), raw["do"], text_of(raw.get("kind"), 20), text_of(raw.get("label"), LABEL_MAX),
                text_of(raw.get("value"), VALUE_MAX), text_of(raw.get("now"), LABEL_MAX),
                text_of(raw.get("to"), URL_MAX), text_of(raw.get("near"), NEAR_MAX), text_of(raw.get("send"), LABEL_MAX),
                raw.get("search") is True, raw.get("long") is True, raw.get("pick") is True)


def plan_of(raw: Any) -> Plan | None:
    """Ce que des gestes toucheraient ; ``None`` si un seul ne se lit pas : on n'accorde pas la moitié d'un plan."""
    if not isinstance(raw, dict):
        return None
    tab, token = tab_of(raw), text_of(raw.get("token"), TOKEN_MAX)
    said = raw.get("steps") if isinstance(raw.get("steps"), list) else []
    steps = tuple(s for s in map(step_of, said[:STEPS_MAX]) if s is not None)
    host = host_in(tab.url) if tab is not None else ""
    if tab is None or not host or not token or not steps or len(steps) != len(said):
        return None
    return Plan(tab, host, token, steps, text_of(raw.get("language"), 35), raw.get("pays") is True)


def answer_of(raw: Mapping[str, Any]) -> Answer:
    """La réponse à une demande, relue champ par champ."""
    host, tab = host_of(raw.get("host")), count_of(raw.get("tab"))
    if raw.get("ok") is not True:
        why = raw.get("why")
        return Answer(False, why if why in REFUSALS else UNREADABLE, page=page_of(raw.get("page")), host=host, tab=tab,
                      step=count_of(raw.get("step"), STEPS_MAX))
    tabs = raw.get("tabs") if isinstance(raw.get("tabs"), list) else []
    return Answer(True, page=page_of(raw.get("page")), host=host, tab=tab, plan=plan_of(raw.get("plan")),
                  tabs=tuple(t for t in map(tab_of, tabs[:TABS_MAX]) if t is not None))


class BrowserLink:
    """Un navigateur branché : ses demandes en cours, ce qui part, ce qui arrive."""

    def __init__(self) -> None:
        self._out: asyncio.Queue[str | None] = asyncio.Queue()
        self._waiting: dict[int, asyncio.Future[Answer]] = {}
        self._next = 0
        self._gone = False
        #: ce que l'extension dit d'elle-même (sa sorte, la trame), et une image de l'onglet dont on a la main
        self.on_said: Callable[[str, dict[str, Any]], None] | None = None
        self.on_image: Callable[[bytes], None] | None = None

    def say(self, frame: Mapping[str, Any]) -> None:
        if not self._gone:
            self._out.put_nowait(json.dumps(frame, ensure_ascii=False))

    async def frames(self) -> AsyncIterator[str]:
        """Ce qui part, dans l'ordre, un signe de vie dans les silences ; finit quand le fil est coupé."""
        while True:
            try:
                frame = await asyncio.wait_for(self._out.get(), PING_S)
            except TimeoutError:
                frame = json.dumps({"type": "ping"})
            if frame is None:
                return
            yield frame

    def feed(self, raw: str) -> None:
        """Une trame du navigateur ; ``BrowserFault`` si elle ne se lit pas."""
        if len(raw) > FRAME_MAX:
            raise BrowserFault("une trame trop grosse")
        try:
            said = json.loads(raw)
        except (ValueError, RecursionError):
            raise BrowserFault("une trame illisible") from None
        if not isinstance(said, dict):
            raise BrowserFault("une trame qui n'est pas un objet")
        kind = said.get("type")
        if kind == "done":
            waiting = self._waiting.pop(count_of(said.get("id")), None)
            if waiting is not None and not waiting.done():
                waiting.set_result(answer_of(said))
        elif isinstance(kind, str) and self.on_said is not None:
            self.on_said(kind, said)  # ce qu'il ne connaît pas (un signe de vie, une version plus récente) s'ignore

    def feed_image(self, raw: bytes) -> None:
        if len(raw) > IMAGE_MAX:
            raise BrowserFault("une image trop grosse")
        if self.on_image is not None:
            self.on_image(raw)

    async def ask(self, action: str, args: Mapping[str, Any], timeout_s: float) -> Answer:
        if self._gone:
            return Answer(False, AWAY)
        if len(self._waiting) >= ASKS_MAX:
            return Answer(False, BUSY)
        self._next += 1
        n = self._next
        waiting = self._waiting[n] = asyncio.get_running_loop().create_future()
        self.say({"type": "do", "id": n, "action": action, "args": dict(args)})
        try:
            return await asyncio.wait_for(waiting, timeout_s)
        except TimeoutError:
            self.say({"type": "drop", "id": n})  # l'extension laisse tomber ce qui n'est plus attendu
            return Answer(False, LATE)
        finally:
            self._waiting.pop(n, None)

    def lost(self) -> None:
        """Le fil est coupé : ce qui attendait une réponse n'en aura pas."""
        if self._gone:
            return
        self._gone = True
        for waiting in self._waiting.values():
            if not waiting.done():
                waiting.set_result(Answer(False, LEFT))
        self._waiting.clear()
        self._out.put_nowait(None)


__all__ = ["ASKS_MAX", "FRAME_MAX", "IMAGE_MAX", "PING_S", "BrowserFault", "BrowserLink", "answer_of", "count_of",
           "host_in", "host_of", "plan_of", "tab_of", "text_of"]
