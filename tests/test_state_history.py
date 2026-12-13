"""The consumers' state history for the panel's bar chart."""

from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from custom_components.gaussolar.state_history import NO_DATA, period, spans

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


def test_period_is_the_last_24_hours_or_one_local_day():
    now = datetime(2026, 12, 13, 15, 0, tzinfo=timezone.utc)
    assert period(None, now) == (now - timedelta(hours=24), now)
    start, end = period("2026-12-12", now)
    assert end - start == timedelta(days=1)
    start, end = period("2026-12-13", now)
    assert end == now  # Today: up to now.
