"""Quel rappel « goal_remind_change » décommande ou déplace : celui dont elle parle, jamais un autre parce qu'il est
seul en attente."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest

from mika.contracts import goals as goals_c
from mika.contracts import memory as memory_c
from mika.faculties.agency.commitments import on_topic
from mika.faculties.goals.faculty import Goal, view
from mika.faculties.goals.tools import _which
from mika.faculties.goals.work import _same_reminder
from mika.faculties.memory.promises import _still_owed


def _reminder(gid: int, ref: str) -> Goal:
    return Goal(id=gid, kind=goals_c.REMINDER, authority=goals_c.USER, title_ref=ref, opened_at=0, owner="p1",
                due=gid * 1_000)


TEXTS = {"r1": "acheter du pain", "r2": "prendre rendez-vous chez le dentiste"}


def test_changes_during_composition_invalidate_only_the_selected_commitment():
    goal = _reminder(1, "r1")
    current = view(goal, 1000)
    check = _same_reminder(goal, 2000).predicate
    promise = memory_c.PendingPromise(5, "p1", 1000, 0, text_ref="r2")
    owed = _still_owed(promise, "p1", 2000).predicate
    facts = {goals_c.LIVE: (current,), memory_c.PROMISES_TO("p1"): (promise,)}
    frame = SimpleNamespace(now=1000, get=facts.get)
    assert check(frame) and owed(frame)
    for changed in (replace(current, due=1500), replace(current, owner="p2"), replace(current, delivered=True),
                    replace(current, title_ref="r3"), replace(current, status="cancelled")):
        facts[goals_c.LIVE] = (changed,)
        assert not check(frame) and owed(frame)
    facts[goals_c.LIVE] = (current,)
    facts[memory_c.PROMISES_TO("p1")] = ()
    assert check(frame) and not owed(frame)
    facts[memory_c.PROMISES_TO("p1")] = (promise,)
    frame.now = 2001
    assert not check(frame) and not owed(frame)


def test_the_name_and_the_reminder_formula_alone_do_not_identify_the_subject():
    topic = "rappeler le dentiste à Adrien"
    assert not on_topic(topic, "Adrien, je te le rappelle comme promis.", "Adrien")
    assert not on_topic("appeler le dentiste", "Tu devais appeler la banque", "Adrien")
    assert not on_topic("buy bread", "Remember to buy milk", "")
    assert on_topic(topic, "Pense au dentiste !", "Adrien")
    assert on_topic("IA", "Et ton IA ?", "")
    assert not on_topic("IA", "Tiara", "")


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
