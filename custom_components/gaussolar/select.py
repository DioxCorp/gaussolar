"""Mode selector (Automatic, Forced, Off) of each resistive load, and the
installation's season (Heat or Cool).

Storage heaters choose their mode on their thermostat instead.
"""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GausSolarConfigEntry
from .const import SEASONS
from .engine import Mode
from .entity import ConsumerEntity, GausSolarEntity, remove_stale

MODE_KEY = "mode"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GausSolarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    manager = entry.runtime_data
    async_add_entities([SeasonSelect(manager)])
    for consumer in manager.consumers:
        if not consumer.is_storage_heater:
            async_add_entities(
                [ConsumerModeSelect(manager, consumer, MODE_KEY)],
                config_subentry_id=consumer.id,
            )
        else:
            remove_stale(hass, "select", consumer, MODE_KEY)


class ConsumerModeSelect(ConsumerEntity, SelectEntity):
    _attr_options = [mode.value for mode in Mode]

    @property
    def current_option(self) -> str:
        return self.manager.mode_of(self.consumer.id).value

    async def async_select_option(self, option: str) -> None:
        self.manager.set_mode(self.consumer.id, Mode(option))


class SeasonSelect(GausSolarEntity, SelectEntity):
    """Heat or Cool for the whole installation (see manager.set_season)."""

    _attr_options = list(SEASONS)

    def __init__(self, manager) -> None:
        super().__init__(manager, "season")

    @property
    def current_option(self) -> str:
        return self.manager.season

    async def async_select_option(self, option: str) -> None:
        self.manager.set_season(option)
