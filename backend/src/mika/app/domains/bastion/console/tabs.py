"""Outils › Serveurs (ADR 0331–0334, lot C2) : ses onglets, chacun dans sa forme (ADR 0177), d'après la maquette validée
(``output/maquette-bastion-console/``).

- **Machines** : la bande de chiffres ; « Les machines de » (``?qui=``), la vue (``?vue=`` : toutes, à regarder,
  partagées — le bouton à choix au bout de la barre d'onglets) ; une ligne par machine : à qui et ses partages, son
  adresse, sa route, ce que Mika peut y faire, ce qui y est ouvert, sa dernière activité ; paginée.
- **En ce moment** : une carte par session ouverte — qui, la machine, le compte, par où, ce qui est repéré à l'écran,
  ce que Mika y fait en rebond (et ce qui attend un accord) — ; « Relire jusqu'ici », « Couper Mika », « Fermer la
  session » (gestes d'opérateur, confirmés). Rien ne se suit en direct ici.
- **Sessions** : la période (le bouton à choix), « Qui » (``?qui=``, Mika comprise), la machine et d'où (``?machine=``,
  ``?origine=``) ; une ligne par session, paginée.
- **Commandes** : la vue (toutes, sensibles, en échec), une recherche (``?q=``) qui porte sur les commandes et jamais
  sur ce que les écrans ont affiché, « Qui » ; une ligne par commande, paginée.
- **Clés d'hôte** : la clé de chaque machine, son état, qui l'a confirmée ; ce que fait un changement de clé.
- **Relais** : dans ``relays.py`` (ADR 0392).

Jamais un secret : un compte se dit par son identifiant et par le nom de son entrée du coffre. Les données sont celles
de la base du bastion et du plugin (``plugins/bastion/inspect.py``), lues par ``reads.py``. Ses paramètres sont
derrière la roue (``serveurs/parametres``).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import urlencode

from mika.app.domains.bastion.console.reads import CLOSE, CUT, HOME, SUBJECT, Read, gesture, read, span
from mika.app.handmade.tabs import Got, Tab
from mika.inspector import render
from mika.inspector.pages.subjects import subject_url
from mika.kernel.inspect import Pager, Param
from mika.plugins.bastion.inspect import (
    ALL,
    COMMAND_VIEWS,
    DEFAULT_PERIOD,
    FAILED,
    LEVEL_SAID,
    MACHINE_VIEWS,
    PAGE,
    PERIOD,
    PERIOD_US,
    PERIODS,
    READ_MAX,
    REVIEW,
    SENSITIVE_VIEW,
    SHARED,
    TEXT,
    VIEW,
    WHOSE,
    commands_wanted,
    current_key,
    last_activity,
    machines_wanted,
    sessions_wanted,
    waiting_requests,
)
from mika.ports.bastion import (
    AGENT,
    ASK,
    CHANGED,
    CONFIRMED,
    HER,
    HOST_KEY_WORDS,
    LEVEL_RANK,
    ON_SESSION,
    ORIGINS,
    PENDING,
    PROCEDURE,
    SHARES,
    SPOTTED,
    Command,
    Machine,
    Session,
    agent_of,
    person_key,
)

STYLES = ("handmade/person.css", "handmade/serveurs.css")
SHARE_SAID = dict(SHARES)
ORIGIN_SAID = {"terminal": "terminal web", "chat": "chat", "pro": "mode pro", "procedure": "procédure",
               ON_SESSION: "sur une session ouverte", AGENT: "agent à qui ses outils sont prêtés"}
#: la clé de Mika dans l'adresse (``?qui=mika``)
HER_WORD = "mika"


def link(base: Mapping[str, str], **changes: str | None) -> str:
    q = dict(base)
    for k, v in changes.items():
        if v is None:
            q.pop(k, None)
        else:
            q[k] = v
    kept = {k: v for k, v in q.items() if v}
    return "?" + urlencode(kept) if kept else "?"


def pages(query: Mapping[str, str], total: int, size: int = PAGE) -> tuple[int, Any]:
    try:
        number = max(1, int(str(query.get("page") or "1")))
    except ValueError:
        number = 1
    pager = Pager(number=min(number, max(1, -(-total // size))), size=size, total=total)
    return pager.offset, render.pager_ctx(pager, dict(query))


def who_of(raw: str) -> str:
    """La personne qu'une adresse nomme (``?qui=``) : sa clé, elle (``mika``), ou vide."""
    raw = str(raw or "")
    return HER if raw == HER_WORD else person_key(raw) if raw else ""


def people(r: Read) -> list[str]:
    """Les personnes qui ont des machines ou en reçoivent, toi d'abord."""
    found = {m.owner for m in r.store.machines()} | {x.person for x in r.store.shares()}
    if r.me:
        found.add(r.me)
    return sorted(found, key=lambda p: (p != r.me, r.name(p).casefold()))


def chips(r: Read, picked: str, base: Mapping[str, str], counts: Mapping[str, int] | None = None,
          her: bool = False, whom: Sequence[str] | None = None) -> list[dict[str, Any]]:
    """Les puces « de qui » : tout le monde, toi, chaque personne (``whom`` : celles-là seulement), et Mika s'il le
    faut."""
    out = [{"text": "Tout le monde", "on": not picked, "href": link(base, qui=None, page=None),
            "count": sum(counts.values()) if counts is not None else None}]
    for p in people(r) if whom is None else whom:
        out.append({"text": "Toi" if p == r.me else r.short(p), "on": p == picked, "href": link(base, qui=p, page=None),
                    "count": counts.get(p, 0) if counts is not None else None})
    if her:
        out.append({"text": r.her, "on": picked == HER, "href": link(base, qui=HER_WORD, page=None), "count": None})
    return out


def origin_of(r: Read, s: Session) -> tuple[str, str]:
    """D'où vient une session, et un mot de plus : sur la session de qui, pour qui, quelle procédure."""
    agent = agent_of(s.origin)
    said = f"agent « {agent} »" if agent else ORIGIN_SAID.get(s.origin, s.origin)
    if s.origin == ON_SESSION and s.via_session:
        parent = r.store.session(s.via_session)
        return ("sur la session " + (f"de {r.short(parent.who)}" if parent and parent.who != r.me else "à toi")
                if parent else said), f"n° {s.via_session}"
    if s.who == HER and s.person:
        return said, f"à la demande de {r.whose(s.person)}" if s.origin != PROCEDURE else f"pour {r.whose(s.person)}"
    return said, ""


def session_row(r: Read, s: Session, names: Mapping[Any, str]) -> dict[str, Any]:
    """Une session, pour une ligne : son début, qui, la machine, le compte, d'où, la route, sa durée, ce qui s'y est
    fait, son issue."""
    m = r.store.machine(s.machine)
    origin, sub = origin_of(r, s)
    commands = r.store.commands(session=s.id, limit=READ_MAX)
    written = [c for c in commands if c.source != SPOTTED]
    done = (f"{len(commands)} commande{'s' if len(commands) > 1 else ''}"
            + (f", dont {len(written)} de {r.her}" if written and s.who != HER and len(written) < len(commands) else "")
            if commands else "—")
    a = r.store.account(s.account) if s.account else None
    vault = r.ui.kernel.ports.get("vault")
    entry = vault.entry(a.entry) if a is not None and a.entry and vault is not None else None
    refused = bool(s.ended and "refus" in (s.reason or ""))
    return {"id": s.id, "href": r.session_href(s), "when": r.stamp(s.started), "who": r.who(s.who),
            "machine": r.machine(m) if m is not None else None, "user": s.user or "—",
            "entry": entry.name if entry is not None else "", "origin": origin, "origin_sub": sub,
            "route": r.route(s.route, dict(names)), "duration": r.duration(s), "done": done, "open": not s.ended,
            "refused": refused, "reason": s.reason}


# ── Machines ──


def machines(got: Got) -> Any:
    r = read(got.ui)
    if r.store is None:
        return None
    q = got.query
    picked = who_of(str(q.get(WHOSE, "") or ""))
    view = str(q.get(VIEW, "") or ALL)
    every = r.store.machines()
    waiting = waiting_requests(r.state)
    opened = [s for s in r.store.sessions(opened=True, limit=READ_MAX) if s.origin != ON_SESSION]
    rebound = [s for s in r.store.sessions(opened=True, limit=READ_MAX) if s.origin == ON_SESSION]
    keys = [(m, current_key(r.store.host_keys(m.id))) for m in every]
    pending = [(m, k) for m, k in keys if k is not None and k.state in (PENDING, CHANGED)]
    since = r.now - PERIOD_US["jour"]
    hers = [c for c in r.store.commands(who=HER, limit=READ_MAX) if c.at >= since]
    owners = sorted({m.owner for m in every}, key=lambda p: (p != r.me, r.name(p).casefold()))
    mine = sum(1 for x in waiting if x.owner == r.me)
    others = sorted({r.short(x.owner) for x in waiting if x.owner != r.me})
    names = r.names()
    tiles = [
        {"label": "Machines", "value": str(len(every)),
         "sub": ", ".join(f"{sum(1 for m in every if m.owner == o)} à {r.whose(o)}" for o in owners) or "aucune encore",
         "href": "", "tone": ""},
        {"label": "Ouvertes maintenant", "value": str(len(opened)),
         "sub": " · ".join(f"{r.whose(s.who)} sur {names.get(s.machine, '?')}" for s in opened[:3])
                + (f", avec {r.her}" if rebound else "") if opened else "aucune session ouverte",
         "href": f"{HOME}/en-cours", "tone": ""},
        {"label": "Attendent un accord", "value": str(len(waiting)),
         "sub": (f"{mine} le tien" + (", " + ", ".join(f"celui de {o}" for o in others) if others else ""))
         if waiting else "rien n'attend", "href": r.approval_href(waiting[0].proposal) if waiting else "",
         "tone": "warn" if waiting else ""},
        {"label": "Clés d'hôte", "value": str(len(pending)),
         "sub": ("à confirmer : " + ", ".join(m.key for m, _k in pending)) if pending else "toutes confirmées",
         "href": f"{HOME}/cles", "tone": "warn" if pending else ""},
        {"label": f"{r.her}, 24 h", "value": str(len(hers)), "sub": "commandes lancées",
         "href": f"{HOME}/commandes?" + urlencode({WHOSE: HER_WORD}), "tone": ""},
    ]
    wanted = machines_wanted(r.store, r.state, picked if picked != HER else "", view)
    counts = {p: sum(1 for m in machines_wanted(r.store, r.state, "", view) if m.owner == p) for p in people(r)}
    offset, pager = pages(q, len(wanted))
    rows = [_machine_row(r, m, names) for m in wanted[offset:offset + PAGE]]
    return got.draw("handmade/serveurs/machines.html", tiles=tiles,
                    chips=chips(r, picked, {k: str(v) for k, v in q.items()}, counts), rows=rows, pager=pager,
                    review=view == REVIEW, shared=view == SHARED, her=r.her), [], ""


def _machine_row(r: Read, m: Machine, names: Mapping[Any, str]) -> dict[str, Any]:
    shares = r.store.shares(machine=m.id)
    opened = r.store.sessions(machine=m.id, opened=True, limit=20)
    last = r.store.sessions(machine=m.id, limit=1)
    watch_key = current_key(r.store.host_keys(m.id))
    return {"m": r.machine(m), "level": r.level(m),
            "shares": [{"who": r.who(x.person), "level": SHARE_SAID.get(x.level, x.level).lower()} for x in shares],
            "routes": ", ".join(r.route(x, dict(names)) for x in m.routes),
            "opened": [{"who": r.whose(s.who), "since": r.hm(s.started), "href": r.session_href(s)} for s in opened],
            "last": f"{r.stamp(last_activity(r.store, m))} · {r.whose(last[0].who)}" if last else "jamais jointe",
            "key_pending": watch_key is not None and watch_key.state in (PENDING, CHANGED),
            "waiting": len(waiting_requests(r.state, m.id))}


# ── En ce moment ──


def _away(r: Read, s: Session, m: Machine | None, held: Any) -> str:
    """Pourquoi elle n'est pas sur une session ouverte : son niveau sur la machine, une session que rien ne tient, ou
    coupée ; sinon, quand elle y viendrait."""
    if m is None:
        return ""
    if LEVEL_RANK.get(m.level, 0) < LEVEL_RANK[ASK]:
        return (f"Pas sur cette session. Sur {m.key}, {r.her} est « {LEVEL_SAID.get(m.level, m.level)} » : elle n'y "
                "agit pas et ne rebondit pas sur la session.")
    if held is None:
        return "Pas sur cette session : aucun terminal ne la tient ici, elle n'y rebondit pas."
    if held.cut:
        return f"{r.her} est coupée sur cette session : elle n'y rebondit plus."
    asked = "tu lui demandes" if r.whose(s.who) == "toi" else f"{r.whose(s.who)} lui demande"
    return f"Pas sur cette session pour l'instant : elle y rebondit quand {asked} quelque chose sur {m.key}."


def en_cours(got: Got) -> Any:
    r = read(got.ui)
    if r.store is None:
        return None
    csrf = getattr(got.forms, "csrf", "")
    back = f"{HOME}/en-cours"
    every = r.store.sessions(opened=True, limit=READ_MAX)
    mains = [s for s in every if s.origin != ON_SESSION]
    children: dict[int, list[Session]] = {}
    for s in r.store.sessions(limit=READ_MAX):
        if s.origin == ON_SESSION and s.via_session and any(x.id == s.via_session for x in mains):
            children.setdefault(s.via_session, []).append(s)
    waiting = waiting_requests(r.state)
    names = r.names()
    cards = []
    for s in mains:
        m = r.store.machine(s.machine)
        held = r.held.get(s.id) if r.held is not None else None
        spotted = [c for c in r.store.commands(session=s.id, limit=READ_MAX) if c.source == SPOTTED]
        steps = []
        for child in sorted(children.get(s.id, []), key=lambda x: x.started):
            for c in reversed(r.store.commands(session=child.id, limit=READ_MAX)):
                steps.append(_step(r, c))
        pending = r.requests_on(s.id)
        for q, command in pending:
            steps.append({"when": r.hm(q.at), "text": command, "code": "", "tone": "warn", "duration": "",
                          "pending": True, "href": r.approval_href(q.proposal),
                          "said": "attend ton accord" if q.owner == r.me else f"attend {r.short(q.owner)}"})
        recording = r.store.recording_path(s.id)
        shown = _mtime_us(recording)
        rebound = any(not x.ended for x in children.get(s.id, [])) or bool(pending)
        cards.append({
            "id": s.id, "who": r.who(s.who), "machine": r.machine(m) if m is not None else None,
            "origin": origin_of(r, s)[0], "since": r.hm(s.started), "for": r.duration(s),
            "shown": r.ago(shown) if shown else "", "account": r.account(s), "route": r.route(s.route, names),
            "spotted": len(spotted), "spotted_first": [c.text for c in spotted[-2:]], "steps": steps,
            "rebound": rebound, "cut": bool(held is not None and held.cut), "href": r.session_href(s),
            "close": gesture(CLOSE, SUBJECT, s.id, back, csrf, "Fermer cette session ? Son terminal se ferme tout de "
                             "suite (« fermée par un opérateur ») ; son écran reste enregistré.", "Fermer la session"),
            "cut_g": gesture(CUT, SUBJECT, s.id, back, csrf, f"Couper {r.her} sur cette session ? Ce qu'elle y fait "
                             "s'arrête, sa carte en attente tombe ; la session continue.", f"Couper {r.her}")
            if rebound and held is not None and not held.cut else None,
            "away": "" if steps else _away(r, s, m, held),
        })
    tiles = [
        {"label": "Sessions ouvertes", "value": str(len(mains)),
         "sub": " · ".join(f"{r.whose(s.who)} sur {names.get(s.machine, '?')}" for s in mains[:3]) or "aucune",
         "href": "", "tone": ""},
        {"label": f"{r.her} en rebond", "value": str(sum(1 for c in cards if c["rebound"])),
         "sub": "sur son propre canal, à côté du shell", "href": "", "tone": ""},
        {"label": "Commandes qui attendent", "value": str(len(waiting)),
         "sub": "un accord de leur propriétaire" if waiting else "rien n'attend",
         "href": r.approval_href(waiting[0].proposal) if waiting else "", "tone": "warn" if waiting else ""},
    ]
    return got.draw("handmade/serveurs/en_cours.html", tiles=tiles, cards=cards, her=r.her), [], ""


def _mtime_us(path: Any) -> int:
    try:
        return int(path.stat().st_mtime * 1_000_000) if path is not None else 0
    except OSError:
        return 0


def _step(r: Read, c: Command) -> dict[str, Any]:
    ok = c.exit_status == 0
    return {"when": r.hm(c.at), "text": c.text, "code": "" if c.exit_status is None else str(c.exit_status),
            "tone": "ok" if ok else "danger" if c.exit_status is not None else "", "pending": False,
            "duration": span(c.duration_us) if c.duration_us else "", "href": "", "said": ""}


# ── Sessions ──


def sessions(got: Got) -> Any:
    r = read(got.ui)
    if r.store is None:
        return None
    q = got.query
    base = {k: str(v) for k, v in q.items()}
    picked = who_of(str(q.get(WHOSE, "") or ""))
    period = str(q.get(PERIOD, "") or DEFAULT_PERIOD)
    origin = str(q.get("origine", "") or "")
    machine = int(str(q.get("machine", "") or "0")) if str(q.get("machine", "") or "").isdigit() else 0
    every = r.store.machines()
    names = r.names()
    found = sessions_wanted(r.store, r.frame, who=picked, machine=machine, origin=origin, period=period)
    offset, pager = pages(q, len(found))
    rows = [session_row(r, s, names) for s in found[offset:offset + PAGE]]
    periods = dict(PERIODS)
    return got.draw("handmade/serveurs/sessions.html", rows=rows, pager=pager, total=len(found),
                    period=periods.get(period, period).lower(), chips=chips(r, picked, base, her=True),
                    machines=[{"id": m.id, "name": f"{m.key} ({r.whose(m.owner)})", "on": m.id == machine}
                              for m in every],
                    origins=[{"key": k, "text": ORIGIN_SAID.get(k, v), "on": k == origin} for k, v in ORIGINS],
                    keep={k: v for k, v in base.items() if k in (WHOSE, PERIOD)}, her=r.her), [], ""


# ── Commandes ──


def commandes(got: Got) -> Any:
    r = read(got.ui)
    if r.store is None:
        return None
    q = got.query
    base = {k: str(v) for k, v in q.items()}
    picked = who_of(str(q.get(WHOSE, "") or ""))
    view = str(q.get(VIEW, "") or ALL)
    text = " ".join(str(q.get(TEXT, "") or "").split())[:200]
    found = commands_wanted(r.store, text=text, who=picked, view=view)
    offset, pager = pages(q, len(found))
    sessions_seen: dict[int, Session | None] = {}
    rows = []
    for c in found[offset:offset + PAGE]:
        if c.session not in sessions_seen:
            sessions_seen[c.session] = r.store.session(c.session)
        s = sessions_seen[c.session]
        m = r.store.machine(c.machine)
        rebound = c.who == HER and s is not None and s.origin == ON_SESSION
        notes = []
        if c.granted_by:
            notes.append(f"accordée par {r.whose(c.granted_by)}")
        if c.sensitive:
            notes.append("sensible : " + ", ".join(c.sensitive))
        rows.append({"when": r.stamp(c.at), "who": r.who(c.who), "rebound": rebound,
                     "machine": r.machine(m) if m is not None else None, "text": c.text, "notes": notes,
                     "spotted": c.source == SPOTTED, "code": c.exit_status, "duration": span(c.duration_us)
                     if c.duration_us else "", "origin": origin_of(r, s)[0] if s is not None else "—",
                     "session": c.session, "session_href": subject_url("session", str(c.session)),
                     "sensitive": bool(c.sensitive)})
    return got.draw("handmade/serveurs/commandes.html", rows=rows, pager=pager, total=len(found), text=text,
                    chips=chips(r, picked, base, her=True), keep={k: v for k, v in base.items() if k in (WHOSE, VIEW)},
                    view=view, sensitive=view == SENSITIVE_VIEW, failed=view == FAILED, her=r.her), [], ""


# ── Clés d'hôte ──


def cles(got: Got) -> Any:
    r = read(got.ui)
    if r.store is None:
        return None
    rows = []
    for m in sorted(r.store.machines(), key=lambda m: (m.owner != r.me, m.name.casefold())):
        k = current_key(r.store.host_keys(m.id))
        tone = "ok" if k is not None and k.state == CONFIRMED else "warn" if k is not None else ""
        rows.append({"m": r.machine(m), "owner": r.who(m.owner), "key": k,
                     "state": HOST_KEY_WORDS.get(k.state, k.state) if k is not None else "jamais jointe",
                     "tone": tone, "by": r.whose(k.decided_by) if k is not None and k.decided_by else "",
                     "at": r.day(k.decided_at) if k is not None and k.decided_at else "",
                     "seen": r.stamp(k.last_seen or k.seen) if k is not None else "—",
                     "href": r.machine_href(m, "cle"),
                     "changed": k is not None and k.state == CHANGED})
    offset, pager = pages(got.query, len(rows))
    return got.draw("handmade/serveurs/cles.html", rows=rows[offset:offset + PAGE], pager=pager, her=r.her), [], ""


#: ses filtres de petits choix : le bouton à choix au bout de la barre d'onglets ; « de qui », la recherche, la machine
#: et d'où sont dessinés dans la page
TABS: dict[str, Any] = {
    "serveurs/machines": Tab(machines, *STYLES, params=(Param(VIEW, "Lesquelles", "select", MACHINE_VIEWS,
                                                              default=ALL),)),
    "serveurs/en-cours": Tab(en_cours, *STYLES),
    "serveurs/sessions": Tab(sessions, *STYLES, params=(Param(PERIOD, "Période", "select", PERIODS,
                                                              default=DEFAULT_PERIOD),)),
    "serveurs/commandes": Tab(commandes, *STYLES, params=(Param(VIEW, "Lesquelles", "select", COMMAND_VIEWS,
                                                               default=ALL),)),
    "serveurs/cles": Tab(cles, *STYLES),
}

__all__ = ["STYLES", "TABS", "chips", "link", "origin_of", "pages", "people", "session_row", "who_of"]
