"""Ce qu'un opérateur peut faire de ses buts depuis la console.

Des opérations seulement : **programmer** un rappel pour quelqu'un (un but
confié, le même événement que ses outils posent, ADR 0232), le
**reprogrammer**, **suspendre** un but
puis le **reprendre**, le faire **avancer maintenant**, lui donner une
**consigne** ou une **priorité**, tenir avec elle son **plan de travail** (des
tâches), le **clore**, le **rouvrir**. Jamais lui confier une exploration :
c'est son initiative, ou celle d'un réveil (ADR 0117). Sur ce qu'elle a entrepris d'elle-même,
on pilote sans réécrire : ni son titre, ni son envie. Les projets se pilotent
dans leur propre faculté (``projects``, ADR 0031). Jamais ce qu'elle en pense ni ce
qu'elle en ressent : un but annulé ou rouvert ne la rend ni fière ni
frustrée, une consigne s'ajoute au cadre sans réécrire son carnet.

Chaque action rend les brouillons de ses propres événements ; le moteur de la
console les journalise avec l'origine « extérieure », sous une garde qui
refuse d'agir sur un but qui a changé entre-temps.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from mika.contracts import goals as c
from mika.contracts import identity as identity_c
from mika.faculties.goals.faculty import (
    GOAL_AMENDED,
    GOAL_NUDGED,
    GOAL_PAUSED,
    GOAL_REFRAMED,
    GOAL_REOPENED,
    GOAL_RESUMED,
    GOALS,
    TASK_ADDED,
    TASK_CHANGED,
    TASK_REMOVED,
    TASKS_KEPT,
    Goal,
    GoalsState,
    Task,
    budget,
    goal_at,
    live,
    params,
    status,
    task_at,
    workable,
)
from mika.faculties.goals.tools import closing, reminder
from mika.kernel.clock import DAY, instant, local
from mika.kernel.events import Content
from mika.kernel.forms import Knob
from mika.kernel.frame import Frame
from mika.kernel.guards import Guard
from mika.kernel.operate import ActionContext, Done, Refused
from mika.kernel.translate import localized

#: ce que la fiche montre d'un texte oublié (jamais un texte à réécrire)
FORGOTTEN = "(oublié)"

#: une échéance au-delà est sans doute une faute de frappe
DUE_HORIZON = 3 * 366 * DAY
#: une date sans heure : en fin de journée
DEFAULT_HOUR = 18
_ISO = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})(?:(?:\s+|t)(?:à\s*)?(\d{1,2})\s*[:h]\s*(\d{2})?)?$")
_FR = re.compile(r"^(\d{1,2})/(\d{1,2})(?:/(\d{2}|\d{4}))?(?:\s+(?:à\s*)?(\d{1,2})\s*[:h]\s*(\d{2})?)?$")
CANCELLED_REASON = localized("annulé par un opérateur")


def parse_due(text: str, tz: ZoneInfo, now: int) -> int:
    """Une échéance tapée à la française (« 2026-10-02 18:00 », « 02/10/2026 à
    18h », « 02/10 18h30 », une date seule = 18 h), en heure locale ; lève
    ``ValueError`` avec la raison, en français."""
    raw = " ".join(text.strip().lower().split())  # « 18H », « 2026-10-02T18:00 » : en minuscules
    iso, fr = _ISO.match(raw), _FR.match(raw)
    if iso is not None:
        year, month, day, hour, minute = iso.groups()
    elif fr is not None:
        day, month, year, hour, minute = fr.groups()
    else:
        raise ValueError("date illisible : écris-la « 2026-10-02 18:00 » ou « 02/10/2026 18h »")
    if year is None:
        y = local(now, tz).year
    else:
        y = int(year) + (2000 if len(year) == 2 else 0)
    h, m = (int(hour), int(minute or 0)) if hour is not None else (DEFAULT_HOUR, 0)
    try:
        due = instant(datetime(y, int(month), int(day), h, m, tzinfo=tz))
        if year is None and due <= now:  # « 02/10 » sans année : le prochain
            due = instant(datetime(y + 1, int(month), int(day), h, m, tzinfo=tz))
    except ValueError:
        raise ValueError("cette date n'existe pas (jour, mois ou heure hors bornes)") from None
    if due <= now:
        raise ValueError("cette date est déjà passée")
    if due > now + DUE_HORIZON:
        raise ValueError("c'est trop loin : trois ans au plus")
    return due


def _still(goal: int, wanted: tuple[str, ...]) -> Guard:
    """L'opération ne vaut que si le but est toujours dans l'état où l'opérateur l'a vu."""
    return Guard("but inchangé", predicate=lambda view, g=goal: view.get(c.STATUS(g)) in wanted)


PRIORITY_CHOICES = ((c.LOW, "basse"), (c.NORMAL, "normale"), (c.HIGH, "haute"), (c.URGENT, "urgente"))
PRIORITY_HELP = ("Entre deux buts qui peuvent avancer, le plus prioritaire passe devant. Elle ne contourne ni "
                 "le plafond de séances par heure, ni le sommeil.")


# ── Suspendre, reprendre ──────────────────────────────────────────────────


class NoArgs(BaseModel):
    pass


def _pausable(s: GoalsState, frame: Frame, key: str) -> bool:
    g = goal_at(s, key)
    return g is not None and workable(g, frame.now)


def _resumable(s: GoalsState, frame: Frame, key: str) -> bool:
    g = goal_at(s, key)
    return g is not None and status(g, frame.now) == c.PAUSED


def _target(s: GoalsState, ctx: ActionContext) -> Goal:
    g = goal_at(s, ctx.subject)
    if g is None:
        raise Refused(f"Aucun but « {ctx.subject} » en mémoire.")
    return g


@GOALS.action("pause", title="Mettre en pause", args=NoArgs, emits=[GOAL_PAUSED], subject="goal", order=10,
              available=_pausable,
              description="Plus aucun pas ni rappel, et son envie ne s'use pas, jusqu'à ce que tu le reprennes.")
def _pause(s: GoalsState, frame: Frame, args: NoArgs, ctx: ActionContext) -> Done:
    g = _target(s, ctx)
    return Done(drafts=(GOAL_PAUSED.draft(goal=g.id, by=ctx.by, owner=g.owner, about=g.about),),
                message="But mis en pause.", guard=_still(g.id, (c.ACTIVE, c.WAITING)))


@GOALS.action("reprendre", title="Reprendre", args=NoArgs, emits=[GOAL_RESUMED], subject="goal", order=20,
              available=_resumable, description="Il repart d'où il en était.")
def _resume(s: GoalsState, frame: Frame, args: NoArgs, ctx: ActionContext) -> Done:
    g = _target(s, ctx)
    return Done(drafts=(GOAL_RESUMED.draft(goal=g.id, by=ctx.by, owner=g.owner, about=g.about),),
                message="But repris.", guard=_still(g.id, (c.PAUSED,)))


# ── Une consigne ──────────────────────────────────────────────────────────


class InstructionArgs(BaseModel):
    instruction: Annotated[str, Knob(label="Consigne", widget="textarea",
                                     help="elle la lira à sa prochaine séance ; la plus récente prime"),
                           Field(min_length=1, max_length=2000)]


def _amendable(s: GoalsState, frame: Frame, key: str) -> bool:
    g = goal_at(s, key)
    return g is not None and live(g, frame.now) and g.kind == c.EXPLORATION


@GOALS.action("consigne", title="Donner une consigne", args=InstructionArgs, emits=[GOAL_AMENDED], subject="goal",
              order=30, available=_amendable,
              description="Une précision sur ce qu'elle doit faire, ajoutée au cadre du but.")
def _amend(s: GoalsState, frame: Frame, args: InstructionArgs, ctx: ActionContext) -> Done:
    g = _target(s, ctx)
    text = args.instruction.strip()
    if not text:
        raise Refused("La consigne est vide.", {"instruction": "valeur requise"})
    draft = GOAL_AMENDED.draft(goal=g.id, instruction=Content.of(text, level=g.sensitivity), by=ctx.by,
                               owner=g.owner, about=g.about)
    return Done(drafts=(draft,), message="Consigne ajoutée : elle la lira à sa prochaine séance.",
                guard=_still(g.id, c.LIVE_STATUSES))


# ── Clore ─────────────────────────────────────────────────────────────────


def _closable(s: GoalsState, frame: Frame, key: str) -> bool:
    g = goal_at(s, key)
    return g is not None and live(g, frame.now)


@GOALS.action("clore", title="Clore", args=NoArgs, emits=[c.GOAL_CLOSED], subject="goal", order=90,
              available=_closable, danger=True,
              confirm="Clore ce but ? Elle n'y travaillera plus (il sera « annulé », sans qu'elle en soit affectée).",
              description="Le but est annulé : plus de séance, plus de rappel. Elle n'en tire ni fierté ni frustration.")
def _close(s: GoalsState, frame: Frame, args: NoArgs, ctx: ActionContext) -> Done:
    g = _target(s, ctx)
    return Done(drafts=(closing(ctx, g, c.CANCELLED, reason=CANCELLED_REASON),), message="But clos (annulé).",
                guard=_still(g.id, c.LIVE_STATUSES))


# ── Relire un but (pré-remplir les formulaires) ───────────────────────────


def _texts(ports: Mapping[str, Any], refs: Iterable[str]) -> Mapping[str, str]:
    store = ports.get("store")
    wanted = [r for r in refs if r]
    return store.content(wanted) if store is not None and wanted else {}


def _due_text(frame: Frame, due: int | None) -> str:
    """Une échéance comme la relit un champ « date et heure » (heure locale)."""
    return local(due, frame.env.tz_of(frame.root)).strftime("%Y-%m-%dT%H:%M") if due is not None else ""


# ── Programmer un rappel ──────────────────────────────────────────────────

#: les champs d'un rappel, les mêmes pour le programmer et pour le reprogrammer
WHAT_KNOB = Knob(label="Ce qu'il faudra rappeler", advanced=False, order=10)
WHEN_KNOB = Knob(label="Quand", widget="datetime", advanced=False, order=20, help="En heure locale.")
URGENT_KNOB = Knob(label="Urgent (même la nuit)", advanced=False, order=30,
                   help="Un rappel urgent la réveille ; l'ordinaire attend son réveil.")
#: d'où vient un rappel programmé depuis la console (``GoalOpened.source``), comme un projet qu'on y crée
FROM_CONSOLE = "operator"


class ProgramArgs(BaseModel):
    what: Annotated[str, WHAT_KNOB] = Field(default="", max_length=300)
    when: Annotated[str, WHEN_KNOB] = Field(default="", max_length=40)
    # « — » en tête de la liste des personnes (un champ qui peut rester vide) : toi
    owner: Annotated[str | None, Knob(label="Pour qui", widget="subject", subject="person", advanced=False, order=25,
                                      help="La personne à qui elle le rappellera. Vide : toi.")
                     ] = Field(default=None, max_length=120)
    urgent: Annotated[bool, URGENT_KNOB] = False


def _known_person(frame: Frame, key: str, me: str | None) -> str | None:
    """La clé de personne de ``key`` si l'identité la connaît (une adresse vue, une propriétaire) ou si c'est
    l'opérateur lui-même, sinon rien : la règle du « Pour qui » d'un projet."""
    person = frame.get(identity_c.PERSON(key))
    if frame.get(identity_c.HANDLES(person)) or person in frame.get(identity_c.OWNERS):
        return person
    return person if me and me in (person, key) else None


@GOALS.action("programmer", title="Programmer un rappel", args=ProgramArgs, emits=[c.GOAL_OPENED], section="buts",
              order=10,
              description="Elle le dira à la personne à l'heure dite, là où elle la trouvera alors. Un rappel "
                          "ordinaire attend qu'elle soit réveillée ; un rappel urgent passe même la nuit.")
def _program(s: GoalsState, frame: Frame, args: ProgramArgs, ctx: ActionContext) -> Done:
    """Un rappel confié, comme ceux que ses outils posent (``tools.reminder``, ADR 0232) : la console le demande
    pour quelqu'un, à une date dite. Pour toi, il se dit à défaut là d'où tu l'as programmé, comme un rappel demandé
    en conversation."""
    errors: dict[str, str] = {}
    what = args.what.strip()
    if not what:
        errors["what"] = "valeur requise"
    tz = frame.env.tz_of(frame.root)
    due = 0
    if not args.when.strip():
        errors["when"] = "valeur requise"
    else:
        try:
            due = parse_due(args.when, tz, frame.now)
        except ValueError as exc:
            errors["when"] = str(exc)
    me = frame.get(identity_c.PERSON(ctx.by)) if ctx.by else None
    owner, asked = me, (args.owner or "").strip()
    if asked:
        owner = _known_person(frame, asked, me)
        if owner is None:
            errors["owner"] = f"personne inconnue : « {asked[:60]} »"
    elif owner is None:
        errors["owner"] = "valeur requise"
    if errors or owner is None:
        raise Refused("Le rappel n'a pas été programmé : vérifie le formulaire.", errors)
    draft = reminder(what, owner, due, urgent=args.urgent, source=FROM_CONSOLE,
                     address=ctx.by if owner == me else None)
    at = local(due, tz)
    return Done(drafts=(draft,), message=f"Rappel programmé : le {at:%d/%m/%Y} à {at:%H:%M}"
                                         f"{', urgent' if args.urgent else ''}.")


# ── Reprogrammer un rappel ────────────────────────────────────────────────


class RescheduleArgs(BaseModel):
    what: Annotated[str, WHAT_KNOB] = Field(max_length=300)
    when: Annotated[str, WHEN_KNOB] = Field(max_length=40)
    urgent: Annotated[bool, URGENT_KNOB] = False


def can_reschedule(s: GoalsState, frame: Frame, key: str) -> bool:
    g = goal_at(s, key)
    return g is not None and g.kind == c.REMINDER and live(g, frame.now) and not g.spoken and not g.delivered


def _reschedule_initial(s: GoalsState, frame: Frame, key: str, ports: Mapping[str, Any]) -> dict[str, Any]:
    g = goal_at(s, key)
    if g is None:
        return {}
    return {"what": _texts(ports, (g.title_ref,)).get(g.title_ref, ""), "when": _due_text(frame, g.due),
            "urgent": g.urgent}


@GOALS.action("reprogrammer", title="Reprogrammer le rappel", args=RescheduleArgs, emits=[GOAL_REFRAMED],
              subject="goal", order=5, available=can_reschedule, initial=_reschedule_initial,
              description="Son texte, son heure, s'il est urgent. Ses tentatives repartent de zéro.")
def _reschedule(s: GoalsState, frame: Frame, args: RescheduleArgs, ctx: ActionContext) -> Done:
    g = _target(s, ctx)
    texts = _texts(ctx.ports or {}, (g.title_ref,))
    changes: dict[str, Any] = {}
    errors: dict[str, str] = {}
    what = args.what.strip()
    if not what:
        errors["what"] = "valeur requise"
    elif what != texts.get(g.title_ref, ""):
        changes["title"] = Content.of(what, level=g.sensitivity)
    if args.when.strip() != _due_text(frame, g.due):
        try:
            changes["due"] = parse_due(args.when, frame.env.tz_of(frame.root), frame.now)
        except ValueError as exc:
            errors["when"] = str(exc)
    if args.urgent != g.urgent:
        changes["urgent"] = args.urgent
    if errors:
        raise Refused("Le rappel n'a pas été reprogrammé : vérifie le formulaire.", errors)
    if not changes:
        raise Refused("Rien n'a changé.")
    draft = GOAL_REFRAMED.draft(goal=g.id, by=ctx.by, owner=g.owner, about=g.about, **changes)
    return Done(drafts=(draft,), message="Rappel reprogrammé.", guard=_still(g.id, c.LIVE_STATUSES))


# ── La priorité ───────────────────────────────────────────────────────────


class PriorityArgs(BaseModel):
    priority: Annotated[str, Knob(label="Priorité", choices=PRIORITY_CHOICES, advanced=False, help=PRIORITY_HELP)
                        ] = c.NORMAL


def can_prioritize(s: GoalsState, frame: Frame, key: str) -> bool:
    g = goal_at(s, key)
    return g is not None and live(g, frame.now) and g.kind == c.EXPLORATION


def _priority_initial(s: GoalsState, frame: Frame, key: str) -> dict[str, Any]:
    g = goal_at(s, key)
    return {"priority": g.priority} if g is not None else {}


@GOALS.action("priorite", title="Priorité", args=PriorityArgs, emits=[GOAL_REFRAMED], subject="goal", order=25,
              available=can_prioritize, initial=_priority_initial,
              description="Entre deux buts qui peuvent avancer, le plus prioritaire passe devant.")
def _prioritize(s: GoalsState, frame: Frame, args: PriorityArgs, ctx: ActionContext) -> Done:
    g = _target(s, ctx)
    if args.priority == g.priority:
        raise Refused("C'est déjà sa priorité.", {"priority": "inchangée"})
    draft = GOAL_REFRAMED.draft(goal=g.id, priority=args.priority, by=ctx.by, owner=g.owner, about=g.about)
    return Done(drafts=(draft,), message="Priorité changée.", guard=_still(g.id, c.LIVE_STATUSES))


# ── Avancer maintenant ────────────────────────────────────────────────────


def _advanceable(s: GoalsState, frame: Frame, key: str) -> bool:
    g = goal_at(s, key)
    if g is None or g.kind != c.EXPLORATION or not workable(g, frame.now):
        return False
    p = params(frame.env.params_of("goals", frame.root))
    running = any(r.goal == g.id and r.purpose == "step" for r in s.running.values())
    return not running and g.steps < budget(g, p) and not g.nudged_at > g.last_step_at


@GOALS.action("avancer", title="Avancer maintenant", args=NoArgs, emits=[GOAL_NUDGED], subject="goal", order=8,
              available=_advanceable,
              description="Sa prochaine séance n'attend ni l'espacement ni une attente en cours ; elle reste sous le "
                          "plafond de séances par heure, et jamais pendant son sommeil.")
def _advance(s: GoalsState, frame: Frame, args: NoArgs, ctx: ActionContext) -> Done:
    g = _target(s, ctx)
    draft = GOAL_NUDGED.draft(goal=g.id, by=ctx.by, owner=g.owner, about=g.about)
    return Done(drafts=(draft,), message="Elle y avance dès que possible.", guard=_still(g.id, (c.ACTIVE, c.WAITING)))


# ── Rouvrir ───────────────────────────────────────────────────────────────


class ReopenArgs(BaseModel):
    extra: Annotated[int, Knob(label="Séances de plus", advanced=False, order=10,
                               help="Combien de séances elle a encore, au moins, à partir d'où elle en est.")
                     ] = Field(default=4, ge=1, le=50)
    instruction: Annotated[str, Knob(label="Consigne (facultative)", widget="textarea", advanced=False, order=20,
                                     help="Ce qu'elle doit faire autrement cette fois ; elle la lira à la prochaine séance.")
                           ] = Field(default="", max_length=2000)


def can_reopen(s: GoalsState, frame: Frame, key: str) -> bool:
    g = goal_at(s, key)
    return g is not None and g.kind == c.EXPLORATION and g.status in c.CLOSED_STATUSES and g.status != c.ACHIEVED


@GOALS.action("rouvrir", title="Rouvrir", args=ReopenArgs, emits=[GOAL_REOPENED, GOAL_AMENDED], subject="goal",
              order=12, available=can_reopen,
              description="Il reprend là où il s'était arrêté, avec quelques séances de plus. Elle n'en ressent rien : ni "
                          "fierté, ni frustration.")
def _reopen(s: GoalsState, frame: Frame, args: ReopenArgs, ctx: ActionContext) -> Done:
    g = _target(s, ctx)
    drafts: list[Any] = [GOAL_REOPENED.draft(goal=g.id, extra=args.extra, by=ctx.by, owner=g.owner, about=g.about)]
    if args.instruction.strip():
        drafts.append(GOAL_AMENDED.draft(goal=g.id, instruction=Content.of(args.instruction.strip(),
                                                                              level=g.sensitivity),
                                         by=ctx.by, owner=g.owner, about=g.about))
    return Done(drafts=tuple(drafts), message="Rouvert : elle y retourne.", guard=_still(g.id, (g.status,)))


# ── Le plan de travail ────────────────────────────────────────────────────


class TaskAddArgs(BaseModel):
    text: Annotated[str, Knob(label="Tâche", widget="textarea", advanced=False,
                              help="Une étape à faire, en une phrase ; elle la lira à sa prochaine séance et la cochera "
                                   "quand elle sera faite.")] = Field(min_length=1, max_length=500)


class TaskStatusArgs(BaseModel):
    task: Annotated[str, Knob(label="Tâche", widget="hidden")] = Field(min_length=1, max_length=12)
    status: Annotated[str, Knob(label="Statut", widget="hidden")] = Field(min_length=1, max_length=12)


class TaskEditArgs(BaseModel):
    task: Annotated[str, Knob(label="Tâche", widget="hidden")] = Field(min_length=1, max_length=12)
    text: Annotated[str, Knob(label="Tâche", widget="textarea", advanced=False)] = Field(min_length=1,
                                                                                         max_length=500)
    note: Annotated[str, Knob(label="Résultat ou raison du blocage", widget="textarea", advanced=False,
                              help="Facultatif.")] = Field(default="", max_length=1000)


class TaskArgs(BaseModel):
    task: Annotated[str, Knob(label="Tâche", widget="hidden")] = Field(min_length=1, max_length=12)


def can_plan(s: GoalsState, frame: Frame, key: str) -> bool:
    g = goal_at(s, key)
    return g is not None and live(g, frame.now) and g.kind == c.EXPLORATION


def _task_of(g: Goal, raw: str) -> Task:
    t = task_at(g, raw)
    if t is None:
        raise Refused(f"Aucune tâche n° {raw[:12]} dans ce but (retirée entre-temps ?).")
    return t


def _task_common(g: Goal, ctx: ActionContext) -> dict[str, Any]:
    return {"goal": g.id, "author": "operator", "by": ctx.by, "owner": g.owner, "about": g.about}


@GOALS.action("tache_ajouter", title="Ajouter une tâche", args=TaskAddArgs, emits=[TASK_ADDED], subject="goal",
              order=40, available=can_plan,
              description="Une étape de son plan de travail : elle la voit à chaque séance, marquée « demandée ».")
def _task_add(s: GoalsState, frame: Frame, args: TaskAddArgs, ctx: ActionContext) -> Done:
    g = _target(s, ctx)
    if len(g.tasks) >= TASKS_KEPT:
        raise Refused(f"Son plan a déjà {TASKS_KEPT} tâches : retires-en avant d'en ajouter.")
    draft = TASK_ADDED.draft(task=g.task_seq + 1, text=Content.of(args.text.strip(), level=g.sensitivity),
                             **_task_common(g, ctx))
    return Done(drafts=(draft,), message="Tâche ajoutée à son plan.", guard=_still(g.id, c.LIVE_STATUSES))


@GOALS.action("tache_statut", title="Changer le statut", args=TaskStatusArgs, emits=[TASK_CHANGED],
              subject="goal", order=41, available=can_plan)
def _task_status(s: GoalsState, frame: Frame, args: TaskStatusArgs, ctx: ActionContext) -> Done:
    g = _target(s, ctx)
    t = _task_of(g, args.task)
    if args.status not in c.TASK_STATUSES:
        raise Refused(f"Statut inconnu : « {args.status[:12]} ».")
    if args.status == t.status:
        raise Refused("La tâche a déjà ce statut.")
    draft = TASK_CHANGED.draft(task=t.id, status=args.status, **_task_common(g, ctx))
    return Done(drafts=(draft,), message=f"Tâche n° {t.id} : {TASK_STATUS_FR[args.status]}.",
                guard=_still(g.id, c.LIVE_STATUSES))


@GOALS.action("tache_modifier", title="Modifier la tâche", args=TaskEditArgs, emits=[TASK_CHANGED],
              subject="goal", order=42, available=can_plan)
def _task_edit(s: GoalsState, frame: Frame, args: TaskEditArgs, ctx: ActionContext) -> Done:
    g = _target(s, ctx)
    t = _task_of(g, args.task)
    texts = _texts(ctx.ports or {}, (t.text_ref, t.note_ref))
    changes: dict[str, Any] = {}
    text, note = args.text.strip(), args.note.strip()
    # la mention d'un texte oublié n'est pas un texte : la renvoyer telle quelle ne change rien
    if text != texts.get(t.text_ref, "") and text != FORGOTTEN:
        changes["text"] = Content.of(text, level=g.sensitivity)
    if note and note != texts.get(t.note_ref, "") and note != FORGOTTEN:
        changes["note"] = Content.of(note, level=g.sensitivity)
    elif not note and t.note_ref:  # un champ vidé efface la note
        changes["clear_note"] = True
    if not changes:
        raise Refused("Rien n'a changé.")
    draft = TASK_CHANGED.draft(task=t.id, **changes, **_task_common(g, ctx))
    return Done(drafts=(draft,), message=f"Tâche n° {t.id} modifiée.", guard=_still(g.id, c.LIVE_STATUSES))


@GOALS.action("tache_retirer", title="Retirer la tâche", args=TaskArgs, emits=[TASK_REMOVED], subject="goal",
              order=43, available=can_plan, danger=True, confirm="Retirer cette tâche de son plan ?")
def _task_remove(s: GoalsState, frame: Frame, args: TaskArgs, ctx: ActionContext) -> Done:
    g = _target(s, ctx)
    t = _task_of(g, args.task)
    draft = TASK_REMOVED.draft(task=t.id, **_task_common(g, ctx))
    return Done(drafts=(draft,), message=f"Tâche n° {t.id} retirée.", guard=_still(g.id, c.LIVE_STATUSES))


TASK_STATUS_FR = {c.TODO: "à faire", c.DOING: "en cours", c.TASK_DONE: "faite", c.TASK_BLOCKED: "bloquée"}
