"""GausSolar: solar surplus load manager."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .manager import GausSolarManager

PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR]

type GausSolarConfigEntry = ConfigEntry[GausSolarManager]


async def async_setup_entry(hass: HomeAssistant, entry: GausSolarConfigEntry) -> bool:
    """Start the manager. Any change to the entry or its consumers reloads it."""
    manager = GausSolarManager(hass, entry)
    entry.runtime_data = manager
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await manager.async_start()
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: GausSolarConfigEntry) -> None:
    hass.config_entries.async_schedule_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: GausSolarConfigEntry) -> bool:
    """Stop the manager (saves which consumers are DISCHARGED)."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_stop()
    return unloaded
