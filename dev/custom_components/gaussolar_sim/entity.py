"""Base entity: one device per simulated appliance."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .model import SimAppliance


class SimEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, sim: SimAppliance, suffix: str) -> None:
        self.sim = sim
        self._attr_unique_id = f"{sim.appliance.key}_{suffix}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, sim.appliance.key)},
            name=sim.appliance.name,
            manufacturer="GausSolar Sim",
            model="Simulated appliance (test only)",
        )

    async def async_added_to_hass(self) -> None:
        self.sim.listen(self.async_write_ha_state)
