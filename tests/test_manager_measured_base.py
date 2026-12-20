"""The measured base load, read from the Energy dashboard's sensors."""

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.gaussolar import energy
from custom_components.gaussolar.const import CONF_BASE_LOAD_W, CONF_USE_ENERGY, DOMAIN

from .test_manager import (  # noqa: F401
    W,
    advance,
    auto_enable_custom_integrations,
    consumer,
    midday,
    relays,
    state,
)

PREFS = [
    {"type": "grid", "stat_energy_from": "sensor.absorbed", "stat_rate": "sensor.grid_net"},
    {"type": "solar", "stat_energy_from": "sensor.pv_kwh", "stat_rate": "sensor.pv"},
    {"type": "battery", "stat_energy_from": "sensor.dis", "stat_soc": "sensor.soc",
     "stat_rate": "sensor.bat_net"},
]
SOC = {"device_class": "battery", "unit_of_measurement": "%"}


@pytest.fixture
def dashboard(monkeypatch):
    data = {"prefs": list(PREFS)}

    async def sources(hass):
        return energy.sources_from_prefs(data["prefs"])

    async def on_change(hass, listener):
        return None

    monkeypatch.setattr(energy, "async_sources", sources)
    monkeypatch.setattr(energy, "async_on_change", on_change)
    return data


async def setup(hass: HomeAssistant, soc: str) -> MockConfigEntry:
    # 3000 W produced; 2500 sent to the grid; 200 into the battery: the
    # house uses 300 W. The fixed base load (1500 W) leaves no room for a
    # 1600 W radiator (1500 + 2000 > 3000); the measured one does.
    hass.states.async_set("sensor.pv", "3000", W)
    hass.states.async_set("sensor.grid_net", "-2500", W)
    hass.states.async_set("sensor.bat_net", "-200", W)
    hass.states.async_set("sensor.soc", soc, SOC)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={CONF_USE_ENERGY: True, CONF_BASE_LOAD_W: 1500.0},
        subentries_data=[consumer("rad1", "Radiador 1")],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_high_battery_measures_the_base_load(hass, freezer, relays, dashboard):
    midday(freezer)
    entry = await setup(hass, "95")
    manager = entry.runtime_data
    assert manager.battery_power_sensor == "sensor.bat_net"
    await advance(hass, freezer, 4.5)
    assert not manager.engine.base_measured  # not 5 minutes measured yet
    await advance(hass, freezer, 1)
    assert manager.engine.base_measured
    assert manager.engine.base_load_w == pytest.approx(300)
    await advance(hass, freezer, 5)
    assert state(hass, "switch.rad1") == "on"


async def test_below_the_threshold_the_fixed_base_load_counts(hass, freezer, relays, dashboard):
    midday(freezer)
    entry = await setup(hass, "80")
    await advance(hass, freezer, 12)
    assert not entry.runtime_data.engine.base_measured
    assert state(hass, "switch.rad1") == "off"


async def test_without_battery_power_the_fixed_base_load_counts(hass, freezer, relays, dashboard):
    midday(freezer)
    dashboard["prefs"][2] = {"type": "battery", "stat_soc": "sensor.soc"}
    entry = await setup(hass, "95")
    await advance(hass, freezer, 12)
    assert entry.runtime_data.battery_power_sensor is None
    assert state(hass, "switch.rad1") == "off"


async def test_a_load_on_without_reading_stops_the_measurement(hass, freezer, relays, dashboard):
    midday(freezer)
    entry = await setup(hass, "95")
    manager = entry.runtime_data
    await advance(hass, freezer, 5.5)
    assert manager.engine.base_measured
    hass.states.async_set("switch.rad1", "on")
    hass.states.async_set("sensor.rad1_power", "unavailable")
    await advance(hass, freezer, 0.5)
    assert not manager.engine.base_measured
