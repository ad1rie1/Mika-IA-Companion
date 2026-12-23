"""Ses relais (ADR 0392) : ``/api/moi/serveurs/relais`` — les déclarer, les régler, changer leur clé de branchement, les
retirer ; pinger et scanner par l'un d'eux, relire ce qui a répondu.

- **À qui** : un relais est à une personne, et rien n'en est partagé : celui d'un autre est introuvable (404). Le
  mettre sur une machine se fait par les routes de la machine (``relais:<n>`` dans ``routes``, ``write.py``).
- **Sa clé** (``mkr_…``) n'est rendue qu'une fois, à la création et au changement, jamais en http hors du réseau local
  (403 ``insecure_transport``) ; la base n'en garde que l'empreinte. Une création redite avec la même clé d'envoi rend
  le même relais, sans sa clé : le serveur ne la retient pas.
- **Une mesure** part tout de suite et se relit quand elle a fini (``ended``) : la réponse rend son numéro, le direct
  (le sujet ``serveurs``) dit quand la relire. Ce qu'un appareil dit de lui est une donnée d'un autre réseau.
"""

from __future__ import annotations

from typing import Any

from mika.adapters.web.gate import new_key, token_digest
from mika.app.domains.bastion.api.shapes import who_json
from mika.app.domains.bastion.reach import me_key, number, store_of
from mika.app.domains.vault.reach import INSECURE, secure_transport
from mika.app.me.api import Call, Denied, missing
from mika.app.me.common import millis
from mika.ports.bastion import (
    ASK,
    CUT,
    FAILED,
    LEVEL_RANK,
    LEVEL_WORDS,
    LEVELS,
    NAME_MAX,
    PURPOSE_MAX,
    RELAY_AWAY,
    RELAY_BUSY,
    TOO_LONG,
    BastionError,
)
from mika.ports.relays import (
    KEY_PREFIX,
    KIND_WORDS,
    PING,
    PING_HOSTS_MAX,
    PINGS,
    PINGS_MAX,
    SCAN,
    SCAN_TARGETS_MAX,
    Measure,
    MeasureDraft,
    Relay,
    RelayChange,
    ping_targets,
    ports_text,
    relays_of,
    scan_ports,
    scan_targets,
    seen_json,
    service,
)
from mika.runtime.operations import audit

#: une page de mesures, au plus ; ce que la fiche d'un relais en montre
PAGE_MAX, SHOWN = 100, 20
#: ce que pèse au plus un nom d'hôte ou un réseau, une liste de ports (caractères)
HOST_CHARS, PORTS_CHARS = 300, 400
NOT_PLUGGED = "Ce relais n'est pas branché : relance-le sur sa machine."
IN_CLEAR = "La clé d'un relais ne passe pas en http hors de ton réseau local : passe par l'adresse en https du serveur."
#: pourquoi une mesure n'est pas allée au bout
STOPPED_SAID = {
    RELAY_AWAY: "le relais s'est débranché",
    RELAY_BUSY: "le relais fait déjà d'autres mesures",
    TOO_LONG: "le délai l'a arrêtée",
    CUT: "le serveur s'est arrêté",
    FAILED: "elle est tombée en panne",
}


# ── ce qu'elle en lit ──


def relay_json(call: Call, relay: Relay) -> dict[str, Any]:
    """Un relais : ce qu'elle en règle, s'il est branché (depuis quand), ce que le programme a dit de lui à son dernier
    branchement, et ses machines qui passent par lui. Jamais sa clé."""
    registry = call.port("bastion_relays")
    since = registry.since(relay.id) if registry is not None else 0
    through = [m for m in store_of(call).machines(owner=relay.owner) if relay.id in relays_of(m.routes)]
    return {"id": relay.id, "key": relay.key, "name": relay.name, "purpose": relay.purpose, "level": relay.level,
            "level_label": LEVEL_WORDS.get(relay.level, relay.level), "connected": bool(since), "since": millis(since),
            "seen": millis(relay.seen), "hostname": relay.hostname, "system": relay.system, "version": relay.version,
            "networks": list(relay.networks), "address": relay.address,
            "machines": [{"id": m.id, "name": m.name} for m in through],
            "created": millis(relay.created), "updated": millis(relay.updated)}


def measure_json(call: Call, m: Measure, *, full: bool = True) -> dict[str, Any]:
    """Une mesure : qui l'a demandée, sur quoi, par quel accord, ce qui a répondu (``full``)."""
    hosts = [{**seen_json(h), "ports": [{"port": p.port, "service": service(p.port), "banner": p.banner}
                                        for p in h.ports]} for h in m.seen] if full else None
    return {"id": m.id, "relay": m.relay, "kind": m.kind, "kind_label": KIND_WORDS.get(m.kind, m.kind),
            "who": who_json(call, m.who), "for": who_json(call, m.person) if m.person else None,
            "granted_by": who_json(call, m.granted_by) if m.granted_by else None, "grant": m.grant,
            "targets": list(m.targets), "ports": ports_text(m.ports), "started": millis(m.started),
            "ended": millis(m.ended), "open": not m.ended, "tried": m.tried,
            "answered": sum(1 for h in m.seen if m.kind != PING or h.received),
            "stopped": m.refused, "stopped_label": STOPPED_SAID.get(m.refused, STOPPED_SAID[FAILED])
            if m.refused else "", **({"hosts": hosts} if full else {})}


def _mine(call: Call) -> Relay:
    """Le relais de la route, s'il est à elle ; sinon introuvable."""
    relay = store_of(call).relay(number(call.request.path_params["relay"]))
    if relay is None or relay.owner != me_key(call):
        raise missing()
    return relay


async def listing(call: Call) -> dict[str, Any]:
    """``GET …/serveurs/relais`` : ses relais, branchés ou non ; ``secure`` (faux : en http hors du réseau local, le
    serveur refuse d'en déclarer un, sa clé passerait en clair)."""
    return {"items": [relay_json(call, r) for r in store_of(call).relays(owner=me_key(call))],
            "levels": [{"level": k, "label": v} for k, v in LEVELS], "secure": secure_transport(call.request)}


async def one(call: Call) -> dict[str, Any]:
    """``GET …/serveurs/relais/<n>`` : sa fiche, et ses dernières mesures (sans leurs hôtes)."""
    relay = _mine(call)
    return {**relay_json(call, relay), "measures": [measure_json(call, m, full=False)
                                                    for m in store_of(call).measures(relay=relay.id, limit=SHOWN)]}


async def measures(call: Call) -> dict[str, Any]:
    """``GET …/relais/<n>/mesures`` (``limit``, ``offset``) : ses mesures, la plus récente d'abord."""
    relay = _mine(call)
    limit, offset = call.number("limit", 50, 1, PAGE_MAX), call.number("offset", 0, 0, 10_000_000)
    found = store_of(call).measures(relay=relay.id, limit=limit + 1, offset=offset)
    return {"items": [measure_json(call, m, full=False) for m in found[:limit]], "more": len(found) > limit}


async def measure(call: Call) -> dict[str, Any]:
    """``GET …/relais/<n>/mesures/<m>`` : une mesure et ce qui a répondu."""
    relay = _mine(call)
    found = store_of(call).measure(number(call.request.path_params["measure"]))
    if found is None or found.relay != relay.id:
        raise missing()
    return measure_json(call, found)


# ── ce qu'elle en règle ──


async def _gesture(call: Call, what: str, relay: int) -> None:
    """L'audit d'un geste sur un relais : qui, lequel ; jamais une clé ni une adresse."""
    await audit(call.kernel, f"moi.serveur_{what}", by=call.me.handle, subject_kind="relais", subject=str(relay))


def _refused(exc: BastionError) -> Denied:
    return Denied(400, str(exc)[:300] or "Refusé.")


def _level(call: Call) -> str:
    level = call.arg("level", limit=20)
    if level not in LEVEL_RANK:
        raise Denied(400, "« level » : invisible, connait, accord ou seule.", {"level": "un niveau"})
    return level


def _guard_key(call: Call) -> None:
    if not secure_transport(call.request):
        raise Denied(403, IN_CLEAR, code=INSECURE)


async def create(call: Call) -> dict[str, Any]:
    """``POST …/relais/creer`` : un relais à soi (``name`` ; ``key`` — sa clé pour le code —, ``purpose``, ``level`` —
    « Sur ton accord » par défaut) et sa clé de branchement (``relay_key``), rendue cette fois seulement."""
    _guard_key(call)
    store, me = store_of(call), me_key(call)
    name, key = call.arg("name", limit=NAME_MAX), call.arg("key", limit=60)
    purpose = call.arg("purpose", limit=PURPOSE_MAX)
    level = _level(call) if "level" in call.data else ASK
    fresh: list[str] = []

    async def make() -> dict[str, Any]:
        plug = new_key(KEY_PREFIX)
        try:
            relay = store.add_relay(me, name, token_digest(plug), key=key, purpose=purpose, level=level)
        except BastionError as exc:
            raise _refused(exc) from None
        await _gesture(call, "relais", relay.id)
        fresh.append(plug)
        return {"ok": True, "message": f"« {relay.name} » déclaré : copie sa clé, elle ne sera plus montrée.",
                "relay": relay_json(call, relay)}

    return {**await call.once(make), "relay_key": fresh[0] if fresh else ""}


async def edit(call: Call) -> dict[str, Any]:
    """``POST …/relais/<n>/modifier`` : son nom, sa clé pour le code, à quoi il sert."""
    relay = _mine(call)
    change = RelayChange(name=call.arg("name", limit=NAME_MAX) if "name" in call.data else None,
                         key=call.arg("key", limit=60) if "key" in call.data else None,
                         purpose=call.arg("purpose", limit=PURPOSE_MAX) if "purpose" in call.data else None)
    return await _changed(call, relay, change, "Enregistré.", "relais")


async def level(call: Call) -> dict[str, Any]:
    """``POST …/relais/<n>/niveau`` : ce que Mika peut en faire (les quatre niveaux d'une machine)."""
    return await _changed(call, _mine(call), RelayChange(level=_level(call)), "Niveau enregistré.", "relais_niveau")


async def _changed(call: Call, relay: Relay, change: RelayChange, said: str, what: str) -> dict[str, Any]:
    try:
        after = store_of(call).edit_relay(relay.id, change)
    except BastionError as exc:
        raise _refused(exc) from None
    await _gesture(call, what, relay.id)
    return {"ok": True, "message": said, "relay": relay_json(call, after)}


async def rekey(call: Call) -> dict[str, Any]:
    """``POST …/relais/<n>/cle`` : une autre clé de branchement (``relay_key``), rendue cette fois seulement ; l'ancienne
    ne vaut plus, et le programme qui s'en servait se débranche."""
    _guard_key(call)
    relay, plug = _mine(call), new_key(KEY_PREFIX)
    try:
        after = store_of(call).rekey_relay(relay.id, token_digest(plug))
    except BastionError as exc:
        raise _refused(exc) from None
    registry = call.port("bastion_relays")
    if registry is not None:
        await registry.recheck()
    await _gesture(call, "relais_cle", relay.id)
    return {"ok": True, "message": "Clé neuve : relance le programme avec elle (elle ne sera plus montrée).",
            "relay": relay_json(call, after), "relay_key": plug}


async def delete(call: Call) -> dict[str, Any]:
    """``POST …/relais/<n>/supprimer`` : il part avec ses mesures ; ce qui passait par lui se coupe, ses machines perdent
    sa route (celle qui n'en avait pas d'autre reprend la route serveur)."""
    relay = _mine(call)
    store_of(call).drop_relay(relay.id)
    registry = call.port("bastion_relays")
    if registry is not None:
        await registry.recheck()
    await _gesture(call, "relais", relay.id)
    return {"ok": True, "message": f"« {relay.name} » retiré."}


# ── mesurer ──


async def ping(call: Call) -> dict[str, Any]:
    """``POST …/relais/<n>/ping`` : pinger des adresses ou des noms (``hosts`` ; ``count`` : combien de fois chacun)."""
    relay = _mine(call)
    hosts = call.strings("hosts", limit=PING_HOSTS_MAX, size=HOST_CHARS)
    count = call.number("count", PINGS, 1, PINGS_MAX)
    return await _begin(call, relay, PING, hosts, count=count)


async def scan(call: Call) -> dict[str, Any]:
    """``POST …/relais/<n>/scan`` : ce qui répond sur des adresses, des noms, des réseaux privés (``targets`` ; aucun :
    les réseaux du relais), et leurs ports ouverts (``ports`` : « 22,80,8000-8100 » ; vide : les services courants)."""
    relay = _mine(call)
    targets = call.strings("targets", limit=SCAN_TARGETS_MAX, size=HOST_CHARS) if call.data.get("targets") else []
    return await _begin(call, relay, SCAN, targets or list(relay.networks), ports=call.arg("ports", limit=PORTS_CHARS))


async def _begin(call: Call, relay: Relay, kind: str, wanted: list[str], *, ports: str = "",
                 count: int = PINGS) -> dict[str, Any]:
    registry = call.port("bastion_relays")
    if registry is None or not registry.since(relay.id):
        raise Denied(409, NOT_PLUGGED)
    me = me_key(call)
    try:
        started = registry.begin(MeasureDraft(
            relay=relay.id, kind=kind, who=me, count=count,
            targets=ping_targets(wanted) if kind == PING else scan_targets(wanted),
            ports=scan_ports(ports) if kind == SCAN else ()))
    except BastionError as exc:
        raise _refused(exc) from None
    await _gesture(call, "relais_mesure", relay.id)
    return {"ok": True, "message": "Lancé.", "measure": measure_json(call, started)}


__all__ = ["create", "delete", "edit", "level", "listing", "measure", "measure_json", "measures", "one", "ping",
           "rekey", "relay_json", "scan"]
