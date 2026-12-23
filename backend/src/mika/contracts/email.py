"""Contrat du plugin ``email`` : ce qu'elle remarque de ses boîtes aux lettres.

Un mail remarqué est un **signal** (``attention.Signal``) : l'attention le
dose et l'habitue comme tout ce qui vient d'ailleurs. Son texte est cité,
jamais obéi. Un mail se désigne par sa **référence** ``compte:Message-ID``
(``ports.mail.mail_ref`` ; les journaux d'avant les comptes n'ont que le
Message-ID).

Écrire est un effet externe (capacité ``email.send``) : elle rédige un
**brouillon** (gardé par l'adaptateur, jamais au journal), le propose, et il
ne part qu'avec l'accord d'un opérateur — qui peut le retoucher avant. Un
opérateur peut aussi écrire lui-même depuis sa boîte, et elle le sait
(``email.sent``), ou lui demander de rédiger une réponse (``email.draft_asked``).
"""

from __future__ import annotations

from dataclasses import dataclass

from mika.contracts.attention import Signal, WroteElsewhere
from mika.kernel.events import Content, Payload, event_type
from mika.kernel.facts import FactFamily, FactKey
from mika.ports.sql import HANDLE_MAX, fit

OWNER = "email"
MAIL = "mail"
#: raison de preuve : dire à sa propriétaire qu'un mail important est arrivé
MENTION = "mail_mention"
#: raison de preuve : préparer un brouillon de réponse (une tâche silencieuse)
DRAFT = "mail_draft"
SEND = "email.send"
#: l'adresse (au sens d'identity) d'un courriel : ce qui concerne quelqu'un qu'on ne connaît que par son courriel
HANDLE_PREFIX = "mail:"
#: qui a jugé un mail remarqué (``MailNoticed.triage``, ADR 0240) : son tri l'a lu (le modèle) ; le repli, le modèle
#: n'ayant pas répondu (panne, quota, réponse illisible) ; un envoi en masse, jamais montré au modèle
TRIAGE_MODEL = "model"
TRIAGE_FALLBACK = "fallback"
TRIAGE_BULK = "bulk"


def address_handle(address: str) -> str:
    """``mail:alice@exemple.fr`` : le sujet (au sens de l'oubli) d'un correspondant."""
    return fit(f"{HANDLE_PREFIX}{address.strip().lower()}", HANDLE_MAX) if address.strip() else ""


class MailNoticed(Signal):
    mail: str  # la référence (``compte:Message-ID`` ; le Message-ID seul dans les anciens journaux)
    sender: str
    address: str
    importance: float
    needs_reply: bool = False
    account: str = ""
    folder: str = ""
    #: qui l'a jugé : ``TRIAGE_MODEL``, ``TRIAGE_FALLBACK`` ou ``TRIAGE_BULK`` (ADR 0240) ; vide dans les journaux d'avant
    triage: str = ""
    #: ce que les consignes de tri de sa boîte en font (ADR 0243) : prévenir sa propriétaire ; le ranger dans ce
    #: dossier (son nom sur le serveur ; le geste suit l'événement)
    alert: bool = False
    file_to: str = ""
    #: son tri, en le lisant à l'arrivée, l'a jugé urgent (ADR 0384) : elle le dit aussitôt ; un mail important qui ne
    #: l'est pas attend son prochain message, ou le soir. Seul le modèle le dit : le repli ne le devine jamais
    urgent: bool = False
    #: ce que son tri en a dit, seul (``summary`` le porte derrière l'expéditeur et l'objet) : la ligne d'une liste le
    #: montre ; aucun sans tri, ni dans les journaux d'avant
    gist: Content | None = None


class MailSent(Signal):
    """Un mail est parti de sa boîte, écrit par un opérateur depuis la console
    (``by``), ou un brouillon d'elle qu'un opérateur a retouché puis envoyé
    (``draft``, ``edited``) : elle le sait — son attention le remarque, sa boîte
    le montre, une réponse ne la surprendra pas. Le texte du mail reste dans le
    cache de l'adaptateur (« Envoyés »)."""

    mail: str  # Message-ID du mail parti
    to: str
    address: str
    by: str  # l'adresse de l'opérateur
    in_reply_to: str = ""
    account: str = ""
    #: le brouillon d'où il vient (vide : écrit directement par l'opérateur)
    draft: str = ""
    #: elle l'avait écrit, l'opérateur l'a retouché avant de l'envoyer
    edited: bool = False
    #: les destinataires que le serveur d'envoi a refusés : le mail n'est pas arrivé chez eux (ADR 0339)
    refused: tuple[str, ...] = ()


class DraftAsked(Payload):
    """Un opérateur lui demande de rédiger une réponse à un mail (ce qu'il veut
    dire, s'il le précise) : une tâche qu'elle fera, silencieusement."""

    mail: str  # la référence du mail
    account: str = ""
    by: str = ""
    instruction: Content | None = None
    #: les personnes que la consigne peut citer (l'opérateur) : l'oubli l'atteint
    about: tuple[str, ...] = ()


class MailWrote(WroteElsewhere):
    """Une personne a écrit un mail aux autres depuis le client de Mika (le web, la console ; ADR 0365) : qui, et
    quand — ni quoi, ni à qui. Ni un brouillon d'elle, ni ce qui part d'un autre client (« Envoyés » n'est pas
    relevé), ni un mail qui va aussi à l'une de ses boîtes à elle."""


NOTICED = event_type("email.noticed", OWNER, MailNoticed, public=True, content=("summary", "gist"),
                     subjects=("about",))
SENT = event_type("email.sent", OWNER, MailSent, public=True, content=("summary",), subjects=("about",))
DRAFT_ASKED = event_type("email.draft_asked", OWNER, DraftAsked, public=True, content=("instruction",),
                         subjects=("about",))
WROTE = event_type("email.wrote_elsewhere", OWNER, MailWrote, public=True, subjects=("person",))
ALL = (NOTICED, SENT, DRAFT_ASKED, WROTE)
#: la sorte du signal d'un mail écrit par un opérateur
SENT_KIND = "sent_by_operator"


@dataclass(frozen=True, slots=True)
class MailView:
    mail: str
    sender: str
    importance: float
    needs_reply: bool
    at: int
    summary_ref: str
    account: str = ""
    #: son tri l'a jugé urgent (ADR 0384)
    urgent: bool = False


@dataclass(frozen=True, slots=True)
class DraftView:
    """Un brouillon d'elle qui attend l'accord d'un opérateur."""

    proposal: int
    draft: str
    account: str
    mail: str  # la référence du mail auquel il répond (vide : un nouveau mail)
    at: int


#: Les mails remarqués et pas encore lus, le plus important d'abord.
UNREAD = FactKey("email.unread", type=tuple)
#: Ses brouillons en attente d'accord, le plus ancien d'abord.
DRAFTS = FactKey("email.drafts", type=tuple)
#: La dernière réponse partie de sa boîte à un mail (le ``seq`` de son ``email.sent``) ; 0 : aucune. Une rédaction au
#: travail la relit au moment même de proposer : rien ne part deux fois (ADR 0188).
ANSWERED = FactFamily("email.answered", arg=str, type=int, doc="la dernière réponse partie à un mail (son seq)")
