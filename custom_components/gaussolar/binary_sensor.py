"""Binary sensors: low-battery limit in force (only with a battery sensor),
and bad weather ahead (only with a weather entity)."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GausSolarConfigEntry
from .entity import GausSolarEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GausSolarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    manager = entry.runtime_data
    if manager.battery_sensor:
        async_add_entities([BatteryLowSensor(manager)])
    if manager.weather_entity:
        async_add_entities([BadWeatherSensor(manager)])


class BatteryLowSensor(GausSolarEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.BATTERY

    def __init__(self, manager) -> None:
        super().__init__(manager, "battery_low")

    @property
    def is_on(self) -> bool:
        return self.manager.engine.battery_low


class BadWeatherSensor(GausSolarEntity, BinarySensorEntity):
    """On: bad weather today and tomorrow, so the cycle reset keeps the
    loads the user forced."""

    def __init__(self, manager) -> None:
        super().__init__(manager, "bad_weather")

    @property
    def is_on(self) -> bool | None:
        return self.manager.bad_weather
