"""Relay of each appliance, plus test switches to inject faults."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import SimEntity
from .model import SimAppliance


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    entities: list[SwitchEntity] = []
    for sim in entry.runtime_data.values():
        entities.append(Relay(sim))
        entities.append(TestSwitch(sim, "manual_cut", "Termostato cortado"))
        entities.append(TestSwitch(sim, "meter_fail", "Fallo medidor"))
        if sim.appliance.probes:
            entities.append(TestSwitch(sim, "probe_fail", "Fallo sondas"))
    async_add_entities(entities)


class Relay(SimEntity, SwitchEntity):
    """Named after the device, like a Shelly relay."""

    _attr_name = None

    def __init__(self, sim: SimAppliance) -> None:
        super().__init__(sim, "relay")

    @property
    def is_on(self) -> bool:
        return self.sim.relay_on

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.sim.relay_on = True
        self.sim.changed()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.sim.relay_on = False
        self.sim.changed()


class TestSwitch(SimEntity, SwitchEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, sim: SimAppliance, attr: str, name: str) -> None:
        super().__init__(sim, attr)
        self._attr = attr
        self._attr_name = name

    @property
    def is_on(self) -> bool:
        return getattr(self.sim, self._attr)

    async def async_turn_on(self, **kwargs: Any) -> None:
        setattr(self.sim, self._attr, True)
        self.sim.changed()

    async def async_turn_off(self, **kwargs: Any) -> None:
        setattr(self.sim, self._attr, False)
        self.sim.changed()
