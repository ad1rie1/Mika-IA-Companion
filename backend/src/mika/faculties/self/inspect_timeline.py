"""Huit semaines de repères encore lisibles. Rien n’est archivé en dehors des sources de Mika."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from mika.contracts import projects as projects_c
from mika.contracts import self_ as c
from mika.faculties.self.inner import personal_sources, shared_with
from mika.faculties.self.lines import changes_from
from mika.kernel.clock import instant
from mika.kernel.frame import Frame
from mika.kernel.inspect import Badge, Block, Column, Fields, InspectContext, Ref, Table, When, paginate
from mika.vocab.lineage import without_whom
from mika.vocab.privacy import Sensitivity

WEEKS = 8
AXES = ("atelier", "interieur", "projets")
CLOSURES = 200
CHANGES = 80


@dataclass(frozen=True, slots=True)
class Milestone:
    at: int
    seq: int
    kind: Badge
    title: str
    detail: str = ""
    before: str = ""
    link: Ref | None = None
    work: int = 0
    experiment: int = 0
    reviewed: tuple[int, ...] = ()
    section: str = ""


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _projects(frame: Frame, ctx: InspectContext, since: int, points: list[Milestone]) -> bool:
    """Seuls les titres actuels de projets à elle. Les demandes, rapports et preuves restent dans la fiche."""
    live = {p.id: p for p in frame.get(projects_c.LIVE) if p.authority == projects_c.SELF}
    if not live:
        return False
    closures = ctx.store.latest([projects_c.OBJECTIVE_CLOSED.name], CLOSURES + 1, before=frame.seq + 1)
    events = []
    ids = {p.id for p in live.values() if max(p.created_at, p.last_run_at) >= since}
    for e in closures[:CLOSURES]:
        if e.at < since:
            continue
        d = projects_c.ObjectiveClosed.model_validate_json(e.data)
        if d.project not in live or d.status not in (projects_c.DONE, projects_c.BLOCKED):
            continue
        status = frame.get(projects_c.OBJECTIVE_STATUS((d.project, d.objective)))
        if not status or status == projects_c.DROPPED:
            continue
        events.append((e, d))
        ids.add(d.project)
    names = ctx.store.content([live[i].title_ref for i in sorted(ids)]) if ids else {}
    for i in sorted(ids):
        p = live[i]
        if title := names.get(p.title_ref):
            link = Ref("subject", f"project/{i}", "Voir le projet")
            points.append(Milestone(p.created_at, i, Badge("Projet créé", "ok", "projets"), title, link=link))
            if p.last_run_at:
                points.append(Milestone(p.last_run_at, i, Badge("Dernière exécution", "ok", "projets"), title,
                                        link=link))
    for e, d in events:
        if title := names.get(live[d.project].title_ref):
            done = d.status == projects_c.DONE
            badge = Badge("Objectif terminé" if done else "Objectif bloqué", "ok" if done else "warn", "projets")
            points.append(Milestone(e.at, e.seq, badge, title, f"Objectif nº {d.objective}",
                                    link=Ref("subject", f"project/{d.project}", "Voir le projet")))
    return len(closures) > CLOSURES and closures[-1].at >= since


def versions(works: Sequence[c.AspirationRef], keeper: str, stories: Mapping[int, c.InnerNarrated],
             ctx: InspectContext, frame: Frame) -> dict[int, str]:
    """Seulement les anciennes versions reliées par le moteur à un fil encore autorisé."""
    refs = {}
    for a in works:
        for i in a.previous:
            d = stories.get(i)
            if (not d or d.keeper != keeper or not d.aspiration or not d.aim or not d.aim.ref
                    or not set(d.lineage.sources) <= set(a.lineage.sources)):
                continue
            anchors = d.aspiration.sources or (a.inspiration.sources if a.inspiration else ())
            if personal_sources(anchors, d.lineage, keeper, (), ctx.store, frame):
                refs[i] = d.aim.ref
    return refs


def timeline(frame: Frame, ctx: InspectContext, points: list[Milestone], keeper: str) -> list[Block]:
    """Les totaux hebdomadaires précèdent la pagination. Les semaines commencent le lundi en heure locale."""
    now = frame.local()
    first = _monday(now.date()) - timedelta(weeks=WEEKS - 1)
    since = instant(datetime.combine(first, time.min, tzinfo=now.tzinfo))
    clipped = _projects(frame, ctx, since, points)
    changes = changes_from(ctx.store, since, CHANGES + 1)
    for change in changes[:CHANGES]:
        if not without_whom(change.lineage, Sensitivity.PERSONAL):
            continue
        if change.sensitivity and not (keeper and shared_with(change.lineage, keeper, frame)):
            continue
        points.append(Milestone(change.at, change.item, Badge("Avis révisé", "info", "interieur"),
                                change.text, before=change.was_text, section="avis"))

    weeks = [(first + timedelta(weeks=i)).isoformat() for i in range(WEEKS)]
    week = ctx.param("semaine")
    week = week if week in weeks else ""
    axis = ctx.param("axe")
    axis = axis if axis in AXES else ""
    totals: Counter[tuple[str, str]] = Counter()
    rows = []
    for m in sorted(points, key=lambda x: (x.at, x.seq), reverse=True):
        if not since <= m.at <= frame.now or (axis and m.kind.key != axis):
            continue
        local = frame.local(m.at)
        monday = _monday(local.date()).isoformat()
        totals[monday, m.kind.key] += 1
        if not week or monday == week:
            rows.append((When(m.at), m.kind, m.title, m.detail, m.before, " ".join(map(str, m.reviewed)),
                         m.link, str(m.work or ""), str(m.experiment or ""), local.date().isoformat(),
                         local.strftime("%H:%M"), m.section))
    page, pager = paginate(rows, ctx.pager("page_frise", size=10, max_size=25))
    columns = tuple(Column(k, detail=k not in {"quand", "étape", "sujet"}) for k in (
        "quand", "étape", "sujet", "détail", "avant", "bilans relus", "fiche", "fil", "essai", "jour", "heure", "section"))
    limited = (clipped and axis in ("", "projets")) or (len(changes) > CHANGES and axis in ("", "interieur"))
    return [
        Fields((("semaine", week), ("axe", axis), ("fin", now.date().isoformat()), ("limite", "oui" if limited else "")),
               title="Période de la frise"),
        Table(("lundi", *AXES), tuple((w, *(totals[w, k] for k in AXES)) for w in weeks),
              title="Repères par semaine"),
        Table(columns, tuple(page), title="Frise d’évolution", pager=pager,
              empty="Aucun repère visible pour cette période."),
    ]
