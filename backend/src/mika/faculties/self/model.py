"""Ce qu'elle sait d'elle (ADR 0088) : tenir parole, mener au bout, voir venir — ses réussites et ses ratés, gardés en
marques (``Mark``), et ce qu'elle en sait, en tendances (« tu tiens parole », « tes intuitions tombent souvent
juste »), jamais en nombres. Une seule promesse échue efface « tu tiens parole » ; une promesse tenue en retard ne
compte pas comme tenue ; une rêverie n'est pas mener au bout ; une date officielle ne dit rien de ce qu'elle voit
venir, et ne pas savoir comment un moment a tourné non plus. L'estime n'en est pas touchée : ce n'est pas ce qu'elle
vaut, c'est ce qu'elle sait d'elle (ADR 0046)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from sqlalchemy import select

from mika.contracts import attention as attention_c
from mika.contracts import goals as goals_c
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import projects as projects_c
from mika.contracts import self_ as c
from mika.contracts import transcript as transcript_c
from mika.faculties.self.esteem import PROMISE, STUCK, doubt_source, esteem
from mika.faculties.self.faculty import SELF, SelfState
from mika.faculties.self.lines import (
    KNOWN_LINES,
    PASSIONS_SHOWN,
    change_lineage,
    interest_labels,
    passion_lines,
)
from mika.faculties.self.params import SelfParams, params
from mika.faculties.self.records import Mark
from mika.kernel.clock import DAY
from mika.kernel.faculty import Zone
from mika.kernel.frame import Frame
from mika.kernel.language import quoted
from mika.kernel.prompt import SectionBody
from mika.vocab.episodes import CONVERSATIONAL, Kind
from mika.vocab.interests import (
    ASLEEP,
    CURIOSITY,
    PERSONA,
    InterestView,
    asked_subject,
    same_topic,
    subject_of,
    topic_words,
)
from mika.vocab.lineage import admits
from mika.vocab.phrasebook import phrase
from mika.vocab.words import addresses_her, stems

#: ses marques gardées : au plus tant, et pas plus vieilles que tant de jours
RECORD_KEPT = 400
RECORD_DAYS = 90

#: les domaines d'une marque, et leurs issues
PROMISES, FINISHING, FORESIGHT = "promises", "finishing", "foresight"
KEPT, SLIPPED, FINISHED, STRUGGLED = "kept", "slipped", "finished", "struggled"
#: ses changements d'avis récents montrés dans son prompt : au plus tant
CHANGES_SHOWN = 1


@dataclass(frozen=True, slots=True)
class Change:
    """Un changement d'avis sur elle-même (memory_self_changes) : ce qu'elle pensait, ce qu'elle pense."""

    was: int
    was_text: str
    item: int
    text: str
    at: int
    sensitivity: int = 0


def _mark(s: SelfState, mark: Mark) -> SelfState:
    oldest = mark.at - RECORD_DAYS * DAY
    return replace(s, record=(*(m for m in s.record if m.at >= oldest), mark)[-RECORD_KEPT:])


def _marked(s: SelfState, domain: str, ref: int) -> bool:
    return any(m.domain == domain and m.ref == ref for m in s.record)


@SELF.reducer(attention_c.EXPECTATION_MISSED, reads=[memory_c.PROMISES_TO])
def _promise_late(s: SelfState, e, cx) -> SelfState:
    """Sa parole pas tenue à temps : une promesse en retard est une promesse qui a glissé, même tenue ensuite. Sans
    date dite, elle n'a pas de retard : l'échéance est celle du code (l'horizon d'une promesse vague), et seul son
    abandon compte (ADR 0401)."""
    d = e.data
    if d.kind != attention_c.PROMISE or d.ref is None or _marked(s, PROMISES, d.ref):
        return s
    if any(pr.id == d.ref and pr.implicit_due for pr in cx.facts.get(memory_c.PROMISES_TO(d.person)) or ()):
        return s
    return _mark(s, Mark(e.at, PROMISES, SLIPPED, ref=d.ref))


@SELF.reducer(memory_c.PROMISE_RESOLVED)
def _promise_resolved(s: SelfState, e, cx) -> SelfState:
    """Tenue : elle a tenu parole ; échue sans l'avoir tenue : elle l'a laissée glisser. Une promesse à laquelle la
    personne renonce, ou qu'un rappel programmé porte, n'est ni l'un ni l'autre."""
    d = e.data
    if _marked(s, PROMISES, d.promise):
        return s
    if d.status == memory_c.HONORED:
        return _mark(s, Mark(e.at, PROMISES, KEPT, ref=d.promise))
    if d.by == memory_c.EXPIRED_BY:
        return _mark(s, Mark(e.at, PROMISES, SLIPPED, ref=d.promise))
    return s


@SELF.reducer(goals_c.GOAL_CLOSED)
def _goal_finished(s: SelfState, e, cx) -> SelfState:
    """Un but mené au bout, ou bloqué. Un rappel dit, une rêverie, une réflexion, une fin tranquille, un abandon ne
    sont ni l'un ni l'autre ; une curiosité ordinaire menée au bout non plus (ADR 0366)."""
    d = e.data
    if d.kind == goals_c.REMINDER or d.reason in goals_c.MUSINGS or goals_c.reflective(d.origin, d.source):
        return s
    if d.status == goals_c.ACHIEVED and goals_c.routine(d.kind, d.authority, d.origin, d.notable):
        return s
    outcome = {goals_c.ACHIEVED: FINISHED, goals_c.STUCK: STRUGGLED}.get(d.status)
    return _mark(s, Mark(e.at, FINISHING, outcome, ref=d.goal)) if outcome else s


@SELF.reducer(projects_c.OBJECTIVE_CLOSED)
def _objective_finished(s: SelfState, e, cx) -> SelfState:
    """Un objectif de projet, dans son mode à elle (en mode impersonnel, ce n'est pas elle qui y travaille)."""
    d = e.data
    if d.mode != projects_c.PERSONA:
        return s
    outcome = {projects_c.DONE: FINISHED, projects_c.BLOCKED: STRUGGLED}.get(d.status)
    return _mark(s, Mark(e.at, FINISHING, outcome, ref=d.objective)) if outcome else s


@SELF.reducer(memory_c.RESOLVED)
def _foreseen(s: SelfState, e, cx) -> SelfState:
    """Comment un moment a tourné, au regard de ce qu'elle en attendait (ADR 0086) : l'écart, au carré. Une date
    officielle ne dit rien de ce qu'elle voit venir ; ne pas savoir non plus."""
    d = e.data
    value = memory_c.OUTCOME_VALUE.get(d.outcome)
    if value is None or d.likelihood is None or d.nature == memory_c.OFFICIAL:
        return s
    return _mark(s, Mark(e.at, FORESIGHT, d.outcome, round((value - d.likelihood) ** 2, 4), ref=d.event))


def knows(record: Sequence[Mark], now: int, p: SelfParams) -> tuple[str, ...]:
    """Ce qu'elle sait d'elle, d'après ses marques récentes : des codes de ligne (``KNOWN_LINES``), pur."""
    recent = [m for m in record if m.at >= now - p.know_window_us]
    out: list[str] = []
    kept = sum(1 for m in recent if m.domain == PROMISES and m.outcome == KEPT)
    slipped = sum(1 for m in recent if m.domain == PROMISES and m.outcome == SLIPPED)
    if kept >= p.know_kept_from and not slipped:
        out.append(c.PROMISES_KEPT)
    elif slipped >= p.know_slipped_from and slipped > kept:
        out.append(c.PROMISES_SLIP)
    done = sum(1 for m in recent if m.domain == FINISHING and m.outcome == FINISHED)
    stuck = sum(1 for m in recent if m.domain == FINISHING and m.outcome == STRUGGLED)
    if done >= p.know_done_from and 2 * stuck <= done:
        out.append(c.FINISHING_DONE)
    elif stuck >= p.know_stuck_from and stuck > done:
        out.append(c.FINISHING_STRUGGLE)
    seen = [m.value for m in record if m.domain == FORESIGHT and m.at >= now - p.foresight_window_us]
    if len(seen) >= p.foresight_min:
        brier = sum(seen) / len(seen)
        if brier <= p.foresight_right_below:
            out.append(c.FORESIGHT_RIGHT)
        elif brier >= p.foresight_off_above:
            out.append(c.FORESIGHT_OFF)
    return tuple(out)


@SELF.fact(c.KNOWS)
def _knows(s: SelfState, cx) -> tuple[str, ...]:
    return knows(s.record, cx.now, params(cx.params))




@SELF.enricher("self_changes", episodes=CONVERSATIONAL, deadline_ms=300, reads=[identity_c.PERSON, identity_c.PRESUMED])
async def _changes(s: SelfState, frame: Frame, ports: Mapping[str, Any]) -> list[Change]:
    """Ses changements d'avis récents (la porte de la mémoire : ``memory_self_changes``), devant qui peut les
    entendre — l'avant comme le maintenant (une note qu'elle a demandé de taire ne se dit pas, même ancienne)."""
    store, p = ports.get("store"), params(frame.env.params_of("self", frame.root))
    ep, aud = frame.episode, frame.audience
    if store is None or aud is None or p.change_shown_us <= 0:
        return []
    person = frame.get(identity_c.PERSON(ep.target)) if ep is not None and ep.target else None
    resolve, presumed = identity_c.resolvers(frame.get)
    v = memory_c.SELF_CHANGES
    # départagés par l'élément : les mêmes huit sur les deux moteurs
    rows = store.query_mind(select(*(v.c[n] for n in memory_c.SELF_CHANGES_COLUMNS))
                            .where(v.c.changed_at >= frame.now - p.change_shown_us)
                            .order_by(v.c.changed_at.desc(), v.c.item.desc(), v.c.was.desc()).limit(8))
    out: list[Change] = []
    for was, was_text, item, text, _kind, sensitivity, secret, at, was_told_by, told_by in rows:
        lineage = change_lineage(was, item, sensitivity, secret, was_told_by, told_by)
        if was_text and text and admits(lineage, person, aud, resolve=resolve, presumed=presumed).ok:
            out.append(Change(int(was), str(was_text), int(item), str(text), int(at), int(sensitivity)))
    return out[:CHANGES_SHOWN]


@SELF.enricher("passions", episodes=CONVERSATIONAL, deadline_ms=300, reads=[c.INTERESTS])
async def _passions(s: SelfState, frame: Frame, ports: Mapping[str, Any]) -> list[str]:
    """Chaque sujet détaillé ne revient pas une seconde fois dans la liste générale."""
    store = ports.get("store")
    views = frame.get(c.INTERESTS)
    labels = interest_labels(views, store)
    threads = _threads(views, labels, frame, store)
    return [*passion_lines([i for i in views if i.key not in threads], labels), *threads.values()]


def _by_experience(options: Sequence[InterestView], subject: str, now: int, store: Any) -> list[InterestView]:
    """Un indice dans ses propres lectures peut retrouver le fil, sans citer les notes à son interlocuteur.

    Ne comparer que les parcours déjà admissibles. Une allusion partielle ou commune à plusieurs pistes ne
    suffit pas. Les mots de la question sur ses goûts ne désignent pas, à eux seuls, un sujet.
    """
    wanted = stems(" ".join(topic_words([subject]))) - CURIOSITY - stems(
        "côté moment aimes aime plaît plaisent plaisait goûts préfère about like love lately currently")
    if not wanted:
        return []
    refs = {i.key: [ref for step in (*i.earlier, i.latest)
                    for ref in (step.result_ref, step.question_ref, step.reflection_ref) if ref]
            for i in options if i.latest and i.latest.open_question(now)}
    if not refs:
        return []
    texts = store.content(list(dict.fromkeys(r for group in refs.values() for r in group)))
    found = [i for i in options if i.key in refs and any(
        wanted <= stems(" ".join(topic_words([texts[r]]))) for r in refs[i.key] if texts.get(r))]
    return found if len(found) == 1 else []


def _threads(views: Sequence[InterestView], labels: Mapping[str, str], frame: Frame, store: Any) -> dict[str, str]:
    """Les mots du message retrouvent des sujets. Elle juge de leur pertinence, y compris en cas d'ambiguïté."""
    ep, audience = frame.episode, frame.audience
    if (ep is None or ep.kind != Kind.REPLY or not ep.target or not ep.attrs.get("reply_to")
            or not audience or audience.public or audience.room or ep.attrs.get("room")
            or not audience.private_ok or store is None):
        return {}
    options = [i for i in views if i.follow and i.latest and i.level != ASLEEP
               and (not i.about or set(i.about) == {audience.person})]
    if not options:
        return {}
    t = transcript_c.thread_table()
    rows = store.query_mind(select(t.c.text).where(t.c.id == ep.attrs["reply_to"], t.c.person == ep.target,
                                                   t.c.role == "user", t.c.room.is_(None), t.c.mode.is_(None)))
    message = next((str(r[0] or "") for r in rows), "")
    if not addresses_her(message):
        return {}
    subject = asked_subject(message)
    matched = [(i.line or labels.get(i.key, ""), i) for i in options]
    chosen = [(subject_of(line), i) for line, i in matched if line and same_topic(line, subject)]
    if not chosen:
        found = _by_experience([i for line, i in matched if line], subject, frame.now, store)
        chosen = [(subject_of(line), i) for line, i in matched if i in found]
    if not chosen or len(chosen) > PASSIONS_SHOWN:
        return {}
    if len(chosen) > 1 and any(i.about or i.origin != PERSONA for _, i in chosen):
        return {}  # devant une ambiguïté, seuls les sujets de sa persona peuvent se côtoyer
    refs = []
    for _, interest in chosen:
        last = interest.latest
        if last.confirmed and last.taste_ref:
            refs.append(last.taste_ref)
        if last.open_question(frame.now):
            refs.append(last.question_ref)
    texts = store.content(refs) if refs else {}
    threads = {}
    for label, interest in chosen:
        last = interest.latest
        lines = []
        if last.confirmed and (taste := texts.get(last.taste_ref)):
            lines.append(phrase("self.knows.learned_preference", text=quoted(taste)))
        if last.open_question(frame.now) and (question := texts.get(last.question_ref)):
            lines.append(phrase("self.knows.open_question", text=quoted(question)))
        if lines:
            threads[interest.key] = phrase("self.knows.thread", subject=quoted(label), notes=" ".join(lines))
    return threads


@SELF.section("self_model", zone=Zone.VOLATILE, episodes=CONVERSATIONAL, trim_rank=55,
              title=phrase("self.knows.title"),
              reads=[c.KNOWS, c.INTERESTS, identity_c.PERSON, identity_c.PRESUMED])
def _self_model(s: SelfState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    # Quand son doute dit déjà la tendance, une seconde ligne la ferait peser deux fois.
    p = params(frame.env.params_of("self", frame.root))
    repeated = None
    if s.knocks and esteem(s, frame.now, p) < p.doubt_below:
        cause, count = doubt_source(s, frame.now, p)
        if count > 1:
            repeated = {STUCK: c.FINISHING_STRUGGLE, PROMISE: c.PROMISES_SLIP}.get(cause)
    lines = [KNOWN_LINES[code]() for code in frame.get(c.KNOWS) if code in KNOWN_LINES and code != repeated]
    passions = enrich.get("passions")
    lines += passions if passions is not None else passion_lines(frame.get(c.INTERESTS), {})
    if lines and enrich.get("narrative"):
        lines.insert(0, phrase("self.knows.perspective"))
    changes: list[Change] = enrich.get("self_changes") or []
    lines += [phrase("self.knows.changed", was=ch.was_text, now=ch.text) for ch in changes]
    if not lines:
        return None
    return SectionBody("\n".join(lines),
                       level=max((ch.sensitivity for ch in changes), default=0),
                       provenance=tuple(memory_c.provenance_of(ch.item) for ch in changes))
