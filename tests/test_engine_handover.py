"""Tests for the handover: a load that leaves its slot on its own lets the
next one start after one minute instead of ten."""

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

from tests.engine_config import config as engine_config

T0 = datetime(2026, 12, 12, 12, 0, 0)
TON = T0 + timedelta(minutes=10)  # radiator_1 starts here
PLENTY = 100_000
BASE = 900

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


def reading(power: float | None = 1500, temp: float | None = 20) -> LoadReading:
    return LoadReading(power_w=power, internal_temp_c=temp)


# Enough for one 1600 W load (900 + 1.25 x 1600 = 2900), not for two.
ONE_LOAD = 3000


def first_running(first: LoadConfig, production: float = ONE_LOAD) -> Engine:
    engine = Engine(engine_config(base_load_w=BASE), [first, RAD2])
    readings = {first.load_id: reading(), "radiator_2": reading()}
    engine.evaluate(T0, production, readings)
    assert engine.evaluate(TON, production, readings) == [on(first.load_id)]
    return engine


def discharge_rad1(engine: Engine, production: float = ONE_LOAD) -> datetime:
    """radiator_1's thermostat cuts: OFF by the 1/10 rule. Returns when."""
    low = {"radiator_1": reading(5), "radiator_2": reading()}
    engine.evaluate(TON + m(1), production, low)
    assert engine.evaluate(TON + m(2), production, low) == [off("radiator_1")]
    return TON + m(2)


def test_next_load_starts_one_minute_after_a_load_finishes():
    engine = first_running(RAD1)
    released = discharge_rad1(engine)
    readings = {"radiator_1": reading(5), "radiator_2": reading()}
    assert engine.evaluate(released + s(5), ONE_LOAD, readings) == []
    assert engine.next_check_at() == released + s(5) + m(1)
    assert engine.evaluate(released + s(64), ONE_LOAD, readings) == []
    assert engine.evaluate(released + s(65), ONE_LOAD, readings) == [on("radiator_2")]


def test_templar_reaching_its_target_also_hands_over():
    engine = first_running(TEMPER)
    hot = {"radiator_t": reading(temp=60), "radiator_2": reading()}
    assert engine.evaluate(TON + m(30), ONE_LOAD, hot) == [off("radiator_t")]
    assert engine.evaluate(TON + m(30) + s(5), ONE_LOAD, hot) == []
    assert engine.evaluate(TON + m(31) + s(5), ONE_LOAD, hot) == [on("radiator_2")]


def test_forced_load_that_is_full_stays_on_and_hands_over():
    engine = Engine(engine_config(base_load_w=BASE), [RAD1, RAD2])
    readings = {"radiator_1": reading(), "radiator_2": reading()}
    assert engine.set_mode("radiator_1", Mode.FORCED) == [on("radiator_1")]
    engine.evaluate(T0, ONE_LOAD, readings)
    low = {"radiator_1": reading(5), "radiator_2": reading()}
    engine.evaluate(T0 + m(1), ONE_LOAD, low)
    # Its thermostat cut: the relay stays on, but the slot is free.
    assert engine.evaluate(T0 + m(2), ONE_LOAD, low) == []
    assert engine.forced_idle_ids == {"radiator_1"}
    assert engine.evaluate(T0 + m(2) + s(5), ONE_LOAD, low) == []
    assert engine.evaluate(T0 + m(3) + s(5), ONE_LOAD, low) == [on("radiator_2")]


def test_no_surplus_right_after_the_handover_means_the_normal_ten_minutes():
    engine = first_running(RAD1)
    released = discharge_rad1(engine)
    readings = {"radiator_1": reading(5), "radiator_2": reading()}
    # A cloud: not enough for radiator_2 for more than the dip tolerance.
    engine.evaluate(released + s(5), 2000, readings)
    engine.evaluate(released + m(2), 2000, readings)
    back = released + m(5)
    assert engine.evaluate(back, ONE_LOAD, readings) == []
    assert engine.evaluate(back + m(9), ONE_LOAD, readings) == []
    assert engine.evaluate(back + m(10), ONE_LOAD, readings) == [on("radiator_2")]


def test_a_short_dip_right_after_the_handover_keeps_it():
    engine = first_running(RAD1)
    released = discharge_rad1(engine)
    readings = {"radiator_1": reading(5), "radiator_2": reading()}
    engine.evaluate(released + s(5), 2000, readings)  # under a minute
    assert engine.evaluate(released + s(50), ONE_LOAD, readings) == []
    assert engine.evaluate(released + s(110), ONE_LOAD, readings) == [on("radiator_2")]


def test_handover_is_late_after_a_long_gap_without_evaluations():
    engine = first_running(RAD1)
    released = discharge_rad1(engine)
    readings = {"radiator_1": reading(5), "radiator_2": reading()}
    later = released + m(30)
    assert engine.evaluate(later, ONE_LOAD, readings) == []
    assert engine.evaluate(later + m(9), ONE_LOAD, readings) == []
    assert engine.evaluate(later + m(10), ONE_LOAD, readings) == [on("radiator_2")]


def test_cut_for_lack_of_production_is_not_a_handover():
    engine = first_running(RAD1, production=PLENTY)
    readings = {"radiator_1": reading(), "radiator_2": reading()}
    # radiator_2 starts with the normal ten minutes.
    engine.evaluate(TON + s(1), PLENTY, readings)
    assert engine.evaluate(TON + m(10) + s(1), PLENTY, readings) == [on("radiator_2")]
    # A cloud: radiator_2 (last in) goes OFF, back to waiting.
    cloud = TON + m(20)
    engine.evaluate(cloud, 1000, readings)
    assert engine.evaluate(cloud + m(1), 1000, readings) == [off("radiator_2")]
    sun = cloud + m(1) + s(5)
    assert engine.evaluate(sun, PLENTY, readings) == []
    assert engine.evaluate(sun + m(1), PLENTY, readings) == []
    assert engine.evaluate(sun + m(9), PLENTY, readings) == []
    assert engine.evaluate(sun + m(10), PLENTY, readings) == [on("radiator_2")]


def test_start_countdown_names_the_next_load_and_its_start_time():
    engine = Engine(engine_config(base_load_w=BASE), [RAD1, RAD2])
    readings = {"radiator_1": reading(), "radiator_2": reading()}
    assert engine.start_countdown is None
    engine.evaluate(T0, ONE_LOAD, readings)
    assert engine.start_countdown == ("radiator_1", T0 + engine.config.start_delay)
    engine.evaluate(T0 + engine.config.start_delay, ONE_LOAD, readings)
    assert engine.start_countdown is None  # started: nothing counting


def test_start_countdown_is_short_on_a_handover():
    engine = first_running(RAD1)
    released = discharge_rad1(engine)
    readings = {"radiator_1": reading(5), "radiator_2": reading()}
    engine.evaluate(released + s(5), ONE_LOAD, readings)
    load_id, at = engine.start_countdown
    assert load_id == "radiator_2"
    assert at - (released + s(5)) <= engine.config.handover_delay
