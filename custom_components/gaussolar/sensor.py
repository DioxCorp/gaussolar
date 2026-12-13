"""Sensors: state of each consumer, total production and committed power."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfEnergy, UnitOfPower
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from . import GausSolarConfigEntry
from .const import DOMAIN
from .energy import ENERGY_KEY, needs_estimate
from .engine import LoadState
from .entity import ConsumerEntity, GausSolarEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GausSolarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    manager = entry.runtime_data
    async_add_entities([ProductionSensor(manager), CommittedPowerSensor(manager)])
    registry = er.async_get(hass)
    for consumer in manager.consumers:
        entities: list[SensorEntity] = [ConsumerStateSensor(manager, consumer, "state")]
        if needs_estimate(hass, manager, consumer):
            entities.append(ConsumerEnergySensor(manager, consumer, ENERGY_KEY))
        elif old := registry.async_get_entity_id(
            "sensor", DOMAIN, f"{consumer.id}_{ENERGY_KEY}"
        ):
            registry.async_remove(old)  # It has its own meter now.
        async_add_entities(entities, config_subentry_id=consumer.id)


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


# The estimate is brought up to date this often while the relay is on, so
# the energy dashboard spreads it over the right hours.
ENERGY_UPDATE = timedelta(minutes=5)


class ConsumerEnergySensor(ConsumerEntity, RestoreSensor):
    """Estimated energy of a consumer without a meter of its own.

    Nominal power times the time its relay is on. Only for the energy
    dashboard; a real meter, when there is one, is used instead.
    """

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_suggested_display_precision = 2

    _total_kwh: float = 0.0
    _since: datetime | None = None
    _on: bool = False

    async def async_added_to_hass(self) -> None:
        last = await self.async_get_last_sensor_data()
        if last is not None and isinstance(last.native_value, (int, float)):
            self._total_kwh = float(last.native_value)
        self._since = dt_util.utcnow()
        self._on = self.manager.relay_on(self.consumer.id)
        self.async_on_remove(self.manager.add_listener(self._changed))
        self.async_on_remove(
            async_track_time_interval(self.hass, self._tick, ENERGY_UPDATE)
        )

    def _accumulate(self) -> None:
        now = dt_util.utcnow()
        if self._on and self._since is not None:
            hours = (now - self._since).total_seconds() / 3600
            self._total_kwh += self.consumer.nominal_power_w * hours / 1000
        self._since = now

    @callback
    def _changed(self) -> None:
        on = self.manager.relay_on(self.consumer.id)
        if on == self._on:
            return
        self._accumulate()
        self._on = on
        self.async_write_ha_state()

    @callback
    def _tick(self, _now: datetime) -> None:
        if self._on:
            self._accumulate()
            self.async_write_ha_state()

    async def async_will_remove_from_hass(self) -> None:
        self._accumulate()

    @property
    def native_value(self) -> float:
        return round(self._total_kwh, 4)
