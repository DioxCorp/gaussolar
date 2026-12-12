"""Config flow for GausSolar: global inputs (single instance).

Asks for the production sensor(s), an optional battery state-of-charge
sensor and the fixed base load. Loads ("consumidores") come in a later step.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import selector

from .const import (
    BATTERY_UNIT,
    CONF_BASE_LOAD_W,
    CONF_BATTERY_SENSOR,
    CONF_PRODUCTION_SENSORS,
    DOMAIN,
    MAX_BASE_LOAD_W,
    POWER_UNITS,
)


SCHEMA = vol.Schema(
    {
        vol.Required(CONF_PRODUCTION_SENSORS): selector.EntitySelector(
            selector.EntitySelectorConfig(
                domain="sensor",
                device_class=SensorDeviceClass.POWER,
                multiple=True,
            )
        ),
        vol.Optional(CONF_BATTERY_SENSOR): selector.EntitySelector(
            selector.EntitySelectorConfig(
                domain="sensor", device_class=SensorDeviceClass.BATTERY
            )
        ),
        vol.Required(CONF_BASE_LOAD_W): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0,
                max=MAX_BASE_LOAD_W,
                step=10,
                unit_of_measurement="W",
                mode=selector.NumberSelectorMode.BOX,
            )
        ),
    }
)


def _unit_of(hass: HomeAssistant, entity_id: str) -> str | None:
    """Unit of a sensor, from the registry or, failing that, its state.

    The registry keeps the unit even while the sensor is unavailable.
    """
    entry = er.async_get(hass).async_get(entity_id)
    if entry is not None and entry.unit_of_measurement:
        return entry.unit_of_measurement
    state = hass.states.get(entity_id)
    if state is None:
        return None
    return state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)


def _validate(hass: HomeAssistant, user_input: dict[str, Any]) -> dict[str, str]:
    """Check every selected entity exists and has a usable unit."""
    errors: dict[str, str] = {}
    sensors = user_input.get(CONF_PRODUCTION_SENSORS) or []
    if not sensors:
        errors[CONF_PRODUCTION_SENSORS] = "production_required"
    elif len(set(sensors)) != len(sensors):
        errors[CONF_PRODUCTION_SENSORS] = "production_duplicated"
    else:
        for entity_id in sensors:
            unit = _unit_of(hass, entity_id)
            if unit is None:
                errors[CONF_PRODUCTION_SENSORS] = "entity_not_found"
                break
            if unit not in POWER_UNITS:
                errors[CONF_PRODUCTION_SENSORS] = "invalid_power_unit"
                break

    battery = user_input.get(CONF_BATTERY_SENSOR)
    if battery:
        unit = _unit_of(hass, battery)
        if unit is None:
            errors[CONF_BATTERY_SENSOR] = "entity_not_found"
        elif unit != BATTERY_UNIT:
            errors[CONF_BATTERY_SENSOR] = "invalid_battery_unit"
    return errors


def _clean(user_input: dict[str, Any]) -> dict[str, Any]:
    data = {
        CONF_PRODUCTION_SENSORS: list(user_input[CONF_PRODUCTION_SENSORS]),
        CONF_BASE_LOAD_W: float(user_input[CONF_BASE_LOAD_W]),
    }
    if user_input.get(CONF_BATTERY_SENSOR):
        data[CONF_BATTERY_SENSOR] = user_input[CONF_BATTERY_SENSOR]
    return data


class GausSolarConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up GausSolar, or change its global inputs (reconfigure)."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate(self.hass, user_input)
            if not errors:
                return self.async_create_entry(
                    title="GausSolar", data=_clean(user_input)
                )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                SCHEMA, user_input or {}
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate(self.hass, user_input)
            if not errors:
                return self.async_update_reload_and_abort(
                    entry, data=_clean(user_input)
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                SCHEMA, user_input or dict(entry.data)
            ),
            errors=errors,
        )
