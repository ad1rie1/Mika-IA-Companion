"""Lire ses serveurs (ADR 0331–0334) : la liste et « À voir », la fiche d'une machine, ses sessions et les siennes, une
session et ses commandes, l'écran d'une session (le lecteur), la recherche dans les commandes, les réglages communs
(la liste par défaut des commandes sensibles, la garde, ses clés SSH).

- **Qui relit quoi** (ADR 0334) : le propriétaire, toutes les sessions de sa machine ; chacun, les siennes et celles
  que Mika a ouvertes pour lui. Administrer ne donne pas les sessions des autres. La recherche porte sur les
  commandes, jamais sur le texte des écrans.
- **Une session ouverte** se relit jusqu'à ce que son écran a déjà enregistré (vidé toutes les secondes) : elle ne se
  suit pas en direct ici ; seul son terminal la montre en direct, à qui l'a ouverte.
- **Aucun secret** : un compte nomme son entrée du coffre (son nom si elle la voit), une commande et son écran sont
  rangés masqués.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from typing import Any

from mika.adapters.ssh.recorder import read_cast
from mika.app.domains.bastion.api.shapes import (
    account_json,
    command_json,
    host_key_json,
    machine_json,
    options_of,
    procedure_json,
    sensitive_json,
    session_json,
    share_json,
    who_json,
)
from mika.app.domains.bastion.reach import (
    access_of,
    can_admin,
    me_key,
    opened_machine,
    opened_session,
    person_accounts,
    reads_all,
    store_of,
)
from mika.app.domains.vault.reach import secure_transport
from mika.app.me.api import Call, Denied
from mika.app.me.common import millis
from mika.contracts import runtime as rt
from mika.contracts.bastion import (
    CAPABILITIES,
    EXCHANGE,
    GRANT_CHOICE,
    LOCAL_MODES,
    MEASURE,
    OP_TYPE,
    OWNER,
    RUN,
    SENSITIVE,
    decider_key,
    forms_of,
    masked,
)
from mika.kernel.words import words
from mika.ports.bastion import (
    CHANGED,
    LEVELS,
    ORIGINS,
    PENDING,
    PROPOSED,
    SHARES,
    Machine,
    jump_of,
)
from mika.ports.vault import SSH_KEY
from mika.runtime import decisions
from mika.vocab.ownership import OWNED

#: une page de sessions, de commandes, au plus
PAGE_MAX = 200
#: une page de l'écran : au plus tant d'événements, et à peu près tant de caractères
SCREEN_EVENTS_MAX, SCREEN_CHARS_MAX = 5000, 1_000_000
#: ce que dit un accord, au plus (caractères)
ACCORD_TEXT_MAX = 4000
CAPABILITY_WORDS = {RUN: "Agir sur un serveur", SENSITIVE: "Commande sensible", MEASURE: "Mesure par un relais",
                    EXCHANGE: "Échange par un relais"}


def names_of(store: Any, ids: Iterable[int]) -> dict[int, str]:
    """Le nom de chaque machine nommée (une route de rebond, une session)."""
    return {m.id: m.name for m in _machines(store, ids)}


def keys_of(store: Any, ids: Iterable[int]) -> dict[int, str]:
    """La clé pour le code de chaque machine nommée (``nas``), sous son nom dans une session ou une commande."""
    return {m.id: m.key for m in _machines(store, ids)}


def _machines(store: Any, ids: Iterable[int]) -> list[Machine]:
    return [m for m in (store.machine(i) for i in {int(i) for i in ids if i}) if m is not None]


def _route_ids(machines: Iterable[Machine]) -> set[int]:
    """Les machines de rebond que nomment leurs routes."""
    return {jump_of(r) for m in machines for r in m.routes} - {0}


def mine_and_shared(store: Any, me: str) -> list[tuple[Machine, str]]:
    """Ses machines, puis celles qu'on lui partage, chacune avec son accès."""
    out = [(m, OWNED) for m in store.machines(owner=me)]
    for s in store.shares(person=me):
        m = store.machine(s.machine)
        if m is not None and m.owner != me:
            out.append((m, s.level))
    return sorted(out, key=lambda x: (x[0].name.casefold(), x[0].id))


def waiting_requests(call: Call) -> list[Any]:
    """Les demandes d'accord de Mika qui attendent, sur une machine à elle ou pour elle, encore en attente au runtime."""
    me = me_key(call)
    frame = call.frame
    state = frame.state(OWNER)
    effects = frame.state("runtime").effects
    return [r for r in state.requests.values()
            if r.capability in CAPABILITIES and r.status == rt.WAITING and r.approval
            and me in (r.owner, r.person) and effects.get(r.proposal) is not None]


async def accord_json(call: Call, req: Any, names: dict[int, str]) -> dict[str, Any]:
    """Une demande d'accord : exactement ce qui partirait et son empreinte (à renvoyer pour l'accepter telle qu'elle a
    été lue), ce qui l'empêcherait de partir, ce que sa carte offre ; seul le propriétaire de la machine décide — de
    ce qu'elle tape dans un shell, la personne dont c'est le shell (``decider_key``), sans « 30 min » (ADR 0343) ;
    une commande à taper dit aussi la commande (masquée par les secrets des comptes de la machine) et les règles
    sensibles qu'elle touche."""
    pending = call.frame.state("runtime").effects.get(req.proposal)
    shown = await decisions.preview(call.kernel.mind, call.kernel.ports, pending.capability, pending.args_json) \
        if pending is not None else None
    args = rt.proposal_args(req.args_json)
    mine = decider_key(args) == me_key(call)
    thirty = req.capability == RUN and req.op != OP_TYPE
    choices = ["accept", GRANT_CHOICE, "refuse"] if thirty else ["accept", "refuse"]
    return {"id": req.proposal, "capability": req.capability,
            "label": CAPABILITY_WORDS.get(req.capability, req.capability), "op": req.op,
            "machine": {"id": req.machine, "name": names.get(req.machine, "")},
            "relay": _relay_said(call, req.relay),
            "owner": who_json(call, req.owner), "for": who_json(call, req.person) if req.person else None,
            "text": words((shown.text if shown is not None else "")[:ACCORD_TEXT_MAX]),
            "digest": shown.digest if shown is not None else "",
            "blocked": words(shown.blocked if shown is not None else ""),
            "via_session": rt.arg_int(args, "via_session"), "at": millis(req.at),
            "expires": millis(req.expires), "mine": mine, "choices": choices if mine else [],
            **(_typed_json(call, req, args) if req.op == OP_TYPE else {})}


def _relay_said(call: Call, relay: int) -> dict[str, Any] | None:
    """Le relais d'une mesure qu'elle demande (ADR 0392 : elle n'a pas de machine)."""
    found = store_of(call).relay(relay) if relay else None
    return {"id": relay, "name": found.name if found is not None else ""} if relay else None


def _typed_json(call: Call, req: Any, args: dict[str, Any]) -> dict[str, Any]:
    """Ce qu'une commande à taper montre en plus sur sa carte : la commande, masquée par les secrets des comptes de
    la machine (le terminal la masque pareil), et les règles sensibles qu'elle touche (leurs clés)."""
    store, hands = store_of(call), call.kernel.ports.get("bastion_hands")
    m = store.machine(req.machine) if store is not None else None
    hidden = hands.hidden(m) if hands is not None and m is not None else []
    return {"command": masked(str(args.get("command") or ""), forms_of(hidden))[:ACCORD_TEXT_MAX],
            "sensitive": [str(x)[:200] for x in (args.get("sensitive") or ())][:50]}


def _machine_extra(call: Call, store: Any, m: Machine, access: str, me: str, held: Any,
                   waiting: list[Any]) -> dict[str, Any]:
    """Ce que la liste dit en plus d'une machine : ses sessions ouvertes (toutes au propriétaire, les siennes aux
    autres : qui, quel compte, depuis quand), sa dernière session lisible, ses procédures (leur nom, celles à
    valider), ses accords qui attendent ; à son propriétaire, ses partages (à qui, à quel niveau) ; à qui la reçoit en
    partage, le numéro de ce partage (« Ne plus la recevoir »)."""
    all_ = reads_all(m, me)
    opened = [h for h in (held.held(machine=m.id) if held is not None else []) if all_ or h.who == me]
    last = store.sessions(machine=m.id, limit=1, opened=False, seen_by=None if all_ else me)
    procs = store.procedures(m.id)
    shares = store.shares(machine=m.id)
    mine = next((s.id for s in shares if s.person == me), 0) if access != OWNED else 0
    accounts = {a.id: a for a in store.accounts(m.id)}
    return {"accounts": len(accounts), "open_sessions": len(opened),
            "open_by": [who_json(call, h.who) for h in opened],
            "opened": [{"session": h.session, "who": who_json(call, h.who), "user": h.user, "since": millis(h.since),
                        "mika_cut": h.cut} for h in opened],
            "last_session": {"id": last[0].id, "who": who_json(call, last[0].who), "started": millis(last[0].started),
                             "ended": millis(last[0].ended), "origin": last[0].origin} if last else None,
            "procedures": len(procs), "to_validate": sum(1 for p in procs if p.state == PROPOSED),
            "procedure_items": [{"id": p.id, "name": p.name, "state": p.state, "daily_at": p.daily_at,
                                 "proposed_by": who_json(call, p.proposed_by) if p.proposed_by else None}
                                for p in procs],
            "accords": sum(1 for r in waiting if r.machine == m.id),
            "shares": [share_json(call, s, accounts) for s in shares] if access == OWNED else [], "my_share": mine}


async def summary(call: Call) -> dict[str, Any]:
    """``GET /api/moi/serveurs`` : ses machines et celles qu'on lui partage, « À voir » (un accord qui attend, une
    procédure proposée, une clé d'hôte à confirmer), ses sessions ouvertes."""
    store, me = store_of(call), me_key(call)
    held = call.port("bastion_sessions")
    seen = mine_and_shared(store, me)
    names = names_of(store, [m.id for m, _ in seen] + list(_route_ids(m for m, _ in seen)))
    waiting = waiting_requests(call)
    machines, todo = [], []
    for m, access in seen:
        keys = store.host_keys(m.id)
        machines.append(machine_json(call, m, access, names, keys=keys,
                                     extra=_machine_extra(call, store, m, access, me, held, waiting)))
        if access == OWNED:  # ADR 0331 : son propriétaire seul confirme une clé d'hôte
            todo += [{"kind": "cle_hote", "machine": m.id, "machine_name": m.name, "id": k.id, "state": k.state,
                      "at": millis(k.last_seen)} for k in keys if k.state in (PENDING, CHANGED)]
        if access == OWNED:
            todo += [{"kind": "procedure", "machine": m.id, "machine_name": m.name, "id": p.id, "name": p.name,
                      "at": millis(p.updated)} for p in store.procedures(m.id) if p.state == PROPOSED]
    todo += [{"kind": "accord", "machine": r.machine, "machine_name": names.get(r.machine, ""), "id": r.proposal,
              "relay": _relay_said(call, r.relay),
              "mine": decider_key(rt.proposal_args(r.args_json)) == me, "at": millis(r.at)} for r in waiting]
    mine_open = held.held(who=me) if held is not None else []
    return {"machines": machines, "todo": sorted(todo, key=lambda x: -x["at"]),
            "open": [{"session": h.session, "machine": {"id": h.machine, "name": names.get(h.machine, "")},
                      "user": h.user, "since": millis(h.since), "mika_cut": h.cut} for h in mine_open],
            "levels": [{"level": k, "label": v} for k, v in LEVELS],
            "shares": [{"level": k, "label": v} for k, v in SHARES],
            # le terminal refuse le http hors du réseau local (403 ``insecure_transport``) : l'écran le dit d'avance
            "secure": secure_transport(call.request)}


def _entry_of(call: Call, entry: int, me: str) -> tuple[Any, bool]:
    """L'entrée du coffre d'un compte, et si elle la voit (la sienne, ou partagée avec elle) : sinon seul son numéro
    se dit."""
    vault = call.port("vault")
    found = vault.entry(entry) if vault is not None and entry else None
    if found is None:
        return None, False
    return found, found.owner == me or bool(vault.shared_level(found.id, me))


def _account(call: Call, a: Any, me: str) -> dict[str, Any]:
    found, seen = _entry_of(call, a.entry, me)
    return account_json(call, a, found, seen=seen)


async def machine(call: Call) -> dict[str, Any]:
    """``GET …/serveurs/machines/<n>`` : sa fiche — ses comptes (les siens au terminal), ses routes, ses clés d'hôte, ses
    commandes sensibles, ses procédures, ses partages (au propriétaire), ses sessions ouvertes."""
    m, access = opened_machine(call, call.request.path_params["machine"])
    store, me = store_of(call), me_key(call)
    held = call.port("bastion_sessions")
    admin = can_admin(access)
    accounts = store.accounts(m.id)
    usable = {a.id for a in person_accounts(store, m, me)}
    shown_accounts = accounts if admin else [a for a in accounts if a.id in usable]
    names = names_of(store, [m.id, *_route_ids([m])])
    keys = store.host_keys(m.id)
    by_id = {a.id: a for a in accounts}
    opened = [h for h in (held.held(machine=m.id) if held is not None else []) if reads_all(m, me) or h.who == me]
    waiting = waiting_requests(call)
    out = machine_json(call, m, access, names, keys=keys,
                       extra=_machine_extra(call, store, m, access, me, held, waiting))
    out.update({
        "accounts": [{**_account(call, a, me), "usable": a.id in usable} for a in shown_accounts],
        "host_keys": [host_key_json(k, call) for k in keys] if admin else [],
        "sensitive": sensitive_json(call, store.sensitive_rules(m.id)),
        "procedures": [procedure_json(call, p, by_id) for p in store.procedures(m.id)],
        "shares": [share_json(call, s, by_id) for s in store.shares(machine=m.id)] if access == OWNED else [],
        "open_sessions": [{"session": h.session, "who": who_json(call, h.who), "user": h.user,
                           "since": millis(h.since), "mika_cut": h.cut} for h in opened],
        "jumps": [{"id": o.id, "name": o.name} for o, a in mine_and_shared(store, me) if o.id != m.id]
        if access == OWNED else [],  # ses routes sont à son propriétaire (ADR 0331)
        "relays": [{"id": x.id, "name": x.name} for x in store.relays(owner=me)] if access == OWNED else []})
    return out


def _page(call: Call) -> tuple[int, int]:
    return call.number("limit", 50, 1, PAGE_MAX), call.number("offset", 0, 0, 10_000_000)


def _sessions_json(call: Call, store: Any, sessions: list[Any]) -> list[dict[str, Any]]:
    held = call.port("bastion_sessions")
    names = names_of(store, [s.machine for s in sessions] + [jump_of(s.route) for s in sessions])
    keys = keys_of(store, [s.machine for s in sessions])
    return [session_json(call, s, names, held=held.get(s.id) if held is not None and not s.ended else None,
                         keys=keys) for s in sessions]


async def machine_sessions(call: Call) -> dict[str, Any]:
    """``GET …/machines/<n>/sessions`` : au propriétaire, toutes celles de sa machine ; aux autres, les leurs
    (``?ouvertes=1`` : seulement celles encore ouvertes)."""
    m, _access = opened_machine(call, call.request.path_params["machine"])
    store, me = store_of(call), me_key(call)
    limit, offset = _page(call)
    opened = True if call.flag("ouvertes") else None
    got = store.sessions(machine=m.id, opened=opened, limit=limit + 1, offset=offset,
                         seen_by=None if reads_all(m, me) else me)
    return {"items": _sessions_json(call, store, got[:limit]), "more": len(got) > limit, "offset": offset}


async def sessions(call: Call) -> dict[str, Any]:
    """``GET …/serveurs/sessions`` : les siennes, sur toutes les machines (et celles que Mika a ouvertes pour elle), et
    toutes celles de ses machines (ADR 0334 : le propriétaire relit tout ce qui s'y est passé), la plus récente
    d'abord."""
    store, me = store_of(call), me_key(call)
    limit, offset = _page(call)
    opened = True if call.flag("ouvertes") else None
    mine = store.sessions(opened=opened, limit=offset + limit + 1, seen_by=me)
    theirs = [s for m in store.machines(owner=me)
              for s in store.sessions(machine=m.id, opened=opened, limit=offset + limit + 1)]
    merged = {s.id: s for s in [*mine, *theirs]}
    got = sorted(merged.values(), key=lambda s: (-s.started, -s.id))[offset:offset + limit + 1]
    return {"items": _sessions_json(call, store, got[:limit]), "more": len(got) > limit, "offset": offset}


async def session(call: Call) -> dict[str, Any]:
    """``GET …/serveurs/sessions/<s>`` : la session, ses commandes (masquées, leur sortie entière)."""
    s, m, _access = opened_session(call, call.request.path_params["session"])
    store = store_of(call)
    out = _sessions_json(call, store, [s])[0]
    commands = store.commands(session=s.id, limit=500)
    out["commands"] = [command_json(call, c, full=True) for c in reversed(commands)]
    out["can_close"] = not s.ended and (reads_all(m, me_key(call)) or s.who == me_key(call))
    return out


async def screen(call: Call) -> dict[str, Any]:
    """``GET …/serveurs/sessions/<s>/ecran`` : l'écran enregistré, page par page (``offset``, un numéro d'événement) —
    l'en-tête, puis des événements ``[t, sorte, données]`` (``o`` : ce que la machine a affiché, masqué ; ``r`` : un
    changement de taille ; ``m`` : un repère). Une session ouverte se relit jusqu'à ce qui est déjà enregistré."""
    s, _m, _access = opened_session(call, call.request.path_params["session"])
    path = store_of(call).recording_path(s.id)
    if path is None or not path.exists():
        raise Denied(404, "L'écran de cette session n'est pas gardé (il part après 90 jours).")
    try:
        cast = await asyncio.to_thread(read_cast, path)
    except OSError:
        raise Denied(404, "L'écran de cette session ne se lit pas.") from None
    offset = call.number("offset", 0, 0, 100_000_000)
    limit = call.number("limit", SCREEN_EVENTS_MAX, 1, SCREEN_EVENTS_MAX)
    events, size = [], 0
    for t, kind, data in cast.events[offset:offset + limit]:
        if events and size + len(data) > SCREEN_CHARS_MAX:
            break
        events.append([t, kind, data])
        size += len(data)
    end = offset + len(events)
    header = {k: cast.header.get(k) for k in ("width", "height", "timestamp", "title")}
    return {"header": header, "events": events, "offset": offset, "next": end if end < len(cast.events) else None,
            "total": len(cast.events), "duration": cast.events[-1][0] if cast.events else 0.0,
            "complete": cast.complete, "open": not s.ended}


async def search(call: Call) -> dict[str, Any]:
    """``GET …/serveurs/commandes?q=`` : les commandes qui contiennent ce texte (jamais le texte des écrans) — sur
    ses machines, toutes ; ailleurs, les siennes. ``machine`` : sur cette machine seulement."""
    store, me = store_of(call), me_key(call)
    text = call.arg("q", limit=200).strip()
    limit, offset = _page(call)
    only = call.number("machine", 0, 0, 10**18)
    if only:
        m, _ = opened_machine(call, only)
        got = store.commands(machine=m.id, text=text, limit=limit + 1, offset=offset,
                             seen_by=None if reads_all(m, me) else me)
    else:
        owned = [m.id for m in store.machines(owner=me)]
        mine = store.commands(text=text, limit=offset + limit + 1, seen_by=me)
        theirs = [c for i in owned for c in store.commands(machine=i, text=text, limit=offset + limit + 1)]
        merged = {c.id: c for c in [*mine, *theirs]}
        got = sorted(merged.values(), key=lambda c: (-c.at, -c.id))[offset:offset + limit + 1]
    shown = got[:limit]
    names, keys = names_of(store, [c.machine for c in shown]), keys_of(store, [c.machine for c in shown])
    users = {c.session: _user_of(store, c.session) for c in shown}
    return {"items": [{**command_json(call, c), "machine_name": names.get(c.machine, ""),
                       "machine_key": keys.get(c.machine, ""), "user": users.get(c.session, "")} for c in shown],
            "more": len(got) > limit, "offset": offset, "q": text}


def _user_of(store: Any, session: int) -> str:
    """L'identifiant sous lequel une session s'est ouverte (vide : partie)."""
    s = store.session(session)
    return s.user if s is not None else ""


async def accords(call: Call) -> dict[str, Any]:
    """``GET …/serveurs/accords`` : les demandes de Mika qui attendent sur ses machines (elle en décide) ou pour elle
    sur la machine d'un autre (son propriétaire en décide) ; ``session`` : celles qui passent par cette session."""
    store = store_of(call)
    only = call.number("session", 0, 0, 10**18)
    waiting = waiting_requests(call)
    if only:
        waiting = [r for r in waiting if rt.arg_int(rt.proposal_args(r.args_json), "via_session") == only]
    names = names_of(store, [r.machine for r in waiting])
    items = [await accord_json(call, r, names) for r in sorted(waiting, key=lambda r: -r.at)]
    return {"items": items}


async def settings(call: Call) -> dict[str, Any]:
    """``GET …/serveurs/reglages`` : ce qui vaut pour toutes ses machines, tel que l'opérateur l'a réglé dans la
    console — la liste de départ des commandes sensibles (une machine en retire ou en ajoute dans sa fiche), la garde
    (par défaut, sessions et commandes un an, écrans 90 jours), le réseau local par la route serveur — ; ce que
    chacune de ses machines y ajoute ou en retire, la place que prennent ses machines (``footprint``), ses clés SSH
    du coffre et les comptes qui s'en servent ; ``secure`` (faux : en http hors du réseau local, l'écran n'envoie ni
    clé privée ni phrase de passe, que le coffre refuserait une fois passées en clair)."""
    store, me = store_of(call), me_key(call)
    vault = call.port("vault")
    options = options_of(call)
    start = {k: label for k, label, _why in options.start_list().entries()}
    by_machine = []
    for m in store.machines(owner=me):
        rules = store.sensitive_rules(m.id)
        added = [{"id": r.id, "pattern": r.pattern, "why": r.why} for r in rules if not r.removed]
        removed = [{"id": r.id, "key": r.pattern, "label": start[r.pattern], "why": r.why}
                   for r in rules if r.removed and r.pattern in start]  # une clé que la liste n'a plus : sans effet
        if added or removed:
            by_machine.append({"machine": {"id": m.id, "name": m.name, "key": m.key}, "added": added,
                               "removed": removed})
    keys = []
    for e in (vault.entries(me) if vault is not None else []):
        if e.kind != SSH_KEY:
            continue
        used = []
        for a in store.accounts_using(e.id):
            m = store.machine(a.machine)
            if m is not None and access_of(store, m, me):
                used.append({"machine": {"id": m.id, "name": m.name}, "account": {"id": a.id, "user": a.user}})
        keys.append({"entry": e.id, "name": e.name, "fingerprint": e.fingerprint, "public_key": e.public_key,
                     "has_passphrase": e.has_passphrase, "created": millis(e.created), "used_by": used})
    day = 86_400_000_000
    used = await asyncio.to_thread(store.footprint, owner=me)
    return {"sensitive": [{"key": k, "label": label, "why": why} for k, label, why in options.start_list().entries()],
            "by_machine": by_machine,
            "keep": {"sessions_days": options.sessions_us // day, "screens_days": options.screens_us // day},
            "footprint": {"sessions": used.sessions, "commands": used.commands, "screens": used.screens,
                          "screens_bytes": used.screens_bytes, "rows_bytes": used.rows_bytes},
            "local": {"mode": options.local, "label": dict(LOCAL_MODES).get(options.local, options.local)},
            "ssh_keys": keys, "origins": [{"origin": k, "label": v} for k, v in ORIGINS],
            "secure": secure_transport(call.request)}


__all__ = ["accord_json", "accords", "keys_of", "machine", "machine_sessions", "mine_and_shared", "names_of", "screen",
           "search", "session", "sessions", "settings", "summary", "waiting_requests"]
