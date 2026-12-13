"""The consumers' state history for the panel's bar chart."""

from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from custom_components.gaussolar.state_history import LAST_24_HOURS, NO_DATA, period, spans

T0 = datetime(2026, 12, 13, 0, 0, tzinfo=timezone.utc)


def ms(minutes: float) -> int:
    return int((T0 + timedelta(minutes=minutes)).timestamp() * 1000)


def at(minutes: float) -> datetime:
    return T0 + timedelta(minutes=minutes)


def test_spans_cover_the_period_back_to_back():
    changes = [
        (at(-30), "waiting"),  # Its state when the period starts.
        (at(60), "charging"),
        (at(90), "charging"),  # Same state again: merged.
        (at(120), "unavailable"),
        (at(130), "waiting"),
        (at(300), "forced"),  # After the end: ignored.
    ]
    assert spans(changes, at(0), at(240)) == [
        {"state": "waiting", "start": ms(0), "end": ms(60)},
        {"state": "charging", "start": ms(60), "end": ms(120)},
        {"state": NO_DATA, "start": ms(120), "end": ms(130)},
        {"state": "waiting", "start": ms(130), "end": ms(240)},
    ]


def test_no_history_is_no_data():
    assert spans([], at(0), at(60)) == [{"state": NO_DATA, "start": ms(0), "end": ms(60)}]
    assert spans([(at(30), "charging")], at(0), at(60)) == [
        {"state": NO_DATA, "start": ms(0), "end": ms(30)},
        {"state": "charging", "start": ms(30), "end": ms(60)},
    ]


def test_last_state_at_one_instant_wins():
    changes = [(at(-5), "waiting"), (at(-1), "charging")]
    assert spans(changes, at(0), at(10)) == [
        {"state": "charging", "start": ms(0), "end": ms(10)}
    ]


def test_period_is_today_from_midnight_to_midnight_by_default():
    now = datetime(2026, 12, 13, 15, 30, tzinfo=timezone.utc)
    start, end, until = period(None, now)
    assert start == datetime(2026, 12, 13, 0, 0, tzinfo=timezone.utc)
    assert end == datetime(2026, 12, 14, 0, 0, tzinfo=timezone.utc)
    assert until == now  # The rest of the day is still to come.


def test_period_of_a_past_day_or_the_last_24_hours():
    now = datetime(2026, 12, 13, 15, 30, tzinfo=timezone.utc)
    start, end, until = period("2026-12-12", now)
    assert end - start == timedelta(days=1)
    assert until == end
    assert period(LAST_24_HOURS, now) == (now - timedelta(hours=24), now, now)
    start, end, until = period("2026-12-20", now)  # Not yet: nothing to show.
    assert until == start
