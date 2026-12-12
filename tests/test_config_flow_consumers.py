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
    CONF_ROOM_TEMP_SENSOR,
    CONF_SWITCH,
    DOMAIN,
    SUBENTRY_CONSUMER,
)

RADIATOR_1 = {
    CONF_KIND: "resistive_load",
    CONF_SWITCH: "switch.radiator_1",
    CONF_POWER_SENSOR: "sensor.radiator_1_power",
    CONF_NOMINAL_POWER_W: 1600.0,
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
        CONF_KIND: "resistive_load",
        CONF_SWITCH: "switch.radiator_2",
        CONF_POWER_SENSOR: "sensor.radiator_2_power",
        CONF_NOMINAL_POWER_W: 1600,
        CONF_CUTOFF_PCT: 10,
        CONF_MAX_ROOM_TEMP_C: 23,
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


async def test_add_resistive_load_in_one_step(hass, entry):
    result = await add(
        hass,
        entry,
        common(room_temp_sensor="sensor.room", max_room_temp_c=22.5),
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert consumers(entry)["Radiador 2"] == {
        CONF_KIND: "resistive_load",
        CONF_SWITCH: "switch.radiator_2",
        CONF_POWER_SENSOR: "sensor.radiator_2_power",
        CONF_NOMINAL_POWER_W: 1600.0,
        CONF_CUTOFF_PCT: 10.0,
        CONF_ROOM_TEMP_SENSOR: "sensor.room",
        CONF_MAX_ROOM_TEMP_C: 22.5,
    }


async def test_storage_heater_asks_for_its_internal_probe(hass, entry):
    user_input = common(kind="storage_heater")
    del user_input[CONF_POWER_SENSOR]
    result = await add(hass, entry, user_input)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "storage"

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_INTERNAL_TEMP_SENSOR: "sensor.radiator_2_internal"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    data = consumers(entry)["Radiador 2"]
    assert data[CONF_KIND] == "storage_heater"
    assert CONF_POWER_SENSOR not in data
    assert data[CONF_INTERNAL_TEMP_SENSOR] == "sensor.radiator_2_internal"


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
        (
            {CONF_ROOM_TEMP_SENSOR: "sensor.room_f"},
            CONF_ROOM_TEMP_SENSOR,
            "invalid_temperature_unit",
        ),
    ],
)
async def test_invalid_common_inputs(hass, entry, overrides, field, error):
    result = await add(hass, entry, common(**overrides))
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {field: error}


async def test_internal_probe_must_be_celsius(hass, entry):
    result = await add(hass, entry, common(kind="storage_heater"))
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_INTERNAL_TEMP_SENSOR: "sensor.room_f"}
    )
    assert result["step_id"] == "storage"
    assert result["errors"] == {CONF_INTERNAL_TEMP_SENSOR: "invalid_temperature_unit"}


async def test_edit_resistive_load_into_storage_heater_and_back(hass, entry):
    subentry_id = next(iter(entry.subentries))
    own = common(
        name="Radiador 1",
        switch="switch.radiator_1",
        power_sensor="sensor.radiator_1_power",
    )

    # Keeping its own name, relay and meter is not a conflict.
    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {**own, CONF_KIND: "storage_heater"}
    )
    assert result["step_id"] == "storage"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_INTERNAL_TEMP_SENSOR: "sensor.radiator_1_internal"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    data = consumers(entry)["Radiador 1"]
    assert data[CONF_KIND] == "storage_heater"
    assert data[CONF_INTERNAL_TEMP_SENSOR] == "sensor.radiator_1_internal"

    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], own
    )
    assert result["type"] is FlowResultType.ABORT
    data = consumers(entry)["Radiador 1"]
    assert data[CONF_KIND] == "resistive_load"
    assert CONF_INTERNAL_TEMP_SENSOR not in data  # Storage-only field dropped.


async def test_consumers_keep_the_order_they_were_added(hass, entry):
    hass.states.async_set("switch.water_heater", "off")
    termo = common(name="Termo", switch="switch.water_heater")
    del termo[CONF_POWER_SENSOR]
    for user_input in (termo, common()):
        result = await add(hass, entry, user_input)
        assert result["type"] is FlowResultType.CREATE_ENTRY
    assert list(consumers(entry)) == ["Radiador 1", "Termo", "Radiador 2"]
