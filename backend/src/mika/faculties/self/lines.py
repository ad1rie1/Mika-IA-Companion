"""Ce qu'elle sait d'elle et ce qui la passionne, dit en mots (ADR 0088, 0089) : des tendances, jamais une obligation
ni un nombre. Sans section ni réducteur : le récit (``narrative``) et « CE QUE TU SAIS DE TOI » (``model``) les
disent pareil, et l'ordre de leurs sections ne dépend pas de qui importe ce module."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select

from mika.contracts import memory as memory_c
from mika.contracts import self_ as c
from mika.faculties.self.faculty import SelfState
from mika.vocab.interests import ASLEEP, PERSONA, VIVID, InterestView, subject_of
from mika.vocab.knowledge import keys
from mika.vocab.lineage import Lineage, requirement
from mika.vocab.phrasebook import phrase

#: ce qu'elle sait d'elle, dit en mots (des tendances, jamais une obligation ni un nombre)
KNOWN_LINES: dict[str, Callable[[], str]] = {
    c.PROMISES_KEPT: lambda: phrase("self.knows.promises_kept"),
    c.PROMISES_SLIP: lambda: phrase("self.knows.promises_slip"),
    c.FINISHING_DONE: lambda: phrase("self.knows.finishing_done"),
    c.FINISHING_STRUGGLE: lambda: phrase("self.knows.finishing_struggle"),
    c.FORESIGHT_RIGHT: lambda: phrase("self.knows.foresight_right"),
    c.FORESIGHT_OFF: lambda: phrase("self.knows.foresight_off"),
}

#: ses centres d'intérêt dits dans son prompt : les plus vifs, ceux de sa persona qui se sont endormis — au plus tant
PASSIONS_SHOWN = 2


def interest_labels(views: Sequence[InterestView], store: Any) -> dict[str, str]:
    """Les sujets des intérêts vécus. Leur texte disparaît avec la personne qui les a inspirés."""
    refs = {i.key: i.label_ref for i in views if not i.line and i.label_ref}
    texts = store.content(list(refs.values())) if store is not None and refs else {}
    return {k: texts[r] for k, r in refs.items() if texts.get(r)}


def passion_lines(views: Sequence[InterestView], labels: Mapping[str, str]) -> list[str]:
    """Des indices d’activité sur ses intérêts. Le temps écoulé ne suffit pas à lui attribuer un goût."""
    def subject(i: InterestView) -> str:
        return subject_of(i.line) if i.line else labels.get(i.key, "")

    vivid = [x for x in (subject(i) for i in views if i.level == VIVID and i.follow) if x][:PASSIONS_SHOWN]
    asleep = [x for x in (subject(i) for i in views if i.follow and i.level == ASLEEP and i.origin == PERSONA) if x][
        :PASSIONS_SHOWN]
    lines = [phrase("self.knows.passion", subjects=", ".join(vivid))] if vivid else []
    return lines + ([phrase("self.knows.asleep", subjects=", ".join(asleep))] if asleep else [])


def journey(s: SelfState, since: int, *, until: int | None = None) -> list[tuple[int, str, str]]:
    """Inflexions sur des thèmes de la persona, sans citer ses notes. Une nuit en retard ignore le lendemain."""
    pairs = []
    for i in s.interests.values():
        if i.origin != PERSONA or i.about or not i.line or not i.path:
            continue
        path = i.path if until is None else tuple(step for step in i.path if step.at < until)
        if not path:
            continue
        last = path[-1]
        if last.at <= since:
            continue
        if last.change == "confirm":
            key = "confirmed"
        elif last.change in ("withdraw", "revise") or last.direction in ("pause", "drop"):
            key = "reconsidered"
        elif len(path) >= 2 and last.day != path[-2].day:
            key = "returned"
        else:
            continue
        pairs.append((last.at, key, subject_of(i.line)))
    return sorted(pairs, reverse=True)[:2]


@dataclass(frozen=True, slots=True)
class Change:
    """Un changement d'avis sur elle-même (memory_self_changes) : ce qu'elle pensait, ce qu'elle pense."""

    was: int
    was_text: str
    item: int
    text: str
    at: int
    sensitivity: int
    lineage: Lineage


def changes_from(store: Any, since: int, limit: int) -> list[Change]:
    """La conversation et les deux récits relisent les mêmes droits, séparément pour chaque version."""
    v = memory_c.SELF_CHANGES
    rows = store.query_mind(select(*(v.c[n] for n in memory_c.SELF_CHANGES_COLUMNS))
                            .where(v.c.changed_at >= since)
                            .order_by(v.c.changed_at.desc(), v.c.item.desc(), v.c.was.desc()).limit(limit))
    out = []
    for row in rows:
        d = dict(zip(memory_c.SELF_CHANGES_COLUMNS, row, strict=True))
        if not d["was_text"] or not d["text"]:
            continue
        was, item = int(d["was"]), int(d["item"])
        inherited = (int(i) for i in (*keys(d["was_context"]), *keys(d["context"])) if i.isdecimal())
        lineage = Lineage(sources=tuple(dict.fromkeys((was, item, *inherited))), requirements=(
            requirement(was, keys(d["was_about"]), int(d["was_level"]), secret=bool(d["was_secret"]),
                        told_by=keys(d["was_told_by"])),
            requirement(item, keys(d["about"]), int(d["level"]), secret=bool(d["now_secret"]),
                        told_by=keys(d["told_by"]))))
        out.append(Change(was, str(d["was_text"]), item, str(d["text"]), int(d["changed_at"]),
                          int(d["sensitivity"]), lineage))
    return out
