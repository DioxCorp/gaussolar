"""GausSolar: solar surplus load manager."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .energy import async_remove_all, async_sync, async_watch_counters
from .manager import GausSolarManager
from .panel import async_register_panel, async_register_websocket, async_remove_panel

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.CLIMATE,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]

type GausSolarConfigEntry = ConfigEntry[GausSolarManager]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Websocket commands of the GausSolar panel (once per Home Assistant)."""
    async_register_websocket(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: GausSolarConfigEntry) -> bool:
    """Start the manager. Any change to the entry or its consumers reloads it."""
    manager = GausSolarManager(hass, entry)
    entry.runtime_data = manager
    await manager.async_read_sources()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _place_in_rooms(hass, manager)
    await manager.async_start()
    await async_register_panel(hass)
    await async_sync(hass, manager)
    entry.async_on_unload(async_watch_counters(hass, manager))
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


def _place_in_rooms(hass: HomeAssistant, manager: GausSolarManager) -> None:
    """Put each consumer's device in the room chosen when it was added.

    Only while the device has no room yet: a room changed by hand is kept.
    """
    registry = dr.async_get(hass)
    for consumer in manager.consumers:
        if not consumer.area_id:
            continue
        device = registry.async_get_device_by_identifier(
            (DOMAIN, consumer.id), manager.entry.entry_id
        )
        if device is not None and device.area_id is None:
            registry.async_update_device(device.id, area_id=consumer.area_id)


async def _async_reload(hass: HomeAssistant, entry: GausSolarConfigEntry) -> None:
    hass.config_entries.async_schedule_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: GausSolarConfigEntry) -> bool:
    """Stop the manager (saves which consumers are DISCHARGED).

    The panel stays through a reload (it then shows the new state); it goes
    when GausSolar is disabled or deleted.
    """
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_stop()
        if entry.disabled_by is not None:
            async_remove_panel(hass)
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: GausSolarConfigEntry) -> None:
    """GausSolar deleted: take its consumers out of the energy dashboard."""
    async_remove_panel(hass)
    await async_remove_all(hass, entry.entry_id)
