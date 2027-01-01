"""Contrat de ``goals`` : ce qu'elle a entrepris.

Un **but** a une sorte, une **autorité** et, souvent, une personne :

- un **rappel** (``reminder``) : quelqu'un lui a demandé de lui rappeler
  quelque chose à une heure dite. Autorité de la personne ; il se dit à
  l'heure — l'ordinaire attend son réveil, l'urgent la réveille.
- une **exploration** (``exploration``) : c'est elle, parce qu'une pensée
  insiste ou qu'une curiosité la tient. Une envie qui s'use (demi-vie).
- un **projet** (``project``) : un travail confié par son propriétaire, avec
  un atelier (un dossier à lui, des programmes qu'on y lance). Le cadre
  confié ne se modifie pas par elle.

Elle avance par **pas** (épisodes ``STEP``, silencieux) ; chaque pas se
conclut par un verdict (``report_step``) : continuer, fini, bloquée,
attendre. « Fini » n'est cru qu'avec une **preuve** — un outil qui a
réellement produit quelque chose pendant ce but. Un but se clôt abouti,
bloqué, abandonné (l'envie s'est usée), en échec (un rappel qui n'a pas pu
être dit) ou annulé.

Un opérateur peut **suspendre** un but vivant (``paused``) : il ne fait plus
de pas, son rappel ne se dit pas, son envie ne s'use pas, jusqu'à ce qu'il
le reprenne. Il peut aussi en changer le cadre (un projet confié), le rouvrir,
le faire avancer tout de suite, lui donner une **priorité** et tenir avec elle
son **plan de travail** (des tâches : à faire, en cours, faites, bloquées).
"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import Field

from mika.kernel.events import Content, Payload, event_type
from mika.kernel.facts import FactFamily, FactKey
from mika.vocab.lineage import Lineage

OWNER = "goals"

# sortes et autorités
REMINDER, EXPLORATION, PROJECT = "reminder", "exploration", "project"
# d'où vient une exploration
FROM_EXCHANGE, FROM_REVISION, FROM_SIGNAL, FROM_INTEREST = "exchange", "revision", "signal", "interest"
#: un sujet de conversation qui l'a intéressée (ce dont une amie lui a parlé, ce qu'on lui a fait découvrir) :
#: une rêverie ancrée dans ce qu'on lui a dit, avant ses centres d'intérêt de toujours (ADR 0053)
FROM_TALK = "talk"
#: un moment du monde qui lui tient à cœur, passé sans qu'elle sache comment il a tourné : aller vérifier (ADR 0086)
FROM_CHECK = "check"
#: une promesse de travail faite à qui s'occupe d'elle (« je vais me monter un outil pour ça ») que rien n'a encore
#: mise en route : la tenir, avec de quoi se fabriquer ce qu'il faut (ADR 0104)
FROM_PROMISE = "promise"
#: une de ses apps, qui ne vit dans aucun projet, est tombée en panne : la réparer (ADR 0104 — un projet répare
#: lui-même les apps qui vivent chez lui)
FROM_REPAIR = "repair"
#: ce qui fait une rêverie quand elle n'a nulle part où chercher du neuf : un centre d'intérêt, un sujet de
#: conversation
MUSING_ORIGINS = frozenset({FROM_INTEREST, FROM_TALK})
KINDS = (REMINDER, EXPLORATION, PROJECT)
USER, SELF = "user", "self"

# verdicts d'un pas
CONTINUE, DONE, BLOCKED, WAIT = "continue", "done", "blocked", "wait"
VERDICTS = (CONTINUE, DONE, BLOCKED, WAIT)

# statuts : vivants, puis clos
ACTIVE, WAITING, PAUSED = "active", "waiting", "paused"
LIVE_STATUSES = (ACTIVE, WAITING, PAUSED)
ACHIEVED, STUCK, ABANDONED, FAILED, CANCELLED = "done", "blocked", "abandoned", "failed", "cancelled"
#: la raison d'une rêverie écrite (une curiosité sans endroit où chercher du neuf : elle a laissé son esprit
#: vagabonder, et l'a écrit) : close « abouti », mais **rien n'est arrivé** — ni une nouvelle à raconter, ni une
#: matière d'initiative, ni un exploit qui relève l'estime ; son journal la dit une fois, comme une rêverie
MUSED = "rêverie"
#: la raison d'une rêverie qui ne donne rien : elle se dissipe (abandonnée, sans rien ressentir ni rien retenir
#: dans son journal) — rêvasser ne se rate pas, ça ne « bloque » jamais
DISSIPATED = "rêverie dissipée"
#: les raisons de clôture d'une rêverie, quelle qu'en soit l'issue : ce qui les lit n'a pas à recopier une chaîne
MUSINGS = frozenset({MUSED, DISSIPATED})
#: la raison d'une réflexion (repenser à ce qu'on lui a confié, à ce qu'elle croyait) qui n'a rien donné en sa
#: séance : elle en reste là — comme une rêverie qui se dissipe, ce n'est ni un échec ni un renoncement (ni « je
#: bloque », ni frustration, ni mélancolie) ; la pensée d'où elle venait, elle, reste (ADR 0053)
LET_GO = "réflexion sans suite"
#: les fins qui ne se ressentent pas et ne se racontent pas : une rêverie dissipée, une réflexion sans suite
QUIET_ENDS = frozenset({DISSIPATED, LET_GO})
#: d'où vient une réflexion : repenser à ce qu'on lui a confié, à ce qu'elle croyait (une pensée qui pesait)
REFLECTIONS = frozenset({FROM_EXCHANGE, FROM_REVISION})


def reflective(origin: str, source: str) -> bool:
    """Une réflexion — repenser à ce qu'une amie lui a confié, à ce qu'elle croyait — et non une chose à accomplir :
    la mener au bout apaise, ce n'est pas un exploit (ni fierté, ni estime, ni « elle mène ses buts au bout ») ;
    ADR 0096. Un journal d'avant n'a pas l'origine : née d'une pensée."""
    return origin in REFLECTIONS or (not origin and source.startswith("thought:"))


#: ce qu'elle fouille par curiosité, sans que personne l'attende : ce qu'elle a remarqué (un mail, un titre), un
#: centre d'intérêt, un sujet de conversation, un moment du monde dont elle veut savoir la suite
CURIOSITIES = frozenset({FROM_SIGNAL, FROM_INTEREST, FROM_TALK, FROM_CHECK})
#: sous cette note (``GoalClosed.notable``, donnée par sa dernière séance : « 0 ordinaire, 1 à raconter »), ce
#: qu'elle tire d'une curiosité est ordinaire à ses propres yeux
ORDINARY_BELOW = 0.5


def curious(kind: str, authority: str, origin: str) -> bool:
    """Une exploration à elle, née de sa curiosité : personne ne l'attend."""
    return kind == EXPLORATION and authority == SELF and origin in CURIOSITIES


def routine(kind: str, authority: str, origin: str, notable: float) -> bool:
    """Une curiosité ordinaire : une exploration à elle, née de sa curiosité, dont elle juge elle-même le résultat
    ordinaire (ADR 0366). La mener au bout n'est pas un exploit : ni fierté, ni estime, ni « elle mène ses buts au
    bout » — sa veille de tous les jours la rendait fière et sûre d'elle en permanence. Ce que quelqu'un attendait
    d'elle (une demande, une promesse, une app à réparer), ou ce qu'elle-même trouve notable, reste une réussite.
    Un journal d'avant n'a pas l'origine : une réussite, comme avant."""
    return curious(kind, authority, origin) and notable < ORDINARY_BELOW


CLOSED_STATUSES = (ACHIEVED, STUCK, ABANDONED, FAILED, CANCELLED)

# priorités (le vocabulaire du panneau du frontend) : elles déplacent la preuve d'un pas
LOW, NORMAL, HIGH, URGENT = "low", "normal", "high", "urgent"
PRIORITIES = (LOW, NORMAL, HIGH, URGENT)

# le plan de travail d'un but : ses tâches
TODO, DOING, TASK_DONE, TASK_BLOCKED = "todo", "doing", "done", "blocked"
TASK_STATUSES = (TODO, DOING, TASK_DONE, TASK_BLOCKED)

# raisons de preuve (arbitrage)
#: avancer d'un pas (épisode STEP, cible ``goal:<id>``)
WORK = "work"
#: dire un rappel à l'heure dite (INITIATIVE vers la personne)
REMIND = "remind"
#: raconter ce qu'elle a mené à bout (INITIATIVE vers qui elle fait confiance)
SHARE = "share"
DISCOVERY = "discovery"
SHARES = frozenset({SHARE, DISCOVERY})
#: décalage : trop de pas dans l'heure
STEP_CAP = "step_cap"


class GoalOpened(Payload):
    kind: str
    authority: str
    title: Content
    details: Content | None = None
    #: la personne concernée au premier chef (qui a demandé le rappel, confié
    #: le projet, ou de qui parle la pensée d'où il vient)
    owner: str | None = None
    #: où lui parler (l'adresse d'où venait la demande)
    address: str | None = None
    about: tuple[str, ...] = ()
    due: int | None = None
    urgent: bool = False
    #: ses outils, gelés à l'ouverture (un pas ne perd pas ses mains en route)
    bundles: tuple[str, ...] = ()
    max_steps: int = 0
    #: projets : la règle d'agenda (``manual``, ``interval:2h``, ``cron:0 9 * * MON-FRI``)
    schedule: str = ""
    #: projets : ce qui sort de la machine attend un accord
    approval: bool = True
    #: d'où il vient : ``thought:12``, ``interest:<n>``, ``tool``, ``operator``
    source: str = ""
    sensitivity: int = 1
    #: explorations : l'envie de départ (0–1), qui s'use
    desire: float = 0.0
    #: ``low`` | ``normal`` | ``high`` | ``urgent``
    priority: str = NORMAL
    #: explorations : ce qui l'a fait naître — ``exchange`` (ce qu'on lui a confié), ``revision`` (une croyance
    #: revue), ``signal`` (un titre, un mail…), ``interest`` (un de ses centres d'intérêt), ``talk`` (un sujet de
    #: conversation qui l'a intéressée) ; vide : un ancien journal
    origin: str = ""
    #: …et quand (la pensée d'où il vient est née à cet instant ; 0 : inconnu)
    origin_at: int = 0
    #: une rêverie (un de ses centres d'intérêt, sans endroit où chercher du neuf) : elle s'y laisse aller, rien de
    #: neuf n'arrivera — ce n'est pas « se lancer » dans quelque chose (``False`` dans un journal plus ancien)
    musing: bool = False
    #: Une recherche documentaire, seulement tant qu'une lecture est attendue. Aucune raison privée.
    reading_only: bool = False
    project_trial: bool = False  # envisager un projet sur un sujet public (ADR 0437 et 0438)
    #: d'où vient ce qu'il sait — la filiation de la pensée d'où il est né (ce qu'on lui a confié, et comment) : y
    #: repenser ne le rend pas plus dicible (ADR 0097) ; ``None`` : rien de ce qu'elle sait, ou un journal d'avant
    lineage: Lineage | None = None


class StepReported(Payload):
    goal: int
    kind: str = ""
    verdict: str
    summary: Content
    #: ce qu'elle en pense (0–1) : un résultat ordinaire se garde pour soi
    notable: float = 0.5
    wait_s: int = 0
    #: une attente nominative : la personne dont elle attend la réponse (elle
    #: reprend dès que cette personne écrit, ou à l'échéance)
    wait_for: str | None = None
    #: « fini » avec une preuve (un outil qui a produit quelque chose dans ce but)
    proven: bool = False
    #: ce qu'elle a réellement fait pendant ce pas (outils réussis)
    tools: tuple[str, ...] = ()
    #: recopiés du but : le résumé peut citer ces personnes (l'oubli l'atteint)
    owner: str | None = None
    about: tuple[str, ...] = ()


class GoalClosed(Payload):
    goal: int
    status: str
    kind: str = ""
    authority: str = ""
    #: recopié : ce qu'il en reste se dit sans relire l'ouverture
    title: Content
    result: Content | None = None
    notable: float = 0.0
    reason: str = ""
    source: str = ""
    owner: str | None = None
    about: tuple[str, ...] = ()
    sensitivity: int = 1
    #: d'où il venait (``FROM_*``) ; vide dans un journal d'avant (``reflective`` lit alors la source)
    origin: str = ""
    independent: bool = False  # lecture personnelle hors essai et hors commande (ADR 0450)
    #: Seulement à l'issue d'une exploration personnelle prouvée (ADR 0406).
    direction: str = ""
    previous_goal: int = 0
    repeated_question: bool = False  # anciens bilans (ADR 0407)
    reflection: Content | None = None
    #: Ce qu'elle attend de la prochaine étape et ce qu'elle retire du choix précédent (ADR 0409).
    hope: Content | None = None
    lesson: Content | None = None
    retract_lesson: bool = False
    revisit: bool = False
    horizon_days: int | None = Field(default=None, ge=1, le=90, strict=True)
    pull: float | None = Field(default=None, ge=0.25, le=2, strict=True, allow_inf_nan=False)
    #: Absent dans un ancien journal. Une liste vide signifie que la reprise de cette recherche a été écartée.
    readings: tuple[tuple[int, int], ...] | None = None
    question: Content | None = None
    hypothesis: Content | None = None
    taste_change: str = ""
    preference: Content | None = None
    worked: bool = False  # action attestée, y compris pendant la séance qui clôt le but

    @property
    def unsupported_block(self) -> bool:
        """Un intérêt sans prise concrète. Un signal reçu, une demande ou une promesse ont déjà un objet."""
        return (self.status == STUCK and self.origin == FROM_INTEREST and not self.worked and not self.readings
                and self.authority == SELF and self.kind == EXPLORATION)


GOAL_OPENED = event_type("goals.opened", OWNER, GoalOpened, public=True, content=("title", "details"),
                         subjects=("owner", "about"))
STEP_REPORTED = event_type("goals.step_reported", OWNER, StepReported, public=True, content=("summary",),
                           subjects=("owner", "about"))
GOAL_CLOSED = event_type("goals.closed", OWNER, GoalClosed, public=True,
                         content=("title", "result", "question", "hypothesis", "preference", "reflection", "hope", "lesson"),
                         subjects=("owner", "about"))
ALL = (GOAL_OPENED, STEP_REPORTED, GOAL_CLOSED)


@dataclass(frozen=True, slots=True)
class GoalView:
    id: int
    kind: str
    authority: str
    status: str
    title_ref: str
    owner: str | None
    about: tuple[str, ...]
    sensitivity: int
    opened_at: int
    steps: int
    max_steps: int
    due: int | None = None
    waiting_until: int = 0
    last_summary_ref: str = ""
    schedule: str = ""
    next_step_at: int | None = None
    priority: str = NORMAL
    #: son plan de travail (des tâches ; zéro : elle avance sans plan écrit)
    tasks_total: int = 0
    tasks_done: int = 0
    tasks_blocked: int = 0
    #: une rêverie en cours : ce n'est pas « ce sur quoi elle est » (rien de neuf ne se raconte)
    musing: bool = False
    #: les lots d'outils de ses séances : un projet qui en naît les garde (ADR 0104)
    bundles: tuple[str, ...] = ()
    #: une exploration : ce qui l'a fait naître (``FROM_PROMISE`` : une promesse de travail) et quand — un projet qui
    #: naît d'une promesse est demandé par qui l'a reçue (ADR 0161)
    origin: str = ""
    origin_at: int = 0
    #: Le canal a accepté le rappel, même si sa clôture n'a pas encore été inscrite.
    delivered: bool = False
    #: La parole est inscrite mais la confirmation manque. Ne pas proposer un deuxième envoi.
    pending_delivery: bool = False
    project_trial: bool = False


#: Les buts vivants (actifs ou en attente), du plus ancien au plus récent.
LIVE = FactKey("goals.live", type=tuple, time_varying=True)
#: Les intérêts sans tiers dont elle peut envisager un projet, y compris sans source documentaire.
LOCAL_TOPICS = FactKey("goals.local_topics", type=tuple, time_varying=True)
#: Les intérêts sans tiers actuellement explorables avec une source extérieure.
RESEARCH_TOPICS = FactKey("goals.research_topics", type=tuple, time_varying=True)
#: L'exploration qui peut encore ouvrir ou clore un projet pendant ce pas, ou rien.
PROJECT_STEP = FactFamily("goals.project_step", arg=int, type=GoalView, time_varying=True)
#: Le statut d'un but (``""`` : inconnu).
STATUS = FactFamily("goals.status", arg=int, type=str)
#: Références du titre et du résultat d'un partage. Le niveau réellement montré borne la relecture.
SHARE_REFS = FactFamily("goals.share_refs", arg=int, type=tuple)
#: Découvertes partageables par adresse, avec la référence du passage que la personne peut entendre.
DISCOVERIES = FactKey("goals.discoveries", type=tuple, time_varying=True)
REMINDER_PROVENANCE = "reminder:"
