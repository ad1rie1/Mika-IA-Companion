"""Types d'épisodes, rôles de modèle, étiquettes de sections, et l'issue d'un épisode en mots.

Un **rôle voix** est un rôle où c'est elle qui écrit (répondre, prendre la
parole, travailler, murmurer, écrire son journal, rêver, se raconter) : la
passerelle exige la persona. Les **rôles utilitaires** (extraire, valider,
décrire une image…) ne parlent pas en son nom.

L'issue d'un épisode (``kernel.episode.Outcome``) se dit ici, une fois, pour
toute la console : la page Épisodes de l'inspecteur et les onglets d'un but ou
d'un projet, que les facultés dessinent et qui ne peuvent pas lire l'inspecteur.
"""

from __future__ import annotations

import enum
from typing import Any

from mika.kernel.episode import Outcome


class Kind(enum.StrEnum):
    REPLY = "REPLY"
    INITIATIVE = "INITIATIVE"
    STEP = "STEP"
    MURMUR = "MURMUR"
    #: une tâche silencieuse qu'une faculté lui confie (préparer un brouillon de réponse) : pour elle seule
    TASK = "TASK"
    #: une exécution de travail sur un projet, dans son mode à elle (sa voix, son humeur, ses avis)
    WORK = "WORK"
    #: une exécution de travail sur un projet en mode impersonnel (sans persona, sans affect)
    JOB = "JOB"
    #: un réveil par API (ADR 0068), dans son mode à elle : ce qu'un appel lui demande, pour elle seule
    WAKE = "WAKE"
    #: un réveil par API en mode impersonnel (sans persona, sans affect)
    WAKE_JOB = "WAKE_JOB"


#: Les épisodes où elle s'adresse à quelqu'un, dans le fil de conversation.
CONVERSATIONAL = frozenset({Kind.REPLY, Kind.INITIATIVE})

#: Le mode pro (ADR 0116) : une façon de répondre que son opératrice choisit pour un message — un travail, comme dans
#: Claude Code. Ni sa voix de chat, ni son tempérament, ni la seconde passe ; ses outils se voient en direct.
PRO = "pro"
#: les modes qu'un message peut demander (``""`` : la conversation ordinaire)
MODES = frozenset({PRO})
#: La relecture indépendante d'un travail de projet (ADR 0276) : un mode qu'un candidat demande, jamais un message —
#: une exécution impersonnelle sous un autre rôle de modèle (``Role.REVIEW``), avec un budget plus court.
REVIEW = "review"
#: Les épisodes de travail, que personne n'écoute : une séance sur un but, une exécution sur un projet, un réveil.
WORKING = frozenset({Kind.STEP, Kind.WORK, Kind.JOB, Kind.WAKE, Kind.WAKE_JOB})
#: Les exécutions d'un projet (ses deux modes).
PROJECT_KINDS = frozenset({Kind.WORK, Kind.JOB})
#: Les réveils par API sans projet (ses deux modes, ADR 0068) : leurs outils sont ceux que le réveil a choisis.
WAKE_KINDS = frozenset({Kind.WAKE, Kind.WAKE_JOB})


# ── L'issue d'un épisode, en mots (la console) ──────────────────────────

#: comment un épisode s'est terminé : (libellé, ton) ; une issue qui n'y est pas se dit telle quelle, sans ton
OUTCOME_WORDS: dict[str, tuple[str, str]] = {
    Outcome.DONE: ("terminé", "ok"), Outcome.ABSTAINED: ("s'est tue", "muted"),
    Outcome.SUPERSEDED: ("supplanté", "warn"), Outcome.TIMEOUT: ("trop long", "danger"),
    Outcome.FAILED: ("échec", "danger"), Outcome.PREEMPTED: ("a cédé la place", "warn"),
    Outcome.INTERRUPTED: ("interrompu par un arrêt", "warn"), Outcome.CANCELLED: ("annulé", "muted"),
}
#: les sortes d'épisodes qui, menées à bien, ont parlé (les autres ont travaillé)
SPEAKING_KINDS = frozenset({Kind.REPLY, Kind.INITIATIVE, Kind.MURMUR})
SPOKE = ("a parlé", "ok")


def outcome_words(value: str | None, kind: str | None = None) -> tuple[str, str]:
    """L'issue d'un épisode, (libellé, ton) ; ``kind`` donné, une parole menée à bien se dit « a parlé »."""
    if value == Outcome.DONE and kind in SPEAKING_KINDS:
        return SPOKE
    return OUTCOME_WORDS.get(str(value or ""), (str(value or "—"), ""))


#: La cible d'un épisode qui ne s'adresse à personne mais porte sur un but
#: (un pas de travail) : ``goal:12``. Personne ne l'écoute.
GOAL_PREFIX = "goal:"


def goal_target(goal: int) -> str:
    return f"{GOAL_PREFIX}{goal}"


#: La cible d'une tâche (``Kind.TASK``) : ``task:<faculté>:<objet>`` (``task:email:perso:<id@x>``).
#: Personne ne l'écoute non plus.
TASK_PREFIX = "task:"
#: ce qu'on lui demande se fait tout de suite tant qu'on l'attend : une demi-heure, comme les clients qui la suivent
#: (ADR 0306) ; plus vieille, elle redevient une tâche ordinaire (sa file, son sommeil)
AWAITED_FOR_US = 30 * 60 * 1_000_000
#: la garde d'un épisode supplanté sur son bail par un épisode de premier plan (``runtime.pipeline``)
PREEMPTION_GUARD = "préemption"


def task_target(owner: str, key: str) -> str:
    return f"{TASK_PREFIX}{owner}:{key}"


def gave_way(outcome: str, guard: str | None = None) -> bool:
    """Un épisode qui a cédé la place à ce qu'on attendait (préempté dans sa voie, ou supplanté sur son bail par le
    premier plan, ADR 0306) : ce n'est pas un essai qu'il a fait — une tâche le retentera."""
    return outcome == Outcome.PREEMPTED or (outcome == Outcome.SUPERSEDED and guard == PREEMPTION_GUARD)


def task_of(target: str | None) -> tuple[str, str] | None:
    """``(faculté, objet)`` d'une cible de tâche, sinon ``None``."""
    if not target or not target.startswith(TASK_PREFIX):
        return None
    owner, _, key = target[len(TASK_PREFIX):].partition(":")
    return (owner, key) if owner and key else None


def pro_strand(frame: Any) -> tuple[str, str] | None:
    """L'adresse et le fil de travail où elle répond en mode pro, en privé (ADR 0164) ; ``None`` ailleurs (la
    conversation ordinaire, un salon, une initiative, une exécution, une console qui juge sans ce qu'elle vit). Les
    projets (l'atelier de son fil) et le bastion (le fil d'une machine) le lisent ici, une seule règle."""
    ep = getattr(frame, "episode", None) if frame is not None else None
    if ep is None or ep.kind != Kind.REPLY or not ep.target or ep.attrs.get("mode") != PRO:
        return None
    strand = ep.attrs.get("strand")
    if not strand or ep.attrs.get("room"):
        return None
    return ep.target, str(strand)


#: L'appel d'un outil prêté à un agent (ADR 0122) : une séance sans modèle, nommée d'après son point de prêt
#: (``pret:claude-code:3f2a…``) ; tout ce qu'elle demande en porte le nom (``<séance>:<outil>:1``).
LENT_PREFIX = "pret:"


def lent_episode(point: str, token: str) -> str:
    return f"{LENT_PREFIX}{point}:{token}"


def lent_point(episode: str | None) -> str:
    """Le point de prêt d'où vient un appel — son épisode, ou la demande qu'il a faite — ; vide : pas un agent."""
    if not episode or not episode.startswith(LENT_PREFIX):
        return ""
    point, _, rest = episode[len(LENT_PREFIX):].partition(":")
    return point if rest else ""


def waits_for_card(episode: Any) -> bool:
    """Un outil attend-il ici la décision d'une carte avant de rendre la main ? En mode pro, la personne regarde le
    travail (ADR 0165) ; prêté, l'agent n'a que cet appel pour recevoir ce que l'acte donne (ADR 0394)."""
    return episode is not None and (episode.attrs.get("mode") == PRO or bool(lent_point(episode.id)))


def is_work_target(target: str | None) -> bool:
    """Un but, un projet ou une tâche : une cible qui n'est pas quelqu'un."""
    return goal_of(target) is not None or project_of(target) is not None or task_of(target) is not None


def goal_of(target: str | None) -> int | None:
    if not target or not target.startswith(GOAL_PREFIX):
        return None
    try:
        return int(target[len(GOAL_PREFIX):])
    except ValueError:
        return None


def workshop(key: str) -> str:
    """La ressource « cet atelier », qu'un épisode tient par un bail pendant qu'il y travaille (``Proposal.resources``) :
    celui d'un but (son numéro), d'un projet (``projet-<n>``), d'un réveil (``reveil-<nom>``) — trois propriétaires
    la nomment, et deux épisodes ne travaillent pas dans le même atelier."""
    return f"workshop:{key}"


#: La cible d'une exécution sur un projet : ``project:7``. Personne ne l'écoute.
PROJECT_PREFIX = "project:"


def project_target(project: int) -> str:
    return f"{PROJECT_PREFIX}{project}"


def project_of(target: str | None) -> int | None:
    if not target or not target.startswith(PROJECT_PREFIX):
        return None
    try:
        return int(target[len(PROJECT_PREFIX):])
    except ValueError:
        return None


class Role(enum.StrEnum):
    # voix
    REPLY = "reply"
    INITIATIVE = "initiative"
    STEP = "step"
    MURMUR = "murmur"
    FOCUS = "focus"
    JOURNAL = "journal"
    DREAM = "dream"
    NARRATIVE = "narrative"
    #: travailler sur un projet, dans son mode à elle
    PROJECT = "project"
    # utilitaires
    #: travailler sur un projet en mode impersonnel (sans persona)
    JOB = "job"
    #: relire le travail conclu d'un projet avant qu'il sorte (ADR 0276) : une exécution impersonnelle, à part de
    #: celle qui a travaillé ; sans modèle à elle, celui des exécutions impersonnelles
    REVIEW = "review"
    EXTRACT = "extract"
    VALIDATE = "validate"
    PROFILE = "profile"
    #: se faire une idée de quelqu'un qu'elle lit sans lui parler (ADR 0298) : quelques faits tirés de ses derniers
    #: messages ; sans modèle à lui, celui qui retient
    PORTRAIT = "portrait"
    #: juger si deux fiches de l'annuaire sont la même personne (ADR 0304) ; sans modèle à lui, celui qui retient
    MATCH = "match"
    INTERPRET = "interpret"
    TRIAGE = "triage"
    CAPTION = "caption"
    COMPACT = "compact"
    PLAN = "plan"
    #: rendre sa parole naturelle, une seconde passe sur le texte seul (ADR 0112) ; sans repli : la passe ne se fait
    #: que si l'opératrice lui donne un modèle
    POLISH = "polish"
    #: répondre en mode pro (ADR 0116) : un travail demandé dans le chat ; retombe sur la réponse
    PRO = "pro"
    #: écrire son caractère d'après sa matrice (ADR 0139), une fois par tempérament ; retombe sur la réponse (il faut
    #: un modèle qui écrit bien)
    CHARACTER = "character"
    #: corriger les fautes d'un texte que la personne écrit, sans en changer les mots (« Corriger », Mail et Teams,
    #: ADR 0307) ; sans repli : le bouton reste éteint tant qu'on ne lui donne pas de modèle
    CORRECT = "correct"


VOICE_ROLES = frozenset({Role.REPLY, Role.INITIATIVE, Role.STEP, Role.MURMUR, Role.FOCUS, Role.JOURNAL, Role.DREAM,
                         Role.NARRATIVE, Role.PROJECT, Role.PRO})
#: Replis quand un rôle n'a pas de modèle : tout ce qui parle retombe sur la
#: réponse (le seul rôle qu'une installation neuve configure forcément).
FALLBACKS = {
    Role.INITIATIVE: Role.REPLY, Role.STEP: Role.REPLY, Role.MURMUR: Role.REPLY, Role.JOURNAL: Role.REPLY,
    Role.FOCUS: Role.REPLY,
    Role.DREAM: Role.REPLY, Role.NARRATIVE: Role.REPLY, Role.PRO: Role.REPLY, Role.CHARACTER: Role.REPLY,
    # un projet travaille d'abord avec le modèle de ses séances ; l'impersonnel, avec celui de ses projets
    Role.PROJECT: Role.STEP, Role.JOB: Role.PROJECT, Role.REVIEW: Role.JOB,
    Role.VALIDATE: Role.EXTRACT, Role.PROFILE: Role.EXTRACT, Role.PORTRAIT: Role.EXTRACT, Role.MATCH: Role.EXTRACT,
    Role.INTERPRET: Role.EXTRACT,
    Role.TRIAGE: Role.EXTRACT, Role.COMPACT: Role.EXTRACT, Role.PLAN: Role.EXTRACT,
    # un seul modèle déclaré suffit : les utilitaires retombent sur celui qui répond
    Role.EXTRACT: Role.REPLY, Role.CAPTION: Role.REPLY,
}
#: Les rôles facultatifs : sans repli (hors de ``FALLBACKS``), ils ne servent que si l'opératrice leur donne un modèle.
#: Sans modèle, ce qu'ils servent ne se fait pas, et aucun appel n'échoue : chacun est gardé par ``serving(rôle)`` —
#: la seconde passe (``runtime/second_pass.py`` : la parole part telle quelle, ADR 0140), « Corriger » (éteint dans
#: Mail et Teams, ``app/me/writing.py``, ADR 0307). La console les dit « coupés », par choix, et non « sans
#: fournisseur » en rouge.
OPTIONAL_ROLES = frozenset({Role.POLISH, Role.CORRECT})

#: Le rôle d'un essai de la console (« Rejouer avec… ») : le prompt gardé d'un épisode renvoyé à un fournisseur
#: nommé. Hors de ``Role`` : il ne se route pas (le fournisseur est choisi à l'appel), ne parle pas en son nom (pas
#: de persona exigée) et n'a pas de repli ; au registre des appels, ses coûts ne se mêlent pas à « répondre ».
TRIAL_ROLE = "trial"


class Tag(enum.StrEnum):
    #: Coupé en mode travail (un projet confié la veut professionnelle).
    AFFECTIVE = "affective"
    #: Ne concerne que la vie intérieure (coupé dans les voix compactes).
    INNER = "inner"
    #: Ne vaut que pour une conversation de chat : sa consigne de réponse (coupée en mode pro).
    CHAT = "chat"
