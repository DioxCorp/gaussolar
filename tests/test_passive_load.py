"""Tests for the house's own load, measured (5-minute average)."""

from datetime import datetime, timedelta

import pytest

pytest.importorskip("homeassistant")

from custom_components.gaussolar.passive_load import (
    PassiveLoadAverage,
    passive_load_w,
)

T0 = datetime(2026, 12, 20, 12, 0, 0)


def m(value: float) -> timedelta:
    return timedelta(minutes=value)


def test_passive_load_formula():
    # 3000 produced, 1500 sent to the grid, 500 into the battery, 600 in loads.
    assert passive_load_w(3000, -1500, -500, [600, 0]) == 400
    # Drawing from the grid and the battery discharging add up.
    assert passive_load_w(0, 300, 200, []) == 500


@pytest.mark.parametrize(
    "args",
    [
        (None, 0, 0, []),
        (0, None, 0, []),
        (0, 0, None, []),
        (0, 0, 0, [100, None]),
        (float("nan"), 0, 0, []),
    ],
)
def test_passive_load_needs_every_reading(args):
    assert passive_load_w(*args) is None


def test_average_needs_the_whole_window():
    avg = PassiveLoadAverage()
    avg.add(T0, 400)
    assert avg.average(T0 + m(4.9)) is None
    assert avg.average(T0 + m(5)) == 400


def test_average_is_weighted_by_time():
    avg = PassiveLoadAverage()
    avg.add(T0, 400)
    avg.add(T0 + m(4), 1400)  # 4 min at 400, 1 min at 1400
    assert avg.average(T0 + m(5)) == pytest.approx(600)
    # A minute later only the last 5 minutes count: 3 at 400, 2 at 1400.
    assert avg.average(T0 + m(6)) == pytest.approx(800)


def test_a_missing_reading_blocks_the_average_for_five_minutes():
    avg = PassiveLoadAverage()
    avg.add(T0, 400)
    avg.add(T0 + m(5), None)
    avg.add(T0 + m(6), 500)
    assert avg.average(T0 + m(6)) is None
    assert avg.average(T0 + m(10.9)) is None
    assert avg.average(T0 + m(11)) == 500


def test_old_samples_are_dropped():
    avg = PassiveLoadAverage()
    for minute in range(60):
        avg.add(T0 + m(minute), minute)
    assert len(avg._samples) <= 7
    assert avg.average(T0 + m(59)) == pytest.approx((54 + 55 + 56 + 57 + 58) / 5)


def test_clock_going_back_starts_again():
    avg = PassiveLoadAverage()
    avg.add(T0, 400)
    avg.add(T0 - m(1), 300)
    assert avg.average(T0 + m(3.9)) is None
    assert avg.average(T0 + m(4)) == 300
