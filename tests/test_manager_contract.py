"""Contracted power: nothing starts that would not fit; over it, cut fast."""

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.gaussolar.const import (
    CONF_BASE_LOAD_W,
    CONF_GRID_SENSOR,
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


async def setup(hass: HomeAssistant, contract: float = 5000.0) -> MockConfigEntry:
    hass.states.async_set("sensor.grid", "0", W)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={
            CONF_PRODUCTION_SENSORS: ["sensor.pv"],
            CONF_BASE_LOAD_W: 600.0,
            CONF_GRID_SENSOR: "sensor.grid",
        },
        options={"contracted_power_w": contract},
        subentries_data=[consumer("rad1", "Radiador 1"), consumer("rad2", "Radiador 2")],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_no_start_while_it_would_not_fit(hass, freezer, relays):
    midday(freezer)
    await setup(hass)
    hass.states.async_set("sensor.pv", "3000", W)
    hass.states.async_set("sensor.grid", "3500", W)  # 3500 + 1.25 x 1600 > 5000 - 300
    await advance(hass, freezer, 6)
    assert state(hass, "switch.rad1") == "off"
    hass.states.async_set("sensor.grid", "2000", W)
    await advance(hass, freezer, 6)
    assert state(hass, "switch.rad1") == "on"


async def test_over_the_limit_a_forced_load_is_cut(hass, freezer, relays):
    midday(freezer)
    entry = await setup(hass)
    manager = entry.runtime_data
    rad1 = manager.consumers[0].id
    manager.set_mode(rad1, Mode.FORCED)
    await advance(hass, freezer, 0.5)
    assert state(hass, "switch.rad1") == "on"
    hass.states.async_set("sensor.grid", "5600", W)
    await hass.async_block_till_done()
    assert state(hass, "switch.rad1") == "on"
    await advance(hass, freezer, 0.5)
    assert state(hass, "switch.rad1") == "off"
    assert manager.mode_of(rad1) is Mode.FORCED
    # The grid has room again: back on after 2 minutes, still Forced.
    hass.states.async_set("sensor.grid", "1000", W)
    await advance(hass, freezer, 1.5)
    assert state(hass, "switch.rad1") == "off"
    # The panel shows its countdown, like a start.
    from custom_components.gaussolar.panel import snapshot

    starting = snapshot(hass, manager)["starting"]
    assert starting["id"] == rad1
    assert 0 < starting["in_s"] <= 60
    await advance(hass, freezer, 1)
    assert state(hass, "switch.rad1") == "on"
    assert manager.mode_of(rad1) is Mode.FORCED


async def test_without_a_grid_meter_the_limit_is_ignored(hass, freezer, relays):
    midday(freezer)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={CONF_PRODUCTION_SENSORS: ["sensor.pv"], CONF_BASE_LOAD_W: 600.0},
        options={"contracted_power_w": 1000.0},
        subentries_data=[consumer("rad1", "Radiador 1")],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hass.states.async_set("sensor.pv", "3000", W)
    await advance(hass, freezer, 6)
    assert state(hass, "switch.rad1") == "on"
