"""La fiche d'une machine, dessinée (ADR 0331–0334, lot C2 ; la maquette : ``output/maquette-bastion-console/
machine-*.html``) : la vue d'un objet — son carré et son nom, son état en étiquettes (ce que Mika peut y faire, ce qui
y est ouvert), ses faits sur une ligne (à qui, sa clé pour le code, son adresse, sa route, sa date) — et ses onglets :

- **Aperçu** : la bande de chiffres, à quoi elle sert, ce que Mika peut y faire, ses dernières sessions ;
- **Sessions** (``historique``) : chacune, paginée (sa fiche rejoue son écran) ;
- **Procédures** : validées ou à valider, leurs commandes ; « Retirer la validation » (``bastion.retirer_validation``) ;
- **Accès et droits** : son tableau (lu ; il se règle dans Réglages › Droits), ses comptes (leur identifiant, le nom de
  leur entrée du coffre — jamais une valeur), ses routes, ses partages (« Retirer », ``bastion.retirer_partage``), ses
  commandes sensibles (la liste de départ du serveur, ce que son propriétaire y ajoute ou en retire) ;
- **Clé d'hôte** : sa clé, son historique, ce que fait un changement.

En haut à droite : « Régler ses droits » ; sous « ⋯ », ce qu'un opérateur retire (``plugins/bastion/inspect.py`` :
rendre invisible pour Mika, fermer ses sessions ouvertes, remettre la clé d'hôte à confirmer). Aucun ne donne d'accès.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from markupsafe import Markup

from mika.app.domains.bastion.console.reads import (
    CLOSE_LOCAL,
    OPEN_LOCAL,
    UNSHARE,
    WITHDRAW,
    Read,
    gesture,
    read,
)
from mika.app.domains.bastion.console.tabs import pages, session_row
from mika.app.domains.bastion.hands import operator
from mika.app.handmade.subjects.parts import STYLES as FICHE_STYLES
from mika.contracts.bastion import LOCAL_CLOSED, LOCAL_EVERYONE, kept_of, start_of
from mika.inspector import render
from mika.inspector.pages.subjects import subject_url
from mika.inspector.ui import UI, Overview, env
from mika.kernel.inspect import Pager
from mika.plugins.bastion import params_of
from mika.plugins.bastion.inspect import (
    FLOORS,
    KIND,
    LEVEL_MEANS,
    PERIOD_US,
    READ_MAX,
    current_key,
    machine_of,
    rule_words,
    waiting_requests,
)
from mika.plugins.bastion.rights import table_of
from mika.ports.bastion import (
    CHANGED,
    CONFIRMED,
    HER,
    HOST_KEY_WORDS,
    PENDING,
    PROPOSED,
    SHARES,
    VALIDATED,
    Machine,
    Procedure,
)
from mika.ports.vault import SSH_KEY
from mika.vocab.access import KEEPS
from mika.vocab.rights import rights_of

TABS = ("historique", "procedures", "acces", "cle")
STYLES = (*FICHE_STYLES, "handmade/person.css", "handmade/serveurs.css", "handmade/droits.css")
SHARE_SAID = dict(SHARES)
#: ce qu'elle garde d'une machine, en mots (« Personnel — un souvenir », « Rien ») : ``contracts/bastion.py::kept_of``
KEEP_SAID = {k: said[:1].upper() + said[1:] for k, said in KEEPS}
#: ses dernières sessions, sur l'aperçu
FEED = 3


def _draw(template: str, **context: Any) -> Markup:
    return Markup(env.get_template(f"handmade/fiches/{template}").render(**context))


def _one(rows: int) -> Any:
    return render.pager_ctx(Pager(size=max(1, rows), total=max(1, rows)), {})


class MachineFiche(Overview):
    """La fiche d'une machine : son en-tête, son aperçu et ses quatre onglets, dessinés."""

    slug = "apercu"
    title = "Aperçu"
    styles = STYLES
    tabs = TABS

    @staticmethod
    def _of(ui: UI, key: str) -> tuple[Read, Machine] | None:
        r = read(ui)
        m = machine_of(r.store, key) if r.store is not None else None
        return (r, m) if m is not None else None

    def head(self, ui: UI, key: str) -> Markup | None:
        got = self._of(ui, key)
        if got is None:
            return None
        r, m = got
        opened = len(r.store.sessions(machine=m.id, opened=True, limit=READ_MAX))
        k = current_key(r.store.host_keys(m.id))
        tags = []
        if opened:
            tags.append((f"{opened} session{'s' if opened > 1 else ''} ouverte{'s' if opened > 1 else ''}", "ok"))
        if k is not None and k.state in (PENDING, CHANGED):
            tags.append(("clé d'hôte à confirmer", "warn"))
        if r.store.shares(machine=m.id):
            tags.append(("partagée", "info"))
        if m.local_open:
            tags.append(("réseau local ouvert", "info"))
        tags += [(t, "") for t in m.tags]
        mach = r.machine(m)
        facts = [("à", r.whose(m.owner), subject_url("person", m.owner, "serveurs")), ("clé pour le code", m.key, ""),
                 ("adresse", mach["host"] + (" · adresse locale" if mach["local"] else ""), ""),
                 ("route", ", ".join(r.route(x) for x in m.routes), ""), ("déclarée le", r.day(m.created), "")]
        return _draw("machine_tete.html", m=mach, level=r.level(m), tags=tags, facts=facts)

    def counts(self, ui: UI, key: str) -> Mapping[str, int]:
        got = self._of(ui, key)
        if got is None:
            return {}
        r, m = got
        return {"historique": len(r.store.sessions(machine=m.id, limit=READ_MAX)),
                "procedures": len(r.store.procedures(m.id)),
                "acces": len(table_of(rights_of(r.frame.env), m).lines) + 1}

    def links(self, ui: UI, key: str) -> list[tuple[str, str]]:
        got = self._of(ui, key)
        if got is None:
            return []
        r, m = got
        return [("Régler ses droits" if m.owner == r.me else "Ses droits", r.rights_href(m))]

    # ── Aperçu ──
    def render(self, ui: UI, key: str) -> Markup | None:
        got = self._of(ui, key)
        if got is None:
            return None
        r, m = got
        since = r.now - PERIOD_US["30j"]
        recent = [s for s in r.store.sessions(machine=m.id, limit=READ_MAX) if s.started >= since]
        opened = r.store.sessions(machine=m.id, opened=True, limit=READ_MAX)
        hers = [c for c in r.store.commands(machine=m.id, who=HER, limit=READ_MAX) if c.at >= since]
        waiting = waiting_requests(r.state, m.id)
        tiles = [
            {"label": "Sessions ouvertes", "value": str(len(opened)),
             "sub": ", ".join(f"{r.whose(s.who)} depuis {r.hm(s.started)}" for s in opened[:2]) or "aucune",
             "href": subject_url(KIND, key, "historique"), "tone": ""},
            {"label": "Attendent un accord", "value": str(len(waiting)),
             "sub": f"de {r.whose(m.owner)}" if waiting else "rien n'attend",
             "href": r.approval_href(waiting[0].proposal) if waiting else "", "tone": "warn" if waiting else ""},
            {"label": "Sessions, 30 j", "value": str(len(recent)),
             "sub": ", ".join(sorted({r.whose(s.who) for s in recent})) or "aucune",
             "href": subject_url(KIND, key, "historique"), "tone": ""},
            {"label": f"Commandes de {r.her}, 30 j", "value": str(len(hers)),
             "sub": f"{sum(1 for c in hers if c.exit_status not in (None, 0))} en échec" if hers else "aucune",
             "href": "", "tone": ""},
        ]
        names = r.names()
        feed = [session_row(r, s, names) for s in r.store.sessions(machine=m.id, limit=FEED)]
        level = r.level(m)
        return _draw("machine_apercu.html", m=r.machine(m), tiles=tiles, level=level,
                     means=LEVEL_MEANS.get(m.level, ""), feed=feed, her=r.her,
                     owner="toi" if m.owner == r.me else r.short(m.owner),
                     access=subject_url(KIND, key, "acces"), all_sessions=subject_url(KIND, key, "historique"))

    def render_tab(self, ui: UI, key: str, tab: str, blocks: Sequence[Any], query: Mapping[str, str],
                   forms: Mapping[str, Any] | None = None) -> Any:
        got = self._of(ui, key)
        if got is None or tab not in TABS:
            return None
        r, m = got
        csrf = getattr(forms, "csrf", "")
        back = subject_url(KIND, key, tab)
        if tab == "historique":
            found = r.store.sessions(machine=m.id, limit=READ_MAX)
            offset, pager = pages(query, len(found))
            names = r.names()
            rows = [session_row(r, s, names) for s in found[offset:offset + 25]]
            return _draw("machine_sessions.html", rows=rows, pager=pager, total=len(found), her=r.her)
        if tab == "procedures":
            return self._procedures(r, m, back, csrf)
        if tab == "acces":
            return self._access(r, m, back, csrf)
        return self._key(r, m)

    @staticmethod
    def _procedures(r: Read, m: Machine, back: str, csrf: str) -> Markup:
        waiting = {q.procedure: q for q in waiting_requests(r.state, m.id) if q.procedure}
        items = []
        for p in r.store.procedures(m.id):
            account = r.store.account(p.account) if p.account else None
            tags = [("validée", "ok") if p.state == VALIDATED else ("à valider", "warn")]
            if p.proposed_by == HER:
                tags.append((f"proposée par {r.her}", "info"))
            if p.daily_at is not None and p.state == VALIDATED:
                tags.append((f"chaque jour à {p.daily_at // 60:02d}:{p.daily_at % 60:02d}", ""))
            facts = [("compte", account.user if account is not None else "le premier qui n'est pas réservé")]
            if p.validated_by:
                facts.append(("validée par", f"{r.whose(p.validated_by)}, {r.day(p.validated_at)}"))
            if p.why:
                facts.append(("pourquoi", p.why))
            q = waiting.get(p.id)
            items.append({"name": p.name, "tags": tags, "when": r.stamp(p.updated), "facts": facts,
                          "steps": list(p.steps), "examine": r.approval_href(q.proposal) if q is not None else "",
                          "withdraw": _withdraw(p, back, csrf) if p.state == VALIDATED else None,
                          "proposed": p.state == PROPOSED})
        return _draw("machine_procedures.html", items=items, owner=r.whose(m.owner), mine=m.owner == r.me, her=r.her)

    @staticmethod
    def _access(r: Read, m: Machine, back: str, csrf: str) -> Markup:
        table = table_of(rights_of(r.frame.env), m)
        rows = [{"n": i, "words": rule_words(r.frame, line), "level": r.level_of(line.level),
                 "keep": KEEP_SAID[kept_of(line.level)]} for i, line in enumerate(table.lines, start=1)]
        vault = r.ui.kernel.ports.get("vault")
        accounts = []
        every = r.store.sessions(machine=m.id, limit=READ_MAX)
        for a in r.store.accounts(m.id):
            entry = vault.entry(a.entry) if a.entry and vault is not None else None
            users = sum(1 for s in every if s.account == a.id)
            accounts.append({"user": a.user, "entry": entry.name if entry is not None else "",
                             "kind": "clé SSH" if entry is not None and entry.kind == SSH_KEY else "mot de passe"
                             if entry is not None else "aucune entrée", "people_only": a.people_only,
                             "note": a.note, "used": r.stamp(a.used) if a.used else "jamais", "sessions": users})
        shares = [{"who": r.who(x.person), "level": SHARE_SAID.get(x.level, x.level),
                   "account": (r.store.account(x.account).user if x.account and r.store.account(x.account) else ""),
                   "since": r.day(x.created),
                   "off": gesture(UNSHARE, "partage", x.id, back, csrf,
                                  f"Retirer à {r.short(x.person)} son accès à « {m.name} » ? Seul son propriétaire "
                                  "peut le lui redonner.")}
                  for x in r.store.shares(machine=m.id)]
        rules = r.store.sensitive_rules(m.id)
        removed = {x.pattern: x for x in rules if x.removed}
        start = start_of(params_of(r.frame).start)
        sens = [{"text": label, "why": why, "removed": key in removed,
                 "reason": removed[key].why if key in removed else ""} for key, label, why in start.entries()]
        sens += [{"text": x.pattern, "why": "", "added": True, "reason": x.why, "by": r.whose(x.actor)}
                 for x in rules if not x.removed]
        local, mode, by_operator = None, params_of(r.frame).local, operator(r.frame, m.owner)
        if m.local_open:
            local = gesture(CLOSE_LOCAL, "machine", m.id, back, csrf, "Refermer le réseau local pour cette machine ?",
                            "Fermer le réseau local")
        elif r.machine(m)["local"] and mode != LOCAL_CLOSED and not by_operator:
            local = gesture(OPEN_LOCAL, "machine", m.id, back, csrf, "Laisser cette machine joindre son adresse locale "
                            "par la route serveur, pour son propriétaire ?", "Ouvrir le réseau local")
        local_said = ("fermé à tous (Paramètres › Réseau local)" if mode == LOCAL_CLOSED else
                      "permis : la machine est à un opérateur" if by_operator else
                      "ouvert à tous les comptes, sans le serveur lui-même (Paramètres › Réseau local)"
                      if mode == LOCAL_EVERYONE else "permis seulement à un opérateur (Paramètres › Réseau local)")
        return _draw("machine_acces.html", m=r.machine(m), rows=rows, default=r.level_of(table.default.level),
                     default_keep=KEEP_SAID[kept_of(table.default.level)],
                     floors=FLOORS, pager=_one(len(rows) + 1), accounts=accounts, shares=shares, sens=sens,
                     accounts_pager=_one(len(accounts)), shares_pager=_one(len(shares)),
                     routes=[r.route(x) for x in m.routes], owner=r.whose(m.owner), mine=m.owner == r.me,
                     edit=r.rights_href(m), her=r.her, local=local, local_said=local_said,
                     local_by=f"{r.whose(m.local_by)}, {r.day(m.local_at)}" if m.local_open else "")

    @staticmethod
    def _key(r: Read, m: Machine) -> Markup:
        keys = sorted(r.store.host_keys(m.id), key=lambda k: k.seen, reverse=True)
        k = current_key(keys)
        history = [{"text": f"{HOST_KEY_WORDS.get(x.state, x.state)} : {x.fingerprint}",
                    "sub": f"vue {r.stamp(x.seen)}" + (f" · décidée par {r.whose(x.decided_by)} {r.stamp(x.decided_at)}"
                                                         if x.decided_by else "")} for x in keys]
        return _draw("machine_cle.html", key=k, state=HOST_KEY_WORDS.get(k.state, k.state) if k else "",
                     confirmed=k is not None and k.state == CONFIRMED,
                     by=f"{r.whose(k.decided_by)}, {r.stamp(k.decided_at)}" if k is not None and k.decided_by else "",
                     history=history, owner=r.whose(m.owner), mine=m.owner == r.me, her=r.her)


def _withdraw(p: Procedure, back: str, csrf: str) -> dict[str, Any]:
    return gesture(WITHDRAW, "procedure", p.id, back, csrf,
                   f"Retirer la validation de « {p.name} » ? Elle redevient proposée : ni lancée, ni à son heure, tant "
                   "que son propriétaire ne la revalide pas.", "Retirer la validation")


__all__ = ["KIND", "MachineFiche"]
