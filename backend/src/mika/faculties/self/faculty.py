"""La faculté ``self`` : sa tranche d'état, ce qu'elle déclare et son jour vécu (``day_of``, ``lived_date``,
``night_of``). Ses contributions vivent chacune dans son module (``narrative``, ``esteem``, ``model``, ``interests``,
``absence``, ``persona``, ``greeting``, ``night``, ``inspect``)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from mika.contracts import body as body_c
from mika.contracts import self_ as c
from mika.faculties.self import days
from mika.faculties.self.params import SelfParams, derive
from mika.faculties.self.records import (
    Deed,
    Dream,
    Effort,
    Encounter,
    Inner,
    Interest,
    Journal,
    Knock,
    Lead,
    Mark,
)
from mika.kernel.faculty import Faculty
from mika.kernel.frame import Frame
from mika.kernel.state import FrozenDict


@dataclass(frozen=True, slots=True)
class SelfState:
    persona: c.PersonaDoc = field(default_factory=c.PersonaDoc)
    revisions: int = 0
    #: son caractère écrit par le modèle (ADR 0139), l'empreinte de la persona dont il est écrit
    #: (``character_basis``, ADR 0152), quand et par quel modèle
    character: str = ""
    character_basis: str = ""
    character_at: int = 0
    character_model: str = ""
    esteem: float = 0.5  # à ``esteem_at``
    esteem_at: int = 0
    souvenirs: int = 0
    narrative_ref: str = ""
    #: les personnes que le récit peut nommer (reportées au récit suivant, qui le relit)
    narrative_about: tuple[str, ...] = ()
    narrated_at: int = 0
    narrated_souvenirs: int = 0
    #: les souvenirs relus pour l'écrire ; l'un a changé (il se réécrit) ; l'un est devenu secret (il se tait d'ici
    #: là) — ADR 0082
    narrative_sources: tuple[int, ...] = ()
    narrative_stale: bool = False
    narrative_masked: bool = False
    journals: FrozenDict[str, Journal] = field(default_factory=FrozenDict)  # par journée vécue
    dreams: tuple[Dream, ...] = ()  # les plus récents
    #: les derniers coups portés à son estime
    knocks: tuple[Knock, ...] = ()
    #: ce que ses réussites lui ont rendu, sur la journée vécue ``gains_day``
    gains_day: str = ""
    gains: float = 0.0
    #: ce que les mots de chacun ont fait à son estime, sur la journée vécue ``social_day``
    social_day: str = ""
    social: FrozenDict[str, float] = field(default_factory=FrozenDict)
    #: « goal:12 », « objective:3:7 » → ce que ça lui a demandé jusqu'ici
    efforts: FrozenDict[str, Effort] = field(default_factory=FrozenDict)
    #: ce qu'elle a fait de son côté (le journal le raconte)
    deeds: tuple[Deed, ...] = ()
    #: sa nuit : quand elle s'est endormie, ce que la digestion a apaisé depuis son dernier réveil, le réveil
    #: déjà raconté
    asleep_at: int = 0
    eased: int = 0
    woke_at: int = 0
    woke_night: str = ""
    #: sa dernière parole visible (une nuit coupée par une conversation fait réécrire son journal)
    spoke_at: int = 0
    #: qui s'est excusé, et quelle journée vécue (une fois par jour et par personne)
    apologies: FrozenDict[str, str] = field(default_factory=FrozenDict)
    #: ses réussites et ses ratés récents — tenir parole, mener au bout, voir venir (ADR 0088)
    record: tuple[Mark, ...] = ()
    #: ses centres d'intérêt vivants, par clé (la ligne de sa persona, « lived:<nuit> »), et ses pistes ; la dernière
    #: nuit où elle y a réfléchi, jusqu'à quelle piste, et la dernière naissance (ADR 0089)
    interests: FrozenDict[str, Interest] = field(default_factory=FrozenDict)
    leads: tuple[Lead, ...] = ()
    reflected_night: str = ""
    reflected_upto: int = 0
    last_birth_at: int = 0
    #: ce qui la fait changer, compté (ADR 0090) : ce qu'elle a dit d'elle qui la définit, ses changements d'avis,
    #: ce qu'elle a vécu à travers les autres — et où en étaient ces comptes, ce qu'elle savait d'elle et ses intérêts
    #: (clé, niveau), à son dernier récit
    self_beliefs: int = 0
    changes: int = 0
    lived: int = 0
    narrated_self_beliefs: int = 0
    narrated_changes: int = 0
    narrated_lived: int = 0
    narrated_knows: tuple[str, ...] = ()
    narrated_interests: tuple[tuple[str, str], ...] = ()
    #: ses changements d'avis venus d'un retour sur elle-même (parmi ``changes``), et son récit intime (ADR 0391)
    revised: int = 0
    inner: Inner = field(default_factory=Inner)
    encounters: tuple[Encounter, ...] = ()


#: v5 : une rêverie n'est ni une réussite (estime) ni « se lancer » (journal), une réussite ne compte son effort
#: que s'il est prouvé, des excuses adoucissent (ADR 0047)
#: v6 : un rêve et un journal gardent leur filiation — devant qui leurs sources permettent de les redire (ADR 0078)
#: v7 : le récit, un rêve, un journal suivent leurs sources : devenue secrète, il se tait (ADR 0082)
#: v8 : ses réussites et ses ratés (``record``) : ce qu'elle sait d'elle (ADR 0088)
#: v9 : ses centres d'intérêt vivent, ses pistes, sa réflexion de la nuit (ADR 0089)
#: v10 : le récit se réécrit quand elle a changé, sur tout ce qu'elle sait d'elle (ADR 0090)
#: v11 : une réflexion menée au bout n'est pas un exploit : ni estime, ni « elle mène ses buts au bout » (ADR 0096)
#: v12 : une source devenue une confidence (un sujet délicat, ``memory.delicate``) fait taire le récit, le rêve, le
#: journal intime qui la reprenaient, comme une source devenue secrète (ADR 0099)
#: v13 : son caractère écrit par le modèle d'après sa matrice, et l'empreinte du tempérament qu'il décrit (ADR 0139)
#: v14 : son caractère relu sans les balises de voix par le réducteur (``character.written``) : un instantané d'avant
#: garderait « … [EMOTION:happy:0.7] » dans sa persona
#: v15 : une curiosité ordinaire menée au bout n'est pas un exploit : ni estime, ni « elle mène ses buts au bout »
#: (ADR 0366)
#: v16 : un rêve garde les moments dont il est fait (ADR 0390)
#: v17 : son récit intime, et ce qu'elle y revoit d'elle ; un avis né d'une lecture ne compte plus comme ce qui la
#: définit (ADR 0391)
#: v18 : une source devenue une confidence ferme le rêve, le journal et le récit intime aux autres, pas à qui la lui a
#: dite ; une promesse sans date n'est jamais en retard (ADR 0401)
#: v19 : le cheminement d'un intérêt, rattaché aux explorations accomplies (ADR 0406).
#: v20 : un bilan antérieur sans étape reste chez son intérêt tant qu'il n'a pas encore de cheminement.
#: v21 : une question répétée perd son avantage et demande une autre piste (ADR 0407).
#: v22 : les sources du penchant restent identifiables pendant toute sa vie.
#: v23 : le recul sur sa démarche et la durée de son envie (ADR 0408).
#: v24 : l'attente de l'étape suivante et ce qu'elle en retire (ADR 0409).
#: v25 : le démenti masque le récit et une lecture de retrait garde son identité (ADR 0411).
#: v26 : essai personnel confronté à des retours distincts (ADR 0413).
#: v27 : origine de l'essai conservée si le récit est réécrit (ADR 0414).
#: v28 : sources de l'essai indépendantes du dernier récit, retours examinés et en attente (ADR 0415).
#: v29 : élans et réserves tirés du vécu avec sa propriétaire (ADR 0416).
#: v30 : aspirations libres et leurs ébauches (ADR 0417).
#: v31 : question et dernière comparaison privée d’une aspiration (ADR 0426).
#: v32 : relectures locales et documents déjà confrontés à une aspiration (ADR 0428).
#: v33 : attente privée entre le choix d’un intérêt et le retour de sa recherche (ADR 0429).
#: v34 : parcours des expériences et raisons de poursuivre ou de s’arrêter (ADR 0430).
#: v35 : occasions de reprendre une piste suspendue (ADR 0431).
#: v36 : filiations distinctes de l’historique des reprises (ADR 0432).
#: v37 : document effectivement confronté dans chaque bilan et protection des anciens récits.
#: v38 : lectures héritées des bilans et première question réservée à une lecture locale (ADR 0434).
#: v39 : répartition des essais entre aspirations et motif privé de l’arbitrage (ADR 0435).
#: v40 : version des écrits et choix de celui à garder dans l’atelier (ADR 0436).
#: v41 : projet local choisi sur un sujet public et bilan de son objectif (ADR 0437).
#: v42 : reprise des pistes et distinction entre difficulté et absence de travail (ADR 0438).
#: v43 : continuité des questions ouvertes et choix de différer un essai (ADR 0441).
#: v44 : hypothèses, constats et limites de l’atelier privé (ADR 0442).
#: v45 : souvenirs datés et regard révisable sur son parcours (ADR 0446).
#: v46 : repères autobiographiques issus des essais personnels (ADR 0447).
#: v47 : bilans personnels en attente du récit (ADR 0450).
#: v48 : sorties de calcul, grilles et programmes de l’atelier privé (ADR 0451).
#: v49 : affinité relue à partir de deux impressions et présentée à l’atelier (ADR 0452).
#: v50 : gestes attestés sur deux créations et essais qui ont pu les consulter (ADR 0453).
#: v51 : bilans personnels hors des repères du récit et rappels au choix d’un essai (ADR 0457).
#: v52 : affinités indépendantes et relecture des bilans archivés (ADR 0458).
#: v53 : choix du prochain essai et délai de réexamen des autres pistes (ADR 0459).
#: v54 : confidences proposées, en attente de remise ou partagées (ADR 0460).
SELF = Faculty("self", state=SelfState, init=lambda p: SelfState(), params=SelfParams, derive=derive, state_version=54,
               retired_params=("achieved_knock",))
SELF.declare(c.LOOKED_BACK, c.PERSONA_REVISED, c.NARRATED, c.INNER_NARRATED, c.COMPARED, c.RECONSIDERED, c.JOURNALED, c.DREAMT, c.WOKE_WITH,
             c.TOUCHED, c.INTEREST_BORN, c.REFLECTED, c.CHARACTER_WRITTEN, c.EXPERIMENT_STARTED, c.WORKSHOP_PAUSED, c.WORK_RECALLED, c.INQUIRED,
             c.STUDIED, c.PROJECT_REVIEWED, c.EXPERIMENT_DEFERRED, c.OBJECTIVE_WITHHELD)


# Le jour vécu, à un seul endroit : ``days`` est le calendrier, ces enveloppes le lisent selon son rythme (lu chez
# ``body``), dans un réducteur (``day_of``) ou depuis un cadre (les autres). Une journée sert de clé en chaîne ISO
# (``day_of``, ``lived_day_of``, ``night_of``) ; ``lived_date`` la rend en date, pour compter des jours.


def day_of(cx: Any, at: int) -> str:
    """La journée vécue d'un instant, selon son rythme (lu chez ``body``), dans un réducteur."""
    return days.lived_day(at, cx.tz, days.day_starts(cx.facts.get(body_c.RHYTHM))).isoformat()


def starts_of(frame: Frame) -> int:
    """La minute où commence sa journée, selon son rythme, depuis un cadre."""
    return days.day_starts(frame.get(body_c.RHYTHM))


def lived_date(frame: Frame, t: int | None = None) -> date:
    """La journée vécue d'un instant (maintenant, sans instant), depuis un cadre (un interprète, un processus)."""
    return days.lived_day(frame.now if t is None else t, frame.env.tz_of(frame.root), starts_of(frame))


def lived_day_of(frame: Frame, at: int) -> str:
    """La même, en clé (chaîne ISO)."""
    return lived_date(frame, at).isoformat()


def night_of(frame: Frame, asleep_since: int) -> str:
    """La journée qu'un endormissement vient clore."""
    return days.night_of(asleep_since, frame.env.tz_of(frame.root), starts_of(frame)).isoformat()
