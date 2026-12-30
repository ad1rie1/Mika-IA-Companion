"""Contrat d'``expression`` : la balise déclarée, telle qu'un énoncé la porte ;
le murmure, tel que son épisode le dit."""

from __future__ import annotations

from dataclasses import dataclass

from mika.kernel.events import Payload, event_type

OWNER = "expression"

#: Référence du sujet retrouvé dans la parole finale. Vide si la conversation a bifurqué.
ADDRESSED = "addressed"
#: Bornes du passage où elle estime avoir raconté sa découverte. Le texte reste dans la parole effaçable.
TOLD = "told"


def passage(text: str, bounds: str) -> str:
    """Retrouver une citation exacte dans les mots d'origine. Une annotation illisible n'atteste rien."""
    start, _, stop = bounds.partition(":")
    if not start.isdecimal() or not stop.isdecimal():
        return ""
    try:
        begin, end = int(start), int(stop)
    except ValueError:  # conversion refusée pour une suite de chiffres démesurée
        return ""
    return text[begin:end] if begin < end <= len(text) else ""


class HandedOver(Payload):
    """Le transport a accepté cette parole. Aucune présomption de lecture."""

    utterance: int
    #: Vide si les mots transmis n'attestent aucun sujet précis.
    subject: str = ""


#: Seule une comparaison effectivement relue à la rédaction appelle la garde de son fil.
EXCHANGE_PROVENANCE = "private_exchange"


@dataclass(frozen=True, slots=True)
class LastTurn:
    """Repères du dernier message reçu. La chronologie ne dit rien de ce qui a compté pour la personne."""
    at: int
    after_initiative: int = 0
    answered_at: int = 0


@dataclass(frozen=True, slots=True)
class Openings:
    """Le fil privé relu une fois pour la forme de ses messages et pour leur contenu."""
    said: tuple[str, ...] = ()
    opens: bool = False
    refrain: str = ""
    #: Dernière intervention de la personne ou parole prise en charge dans ce fil.
    through: int = 0
    #: Paroles de Mika acceptées par le canal, avec l'heure de leur rédaction.
    shared: tuple[tuple[int, str], ...] = ()
    received: LastTurn | None = None


HANDED_OVER = event_type("expression.handed_over", OWNER, HandedOver, public=True)


#: Clé d'annotation d'un énoncé : ``"sad:0.800"``, ou ses facettes ``"sad:0.600,anxious:0.300"``
#: (``vocab.affect.Declared``, ADR 0093).
EMOTION_ANNOTATION = "emotion"
#: Clé d'annotation d'une réponse : ce que le modèle a lu de la personne qui lui écrit — ses facettes, son geste
#: envers elle, un événement grave (``vocab.reading.Reading``, sa balise ``[EN_FACE: …]``, ADR 0093). Absente : il
#: n'a rien déclaré, rien ne se lit.
READING_ANNOTATION = "their_feeling"
#: Un nom hors des 30 (compté, jamais une impulsion).
UNKNOWN_EMOTION_ANNOTATION = "emotion_unknown"
#: Clé d'annotation d'un énoncé qui pose une question (``"1"``) : on en attend la réponse.
QUESTION_ANNOTATION = "question"
#: Clé d'annotation d'un énoncé où elle a menti (sa marque ``[MENSONGE]``, retirée du texte) : ``"début:fin"``, le
#: passage faux dans le texte livré. Jamais ce qu'elle cachait : la marque peut le dire, l'annotation ne le garde pas
#: (un texte hors ``Content`` survivrait à l'oubli).
LIE_ANNOTATION = "lie"

#: La raison d'un épisode de murmure : ``"murmure:<adresse>"`` — l'adresse de la personne à qui elle
#: s'apprête à écrire (le murmure lui-même ne s'adresse à personne : il se montre sur ses écrans à elle).
MURMUR = "murmure"
#: … ou ``"murmure-sans-suite:<adresse>"`` : elle y pense, puis se ravise — l'initiative ne suit pas.
MURMUR_ADRIFT = "murmure-sans-suite"
