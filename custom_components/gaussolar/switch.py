"""The global Automatic switch: on = Automatic, off = Stopped (emergency stop)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GausSolarConfigEntry
from .entity import GausSolarEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GausSolarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([AutomaticSwitch(entry.runtime_data)])


class AutomaticSwitch(GausSolarEntity, SwitchEntity):
    """Off switches every relay off and GausSolar stops touching them."""

    def __init__(self, manager) -> None:
        super().__init__(manager, "automatic")

    @property
    def is_on(self) -> bool:
        return self.manager.automatic

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.manager.async_set_automatic(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.manager.async_set_automatic(False)
