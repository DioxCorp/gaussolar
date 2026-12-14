"""A Forced water heater that is full: relay OFF, Automatic, DISCHARGED."""

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from .test_manager import W, advance, auto_enable_custom_integrations, midday, relays, state  # noqa: F401
from .test_manager_modes import setup


async def force_termo(hass) -> None:
    await hass.services.async_call(
        "select", "select_option", {"entity_id": "select.termo_mode", "option": "forced"}, blocking=True
    )
    await hass.async_block_till_done()


async def test_a_forced_water_heater_switches_off_when_full(hass, freezer, relays):
    midday(freezer)
    await setup(hass)
    await force_termo(hass)
    assert state(hass, "switch.rad2") == "on"
    await advance(hass, freezer, 30)  # heating: drawing 1600 W
    assert state(hass, "switch.rad2") == "on"
    assert state(hass, "sensor.termo_state") == "forced"
    hass.states.async_set("sensor.rad2_power", "0", W)  # its thermostat cuts: full
    await advance(hass, freezer, 1.5)
    assert state(hass, "switch.rad2") == "off"
    assert state(hass, "select.termo_mode") == "auto"
    assert state(hass, "sensor.termo_state") == "discharged"
    # No surplus rule switches it on again today, even with sun.
    hass.states.async_set("sensor.pv", "8000", W)
    await advance(hass, freezer, 15)
    assert state(hass, "switch.rad2") == "off"
    # Forced again by hand: on at once.
    await force_termo(hass)
    assert state(hass, "switch.rad2") == "on"
