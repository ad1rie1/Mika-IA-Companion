"""Reprendre un passage sans refaire l'histoire des messages déjà traités (ADR 0411)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from sqlalchemy import or_, select

from mika.contracts import memory as c
from mika.faculties.memory import tables as tb
from mika.faculties.memory.conversation import Conversation
from mika.kernel.events import Draft
from mika.kernel.guards import Guard, Superseded
from mika.ports.sql import json_has
from mika.vocab.privacy import Sensitivity


async def record_retry(ctx: Any, drafts: Sequence[Draft[Any]], *, thread: bool) -> None:
    """Un retrait ou un remplacement en cours de lecture laisse la file décider du prochain passage."""
    reads = (c.WITHDRAWAL_SEQ, c.DEFERRED_SEQ)
    if thread:
        reads += (c.CHECKPOINT,)
    try:
        await ctx.emit(*drafts, guard=Guard("reprise", reads=reads))
    except Superseded as exc:
        if not exc.changed:
            raise


@dataclass
class Prior:
    """Les sources font foi même si la deuxième lecture emploie d'autres mots.

    On ne consulte les sources qu'à la reprise. La projection survit à la sortie d'un retour de l'index récent.
    """

    closed: set[int] = field(default_factory=set)
    accepted: dict[int, set[int]] = field(default_factory=dict)
    memories: set[int] = field(default_factory=set)

    @classmethod
    def of(cls, store: Any, conv: Conversation, pending: Sequence[Draft[Any]]) -> Prior:
        prior = cls()
        ids = set(conv.seqs)
        if conv.previous:
            ids.add(conv.previous.seq)
        closing = {d.data.item for d in pending if d.type in (c.REINFORCED, c.ATTESTED) and c.closes(d.data)}
        t = tb.items().c
        # Les droits d'un témoignage ne sont pas forcément ceux de la croyance commune.
        tt = tb.testimonies().c
        for chunk in tb.batches(sorted(ids)):
            rows = store.query_mind(select(t.id, t.kind, t.sources, t.status, t.secret, t.sensitivity,
                                           t.constraints, t.internal_only)
                                    .where(or_(*(json_has(t.sources, i) for i in chunk))))
            for item, kind, raw, status, secret, level, constraints, internal in rows:
                used = ids.intersection(map(int, tb.keys_of(raw)))
                prior.accepted[item] = used
                if kind == c.EPISODE_MEMORY:
                    prior.memories.update(used)
                if (item in closing or status in c.FORMER_STATUSES or secret or internal
                        or level >= Sensitivity.CONFIDENCE or tb.keys_of(constraints)):
                    prior.closed.update(used)
            for raw, in store.query_mind(select(tt.sources).where(
                    or_(tt.secret > 0, tt.sensitivity >= int(Sensitivity.CONFIDENCE)),
                    or_(*(json_has(tt.sources, i) for i in chunk)))):
                prior.closed.update(ids.intersection(map(int, tb.keys_of(raw))))
        return prior

    def readable(self, conv: Conversation) -> Conversation | None:
        """Laisser la place des messages retirés pour ne pas fabriquer de nouvelles paires consécutives."""
        if not self.closed:
            return conv
        lines = tuple(replace(line, text="", unkept=True, pieces=()) if line.seq in self.closed else line
                      for line in conv.lines)
        if not any(line.person and not line.unkept for line in lines):
            return None
        prev = conv.previous
        return replace(conv, lines=lines, previous=None if prev and prev.seq in self.closed else prev)

    def missing(self, drafts: Sequence[Draft[Any]]) -> list[Draft[Any]]:
        """Une nouvelle restriction reste possible. Un même échange n'ajoute pas une deuxième expérience."""
        out = []
        for d in drafts:
            data = d.data
            sources = set(getattr(data, "sources", ()))
            if sources & self.closed:
                continue
            if d.type in (c.REMEMBERED, c.REINFORCED) and data.exchange and set(data.exchange) <= self.memories:
                # Ajouter du contexte à la citation ne rend pas la réaction nouvelle.
                continue
            if d.type in (c.REINFORCED, c.ATTESTED) and sources and sources <= self.accepted.get(data.item, set()):
                if data.restricts:
                    out.append(d)
                elif c.closes(data):
                    # Une discrétion reconnue seulement à la reprise ferme sans redire ni renforcer.
                    out.append(d.type.draft(item=data.item, restricts=True, told_by=data.told_by,
                                           sensitivity=data.sensitivity, **c.sealed(data.secret_from)))
                continue
            if d.type == c.REMEMBERED and sources and sources <= self.memories:
                continue
            out.append(d)
        return out
