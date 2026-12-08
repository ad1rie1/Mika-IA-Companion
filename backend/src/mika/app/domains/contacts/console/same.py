"""« C'est la même personne que… » : le panneau de la barre de titre de la fiche d'une personne qu'elle connaît
seulement (ADR 0359, ``Overview.panel``).

Fermé, c'est un bouton qui rouvre la fiche avec le panneau ouvert (``?meme=1``) : ses candidats ne se calculent que
là. Ouvert : une recherche (un formulaire GET à part, ``meme_q`` ; ses paramètres restent hors des liens d'onglets),
puis des boutons radio par groupes, chacun avec ce qui le dit (où, combien, ce que sa mémoire en garde) —

- **Elles portent presque le même nom** : les rapprochements de cette fiche, et les personnes connues de l'annuaire
  dont le nom se replie pareil ;
- **Qu'elle connaît de loin** : les autres personnes qu'elle connaît seulement, les plus récemment vues, huit au plus ;
- **Qui lui parlent** : les propriétaires d'abord, sans connexions jetables ni inconnues de passage.

Une personne connue s'y dit par sa racine du registre (``identity.KNOWN`` de sa clé la mieux rangée) : c'est elle que
le bouton envoie, et une fiche sans clé de sa mémoire n'y est pas. Une personne qu'un opérateur a tenue à part n'y est
que par la recherche. Le bouton envoie ``identity.reunir`` (sujet : la racine de cette fiche ; ``person`` : celle
choisie) sans le confirmer : la page de l'action dit l'effet exact, par leurs noms, avant de confirmer (0355).
``?meme=<clé>`` ouvre le panneau sur cette personne, choisie (``to_identity``, depuis « Réunir avec… » ou un
rapprochement accepté).
"""

from __future__ import annotations

import secrets
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

from markupsafe import Markup
from sqlalchemy import func, select

from mika.app.domains.contacts.console.directory import (
    Accounts,
    accounts,
    contact_url,
    line_of,
    place_name,
    port_of,
)
from mika.app.domains.contacts.console.keys import UNITE, names, views_of
from mika.app.domains.contacts.console.known import Known
from mika.app.handmade import Look, person_card
from mika.app.handmade.person.knowledge import name_of, query
from mika.app.handmade.subjects.parts import safely
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import transcript as transcript_c
from mika.faculties.identity.faculty import aliases_of, declared_owners, held_apart, is_stranger, joined_under
from mika.faculties.identity.faculty import people as everyone_of
from mika.inspector.ui import PREFIX, Forms, env
from mika.kernel.inspect import plural
from mika.plugins.contacts.inspect import APP_WORDS, SAME_PARAM
from mika.ports.contacts import PERSON_KIND, PHONE_SOURCE, TOLD, ContactLine, shown_person
from mika.vocab.people import fold, is_identifiable, is_known_only, known_label
from mika.vocab.words import elided

#: ouvrir le panneau (``1``, ou la clé d'une personne à choisir d'avance : ``to_identity`` y mène) ; sa recherche
OPEN, SEARCH = SAME_PARAM, "meme_q"
PARAMS = (OPEN, SEARCH)
#: combien par groupe, au plus ; les pages de l'annuaire relues pour « Qu'elle connaît de loin » — les plus récentes
#: (le plan) ; une recherche, elle, relit l'annuaire jusqu'à trouver, même une personne vue il y a longtemps
SHOWN, READ_PAGES, READ_SIZE = 8, 3, 50
SEARCH_SHOWN, SEARCH_PAGES = 20, 40
TITLE = "C'est la même personne que…"


@dataclass(slots=True)
class Candidate:
    """Une personne à choisir : ce que le bouton envoie (``value``), son nom, ce qui la dit, son étiquette."""

    value: str
    name: str
    meta: str
    tag: tuple[str, str]
    avatar: str = "far"
    checked: bool = False

    def view(self) -> dict[str, Any]:
        return {"value": self.value, "name": self.name, "initial": (self.name[:1] or "?").upper(), "meta": self.meta,
                "tag": self.tag, "avatar": self.avatar, "checked": self.checked}


def root_of_line(look: Look, store: Any, line: ContactLine) -> str:
    """La personne du registre qu'une ligne de l'annuaire montre (``shown_person``, la règle de sa fiche) ; vide : une
    fiche sans clé de sa mémoire, ou qui mène à quelqu'un qui lui parle. Une racine que le téléphone ne nomme pas y
    est : la ligne la nomme par sa fiche."""
    _keys, root = shown_person(((k, v) for k, v in line.identifiers), store.subjects if store is not None else None,
                               lambda k: look.frame.get(identity_c.KNOWN(k)))
    return root if root and is_known_only(root) else ""


def remembered(look: Look, root: str) -> int:
    """Combien d'éléments actifs de sa mémoire concernent cette personne, toutes ses clés."""
    keys = list(look.frame.get(identity_c.KEYS(root)) or (root,))
    v = memory_c.KNOWLEDGE
    rows = query(look, select(func.count()).select_from(v).where(v.c.status == memory_c.ACTIVE_STATUS,
                                                                 memory_c.concerning(v, keys)))
    return int(rows[0][0]) if rows else 0


def said_of(acc: Accounts, line: ContactLine) -> str:
    """Ce qui dit une personne connue : où elle la voit et combien (« racontée par Bea · 2 fois », « WhatsApp, sur le
    téléphone d'adrien · 12 messages », « Teams · Équipe · 48 messages »)."""
    apps = ", ".join(APP_WORDS.get(f, f) for f, _n in line.apps)
    out = []
    for source, account, n in sorted(line.places, key=lambda p: -p[2]):
        who = acc.label.get((source, account), account)
        if source == TOLD:
            out.append(f"racontée par {who} · {plural(n, 'fois', 'fois')}")
        elif source == PHONE_SOURCE:
            out.append(f"{apps or 'Téléphone'}, sur le téléphone {elided(who, 'de')} · {plural(n, 'message', 'messages')}")
        else:
            out.append(f"{place_name(acc, (source, account))} · {plural(n, 'message', 'messages')}")
    return " ; ".join(out[:2])


def _known_candidate(look: Look, acc: Accounts, line: ContactLine, root: str, apart: bool) -> Candidate:
    n = remembered(look, root)
    meta = " · ".join(filter(None, (said_of(acc, line), f"{n} dans sa mémoire" if n else "")))
    return Candidate(root, line.name or name_of(look, root), meta,
                     ("tenue à part", "far") if apart else ("connue de loin", "far"))


def _talker(look: Look, s: Any, person: str, apart: bool) -> Candidate:
    handles = [s.handles[h] for h in s.by_person.get(person, ()) if h in s.handles]
    word = "compte opérateur" if any(h.operator for h in handles) else "compte" if any(h.authenticated for h in handles) \
        else "lui écrit"
    face = person_card(look, person, None)
    tag = ("tenue à part", "far") if apart else ("propriétaire", "owner") if face["owner"] else \
        (face["closeness"], "close" if face["close"] else "") if face["closeness"] else ("", "")
    felt = face["felt"]  # sa pastille : ce qu'elle ressent envers elle, comme dans la liste des personnes
    return Candidate(person, face["name"], word, tag, avatar=f"sw-{felt['emotion'] if felt else 'neutral'}")


def talkers(look: Look, q: str = "") -> list[str]:
    """Qui lui parle et qu'on peut choisir : identifiable, nommé, pas une inconnue de passage ; les propriétaires
    d'abord, puis le dernier à lui avoir écrit ; ``q`` : ceux dont le nom le contient (sans casse ni accents)."""
    s, frame = look.frame.state("identity"), look.frame
    owners = set(declared_owners(frame))
    wanted = fold(q)
    out = []
    for person, handles in everyone_of(s, frame).items():
        if not is_identifiable(person) or is_known_only(person) or not look.ui.names.name_of(person):
            continue
        if person not in owners and handles and all(is_stranger(s, h, s.handles[h]) for h in handles if h in s.handles):
            continue
        if wanted and wanted not in fold(look.name(person)):
            continue
        last = max((frame.get(transcript_c.LAST_FROM(h)) for h in handles), default=0)
        out.append((not frame.get(identity_c.IS_OWNER(person)), -last, look.name(person).casefold(), person))
    return [p for *_rank, p in sorted(out)]


#: le groupe des candidats qui portent presque son nom : son premier est coché d'avance (aucun sinon : on choisit)
NEAR = "Elles portent presque le même nom"
#: le groupe de ceux qui lui parlent : choisir l'un d'eux ne fait pas la même chose (``effect_talking``)
TALKING = "Qui lui parlent"


def candidates(look: Look, acc: Accounts, port: Any, store: Any, known: Known, q: str,
               chosen: str) -> list[tuple[str, list[Candidate]]]:
    """Ses groupes de candidats, dans l'ordre du panneau ; ``q`` : la recherche (les personnes tenues à part y
    reviennent) ; ``chosen`` : une personne à choisir d'avance, ajoutée en tête de son groupe s'il le faut. Rien n'est
    coché d'avance hors d'elle et d'un nom presque le même."""
    s = look.frame.state("identity")
    me = set(known.held)
    seen: set[str] = set(me)

    def take(lines: Iterable[ContactLine], limit: int) -> list[Candidate]:
        out: list[Candidate] = []
        for line in lines:
            if len(out) >= limit:
                break
            root = root_of_line(look, store, line)
            if not root or root in seen:
                continue
            apart = held_apart(s, known.root, root)
            if apart and not q and root != chosen:
                continue
            seen.add(root)
            out.append(_known_candidate(look, acc, line, root, apart))
        return out

    def pages(search: str = "") -> Iterable[ContactLine]:
        for number in range(1, (SEARCH_PAGES if search == q and q else READ_PAGES) + 1):
            got = safely(lambda n=number: port.page(q=search, kind=PERSON_KIND, linked=False, page=n, size=READ_SIZE),
                         "annuaire")
            items = list(getattr(got, "items", ()) or ())
            yield from items
            if len(items) < READ_SIZE:
                break

    groups: list[tuple[str, list[Candidate]]] = []
    if port is not None:
        near: list[ContactLine] = []
        for x in safely(lambda: port.suggestions(200), "rapprochements", []) or ():
            if known.sheet.id in (x.a.id, x.b.id):
                other = x.b if x.a.id == known.sheet.id else x.a
                sheet = safely(lambda o=other: port.sheet(o.id), "fiche d'un rapprochement")
                if sheet is not None:
                    near.append(line_of(sheet))
        folded = {fold(known.sheet.name), *(fold(known_label(k)) for k in known.mine)} - {""}
        near += [line for line in pages(known.sheet.name) if fold(line.name) in folded and line.id != known.sheet.id]
        if q:
            near = [line for line in near if fold(q) in fold(line.name)]
        groups.append((NEAR, take(near, SHOWN)))
        groups.append(("Qu'elle connaît de loin", take((line for line in pages(q) if line.id != known.sheet.id),
                                                       SEARCH_SHOWN if q else SHOWN)))
    talking = []
    for person in talkers(look, q):
        apart = held_apart(s, known.root, person)
        if (apart and not q and person != chosen) or person in seen:
            continue
        talking.append(_talker(look, s, person, apart))
        if len(talking) >= SHOWN:
            break
    groups.append((TALKING, talking))
    groups = [(title, items) for title, items in groups if items]
    shown = [c for _t, items in groups for c in items]
    pick = next((c for c in shown if c.value == chosen), None)
    if pick is None and chosen and chosen not in me and (is_known_only(chosen) or chosen in s.by_person):
        root = look.frame.get(identity_c.KNOWN(chosen)) or chosen
        pick = Candidate(root, name_of(look, root), "", ("connue de loin", "far")) if is_known_only(root) else \
            _talker(look, s, root, held_apart(s, known.root, root))
        groups.insert(0, ("Celle que tu as choisie", [pick]))
    if pick is None and groups and groups[0][0] == NEAR:  # la meilleure supposition, seulement un nom presque le même
        pick = groups[0][1][0]
    if pick is not None:
        pick.checked = True
    return groups


def effect(look: Look, acc: Accounts, port: Any, known: Known) -> str:
    """« Cela n'ouvre rien », avec une personne qu'elle connaît seulement, en clair : ce que chacun lui a raconté
    reste à lui, ce qu'un téléphone a montré reste à qui l'a montré."""
    told: list[str] = []
    shown: list[str] = []
    for v in views_of(look, acc, port, known).values():
        (shown if v["phone"] else told).extend(v["by"])
    parts = []
    if told:
        who, one = names(told), len(set(told)) == 1
        parts.append(f"ce {elided(who, 'que')} lui {'a' if one else 'ont'} raconté reste à {who if one else 'chacun'}")
    for owner in dict.fromkeys(shown):
        parts.append(f"ce que le téléphone {elided(owner, 'de')} a montré reste à {owner}")
    return ", ".join(parts) if parts else "ce que chacun lui a confié reste à qui le lui a confié"


def effect_talking(look: Look, acc: Accounts, port: Any, known: Known) -> str:
    """Ce que cela change avec quelqu'un qui lui parle, exactement (``identity.name_bound`` par un opérateur, ADR 0048,
    0120, 0355) : ses clés deviennent les siennes ; un nom raconté devient sa vie à elle, dont elle peut lui parler,
    sauf ce qu'on a confié en secret ; ce qu'un téléphone a montré n'est jamais ses mots ; ce que l'annuaire avait
    relié d'office sous sa racine ne suit pas — c'est toujours la décision d'un opérateur. Court : le panneau tient
    dans un écran."""
    s = look.frame.state("identity")
    views = views_of(look, acc, port, known)
    stay = {k for a in joined_under(s, known.root) for k in (a, *aliases_of(s, a))}
    told = [f"« {v['value']} »" for k, v in views.items() if not v["phone"] and k not in stay]
    phone = any(v["phone"] and k not in stay for k, v in views.items())
    left = [f"« {views[k]['value']} »" if k in views else f"« {known_label(k)} »" for k in sorted(stay)]
    parts = ["ses clés deviennent les siennes."]
    if told:
        parts.append(f"Ce qu'on lui a raconté sous {names(told)} devient sa vie à elle, sauf les secrets.")
    if phone:
        parts.append("Ce qu'un téléphone a montré reste à qui l'a montré.")
    if len(left) == 1:
        parts.append(f"La clé {left[0]}, reliée d'office, ne suit pas.")
    elif left:
        parts.append(f"Les clés {names(left)}, reliées d'office, ne suivent pas.")
    return " ".join(parts)


def panel(ui: Any, sheet_key: str, known: Known, query_: Mapping[str, str], forms: Forms) -> Markup:
    """Le panneau, fermé (un bouton) ou ouvert (ses candidats, sa recherche, ce que cela change)."""
    tab = str(query_.get("onglet", ""))[:40]
    keep = [("onglet", tab)] if tab else []
    asked = str(query_.get(OPEN, ""))[:512]
    here = contact_url(known.sheet.id)
    if not asked:
        return Markup(env.get_template("handmade/personnes/meme.html").render(
            p={"open": False, "title": TITLE, "href": here + "?" + urlencode([*keep, (OPEN, "1")])}))
    look = Look.of(ui, 0)
    acc = accounts(look)
    port = port_of(look)
    store = ui.kernel.ports.get("store")
    q = str(query_.get(SEARCH, ""))[:80].strip()
    groups = candidates(look, acc, port, store, known, q, "" if asked == "1" else asked)
    name = known.sheet.name or name_of(look, known.root)
    return Markup(env.get_template("handmade/personnes/meme.html").render(p={
        "open": True, "title": TITLE, "name": name, "here": here, "keep": keep, "q": q,
        "groups": [{"title": t, "rows": [c.view() for c in items]} for t, items in groups],
        "effect": effect(look, acc, port, known),
        "effect_talking": effect_talking(look, acc, port, known)
        if any(not is_known_only(c.value) for _t, items in groups for c in items) else "",
        "form": {"url": f"{PREFIX}/action/{UNITE}", "csrf": forms.csrf, "nonce": secrets.token_urlsafe(12),
                 "back": here, "subject": known.root}}))


__all__ = ["OPEN", "PARAMS", "SEARCH", "TITLE", "Candidate", "candidates", "effect", "effect_talking", "panel",
           "remembered", "root_of_line", "said_of", "talkers"]
