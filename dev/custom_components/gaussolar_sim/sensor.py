"""Power meter and add-on probes of each appliance, like a Shelly."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfPower, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import SimEntity
from .model import SimAppliance


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    entities: list[SensorEntity] = []
    for sim in entry.runtime_data.values():
        entities.append(Power(sim))
        if sim.appliance.probes:
            # Both add-on probes are just "Temperatura"; which one is inside
            # the heater depends on wiring order.
            internal_second = sim.appliance.internal_is_second
            entities.append(Probe(sim, "temp_100", internal=not internal_second))
            entities.append(Probe(sim, "temp_101", internal=internal_second))
        entities.append(ChipTemperature(sim))
    async_add_entities(entities)


class Power(SimEntity, SensorEntity):
    _attr_name = "Potencia"
    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPower.WATT

    def __init__(self, sim: SimAppliance) -> None:
        super().__init__(sim, "power")

    @property
    def available(self) -> bool:
        return not self.sim.meter_fail

    @property
    def native_value(self) -> float:
        return self.sim.power_w


class Probe(SimEntity, SensorEntity):
    _attr_name = "Temperatura"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_suggested_display_precision = 1

    def __init__(self, sim: SimAppliance, suffix: str, internal: bool) -> None:
        super().__init__(sim, suffix)
        self._internal = internal

    @property
    def available(self) -> bool:
        return not self.sim.probe_fail

    @property
    def native_value(self) -> float:
        return round(
            self.sim.internal_c if self._internal else self.sim.room_probe_c, 1
        )


class ChipTemperature(SimEntity, SensorEntity):
    """The relay's own chip temperature: diagnostic, disabled by default."""

    _attr_name = "Temperatura del dispositivo"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False

    def __init__(self, sim: SimAppliance) -> None:
        super().__init__(sim, "chip_temp")

    @property
    def native_value(self) -> float:
        return 45.0
