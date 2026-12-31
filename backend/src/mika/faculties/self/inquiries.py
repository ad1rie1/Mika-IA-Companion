"""L'atelier retient pourquoi, le tirage des buts ne voit que des sujets qu'il connaissait déjà (ADR 0429)."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from mika.contracts import goals as goals_c
from mika.contracts import identity as identity_c
from mika.contracts import mcp as mcp_c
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
from mika.vocab.interests import INTEREST_SOURCE, subject_of, topic_key


@dataclass(frozen=True, slots=True)
class Topic:
    key: int
    title: str


def topics(frame: Any, ports: Any) -> tuple[Topic, ...]:
    """Pas de requête libre. Ce sont les intitulés dont dispose déjà le processus des buts."""
    options = frame.get(goals_c.RESEARCH_TOPICS)
    if not options:
        return ()
    if not (ports.get("feeds") and frame.get(rss_c.HEADLINES)):
        port = ports.get("mcp")
        if not port or not frame.get(web_c.AVAILABLE):
            return ()
        tools = {t.remote for t in port.offered() if t.server == "web" and t.nature == "lecture"}
        if not {"search", "read"} <= tools:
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
        result.append(Topic(interest.topic, cited(subject_of(label), 100, note=False)))
        if len(result) == 12:
            break
    return tuple(result)


def current(view: Any, q: c.Inquiry) -> bool:
    """Le sujet doit encore être le même quand le bilan revient et quand il est relu."""
    if q.local:
        return bool(q.readings) and all(Source(q.goal, seq, key).available(view) for seq, key in q.readings)
    # Entre les séances, inner retire déjà toute aspiration dont une source est démentie.
    return any(i.topic == q.topic and not i.about and i.follow
               and (not i.latest or not q.goal or i.latest.goal <= q.goal) for i in view.get(c.INTERESTS))


_READS = [identity_c.OWNERS, identity_c.PERSON, identity_c.PRESUMED, social_c.CLOSENESS,
          c.INTERESTS]


def _pending(s: SelfState, cx) -> tuple[c.Inquiry, ...]:
    inner, view = s.inner, cx.facts
    if not any(a.inquiry for a in inner.aspirations) or keeper_of(view) != inner.keeper:
        return ()
    budget = params(cx.params).experiment_budget
    return tuple(q for a in inner.aspirations if (q := a.inquiry) and not q.readings
                 and a.active(cx.now) and cx.now < q.until and a.attempts <= a.limit(budget)
                 and current(view, q) and shared_with(a.lineage, inner.keeper, view))


@SELF.fact(c.REQUESTED_TOPICS, reads=_READS)
def requested(s: SelfState, cx) -> tuple[int, ...]:
    return tuple(q.topic for q in _pending(s, cx) if not q.goal)


@SELF.fact(c.AWAITED_READINGS, reads=_READS)
def awaited(s: SelfState, cx) -> tuple[int, ...]:
    return tuple(q.goal for q in _pending(s, cx) if q.goal)


def _update(s: SelfState, a: c.AspirationRef, q: c.Inquiry | None) -> SelfState:
    updated = replace(a, inquiry=q)
    return replace(s, inner=replace(s.inner, aspirations=tuple(
        updated if v == a else v for v in s.inner.aspirations)))


@SELF.reducer(c.INQUIRED)
def inquired(s: SelfState, e, cx) -> SelfState:
    d = e.data
    a = next((v for v in s.inner.aspirations if v.id == d.aspiration), None)
    if not (a and a.active(e.at) and not a.inquiry and a.question and a.question != a.funded_question
            and a.question == d.question_ref
            and a.attempt and a.attempt == d.attempt and d.about == a.about and d.expectation.ref):
        return s
    return _update(s, a, c.Inquiry(e.seq, d.topic, d.expectation.ref, d.voice, e.at + d.days * DAY))


@SELF.reducer(goals_c.GOAL_OPENED)
def opened(s: SelfState, e, cx) -> SelfState:
    d = e.data
    if (not d.reading_only or d.details or d.address or d.origin != goals_c.FROM_INTEREST or d.authority != goals_c.SELF
            or d.kind != goals_c.EXPLORATION
            or d.owner or d.about or d.sensitivity or d.lineage or d.musing or not d.source.startswith(INTEREST_SOURCE)
            or "goals" not in d.bundles or not set(d.bundles) - {"goals"}
            or set(d.bundles) - {"goals", "rss", mcp_c.WEB_BUNDLE}):
        return s
    item = s.interests.get(d.source.removeprefix(INTEREST_SOURCE))
    if item is None or item.about:
        return s
    topic = topic_key(item.key, item.born_seq)
    for a in s.inner.aspirations:
        q = a.inquiry
        if q and not q.goal and q.topic == topic and q.id < e.seq and a.active(e.at) and e.at < q.until:
            return _update(s, a, replace(q, goal=e.seq))
    return s


@SELF.reducer(goals_c.GOAL_CLOSED)
def returned(s: SelfState, e, cx) -> SelfState:
    """Seule la séance ouverte après le choix compte. Un ancien document ne répond pas deux fois."""
    d = e.data
    a = next((a for a in s.inner.aspirations if a.inquiry and a.inquiry.goal == d.goal), None)
    if not a or not (q := a.inquiry) or not q.goal or q.readings:
        return s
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
