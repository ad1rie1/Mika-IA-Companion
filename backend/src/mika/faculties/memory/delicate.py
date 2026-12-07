"""Les sujets délicats, à la porte (ADR 0099).

Ce qu'elle sait d'une personne et qui touche un de ses sujets délicats (son portrait : « sa rupture », « sa santé »)
est une confidence, quoi qu'en ait dit la consolidation. Le rappel le recalculait seul, à chaque tour ; ses pensées
(une croyance révisée), ses buts, son journal lisaient la porte de la mémoire et n'en savaient rien. Ce processus le
pose dans la mémoire même (``memory.delicate``) : les nouveaux éléments à leur arrivée, tous ceux d'une personne quand
son portrait change, ou quand le registre lui relie une clé de plus (ADR 0351 : ce qu'on lui a dit sous un nom
qu'on vient de relier à elle se relit d'après ses sujets à elle). Jamais abaissé : un sujet que le portrait ne dit
plus ne rouvre rien, une clé détachée non plus.

Ce module porte la règle et le processus : ``sensitivity_of`` (et ce qu'elle lit : ``touches``, ``person_of``,
``delicate_topics``) dit quand un élément devient une confidence ; le rappel (``recall.py``) la lit à chaque tour,
``memory.delicate`` la pose dans la mémoire.
"""

from __future__ import annotations

import functools
from typing import Any

from sqlalchemy import bindparam, select

from mika.contracts import identity as identity_c
from mika.contracts import memory as c
from mika.contracts import social as social_c
from mika.faculties.memory.faculty import MEMORY
from mika.faculties.memory.salience import Item
from mika.faculties.memory.tables import about, handle_key, items
from mika.kernel.codec import h64
from mika.kernel.faculty import CatchUp
from mika.kernel.frame import Frame
from mika.ports.sql import Prepared, alias_of
from mika.vocab.people import is_known_only
from mika.vocab.privacy import Sensitivity
from mika.vocab.words import stems


def touches(text: str, topics: tuple[str, ...]) -> bool:
    """Le texte touche-t-il un de ces sujets (radicaux communs) ?"""
    if not topics:
        return False
    have = stems(text)
    return any(stems(topic) & have for topic in topics)


def person_of(frame: Frame, key: str) -> str:
    """La personne dont les sujets délicats protègent ce qui est dit sous cette clé : elle-même ; pour une clé de
    sa mémoire, la personne qui lui parle à qui on l'a reliée dans le registre (ADR 0351 : un nom raconté, mais aussi
    un expéditeur d'un téléphone — relier ne fait ici que protéger davantage) ; pour une mention, celle qu'on présume
    (ADR 0075 : une présomption ne protège pas moins) — vide sinon."""
    if not is_known_only(key):
        return key
    known = frame.get(identity_c.KNOWN(key)) or key
    if not is_known_only(known):
        return known
    _resolve, presumed = identity_c.resolvers(frame.get)
    return presumed(key) if key.startswith("name:") else key


def delicate_topics(frame: Frame, person: str, store: Any = None) -> tuple[str, ...]:
    """Les sujets délicats d'une personne (son portrait) ; ceux d'un profil récent sont gardés à part (``store``)."""
    topics = tuple(frame.get(social_c.SENSITIVE(person)))
    ref = frame.get(social_c.SENSITIVE_REF(person)) if store is not None else ""
    if ref:
        topics += tuple(t.strip() for t in (store.content([ref]).get(ref) or "").splitlines() if t.strip())
    return topics


def sensitivity_of(frame: Frame, item: Item, interlocutor: str | None, store: Any = None) -> int:
    """Un souvenir qui touche un sujet délicat d'une autre personne concernée
    devient une confidence, quoi qu'en ait dit la consolidation (la porte le dit aussi aux autres facultés :
    ``memory.delicate``, ADR 0099). Les sujets délicats d'un profil récent sont gardés à part (``store``)."""
    level = item.sensitivity
    for other in item.about:
        if other == interlocutor:
            continue
        other = person_of(frame, other)
        if other and touches(item.text, delicate_topics(frame, other, store)):
            return max(level, int(Sensitivity.CONFIDENCE))
    return level


#: les éléments examinés au plus par passage (les plus récents d'abord)
BATCH = 2000


@MEMORY.process("memory.delicate", wake_on=[c.REMEMBERED, c.BELIEVED, c.ATTESTED, c.EVENT_NOTED,
                                           social_c.PROFILE_REVISED, identity_c.NAME_BOUND, identity_c.LINKED],
                catch_up=CatchUp.ONCE, max_quantum_s=3600)
class Delicate:
    def __init__(self) -> None:
        #: le dernier élément examiné ; ce d'après quoi chaque personne a été relue : son portrait (ses sujets
        #: délicats) et ses clés dans le registre (une clé reliée depuis n'a pas été lue d'après ses sujets)
        self.items_upto = 0
        self.portraits: dict[str, tuple[Any, ...]] = {}

    def next_due(self, state: Any, frame: Frame, last_run: int | None) -> int | None:
        return frame.now if frame.seq > self.items_upto else None

    async def run(self, ctx: Any) -> None:
        frame: Frame = ctx.frame
        store = ctx.ports.get("store")
        upto, self.items_upto = self.items_upto, frame.seq
        if store is None:
            return
        found: dict[str, set[int]] = {}
        topics: dict[str, tuple[str, ...]] = {}

        def examine(rows: Any) -> None:
            for key, item, text in rows:
                person = person_of(frame, str(key))
                if not person:
                    continue
                if person not in topics:
                    topics[person] = delicate_topics(frame, person, store)
                if touches(str(text or ""), topics[person]):
                    found.setdefault(person, set()).add(int(item))

        recent, of_people = _queries()
        # ce qui vient d'arriver, de qui que ce soit (jamais toute la mémoire à chaque passage)
        examine(store.query_mind(recent, {"upto": upto}))
        # et tout ce qui concerne une personne dont le portrait a changé (ses adresses comprises), ou à qui le
        # registre a relié une clé de plus
        for person in frame.get(social_c.DELICATE_PEOPLE) or ():
            portrait = (tuple(frame.get(social_c.SENSITIVE(person))), frame.get(social_c.SENSITIVE_REF(person)))
            keys = sorted({handle_key(k) for k in frame.get(identity_c.KEYS(person))})
            read = (*portrait, tuple(keys))
            if self.portraits.get(person) == read:
                continue
            self.portraits[person] = read
            if any(portrait):  # sans sujet délicat, il n'y a rien à relire
                examine(store.query_mind(of_people, {"keys": keys}))
        drafts = [c.DELICATE.draft(person=person, items=tuple(sorted(ids)), level=int(Sensitivity.CONFIDENCE),
                                   dedupe_key=f"délicat:{person}:{h64(*sorted(ids))}")
                  for person, ids in sorted(found.items())]
        if drafts:
            await ctx.emit(*drafts)


@functools.cache
def _queries() -> tuple[Prepared, Prepared]:
    """Les deux lectures du processus, préparées une fois (il passe à chaque élément retenu) : ce qui est arrivé depuis
    ``upto``, et ce qui concerne ces adresses — les plus récents d'abord, départagés par la personne (un lot coupé
    l'est au même endroit sur les deux moteurs)."""
    a, i = alias_of(about(), "a"), alias_of(items(), "i")
    base = (select(a.c.person, i.c.id, i.c.text).select_from(a.join(i, i.c.id == a.c.item))
            .where(i.c.status.in_((c.ACTIVE_STATUS, c.PENDING_STATUS)), i.c.sensitivity < int(Sensitivity.CONFIDENCE))
            .order_by(i.c.id.desc(), a.c.person).limit(BATCH))
    return (Prepared(base.where(i.c.id > bindparam("upto"))),
            Prepared(base.where(a.c.person.in_(bindparam("keys", expanding=True)))))
