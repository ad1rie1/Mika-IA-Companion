"""Ce qu’elle a fait pour elle-même en dehors d’une aspiration (ADR 0450)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from mika.contracts import projects as projects_c
from mika.contracts import self_ as c
from mika.faculties.self.faculty import SELF, SelfState
from mika.faculties.self.records import Encounter, WorkMemory
from mika.faculties.self.studies import Source, books_from
from mika.vocab.lineage import Lineage
from mika.vocab.privacy import Sensitivity


@SELF.fact(c.ENCOUNTERS)
def _pending(s: SelfState, cx) -> tuple[Encounter, ...]:
    return s.encounters


def _keep(s: SelfState, new: Encounter) -> SelfState:
    # Seul le dernier bilan d'un objectif peut encore être confirmé.
    others = (x for x in s.encounters if not new.project
              or (x.project, x.objective) != (new.project, new.objective))
    return replace(s, encounters=(*others, new)[-12:])


def explored(s: SelfState, e: Any) -> SelfState:
    """Après acceptation du bilan par le parcours, et une seule fois par document."""
    d = e.data
    if (d.about or d.direction not in ("pursue", "settle") or d.result.level > Sensitivity.ANODYNE
            or not all(d.goal < seq < e.seq and key for seq, key in d.readings)):
        return s
    return _keep(s, Encounter(e.seq, e.at, d.result.ref, goal=d.goal, readings=d.readings))


@SELF.reducer(projects_c.OBJECTIVE_CLOSED)
def _completed(s: SelfState, e, cx) -> SelfState:
    d = e.data
    if (not d.independent or d.status != projects_c.DONE or d.authority != projects_c.SELF
            or d.mode != projects_c.PERSONA or d.owner or d.about or d.read_about or d.trial_commit
            or d.sensitivity or not d.result or not d.result.ref or d.result.level > Sensitivity.PERSONAL):
        return s
    return _keep(s, Encounter(e.seq, e.at, d.result.ref, project=d.project, objective=d.objective))


def reviewed(s: SelfState, event: Any) -> tuple[WorkMemory, ...]:
    """Seulement les bilans que le récit a pu vérifier et réellement présenter, dans son cercle."""
    d = event.data
    if not d.personal_reports or not d.keeper or d.keeper not in d.about:
        return ()
    circle = c.own_circle(d.keeper)
    if circle not in d.lineage.requirements or not set(d.personal_reports) <= set(d.encounters_seen):
        return ()
    work = []
    for x in s.encounters:
        if x.id not in d.personal_reports or not 0 < x.id < event.seq or x.at > event.at:
            continue
        documents = tuple(key for _, key in x.readings)
        pieces = (f"closing:{x.id}",) if x.project else tuple(f"document:{key}" for key in documents)
        work.append(WorkMemory(x.id, "project" if x.project else "reading", pieces, "", x.result, "", (),
                               Lineage(requirements=(circle,)), (d.keeper,), documents=documents, at=x.at, encounter=x))
    return tuple(work)


def available(x: Encounter, view: Any) -> bool:
    if x.at > view.now:
        return False
    if x.project:
        return view.get(projects_c.PERSONAL_RESULT((x.project, x.objective, x.at))) == x.result
    return any(i.follow and not i.about and (step := i.latest) and step.goal == x.goal
               and step.at == x.at and step.result_ref == x.result and step.readings == x.readings
               and not step.withdrawal_readings for i in view.get(c.INTERESTS))


def report(x: Encounter, store: Any) -> str:
    """Vérifier la pièce originale, sans introduire de contenu extérieur dans le récit."""
    if x.readings:
        books = books_from((Source(x.goal, *pair) for pair in x.readings), store)
        if len(books) != len(x.readings) or not all(b.excerpt(store).strip() for b in books):
            return ""
    return (store.content([x.result]).get(x.result) or "").strip()[:600]


def confirmed(archive: tuple[WorkMemory, ...], ids: tuple[int, ...], view: Any, store: Any = None) -> bool:
    """L’autorité du projet ou de la lecture reste nécessaire après la relecture."""
    if not ids:
        return True
    reports = {w.id: w.encounter for w in archive if w.encounter and w.id in ids}
    return len(reports) == len(ids) and all(available(x, view) and (store is None or report(x, store))
                                            for x in reports.values())
