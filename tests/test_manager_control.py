"""Price-based control source entities: cheap grid, peak stop, reset time."""

from datetime import timedelta

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.gaussolar.const import (
    CONF_BASE_LOAD_W,
    CONF_CHEAP_GRID_ENTITY,
    CONF_GRID_SENSOR,
    CONF_PRODUCTION_SENSORS,
    CONF_RESET_ENTITY,
    CONF_STOP_LOADS_ENTITY,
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

CHEAP = "binary_sensor.cheap_grid_loads"
STOP = "binary_sensor.stop_loads"
RESET = "sensor.next_cycle_reset"


async def setup(hass: HomeAssistant) -> MockConfigEntry:
    hass.states.async_set("sensor.grid", "500", W)
    hass.states.async_set(CHEAP, "off")
    hass.states.async_set(STOP, "off")
    hass.states.async_set(RESET, "unknown", {"device_class": "timestamp"})
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={
            CONF_PRODUCTION_SENSORS: ["sensor.pv"],
            CONF_BASE_LOAD_W: 600.0,
            CONF_GRID_SENSOR: "sensor.grid",
            CONF_CHEAP_GRID_ENTITY: CHEAP,
            CONF_STOP_LOADS_ENTITY: STOP,
            CONF_RESET_ENTITY: RESET,
        },
        options={"contracted_power_w": 6000.0},
        subentries_data=[consumer("rad1", "Radiador 1"), consumer("rad2", "Radiador 2")],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def night(freezer) -> None:
    at = dt_util.now().replace(hour=2, minute=0, second=0, microsecond=0)
    freezer.move_to(dt_util.as_utc(at))


async def test_cheap_grid_runs_loads_at_night(hass, freezer, relays):
    night(freezer)
    await setup(hass)
    await advance(hass, freezer, 3)
    assert state(hass, "switch.rad1") == "off"
    hass.states.async_set(CHEAP, "on")
    await advance(hass, freezer, 1.2)
    assert state(hass, "switch.rad1") == "on"
    await advance(hass, freezer, 1.2)
    assert state(hass, "switch.rad2") == "on"
    hass.states.async_set(CHEAP, "unavailable")  # = off
    await hass.async_block_till_done()
    assert state(hass, "switch.rad1") == "off"
    assert state(hass, "switch.rad2") == "off"


async def test_peak_pauses_forced_loads(hass, freezer, relays):
    midday(freezer)
    entry = await setup(hass)
    manager = entry.runtime_data
    rad1 = manager.consumers[0].id
    manager.set_mode(rad1, Mode.FORCED)
    await advance(hass, freezer, 0.5)
    assert state(hass, "switch.rad1") == "on"
    hass.states.async_set(STOP, "on")
    await advance(hass, freezer, 0.5)
    assert state(hass, "switch.rad1") == "off"
    assert manager.mode_of(rad1) is Mode.FORCED
    await advance(hass, freezer, 3)
    assert state(hass, "switch.rad1") == "off"
    hass.states.async_set(STOP, "off")
    await advance(hass, freezer, 0.5)
    assert state(hass, "switch.rad1") == "on"


async def test_reset_time_from_the_source(hass, freezer, relays):
    midday(freezer)
    entry = await setup(hass)
    manager = entry.runtime_data
    rad1 = manager.consumers[0].id
    manager.set_mode(rad1, Mode.FORCED)
    soon = dt_util.now() + timedelta(minutes=20)
    hass.states.async_set(RESET, soon.isoformat(), {"device_class": "timestamp"})
    await advance(hass, freezer, 10)
    assert manager.mode_of(rad1) is Mode.FORCED
    await advance(hass, freezer, 11)
    assert manager.mode_of(rad1) is Mode.AUTO


async def test_setup_takes_the_control_source_entities(hass: HomeAssistant):
    registry = er.async_get(hass)
    for domain, key in (
        ("binary_sensor", "cheap_grid_loads"),
        ("binary_sensor", "stop_loads"),
        ("sensor", "next_cycle_reset"),
    ):
        registry.async_get_or_create(
            domain, "some_price_source", key, translation_key=key, suggested_object_id=key
        )
    hass.states.async_set("sensor.pv1", "0", {"unit_of_measurement": "W"})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"production_sensors": ["sensor.pv1"], "base_load_w": 600}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_CHEAP_GRID_ENTITY] == CHEAP
    assert result["data"][CONF_STOP_LOADS_ENTITY] == STOP
    assert result["data"][CONF_RESET_ENTITY] == RESET
