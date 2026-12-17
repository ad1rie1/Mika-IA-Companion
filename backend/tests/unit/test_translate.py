"""Le traducteur des textes du serveur (ADR 0381) : reconnaître une phrase, même remplie, et la rendre."""

from __future__ import annotations

import pytest

from mika.kernel.translate import Translator, english_date, localized, spoken
from mika.kernel.words import theirs, words

CATALOGUE = {
    "Partagé avec {0}.": "Shared with {0}.",
    "Partagé avec {0} ({1}).": "Shared with {0} ({1:words}).",
    "lecture seule": "read only",
    "{0} fichier(s) dans « {1} »": "{0} {0#file|files} in “{1}”",
    "Posé le {0}.": "Placed on {0:date}.",
    "Refusé : {0}": "Refused: {0:words}",
    "Aucun mail.": "No email.",
    "La boîte est vide.": "The mailbox is empty.",
    "Attend {0}.": "Waits for {0:refs}.",
    "mis en pause": "paused",
    "jours : {0}": "days: {0:list}",
    "lundi": "Monday", "mardi": "Tuesday",
    "le {day} à {place}": "in {place} on {day}",
    "{n} restant(s)": "{n} {n#thing|things} left",
}


@pytest.fixture
def english() -> Translator:
    return Translator(CATALOGUE)


@pytest.mark.parametrize(("french", "said"), [
    ("Aucun mail.", "No email."),
    ("Partagé avec Léa.", "Shared with Léa."),
    ("Partagé avec Léa (lecture seule).", "Shared with Léa (read only)."),  # la plus précise, et sa valeur traduite
    ("1 fichier(s) dans « Notes »", "1 file in “Notes”"),
    ("1 200 fichier(s) dans « Notes »", "1 200 files in “Notes”"),
    ("Posé le jeudi 17 décembre à 9 h 30.", "Placed on Thursday 17 December at 09:30."),
    ("Refusé : lecture seule", "Refused: read only"),
    ("Aucun mail. La boîte est vide.", "No email. The mailbox is empty."),  # mises bout à bout
    ("Aucun mail. ; La boîte est vide.", "No email.; The mailbox is empty."),
    ("Attend n° 3 « Vitrine » (mis en pause), n° 5.", "Waits for no. 3 “Vitrine” (paused), no. 5."),
    ("jours : lundi, mardi", "days: Monday, Tuesday"),
    ("Une phrase que personne n'a traduite.", "Une phrase que personne n'a traduite."),
    ("", ""),
])
def test_a_phrase_is_found_and_said(english: Translator, french: str, said: str) -> None:
    assert english.text(french) == said


def test_a_text_far_too_long_is_not_a_phrase_of_the_server(english: Translator) -> None:
    letter = "Refusé : " + "a" * 9000
    assert english.text(letter) == letter


def test_named_holes_are_filled_after_the_translation(english: Translator) -> None:
    assert english.template("le {day} à {place}").format(day="4", place="Annecy") == "in Annecy on 4"
    assert english.template("{n} restant(s)").format(n=1) == "1 thing left"
    assert english.template("le {jour}").format(jour=4) == "le 4"  # inconnue : telle quelle, et remplie


def test_a_phrase_made_of_holes_only_is_refused() -> None:
    with pytest.raises(ValueError, match="trop vague"):
        Translator({"{0} : {1}": "{0}: {1}"})


def test_an_answer_translates_the_words_of_the_server_only(english: Translator) -> None:
    answer = {"error": "Aucun mail.", "subject": "Aucun mail.", "title": words("Aucun mail."),
              "label": theirs("Aucun mail."), "fields": {"to": "Aucun mail."},
              "rows": [{"state_label": "lecture seule", "state": "lecture seule"}]}
    assert english.render(answer) == {
        "error": "No email.", "subject": "Aucun mail.", "title": "No email.", "label": "Aucun mail.",
        "fields": {"to": "No email."}, "rows": [{"state_label": "read only", "state": "lecture seule"}]}
    assert answer["error"] == "Aucun mail."  # la réponse d'origine n'est pas touchée


@pytest.mark.parametrize(("french", "said"), [
    ("aujourd'hui à 14 h", "today at 14:00"), ("demain à midi", "tomorrow at noon"), ("1er mars", "1 March"),
    ("du 3 au 5 mai", "3 to 5 May"), ("lun. 4 janvier à 8 h 05", "Mon. 4 January at 08:05"),
])
def test_a_date_of_the_server_is_said_in_english(french: str, said: str) -> None:
    assert english_date(french) == said


def test_in_french_nothing_changes(monkeypatch) -> None:
    monkeypatch.delenv("MIKA_LANGUAGE", raising=False)
    table = {"a": "Aucun mail."}
    assert spoken(table) is table and localized("Aucun mail.") == "Aucun mail."


def test_the_installation_chooses_the_catalogue(monkeypatch) -> None:
    monkeypatch.setenv("MIKA_LANGUAGE", "en")
    assert localized("arguments illisibles") == "unreadable arguments"
    assert spoken({"a": ("arguments illisibles",)}) == {"a": ("unreadable arguments",)}
