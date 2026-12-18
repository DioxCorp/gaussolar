"""Contracted power: never start what does not fit, cut fast when above it."""

from datetime import datetime, timedelta

import pytest

from gaussolar_engine import Action, Command, Engine, GlobalConfig, LoadConfig, LoadReading, LoadState, Mode

T0 = datetime(2026, 12, 18, 12, 0, 0)
PLENTY = 100_000
RAD1 = LoadConfig("radiator_1", 1600, priority=1)
RAD2 = LoadConfig("radiator_2", 1600, priority=2)
AC = LoadConfig("ac", 500, priority=3, compressor="ac")


def s(value: float) -> timedelta:
    return timedelta(seconds=value)


def m(value: float) -> timedelta:
    return timedelta(minutes=value)


def on(load_id: str) -> Command:
    return Command(load_id, Action.TURN_ON)


def off(load_id: str) -> Command:
    return Command(load_id, Action.TURN_OFF)


def engine(*loads: LoadConfig, contract: float | None = 5750) -> Engine:
    config = GlobalConfig(base_load_w=900, contracted_power_w=contract)
    return Engine(config, loads or (RAD1, RAD2))


def run(e: Engine, start: datetime, end: datetime, grid, production=PLENTY, step=10):
    seen = []
    now = start
    while now <= end:
        commands = e.evaluate(now, production, grid_w=grid)
        if commands:
            seen.append((now, commands))
        now += s(step)
    return seen


def test_contracted_power_must_be_positive():
    with pytest.raises(ValueError):
        GlobalConfig(base_load_w=900, contracted_power_w=0)
    with pytest.raises(ValueError):
        GlobalConfig(base_load_w=900, contract_safety_w=-1)


def test_starts_only_if_it_fits_below_the_contract_with_the_margin():
    # 5750 - 300 = 5450 available; 3900 drawn + 1600 = 5500: does not fit.
    e = engine()
    assert run(e, T0, T0 + m(10), grid=3900) == []
    e = engine()
    assert run(e, T0, T0 + m(5), grid=3800) == [(T0 + m(5), [on("radiator_1")])]


def test_no_grid_reading_means_no_start_but_no_cut():
    e = engine()
    assert run(e, T0, T0 + m(10), grid=None) == []
    e = engine()
    run(e, T0, T0 + m(5), grid=1000)
    assert e.relays_on == {"radiator_1"}
    assert run(e, T0 + m(5) + s(10), T0 + m(10), grid=None) == []
    assert e.relays_on == {"radiator_1"}


def test_without_a_contract_nothing_changes():
    e = engine(contract=None)
    assert run(e, T0, T0 + m(5), grid=50_000) == [(T0 + m(5), [on("radiator_1")])]


def test_above_the_contract_cuts_the_last_started_in_seconds_then_one_by_one():
    e = engine()
    run(e, T0, T0 + m(10.5), grid=1000)
    assert e.active_load_ids == ("radiator_1", "radiator_2")
    seen = run(e, T0 + m(11), T0 + m(11) + s(30), grid=6000, step=1)
    assert seen == [
        (T0 + m(11) + s(10), [off("radiator_2")]),
        (T0 + m(11) + s(20), [off("radiator_1")]),
    ]
    assert e.load_state("radiator_2") is LoadState.WAITING


def test_a_short_peak_cuts_nothing():
    e = engine()
    run(e, T0, T0 + m(5), grid=1000)
    assert run(e, T0 + m(6), T0 + m(6) + s(9), grid=6000, step=1) == []
    assert run(e, T0 + m(6) + s(10), T0 + m(7), grid=4000, step=1) == []
    assert e.relays_on == {"radiator_1"}


def test_forced_loads_are_cut_after_automatic_ones_and_air_conditioners_last():
    e = engine(RAD1, RAD2, AC)
    e.set_mode("ac", Mode.FORCED)
    e.set_mode("radiator_1", Mode.FORCED)
    run(e, T0, T0 + m(5), grid=1000)
    assert e.relays_on == {"radiator_1", "radiator_2", "ac"}
    seen = run(e, T0 + m(6), T0 + m(6) + s(30), grid=7000, step=10)
    assert [c for _, cs in seen for c in cs] == [
        off("radiator_2"),
        off("radiator_1"),
        off("ac"),
    ]
    # A cut Forced load goes back to Automatic.
    assert e.mode("radiator_1") is Mode.AUTO
    assert e.mode("ac") is Mode.AUTO


def test_next_check_wakes_at_the_end_of_the_overload_delay():
    e = engine()
    run(e, T0, T0 + m(5), grid=1000)
    e.evaluate(T0 + m(6), PLENTY, grid_w=6000)
    assert e.next_check_at() == T0 + m(6) + s(10)
