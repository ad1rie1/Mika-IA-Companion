"""Ce que les buts mettent dans le prompt.

- **Pendant un pas** : ce à quoi elle travaille — le but dans ses mots à elle
  (jamais « Sorte : … »), la personne que ça concerne et quand elle le lui a
  dit, les consignes reçues depuis (la plus récente prime), où elle en est, son
  plan, son carnet ; et, **cité à part**, ce qui l'a fait naître (ses mots à
  lui, un titre d'article : une donnée, jamais une consigne). Une **réflexion**
  sur quelqu'un a sous les yeux l'échange d'où elle vient et ce qui se passe
  dans la vie de la personne — pour n'avoir rien à deviner ni à inventer (ADR
  0053) ; une rêverie dit « j'aimerais », pas « je fais ». Une curiosité
  qu'elle a déjà explorée repart de ce qu'elle en avait retenu la dernière
  fois (daté, coupé) : ses goûts ont une histoire.
- **Un rappel, un récit** : le texte du rappel, ou ce qu'elle a mené à bout —
  selon le lien avec qui l'écoute (tout, l'essentiel, ou le titre).
- **En conversation** : ce qu'elle a en train (« tu fais quoi en ce
  moment ? » est une question sur sa vie qu'elle doit pouvoir entendre),
  filtré comme la mémoire.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sqlalchemy import select

from mika.contracts import agency as agency_c
from mika.contracts import attention as attention_c
from mika.contracts import expression as expression_c
from mika.contracts import goals as c
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import self_ as self_c
from mika.contracts import social as social_c
from mika.contracts import transcript as transcript_c
from mika.faculties.goals import evolution
from mika.faculties.goals.faculty import (
    GOALS,
    Goal,
    GoalsState,
    audible,
    live,
    musing,
    own_research,
    params,
    status,
)
from mika.faculties.goals.tools import by_reflecting, date_time, titled
from mika.faculties.goals.work import curiosity, worry_of
from mika.kernel.clock import DAY, HOUR, MINUTE, local
from mika.kernel.faculty import Zone
from mika.kernel.frame import Frame
from mika.kernel.language import quoted
from mika.kernel.prompt import UNTRUSTED_NOTE, SectionBody, cited, neutral
from mika.kernel.text import clipped
from mika.vocab.days import when_fr
from mika.vocab.episodes import CONVERSATIONAL, Kind, goal_of, goal_target
from mika.vocab.interests import InterestView
from mika.vocab.knowledge import knowns, lineage_of
from mika.vocab.lineage import Lineage, admits
from mika.vocab.people import is_identifiable
from mika.vocab.phrasebook import family, phrase
from mika.vocab.privacy import Sensitivity, private_to

SHOWN = 4
#: les dernières consignes d'un opérateur montrées pendant un pas
INSTRUCTIONS_SHOWN = 3
#: ce qu'on cite, au plus, du texte venu d'ailleurs d'où une exploration est née (en conversation)
ORIGIN_CITED = 300
#: ce qu'elle avait retenu la dernière fois d'une même curiosité, au plus
KEPT_SHOWN = 400


def _subject(frame: Frame) -> int | None:
    ep = frame.episode
    if ep is None:
        return None
    _, subject = agency_c.reasons_and_subject(ep.attrs)
    return goal_of(ep.target) or goal_of(subject)


def _refs(g: Goal) -> list[str]:
    tasks = [r for t in g.tasks for r in (t.text_ref, t.note_ref)]
    deposits = [note for _, _, note in g.deposits]
    return [r for r in (g.title_ref, g.details_ref, g.summary_ref, g.result_ref, *g.notes, *g.instructions, *tasks,
                        *deposits) if r]


def _recent(s: GoalsState, frame: Frame) -> list[Goal]:
    """En initiative, une découverte achevée n'entre que par le sujet choisi, jamais par l'arrière-plan."""
    initiative = frame.episode is not None and frame.episode.kind == Kind.INITIATIVE
    subject = _subject(frame) if initiative else None
    out = [g for g in s.goals.values() if g.shareable and g.id != subject and (
        live(g, frame.now) or (g.status == c.ACHIEVED and g.kind != c.REMINDER and frame.now - g.closed_at < DAY
                              and (not initiative or not curiosity(g) or musing(g))))]
    return sorted(out, key=lambda g: g.id)


def _attempts(s: GoalsState, frame: Frame) -> list[tuple[int, Goal]]:
    """Une activité attestée ou une difficulté constatée, sans exposer une autre découverte."""
    ep = frame.episode
    if not ep or ep.kind != Kind.INITIATIVE or not agency_c.voluntary_talk(*agency_c.reasons_and_subject(ep.attrs)):
        return []
    attempts = []
    for g in s.goals.values():
        if not g.shareable or g.about or not own_research(g) or not g.title_ref:
            continue
        if g.status in (c.STUCK, c.ABANDONED):
            at = g.closed_at
        elif g.status in (c.ACTIVE, c.WAITING):
            at = g.worked_at
        else:
            continue
        if 0 < at <= frame.now:
            attempts.append((at, g))
    return sorted(attempts, key=lambda pair: (pair[0], pair[1].id))[-3:]


@GOALS.enricher("goals", episodes=[Kind.STEP, *CONVERSATIONAL], deadline_ms=1500,
                reads=[self_c.INTERESTS, self_c.PROJECT_PROPOSAL])
async def _texts(s: GoalsState, frame: Frame, ports: Mapping[str, Any]) -> dict[str, Any] | None:
    store = ports.get("store")
    if store is None:
        return None
    ids = set()
    subject = _subject(frame)
    if subject is not None and subject in s.goals and s.goals[subject].shareable:
        ids.add(subject)
    ep = frame.episode
    if ep is not None and ep.kind in CONVERSATIONAL:
        ids |= {g.id for g in _recent(s, frame)[-SHOWN * 2:]}
    refs = [r for gid in sorted(ids) if gid in s.goals for r in _refs(s.goals[gid])]
    refs.extend(g.title_ref for _, g in _attempts(s, frame))
    g = s.goals.get(subject) if subject is not None and ep is not None and ep.kind == Kind.STEP else None
    view = evolution.interest(g, frame) if g is not None and not g.project_trial else None
    if view and view.previous and not g.reading_only:
        refs.append(view.previous[1])
        if last := view.latest:
            refs.extend(r for r in (last.taste_ref, last.reflection_ref) if r)
            if view.review:
                prior, trial = view.review
                refs.extend((prior.hope_ref, prior.result_ref, trial.result_ref, trial.lesson_ref))
            if last.past_hope(frame.now):
                refs.extend((last.question_ref, last.hope_ref))
            if last.open_question(frame.now):
                refs.extend(r for r in (last.question_ref, last.hypothesis_ref, last.hope_ref) if r)
                for step in view.earlier:
                    refs.extend((step.result_ref, step.question_ref))
    texts = store.content(refs) if refs else {}
    lines = _continuation(view, frame, {} if g.reading_only else texts) if view else []
    if g and g.reading_only:
        lines.append(phrase("goals.step.reading_only"))
    if g and g.project_trial and (ref := frame.get(self_c.PROJECT_PROPOSAL(g.id))):
        if proposed := store.content([ref]).get(ref):
            lines.extend((phrase("goals.step.proposal"), UNTRUSTED_NOTE, cited(proposed, 200, note=False)))
    if view and g:
        earliest = g.opened_at + params(frame.env.params_of("goals", frame.root)).interest_rest_us
        if earliest > frame.now:
            lines.append(phrase("goals.step.rest_until", date=f"{frame.local(earliest):%Y-%m-%d %H:%M}"))
    return {"texts": texts, "evolution": lines}


def _who(frame: Frame, key: str | None) -> str:
    name = identity_c.person_name(frame, key or "")
    return quoted(name) if name else phrase("expression.person.someone")


def _progress(g: Goal) -> str:
    if not g.max_steps:
        return ""
    left = g.max_steps - g.steps
    if g.steps <= 1:
        return phrase("goals.step.progress.starting")
    if left <= 1:
        return phrase("goals.step.progress.ending")
    return phrase("goals.step.progress.session", step=g.steps, total=g.max_steps)


#: les tâches montrées pendant un pas (les faites d'abord repliées : seules les dernières se disent)
PLAN_SHOWN = 20


def _plan(g: Goal, texts: Mapping[str, str]) -> str:
    """Son plan de travail : ce qui reste d'abord (les tâches demandées par l'opérateur avant les siennes),
    puis les dernières faites ; les outils goal_task_add / goal_task_update le tiennent à jour."""
    if not g.tasks:
        return ""
    open_ = [t for t in g.tasks if t.status != c.TASK_DONE]
    open_.sort(key=lambda t: (t.author != "operator", t.status != c.DOING, t.id))
    done = [t for t in g.tasks if t.status == c.TASK_DONE][-5:]
    marks = family("goals.task")
    asked = phrase("goals.step.asked")
    rows = []
    for t in [*open_, *done][:PLAN_SHOWN]:
        note = texts.get(t.note_ref, "") if t.note_ref else ""
        rows.append(f"- {t.id}. [{marks.get(t.status, t.status)}]{asked if t.author == 'operator' else ''} "
                    f"{texts.get(t.text_ref, phrase('goals.step.task_forgotten'))}" + (f" — {note}" if note else ""))
    return phrase("goals.step.plan") + "\n" + "\n".join(rows)


def when_words(at: int, now: int, frame: Frame) -> str:
    """Quand, en mots du calendrier (« ce matin », « hier soir », « il y a 3 jours »)."""
    tz = frame.env.tz_of(frame.root)
    then, today = local(at, tz), local(now, tz)
    days = (today.date() - then.date()).days
    part = "morning" if then.hour < 12 else "afternoon" if then.hour < 18 else "evening"
    if days <= 0:
        return phrase(f"expression.when.today.{part}")
    if days == 1:
        return phrase(f"expression.when.yesterday.{part}")
    return phrase("expression.when.days_ago", days=days)


def _continuation(view: InterestView, frame: Frame, texts: Mapping[str, str]) -> list[str]:
    """Elle peut comparer ses essais, sans reprendre les anciennes hypothèses comme des faits."""
    last, before = view.latest, view.previous
    lines = [phrase("goals.step.evolution", previous=last.goal if last else 0)]
    shown = set()
    if last and last.open_question(frame.now):
        for step in view.earlier:
            if (result := texts.get(step.result_ref)) and (question := texts.get(step.question_ref)):
                shown.add(step.result_ref)
                lines.append(phrase("goals.step.earlier", day=step.day, kept=quoted(neutral(clipped(result, 160))),
                                    question=quoted(neutral(question))))
    if before and (text := texts.get(before[1])):
        shown.add(before[1])
        lines.append(phrase("goals.step.last_time", when=when_words(before[0], frame.now, frame),
                            kept=clipped(text, KEPT_SHOWN)))
    if last is None:
        return lines
    if last.open_question(frame.now) and texts.get(last.question_ref):
        lines.append(phrase("goals.step.question", text=quoted(texts[last.question_ref])))
        if texts.get(last.result_ref) and (hope := texts.get(last.hope_ref)):
            lines.append(phrase("goals.step.hope", text=quoted(neutral(hope))))
        if texts.get(last.hypothesis_ref):
            lines.append(phrase("goals.step.hypothesis", text=quoted(texts[last.hypothesis_ref])))
    elif (last.past_hope(frame.now) and texts.get(last.result_ref) and texts.get(last.question_ref)
          and (hope := texts.get(last.hope_ref))):
        lines.append(phrase("goals.step.past_hope", day=last.day, text=quoted(neutral(hope))))
    if (reflection := texts.get(last.reflection_ref)) and texts.get(last.result_ref):
        lines.append(phrase("goals.step.reflection", text=quoted(neutral(reflection))))
    if view.review:
        prior, trial = view.review
        if (texts.get(prior.result_ref) and (hope := texts.get(prior.hope_ref))
                and (result := texts.get(trial.result_ref)) and (lesson := texts.get(trial.lesson_ref))):
            if trial.result_ref not in shown:
                lines.append(phrase("goals.step.trial", day=trial.day, result=quoted(neutral(clipped(result, 160)))))
            lines.append(phrase("goals.step.review", day=trial.day, hope=quoted(neutral(hope)),
                                lesson=quoted(neutral(lesson))))
    if taste := texts.get(last.taste_ref):
        lines.append(phrase("goals.step.preference", text=quoted(taste)) if last.confirmed
                     else phrase("goals.step.leaning", day=last.taste_day, text=quoted(taste)))
    return lines


def _what(g: Goal, frame: Frame, texts: Mapping[str, str]) -> list[str]:
    """Ce à quoi elle travaille, en mots à elle, d'où ça vient et ce qu'elle peut en faire."""
    title = titled(g, texts)[0] or phrase("goals.step.no_title")
    lines = [phrase("goals.step.goal", title=title)]
    person = g.owner or (g.about[0] if g.about else None)
    name = identity_c.person_name(frame, person or "")
    when = f" {when_words(g.origin_at, frame.now, frame)}" if g.origin_at else ""
    below = phrase("goals.step.quoted") if _origin(g, texts) else ""
    if g.kind != c.EXPLORATION:
        return lines
    if g.project_trial:
        lines.append(phrase("goals.step.project_trial"))
    elif musing(g) and g.origin == c.FROM_TALK:
        who = quoted(name) if name else phrase("goals.step.someone")
        lines.append(phrase("goals.step.talk_musing", who=who, when=when, quoted=below))
        lines.append(phrase("goals.step.daydream_rule"))
    elif musing(g):
        lines.append(phrase("goals.step.interest_musing"))
        lines.append(phrase("goals.step.daydream_rule"))
    elif by_reflecting(g) and name:
        lines.append(phrase("goals.step.confided", name=name, when=when, quoted=below))
        closeness = family("goals.step.closeness").get(frame.get(social_c.CLOSENESS(person)))
        if closeness:
            lines.append(phrase("goals.step.closeness_line", name=name, closeness=closeness))
        lines.append(phrase("goals.step.reflect_on", name=name))
        lines.append(phrase("goals.step.reflection_rule"))
    elif by_reflecting(g):
        lines.append(phrase("goals.step.came", when=when, quoted=below))
        lines.append(phrase("goals.step.reflection_rule"))
    elif g.origin == c.FROM_SIGNAL:
        lines.append(phrase("goals.step.noticed", when=when))
    elif g.origin == c.FROM_REPAIR:
        app = g.source.removeprefix("app:").rsplit("@", 1)[0]
        lines.append(phrase("goals.step.repair", app=app))
    elif g.origin == c.FROM_PROMISE:
        who = quoted(name) if name else phrase("goals.step.someone")
        lines.append(phrase("goals.step.promised", who=who, when=when, quoted=below))
    elif g.origin == c.FROM_INTEREST:
        lines.append(phrase("goals.step.interest"))
    return lines


@GOALS.section("step", zone=Zone.VOLATILE, episodes=[Kind.STEP], trim_rank=90, title=phrase("goals.step.title"),
               reads=[identity_c.IDENTITY, social_c.CLOSENESS])
def _step(s: GoalsState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    gid = _subject(frame)
    g = s.goals.get(gid) if gid is not None else None
    if g is None:
        return None
    data = enrich.get("goals") or {}
    texts: Mapping[str, str] = data.get("texts") or {}
    lines = _what(g, frame, texts)
    lines.extend(data.get("evolution") or ())
    if g.kind != c.EXPLORATION and g.details_ref and texts.get(g.details_ref):
        lines.append(phrase("goals.step.frame", details=texts[g.details_ref]))
    instructions = [texts[r] for r in g.instructions if texts.get(r)]
    if instructions:
        lines.append(phrase("goals.step.instructions") + "\n"
                     + "\n".join(f"- {i}" for i in instructions[-INSTRUCTIONS_SHOWN:]))
    progress = _progress(g)
    if g.summary_ref and texts.get(g.summary_ref):
        summary = texts[g.summary_ref]
        lines.append(phrase("goals.step.where_progress_summary", progress=progress, summary=summary) if progress
                     else phrase("goals.step.where_summary", summary=summary))
    elif progress:
        lines.append(phrase("goals.step.where_progress", progress=progress))
    if g.priority in (c.HIGH, c.URGENT):
        lines.append(phrase("goals.step.urgent") if g.priority == c.URGENT else phrase("goals.step.high"))
    plan = _plan(g, texts)
    if plan:
        lines.append(plan)
    notes = [texts[r] for r in g.notes if texts.get(r)]
    if notes:
        lines.append(phrase("goals.step.notebook") + "\n" + "\n".join(f"- {n}" for n in notes[-3:]))
    if not g.project_trial:
        lines.append(phrase("goals.step.rules"))
    return SectionBody("\n".join(lines), level=g.sensitivity, provenance=(goal_target(g.id),))


#: ce qui a fait naître une exploration est la matière même de la séance : cité, coupé en premier, mais jamais
#: au point de disparaître (le composeur coupe ce qui vient d'ailleurs avant tout le reste, jusqu'à ce plancher)
ORIGIN_FLOOR = 400


@GOALS.section("step_origin", zone=Zone.VOLATILE, episodes=[Kind.STEP], trim_rank=0, untrusted=True,
               floor_chars=ORIGIN_FLOOR, title=phrase("goals.origin_title"))
def _step_origin(s: GoalsState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    """Ce qui a fait naître une exploration (ce qu'on lui a confié, un titre d'article) : cité, jamais le but."""
    gid = _subject(frame)
    g = s.goals.get(gid) if gid is not None else None
    if g is None or g.kind != c.EXPLORATION:
        return None
    text = _origin(g, (enrich.get("goals") or {}).get("texts") or {})
    return SectionBody(text, level=g.sensitivity, provenance=(goal_target(g.id),)) if text else None


#: l'échange d'où vient une réflexion : cherché dans les heures qui précèdent sa naissance, depuis le dernier silence
EXCHANGE_LOOKBACK = 3 * HOUR
EXCHANGE_GAP = 45 * MINUTE
EXCHANGE_LINES = 12
#: ses mots à elle, coupés plus court que ceux de l'autre (c'est l'autre qu'elle relit)
THEIR_CLIP, MINE_CLIP = 240, 140
#: l'échange se coupe en premier (il vient d'ailleurs), mais jamais au point de disparaître
EXCHANGE_FLOOR = 500
#: ce qui se passe dans sa vie : les moments notés, puis ce qu'elle a appris d'elle récemment
LIFE_SHOWN, BELIEFS_SHOWN = 4, 5
BELIEFS_SINCE = 14 * DAY


def exchange_of(store: Any, frame: Frame, person: str, until: int, public: bool) -> list[tuple[bool, str]]:
    """Le dernier échange avec cette personne avant ``until`` (depuis le dernier silence de trois quarts d'heure),
    dans le fil d'où vient la pensée (un salon, ou leur fil privé) : (c'est elle qui parle, le texte), au plus
    quelques lignes — la fin, là où c'est venu."""
    handles = list(frame.get(identity_c.HANDLES(person)) or (person,))
    t = transcript_c.thread_table()
    rows = store.query_mind(select(t.c.at, t.c.role, t.c.text, t.c.room)
                            .where(t.c.person.in_(handles), t.c.at >= until - EXCHANGE_LOOKBACK, t.c.at <= until,
                                   transcript_c.conveyed(t), t.c.restricted.is_not(True), t.c.strand.is_(None),
                                   t.c.mode.is_(None))
                            .order_by(t.c.id))
    rows = [r[:3] for r in rows if (r[3] is not None) == public]
    start = 0
    for i in range(1, len(rows)):
        if rows[i][0] - rows[i - 1][0] > EXCHANGE_GAP:
            start = i
    return [(role == "user", clipped(str(text), THEIR_CLIP if role == "user" else MINE_CLIP))
            for _at, role, text in rows[start:][-EXCHANGE_LINES:] if str(text or "").strip()]


def life_of(store: Any, frame: Frame, person: str) -> list[tuple[str, int]]:
    """Ce qu'elle sait de ce que vit cette personne en ce moment : les moments de sa vie qu'elle a notés (une
    situation en cours, ce qui vient de se passer, ce qui approche), puis ce qu'elle a appris d'elle ces deux
    dernières semaines — (texte, sensibilité). Rien d'autre : ce qu'elle ne sait pas, une réflexion ne l'invente
    pas. Et rien que la personne ne puisse entendre : ce qu'elle en tire lui revient (audit du 2026-10-09 : le secret
    que Bob avait confié sur Sam entrait dans la réflexion sur Sam). Son avis sur la personne n'est pas ce que vit la
    personne (ADR 0361)."""
    tz = frame.env.tz_of(frame.root)
    floor = private_to(person)
    resolve, presumed = identity_c.resolvers(frame.get)

    def hears(lineage: Lineage) -> bool:
        return admits(lineage, person, floor, resolve=resolve, presumed=presumed).ok

    moments = [m for m in frame.get(memory_c.LIFE_EVENTS(person)) or ()
               if hears(lineage_of(m.id, tuple(m.about), int(m.sensitivity), told_by=tuple(m.told_by),
                                   secret=bool(m.secret)))]
    moments = sorted(moments, key=lambda m: (-m.when, m.id))[:LIFE_SHOWN]
    texts = store.content([m.text_ref for m in moments if m.text_ref])
    out: list[tuple[str, int]] = []
    for m in moments:
        text = texts.get(m.text_ref)
        if not text:
            continue
        if m.ongoing:
            # finie : la personne l'a dit, plus au présent
            when = phrase("goals.life.over") if m.ended_at else phrase("goals.life.now")
        else:
            when = when_fr(m.when, frame.now, tz) if m.when <= frame.now else phrase("goals.life.ahead")
        told = [t for t in m.told_by if t != person]
        heard = phrase("goals.life.heard", names=_names(frame, told)) if told else ""
        out.append((phrase("goals.life.item", text=text, when=when, heard=heard), int(m.sensitivity)))
    keys = identity_c.own_keys(frame.get, person)  # sa clé, ses adresses, les noms qu'on lui a reliés (ADR 0351)
    v = memory_c.KNOWLEDGE
    rows = knowns(store.query_mind(
        memory_c.select_known().where(v.c.kind == memory_c.BELIEF, v.c.status == memory_c.ACTIVE_STATUS, v.c.about_self == 0,
                                      memory_c.not_own(v.c.origin), v.c.born_at >= frame.now - BELIEFS_SINCE,
                                      memory_c.concerning(v, keys))
        .order_by(v.c.born_at.desc(), v.c.id.desc()).limit(BELIEFS_SHOWN * 4)), memory_c.KNOWN_COLUMNS)
    beliefs = [(k.text, k.sensitivity) for k in rows if hears(k.lineage)][:BELIEFS_SHOWN]
    return out + [b for b in beliefs if b[0] not in {t for t, _ in out}]


def _names(frame: Frame, people: list[str]) -> str:
    someone = phrase("expression.person.someone")
    return ", ".join(quoted(n) if (n := identity_c.person_name(frame, p)) else someone for p in people)


@GOALS.enricher("goals_context", episodes=[Kind.STEP], deadline_ms=1500,
                reads=[identity_c.HANDLES, identity_c.KEYS, identity_c.IDENTITY, identity_c.PERSON, identity_c.PRESUMED,
                       memory_c.LIFE_EVENTS])
async def _context(s: GoalsState, frame: Frame, ports: Mapping[str, Any]) -> dict[str, Any] | None:
    """Ce qu'une réflexion sur quelqu'un a sous les yeux : l'échange d'où elle vient, et ce qui se passe dans sa
    vie (sonde réelle du 2026-10-03 : avec « laisse tomber » pour toute matière, elle écrivait « c'est venu comme
    ça, sans contexte » et finissait par inventer)."""
    store = ports.get("store")
    gid = _subject(frame)
    g = s.goals.get(gid) if gid is not None else None
    if store is None or g is None or g.kind != c.EXPLORATION or musing(g) or not by_reflecting(g) or not g.owner:
        return None
    public = g.sensitivity <= Sensitivity.ANODYNE  # une pensée née dans un salon est anodine (ADR 0034)
    exchange = exchange_of(store, frame, g.owner, g.origin_at, public) \
        if g.origin == c.FROM_EXCHANGE and g.origin_at else []
    return {"exchange": exchange, "life": life_of(store, frame, g.owner)}


@GOALS.section("step_exchange", zone=Zone.VOLATILE, episodes=[Kind.STEP], trim_rank=5, untrusted=True,
               floor_chars=EXCHANGE_FLOOR, title=phrase("goals.exchange.title"), reads=[identity_c.IDENTITY])
def _step_exchange(s: GoalsState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    """L'échange d'où vient la pensée, tel qu'il s'est passé : ce que la personne a dit, ce qu'elle a répondu."""
    gid = _subject(frame)
    g = s.goals.get(gid) if gid is not None else None
    lines = (enrich.get("goals_context") or {}).get("exchange") or []
    if g is None or not lines:
        return None
    name = identity_c.person_name(frame, g.owner or "")
    who = name or phrase("goals.exchange.other")
    body = "\n".join(phrase("goals.exchange.theirs", who=who, text=text) if theirs else
                     phrase("goals.exchange.mine", text=text) for theirs, text in lines)
    return SectionBody(body, level=g.sensitivity, provenance=(goal_target(g.id),))


@GOALS.section("step_life", zone=Zone.VOLATILE, episodes=[Kind.STEP], trim_rank=60,
               title=phrase("goals.life.title"), reads=[identity_c.IDENTITY])
def _step_life(s: GoalsState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    """Ce qu'elle sait de ce que vit la personne à qui elle repense — pour qu'elle n'ait pas à le deviner."""
    gid = _subject(frame)
    g = s.goals.get(gid) if gid is not None else None
    items = (enrich.get("goals_context") or {}).get("life") or []
    if g is None or not items:
        return None
    name = identity_c.person_name(frame, g.owner or "")
    head = phrase("goals.life.head", name=name) if name else phrase("goals.life.head_unnamed")
    body = head + "\n" + "\n".join(f"- {text}" for text, _ in items)
    return SectionBody(body, level=max([g.sensitivity, *(sv for _, sv in items)]), provenance=(goal_target(g.id),))


def _origin(g: Goal, texts: Mapping[str, str]) -> str:
    """Ce qui a fait naître une exploration (ce qu'on lui a confié, un titre d'article) — à ne montrer que cité."""
    if g.kind != c.EXPLORATION:
        return ""
    return titled(g, texts)[1] or (texts.get(g.details_ref, "") if g.details_ref else "")


def _quoted(g: Goal, texts: Mapping[str, str]) -> str:
    """En conversation, le texte venu d'ailleurs d'où une exploration est née (un titre d'article, l'objet d'un
    mail) : cité, inerte, jamais comme le but. Ce qu'on lui a confié ne se redit pas ici (son titre suffit)."""
    external = titled(g, texts)[1]
    return "\n" + cited(external, ORIGIN_CITED) if external else ""


def _levels(g: Goal, person: str | None, frame: Frame) -> tuple[int, bool] | None:
    """(niveau, témoin) d'un contenu du but devant cette audience — ou rien
    s'il ne peut pas s'y dire. Ce qui ne concerne que l'interlocuteur est à lui."""
    if not audible(g, person, frame):
        return None
    others = [a for a in g.about if a != person]
    return (g.sensitivity, person in g.about) if others else (0, False)


@GOALS.section("continuity", zone=Zone.VOLATILE, episodes=[Kind.INITIATIVE], trim_rank=58,
               title=phrase("goals.continuity.title"), reads=[identity_c.PERSON, attention_c.AWAITING])
def _continuity(s: GoalsState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    """Comparer ses paroles avec ce qui a changé, sans présumer une lecture ni décider à sa place."""
    ep, aud = frame.episode, frame.audience
    thread = enrich.get("own_openings")
    if (not ep or ep.kind != Kind.INITIATIVE or not is_identifiable(ep.target)
            or not aud or not aud.private_ok or aud.public or aud.room
            or any(ep.attrs.get(k) for k in ("room", "mode", "strand"))
            or not isinstance(thread, expression_c.Openings) or not 0 < thread.through <= frame.now):
        return None
    reasons, subject = agency_c.reasons_and_subject(ep.attrs)
    person = frame.get(identity_c.PERSON(ep.target))
    if (not is_identifiable(person) or person != aud.person or not agency_c.voluntary_talk(reasons, subject)
            or agency_c.checking_in(reasons, frame.get(attention_c.AWAITING(person)).initiatives)):
        return None

    def stamp(at: int) -> str:
        return f"{frame.local(at):%Y-%m-%d %H:%M}"

    lines = [phrase("goals.continuity.exchange", when=stamp(thread.through))]
    if thread.shared:
        lines.extend((phrase("goals.continuity.sent"), UNTRUSTED_NOTE))
        for at, text in thread.shared:
            lines.append(cited(f"{stamp(at)} · {text}", 240, note=False))
    texts = (enrich.get("goals") or {}).get("texts") or {}
    for at, g in _attempts(s, frame):
        if at <= thread.through or not (title := texts.get(g.title_ref)):
            continue
        if g.status == c.STUCK:
            lines.append(phrase("goals.continuity.stuck", when=stamp(at)))
        elif g.status == c.ABANDONED:
            lines.append(phrase("goals.continuity.left", when=stamp(at)))
        else:
            lines.append(phrase("goals.continuity.attempt", when=stamp(at)))
        lines.append(cited(" ".join(title.split()), 120, note=not thread.shared))
    # Seul le sujet choisi peut apporter un résultat, dans sa propre section et à son niveau de partage.
    g = s.goals.get(goal_of(subject)) if subject else None
    if (g and c.DISCOVERY in reasons and g.status == c.ACHIEVED and g.shareable and not musing(g)
            and 0 < g.closed_at <= frame.now and audible(g, person, frame)):
        lines.append(phrase("goals.continuity.since", when=stamp(g.closed_at)) if g.closed_at > thread.through
                     else phrase("goals.continuity.earlier", when=stamp(g.closed_at)))
    # Ses propres récits occupent déjà de la place. Revenir au tour de l'autre à la fin, sans
    # recopier ses mots hors de leur rôle dans l'historique ni lui prêter une intention.
    if turn := thread.received:
        lines.append(phrase("goals.continuity.received", when=stamp(turn.at)))
        if turn.after_initiative:
            lines.append(phrase("goals.continuity.after", when=stamp(turn.after_initiative)))
        if turn.answered_at:
            lines.append(phrase("goals.continuity.answered", when=stamp(turn.answered_at)))
    if len(lines) == 1:
        return None
    return SectionBody("\n".join(lines), provenance=(expression_c.EXCHANGE_PROVENANCE,))


@GOALS.section("subject", zone=Zone.VOLATILE, episodes=[Kind.INITIATIVE], trim_rank=90)
def _subject_section(s: GoalsState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    """Le rappel à dire, ou ce qu'elle a mené à bout — à la mesure du lien."""
    gid = _subject(frame)
    g = s.goals.get(gid) if gid is not None else None
    if g is None or not g.shareable:
        return None
    texts: Mapping[str, str] = (enrich.get("goals") or {}).get("texts") or {}
    title = titled(g, texts)[0] or None
    ep = frame.episode
    person = frame.get(identity_c.PERSON(ep.target)) if ep is not None and ep.target else None
    got = _levels(g, person, frame)
    args = ep.attrs.get("args") if ep is not None else None
    share = str(args.get("share", social_c.MENTION)) if args else social_c.MENTION
    if g.kind == c.REMINDER:
        if not title or got is None:
            return None
        when = phrase("goals.subject.due", time=f"{local(g.due, frame.env.tz_of(frame.root)):%H:%M}") \
            if g.due else ""
        return SectionBody(f"{title}{when}", level=got[0], witness=got[1], title=phrase("goals.subject.reminder_title"),
                           provenance=(goal_target(g.id),))
    # une inquiétude pour la personne à qui elle écrit : pas un exploit, ce à quoi elle a repensé pour elle
    worry = worry_of(g, person)
    heading = phrase("goals.subject.reflected_title") if worry else phrase("goals.subject.achieved_title")
    if got is None or share == social_c.MENTION or not title:
        # une simple mention : le titre seulement s'il peut s'entendre, sinon rien de précis
        if title and got is not None and g.sensitivity <= 1:
            return SectionBody(title, level=0, title=heading, provenance=(goal_target(g.id),))
        return SectionBody(phrase("goals.subject.something"), level=0, title=heading)
    result = texts.get(g.result_ref, "")
    if share == social_c.FULL:
        drawn = phrase("goals.subject.drawn_reflection", result=result) if worry else \
            phrase("goals.subject.drawn", result=result)
        body = (f"{title}\n{drawn}" if result else title) + _quoted(g, texts)
    else:
        first = result.split(". ")[0].strip() if result else ""
        body = title + (phrase("goals.subject.in_short", first=first) if first else "")
    if result and ep and c.DISCOVERY in agency_c.reasons_and_subject(ep.attrs)[0]:
        body += "\n" + phrase("goals.subject.told")
    return SectionBody(body, level=got[0], witness=got[1], title=heading, provenance=(goal_target(g.id),))


@GOALS.section("goals", zone=Zone.VOLATILE, episodes=CONVERSATIONAL, trim_rank=45,
               title=phrase("goals.live.title"), reads=[identity_c.PERSON])
def _live_section(s: GoalsState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    texts: Mapping[str, str] = (enrich.get("goals") or {}).get("texts") or {}
    ep, aud = frame.episode, frame.audience
    if aud is None:
        return None
    person = frame.get(identity_c.PERSON(ep.target)) if ep is not None and ep.target else None
    lines, level, witness, theirs = [], 0, False, False
    mused: dict[str, int] = {}  # une rêverie finie, par son titre : où est sa ligne
    tz = frame.env.tz_of(frame.root)
    for g in _recent(s, frame)[-SHOWN * 2:]:
        title = titled(g, texts)[0]
        if not title or not audible(g, person, frame):
            continue
        if musing(g) and g.status == c.ACHIEVED and title in mused:
            # la même rêverie, reprise plus tard : une seule ligne, la plus récente (ADR 0266) — « ce matin » puis
            # « cet après-midi », mot pour mot, ne lui apprenaient rien de plus
            lines[mused[title]] = "- " + phrase("goals.live.mused", when=when_words(g.closed_at, frame.now, frame),
                                                title=title)
            continue
        if musing(g):
            # une rêverie n'est ni une nouvelle ni une réussite : la ligne le dit (rien de neuf), en réponse comme en
            # initiative — ce qu'elle en fait est à elle. À surveiller au banc : la sonde du 2026-10-02 trouvait « je
            # viens de finir de rêvasser autour de… » dans presque chaque initiative, et le code les taisait alors
            if g.status == c.ACHIEVED:
                mused[title] = len(lines)
                lines.append("- " + phrase("goals.live.mused", when=when_words(g.closed_at, frame.now, frame),
                                           title=title))
            else:
                lines.append("- " + phrase("goals.live.musing", title=title))
        elif g.status == c.ACHIEVED:
            lines.append("- " + phrase("goals.live.achieved", title=title, quoted=_quoted(g, texts)))
        elif status(g, frame.now) == c.PAUSED:
            lines.append("- " + phrase("goals.live.paused", title=title))
        elif g.kind == c.REMINDER:
            when = date_time(local(g.due, tz)) if g.due else phrase("goals.live.soon")
            lines.append("- " + phrase("goals.live.reminder", who=_who(frame, g.address), when=when, title=title))
            theirs = theirs or (person is not None and g.owner == person and not g.spoken and not g.delivered)
        else:
            waiting = ""
            if g.status == c.WAITING:
                waiting = (phrase("goals.live.waiting_for", who=_who(frame, g.wait_for)) if g.wait_for
                           else phrase("goals.live.waiting"))
            lines.append("- " + phrase("goals.live.exploring", title=title,
                                       progress=_progress(g) or phrase("goals.live.ongoing"), waiting=waiting,
                                       quoted=_quoted(g, texts)))
        if any(a != person for a in g.about):  # ce qui ne concerne que l'interlocuteur ne compte pas ici
            level = max(level, g.sensitivity)
            witness = witness or person in g.about
        if len(lines) >= SHOWN:
            break
    if not lines:
        return None
    if theirs and ep is not None and ep.kind == Kind.REPLY:  # l'outil ne sert qu'en réponse
        lines.append(phrase("goals.live.remind_change"))
    return SectionBody("\n".join(lines), level=level, witness=witness)


def step_brief(frame: Frame, req: Any) -> str:
    if (gid := _subject(frame)) and (goal := frame.get(c.PROJECT_STEP(gid))) and goal.project_trial:
        return phrase("goals.step.project_brief")
    return phrase("goals.step.brief")
