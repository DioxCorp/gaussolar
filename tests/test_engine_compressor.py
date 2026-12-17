"""Tests for air conditioners: the compressor rest after every unit stops,
and the compressor's meter trusted once the units have settled."""

from datetime import datetime, timedelta

import pytest

from gaussolar_engine import (
    Action,
    Command,
    Engine,
    GlobalConfig,
    LoadConfig,
    LoadReading,
    Mode,
    Purpose,
)

T0 = datetime(2026, 12, 17, 12, 0, 0)
BASE = 900
PLENTY = 100_000

# A multisplit: two indoor units on one compressor (500 W expected each).
AC1 = LoadConfig("ac_1", 500, priority=1, compressor="outdoor")
AC2 = LoadConfig("ac_2", 500, priority=2, compressor="outdoor")
# A single air conditioner, its own compressor.
SOLO = LoadConfig("ac_solo", 500, priority=3, compressor="ac_solo")
HEATER = LoadConfig("heater", 1000, priority=3)


def m(value: float) -> timedelta:
    return timedelta(minutes=value)


def on(load_id: str) -> Command:
    return Command(load_id, Action.TURN_ON)


def off(load_id: str) -> Command:
    return Command(load_id, Action.TURN_OFF)


def meter(power: float | None, *ids: str) -> dict[str, LoadReading]:
    return {load_id: LoadReading(power_w=power) for load_id in ids}


def engine(*loads: LoadConfig) -> Engine:
    return Engine(GlobalConfig(base_load_w=BASE), loads)


def run_until(e: Engine, start: datetime, end: datetime, production, readings=None):
    """Evaluate every 30 s; return (moment, commands) of each non-empty call."""
    seen = []
    now = start
    while now <= end:
        commands = e.evaluate(now, production, readings)
        if commands:
            seen.append((now, commands))
        now += timedelta(seconds=30)
    return seen


def test_air_conditioner_has_no_meter_of_its_own_nor_templar():
    with pytest.raises(ValueError):
        LoadConfig("ac", 500, priority=1, compressor="c", has_power_meter=True)
    with pytest.raises(ValueError):
        LoadConfig(
            "ac",
            500,
            priority=1,
            compressor="c",
            purpose=Purpose.TEMPER,
            temper_target_c=60,
        )


def test_no_restart_until_the_compressor_has_rested():
    e = engine(SOLO)
    assert run_until(e, T0, T0 + m(5), PLENTY) == [(T0 + m(5), [on("ac_solo")])]
    # Production falls: cut after one minute.
    cut = run_until(e, T0 + m(5.5), T0 + m(6.5), 0)
    assert cut == [(T0 + m(6.5), [off("ac_solo")])]
    stopped = T0 + m(6.5)
    assert e.compressor_resting_until("ac_solo") == stopped + m(5)
    # The sun is back at once: the 5-minute start wait would end at 11.5,
    # but the compressor rests until 11.5 too; at 11 it may not start.
    seen = run_until(e, stopped + m(0.5), stopped + m(10), PLENTY)
    assert seen[0][1] == [on("ac_solo")]
    assert seen[0][0] >= stopped + m(5)


def test_handover_does_not_shorten_the_rest():
    e = engine(SOLO)
    run_until(e, T0, T0 + m(5), PLENTY)
    e.set_mode("ac_solo", Mode.OFF)
    e.evaluate(T0 + m(5.5), PLENTY)
    e.set_mode("ac_solo", Mode.AUTO)
    e._open_handover(T0 + m(5.5))  # as if a load had handed over
    seen = run_until(e, T0 + m(6), T0 + m(12), PLENTY)
    assert seen[0][1] == [on("ac_solo")]
    assert seen[0][0] >= T0 + m(10.5)


def test_rest_only_after_every_unit_of_the_compressor_stops():
    e = engine(AC1, AC2)
    run_until(e, T0, T0 + m(5), PLENTY)
    run_until(e, T0 + m(5.5), T0 + m(10.5), PLENTY)
    assert e.relays_on == {"ac_1", "ac_2"}
    # One unit stops: the compressor keeps running, no rest.
    e.set_mode("ac_2", Mode.OFF)
    e.evaluate(T0 + m(11), PLENTY)
    assert e.compressor_resting_until("ac_1") is None
    e.set_mode("ac_2", Mode.AUTO)
    seen = run_until(e, T0 + m(11.5), T0 + m(20), PLENTY)
    assert seen[0] == (T0 + m(16.5), [on("ac_2")])


def test_other_loads_are_not_held_by_the_rest():
    e = engine(HEATER)
    e._now = T0
    assert e.compressor_resting_until("heater") is None


def test_compressor_meter_counts_once_settled():
    e = engine(AC1, AC2, HEATER)
    readings = meter(1300, "ac_1", "ac_2")
    run_until(e, T0, T0 + m(5), PLENTY, readings)
    assert e.relays_on == {"ac_1"}
    # Starting up: its reservation counts, whatever the meter says.
    e.evaluate(T0 + m(9), PLENTY, readings)
    assert e.committed_power_w == 500
    # Settled: the meter counts (standby and everything).
    e.evaluate(T0 + m(10), PLENTY, readings)
    assert e.committed_power_w == 1300


def test_meter_not_trusted_while_another_unit_starts():
    e = engine(AC1, AC2)
    readings = meter(400, "ac_1", "ac_2")
    run_until(e, T0, T0 + m(10.5), PLENTY, readings)
    assert e.relays_on == {"ac_1", "ac_2"}
    e.evaluate(T0 + m(11), PLENTY, readings)
    assert e.committed_power_w == 1000  # ac_2 started at 10.5
    e.evaluate(T0 + m(15.5), PLENTY, readings)
    assert e.committed_power_w == 400


def test_without_a_meter_reading_the_reservations_count():
    e = engine(AC1, AC2)
    run_until(e, T0, T0 + m(5), PLENTY, meter(None, "ac_1", "ac_2"))
    e.evaluate(T0 + m(20), PLENTY, meter(None, "ac_1", "ac_2"))
    assert e.committed_power_w == 500
    # A reading that was there goes away: back to the reservation.
    e.evaluate(T0 + m(21), PLENTY, meter(800, "ac_1", "ac_2"))
    assert e.committed_power_w == 800
    e.evaluate(T0 + m(22), PLENTY, meter(None, "ac_1", "ac_2"))
    assert e.committed_power_w == 500


def test_drawing_more_than_expected_cuts_one_by_one():
    e = engine(AC1, AC2)
    run_until(e, T0, T0 + m(10.5), 4000, meter(900, "ac_1", "ac_2"))
    assert e.relays_on == {"ac_1", "ac_2"}
    # Settled, they draw 3500 W: 900 + 3500 > 4000, the last one goes first.
    heavy = meter(3500, "ac_1", "ac_2")
    seen = run_until(e, T0 + m(15.5), T0 + m(17.5), 4000, heavy)
    # The compressor keeps running for minutes after an order to stop: its
    # meter is not trusted again until five minutes later.
    assert seen == [(T0 + m(16.5), [off("ac_2")])]
    assert e.committed_power_w == 500
    seen = run_until(e, T0 + m(18), T0 + m(23), 4000, heavy)
    assert seen == [(T0 + m(22.5), [off("ac_1")])]


def test_no_one_tenth_rule_for_air_conditioners():
    e = engine(SOLO)
    run_until(e, T0, T0 + m(5), PLENTY, meter(5, "ac_solo"))
    run_until(e, T0 + m(5.5), T0 + m(30), PLENTY, meter(5, "ac_solo"))
    assert e.relays_on == {"ac_solo"}


def test_forced_air_conditioner_stays_on_at_its_setpoint():
    e = engine(SOLO)
    e.set_mode("ac_solo", Mode.FORCED)
    run_until(e, T0, T0 + m(30), 0, meter(5, "ac_solo"))
    assert e.relays_on == {"ac_solo"}


def test_next_check_wakes_at_the_end_of_the_rest():
    e = engine(SOLO)
    run_until(e, T0, T0 + m(5), PLENTY)
    run_until(e, T0 + m(5.5), T0 + m(8), 0)
    assert e.next_check_at() == T0 + m(11.5)
