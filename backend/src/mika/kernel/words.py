"""Ce que le serveur dit, et ce qu'une personne a écrit (ADR 0381).

Le moteur écrit en français. Un client peut s'afficher dans une autre langue (``MIKA_LANGUAGE``, ADR 0380) : à la sortie
vers lui, les mots du serveur sont traduits, et jamais ceux d'une personne — un projet nommé « Fichiers » garde son nom.
Une réponse de l'API dit lesquels sont lesquels :

- la clé suffit le plus souvent (``SERVER_KEYS`` : un libellé, une aide, un refus) ;
- ``words(…)`` marque les mots du serveur sous une autre clé (le titre d'un groupe de réglages) ;
- ``theirs(…)`` marque le texte d'une personne sous une de ces clés-là (le libellé qu'elle a donné à un jeton).

Les deux rendent un texte ordinaire : rien ne change pour qui ne traduit pas."""

from __future__ import annotations

import re
from typing import Any, overload

#: les clés dont la valeur est toujours un texte du serveur — et, sous elles, les textes d'une table (un message par champ)
SERVER_KEYS = re.compile(r"(?:\w+_)?(?:label|words|message|error|help|why)|fields|labels")


class Words(str):
    """Un texte du serveur, à traduire pour un client."""

    __slots__ = ()


class Theirs(str):
    """Un texte d'une personne, qui ne se traduit jamais."""

    __slots__ = ()


class TheirsDict(dict[str, Any]):
    """Tout ce qu'un objet porte vient d'une personne, ou d'une app qu'elle a fait écrire."""


class TheirsList(list[Any]):
    """De même, une liste."""


def words(text: str) -> Words:
    """Ce texte est du serveur."""
    return Words(text)


@overload
def theirs(value: str) -> str: ...
@overload
def theirs(value: dict[str, Any]) -> dict[str, Any]: ...
@overload
def theirs(value: list[Any]) -> list[Any]: ...


def theirs(value: Any) -> Any:
    """Ce texte, ou tout ce que porte cet objet ou cette liste, vient d'une personne."""
    if isinstance(value, dict):
        return TheirsDict(value)
    return TheirsList(value) if isinstance(value, list) else Theirs(value)
