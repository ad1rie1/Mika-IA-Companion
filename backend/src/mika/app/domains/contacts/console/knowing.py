"""Ce qu'elle sait d'une personne qu'elle connaît seulement, sur sa fiche de l'annuaire (ADR 0359).

Lu par la seule porte de sa mémoire (``contracts.memory.KNOWLEDGE``), sur toutes les clés du registre de la personne
(``identity.KEYS`` de sa racine) : ses souvenirs, ses croyances, les moments de sa vie, seulement ceux qui sont
actifs, et sans les croyances qui disent un lien de son entourage (ADR 0358 : une phrase, un seul endroit — elles sont
dans « L'entourage »). Chaque élément dit sous quelle clé il est né (« sous »), qui l'a dit — « montré par » la
personne d'un téléphone, jamais « dit par » l'expéditeur (ADR 0120), avec la mise en garde « Lu sur le téléphone de … :
jamais dit comme les mots de X » —, sa sensibilité, qui d'autre il concerne, quand, et où lire son origine. Réunir des
clés n'ouvre rien : chacun reste à qui le lui a confié ou montré. Le mot se choisit par personne, comme sur la fiche
d'une personne (``knowledge.tellers``) : « montré par » qui avait le téléphone où l'expéditeur a été vu (l'annuaire le
sait : ``known.owners_of``), « dit par » qui le lui a dit lui-même.

Après les moments de sa vie, ce qu'elle a promis à son sujet et ce qu'elle en a menti, chacun seulement s'il y en a
(``extras``) : ils ne comptent pas dans ses chiffres, qui restent ceux de ce qu'elle sait.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import or_

from mika.app.domains.contacts.console.keys import names
from mika.app.domains.contacts.console.known import Known, memo
from mika.app.handmade import Look, excerpt
from mika.app.handmade.person.knowledge import circle_said, known, name_of, tellers, who
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.faculties.memory.inspect import SENSITIVITY_FR, STATUS_FR
from mika.inspector import render
from mika.kernel.inspect import Pager, Ref
from mika.vocab.people import is_identifiable
from mika.vocab.words import elided

#: ses listes, dans l'ordre de la page : (sorte, son mot au singulier et au pluriel, le titre de sa carte, la teinte
#: de son étiquette, son paramètre de page, combien par page)
LISTS = (
    (memory_c.EPISODE_MEMORY, "souvenir", "souvenirs", "Ses souvenirs", "info", "page_souvenirs", 5),
    (memory_c.BELIEF, "croyance", "croyances", "Ce qu'elle croit", "", "page_croyances", 3),
    (memory_c.EVENT, "moment de sa vie", "moments de sa vie", "Les moments de sa vie", "ok", "page_moments", 3),
)
#: après elles, ce qui n'est pas ce qu'elle sait d'elle : (sorte, son mot, le titre de sa carte, son paramètre de page,
#: combien par page) — seulement s'il y en a
PROMISES, LIES = memory_c.PROMISE, "lies"
EXTRAS = ((PROMISES, "promesse", "Ses promesses", "page_promesses", 3),
          (LIES, "mensonge", "Ce qu'elle a menti", "page_mensonges", 3))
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
        # son avis sur la personne n'est pas ce qu'elle croit d'elle : il aura sa place à part (ADR 0361)
        out.append(memory_c.not_own(v.c.origin))
        tied = tuple(circle_said(look, known_.root))
        if tied:
            out.append(v.c.id.not_in(tied))
    return tuple(out)


def read(look: Look, known_: Known) -> dict[str, list[Any]]:
    """Ses éléments actifs, par sorte, du plus récent au plus ancien — une fois par rendu."""
    return memo(look.ui, ("read", known_.root, known_.held),
                lambda: {kind: known(look, _clauses(look, known_, kind), READ) for kind, *_rest in LISTS})


def extras(look: Look, known_: Known) -> dict[str, list[Any]]:
    """Ce qu'elle a promis à son sujet (toutes, tenues ou non) et ce qu'elle en a menti, du plus récent au plus
    ancien : ni l'un ni l'autre n'est ce qu'elle sait d'elle."""
    v = memory_c.KNOWLEDGE
    about = memory_c.concerning(v, known_.mine)
    return {PROMISES: known(look, (v.c.kind == memory_c.PROMISE, about), READ),
            LIES: known(look, (v.c.kind == memory_c.EPISODE_MEMORY, v.c.origin == memory_c.LIED, about), READ)}


def per_key(known_: Known, got: Mapping[str, Sequence[Any]]) -> dict[str, int]:
    """Combien des éléments que ses chiffres comptent (``read`` : actifs, sans les croyances de son entourage ni ce
    qu'elle a menti) concernent chacune de ses clés (« dans sa mémoire 5 »)."""
    mine = set(known_.mine)
    out: Counter[str] = Counter()
    for items in got.values():
        for k in items:
            out.update(set(k.about) & mine)
    return dict(out)


def item(look: Look, known_: Known, k: Any, under: Mapping[str, str], *, tagged: bool = False,
         kind_word: str = "") -> dict[str, Any]:
    """Un élément de sa mémoire, dessiné comme la maquette : sous quelle clé, qui l'a dit ou montré, sa sensibilité,
    qui d'autre il concerne, quand, la mise en garde d'un téléphone, et où lire son origine. Une promesse dit à qui
    et son état ; un mensonge, à qui."""
    tag, tone = ("secret", "danger") if k.secret else (SENSITIVITY_FR.get(k.sensitivity, ""), "")
    told = tellers(look, k.told_by)
    name = known_.sheet.name or "cette personne"
    warn = ""
    if any(word == "montré par" for word, _people in told):
        shown = names([name_of(look, t) for word, people in told if word == "montré par" for t in people])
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
    dated = k.kind in (memory_c.EVENT, memory_c.PROMISE) and k.due
    when = look.day(k.due, all_day=True) if dated else look.ago(k.born_at)
    promise = k.kind == memory_c.PROMISE
    to = [k.recipient] if promise and k.recipient else list(k.heard_by) if not promise and kind_word else []
    return {"text": excerpt(k.text, 260), "kind": kind_word or kind[1], "kind_tone": kind[4], "tagged": tagged,
            "under": next((under[a] for a in k.about if a in under), ""),
            "told": [{"word": word, "people": who(look, people)} for word, people in told],
            "to": who(look, [look.frame.get(identity_c.KNOWN(t)) or t for t in to if t]),
            "status": STATUS_FR.get(k.status, "") if promise else "",
            "tag": tag, "tone": tone, "also": list(also.values())[:3], "when": when, "when_word": "pour" if dated
            and promise else "quand", "warn": warn,
            "origin": render.href(Ref("event", str(k.sources[0] if k.sources else k.id), ""))}


def counts_of(look: Look, got: Mapping[str, Sequence[Any]]) -> list[tuple[int, str, str]]:
    """Les chiffres de l'onglet : combien de chaque sorte, puis combien chacun en a dit ou montré (le plus d'abord) —
    jamais « pour X seulement » : ce que la règle de sa mémoire permet ne se dit pas en un mot (ADR 0358)."""
    out = [(len(got[kind]), one if len(got[kind]) < 2 else many, "")
           for kind, one, many, *_rest in LISTS]
    said: Counter[tuple[str, str]] = Counter()
    for items in got.values():
        for k in items:
            for word, people in tellers(look, k.told_by):
                for person in people:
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
          query_: Mapping[str, str], more: Mapping[str, Sequence[Any]] | None = None) -> list[dict[str, Any]]:
    """Ses trois listes, puis — ``more`` (``extras``), seulement s'il y en a — ses promesses et ce qu'elle en a menti,
    chacune paginée à part (``page_souvenirs``…)."""
    out = [_card(look, known_, kind, list(got[kind]), title, param, size, under, query_)
           for kind, _one, _many, title, _tone, param, size in LISTS]
    for kind, word, title, param, size in EXTRAS:
        items = list((more or {}).get(kind, ()))
        if items:
            out.append(_card(look, known_, kind, items, title, param, size, under, query_, word))
    return out


def _card(look: Look, known_: Known, kind: str, items: Sequence[Any], title: str, param: str, size: int,
          under: Mapping[str, str], query_: Mapping[str, str], word: str = "") -> dict[str, Any]:
    raw = str(query_.get(param, "1"))
    number = max(1, int(raw)) if raw.isdigit() and len(raw) < 6 else 1
    number = min(number, max(1, -(-len(items) // size)))
    shown = items[(number - 1) * size:number * size]
    pager = render.pager_ctx(Pager(param, number, size, len(items)), dict(query_)) if len(items) > size else None
    return {"kind": kind, "title": title, "count": len(items),
            "entries": [item(look, known_, k, under, kind_word=word) for k in shown], "pager": pager}


__all__ = ["EXTRAS", "LATEST", "LIES", "LISTS", "PROMISES", "counts_of", "extras", "item", "lists", "overview",
           "per_key", "read"]
