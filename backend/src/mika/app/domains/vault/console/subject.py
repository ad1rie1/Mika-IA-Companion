"""La fiche d'une entrée du coffre, dessinée (ADR 0329, lot D ; la maquette : ``output/maquette-coffre-console/
entree-*.html``) : la vue d'un objet — son carré et son nom, son état en étiquettes (ce que Mika en fait, réglée à part,
partagée, sa santé), ses faits sur une ligne (à qui, sa catégorie, sa sorte, sa clé pour le code, ses dates) — et ses
cinq onglets :

- **Vue d'ensemble** : un seul bandeau (une app qui la demande, un accord qui attend, un site qui la refuse), la bande
  de chiffres, ce qu'elle contient — sans aucune valeur, ni l'identifiant : seulement ce qui est scellé et ce qui ne se
  montre pas ici —, où elle peut partir, ce que Mika en fait, ses derniers usages ;
- **Qui s'en sert** : les apps acceptées et les services, « Retirer » (``vault.retirer_app``) ; ce qui est demandé ;
- **Partages** : avec qui, par l'entrée ou sa catégorie, « Retirer » (``vault.retirer_partage``) ; les cartes en
  cours, « Retirer la carte » (``vault.retirer_carte``) ;
- **Historique** : chaque usage, paginé, filtré par le bouton à choix (``?quoi=``) ;
- **Droits** : son tableau, lu ; « Régler ses droits » (en haut à droite) mène à Réglages › Droits.

En haut à droite : « Régler ses droits », et sous « ⋯ » « Rendre invisible pour Mika » (``vault.rendre_invisible``).
Ni Révéler ni Copier : la console ne montre aucune valeur ; son propriétaire l'ouvre dans son espace.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from markupsafe import Markup

from mika.app.domains.vault.console.reads import (
    DROP_CARD,
    HOME,
    UNLINK,
    UNSHARE,
    Read,
    gesture,
    read,
)
from mika.app.handmade.subjects.parts import STYLES as FICHE_STYLES
from mika.contracts import runtime as rt
from mika.contracts.vault import LINK, PASS, RIGHTS_SORT, USE, category_resource, entry_resource
from mika.inspector import render
from mika.inspector.pages.subjects import subject_url
from mika.inspector.ui import UI, Overview, env
from mika.kernel.inspect import Pager
from mika.plugins.vault.inspect import (
    DEFAULT_PERIOD,
    FLOORS,
    HISTORY_FILTERS,
    HISTORY_PAGE,
    KIND,
    LEVEL_MEANS,
    LEVEL_SAID,
    NOT_SHOWN,
    PERIOD_US,
    SHARE_SAID,
    WHAT,
    entry_of,
    history_group_of,
    is_her,
    link_use,
    outcome_of,
    rule_words,
    said_line,
    shares_of,
    waiting_requests,
)
from mika.plugins.vault.rights import table_of
from mika.ports.vault import KEY, LINK_APP, LOGIN, NOTE, REFUSED, SENT, Entry
from mika.vocab.rights import rights_of

TABS = ("qui", "partages", "historique", "droits")
STYLES = (*FICHE_STYLES, "handmade/person.css", "handmade/coffres.css", "handmade/droits.css")
#: la force d'une valeur, au masculin (un mot de passe)
STRENGTH = {"faible": "faible", "moyenne": "moyen", "forte": "fort"}
#: ses derniers usages, sur la vue d'ensemble
FEED = 3


def shared(s: Any) -> str:
    """Où mène, dans la console, la ressource d'un partage du coffre (Réglages › Droits › Partages, la fiche d'une
    personne) : la fiche de l'entrée ; une catégorie, le coffre de son propriétaire (l'onglet « Coffre » de sa fiche)."""
    return _where(s, "")


def unshared(s: Any) -> str:
    """Où se retire un partage du coffre, que la console ne retire pas par les réglages (sa base le tient) : l'onglet
    Partages de la fiche de l'entrée ; une catégorie, l'onglet « Coffre » de la fiche de son propriétaire."""
    return _where(s, "partages")


def _where(s: Any, tab: str) -> str:
    kind, _, number = str(s.key).partition(":")
    owner = str(s.owner).removeprefix("personne:")
    if kind == "entree" and number.isdigit():
        # une entrée par son numéro : sa fiche la retrouve (``entry_of``), sans que le cadre lise le magasin
        return subject_url(KIND, f"{owner}~{number}", tab)
    return subject_url("person", owner, "coffre")


def _draw(template: str, **context: Any) -> Markup:
    return Markup(env.get_template(f"handmade/fiches/{template}").render(**context))


def _pages(query: Mapping[str, str], total: int, size: int) -> tuple[int, Any]:
    try:
        number = max(1, int(str(query.get("page") or "1")))
    except ValueError:
        number = 1
    pager = Pager(number=min(number, max(1, -(-total // size))), size=size, total=total)
    return pager.offset, render.pager_ctx(pager, dict(query))


def _one(rows: int) -> Any:
    return render.pager_ctx(Pager(size=max(1, rows), total=max(1, rows)), {})


class VaultFiche(Overview):
    """La fiche d'une entrée : son en-tête, sa vue d'ensemble et ses quatre onglets, dessinés."""

    title = "Vue d'ensemble"
    styles = STYLES
    tabs = TABS

    @staticmethod
    def _of(ui: UI, key: str) -> tuple[Read, Entry] | None:
        r = read(ui)
        if r.store is None:
            return None
        e = entry_of(r.store, key)
        if e is None:
            return None
        return r, e

    def head(self, ui: UI, key: str) -> Markup | None:
        got = self._of(ui, key)
        if got is None:
            return None
        r, e = got
        tags = [(r.level(e)["text"], f"cf-lv lv-{r.level(e)['key']}")]
        if e.level is not None:
            tags.append(("réglée à part", ""))
        if shares_of(r.store, e) or r.store.cards(entry=e.id):
            tags.append(("partagée", "info"))
        tags += r.health(e)
        facts = [("à", r.whose(e.owner), r.person_href(e.owner)), ("catégorie", r.cat(r.category(e)), ""),
                 ("sorte", r.entry(e)["kind"], ""), ("clé pour le code", e.key, ""), ("créée le", r.day(e.created), ""),
                 ("modifiée le", r.day(e.updated), "")]
        return _draw("coffre_tete.html", e=r.entry(e), tags=tags, facts=facts)

    def counts(self, ui: UI, key: str) -> Mapping[str, int]:
        got = self._of(ui, key)
        if got is None:
            return {}
        r, e = got
        cat = r.category(e)
        pending = sum(1 for q in waiting_requests(r.state) if q.capability == LINK and q.entry == e.id)
        return {"qui": len(r.store.links(e.id)) + pending,
                "partages": len(shares_of(r.store, e)) + len(r.store.cards(entry=e.id)),
                "historique": r.store.history_count(e.id),
                "droits": len(table_of(rights_of(r.frame.env), e, cat).lines) + 1}

    def links(self, ui: UI, key: str) -> list[tuple[str, str]]:
        got = self._of(ui, key)
        if got is None:
            return []
        r, e = got
        tables = rights_of(r.frame.env).sort(RIGHTS_SORT)
        if e.level is not None or entry_resource(e.id) in tables or not e.category:
            return [("Régler ses droits", r.rights_href(e=e))]
        return [("Régler ses droits", r.rights_href(c=r.category(e)))]

    # ── Vue d'ensemble ──
    def render(self, ui: UI, key: str) -> Markup | None:
        got = self._of(ui, key)
        if got is None:
            return None
        r, e = got
        cat = r.category(e)
        since = r.now - PERIOD_US[DEFAULT_PERIOD]
        lines = [x for x in r.store.history(e.id, limit=500) if x.at >= since]
        used = [x for x in lines if is_her(x.who) and x.action == SENT and x.outcome != REFUSED]
        refused = [x for x in lines if x.outcome == REFUSED and x.action == SENT]
        links = r.store.links(e.id)
        apps = sorted({link.name for link in links})
        pending = [q for q in waiting_requests(r.state) if q.entry == e.id]
        shares = shares_of(r.store, e)
        cards = r.store.cards(entry=e.id)
        tiles = [
            {"label": f"{r.her} et les services, 30 j", "value": str(len(used)),
             "sub": ("envois par " + ", ".join(apps)) if used and apps else "rien sur 30 jours" if not used else "envois",
             "href": subject_url(KIND, key, "historique"), "tone": ""},
            {"label": "Refus", "value": str(len(refused)), "sub": "bloqués ou refusés par le site",
             "href": subject_url(KIND, key, "historique"), "tone": "danger" if refused else ""},
            {"label": "Qui s'en sert", "value": str(len(links)),
             "sub": f"+ {len([q for q in pending if q.capability == LINK])} demande"
             if any(q.capability == LINK for q in pending) else "apps et services",
             "href": subject_url(KIND, key, "qui"), "tone": "warn" if any(q.capability == LINK for q in pending) else ""},
            {"label": "Partages", "value": str(len(shares) + len(cards)), "sub": "personnes et cartes en cours",
             "href": subject_url(KIND, key, "partages"), "tone": ""},
            {"label": "Versions", "value": str(e.versions), "sub": "gardées, scellées", "href": "", "tone": ""},
        ]
        banner = self._banner(r, e, pending, links)
        # ce qu'elle contient : ce qui est scellé, et ce qui est en clair sans se montrer ici (l'identifiant, un champ
        # en plus) — jamais une valeur (ADR 0329)
        contains: list[dict[str, str]] = [{"label": "Sorte", "text": r.entry(e)["kind"]}]
        if e.kind == LOGIN:
            contains.append({"label": "Identifiant", "hidden": NOT_SHOWN})
        if e.kind != NOTE:
            said = f"{STRENGTH.get(e.strength, e.strength)} · changé {r.ago(e.changed)}" if e.strength else \
                f"changé {r.ago(e.changed)}"
            if e.versions:
                said += f" · {e.versions} version{'s' if e.versions > 1 else ''} avant"
            contains.append({"label": "Clé" if e.kind == KEY else "Mot de passe", "text": said,
                             "sealed": "scellée" if e.kind == KEY else "scellé"} if e.has_secret else
                            {"label": "Clé" if e.kind == KEY else "Mot de passe", "text": "aucune valeur rangée"})
        else:
            contains.append({"label": "Note", "text": "son texte ne se lit que dans l'espace de son propriétaire",
                             "sealed": "scellée"})
        if e.has_totp:
            contains.append({"label": "Code 2FA", "text": "le code se calcule pour qui le demande",
                             "sealed": "graine scellée"})
        for f in e.fields:
            contains.append({"label": f.name, "sealed": "scellé"} if f.sealed else
                            {"label": f.name, "hidden": "en clair, pas montré ici"})
        if e.has_notes:
            contains.append({"label": "Notes", "sealed": "scellées"})
        lv = r.level(e)
        feed = []
        for x in r.store.history(e.id, limit=FEED):
            what, where = said_line(r.frame, x, r.her)
            feed.append({"when": r.stamp(x.at), "what": what, "sub": f"{self._who(r, x.who)} · {where}",
                         "tone": "danger" if x.outcome == REFUSED else "accent" if is_her(x.who) else "muted"})
        return _draw("coffre_ensemble.html", key=key, banner=banner, tiles=tiles, contains=contains,
                     sites=list(e.sites), note=e.kind == NOTE, level=lv, means=LEVEL_MEANS.get(lv["key"], ""),
                     own=e.level is not None, cat=cat, cat_level=LEVEL_SAID.get(cat.level, cat.level) if cat else "",
                     feed=feed, rights=subject_url(KIND, key, "droits"), history=subject_url(KIND, key, "historique"),
                     her=r.her)

    @staticmethod
    def _who(r: Read, who: str) -> str:
        if who == "elle":
            return r.her
        if who.startswith("mcp:"):
            return f"le service « {who[4:]} »"
        return f"toi ({r.short(who)})" if who == r.me else r.short(who)

    @staticmethod
    def _banner(r: Read, e: Entry, pending: Sequence[Any], links: Sequence[Any]) -> dict[str, str] | None:
        """Un seul bandeau : une app qui la demande, un accord qui attend, une app que le site refuse."""
        mine = e.owner == r.me
        for q in pending:
            whose = "ton accord, ici et dans ton chat" if mine else f"l'accord de {r.short(e.owner)}, dans son chat"
            if q.capability == LINK:
                return {"tone": "warn", "title": f"L'app « {q.app} » demande à se servir de « {e.name} »",
                        "text": f"depuis {r.stamp(q.at)}, pour la première fois. Elle attend {whose}.",
                        "href": r.approval_href(q.proposal), "link": "Examiner dans À valider →"}
            if q.capability == USE:
                return {"tone": "warn", "title": f"L'app « {q.app} » attend {whose.split(',')[0]}",
                        "text": f"depuis {r.stamp(q.at)}, pour s'en servir vers {q.host or 'un site de l entrée'}.",
                        "href": r.approval_href(q.proposal), "link": "Voir dans À valider →"}
            if q.capability == PASS and q.status == rt.WAITING:
                return {"tone": "warn", "title": f"{r.her} voudrait la faire passer à {r.short(q.person)}",
                        "text": f"depuis {r.stamp(q.at)} : {r.short(q.person)} ne l'a pas en partage. Elle attend "
                                f"{whose.split(',')[0]}.",
                        "href": r.approval_href(q.proposal), "link": "Examiner dans À valider →"}
        since = r.now - PERIOD_US[DEFAULT_PERIOD]
        for link in links:
            used = link_use(r.store, e, link, since)
            if used.last is not None and used.last.outcome == REFUSED:
                return {"tone": "danger", "title": f"L'{'app' if link.kind == LINK_APP else 'service'} « {link.name} » "
                                                   "ne passe plus",
                        "text": f"{used.last.host or 'le site'} l'a refusée {r.stamp(used.last.at)}"
                                f"{' (' + used.last.detail + ')' if used.last.detail else ''}. Seul son propriétaire "
                                "peut changer sa valeur, dans son coffre.", "href": "", "link": ""}
        return None

    # ── les onglets ──
    def render_tab(self, ui: UI, key: str, tab: str, blocks: Sequence[Any], query: Mapping[str, str],
                   forms: Mapping[str, Any] | None = None) -> Any:
        got = self._of(ui, key)
        if got is None or tab not in TABS:
            return None
        r, e = got
        csrf = getattr(forms, "csrf", "")
        if tab == "qui":
            return self._who_uses(r, e, key, csrf)
        if tab == "partages":
            return self._shares(r, e, key, csrf)
        if tab == "historique":
            return self._history(r, e, key, query)
        return self._rights(r, e)

    @staticmethod
    def _who_uses(r: Read, e: Entry, key: str, csrf: str) -> Markup:
        since = r.now - PERIOD_US[DEFAULT_PERIOD]
        back = subject_url(KIND, key, "qui")
        waiting_use = {q.app: q for q in waiting_requests(r.state) if q.capability == USE and q.entry == e.id}
        rows = []
        for link in r.store.links(e.id):
            used = link_use(r.store, e, link, since)
            app = link.kind == LINK_APP
            if not app:
                state = ("connecté", "ok")
            elif used.last is not None and used.last.outcome == REFUSED:
                state = ("refusé", "danger")
            elif link.name in waiting_use:
                state = (f"attend {'ton accord' if e.owner == r.me else r.short(e.owner)}", "warn")
            else:
                state = ("marche", "ok")
            rows.append({"name": link.name, "app": app, "href": subject_url("app", link.name) if app else "",
                         "level": r.level(e) if app else None, "sites": list(e.sites), "since": r.day(link.created),
                         "by": r.whose(link.actor) if link.actor else "", "sent": used.sent, "refused": used.refused,
                         "last": r.stamp(link.used) if link.used else "", "state": state,
                         "danger": state[1] == "danger",
                         "off": gesture(UNLINK, "lien", link.id, back, csrf,
                                        f"Retirer à « {link.name} » l'accès à « {e.name} » ? Il coupe tout de suite ; "
                                        "seul son propriétaire peut le redonner.")})
        pending = [{"app": q.app, "href": subject_url("app", q.app), "since": r.stamp(q.at),
                    "sites": list(e.sites),
                    "state": f"attend {'ton accord' if e.owner == r.me else r.short(e.owner)}",
                    "examine": r.approval_href(q.proposal)}
                   for q in waiting_requests(r.state) if q.capability == LINK and q.entry == e.id]
        return _draw("coffre_qui.html", rows=rows, pending=pending, pager=_one(len(rows)))

    @staticmethod
    def _shares(r: Read, e: Entry, key: str, csrf: str) -> Markup:
        back = subject_url(KIND, key, "partages")
        cat = r.category(e)
        rows = []
        for x in shares_of(r.store, e):
            via = f"la catégorie « {cat.name} »" if x.category and cat is not None else "l'entrée elle-même"
            what = f"la catégorie « {cat.name} » entière" if x.category and cat is not None else f"« {e.name} »"
            rows.append({"name": r.whose(x.person), "href": r.person_href(x.person),
                         "level": SHARE_SAID.get(x.level, x.level), "via": via, "since": r.day(x.created),
                         "off": gesture(UNSHARE, "partage", x.id, back, csrf,
                                        f"Retirer à {r.name(x.person)} {what} ? Elle disparaît de son espace ; seul son "
                                        "propriétaire peut la lui redonner.")})
        cards = [{"name": r.whose(c.person), "href": r.person_href(c.person),
                  "got": f"reçue le {r.stamp(c.created)}" + (f", par {r.whose(c.actor)}" if c.actor else ""),
                  "code": c.code, "left": f"expire {r.stamp(c.expires)}",
                  "off": gesture(DROP_CARD, "carte", c.id, back, csrf,
                                 f"Retirer la carte de {r.name(c.person)} ? Elle ne s'ouvre plus, même avant son "
                                 "échéance.", "Retirer la carte")}
                 for c in r.store.cards(entry=e.id)]
        return _draw("coffre_partages.html", rows=rows, cards=cards, owner=r.whose(e.owner),
                     pager=_one(len(rows)), cards_pager=_one(len(cards)))

    @staticmethod
    def _history(r: Read, e: Entry, key: str, query: Mapping[str, str]) -> Markup:
        group = history_group_of(str(query.get(WHAT, "") or ""))
        total = r.store.history_count(e.id, group=group)
        offset, pager = _pages(query, total, HISTORY_PAGE)
        rows = []
        for x in r.store.history(e.id, group=group, limit=HISTORY_PAGE, offset=offset):
            what, where = said_line(r.frame, x, r.her)
            said, tone = outcome_of(x)
            rows.append({"when": r.stamp(x.at), "who": VaultFiche._who(r, x.who), "what": what, "where": where,
                         "outcome": said, "tone": tone})
        words = dict(HISTORY_FILTERS)
        return _draw("coffre_historique.html", rows=rows, pager=pager, total=total, filter=words.get(
            str(query.get(WHAT, "") or ""), ""), group=group)

    @staticmethod
    def _rights(r: Read, e: Entry) -> Markup:
        cat = r.category(e)
        tables = rights_of(r.frame.env).sort(RIGHTS_SORT)
        table = table_of(rights_of(r.frame.env), e, cat)
        own = entry_resource(e.id) in tables or e.level is not None
        rows = [{"n": i, "words": rule_words(r.frame, line), "level": r.level_of(line.level)}
                for i, line in enumerate(table.lines, start=1)]
        source = ("Elle est réglée à part : son tableau est le sien, et les lignes de sa catégorie ne valent pas pour "
                  "elle." if entry_resource(e.id) in tables else
                  f"C'est le tableau de sa catégorie, {cat.name}." if cat is not None and e.level is None and
                  category_resource(cat.id) in tables else "Aucune ligne fine : seul son niveau décide.")
        return _draw("coffre_droits.html", name=e.name, rows=rows, default=r.level_of(table.default.level),
                     default_said="réglée à part" if e.level is not None else
                     (f"le niveau de sa catégorie, {cat.name}" if cat is not None else "hors catégorie : invisible"),
                     own=own, source=source, floors=FLOORS, pager=_one(len(rows) + 1), mine=e.owner == r.me, owner=r.short(e.owner) if e.owner != r.me else "Toi",
                     edit=r.rights_href(e=e) if own or cat is None else r.rights_href(c=cat), home=HOME)


__all__ = ["KIND", "VaultFiche", "shared", "unshared"]
