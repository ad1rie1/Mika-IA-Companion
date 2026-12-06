"""Quel rappel « goal_remind_change » décommande ou déplace : celui dont elle parle, jamais un autre parce qu'il est
seul en attente."""

from __future__ import annotations

import pytest

from mika.contracts import goals as goals_c
from mika.faculties.goals.faculty import Goal
from mika.faculties.goals.tools import _which


def _reminder(gid: int, ref: str) -> Goal:
    return Goal(id=gid, kind=goals_c.REMINDER, authority=goals_c.USER, title_ref=ref, opened_at=0, owner="p1",
                due=gid * 1_000)


TEXTS = {"r1": "acheter du pain", "r2": "prendre rendez-vous chez le dentiste"}


@pytest.mark.parametrize("what", ["le rappel du dentiste", "le dentiste"])
def test_the_only_reminder_is_not_taken_when_she_speaks_of_another(what):
    assert _which([_reminder(1, "r1")], what, TEXTS) is None


@pytest.mark.parametrize("what", ["son rappel", "le rappel", "rappel", "le pain"])
def test_the_only_reminder_is_taken_when_she_names_it_or_no_subject(what):
    only = _reminder(1, "r1")
    assert _which([only], what, TEXTS) is only


def test_among_several_the_one_whose_words_she_says_and_none_on_a_tie_or_without_words():
    pain, dentist = _reminder(1, "r1"), _reminder(2, "r2")
    assert _which([pain, dentist], "le rappel du dentiste", TEXTS) is dentist
    assert _which([pain, dentist], "son rappel", TEXTS) is None
    assert _which([pain, dentist], "la piscine", TEXTS) is None
