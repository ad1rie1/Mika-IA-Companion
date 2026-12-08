"""Contrat du plugin ``teams`` (ADR 0069, 0186) : ce qu'elle remarque des conversations Teams de chaque compte (le
tien, le sien, celui d'une personne), et ce qu'elle y écrit à la place de la personne du compte. Chaque événement dit
son compte (``account`` : ``principal`` pour ce qui précède l'ADR 0186).

Un message remarqué est un **signal** (``attention.Signal``) : l'attention le dose et l'habitue comme tout ce qui
vient d'ailleurs. Son texte est cité, jamais obéi. Un message se désigne par sa **référence** (``t…``, attribuée
par l'adaptateur) ; une personne qu'on ne connaît que par Teams, par son sujet ``teams:<identifiant>``, que
l'oubli atteint.

Écrire est un effet externe (capacité ``teams.send``) : elle rédige un **brouillon** (gardé par l'adaptateur,
jamais au journal) et le propose ; selon le mode, il est posé dans Teams pour que la personne l'envoie, il part
après son accord, ou il part seul. Parti, elle le sait (``teams.sent``), retouché ou non.
"""

from __future__ import annotations

from mika.contracts.attention import Signal, WroteElsewhere
from mika.kernel.events import Content, Payload, event_type
from mika.ports.sql import HANDLE_MAX, fit
from mika.ports.teams import DEFAULT_ACCOUNT, person_key

OWNER = "teams"
MESSAGE = "teams_message"
#: raison de preuve : préparer une réponse à un message Teams (une tâche silencieuse)
DRAFT = "teams_draft"
SEND = "teams.send"
#: la sorte du signal d'un brouillon parti
SENT_KIND = "teams_sent"
#: le préfixe des sujets (au sens de l'oubli) d'une personne connue par Teams
HANDLE_PREFIX = "teams:"


def person_handle(author_id: str) -> str:
    """``teams:8:orgid:…`` : le sujet (au sens de l'oubli) de quelqu'un qu'on ne connaît que par Teams — sous la forme
    comparable de son identifiant (``person_key``, ADR 0304) : le même que l'annuaire et le cache de Teams."""
    return fit(f"{HANDLE_PREFIX}{person_key(author_id)}", HANDLE_MAX) if author_id.strip() else ""


class TeamsNoticed(Signal):
    message: str  # la référence (attribuée par l'adaptateur)
    conversation: str
    author: str
    author_id: str
    #: quand il a été écrit (µs, l'horloge de Teams)
    sent_at: int = 0
    #: dm | group | channel | meeting | other
    where: str = "other"
    importance: float = 0.5
    #: une question à laquelle elle peut aider à répondre (elle peut préparer une réponse)
    needs_reply: bool = False
    mentions_me: bool = False
    #: ce que sa règle d'envoi dit de sa conversation au tri (ADR 0132), pour ce qui ne connaît pas son nom (ses
    #: tâches, sa voix) : préparer d'elle-même une réponse ; comment elle partirait (``brouillon``, ``accord``,
    #: ``seule``). Ce qui part relit la règle d'aujourd'hui.
    prepare: bool = True
    send: str = ""
    #: le compte qui l'a reçu
    account: str = DEFAULT_ACCOUNT


class TeamsSent(Signal):
    """Un brouillon d'elle est parti de Teams : envoyé par la personne (``edited`` : retouché avant), ou par
    l'extension (validation, autonome). Le texte reste dans le cache de l'adaptateur."""

    draft: str
    conversation: str
    #: le message auquel il répondait (vide : un message dans la conversation)
    reply_to: str = ""
    edited: bool = False
    account: str = DEFAULT_ACCOUNT


class DraftAsked(Payload):
    """Un opérateur lui demande de préparer une réponse à un message Teams (ce qu'il veut dire, s'il le précise) :
    une tâche qu'elle fera, silencieusement."""

    message: str
    conversation: str = ""
    by: str = ""
    instruction: Content | None = None
    about: tuple[str, ...] = ()
    account: str = DEFAULT_ACCOUNT


class TeamsWrote(WroteElsewhere):
    """La personne d'un compte Teams y a écrit aux autres, elle-même (ADR 0365) : ni ses brouillons à elle, ni ce
    qu'on a écrit à sa place depuis le web ou la console, ni l'historique, ni ce qu'elle écrit à Mika. Qui, et l'heure
    de son dernier message du lot : ni quoi, ni à qui, ni où."""


NOTICED = event_type("teams.noticed", OWNER, TeamsNoticed, public=True, content=("summary",), subjects=("about",))
SENT = event_type("teams.sent", OWNER, TeamsSent, public=True, content=("summary",), subjects=("about",))
DRAFT_ASKED = event_type("teams.draft_asked", OWNER, DraftAsked, public=True, content=("instruction",),
                         subjects=("about",))
WROTE = event_type("teams.wrote_elsewhere", OWNER, TeamsWrote, public=True, subjects=("person",))
ALL = (NOTICED, SENT, DRAFT_ASKED, WROTE)
