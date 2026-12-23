"""Ce que la base du bastion vérifie avant de ranger, commun à ses deux parts (``store.py`` : les machines ;
``relays.py`` : les relais, ADR 0392) : un texte borné et sans caractère de contrôle, un niveau, qui agit, à qui, une
clé pour le code libre."""

from __future__ import annotations

import re
from collections.abc import Collection
from typing import Any

from mika.adapters.bastion.models import PERSON
from mika.ports.bastion import FORGOTTEN, KEY_MAX, LEVEL_RANK, BastionError, person_key, slug_of, valid_key
from mika.vocab.access import SELF

#: un caractère de contrôle (C0, DEL, C1) ; dans un texte de plusieurs lignes, le saut de ligne et la tabulation passent
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_CONTROL_IN_LINES = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def counted(result: Any) -> int:
    """Combien de lignes une requête a touchées."""
    return int(getattr(result, "rowcount", 0) or 0)


def kept_text(value: str | None, limit: int, what: str, *, required: bool = False, lines: bool = False) -> str:
    """Un texte rangé : borné, sans caractère de contrôle (une séquence d'échappement dans un nom réécrirait le
    terminal d'un autre) ; ``lines`` : les sauts de ligne et les tabulations y restent permis."""
    value = (value or "").strip()
    if required and not value:
        raise BastionError(f"{what} vide")
    if len(value) > limit:
        raise BastionError(f"{what} trop long ({len(value)} caractères, au plus {limit})")
    if (_CONTROL_IN_LINES if lines else CONTROL).search(value):
        raise BastionError(f"{what} : un caractère de contrôle n'y a pas sa place")
    return value


def printable(text: str, limit: int) -> str:
    """Ce qu'une machine dit d'elle-même : ses caractères imprimables, borné."""
    return "".join(ch for ch in text.strip() if ch.isprintable())[:limit]


def known_level(level: str) -> str:
    if level not in LEVEL_RANK:
        raise BastionError(f"niveau inconnu : « {str(level)[:20]} »")
    return level


def actor_key(who: str) -> str:
    """Qui agit, tel qu'on le range : elle (``HER``), une personne (sa clé), une personne oubliée."""
    key = person_key(who or "")
    if not key or len(key) > PERSON:
        raise BastionError("qui agit : illisible")
    return key


def owner_key(owner: str) -> str:
    """À qui : la clé d'une personne, jamais elle ni une personne oubliée."""
    key = person_key(owner or "")
    if not key or key in (SELF, FORGOTTEN) or len(key) > PERSON:
        raise BastionError("propriétaire illisible")
    return key


def free_key(taken: Collection[str], wanted: str, name: str, fallback: str) -> str:
    """Une clé pour le code libre chez son propriétaire (``taken`` : les siennes) : celle demandée, sinon tirée du nom
    (``fallback`` s'il n'en donne aucune), numérotée si elle sert déjà."""
    if wanted.strip():
        key = wanted.strip().lower()
        if not valid_key(key):
            raise BastionError("clé pour le code : des minuscules, des chiffres, - et _, 60 caractères au plus")
        if key in taken:
            raise BastionError(f"la clé « {key} » sert déjà chez ce propriétaire")
        return key
    base = slug_of(name) or fallback
    key, n = base, 2
    while key in taken:
        suffix = f"-{n}"
        key, n = base[:KEY_MAX - len(suffix)] + suffix, n + 1
    return key


__all__ = ["CONTROL", "actor_key", "counted", "free_key", "kept_text", "known_level", "owner_key", "printable"]
