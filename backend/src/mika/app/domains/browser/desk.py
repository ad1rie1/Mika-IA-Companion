"""Ce que chaque personne règle de son navigateur (ADR 0402) : le port ``browser_desk``. La clé de son extension, et les
sites où Mika peut aller.

Une clé neuve rend l'ancienne inutile et débranche le navigateur qu'elle avait ouvert ; la retirer aussi. Elle n'est
montrée qu'à sa création : les réglages n'en gardent que l'empreinte. Ses sites changés, l'extension l'apprend tout de
suite. Oublier une personne efface les deux."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from mika.adapters.browser import Browsers, host_in, host_of
from mika.adapters.web.gate import NOTHING, matches, new_key, presented, token_digest
from mika.app.domains.browser.settings import BrowserSettings
from mika.ports.browser import SITES_MAX, Sites
from mika.vocab.access import PERSON

#: ce que porte une clé de l'extension du navigateur, et ce qu'on en montre ensuite
KEY_PREFIX = "mkn_"
HINT = len(KEY_PREFIX) + 4
#: la forme d'une clé : autre chose ne se compare même pas (un demi-caractère seul ne s'encoderait pas)
KEY = re.compile(KEY_PREFIX + r"[A-Za-z0-9_-]{20,190}")


@dataclass(frozen=True, slots=True)
class KeyState:
    """La clé d'une personne, sans la clé : son début, et quand elle a été créée (µs)."""

    hint: str
    created_at: int


def site_of(text: str) -> str:
    """Le site que quelqu'un écrit ou colle (« https://www.exemple.fr/page » : ``exemple.fr``), ou vide."""
    said = text.strip()
    host = host_in(said if "://" in said else f"https://{said}")
    return host_of(host.removeprefix("www.")) or host


class BrowserDesk:
    def __init__(self, settings: BrowserSettings, now: Callable[[], int], browsers: Browsers) -> None:
        self.settings = settings
        self.now = now
        self.browsers = browsers

    def key_state(self, person: str) -> KeyState | None:
        k = self.settings.keys().get(person)
        return KeyState(str(k.get("hint") or ""), int(k.get("created_at") or 0)) if k else None

    async def new_key(self, person: str, by: str) -> str:
        key = new_key(KEY_PREFIX)
        digest = token_digest(key)
        await self.settings.save_key(person, digest, key[:HINT], self.now(), by)
        await self.browsers.recheck(person, digest)
        return key

    async def revoke_key(self, person: str) -> bool:
        done = await self.settings.drop_key(person)
        await self.browsers.recheck(person, "")
        return done

    def recognized(self, key: str) -> tuple[str, str]:
        """La personne dont c'est la clé, et l'empreinte de celle-ci ; vides si ce n'est celle de personne. Toutes sont
        comparées, en temps constant."""
        given = presented(key, KEY_PREFIX) if KEY.fullmatch(key) else NOTHING
        found = ""
        for person, k in self.settings.keys().items():
            if matches(given, str(k.get("digest") or "")) and given != NOTHING:
                found = person
        return (found, given) if found else ("", "")

    # ── où Mika peut aller ──
    def sites(self, person: str) -> Sites:
        return self.settings.sites(person)

    async def save_sites(self, person: str, sites: Sites) -> Sites:
        kept = Sites(sites.all, tuple(sorted(set(sites.hosts)))[:SITES_MAX])
        await self.settings.change_sites(person, lambda _: kept)
        self.browsers.sites_changed(person)
        return kept

    async def allow(self, person: str, host: str) -> Sites:
        """Un site de plus, à la suite des autres."""
        after = await self.settings.change_sites(
            person, lambda s: s if s.covers(host) else Sites(s.all, tuple(sorted({*s.hosts, host}))))
        self.browsers.sites_changed(person)
        return after

    async def forget(self, subject: str) -> int:
        """Oublier une personne : sa clé et ses sites s'effacent, son navigateur se débranche."""
        person = (subject or "").removeprefix(PERSON)
        await self.settings.change_sites(person, lambda _: None)
        return int(await self.revoke_key(person))


__all__ = ["KEY_PREFIX", "BrowserDesk", "KeyState", "site_of"]
