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
    # 5750 - 300 = 5450 available; 3500 drawn + 1.25 x 1600 = 5500: no.
    e = engine()
    assert run(e, T0, T0 + m(10), grid=3500) == []
    e = engine()
    assert run(e, T0, T0 + m(5), grid=3400) == [(T0 + m(5), [on("radiator_1")])]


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
    # Cut Forced loads stay Forced, paused until there is room again.
    assert e.mode("radiator_1") is Mode.FORCED
    assert e.mode("ac") is Mode.FORCED
    assert e.paused_load_ids == {"radiator_1", "ac"}


def test_a_cut_forced_load_comes_back_when_there_is_room():
    e = engine(RAD1, RAD2)
    e.set_mode("radiator_1", Mode.FORCED)
    run(e, T0, T0 + s(30), grid=1000)
    assert e.relays_on == {"radiator_1"}
    # A cooking plate starts: 20 s above the limit.
    seen = run(e, T0 + m(1), T0 + m(1) + s(20), grid=6000, step=5)
    assert seen == [(T0 + m(1) + s(10), [off("radiator_1")])]
    assert e.paused_load_ids == {"radiator_1"}
    # The grid needs room for it (1000 + 1.25 x 1600 <= 5750 - 300) for 2 min.
    later = T0 + m(1) + s(25)
    assert run(e, later, later + m(1.9), grid=1000) == []
    assert run(e, later + m(2), later + m(2), grid=1000) == [(later + m(2), [on("radiator_1")])]
    assert e.paused_load_ids == frozenset()
    assert e.relays_on == {"radiator_1"}


def test_a_paused_load_waits_while_there_is_no_room():
    e = engine(RAD1, RAD2)
    e.set_mode("radiator_1", Mode.FORCED)
    run(e, T0, T0 + s(30), grid=1000)
    run(e, T0 + m(1), T0 + m(1) + s(10), grid=6000, step=5)
    # 4000 + 2000 > 5450: no room, it stays paused (and nothing else starts).
    assert run(e, T0 + m(2), T0 + m(20), grid=4000) == []
    assert e.paused_load_ids == {"radiator_1"}
    # Back to Automatic by the user: no longer paused.
    e.set_mode("radiator_1", Mode.AUTO)
    assert e.paused_load_ids == frozenset()


def test_paused_loads_come_back_one_at_a_time_by_priority():
    e = engine(RAD1, RAD2)
    e.set_mode("radiator_1", Mode.FORCED)
    e.set_mode("radiator_2", Mode.FORCED)
    run(e, T0, T0 + s(30), grid=1000)
    run(e, T0 + m(1), T0 + m(1) + s(20), grid=7000, step=10)
    assert e.paused_load_ids == {"radiator_1", "radiator_2"}
    seen = run(e, T0 + m(2), T0 + m(8), grid=1000)
    assert seen == [
        (T0 + m(4), [on("radiator_1")]),
        (T0 + m(6) + s(10), [on("radiator_2")]),
    ]


def test_next_check_wakes_at_the_end_of_the_overload_delay():
    e = engine()
    run(e, T0, T0 + m(5), grid=1000)
    e.evaluate(T0 + m(6), PLENTY, grid_w=6000)
    assert e.next_check_at() == T0 + m(6) + s(10)
