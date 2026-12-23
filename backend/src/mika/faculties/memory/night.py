"""La nuit de la mémoire.

- **Repenser** : une pensée restée forte, digérée pendant la nuit, renforce le
  souvenir d'où elle vient (``memory.reinforced``, ADR 0388) — une fois par
  pensée. Elle n'en écrit pas de copie ; sans souvenir d'origine, rien.
- **Trier** : après trois heures de sommeil, une fois par nuit, sans modèle
  (``memory.night_sorted`` ; la relecture de ses lectures l'attend). Un souvenir
  ne se fond plus dans un autre (ADR 0386) : redit, il l'est en d'autres mots,
  et la seule règle sûre — les mêmes mots — n'a jamais servi en vingt-cinq
  nuits. Ce qu'elle a déjà retenu se voit à la relecture (``shown``).
- **Joindre** : au même passage que le tri, les croyances notées deux fois
  parce que deux personnes les ont dites (d'avant les témoignages, ADR 0080)
  — les mêmes mots, sur les mêmes personnes, de même nature (un avis ou une
  hypothèse, du même porteur ; son avis à elle, des mêmes confidents, ADR
  0361), et pas un de ses mensonges — se réunissent
  sans modèle (``memory.joined``) : la plus ancienne garde ; chaque autre
  devient un de ses témoignages.
"""

from __future__ import annotations

import json
from collections import Counter
from typing import Any

from sqlalchemy import func, select

from mika.contracts import attention as attention_c
from mika.contracts import body as body_c
from mika.contracts import memory as c
from mika.faculties.memory.faculty import MEMORY, MemoryState
from mika.faculties.memory.params import params
from mika.faculties.memory.tables import items, keys_json, keys_of
from mika.kernel.clock import local_date_of_night
from mika.kernel.faculty import CatchUp
from mika.kernel.frame import Frame
from mika.vocab.words import same_words

#: au plus tant d'éléments remontés pour retrouver le souvenir d'une pensée, et tant de souvenirs relus pour trouver
#: celui qui cite les mêmes messages
TRACED, CITING_TRIED = 64, 256


@MEMORY.process("memory.reflect", wake_on=[attention_c.DIGESTED, c.REINFORCED],
                catch_up=CatchUp.ONCE, max_quantum_s=3600)
class Reflect:
    """Ce qui pesait encore cette nuit renforce le souvenir d'où ça vient (ADR 0388)."""

    def __init__(self) -> None:
        #: les pensées déjà suivies jusqu'à leur souvenir, ou à rien
        self.traced: set[int] = set()

    def next_due(self, state: MemoryState, frame: Frame, last_run: int | None) -> int | None:
        return frame.now if any(t not in self.traced for t in state.reflections) else None

    async def run(self, ctx: Any) -> None:
        store = ctx.ports.get("store")
        if store is None:
            return
        pending = [t for t in ctx.state.reflections if t not in self.traced]
        back: dict[int, list[int]] = {}
        for thought in pending:
            if (memory := origin_memory(store, thought)) is not None:
                back.setdefault(memory, []).append(thought)
        if back:
            await ctx.emit(*(c.REINFORCED.draft(item=memory, thoughts=tuple(thoughts),
                                                dedupe_key=f"repensé:{memory}:{max(thoughts)}")
                             for memory, thoughts in back.items()))
        self.traced.update(pending)


def origin_memory(store: Any, thought: int) -> int | None:
    """Le souvenir d'où vient une pensée : celui qu'elle cite, de proche en proche ; sinon celui qui a retenu les mêmes
    messages. Une croyance n'en est pas un — y repenser ne la rend pas plus vraie. ``None`` : elle ne vient d'aucun (une
    soirée seule, un titre de sa veille, un échange dont la relecture n'a rien gardé)."""
    frontier, seen, said = {thought}, set[int](), dict[int, int]()
    while frontier and len(seen) < TRACED:
        seen |= frontier
        found = _strongest(store, items().c.id.in_(sorted(frontier)))
        if found is not None:
            return found
        refs: set[int] = set()
        for event in store.get_events(sorted(frontier)):
            data = json.loads(event.data)
            cited = {i for i in (data.get("source"), *(data.get("sources") or ())) if type(i) is int}
            refs |= cited
            if not cited and event.seq != thought:
                said[event.seq] = event.at  # le bout du fil : un message, une de ses répliques
                said |= {i: event.at for i in (data.get("reply_to"),) if type(i) is int}
        frontier = refs - seen
    if not said:
        return None
    t = items()
    rows = store.query_mind(select(t.c.id, t.c.sources).where(
        t.c.kind == c.EPISODE_MEMORY, t.c.status == c.ACTIVE_STATUS, t.c.born_at >= min(said.values()))
        .order_by(t.c.born_at, t.c.id).limit(CITING_TRIED))
    citing = [int(i) for i, sources in rows if {int(k) for k in json.loads(sources or "[]")} & said.keys()]
    return _strongest(store, t.c.id.in_(citing)) if citing else None


def _strongest(store: Any, which: Any) -> int | None:
    """Le plus important de ces souvenirs encore à elle (à égalité, le dernier)."""
    t = items()
    rows = store.query_mind(select(t.c.id).where(t.c.kind == c.EPISODE_MEMORY, t.c.status == c.ACTIVE_STATUS, which)
                            .order_by(t.c.importance.desc(), t.c.id.desc()).limit(1))
    return int(rows[0][0]) if rows else None


@MEMORY.process("memory.night", wake_on=[*body_c.ALL], lane="night", catch_up=CatchUp.ONCE, max_quantum_s=3600)
class Sort:
    def _night(self, state: MemoryState, frame: Frame) -> str | None:
        since = frame.get(body_c.ASLEEP_SINCE)
        if not since:
            return None
        night = local_date_of_night(since, frame.env.tz_of(frame.root), 5).isoformat()
        return None if night == state.sorted_night else night

    def next_due(self, state: MemoryState, frame: Frame, last_run: int | None) -> int | None:
        if self._night(state, frame) is None:
            return None
        p = params(frame.env.params_of("memory", frame.root))
        return max(frame.now, frame.get(body_c.ASLEEP_SINCE) + p.night_after_sleep_us)

    async def run(self, ctx: Any) -> None:
        frame: Frame = ctx.frame
        night = self._night(ctx.state, frame)
        if night is None:
            return
        p = params(frame.env.params_of("memory", frame.root))
        store = ctx.ports.get("store")
        drafts = [c.NIGHT_SORTED.draft(night=night, dedupe_key=f"tri:{night}")]
        pairs = joinable_pairs(store, p) if store is not None else ()
        if pairs:
            drafts.append(c.JOINED.draft(night=night, pairs=pairs, dedupe_key=f"jointure:{night}"))
        await ctx.emit(*drafts)


def joinable_pairs(store: Any, p: Any) -> tuple[tuple[int, int], ...]:
    """Les croyances notées deux fois parce que deux personnes les ont dites (d'avant les témoignages, ADR 0080) :
    les mêmes mots, sur les mêmes personnes, de même nature — un avis ou une hypothèse, du même porteur — et pas un
    de ses mensonges. Son avis sur quelqu'un ne se joint qu'à son avis, de la même origine et des mêmes confidents
    (``envelope``, ADR 0361) : une jointure ne le rouvre jamais. La plus ancienne garde ; chaque autre devient un de
    ses témoignages.

    La base ne groupe que par l'empreinte (une clé) ; les listes des personnes et la nature, des textes longs que
    MariaDB ne grouperait que par leur début (``max_sort_length``), se comparent ici en entier."""
    t = items()
    active = (t.c.kind == c.BELIEF, t.c.status == c.ACTIVE_STATUS)
    twice = select(t.c.fingerprint).where(*active).group_by(t.c.fingerprint).having(func.count() > 1)
    found = [(int(i), text, about, nature, int(int(own) > 0), holder, origin, mark, envelope(origin, told))
             for i, text, about, nature, own, holder, origin, mark, told in store.query_mind(
                 select(t.c.id, t.c.text, t.c.about, t.c.knowledge_kind, t.c.about_self, t.c.holder, t.c.origin,
                        t.c.fingerprint, t.c.told_by).where(*active, t.c.fingerprint.in_(twice)).order_by(t.c.id))]
    groups = Counter((mark, about, nature, mine, env) for _i, _t, about, nature, mine, _h, _o, mark, env in found)
    rows = [(*r[:7], r[8]) for r in found if groups[(r[7], r[2], r[3], r[4], r[8])] > 1]
    kept: list[tuple[int, str, str, str, int, str | None, str]] = []
    out: list[tuple[int, int]] = []
    for item, text, about, nature, mine, holder, origin, env in rows:
        if len(out) >= p.night_max_joins:
            break
        if origin == c.LIED:
            continue
        keep = next((k for k, t, a, n, m, h, e in kept if a == about and n == nature and m == mine and e == env
                     and (nature == "claim" or (h or None) == (holder or None)) and same_words(t, text)), None)
        if keep is None:
            kept.append((int(item), str(text), str(about), str(nature), int(mine), holder, env))
        else:
            out.append((keep, int(item)))
    return tuple(out)


def envelope(origin: str | None, told_by: Any) -> str:
    """Ce qu'une croyance doit partager avec une autre pour s'y joindre, au-delà des mots : rien pour ce qu'on lui a
    appris ; pour son avis sur quelqu'un, son origine et ses confidents (ADR 0361)."""
    return f"{origin}:{keys_json(keys_of(told_by))}" if origin in c.OWN else ""
