"""Les réglages d'exploitation du bastion (ADR 0331, 0333, 0334) : ce que l'opérateur règle pour toutes les machines du
serveur, dans la console (Outils › Serveurs › Paramètres) — ce qui est gardé (les sessions et leurs commandes, un an ;
les écrans, 90 jours : l'entretien les honore), la liste de départ des commandes sensibles (un motif par ligne : chaque
machine en part, son propriétaire y ajoute ou en retire), le réseau local par la route serveur (réservé aux
opérateurs, ouvert à tous les comptes, fermé à tous).

Leur forme seule : ``settings.py`` les range par la porte des réglages (``BastionSettings.options``), l'API par
personne, la console et le câblage les lisent. Aucun secret.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from mika.contracts.bastion import (
    DEFAULT_START,
    LOCAL_MODES,
    LOCAL_OPERATORS,
    START_LINE_MAX,
    START_MAX,
    StartList,
    start_of,
)
from mika.kernel.clock import DAY
from mika.kernel.forms import Knob
from mika.ports.bastion import SCREENS_KEEP_US, SESSIONS_KEEP_US

#: ce qu'on garde des sessions et de leurs commandes, des écrans : un choix, et sa durée en jours
KEEP_SESSIONS = (("3mois", "3 mois"), ("6mois", "6 mois"), ("1an", "1 an"), ("2ans", "2 ans"))
KEEP_SCREENS = (("30j", "30 jours"), ("90j", "90 jours"), ("180j", "180 jours"), ("1an", "1 an"))
KEEP_DAYS = {"3mois": 91, "6mois": 182, "1an": 365, "2ans": 730, "30j": 30, "90j": 90, "180j": 180}


class BastionOptions(BaseModel):
    """Les réglages d'exploitation du bastion, pour toutes les machines du serveur."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    sessions: Annotated[str, Knob(
        label="Garder les sessions et les commandes", group="Ce qui est gardé", choices=KEEP_SESSIONS,
        help="Au-delà, une ligne s'efface ; ce qu'elle en a retenu reste dans sa mémoire, en résumé.")] = "1an"
    screens: Annotated[str, Knob(
        label="Garder les écrans enregistrés", group="Ce qui est gardé", choices=KEEP_SCREENS,
        help="L'écran d'un terminal, compressé, dans le dossier de données (sous bastion/). Au-delà, la session "
             "reste, sans son écran.")] = "90j"
    start: Annotated[tuple[str, ...], Knob(
        label="La liste de départ, un motif par ligne", group="Commandes sensibles", widget="lines",
        help="Un motif par ligne ; une commande qui le contient est sensible. Changer la liste vaut pour toutes les "
             "machines, sauf ce que leur propriétaire y a changé.")] = DEFAULT_START
    local: Annotated[str, Knob(
        label="Une adresse locale, par la route serveur", group="Réseau local", choices=LOCAL_MODES,
        help="« Ouverte à tous les comptes » laisse chacun joindre le réseau du serveur depuis son terminal ; le "
             "serveur lui-même reste aux opérateurs.")] = LOCAL_OPERATORS

    @field_validator("start")
    @classmethod
    def _start(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        lines = tuple(dict.fromkeys(" ".join(str(x).split()) for x in value if str(x).strip()))
        if len(lines) > START_MAX:
            raise ValueError(f"au plus {START_MAX} motifs dans la liste de départ")
        long = next((x for x in lines if len(x) > START_LINE_MAX), "")
        if long:
            raise ValueError(f"« {long[:40]}… » : {START_LINE_MAX} caractères au plus par motif")
        return lines

    @model_validator(mode="after")
    def _keep(self) -> BastionOptions:
        if self.sessions not in dict(KEEP_SESSIONS) or self.screens not in dict(KEEP_SCREENS):
            raise ValueError("une durée de garde inconnue")
        if self.local not in dict(LOCAL_MODES):
            raise ValueError(f"réseau local : « {self.local[:20]} » inconnu")
        if KEEP_DAYS[self.screens] > KEEP_DAYS[self.sessions]:
            raise ValueError("Un écran ne se garde pas plus longtemps que sa session.")
        return self

    @property
    def sessions_us(self) -> int:
        return KEEP_DAYS.get(self.sessions, SESSIONS_KEEP_US // DAY) * DAY

    @property
    def screens_us(self) -> int:
        return KEEP_DAYS.get(self.screens, SCREENS_KEEP_US // DAY) * DAY

    def start_list(self) -> StartList:
        """La liste de départ, lue contre la liste par défaut (``contracts/bastion.py::start_of``)."""
        return start_of(self.start)


__all__ = ["KEEP_DAYS", "KEEP_SCREENS", "KEEP_SESSIONS", "BastionOptions"]
