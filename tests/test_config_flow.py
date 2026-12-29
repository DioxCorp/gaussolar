"""Tests for the GausSolar config flow (global inputs)."""

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.gaussolar.const import (
    CONF_BASE_LOAD_W,
    CONF_BATTERY_SENSOR,
    CONF_GRID_SENSOR,
    CONF_PRODUCTION_SENSORS,
    CONF_WEATHER_ENTITY,
    DOMAIN,
)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load custom_components/gaussolar."""
    return


@pytest.fixture(autouse=True)
def sensors(hass: HomeAssistant) -> None:
    """Sensors like the ones in dev/packages/gaussolar_sim.yaml."""
    power = {"device_class": "power"}
    hass.states.async_set("sensor.pv1", "1000", {**power, "unit_of_measurement": "W"})
    hass.states.async_set("sensor.pv2", "1.5", {**power, "unit_of_measurement": "kW"})
    hass.states.async_set(
        "sensor.battery", "80", {"device_class": "battery", "unit_of_measurement": "%"}
    )
    hass.states.async_set(
        "sensor.energy", "12", {"device_class": "energy", "unit_of_measurement": "kWh"}
    )


async def start(hass: HomeAssistant):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )


async def submit(hass: HomeAssistant, user_input: dict):
    result = await start(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    return await hass.config_entries.flow.async_configure(result["flow_id"], user_input)


async def test_creates_entry_with_two_inverters_and_battery(hass: HomeAssistant):
    result = await submit(
        hass,
        {
            CONF_PRODUCTION_SENSORS: ["sensor.pv1", "sensor.pv2"],
            CONF_BATTERY_SENSOR: "sensor.battery",
            CONF_BASE_LOAD_W: 900,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "GausSolar"
    assert result["data"] == {
        CONF_PRODUCTION_SENSORS: ["sensor.pv1", "sensor.pv2"],
        CONF_BATTERY_SENSOR: "sensor.battery",
        CONF_BASE_LOAD_W: 900.0,
        "energy_dashboard": True,
    }


async def test_battery_is_optional(hass: HomeAssistant):
    result = await submit(
        hass, {CONF_PRODUCTION_SENSORS: ["sensor.pv1"], CONF_BASE_LOAD_W: 600}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert CONF_BATTERY_SENSOR not in result["data"]


async def test_weather_entity_is_optional_and_stored(hass: HomeAssistant):
    hass.states.async_set("weather.casa", "rainy")
    result = await submit(
        hass,
        {CONF_PRODUCTION_SENSORS: ["sensor.pv1"], CONF_BASE_LOAD_W: 600, CONF_WEATHER_ENTITY: "weather.casa"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_WEATHER_ENTITY] == "weather.casa"


async def test_grid_sensor_is_optional_and_stored(hass: HomeAssistant):
    result = await submit(
        hass,
        {CONF_PRODUCTION_SENSORS: ["sensor.pv1"], CONF_BASE_LOAD_W: 600, CONF_GRID_SENSOR: "sensor.pv2"},
    )
    # With a grid meter, the last step asks the contracted power.
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "contract"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"contracted_power_w": 4400}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_GRID_SENSOR] == "sensor.pv2"
    assert result["options"] == {"contracted_power_w": 4400.0}


@pytest.mark.parametrize(
    ("user_input", "field", "error"),
    [
        (
            {CONF_PRODUCTION_SENSORS: ["sensor.energy"], CONF_BASE_LOAD_W: 900},
            CONF_PRODUCTION_SENSORS,
            "invalid_power_unit",
        ),
        (
            {CONF_PRODUCTION_SENSORS: ["sensor.missing"], CONF_BASE_LOAD_W: 900},
            CONF_PRODUCTION_SENSORS,
            "entity_not_found",
        ),
        (
            {CONF_PRODUCTION_SENSORS: [], CONF_BASE_LOAD_W: 900},
            CONF_PRODUCTION_SENSORS,
            "production_required",
        ),
        (
            {
                CONF_PRODUCTION_SENSORS: ["sensor.pv1", "sensor.pv1"],
                CONF_BASE_LOAD_W: 900,
            },
            CONF_PRODUCTION_SENSORS,
            "production_duplicated",
        ),
        (
            {
                CONF_PRODUCTION_SENSORS: ["sensor.pv1"],
                CONF_GRID_SENSOR: "sensor.energy",
                CONF_BASE_LOAD_W: 900,
            },
            CONF_GRID_SENSOR,
            "invalid_power_unit",
        ),
        (
            {
                CONF_PRODUCTION_SENSORS: ["sensor.pv1"],
                CONF_GRID_SENSOR: "sensor.pv1",
                CONF_BASE_LOAD_W: 900,
            },
            CONF_GRID_SENSOR,
            "grid_is_production",
        ),
        (
            {
                CONF_PRODUCTION_SENSORS: ["sensor.pv1"],
                CONF_BATTERY_SENSOR: "sensor.pv2",
                CONF_BASE_LOAD_W: 900,
            },
            CONF_BATTERY_SENSOR,
            "invalid_battery_unit",
        ),
    ],
)
async def test_invalid_inputs_show_an_error(hass, user_input, field, error):
    result = await submit(hass, user_input)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {field: error}


async def test_unavailable_sensor_is_accepted_if_its_unit_is_known(
    hass: HomeAssistant,
):
    er.async_get(hass).async_get_or_create(
        "sensor", "test", "pv3", suggested_object_id="pv3", unit_of_measurement="W"
    )
    hass.states.async_set("sensor.pv3", "unavailable", {})
    result = await submit(
        hass, {CONF_PRODUCTION_SENSORS: ["sensor.pv3"], CONF_BASE_LOAD_W: 900}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_only_one_instance(hass: HomeAssistant):
    MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, data={}).add_to_hass(hass)
    result = await start(hass)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"


async def test_reconfigure_adds_an_inverter_and_changes_base_load(
    hass: HomeAssistant,
):
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={CONF_PRODUCTION_SENSORS: ["sensor.pv1"], CONF_BASE_LOAD_W: 900.0},
    )
    entry.add_to_hass(hass)
    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_PRODUCTION_SENSORS: ["sensor.pv1", "sensor.pv2"], CONF_BASE_LOAD_W: 1000},
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data == {
        CONF_PRODUCTION_SENSORS: ["sensor.pv1", "sensor.pv2"],
        CONF_BASE_LOAD_W: 1000.0,
        "energy_dashboard": True,
    }


async def test_reconfigure_rejects_invalid_inputs(hass: HomeAssistant):
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={CONF_PRODUCTION_SENSORS: ["sensor.pv1"], CONF_BASE_LOAD_W: 900.0},
    )
    entry.add_to_hass(hass)
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_PRODUCTION_SENSORS: ["sensor.energy"], CONF_BASE_LOAD_W: 900},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_PRODUCTION_SENSORS: "invalid_power_unit"}
