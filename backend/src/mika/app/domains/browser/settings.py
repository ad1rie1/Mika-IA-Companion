"""Les réglages du navigateur (ADR 0402, 0310), par personne : la clé de son extension, dont seule l'empreinte est
gardée, et les sites où Mika peut aller dans son Chrome (aucun tant qu'elle n'en a pas permis)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from mika.app.settings import Settings, SettingsPart
from mika.ports.browser import SITES_MAX, Sites

#: personne (sa clé) → ``{digest, hint, created_at, by}``
BROWSER_KEYS_KEY = "browser_keys"
#: personne (sa clé) → ``{all, hosts}``
BROWSER_SITES_KEY = "browser_sites"


class BrowserSettings(SettingsPart):
    def __init__(self, door: Settings) -> None:
        super().__init__(door)
        #: les clés et les sites, relus puis réécrits d'un seul tenant
        self._keys, self._sites = asyncio.Lock(), asyncio.Lock()

    def keys(self) -> dict[str, dict[str, Any]]:
        got = self._get(BROWSER_KEYS_KEY)
        return {str(k): dict(v) for k, v in got.items() if isinstance(v, dict) and v.get("digest")} \
            if isinstance(got, dict) else {}

    async def save_key(self, person: str, digest: str, hint: str, created_at: int, by: str) -> None:
        async with self._keys:
            keys = self.keys()
            keys[person] = {"digest": digest, "hint": hint, "created_at": int(created_at), "by": by[:80]}
            await self._put(BROWSER_KEYS_KEY, keys)

    async def drop_key(self, person: str) -> bool:
        async with self._keys:
            keys = self.keys()
            if person not in keys:
                return False
            del keys[person]
            await self._put(BROWSER_KEYS_KEY, keys)
            return True

    # ── où Mika peut aller ──
    def _all_sites(self) -> dict[str, Any]:
        got = self._get(BROWSER_SITES_KEY)
        return dict(got) if isinstance(got, dict) else {}

    def sites(self, person: str) -> Sites:
        got = self._all_sites().get(person)
        if not isinstance(got, dict):
            return Sites()
        hosts = got.get("hosts")
        return Sites(got.get("all") is True,
                     tuple(str(h) for h in hosts[:SITES_MAX]) if isinstance(hosts, list) else ())

    async def change_sites(self, person: str, change: Callable[[Sites], Sites | None]) -> Sites:
        """Ses sites, tels que ``change`` les rend d'après ceux d'avant (``None`` : rien n'en reste)."""
        async with self._sites:
            every = self._all_sites()
            after = change(self.sites(person))
            if after is None:
                every.pop(person, None)
            else:
                every[person] = {"all": after.all, "hosts": list(after.hosts)}
            await self._put(BROWSER_SITES_KEY, every)
            return after or Sites()


#: la classe que le cadre prend par le nom du domaine (``Settings.named``)
SETTINGS = BrowserSettings
