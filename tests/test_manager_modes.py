"""End-to-end tests of the thermostat, the mode selector and the manual modes."""

from datetime import datetime

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.gaussolar.const import (
    CONF_AREA,
    CONF_BASE_LOAD_W,
    CONF_CUTOFF_PCT,
    CONF_DEVICE,
    CONF_INTERNAL_TEMP_SENSOR,
    CONF_KIND,
    CONF_MAX_ROOM_TEMP_C,
    CONF_NOMINAL_POWER_W,
    CONF_POWER_SENSOR,
    CONF_PRODUCTION_SENSORS,
    CONF_ROOM_TEMP_SENSOR,
    CONF_SWITCH,
    DOMAIN,
    SUBENTRY_CONSUMER,
)

from .test_manager import midday, W, advance, auto_enable_custom_integrations, relays, state  # noqa: F401

C = {"device_class": "temperature", "unit_of_measurement": "°C"}


def heater(key: str, title: str, area: str | None = None) -> ConfigSubentryData:
    data = {
        CONF_KIND: "storage_heater",
        CONF_DEVICE: f"device_{key}",
        CONF_SWITCH: f"switch.{key}",
        CONF_POWER_SENSOR: f"sensor.{key}_power",
        CONF_NOMINAL_POWER_W: 1600.0,
        CONF_CUTOFF_PCT: 10.0,
        CONF_INTERNAL_TEMP_SENSOR: f"sensor.{key}_internal",
        CONF_ROOM_TEMP_SENSOR: "sensor.room",
        CONF_MAX_ROOM_TEMP_C: 23,
    }
    if area:
        data[CONF_AREA] = area
    return ConfigSubentryData(
        data=data, subentry_type=SUBENTRY_CONSUMER, title=title, unique_id=None
    )


def water_heater() -> ConfigSubentryData:
    return ConfigSubentryData(
        data={
            CONF_KIND: "resistive_load",
            CONF_DEVICE: "device_rad2",
            CONF_SWITCH: "switch.rad2",
            CONF_POWER_SENSOR: "sensor.rad2_power",
            CONF_NOMINAL_POWER_W: 1600.0,
            CONF_CUTOFF_PCT: 10.0,
        },
        subentry_type=SUBENTRY_CONSUMER,
        title="Termo",
        unique_id=None,
    )


async def setup(hass: HomeAssistant, area: str | None = None) -> MockConfigEntry:
    hass.states.async_set("sensor.room", "19.5", C)
    hass.states.async_set("sensor.rad1_internal", "41.0", C)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={CONF_PRODUCTION_SENSORS: ["sensor.pv"], CONF_BASE_LOAD_W: 600.0},
        options={"start_delay_min": 10},  # written with the old 10-minute wait
        subentries_data=[heater("rad1", "Salon", area), water_heater()],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def reload(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()


async def climate(hass: HomeAssistant, service: str, **data) -> None:
    await hass.services.async_call(
        "climate", service, {"entity_id": "climate.salon", **data}, blocking=True
    )
    await hass.async_block_till_done()


async def test_storage_heater_gets_a_thermostat(hass, relays):
    await setup(hass)
    thermostat = hass.states.get("climate.salon")
    assert thermostat.state == "auto"
    assert thermostat.attributes["hvac_modes"] == ["auto", "heat", "off"]
    assert thermostat.attributes["hvac_action"] == "idle"
    assert thermostat.attributes["current_temperature"] == 19.5
    assert thermostat.attributes["temperature"] == 23
    assert thermostat.attributes["internal_temperature"] == 41.0
    assert thermostat.attributes["gaussolar_state"] == "waiting"
    # The water heater has a mode selector instead.
    assert hass.states.get("climate.termo") is None
    assert state(hass, "select.termo_mode") == "auto"
    assert hass.states.get("select.salon_mode") is None


async def test_heat_forces_the_relay_on_without_sun(hass, freezer, relays):
    midday(freezer)
    await setup(hass)
    await climate(hass, "set_hvac_mode", hvac_mode="heat")
    assert state(hass, "switch.rad1") == "on"
    assert state(hass, "climate.salon") == "heat"
    assert hass.states.get("climate.salon").attributes["hvac_action"] == "heating"
    assert state(hass, "sensor.salon_state") == "forced"
    assert state(hass, "sensor.gaussolar_committed_power") == "1600.0"
    await advance(hass, freezer, 30)
    assert state(hass, "switch.rad1") == "on"


async def test_off_switches_the_relay_off_and_auto_restarts_normally(
    hass, freezer, relays
):
    await setup(hass)
    hass.states.async_set("sensor.pv", "10000", W)
    await advance(hass, freezer, 10.5)
    assert state(hass, "switch.rad1") == "on"
    await climate(hass, "set_hvac_mode", hvac_mode="off")
    assert state(hass, "switch.rad1") == "off"
    assert state(hass, "sensor.salon_state") == "off"
    assert hass.states.get("climate.salon").attributes["hvac_action"] == "off"
    await advance(hass, freezer, 30)
    assert state(hass, "switch.rad1") == "off"
    await climate(hass, "turn_on")
    assert state(hass, "climate.salon") == "auto"
    assert state(hass, "sensor.salon_state") == "waiting"


async def test_target_is_kept_across_a_reload(hass, relays):
    entry = await setup(hass)
    await climate(hass, "set_temperature", temperature=21.5)
    assert hass.states.get("climate.salon").attributes["temperature"] == 21.5
    await reload(hass, entry)
    assert hass.states.get("climate.salon").attributes["temperature"] == 21.5


async def test_forced_is_kept_across_a_reload(hass, relays):
    entry = await setup(hass)
    await climate(hass, "set_hvac_mode", hvac_mode="heat")
    await reload(hass, entry)
    assert state(hass, "climate.salon") == "heat"
    assert state(hass, "switch.rad1") == "on"


async def test_mode_selector_forces_and_switches_off(hass, relays):
    await setup(hass)
    for option, relay in (("forced", "on"), ("off", "off"), ("auto", "off")):
        await hass.services.async_call(
            "select",
            "select_option",
            {"entity_id": "select.termo_mode", "option": option},
            blocking=True,
        )
        await hass.async_block_till_done()
        assert state(hass, "select.termo_mode") == option
        assert state(hass, "switch.rad2") == relay


async def test_manual_modes_go_back_to_auto_at_six(hass, freezer, relays):
    local = datetime(2026, 12, 12, 5, 50, tzinfo=dt_util.get_default_time_zone())
    freezer.move_to(dt_util.as_utc(local))
    await setup(hass)
    await climate(hass, "set_hvac_mode", hvac_mode="heat")
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.termo_mode", "option": "off"},
        blocking=True,
    )
    await advance(hass, freezer, 11)
    assert state(hass, "climate.salon") == "auto"
    assert state(hass, "switch.rad1") == "off"
    assert state(hass, "select.termo_mode") == "auto"


async def test_device_is_placed_in_the_room_chosen_at_setup(hass, relays):
    area = ar.async_get(hass).async_create("Salón")
    entry = await setup(hass, area.id)
    subentry_id = next(iter(entry.subentries))
    registry = dr.async_get(hass)
    device = registry.async_get_device_by_identifier((DOMAIN, subentry_id), entry.entry_id)
    assert device.area_id == area.id
    # A room changed by hand is kept on reload.
    other = ar.async_get(hass).async_create("Cocina")
    dr.async_get(hass).async_update_device(device.id, area_id=other.id)
    await reload(hass, entry)
    device = registry.async_get_device_by_identifier((DOMAIN, subentry_id), entry.entry_id)
    assert device.area_id == other.id
