"""Lire son coffre (ADR 0329) : le résumé (ses catégories, ce que Mika fait de chacune et avec qui elles sont partagées,
combien d'entrées, combien à revoir), une liste (une vue, une recherche, un tri, une page), une entrée et ses onglets
(ses partages, son historique), ses cartes. Jamais une valeur : elle s'ouvre par ``values.py``.

Un coffre neuf (sans catégorie ni entrée) reçoit ses catégories de départ à sa première lecture : celles des réglages
(``wiring.seed``).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from mika.adapters.vault import imports as vault_imports
from mika.app.domains.vault.api.shapes import (
    TWIN,
    can_json,
    card_json,
    category_json,
    entry_json,
    fields_json,
    line_json,
)
from mika.app.domains.vault.reach import (
    CARD,
    access_of,
    can_edit,
    category_of,
    me_key,
    opened_entry,
    options,
    person_name,
    secure_transport,
    vault_of,
)
from mika.app.domains.vault.wiring import seed
from mika.app.me.api import Call, Denied, missing
from mika.app.me.common import millis
from mika.kernel.clock import DAY, HOUR, US
from mika.kernel.text import fold
from mika.ports.vault import (
    CHARACTERS,
    HEALTH,
    HISTORY_GROUPS,
    KIND_WORDS,
    KINDS,
    LENGTH_MAX,
    LENGTH_MIN,
    LEVELS,
    PASSPHRASE,
    SHARES,
    SOURCE_WORDS,
    WORDS_MAX,
    WORDS_MIN,
    Card,
    Category,
    Entry,
    Share,
)
from mika.vocab.ownership import OWNED

#: les vues de la liste : tout son coffre, ses favoris, une catégorie, ce qu'on lui partage, ce qu'elle partage, ce
#: qui est à revoir
VIEWS = ("tout", "favoris", "categorie", "recus", "partages", "sante")
#: les tris : par nom ; par date de changement de la valeur, la plus récente d'abord
SORTS = ("nom", "change")
#: une page de la liste, au plus ; une recherche, au plus tant de caractères
PAGE_MAX, PAGE_DEFAULT, QUERY_MAX = 200, 100, 120
#: une page de l'historique
HISTORY_MAX, HISTORY_DEFAULT = 200, 50


class Mine:
    """Ce qu'une lecture de son coffre lit une fois : ses entrées, ses catégories, ses partages et ses cartes en
    cours (ce qu'elle partage), la santé (à la demande : elle ouvre chaque valeur dans l'adaptateur)."""

    def __init__(self, call: Call) -> None:
        self.call = call
        self.store = vault_of(call)
        self.me = me_key(call)
        self.entries: list[Entry] = self.store.entries(self.me)
        self.by_id = {e.id: e for e in self.entries}
        self.categories: dict[int, Category] = {c.id: c for c in self.store.categories(self.me)}
        self.shares: list[Share] = self.store.shares(owner=self.me)
        self.cards: list[Card] = [c for c in self.store.cards() if c.entry in self.by_id]
        shared_categories = {s.category for s in self.shares if s.category}
        self.shared = ({s.entry for s in self.shares if s.entry} | {c.entry for c in self.cards}
                       | {e.id for e in self.entries if e.category and e.category in shared_categories})
        self._health: dict[int, tuple[str, ...]] | None = None

    @property
    def health(self) -> dict[int, tuple[str, ...]]:
        if self._health is None:
            self._health = self.store.health(self.me)
        return self._health

    def flags(self, e: Entry) -> list[str]:
        """Ce que « À revoir » dit d'elle : la santé, et un doublon laissé par un import."""
        return [*self.health.get(e.id, ()), *([TWIN] if e.twin else [])]

    def recipients(self, e: Entry) -> list[dict[str, Any]]:
        """À qui elle est partagée (directement, ou par sa catégorie) ou tendue par une carte en cours : une ligne par
        personne, son nom, et si ce n'est qu'une carte — l'étiquette « Partagée avec Léa, Julien (carte) »."""
        out: dict[str, dict[str, Any]] = {}
        for s in self.shares:
            if s.entry == e.id or (e.category and s.category == e.category):
                out[s.person] = {"person": s.person, "name": person_name(self.call, s.person), "card": False}
        for c in self.cards:
            if c.entry == e.id and c.person not in out:
                out[c.person] = {"person": c.person, "name": person_name(self.call, c.person), "card": True}
        return list(out.values())

    def json(self, e: Entry) -> dict[str, Any]:
        twin = self.by_id.get(e.twin) if e.twin else None
        out = entry_json(self.call, e, OWNED, category=self.categories.get(e.category),
                         health=self.flags(e), shared=e.id in self.shared, twin=twin)
        out["recipients"] = self.recipients(e) if e.id in self.shared else []
        return out


def received(call: Call) -> list[tuple[Entry, str, Card | None]]:
    """Ce qu'on lui partage (une entrée, ou par sa catégorie : à son niveau), puis ce que ses cartes en cours lui
    tendent (une entrée qu'un partage lui donne déjà n'y revient pas)."""
    store, me = vault_of(call), me_key(call)
    out: list[tuple[Entry, str, Card | None]] = [(e, access_of(store, e, me), None) for e in store.shared_with(me)]
    seen = {e.id for e, _l, _c in out}
    for card in store.cards(person=me):
        e = store.entry(card.entry) if card.entry not in seen else None
        if e is not None and e.owner != me:
            out.append((e, CARD, card))
            seen.add(e.id)
    return out


def received_json(call: Call, items: Iterable[tuple[Entry, str, Card | None]]) -> list[dict[str, Any]]:
    cache: dict[int, Category | None] = {}
    return [entry_json(call, e, level, category=category_of(call, e, cache), card=card) for e, level, card in items]


def _share_json(call: Call, s: Share, mine: Mine) -> dict[str, Any]:
    category = mine.categories.get(s.category) if s.category else None
    return {"id": s.id, "person": s.person, "name": person_name(call, s.person), "level": s.level,
            "level_label": dict(SHARES).get(s.level, s.level),
            "category": {"id": category.id, "name": category.name} if category is not None else None,
            "created": millis(s.created)}


# ── le résumé ──


async def summary(call: Call) -> dict[str, Any]:
    """Ses catégories (dans leur ordre, chacune avec son niveau pour Mika, ses entrées comptées et ses partages),
    combien dans chaque vue, ce que la santé signale, et ce que les écrans proposent (niveaux, sortes, sources)."""
    store, me = vault_of(call), me_key(call)
    opts = options(call)
    if not store.categories(me) and not store.entries(me):  # un coffre neuf : ses catégories de départ
        seed(store, opts, me)
    mine = Mine(call)
    per_category: dict[int, int] = {}
    for e in mine.entries:
        per_category[e.category] = per_category.get(e.category, 0) + 1
    category_shares: dict[int, list[dict[str, Any]]] = {}
    for s in mine.shares:
        if s.category:
            category_shares.setdefault(s.category, []).append(_share_json(call, s, mine))
    flagged = {e.id: mine.flags(e) for e in mine.entries if mine.flags(e)}
    health = {flag: sum(flag in f for f in flagged.values()) for flag in (*HEALTH, TWIN)}
    return {
        "plugged": True,
        "categories": [category_json(c, count=per_category.get(c.id, 0), shares=category_shares.get(c.id, ()))
                       for c in mine.categories.values()],
        "counts": {"all": len(mine.entries), "favorites": sum(e.favorite for e in mine.entries),
                   "uncategorized": per_category.get(0, 0), "received": len(received(call)),
                   "sharing": len(mine.shared), "review": len(flagged)},
        "health": health,
        "levels": [{"code": c, "label": w} for c, w in LEVELS],
        "share_levels": [{"code": c, "label": w} for c, w in SHARES],
        "kinds": [{"code": k, "label": KIND_WORDS[k]} for k in KINDS],
        "sources": [{"code": s, "label": SOURCE_WORDS[s]} for s in opts.sources],
        "keepass": vault_imports.pykeepass is not None,
        "generator": {"kinds": [CHARACTERS, PASSPHRASE], "length": [LENGTH_MIN, LENGTH_MAX],
                      "words": [WORDS_MIN, WORDS_MAX]},
        "hide_after_s": max(1, opts.mask_us // US), "card_hours": max(1, opts.card_us // HOUR),
        "reveals_per_h": opts.reveals_per_h,
        # ce que l'historique d'une entrée garde (en jours) ; et si ce transport peut porter une valeur : en http hors
        # du réseau local, révéler, copier, un code, créer ou modifier une valeur et importer répondent 403
        # ``insecure_transport`` — l'écran le dit avant
        "history_days": max(1, opts.history_us // DAY), "secure": secure_transport(call.request),
    }


# ── une liste ──


def _matches(e: Entry, words: str) -> bool:
    return words in fold(" ".join((e.name, e.key, e.login, *e.sites)))


async def entries(call: Call) -> dict[str, Any]:
    """Une vue de son coffre (``vue`` : ``VIEWS`` ; ``categorie`` : son numéro, 0 hors catégorie), filtrée par ``q``
    (le nom, la clé, l'identifiant, un site, sans casse ni accents), triée (``tri`` : ``SORTS``), par pages
    (``offset``, ``limit``). Chaque entrée sans aucune valeur ; « À revoir » d'abord la plus grave."""
    view = call.arg("vue", "tout", limit=12) or "tout"
    if view not in VIEWS:
        raise Denied(400, "« vue » : " + ", ".join(VIEWS) + ".", {"vue": "une vue connue"})
    order = call.arg("tri", "nom", limit=10) or "nom"
    if order not in SORTS:
        raise Denied(400, "« tri » : nom ou change.", {"tri": "nom ou change"})
    words = fold(call.arg("q", limit=QUERY_MAX).strip())
    offset = call.number("offset", 0, low=0)
    limit = call.number("limit", PAGE_DEFAULT, low=1, high=PAGE_MAX)
    if view == "recus":
        found = [(e, level, card) for e, level, card in received(call) if not words or _matches(e, words)]
        found.sort(key=lambda x: (fold(x[0].name), x[0].id) if order == "nom" else (-x[0].changed, x[0].id))
        page = found[offset:offset + limit]
        items = received_json(call, page)
        total = len(found)
    else:
        mine = Mine(call)
        chosen = mine.entries
        if view == "favoris":
            chosen = [e for e in chosen if e.favorite]
        elif view == "categorie":
            raw = call.arg("categorie", "0", limit=20)
            category = int(raw) if raw.isdigit() else -1
            if category < 0 or (category and category not in mine.categories):
                raise missing()
            chosen = [e for e in chosen if e.category == category]
        elif view == "partages":
            chosen = [e for e in chosen if e.id in mine.shared]
        elif view == "sante":
            chosen = [e for e in chosen if mine.flags(e)]
        chosen = [e for e in chosen if not words or _matches(e, words)]
        if view == "sante":
            rank = {flag: i for i, flag in enumerate((*HEALTH, TWIN))}
            chosen.sort(key=lambda e: (rank[mine.flags(e)[0]], fold(e.name), e.id))
        elif order == "change":
            chosen.sort(key=lambda e: (-e.changed, e.id))
        page_rows = chosen[offset:offset + limit]
        items = [mine.json(e) for e in page_rows]
        total = len(chosen)
    return {"view": view, "items": items, "total": total, "offset": offset, "limit": limit,
            "more": offset + len(items) < total}


# ── une entrée ──


def _entry_id(call: Call) -> Any:
    return call.request.path_params["entry"]


def received_shares(call: Call, e: Entry) -> list[dict[str, Any]]:
    """Ce qui lui donne une entrée d'un autre : le partage de l'entrée, celui de sa catégorie — chacun se quitte."""
    store, me = vault_of(call), me_key(call)
    found = [*store.shares(person=me, entry=e.id), *(store.shares(person=me, category=e.category)
                                                      if e.category else [])]
    cache: dict[int, Category | None] = {}
    out = []
    for s in found:
        category = category_of(call, e, cache) if s.category else None
        out.append({"id": s.id, "level": s.level, "level_label": dict(SHARES).get(s.level, s.level),
                    "category": {"id": category.id, "name": category.name} if category is not None else None})
    return out


async def entry(call: Call) -> dict[str, Any]:
    """Une entrée, sans aucune valeur : ce qu'elle est, ses champs en plus (la valeur des seuls champs non scellés),
    ses versions (à qui peut la changer), ce qu'elle peut en faire, et les compteurs de ses onglets."""
    e, level = opened_entry(call, _entry_id(call))
    store = vault_of(call)
    if level == OWNED:
        mine = Mine(call)
        out = mine.json(e)
        reused = next((group for group in store.reused(mine.me) if e.id in group), ())
        out["reused_with"] = [{"id": i, "name": mine.by_id[i].name} for i in reused if i != e.id and i in mine.by_id]
        shares = [s for s in mine.shares if s.entry == e.id or (e.category and s.category == e.category)]
        count = len(shares) + sum(c.entry == e.id for c in mine.cards) + len(store.links(e.id))
        history = store.history_count(e.id)
        given: list[dict[str, Any]] = []
    else:
        cache: dict[int, Category | None] = {}
        out = entry_json(call, e, level, category=category_of(call, e, cache))
        out["reused_with"] = []
        given = received_shares(call, e)
        count = len(given)
        history = store.history_count(e.id, who=me_key(call))
    out["fields"] = fields_json(e)
    out["versions_list"] = [{"id": v.id, "number": v.number, "set_at": millis(v.set_at),
                             "replaced_at": millis(v.replaced_at)} for v in store.versions(e.id)] \
        if can_edit(level) else []
    out["can"] = can_json(e, level, received=bool(given))
    out["counts"] = {"shares": count, "history": history}
    return out


async def entry_shares(call: Call) -> dict[str, Any]:
    """L'onglet Partages. La sienne : à qui elle est partagée (directement, ou par sa catégorie), ses cartes en cours,
    les apps et les services qui s'en servent. Une entrée qu'on lui partage : son propriétaire, son niveau, et ce qui
    la lui donne (qu'elle peut quitter)."""
    e, level = opened_entry(call, _entry_id(call))
    store = vault_of(call)
    if level != OWNED:
        return {"mine": False, "owner": {"person": e.owner, "name": person_name(call, e.owner)}, "level": level,
                "level_label": dict(SHARES).get(level, level), "received": received_shares(call, e),
                "shares": [], "cards": [], "links": []}
    mine = Mine(call)
    shares = [_share_json(call, s, mine) for s in mine.shares
              if s.entry == e.id or (e.category and s.category == e.category)]
    return {"mine": True, "owner": None, "level": OWNED, "level_label": "", "received": [], "shares": shares,
            "cards": [card_json(call, c, mine.by_id) for c in mine.cards if c.entry == e.id],
            "links": [{"id": x.id, "kind": x.kind, "name": x.name, "created": millis(x.created), "uses": x.uses,
                       "used": millis(x.used)}
                      for x in store.links(e.id)]}


async def history(call: Call) -> dict[str, Any]:
    """L'historique d'une entrée, le plus récent d'abord (``filtre`` : vide, ``elle``, ``personnes``,
    ``changements``), par pages. Une entrée qu'on lui partage : ses seuls gestes à elle."""
    e, level = opened_entry(call, _entry_id(call))
    group = call.arg("filtre", limit=12)
    if group and group not in HISTORY_GROUPS:
        raise Denied(400, "« filtre » : elle, personnes ou changements (vide : tout).", {"filtre": "un filtre connu"})
    who = None if level == OWNED else me_key(call)
    offset = call.number("offset", 0, low=0)
    limit = call.number("limit", HISTORY_DEFAULT, low=1, high=HISTORY_MAX)
    store = vault_of(call)
    lines = store.history(e.id, group=group, who=who, limit=limit, offset=offset)
    total = store.history_count(e.id, group=group, who=who)
    return {"items": [line_json(call, x) for x in lines], "total": total, "offset": offset, "limit": limit,
            "more": offset + len(lines) < total}


# ── ses cartes ──


async def cards(call: Call) -> dict[str, Any]:
    """Les cartes en cours : celles qu'elle a données sur ses entrées (``given``), celles qu'on lui tend
    (``received``, chacune avec ce qu'elle ouvre)."""
    store, me = vault_of(call), me_key(call)
    mine = {e.id: e for e in store.entries(me)}
    given = [card_json(call, c, mine) for c in store.cards() if c.entry in mine]
    got = []
    cache: dict[int, Category | None] = {}
    for c in store.cards(person=me):
        e = store.entry(c.entry)
        if e is not None and e.owner != me:
            got.append(entry_json(call, e, CARD, category=category_of(call, e, cache), card=c))
    return {"given": given, "received": got}


__all__ = ["HISTORY_MAX", "Mine", "PAGE_MAX", "SORTS", "VIEWS", "cards", "entries", "entry", "entry_shares", "history",
           "received", "received_json", "summary"]
