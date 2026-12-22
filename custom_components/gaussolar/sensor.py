"""Sensors: state of each consumer, total production, committed power and
the current of each circuit."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfElectricCurrent, UnitOfEnergy, UnitOfPower
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from . import GausSolarConfigEntry
from .energy import ENERGY_KEY, needs_estimate
from .engine import LoadState
from .entity import ConsumerEntity, GausSolarEntity, remove_stale


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GausSolarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    manager = entry.runtime_data
    async_add_entities([ProductionSensor(manager), CommittedPowerSensor(manager)])
    async_add_entities(
        [CircuitCurrentSensor(manager, circuit) for circuit in manager.circuits]
    )
    for consumer in manager.consumers:
        entities: list[SensorEntity] = [ConsumerStateSensor(manager, consumer, "state")]
        if needs_estimate(hass, manager, consumer):
            entities.append(ConsumerEnergySensor(manager, consumer, ENERGY_KEY))
        else:
            remove_stale(hass, "sensor", consumer, ENERGY_KEY)  # It has its own meter now.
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


class CircuitCurrentSensor(GausSolarEntity, SensorEntity):
    """Current of a circuit now (its meter's), with its limit: shown on
    GausSolar's device."""

    _attr_device_class = SensorDeviceClass.CURRENT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfElectricCurrent.AMPERE
    _attr_suggested_display_precision = 1
    _attr_translation_key = None

    def __init__(self, manager, circuit) -> None:
        super().__init__(manager, f"circuit_{circuit.id}")
        self.circuit = circuit
        self._attr_translation_key = None
        self._attr_name = circuit.name

    @property
    def native_value(self) -> float | None:
        reading = self.manager.circuit_readings().get(self.circuit.id)
        return None if reading is None or reading.current_a is None else round(reading.current_a, 2)

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        return {
            "limit_a": self.circuit.limit_a,
            "over_limit": self.manager.engine.circuit_over(self.circuit.id),
        }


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

    Nominal power (an air conditioner: half its maximum) times the time its
    relay is on. Only for the energy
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

    def _running_kwh(self, now: datetime) -> float:
        """Energy since the last accumulation (relay on)."""
        if not self._on or self._since is None:
            return 0.0
        hours = (now - self._since).total_seconds() / 3600
        return self.consumer.expected_power_w * hours / 1000

    def _accumulate(self) -> None:
        now = dt_util.utcnow()
        self._total_kwh += self._running_kwh(now)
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

    @property
    def native_value(self) -> float:
        # Includes the stretch running now: Home Assistant saves this value
        # for the restart before the entity is told it is going away.
        return round(self._total_kwh + self._running_kwh(dt_util.utcnow()), 4)
