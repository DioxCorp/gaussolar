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


async def test_set_parent_changes_the_real_dashboard(recorder_mock, hass: HomeAssistant):
    from homeassistant.components.energy.data import async_get_manager
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "energy", {})
    manager = await async_get_manager(hass)
    await manager.async_update(
        {
            "device_consumption": [
                {"stat_consumption": "sensor.floor_kwh", "name": "Floor"},
                {"stat_consumption": "sensor.ac_line_kwh", "name": "AC line"},
                {"stat_consumption": "sensor.split_kwh", "name": "Split",
                 "stat_rate": "sensor.split_w", "included_in_stat": "sensor.floor_kwh"},
            ]
        }
    )

    def parent_of(stat):
        return next(
            d.get("included_in_stat")
            for d in manager.data["device_consumption"]
            if d["stat_consumption"] == stat
        )

    assert await energy.async_set_parent(hass, "sensor.split_w", None, "sensor.ac_line_kwh")
    assert parent_of("sensor.split_kwh") == "sensor.ac_line_kwh"
    assert await energy.async_set_parent(hass, "sensor.split_w", None, None)
    assert parent_of("sensor.split_kwh") is None
    # A loop is refused: the line cannot hang from what hangs from it.
    assert await energy.async_set_parent(hass, None, "sensor.split_kwh", "sensor.ac_line_kwh")
    assert not await energy.async_set_parent(hass, None, "sensor.ac_line_kwh", "sensor.split_kwh")
    assert not await energy.async_set_parent(hass, "sensor.unknown_w", None, "sensor.floor_kwh")
