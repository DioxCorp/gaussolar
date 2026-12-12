"""Config flow for GausSolar.

The config entry (single instance) holds the global inputs: production
sensor(s), an optional battery state-of-charge sensor and the fixed base
load. Each load ("consumidor") is a config subentry of type "consumer".
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentry,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import selector

from .const import (
    BATTERY_UNIT,
    CONF_AREA,
    CONF_BASE_LOAD_W,
    CONF_BATTERY_SENSOR,
    CONF_CUTOFF_PCT,
    CONF_INTERNAL_TEMP_SENSOR,
    CONF_KIND,
    CONF_MAX_ROOM_TEMP_C,
    CONF_NAME,
    CONF_NOMINAL_POWER_W,
    CONF_POWER_SENSOR,
    CONF_PRODUCTION_SENSORS,
    CONF_PURPOSE,
    CONF_ROOM_TEMP_SENSOR,
    CONF_SWITCH,
    CONF_TEMPER_TARGET_C,
    DEFAULT_CUTOFF_PCT,
    DEFAULT_MAX_ROOM_TEMP_C,
    DOMAIN,
    KINDS,
    MAX_BASE_LOAD_W,
    MAX_NOMINAL_POWER_W,
    POWER_UNITS,
    PURPOSE_CHARGE,
    PURPOSE_TEMPER,
    PURPOSES,
    SUBENTRY_CONSUMER,
    TEMPER_TARGETS_C,
    TEMPERATURE_UNIT,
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

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_CONSUMER: ConsumerSubentryFlow}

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


# --- Consumers (config subentries) -----------------------------------------

CONSUMER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_NAME): selector.TextSelector(),
        vol.Optional(CONF_AREA): selector.AreaSelector(),
        vol.Required(CONF_KIND): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=list(KINDS),
                translation_key=CONF_KIND,
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        ),
        vol.Required(CONF_SWITCH): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="switch")
        ),
        vol.Optional(CONF_POWER_SENSOR): selector.EntitySelector(
            selector.EntitySelectorConfig(
                domain="sensor", device_class=SensorDeviceClass.POWER
            )
        ),
        vol.Required(CONF_NOMINAL_POWER_W): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=1,
                max=MAX_NOMINAL_POWER_W,
                step=1,
                unit_of_measurement="W",
                mode=selector.NumberSelectorMode.BOX,
            )
        ),
        vol.Required(CONF_PURPOSE, default=PURPOSE_CHARGE): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=list(PURPOSES),
                translation_key=CONF_PURPOSE,
                mode=selector.SelectSelectorMode.LIST,
            )
        ),
        vol.Required(CONF_CUTOFF_PCT, default=DEFAULT_CUTOFF_PCT): (
            selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=1,
                    max=100,
                    step=1,
                    unit_of_measurement="%",
                    mode=selector.NumberSelectorMode.BOX,
                )
            )
        ),
    }
)

TEMPERATURE_SENSOR = selector.EntitySelector(
    selector.EntitySelectorConfig(
        domain="sensor", device_class=SensorDeviceClass.TEMPERATURE
    )
)

CHARGE_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_ROOM_TEMP_SENSOR): TEMPERATURE_SENSOR,
        vol.Required(
            CONF_MAX_ROOM_TEMP_C, default=DEFAULT_MAX_ROOM_TEMP_C
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=5,
                max=40,
                step=0.5,
                unit_of_measurement=TEMPERATURE_UNIT,
                mode=selector.NumberSelectorMode.BOX,
            )
        ),
    }
)

TEMPER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_INTERNAL_TEMP_SENSOR): TEMPERATURE_SENSOR,
        vol.Required(CONF_TEMPER_TARGET_C): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[
                    selector.SelectOptionDict(value=str(t), label=f"{t} °C")
                    for t in TEMPER_TARGETS_C
                ],
                mode=selector.SelectSelectorMode.LIST,
            )
        ),
    }
)


def _entity_exists(hass: HomeAssistant, entity_id: str) -> bool:
    return (
        er.async_get(hass).async_get(entity_id) is not None
        or hass.states.get(entity_id) is not None
    )


def _check_unit(
    hass: HomeAssistant, entity_id: str, allowed: tuple[str, ...], error: str
) -> str | None:
    unit = _unit_of(hass, entity_id)
    if unit is None:
        return "entity_not_found"
    if unit not in allowed:
        return error
    return None


class ConsumerSubentryFlow(ConfigSubentryFlow):
    """Add or edit one consumer (radiator, storage heater or water heater).

    Step 1 (user / reconfigure) asks what every consumer has; step 2 asks
    what only its purpose needs: Charge (room temperature veto) or Temper
    (internal probe and target).
    """

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._previous: dict[str, Any] = {}

    def _other_consumers(self) -> list[ConfigSubentry]:
        own = (
            self._reconfigure_subentry_id
            if self.source == SOURCE_RECONFIGURE
            else None
        )
        return [
            sub
            for sub in self._get_entry().subentries.values()
            if sub.subentry_type == SUBENTRY_CONSUMER and sub.subentry_id != own
        ]

    def _validate_common(self, user_input: dict[str, Any]) -> dict[str, str]:
        errors: dict[str, str] = {}
        others = self._other_consumers()

        name = user_input.get(CONF_NAME, "").strip()
        if not name:
            errors[CONF_NAME] = "name_required"
        elif any(sub.title.casefold() == name.casefold() for sub in others):
            errors[CONF_NAME] = "name_in_use"

        switch = user_input[CONF_SWITCH]
        if not _entity_exists(self.hass, switch):
            errors[CONF_SWITCH] = "entity_not_found"
        elif any(sub.data.get(CONF_SWITCH) == switch for sub in others):
            errors[CONF_SWITCH] = "switch_in_use"

        meter = user_input.get(CONF_POWER_SENSOR)
        if meter:
            error = _check_unit(self.hass, meter, POWER_UNITS, "invalid_power_unit")
            if error:
                errors[CONF_POWER_SENSOR] = error
            elif any(sub.data.get(CONF_POWER_SENSOR) == meter for sub in others):
                errors[CONF_POWER_SENSOR] = "power_sensor_in_use"
        return errors

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        return await self._step_common("user", user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        if not self._previous:
            subentry = self._get_reconfigure_subentry()
            self._previous = {**subentry.data, CONF_NAME: subentry.title}
        return await self._step_common("reconfigure", user_input)

    async def _step_common(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = self._validate_common(user_input)
            if not errors:
                self._data = {
                    CONF_NAME: user_input[CONF_NAME].strip(),
                    CONF_KIND: user_input[CONF_KIND],
                    CONF_SWITCH: user_input[CONF_SWITCH],
                    CONF_NOMINAL_POWER_W: float(user_input[CONF_NOMINAL_POWER_W]),
                    CONF_PURPOSE: user_input[CONF_PURPOSE],
                    CONF_CUTOFF_PCT: float(user_input[CONF_CUTOFF_PCT]),
                }
                for key in (CONF_AREA, CONF_POWER_SENSOR):
                    if user_input.get(key):
                        self._data[key] = user_input[key]
                if self._data[CONF_PURPOSE] == PURPOSE_TEMPER:
                    return await self.async_step_temper()
                return await self.async_step_charge()
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                CONSUMER_SCHEMA, user_input or self._previous
            ),
            errors=errors,
        )

    async def async_step_charge(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            sensor = user_input.get(CONF_ROOM_TEMP_SENSOR)
            if sensor:
                error = _check_unit(
                    self.hass, sensor, (TEMPERATURE_UNIT,), "invalid_temperature_unit"
                )
                if error:
                    errors[CONF_ROOM_TEMP_SENSOR] = error
            if not errors:
                self._data[CONF_MAX_ROOM_TEMP_C] = float(
                    user_input[CONF_MAX_ROOM_TEMP_C]
                )
                if sensor:
                    self._data[CONF_ROOM_TEMP_SENSOR] = sensor
                return self._finish()
        return self.async_show_form(
            step_id="charge",
            data_schema=self.add_suggested_values_to_schema(
                CHARGE_SCHEMA, user_input or self._previous
            ),
            errors=errors,
            description_placeholders={"name": self._data[CONF_NAME]},
        )

    async def async_step_temper(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            probe = user_input[CONF_INTERNAL_TEMP_SENSOR]
            error = _check_unit(
                self.hass, probe, (TEMPERATURE_UNIT,), "invalid_temperature_unit"
            )
            if error:
                errors[CONF_INTERNAL_TEMP_SENSOR] = error
            else:
                self._data[CONF_INTERNAL_TEMP_SENSOR] = probe
                self._data[CONF_TEMPER_TARGET_C] = int(user_input[CONF_TEMPER_TARGET_C])
                return self._finish()
        suggested = user_input or {
            key: str(value) if key == CONF_TEMPER_TARGET_C else value
            for key, value in self._previous.items()
        }
        return self.async_show_form(
            step_id="temper",
            data_schema=self.add_suggested_values_to_schema(TEMPER_SCHEMA, suggested),
            errors=errors,
            description_placeholders={"name": self._data[CONF_NAME]},
        )

    def _finish(self) -> SubentryFlowResult:
        title = self._data.pop(CONF_NAME)
        if self.source == SOURCE_RECONFIGURE:
            return self.async_update_reload_and_abort(
                self._get_entry(),
                self._get_reconfigure_subentry(),
                title=title,
                data=self._data,
            )
        return self.async_create_entry(title=title, data=self._data)
