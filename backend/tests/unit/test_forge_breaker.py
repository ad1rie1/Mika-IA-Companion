"""Le disjoncteur d'une app (ADR 0398) : un bug l'arrête, un dehors en panne non — sauf s'il dure, et elle réessaie."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import httpx
import pytest

from mika.adapters.forge.http import outage
from mika.kernel.clock import DAY, HOUR, MINUTE
from mika.kernel.events import Origin
from mika.kernel.state import FrozenDict
from mika.plugins.forge import (
    HANDLED,
    PROBE_US,
    SWITCHED,
    TICKED,
    App,
    ForgeParams,
    ForgeState,
    _handled,
    _switched,
    _ticked,
    due_runs,
    outcomes,
)
from mika.plugins.forge.calls import ANSWER_KEPT, value_shown
from mika.ports.forge import CallResult

PARIS, T0 = ZoneInfo("Europe/Paris"), 100 * DAY
AWAY = CallResult(ok=False, error="HTTP 503 sur https://a.fr", outside=True)
BUG = CallResult(ok=False, error="KeyError: 'prix'")
OK = CallResult(ok=True)
P = ForgeParams()


class Life:
    """Une app et ce que ses appels lui font, au rythme qu'on lui donne."""

    def __init__(self, **app) -> None:
        self.state = ForgeState(apps=FrozenDict({"veille": App("Veille", 1, "interval:10m", since=T0, **app)}))
        self.told: list[str] = []

    @property
    def app(self) -> App:
        return self.state.apps["veille"]

    def _apply(self, draft, at: int) -> None:
        e = SimpleNamespace(data=draft.data, at=at, seq=at, correlation="appel", origin=Origin.PROCESS)
        reducer = {TICKED.name: _ticked, HANDLED.name: _handled, SWITCHED.name: _switched}.get(draft.type.name)
        if reducer is not None:
            self.state = reducer(self.state, e, None)

    def call(self, r: CallResult, at: int, *, service: str = "", events: bool = False) -> None:
        before = self.app
        drafts = outcomes("veille", before, [r], at, P, service=service, events=events)
        self._apply(HANDLED.draft(app="veille", upto=0, ok=r.ok, outside=r.outside) if events else
                    TICKED.draft(app="veille", ok=r.ok, error=r.error, service=service, outside=r.outside), at)
        for d in drafts:
            self._apply(d, at)
            self.told += [d.data.summary.text] if hasattr(d.data, "summary") else []


def test_a_bug_stops_the_app_after_five_failures_and_it_does_not_try_again():
    life = Life()
    for i in range(5):
        assert not life.app.broken
        life.call(BUG, T0 + i * 10 * MINUTE)
    assert "KeyError" in life.app.broken and not life.app.enabled and len(life.told) == 1
    assert due_runs(life.app, PARIS) == []  # réessayer ne répare pas un bug


def test_a_site_that_is_down_does_not_stop_the_app_until_it_lasts_a_day():
    """Une demi-heure de panne d'un site suffisait : cinq battements ratés, l'app hors service, une réparation
    lancée sur un code qui n'avait rien."""
    life = Life()
    at = T0
    while at < T0 + DAY:
        life.call(AWAY, at)
        assert life.app.enabled and life.app.failures == 0
        at += 30 * MINUTE
    life.call(AWAY, at)
    assert not life.app.enabled and "24 h" in life.app.broken and "503" in life.app.broken and len(life.told) == 1
    # hors service, elle réessaie une fois par heure, sans rien redire
    [(due, service)] = due_runs(life.app, PARIS)
    assert due == at + PROBE_US and service == ""
    life.call(AWAY, due)
    assert life.app.broken and len(life.told) == 1 and due_runs(life.app, PARIS)[0][0] == due + PROBE_US


def test_a_slow_app_is_not_stopped_by_two_bad_days():
    life = Life()
    for day in range(4):
        life.call(AWAY, T0 + day * DAY)
    assert life.app.enabled  # quatre échecs seulement : pas encore cinq
    life.call(AWAY, T0 + 4 * DAY)
    assert life.app.broken


def test_what_the_outside_breaks_never_hides_a_bug():
    life = Life()
    for i in range(4):
        life.call(BUG, T0 + 2 * i * MINUTE)
        life.call(AWAY, T0 + (2 * i + 1) * MINUTE)  # n'efface pas les échecs qui sont à elle
    life.call(BUG, T0 + HOUR)
    assert "KeyError" in life.app.broken and due_runs(life.app, PARIS) == []


def test_an_event_well_received_does_not_clear_the_failures_of_its_beat():
    life = Life()
    for i in range(5):
        life.call(BUG, T0 + i * 10 * MINUTE)
        life.call(OK, T0 + i * 10 * MINUTE + 1, events=True)
    assert life.app.broken
    listener = Life()
    for i in range(9):  # un événement ne se refait pas : le dehors en panne n'y compte pas
        listener.call(AWAY, T0 + i * DAY, events=True)
    assert listener.app.enabled and listener.app.event_failures == 0
    for i in range(5):
        listener.call(BUG, T0 + 10 * DAY + i, events=True)
    assert listener.app.broken


def test_a_service_comes_back_alone():
    life = Life(services=(("releve", "interval:1h"),))
    for i in range(26):
        life.call(AWAY, T0 + i * HOUR, service="releve")
    assert "releve" in life.app.broken_services and life.app.enabled
    assert [n for _, n in due_runs(life.app, PARIS)] == ["", "releve"]
    back = SWITCHED.draft(app="veille", state="enabled", reason="rétablie", service="releve")
    life._apply(back, T0 + 30 * HOUR)
    assert not life.app.broken_services and not life.app.away


def test_an_app_that_was_stopped_on_purpose_does_not_try_again():
    life = Life(away=FrozenDict({"": (T0, 9)}))
    life._apply(SWITCHED.draft(app="veille", state="broken", reason="503", outside=True), T0 + DAY)
    assert due_runs(life.app, PARIS)
    assert due_runs(replace(life.app, closed=True), PARIS) == [] == due_runs(replace(life.app, held=True), PARIS)
    life._apply(SWITCHED.draft(app="veille", state="disabled"), T0 + DAY)
    assert due_runs(life.app, PARIS) == []


@pytest.mark.parametrize(("got", "outside"), [
    (503, True), (429, True), (404, False), (401, False), (200, False),
    (httpx.ConnectTimeout("lent"), True), (TimeoutError("délai dépassé"), True), (ValueError("adresse privée"), False)])
def test_who_is_at_fault(got, outside):
    assert outage(got) is outside


def test_an_unresolved_name_is_the_outside():
    try:
        raise ValueError("« a.fr » ne se résout pas") from OSError("DNS")
    except ValueError as exc:
        assert outage(exc)


def test_a_long_result_says_it_is_cut():
    assert value_shown(["é"]) == '["é"]'
    long = value_shown(["x" * 100] * 200)
    assert len(long) <= ANSWER_KEPT and long.endswith(")") and "coupé" in long and "20800" in long.replace("\u202f", "")
