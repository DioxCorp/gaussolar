"""Production, grid and battery taken from the Energy dashboard."""

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.gaussolar import energy
from custom_components.gaussolar.const import (
    CONF_BASE_LOAD_W,
    CONF_PRODUCTION_SENSORS,
    CONF_USE_ENERGY,
    DOMAIN,
)

from .test_manager import (  # noqa: F401
    W,
    advance,
    auto_enable_custom_integrations,
    consumer,
    midday,
    relays,
    state,
)

# Shaped like a real installation: two inverters, a grid meter with
# separate draw and feed sensors (HA's net power sensor), a battery.
PREFS = [
    {"type": "grid", "stat_energy_from": "sensor.absorbed", "name": "Meter",
     "power_config": {"stat_rate_from": "sensor.draw", "stat_rate_to": "sensor.feed"},
     "stat_rate": "sensor.grid_net"},
    {"type": "solar", "stat_energy_from": "sensor.pv1_kwh", "stat_rate": "sensor.pv1"},
    {"type": "solar", "stat_energy_from": "sensor.pv2_kwh", "stat_rate": "sensor.pv2"},
    {"type": "solar", "stat_energy_from": "sensor.pv3_kwh"},  # no power sensor
    {"type": "battery", "stat_energy_from": "sensor.dis", "stat_soc": "sensor.soc",
     "stat_rate": "sensor.bat_net"},
]


def test_sources_from_the_dashboard():
    assert energy.sources_from_prefs(PREFS) == {
        "production": ["sensor.pv1", "sensor.pv2"],
        "grid": "sensor.grid_net",
        "battery": "sensor.soc",
    }
    assert energy.sources_from_prefs([]) == {"production": [], "grid": None, "battery": None}


@pytest.fixture
def dashboard(monkeypatch):
    data = {"prefs": list(PREFS), "listener": None}

    async def sources(hass):
        return energy.sources_from_prefs(data["prefs"])

    async def on_change(hass, listener):
        data["listener"] = listener

    monkeypatch.setattr(energy, "async_sources", sources)
    monkeypatch.setattr(energy, "async_on_change", on_change)
    return data


async def setup(hass: HomeAssistant) -> MockConfigEntry:
    for entity_id, value in (("sensor.pv1", "1500"), ("sensor.pv2", "1500"), ("sensor.grid_net", "300")):
        hass.states.async_set(entity_id, value, W)
    hass.states.async_set("sensor.soc", "80", {"device_class": "battery", "unit_of_measurement": "%"})
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={CONF_USE_ENERGY: True, CONF_BASE_LOAD_W: 600.0},
        subentries_data=[consumer("rad1", "Radiador 1")],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_the_dashboard_sensors_are_read_directly(hass, freezer, relays, dashboard):
    midday(freezer)
    entry = await setup(hass)
    manager = entry.runtime_data
    assert manager.production_sensors == ["sensor.pv1", "sensor.pv2"]
    assert manager.grid_sensor == "sensor.grid_net"
    assert manager.battery_sensor == "sensor.soc"
    assert manager.grid_w() == 300
    await advance(hass, freezer, 6)
    assert manager.production_w == 3000
    assert state(hass, "switch.rad1") == "on"


async def test_a_change_in_the_dashboard_reloads(hass, relays, dashboard, monkeypatch):
    entry = await setup(hass)
    reloads = []
    monkeypatch.setattr(
        hass.config_entries, "async_schedule_reload", lambda entry_id: reloads.append(entry_id)
    )
    await dashboard["listener"]()
    assert reloads == []  # same sensors: nothing to do
    dashboard["prefs"].append({"type": "solar", "stat_rate": "sensor.pv4"})
    await dashboard["listener"]()
    assert reloads == [entry.entry_id]


async def test_form_uses_the_dashboard(hass: HomeAssistant, dashboard):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    suggested = {
        str(k): k.description["suggested_value"]
        for k in result["data_schema"].schema
        if k.description and "suggested_value" in k.description
    }
    assert suggested[CONF_USE_ENERGY] is True
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USE_ENERGY: True, CONF_BASE_LOAD_W: 600}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_USE_ENERGY: True, CONF_BASE_LOAD_W: 600.0}


async def test_form_needs_a_solar_power_sensor_in_the_dashboard(hass: HomeAssistant, dashboard):
    dashboard["prefs"] = [p for p in PREFS if p["type"] != "solar"]
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USE_ENERGY: True, CONF_BASE_LOAD_W: 600}
    )
    assert result["errors"] == {CONF_USE_ENERGY: "energy_no_solar_power"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USE_ENERGY: False, CONF_BASE_LOAD_W: 600}
    )
    assert result["errors"] == {CONF_PRODUCTION_SENSORS: "production_required"}

