"""Base entities: one device for GausSolar, one per consumer."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .manager import Consumer, GausSolarManager


def remove_stale(hass: HomeAssistant, platform: str, consumer: Consumer, key: str) -> None:
    """Delete an entity this consumer no longer has (e.g. its type changed).

    Without this, a storage heater changed to a resistive load keeps its old
    thermostat in the registry as unavailable.
    """
    registry = er.async_get(hass)
    if old := registry.async_get_entity_id(platform, DOMAIN, f"{consumer.id}_{key}"):
        registry.async_remove(old)


class GausSolarEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, manager: GausSolarManager, key: str) -> None:
        self.manager = manager
        entry_id = manager.entry.entry_id
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="GausSolar",
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.manager.add_listener(self.async_write_ha_state))


class ConsumerEntity(GausSolarEntity):
    def __init__(self, manager: GausSolarManager, consumer: Consumer, key: str) -> None:
        super().__init__(manager, key)
        self.consumer = consumer
        self._attr_unique_id = f"{consumer.id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, consumer.id)},
            name=consumer.name,
            entry_type=DeviceEntryType.SERVICE,
        )
