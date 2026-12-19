"""Changing Charge/Templar in the panel switches nothing by itself."""

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from .test_manager import W, advance, auto_enable_custom_integrations, midday, relays, state  # noqa: F401
from .test_manager_modes import climate, setup
from .test_manager_templar import internal, set_purpose_directly


async def test_a_forced_heater_stays_on_through_every_purpose_change(hass, freezer, relays):
    midday(freezer)
    await setup(hass)  # internal probe at 41 °C
    await climate(hass, "set_hvac_mode", hvac_mode="heat")
    assert state(hass, "switch.rad1") == "on"
    relays.clear()
    for temper_range in ("60-90", "90-120", None, "60-90", "30-60"):
        await set_purpose_directly(hass, "Salon", temper_range)
        await advance(hass, freezer, 0.5)
        assert relays == [], temper_range  # no OFF then ON
        assert state(hass, "switch.rad1") == "on"
        assert state(hass, "climate.salon") == "heat"
        assert state(hass, "sensor.salon_state") == "forced"


async def test_a_forced_heater_above_its_new_range_rests(hass, freezer, relays):
    """The Forced + Templar rule still applies: already at the top, it rests."""
    midday(freezer)
    await setup(hass)
    internal(hass, 70)
    await climate(hass, "set_hvac_mode", hvac_mode="heat")
    await set_purpose_directly(hass, "Salon", "30-60")
    assert state(hass, "switch.rad1") == "off"
    assert state(hass, "climate.salon") == "heat"  # still Forced
    assert state(hass, "sensor.salon_state") == "discharged"


async def test_a_waiting_heater_keeps_its_wait(hass, freezer, relays):
    midday(freezer)
    await setup(hass)
    hass.states.async_set("sensor.pv", "3000", W)
    await advance(hass, freezer, 6)
    await set_purpose_directly(hass, "Salon", "60-90")
    assert state(hass, "switch.rad1") == "off"  # not switched on by the change
    await advance(hass, freezer, 3.5)
    assert state(hass, "switch.rad1") == "off"
    await advance(hass, freezer, 1)  # 10 minutes since the sun came, as before
    assert state(hass, "switch.rad1") == "on"


async def test_a_late_report_of_an_own_order_is_not_outside_switching(hass, freezer, relays):
    """GausSolar sends OFF then ON; the relay reports OFF a moment later."""
    midday(freezer)
    await setup(hass)
    await climate(hass, "set_hvac_mode", hvac_mode="heat")
    await climate(hass, "set_hvac_mode", hvac_mode="off")  # GausSolar orders OFF...
    await climate(hass, "set_hvac_mode", hvac_mode="heat")  # ...and ON right after
    assert state(hass, "switch.rad1") == "on"
    hass.states.async_set("switch.rad1", "off")  # the late OFF report
    await hass.async_block_till_done()
    assert state(hass, "climate.salon") == "heat"  # still Forced, not Automatic
    await advance(hass, freezer, 1.5)
    assert state(hass, "switch.rad1") == "on"  # put back on


async def test_a_restart_does_not_stop_a_forced_templar_mid_heating(hass, freezer, relays):
    """Seen on 2026-12-14: heating at 79 °C in 60-90, HA restarted, it rested."""
    from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
    from homeassistant.core import CoreState

    midday(freezer)
    entry = await setup(hass)
    await set_purpose_directly(hass, "Salon", "60-90")
    await climate(hass, "set_hvac_mode", hvac_mode="heat")
    internal(hass, 79)
    await advance(hass, freezer, 2)
    assert state(hass, "switch.rad1") == "on"
    await hass.config_entries.async_unload(entry.entry_id)
    hass.set_state(CoreState.starting)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    await advance(hass, freezer, 0.5)
    assert state(hass, "climate.salon") == "heat"
    assert state(hass, "switch.rad1") == "on"  # goes on heating up to 90
