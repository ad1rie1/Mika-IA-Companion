"""Le navigateur d'une personne, dans son espace (ADR 0402, 0187) : s'il est branché, où Mika peut y aller, ce qui l'y
arrête, la clé de son extension et l'extension à télécharger ; la main prise sur un onglet (``hand.py``). Chacun n'y voit
que le sien.

La clé n'est montrée qu'à sa création (``POST /navigateur/key``)."""

from __future__ import annotations

from typing import Any

from starlette.routing import BaseRoute

from mika.app.domains.browser import extension, hand
from mika.app.domains.browser.desk import BrowserDesk, site_of
from mika.app.extension import version_of
from mika.app.me.api import Call, Denied, MeApiBase, missing
from mika.app.me.common import millis
from mika.contracts.browser import DESK, PORT
from mika.ports.browser import SITES_MAX, Sites
from mika.runtime.operations import audit


def _desk(call: Call) -> BrowserDesk:
    desk = call.port(DESK)
    if desk is None:
        raise missing()
    return desk


def _hers(call: Call) -> dict[str, str]:
    """De qui est un geste audité, et sur quoi."""
    return {"by": call.me.handle, "subject_kind": "navigateur", "subject": call.me.person}


async def state(call: Call) -> dict[str, Any]:
    """Son navigateur : branché ou non, ses sites, ce qui arrête Mika, sa clé (son début), l'extension que le serveur a à
    côté de lui. ``owner`` : une de ses propriétaires — Mika ne s'en sert qu'avec elles, sauf si un opérateur l'ouvre à
    d'autres."""
    browsers, desk, me = call.port(PORT), call.port(DESK), call.me
    here = browsers.presence(me.person) if browsers is not None else None
    key = desk.key_state(me.person) if desk is not None else None
    sites = desk.sites(me.person) if desk is not None else Sites()
    version = version_of(extension.EXTENSION_DIR)
    return {
        "plugged": browsers is not None,
        "owner": me.owner,
        "key": {"hint": key.hint, "created_at": millis(key.created_at)} if key is not None else None,
        "sites": {"all": sites.all, "hosts": list(sites.hosts)},
        "browser": {"version": here.version, "browser": here.browser, "paused": here.paused,
                    "since": millis(here.since)} if here is not None else None,
        "stuck": [{"key": s.key, "kind": s.kind, "host": s.host, "tab": s.tab, "title": s.title,
                   "since": millis(s.since)} for s in browsers.stuck(me.person)] if browsers is not None else [],
        "extension": {"version": version} if version is not None else None,
    }


async def new_key(call: Call) -> dict[str, Any]:
    """Une clé neuve pour son extension, montrée cette fois seulement ; l'ancienne ne vaut plus, et le navigateur
    qu'elle avait branché se débranche."""
    fresh = await _desk(call).new_key(call.me.person, call.me.handle)
    await audit(call.kernel, "moi.navigateur_cle", **_hers(call))
    return {"ok": True, "message": "Clé neuve : colle-la dans l'extension (elle ne sera plus montrée).", "key": fresh}


async def revoke_key(call: Call) -> dict[str, Any]:
    if not await _desk(call).revoke_key(call.me.person):
        raise Denied(409, "Ton extension n'avait pas de clé.")
    await audit(call.kernel, "moi.navigateur_cle_retiree", **_hers(call))
    return {"ok": True, "message": "Clé retirée : ton navigateur est débranché jusqu'à une clé neuve."}


def _site(raw: Any) -> str:
    host = site_of(raw) if isinstance(raw, str) else ""
    if not host:
        said = f"« {str(raw)[:80]} » n'est pas un site (« exemple.fr »)."
        raise Denied(400, said, fields={"hosts": said})
    return host


async def save_sites(call: Call) -> dict[str, Any]:
    """Où Mika peut aller : partout (``all``), ou sur ces sites. La liste reste gardée quand elle va partout."""
    hosts = call.data.get("hosts")
    if not isinstance(hosts, list) or len(hosts) > SITES_MAX:
        raise Denied(400, f"Une liste de {SITES_MAX} sites au plus.")
    kept = await _desk(call).save_sites(call.me.person, Sites(call.data.get("all") is True,
                                                              tuple(_site(h) for h in hosts)))
    await audit(call.kernel, "moi.navigateur_sites", **_hers(call))
    return {"ok": True, "message": "Enregistré.", "sites": {"all": kept.all, "hosts": list(kept.hosts)}}


async def allow_site(call: Call) -> dict[str, Any]:
    """Un site de plus, d'un clic : celui qui arrêtait Mika."""
    host = _site(call.data.get("host"))
    await _desk(call).allow(call.me.person, host)
    await audit(call.kernel, "moi.navigateur_sites", **_hers(call))
    return {"ok": True, "message": f"{host} est permis."}


async def settle(call: Call) -> dict[str, Any]:
    """Ne plus montrer ce qui l'arrête (rien n'est passé pour autant)."""
    browsers = call.port(PORT)
    if browsers is None:
        raise missing()
    browsers.settle(call.me.person, str(call.data.get("key") or ""))
    return {"ok": True, "message": ""}


def routes(api: MeApiBase) -> list[BaseRoute]:
    r = api.route
    return [r("/navigateur", state), r("/navigateur/extension", extension.download, raw=True),
            r("/navigateur/key", new_key, write=True), r("/navigateur/revoke", revoke_key, write=True),
            r("/navigateur/sites", save_sites, write=True), r("/navigateur/allow", allow_site, write=True),
            r("/navigateur/settle", settle, write=True), hand.route(api)]
