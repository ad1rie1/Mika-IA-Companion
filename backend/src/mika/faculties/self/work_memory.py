"""Les passages de ses essais que Mika peut relire, sans conserver une copie des textes."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from mika.contracts import self_ as c
from mika.faculties.self.records import WorkMemory
from mika.kernel.language import quoted
from mika.kernel.prompt import neutral
from mika.vocab.phrasebook import phrase


@dataclass(frozen=True)
class Result:
    """Le bilan lui-même fait date. Ses motifs et les pièces de travail ne quittent pas l’atelier."""

    id: int
    born_at: int
    sources: tuple[str, ...]
    method: str
    text: str
    observation: str
    limitation: str
    crafted: bool = False
    style_seen: int = 0
    drawing_change: c.DrawingChange = ""
    stopped: bool = False
    recalled: tuple[int, ...] = ()


def independent_results(left: Result | WorkMemory, right: Result | WorkMemory) -> bool:
    """Ni la même inspiration, ni une suggestion tirée de l’autre essai."""
    return {left.id, *left.recalled}.isdisjoint((right.id, *right.recalled))


def style_pair(left: Result | WorkMemory, right: Result | WorkMemory) -> bool:
    """Le geste exige deux réalisations et au moins un essai sans suggestion de style."""
    return bool(left.crafted and right.crafted and left.observation and right.observation
                and left.observation != right.observation and not (left.style_seen and right.style_seen))


def results(work: tuple[WorkMemory, ...], dates: dict[int, int], store: Any, *, partial: bool = False) -> dict[int, Result]:
    """Une recherche peut ignorer les bilans incomplets. Chaque bilan retenu reste entier."""
    refs = {r for w in work for r in (w.finding, w.observation, w.limitation) if r}
    texts = store.content(sorted(refs)) if refs else {}
    if not partial and not all(texts.get(r) for r in refs):
        return {}
    return {w.id: Result(w.id, dates[w.id], w.pieces, w.method, texts.get(w.finding, ""),
                         texts.get(w.observation, ""), texts.get(w.limitation, ""), w.crafted, w.style_seen,
                         w.drawing_change, w.stopped, w.recalled)
            for w in work if w.id in dates and all(texts.get(r) for r in (w.finding, w.observation, w.limitation) if r)}


def passage(k: Result) -> str:
    lines = [phrase(f"self.autobiography.methods.{k.method}")]
    if k.stopped:
        lines.append(phrase("self.experiment.ended"))
    if k.observation:
        lines.append(phrase("self.autobiography.observation", text=quoted(neutral(k.observation))))
    if k.text:
        lines.append(phrase("self.autobiography.feeling", text=quoted(neutral(k.text))))
    if k.limitation:
        lines.append(phrase("self.autobiography.limit", text=quoted(neutral(k.limitation))))
    return "\n".join(lines)


def words(view: c.SelfView, store: Any) -> tuple[str, str, str, str] | None:
    refs = (view.past, view.present, view.influence, view.wish)
    texts = store.content([r for r in refs if r])
    if all(texts.get(r) for r in refs if r):
        return texts[view.past], texts[view.present], texts.get(view.influence, ""), texts.get(view.wish, "")
    return None
