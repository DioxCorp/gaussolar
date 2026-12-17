"""Tests for the daily cycle reset (06:00 by default)."""

from datetime import datetime, time, timedelta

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

DAY1 = datetime(2026, 12, 12)
PLENTY = 100_000
RAD1 = LoadConfig("radiator_1", 1600, priority=1, has_power_meter=True)
RAD2 = LoadConfig("radiator_2", 1600, priority=2, has_power_meter=True)


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return DAY1 + timedelta(days=day - 1, hours=hour, minutes=minute)


def power(value: float, *load_ids: str) -> dict:
    return {load_id: LoadReading(power_w=value) for load_id in load_ids or ("radiator_1",)}


def discharged_engine(*loads: LoadConfig, **config) -> Engine:
    """radiator_1 started at 12:10 on day 1 and was DISCHARGED at 12:12."""
    loads = loads or (RAD1,)
    engine = Engine(engine_config(base_load_w=900, **config), loads)
    ids = [load.load_id for load in loads]
    engine.evaluate(at(1, 12), PLENTY, power(1500, *ids))
    assert engine.evaluate(at(1, 12, 10), PLENTY, power(1500, *ids)) == [
        Command("radiator_1", Action.TURN_ON)
    ]
    engine.evaluate(at(1, 12, 11), PLENTY, power(5, *ids))
    assert engine.evaluate(at(1, 12, 12), PLENTY, power(5, *ids)) == [
        Command("radiator_1", Action.TURN_OFF)
    ]
    assert engine.load_state("radiator_1") is LoadState.DISCHARGED
    return engine


def test_discharged_load_waits_again_from_six_in_the_morning():
    engine = discharged_engine()
    engine.evaluate(at(2, 5, 59), 0, power(3))
    assert engine.load_state("radiator_1") is LoadState.DISCHARGED
    engine.evaluate(at(2, 6), 0, power(3))
    assert engine.load_state("radiator_1") is LoadState.WAITING


def test_after_the_reset_it_starts_with_the_normal_rule():
    engine = discharged_engine()
    engine.evaluate(at(2, 6), 0, power(3))
    engine.evaluate(at(2, 10), PLENTY, power(3))
    assert engine.evaluate(at(2, 10, 10), PLENTY, power(3)) == [
        Command("radiator_1", Action.TURN_ON)
    ]


def test_stays_discharged_for_the_rest_of_the_day():
    engine = discharged_engine()
    for minute in range(13 * 60, 24 * 60, 15):
        engine.evaluate(DAY1 + timedelta(minutes=minute), PLENTY, power(3))
    assert engine.load_state("radiator_1") is LoadState.DISCHARGED
    assert engine.active_load_ids == ()


def test_next_check_at_wakes_the_glue_at_six_only_if_needed():
    engine = discharged_engine()
    assert engine.next_check_at() == at(2, 6)
    engine.evaluate(at(2, 6), 0, power(3))
    assert engine.next_check_at() is None  # nothing discharged any more


def test_reset_time_is_configurable():
    engine = discharged_engine(cycle_reset_time=time(7, 30))
    engine.evaluate(at(2, 6), 0, power(3))
    assert engine.load_state("radiator_1") is LoadState.DISCHARGED
    engine.evaluate(at(2, 7, 30), 0, power(3))
    assert engine.load_state("radiator_1") is LoadState.WAITING


def test_missed_reset_happens_on_the_next_evaluation():
    engine = discharged_engine()
    # No evaluation between 12:12 on day 1 and 09:00 on day 2.
    engine.evaluate(at(2, 9), 0, power(3))
    assert engine.load_state("radiator_1") is LoadState.WAITING
    assert engine.next_reset_after(at(2, 9)) == at(3, 6)


def test_several_days_without_evaluation_reset_once_and_keep_the_schedule():
    engine = discharged_engine()
    engine.evaluate(at(5, 15), 0, power(3))
    assert engine.load_state("radiator_1") is LoadState.WAITING
    assert engine.next_reset == at(6, 6)


def test_first_evaluation_never_resets():
    engine = Engine(engine_config(base_load_w=900), [RAD1])
    engine.evaluate(at(1, 6), 0, power(3))
    assert engine.next_reset == at(2, 6)


def test_manual_reset_cycle():
    engine = discharged_engine()
    engine.reset_cycle()
    assert engine.load_state("radiator_1") is LoadState.WAITING


def test_reset_does_not_clear_no_reading():
    engine = discharged_engine(RAD1, RAD2)
    engine.evaluate(at(2, 5), 0, {"radiator_1": LoadReading(3)})  # radiator_2 lost
    engine.evaluate(at(2, 5, 30), 0, {"radiator_1": LoadReading(3)})
    assert engine.load_state("radiator_2") is LoadState.NO_READING
    engine.evaluate(at(2, 6), 0, {"radiator_1": LoadReading(3)})
    assert engine.load_state("radiator_1") is LoadState.WAITING
    assert engine.load_state("radiator_2") is LoadState.NO_READING


def test_templar_still_at_target_after_reset_is_discharged_again():
    load = LoadConfig(
        "radiator_t", 1600, priority=1, purpose=Purpose.TEMPER, temper_target_c=60
    )
    engine = Engine(engine_config(base_load_w=900), [load])
    engine.evaluate(at(1, 12), PLENTY, {"radiator_t": LoadReading(internal_temp_c=70)})
    assert engine.load_state("radiator_t") is LoadState.DISCHARGED
    engine.evaluate(at(2, 6), 0, {"radiator_t": LoadReading(internal_temp_c=65)})
    assert engine.load_state("radiator_t") is LoadState.DISCHARGED
    engine.evaluate(at(3, 6), 0, {"radiator_t": LoadReading(internal_temp_c=30)})
    assert engine.load_state("radiator_t") is LoadState.WAITING


def test_discharged_loads_can_be_saved_and_restored():
    engine = discharged_engine(RAD1, RAD2)
    assert engine.discharged_load_ids == frozenset({"radiator_1"})

    # After a restart: a fresh engine gets the saved set back.
    fresh = Engine(engine_config(base_load_w=900), (RAD1, RAD2))
    fresh.restore_discharged(engine.discharged_load_ids | {"deleted_consumer"})
    assert fresh.load_state("radiator_1") is LoadState.DISCHARGED
    assert fresh.load_state("radiator_2") is LoadState.WAITING
    assert fresh.next_candidate() == RAD2
    # And it is released at the next cycle reset as usual.
    fresh.evaluate(at(1, 13), PLENTY, power(1500, "radiator_1", "radiator_2"))
    fresh.evaluate(at(2, 6), 0, power(0, "radiator_1", "radiator_2"))
    assert fresh.load_state("radiator_1") is LoadState.WAITING
