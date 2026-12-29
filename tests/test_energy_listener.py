"""The Energy dashboard's change callback reaches the current listener."""

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant

from custom_components.gaussolar import energy

from .test_manager_energy_sources import PREFS


async def test_the_real_dashboard_calls_back_on_changes(recorder_mock, hass: HomeAssistant):
    from homeassistant.components.energy.data import async_get_manager
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "energy", {})
    calls = []

    async def first():
        calls.append("first")

    async def second():
        calls.append("second")

    await energy.async_on_change(hass, first)
    await energy.async_on_change(hass, second)  # a reload replaces it
    manager = await async_get_manager(hass)
    await manager.async_update({"energy_sources": PREFS})
    assert calls == ["second"]
    assert (await energy.async_sources(hass))["production"] == ["sensor.pv1", "sensor.pv2"]
    await energy.async_on_change(hass, None)
    await manager.async_update({"energy_sources": PREFS[:1]})
    assert calls == ["second"]
