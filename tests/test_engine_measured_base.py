"""Tests for the measured base load, used while the battery is high."""

from datetime import datetime, timedelta

import pytest
from gaussolar_engine import Action, Command, Engine, LoadConfig

from tests.engine_config import config as engine_config

T0 = datetime(2026, 12, 20, 12, 0, 0)
RAD1 = LoadConfig("radiator_1", 1600, priority=1)
# A 1600 W load needs 1.25 x 1600 = 2000 W on top of the base load.
FIXED = 900
MEASURED = 300


def m(value: float) -> timedelta:
    return timedelta(minutes=value)


def engine(**config) -> Engine:
    config.setdefault("has_battery_sensor", True)
    config.setdefault("battery_limits", ((50.0, 1),))
    config.setdefault("measured_base_from_pct", 90.0)
    return Engine(engine_config(base_load_w=FIXED, **config), [RAD1])


def run(e: Engine, production: float, battery: float | None, measured: float | None, minutes: float):
    commands = []
    for step in range(int(minutes * 6) + 1):
        commands += e.evaluate(
            T0 + timedelta(seconds=10 * step), production, battery_pct=battery, measured_base_w=measured
        )
    return commands


def test_high_battery_starts_with_the_measured_base():
    e = engine()
    # 2400 W: enough over the measured 300 W, not over the fixed 900 W.
    assert run(e, 2400, 95, MEASURED, 10) == [Command("radiator_1", Action.TURN_ON)]
    assert e.base_measured
    assert e.base_load_w == MEASURED


def test_at_the_threshold_it_is_measured():
    e = engine()
    assert run(e, 2400, 90, MEASURED, 10) == [Command("radiator_1", Action.TURN_ON)]


@pytest.mark.parametrize(
    ("battery", "measured", "config"),
    [
        (89, MEASURED, {}),  # battery below the threshold
        (None, MEASURED, {}),  # battery unknown
        (95, None, {}),  # no measurement
        (95, MEASURED, {"measured_base_from_pct": None}),  # turned off
    ],
)
def test_otherwise_the_fixed_base_is_used(battery, measured, config):
    e = engine(**config)
    assert run(e, 2400, battery, measured, 12) == []
    assert not e.base_measured
    assert e.base_load_w == FIXED


def test_a_negative_measurement_counts_as_zero():
    e = engine()
    e.evaluate(T0, 2400, battery_pct=95, measured_base_w=-200)
    assert e.base_load_w == 0


def test_the_stop_rule_uses_the_measured_base_too():
    e = engine()
    run(e, 2400, 95, MEASURED, 10)
    later = T0 + m(11)
    # 2000 W covers 300 + 1600: it stays on (the fixed 900 would cut it).
    for step in range(13):
        assert e.evaluate(later + timedelta(seconds=10 * step), 2000, battery_pct=95, measured_base_w=MEASURED) == []
    # With the battery below the threshold the fixed one applies again.
    later += m(3)
    commands = []
    for step in range(13):
        commands += e.evaluate(later + timedelta(seconds=10 * step), 2000, battery_pct=85, measured_base_w=MEASURED)
    assert commands == [Command("radiator_1", Action.TURN_OFF)]


def test_threshold_must_be_a_percentage():
    with pytest.raises(ValueError):
        engine(measured_base_from_pct=0)
    with pytest.raises(ValueError):
        engine(measured_base_from_pct=101)
