"""Tests for the data model and the start rule of the engine."""

import ast
import math
from datetime import datetime, timedelta
from pathlib import Path

import gaussolar_engine
import pytest
from gaussolar_engine import (
    Action,
    Command,
    Engine,
    GlobalConfig,
    LoadConfig,
    PowerReading,
    start_threshold_w,
    to_watts,
    total_production_w,
)

from tests.engine_config import config as engine_config

T0 = datetime(2026, 12, 12, 11, 0, 0)


def minutes(value: float) -> timedelta:
    return timedelta(minutes=value)


def make_engine(*loads: LoadConfig, **config) -> Engine:
    config.setdefault("base_load_w", 900)
    return Engine(engine_config(**config), loads)


RAD1 = LoadConfig("radiator_1", nominal_power_w=1600, priority=1)
RAD2 = LoadConfig("radiator_2", nominal_power_w=1600, priority=2)


# -- architecture -------------------------------------------------------------


def test_engine_does_not_import_homeassistant():
    tree = ast.parse(Path(gaussolar_engine.__file__).read_text())
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    assert not any(name.split(".")[0] == "homeassistant" for name in imported)


# -- units and production -----------------------------------------------------


@pytest.mark.parametrize(
    ("reading", "expected"),
    [
        (PowerReading(1500, "W"), 1500),
        (PowerReading(1.5, "kW"), 1500),
        (PowerReading(None, "W"), None),
        (PowerReading(math.nan, "W"), None),
        (PowerReading(1500, "MW?"), None),
    ],
)
def test_to_watts(reading, expected):
    assert to_watts(reading) == expected


def test_production_sums_several_sensors_in_watts():
    readings = [PowerReading(2000, "W"), PowerReading(1.5, "kW")]
    assert total_production_w(readings) == 3500


def test_production_unavailable_if_any_sensor_fails():
    readings = [PowerReading(2000, "W"), PowerReading(None, "kW")]
    assert total_production_w(readings) is None


def test_production_needs_at_least_one_sensor():
    with pytest.raises(ValueError):
        total_production_w([])


# -- configuration ------------------------------------------------------------


def test_global_config_defaults_match_decisions():
    config = GlobalConfig(base_load_w=900)
    assert config.start_margin == 1.25
    assert config.start_delay == minutes(5)
    assert config.start_dip_tolerance == minutes(1)
    assert config.stop_delay == minutes(1)
    assert config.production_unavailable_timeout == minutes(5)
    assert config.handover_delay == minutes(1)
    assert config.battery_limits == ((40, 1), (75, 2))
    assert (config.cycle_reset_time.hour, config.cycle_reset_time.minute) == (6, 0)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"base_load_w": -1},
        {"base_load_w": 900, "start_margin": 0.9},
        {"base_load_w": 900, "start_delay": minutes(-1)},
        {"base_load_w": 900, "handover_delay": minutes(-1)},
        {"base_load_w": 900, "battery_limits": ((101, 1),)},
        {"base_load_w": 900, "battery_limits": ((40, 0),)},
        {"base_load_w": 900, "battery_limits": ((75, 2), (40, 1))},
        {"base_load_w": 900, "battery_limits": ((40, 2), (75, 1))},
    ],
)
def test_global_config_rejects_invalid_values(kwargs):
    with pytest.raises(ValueError):
        GlobalConfig(**kwargs)


@pytest.mark.parametrize("power", [0, -100, math.nan])
def test_load_config_rejects_invalid_power(power):
    with pytest.raises(ValueError):
        LoadConfig("radiator_1", nominal_power_w=power, priority=1)


def test_engine_rejects_duplicate_ids_and_priorities():
    with pytest.raises(ValueError):
        make_engine(RAD1, LoadConfig("radiator_1", 1000, priority=5))
    with pytest.raises(ValueError):
        make_engine(RAD1, LoadConfig("radiator_9", 1000, priority=1))


# -- start threshold ----------------------------------------------------------


def test_threshold_example_from_decisions():
    # 900 W base, 1600 W radiators: first at 2900 W, second at 4500 W.
    assert start_threshold_w(900, 0, 1600, 1.25) == 2900
    assert start_threshold_w(900, 1600, 1600, 1.25) == 4500


def test_margin_of_one_means_one_to_one():
    assert start_threshold_w(900, 0, 1600, 1.0) == 2500


# -- 10-minute hold -----------------------------------------------------------


def test_starts_only_after_condition_held_ten_minutes():
    engine = make_engine(RAD1)
    assert engine.evaluate(T0, 2900) == []
    assert engine.evaluate(T0 + timedelta(minutes=9, seconds=59), 2900) == []
    assert engine.evaluate(T0 + minutes(10), 2900) == [
        Command("radiator_1", Action.TURN_ON)
    ]
    assert engine.active_load_ids == ("radiator_1",)


def test_below_threshold_never_starts():
    engine = make_engine(RAD1)
    for step in range(0, 61, 5):
        assert engine.evaluate(T0 + minutes(step), 2899) == []
    assert engine.active_load_ids == ()


def test_short_dip_is_ignored():
    engine = make_engine(RAD1)
    engine.evaluate(T0, 3000)
    engine.evaluate(T0 + minutes(5), 2000)  # cloud or glitch
    engine.evaluate(T0 + timedelta(minutes=5, seconds=50), 3000)  # back in 50 s
    assert engine.evaluate(T0 + minutes(10), 3000) == [
        Command("radiator_1", Action.TURN_ON)
    ]


def test_dip_of_exactly_the_tolerance_is_ignored():
    engine = make_engine(RAD1)
    engine.evaluate(T0, 3000)
    engine.evaluate(T0 + minutes(5), 2000)
    engine.evaluate(T0 + minutes(6), 3000)  # exactly 1 minute
    assert engine.evaluate(T0 + minutes(10), 3000) == [
        Command("radiator_1", Action.TURN_ON)
    ]


def test_long_dip_restarts_the_count():
    engine = make_engine(RAD1)
    engine.evaluate(T0, 3000)
    engine.evaluate(T0 + minutes(5), 2000)
    restart = T0 + timedelta(minutes=6, seconds=1)  # dip of 1 min 1 s
    engine.evaluate(restart, 3000)
    assert engine.evaluate(T0 + minutes(10), 3000) == []
    assert engine.evaluate(restart + minutes(9), 3000) == []
    assert engine.evaluate(restart + minutes(10), 3000) == [
        Command("radiator_1", Action.TURN_ON)
    ]


def test_never_starts_during_a_dip():
    engine = make_engine(RAD1)
    engine.evaluate(T0, 3000)
    engine.evaluate(T0 + timedelta(minutes=9, seconds=30), 2000)
    assert engine.evaluate(T0 + minutes(10), 2000) == []
    assert engine.evaluate(T0 + timedelta(minutes=10, seconds=20), 3000) == [
        Command("radiator_1", Action.TURN_ON)
    ]


def test_short_loss_of_production_reading_is_ignored():
    engine = make_engine(RAD1)
    engine.evaluate(T0, 3000)
    assert engine.evaluate(T0 + minutes(5), None) == []
    engine.evaluate(T0 + timedelta(minutes=5, seconds=30), 3000)
    assert engine.evaluate(T0 + minutes(10), 3000) == [
        Command("radiator_1", Action.TURN_ON)
    ]


def test_long_loss_of_production_reading_restarts_the_count():
    engine = make_engine(RAD1)
    engine.evaluate(T0, 3000)
    assert engine.evaluate(T0 + minutes(5), None) == []
    assert engine.evaluate(T0 + minutes(8), 3000) == []
    assert engine.evaluate(T0 + minutes(17), 3000) == []
    assert engine.evaluate(T0 + minutes(18), 3000) == [
        Command("radiator_1", Action.TURN_ON)
    ]


def test_unavailable_production_alone_never_starts():
    engine = make_engine(RAD1)
    for step in range(0, 61, 5):
        assert engine.evaluate(T0 + minutes(step), None) == []
    assert engine.active_load_ids == ()


def test_dip_tolerance_is_configurable():
    engine = make_engine(RAD1, start_dip_tolerance=timedelta(0))
    engine.evaluate(T0, 3000)
    engine.evaluate(T0 + minutes(5), 2000)
    engine.evaluate(T0 + timedelta(minutes=5, seconds=10), 3000)
    assert engine.evaluate(T0 + minutes(10), 3000) == []


def test_next_check_at_tells_the_glue_when_to_re_evaluate():
    engine = make_engine(RAD1)
    assert engine.next_check_at() is None
    engine.evaluate(T0, 1000)  # below threshold, no count running
    assert engine.next_check_at() is None
    engine.evaluate(T0 + minutes(1), 3000)
    assert engine.next_check_at() == T0 + minutes(11)
    engine.evaluate(T0 + minutes(2), 1000)  # short dip keeps the count
    assert engine.next_check_at() == T0 + minutes(11)


# -- reservation and priority -------------------------------------------------


def test_started_load_reserves_its_nominal_power():
    engine = make_engine(RAD1, RAD2)
    engine.evaluate(T0, 5000)
    engine.evaluate(T0 + minutes(10), 5000)
    assert engine.committed_power_w == 1600

    # The second needs 900 + 1600 + 2000 = 4500 W, held another 10 minutes.
    engine.evaluate(T0 + minutes(11), 4499)
    assert engine.evaluate(T0 + minutes(30), 4499) == []
    engine.evaluate(T0 + minutes(31), 4500)
    assert engine.evaluate(T0 + minutes(41), 4500) == [
        Command("radiator_2", Action.TURN_ON)
    ]
    assert engine.active_load_ids == ("radiator_1", "radiator_2")
    assert engine.committed_power_w == 3200


def test_strict_priority_never_skips_a_load_that_does_not_fit():
    big = LoadConfig("water_heater", nominal_power_w=3000, priority=1)
    small = LoadConfig("radiator_1", nominal_power_w=500, priority=2)
    engine = make_engine(small, big)  # order given does not matter
    # Enough for the small one (1525 W) but not for the big one (4650 W).
    for step in range(0, 61, 5):
        assert engine.evaluate(T0 + minutes(step), 3000) == []
    assert engine.next_candidate() == big


def test_nothing_left_to_start():
    engine = make_engine(RAD1, start_delay=timedelta(0))
    assert engine.evaluate(T0, 5000) == [Command("radiator_1", Action.TURN_ON)]
    assert engine.next_candidate() is None
    assert engine.evaluate(T0 + minutes(20), 99999) == []
