"""Les navigateurs branchés maintenant (ADR 0402), un par personne : le port ``browser`` que lisent ses outils, et ce que
la personne seule peut faire (prendre la main sur un onglet, ``hand.py``). Le fil avec une extension : ``link.py`` ; le
protocole : ``docs/moteur/navigateur.md``.

- **Le dernier branché garde la place** ; l'autre est fermé (``REPLACED``). Tout est en mémoire : rien ne se range.
- **Ses sites se jugent ici aussi** : une adresse hors de ce que la personne a permis ne part pas, une page arrivée
  ailleurs (une redirection) ne lui est pas rendue. L'extension tient la même règle de son côté.
- **Ce qui l'arrête se garde** (``Stuck`` : un contrôle, une connexion, un site pas permis) tant que ce n'est pas passé :
  l'écran de la personne le lui montre.
- ``ask`` ne lève jamais : ce qui n'a pas pu se faire revient avec sa raison.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from mika.adapters.browser.hand import Hand
from mika.adapters.browser.link import (
    ASKS_MAX,
    FRAME_MAX,
    IMAGE_MAX,
    BrowserFault,
    BrowserLink,
    answer_of,
    host_in,
    host_of,
    tab_of,
)
from mika.ports.browser import (
    ACT,
    AWAY,
    CLOSE,
    DESCRIBE,
    HELD,
    LEFT,
    OPEN,
    PAUSED,
    READ,
    SITE,
    TABS,
    TABS_MAX,
    UNREADABLE,
    WALLS,
    Answer,
    Presence,
    Sites,
    Tab,
)
from mika.vocab.access import PERSON

#: comment le serveur ferme un fil : clé inconnue ou retirée, la même personne branchée ailleurs, http hors du réseau
#: local, l'arrêt
UNKNOWN, REPLACED, INSECURE, GOING = 4401, 4409, 4403, 1001
#: ce qu'elle peut demander ; prendre et rendre la main n'en est pas
ACTIONS = (TABS, OPEN, READ, CLOSE, DESCRIBE, ACT)
HOLD, RELEASE = "hold", "release"
#: ce qu'on attend d'une réponse (s) : ouvrir laisse à la page le temps de se charger, agir celui de réagir
WAIT_S = {OPEN: 45.0, READ: 20.0, ACT: 60.0}
WAIT_DEFAULT_S = 15.0
#: ce qui l'arrête, au plus, par personne ; les plus anciens tombent
STUCK_MAX = 10
#: pourquoi la main se perd : une autre fenêtre l'a prise, l'extension l'a lâchée (l'onglet fermé, « Annuler » dans
#: Chrome, une panne), la session de la personne est finie ; ``PAUSED`` et ``LEFT`` valent ici aussi
TAKEN, CLOSED, CANCELLED, FAILED, SIGNED_OUT = "taken", "closed", "cancelled", "failed", "signed_out"
DROPPED = (CLOSED, CANCELLED, FAILED)


@dataclass(frozen=True, slots=True)
class Stuck:
    """Ce qui l'arrête et que seule la personne peut lever : un contrôle ou une connexion dans un onglet (``WALLS``), un
    site pas permis (``SITE`` ; ``tab`` : l'onglet qu'une page y a mené, sinon 0). ``key`` le nomme."""

    key: str
    kind: str
    host: str
    tab: int
    title: str
    since: int


@dataclass(eq=False)
class Branch:
    """Le navigateur branché d'une personne : son fil, l'empreinte de la clé qui l'a ouvert, de quoi le fermer."""

    person: str
    digest: str
    link: BrowserLink
    close: Callable[[int], Awaitable[None]]
    presence: Presence

    async def cut(self, code: int) -> None:
        self.link.lost()
        await self.close(code)


def sites_frame(sites: Sites) -> dict[str, Any]:
    """Ses sites, tels que l'extension les tient."""
    return {"all": sites.all, "hosts": list(sites.hosts)}


class Browsers:
    """``ports.browser.BrowserPort``, et la main de la personne."""

    def __init__(self, sites: Callable[[str], Sites], now: Callable[[], int]) -> None:
        self._sites = sites
        self._now = now
        self._open: dict[str, Branch] = {}
        self._hands: dict[str, Hand] = {}
        self._stuck: dict[str, dict[str, Stuck]] = {}
        #: ce que voit une personne de son navigateur a changé (branché, coupé, ce qui arrête Mika) : le direct le dit
        self.on_change: Callable[[str], None] | None = None

    def _tell(self, person: str) -> None:
        if self.on_change is not None:
            self.on_change(person)

    # ── qui est branché, où elle peut aller ──
    def presence(self, person: str) -> Presence | None:
        branch = self._open.get(person)
        return branch.presence if branch is not None else None

    def sites(self, person: str) -> Sites:
        return self._sites(person)

    def sites_changed(self, person: str) -> None:
        """La personne vient de régler ses sites : l'extension l'apprend, ce qui n'attendait que ça ne l'arrête plus."""
        sites, branch = self.sites(person), self._open.get(person)
        if branch is not None:
            branch.link.say({"type": "sites", **sites_frame(sites)})
        self._drop(person, [s.key for s in self.stuck(person) if s.kind == SITE and sites.covers(s.host)])
        self._tell(person)

    async def join(self, branch: Branch) -> None:
        """Un navigateur admis prend sa place ; celui qui la tenait cède la sienne."""
        before, self._open[branch.person] = self._open.get(branch.person), branch
        branch.link.on_said = lambda kind, said: self._said(branch, kind, said)
        branch.link.on_image = lambda raw: self._image(branch, raw)
        if before is not None:
            self._gone(branch.person)
        self._tell(branch.person)
        if before is not None:
            await before.cut(REPLACED)

    def leave(self, branch: Branch) -> None:
        branch.link.lost()
        if self._open.get(branch.person) is branch:
            del self._open[branch.person]
            self._gone(branch.person)
            self._tell(branch.person)

    def _gone(self, person: str) -> None:
        """Son navigateur n'est plus celui d'avant : la main se perd, ses onglets n'arrêtent plus Mika."""
        self._lose(person, LEFT)
        self._drop(person, [s.key for s in self.stuck(person) if s.kind != SITE])

    async def recheck(self, person: str, digest: str) -> bool:
        """Sa clé vient de changer (``digest`` : la neuve, vide si elle n'en a plus) : le fil ouvert par une autre se
        ferme. Rend vrai s'il s'est fermé."""
        branch = self._open.get(person)
        if branch is None or (digest and branch.digest == digest):
            return False
        await branch.cut(UNKNOWN)
        return True

    # ── ce que l'extension dit d'elle-même ──
    def _said(self, branch: Branch, kind: str, said: Mapping[str, Any]) -> None:
        person = branch.person
        if self._open.get(person) is not branch:
            return
        if kind == "state":
            branch.presence = replace(branch.presence, paused=said.get("paused") is True)
            if branch.presence.paused:
                self._lose(person, PAUSED)
            self._tell(person)
        elif kind == "wall":
            self._wall(person, tab_of(said), said.get("wall"))
        elif kind == "holding":
            self._holding(person, said)
        elif kind == "dropped":
            why = said.get("why")
            self._lose(person, why if why in DROPPED else FAILED)

    # ── ce qu'elle demande ──
    async def ask(self, person: str, action: str, args: Mapping[str, Any] | None = None) -> Answer:
        branch, asked = self._open.get(person), dict(args or {})
        if branch is None:
            return Answer(False, AWAY)
        if action not in ACTIONS:
            return Answer(False, UNREADABLE)
        if branch.presence.paused:
            return Answer(False, PAUSED)
        hand = self._hands.get(person)
        if hand is not None and hand.tab and asked.get("tab") == hand.tab:
            return Answer(False, HELD)
        host = host_in(asked["url"]) if "url" in asked else ""
        if "url" in asked and not self.sites(person).covers(host):
            got = Answer(False, SITE, host=host)
        else:
            got = self._kept(person, await branch.link.ask(action, asked, WAIT_S.get(action, WAIT_DEFAULT_S)))
        self._note(person, action, asked, got)
        return got

    def _kept(self, person: str, got: Answer) -> Answer:
        """Sa réponse, sans rien d'un site pas permis : une page qui a mené ailleurs, un onglet où la personne est
        allée."""
        sites = self.sites(person)
        seen = got.page.tab if got.page is not None else got.plan.tab if got.plan is not None else None
        if seen is not None and not sites.covers(host_in(seen.url)):
            return Answer(False, SITE, host=host_in(seen.url), tab=seen.tab)
        return replace(got, tabs=tuple(t if sites.covers(host_in(t.url)) else Tab(t.tab, "", "", t.lent)
                                       for t in got.tabs))

    # ── ce qui l'arrête ──
    def stuck(self, person: str) -> tuple[Stuck, ...]:
        """Ce qui l'arrête en ce moment, le plus ancien d'abord."""
        return tuple(self._stuck.get(person, {}).values())

    def settle(self, person: str, key: str) -> bool:
        """La personne ne veut plus le voir : rien n'est passé pour autant."""
        done = self._drop(person, [key])
        if done:
            self._tell(person)
        return done

    def _drop(self, person: str, keys: Iterable[str]) -> bool:
        mine = self._stuck.get(person, {})
        gone = [mine.pop(k) for k in keys if k in mine]
        if not mine:
            self._stuck.pop(person, None)
        return bool(gone)

    def _past(self, person: str, tab: Any) -> bool:
        """Plus rien ne l'arrête dans cet onglet."""
        return self._drop(person, [s.key for s in self.stuck(person) if s.tab and s.tab == tab])

    def _add(self, person: str, kind: str, host: str, tab: int = 0, title: str = "") -> None:
        key = f"site:{host}" if kind == SITE else f"tab:{tab}"
        mine = self._stuck.setdefault(person, {})
        before = mine.pop(key, None)
        mine[key] = Stuck(key, kind, host, tab, title,
                          before.since if before is not None and before.kind == kind else self._now())
        while len(mine) > STUCK_MAX:
            del mine[next(iter(mine))]

    def _seen(self, person: str, tab: Tab, wall: Any) -> None:
        """Un onglet, tel qu'on vient de le voir : ce qui l'y arrête (``wall``), ou plus rien."""
        if not any(s.tab == tab.tab and s.kind == wall for s in self.stuck(person)):
            self._past(person, tab.tab)
        if wall in WALLS:
            self._add(person, wall, host_in(tab.url), tab.tab, tab.title)

    def _note(self, person: str, action: str, asked: Mapping[str, Any], got: Answer) -> None:
        before = self.stuck(person)
        if got.page is not None:
            self._seen(person, got.page.tab, got.page.wall)
        elif got.why == SITE and got.host:
            self._add(person, SITE, got.host, got.tab)
        elif got.ok and action == CLOSE:
            self._past(person, asked.get("tab"))
        if self.stuck(person) != before:
            self._tell(person)

    def _wall(self, person: str, tab: Tab | None, wall: Any) -> None:
        """L'extension revoit un onglet arrêté : passé, ou autre chose l'arrête maintenant."""
        before = self.stuck(person)
        if tab is not None and any(s.tab == tab.tab for s in before):
            self._seen(person, tab, wall)
        if self.stuck(person) != before:
            self._tell(person)

    # ── la main de la personne ──
    async def hold(self, person: str, hand: Hand, tab: int = 0) -> Answer:
        """Prendre la main sur un de ses onglets (0 : celui qui l'arrête, sinon le dernier), ou en changer ; l'autre
        fenêtre qui la tenait la perd."""
        branch = self._open.get(person)
        if branch is None:
            return Answer(False, AWAY)
        if branch.presence.paused:
            return Answer(False, PAUSED)
        if self._hands.get(person) is not hand:
            self._lose(person, TAKEN)
            self._hands[person] = hand
        got = await branch.link.ask(HOLD, {"tab": tab}, WAIT_DEFAULT_S)
        if not got.ok and not hand.tab and self._hands.get(person) is hand:
            del self._hands[person]
        return got

    def pass_on(self, person: str, hand: Hand, frame: Mapping[str, Any]) -> None:
        """Ce que la personne fait dans l'onglet qu'elle tient part à l'extension ; si elle ne le tient plus, rien."""
        branch = self._open.get(person)
        if branch is not None and self._hands.get(person) is hand:
            branch.link.say(frame)

    async def release(self, person: str, hand: Hand) -> None:
        """Elle rend la main : l'extension cesse de montrer l'onglet, et regarde ce qui l'arrête encore."""
        branch = self._open.get(person)
        if self._hands.get(person) is hand:
            del self._hands[person]
            if branch is not None:
                await branch.link.ask(RELEASE, {}, WAIT_DEFAULT_S)

    def _lose(self, person: str, why: str) -> None:
        hand = self._hands.pop(person, None)
        if hand is not None:
            hand.end(why)

    def _holding(self, person: str, said: Mapping[str, Any]) -> None:
        """L'onglet que la personne tient, et les autres : à l'ouverture, puis à chaque page ou onglet neuf."""
        hand, tab = self._hands.get(person), tab_of(said)
        if hand is None or tab is None:
            return
        hand.tab = tab.tab
        tabs = said.get("tabs") if isinstance(said.get("tabs"), list) else []
        hand.say({"type": "holding", "tab": tab.tab, "url": tab.url, "title": tab.title,
                  "tabs": [{"tab": t.tab, "title": t.title or host_in(t.url)}
                           for t in map(tab_of, tabs[:TABS_MAX]) if t is not None]})

    def _image(self, branch: Branch, raw: bytes) -> None:
        hand = self._hands.get(branch.person)
        if hand is not None and self._open.get(branch.person) is branch:
            hand.image(raw)

    # ── l'oubli et l'arrêt ──
    async def forget(self, subject: str) -> int:
        person = (subject or "").removeprefix(PERSON)
        self._stuck.pop(person, None)
        branch = self._open.get(person)
        if branch is None:
            return 0
        await branch.cut(UNKNOWN)
        return 1

    async def stop(self) -> None:
        for branch in list(self._open.values()):
            await branch.cut(GOING)


__all__ = ["ACTIONS", "ASKS_MAX", "CANCELLED", "CLOSED", "DROPPED", "FAILED", "FRAME_MAX", "GOING", "IMAGE_MAX",
           "INSECURE", "REPLACED", "SIGNED_OUT", "TAKEN", "UNKNOWN", "Branch", "BrowserFault", "BrowserLink",
           "Browsers", "Stuck", "answer_of", "host_in", "host_of", "sites_frame"]
