"""Un souvenir dit ce qu'il en reste (ADR 0370).

L'oubli décidait seulement *si* un élément revenait ; ce qui revenait était le texte du premier jour, aussi net et
aussi sûr un an plus tard. Chaque ligne dit maintenant ce que le temps en a usé — un fait tiré de ce que le moteur
calcule déjà (la demi-vie d'un souvenir, la confiance d'une croyance) —, son ressenti passe au passé quand il date,
et un âge se compte en années.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from mika.contracts import memory as mc
from mika.faculties.memory.lines import SETTLED_AFTER_US, faded, feelings, settled
from mika.faculties.memory.params import MemoryParams
from mika.faculties.memory.recall import Recall, Recalled
from mika.faculties.memory.recall_sections import _body
from mika.faculties.memory.salience import Item, belief_half_life, dormant, remaining, salience, sharpness
from mika.kernel.clock import DAY
from mika.vocab.phrasebook import family, phrase
from mika.vocab.privacy import Verdict
from tests.unit.test_knowledge_coherence import FRAME

P = MemoryParams()
WORDS = family("memory.recall.faded")
NOW = 400 * DAY


def memory(age_days: float, *, importance: float = 0.5, recalls: int = 0) -> Item:
    born = NOW - round(age_days * DAY)
    return Item(1, mc.EPISODE_MEMORY, "Léa s'est cassé la jambe au ski", ("user_4",), 1, importance, None, None, None,
                None, born, born, 0, recalls, mc.ACTIVE_STATUS)


def belief(age_days: float, confidence: float | None = 0.8, **more: object) -> Item:
    born = NOW - round(age_days * DAY)
    return replace(Item(2, mc.BELIEF, "Sam travaille chez Ubisoft", ("user_3",), 1, 0.5, confidence, None, None, None,
                        born, born, 0, 0, mc.ACTIVE_STATUS), **more)


# ── un souvenir ───────────────────────────────────────────────────────────


def test_a_memory_fades_then_blurs():
    half = P.base_half_life_days + P.importance_half_life_days * 0.5  # la demi-vie d'un souvenir ordinaire
    assert sharpness(memory(1), NOW, P) == ""  # net : rien à en dire
    assert sharpness(memory(half * 0.9), NOW, P) == ""
    assert sharpness(memory(half * 1.1), NOW, P) == "fading"
    assert sharpness(memory(half * 2.5), NOW, P) == "faint"
    assert faded(memory(half * 1.1), NOW, P) == WORDS["fading"] and faded(memory(half * 2.5), NOW, P) == WORDS["faint"]
    assert faded(memory(1), NOW, P) == ""


def test_what_is_left_is_what_forgetting_already_computes():
    """La même usure que celle qui l'endort : un seul calcul, la netteté en est la part sans l'importance."""
    it = memory(20)
    assert salience(it, NOW, P) == pytest.approx(it.importance * remaining(it, NOW, P))
    assert remaining(memory(0), NOW, P) == 1.0


def test_using_it_or_living_it_with_someone_dear_keeps_it_sharp():
    old = memory(40)
    assert sharpness(old, NOW, P) == "faint"
    assert sharpness(replace(old, recalls=4), NOW, P) == "fading"  # rappelé souvent : il tient
    assert sharpness(old, NOW, P, bond=1.0) == ""  # vécu avec une proche : encore net
    assert sharpness(replace(old, touched_at=NOW - DAY), NOW, P) == ""  # elle vient de s'en servir


def test_a_landmark_dates_but_never_blurs():
    wedding = memory(3 * 365, importance=0.95)
    assert sharpness(wedding, NOW, P) == "fading"
    assert sharpness(replace(wedding, importance=0.7), NOW, P) == "faint"


# ── une croyance ──────────────────────────────────────────────────────────


def test_a_belief_she_was_never_sure_of_says_so():
    assert sharpness(belief(1, 0.4), NOW, P) == "unsure"
    assert sharpness(belief(1, 0.8), NOW, P) == ""


def test_a_belief_nothing_confirmed_for_long_is_no_longer_sure():
    assert sharpness(belief(60, 0.8), NOW, P) == ""
    assert sharpness(belief(P.belief_half_life_days, 0.8), NOW, P) == "stale"
    # la confirmer la touche : elle redevient sûre
    assert sharpness(replace(belief(P.belief_half_life_days, 0.8), touched_at=NOW - DAY), NOW, P) == ""


def test_a_minor_belief_fades_sooner_than_an_important_one():
    """ADR 0387 : la durée d'une croyance suit son importance ; une notable garde celle d'avant."""
    def left(importance: float) -> float:
        return remaining(replace(belief(60, 0.8), importance=importance), NOW, P)

    assert left(0.2) < left(0.45) < left(0.7) < left(0.95)
    assert belief_half_life(0.45, P) == pytest.approx(P.belief_half_life_days)
    assert belief_half_life(0.2, P) == belief_half_life(0.0, P) == P.minor_belief_half_life_days
    assert dormant(replace(belief(90, 0.7), importance=0.2), NOW, P)  # un détail lu il y a trois mois dort
    assert not dormant(replace(belief(90, 0.7), importance=0.45), NOW, P)
    # un réglage à l'envers n'allonge pas l'anodin, ni ne raccourcit l'important
    upside = P.model_copy(update={"minor_belief_half_life_days": 400.0})
    assert belief_half_life(0.2, upside) == belief_half_life(0.95, upside) == P.belief_half_life_days


def test_what_she_says_of_herself_does_not_follow_its_importance():
    mine = belief(60, 0.8, about_self=True, durable_self=True)
    assert remaining(replace(mine, importance=0.2), NOW, P) == remaining(replace(mine, importance=0.95), NOW, P)


def test_what_already_says_how_sure_it_is_gets_nothing():
    old = P.belief_half_life_days * 2
    assert sharpness(belief(old, None), NOW, P) == ""  # sans confiance connue : rien d'inventé
    assert sharpness(belief(old, 0.4, origin=mc.OWN_FORMED), NOW, P) == ""  # son avis se dit comme tel (ADR 0361)
    assert sharpness(belief(old, 0.4, about_self=True), NOW, P) == ""  # ce qu'elle dit d'elle
    assert sharpness(belief(old, 0.4, knowledge_kind="prediction"), NOW, P) == ""  # sa vraisemblance le dit (ADR 0084)


# ── ce qu'elle en lit ─────────────────────────────────────────────────────


def test_the_line_says_what_is_left_and_nothing_when_it_is_sharp():
    sharp, old = memory(1), replace(memory(60), id=3, text="Léa a déménagé à Nantes")
    sure = belief(1)
    stale = replace(belief(200), id=4, text="Sam cherche un appartement")
    recall = Recall(
        memories=[Recalled(sharp, Verdict(True), sharp.text),
                  Recalled(old, Verdict(True), old.text, faded=faded(old, NOW, P))],
        beliefs=[Recalled(sure, Verdict(True), sure.text),
                 Recalled(stale, Verdict(True), stale.text, faded=faded(stale, NOW, P))])
    lines = _body(recall, FRAME, witness=False).content.splitlines()
    by_text = {text: next(line for line in lines if text in line) for text in (sharp.text, old.text, sure.text, stale.text)}
    assert by_text[old.text].endswith(f"{old.text} ({WORDS['faint']})")
    assert by_text[stale.text].endswith(f"{WORDS['stale']})")
    assert all(words not in by_text[text] for words in WORDS.values() for text in (sharp.text, sure.text))


def test_a_feeling_that_dates_is_said_in_the_past():
    felt, empathy = (("angry", 0.8),), (("sad", 0.6), ("anxious", 0.3))
    now, then = feelings(felt, empathy, "Inès"), feelings(felt, empathy, "Inès", past=True)
    assert phrase("memory.recall.felt.theirs", who="Inès", what="").strip() in now
    assert phrase("memory.recall.felt.theirs_then", who="Inès", what="").strip() in then
    assert phrase("memory.recall.felt.yours", feeling="triste") in now
    assert phrase("memory.recall.felt.yours_then", feeling="triste") in then
    assert phrase("memory.recall.felt.yours", feeling="triste") not in then
    assert feelings((), (), "Inès", past=True) == ""
    recent, dated = memory(3), memory(45)
    assert not settled(recent, NOW) and settled(dated, NOW)
    # ce qui est vrai depuis une date compte depuis elle, pas depuis qu'on le lui a dit (ADR 0081)
    assert settled(replace(recent, as_of=NOW - SETTLED_AFTER_US), NOW)


@pytest.mark.parametrize(("days", "words"), [
    (200, phrase("memory.age.months", months=7)),
    (340, phrase("memory.age.months", months=11)),
    (370, phrase("memory.age.year")),
    (540, phrase("memory.age.year_half")),
    (720, phrase("memory.age.years", years=2)),
    (3 * 365, phrase("memory.age.years", years=3)),
])
def test_an_age_counts_in_years_past_a_year(days, words):
    assert mc.age_words(0, days * DAY) == words
