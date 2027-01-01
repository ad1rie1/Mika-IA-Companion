"""Ce que les buts apportent à l'arbitrage : avancer d'un pas, dire un
rappel à l'heure, raconter ce qu'elle a mené à bout.

- **Un pas** (``STEP``, cible ``goal:<id>``) : l'envie d'une exploration le
  porte (elle s'use). Un pas à la fois par but, espacés, au plus quatre dans
  l'heure. Aucun pour un but suspendu (et un pas en cours est supplanté : sa
  garde voit « en pause »). Les projets ont leurs exécutions à eux (``projects``).
- **Un rappel** se dit à l'heure : l'ordinaire reste sous la barre de réveil
  (il attend qu'elle se réveille), l'urgent la passe ; suspendu, il se tait.
  Il part **là où la personne est à l'échéance** (connectée, sinon joignable),
  pas à l'adresse figée au moment de la demande.
- **Raconter** : à qui, et combien, dépend du lien — jamais d'un appel au
  modèle. La personne que ça concerne si elle est amie ou proche, sinon sa
  propriétaire ; à la propriétaire tout, à une proche l'essentiel, à une amie
  une simple mention ; à personne d'autre (``contracts.social.retelling``,
  l'échelle commune aux buts et aux projets ; l'adresse :
  ``contracts.identity.reach_now``). Ce qu'elle a fouillé par curiosité ne
  la fait pas écrire à lui seul. Il suit ses envies de compagnie et
  d’expression, une trouvaille à la fois (ADR 0418). Une inquiétude pour quelqu'un n'est
  pas une bonne nouvelle : à cette personne-là, elle prend de ses nouvelles. La
  consigne ne renvoie à aucune section (le murmure qui précède l'entend aussi)
  et ne dit rien du contenu.
"""

from __future__ import annotations

from enum import StrEnum
from math import expm1, log
from typing import Any

from mika.contracts import body as body_c
from mika.contracts import goals as c
from mika.contracts import identity as identity_c
from mika.contracts import needs as needs_c
from mika.contracts import others as others_c
from mika.contracts import presence as presence_c
from mika.contracts import rss as rss_c
from mika.contracts import self_ as self_c
from mika.contracts import social as social_c
from mika.contracts import transcript as transcript_c
from mika.contracts import web as web_c
from mika.faculties.goals.faculty import (
    GOALS,
    Goal,
    GoalsParams,
    GoalsState,
    audible_to,
    budget,
    desire,
    live,
    musing,
    params,
    rank,
    status,
)
from mika.faculties.goals.tend import inquiry_expected
from mika.kernel.arbitration import Candidate, Modulation, RowView
from mika.kernel.clock import HOUR
from mika.kernel.frame import Frame
from mika.kernel.guards import Guard, floor
from mika.kernel.language import quoted
from mika.kernel.state import FrozenDict
from mika.vocab.episodes import Kind, goal_of, goal_target, workshop
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity, private_to

#: au-dessus de la barre de réveil : un rappel urgent la réveille
URGENT_EVIDENCE = body_c.WAKE_BAR + 2.0
STEP_MAY_SEE = (c.ACTIVE, c.WAITING, c.ACHIEVED, c.STUCK)


def _still(goal: int, wanted: tuple[str, ...]) -> Guard:
    """L'épisode ne vaut que tant que le but est dans cet état."""
    return Guard("but", predicate=lambda view, g=goal: view.get(c.STATUS(g)) in wanted)


def next_step_at(g: Goal, s: GoalsState, frame: Frame) -> int | None:
    """Quand ce but peut avancer d'un pas (``None`` : pas maintenant). « Avancer maintenant »
    (``nudged_at``, tant qu'aucun pas n'est parti depuis) passe avant l'espacement."""
    p = params(frame.env.params_of("goals", frame.root))
    if g.kind != c.EXPLORATION or status(g, frame.now) != c.ACTIVE:
        return None if g.kind != c.EXPLORATION or status(g, frame.now) != c.WAITING else g.waiting_until
    if g.became or g.steps >= budget(g, p) or any(r.goal == g.id and r.purpose == "step" for r in s.running.values()):
        return None
    if g.nudged_at > g.last_step_at:
        return g.nudged_at
    return g.last_step_at + p.step_spacing_us if g.last_step_at else g.opened_at


def _step_guard(g: Goal) -> Guard:
    guard = _still(g.id, STEP_MAY_SEE)
    if not (g.reading_only or g.project_trial):
        return guard
    # Sa propre clôture est légitime. Une révocation avant ou pendant le travail annule la séance.
    return guard & Guard("exploration attendue", predicate=lambda view: view.get(c.STATUS(g.id)) in c.CLOSED_STATUSES
                         or inquiry_expected(view, g))


@GOALS.propose(kinds=[Kind.STEP], reasons={c.WORK: (0.0, 12.0)},
               reads=[c.STATUS, self_c.AWAITED_READINGS, self_c.AWAITED_PROJECTS, rss_c.HEADLINES, web_c.AVAILABLE])
def _work(s: GoalsState, frame: Frame) -> list[Candidate]:
    p = params(frame.env.params_of("goals", frame.root))
    out = []
    for g in sorted(s.goals.values(), key=lambda g: g.id):
        if not live(g, frame.now):
            continue
        if (g.reading_only or g.project_trial) and not inquiry_expected(frame, g):
            continue
        at = next_step_at(g, s, frame)
        if at is None or at > frame.now:
            continue
        evidence = p.work_base + p.work_per_desire * desire(g, frame.now, p)
        evidence = max(0.0, min(12.0, evidence + p.priority_step * rank(g)))
        out.append(Candidate(
            Kind.STEP, goal_target(g.id), c.WORK, round(evidence, 4), resources=frozenset({workshop(str(g.id))}),
            # le pas lui-même peut conclure (abouti, bloqué, en attente) : seule une fin venue d'ailleurs le supplante
            guards=(_step_guard(g),),
            args=FrozenDict({"bundles": ",".join(g.bundles), "subject": goal_target(g.id)})))
    return out


class Why(StrEnum):
    """Ce qui retient la séance d'un but (``why_not_now``) : un code, que la console dit en mots
    (``inspect.WHY_WORDS``) et date quand il le faut (``inspect.LATER_WORDS``)."""

    OLD_PROJECT = "old_project"  # un ancien projet, d'avant les projets à part
    WAITING = "waiting"  # elle attend une réponse (``whom``) ou un délai
    BUSY = "busy"  # une séance est en cours
    BUDGET = "budget"  # au bout de ses séances (``done`` sur ``most``)
    ASLEEP = "asleep"  # elle dort
    NO_SLOT = "no_slot"  # plus de créneau
    HOUR_CAP = "hour_cap"  # le plafond de l'heure, tous buts confondus (``cap``)
    LATER = "later"  # l'espacement des séances la fixe plus tard


def why_not_now(g: Goal, s: GoalsState, frame: Frame) -> tuple[Why, dict[str, Any]] | None:
    """Pourquoi ce but n'a pas de séance maintenant : la raison et ce que ses mots citent (``None`` : il peut en
    avoir une). Pour une exploration active ou en attente : ``inspect.next_session`` écarte avant un rappel, un but
    clos ou en pause. L'ordre des tests est la règle ; les mots sont à la console."""
    p = params(frame.env.params_of("goals", frame.root))
    now = frame.now
    if g.kind != c.EXPLORATION:
        return Why.OLD_PROJECT, {}
    if status(g, now) == c.WAITING:
        return Why.WAITING, {"whom": g.wait_for or ""}
    if any(r.goal == g.id and r.purpose == "step" for r in s.running.values()):
        return Why.BUSY, {}
    if g.steps >= budget(g, p):
        return Why.BUDGET, {"done": g.steps, "most": budget(g, p)}
    if frame.get(body_c.SLEEP) is not body_c.SleepPhase.AWAKE:
        return Why.ASLEEP, {}
    at = next_step_at(g, s, frame)
    if at is None:
        return Why.NO_SLOT, {}
    if sum(1 for t in s.steps_at if now - t < HOUR) >= p.steps_per_hour:
        return Why.HOUR_CAP, {"cap": p.steps_per_hour}
    if at > now:
        return Why.LATER, {}
    return None


@GOALS.modulate(kinds=[Kind.STEP])
def _hourly(s: GoalsState, frame: Frame, row: RowView) -> Modulation:
    """Au plus quelques pas dans l'heure, tous buts confondus : le travail
    silencieux coûte des appels au modèle, et ne passe pas par le budget
    d'initiatives. (Les exécutions des projets ont leur propre plafond.)"""
    if goal_of(row.target) is None:
        return Modulation()
    p = params(frame.env.params_of("goals", frame.root))
    recent = sum(1 for t in s.steps_at if frame.now - t < HOUR)
    return Modulation(veto=c.STEP_CAP) if recent >= p.steps_per_hour else Modulation()


def remind_address(g: Goal, frame: Frame) -> str | None:
    """Où dire un rappel à l'échéance : là où la personne est maintenant (connectée, sinon joignable), sinon
    l'adresse d'où venait la demande."""
    return (identity_c.reach_now(frame, g.owner) if g.owner else None) or g.address


@GOALS.propose(kinds=[Kind.INITIATIVE], reasons={c.REMIND: (0.0, URGENT_EVIDENCE)},
               reads=[c.LIVE, identity_c.HANDLES, identity_c.REACHABLE, presence_c.PRESENT, identity_c.IDENTITY])
def _remind(s: GoalsState, frame: Frame) -> list[Candidate]:
    p = params(frame.env.params_of("goals", frame.root))
    out = []
    for g in sorted(s.goals.values(), key=lambda g: g.id):
        if g.kind != c.REMINDER or status(g, frame.now) != c.ACTIVE or g.spoken or g.delivered:
            continue
        if g.due is None or g.due > frame.now or g.retry_at > frame.now or g.attempts >= p.remind_attempts:
            continue
        if frame.now - g.due > p.remind_too_late_us:
            continue
        address = remind_address(g, frame)
        if not address:
            continue
        who = identity_c.person_name(frame, g.owner or "") or identity_c.person_name(frame, address)
        brief = phrase("goals.brief.remind", who=quoted(who) if who else phrase("expression.person.unnamed"))
        out.append(Candidate(
            Kind.INITIATIVE, address, c.REMIND, URGENT_EVIDENCE if g.urgent else p.remind_evidence,
            resources=frozenset({floor(address)}), guards=(_same_reminder(g, g.due + p.remind_too_late_us),),
            args=FrozenDict({"brief:goals": brief, "subject": goal_target(g.id)})))
    return out


def _same_reminder(g: Goal, until: int) -> Guard:
    """Un rappel reporté peut être encore actif. Vérifier la date, la personne et ce qu'il reste à dire."""
    def current(view):
        return view.now <= until and any(
            v.id == g.id and v.status == c.ACTIVE and v.due == g.due and v.owner == g.owner
            and v.title_ref == g.title_ref and not v.delivered and not v.pending_delivery for v in view.get(c.LIVE))

    return Guard("rappel toujours dû", predicate=current)


def confidant(g: Goal, frame: Frame) -> tuple[str, str, str] | None:
    """(personne, adresse, niveau de récit) — ou personne. La personne que ça
    concerne d'abord (si elle est amie, proche ou propriétaire), sinon une
    propriétaire joignable ; jamais quelqu'un qui n'est ni l'un ni l'autre. Le
    niveau suit l'échelle de ``contracts.social.retelling`` ; une propriétaire
    n'entend un but que s'il la concerne, ou s'il ne parle de personne
    (``about`` vide)."""
    candidates: list[str] = []
    if g.owner:
        candidates.append(g.owner)
    candidates += [a for a in g.about if a not in candidates]
    if not g.about:
        candidates += [o for o in frame.get(identity_c.OWNERS) if o not in candidates]
    for person in candidates:
        concerned = person == g.owner or person in g.about
        level = social_c.retelling(frame, person, concerned=concerned, owner_hears=concerned or not g.about)
        if level is None:
            continue
        address = identity_c.reach_now(frame, person)
        if address is not None:
            return person, address, level
    return None


def worry_of(g: Goal, person: str | None) -> bool:
    """Ce but est-il une inquiétude pour cette personne-là (ce qu'elle lui a confié) ? Alors ce n'est pas un
    résultat à lui annoncer."""
    worry = g.origin == c.FROM_EXCHANGE or (not g.origin and g.source.startswith("thought:"))
    return worry and person is not None and (person == g.owner or person in g.about)


def share_brief(g: Goal, person: str, address: str, frame: Frame) -> str:
    """Ce qui la pousse à raconter, selon d'où venait le but : ce qu'elle a mené à bout, ou ce à quoi elle a repensé
    de ce que cette personne lui avait confié — un fait ; combien en dire, et comment, est à elle (ADR 0154 : ce
    qu'elle en sait est déjà à la mesure du lien, dans la section du sujet). La consigne ne renvoie à aucune section
    et ne dit rien du contenu (le murmure qui la précède s'entend)."""
    if worry_of(g, person):
        name = identity_c.person_name(frame, person) or identity_c.person_name(frame, address)
        return phrase("goals.brief.worry", who=quoted(name) if name else phrase("expression.person.unnamed"))
    return phrase("goals.brief.share")


def worry_due(g: Goal, person: str, frame: Frame, p: GoalsParams) -> bool:
    """Ce qu'elle a pensé de ce qu'une amie lui a confié se dit en prenant de ses nouvelles — et prendre de ses
    nouvelles attend : pas pendant la conversation ni juste après (``share_worry_after_us`` après son dernier
    message), pas avant la prise de nouvelles si elle s'inquiète pour elle (``others.CHECK_IN_AT`` : les deux
    partent ensemble, une seule fois), et plus du tout si elle lui a reparlé depuis (elle a eu sa place)."""
    handles = frame.get(identity_c.HANDLES(person)) or (person,)
    if max(frame.get(transcript_c.LAST_TO(h)) for h in handles) > g.closed_at:
        return False
    heard = identity_c.last_heard(frame, person)
    return frame.now >= max(heard + p.share_worry_after_us, frame.get(others_c.CHECK_IN_AT(person)))


def curiosity(g: Goal) -> bool:
    """Née de sa curiosité : personne n'attend de l'entendre."""
    return c.curious(g.kind, g.authority, g.origin)


def _available(g: Goal, p: GoalsParams) -> bool:
    return (g.status == c.ACHIEVED and g.kind != c.REMINDER and not g.spoken and not g.shared
            and g.shareable and g.notable >= p.share_notable_from and not musing(g))


@GOALS.fact(c.DISCOVERIES, reads=[identity_c.OWNERS, identity_c.IS_OWNER, social_c.CLOSENESS, identity_c.HANDLES,
                                 identity_c.REACHABLE, presence_c.PRESENT, identity_c.PERSON, identity_c.PRESUMED])
def _discoveries(s: GoalsState, cx) -> tuple[tuple[str, int, str], ...]:
    """La même confidence que dans le partage. Pour une mention, seul un titre anodin peut revenir."""
    p = params(cx.params)
    out = []
    for g in sorted(s.goals.values(), key=lambda g: (g.closed_at, g.id), reverse=True):
        if not curiosity(g) or not _available(g, p) or not g.result_ref or not g.title_ref:
            continue
        if chosen := confidant(g, cx.facts):
            person, address, level = chosen
            if (g.about and set(g.about) != {person}) or not audible_to(g, person, private_to(person), cx.facts.get):
                continue
            if level == social_c.FULL:
                out.append((address, g.id, g.result_ref))
            elif g.sensitivity <= Sensitivity.ANODYNE:
                out.append((address, g.id, g.title_ref))
    return tuple(out)


@GOALS.propose(kinds=[Kind.INITIATIVE], reasons={c.SHARE: (0.0, 10.0), c.DISCOVERY: (0.0, 10.0)},
               reads=[identity_c.OWNERS, identity_c.IS_OWNER, social_c.CLOSENESS, identity_c.HANDLES,
                      identity_c.REACHABLE, presence_c.PRESENT, identity_c.IDENTITY, transcript_c.LAST_FROM,
                      transcript_c.LAST_TO, others_c.CHECK_IN_AT, needs_c.TALK_DRIVE])
def _share(s: GoalsState, frame: Frame) -> list[Candidate]:
    p = params(frame.env.params_of("goals", frame.root))
    out = []
    for g in sorted(s.goals.values(), key=lambda g: g.id):
        if not _available(g, p):
            continue
        discovery = curiosity(g)
        if not discovery and (g.share_attempts >= p.share_attempts or frame.now - g.closed_at > p.share_within_us):
            continue
        chosen = confidant(g, frame)
        if chosen is None:
            continue
        person, address, level = chosen
        worry = worry_of(g, person)
        if worry and not worry_due(g, person, frame, p):
            continue
        push = p.share_evidence
        if discovery:
            # L'importance qu'elle a donnée au résultat prolonge son intérêt. Après un détour ou
            # un silence, l'occasion revient peu à peu, sans décréter qu'elle en a assez parlé.
            age = max(0, frame.now - g.closed_at)
            interest = max(1, p.share_within_us * g.notable)
            drive = frame.get(needs_c.TALK_DRIVE)
            # L'âge atténue le supplément de la découverte, jamais le besoin de conversation
            # qu'elle porte déjà. Sinon, après un détour, le sujet perdrait tout arbitrage face à lui.
            base = min(drive.capacity, push)
            push = base + (push - base) * interest / (interest + age)
            if g.offered_at:
                # La disponibilité revient de façon exponentielle. L'arbitre travaille en log-odds.
                elapsed = max(1, frame.now - g.offered_at)
                push += log(-expm1(-elapsed / p.share_within_us))
            push = round(push * drive.fraction, 4)
        if push <= 0:
            continue
        told = Candidate(
            Kind.INITIATIVE, address, c.DISCOVERY if discovery else c.SHARE, round(push, 4), resources=frozenset({floor(address)}),
            includes_any=frozenset({needs_c.NEED_SOCIAL, needs_c.NEED_EXPRESSION}) if discovery else frozenset(),
            accompanies=others_c.CHECK_IN if worry else "", optional_subject=discovery,
            tie_break=(g.notable, g.id) if discovery else (),
            guards=(_still(g.id, (c.ACHIEVED,)),),
            args=FrozenDict({"brief:goals": share_brief(g, person, address, frame), "subject": goal_target(g.id),
                             "share": level}))
        out.append(told)
    return out
