"""A Forced load that would take the grid over the contracted power waits,
paused and still Forced, until there is room (no overshoot)."""

from datetime import datetime, timedelta

from gaussolar_engine import Action, Command, Engine, LoadConfig, LoadReading, Mode, Purpose

from tests.engine_config import config as engine_config

T0 = datetime(2026, 12, 29, 2, 0, 0)
# Templar 60-90 °C, like the heaters forced at night.
RAD_T = LoadConfig(
    "radiator_t", 1800, priority=2, purpose=Purpose.TEMPER, has_power_meter=True,
    temper_target_c=90, temper_min_c=60,
)
RAD_C = LoadConfig("radiator_c", 2100, priority=1, has_power_meter=True)


def m(value: float) -> timedelta:
    return timedelta(minutes=value)


def on(load_id: str) -> Command:
    return Command(load_id, Action.TURN_ON)


def engine() -> Engine:
    # 4400 W contracted, 300 W safety: room up to 4100 W.
    return Engine(engine_config(base_load_w=900, contracted_power_w=4400), [RAD_C, RAD_T])


def readings(temp: float = 40) -> dict[str, LoadReading]:
    return {
        "radiator_t": LoadReading(power_w=0, internal_temp_c=temp),
        "radiator_c": LoadReading(power_w=2100),
    }


def test_a_forced_temper_load_waits_for_room_then_heats():
    e = engine()
    e.set_mode("radiator_c", Mode.FORCED)
    e.evaluate(T0, 0, readings(), grid_w=3000)
    e.set_mode("radiator_t", Mode.FORCED)
    # 3000 + 1800 > 4100: it does not switch on, it waits paused.
    for minute in range(20):
        assert e.evaluate(T0 + m(minute + 1), 0, readings(), grid_w=3000) == []
    assert e.mode("radiator_t") is Mode.FORCED
    assert "radiator_t" in e.paused_load_ids
    assert "radiator_t" not in e.relays_on
    # The other heater reaches its temperature: 1000 + 1800 fits. After 2 min, on.
    later = T0 + m(30)
    assert e.evaluate(later, 0, readings(), grid_w=1000) == []
    assert e.evaluate(later + m(1), 0, readings(), grid_w=1000) == []
    assert e.evaluate(later + m(2), 0, readings(), grid_w=1000) == [on("radiator_t")]
    assert e.paused_load_ids == frozenset()


def test_forcing_by_hand_waits_too():
    e = engine()
    e.evaluate(T0, 0, readings(), grid_w=3000)
    assert e.set_mode("radiator_c", Mode.FORCED) == []  # 3000 + 2100 > 4100
    assert e.paused_load_ids == {"radiator_c"}
    assert e.set_mode("radiator_c", Mode.FORCED) == []


def test_it_switches_on_when_it_fits():
    e = engine()
    e.evaluate(T0, 0, readings(), grid_w=1500)
    assert e.set_mode("radiator_c", Mode.FORCED) == [on("radiator_c")]  # 3600 <= 4100


def test_without_a_grid_reading_a_forced_load_is_not_held_back():
    e = engine()
    e.evaluate(T0, 0, readings(), grid_w=None)
    assert e.set_mode("radiator_c", Mode.FORCED) == [on("radiator_c")]


def test_changing_the_purpose_of_a_waiting_forced_load_keeps_it_waiting():
    e = engine()
    e.evaluate(T0, 0, readings(), grid_w=3000)
    e.set_mode("radiator_t", Mode.FORCED)
    e.evaluate(T0 + m(1), 0, readings(), grid_w=3000)
    assert e.paused_load_ids == {"radiator_t"}
    # Templar to Charge: still no room (3000 + 1800 > 4100), so it keeps waiting.
    assert e.set_purpose("radiator_t", Purpose.CHARGE) == []
    assert e.paused_load_ids == {"radiator_t"}
    assert e.mode("radiator_t") is Mode.FORCED
    assert "radiator_t" not in e.relays_on
    # With room, it switches on after the usual wait.
    later = T0 + m(5)
    assert e.evaluate(later, 0, readings(), grid_w=1000) == []
    assert e.evaluate(later + m(2), 0, readings(), grid_w=1000) == [on("radiator_t")]


def test_the_load_coming_back_next_shows_its_countdown():
    e = engine()
    e.evaluate(T0, 0, readings(), grid_w=3000)
    e.set_mode("radiator_t", Mode.FORCED)
    e.evaluate(T0 + m(1), 0, readings(), grid_w=3000)
    assert e.resume_countdown is None  # no room: nothing counting
    later = T0 + m(5)
    e.evaluate(later, 0, readings(), grid_w=1000)
    assert e.resume_countdown == ("radiator_t", later + m(2))
    e.evaluate(later + m(2), 0, readings(), grid_w=1000)
    assert e.resume_countdown is None  # back on
