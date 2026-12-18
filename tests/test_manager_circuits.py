"""Circuit limits taken from the Energy dashboard's hierarchy."""

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.gaussolar import energy
from custom_components.gaussolar.const import (
    CONF_BASE_LOAD_W,
    CONF_CIRCUITS,
    CONF_PRODUCTION_SENSORS,
    DOMAIN,
)
from custom_components.gaussolar.engine import Mode

from .test_manager import (  # noqa: F401
    W,
    advance,
    auto_enable_custom_integrations,
    consumer,
    midday,
    relays,
    state,
)

FLOOR = "sensor.floor_kwh"
DEVICES = [
    {"stat_consumption": FLOOR, "name": "Segunda planta", "stat_rate": "sensor.floor_w"},
    {"stat_consumption": "sensor.pc_kwh", "name": "PC", "included_in_stat": FLOOR},
    {"stat_consumption": "sensor.rad2_kwh", "name": "Radiador 2", "stat_rate": "sensor.rad2_power",
     "included_in_stat": FLOOR},
]


@pytest.fixture
def dashboard(monkeypatch):
    async def devices(hass):
        return [dict(d) for d in DEVICES]

    monkeypatch.setattr(energy, "async_devices", devices)


async def setup(hass: HomeAssistant, limit: float = 10.0) -> MockConfigEntry:
    hass.states.async_set("sensor.floor_w", "1000", W)  # 4.3 A at 230 V
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={
            CONF_PRODUCTION_SENSORS: ["sensor.pv"],
            CONF_BASE_LOAD_W: 600.0,
            CONF_CIRCUITS: {FLOOR: limit},
        },
        subentries_data=[consumer("rad1", "Radiador 1"), consumer("rad2", "Radiador 2")],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_consumers_under_the_circuit_come_from_the_dashboard(hass, relays, dashboard):
    entry = await setup(hass)
    manager = entry.runtime_data
    rad2 = manager.consumers[1].id
    (config,) = manager.engine.circuits.values()
    assert config.load_ids == {rad2}
    assert config.limit_a == 10
    assert manager.circuit_info[FLOOR]["name"] == "Segunda planta"


async def test_a_consumer_that_does_not_fit_in_its_circuit_waits(hass, freezer, relays, dashboard):
    midday(freezer)
    entry = await setup(hass)
    manager = entry.runtime_data
    rad1, rad2 = (c.id for c in manager.consumers)
    manager.set_mode(rad1, Mode.OFF)
    hass.states.async_set("sensor.pv", "5000", W)
    # 4.3 A + 1.25 x 1600 W / 230 V = 13 A > 10 A.
    await advance(hass, freezer, 6)
    assert state(hass, "switch.rad2") == "off"
    hass.states.async_set("sensor.floor_w", "200", W)  # 0.9 + 8.7 A
    await advance(hass, freezer, 6)
    assert state(hass, "switch.rad2") == "on"


async def test_above_the_limit_its_consumer_is_cut(hass, freezer, relays, dashboard):
    midday(freezer)
    entry = await setup(hass)
    manager = entry.runtime_data
    rad1, rad2 = (c.id for c in manager.consumers)
    manager.set_mode(rad1, Mode.FORCED)
    manager.set_mode(rad2, Mode.FORCED)
    await advance(hass, freezer, 0.5)
    hass.states.async_set("sensor.floor_w", "2600", W)  # 11.3 A
    await advance(hass, freezer, 0.5)
    assert state(hass, "switch.rad2") == "off"
    assert state(hass, "switch.rad1") == "on"
    assert manager.mode_of(rad2) is Mode.AUTO


async def test_form_asks_a_limit_for_each_circuit(hass: HomeAssistant, dashboard):
    hass.config.components.add("energy")
    hass.states.async_set("sensor.pv1", "1000", {"device_class": "power", "unit_of_measurement": "W"})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PRODUCTION_SENSORS: ["sensor.pv1"], CONF_BASE_LOAD_W: 600}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "circuits"
    assert "Segunda planta**: PC, Radiador 2" in result["description_placeholders"]["circuits"]
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"Segunda planta": 25}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_CIRCUITS] == {FLOOR: 25.0}


async def test_current_and_voltage_sensors_of_the_meter_are_found(hass: HomeAssistant):
    from homeassistant.helpers import device_registry as dr, entity_registry as er

    meter = MockConfigEntry(domain="shelly")
    meter.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=meter.entry_id, identifiers={("shelly", "floor")}
    )
    registry = er.async_get(hass)

    def add(key, device_class, unit):
        return registry.async_get_or_create(
            "sensor", "shelly", f"floor-em1:0-{key}", device_id=device.id,
            original_device_class=device_class, unit_of_measurement=unit,
            suggested_object_id=f"floor_{key}",
        ).entity_id

    stat = add("energy", "energy", "kWh")
    current = add("current", "current", "A")
    voltage = add("voltage", "voltage", "V")
    add("power", "power", "W")
    assert energy.circuit_sensors(hass, stat, None) == (current, voltage)
