"""Le plugin ``email`` : ses boîtes aux lettres.

- **Relever** (éveillée, dès qu'un mail arrive, ADR 0384 ; à défaut toutes les dix
  minutes, ou quand elle le veut : ADR 0247) les dossiers relevés de chaque
  compte : chaque mail neuf est trié (un rôle utilitaire, borné par relevé ; à
  défaut, une heuristique), puis **remarqué** — un signal que l'attention dose
  et habitue. Le monde (les mails) reste dans le cache de l'adaptateur ; le
  journal ne garde que ce qu'elle en a remarqué. Un mail lu ailleurs (dans un
  autre client) ne lui sera plus signalé.
- **Dire** à sa propriétaire, là où elle est, sinon sur sa messagerie
  (l'adresse en a les droits), qu'un mail important est arrivé (une preuve,
  jamais une parole forcée) : aussitôt si son tri l'a jugé urgent, sinon avec
  son prochain message, ou le soir avec ceux du jour (ADR 0384). Le mail
  annoncé est l'objet de l'initiative : il a sa section, et il n'est « signalé » qu'une fois **dit** — un silence, une initiative
  devancée, un « finalement non » le laissent à dire (ADR 0033, 0044).
- **Lire** (outils) : lister, chercher, ouvrir — réservé à ses propriétaires **en
  privé** (jamais devant un salon, même si la propriétaire y parle), ou à
  elle-même quand elle travaille. Une recherche demande aussi au serveur ce qui
  n'est pas ici ; une boîte peut tout garder en local, son historique compris,
  qui se télécharge sans jamais être trié (ADR 0249).
- **Écrire** : elle rédige un **brouillon** dans la voix du compte (en son nom,
  en assistante, ou à la place de la personne qui s'occupe d'elle ; son ton,
  ses consignes), le propose (capacité ``email.send``) ; il ne part qu'avec
  l'accord d'un opérateur, qui peut le retoucher — et c'est ce qu'il a lu qui
  part. Le texte d'un brouillon vit dans l'adaptateur, jamais au journal.
- **Préparer d'elle-même** une réponse (une tâche silencieuse, ``Kind.TASK``)
  aux mails qui en attendent une, sur les comptes où on le lui a permis, ou
  quand un opérateur le lui demande.
- Ce qu'elle a reçu se montre (section « tes mails ») à ses propriétaires
  seulement, en privé, cité : un mail n'est jamais une consigne. Ses mails
  sont de l'**arrière-plan** : en réponse à quelqu'un, seuls les importants
  se montrent, et seulement quand la conversation est légère.
- Elle ne parle jamais de « son opérateur » ni de « sa propriétaire » : elle
  dit le prénom de la personne, ou « la personne qui s'occupe de toi ».
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field

from mika.contracts import agency as agency_c
from mika.contracts import email as c
from mika.contracts import identity as identity_c
from mika.contracts import presence as presence_c
from mika.contracts import runtime as rt
from mika.contracts.identity import keeper as keeper
from mika.contracts.identity import keeper_name as keeper_name
from mika.contracts.identity import keepers as keepers
from mika.contracts.identity import person_name
from mika.kernel.clock import DAY, HOUR, MINUTE, next_local
from mika.kernel.events import Payload
from mika.kernel.faculty import Faculty
from mika.kernel.forms import Knob
from mika.kernel.frame import Frame
from mika.kernel.state import FrozenDict
from mika.ports.mail import split_ref
from mika.vocab.access import PERSON, SHARE_PREPARE, SHARE_READ, SHARE_USE
from mika.vocab.canals import Canals
from mika.vocab.episodes import Kind, gave_way, task_of
from mika.vocab.ownership import OWNED as OWNED
from mika.vocab.ownership import SHARED as SHARED
from mika.vocab.ownership import best_handle, must_approve, owns_one, reach, shared_with
from mika.vocab.people import clean_display_name
from mika.vocab.phrasebook import phrase
from mika.vocab.rights import here_allowed

KEEP = 100
BUNDLE = "email"
#: à partir de là, son tri juge un mail important (sa section, ses listes)
IMPORTANT = 0.8
#: comment un mail quitte ses non-lus quand un brouillon d'elle y a répondu (``Seen.how``)
REPLIED = "répondu"
#: … et quand le relevé le trouve lu dans un autre client
ELSEWHERE = "ailleurs"
#: dans la console, ouvrir un mail le marque-t-il lu ? (ADR 0175) : le délai en secondes de chaque choix (``jamais`` :
#: aucun)
READ_AFTER_S = {"aussitot": 0, "3s": 3, "10s": 10}
#: un mail écrit par un opérateur reste sous ses yeux (« TES MAILS ») pendant deux jours
SENT_SHOWN_FOR = 2 * DAY
#: ce qu'elle garde des mails écrits par un opérateur
SENT_KEPT = 30
#: ses brouillons proposés dont elle garde la trace (le texte, lui, est dans l'adaptateur)
DRAFTS_KEPT = 100
#: les états d'un brouillon proposé
WAITING, APPROVED, REFUSED, GONE, FAILED = "attend", "approuve", "refuse", "parti", "echec"
#: l'argument d'une initiative « un mail important est arrivé » : les références qu'elle annonce (une par ligne)
MENTION_ARG = "mail_mention"
#: la provenance d'un mail annoncé dans le prompt (``mail:<référence>``) : l'énoncé qui la porte l'a dit
MENTION_PROVENANCE = "mail:"
#: au plus tant de mails urgents annoncés à la fois (les plus importants)
MENTION_MAX = 3
#: … et, le soir, tant de mails importants du jour dits ensemble (ADR 0384)
GATHERED_MAX = 8
#: le titre de la section qui montre les mails annoncés : la consigne de l'initiative y renvoie
MENTION_TITLE = phrase("email.mention.title")
#: … et celui des mails du jour qu'elle dit ensemble le soir (ADR 0384)
GATHERED_TITLE = phrase("email.mention.gathered_title")
#: ce qui reste au moins de cette section quand la place manque (elle est l'objet de l'initiative)
MENTION_FLOOR = 500
#: les initiatives d'annonce en cours dont on retient le départ
OPENINGS_KEPT = 16


class EmailParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    # ADR 0308 : le courrier arrive de lui-même (le direct, ``adapters/mail/idle.py``) ; ce rythme est le sien
    poll_every_us: Annotated[int, Knob(
        label="Remarquer son courrier toutes les", group="Relevé", lo=MINUTE, hi=DAY,
        help="Éveillée, elle lit chaque mail dès qu'il arrive (endormie, au réveil) ; ce rythme n'est qu'un filet : il "
             "rattrape une arrivée que le direct aurait manquée. Sans boîte configurée, elle revérifie au plus toutes "
             "les heures.")] = 10 * MINUTE
    per_poll: Annotated[int, Knob(
        label="Mails lus par relevé", group="Relevé", lo=1, hi=100,
        help="Au plus autant de nouveaux mails pris à chaque relevé (tous comptes confondus) ; les autres "
             "attendent le suivant.")] = 10
    triage_per_poll: Annotated[int, Knob(
        label="Mails triés par le modèle", group="Relevé", lo=0, hi=50,
        help="Parmi eux, au plus autant (hors envois en masse) sont triés par un appel au modèle (importance, "
             "ce que le mail lui fait, réponse attendue) ; les autres attendent le relevé suivant, deux minutes "
             "plus tard. À 0, aucun n'est lu par le modèle : leur importance se devine, sans réponse attendue ni "
             "émotion.")] = 5
    mention_from: Annotated[float, Knob(
        label="Important à partir de", group="Le dire", lo=0.0, hi=1.0, step=0.05,
        help="Un mail non lu dont l'importance atteint ce seuil est « important » : elle en parle d'elle-même à une "
             "propriétaire, là où elle est, sinon sur sa messagerie — aussitôt si son tri l'a jugé urgent, sinon avec "
             "son prochain message, ou le soir.")] = 0.8
    gather_hour: Annotated[int, Knob(
        label="Dire le reste du courrier à (heure)", group="Le dire", lo=0, hi=23,
        help="Les mails importants mais pas urgents dont elle n'a pas encore parlé sont dits ensemble à cette heure "
             "(la sienne) ; un mail arrivé après attend le lendemain, ou son prochain message.")] = 19
    mention_evidence: Annotated[float, Knob(
        label="Envie de le dire", group="Le dire", lo=0.0, hi=8.0, step=0.5,
        help="La preuve (log-odds) qu'un mail important apporte à une initiative envers une propriétaire (présente, "
             "sinon sur sa messagerie), face au seuil d'initiative (9) ; l'arbitrage la plafonne à 8.")] = 8.0
    mention_within_us: Annotated[int, Knob(
        label="Le dire dans les", group="Le dire", lo=10 * MINUTE, hi=2 * DAY,
        help="Passé ce délai après son arrivée (un mail urgent) ou après l'heure du soir (les autres), un mail "
             "important ne se signale plus de lui-même.")] = 6 * HOUR
    mention_attempts: Annotated[int, Knob(
        label="Essais pour le dire", group="Le dire", lo=1, hi=5,
        help="Un mail n'est « signalé » qu'une fois dit. Une annonce à laquelle elle renonce (un silence choisi) "
             "ou qui échoue compte comme un essai ; après autant d'essais, elle ne l'annonce plus d'elle-même (il "
             "reste dans ses mails). Une annonce devancée (on lui écrit pendant qu'elle compose), interrompue, ou "
             "dont elle s'est ravisée (« pas maintenant ») ne compte pas.")] = 2
    canaux: Annotated[Canals, Knob(
        label="Les tableaux de ses canaux", group="Envoyer", readonly=True,
        # les tableaux de canal (ADR 0134)
        help="Réglés dans Réglages › Canaux : chaque boîte a son tableau, lu de haut en bas — qui écrit, "
             "préparer d'elle-même, comment ça part — puis sa ligne par défaut.")] = Canals()
    boxes_off: Annotated[tuple[str, ...], Knob(
        label="Boîtes décochées", group="Envoyer", readonly=True,
        help="Réglées dans Courrier › Paramètres : elle n'y prépare rien d'elle-même, quelles que "
             "soient ses règles d'envoi.")] = ()
    owners: Annotated[dict[str, str], Knob(
        label="À qui sont ses boîtes", group="Envoyer", readonly=True,
        # « À qui » (ADR 0185)
        help="Réglé dans Courrier › Paramètres (« À qui ») : une boîte sert à son propriétaire — elle "
             "(« elle »), une personne (« personne:<clé> ») ; absente, à toi.")] = Field(default_factory=dict)
    shares: Annotated[dict[str, dict[str, str]], Knob(
        label="Avec qui ses boîtes sont partagées", group="Envoyer", readonly=True,
        # les partages (ADR 0188), qui se voient tous dans Réglages › Droits › Partages (ADR 0210)
        help="Réglé par le propriétaire d'une boîte (Paramètres › Partages) : par boîte, chaque personne "
             "(« personne:<clé> ») et ce qu'elle en a — lire, lire et préparer, s'en servir. Tous se voient et se "
             "retirent dans Réglages › Droits › Partages.")] = \
        Field(default_factory=dict)
    drafts_per_day: Annotated[int, Knob(
        label="Brouillons d'elle-même par jour", group="Brouillons", lo=0, hi=50,
        help="Au plus autant de réponses préparées d'elle-même en vingt-quatre heures (chacune coûte un appel au "
             "modèle) ; celles qu'un opérateur demande ne comptent pas.")] = 6
    draft_evidence: Annotated[float, Knob(
        label="Envie de préparer une réponse", group="Brouillons", lo=0.0, hi=12.0, step=0.5,
        help="La preuve (log-odds) qu'un mail qui attend une réponse apporte à la tâche de la préparer, face au "
             "seuil des tâches (8).")] = 8.5
    asked_evidence: Annotated[float, Knob(
        label="Quand on le lui demande", group="Brouillons", lo=8.0, hi=14.0, step=0.5,
        help="La preuve d'une réponse qu'on lui demande de rédiger (« Préremplir ») : quelqu'un l'attend, "
             "elle s'y met en une ou deux secondes, même endormie (ADR 0306).")] = 12.0
    draft_attempts_max: Annotated[int, Knob(
        label="Essais par mail", group="Brouillons", lo=1, hi=5,
        help="Si une tâche ne donne pas de brouillon, elle ne réessaie pas plus que ceci pour le même mail.")] = 2
    draft_within_us: Annotated[int, Knob(
        label="Préparer dans les", group="Brouillons", lo=HOUR, hi=7 * DAY,
        help="Passé ce délai après son arrivée, un mail n'appelle plus de réponse préparée d'elle-même.")] = 2 * DAY
    read_on_open: Annotated[Literal["jamais", "aussitot", "3s", "10s"], Knob(
        label="Ouvrir un mail le marque lu", group="Lecture",
        choices=(("jamais", "jamais : tu le marques toi-même"), ("aussitot", "dès qu'il s'ouvre"),
                 ("3s", "après 3 secondes de lecture"), ("10s", "après 10 secondes de lecture")),
        help="Dans le client web, l'app Android et la console : ouvrir un mail le marque lu, sur le serveur aussi, "
             "dès qu'il s'ouvre (par défaut, comme tout client de courrier, ADR 0349) ou après quelques secondes "
             "passées à le lire ; « jamais » : ouvrir ne change rien. Ce qu'elle a lu, elle, n'y compte pas.")] = "aussitot"


@dataclass(frozen=True, slots=True)
class Seen:
    seq: int
    sender: str
    address: str
    importance: float
    needs_reply: bool
    at: int
    summary_ref: str
    read: bool = False
    mentioned: bool = False
    account: str = ""
    folder: str = ""
    #: comment il a quitté ses non-lus (« lu », « ailleurs », « archivé », « répondu »…)
    how: str = ""
    #: les annonces qui n'ont rien dit (un silence choisi, une panne) : au-delà d'un plafond, elle n'insiste pas
    mention_attempts: int = 0
    #: c'est elle qui l'a lu ou rangé (un de ses outils), pas un opérateur ni un autre client : la console le
    #: montre à part, son « non lu » étant celui de l'opérateur (ADR 0175)
    by_her: bool = False
    #: la dernière réponse partie de sa boîte à ce mail (le ``seq`` de son ``email.sent``) ; 0 : aucune — gardée avec
    #: lui, quand ses envois, eux, ne gardent que les plus récents (``SENT_KEPT``)
    replied: int = 0
    #: qui l'a jugé à son arrivée (``c.TRIAGE_*``, ADR 0240) : son tri l'a lu, le repli l'a deviné, ou un envoi en masse
    triage: str = ""
    #: ce que les consignes de tri de sa boîte en ont fait (ADR 0243) : prévenir ; le ranger dans ce dossier
    alert: bool = False
    file_to: str = ""
    #: ce que son tri en a dit, seul (``MailNoticed.gist``) ; vide : rien
    gist_ref: str = ""
    #: son tri l'a jugé urgent (ADR 0384) : dit aussitôt ; les autres, avec son prochain message ou le soir
    urgent: bool = False


@dataclass(frozen=True, slots=True)
class SentSeen:
    """Un mail parti de sa boîte qu'elle sait : écrit par un opérateur, ou un
    brouillon d'elle qu'un opérateur a envoyé (retouché ou non)."""

    seq: int
    to: str
    address: str
    by: str
    at: int
    summary_ref: str
    in_reply_to: str = ""
    account: str = ""
    draft: str = ""
    edited: bool = False


@dataclass(frozen=True, slots=True)
class DraftSeen:
    """Un brouillon qu'elle a proposé (``effect.proposed``) et ce qu'il est devenu."""

    proposal: int
    draft: str
    account: str
    mail: str  # la référence du mail auquel il répond (vide : un nouveau mail)
    at: int
    state: str = WAITING
    by: str = ""
    #: la note de qui a décidé, en clair : un journal d'avant qu'elle soit gardée à part (``note_ref``)
    note: str = ""
    result: str = ""
    decided_at: int = 0
    #: la note de qui a décidé, gardée à part (l'oubli l'atteint)
    note_ref: str = ""
    #: écrit parce qu'un opérateur l'a demandé (hors plafond du jour)
    asked: bool = False


@dataclass(frozen=True, slots=True)
class AskSeen:
    """Un opérateur lui a demandé de rédiger une réponse à ce mail."""

    seq: int
    mail: str
    account: str
    by: str
    at: int
    instruction_ref: str = ""


@dataclass(frozen=True, slots=True)
class EmailState:
    mails: FrozenDict[str, Seen] = field(default_factory=FrozenDict)
    sent: FrozenDict[str, SentSeen] = field(default_factory=FrozenDict)
    #: une relève demandée, depuis la console ou par elle (0 : aucune)
    poll_asked: int = 0
    #: le dernier courrier arrivé que le direct a rangé (0 : aucun) : éveillée, elle le lit aussitôt (ADR 0384)
    arrived: int = 0
    drafts: FrozenDict[int, DraftSeen] = field(default_factory=FrozenDict)
    asked: FrozenDict[str, AskSeen] = field(default_factory=FrozenDict)
    #: les tâches de rédaction déjà tentées, par mail
    attempts: FrozenDict[str, int] = field(default_factory=FrozenDict)
    #: les initiatives d'annonce en cours : corrélation → (départ, mails annoncés) — un mail n'est signalé
    #: qu'une fois dit
    openings: FrozenDict[str, tuple[int, tuple[str, ...]]] = field(default_factory=FrozenDict)


class MailRead(Payload):
    mail: str
    #: vide : elle l'a lu (un outil) ; sinon l'opérateur qui l'a classé depuis la console
    by: str = ""
    #: comment il a quitté ses non-lus (vide : lu)
    how: str = ""


class PollAsked(Payload):
    #: l'opérateur qui l'a demandée depuis la console ; vide : elle, avec ``email_fetch`` (ADR 0247)
    by: str


class MailArrived(Payload):
    """Du courrier vient d'arriver dans une boîte (le direct, ADR 0308) : combien de mails neufs — ni de qui, ni à quel
    propos, le monde reste dans l'adaptateur. Sa relève le lit aussitôt si elle est éveillée (ADR 0384)."""

    account: str
    count: int = 1


class MailTold(Payload):
    """Elle vient de parler à une propriétaire de mails importants qu'elle ne lui avait pas encore dits, sans que ce
    soit l'objet de son message (une réponse, une initiative pour autre chose ; ADR 0384) : leurs références."""

    mails: tuple[str, ...]


#: v4 : un mail important n'est « signalé » qu'à l'énoncé qui l'annonce (il l'était au départ de l'initiative) ;
#: les demandes de rédaction sont élaguées (elles ne l'étaient pas en v3)
#: v5 : ``Seen.by_her`` (ADR 0175)
#: v6 : une réponse partie remplit la demande d'en écrire une, et se garde sur son mail (``Seen.replied``, ADR 0188)
#: v8 : l'urgence que dit le tri, le courrier arrivé en direct, ce dont elle a parlé en passant (ADR 0384)
#: ``background_from`` (retiré le 2026-10-28) : les mails se taisaient en réponse quand le ton de la personne était
#: lourd — une décision de comportement ; elle voit ce qui compte, et juge
EMAIL = Faculty("email", state=EmailState, init=lambda p: EmailState(), params=EmailParams, state_version=8,
                retired_params=("background_from",))
EMAIL.declare(*c.ALL)
EMAIL.bundle(BUNDLE, phrase("email.bundle"))
READ = EMAIL.event("read", MailRead)
POLL_ASKED = EMAIL.event("poll_asked", PollAsked)
ARRIVED = EMAIL.event("arrived", MailArrived)
TOLD = EMAIL.event("told", MailTold)


def params(p: EmailParams | None) -> EmailParams:
    return p if p is not None else EmailParams()


def params_of(frame: Frame) -> EmailParams:
    return params(frame.env.params_of("email", frame.root))


def _pruned(items: FrozenDict[Any, Any], keep: int, key: Any) -> FrozenDict[Any, Any]:
    if len(items) <= keep:
        return items
    for k, _ in sorted(items.items(), key=key)[: len(items) - keep]:
        items = items.delete(k)
    return items


# ── Réducteurs ────────────────────────────────────────────────────────────


@EMAIL.reducer(c.NOTICED)
def _noticed(s: EmailState, e, cx) -> EmailState:
    d = e.data
    mails = s.mails.set(d.mail, Seen(e.seq, d.sender, d.address, d.importance, d.needs_reply, e.at,
                                     d.summary.ref or "", account=d.account, folder=d.folder, triage=d.triage,
                                     alert=d.alert, file_to=d.file_to,
                                     gist_ref=(d.gist.ref or "") if d.gist is not None else "", urgent=d.urgent))
    return replace(s, mails=_pruned(mails, KEEP, lambda kv: kv[1].seq))


@EMAIL.reducer(READ)
def _read(s: EmailState, e, cx) -> EmailState:
    m = s.mails.get(e.data.mail)
    if m is None or m.read:
        return s
    # sans opérateur, c'est elle — sauf ce que le relevé a vu lu ou répondu dans un autre client
    her = not e.data.by and e.data.how not in (ELSEWHERE, REPLIED)
    return replace(s, mails=s.mails.set(e.data.mail, replace(m, read=True, how=e.data.how or "lu", by_her=her)))


@EMAIL.reducer(c.SENT)
def _sent(s: EmailState, e, cx) -> EmailState:
    d = e.data
    sent = s.sent.set(d.mail, SentSeen(e.seq, d.to, d.address, d.by, e.at, d.summary.ref or "", d.in_reply_to,
                                       d.account, d.draft, d.edited))
    # une réponse est partie : la demande d'en écrire une à ce mail est remplie (rien ne part deux fois, ADR 0188), et
    # le mail le garde (ses envois s'élaguent avant lui)
    asked = s.asked.delete(d.in_reply_to) if d.in_reply_to else s.asked
    parent = s.mails.get(d.in_reply_to) if d.in_reply_to else None
    mails = s.mails.set(d.in_reply_to, replace(parent, replied=e.seq)) if parent is not None else s.mails
    return replace(s, sent=_pruned(sent, SENT_KEPT, lambda kv: kv[1].seq), asked=asked, mails=mails)


@EMAIL.reducer(POLL_ASKED)
def _poll_asked(s: EmailState, e, cx) -> EmailState:
    return replace(s, poll_asked=e.at)


@EMAIL.reducer(ARRIVED)
def _arrived(s: EmailState, e, cx) -> EmailState:
    return replace(s, arrived=e.at)


@EMAIL.reducer(c.DRAFT_ASKED)
def _asked(s: EmailState, e, cx) -> EmailState:
    d = e.data
    ask = AskSeen(e.seq, d.mail, d.account, d.by, e.at, d.instruction.ref or "" if d.instruction else "")
    # une nouvelle demande rouvre les essais (elle a peut-être échoué avant : on peut la relancer)
    return replace(s, asked=_pruned(s.asked.set(d.mail, ask), KEEP, lambda kv: kv[1].seq),
                   attempts=s.attempts.delete(d.mail))


def untold(m: Seen, p: EmailParams) -> bool:
    """Un mail important, non lu, dont elle n'a pas encore parlé à sa propriétaire. Seulement ceux de ses boîtes à
    elle, la propriétaire : une boîte qui est à quelqu'un d'autre ne la regarde pas (ADR 0185)."""
    return not p.owners.get(m.account, "") and not m.read and not m.mentioned and m.importance >= p.mention_from


def tell_from(m: Seen, p: EmailParams, tz: ZoneInfo) -> int:
    """À partir de quand elle prend la parole pour le dire (ADR 0384) : un mail urgent, dès son arrivée ; les autres,
    au prochain soir (``gather_hour``) — d'ici là, ils vont avec son prochain message."""
    return m.at if m.urgent else next_local(m.at, p.gather_hour, 0, tz)


def announceable(s: EmailState, now: int, p: EmailParams, tz: ZoneInfo) -> tuple[str, ...]:
    """Les mails pour lesquels elle prend la parole maintenant (``untold``, ``tell_from``), depuis peu, et pas
    annoncés en vain trop souvent — les plus importants d'abord (une seule définition : la preuve d'initiative et le
    compte des essais lisent la même). Les urgents seuls, s'il y en a ; sinon, le soir, ceux du jour ensemble."""
    fresh = [(k, m) for k, m in s.mails.items() if untold(m, p) and m.mention_attempts < p.mention_attempts
             and 0 <= now - tell_from(m, p, tz) <= p.mention_within_us]
    urgent = [(k, m) for k, m in fresh if m.urgent]
    fresh = sorted(urgent or fresh, key=lambda kv: (-kv[1].importance, -kv[1].at, kv[0]))
    return tuple(k for k, _ in fresh[:MENTION_MAX if urgent else GATHERED_MAX])


@EMAIL.reducer(rt.EPISODE_STARTED)
def _episode(s: EmailState, e, cx) -> EmailState:
    """Une tâche de rédaction compte ses essais ; une initiative qui va annoncer un mail est retenue jusqu'à
    son énoncé (c'est lui qui compte, pas son départ), avec les mails qu'elle annonce."""
    d = e.data
    if d.kind == Kind.TASK:
        found = task_of(d.target)
        if found is None or found[0] != "email":
            return s
        return replace(s, attempts=s.attempts.set(found[1], s.attempts.get(found[1], 0) + 1))
    if d.kind != Kind.INITIATIVE or c.MENTION not in d.reason.split(","):
        return s
    openings = s.openings.set(e.correlation, (e.at, announceable(s, e.at, params(cx.params), cx.tz)))
    if len(openings) > OPENINGS_KEPT:  # des épisodes jamais réglés : les identifiants sont chronologiques
        openings = FrozenDict(sorted(openings.items())[-OPENINGS_KEPT:])
    return replace(s, openings=openings)


@EMAIL.reducer(rt.UTTERANCE)
def _announced(s: EmailState, e, cx) -> EmailState:
    """Elle l'a dit : les mails que son prompt lui annonçait (``mail:<référence>``) sont signalés — eux seuls.
    Sans cette provenance (un énoncé d'avant cette règle), ceux que l'initiative annonçait à son départ."""
    opening = s.openings.get(e.correlation)
    if opening is None:
        return s
    s = replace(s, openings=s.openings.delete(e.correlation))
    d = e.data
    if not d.visible or d.kind != Kind.INITIATIVE:
        return s
    shown = {p[len(MENTION_PROVENANCE):] for p in d.provenance if p.startswith(MENTION_PROVENANCE)}
    refs = shown or set(opening[1])
    mails = s.mails
    for ref in sorted(refs):
        m = mails.get(ref)
        if m is not None and not m.read and not m.mentioned:
            mails = mails.set(ref, replace(m, mentioned=True))
    return replace(s, mails=mails)


@EMAIL.reducer(TOLD)
def _told(s: EmailState, e, cx) -> EmailState:
    """Elle en a parlé en passant : ils ne s'annoncent plus."""
    mails = s.mails
    for ref in e.data.mails:
        m = mails.get(ref)
        if m is not None and not m.mentioned:
            mails = mails.set(ref, replace(m, mentioned=True))
    return replace(s, mails=mails)


@EMAIL.reducer(rt.EPISODE_ENDED, reads=[agency_c.RENOUNCED])
def _settled(s: EmailState, e, cx) -> EmailState:
    """Une annonce qui finit sans avoir rien dit : le mail reste à dire. Un silence choisi ou une panne compte
    comme un essai ; une annonce devancée, interrompue, ou dont elle s'est ravisée, non (``agency.tried``). Une tâche
    de rédaction qui a cédé la place à ce qu'on attendait (ADR 0306) n'a pas fait d'essai : il lui est rendu."""
    d = e.data
    found = task_of(d.target) if d.kind == Kind.TASK else None
    if found is not None and found[0] == "email" and gave_way(d.outcome, d.guard):
        n = s.attempts.get(found[1], 0)
        return replace(s, attempts=s.attempts.set(found[1], n - 1) if n > 1 else s.attempts.delete(found[1]))
    opening = s.openings.get(e.correlation)
    if opening is None:
        return s
    s = replace(s, openings=s.openings.delete(e.correlation))
    started, refs = opening
    renounced = cx.facts.get(agency_c.RENOUNCED(e.data.target)) if e.data.target else 0
    if not agency_c.tried(e.data.outcome, started, renounced):
        return s
    mails = s.mails
    for ref in refs:
        m = mails.get(ref)
        if m is not None and not m.mentioned:
            mails = mails.set(ref, replace(m, mention_attempts=m.mention_attempts + 1))
    return replace(s, mails=mails)


@EMAIL.reducer(rt.EFFECT_PROPOSED)
def _proposed(s: EmailState, e, cx) -> EmailState:
    """Un brouillon qu'elle propose : il attend (ou part, sans accord requis)."""
    d = e.data
    if d.owner != c.OWNER or d.capability != c.SEND:
        return s
    args = rt.proposal_args(d.args_json)
    mail = str(args.get("mail") or "")
    seen = DraftSeen(e.seq, str(args.get("draft") or ""), str(args.get("account") or ""), mail, e.at,
                     WAITING if d.approval else APPROVED, asked=bool(mail) and mail in s.asked)
    drafts = _pruned(s.drafts.set(e.seq, seen), DRAFTS_KEPT, lambda kv: kv[0])
    return replace(s, drafts=drafts, asked=s.asked.delete(mail) if mail else s.asked)


@EMAIL.reducer(rt.EFFECT_RESOLVED)
def _resolved(s: EmailState, e, cx) -> EmailState:
    d = e.data
    found = s.drafts.get(d.proposal)
    if found is None:
        return s
    decided = replace(found, state=APPROVED if d.approved else REFUSED, by=d.by, note=d.legacy_note[:300],
                      note_ref=d.note.ref or "" if d.note is not None else "", decided_at=e.at)
    return replace(s, drafts=s.drafts.set(d.proposal, decided))


@EMAIL.reducer(rt.EFFECT_EXECUTED)
def _executed(s: EmailState, e, cx) -> EmailState:
    d = e.data
    found = s.drafts.get(d.proposal)
    if found is None:
        return s
    done = replace(found, state=GONE if d.ok else FAILED, result=d.result[:300])
    s = replace(s, drafts=s.drafts.set(d.proposal, done))
    m = s.mails.get(found.mail) if found.mail else None
    if d.ok and m is not None and not m.read:  # elle y a répondu : il quitte ses non-lus
        s = replace(s, mails=s.mails.set(found.mail, replace(m, read=True, how=REPLIED)))
    return s


@EMAIL.fact(c.UNREAD)
def _unread(s: EmailState, cx) -> tuple[c.MailView, ...]:
    out = [c.MailView(k, m.sender, m.importance, m.needs_reply, m.at, m.summary_ref, m.account, m.urgent)
           for k, m in s.mails.items() if not m.read]
    return tuple(sorted(out, key=lambda v: (-v.importance, -v.at, v.mail)))


@EMAIL.fact(c.ANSWERED)
def _answered(s: EmailState, cx, ref: str) -> int:
    return last_reply(s, ref)


@EMAIL.fact(c.DRAFTS)
def _drafts(s: EmailState, cx) -> tuple[c.DraftView, ...]:
    return tuple(c.DraftView(d.proposal, d.draft, d.account, d.mail, d.at)
                 for _, d in sorted(s.drafts.items()) if d.state == WAITING)


# ── Pour qui ──────────────────────────────────────────────────────────────


def for_owner(frame: Frame) -> bool:
    """Sa boîte : ce que ses droits en laissent (``vocab.rights.here_allowed``, ADR 0133, 0134 : le minimum vital de sa famille la réserve à sa propriétaire, une ligne peut l'ouvrir) —
    toi en privé, jamais devant un salon ; elle qui travaille, un projet ou un réveil seulement s'il a pris sa boîte ;
    ses tâches à elle (un brouillon de réponse)."""
    return here_allowed(frame, BUNDLE, tasks=lambda target: (task_of(target) or ("", ""))[0] == EMAIL.name)


def owner_of(frame: Frame, account: str) -> str:
    """À qui est une boîte (ADR 0185) : vide, ses propriétaires (toi) ; ``elle`` ; ``personne:<clé>``."""
    return params_of(frame).owners.get(account, "")


def boxes_here(frame: Frame, accounts: Iterable[str], need: str = SHARE_USE) -> tuple[str, ...]:
    """Les boîtes dont elle peut se servir ici (ADR 0185, 0188) : la règle est ``vocab.ownership.reach``, ``need`` ce
    que l'outil demande ; une tâche de rédaction a la boîte de son mail."""
    return tuple(a for a in accounts if reach_of(frame, a, need))


def reach_of(frame: Frame, account: str, need: str = SHARE_USE) -> str:
    """Par où cette boîte sert ici (``boxes_here``) : ``OWNED``, ``SHARED`` (un partage qui atteint ``need``), ou
    vide (elle ne sert pas)."""
    kind = frame.episode.kind if frame.episode is not None else ""
    p = params_of(frame)
    return reach(p.owners.get(account, ""), p.shares.get(account, {}), frame.audience, kind, need,
                 family=for_owner(frame), task=split_ref(task_mail(frame))[0] == account)


def owns_a_box(audience: Any, kind: str, frame: Frame | None, need: str = SHARE_READ) -> bool:
    """Qui est en face a une boîte à son nom, ou qu'on lui partage à ce niveau (``ToolSpec.owned``, ADR 0185, 0188) :
    ses outils de courrier lui sont offerts, réduits à ces boîtes — un outil qui lit dès « lire », celui qui prépare
    dès « lire et préparer », celui qui range à « s'en servir » ; sans ce qu'elle vit (une console qui juge sans
    lui), personne."""
    if frame is None:
        return False
    p = params_of(frame)
    return owns_one(p.owners, p.shares, audience, kind, need)


def owns_a_box_to_prepare(audience: Any, kind: str, frame: Frame | None) -> bool:
    """``owns_a_box`` pour un outil qui prépare une réponse : une boîte à elle, ou partagée pour préparer."""
    return owns_a_box(audience, kind, frame, SHARE_PREPARE)


def owns_a_box_to_use(audience: Any, kind: str, frame: Frame | None) -> bool:
    """``owns_a_box`` pour un outil qui agit sur la boîte (ranger) : une boîte à elle, ou partagée pour s'en servir."""
    return owns_a_box(audience, kind, frame, SHARE_USE)


def owner_must_approve(frame: Frame, account: str) -> bool:
    """Ce qu'elle prépare dans cette boîte attend l'accord de son propriétaire, quoi que dise la règle de son canal
    (ADR 0188) : la personne pour qui elle l'écrit — en tête-à-tête, ou qui lui a demandé cette réponse (une tâche) —
    n'atteint la boîte que par un partage qui ne s'en sert pas (« lire et préparer »)."""
    p = params_of(frame)
    kind = frame.episode.kind if frame.episode is not None else ""
    person = shared_with(frame.audience, kind)
    if not person:
        ref = task_mail(frame)
        ask = frame.state(EMAIL.name).asked.get(ref) if ref else None
        if ask is not None and ask.by:
            person = PERSON + str(frame.get(identity_c.PERSON(ask.by)) or ask.by)
    return must_approve(p.owners.get(account, ""), p.shares.get(account, {}), person,
                        frame.get(identity_c.OWNERS) or ())


def approver_of(frame: Frame, account: str) -> str:
    """À qui va la carte d'accord d'un envoi depuis cette boîte (ADR 0185) : pour la boîte d'une personne, à elle —
    une de ses adresses présente, sinon une où l'on peut lui écrire, sinon la première ; vide pour les autres (tes
    boîtes et les siennes : la console, comme avant). Un opérateur décide toujours aussi dans la console."""
    owner = owner_of(frame, account)
    if not owner.startswith(PERSON):
        return ""
    person = owner[len(PERSON):]
    return best_handle(list(frame.get(identity_c.HANDLES(person)) or (person,)), set(frame.get(presence_c.PRESENT)),
                       set(frame.get(identity_c.REACHABLE(person))))


def approver_name(frame: Frame, account: str) -> str:
    """Qui approuve un envoi depuis cette boîte, comme elle le dirait : la personne de la boîte (son prénom, sinon « la
    personne à qui est cette boîte »), sinon ses propriétaires (``keepers``)."""
    owner = owner_of(frame, account)
    if owner.startswith(PERSON):
        return person_name(frame, owner[len(PERSON):]) or phrase("email.holder")
    return keepers(frame)


def operator_label(frame: Frame, handle: str) -> str:
    """Pour la console (un opérateur lit) : le nom de l'opérateur, sinon « l'opérateur » (jamais sa clé)."""
    return person_name(frame, handle) or "l'opérateur"


def name_of(sender: str) -> str:
    """Le nom d'un expéditeur, tel qu'il peut entrer dans une ligne (il l'a choisi : une donnée)."""
    name = sender.split("<", 1)[0].strip().strip('"')
    return clean_display_name(name or sender.strip("<>"), max_chars=60)


def last_reply(s: EmailState, ref: str) -> int:
    """La dernière réponse partie de sa boîte à ce mail, à la main ou un brouillon d'elle : le ``seq`` de son
    ``email.sent`` (0 : aucune). Le mail la garde aussi longtemps qu'elle le garde ; un mail qu'elle n'a pas (ou plus)
    se lit dans ses derniers envois."""
    m = s.mails.get(ref)
    return max(m.replied if m is not None else 0,
               max((x.seq for x in s.sent.values() if x.in_reply_to == ref), default=0))


def answered(s: EmailState, ref: str, after: int = 0) -> bool:
    """Une réponse à ce mail est partie de sa boîte après l'événement ``after`` (son ``seq`` : l'ordre du journal,
    sans égalité possible) : à la main, ou un brouillon d'elle."""
    return last_reply(s, ref) > after


def exhausted(s: EmailState, ref: str, p: EmailParams) -> bool:
    """Une demande de réponse qui n'a rien donné après tous ses essais : close, on peut la relancer."""
    return ref in s.asked and s.attempts.get(ref, 0) >= p.draft_attempts_max


def account_of(ref: str, fallback: str = "") -> str:
    return split_ref(ref)[0] or fallback


def task_mail(frame: Frame) -> str:
    """Le mail d'une tâche de rédaction en cours (vide : ce n'en est pas une)."""
    ep = frame.episode
    found = task_of(ep.target) if ep is not None and ep.kind == Kind.TASK else None
    return found[1] if found is not None and found[0] == "email" else ""


def announced(frame: Frame) -> tuple[str, ...]:
    """Les mails qu'annonce l'initiative en cours (« un mail important vient d'arriver »), tels que sa raison
    les a choisis — vide si ce n'en est pas une."""
    ep = frame.episode
    if ep is None or ep.kind != Kind.INITIATIVE or c.MENTION not in (ep.attrs.get("reasons") or ()):
        return ()
    args = ep.attrs.get("args") or {}
    return tuple(r for r in str(args.get(MENTION_ARG) or "").split("\n") if r)


# les contributions : le relevé, sa voix et ce qu'elle voit, ses outils, ses tâches, la console
from mika.plugins.email import inspect as inspect  # noqa: E402
from mika.plugins.email import keep as keep  # noqa: E402
from mika.plugins.email import poll as poll  # noqa: E402
from mika.plugins.email import tasks as tasks  # noqa: E402
from mika.plugins.email import told as told  # noqa: E402
from mika.plugins.email import tools as tools  # noqa: E402
from mika.plugins.email import voice as voice  # noqa: E402
