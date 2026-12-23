"""Circuits: subentries with a meter and a current limit; consumers say
which circuit they hang from."""

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.gaussolar import energy
from custom_components.gaussolar.const import (
    CONF_BASE_LOAD_W,
    CONF_CIRCUIT,
    CONF_CIRCUIT_SENSOR,
    CONF_LIMIT_A,
    CONF_NAME,
    CONF_PRODUCTION_SENSORS,
    DOMAIN,
    SUBENTRY_CIRCUIT,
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

FLOOR = "circuit_floor"
AMPS = {"device_class": "current", "unit_of_measurement": "A"}


def circuit(sensor: str = "sensor.floor_w", limit: float = 10.0) -> dict:
    return {
        **ConfigSubentryData(
            data={CONF_CIRCUIT_SENSOR: sensor, CONF_LIMIT_A: limit},
            subentry_type=SUBENTRY_CIRCUIT,
            title="Segunda planta",
            unique_id=None,
        ),
        "subentry_id": FLOOR,
    }


def on_floor(key: str, title: str) -> ConfigSubentryData:
    sub = consumer(key, title)
    return {**sub, "data": {**sub["data"], CONF_CIRCUIT: FLOOR}}


async def setup(hass: HomeAssistant, limit: float = 10.0, sensor: str = "sensor.floor_w") -> MockConfigEntry:
    hass.states.async_set("sensor.floor_w", "1000", W)  # 4.3 A at 230 V
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={CONF_PRODUCTION_SENSORS: ["sensor.pv"], CONF_BASE_LOAD_W: 600.0},
        subentries_data=[
            circuit(sensor, limit),
            consumer("rad1", "Radiador 1"),
            on_floor("rad2", "Radiador 2"),
        ],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_consumers_on_the_circuit_are_the_ones_that_chose_it(hass, relays):
    entry = await setup(hass)
    manager = entry.runtime_data
    rad2 = manager.consumers[1].id
    (config,) = manager.engine.circuits.values()
    assert config.load_ids == {rad2}
    assert config.limit_a == 10
    assert manager.circuit_info[FLOOR]["name"] == "Segunda planta"


async def test_a_consumer_that_does_not_fit_in_its_circuit_waits(hass, freezer, relays):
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


async def test_above_the_limit_its_consumer_is_cut(hass, freezer, relays):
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
    assert manager.mode_of(rad2) is Mode.FORCED


async def test_a_current_sensor_is_read_in_amperes(hass, relays):
    hass.states.async_set("sensor.floor_a", "7.5", AMPS)
    entry = await setup(hass, sensor="sensor.floor_a")
    manager = entry.runtime_data
    assert manager.circuit_readings()[FLOOR].current_a == 7.5
    sensor = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_circuit_{FLOOR}")
    assert hass.states.get(sensor).state == "7.5"
    assert hass.states.get(sensor).attributes["limit_a"] == 10


async def test_add_a_circuit(hass, relays):
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={CONF_PRODUCTION_SENSORS: ["sensor.pv"], CONF_BASE_LOAD_W: 600.0},
    )
    entry.add_to_hass(hass)
    hass.states.async_set("sensor.floor_a", "3", AMPS)
    hass.states.async_set("sensor.pv", "0", W)
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_CIRCUIT), context={"source": "user"}
    )
    assert result["step_id"] == "user"
    hass.states.async_set("sensor.battery", "50", {"unit_of_measurement": "%"})
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_NAME: "Garaje", CONF_CIRCUIT_SENSOR: "sensor.battery", CONF_LIMIT_A: 16}
    )
    assert result["errors"] == {CONF_CIRCUIT_SENSOR: "invalid_circuit_unit"}
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_NAME: "Garaje", CONF_CIRCUIT_SENSOR: "sensor.floor_a", CONF_LIMIT_A: 16}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    (sub,) = entry.subentries.values()
    assert sub.title == "Garaje · 16 A"
    assert dict(sub.data) == {CONF_NAME: "Garaje", CONF_CIRCUIT_SENSOR: "sensor.floor_a", CONF_LIMIT_A: 16.0}


async def test_the_voltage_of_the_same_meter_is_found(hass: HomeAssistant):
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

    current = add("current", "current", "A")
    voltage = add("voltage", "voltage", "V")
    power = add("power", "power", "W")
    assert energy.meter_sensors(hass, current) == (current, None, voltage)
    assert energy.meter_sensors(hass, power) == (None, power, voltage)
