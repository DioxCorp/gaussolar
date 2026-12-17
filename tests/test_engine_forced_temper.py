"""Tests for Forced + Templar and for changing Charge/Templar at run time."""

from datetime import datetime, timedelta

import pytest
from gaussolar_engine import (
    Action,
    Command,
    Engine,
    ForcedTemperPhase,
    GlobalConfig,
    LoadConfig,
    LoadReading,
    LoadState,
    Mode,
    Purpose,
)

from tests.engine_config import config as engine_config

T0 = datetime(2026, 12, 12, 12, 0, 0)
PLENTY = 100_000

# Templar 60-90 °C with an internal probe and a power meter.
RAD_T = LoadConfig(
    "radiator_t",
    1600,
    priority=1,
    purpose=Purpose.TEMPER,
    has_power_meter=True,
    temper_target_c=90,
    temper_min_c=60,
)
RAD2 = LoadConfig("radiator_2", 1600, priority=2, has_power_meter=True)


def m(value: float) -> timedelta:
    return timedelta(minutes=value)


def on(load_id: str) -> Command:
    return Command(load_id, Action.TURN_ON)


def off(load_id: str) -> Command:
    return Command(load_id, Action.TURN_OFF)


def temps(temp: float | None, power: float = 1500) -> dict[str, LoadReading]:
    return {
        "radiator_t": LoadReading(power_w=power, internal_temp_c=temp),
        "radiator_2": LoadReading(power_w=power),
    }


def forced(
    temp: float | None = 40, *, production: float | None = 0
) -> tuple[Engine, list[Command]]:
    """RAD_T put in Forced at T0 and evaluated once, with no sun by default."""
    engine = Engine(engine_config(base_load_w=900), [RAD_T, RAD2])
    assert engine.set_mode("radiator_t", Mode.FORCED) == []  # decided on evaluate
    return engine, engine.evaluate(T0, production, temps(temp))


def test_forced_temper_heats_below_the_top_without_sun():
    engine, commands = forced(40)
    assert commands == [on("radiator_t")]
    assert engine.relays_on == {"radiator_t"}
    assert engine.load_state("radiator_t") is LoadState.FORCED
    assert engine.committed_power_w == 1600  # heating takes a slot


def test_forced_temper_already_hot_rests_without_switching_on():
    engine, commands = forced(95)
    assert commands == []
    assert engine.relays_on == frozenset()
    assert engine.load_state("radiator_t") is LoadState.DISCHARGED
    assert engine.forced_temper_phase("radiator_t") is ForcedTemperPhase.RESTING


def test_forced_temper_cycles_between_bottom_and_top():
    engine, _ = forced(40)
    assert engine.evaluate(T0 + m(1), 0, temps(89)) == []
    # Reaches the top: off, resting, frees its slot.
    assert engine.evaluate(T0 + m(2), 0, temps(90)) == [off("radiator_t")]
    assert engine.load_state("radiator_t") is LoadState.DISCHARGED
    assert engine.committed_power_w == 0
    # Cools down, still within the range: keeps resting.
    assert engine.evaluate(T0 + m(30), 0, temps(61, power=0)) == []
    assert engine.evaluate(T0 + m(31), 0, temps(60, power=0)) == []
    # Below the bottom: heats again, even with no production at all.
    assert engine.evaluate(T0 + m(32), None, temps(59.5, power=0)) == [on("radiator_t")]
    assert engine.load_state("radiator_t") is LoadState.FORCED


def test_resting_forced_temper_frees_its_slot_for_automatic_loads():
    engine, _ = forced(95, production=PLENTY)
    # RAD2 starts with the normal 10-minute rule while RAD_T rests.
    assert engine.evaluate(T0 + m(10), PLENTY, temps(95)) == [on("radiator_2")]
    assert engine.relays_on == {"radiator_2"}


def test_forced_temper_without_probe_goes_off_and_no_reading():
    engine, _ = forced(40)
    assert engine.evaluate(T0 + m(1), 0, temps(None)) == []  # tolerated a while
    assert engine.relays_on == {"radiator_t"}
    assert engine.evaluate(T0 + m(2), 0, temps(None)) == [off("radiator_t")]
    assert engine.load_state("radiator_t") is LoadState.NO_READING
    assert engine.mode("radiator_t") is Mode.FORCED  # still Forced
    # The probe comes back cold: heats again.
    assert engine.evaluate(T0 + m(3), 0, temps(50)) == [on("radiator_t")]
    assert engine.load_state("radiator_t") is LoadState.FORCED


def test_probe_above_valid_range_counts_as_no_reading():
    engine, _ = forced(40)
    engine.evaluate(T0 + m(1), 0, temps(130))
    assert engine.evaluate(T0 + m(2), 0, temps(130)) == [off("radiator_t")]
    assert engine.load_state("radiator_t") is LoadState.NO_READING


def test_forced_temper_survives_the_cycle_reset_but_plain_forced_does_not():
    engine = Engine(engine_config(base_load_w=900), [RAD_T, RAD2])
    engine.set_mode("radiator_t", Mode.FORCED)
    assert engine.set_mode("radiator_2", Mode.FORCED) == [on("radiator_2")]
    evening = datetime(2026, 12, 12, 22, 0)
    assert engine.evaluate(evening, 0, temps(40)) == [on("radiator_t")]
    # The 1/10 grace period of the heating one ends first.
    assert engine.next_check_at() == evening + m(1)
    assert engine.evaluate(evening + m(1), 0, temps(41)) == []
    reset = datetime(2026, 12, 13, 6, 0)
    assert engine.next_check_at() == reset  # plain Forced still has to reset
    assert engine.evaluate(reset, 0, temps(50)) == [off("radiator_2")]
    assert engine.mode("radiator_t") is Mode.FORCED
    assert engine.mode("radiator_2") is Mode.AUTO
    assert engine.relays_on == {"radiator_t"}
    # Only Forced + Templar left: no cycle-reset deadline needed.
    assert engine.next_check_at() != datetime(2026, 12, 14, 6, 0)


def test_restored_forced_temper_rests_until_below_the_bottom():
    engine = Engine(engine_config(base_load_w=900), [RAD_T, RAD2])
    engine.restore_modes({"radiator_t": Mode.FORCED})
    assert engine.relays_on == frozenset()  # nothing switched on at start
    assert engine.evaluate(T0, 0, temps(75)) == []  # within the range: rests
    assert engine.evaluate(T0 + m(1), 0, temps(58)) == [on("radiator_t")]


def test_switched_on_by_hand_heats_up_to_the_top():
    engine, _ = forced(95)  # resting
    engine.switched_from_outside("radiator_t", True)
    assert engine.forced_temper_phase("radiator_t") is ForcedTemperPhase.HEATING
    assert engine.relays_on == {"radiator_t"}
    assert engine.evaluate(T0 + m(1), 0, temps(95)) == [off("radiator_t")]


def test_leaving_forced_switches_off_and_forgets_the_cycle():
    engine, _ = forced(40)
    assert engine.set_mode("radiator_t", Mode.AUTO) == [off("radiator_t")]
    assert engine.forced_temper_phase("radiator_t") is None
    assert engine.load_state("radiator_t") is LoadState.WAITING


def test_set_purpose_to_temper_on_a_forced_charge_load():
    charge = LoadConfig("radiator_t", 1600, priority=1, has_power_meter=True)
    engine = Engine(engine_config(base_load_w=900), [charge, RAD2])
    assert engine.set_mode("radiator_t", Mode.FORCED) == [on("radiator_t")]
    # Templar 60-90: no OFF then ON, it heats on towards the new top.
    assert engine.set_purpose("radiator_t", Purpose.TEMPER, 90, 60) == []
    assert engine.evaluate(T0, 0, temps(70)) == []  # below the top: still ON
    assert engine.relays_on == {"radiator_t"}
    # A narrower range already reached: the Forced + Templar rule rests it.
    assert engine.set_purpose("radiator_t", Purpose.TEMPER, 60, 30) == []
    assert engine.evaluate(T0, 0, temps(70)) == [off("radiator_t")]
    # Resting, a range above the probe: it decides again and heats.
    assert engine.set_purpose("radiator_t", Purpose.TEMPER, 90, 60) == []
    assert engine.evaluate(T0, 0, temps(70)) == [on("radiator_t")]
    # Back to Charge: plain Forced, ON.
    assert engine.set_purpose("radiator_t", Purpose.CHARGE) == []
    assert engine.forced_temper_phase("radiator_t") is None
    assert engine.relays_on == {"radiator_t"}


def test_set_purpose_in_automatic_gives_a_fresh_start():
    engine = Engine(engine_config(base_load_w=900), [RAD_T, RAD2])
    engine.evaluate(T0, PLENTY, temps(95))  # Templar at the top: DISCHARGED
    assert engine.load_state("radiator_t") is LoadState.DISCHARGED
    assert engine.set_purpose("radiator_t", Purpose.CHARGE) == []
    assert engine.load_state("radiator_t") is LoadState.WAITING
    assert engine.set_purpose("radiator_t", Purpose.CHARGE) == []  # no change


def test_automatic_temper_ignores_the_bottom_and_stops_at_the_top():
    engine = Engine(engine_config(base_load_w=900), [RAD_T, RAD2])
    engine.evaluate(T0, PLENTY, temps(40))
    assert engine.evaluate(T0 + m(10), PLENTY, temps(40)) == [on("radiator_t")]
    assert engine.load_state("radiator_t") is LoadState.TEMPERING
    assert engine.evaluate(T0 + m(11), PLENTY, temps(90)) == [off("radiator_t")]
    assert engine.load_state("radiator_t") is LoadState.DISCHARGED
    # Cooling below the bottom does not restart it in Automatic.
    assert engine.evaluate(T0 + m(60), PLENTY, temps(50)) == []
    assert engine.load_state("radiator_t") is LoadState.DISCHARGED


@pytest.mark.parametrize(
    "kwargs",
    [
        {"purpose": Purpose.TEMPER, "temper_target_c": 90, "temper_min_c": 90},
        {"purpose": Purpose.TEMPER, "temper_target_c": 90, "temper_min_c": -1},
        {"temper_min_c": 60},  # a range without Templar
    ],
)
def test_invalid_temper_range_is_rejected(kwargs):
    with pytest.raises(ValueError):
        LoadConfig("x", 1000, priority=1, **kwargs)


def test_forced_temper_rests_when_its_own_knob_cuts_before_the_top():
    """Knob at 80 °C in Templar 60-90: it stops drawing at 80, so it rests
    until the probe is below 60, then heats again."""
    engine, commands = forced(70)
    assert commands == [on("radiator_t")]
    # Within the 1-minute grace a low reading does not count.
    assert engine.evaluate(T0 + m(0.5), 0, temps(70, power=0)) == []
    assert engine.evaluate(T0 + m(1), 0, temps(80, power=0)) == []
    assert engine.evaluate(T0 + m(1.5), 0, temps(80, power=0)) == []
    assert engine.evaluate(T0 + m(2), 0, temps(80, power=0)) == [off("radiator_t")]
    assert engine.forced_temper_phase("radiator_t") is ForcedTemperPhase.RESTING
    assert engine.load_state("radiator_t") is LoadState.DISCHARGED
    assert engine.mode("radiator_t") is Mode.FORCED
    assert engine.evaluate(T0 + m(60), 0, temps(61, power=0)) == []
    assert engine.evaluate(T0 + m(90), 0, temps(59, power=0)) == [on("radiator_t")]
    # Heating again with a fresh grace period: drawing, so it stays ON.
    assert engine.evaluate(T0 + m(95), 0, temps(62)) == []
    assert engine.relays_on == {"radiator_t"}


def test_forced_temper_drawing_again_resets_the_minute():
    engine, _ = forced(70)
    engine.evaluate(T0 + m(1), 0, temps(75, power=0))
    assert engine.evaluate(T0 + m(1.5), 0, temps(75, power=1500)) == []  # knob on again
    assert engine.evaluate(T0 + m(2), 0, temps(75, power=0)) == []
    assert engine.relays_on == {"radiator_t"}
    assert engine.next_check_at() == T0 + m(3)


def test_restored_forced_temper_goes_on_heating_if_it_was():
    engine = Engine(engine_config(base_load_w=900), [RAD_T, RAD2])
    engine.restore_modes({"radiator_t": Mode.FORCED}, {"radiator_t": ForcedTemperPhase.HEATING})
    assert engine.relays_on == {"radiator_t"}  # switched on at start by the caller
    assert engine.evaluate(T0, 0, temps(79)) == []  # below 90: heats on
    assert engine.forced_temper_phases == {"radiator_t": ForcedTemperPhase.HEATING}


def test_restored_forced_temper_goes_on_resting_if_it_was():
    engine = Engine(engine_config(base_load_w=900), [RAD_T, RAD2])
    engine.restore_modes({"radiator_t": Mode.FORCED}, {"radiator_t": ForcedTemperPhase.RESTING})
    assert engine.evaluate(T0, 0, temps(79)) == []
    assert engine.evaluate(T0 + m(1), 0, temps(59)) == [on("radiator_t")]
