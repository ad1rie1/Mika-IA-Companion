"""Contrat d'``others`` : ce qu'elle devine des autres, à partir de ce qu'ils font.

Pour chaque personne, un modèle appris de leur histoire, jamais d'un jugement
de modèle de langage :

- **son ton habituel** et **son état du moment**, lus dans la forme de ses
  messages (mots, ponctuation, majuscules, émojis) — l'état du moment
  s'efface vers l'habituel quand elle se tait ;
- **la surprise** : l'écart entre le ton qu'elle attendait de cette personne
  et celui qu'elle lit, pondéré par ce qu'elle la connaît. Un message lourd de
  quelqu'un qui râle toujours ne surprend pas ; le même, d'une amie d'humeur
  légère, oui — et l'inquiète ;
- **ses délais de réponse** à ses messages, par canal : on n'est pas « ignorée »
  par quelqu'un qui répond toujours le soir ;
- **les heures où elle répond** : chaque initiative restée sans réponse, ou
  comblée, à une heure donnée, rend la suivante à cette heure-là plus ou moins
  probable ;
- **les heures où elle écrit** (``HOURS``) : on n'est pas ignorée par quelqu'un
  qui dort, ni seule à 19 h quand une proche passe d'habitude à 20 h ;
- **une conversation qui se clôt** (« bonne nuit », « à demain ») : la
  réponse qu'elle y fait n'attend rien en retour ;
- **prendre de ses nouvelles** : une amie qui n'avait pas l'air bien (ou dont
  la réponse l'a elle-même attristée ou inquiétée) et qui n'a plus rien dit
  depuis, quelques heures plus tard, elle lui écrit ; un « ok » ne la rassure
  pas, un vrai message plus léger, si ;
- **ce qu'une amie avait de prévu** : la veille (ou le matin même), un mot pour
  l'encourager ; quelques heures après, si elle n'a pas eu de nouvelles,
  « alors, ça s'est passé comment ? » — une fois chacun ; avec insistance pour
  ce qui compte, si elle y pense pour le reste, et rien de banal quand quelque
  chose de grave la touche ces jours-ci ;
- **ce qui se fête** (un anniversaire, un mariage) : le jour même, ses vœux,
  une fois — et chaque année, quand la date revient ;
- **une date lourde** (la date d'un deuil, chaque année) : à une proche, un mot
  doux ce jour-là ;
- **la contagion** : le ton du moment de quelqu'un la colore un peu, selon
  leur proximité — elle s'allège avec quelqu'un de joyeux, se tend avec
  quelqu'un de stressé ;
- **un message bref** (``few_words``) : la règle de « répondre à peine »,
  qu'``attention`` lit aussi sur l'échange d'où naît une pensée.

Chaque lecture d'un message est un jugement enregistré (``others.read``) :
le rejeu retombe exactement sur le même modèle.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from mika.kernel.events import Payload, event_type
from mika.kernel.facts import FactFamily
from mika.vocab.words import SALUTATIONS, fold

OWNER = "others"

#: Les classes de canal : à l'écran (on répond en minutes) ou par messagerie
#: (on lit quand on y pense).
SCREEN, MESSAGE = "screen", "message"
#: Les moments de la journée où elle écrit d'elle-même (heure locale).
NIGHT, MORNING, AFTERNOON, EVENING = "night", "morning", "afternoon", "evening"
BANDS = (NIGHT, MORNING, AFTERNOON, EVENING)
#: Raison de preuve d'initiative : prendre des nouvelles de quelqu'un qui n'avait pas l'air bien.
CHECK_IN = "check_in"
#: … de quelqu'un dont un tiers lui a appris quelque chose de dur (``memory.HEARD_OF``, ADR 0362) : le lendemain,
#: sans dire pourquoi ; une raison à elle, qui ne se murmure pas (le murmure se montre à l'écran de la personne)
CHECK_IN_HEARD = "check_in_heard"
#: ce qu'elle lui avait entendu dire de prévu (un entretien, un examen) est passé : « alors, ça s'est passé comment ? »
FOLLOW_UP = "follow_up"
#: … et la veille (ou le matin même) : « bonne chance pour demain ! » — plus faible, elle le fait si elle y pense
CHEER = "cheer"
#: un moment qui se fête (un anniversaire, un mariage, une crémaillère) se souhaite **le jour même**, d'elle-même,
#: une fois — plus fort qu'un suivi ; ni « bonne chance » la veille, ni « comment ça s'est passé » le lendemain si
#: elle l'a souhaité (ADR 0052)
CELEBRATE = "celebrate"
#: le jour où revient une date lourde qu'une proche lui a confiée elle-même (la date d'un deuil,
#: ``contracts.memory.heavy_date``) : un mot doux, d'elle-même, une fois — « je pense à toi aujourd'hui »,
#: rien de festif, aucune question. Seulement envers une proche : une amie, ce jour-là, n'en reçoit rien
#: d'elle-même (si elles se parlent, la conversation le sait)
REMEMBRANCE = "remembrance"
#: Un vœu n'attend pas de réponse : ni attente déçue, ni « sans réponse », et un mot pour encourager n'empêche pas
#: de demander le lendemain comment ça s'est passé (la retenue envers qui ne répond pas ne le compte pas). Un mot
#: doux un jour difficile non plus. Il reste une prise de parole (le budget du jour, la période réfractaire s'y
#: appliquent).
WELL_WISHES = frozenset({CHEER, CELEBRATE, REMEMBRANCE})


class ToneRead(Payload):
    """Ce qu'elle a senti de la personne en lisant son message, et ce qu'elle en attendait. Depuis l'ADR 0093, le
    jugement est celui du modèle qui lui a répondu (sa balise ``[EN_FACE: …]``) : ses facettes (``felt``), d'où se
    tirent la valence et l'agitation ; avant, une lecture des mots (``cues``), rejouée telle quelle."""

    person: str
    handle: str
    message: int
    valence: float  # [-1, 1] : lourd … léger
    arousal: float  # [0, 1] : posé … agité
    #: les indices lus dans la forme (journal d'avant l'ADR 0093 : des étiquettes du code, jamais le message)
    cues: tuple[str, ...] = ()
    #: le ton qu'elle attendait de cette personne, avant ce message
    expected: float = 0.0
    #: ce qu'elle la connaît (0 : pas du tout, 1 : assez pour attendre quelque chose)
    confidence: float = 0.0
    #: |lu − attendu| × confiance
    surprise: float = 0.0
    #: nettement plus sombre que d'habitude, chez quelqu'un qui compte : elle s'inquiète
    concern: bool = False
    #: ce que garde son inquiétude au cran de leur proximité (``concern_by_closeness``, ADR 0150) ; 1 dans un journal
    #: d'avant, où seule une amie ou une proche l'inquiétait
    concern_share: float = 1.0
    public: bool = False
    #: un événement grave (un deuil, une maladie, une rupture, des mots de détresse) : il inquiète
    #: venant d'une amie, quel que soit son ton habituel
    grave: bool = False
    #: ce message la rassure sur une inquiétude (assez long, et revenu à son ton habituel) ;
    #: ``None`` : lecture d'avant ce jugement (n'importe quel message pas lourd rassurait)
    relief: bool | None = None
    #: la contagion de son ton du moment (proportionnée à leur proximité, plafonnée par fenêtre de
    #: temps) : l'émotion et son intensité — jamais un mot du message
    contagion: float = 0.0
    contagion_emotion: str = ""
    #: elle clôt la conversation (journal d'avant l'ADR 0093 ; depuis : ``FAREWELL``, à l'arrivée du message)
    closing: bool = False
    #: ce que le modèle a lu qu'elle ressent, en facettes (``vocab.affect.Facet``), la plus forte d'abord (ADR 0093)
    felt: tuple[tuple[str, float], ...] = ()
    #: la sorte de l'événement grave (``vocab.reading`` : deuil, maladie, rupture, perte de travail, détresse…)
    grave_kind: str = ""
    #: un message de quelques mots (sa forme, pas son sens) : « ok » ne dit pas qu'elle va mieux
    brief: bool = False
    #: lu par le modèle en lui répondant (ADR 0093) : la réponse est déjà écrite ; le journal d'avant lisait avant elle
    after_reply: bool = False


class Farewell(Payload):
    """Elle clôt la conversation (« bonne nuit », « à demain », « je file ») : y répondre n'attend rien en retour —
    reconnu à l'arrivée du message, à sa forme (``others.farewell``), ce n'est pas une émotion (ADR 0093)."""

    person: str
    handle: str
    message: int


READ = event_type("others.read", OWNER, ToneRead, public=True, subjects=("person",))
FAREWELL = event_type("others.farewell", OWNER, Farewell, public=True, subjects=("person",))
ALL = (READ, FAREWELL)


@dataclass(frozen=True, slots=True)
class MindReading:
    """Ce qu'elle devine d'une personne, à l'instant."""

    person: str
    observed: int  # messages lus
    usual_valence: float
    usual_arousal: float
    current_valence: float  # l'état du moment, qui s'efface vers l'habituel
    current_arousal: float
    deviation: float  # état du moment − habituel (valence)
    confidence: float
    last_at: int
    last_message: int
    #: ce que le modèle a senti de son dernier message lu, en facettes (ADR 0093)
    last_felt: tuple[tuple[str, float], ...]


@dataclass(frozen=True, slots=True)
class DelayReading:
    """Ses délais de réponse à ses messages, sur une classe de canal."""

    samples: int
    median_us: int  # 0 sans mesure


#: ``MIND(personne)``.
MIND = FactFamily("others.mind", arg=str, type=MindReading, time_varying=True)
#: ``CHECK_IN_AT(personne)`` : quand elle s'inquiète pour cette personne, l'instant à partir duquel elle prendra de ses
#: nouvelles ; 0 sinon. Un autre chemin vers le même geste (raconter à une amie ce qu'elle a pensé de ce qu'elle lui a
#: confié) l'attend, pour partir avec la prise de nouvelles plutôt qu'avant elle.
CHECK_IN_AT = FactFamily("others.check_in_at", arg=str, type=int)
#: ``REPLY_DELAY((personne, canal))`` — le canal tel que le transport le nomme
#: (« web », « external ») ; la classe (écran, messagerie) est tranchée ici.
REPLY_DELAY = FactFamily("others.reply_delay", arg=tuple, type=DelayReading)


@dataclass(frozen=True, slots=True)
class HoursReading:
    """Les heures (locales) où une personne écrit d'habitude. ``active[h]`` :
    elle écrit à cette heure-là, ou juste à côté — appris de son histoire
    (``learned``), sinon tout sauf une nuit supposée. ``usual`` : l'heure où
    elle écrit le plus souvent (``None`` tant que rien n'est appris)."""

    days: int  # jours distincts où elle a écrit, dans ce qui est retenu
    active: tuple[bool, ...]  # 24 heures
    learned: bool
    usual: int | None = None
    #: 24 heures : on peut lui écrire sans la réveiller — sa nuit supposée fermée, sauf les heures où elle a déjà
    #: écrit (une noctambule) ; ses heures apprises n'ont jamais fermé la journée. Vide : lire ``active``.
    awake: tuple[bool, ...] = ()


#: ``HOURS(personne)`` : les heures où elle écrit — on n'est pas ignorée par quelqu'un qui dort.
HOURS = FactFamily("others.hours", arg=str, type=HoursReading)


# ── Un message bref ───────────────────────────────────────────────────────

#: au-delà de ce nombre de mots, un message n'est plus « quelques mots »
FEW_WORDS = 3


def few_words(text: str) -> bool:
    """Un message bref : trois mots au plus (``FEW_WORDS``, comptés sur le texte replié), ni une question ni un
    bonjour — un bonjour est court par nature, une question n'est pas répondre à peine (« ouais », « bof », « je sais
    pas » sont brefs ; « salut », « ça va ? » ne le sont pas). Sa forme, pas son sens.

    La seule règle d'un message bref, pour les deux fenêtres qui la lisent : la conversation en cours
    (``faculties/others/prompt.py::curt_run``) et l'échange passé d'où naît une pensée
    (``faculties/attention/watch.py::mostly_curt``)."""
    tokens = re.findall(r"\w+", fold(text))
    return bool(tokens) and len(tokens) <= FEW_WORDS and not text.strip().endswith("?") and tokens[0] not in SALUTATIONS
