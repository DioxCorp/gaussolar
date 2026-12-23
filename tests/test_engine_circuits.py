"""Circuit current limit: never start what does not fit, cut fast above it."""

from datetime import datetime, timedelta

import pytest

from gaussolar_engine import (
    Action,
    CircuitConfig,
    CircuitReading,
    Command,
    Engine,
    GlobalConfig,
    LoadConfig,
    Mode,
)

T0 = datetime(2026, 12, 18, 12, 0, 0)
PLENTY = 100_000
RAD1 = LoadConfig("radiator_1", 1600, priority=1)  # downstairs
RAD2 = LoadConfig("radiator_2", 1840, priority=2)  # upstairs: 8 A at 230 V
RAD3 = LoadConfig("radiator_3", 920, priority=3)  # upstairs: 4 A
UPSTAIRS = CircuitConfig("upstairs", 25, frozenset({"radiator_2", "radiator_3"}))


def s(value: float) -> timedelta:
    return timedelta(seconds=value)


def m(value: float) -> timedelta:
    return timedelta(minutes=value)


def on(load_id: str) -> Command:
    return Command(load_id, Action.TURN_ON)


def off(load_id: str) -> Command:
    return Command(load_id, Action.TURN_OFF)


def engine() -> Engine:
    e = Engine(GlobalConfig(base_load_w=900), (RAD1, RAD2, RAD3))
    e.set_circuits([UPSTAIRS])
    return e


def run(e, start, end, amps, volts=230.0, step=10):
    seen = []
    now = start
    while now <= end:
        reading = {"upstairs": CircuitReading(amps, volts)}
        commands = e.evaluate(now, PLENTY, circuits=reading)
        if commands:
            seen.append((now, commands))
        now += s(step)
    return seen


def test_limit_must_be_positive():
    with pytest.raises(ValueError):
        CircuitConfig("c", 0, frozenset())


def test_a_load_waits_while_it_would_not_fit_in_its_circuit():
    # 15 A + 1.25 x 8 A = 25 A: fits; 15.5 A: does not.
    e = engine()
    e.set_mode("radiator_1", Mode.OFF)
    assert run(e, T0, T0 + m(10), amps=15.5) == []
    e = engine()
    e.set_mode("radiator_1", Mode.OFF)
    seen = run(e, T0, T0 + m(5), amps=15)
    assert seen == [(T0 + m(5), [on("radiator_2")])]


def test_loads_outside_the_circuit_are_not_held_back():
    e = engine()
    assert run(e, T0, T0 + m(5), amps=24) == [(T0 + m(5), [on("radiator_1")])]


def test_no_reading_means_no_start_in_the_circuit():
    e = engine()
    e.set_mode("radiator_1", Mode.OFF)
    assert run(e, T0, T0 + m(10), amps=None) == []


def test_above_the_limit_one_load_of_the_circuit_is_cut_every_delay():
    e = engine()
    for load_id in ("radiator_1", "radiator_2", "radiator_3"):
        e.set_mode(load_id, Mode.FORCED)
    assert run(e, T0, T0 + s(5), amps=20) == []
    seen = run(e, T0 + s(10), T0 + s(40), amps=26)
    # Forced: lowest priority first; never the load downstairs.
    assert seen == [
        (T0 + s(20), [off("radiator_3")]),
        (T0 + s(30), [off("radiator_2")]),
    ]
    assert e.mode("radiator_3") is Mode.FORCED
    assert "radiator_3" in e.paused_load_ids
    assert e.mode("radiator_1") is Mode.FORCED
    assert e.circuit_over("upstairs")


def test_no_reading_cuts_nothing():
    e = engine()
    e.set_mode("radiator_2", Mode.FORCED)
    assert run(e, T0, T0 + m(2), amps=None) == []
