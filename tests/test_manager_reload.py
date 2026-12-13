"""Adding or editing a consumer keeps the loads that GausSolar had ON."""

from datetime import timedelta

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import CoreState

from custom_components.gaussolar.const import CONF_NOMINAL_POWER_W

from .test_manager import W, advance, auto_enable_custom_integrations, relays, setup, state  # noqa: F401


async def running(hass, freezer):
    """Radiador 1 ON after 10 minutes of sun; enough for it only."""
    entry = await setup(hass)
    hass.states.async_set("sensor.pv", "3000", W)
    await advance(hass, freezer, 10.5)
    assert state(hass, "switch.rad1") == "on"
    return entry


async def test_reload_keeps_the_running_load_on(hass, freezer, relays):
    entry = await running(hass, freezer)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert state(hass, "switch.rad1") == "on"
    assert state(hass, "sensor.radiador_1_state") == "charging"
    assert state(hass, "sensor.gaussolar_committed_power") == "1600.0"
    # More sun: the second one still needs its own 10 minutes.
    hass.states.async_set("sensor.pv", "5000", W)
    await advance(hass, freezer, 9.5)
    assert state(hass, "switch.rad2") == "off"
    await advance(hass, freezer, 1)
    assert state(hass, "switch.rad2") == "on"


async def test_an_edited_consumer_starts_again(hass, freezer, relays):
    entry = await running(hass, freezer)
    rad1 = next(s for s in entry.subentries.values() if s.title == "Radiador 1")
    hass.config_entries.async_update_subentry(
        entry, rad1, data={**rad1.data, CONF_NOMINAL_POWER_W: 1800.0}
    )
    await hass.async_block_till_done()
    assert state(hass, "switch.rad1") == "off"
    assert state(hass, "sensor.radiador_1_state") == "waiting"


async def test_after_a_restart_everything_starts_again(hass, freezer, relays):
    entry = await running(hass, freezer)
    await hass.config_entries.async_unload(entry.entry_id)
    hass.set_state(CoreState.starting)  # Home Assistant starting up.
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hass.set_state(CoreState.running)
    assert state(hass, "switch.rad1") == "off"


async def test_a_late_start_is_not_a_reload(hass, freezer, relays):
    entry = await running(hass, freezer)
    await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(timedelta(minutes=3))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert state(hass, "switch.rad1") == "off"
