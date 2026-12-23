"""Le temps de l'agenda (``plugins/agenda/when.py``) : le moment d'un rendez-vous qu'un outil demande.

Une durée se compte en temps réel, la nuit d'un changement d'heure aussi : « 2 h 30 pendant 30 min », un 29 mars à
Paris, ne finit pas avant de commencer, et une heure d'automne ne dure pas deux heures. Un rendez-vous dure au plus
ce que l'écran laisse écrire, bornes lues au même endroit. Une répétition demandée en mots devient la règle RFC 5545
que l'écran accepte, et ce qu'on ne redit pas d'une série reste.
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from mika.kernel.clock import HOUR, MINUTE, instant, local
from mika.kernel.operate import Refused
from mika.plugins.agenda import actions
from mika.plugins.agenda.when import TIMED_DAYS, WHOLE_DAYS, midnight, repeat_rule, span_of
from mika.ports.agenda import Span, whole_days

PARIS = ZoneInfo("Europe/Paris")
#: à Paris en 2026 : le 29 mars, 2 h devient 3 h ; le 25 octobre, 3 h redevient 2 h
SPRING, AUTUMN = "2026-03-29", "2026-10-25"


def _span(start: str, end: str = "", minutes: int | None = None, *, current: Span | None = None) -> Span:
    got = span_of(start, end, minutes, False, PARIS, current=current)
    assert isinstance(got, Span), got
    return got


def _said(t: int) -> str:
    return local(t, PARIS).strftime("%H:%M%z")


def test_a_duration_is_real_time_on_an_ordinary_day():
    s = _span("2026-06-10T14:00", minutes=45)
    assert (_said(s.start), _said(s.end), s.end - s.start) == ("14:00+0200", "14:45+0200", 45 * MINUTE)
    assert _span("2026-06-10T14:00").end - _span("2026-06-10T14:00").start == HOUR  # une heure par défaut
    assert (s.zone, s.all_day) == ("Europe/Paris", False)


def test_an_hour_that_does_not_exist_still_ends_after_it_begins():
    """2 h 30 n'existe pas le 29 mars : le rendez-vous se pose à 3 h 30, et dure ce qu'on a dit."""
    s = _span(f"{SPRING}T02:30", minutes=30)
    assert s.end - s.start == 30 * MINUTE
    assert (_said(s.start), _said(s.end)) == ("03:30+0200", "04:00+0200")


@pytest.mark.parametrize(("start", "minutes", "ends"), [
    (f"{SPRING}T01:00", 180, "05:00+0200"),  # par-dessus l'heure qui saute : trois vraies heures
    (f"{AUTUMN}T02:30", 60, "02:30+0100"),   # l'heure qui revient : une heure après, il est de nouveau 2 h 30
    (f"{AUTUMN}T01:00", 180, "03:00+0100"),
])
def test_a_duration_across_a_change_of_hour_lasts_what_was_said(start, minutes, ends):
    s = _span(start, minutes=minutes)
    assert s.end - s.start == minutes * MINUTE and _said(s.end) == ends


def test_two_moments_said_with_their_offset_are_compared_with_it():
    """La nuit d'automne, 2 h 10 d'hiver vient après 2 h 30 d'été : quarante minutes, pas un refus."""
    s = _span(f"{AUTUMN}T02:30+02:00", f"{AUTUMN}T02:10+01:00")
    assert s.end - s.start == 40 * MINUTE
    assert isinstance(span_of(f"{AUTUMN}T02:10+01:00", f"{AUTUMN}T02:30+02:00", None, False, PARIS), str)


def test_a_changed_start_keeps_the_real_length_of_the_event():
    current = Span(instant(datetime(2026, 6, 10, 14, 0, tzinfo=PARIS)),
                   instant(datetime(2026, 6, 10, 15, 30, tzinfo=PARIS)), "Europe/Paris", False)
    moved = _span(f"{SPRING}T01:30", current=current)
    assert moved.end - moved.start == 90 * MINUTE and _said(moved.end) == "04:00+0200"


def test_an_end_before_its_start_and_a_span_too_long_are_refused():
    assert isinstance(span_of("2026-06-10T14:00", "2026-06-10T13:00", None, False, PARIS), str)
    assert isinstance(span_of("2026-06-10T14:00", "2026-06-10T14:00", None, False, PARIS), str)
    assert isinstance(span_of("2026-06-10T14:00", "", 0, False, PARIS), str)
    assert isinstance(span_of("2026-06-10T14:00", "", (TIMED_DAYS * 24 * 60) + 1, False, PARIS), str)
    assert isinstance(span_of("2026-06-10T14:00", "", TIMED_DAYS * 24 * 60, False, PARIS), Span)


def test_she_writes_as_long_an_event_as_the_screen_does():
    """Ses bornes sont celles de l'écran (``actions.span_of``), lues au même endroit : un séminaire de trois semaines,
    une année de journées entières, et pas un jour de plus."""
    assert (actions.TIMED_DAYS, actions.WHOLE_DAYS) == (TIMED_DAYS, WHOLE_DAYS) == (31, 366)
    assert isinstance(span_of("2026-06-01T09:00", "2026-06-22T18:00", None, False, PARIS), Span)
    assert isinstance(span_of("2026-01-01", "2027-01-01", None, True, PARIS), Span)  # 366 jours, le dernier compris
    assert isinstance(span_of("2026-01-01", "2027-01-02", None, True, PARIS), str)
    screen = actions.span_of("2026-01-01", "2027-01-01", True, "Europe/Paris")
    assert screen == span_of("2026-01-01", "2027-01-01", None, True, PARIS)
    with pytest.raises(Refused):
        actions.span_of("2026-01-01", "2027-01-02", True, "Europe/Paris")
    said = span_of("2026-06-01T09:00", "2026-07-15T09:00", None, False, PARIS)
    assert isinstance(said, str) and "31 jours au plus" in said and "366" in said


@pytest.mark.parametrize(("start", "end", "minutes", "kept"), [
    # trente et un jours au calendrier par-dessus le passage à l'heure d'hiver : 745 h réelles, acceptées
    ("2026-10-10T10:00", "2026-11-10T10:00", None, True),
    ("2026-10-10T10:00", "2026-11-10T10:01", None, False),
    # trente et un jours au calendrier par-dessus le passage à l'heure d'été : 743 h réelles
    ("2026-03-10T10:00", "2026-04-10T10:00", None, True),
    ("2026-03-10T10:00", "2026-04-10T11:00", None, True),  # trente et un jours réels, tout juste
    ("2026-03-10T10:00", "2026-04-10T11:01", None, False),
    # trente et un jours réels dits en minutes, par-dessus l'un et l'autre
    ("2026-03-10T10:00", "", 31 * 24 * 60, True),
    ("2026-10-10T10:00", "", 31 * 24 * 60, True),
    ("2026-10-10T10:00", "", 31 * 24 * 60 + 60, True),  # la fin tombe à 10 h murales, trente et un jours plus tard
    ("2026-10-10T10:00", "", 31 * 24 * 60 + 61, False),
])
def test_the_bound_counts_by_the_calendar_or_by_real_time(start, end, minutes, kept):
    """La borne se lit au plus court des deux mesures : le changement d'heure ne fait refuser ni trente et un jours du
    calendrier ni trente et un jours réels."""
    assert TIMED_DAYS == 31
    assert isinstance(span_of(start, end, minutes, False, PARIS), Span) is kept


def test_a_moved_start_keeps_the_longest_event_that_spans_the_change_of_hour():
    """Déplacer le seul début d'un rendez-vous de trente et un jours qui enjambait le 25 octobre reprend sa durée
    réelle (745 h) : elle passe encore."""
    current = Span(instant(datetime(2026, 10, 10, 10, 0, tzinfo=PARIS)),
                   instant(datetime(2026, 11, 10, 10, 0, tzinfo=PARIS)), "Europe/Paris", False)
    assert current.end - current.start == 745 * HOUR
    moved = span_of("2026-10-09T10:00", "", None, False, PARIS, current=current)
    assert isinstance(moved, Span) and moved.end - moved.start == 745 * HOUR


def test_the_bound_of_a_day_is_local_midnight_whatever_the_day():
    """La borne d'un jour : minuit local — un jour de changement d'heure fait 23 ou 25 heures."""
    def day(iso: str) -> int:
        d = datetime.fromisoformat(iso).date()
        return midnight(d.replace(day=d.day + 1), PARIS) - midnight(d, PARIS)

    assert (day("2026-06-10"), day(SPRING), day(AUTUMN)) == (24 * HOUR, 23 * HOUR, 25 * HOUR)
    assert _said(midnight(datetime.fromisoformat(SPRING).date(), PARIS)) == "00:00+0100"


@pytest.mark.parametrize(("asked", "base", "rule"), [
    ({"repeat": "semaine", "every": 2, "days": ["mardi"]}, "", "FREQ=WEEKLY;INTERVAL=2;BYDAY=TU"),
    ({"days": ["lundi", "jeudi", "lundi"]}, "", "FREQ=WEEKLY;BYDAY=MO,TH"),  # des jours sans fréquence : la semaine
    ({"days": ["vendredi"]}, "FREQ=WEEKLY;INTERVAL=2;BYDAY=TU;COUNT=5", "FREQ=WEEKLY;INTERVAL=2;BYDAY=FR;COUNT=5"),
    ({"until": "2026-12-31"}, "FREQ=WEEKLY;BYDAY=TU;COUNT=5", "FREQ=WEEKLY;BYDAY=TU;UNTIL=20261231"),
    ({"every": 1}, "FREQ=WEEKLY;INTERVAL=2", "FREQ=WEEKLY"),
    ({"repeat": "mois"}, "FREQ=WEEKLY;INTERVAL=2;BYDAY=TU", "FREQ=MONTHLY"),  # une fréquence redite repart de zéro
    ({"rule": "rrule:freq=monthly;byday=1mo"}, "", "FREQ=MONTHLY;BYDAY=1MO"),
    ({"repeat": "non"}, "FREQ=DAILY", ""),
    ({}, "FREQ=DAILY", ""),
    ({"rule": "FREQ=DAILY", "days": ["lundi"]}, "", None),  # une règle et des mots
    ({"repeat": "non", "count": 3}, "", None),
    ({"until": "2026-12-31"}, "", None),  # une fin sans répétition
    ({"repeat": "jour", "until": "le 31"}, "", None),
    ({"rule": "FREQ=SECONDLY"}, "", None),
])
def test_a_repetition_said_in_words_becomes_the_rule_the_screen_accepts(asked, base, rule):
    assert repeat_rule(asked.pop("repeat", ""), base=base, **asked) == rule


def test_whole_days_moved_without_an_end_keep_their_length():
    """« Décale mes vacances au 10 » : sans fin ni durée, l'outil promet la même durée (``voix.yaml``)."""
    trip = whole_days("2026-06-01", "2026-06-05")
    assert span_of("2026-06-10", "", None, False, PARIS, current=trip) == whole_days("2026-06-10", "2026-06-14")
    assert span_of("", "", None, True, PARIS, current=trip) == trip
    assert span_of("2026-06-10", "2026-06-11", None, False, PARIS, current=trip) == whole_days("2026-06-10",
                                                                                              "2026-06-11")
