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
    CONF_BATTERY_SENSOR,
    CONF_GRID_EXPORT_SENSOR,
    CONF_GRID_SENSOR,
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
        "grid_from": "sensor.draw",
        "grid_to": "sensor.feed",
        "battery": "sensor.soc",
        "battery_power": "sensor.bat_net",
    }
    assert energy.sources_from_prefs([]) == {
        "production": [], "grid": None, "grid_from": None, "grid_to": None, "battery": None,
        "battery_power": None,
    }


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
    # Read before the platforms are set up: the battery entity exists.
    assert state(hass, "binary_sensor.gaussolar_low_battery") == "off"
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


def _sensors(hass: HomeAssistant) -> None:
    for entity_id in ("sensor.pv1", "sensor.pv2", "sensor.grid_net", "sensor.draw", "sensor.feed", "sensor.other"):
        hass.states.async_set(entity_id, "0", W)
    hass.states.async_set("sensor.soc", "50", {"unit_of_measurement": "%"})


def _suggested(result) -> dict:
    return {
        str(k): k.description["suggested_value"]
        for k in result["data_schema"].schema
        if k.description and "suggested_value" in k.description
    }


async def test_form_is_prefilled_from_the_dashboard(hass: HomeAssistant, dashboard):
    _sensors(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    suggested = _suggested(result)
    assert suggested[CONF_PRODUCTION_SENSORS] == ["sensor.pv1", "sensor.pv2"]
    # Drawn and sent power apart, as the dashboard has them.
    assert suggested[CONF_GRID_SENSOR] == "sensor.draw"
    assert suggested[CONF_GRID_EXPORT_SENSOR] == "sensor.feed"
    assert suggested[CONF_BATTERY_SENSOR] == "sensor.soc"
    # Kept as they are: GausSolar follows the dashboard.
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**suggested, CONF_BASE_LOAD_W: 600}
    )
    assert result["step_id"] == "contract"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {
        CONF_USE_ENERGY: True, CONF_BASE_LOAD_W: 600.0, "energy_dashboard": True
    }
    assert result["options"] == {}


async def test_a_changed_sensor_is_stored_as_chosen(hass: HomeAssistant, dashboard):
    _sensors(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {**_suggested(result), CONF_GRID_SENSOR: "sensor.other", CONF_BASE_LOAD_W: 600},
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"contracted_power_w": 4400}
    )
    assert result["data"] == {
        CONF_PRODUCTION_SENSORS: ["sensor.pv1", "sensor.pv2"],
        CONF_GRID_SENSOR: "sensor.other",
        CONF_GRID_EXPORT_SENSOR: "sensor.feed",
        CONF_BATTERY_SENSOR: "sensor.soc",
        CONF_BASE_LOAD_W: 600.0,
        "energy_dashboard": True,
    }
    assert result["options"] == {"contracted_power_w": 4400.0}



async def test_grid_power_is_drawn_minus_sent(hass: HomeAssistant, relays):
    hass.states.async_set("sensor.draw", "1200", W)
    hass.states.async_set("sensor.feed", "0.2", {"device_class": "power", "unit_of_measurement": "kW"})
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={
            CONF_PRODUCTION_SENSORS: ["sensor.pv"],
            CONF_BASE_LOAD_W: 600.0,
            CONF_GRID_SENSOR: "sensor.draw",
            CONF_GRID_EXPORT_SENSOR: "sensor.feed",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.grid_w() == 1000
    hass.states.async_set("sensor.feed", "unavailable")
    assert entry.runtime_data.grid_w() is None


async def test_reconfigure_proposes_the_dashboard_grid_meter(hass: HomeAssistant, dashboard):
    _sensors(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={CONF_PRODUCTION_SENSORS: ["sensor.pv1"], CONF_BASE_LOAD_W: 600.0},
    )
    entry.add_to_hass(hass)
    result = await entry.start_reconfigure_flow(hass)
    suggested = _suggested(result)
    assert suggested[CONF_PRODUCTION_SENSORS] == ["sensor.pv1"]
    assert suggested[CONF_GRID_SENSOR] == "sensor.draw"
    assert suggested[CONF_GRID_EXPORT_SENSOR] == "sensor.feed"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**suggested, CONF_GRID_EXPORT_SENSOR: "sensor.draw"}
    )
    assert result["errors"] == {CONF_GRID_EXPORT_SENSOR: "export_is_other_sensor"}
