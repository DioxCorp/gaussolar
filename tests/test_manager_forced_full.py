"""A Forced water heater that is full stays Forced with its relay ON."""

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from .test_manager import W, advance, auto_enable_custom_integrations, midday, relays, state  # noqa: F401
from .test_manager_modes import setup


async def force_termo(hass) -> None:
    await hass.services.async_call(
        "select", "select_option", {"entity_id": "select.termo_mode", "option": "forced"}, blocking=True
    )
    await hass.async_block_till_done()


async def test_a_forced_water_heater_that_is_full_stays_on_and_forced(hass, freezer, relays):
    midday(freezer)
    await setup(hass)
    await force_termo(hass)
    assert state(hass, "switch.rad2") == "on"
    await advance(hass, freezer, 30)  # heating: drawing 1600 W
    assert state(hass, "sensor.termo_state") == "forced"
    hass.states.async_set("sensor.rad2_power", "0", W)  # its thermostat cuts: full
    await advance(hass, freezer, 1.5)
    assert state(hass, "switch.rad2") == "on"
    assert state(hass, "select.termo_mode") == "forced"
    await advance(hass, freezer, 15)
    assert state(hass, "switch.rad2") == "on"
    # It draws again: still Forced and on.
    hass.states.async_set("sensor.rad2_power", "1600", W)
    await advance(hass, freezer, 2)
    assert state(hass, "switch.rad2") == "on"
    assert state(hass, "select.termo_mode") == "forced"
