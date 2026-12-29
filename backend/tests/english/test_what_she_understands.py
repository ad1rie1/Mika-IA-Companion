"""Ce que le code relit de ce qu'on lui écrit et de ce que le modèle répond, en anglais (ADR 0381). Le français reste
compris : ses souvenirs et les messages d'avant le sont."""

from __future__ import annotations

import pytest

from mika.faculties.body import urgent
from mika.faculties.expression import tags
from mika.faculties.memory.cues import says_secret
from mika.faculties.memory.extraction import outcome_of
from mika.kernel.figures import counted, figure, size_text
from mika.kernel.language import COLON, numbered, quoted
from mika.ports.drafts import to_fill
from mika.vocab import circadian, reading
from mika.vocab.interests import CURIOSITY, asked_subject, same_topic
from mika.vocab.words import addresses_her, stems


@pytest.mark.parametrize("said", ["[FACING: sad 0.6, embarrassed 0.4 | gesture: apology | serious: breakup] Oh.",
                                  "[EN_FACE: sad 0.6, embarrassed 0.4 | geste : excuse | grave : rupture] Oh."])
def test_what_she_read_of_the_person(said: str) -> None:
    text, got = reading.read(said)
    assert text.strip() == "Oh." and got is not None
    assert got.felt == (("sad", 0.6), ("embarrassed", 0.4)) and got.grave == reading.BREAKUP
    assert got.gesture and got.gesture == reading.gesture_of("apology") == reading.gesture_of("excuse")


@pytest.mark.parametrize("text", ["please, it's an emergency", "I need you", "wake up!", "au secours"])
def test_what_wakes_her(text: str) -> None:
    assert urgent(text)


@pytest.mark.parametrize("text", ["it's not urgent", "can you help me with my CV?", "answer me when you wake up"])
def test_what_does_not_wake_her(text: str) -> None:
    assert not urgent(text)


def test_reading_can_be_the_context_or_the_subject_of_a_question() -> None:
    text = "What intrigues you about science in your reading?"
    assert addresses_her(text) and CURIOSITY & stems(text)
    assert same_topic("Science", asked_subject(text))
    assert not same_topic("Reading", asked_subject(text))
    assert same_topic("Reading", asked_subject("What do you like about reading?"))
    assert not addresses_her("This science experiment intrigues me.")


def test_a_secret_is_heard() -> None:
    assert says_secret(["Please don’t tell anyone."]) and says_secret(["ne le dis à personne"])
    assert not says_secret(["tell me more"])


@pytest.mark.parametrize(("issue", "outcome"), [
    ("it took place", "happened"), ("didn't happen", "cancelled"), ("postponed to Friday", "moved")])
def test_how_an_event_turned_out(issue: str, outcome: str) -> None:
    assert outcome_of(issue) == outcome


def test_a_draft_left_to_complete() -> None:
    assert to_fill("See you at [TO COMPLETE: time].") and to_fill("À [À COMPLÉTER : heure].")
    assert not to_fill("See you at [the station].")


def test_her_marks_leave_her_message() -> None:
    text, _ = tags.parse("I slept badly. [LIE: I did not sleep]")
    assert "LIE" not in text


def test_figures_and_dates_are_british() -> None:
    assert figure(1234.5) == "1,234.5" and size_text(5 * 1024 * 1024 // 2) == "2.5 MB"
    assert counted(1, ("fichier", "fichiers"), ("file", "files")) == "1 file"
    assert (quoted("Vitrine"), numbered(3), COLON) == ("“Vitrine”", "no. 3", ": ")
    assert circadian.DAYS_FR[0] == "Monday" and circadian.MONTHS_FR[11] == "December"
