"""Revenir sur ce qu'elle pensait d'elle (ADR 0391) : en écrivant son récit intime, elle relit ses notes sur elle à la
lumière de ce qu'elle a vécu, et dit celle qui n'est plus vraie (``self.reconsidered``). Sa mémoire en fait une note
comme les autres : la nouvelle remplace l'ancienne — un changement d'avis —, ou la précise. Sans modèle."""

from __future__ import annotations

from typing import Any

from mika.contracts import memory as c
from mika.contracts import self_ as self_c
from mika.faculties.memory import extraction as x
from mika.faculties.memory.faculty import MEMORY, MemoryState, Reconsideration
from mika.faculties.memory.hearing import items_by_id
from mika.faculties.memory.salience import Item
from mika.faculties.memory.testimonies import target_of, twin_of
from mika.kernel.events import Content, Draft
from mika.kernel.faculty import CatchUp
from mika.kernel.frame import Frame
from mika.kernel.guards import Guard, Superseded


@MEMORY.process("memory.reconsider", wake_on=[self_c.RECONSIDERED], catch_up=CatchUp.ONCE, max_quantum_s=3600)
class Reconsider:
    """Note ce qu'elle a revu d'elle-même ; ce qui ne peut plus l'être (la note a changé depuis) est laissé."""

    def __init__(self) -> None:
        #: les retours déjà vus, notés ou laissés
        self.seen: set[int] = set()

    def next_due(self, state: MemoryState, frame: Frame, last_run: int | None) -> int | None:
        return frame.now if any(r.seq not in self.seen for r in state.reconsidered) else None

    async def run(self, ctx: Any) -> None:
        store = ctx.ports.get("store")
        if store is None:
            return
        pending = [r for r in ctx.state.reconsidered if r.seq not in self.seen]
        texts = store.content([r.text_ref for r in pending])
        was = items_by_id(store, [r.item for r in pending])
        drafts = [d for r in pending
                  if (d := revised(r, was.get(r.item), texts.get(r.text_ref), store)) is not None]
        if drafts:
            try:
                await ctx.emit(*drafts, guard=Guard("sources de la révision", reads=(c.WITHDRAWAL_SEQ,)))
            except Superseded as exc:
                if not exc.changed:
                    raise
                return
        self.seen.update(r.seq for r in pending)


def revised(r: Reconsideration, was: Item | None, text: str | None, store: Any) -> Draft[Any] | None:
    """La note qui prend la place de l'ancienne, de même sorte ; rien si l'ancienne n'est plus la sienne, ou si elle le
    pense déjà."""
    if was is None or not text or target_of(store, r.item, was.knowledge_kind, None, about_self=True) is None:
        return None
    if twin_of(store, text, c.BELIEF, r.about, knowledge_kind=was.knowledge_kind, about_self=True) is not None:
        return None
    # Les personnes concernées commandent l’oubli. Seule la destinataire du récit peut entendre la note.
    return c.BELIEVED.draft(
        text=Content.of(text, level=r.sensitivity), about=r.about, sensitivity=r.sensitivity,
        importance=max(c.DEFINING_IMPORTANCE, was.importance), origin=c.OBSERVED,
        confidence=x.born_confidence(0.9, c.OBSERVED, was.knowledge_kind), sources=r.context, told_by=r.told_by,
        **c.sealed(c.INNER), replaces=r.item, refines=r.refines, about_self=True, durable=True,
        knowledge_kind=was.knowledge_kind, reconsiders=r.seq, dedupe_key=f"revu:{r.seq}")
