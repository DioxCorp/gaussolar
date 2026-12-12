"""Tests for the consumer subentry flow (add / edit a consumer)."""

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant import config_entries
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.gaussolar.const import (
    CONF_BASE_LOAD_W,
    CONF_CUTOFF_PCT,
    CONF_INTERNAL_TEMP_SENSOR,
    CONF_KIND,
    CONF_MAX_ROOM_TEMP_C,
    CONF_NAME,
    CONF_NOMINAL_POWER_W,
    CONF_POWER_SENSOR,
    CONF_PRODUCTION_SENSORS,
    CONF_PURPOSE,
    CONF_ROOM_TEMP_SENSOR,
    CONF_SWITCH,
    CONF_TEMPER_TARGET_C,
    DOMAIN,
    SUBENTRY_CONSUMER,
)

RADIATOR_1 = {
    CONF_KIND: "radiator",
    CONF_SWITCH: "switch.radiator_1",
    CONF_POWER_SENSOR: "sensor.radiator_1_power",
    CONF_NOMINAL_POWER_W: 1600.0,
    CONF_PURPOSE: "charge",
    CONF_CUTOFF_PCT: 10.0,
    CONF_MAX_ROOM_TEMP_C: 23.0,
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    return


@pytest.fixture(autouse=True)
def entities(hass: HomeAssistant) -> None:
    for n in (1, 2):
        hass.states.async_set(f"switch.radiator_{n}", "off")
        hass.states.async_set(
            f"sensor.radiator_{n}_power",
            "0",
            {"device_class": "power", "unit_of_measurement": "W"},
        )
        hass.states.async_set(
            f"sensor.radiator_{n}_internal",
            "40",
            {"device_class": "temperature", "unit_of_measurement": "°C"},
        )
    hass.states.async_set(
        "sensor.room", "21", {"device_class": "temperature", "unit_of_measurement": "°C"}
    )
    hass.states.async_set(
        "sensor.room_f", "70", {"device_class": "temperature", "unit_of_measurement": "°F"}
    )
    hass.states.async_set(
        "sensor.energy", "12", {"device_class": "energy", "unit_of_measurement": "kWh"}
    )


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={CONF_PRODUCTION_SENSORS: ["sensor.pv1"], CONF_BASE_LOAD_W: 600.0},
        subentries_data=[
            ConfigSubentryData(
                data=RADIATOR_1,
                subentry_type=SUBENTRY_CONSUMER,
                title="Radiador 1",
                unique_id=None,
            )
        ],
    )
    entry.add_to_hass(hass)
    return entry


def common(**overrides) -> dict:
    data = {
        CONF_NAME: "Radiador 2",
        CONF_KIND: "radiator",
        CONF_SWITCH: "switch.radiator_2",
        CONF_POWER_SENSOR: "sensor.radiator_2_power",
        CONF_NOMINAL_POWER_W: 1600,
        CONF_PURPOSE: "charge",
        CONF_CUTOFF_PCT: 10,
    }
    data.update(overrides)
    return data


async def add(hass: HomeAssistant, entry: MockConfigEntry, user_input: dict):
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_CONSUMER),
        context={"source": config_entries.SOURCE_USER},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    return await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input
    )


def consumers(entry: MockConfigEntry) -> dict[str, dict]:
    return {sub.title: dict(sub.data) for sub in entry.subentries.values()}


async def test_add_charge_consumer(hass, entry):
    result = await add(hass, entry, common())
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "charge"

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {CONF_ROOM_TEMP_SENSOR: "sensor.room", CONF_MAX_ROOM_TEMP_C: 22.5},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert consumers(entry)["Radiador 2"] == {
        CONF_KIND: "radiator",
        CONF_SWITCH: "switch.radiator_2",
        CONF_POWER_SENSOR: "sensor.radiator_2_power",
        CONF_NOMINAL_POWER_W: 1600.0,
        CONF_PURPOSE: "charge",
        CONF_CUTOFF_PCT: 10.0,
        CONF_ROOM_TEMP_SENSOR: "sensor.room",
        CONF_MAX_ROOM_TEMP_C: 22.5,
    }


async def test_add_temper_consumer_without_meter(hass, entry):
    user_input = common(purpose="temper")
    del user_input[CONF_POWER_SENSOR]
    result = await add(hass, entry, user_input)
    assert result["step_id"] == "temper"

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {
            CONF_INTERNAL_TEMP_SENSOR: "sensor.radiator_2_internal",
            CONF_TEMPER_TARGET_C: "60",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    data = consumers(entry)["Radiador 2"]
    assert CONF_POWER_SENSOR not in data
    assert data[CONF_INTERNAL_TEMP_SENSOR] == "sensor.radiator_2_internal"
    assert data[CONF_TEMPER_TARGET_C] == 60


@pytest.mark.parametrize(
    ("overrides", "field", "error"),
    [
        ({CONF_NAME: "  "}, CONF_NAME, "name_required"),
        ({CONF_NAME: "radiador 1"}, CONF_NAME, "name_in_use"),
        ({CONF_SWITCH: "switch.radiator_1"}, CONF_SWITCH, "switch_in_use"),
        ({CONF_SWITCH: "switch.missing"}, CONF_SWITCH, "entity_not_found"),
        (
            {CONF_POWER_SENSOR: "sensor.radiator_1_power"},
            CONF_POWER_SENSOR,
            "power_sensor_in_use",
        ),
        ({CONF_POWER_SENSOR: "sensor.energy"}, CONF_POWER_SENSOR, "invalid_power_unit"),
    ],
)
async def test_invalid_common_inputs(hass, entry, overrides, field, error):
    result = await add(hass, entry, common(**overrides))
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {field: error}


async def test_temperature_sensors_must_be_celsius(hass, entry):
    result = await add(hass, entry, common())
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {CONF_ROOM_TEMP_SENSOR: "sensor.room_f", CONF_MAX_ROOM_TEMP_C: 23},
    )
    assert result["errors"] == {CONF_ROOM_TEMP_SENSOR: "invalid_temperature_unit"}

    result = await add(hass, entry, common(purpose="temper"))
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {CONF_INTERNAL_TEMP_SENSOR: "sensor.room_f", CONF_TEMPER_TARGET_C: "60"},
    )
    assert result["errors"] == {CONF_INTERNAL_TEMP_SENSOR: "invalid_temperature_unit"}


async def test_edit_consumer_from_charge_to_temper(hass, entry):
    subentry_id = next(iter(entry.subentries))
    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    assert result["step_id"] == "reconfigure"

    # Keeping its own name, relay and meter is not a conflict.
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        common(
            name="Radiador 1",
            switch="switch.radiator_1",
            power_sensor="sensor.radiator_1_power",
            purpose="temper",
        ),
    )
    assert result["step_id"] == "temper"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {
            CONF_INTERNAL_TEMP_SENSOR: "sensor.radiator_1_internal",
            CONF_TEMPER_TARGET_C: "90",
        },
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    data = consumers(entry)["Radiador 1"]
    assert data[CONF_PURPOSE] == "temper"
    assert data[CONF_TEMPER_TARGET_C] == 90
    assert CONF_MAX_ROOM_TEMP_C not in data  # Charge-only field dropped.


async def test_consumers_keep_the_order_they_were_added(hass, entry):
    hass.states.async_set("switch.water_heater", "off")
    for name, switch in (("Termo", "switch.water_heater"), ("Radiador 2", None)):
        user_input = common(name=name)
        if switch:
            user_input.update(kind="water_heater", switch=switch)
            del user_input[CONF_POWER_SENSOR]
        result = await add(hass, entry, user_input)
        await hass.config_entries.subentries.async_configure(
            result["flow_id"], {CONF_MAX_ROOM_TEMP_C: 23}
        )
    assert list(consumers(entry)) == ["Radiador 1", "Termo", "Radiador 2"]
