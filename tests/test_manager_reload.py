"""Adding or editing a consumer, or a short restart of Home Assistant,
keeps the loads that GausSolar had ON and the start count."""

from datetime import timedelta

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, EVENT_HOMEASSISTANT_STOP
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


async def restart(hass, freezer, entry, down_minutes: float = 1) -> None:
    """Home Assistant stops (GausSolar saves), is down a while, starts again."""
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(timedelta(minutes=down_minutes))
    hass.set_state(CoreState.starting)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    await advance(hass, freezer, 0.5)  # lets Home Assistant's own start-up timers run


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


async def test_a_short_restart_keeps_the_running_load_on(hass, freezer, relays):
    entry = await running(hass, freezer)
    await restart(hass, freezer, entry)
    assert state(hass, "switch.rad1") == "on"
    assert state(hass, "sensor.radiador_1_state") == "charging"
    assert state(hass, "sensor.gaussolar_committed_power") == "1600.0"


async def test_after_a_long_restart_everything_starts_again(hass, freezer, relays):
    entry = await running(hass, freezer)
    await restart(hass, freezer, entry, down_minutes=20)
    assert state(hass, "switch.rad1") == "off"
    assert state(hass, "sensor.radiador_1_state") == "waiting"


async def test_nothing_is_switched_until_home_assistant_has_started(hass, freezer, relays):
    entry = await running(hass, freezer)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(entry.entry_id)
    hass.set_state(CoreState.starting)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await advance(hass, freezer, 2)
    assert state(hass, "switch.rad1") == "on"  # left alone while starting
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert state(hass, "switch.rad1") == "on"
    assert state(hass, "sensor.radiador_1_state") == "charging"
    await advance(hass, freezer, 0.5)


async def test_a_short_restart_keeps_the_start_count(hass, freezer, relays):
    entry = await setup(hass)
    hass.states.async_set("sensor.pv", "3000", W)
    await advance(hass, freezer, 4)  # 4 of its 10 minutes done
    await restart(hass, freezer, entry)
    # 6 minutes to go: the time Home Assistant was down does not count.
    await advance(hass, freezer, 5)
    assert state(hass, "switch.rad1") == "off"
    await advance(hass, freezer, 1)
    assert state(hass, "switch.rad1") == "on"


async def test_home_assistant_stopping_saves_the_state(hass, freezer, relays, hass_storage):
    entry = await setup(hass)
    hass.states.async_set("sensor.pv", "3000", W)
    await advance(hass, freezer, 3)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()
    saved = hass_storage[f"gaussolar.{entry.entry_id}"]["data"]
    assert saved["starting"]["id"] == entry.runtime_data.consumers[0].id
    assert 170 <= saved["starting"]["elapsed_s"] <= 190


async def test_a_late_reload_starts_again(hass, freezer, relays):
    entry = await running(hass, freezer)
    await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(timedelta(minutes=20))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert state(hass, "switch.rad1") == "off"
