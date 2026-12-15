"""Avis facultatif entre deux possibilités déjà classées par l'arbitre."""

import asyncio
import math
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from mika.kernel.arbitration import Row

Judge = Callable[[str, str], Awaitable[float]]


@dataclass(frozen=True, slots=True)
class Advice:
    status: str
    proposal: Row | None = None
    score: float | None = None


async def consult(
    rows: Sequence[Row],
    judge: Judge,
    *,
    yes: str,
    no: str,
    state: str,
    question: str,
    budget: float = 0.1,
) -> Advice:
    """L'appelant prépare des faits publics et garde la décision et son journal.

    Le modèle ne voit ni la table ni le contexte privé. Il peut seulement
    départager deux gestes simples, sans toucher à une tâche déjà attendue.
    """
    if (
        len(rows) != 2
        or not yes
        or not no
        or yes == no
        or rows[0].kind != rows[1].kind
        or {r.target for r in rows} != {yes, no}
        or any(
            r.vetoes
            or r.awaited
            or r.guards
            or r.resources
            or r.deadline is not None
            or not math.isfinite(r.hazard)
            or r.hazard <= 0
            for r in rows
        )
    ):
        return Advice("ineligible")
    choices = {r.target: r for r in rows}
    try:
        async with asyncio.timeout(budget):
            score = await judge(state, question)
    except TimeoutError:
        return Advice("timeout")
    except (OSError, ValueError):
        return Advice("unavailable")
    if type(score) not in (float, int) or not 0 <= score <= 1:
        return Advice("invalid")
    if 0.2 < score < 0.8:
        return Advice("uncertain", score=score)
    return Advice("ok", choices[yes if score >= 0.8 else no], score)
