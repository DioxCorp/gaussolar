"""Tests for the 1/10 rule, the Templar target and invalid load readings."""

import math
from datetime import datetime, timedelta

import pytest
from gaussolar_engine import (
    Action,
    Command,
    Engine,
    GlobalConfig,
    LoadConfig,
    LoadReading,
    LoadState,
    Purpose,
)

from tests.engine_config import config as engine_config

T0 = datetime(2026, 12, 12, 12, 0, 0)
TON = T0 + timedelta(minutes=10)  # when the first load starts in these tests
PLENTY = 100_000

RAD1 = LoadConfig("radiator_1", 1600, priority=1, has_power_meter=True)
RAD2 = LoadConfig("radiator_2", 1600, priority=2, has_power_meter=True)
TEMPER = LoadConfig(
    "radiator_t",
    1600,
    priority=1,
    purpose=Purpose.TEMPER,
    has_power_meter=True,
    temper_target_c=60,
)


def s(value: float) -> timedelta:
    return timedelta(seconds=value)


def m(value: float) -> timedelta:
    return timedelta(minutes=value)


def on(load_id: str) -> Command:
    return Command(load_id, Action.TURN_ON)


def off(load_id: str) -> Command:
    return Command(load_id, Action.TURN_OFF)


def reading(power: float | None = 1500, temp: float | None = None) -> LoadReading:
    return LoadReading(power_w=power, internal_temp_c=temp)


def started(*loads: LoadConfig, readings: dict | None = None) -> Engine:
    """Engine whose first load was started at TON with the normal start rule."""
    engine = Engine(engine_config(base_load_w=900), loads)
    readings = readings or {load.load_id: reading(temp=20) for load in loads}
    engine.evaluate(T0, PLENTY, readings)
    assert engine.evaluate(TON, PLENTY, readings) == [on(loads[0].load_id)]
    return engine


# -- 1/10 rule -----------------------------------------------------------------


def test_low_consumption_after_grace_for_one_minute_discharges():
    engine = started(RAD1)
    low = {"radiator_1": reading(5)}  # standby
    assert engine.evaluate(TON + s(30), PLENTY, low) == []  # grace
    assert engine.evaluate(TON + m(1), PLENTY, low) == []  # count starts
    assert engine.evaluate(TON + s(119), PLENTY, low) == []
    assert engine.evaluate(TON + m(2), PLENTY, low) == [off("radiator_1")]
    assert engine.load_state("radiator_1") is LoadState.DISCHARGED
    assert engine.active_load_ids == ()


def test_normal_consumption_never_discharges():
    engine = started(RAD1)
    for step in range(1, 120):
        assert engine.evaluate(TON + m(step), PLENTY, {"radiator_1": reading(1550)}) == []
    assert engine.load_state("radiator_1") is LoadState.CHARGING


def test_exactly_one_tenth_is_not_below():
    engine = started(RAD1)
    for step in range(1, 10):
        assert engine.evaluate(TON + m(step), PLENTY, {"radiator_1": reading(160)}) == []


def test_consumption_back_up_restarts_the_minute():
    engine = started(RAD1)
    engine.evaluate(TON + m(1), PLENTY, {"radiator_1": reading(5)})
    engine.evaluate(TON + s(90), PLENTY, {"radiator_1": reading(1500)})
    engine.evaluate(TON + s(100), PLENTY, {"radiator_1": reading(5)})
    assert engine.evaluate(TON + s(159), PLENTY, {"radiator_1": reading(5)}) == []
    assert engine.evaluate(TON + s(160), PLENTY, {"radiator_1": reading(5)}) == [
        off("radiator_1")
    ]


def test_discharged_load_frees_its_slot_and_does_not_come_back():
    readings = {"radiator_1": reading(5), "radiator_2": reading(5)}
    engine = started(RAD1, RAD2)
    engine.evaluate(TON + m(1), PLENTY, readings)
    assert engine.evaluate(TON + m(2), PLENTY, readings) == [off("radiator_1")]
    assert engine.committed_power_w == 0
    assert engine.next_candidate() == RAD2
    # radiator_2 starts after its own 10 minutes; radiator_1 never comes back.
    commands = []
    for step in range(3, 180):
        commands += engine.evaluate(TON + m(step), PLENTY, {"radiator_1": reading(5), "radiator_2": reading(1500)})
    assert commands == [on("radiator_2")]
    assert engine.load_state("radiator_1") is LoadState.DISCHARGED


def test_cutoff_ratio_is_per_load():
    load = LoadConfig("radiator_1", 1600, priority=1, has_power_meter=True, cutoff_ratio=0.2)
    engine = started(load)
    engine.evaluate(TON + m(1), PLENTY, {"radiator_1": reading(300)})  # < 320 W
    assert engine.evaluate(TON + m(2), PLENTY, {"radiator_1": reading(300)}) == [
        off("radiator_1")
    ]


def test_without_power_meter_the_rule_does_not_apply():
    load = LoadConfig("water_heater", 1600, priority=1)
    engine = started(load, readings={})
    for step in range(1, 60):
        assert engine.evaluate(TON + m(step), PLENTY) == []
    assert engine.load_state("water_heater") is LoadState.CHARGING


def test_grace_and_hold_are_configurable():
    engine = Engine(
        engine_config(base_load_w=900, cutoff_grace=m(3), cutoff_hold=m(2)), [RAD1]
    )
    low = {"radiator_1": reading(5)}
    engine.evaluate(T0, PLENTY, {"radiator_1": reading(1500)})
    engine.evaluate(TON, PLENTY, {"radiator_1": reading(1500)})
    assert engine.evaluate(TON + m(2), PLENTY, low) == []  # still in grace
    engine.evaluate(TON + m(3), PLENTY, low)
    assert engine.evaluate(TON + s(299), PLENTY, low) == []
    assert engine.evaluate(TON + m(5), PLENTY, low) == [off("radiator_1")]


# -- Templar -------------------------------------------------------------------


def test_templar_is_tempering_while_below_target():
    engine = started(TEMPER, readings={"radiator_t": reading(temp=40)})
    for step in range(1, 30):
        assert engine.evaluate(TON + m(step), PLENTY, {"radiator_t": reading(temp=55)}) == []
    assert engine.load_state("radiator_t") is LoadState.TEMPERING


def test_templar_target_reached_discharges_at_once():
    engine = started(TEMPER, readings={"radiator_t": reading(temp=40)})
    assert engine.evaluate(TON + s(20), PLENTY, {"radiator_t": reading(temp=60)}) == [
        off("radiator_t")
    ]
    assert engine.load_state("radiator_t") is LoadState.DISCHARGED


def test_templar_already_at_target_is_discharged_without_starting():
    rad2 = LoadConfig("radiator_2", 1600, priority=2)
    engine = Engine(engine_config(base_load_w=900), [TEMPER, rad2])
    readings = {"radiator_t": reading(power=3, temp=70)}
    assert engine.evaluate(T0, PLENTY, readings) == []
    assert engine.load_state("radiator_t") is LoadState.DISCHARGED
    assert engine.next_candidate() == rad2


def test_templar_also_follows_the_one_tenth_rule():
    engine = started(TEMPER, readings={"radiator_t": reading(temp=40)})
    low = {"radiator_t": reading(power=5, temp=45)}  # own thermostat cut early
    engine.evaluate(TON + m(1), PLENTY, low)
    assert engine.evaluate(TON + m(2), PLENTY, low) == [off("radiator_t")]
    assert engine.load_state("radiator_t") is LoadState.DISCHARGED


@pytest.mark.parametrize(
    "kwargs",
    [
        {"purpose": Purpose.TEMPER},
        {"purpose": Purpose.TEMPER, "temper_target_c": 130},
        {"purpose": Purpose.TEMPER, "temper_target_c": 0},
        {"temper_target_c": 60},  # target without Templar
        {"cutoff_ratio": 0},
        {"cutoff_ratio": 1},
    ],
)
def test_invalid_load_settings_are_rejected(kwargs):
    with pytest.raises(ValueError):
        LoadConfig("radiator_1", 1600, priority=1, **kwargs)


# -- invalid readings: NO_READING ----------------------------------------------


def test_lost_power_reading_for_one_minute_switches_off_and_skips():
    engine = started(RAD1, RAD2)
    lost = {"radiator_1": reading(None), "radiator_2": reading(5)}
    assert engine.evaluate(TON + s(10), PLENTY, lost) == []
    assert engine.evaluate(TON + s(69), PLENTY, lost) == []
    assert engine.evaluate(TON + s(70), PLENTY, lost) == [off("radiator_1")]
    assert engine.load_state("radiator_1") is LoadState.NO_READING
    assert engine.next_candidate() == RAD2


def test_short_reading_glitch_changes_nothing():
    engine = started(RAD1)
    engine.evaluate(TON + m(5), PLENTY, {"radiator_1": reading(None)})
    assert engine.evaluate(TON + s(330), PLENTY, {"radiator_1": reading(1500)}) == []
    assert engine.evaluate(TON + m(20), PLENTY, {"radiator_1": reading(1500)}) == []
    assert engine.load_state("radiator_1") is LoadState.CHARGING


def test_reading_back_returns_to_waiting_and_restarts_normally():
    engine = started(RAD1)
    engine.evaluate(TON + m(1), PLENTY, {"radiator_1": reading(None)})
    engine.evaluate(TON + m(2), PLENTY, {"radiator_1": reading(None)})
    assert engine.load_state("radiator_1") is LoadState.NO_READING

    back = TON + m(30)
    assert engine.evaluate(back, PLENTY, {"radiator_1": reading(3)}) == []
    assert engine.load_state("radiator_1") is LoadState.WAITING
    assert engine.evaluate(back + m(9), PLENTY, {"radiator_1": reading(3)}) == []
    assert engine.evaluate(back + m(10), PLENTY, {"radiator_1": reading(3)}) == [
        on("radiator_1")
    ]


def test_missing_reading_counts_as_invalid():
    engine = started(RAD1)
    engine.evaluate(TON + m(1), PLENTY, {})
    assert engine.evaluate(TON + m(2), PLENTY, {}) == [off("radiator_1")]
    assert engine.load_state("radiator_1") is LoadState.NO_READING


@pytest.mark.parametrize("temp", [None, 126, math.nan])
def test_invalid_internal_probe_is_never_cold(temp):
    engine = started(TEMPER, readings={"radiator_t": reading(temp=40)})
    bad = {"radiator_t": reading(temp=temp)}
    engine.evaluate(TON + m(1), PLENTY, bad)
    assert engine.evaluate(TON + m(2), PLENTY, bad) == [off("radiator_t")]
    assert engine.load_state("radiator_t") is LoadState.NO_READING


def test_waiting_load_with_invalid_reading_does_not_start_and_is_skipped():
    engine = Engine(engine_config(base_load_w=900), [RAD1, RAD2])
    good = {"radiator_1": reading(3), "radiator_2": reading(3)}
    engine.evaluate(T0, PLENTY, good)
    bad = {"radiator_1": reading(None), "radiator_2": reading(3)}
    # Its 10 minutes are up but the reading is invalid: no start.
    assert engine.evaluate(T0 + s(600), PLENTY, bad) == []
    # After the tolerance it is NO_READING and the next one takes the turn.
    assert engine.evaluate(T0 + s(660), PLENTY, bad) == []
    assert engine.load_state("radiator_1") is LoadState.NO_READING
    assert engine.next_candidate() == RAD2


def test_reading_tolerance_is_configurable():
    engine = Engine(
        engine_config(base_load_w=900, load_reading_tolerance=m(3)), [RAD1]
    )
    engine.evaluate(T0, PLENTY, {"radiator_1": reading(1500)})
    engine.evaluate(TON, PLENTY, {"radiator_1": reading(1500)})
    engine.evaluate(TON + m(1), PLENTY, {"radiator_1": reading(None)})
    assert engine.evaluate(TON + m(3), PLENTY, {"radiator_1": reading(None)}) == []
    assert engine.evaluate(TON + m(4), PLENTY, {"radiator_1": reading(None)}) == [
        off("radiator_1")
    ]


# -- timers for the HA glue ----------------------------------------------------


def test_next_check_at_covers_grace_hold_and_reading_tolerance():
    engine = started(RAD1)
    assert engine.next_check_at() == TON + m(1)  # end of grace
    engine.evaluate(TON + m(1), PLENTY, {"radiator_1": reading(1500)})
    assert engine.next_check_at() is None  # past grace, consuming normally
    engine.evaluate(TON + m(3), PLENTY, {"radiator_1": reading(5)})
    assert engine.next_check_at() == TON + m(4)  # end of hold
    engine.evaluate(TON + s(200), PLENTY, {"radiator_1": reading(None)})
    assert engine.next_check_at() == TON + m(4)  # earliest of hold and tolerance
