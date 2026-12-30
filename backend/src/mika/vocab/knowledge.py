"""Une ligne de ce qu'elle sait, telle que les autres facultés la lisent (les vues de ``contracts.memory`` :
``KNOWLEDGE_VIEW``, ``FORMER_VIEW``), et ce qu'elle exige pour se redire (sa filiation).

Lire ce qu'elle sait ne donne pas le droit de le redire : chaque ligne porte sa ``lineage``, et le texte qu'on en
tire (un portrait, un rêve, une pensée) la garde ou la vérifie avec ``vocab.lineage.admits`` — jamais avec un filtre
refait à la main sur ``secret`` ou ``told_by``.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from mika.vocab.lineage import Lineage, Requirement, Restriction
from mika.vocab.phrasebook import family, phrase
from mika.vocab.privacy import Sensitivity, Verdict


def keys(raw: Any) -> tuple[str, ...]:
    """Une colonne JSON de clés (« [] » si vide ou illisible)."""
    try:
        got = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return ()
    return tuple(str(x) for x in got) if isinstance(got, list) else ()


def _ints(raw: Any) -> tuple[int, ...]:
    try:
        got = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return ()
    return tuple(int(x) for x in got if isinstance(x, int | str) and str(x).lstrip("-").isdigit()) \
        if isinstance(got, list) else ()


@dataclass(frozen=True, slots=True)
class Known:
    id: int
    kind: str
    text: str
    about: tuple[str, ...]
    sensitivity: int
    importance: float
    confidence: float | None
    origin: str | None
    source: str | None
    emotion: str | None
    born_at: int
    touched_at: int
    status: str
    recipient: str | None
    due: int | None
    sources: tuple[int, ...]
    told_by: tuple[str, ...]
    heard_by: tuple[str, ...]
    secret: bool
    #: 1 : une note sur elle ; 2 : ce qui la définit (un goût, un avis)
    about_self: int
    between_us: bool
    knowledge_kind: str
    holder: str | None
    lineage: Lineage


def lineage_of(item: int, about: tuple[str, ...], sensitivity: int, *, told_by: tuple[str, ...] = (),
               heard_by: tuple[str, ...] = (), secret: bool = False, holder: str | None = None,
               constraints: tuple[Restriction, ...] = (), internal_only: bool = False) -> Lineage:
    """Ce qu'exige un élément pour se redire — la règle de sa mémoire (``memory.hearing.verdict_of``) : ce qu'elle ne
    garde que pour elle, jamais ; ce qu'elle a repensé, ce que permettait chacune de ses sources ; le reste, ses
    personnes (le porteur d'un avis compris), qui le lui a confié et qui l'a entendu."""
    if internal_only:
        return Lineage(sources=(item,), internal_only=True)
    if constraints:
        reqs = tuple(Requirement(item=item, any_of=(Restriction(
            about=r.about, told_by=r.told_by, heard_by=r.heard_by, sensitivity=max(int(r.sensitivity), sensitivity),
            secret=r.secret),)) for r in constraints)
        return Lineage(sources=(item,), requirements=reqs)
    subjects = tuple(sorted({*about, *([holder] if holder else [])}))
    return Lineage(sources=(item,), requirements=(Requirement(item=item, any_of=(Restriction(
        about=subjects, told_by=told_by, heard_by=heard_by, sensitivity=sensitivity, secret=secret),)),))


def known_of(row: Mapping[str, Any]) -> Known:
    """Une ligne d'une vue de ce qu'elle sait (``KNOWN_COLUMNS``, en dictionnaire)."""
    item = int(row["id"])
    about, told_by, heard_by = keys(row.get("about")), keys(row.get("told_by")), keys(row.get("heard_by"))
    sensitivity, secret, holder = int(row.get("sensitivity") or 0), bool(row.get("secret")), row.get("holder")
    try:
        constraints = tuple(Restriction.model_validate(v) for v in json.loads(row.get("constraints") or "[]"))
    except ValueError:
        constraints = (Restriction(sensitivity=3, secret=True),)  # illisible : rien ne s'ouvre
    sources = _ints(row.get("sources"))
    lineage = lineage_of(item, about, sensitivity, told_by=told_by, heard_by=heard_by, secret=secret, holder=holder,
                         constraints=constraints, internal_only=bool(row.get("internal_only")))
    if row.get("secret_from") == "inner":
        # Contrairement aux messages d’une extraction, ces sources sont elles-mêmes des éléments révocables.
        lineage = lineage.model_copy(update={"sources": tuple(dict.fromkeys((item, *sources)))})
    return Known(
        id=item, kind=str(row["kind"]), text=str(row.get("text") or ""), about=about, sensitivity=sensitivity,
        importance=float(row.get("importance") or 0.0),
        confidence=None if row.get("confidence") is None else float(row["confidence"]), origin=row.get("origin"),
        source=row.get("source"), emotion=row.get("emotion"), born_at=int(row.get("born_at") or 0),
        touched_at=int(row.get("touched_at") or 0), status=str(row.get("status") or ""),
        recipient=row.get("recipient"), due=None if row.get("due") is None else int(row["due"]),
        sources=sources, told_by=told_by, heard_by=heard_by, secret=secret,
        about_self=int(row.get("about_self") or 0), between_us=bool(row.get("between_us")),
        knowledge_kind=str(row.get("knowledge_kind") or "claim"), holder=holder,
        lineage=lineage)


def _said(keys: Sequence[str], names: Mapping[str, str]) -> tuple[str, bool]:
    """« Alice », « Alice et Bob », « Alice, Bob et Carol » ; et si c'est un pluriel."""
    shown = [names.get(k, k) for k in keys]
    if len(shown) <= 1:
        return (shown[0] if shown else phrase("memory.names.someone")), False
    return phrase("memory.names.and", others=", ".join(shown[:-1]), last=shown[-1]), True


def caution(verdict: Verdict, names: Mapping[str, str], *, own: bool = False) -> str:
    """L'étiquette qui lui dit d'arbitrer une ligne de ce qu'elle sait, une fois le verdict rendu (rien sous le
    personnel, rien sur ce qu'on lui a dit soi-même) : elle nomme qui l'a confié, ou qui cela touche. Toute ligne
    de sa mémoire dite au modèle la porte — ``memory_search``, le rappel, la fiche d'un contact : la même mise en
    garde partout (ADR 0351). Son avis sur quelqu'un (``own``, ADR 0361) n'est à personne d'autre : ni « Bastien te
    l'a dit », ni « ne le répète pas » là où le verdict l'admet — de qui il est né, seulement."""
    if not verdict.ok or not verdict.others or verdict.level < Sensitivity.PERSONAL:
        return ""
    if own:
        return phrase("memory.tag.own_from", who=_said(verdict.tellers, names)[0]) if verdict.tellers else ""
    if verdict.tellers:
        who, many = _said(verdict.tellers, names)
        if verdict.level >= Sensitivity.CONFIDENCE:
            return phrase("memory.tag.confided_many", who=who) if many else phrase("memory.tag.confided_one", who=who)
        return phrase("memory.tag.private_many", who=who) if many else phrase("memory.tag.private_one", who=who)
    who, _many = _said(verdict.others, names)
    if verdict.level >= Sensitivity.CONFIDENCE:
        return phrase("memory.tag.touches_close", who=who)
    return phrase("memory.tag.touches", who=who)


def nature_label(knowledge_kind: str, holder: str = "") -> str:
    """Ce qu'est une croyance, en mots : un fait, une hypothèse, l'avis de quelqu'un (``holder`` : son nom)."""
    labels = family("memory.recall.nature")
    nature = labels.get(knowledge_kind, labels["claim"])
    return phrase("memory.recall.viewpoint", nature=nature, holder=holder) if holder else nature


def knowns(rows: Iterable[Sequence[Any]], columns: Sequence[str]) -> list[Known]:
    """Les lignes d'une requête sur une vue de ce qu'elle sait (``contracts.memory.select_known``), dans l'ordre."""
    return [known_of(dict(zip(columns, r, strict=True))) for r in rows]
