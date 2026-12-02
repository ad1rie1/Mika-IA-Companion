"""Outils › Coffres (ADR 0329, lot D) : ses onglets, chacun dans sa forme (ADR 0177), d'après la maquette validée
(``output/maquette-coffre-console/``).

- **Tous les coffres** : un seul bandeau quand une app est refusée par le site ; la bande de chiffres ; un coffre par
  personne, en colonnes — ses catégories et leur niveau, ce qu'elle partage et reçoit, ce que Mika en a fait sur 30
  jours, ce qui attend un accord.
- **Entrées** : « Les entrées de » (``?qui=``), une recherche (``?q=`` : un nom, une clé, un site — jamais
  l'identifiant), la vue (``?vue=`` : toutes, partagées, à revoir — le bouton à choix au bout de la barre d'onglets) ;
  une ligne par entrée, la plus récemment servie d'abord, paginée.
- **Ce qu'elle en fait** : « Pour » (``?qui=``), la période (``?periode=``) ; la bande de chiffres ; en sous-onglets,
  ses envois, ses refus, les accords, les cartes passées, et d'où ça vient.
- **Apps et services** : ce qui est accepté (``?sorte=`` : tout, les apps de la Forge, les services MCP), « Retirer »
  sur chaque ligne (``vault.retirer_app``) ; ce qui est demandé et attend un accord.

Jamais une valeur, ni un identifiant ; ni Révéler ni Copier. Les données sont celles du plugin ``vault``
(``plugins/vault/inspect.py``), lues par ``reads.py``. Ses paramètres sont derrière la roue (``coffres/parametres``).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import urlencode

from mika.app.domains.vault.console.reads import APPROVALS, HOME, UNLINK, Read, gesture, read
from mika.app.handmade.tabs import Got, Tab
from mika.contracts import runtime as rt
from mika.contracts.vault import LINK, PASS, USE
from mika.inspector import render
from mika.inspector.pages.subjects import subject_url
from mika.kernel.inspect import Pager, Param
from mika.plugins.vault.inspect import (
    ALL,
    APPS,
    DEFAULT_PERIOD,
    ENTRIES_PAGE,
    EVERYTHING,
    PERIOD,
    PERIOD_US,
    PERIODS,
    REQUEST_SAID,
    REVIEW,
    SERVICES,
    SHARE_SAID,
    SHARED_VIEW,
    SORT,
    SORTS,
    TEXT,
    VIEW,
    VIEWS,
    WHOSE,
    Vault,
    done_of,
    entries_wanted,
    last_use,
    link_use,
    links_of,
    said_line,
    shares_of,
    waiting_requests,
)
from mika.ports.vault import LINK_APP, REFUSED, HistoryLine, Link
from mika.vocab.access import SELF

STYLES = ("handmade/person.css", "handmade/coffres.css")
#: ce que « Ce qu'elle en fait » montre par sous-onglet, au plus
DONE_SHOWN = 10


def _seg(got: Got, name: str, default: str) -> str:
    value = str(got.query.get(name, "") or default)
    return value


def _link(base: Mapping[str, str], **changes: str | None) -> str:
    q = dict(base)
    for k, v in changes.items():
        if v is None:
            q.pop(k, None)
        else:
            q[k] = v
    kept = {k: v for k, v in q.items() if v}
    return "?" + urlencode(kept) if kept else "?"


def chips(r: Read, picked: str, base: Mapping[str, str], counts: Mapping[str, int] | None = None
          ) -> list[dict[str, Any]]:
    """Les puces « de qui » : tout le monde, puis chaque coffre (toi d'abord)."""
    owners = sorted((v.owner for v in r.every), key=lambda o: (o != r.me, r.name(o).casefold()))
    out = [{"text": "Tout le monde", "on": not picked, "href": _link(base, qui=None, page=None),
            "count": sum(counts.values()) if counts is not None else None}]
    for owner in owners:
        out.append({"text": "Toi" if owner == r.me else r.short(owner), "on": owner == picked,
                    "href": _link(base, qui=owner, page=None),
                    "count": counts.get(owner, 0) if counts is not None else None})
    return out


def _pager(query: Mapping[str, str], total: int, size: int) -> tuple[int, Any]:
    try:
        number = max(1, int(str(query.get("page") or "1")))
    except ValueError:
        number = 1
    pager = Pager(number=min(number, max(1, -(-total // size))), size=size, total=total)
    return pager.offset, render.pager_ctx(pager, dict(query))


def broken(r: Read) -> list[tuple[Vault, Any, Link, HistoryLine]]:
    """Les apps et les services que le site refuse : leur dernier envoi, sur 30 jours, a été refusé."""
    since = r.now - PERIOD_US[DEFAULT_PERIOD]
    out = []
    for v, e, link in links_of(r.store, r.every):
        used = link_use(r.store, e, link, since)
        if used.last is not None and used.last.outcome == REFUSED:
            out.append((v, e, link, used.last))
    return out


# ── Tous les coffres ──


def _person_card(r: Read, v: Vault, shares: Sequence[Any], cards: Sequence[Any], since: int) -> dict[str, Any]:
    rows = []
    shared_cats = {x.category: x for x in shares if x.category and x.owner == v.owner}
    for c in v.categories:
        n = len(v.in_category(c.id))
        own = sum(1 for e in v.in_category(c.id) if e.level is not None)
        sub = []
        if c.id in shared_cats:
            sub.append("partagée avec " + ", ".join(sorted({r.short(x.person) for x in shares
                                                            if x.category == c.id})))
        if own:
            sub.append(f"{own} réglée{'s' if own > 1 else ''} à part")
        rows.append({"name": c.name, "color": r.cat(c)["color"], "count": n, "sub": " · ".join(sub),
                     "level": r.level_of(c.level)})
    loose = v.in_category(0)
    if loose:
        rows.append({"name": "Hors catégorie", "color": "ardoise", "count": len(loose),
                     "sub": "invisible, sauf leur propre niveau", "level": r.level_of("invisible")})
    names = {e.id: e for e in v.entries}
    given = []
    for x in shares:
        if x.owner != v.owner:
            continue
        what = names[x.entry].name if x.entry and x.entry in names else (v.category(x.category).name
                                                                          if v.category(x.category) else "—")
        given.append((f"{what} → {r.whose(x.person)}", f"({SHARE_SAID.get(x.level, x.level).lower()})"))
    for c in cards:
        if c.entry in names:
            given.append((f"{names[c.entry].name} → {r.whose(c.person)}", "(carte à usage limité)"))
    received = []
    for x in shares:
        if x.person != v.owner:
            continue
        other = r.vault(x.owner)
        if x.entry:
            e = r.store.entry(x.entry)
            received.append((e.name if e is not None else "—", r.of_whom(x.owner)))
        elif other is not None and other.category(x.category) is not None:
            n = len(other.in_category(x.category))
            received.append((other.category(x.category).name,
                             f"{r.of_whom(x.owner)}, {n} entrée{'s' if n > 1 else ''}"))
    for c in r.store.cards(person=v.owner):
        e = r.store.entry(c.entry)
        if e is not None:
            received.append((e.name, f"{r.of_whom(e.owner)}, carte à usage limité"))
    d = done_of(r.store, r.state, [v], since, v.owner)
    apps = {link.name for _v, _e, link in links_of(r.store, [v]) if link.kind == LINK_APP}
    services = {link.name for _v, _e, link in links_of(r.store, [v]) if link.kind != LINK_APP}
    used = []
    if d.sent or d.services:
        used.append(f"{len(d.sent) + len(d.services)} envoi{'s' if len(d.sent) + len(d.services) > 1 else ''}")
    if d.refused:
        used.append(f"{len(d.refused)} refus")
    if d.passed:
        used.append(f"{len(d.passed)} carte{'s' if len(d.passed) > 1 else ''} passée{'s' if len(d.passed) > 1 else ''}")
    by = ", ".join(x for x in (f"{len(apps)} app{'s' if len(apps) > 1 else ''}" if apps else "",
                               f"{len(services)} service{'s' if len(services) > 1 else ''} MCP" if services else "")
                   if x)
    waiting = [q for q in waiting_requests(r.state) if q.owner == v.owner]
    mine = v.owner == r.me
    return {"owner": v.owner, "name": r.name(v.owner), "initial": (r.name(v.owner)[:1] or "?").upper(), "me": mine,
            "href": r.person_href(v.owner), "entries": len(v.entries), "categories": len(v.categories),
            "own": sum(1 for e in v.entries if e.level is not None), "review": len(v.review),
            "review_href": f"{HOME}/entrees?" + urlencode({VIEW: REVIEW, WHOSE: v.owner}),
            "rows": rows, "given": given, "received": received, "used": " · ".join(used),
            "by": by, "by_href": f"{HOME}/apps",
            "waiting": (f"{len(waiting)} demande{'s' if len(waiting) > 1 else ''} "
                        f"attend{'ent' if len(waiting) > 1 else ''} {'ton' if mine else 'son'} accord") if waiting else "",
            "waiting_href": r.approval_href(waiting[0].proposal) if waiting else "",
            "entries_href": f"{HOME}/entrees?" + urlencode({WHOSE: v.owner})}


def tous(got: Got) -> Any:
    r = read(got.ui)
    if r.store is None:
        return None
    since = r.now - PERIOD_US[DEFAULT_PERIOD]
    shares = r.store.shares()
    cards = r.store.cards()
    links = links_of(r.store, r.every)
    entries = sum(len(v.entries) for v in r.every)
    review = sum(len(v.review) for v in r.every)
    d = done_of(r.store, r.state, r.every, since)
    waiting = waiting_requests(r.state)
    mine = sum(1 for q in waiting if q.owner == r.me)
    others = [q for q in waiting if q.owner != r.me]
    failing = broken(r)
    apps = sum(1 for _v, _e, link in links if link.kind == LINK_APP)
    banner = None
    if failing:
        v, e, link, line = failing[0]
        banner = {"title": f"L'{'app' if link.kind == LINK_APP else 'service'} « {link.name} » ne passe plus :",
                  "text": f"{line.host or 'le site'} a refusé « {e.name} » {r.of_whom(e.owner)} {r.stamp(line.at)}"
                          f"{' (' + line.detail + ')' if line.detail else ''}. Seul son propriétaire peut changer sa "
                          "valeur, dans son coffre.",
                  "href": f"{HOME}/apps"}
    by_owner = ", ".join(r.short(v.owner) for v in sorted(r.every, key=lambda v: v.owner != r.me))
    tiles = [
        {"label": "Coffres", "value": str(len(r.every)), "sub": f"{by_owner} · pas {r.her}" if r.every else "aucun encore",
         "href": "", "tone": ""},
        {"label": "Entrées", "value": str(entries), "sub": f"dont {review} à revoir",
         "href": f"{HOME}/entrees" + (f"?{VIEW}={REVIEW}" if review else ""), "tone": ""},
        {"label": "Partages", "value": str(len(shares)),
         "sub": f"et {len(cards)} carte{'s' if len(cards) > 1 else ''} à usage limité en cours",
         "href": f"{HOME}/entrees?{VIEW}={SHARED_VIEW}", "tone": ""},
        {"label": "Apps et services", "value": str(len(links)),
         "sub": f"{apps} app{'s' if apps > 1 else ''}, {len(links) - apps} service{'s' if len(links) - apps > 1 else ''}"
                + (f" · {len(failing)} refusé{'s' if len(failing) > 1 else ''}" if failing else ""),
         "href": f"{HOME}/apps", "tone": "danger" if failing else ""},
        {"label": "Ce qu'elle en a fait", "value": str(len(d.sent) + len(d.services)),
         "sub": f"envois sur 30 jours · {len(d.refused)} refus", "href": f"{HOME}/fait", "tone": ""},
        {"label": "Attendent un accord", "value": str(len(waiting)),
         "sub": (f"{mine} le tien" + (f", {len(others)} {'celui' if len(others) == 1 else 'ceux'} de "
                                     + ", ".join(sorted({r.short(q.owner) for q in others})) if others else ""))
         if waiting else "rien n'attend", "href": APPROVALS if waiting else "", "tone": "warn" if waiting else ""},
    ]
    people = [_person_card(r, v, shares, cards, since)
              for v in sorted(r.every, key=lambda v: (v.owner != r.me, r.name(v.owner).casefold()))]
    return got.draw("handmade/coffres/tous.html", banner=banner, tiles=tiles, people=people, her=r.her), [], ""


# ── Entrées ──


def entrees(got: Got) -> Any:
    r = read(got.ui)
    if r.store is None:
        return None
    base = {k: str(v) for k, v in got.query.items() if k in (WHOSE, VIEW, TEXT) and v}
    who = str(got.query.get(WHOSE, "") or "")
    who = who if r.vault(who) is not None else ""
    view = _seg(got, VIEW, ALL)
    view = view if view in dict(VIEWS) else ALL
    text = str(got.query.get(TEXT, "") or "")[:120]
    found = entries_wanted(r.store, r.frame, r.every, who, view, text)
    every = entries_wanted(r.store, r.frame, r.every, "", view, text)
    counts: dict[str, int] = {}
    for v, _e in every:
        counts[v.owner] = counts.get(v.owner, 0) + 1
    uses = {e.id: last_use(r.store, e) for _v, e in found}
    found.sort(key=lambda ve: (-uses[ve[1].id], ve[1].name.casefold()))
    offset, pager = _pager(got.query, len(found), ENTRIES_PAGE)
    rows = []
    pending = {q.entry: q for q in waiting_requests(r.state) if q.capability == LINK}
    for v, e in found[offset:offset + ENTRIES_PAGE]:
        shared = [{"name": r.whose(x.person), "href": r.person_href(x.person),
                   "how": SHARE_SAID.get(x.level, x.level).lower()
                   + (f", par {v.category(x.category).name}" if x.category and v.category(x.category) else "")}
                  for x in shares_of(r.store, e)]
        shared += [{"name": r.whose(c.person), "href": r.person_href(c.person), "how": "carte à usage limité"}
                   for c in r.store.cards(entry=e.id)]
        apps = [link.name for link in r.store.links(e.id)]
        rows.append({"e": r.entry(e), "health": r.health(e), "who": r.whose(e.owner),
                     "who_href": r.person_href(e.owner), "cat": r.cat(v.category(e.category)),
                     "sites": list(e.sites), "note": e.kind == "note", "level": r.level(e), "shared": shared,
                     "apps": apps, "asked": pending[e.id].app if e.id in pending else "",
                     "last": r.stamp(uses[e.id]) if uses[e.id] else ""})
    lede = {REVIEW: "Faibles, réutilisés, pas changés depuis plus d'un an, ou un site qui propose un code 2FA que "
                    "l'entrée n'a pas. Calculé sur le serveur, sans rien envoyer dehors ; seul son propriétaire peut "
                    "changer la valeur.",
            SHARED_VIEW: "Une entrée partagée à une personne qui a un compte (Utiliser, Modifier), par elle-même ou par "
                         "sa catégorie, et les cartes à usage limité en cours. Tu peux retirer un partage depuis la "
                         "fiche de l'entrée ; le donner reste à son propriétaire."}.get(view, "")
    shown = f"{offset + 1}–{offset + len(rows)} sur {len(found)}" if rows else "aucune"
    return got.draw("handmade/coffres/entrees.html", chips=chips(r, who, base, counts), rows=rows, lede=lede,
                    pager=pager, shown=shown, text=text, view=view, who=who, total=len(found),
                    empty=not r.every), [], ""


# ── Ce qu'elle en fait ──


def fait(got: Got) -> Any:
    r = read(got.ui, health=False)
    if r.store is None:
        return None
    base = {k: str(v) for k, v in got.query.items() if k in (WHOSE, PERIOD) and v}
    who = str(got.query.get(WHOSE, "") or "")
    who = who if r.vault(who) is not None else ""
    period = _seg(got, PERIOD, DEFAULT_PERIOD)
    period = period if period in PERIOD_US else DEFAULT_PERIOD
    since = r.now - PERIOD_US[period]
    d = done_of(r.store, r.state, r.every, since, who)
    entries = {e.id: e for v in r.every for e in v.entries}
    period_said = dict(PERIODS)[period].lower()

    def entry_of(line_entry: int) -> dict[str, Any] | None:
        e = entries.get(line_entry)
        return r.entry(e) if e is not None else None

    def line(v: Vault, x: HistoryLine) -> dict[str, Any]:
        what, where = said_line(r.frame, x, r.her)
        app = x.via.removeprefix("app:") if x.via.startswith("app:") else x.who.removeprefix("mcp:")
        return {"when": r.stamp(x.at), "app": app, "entry": entry_of(x.entry), "host": x.host, "what": what,
                "where": where, "detail": x.detail, "by": "seule" if x.who == SELF else "le service"}

    sent_all = sorted(d.sent, key=lambda vx: -vx[1].at)
    offset, pager = _pager(got.query, len(sent_all), DONE_SHOWN)
    sent = [line(v, x) for v, x in sent_all[offset:offset + DONE_SHOWN]]
    refused = [line(v, x) for v, x in d.refused[:DONE_SHOWN]]
    accords = []
    for q in d.requests[:DONE_SHOWN]:
        e = entries.get(q.entry)
        label, tone = REQUEST_SAID.get(q.status, (q.status, ""))
        if q.status == rt.WAITING:
            label = f"attend {'ton' if q.owner == r.me else r.short(q.owner)}{' accord' if q.owner == r.me else ''}"
        facts = []
        if q.host:
            facts.append(("vers", q.host))
        if q.capability == PASS and q.person:
            facts.append(("à", r.name(q.person)))
        if q.by and q.status != rt.WAITING:
            facts.append(("décidé par", r.whose(q.by) if q.by != rt.EXPIRER else "le délai"))
        if q.why:
            facts.append(("pourquoi", q.why))
        title = q.app or ("Faire passer" if q.capability == PASS else "Une demande")
        accords.append({"title": title, "entry": r.entry(e) if e is not None else None, "tag": (label, tone),
                        "first": q.capability == LINK, "when": r.stamp(q.at), "facts": facts,
                        "pending": q.status == rt.WAITING, "href": r.approval_href(q.proposal)
                        if q.status == rt.WAITING else ""})
    passed = []
    for _v, x in d.passed[:DONE_SHOWN]:
        e = entries.get(x.entry)
        passed.append({"entry": r.entry(e) if e is not None else None,
                       "to": r.whose(x.detail) if x.detail else "", "when": r.stamp(x.at),
                       "facts": [("par", said_line(r.frame, x, r.her)[1])]})
    waiting = [q for q in d.requests if q.status == rt.WAITING]
    links = links_of(r.store, [v for v in r.every if not who or v.owner == who])
    tiles = [
        {"label": "Envois", "value": str(len(d.sent)), "sub": "vers les sites des entrées", "href": "#envois",
         "tone": ""},
        {"label": "Refus", "value": str(len(d.refused)), "sub": "bloqués par le serveur ou refusés par le site",
         "href": "#refus", "tone": "danger" if d.refused else ""},
        {"label": "Accords", "value": str(len(d.requests)),
         "sub": f"{len(waiting)} attend{'ent' if len(waiting) > 1 else ''}" if waiting else "rien n'attend",
         "href": "#accords", "tone": "warn" if waiting else ""},
        {"label": "Cartes passées", "value": str(len(d.passed)), "sub": "servies à la session de chacun",
         "href": "#cartes", "tone": ""},
        {"label": "Connexions des services", "value": str(len(d.services)),
         "sub": ", ".join(f"« {link.name} »" for _v, _e, link in links if link.kind != LINK_APP)[:80]
         or "aucun service", "href": f"{HOME}/apps", "tone": ""},
    ]
    counts = {"envois": len(d.sent), "refus": len(d.refused), "accords": len(d.requests),
              "cartes": len(d.passed)}
    origin = {"links": len(links), "waiting": len(waiting_requests(r.state))}
    return got.draw("handmade/coffres/fait.html", chips=chips(r, who, base), tiles=tiles, sent=sent, refused=refused,
                    accords=accords, passed=passed, counts=counts, pager=pager, period=period_said, origin=origin,
                    shown_sent=f"{offset + 1}–{offset + len(sent)} sur {len(sent_all)}, sur {period_said}"
                    if sent else "", approvals=APPROVALS, her=r.her), [], ""


# ── Apps et services ──


def apps(got: Got) -> Any:
    r = read(got.ui, health=False)
    if r.store is None:
        return None
    sort = _seg(got, SORT, EVERYTHING)
    sort = sort if sort in dict(SORTS) else EVERYTHING
    since = r.now - PERIOD_US[DEFAULT_PERIOD]
    csrf = getattr(got.forms, "csrf", "")
    back = f"{HOME}/apps" + (f"?{SORT}={sort}" if sort != EVERYTHING else "")
    waiting_use = {(q.entry, q.app): q for q in waiting_requests(r.state) if q.capability == USE}
    rows = []
    for v, e, link in links_of(r.store, r.every):
        if (sort == APPS and link.kind != LINK_APP) or (sort == SERVICES and link.kind == LINK_APP):
            continue
        used = link_use(r.store, e, link, since)
        app = link.kind == LINK_APP
        if not app:
            state = ("connecté", "ok")
        elif used.last is not None and used.last.outcome == REFUSED:
            state = ("refusé", "danger")
        elif (e.id, link.name) in waiting_use:
            q = waiting_use[(e.id, link.name)]
            state = (f"attend {'ton accord' if q.owner == r.me else r.short(q.owner)}", "warn")
        else:
            state = ("marche", "ok")
        cat = v.category(e.category)
        rows.append({"name": link.name, "app": app, "href": subject_url("app", link.name) if app else "",
                     "entry": r.entry(e), "to": r.to_whom(e.owner), "cat": cat.name if cat else "hors catégorie",
                     "level": r.level(e) if app else None, "sites": list(e.sites), "since": r.day(link.created),
                     "by": f"{r.whose(link.actor)}" if link.actor else "", "sent": used.sent, "refused": used.refused,
                     "last": r.stamp(link.used) if link.used else "", "state": state, "danger": state[1] == "danger",
                     "off": gesture(UNLINK, "lien", link.id, back, csrf,
                                    f"Retirer à « {link.name} » l'accès à « {e.name} » ? Il coupe tout de suite ; seul "
                                    f"{'toi' if e.owner == r.me else r.short(e.owner)} peu"
                                    f"{'x' if e.owner == r.me else 't'} le redonner.")})
    pending = []
    for q in waiting_requests(r.state):
        if q.capability != LINK or sort == SERVICES:
            continue
        e = r.store.entry(q.entry)
        if e is None:
            continue
        pending.append({"app": q.app, "href": subject_url("app", q.app), "entry": r.entry(e), "to": r.to_whom(e.owner),
                        "level": r.level(e), "sites": list(e.sites), "since": r.stamp(q.at),
                        "state": f"attend {'ton accord' if q.owner == r.me else r.short(q.owner)}",
                        "examine": r.approval_href(q.proposal)})
    _offset, pager = _pager({}, len(rows), max(1, len(rows)))
    _offset, pending_pager = _pager({}, len(pending), max(1, len(pending)))
    return got.draw("handmade/coffres/apps.html", rows=rows, pending=pending, pager=pager, pending_pager=pending_pager,
                    csrf=csrf), [], ""


#: ses filtres : le bouton à choix de chaque onglet ; « de qui » et la recherche sont dessinés dans la page
TABS: dict[str, Any] = {
    "coffres/tous": Tab(tous, *STYLES),
    "coffres/entrees": Tab(entrees, *STYLES, params=(Param(VIEW, "Vue", "select", VIEWS, default=ALL),)),
    "coffres/fait": Tab(fait, *STYLES, params=(Param(PERIOD, "Période", "select", PERIODS, default=DEFAULT_PERIOD),)),
    "coffres/apps": Tab(apps, *STYLES, params=(Param(SORT, "Sorte", "select", SORTS, default=EVERYTHING),)),
}

__all__ = ["TABS", "broken", "chips"]
