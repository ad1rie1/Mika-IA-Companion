"""Ce qu'elle sait d'une personne qu'elle connaît seulement, sur sa fiche de l'annuaire (ADR 0359).

Lu par la seule porte de sa mémoire (``contracts.memory.KNOWLEDGE``), sur toutes les clés du registre de la personne
(``identity.KEYS`` de sa racine) : ses souvenirs, ses croyances, les moments de sa vie, seulement ceux qui sont
actifs, et sans les croyances qui disent un lien de son entourage (ADR 0358 : une phrase, un seul endroit — elles sont
dans « L'entourage »). Chaque élément dit sous quelle clé il est né (« sous »), qui l'a dit — « montré par » la
personne d'un téléphone, jamais « dit par » l'expéditeur (ADR 0120), avec la mise en garde « Lu sur le téléphone de … :
jamais dit comme les mots de X » —, sa sensibilité, qui d'autre il concerne, quand, et où lire son origine. Réunir des
clés n'ouvre rien : chacun reste à qui le lui a confié ou montré.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import func, or_, select

from mika.app.domains.contacts.console.keys import names
from mika.app.domains.contacts.console.known import Known
from mika.app.handmade import Look, excerpt
from mika.app.handmade.person.knowledge import circle_said, known, name_of, query, tellers, who
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.faculties.memory.inspect import SENSITIVITY_FR
from mika.inspector import render
from mika.kernel.inspect import Pager, Ref
from mika.vocab.people import PHONE_PREFIX, is_identifiable
from mika.vocab.words import elided

#: ses listes, dans l'ordre de la page : (sorte, son mot au singulier et au pluriel, le titre de sa carte, la teinte
#: de son étiquette, son paramètre de page, combien par page)
LISTS = (
    (memory_c.EPISODE_MEMORY, "souvenir", "souvenirs", "Ses souvenirs", "info", "page_souvenirs", 5),
    (memory_c.BELIEF, "croyance", "croyances", "Ce qu'elle croit", "", "page_croyances", 3),
    (memory_c.EVENT, "moment de sa vie", "moments de sa vie", "Les moments de sa vie", "ok", "page_moments", 3),
)
#: les éléments relus par sorte, au plus (une personne qu'elle connaît seulement en a rarement plus de quelques dizaines)
READ = 1000
#: la vue d'ensemble en montre tant, les plus récents
LATEST = 3


def _clauses(look: Look, known_: Known, kind: str) -> tuple[Any, ...]:
    v = memory_c.KNOWLEDGE
    out: list[Any] = [v.c.kind == kind, v.c.status == memory_c.ACTIVE_STATUS, memory_c.concerning(v, known_.mine)]
    if kind == memory_c.EPISODE_MEMORY:
        out.append(or_(v.c.origin.is_(None), v.c.origin != memory_c.LIED))
    if kind == memory_c.BELIEF:
        tied = tuple(circle_said(look, known_.root))
        if tied:
            out.append(v.c.id.not_in(tied))
    return tuple(out)


def read(look: Look, known_: Known) -> dict[str, list[Any]]:
    """Ses éléments actifs, par sorte, du plus récent au plus ancien."""
    return {kind: known(look, _clauses(look, known_, kind), READ) for kind, *_rest in LISTS}


def per_key(look: Look, keys: Sequence[str]) -> dict[str, int]:
    """Combien d'éléments actifs de sa mémoire concernent chacune de ces clés (« dans sa mémoire 5 »)."""
    if not keys:
        return {}
    v, about = memory_c.KNOWLEDGE, memory_c.KNOWLEDGE_ABOUT
    rows = query(look, select(about.c.person, func.count()).where(
        about.c.person.in_(list(keys)), about.c.item.in_(select(v.c.id).where(v.c.status == memory_c.ACTIVE_STATUS)))
        .group_by(about.c.person))
    return {str(person): int(n) for person, n in rows}


def item(look: Look, known_: Known, k: Any, under: Mapping[str, str], *, tagged: bool = False) -> dict[str, Any]:
    """Un élément de sa mémoire, dessiné comme la maquette : sous quelle clé, qui l'a dit ou montré, sa sensibilité,
    qui d'autre il concerne, quand, la mise en garde d'un téléphone, et où lire son origine."""
    tag, tone = ("secret", "danger") if k.secret else (SENSITIVITY_FR.get(k.sensitivity, ""), "")
    word, told = tellers(look, k.told_by)
    name = known_.sheet.name or "cette personne"
    warn = ""
    if any(t.startswith(PHONE_PREFIX) for t in k.told_by if t):
        shown = names([name_of(look, t) for t in told])
        warn = (f"Lu sur le téléphone {elided(shown, 'de')} : jamais dit comme les mots {elided(name, 'de')}." if shown
                else f"Lu sur un téléphone : jamais dit comme les mots {elided(name, 'de')}.")
    held = set(known_.held)
    also: dict[str, dict[str, str]] = {}
    for a in k.about:
        root = look.frame.get(identity_c.KNOWN(a)) or a if a else ""
        if not a or a in held or root == known_.root or root in also or not is_identifiable(root):
            continue
        also[root] = {"name": name_of(look, root), "href": look.href(root)}
    kind = next((x for x in LISTS if x[0] == k.kind), LISTS[0])
    when = look.day(k.due, all_day=True) if k.kind == memory_c.EVENT and k.due else look.ago(k.born_at)
    return {"text": excerpt(k.text, 260), "kind": kind[1], "kind_tone": kind[4], "tagged": tagged,
            "under": next((under[a] for a in k.about if a in under), ""), "told_word": word,
            "told_by": who(look, told), "tag": tag, "tone": tone, "also": list(also.values())[:3], "when": when,
            "warn": warn, "origin": render.href(Ref("event", str(k.sources[0] if k.sources else k.id), ""))}


def counts_of(look: Look, got: Mapping[str, Sequence[Any]]) -> list[tuple[int, str, str]]:
    """Les chiffres de l'onglet : combien de chaque sorte, puis combien chacun en a dit ou montré (le plus d'abord) —
    jamais « pour X seulement » : ce que la règle de sa mémoire permet ne se dit pas en un mot (ADR 0358)."""
    out = [(len(got[kind]), one if len(got[kind]) < 2 else many, "")
           for kind, one, many, *_rest in LISTS]
    said: Counter[tuple[str, str]] = Counter()
    for items in got.values():
        for k in items:
            word, told = tellers(look, k.told_by)
            for person in told:
                said[(word, person)] += 1
    for (word, person), n in said.most_common(4):
        verb = word.split()[0] + ("s" if n > 1 else "")
        out.append((n, f"{verb} par {name_of(look, person)}", "ce qu'elle tient de chacun"))
    return out


def overview(look: Look, known_: Known, got: Mapping[str, Sequence[Any]], under: Mapping[str, str]) -> list[dict[str, Any]]:
    """Les trois éléments les plus récents, toutes sortes mêlées, chacun avec sa sorte en étiquette."""
    latest = sorted((k for items in got.values() for k in items), key=lambda k: -k.id)[:LATEST]
    return [item(look, known_, k, under, tagged=True) for k in latest]


def lists(look: Look, known_: Known, got: Mapping[str, Sequence[Any]], under: Mapping[str, str],
          query_: Mapping[str, str]) -> list[dict[str, Any]]:
    """Ses trois listes, chacune paginée à part (``page_souvenirs``…)."""
    out = []
    for kind, _one, _many, title, _tone, param, size in LISTS:
        items = list(got[kind])
        raw = str(query_.get(param, "1"))
        number = max(1, int(raw)) if raw.isdigit() and len(raw) < 6 else 1
        pages = max(1, -(-len(items) // size))
        number = min(number, pages)
        shown = items[(number - 1) * size:number * size]
        pager = render.pager_ctx(Pager(param, number, size, len(items)), dict(query_)) if len(items) > size else None
        out.append({"kind": kind, "title": title, "count": len(items),
                    "entries": [item(look, known_, k, under) for k in shown], "pager": pager})
    return out


__all__ = ["LATEST", "LISTS", "counts_of", "item", "lists", "overview", "per_key", "read"]
