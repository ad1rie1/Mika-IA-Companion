"""L'atelier retient pourquoi, le tirage des buts ne voit que des sujets qu'il connaissait déjà (ADR 0429)."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from mika.contracts import goals as goals_c
from mika.contracts import identity as identity_c
from mika.contracts import mcp as mcp_c
from mika.contracts import projects as projects_c
from mika.contracts import rss as rss_c
from mika.contracts import self_ as c
from mika.contracts import social as social_c
from mika.contracts import web as web_c
from mika.faculties.self.faculty import SELF, SelfState
from mika.faculties.self.inner import keeper_of, shared_with
from mika.faculties.self.params import params
from mika.faculties.self.studies import Source
from mika.kernel.clock import DAY
from mika.kernel.prompt import cited
from mika.vocab.episodes import goal_target
from mika.vocab.interests import INTEREST_SOURCE, subject_of, topic_key
from mika.vocab.privacy import Sensitivity


@dataclass(frozen=True, slots=True)
class Topic:
    key: int
    title: str
    searchable: bool = True
    local: bool = False


def topics(frame: Any, ports: Any) -> tuple[Topic, ...]:
    """Pas de requête libre. Ce sont les intitulés dont dispose déjà le processus des buts."""
    local = ports.get("workshop") is not None and frame.get(projects_c.CAN_UNDERTAKE)
    options = frame.get(goals_c.LOCAL_TOPICS if local else goals_c.RESEARCH_TOPICS)
    if not options:
        return ()
    searchable = bool(ports.get("feeds") and frame.get(rss_c.HEADLINES))
    if not searchable and frame.get(web_c.AVAILABLE):
        searchable = web_c.can_research(ports.get("mcp"))
    if not local and not searchable:
        return ()
    store = ports["store"]
    pending = frame.get(c.REQUESTED_TOPICS)
    refs = [i.label_ref for i in options if i.label_ref]
    labels = store.content(refs) if refs else {}
    result = []
    for interest in options:
        label = interest.line or labels.get(interest.label_ref)
        if not label or interest.topic in pending:
            continue
        result.append(Topic(interest.topic, cited(subject_of(label), 100, note=False), searchable, local))
        if len(result) == 12:
            break
    return tuple(result)


def current(view: Any, q: c.Inquiry) -> bool:
    """Le sujet doit encore être le même quand le bilan revient et quand il est relu."""
    if q.project_trial and q.project:
        if result := q.outcome:
            proof = view.get(projects_c.TRIAL_RESULT((q.project, result.objective)))
            if (proof[:3] != (goal_target(q.goal), result.status, result.result)
                    or result.commit and proof[3:] != (result.commit,)):
                return False
        elif view.get(projects_c.STATUS(q.project)) == projects_c.ARCHIVED:
            return False
    if q.local:
        return bool(q.readings) and all(Source(q.goal, seq, key).available(view) for seq, key in q.readings)
    # Entre les séances, inner retire déjà toute aspiration dont une source est démentie.
    return any(i.topic == q.topic and not i.about and i.follow
               and (q.project_trial or not i.latest or not q.goal or i.latest.goal <= q.goal) for i in view.get(c.INTERESTS))


_READS = [identity_c.OWNERS, identity_c.PERSON, identity_c.PRESUMED, social_c.CLOSENESS,
          c.INTERESTS, projects_c.STATUS, projects_c.TRIAL_RESULT]


def _pending(s: SelfState, cx) -> tuple[c.Inquiry, ...]:
    inner, view = s.inner, cx.facts
    if not any(a.inquiry for a in inner.aspirations) or keeper_of(view) != inner.keeper:
        return ()
    budget = params(cx.params).experiment_budget
    return tuple(q for a in inner.aspirations if (q := a.inquiry) and not q.ready
                 and a.active(cx.now) and cx.now < q.until and a.attempts <= a.limit(budget)
                 and current(view, q) and shared_with(a.lineage, inner.keeper, view))


@SELF.fact(c.REQUESTED_TOPICS, reads=_READS)
def requested(s: SelfState, cx) -> tuple[int, ...]:
    return tuple(q.topic for q in _pending(s, cx) if not q.goal)


@SELF.fact(c.PROJECT_TOPICS, reads=_READS)
def project_topics(s: SelfState, cx) -> tuple[int, ...]:
    return tuple(q.topic for q in _pending(s, cx) if not q.goal and q.project_trial)


@SELF.fact(c.PROJECT_PROPOSAL, reads=_READS)
def proposal(s: SelfState, cx, goal: int) -> str:
    """Uniquement à la séance choisie, tant qu’elle reste légitime et qu’aucun projet n’a pris le relais."""
    return next((q.objective for q in _pending(s, cx)
                 if goal and q.goal == goal and q.project_trial and not q.project), "")


@SELF.fact(c.AWAITED_PROJECTS, reads=_READS)
def project_steps(s: SelfState, cx) -> tuple[int, ...]:
    return tuple(q.goal for q in _pending(s, cx) if q.goal and q.project_trial)


@SELF.fact(c.AWAITED_READINGS, reads=_READS)
def awaited(s: SelfState, cx) -> tuple[int, ...]:
    return tuple(q.goal for q in _pending(s, cx) if q.goal and not q.project_trial)


def _update(s: SelfState, a: c.AspirationRef, q: c.Inquiry | None) -> SelfState:
    updated = replace(a, inquiry=q)
    return replace(s, inner=replace(s.inner, aspirations=tuple(
        updated if v == a else v for v in s.inner.aspirations)))


@SELF.reducer(c.INQUIRED)
def inquired(s: SelfState, e, cx) -> SelfState:
    d = e.data
    a = next((v for v in s.inner.aspirations if v.id == d.aspiration), None)
    if not (a and a.active(e.at) and not a.inquiry and not a.withheld and a.question and a.question != a.funded_question
            and a.question == d.question_ref
            and a.attempt and a.attempt == d.attempt and d.about == a.about and d.expectation.ref):
        return s
    if d.affinity_seen:
        life = s.inner.life.mark_affinity_seen(a, d.affinity_seen, e.seq)
        s = replace(s, inner=replace(s.inner, life=life))
    return _update(s, a, c.Inquiry(e.seq, d.topic, d.expectation.ref, d.voice, e.at + d.days * DAY,
                                   project_trial=d.project_trial, style_seen=s.inner.life.style_at(e.seq),
                                   objective=d.objective.ref if d.objective and d.objective.ref and d.project_trial
                                   and d.objective.level == Sensitivity.NONE else ""))


@SELF.reducer(goals_c.GOAL_OPENED)
def opened(s: SelfState, e, cx) -> SelfState:
    d = e.data
    valid = (d.bundles == ("goals", "projects") if d.project_trial else
             {"goals"} < set(d.bundles) <= {"goals", "rss", mcp_c.WEB_BUNDLE})
    if (d.reading_only == d.project_trial or d.details or d.address or d.origin != goals_c.FROM_INTEREST
            or d.authority != goals_c.SELF
            or d.kind != goals_c.EXPLORATION
            or d.owner or d.about or d.sensitivity or d.lineage or d.musing or not d.source.startswith(INTEREST_SOURCE)
            or not valid):
        return s
    item = s.interests.get(d.source.removeprefix(INTEREST_SOURCE))
    if item is None or item.about:
        return s
    topic = topic_key(item.key, item.born_seq)
    for a in s.inner.aspirations:
        q = a.inquiry
        if (q and not q.goal and q.project_trial == d.project_trial and q.topic == topic
                and q.id < e.seq and a.active(e.at) and e.at < q.until):
            return _update(s, a, replace(q, goal=e.seq))
    return s


@SELF.reducer(goals_c.GOAL_CLOSED)
def returned(s: SelfState, e, cx) -> SelfState:
    """Seule la séance ouverte après le choix compte. Un ancien document ne répond pas deux fois."""
    d = e.data
    a = next((a for a in s.inner.aspirations if a.inquiry and a.inquiry.goal == d.goal), None)
    if not a or not (q := a.inquiry) or not q.goal or q.ready:
        return s
    if q.project_trial:
        # La séance se ferme normalement après la création. Le projet continue indépendamment.
        return s if q.project else _update(s, a, None)
    item = s.interests.get(d.source.removeprefix(INTEREST_SOURCE))
    if (not d.source.startswith(INTEREST_SOURCE) or not item or item.about
            or topic_key(item.key, item.born_seq) != q.topic or not a.active(e.at)
            or e.at >= q.until or d.status != goals_c.ACHIEVED or d.origin != goals_c.FROM_INTEREST
            or d.kind != goals_c.EXPLORATION or d.authority != goals_c.SELF or d.owner or d.about or d.sensitivity
            or d.reason in goals_c.MUSINGS or d.direction not in {"", "settle", "pursue"} or d.retract_lesson
            or not d.result or not d.result.ref
            or not d.readings):
        return _update(s, a, None)
    seen = {key for step in item.path if step.goal != q.goal
            for _, key in (*step.readings, *step.withdrawal_readings)}
    seen.update(a.known_documents)
    fresh = tuple((seq, key) for seq, key in d.readings if q.goal < seq < e.seq and key not in seen)
    return _update(s, a, replace(q, readings=fresh) if fresh else None)


@SELF.reducer(projects_c.PROJECT_CREATED)
def undertaken(s: SelfState, e, cx) -> SelfState:
    """L'identité vient de l'exploration choisie, jamais des mots du titre ni de la date."""
    d = e.data
    if (not d.local_trial or d.authority != projects_c.SELF or d.mode != projects_c.PERSONA or d.owner
            or d.asked_by or d.about or d.address or d.sensitivity or d.request or d.remote or d.framing):
        return s
    for a in s.inner.aspirations:
        q = a.inquiry
        if (q and q.project_trial and not q.project and 0 < q.goal < e.seq and d.source == goal_target(q.goal)
                and a.active(e.at) and e.at < q.until):
            return _update(s, a, replace(q, project=e.seq))
    return s


@SELF.reducer(projects_c.OBJECTIVE_CLOSED)
def concluded(s: SelfState, e, cx) -> SelfState:
    """Conserver une référence. Les droits, le verdict et la preuve sont relus avant et après le bilan."""
    d = e.data
    if (d.authority != projects_c.SELF or d.mode != projects_c.PERSONA or d.owner or d.about or d.read_about
            or d.sensitivity or not d.result or not d.result.ref or d.result.level > Sensitivity.PERSONAL
            or d.status not in (projects_c.DONE, projects_c.BLOCKED)):
        return s
    for a in s.inner.aspirations:
        q = a.inquiry
        if (q and q.project_trial and q.project == d.project and 0 < q.project < e.seq
                and not q.reviewing and a.active(e.at) and e.at < q.until):
            result = c.ProjectOutcome(d.objective, e.seq, d.status, d.result.ref, d.trial_commit)
            return _update(s, a, replace(q, outcome=result))
    return s
