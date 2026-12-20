"""Tests for the installation settings (panel "Ajustes")."""

from datetime import timedelta

import pytest

pytest.importorskip("homeassistant")

from custom_components.gaussolar.settings import (
    Settings,
    SettingsError,
    temper_range_id,
)


def test_defaults_match_decisions():
    settings = Settings()
    assert settings.start_delay_min == 5
    assert settings.handover_delay_min == 1
    assert settings.stop_delay_min == 1
    assert settings.start_dip_tolerance_min == 1
    assert settings.start_margin == 1.25
    assert settings.compressor_rest_min == 5
    assert (settings.battery_low_pct, settings.battery_low_max_loads) == (40, 1)
    assert (settings.battery_mid_pct, settings.battery_mid_max_loads) == (75, 2)
    assert settings.temper_ranges == {
        "low": (30, 60),
        "mid": (60, 90),
        "high": (90, 120),
    }


def test_global_config_carries_every_value():
    settings = Settings(
        base_load_w=700,
        start_delay_min=3,
        handover_delay_min=0.5,
        stop_delay_min=2,
        start_dip_tolerance_min=0.5,
        start_margin=1.1,
        compressor_rest_min=8,
        battery_low_pct=30,
        battery_low_max_loads=1,
        battery_mid_pct=60,
        battery_mid_max_loads=3,
    )
    config = settings.global_config(has_battery_sensor=True)
    assert config.base_load_w == 700
    assert config.start_delay == timedelta(minutes=3)
    assert config.handover_delay == timedelta(seconds=30)
    assert config.stop_delay == timedelta(minutes=2)
    assert config.start_dip_tolerance == timedelta(seconds=30)
    assert config.start_margin == 1.1
    assert config.compressor_rest == timedelta(minutes=8)
    assert config.battery_limits == ((30, 1), (60, 3))
    assert config.has_battery_sensor


def test_from_dict_keeps_the_rest_and_round_trips():
    base = Settings(base_load_w=900)
    changed = Settings.from_dict({"start_delay_min": 3, "temper_low": [35, 55]}, base)
    assert changed.start_delay_min == 3
    assert changed.temper_low == (35, 55)
    assert changed.base_load_w == 900
    assert Settings.from_dict(changed.as_dict()) == changed
    assert "base_load_w" not in changed.options()


@pytest.mark.parametrize(
    "values",
    [
        {"start_delay_min": 0},
        {"start_delay_min": 61},
        {"start_delay_min": "abc"},
        {"start_delay_min": True},
        {"handover_delay_min": 6},  # longer than the 5-minute start wait
        {"start_dip_tolerance_min": 5},  # not shorter than the start wait
        {"stop_delay_min": 0},
        {"start_margin": 0.9},
        {"compressor_rest_min": -1},
        {"compressor_rest_min": 31},
        {"base_load_w": -1},
        {"battery_mid_pct": 30},  # below the first threshold (40)
        {"battery_mid_max_loads": 1, "battery_low_max_loads": 2},
        {"battery_mid_max_loads": 1.5},
        {"battery_low_max_loads": 0},
        {"temper_low": [60, 30]},
        {"temper_high": [90, 130]},
        {"temper_mid": [60]},
    ],
)
def test_invalid_values_are_rejected_with_their_field(values):
    with pytest.raises(SettingsError) as err:
        Settings.from_dict(values)
    assert err.value.field in values


def test_old_range_ids_are_understood():
    assert temper_range_id("30-60") == "low"
    assert temper_range_id("60-90") == "mid"
    assert temper_range_id("90-120") == "high"
    assert temper_range_id("mid") == "mid"
    assert temper_range_id("10-20") is None
    assert temper_range_id(None) is None


def test_measured_base_load_threshold():
    assert Settings().measured_base_from_pct == 90
    assert Settings().global_config(True).measured_base_from_pct == 90
    # Off with 0, and without a battery sensor.
    assert Settings(measured_base_from_pct=0).global_config(True).measured_base_from_pct is None
    assert Settings().global_config(False).measured_base_from_pct is None
    with pytest.raises(SettingsError) as err:
        Settings(measured_base_from_pct=101)
    assert err.value.field == "measured_base_from_pct"
