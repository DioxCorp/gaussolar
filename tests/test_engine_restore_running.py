"""Loads kept ON across a reload of the configuration."""

from datetime import datetime, timedelta

from gaussolar_engine import Action, Command, Engine, GlobalConfig, LoadConfig, LoadReading, LoadState, Mode

from tests.engine_config import config as engine_config

T0 = datetime(2026, 12, 12, 12, 0, 0)
RAD1 = LoadConfig("radiator_1", 1600, priority=1, has_power_meter=True)
RAD2 = LoadConfig("radiator_2", 1600, priority=2, has_power_meter=True)
RAD3 = LoadConfig("radiator_3", 1600, priority=3)


def engine() -> Engine:
    return Engine(engine_config(base_load_w=900), (RAD1, RAD2, RAD3))


def test_running_loads_come_back_in_start_order():
    e = engine()
    e.restore_running([("radiator_2", T0), ("radiator_1", T0 + timedelta(minutes=10))])
    assert e.active_load_ids == ("radiator_2", "radiator_1")
    assert e.load_state("radiator_1") is LoadState.CHARGING
    assert e.committed_power_w == 3200
    # Not enough for both: the last started (radiator_1) goes first (LIFO).
    drawing = {"radiator_1": LoadReading(power_w=1600), "radiator_2": LoadReading(power_w=1600)}
    commands = []
    for second in range(0, 75, 5):
        commands += e.evaluate(T0 + timedelta(minutes=20, seconds=second), 900 + 2000, drawing)
    assert commands == [Command("radiator_1", Action.TURN_OFF)]


def test_start_times_are_kept():
    e = engine()
    e.restore_running([("radiator_1", T0)])
    assert e.running_since == [("radiator_1", T0)]


def test_unknown_manual_and_discharged_loads_are_ignored():
    e = engine()
    e.restore_discharged(["radiator_3"])
    e.restore_modes({"radiator_2": Mode.FORCED})
    e.restore_running([("gone", T0), ("radiator_2", T0), ("radiator_3", T0), ("radiator_1", T0)])
    assert e.active_load_ids == ("radiator_1",)


def test_grace_counts_from_the_original_start():
    e = engine()
    e.restore_running([("radiator_1", T0)])
    # Started 5 min ago: past its 1 min grace, so 1 minute below 1/10 ends it.
    low = {"radiator_1": LoadReading(power_w=5)}
    later = T0 + timedelta(minutes=5)
    e.evaluate(later, 10_000, low)
    commands = e.evaluate(later + timedelta(minutes=1, seconds=5), 10_000, low)
    assert Command("radiator_1", Action.TURN_OFF) in commands
    assert e.load_state("radiator_1") is LoadState.DISCHARGED



def test_switched_from_outside():
    """ON by hand -> Forced; OFF by hand -> Automatic, WAITING."""
    e = engine()
    e.restore_running([("radiator_1", T0), ("radiator_2", T0)])
    e.switched_from_outside("radiator_1", on=False)
    assert e.mode("radiator_1") is Mode.AUTO
    assert "radiator_1" not in e.relays_on
    assert e.load_state("radiator_1") is LoadState.WAITING
    assert e.committed_power_w == 1600
    e.switched_from_outside("radiator_3", on=True)
    assert e.mode("radiator_3") is Mode.FORCED
    assert "radiator_3" in e.relays_on
    e.switched_from_outside("radiator_3", on=False)
    assert e.mode("radiator_3") is Mode.AUTO
    assert e.relays_on == frozenset({"radiator_2"})
    e.switched_from_outside("unknown", on=True)
