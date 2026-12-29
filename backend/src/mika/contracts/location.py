"""Contrat du plugin ``location`` : où est la personne qui lui écrit, quand son téléphone le lui dit (ADR 0119).

Une mesure ne déclenche jamais une prise de parole. C'est une donnée
qu'une personne donne d'elle-même, depuis son téléphone (un réglage coupé par défaut, l'application ouverte
seulement) : ses coordonnées et le nom du lieu sont des contenus — effaçables —, son adresse et sa personne pour
sujets. Elle ne la regarde qu'en tête-à-tête avec cette personne, pour elle seule (``location_where``), et chaque
regard se voit : le message qu'elle écrit emporte la référence de la position regardée (``note_ref``), que l'écran
montre en petite bulle.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from mika.kernel.clock import MINUTE
from mika.kernel.events import Content, Payload, event_type
from mika.kernel.facts import FactFamily

OWNER = "location"
#: le lot de ses outils, et celui qui regarde où est la personne : ce qu'un autre outil qui s'en sert (« ici », pour
#: chercher autour d'elle) revérifie par la même règle (``vocab.rights.here_allowed``)
BUNDLE = "location"
WHERE_TOOL = "location_where"
FIX_TTL = 5 * MINUTE
Motion = Literal["", "moving", "steady"]
#: la sorte des petites bulles qui disent qu'elle a regardé où était la personne (``MessageNote.kind``)
NOTE_KIND = "location"
#: le préfixe des références que ses messages emportent (``ToolResult.attach``) : ``location:<seq>``
NOTE_PREFIX = "location:"


class Located(Payload):
    """Où était la personne, d'après son téléphone. ``coords`` : « latitude,longitude » (six décimales) ;
    ``label`` : le nom du lieu que le téléphone a trouvé (une rue, une ville), s'il en a trouvé un ;
    ``accuracy_m`` : sa précision (0 : inconnue) ; ``fixed_at`` : quand le téléphone l'a mesurée (horloge du noyau)."""

    handle: str
    person: str
    coords: Content
    label: Content | None = None
    accuracy_m: int = 0
    fixed_at: int
    #: Accord distinct pour consulter cette mesure avant de prendre la parole (absent sur les anciens clients).
    ahead: bool = False
    #: Le serveur a comparé deux mesures fiables du même partage. Vide en cas de doute.
    motion: Motion = ""


class Cleared(Payload):
    """La personne ne lui dit plus où elle est (le réglage coupé) : sa dernière position s'efface."""

    handle: str
    person: str


LOCATED = event_type("location.located", OWNER, Located, content=("coords", "label"), subjects=("handle", "person"))
CLEARED = event_type("location.cleared", OWNER, Cleared, subjects=("handle", "person"))

class Guidance(Payload):
    """Le guidage partagé pour un trajet, sans destination ni position. L'arrêt ne vaut jamais arrivée."""

    handle: str
    person: str
    status: Literal["guiding", "arrived", "off"]


GUIDANCE = event_type("location.guidance", OWNER, Guidance, subjects=("handle", "person"))
ALL = (LOCATED, CLEARED, GUIDANCE)
ON_THE_ROAD = "on_the_road"


@dataclass(frozen=True, slots=True)
class JourneyReading:
    status: str
    since: int


JOURNEY = FactFamily("location.journey", arg=str, type=JourneyReading, time_varying=True)
#: Ce qui a changé depuis le choix d'une initiative en file, indépendamment de l'heure et des renouvellements.
JOURNEY_CHANGE = FactFamily("location.journey_change", arg=str, type=tuple)


@dataclass(frozen=True, slots=True)
class FixReading:
    """La dernière position qu'une personne a donnée : ses contenus par référence (``label_ref`` vide : le téléphone
    n'a pas trouvé de lieu), le ``seq`` de la mesure — la bulle d'un regard — et quand le téléphone l'a mesurée."""

    seq: int
    coords_ref: str
    label_ref: str
    fixed_at: int
    ahead: bool = False


#: ``FIX(adresse)`` : la dernière position de cette adresse, ou d'une autre adresse de la même personne (un téléphone
#: et un navigateur liés), jamais celle de quelqu'un d'autre (``FixReading`` ; ``None`` : aucune — jamais dite,
#: effacée, oubliée). Ce que lit un outil qui cherche « ici » ; s'en servir reste un regard, qui se voit.
FIX = FactFamily("location.fix", arg=str, type=FixReading)


def note_ref(seq: int) -> str:
    """La référence qu'emporte un de ses messages quand elle a regardé la position ``seq``."""
    return f"{NOTE_PREFIX}{seq}"


def note_seq(ref: str) -> int | None:
    """La position que désigne une référence emportée par un de ses messages (``None`` : pas une des nôtres)."""
    if not isinstance(ref, str) or not ref.startswith(NOTE_PREFIX):
        return None
    tail = ref[len(NOTE_PREFIX):]
    return int(tail) if tail.isdigit() and len(tail) <= 18 else None
