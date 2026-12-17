"""Le profil du modèle libre. Les noms et les indices du JSON sont ceux de ProfilMika dans Multiverse.

Les quatre emplacements sont privés à la console. L'apparence affichée par le chat est une copie
indépendante : modifier ou vider un emplacement ne change rien au personnage déjà en ligne.
"""

from __future__ import annotations

from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

# Les 21 segments réglables dans Anatomie.Os. Les indices 115 et 116 sont attachés au bassin.
SEGMENTS = frozenset({1, 2, 4, 5, 7, 9, 10, 58, 59, 60, 77, 78, 79, 95, 102, 103, 105, 112, 113, 115, 116})
TISSUES = 117
Fraction = Annotated[float, Field(ge=0, le=1)]
Delta = Annotated[float, Field(ge=-1, le=1)]


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Aspect(_Record):
    """Les indices des palettes et les déformations du visage (Apparence.Borner)."""

    taille: float = Field(ge=.88, le=1.12)
    ovale: Delta
    ouverture: Delta
    ecart: Delta
    longueur: Fraction
    teint: int = Field(ge=0, le=5)
    iris: int = Field(ge=0, le=5)
    cheveux: int = Field(ge=0, le=11)
    parure: int = Field(ge=0, le=4)
    veste: int = Field(ge=0, le=11)
    motif: int = Field(ge=0, le=3)
    jupe: int = Field(ge=0, le=3)
    taches: bool
    ensemble: int = Field(ge=0, le=3)
    coloris: int = Field(ge=0, le=5)
    coiffure: int = Field(ge=0, le=5)
    nez: int = Field(ge=0, le=5)
    sourire: int = Field(ge=0, le=5)
    projectionNez: Delta
    largeurNez: Delta
    intensiteSourire: Fraction
    inverserSourire: bool


class Tissue(_Record):
    volume: float = Field(ge=0, le=1.58)
    graisse: Fraction
    muscle: Fraction
    souplesse: Fraction
    facteurMasse: float = Field(ge=0, le=2)
    hauteur: float = Field(ge=-.010, le=.010)


class Profile(_Record):
    tissus: list[Tissue] = Field(min_length=TISSUES, max_length=TISSUES)
    cheveux: float = Field(ge=.05, le=.40)
    liberte: Fraction
    ecartPoitrine: float = Field(ge=-.024, le=.024)
    aspect: Aspect

    @model_validator(mode="after")
    def segments(self) -> Self:
        for i, t in enumerate(self.tissus):
            if i not in SEGMENTS:
                if any((t.volume, t.graisse, t.muscle, t.souplesse, t.facteurMasse, t.hauteur)):
                    raise ValueError(f"Le segment inutilisé {i} doit rester à zéro.")
            # La somme de deux flottants 32 bits de l'atelier peut dépasser 1 d'un arrondi.
            elif t.volume < .68 or t.facteurMasse < .5 or t.muscle + t.graisse > 1.0000001:
                raise ValueError(f"Le segment {i} dépasse les limites du modèle.")
        return self


class Appearances(_Record):
    """Une seule écriture pour le profil actif et les quatre réserves. Une révision évite les écrasements."""

    version: int = Field(ge=1, le=1)
    active: Profile | None
    slots: list[Profile | None] = Field(min_length=4, max_length=4)
    revision: int = Field(ge=0)

    @classmethod
    def empty(cls) -> Self:
        return cls(version=1, active=None, slots=[None] * 4, revision=0)
