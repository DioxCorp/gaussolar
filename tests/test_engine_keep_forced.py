"""Bad weather ahead: the cycle reset keeps Forced loads, and brings back
to Forced the ones that filled up during the cycle."""

from datetime import datetime, timedelta

from gaussolar_engine import Action, Command, Engine, LoadConfig, LoadReading, LoadState, Mode

from tests.engine_config import config as engine_config

DAY1 = datetime(2026, 12, 18)
TERMO = LoadConfig("termo", 1500, priority=1, has_power_meter=True)
RAD = LoadConfig("radiator", 1600, priority=2, has_power_meter=True)
AC = LoadConfig("ac", 500, priority=3, compressor="ac")


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return DAY1 + timedelta(days=day - 1, hours=hour, minutes=minute)


def power(termo: float = 1500, radiator: float = 1600) -> dict:
    return {
        "termo": LoadReading(power_w=termo),
        "radiator": LoadReading(power_w=radiator),
        "ac": LoadReading(power_w=None),
    }


def on(load_id: str) -> Command:
    return Command(load_id, Action.TURN_ON)


def off(load_id: str) -> Command:
    return Command(load_id, Action.TURN_OFF)


def night_engine() -> Engine:
    """The water heater forced at 22:00 fills up at 22:02; the radiator and
    the air conditioner are forced too, still running."""
    engine = Engine(engine_config(base_load_w=900), [TERMO, RAD, AC])
    engine.evaluate(at(1, 21, 59), 0, power())
    for load_id in ("termo", "radiator", "ac"):
        assert engine.set_mode(load_id, Mode.FORCED) == [on(load_id)]
    engine.evaluate(at(1, 22), 0, power())
    engine.evaluate(at(1, 22, 1), 0, power(termo=5))
    assert engine.evaluate(at(1, 22, 2), 0, power(termo=5)) == [off("termo")]
    assert engine.mode("termo") is Mode.AUTO
    assert engine.refill_load_ids == {"termo"}
    return engine


def test_good_weather_resets_as_always():
    engine = night_engine()
    commands = engine.evaluate(at(2, 6), 0, power(termo=5))
    assert sorted(c.load_id for c in commands) == ["ac", "radiator"]
    assert all(c.action is Action.TURN_OFF for c in commands)
    assert engine.mode("radiator") is Mode.AUTO
    assert engine.load_state("termo") is LoadState.WAITING
    assert engine.refill_load_ids == frozenset()


def test_bad_weather_keeps_forced_and_refills_the_full_ones():
    engine = night_engine()
    engine.set_keep_forced(True)
    assert engine.evaluate(at(2, 6), 0, power(termo=5)) == [on("termo")]
    assert engine.mode("termo") is Mode.FORCED
    assert engine.mode("radiator") is Mode.FORCED
    assert engine.mode("ac") is Mode.FORCED
    assert engine.relays_on == {"termo", "radiator", "ac"}
    assert engine.refill_load_ids == frozenset()


def test_what_the_user_changed_is_not_refilled():
    engine = night_engine()
    engine.set_mode("termo", Mode.OFF)  # the user's choice after it filled
    engine.set_keep_forced(True)
    engine.evaluate(at(2, 6), 0, power(termo=5))
    assert engine.mode("termo") is Mode.AUTO  # Off is reset as always


def test_switched_off_from_outside_is_not_refilled():
    engine = night_engine()
    engine.switched_from_outside("termo", False)
    engine.set_keep_forced(True)
    engine.evaluate(at(2, 6), 0, power(termo=5))
    assert engine.mode("termo") is Mode.AUTO


def test_refilled_load_fills_up_again_and_comes_back_the_next_bad_day():
    engine = night_engine()
    engine.set_keep_forced(True)
    engine.evaluate(at(2, 6), 0, power(termo=1500))
    engine.evaluate(at(2, 6, 1), 0, power(termo=1500))
    engine.evaluate(at(2, 6, 2), 0, power(termo=5))
    assert engine.evaluate(at(2, 6, 3), 0, power(termo=5)) == [off("termo")]
    assert engine.refill_load_ids == {"termo"}
    assert engine.evaluate(at(3, 6), 0, power(termo=5)) == [on("termo")]


def test_next_check_includes_the_reset_while_a_refill_is_pending():
    engine = Engine(engine_config(base_load_w=900), [TERMO])
    engine.evaluate(at(1, 12), 0, power())
    engine.restore_refill(["termo", "unknown"])
    assert engine.refill_load_ids == {"termo"}
    assert engine.next_check_at() == at(2, 6)


# -- reset time given from outside (a price-based source: midnight) ----------


def test_external_midnight_reset_keeps_forced_and_no_second_reset_at_six():
    engine = night_engine()
    engine.set_external_reset(at(2, 0))
    assert engine.next_reset == at(2, 0)
    engine.set_keep_forced(True)
    assert engine.evaluate(at(2, 0), 0, power(termo=1500)) == [on("termo")]
    assert engine.mode("radiator") is Mode.FORCED
    assert engine.mode("ac") is Mode.FORCED
    # No new external time yet: the fixed 06:00 is too close, next day's.
    assert engine.next_reset == at(3, 6)
    engine.evaluate(at(2, 0, 1), 0, power(termo=1500))
    engine.evaluate(at(2, 0, 2), 0, power(termo=5))
    assert engine.evaluate(at(2, 0, 3), 0, power(termo=5)) == [off("termo")]
    assert engine.evaluate(at(2, 6), 0, power(termo=5)) == []  # no reset at 06:00
    assert engine.mode("termo") is Mode.AUTO
    # The next midnight arrives from outside and is used.
    engine.set_external_reset(at(3, 0))
    assert engine.next_reset == at(3, 0)
    assert engine.evaluate(at(3, 0), 0, power(termo=5)) == [on("termo")]


def test_external_midnight_reset_with_good_weather_resets_as_always():
    engine = night_engine()
    engine.set_external_reset(at(2, 0))
    commands = engine.evaluate(at(2, 0), 0, power(termo=5))
    assert sorted(c.load_id for c in commands) == ["ac", "radiator"]
    assert engine.mode("radiator") is Mode.AUTO


def test_without_external_time_the_fixed_reset_is_daily_as_before():
    engine = Engine(engine_config(base_load_w=900), [TERMO])
    engine.evaluate(at(1, 12), 0, power())
    assert engine.next_reset == at(2, 6)
    engine.evaluate(at(2, 6), 0, power())
    assert engine.last_reset == at(2, 6)
    assert engine.next_reset == at(3, 6)


def test_a_late_missed_reset_does_not_skip_the_next_one():
    engine = Engine(engine_config(base_load_w=900), [TERMO])
    engine.evaluate(at(1, 12), 0, power())
    engine.evaluate(at(2, 23), 0, power())  # HA was down all day
    assert engine.next_reset == at(3, 6)
