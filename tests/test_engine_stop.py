"""Tests for shutdown: staggered LIFO on low production and loss of reading."""

from datetime import datetime, timedelta

import pytest
from gaussolar_engine import (
    Action,
    Command,
    Engine,
    GlobalConfig,
    LoadConfig,
    LoadState,
)

from tests.engine_config import config as engine_config

T0 = datetime(2026, 12, 12, 12, 0, 0)
START_DELAY = timedelta(minutes=10)

RAD1 = LoadConfig("radiator_1", nominal_power_w=1600, priority=1)
RAD2 = LoadConfig("radiator_2", nominal_power_w=1600, priority=2)
RAD3 = LoadConfig("radiator_3", nominal_power_w=1000, priority=3)


def seconds(value: float) -> timedelta:
    return timedelta(seconds=value)


def minutes(value: float) -> timedelta:
    return timedelta(minutes=value)


def off(load_id: str) -> Command:
    return Command(load_id, Action.TURN_OFF)


def on(load_id: str) -> Command:
    return Command(load_id, Action.TURN_ON)


def running_engine(*loads: LoadConfig, **config) -> Engine:
    """Engine with every load already ON, started with the normal start rule."""
    config.setdefault("base_load_w", 900)
    engine = Engine(engine_config(**config), loads)
    moment = T0 - timedelta(hours=2)
    for load in loads:
        engine.evaluate(moment, 100_000)
        moment += START_DELAY
        assert engine.evaluate(moment, 100_000) == [on(load.load_id)]
        moment += seconds(1)
    return engine


# -- low production: 1 minute, LIFO, one by one --------------------------------


def test_shortfall_for_one_minute_turns_off_the_last_load():
    engine = running_engine(RAD1, RAD2)  # needs 900 + 3200 = 4100 W
    assert engine.evaluate(T0, 4000) == []
    assert engine.evaluate(T0 + seconds(59), 4000) == []
    assert engine.evaluate(T0 + seconds(60), 4000) == [off("radiator_2")]
    assert engine.active_load_ids == ("radiator_1",)


def test_production_back_within_the_minute_cancels_the_shutdown():
    engine = running_engine(RAD1, RAD2)
    engine.evaluate(T0, 4000)
    engine.evaluate(T0 + seconds(30), 4200)  # recovered
    engine.evaluate(T0 + seconds(40), 4000)  # short again: new minute
    assert engine.evaluate(T0 + seconds(90), 4000) == []
    assert engine.evaluate(T0 + seconds(100), 4000) == [off("radiator_2")]


def test_no_margin_when_switching_off():
    engine = running_engine(RAD1, RAD2)
    # Exactly base + loads ON: covered, nothing switches off.
    for step in range(0, 301, 30):
        assert engine.evaluate(T0 + seconds(step), 4100) == []
    assert engine.active_load_ids == ("radiator_1", "radiator_2")


def test_staggered_one_load_per_minute():
    engine = running_engine(RAD1, RAD2, RAD3)
    engine.evaluate(T0, 1000)
    assert engine.evaluate(T0 + minutes(1), 1000) == [off("radiator_3")]
    assert engine.evaluate(T0 + seconds(119), 1000) == []
    assert engine.evaluate(T0 + minutes(2), 1000) == [off("radiator_2")]
    assert engine.evaluate(T0 + minutes(3), 1000) == [off("radiator_1")]
    assert engine.active_load_ids == ()
    assert engine.evaluate(T0 + minutes(4), 1000) == []


def test_stops_switching_off_once_production_covers_the_rest():
    engine = running_engine(RAD1, RAD2, RAD3)  # needs 900 + 4200 = 5100 W
    engine.evaluate(T0, 3500)
    assert engine.evaluate(T0 + minutes(1), 3500) == [off("radiator_3")]
    # Now needs 900 + 3200 = 4100 W: still short.
    assert engine.evaluate(T0 + minutes(2), 3500) == [off("radiator_2")]
    # Now needs 900 + 1600 = 2500 W: covered.
    for step in range(3, 20):
        assert engine.evaluate(T0 + minutes(step), 3500) == []
    assert engine.active_load_ids == ("radiator_1",)


def test_stop_delay_is_configurable():
    engine = running_engine(RAD1, RAD2, stop_delay=minutes(2))
    engine.evaluate(T0, 4000)
    assert engine.evaluate(T0 + minutes(1), 4000) == []
    assert engine.evaluate(T0 + minutes(2), 4000) == [off("radiator_2")]


# -- after switching off: WAITING, and it can start again ---------------------


def test_switched_off_load_is_waiting_not_finished():
    engine = running_engine(RAD1, RAD2)
    engine.evaluate(T0, 4000)
    engine.evaluate(T0 + minutes(1), 4000)
    assert engine.load_state("radiator_1") is LoadState.CHARGING
    assert engine.load_state("radiator_2") is LoadState.WAITING
    assert engine.next_candidate() == RAD2


def test_switched_off_load_restarts_with_the_normal_start_rule():
    engine = running_engine(RAD1, RAD2)
    engine.evaluate(T0, 4000)
    engine.evaluate(T0 + minutes(1), 4000)  # radiator_2 OFF

    # radiator_2 needs 900 + 1600 + 2000 = 4500 W for 10 minutes.
    back = T0 + minutes(5)
    assert engine.evaluate(back, 4500) == []
    assert engine.evaluate(back + minutes(9), 4500) == []
    assert engine.evaluate(back + minutes(10), 4500) == [on("radiator_2")]


def test_never_starts_while_production_is_short():
    engine = running_engine(RAD1, RAD2, RAD3)
    for step in range(0, 600, 10):
        commands = engine.evaluate(T0 + seconds(step), 1000)
        assert all(command.action is Action.TURN_OFF for command in commands)


# -- loss of the production reading (option A) --------------------------------


def test_lost_reading_keeps_loads_on_for_five_minutes_then_all_off():
    engine = running_engine(RAD1, RAD2, RAD3)
    assert engine.evaluate(T0, None) == []
    assert engine.evaluate(T0 + minutes(1), None) == []  # no 1-minute cut
    assert engine.evaluate(T0 + seconds(299), None) == []
    assert engine.evaluate(T0 + minutes(5), None) == [
        off("radiator_3"),
        off("radiator_2"),
        off("radiator_1"),
    ]
    assert engine.active_load_ids == ()
    assert engine.load_state("radiator_1") is LoadState.WAITING


def test_reading_back_within_five_minutes_changes_nothing():
    engine = running_engine(RAD1, RAD2)
    engine.evaluate(T0, None)
    assert engine.evaluate(T0 + minutes(4), 5000) == []
    assert engine.active_load_ids == ("radiator_1", "radiator_2")
    # A second outage needs its own full 5 minutes.
    engine.evaluate(T0 + minutes(6), None)
    assert engine.evaluate(T0 + minutes(10), None) == []
    assert engine.evaluate(T0 + minutes(11), None) == [
        off("radiator_2"),
        off("radiator_1"),
    ]


def test_low_production_after_the_reading_returns_gets_a_fresh_minute():
    engine = running_engine(RAD1, RAD2)
    engine.evaluate(T0, 4000)  # short
    engine.evaluate(T0 + seconds(30), None)  # reading lost
    engine.evaluate(T0 + minutes(2), 4000)  # back, still short: new minute
    assert engine.evaluate(T0 + seconds(179), 4000) == []
    assert engine.evaluate(T0 + minutes(3), 4000) == [off("radiator_2")]


def test_unavailable_timeout_is_configurable():
    engine = running_engine(RAD1, production_unavailable_timeout=minutes(2))
    engine.evaluate(T0, None)
    assert engine.evaluate(T0 + minutes(2), None) == [off("radiator_1")]


def test_lost_reading_with_nothing_on_does_nothing():
    engine = Engine(engine_config(base_load_w=900), [RAD1])
    for step in range(0, 31, 5):
        assert engine.evaluate(T0 + minutes(step), None) == []
    assert engine.next_check_at() is None


# -- timers for the HA glue -----------------------------------------------------


def test_next_check_at_covers_shutdown_timers():
    engine = running_engine(RAD1, RAD2)
    engine.evaluate(T0, 4000)
    assert engine.next_check_at() == T0 + minutes(1)
    engine.evaluate(T0 + seconds(10), None)
    assert engine.next_check_at() == T0 + seconds(10) + minutes(5)


def test_load_state_rejects_unknown_ids():
    engine = Engine(engine_config(base_load_w=900), [RAD1])
    with pytest.raises(KeyError):
        engine.load_state("nope")
