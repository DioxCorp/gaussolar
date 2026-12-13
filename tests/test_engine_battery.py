"""Tests for the low-battery limit on simultaneous loads."""

import math
from datetime import datetime, timedelta

import pytest
from gaussolar_engine import Action, Command, Engine, GlobalConfig, LoadConfig

T0 = datetime(2026, 12, 12, 12, 0, 0)
PLENTY = 100_000
RAD1 = LoadConfig("radiator_1", 1600, priority=1)
RAD2 = LoadConfig("radiator_2", 1600, priority=2)
RAD3 = LoadConfig("radiator_3", 1600, priority=3)


def s(value: float) -> timedelta:
    return timedelta(seconds=value)


def m(value: float) -> timedelta:
    return timedelta(minutes=value)


def on(load_id: str) -> Command:
    return Command(load_id, Action.TURN_ON)


def off(load_id: str) -> Command:
    return Command(load_id, Action.TURN_OFF)


def running(*loads: LoadConfig, **config) -> Engine:
    """All loads ON with the battery full; ends at T0."""
    config.setdefault("has_battery_sensor", True)
    engine = Engine(GlobalConfig(base_load_w=900, **config), loads)
    moment = T0 - m(10 * len(loads)) - s(len(loads))
    for load in loads:
        engine.evaluate(moment, PLENTY, battery_pct=90)
        moment += m(10)
        assert engine.evaluate(moment, PLENTY, battery_pct=90) == [on(load.load_id)]
        moment += s(1)
    return engine


# -- shedding down to the limit ------------------------------------------------


def test_low_battery_sheds_down_to_one_load_one_per_minute():
    engine = running(RAD1, RAD2, RAD3)
    assert engine.evaluate(T0, PLENTY, battery_pct=49) == []
    assert engine.battery_low
    assert engine.evaluate(T0 + s(59), PLENTY, battery_pct=49) == []
    assert engine.evaluate(T0 + m(1), PLENTY, battery_pct=49) == [off("radiator_3")]
    assert engine.evaluate(T0 + s(119), PLENTY, battery_pct=49) == []
    assert engine.evaluate(T0 + m(2), PLENTY, battery_pct=49) == [off("radiator_2")]
    for step in range(3, 30):
        assert engine.evaluate(T0 + m(step), PLENTY, battery_pct=40) == []
    assert engine.active_load_ids == ("radiator_1",)


def test_battery_back_within_the_minute_cancels_the_shedding():
    engine = running(RAD1, RAD2)
    engine.evaluate(T0, PLENTY, battery_pct=49)
    engine.evaluate(T0 + s(30), PLENTY, battery_pct=50)  # exactly 50: not low
    assert not engine.battery_low
    engine.evaluate(T0 + s(40), PLENTY, battery_pct=49)  # new minute
    assert engine.evaluate(T0 + s(99), PLENTY, battery_pct=49) == []
    assert engine.evaluate(T0 + s(100), PLENTY, battery_pct=49) == [off("radiator_2")]


def test_unavailable_battery_counts_as_low():
    engine = running(RAD1, RAD2)
    engine.evaluate(T0, PLENTY, battery_pct=None)
    assert engine.battery_low
    assert engine.evaluate(T0 + m(1), PLENTY, battery_pct=None) == [off("radiator_2")]


@pytest.mark.parametrize("value", [math.nan, -1, 101])
def test_impossible_battery_values_count_as_low(value):
    engine = running(RAD1)
    engine.evaluate(T0, PLENTY, battery_pct=value)
    assert engine.battery_low


def test_without_battery_sensor_there_is_no_limit():
    engine = running(RAD1, RAD2, RAD3, has_battery_sensor=False)
    for step in range(0, 30):
        assert engine.evaluate(T0 + m(step), PLENTY, battery_pct=None) == []
    assert not engine.battery_low
    assert len(engine.active_load_ids) == 3


# -- starting with low battery ---------------------------------------------------


def test_low_battery_allows_only_one_load_to_start():
    engine = Engine(GlobalConfig(base_load_w=900, has_battery_sensor=True), [RAD1, RAD2])
    engine.evaluate(T0, PLENTY, battery_pct=30)
    assert engine.evaluate(T0 + m(10), PLENTY, battery_pct=30) == [on("radiator_1")]
    for step in range(11, 120):
        assert engine.evaluate(T0 + m(step), PLENTY, battery_pct=30) == []
    assert engine.active_load_ids == ("radiator_1",)


def test_after_recovery_more_loads_start_with_the_normal_ten_minutes():
    engine = running(RAD1, RAD2)
    engine.evaluate(T0, PLENTY, battery_pct=45)
    engine.evaluate(T0 + m(1), PLENTY, battery_pct=45)  # radiator_2 OFF
    # Long low period: the count for radiator_2 must not run meanwhile.
    for step in range(2, 60):
        engine.evaluate(T0 + m(step), PLENTY, battery_pct=45)
    recovered = T0 + m(60)
    assert engine.evaluate(recovered, PLENTY, battery_pct=51) == []
    assert engine.evaluate(recovered + m(9), PLENTY, battery_pct=55) == []
    assert engine.evaluate(recovered + m(10), PLENTY, battery_pct=55) == [
        on("radiator_2")
    ]


def test_threshold_and_limit_are_configurable():
    engine = running(RAD1, RAD2, RAD3, battery_low_threshold_pct=30, low_battery_max_loads=2)
    assert engine.evaluate(T0, PLENTY, battery_pct=35) == []
    assert not engine.battery_low
    engine.evaluate(T0 + m(1), PLENTY, battery_pct=25)
    assert engine.evaluate(T0 + m(2), PLENTY, battery_pct=25) == [off("radiator_3")]
    assert engine.evaluate(T0 + m(3), PLENTY, battery_pct=25) == []
    assert engine.active_load_ids == ("radiator_1", "radiator_2")


def test_next_check_at_covers_battery_shedding():
    engine = running(RAD1, RAD2)
    engine.evaluate(T0, PLENTY, battery_pct=40)
    assert engine.next_check_at() == T0 + m(1)
