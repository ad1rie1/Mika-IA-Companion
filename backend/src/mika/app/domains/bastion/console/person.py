"""L'onglet « Serveurs » de la fiche d'une personne (ADR 0334, lot C2 ; la maquette :
``output/maquette-bastion-console/personne-lea-serveurs.html``) : à gauche ses machines (ce que Mika peut y faire, avec
qui elles sont partagées, ses sessions sur 30 jours) et celles qu'on lui partage — « Retirer »
(``bastion.retirer_partage``) ; à droite ce que Mika fait pour elle sur une machine (ses demandes, 30 jours) et ses
dernières sessions — « Fermer la session » sur une ouverte (``bastion.fermer_session``). Le donner reste au propriétaire.
Un compte se dit par son identifiant et le nom de son entrée du coffre, jamais une valeur.

Sa part de la fiche (``PERSON_PART``, ADR 0310) : cet onglet, et son compte (ses machines et celles qu'on lui partage).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

from markupsafe import Markup

from mika.app.domains.bastion.console.reads import CLOSE, HOME, SUBJECT, UNSHARE, gesture, read
from mika.app.domains.bastion.console.tabs import origin_of
from mika.app.domains.domain import PersonPart
from mika.app.handmade import Look
from mika.app.handmade.person.common import Who
from mika.app.handmade.rights import one_page
from mika.contracts import runtime as rt
from mika.contracts.bastion import BY_RELAY, OP_PROCEDURE, OP_READ, OP_WRITE, PROPOSE, decider_key
from mika.inspector.pages.subjects import subject_url
from mika.inspector.ui import UI, env
from mika.plugins.bastion.inspect import PERIOD_US, READ_MAX, WHOSE, store_of
from mika.plugins.bastion.measures import what_said
from mika.ports.bastion import HER, SHARES, person_key

SHARE_SAID = dict(SHARES)
#: ce qu'une demande est devenue, en mots (son étiquette, sa couleur)
REQUEST_SAID = {rt.WAITING: ("attend", "warn"), rt.APPROVED: ("faite", "ok"), rt.REFUSED: ("refusée", "danger"),
                rt.EXPIRED: ("expirée", ""), rt.ANSWERED: ("faite", "ok"), rt.FAILED: ("ratée", "danger")}
OP_SAID = {OP_READ: "lire", OP_WRITE: "écrire", OP_PROCEDURE: "la procédure"}
#: ses dernières sessions, à droite
FEED = 3
#: ce que Mika fait pour elle, au plus
DONE_MAX = 8


def serveurs(ui: UI, key: str, blocks: Sequence[Any], query: Mapping[str, str],
             forms: Mapping[str, Any] | None = None) -> Markup | None:
    """L'onglet dessiné : ses machines, celles qu'on lui partage, ce que Mika fait pour elle, ses sessions."""
    r = read(ui)
    if r.store is None:
        return None
    person = person_key(ui.names.person_of(key) or key)
    csrf = getattr(forms, "csrf", "")
    back = subject_url("person", person, "serveurs")
    since = r.now - PERIOD_US["30j"]
    name = r.short(person)
    every = r.store.sessions(limit=READ_MAX)
    own = []
    for m in r.store.machines(owner=person):
        shared = [{"who": r.who(x.person), "level": SHARE_SAID.get(x.level, x.level)}
                  for x in r.store.shares(machine=m.id)]
        own.append({"m": r.machine(m), "level": r.level(m), "shared": shared,
                    "recent": sum(1 for s in every if s.machine == m.id and s.started >= since)})
    received = []
    for x in r.store.shares(person=person):
        m = r.store.machine(x.machine)
        if m is None:
            continue
        received.append({"m": r.machine(m), "owner": r.who(x.owner), "level": SHARE_SAID.get(x.level, x.level),
                         "since": r.day(x.created),
                         "off": gesture(UNSHARE, "partage", x.id, back, csrf,
                                        f"Retirer à {name} son accès à « {m.name} » ? Elle ne pourra plus s'y "
                                        "connecter ; seul son propriétaire peut le lui redonner.")})
    done = []
    if r.state is not None:
        for q in r.state.requests.values():
            if q.owner != person and q.person != person:
                continue
            if q.status != rt.WAITING and q.at < since:
                continue
            m = r.store.machine(q.machine)
            try:
                args = json.loads(q.args_json or "{}")
            except ValueError:
                args = {}
            label, tone = REQUEST_SAID.get(q.status, (q.status, ""))
            if q.status == rt.WAITING:  # qui décide : le propriétaire, ou la personne du shell où elle tape (0343)
                decider = decider_key(args) or q.owner
                label = "attend " + ("ton accord" if decider == r.me else "son accord" if decider == person
                                     else f"l'accord de {r.short(decider)}")
            what = (what_said(args) if q.capability in BY_RELAY else f"proposer « {args.get('name') or 'une procédure'} »" if q.capability == PROPOSE
                    else f"{OP_SAID[q.op]} {args.get('path') or ''}".strip() if q.op in (OP_READ, OP_WRITE)
                    else str(args.get("command") or OP_SAID.get(q.op, q.op)))
            facts = []
            if q.person and q.person != q.owner:
                facts.append(("pour", r.whose(q.person)))
            if q.session:
                facts.append(("session", f"n° {q.session}"))
            if q.exit_status is not None:
                facts.append(("code", str(q.exit_status)))
            done.append({"at": q.at, "what": what, "code": q.capability not in (PROPOSE, *BY_RELAY) and q.op not in (OP_READ, OP_WRITE),
                         "machine": r.machine(m) if m is not None else None, "tag": (label, tone),
                         "when": r.stamp(q.at), "facts": facts, "pending": q.status == rt.WAITING,
                         "href": r.approval_href(q.proposal) if q.status == rt.WAITING else "",
                         "session": subject_url("session", str(q.session)) if q.session else ""})
    done.sort(key=lambda d: -d["at"])
    mine = [s for s in every if s.started >= since and (s.who == person or (s.who == HER and s.person == person))]
    names = r.names()
    feed = []
    for s in mine[:FEED]:
        origin, sub = origin_of(r, s)
        commands = len(r.store.commands(session=s.id, limit=READ_MAX))
        feed.append({"href": r.session_href(s), "key": r.machine(r.store.machine(s.machine))["key"]
                     if r.store.machine(s.machine) is not None else names.get(s.machine, "?"),
                     "origin": origin + (f" · {sub}" if sub else ""), "open": not s.ended, "reason": s.reason,
                     "her": s.who == HER, "when": r.stamp(s.started), "account": r.account(s),
                     "duration": ("en cours · " if not s.ended else "") + r.duration(s),
                     "done": f"{commands} commande{'s' if commands > 1 else ''}" if commands else "rien",
                     "close": gesture(CLOSE, SUBJECT, s.id, back, csrf,
                                      f"Fermer la session de {name} ? Sa connexion se ferme tout de suite ; son terminal "
                                      "le dit (« fermée par un opérateur »).", "Fermer la session")
                     if not s.ended and s.who != HER else None})
    return Markup(env.get_template("handmade/person/tabs/serveurs.html").render(
        own=own, received=received, own_pager=one_page(len(own)), received_pager=one_page(len(received)), done=done[:DONE_MAX], done_total=len(done), feed=feed, feed_total=len(mine),
        name=name, her=r.her, sessions=f"{HOME}/sessions?{WHOSE}={person}",
        machines=f"{HOME}/machines?{WHOSE}={person}"))


def count(look: Look, who: Who) -> int:
    """Le compte de son onglet : ses machines, et celles qu'on lui partage."""
    store = store_of(look.ui.kernel.ports)
    if store is None:
        return 0
    person = person_key(who.person)
    return len(store.machines(owner=person)) + len(store.shares(person=person))


#: sa part de la fiche d'une personne (ADR 0310)
PERSON_PART = PersonPart(tabs={"serveurs": serveurs}, counts={"serveurs": count}, styles=("handmade/serveurs.css",))

__all__ = ["PERSON_PART", "count", "serveurs"]
