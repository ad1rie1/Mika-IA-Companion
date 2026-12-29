"""Reprendre un fil de curiosité et lui donner une suite dans le bilan du travail réel (ADR 0406)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from mika.contracts import identity as identity_c
from mika.contracts import self_ as self_c
from mika.contracts import social as social_c
from mika.faculties.goals.faculty import Goal, personal_research
from mika.kernel.events import Content
from mika.kernel.frame import Frame
from mika.vocab.interests import InterestView
from mika.vocab.people import mentions
from mika.vocab.reading import untagged
from mika.vocab.words import same_words


class Evolution(BaseModel):
    previous_goal: int = Field(default=0, ge=0)
    direction: Literal["pursue", "settle", "pause", "drop"]
    question: str = Field(default="", max_length=200)
    hypothesis: str = Field(default="", max_length=200)
    taste_change: Literal["", "try", "confirm", "withdraw"] = ""
    preference: str = Field(default="", max_length=160)
    shareable: bool = Field(default=False, strict=True)


def interest(g: Goal, frame: Frame) -> InterestView | None:
    """Seule une recherche pour elle-même peut nourrir ce parcours. Les confidences restent dans leur fil."""
    if not personal_research(g):
        return None
    return next((i for i in frame.get(self_c.INTERESTS)
                 if g.source == i.source and g.about == i.about and i.follow
                 and g.opened_at >= i.born_at and g.id > i.born_seq
                 and (not i.latest or g.id > i.latest.goal)), None)


def _clean(text: str) -> str:
    return " ".join(untagged(text).split())


def outcome(g: Goal, ctx: Any, update: Evolution | None, result: str) -> dict[str, Any]:
    """Champs de la clôture prouvée. Un bilan incomplet ou périmé n'écrit rien sur ses goûts."""
    if not g.readings or not result.strip() or (update is not None and not update.shareable):
        return {}
    frame = ctx.frame
    view = interest(g, frame)
    if view is None:
        return {}
    last = view.latest
    people = {*frame.get(social_c.CIRCLE), *g.about}
    names = [frame.get(identity_c.IDENTITY(k)).name for k in sorted(people) if k]
    if mentions(result, names):
        return {}
    if update is None:
        return {"readings": g.readings}
    if update.previous_goal != (last.goal if last else 0):
        return {}
    question = _clean(update.question) if update.direction == "pursue" else ""
    if update.direction == "pursue" and not question:
        return {}
    hypothesis = _clean(update.hypothesis) if question else ""
    preference = _clean(update.preference) if update.taste_change == "try" else ""
    if mentions(" ".join((question, hypothesis, preference)), names):
        return {}
    change = update.taste_change
    if change == "try" and not preference:
        change = ""
    if last:
        store = ctx.ports.get("store")
        refs = [last.result_ref]
        if last.taste_ref and change in {"try", "confirm"}:
            refs.append(last.taste_ref)
        previous = store.content(refs) if store else {}
        if not previous.get(last.result_ref) or same_words(previous[last.result_ref], result):
            return {}  # un bilan répété ne constitue pas un second essai
        if last.taste_ref and change in {"try", "confirm"}:
            saved = previous.get(last.taste_ref, "")
            if not saved:
                return {}
            if change == "confirm" and update.preference.strip() and not same_words(saved, _clean(update.preference)):
                return {}  # « confirmer » en formulant le goût contraire ne confirme rien
            if change == "try" and same_words(saved, preference):
                change, preference = "", ""  # redire le même goût ne le fait pas redevenir provisoire
    return dict(direction=update.direction, previous_goal=update.previous_goal, readings=g.readings,
                question=Content.of(question) if question else None,
                hypothesis=Content.of(hypothesis) if hypothesis else None,
                taste_change=change, preference=Content.of(preference) if preference else None)
