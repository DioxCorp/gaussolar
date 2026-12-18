"""Tests for the manual modes: Automatic, Forced and Off."""

from datetime import datetime, timedelta

from gaussolar_engine import (
    Action,
    Command,
    Engine,
    GlobalConfig,
    LoadConfig,
    LoadReading,
    LoadState,
    Mode,
)

from tests.engine_config import config as engine_config

T0 = datetime(2026, 12, 12, 12, 0, 0)
PLENTY = 100_000
RAD1 = LoadConfig("radiator_1", 1600, priority=1)
RAD2 = LoadConfig("radiator_2", 1600, priority=2)
METERED = LoadConfig("radiator_1", 1600, priority=1, has_power_meter=True)


def s(value: float) -> timedelta:
    return timedelta(seconds=value)


def m(value: float) -> timedelta:
    return timedelta(minutes=value)


def on(load_id: str) -> Command:
    return Command(load_id, Action.TURN_ON)


def off(load_id: str) -> Command:
    return Command(load_id, Action.TURN_OFF)


def engine(*loads: LoadConfig, **config) -> Engine:
    return Engine(engine_config(base_load_w=900, **config), loads or (RAD1, RAD2))


def test_default_mode_is_auto():
    e = engine()
    assert e.mode("radiator_1") is Mode.AUTO
    assert e.modes == {}


def test_forced_turns_on_at_once_without_surplus():
    e = engine()
    assert e.set_mode("radiator_1", Mode.FORCED) == [on("radiator_1")]
    assert e.load_state("radiator_1") is LoadState.FORCED
    assert e.relays_on == {"radiator_1"}
    assert e.active_load_ids == ()
    # No production at all, for a long time: it stays ON.
    for step in range(0, 60, 5):
        assert e.evaluate(T0 + m(step), 0) == []
    assert e.relays_on == {"radiator_1"}


def test_forced_ignores_unavailable_production_and_readings():
    e = engine(METERED, RAD2)
    e.set_mode("radiator_1", Mode.FORCED)
    for step in range(0, 30):
        assert e.evaluate(T0 + m(step), None, {}) == []
    assert e.load_state("radiator_1") is LoadState.FORCED


def test_forced_charge_stays_on_and_frees_its_slot_when_its_thermostat_cuts():
    """Decided 2026-12-18 (replaces the 2026-12-14 rule): a Forced water
    heater whose own thermostat cuts stays Forced and ON, but takes no slot
    until it draws again."""
    e = engine(METERED, RAD2)
    assert e.set_mode("radiator_1", Mode.FORCED) == [Command("radiator_1", Action.TURN_ON)]
    drawing = {"radiator_1": LoadReading(power_w=1500)}
    cut = {"radiator_1": LoadReading(power_w=5)}
    assert e.evaluate(T0, 0, drawing) == []
    assert e.evaluate(T0 + m(0.5), 0, cut) == []  # 1-minute grace
    assert e.evaluate(T0 + m(1), 0, cut) == []  # below 1/10 from now
    assert e.evaluate(T0 + m(1.5), 0, drawing) == []  # drawing again: starts over
    assert e.evaluate(T0 + m(2), 0, cut) == []
    assert e.committed_power_w == 1600
    assert e.evaluate(T0 + m(3), 0, cut) == []
    assert e.forced_idle_ids == {"radiator_1"}
    assert e.committed_power_w == 0
    assert e.mode("radiator_1") is Mode.FORCED
    assert e.load_state("radiator_1") is LoadState.FORCED
    assert e.relays_on == {"radiator_1"}
    assert e.next_check_at() is None or e.next_check_at() > T0 + m(3)
    # Its thermostat calls again: it takes its slot back at once.
    assert e.evaluate(T0 + m(30), 0, drawing) == []
    assert e.forced_idle_ids == frozenset()
    assert e.committed_power_w == 1600


def test_an_idle_forced_load_lets_another_start_and_takes_its_slot_back():
    e = engine(METERED, RAD2)  # radiator_1: forced; radiator_2: automatic
    e.set_mode("radiator_1", Mode.FORCED)
    cut = {"radiator_1": LoadReading(power_w=0), "radiator_2": LoadReading(power_w=1600)}
    # Production covers the base load and one radiator, not two.
    sun = 900 + 1.25 * 1600 + 100
    for step in range(0, 3):
        assert e.evaluate(T0 + m(step), sun, cut) == []
    assert e.forced_idle_ids == {"radiator_1"}
    # Its slot is free: the next one starts after the handover wait.
    assert e.evaluate(T0 + m(3), sun, cut) == [Command("radiator_2", Action.TURN_ON)]
    assert e.next_check_at() is None or e.next_check_at() > T0 + m(3)
    # The water heater draws again: not enough for both, the automatic one goes.
    drawing = {"radiator_1": LoadReading(power_w=1500), "radiator_2": LoadReading(power_w=1600)}
    stopped = []
    for step in range(20, 24):
        stopped += e.evaluate(T0 + m(step), sun, drawing)
    assert stopped == [Command("radiator_2", Action.TURN_OFF)]
    assert e.relays_on == {"radiator_1"}


def test_forced_without_a_power_reading_stays_on():
    e = engine(METERED, RAD2)
    e.set_mode("radiator_1", Mode.FORCED)
    for step in range(0, 30):
        assert e.evaluate(T0 + m(step), 0, {"radiator_1": LoadReading(power_w=None)}) == []
    assert e.load_state("radiator_1") is LoadState.FORCED


def test_forced_takes_a_slot_in_the_start_threshold():
    e = engine()
    e.set_mode("radiator_1", Mode.FORCED)
    # 900 base + 1600 forced + 1.25 x 1600 = 4500 W to start radiator_2.
    e.evaluate(T0, 4499)
    assert e.evaluate(T0 + m(10), 4499) == []
    e.evaluate(T0 + m(11), 4500)
    assert e.evaluate(T0 + m(21), 4500) == [on("radiator_2")]
    assert e.committed_power_w == 3200


def test_forced_eats_production_so_auto_load_is_shed_not_forced():
    e = engine()
    e.evaluate(T0, PLENTY)
    assert e.evaluate(T0 + m(10), PLENTY) == [on("radiator_1")]
    assert e.set_mode("radiator_2", Mode.FORCED) == [on("radiator_2")]
    # 900 + 1600 + 1600 = 4100 needed; 3000 is not enough.
    e.evaluate(T0 + m(11), 3000)
    assert e.evaluate(T0 + m(12), 3000) == [off("radiator_1")]
    for step in range(13, 30):
        assert e.evaluate(T0 + m(step), 3000) == []
    assert e.relays_on == {"radiator_2"}


def test_forced_counts_for_the_low_battery_limit():
    e = engine(has_battery_sensor=True)
    e.set_mode("radiator_2", Mode.FORCED)
    # Battery low, limit 1, already taken by the forced load: nothing starts.
    for step in range(0, 30):
        assert e.evaluate(T0 + m(step), PLENTY, battery_pct=20) == []
    assert e.active_load_ids == ()


def test_forced_is_never_shed_by_low_battery():
    e = engine(has_battery_sensor=True)
    e.evaluate(T0, PLENTY, battery_pct=90)
    assert e.evaluate(T0 + m(10), PLENTY, battery_pct=90) == [on("radiator_1")]
    e.set_mode("radiator_2", Mode.FORCED)
    e.evaluate(T0 + m(11), PLENTY, battery_pct=20)
    assert e.evaluate(T0 + m(12), PLENTY, battery_pct=20) == [off("radiator_1")]
    for step in range(13, 30):
        assert e.evaluate(T0 + m(step), PLENTY, battery_pct=20) == []
    assert e.relays_on == {"radiator_2"}


def test_auto_load_on_becomes_forced_without_a_command():
    e = engine()
    e.evaluate(T0, PLENTY)
    assert e.evaluate(T0 + m(10), PLENTY) == [on("radiator_1")]
    assert e.set_mode("radiator_1", Mode.FORCED) == []
    assert e.active_load_ids == ()
    assert e.relays_on == {"radiator_1"}


def test_off_switches_off_and_is_skipped():
    e = engine()
    e.evaluate(T0, PLENTY)
    assert e.evaluate(T0 + m(10), PLENTY) == [on("radiator_1")]
    assert e.set_mode("radiator_1", Mode.OFF) == [off("radiator_1")]
    assert e.load_state("radiator_1") is LoadState.OFF
    # radiator_2 is next in line now.
    e.evaluate(T0 + m(11), PLENTY)
    assert e.evaluate(T0 + m(21), PLENTY) == [on("radiator_2")]
    for step in range(22, 60):
        assert e.evaluate(T0 + m(step), PLENTY) == []
    assert e.load_state("radiator_1") is LoadState.OFF


def test_off_when_already_off_sends_nothing():
    e = engine()
    assert e.set_mode("radiator_1", Mode.OFF) == []


def test_forced_to_off_switches_off():
    e = engine()
    e.set_mode("radiator_1", Mode.FORCED)
    assert e.set_mode("radiator_1", Mode.OFF) == [off("radiator_1")]
    assert e.relays_on == frozenset()


def test_forced_back_to_auto_switches_off_and_waits():
    e = engine()
    e.set_mode("radiator_1", Mode.FORCED)
    assert e.set_mode("radiator_1", Mode.AUTO) == [off("radiator_1")]
    assert e.load_state("radiator_1") is LoadState.WAITING
    e.evaluate(T0, PLENTY)
    assert e.evaluate(T0 + m(10), PLENTY) == [on("radiator_1")]


def test_same_mode_twice_sends_nothing():
    e = engine()
    e.set_mode("radiator_1", Mode.FORCED)
    assert e.set_mode("radiator_1", Mode.FORCED) == []


def test_forced_clears_discharged():
    e = engine(METERED, RAD2)
    e.evaluate(T0, PLENTY, {"radiator_1": LoadReading(power_w=1600)})
    assert e.evaluate(T0 + m(10), PLENTY, {"radiator_1": LoadReading(power_w=1600)}) == [
        on("radiator_1")
    ]
    cut = {"radiator_1": LoadReading(power_w=5)}
    e.evaluate(T0 + m(11), PLENTY, cut)
    assert e.evaluate(T0 + m(12), PLENTY, cut) == [off("radiator_1")]
    assert e.load_state("radiator_1") is LoadState.DISCHARGED
    assert e.set_mode("radiator_1", Mode.FORCED) == [on("radiator_1")]
    assert e.load_state("radiator_1") is LoadState.FORCED
    assert e.discharged_load_ids == frozenset()


def test_cycle_reset_puts_every_load_back_to_auto():
    e = engine()
    e.evaluate(datetime(2026, 12, 12, 22, 0), 0)
    e.set_mode("radiator_1", Mode.FORCED)
    e.set_mode("radiator_2", Mode.OFF)
    assert e.next_check_at() == datetime(2026, 12, 13, 6, 0)
    assert e.evaluate(datetime(2026, 12, 13, 6, 0), 0) == [off("radiator_1")]
    assert e.modes == {}
    assert e.load_state("radiator_1") is LoadState.WAITING
    assert e.load_state("radiator_2") is LoadState.WAITING


def test_manual_reset_cycle_returns_the_commands():
    e = engine()
    e.set_mode("radiator_1", Mode.FORCED)
    assert e.reset_cycle() == [off("radiator_1")]


def test_restore_modes_sends_nothing_and_reports_relays():
    e = engine()
    e.restore_modes({"radiator_1": Mode.FORCED, "gone": Mode.OFF, "radiator_2": Mode.OFF})
    assert e.modes == {"radiator_1": Mode.FORCED, "radiator_2": Mode.OFF}
    assert e.relays_on == {"radiator_1"}
    assert e.evaluate(T0, 0) == []


# -- priority order ------------------------------------------------------------


def test_reorder_changes_who_starts_first():
    e = engine()
    assert e.priority_order == ("radiator_1", "radiator_2")
    e.reorder(["radiator_2", "radiator_1"])
    assert e.priority_order == ("radiator_2", "radiator_1")
    e.evaluate(T0, PLENTY)
    assert e.evaluate(T0 + m(10), PLENTY) == [on("radiator_2")]


def test_reorder_restarts_the_countdown_when_the_next_load_changes():
    e = engine()
    e.evaluate(T0, PLENTY)
    e.evaluate(T0 + m(9), PLENTY)
    e.reorder(["radiator_2", "radiator_1"])
    assert e.evaluate(T0 + m(10), PLENTY) == []
    assert e.evaluate(T0 + m(19), PLENTY) == []
    assert e.evaluate(T0 + m(20), PLENTY) == [on("radiator_2")]


def test_reorder_keeps_loads_on():
    e = engine()
    e.evaluate(T0, PLENTY)
    assert e.evaluate(T0 + m(10), PLENTY) == [on("radiator_1")]
    e.reorder(["radiator_2", "radiator_1"])
    assert e.active_load_ids == ("radiator_1",)


def test_reorder_must_name_every_load_once():
    import pytest

    e = engine()
    for bad in (["radiator_1"], ["radiator_1", "radiator_1"], ["radiator_1", "x"]):
        with pytest.raises(ValueError):
            e.reorder(bad)
