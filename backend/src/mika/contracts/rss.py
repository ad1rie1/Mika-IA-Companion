"""Contrat du plugin ``rss`` : ce qu'elle remarque dans ses flux.

Un titre remarqué est un **signal** : l'attention le dose et l'habitue — le
quarantième titre du jour n'est plus un événement. Un titre qui touche ses
centres d'intérêt peut devenir une curiosité, et une curiosité, une
exploration (« en savoir plus »).

En relevant ses flux, elle pense aussi à ses amies : un titre qui touche ce
qu'une amie ou une proche lui a dit aimer (sa fiche, ``social.interests_ref``)
devient quelque chose à **lui** montrer (``THOUGHT_OF``) — jamais à une autre,
jamais en salon. Ce n'est pas un signal pour son attention : ça ne la touche
pas elle, ça la fait penser à quelqu'un.
"""

from __future__ import annotations

from dataclasses import dataclass

from mika.contracts import memory as memory_c
from mika.contracts.attention import Signal
from mika.kernel.events import Content, Payload, event_type
from mika.kernel.facts import FactFamily, FactKey

OWNER = "rss"
ENTRY = "entry"
#: Raison de preuve d'initiative : un titre qui lui a fait penser à cette personne (une petite envie de le lui
#: montrer, seulement quand l'envie de compagnie est déjà là).
FOR_FRIEND = "rss_for"


class EntryNoticed(Signal):
    entry: str
    feed: str
    #: les centres d'intérêt qu'il touche (leurs clés, ``self.interests``) : ce qu'elle remarque les nourrit (ADR 0089)
    touches: tuple[str, ...] = ()


class ThoughtOf(Payload):
    """Un titre lui a fait penser à une amie : il touche ce que cette personne lui a dit aimer. Le titre est
    gardé pour elle seule (``subjects``) : l'oubli de la personne l'efface."""

    entry: str
    person: str
    score: float
    feed: str
    summary: Content


NOTICED = event_type("rss.noticed", OWNER, EntryNoticed, public=True, content=("summary",))
THOUGHT_OF = event_type("rss.thought_of", OWNER, ThoughtOf, content=("summary",), subjects=("person",))
#: ce qu'elle a lu d'un flux (ADR 0085) : un article ouvert (``rss_read``), ou le chapeau du titre qui l'a le plus
#: intéressée à un relevé — la forme commune des lectures (``memory.Reading``) ; la nuit en garde ce qui compte. Lu
#: en conversation, pour quelqu'un : ``asked_by``, son sujet (ADR 0110)
READ = event_type("rss.read", OWNER, memory_c.Reading, public=True, content=("title", "excerpt"),
                  subjects=("asked_by",))
ALL = (NOTICED, THOUGHT_OF, READ)


@dataclass(frozen=True, slots=True)
class Headline:
    entry: str
    feed: str
    pertinence: float
    at: int
    summary_ref: str


#: Les titres remarqués encore sous ses yeux, les plus récents d'abord.
HEADLINES = FactKey("rss.headlines", type=tuple, time_varying=True)
#: ``FOR_PERSON(personne)`` : les titres qui lui ont fait penser à cette personne (``Headline``), les plus récents
#: d'abord — leur résumé est la copie gardée pour elle.
FOR_PERSON = FactFamily("rss.for_person", arg=str, type=tuple)
