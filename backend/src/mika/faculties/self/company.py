"""Devant qui ce qu'elle a écrit pour elle peut lui revenir : une seule règle pour son journal intime (ADR 0372) et son
récit intime (ADR 0391). Sans section ni réducteur."""

from __future__ import annotations

from collections.abc import Sequence

from mika.contracts import identity as identity_c
from mika.kernel.frame import Audience, Frame
from mika.vocab.lineage import Lineage, admits, known_to


def listener(frame: Frame) -> str | None:
    """La personne à qui elle parle dans cet épisode ; ``None`` : personne."""
    ep = frame.episode
    return frame.get(identity_c.PERSON(ep.target)) if ep is not None and ep.target else None


def private_owner(frame: Frame, keeper: str) -> bool:
    """Un tête-à-tête personnel avec la propriétaire concernée, hors salon et hors travail."""
    ep, aud = frame.episode, frame.audience
    return bool(keeper and ep and ep.target and aud and aud.owner and not aud.public
                and not aud.room and aud.private_ok and aud.person == keeper
                and not any(ep.attrs.get(k) for k in ("room", "mode", "strand")))


def says(lineage: Lineage, person: str | None, aud: Audience | None, frame: Frame) -> bool:
    """Ses sources permettent-elles de le dire devant cette audience ?"""
    if aud is None:
        return False
    resolve, presumed = identity_c.resolvers(frame.get)
    return admits(lineage, person, aud, resolve=resolve, presumed=presumed).ok


def already_knows(lineage: Lineage, about: Sequence[str], person: str | None, aud: Audience | None,
                  frame: Frame) -> bool:
    """En privé, la personne sait-elle déjà tout ce que le texte reprend — et ses sources permettent-elles encore de le
    dire là ? Qui le lui a dit tranche, pas la liste de ceux dont il parle."""
    if person is None or aud is None or not aud.private_ok:
        return False
    resolve, _ = identity_c.resolvers(frame.get)
    return known_to(lineage, about, person, resolve=resolve) and says(lineage, person, aud, frame)
