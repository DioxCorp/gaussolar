"""Price-based control source: cheap grid window and price peak stop."""

from datetime import datetime, timedelta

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

T0 = datetime(2026, 12, 18, 2, 0, 0)  # at night
RAD1 = LoadConfig("radiator_1", 1600, priority=1)
RAD2 = LoadConfig("radiator_2", 1600, priority=2)
TEMPER = LoadConfig("temper", 1600, priority=1, purpose=Purpose.TEMPER, temper_target_c=60)
AC = LoadConfig("ac", 500, priority=2, compressor="ac")


def s(value: float) -> timedelta:
    return timedelta(seconds=value)


def m(value: float) -> timedelta:
    return timedelta(minutes=value)


def on(load_id: str) -> Command:
    return Command(load_id, Action.TURN_ON)


def off(load_id: str) -> Command:
    return Command(load_id, Action.TURN_OFF)


def engine(*loads: LoadConfig, contract: float | None = 5750, battery: bool = False) -> Engine:
    config = GlobalConfig(
        base_load_w=900, contracted_power_w=contract, has_battery_sensor=battery
    )
    return Engine(config, loads or (RAD1, RAD2))


READINGS = {"temper": LoadReading(internal_temp_c=20.0)}


def run(e, start, end, production=0.0, grid=1000.0, battery=None, step=10):
    seen = []
    now = start
    while now <= end:
        commands = e.evaluate(now, production, READINGS, battery, grid)
        if commands:
            seen.append((now, commands))
        now += s(step)
    return seen


def test_cheap_grid_starts_charge_loads_one_minute_apart():
    e = engine()
    e.set_cheap_grid(True)
    assert run(e, T0, T0 + m(3)) == [
        (T0 + m(1), [on("radiator_1")]),
        (T0 + m(2) + s(10), [on("radiator_2")]),
    ]
    assert e.cheap_grid


def test_cheap_grid_only_while_it_fits_under_the_contract():
    # 5750 - 300 = 5450; 3500 + 1.25 x 1600 = 5500: does not fit.
    e = engine()
    e.set_cheap_grid(True)
    assert run(e, T0, T0 + m(5), grid=3500) == []
    assert run(e, T0 + m(5), T0 + m(7), grid=None) == []


def test_cheap_grid_needs_a_contracted_power():
    e = engine(contract=None)
    e.set_cheap_grid(True)
    assert run(e, T0, T0 + m(10)) == []
    assert not e.cheap_grid


def test_cheap_grid_skips_templar_and_air_conditioners():
    e = engine(TEMPER, AC, LoadConfig("water", 2000, priority=3))
    e.set_cheap_grid(True)
    assert run(e, T0, T0 + m(5)) == [(T0 + m(1), [on("water")])]


def test_cheap_grid_ignores_the_battery_tiers():
    e = engine(battery=True)
    e.set_cheap_grid(True)
    seen = run(e, T0, T0 + m(3), battery=10)
    assert [c for _, cs in seen for c in cs] == [on("radiator_1"), on("radiator_2")]


def test_production_unavailable_cuts_nothing_on_the_cheap_grid():
    e = engine()
    e.set_cheap_grid(True)
    run(e, T0, T0 + m(3))
    assert run(e, T0 + m(3), T0 + m(15), production=None) == []


def test_window_end_without_sun_switches_off_at_once():
    e = engine()
    e.set_cheap_grid(True)
    run(e, T0, T0 + m(3))
    e.set_cheap_grid(False)
    assert run(e, T0 + m(4), T0 + m(4)) == [
        (T0 + m(4), [off("radiator_2"), off("radiator_1")])
    ]
    assert not e.cheap_grid


def test_window_end_keeps_what_the_sun_covers():
    e = engine()
    e.set_cheap_grid(True)
    run(e, T0, T0 + m(3))
    e.set_cheap_grid(False)
    # 900 base + 1600: one radiator is covered.
    assert run(e, T0 + m(4), T0 + m(4), production=2600) == [
        (T0 + m(4), [off("radiator_2")])
    ]
    assert e.active_load_ids == ("radiator_1",)


def test_peak_stops_everything_but_air_conditioners_and_resumes_forced():
    e = engine(RAD1, AC, LoadConfig("radiator_2", 1600, priority=3))
    noon = T0.replace(hour=12)
    plenty = 100_000.0
    e.set_mode("radiator_2", Mode.FORCED)
    run(e, noon, noon + m(12), production=plenty)
    assert set(e.relays_on) == {"radiator_1", "ac", "radiator_2"}

    e.set_stop_loads(True)
    seen = run(e, noon + m(13), noon + m(30), production=plenty)
    assert seen == [(noon + m(13), [off("radiator_1"), off("radiator_2")])]
    assert e.relays_on == frozenset({"ac"})
    assert e.mode("radiator_2") is Mode.FORCED
    assert e.stopped_for_peak

    e.set_stop_loads(False)
    seen = run(e, noon + m(31), noon + m(31), production=plenty)
    assert seen == [(noon + m(31), [on("radiator_2")])]
    # Automatic loads come back with the normal start rule.
    seen = run(e, noon + m(31) + s(10), noon + m(40), production=plenty)
    assert seen == [(noon + m(36) + s(10), [on("radiator_1")])]


def test_peak_wins_over_the_cheap_grid():
    e = engine()
    e.set_cheap_grid(True)
    e.set_stop_loads(True)
    assert run(e, T0, T0 + m(5)) == []
