"""Les réglages d'exploitation du coffre (ADR 0329), tels que ses réglages les rangent (``app/domains/vault/settings.py``,
sous ``coffre``) : ce que l'historique garde, quand une valeur révélée se masque, ce que vaut une carte, la cadence de
« révéler », les sources d'import permises, les catégories d'un coffre neuf. Aucun secret : les valeurs sont scellées
dans la base ``vault``, jamais ici."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

from mika.kernel.clock import DAY, HOUR, US
from mika.kernel.forms import Knob
from mika.ports.vault import CATEGORY_NAME_MAX, LEVELS, SOURCE_WORDS, SOURCES, STARTERS

#: les sources d'import, en choix
SOURCE_CHOICES = tuple((s, SOURCE_WORDS[s]) for s in SOURCES)


class Starter(BaseModel):
    """Une catégorie de départ d'un coffre neuf : son nom, son icône, sa couleur, le niveau de Mika sur ses entrées."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: Annotated[str, Knob(label="Nom")] = Field(min_length=1, max_length=CATEGORY_NAME_MAX)
    icon: Annotated[str, Knob(label="Icône")] = Field(default="", max_length=40)
    color: Annotated[str, Knob(label="Couleur")] = Field(default="", max_length=40)
    level: Annotated[str, Knob(label="Ce qu'elle en fait", choices=LEVELS)] = "connait"

    @field_validator("level")
    @classmethod
    def _level(cls, value: str) -> str:
        if value not in dict(LEVELS):
            raise ValueError(f"niveau inconnu : « {value[:20]} »")
        return value


#: les catégories de départ du port, telles que les réglages les gardent
STARTERS_DEFAULT = tuple(Starter(name=name, icon=icon, color=color, level=level)
                         for name, icon, color, level in STARTERS)


class VaultOptions(BaseModel):
    """Les réglages d'exploitation du coffre."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    history_us: Annotated[int, Knob(
        label="Garder l'historique d'une entrée", group="Historique", lo=30 * DAY, hi=10 * 365 * DAY,
        help="Chaque usage et chaque changement d'une entrée s'y inscrit ; plus ancien, il part.")] = 365 * DAY
    mask_us: Annotated[int, Knob(
        label="Masquer de nouveau une valeur révélée après", group="Révéler", lo=5 * US, hi=5 * 60 * US,
        help="Une valeur révélée ou copiée se masque d'elle-même après ce délai (et le presse-papier se vide, quand "
             "le client le peut).")] = 30 * US
    reveals_per_h: Annotated[int, Knob(
        label="Révéler ou copier, au plus, par heure", group="Révéler", lo=1, hi=500,
        help="Par personne : au-delà, le serveur refuse jusqu'à l'heure suivante.")] = 20
    card_us: Annotated[int, Knob(
        label="Une carte à usage limité vaut", group="Faire passer", lo=HOUR, hi=7 * DAY,
        help="Ce qu'une entrée tendue à quelqu'un qui ne l'a pas en partage reste ouverte (elle se révèle autant de "
             "fois qu'on veut d'ici là) ; la carte du chat de son propriétaire aussi.")] = 24 * HOUR
    sources: Annotated[tuple[str, ...], Knob(
        label="Sources d'import permises", group="Import", choices=SOURCE_CHOICES,
        help="Les fichiers qu'on peut importer dans son coffre.")] = SOURCES
    starters: Annotated[tuple[Starter, ...], Knob(
        label="Les catégories d'un coffre neuf", group="Catégories",
        help="Ce qu'un coffre reçoit à sa première ouverture, avec ce qu'elle fait de chacune ; une catégorie "
             "créée ensuite part à « Le connaît ».")] = STARTERS_DEFAULT

    @field_validator("sources")
    @classmethod
    def _sources(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        unknown = [s for s in value if s not in SOURCES]
        if unknown:
            raise ValueError(f"source inconnue : « {unknown[0][:20]} »")
        return tuple(dict.fromkeys(value))


__all__ = ["SOURCE_CHOICES", "STARTERS_DEFAULT", "Starter", "VaultOptions"]
