"""Reprendre un fil de curiosité et lui donner une suite dans le bilan du travail réel (ADR 0406)."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from mika.contracts import identity as identity_c
from mika.contracts import self_ as self_c
from mika.contracts import social as social_c
from mika.faculties.goals.faculty import Goal, personal_research
from mika.kernel.events import Content
from mika.kernel.frame import Frame
from mika.kernel.prompt import visible
from mika.vocab.interests import InterestView
from mika.vocab.people import mentions
from mika.vocab.reading import untagged
from mika.vocab.words import fold, same_words


class Evolution(BaseModel):
    previous_goal: int = Field(default=0, ge=0)
    direction: Literal["pursue", "settle", "pause", "drop"]
    question: str = Field(default="", max_length=200)
    hypothesis: str = Field(default="", max_length=200)
    taste_change: Literal["", "try", "confirm", "withdraw"] = ""
    preference: str = Field(default="", max_length=160)
    shareable: bool = Field(default=False, strict=True)
    reflection: str = Field(default="", max_length=240)
    hope: str = Field(default="", max_length=160)
    lesson: str = Field(default="", max_length=200)
    retract_lesson: bool = Field(default=False, strict=True)
    revisit: bool = Field(default=False, strict=True)
    horizon_days: int | None = Field(default=None, ge=1, le=90, strict=True)
    pull: float | None = Field(default=None, ge=0.25, le=2, strict=True, allow_inf_nan=False)

    @field_validator("reflection", "hope", "lesson", "retract_lesson", "revisit", "horizon_days", "pull", mode="wrap")
    @classmethod
    def _optional(cls, value, handler, info):
        """Une estimation illisible ne change ni la direction choisie ni le sort du goût."""
        try:
            return handler(value)
        except ValidationError:
            if info.field_name in {"retract_lesson", "revisit"}:
                return False
            return None if info.field_name in {"horizon_days", "pull"} else ""


def interest(g: Goal, frame: Frame) -> InterestView | None:
    """Seule une recherche pour elle-même peut nourrir ce parcours. Les confidences restent dans leur fil."""
    if not personal_research(g):
        return None
    return next((i for i in frame.get(self_c.INTERESTS)
                 if g.source == i.source and g.about == i.about and i.follow
                 and g.opened_at >= i.born_at and g.id > i.born_seq
                 and (not i.latest or g.id > i.latest.goal)), None)


def _clean(text: str) -> str:
    return " ".join(untagged(visible(text)).split())


# Marqueurs concrets d'appropriation d'une expérience lue. Un avis, une lecture et une hypothèse restent possibles.
_EMBODIED = re.compile(
    r"\b(?:j['’]ai (?:moi[- ]meme )?(?:plante|arrose|cultive|peint|goute|cuisine|photographie|pese|dessine a la main)"
    r"|j['’]ai (?:vu|regarde|observe) (?:un|une|le|la|ce|cette|des|les) (?:croquis|dessins?|images?|photos?|tableaux?|peintures?)"
    r"|i (?:saw|looked at|observed) (?:a|an|the|this|these) (?:sketch|drawings?|images?|photos?|paintings?)"
    r"|(?:mes|mon|ma) (?:pots?|balcon|jardin|pinceaux?|telescope|plantes?|carnet de croquis|appareil photo)"
    r"|i (?:have )?(?:planted|watered|grew|painted|tasted|cooked|photographed|weighed)"
    r"|my (?:pots?|balcony|garden|brushes|telescope|plants?|sketchbook|camera))\b")


def claims_experience(text: str) -> bool:
    return bool(_EMBODIED.search(fold(text)))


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
    if mentions(visible(result), names) or claims_experience(visible(result)):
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
    reflection = _clean(update.reflection)
    notes = " ".join((question, hypothesis, preference, reflection))
    if mentions(notes, names) or claims_experience(notes):
        return {}
    change = update.taste_change
    if change == "try" and not preference:
        change = ""
    direction = update.direction

    def personal_note(raw: str) -> Content | None:
        text = _clean(raw)
        return Content.of(text) if text and not mentions(text, names) and not claims_experience(text) else None

    hope = personal_note(update.hope) if question else None
    lesson = None
    if last:
        store = ctx.ports.get("store")
        refs = [last.result_ref]
        review = update.lesson and not update.retract_lesson and last.tested_by(
            frame.now, g.readings, view.documents, revisit=update.revisit)
        if review:
            refs.extend((last.hope_ref, last.question_ref))
        if last.taste_ref and change in {"try", "confirm"}:
            refs.append(last.taste_ref)
        previous = store.content(refs) if store else {}
        if review and previous.get(last.hope_ref) and previous.get(last.question_ref):
            lesson = personal_note(update.lesson)
        if not previous.get(last.result_ref):
            return {}
        if same_words(previous[last.result_ref], result):
            # Elle peut se dédire sans faire passer ce résultat pour un nouvel essai.
            if update.retract_lesson and view.review:
                return dict(previous_goal=last.goal, readings=g.readings, retract_lesson=True)
            return {}
        if last.taste_ref and change in {"try", "confirm"}:
            saved = previous.get(last.taste_ref, "")
            if not saved:
                return {}
            if change == "confirm" and update.preference.strip() and not same_words(saved, _clean(update.preference)):
                return {}  # « confirmer » en formulant le goût contraire ne confirme rien
            if change == "try" and same_words(saved, preference):
                change, preference = "", ""  # redire le même goût ne le fait pas redevenir provisoire
    return dict(direction=direction, previous_goal=update.previous_goal, readings=g.readings,
                hope=hope, lesson=lesson, retract_lesson=update.retract_lesson,
                revisit=bool(lesson and update.revisit and last and last.past_hope(frame.now)),
                reflection=Content.of(reflection) if reflection else None,
                horizon_days=update.horizon_days if direction != "settle" else None,
                pull=(update.pull or 1.0) if direction == "pursue" else None,
                question=Content.of(question) if question else None,
                hypothesis=Content.of(hypothesis) if hypothesis else None,
                taste_change=change, preference=Content.of(preference) if preference else None)
