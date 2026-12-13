"""Changing a consumer's type removes the entities of its old type."""

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.helpers import entity_registry as er

from custom_components.gaussolar.const import CONF_KIND

from .test_manager import auto_enable_custom_integrations, relays  # noqa: F401
from .test_manager_modes import setup


async def change_kind(hass, entry, title: str, kind: str) -> None:
    subentry = next(s for s in entry.subentries.values() if s.title == title)
    hass.config_entries.async_update_subentry(entry, subentry, data={**subentry.data, CONF_KIND: kind})
    await hass.async_block_till_done()


async def test_storage_heater_to_resistive_load_drops_the_thermostat(hass, relays):
    entry = await setup(hass)
    registry = er.async_get(hass)
    assert registry.async_get("climate.salon") is not None
    await change_kind(hass, entry, "Salon", "resistive_load")
    assert registry.async_get("climate.salon") is None
    assert hass.states.get("climate.salon") is None
    assert hass.states.get("select.salon_mode") is not None


async def test_resistive_load_to_storage_heater_drops_the_mode_selector(hass, relays):
    entry = await setup(hass)
    registry = er.async_get(hass)
    assert registry.async_get("select.termo_mode") is not None
    await change_kind(hass, entry, "Termo", "storage_heater")
    assert registry.async_get("select.termo_mode") is None
    assert hass.states.get("climate.termo") is not None
