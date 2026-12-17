"""Thermostat of each storage heater, in its room.

Shows the room temperature against the room setpoint (23 °C by default) and
offers the manual modes: Auto (GausSolar decides), Heat (Forced) and Off.
The circle follows the relay: heating while it is ON, idle while not.
The setpoint is only stored and shown: by decision it is not a limit, the
heaters' own thermostats are.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GausSolarConfigEntry
from .engine import Mode
from .entity import ConsumerEntity, remove_stale
from .manager import Consumer, GausSolarManager

THERMOSTAT_KEY = "thermostat"
MIN_TARGET_C = 5
MAX_TARGET_C = 35

_HVAC_OF_MODE = {Mode.AUTO: HVACMode.AUTO, Mode.FORCED: HVACMode.HEAT, Mode.OFF: HVACMode.OFF}
_MODE_OF_HVAC = {hvac: mode for mode, hvac in _HVAC_OF_MODE.items()}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GausSolarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    manager = entry.runtime_data
    for consumer in manager.consumers:
        if consumer.is_storage_heater:
            async_add_entities(
                [ConsumerThermostat(manager, consumer)],
                config_subentry_id=consumer.id,
            )
        else:
            remove_stale(hass, "climate", consumer, THERMOSTAT_KEY)


class ConsumerThermostat(ConsumerEntity, ClimateEntity):
    """Room temperature, setpoint and manual mode of one storage heater."""

    _attr_name = None  # The device name: the thermostat *is* the consumer.
    _attr_hvac_modes = [HVACMode.AUTO, HVACMode.HEAT, HVACMode.OFF]
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_target_temperature_step = 0.5
    _attr_min_temp = MIN_TARGET_C
    _attr_max_temp = MAX_TARGET_C

    def __init__(self, manager: GausSolarManager, consumer: Consumer) -> None:
        super().__init__(manager, consumer, THERMOSTAT_KEY)

    @property
    def hvac_mode(self) -> HVACMode:
        return _HVAC_OF_MODE[self.manager.mode_of(self.consumer.id)]

    @property
    def hvac_action(self) -> HVACAction:
        if self.manager.mode_of(self.consumer.id) is Mode.OFF:
            return HVACAction.OFF
        if self.manager.relay_on(self.consumer.id):
            return HVACAction.HEATING
        return HVACAction.IDLE

    @property
    def native_current_temperature(self) -> float | None:
        return self.manager.temperature(self.consumer.room_probe)

    @property
    def native_target_temperature(self) -> float:
        return self.manager.target_of(self.consumer)

    # Home Assistant before 2026.12 (only the test package still ships one)
    # has no native_* names yet.
    if not hasattr(ClimateEntity, "native_current_temperature"):
        _attr_temperature_unit = UnitOfTemperature.CELSIUS
        current_temperature = native_current_temperature
        target_temperature = native_target_temperature

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "internal_temperature": self.manager.temperature(
                self.consumer.internal_probe
            ),
            "gaussolar_state": self.manager.state_of(self.consumer.id).value,
            # "charge", or the Templar range of the internal probe ("60-90").
            "gaussolar_purpose": self._purpose_text(),
        }

    def _purpose_text(self) -> str:
        range_id = self.manager.temper_range_of(self.consumer)
        return "charge" if range_id is None else self.manager.temper_range_label(range_id)

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        self.manager.set_mode(self.consumer.id, _MODE_OF_HVAC[hvac_mode])

    async def async_turn_on(self) -> None:
        self.manager.set_mode(self.consumer.id, Mode.AUTO)

    async def async_turn_off(self) -> None:
        self.manager.set_mode(self.consumer.id, Mode.OFF)

    async def async_set_temperature(self, **kwargs: Any) -> None:
        if (target := kwargs.get(ATTR_TEMPERATURE)) is not None:
            self.manager.set_target(self.consumer.id, float(target))
