"""Sensors: state of each consumer, total production and committed power."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GausSolarConfigEntry
from .engine import LoadState
from .entity import ConsumerEntity, GausSolarEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GausSolarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    manager = entry.runtime_data
    async_add_entities([ProductionSensor(manager), CommittedPowerSensor(manager)])
    for consumer in manager.consumers:
        async_add_entities(
            [ConsumerStateSensor(manager, consumer, "state")],
            config_subentry_id=consumer.id,
        )


class ProductionSensor(GausSolarEntity, SensorEntity):
    """Sum of the production sensors, in W (unavailable if any is)."""

    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_suggested_display_precision = 0

    def __init__(self, manager) -> None:
        super().__init__(manager, "production")

    @property
    def available(self) -> bool:
        return self.manager.production_w is not None

    @property
    def native_value(self) -> float | None:
        return self.manager.production_w


class CommittedPowerSensor(GausSolarEntity, SensorEntity):
    """Nominal power reserved by the consumers that are ON."""

    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_suggested_display_precision = 0

    def __init__(self, manager) -> None:
        super().__init__(manager, "committed_power")

    @property
    def native_value(self) -> float:
        return self.manager.engine.committed_power_w


class ConsumerStateSensor(ConsumerEntity, SensorEntity):
    """Charging, Tempering, Waiting, Discharged or No reading."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [state.value for state in LoadState]

    @property
    def native_value(self) -> str:
        return self.manager.state_of(self.consumer.id).value
