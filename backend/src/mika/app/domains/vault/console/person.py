"""L'onglet « Coffre » de la fiche d'une personne (ADR 0329, lot D ; la maquette :
``output/maquette-coffre-console/personne-lea-coffre.html``), après Agendas : à gauche son coffre par catégorie (combien
d'entrées, ce que Mika peut faire de chacune, ce qui est à revoir) et les apps et services qui se servent de ses
entrées — « Retirer » (``vault.retirer_app``) ; à droite ce que Mika en fait pour elle sur 30 jours (les accords, les
envois, les cartes passées) et ses partages, dans les deux sens — « Retirer » (``vault.retirer_partage``). Le donner
reste au propriétaire. Jamais une valeur, ni un identifiant.

Sa part de la fiche (``PERSON_PART``, ADR 0310) : cet onglet, et son compte (ses entrées).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from markupsafe import Markup

from mika.app.domains.domain import PersonPart
from mika.app.domains.vault.console.reads import HOME, UNLINK, UNSHARE, gesture, read
from mika.app.handmade import Look
from mika.app.handmade.person.common import Who
from mika.contracts import runtime as rt
from mika.contracts.vault import LINK, PASS
from mika.inspector import render
from mika.inspector.pages.subjects import subject_url
from mika.inspector.ui import UI, env
from mika.kernel.inspect import Pager
from mika.plugins.vault.inspect import (
    DEFAULT_PERIOD,
    PERIOD_US,
    REQUEST_SAID,
    SHARE_SAID,
    WHOSE,
    is_her,
    link_use,
    requests_of,
    said_line,
    store_of,
    vault_of,
)
from mika.ports.vault import LINK_APP, LOGIN, PASSED, REFUSED, SENT, person_key


def coffre(ui: UI, key: str, blocks: Sequence[Any], query: Mapping[str, str],
           forms: Mapping[str, Any] | None = None) -> Markup | None:
    """L'onglet dessiné : son coffre, ses apps, ce que Mika en fait pour elle, ses partages."""
    r = read(ui)
    if r.store is None:
        return None
    person = person_key(ui.names.person_of(key) or key)
    v = r.vault(person)
    csrf = getattr(forms, "csrf", "")
    back = subject_url("person", person, "coffre")
    since = r.now - PERIOD_US[DEFAULT_PERIOD]
    name = r.short(person)
    cats = []
    if v is not None:
        for c in v.categories:
            inside = v.in_category(c.id)
            cats.append({"cat": r.cat(c), "count": len(inside), "level": r.level_of(c.level),
                         "review": sum(1 for e in inside if v.health.get(e.id)),
                         "own": sum(1 for e in inside if e.level is not None), "href": r.rights_href(c=c)})
        loose = v.in_category(0)
        if loose:
            cats.append({"cat": r.cat(None), "count": len(loose), "level": r.level_of("invisible"),
                         "review": sum(1 for e in loose if v.health.get(e.id)),
                         "own": sum(1 for e in loose if e.level is not None), "href": ""})
    facts = {"logins": sum(1 for e in v.entries if e.kind == LOGIN) if v else 0,
             "totp": sum(1 for e in v.entries if e.has_totp) if v else 0,
             "own": sum(1 for e in v.entries if e.level is not None) if v else 0,
             "review": len(v.review) if v else 0, "total": len(v.entries) if v else 0}
    apps = []
    if v is not None:
        for e in v.entries:
            for link in r.store.links(e.id):
                used = link_use(r.store, e, link, since)
                apps.append({"name": link.name, "app": link.kind == LINK_APP, "entry": r.entry(e),
                             "level": r.level(e) if link.kind == LINK_APP else None, "since": r.day(link.created),
                             "sites": list(e.sites), "sent": used.sent, "refused": used.refused,
                             "off": gesture(UNLINK, "lien", link.id, back, csrf,
                                            f"Retirer à « {link.name} » l'accès à « {e.name} » ? Il coupe tout de "
                                            f"suite ; seule {name} peut le redonner.")})
    done = []
    for q in requests_of(r.state):
        if q.owner != person and q.person != person:
            continue
        if q.status != rt.WAITING and q.at < since:
            continue
        e = r.store.entry(q.entry)
        label, tone = REQUEST_SAID.get(q.status, (q.status, ""))
        if q.status == rt.WAITING:
            label = f"attend {'ton' if q.owner == r.me else 'son'} accord"
        title = q.app if q.capability != PASS else "Faire passer"
        facts_q = ([("vers", q.host)] if q.host else []) + ([("à", r.name(q.person))] if q.capability == PASS else [])
        if q.capability == LINK:
            facts_q.append(("première fois", "une app demande l'entrée"))
        done.append({"at": q.at, "title": title, "entry": r.entry(e) if e is not None else None,
                     "tag": (label, tone), "when": r.stamp(q.at), "facts": facts_q,
                     "href": r.approval_href(q.proposal) if q.status == rt.WAITING else "",
                     "pending": q.status == rt.WAITING})
    owned = {e.id for e in v.entries} if v is not None else set()
    received = {e.id for e in r.store.shared_with(person)}
    for e_id in owned | received:
        for x in r.store.history(e_id, limit=200):
            if x.at < since or not is_her(x.who):
                continue
            if x.action == PASSED and (x.detail == person or e_id in owned):
                e = r.store.entry(e_id)
                done.append({"at": x.at, "title": "", "entry": r.entry(e) if e is not None else None,
                             "to": r.short(x.detail) if x.detail else "", "tag": ("passée", "ok"),
                             "when": r.stamp(x.at), "facts": [("par", said_line(r.frame, x, r.her)[1])],
                             "href": "", "pending": False})
            elif x.action == SENT and e_id in owned:
                e = r.store.entry(e_id)
                done.append({"at": x.at, "title": x.via.removeprefix("app:") if x.via.startswith("app:")
                             else x.who.removeprefix("mcp:"), "entry": r.entry(e) if e is not None else None,
                             "tag": ("refusé", "danger") if x.outcome == REFUSED else ("envoyé", "ok"),
                             "when": r.stamp(x.at), "facts": [("vers", x.host)] if x.host else [], "href": "",
                             "pending": False})
    done.sort(key=lambda d: -d["at"])
    shares = []
    if v is not None:
        for x in r.store.shares(owner=person):
            e = r.store.entry(x.entry) if x.entry else None
            c = v.category(x.category) if x.category else None
            shares.append(_share_row(r, x, "elle partage", e, c, r.whose(x.person), back, csrf))
    for x in r.store.shares(person=person):
        other = r.vault(x.owner)
        e = r.store.entry(x.entry) if x.entry else None
        c = other.category(x.category) if other is not None and x.category else None
        shares.append(_share_row(r, x, "on lui partage", e, c, r.of_whom(x.owner), back, csrf,
                                 count=len(other.in_category(c.id)) if other is not None and c is not None else 0))
    return Markup(env.get_template("handmade/person/tabs/coffre.html").render(
        cats=cats, facts=facts, apps=apps, cats_pager=_one(len(cats)), shares_pager=_one(len(shares)), done=done[:8], done_total=len(done), shares=shares, name=name,
        has=v is not None, rights=f"{HOME.rsplit('/', 1)[0]}/reglages/droits#d-coffres",
        entries=f"{HOME}/entrees?{WHOSE}={person}", everyone=f"{HOME}/fait", her=r.her))


def _share_row(r: Any, x: Any, direction: str, e: Any, c: Any, with_whom: str, back: str, csrf: str,
               count: int = 0) -> dict[str, Any]:
    what = {"name": e.name, "href": r.entry_href(e), "sub": "une entrée"} if e is not None else \
        {"name": c.name if c is not None else "—", "href": "",
         "sub": f"catégorie entière · {count} entrée{'s' if count > 1 else ''}" if count else "catégorie entière"}
    return {"dir": direction, "what": what, "with": with_whom, "level": SHARE_SAID.get(x.level, x.level),
            "since": r.day(x.created),
            "off": gesture(UNSHARE, "partage", x.id, back, csrf,
                           f"Retirer à {r.name(x.person)} « {what['name']} » ? Elle disparaît de son espace ; seul son "
                           "propriétaire peut la lui redonner.")}


def _one(rows: int) -> Any:
    return render.pager_ctx(Pager(size=max(1, rows), total=max(1, rows)), {})


def count(look: Look, who: Who) -> int:
    """Le compte de son onglet : ses entrées."""
    store = store_of(look.ui.kernel.ports)
    v = vault_of(store, person_key(who.person), health=False) if store is not None else None
    return len(v.entries) if v is not None else 0


#: sa part de la fiche d'une personne (ADR 0310)
PERSON_PART = PersonPart(tabs={"coffre": coffre}, counts={"coffre": count}, styles=("handmade/coffres.css",))

__all__ = ["PERSON_PART", "coffre", "count"]
