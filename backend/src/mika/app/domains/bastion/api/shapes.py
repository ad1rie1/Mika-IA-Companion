"""Ce que l'API des serveurs rend d'une machine, d'un compte, d'une clé d'hôte, d'un partage, d'une session, d'une
commande, d'une procédure (ADR 0331–0334) — jamais un secret : un compte nomme son entrée du coffre (son numéro, son
nom si elle la voit), jamais sa valeur ; une commande et sa sortie sont rangées masquées.

Ce qu'une personne voit d'une machine suit son accès (``reach.py``) : ce qu'elle peut en faire (``can``), ses comptes
(au terminal : les siens), les sessions (au propriétaire : toutes ; aux autres : les leurs).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from mika.app.domains.bastion.options import BastionOptions
from mika.app.domains.bastion.reach import can_admin, me_key, name_of, store_of
from mika.app.domains.bastion.settings import BastionSettings
from mika.app.me.api import Call
from mika.app.me.common import millis
from mika.contracts.bastion import StartList
from mika.kernel.words import words
from mika.plugins.bastion.actions import account_of, procedure_seen
from mika.ports.bastion import (
    CHANGED,
    CONFIRMED,
    ENDINGS,
    FORGOTTEN,
    HER,
    HOST_KEY_WORDS,
    LEVEL_WORDS,
    ORIGIN_WORDS,
    PENDING,
    SHARES,
    Account,
    Command,
    HostKey,
    Machine,
    MachineShare,
    Procedure,
    SensitiveRule,
    Session,
    jump_of,
    system_of,
)
from mika.ports.relays import relay_of
from mika.ports.ssh import ROUTE_WORDS, route_of
from mika.vocab.ownership import OWNED

SHARE_WORDS = dict(SHARES)
#: ce qu'une sortie montre au plus dans une liste (la fiche d'une session la rend entière, masquée)
OUTPUT_SHOWN = 2000


def who_json(call: Call, who: str) -> dict[str, Any]:
    """Qui : elle (``mika``), une personne (sa clé, son nom ; ``me`` : la personne connectée, que l'écran dit « Toi »),
    une personne oubliée."""
    if who == HER:
        return {"kind": "mika", "key": "", "name": "", "me": False}
    if who == FORGOTTEN or not who:
        return {"kind": "oubliee" if who else "", "key": "", "name": "", "me": False}
    return {"kind": "personne", "key": who, "name": name_of(call, who), "me": who == me_key(call)}


def ending(reason: str) -> str:
    """Pourquoi une session s'est fermée : une fin écrite par le serveur se traduit, le mot d'une personne jamais."""
    return words(reason) if reason in ENDINGS else reason


def can_json(machine: Machine, access: str) -> dict[str, bool]:
    """Ce qu'elle peut faire d'une machine ; l'écran éteint le reste (la route le refuse aussi). Son adresse (son
    port, ses routes), sa clé d'hôte et « réservé aux personnes » sont à son propriétaire (ADR 0331)."""
    owner, admin = access == OWNED, can_admin(access)
    return {"connect": bool(access), "edit": admin, "address": owner, "accounts": admin, "people_only": owner,
            "host_key": owner, "procedures": admin, "delete": owner, "level": owner, "sensitive": owner,
            "share": owner, "validate": owner, "sessions_all": owner, "decide": owner, "close_sessions": owner}


def route_json(call: Call, route: str, names: dict[int, str]) -> dict[str, Any]:
    """Une route : sa sorte, ce qu'on en dit, et par quoi elle passe (``via`` : la machine de rebond, ou le relais et
    s'il est branché, ADR 0392)."""
    found = route_of(route)
    kind = found[0] if found else route
    if number := relay_of(route):
        relay, registry = store_of(call).relay(number), call.port("bastion_relays")
        name = relay.name if relay is not None else ""
        return {"route": route, "kind": kind, "label": f"par le relais « {name} »" if name else ROUTE_WORDS[kind],
                "via": {"id": number, "name": name,
                        "connected": bool(registry is not None and registry.since(number))}}
    jump = jump_of(route)
    return {"route": route, "kind": kind, "label": ROUTE_WORDS.get(kind, kind),
            "via": {"id": jump, "name": names.get(jump, "")} if jump else None}


def host_key_json(k: HostKey | None, call: Call) -> dict[str, Any] | None:
    if k is None:
        return None
    return {"id": k.id, "algorithm": k.algorithm, "fingerprint": k.fingerprint, "state": k.state,
            "state_label": HOST_KEY_WORDS.get(k.state, k.state), "seen": millis(k.seen),
            "last_seen": millis(k.last_seen), "decided_by": who_json(call, k.decided_by) if k.decided_by else None,
            "decided_at": millis(k.decided_at)}


def current_key(keys: Iterable[HostKey]) -> HostKey | None:
    """La clé qui compte : une à confirmer (nouvelle ou changée) avant la confirmée ; la plus récente d'abord."""
    keys = list(keys)
    waiting = [k for k in keys if k.state in (PENDING, CHANGED)]
    confirmed = [k for k in keys if k.state == CONFIRMED]
    return (waiting or confirmed or [None])[0]


def machine_json(call: Call, m: Machine, access: str, names: dict[int, str], *,
                 keys: Iterable[HostKey] = (), extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """Une machine dans une liste ou en tête de sa fiche. ``system`` (« Debian 12 »), ``banner``, ``address`` : ce
    qu'elle a dit d'elle-même à sa dernière connexion, sa clé d'hôte confirmée (vides : jamais jointe) — rien n'est
    lancé pour le savoir (ADR 0333)."""
    mine = access == OWNED
    return {
        "id": m.id, "key": m.key, "name": m.name, "host": m.host, "port": m.port, "purpose": m.purpose,
        "system": system_of(m.banner), "banner": m.banner, "address": m.address if m.address != m.host else "",
        "tags": list(m.tags), "routes": [route_json(call, r, names) for r in m.routes],
        "level": m.level, "level_label": LEVEL_WORDS.get(m.level, m.level),
        "owner": who_json(call, m.owner), "mine": mine, "access": access,
        "access_label": "Propriétaire" if mine else SHARE_WORDS.get(access, access),
        "can": can_json(m, access),
        "local": {"open": m.local_open, "by": who_json(call, m.local_by) if m.local_by else None,
                  "at": millis(m.local_at)},
        "host_key": host_key_json(current_key(keys), call),
        "created": millis(m.created), "updated": millis(m.updated), **(extra or {})}


def account_json(call: Call, a: Account, entry: Any, *, seen: bool) -> dict[str, Any]:
    """Un compte : son identifiant, son entrée du coffre par son numéro — son nom et sa sorte si elle la voit —,
    jamais sa valeur."""
    return {"id": a.id, "user": a.user, "people_only": a.people_only, "note": a.note,
            "entry": {"id": a.entry, "name": entry.name if entry is not None and seen else "",
                      "kind": entry.kind if entry is not None and seen else "",
                      "seen": bool(seen and entry is not None), "missing": bool(a.entry) and entry is None}
            if a.entry else None,
            "created": millis(a.created), "used": millis(a.used)}


def share_json(call: Call, s: MachineShare, accounts: dict[int, Account]) -> dict[str, Any]:
    account = accounts.get(s.account)
    return {"id": s.id, "person": who_json(call, s.person), "level": s.level,
            "level_label": SHARE_WORDS.get(s.level, s.level),
            "account": {"id": account.id, "user": account.user} if account is not None else None,
            "created": millis(s.created), "by": who_json(call, s.actor) if s.actor else None}


def options_of(call: Call) -> BastionOptions:
    """Ce que l'opérateur a réglé pour toutes les machines (la garde, la liste de départ, le réseau local) ; sans
    réglages joignables, ceux par défaut."""
    settings = getattr(call.api, "settings", None)
    return settings.of(BastionSettings).options() if settings is not None else BastionOptions()


def start_list(call: Call) -> StartList:
    """La liste de départ des commandes sensibles, telle que l'opérateur l'a réglée."""
    return options_of(call).start_list()


def sensitive_json(call: Call, rules: Iterable[SensitiveRule]) -> dict[str, Any]:
    """La liste de départ du serveur (moins ce que la machine en retire ; une commande par défaut par sa clé, un motif
    à elle par lui-même) et ce que la machine y ajoute."""
    rules = list(rules)
    removed = {r.pattern: r for r in rules if r.removed}
    return {"defaults": [{"key": key, "label": label, "why": why, "removed": key in removed,
                          "rule": removed[key].id if key in removed else 0}
                         for key, label, why in start_list(call).entries()],
            "added": [{"id": r.id, "pattern": r.pattern, "why": r.why, "created": millis(r.created),
                       "by": who_json(call, r.actor) if r.actor else None} for r in rules if not r.removed]}


def procedure_json(call: Call, p: Procedure, accounts: dict[int, Account]) -> dict[str, Any]:
    """Une procédure ; ``runs_as`` : le compte sur lequel elle partirait (le sien, sinon le premier dont Mika peut se
    servir) ; ``seen`` : l'empreinte de ce qu'on lit (ses commandes et ce compte), à renvoyer pour la valider."""
    account = accounts.get(p.account)
    store = store_of(call)
    runs = account_of(store, p)
    return {"id": p.id, "machine": p.machine, "name": p.name, "steps": list(p.steps), "state": p.state,
            "account": {"id": account.id, "user": account.user} if account is not None else None,
            "runs_as": {"id": runs.id, "user": runs.user} if runs is not None else None,
            "seen": procedure_seen(store, p),
            "proposed_by": who_json(call, p.proposed_by) if p.proposed_by else None,
            "validated_by": who_json(call, p.validated_by) if p.validated_by else None,
            "validated_at": millis(p.validated_at), "daily_at": p.daily_at, "why": p.why,
            "created": millis(p.created), "updated": millis(p.updated)}


def session_json(call: Call, s: Session, names: dict[int, str], *, held: Any = None,
                 commands: int | None = None, keys: dict[int, str] | None = None) -> dict[str, Any]:
    """Une session : qui, quelle machine (son nom, sa clé pour le code), quel compte, par où, d'où, quand ; ouverte (le
    registre la tient : qui l'a coupée à Mika) ou fermée, ses codes de sortie, et si son écran est gardé."""
    machine = {"id": s.machine, "name": names.get(s.machine, ""), "key": (keys or {}).get(s.machine, "")}
    return {"id": s.id, "machine": machine, "who": who_json(call, s.who),
            "for": who_json(call, s.person) if s.person else None, "account": s.account, "user": s.user,
            "route": route_json(call, s.route, names), "origin": s.origin,
            "origin_label": ORIGIN_WORDS.get(s.origin, s.origin), "via_session": s.via_session,
            "started": millis(s.started), "ended": millis(s.ended), "open": not s.ended,
            "held": held is not None, "mika_cut": bool(held is not None and held.cut),
            "exits": list(s.exits), "screen": bool(s.recording), "commands": commands,
            "closed_by": who_json(call, s.closed_by) if s.closed_by else None, "reason": ending(s.reason)}


def command_json(call: Call, c: Command, *, full: bool = False) -> dict[str, Any]:
    """Une commande, masquée telle qu'elle est rangée ; sa sortie, bornée dans une liste ; qui l'a accordée et comment
    (``grant`` : ``carte``, ``procedure``, ``trente`` — les 30 min accordées —, ``confiance`` — « Tout accepter »)."""
    output = c.output if full else c.output[-OUTPUT_SHOWN:]
    return {"id": c.id, "session": c.session, "machine": c.machine, "who": who_json(call, c.who), "at": millis(c.at),
            "text": c.text, "source": c.source, "exit_status": c.exit_status, "duration_ms": c.duration_us // 1000,
            "output": output, "output_cut": len(output) < len(c.output), "sensitive": list(c.sensitive),
            "granted_by": who_json(call, c.granted_by) if c.granted_by else None, "grant": c.grant}


__all__ = ["OUTPUT_SHOWN", "SHARE_WORDS", "account_json", "can_json", "command_json", "current_key", "host_key_json",
           "machine_json", "options_of", "procedure_json", "route_json", "sensitive_json", "session_json", "share_json",
           "start_list", "who_json"]
