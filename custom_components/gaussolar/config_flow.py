"""Config flow for GausSolar.

The config entry (single instance) holds the global inputs: production
sensor(s), grid meter, battery state-of-charge sensor, weather and the
fixed base load, prefilled with what the Energy dashboard uses; then the
contracted power. Each load ("consumidor") is a config subentry of type
"consumer"; each circuit (a meter on a line feeding several consumers) one
of type "circuit".
"""

from __future__ import annotations

import asyncio
import math
import re
from typing import Any

import voluptuous as vol
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentry,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import selector

from .const import (
    AC_MULTISPLIT,
    AC_SINGLE,
    AC_SYSTEMS,
    CONF_AC_SYSTEM,
    BATTERY_UNIT,
    CONF_AREA,
    CONF_BASE_LOAD_W,
    CONF_BATTERY_SENSOR,
    CONF_WEATHER_ENTITY,
    CONF_GRID_EXPORT_SENSOR,
    CONF_GRID_SENSOR,
    CONF_USE_ENERGY,
    CONF_CHEAP_GRID_ENTITY,
    CONF_STOP_LOADS_ENTITY,
    CONF_RESET_ENTITY,
    CONTROL_SOURCE_KEYS,
    CONF_CIRCUIT,
    CONF_CIRCUIT_SENSOR,
    CONF_LIMIT_A,
    CURRENT_UNITS,
    MAX_CIRCUIT_A,
    SUBENTRY_CIRCUIT,
    CONF_CUTOFF_PCT,
    CONF_ENERGY_PARENT,
    CONF_MEASURE,
    CONF_DEVICE,
    CONF_INTERNAL_TEMP_SENSOR,
    CONF_KIND,
    CONF_MAX_ROOM_TEMP_C,
    CONF_NAME,
    CONF_NOMINAL_POWER_W,
    CONF_POWER_SENSOR,
    CONF_PRODUCTION_SENSORS,
    CONF_ROOM_TEMP_SENSOR,
    CONF_SWITCH,
    DEFAULT_CUTOFF_PCT,
    DEFAULT_MAX_ROOM_TEMP_C,
    DOMAIN,
    KIND_AIR_CONDITIONER,
    KIND_STORAGE_HEATER,
    KINDS,
    MAX_BASE_LOAD_W,
    MAX_NOMINAL_POWER_W,
    MIN_NOMINAL_POWER_W,
    POWER_UNITS,
    PROBE_HOTTER_BY_C,
    PROBE_NONE,
    PROBE_REFRESH,
    SUBENTRY_CONSUMER,
    TEMPERATURE_UNIT,
)
from . import energy
from .energy import find_counter
from .power_test import NO_CONSUMPTION_W, async_measure
from .settings import Settings


def _power_sensor(**extra: Any) -> selector.EntitySelector:
    return selector.EntitySelector(
        selector.EntitySelectorConfig(
            domain="sensor", device_class=SensorDeviceClass.POWER, **extra
        )
    )


# Setup: the sensors (prefilled with the Energy dashboard's), the weather
# and the base load.
SOURCES: dict[Any, Any] = {
    vol.Optional(CONF_PRODUCTION_SENSORS): _power_sensor(multiple=True),
    vol.Optional(CONF_GRID_SENSOR): _power_sensor(),
    vol.Optional(CONF_GRID_EXPORT_SENSOR): _power_sensor(),
    vol.Optional(CONF_BATTERY_SENSOR): selector.EntitySelector(
        selector.EntitySelectorConfig(domain="sensor", device_class=SensorDeviceClass.BATTERY)
    ),
    vol.Optional(CONF_WEATHER_ENTITY): selector.EntitySelector(
        selector.EntitySelectorConfig(domain="weather")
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
SETUP_SCHEMA = vol.Schema(SOURCES)
# Reconfigure: the same, and the price-based control source (set up on its
# own when an integration publishing it is installed).
SCHEMA = vol.Schema(
    {
        **SOURCES,
        vol.Optional(CONF_CHEAP_GRID_ENTITY): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="binary_sensor")
        ),
        vol.Optional(CONF_STOP_LOADS_ENTITY): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="binary_sensor")
        ),
        vol.Optional(CONF_RESET_ENTITY): selector.EntitySelector(
            selector.EntitySelectorConfig(
                domain="sensor", device_class=SensorDeviceClass.TIMESTAMP
            )
        ),
    }
)
CONF_CONTRACTED_POWER_W = "contracted_power_w"
CONTRACT_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_CONTRACTED_POWER_W): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0,
                max=100_000,
                step=100,
                unit_of_measurement="W",
                mode=selector.NumberSelectorMode.BOX,
            )
        )
    }
)

CONTROL_SOURCE = (CONF_CHEAP_GRID_ENTITY, CONF_STOP_LOADS_ENTITY, CONF_RESET_ENTITY)


def _control_source_suggestions(hass: HomeAssistant) -> dict[str, str]:
    """Entities of a price-based control source integration, found in the
    registry by their translation_key, to prefill the form."""
    found: dict[str, str] = {}
    for entry in er.async_get(hass).entities.values():
        key = CONTROL_SOURCE_KEYS.get(entry.translation_key or "")
        if key and key not in found and entry.platform != DOMAIN and not entry.disabled:
            found[key] = entry.entity_id
    return found


def _unit_of(hass: HomeAssistant, entity_id: str) -> str | None:
    """Unit of a sensor, from the registry or, failing that, its state.

    The registry keeps the unit even while the sensor is unavailable.
    """
    return energy.unit_of(hass, entity_id)


async def _energy_sources(hass: HomeAssistant) -> dict[str, Any]:
    try:
        return await energy.async_sources(hass)
    except Exception:  # noqa: BLE001 - not an API meant for integrations
        return energy.sources_from_prefs([])


def _from_energy(sources: dict[str, Any]) -> dict[str, Any]:
    """The dashboard's sensors as form values."""
    values: dict[str, Any] = {}
    if sources["production"]:
        values[CONF_PRODUCTION_SENSORS] = list(sources["production"])
    if sources.get("grid_from") and sources.get("grid_to"):
        # Drawn and sent power apart, as the dashboard has them.
        values[CONF_GRID_SENSOR] = sources["grid_from"]
        values[CONF_GRID_EXPORT_SENSOR] = sources["grid_to"]
    elif sources["grid"]:
        values[CONF_GRID_SENSOR] = sources["grid"]
    if sources["battery"]:
        values[CONF_BATTERY_SENSOR] = sources["battery"]
    return values


def _same_as_energy(user_input: dict[str, Any], sources: dict[str, Any]) -> bool:
    """The user kept the dashboard's sensors: GausSolar follows the
    dashboard from then on (read again when it changes)."""
    grid = (user_input.get(CONF_GRID_SENSOR) or None, user_input.get(CONF_GRID_EXPORT_SENSOR) or None)
    same_grid = grid == (sources["grid"], None) or (
        sources.get("grid_from") is not None
        and grid == (sources.get("grid_from"), sources.get("grid_to"))
    )
    return bool(sources["production"]) and (
        set(user_input.get(CONF_PRODUCTION_SENSORS) or []) == set(sources["production"])
        and same_grid
        and (user_input.get(CONF_BATTERY_SENSOR) or None) == sources["battery"]
    )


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

    grid = user_input.get(CONF_GRID_SENSOR)
    if grid:
        unit = _unit_of(hass, grid)
        if unit is None:
            errors[CONF_GRID_SENSOR] = "entity_not_found"
        elif unit not in POWER_UNITS:
            errors[CONF_GRID_SENSOR] = "invalid_power_unit"
        elif grid in sensors:
            errors[CONF_GRID_SENSOR] = "grid_is_production"

    export = user_input.get(CONF_GRID_EXPORT_SENSOR)
    if export:
        unit = _unit_of(hass, export)
        if not grid:
            errors[CONF_GRID_EXPORT_SENSOR] = "export_needs_grid"
        elif unit is None:
            errors[CONF_GRID_EXPORT_SENSOR] = "entity_not_found"
        elif unit not in POWER_UNITS:
            errors[CONF_GRID_EXPORT_SENSOR] = "invalid_power_unit"
        elif export in sensors or export == grid:
            errors[CONF_GRID_EXPORT_SENSOR] = "export_is_other_sensor"

    battery = user_input.get(CONF_BATTERY_SENSOR)
    if battery:
        unit = _unit_of(hass, battery)
        if unit is None:
            errors[CONF_BATTERY_SENSOR] = "entity_not_found"
        elif unit != BATTERY_UNIT:
            errors[CONF_BATTERY_SENSOR] = "invalid_battery_unit"
    return errors


def _clean(user_input: dict[str, Any], sources: dict[str, Any]) -> dict[str, Any]:
    data: dict[str, Any] = {CONF_BASE_LOAD_W: float(user_input[CONF_BASE_LOAD_W])}
    if _same_as_energy(user_input, sources):
        data[CONF_USE_ENERGY] = True
    else:
        data[CONF_PRODUCTION_SENSORS] = list(user_input[CONF_PRODUCTION_SENSORS])
        for key in (CONF_BATTERY_SENSOR, CONF_GRID_SENSOR, CONF_GRID_EXPORT_SENSOR):
            if user_input.get(key):
                data[key] = user_input[key]
    for key in (CONF_WEATHER_ENTITY, *CONTROL_SOURCE):
        if user_input.get(key):
            data[key] = user_input[key]
    return data


class GausSolarConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up GausSolar, or change its global inputs (reconfigure)."""

    VERSION = 1

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        return {
            SUBENTRY_CONSUMER: ConsumerSubentryFlow,
            SUBENTRY_CIRCUIT: CircuitSubentryFlow,
        }

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        sources = await _energy_sources(self.hass)
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate(self.hass, user_input)
            if not errors:
                self._data = _clean(user_input, sources)
                # A price-based control source already installed is used.
                self._data.update(_control_source_suggestions(self.hass))
                if not user_input.get(CONF_GRID_SENSOR):
                    return self.async_create_entry(title="GausSolar", data=self._data)
                return await self.async_step_contract()
        suggested = user_input
        if suggested is None:
            suggested = {**_from_energy(sources), CONF_BASE_LOAD_W: Settings().base_load_w}
            weather = sorted(self.hass.states.async_entity_ids("weather"))
            if weather:
                suggested[CONF_WEATHER_ENTITY] = weather[0]
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(SETUP_SCHEMA, suggested),
            errors=errors,
        )

    async def async_step_contract(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Last step: the contracted power (needs the grid meter)."""
        if user_input is not None:
            watts = float(user_input.get(CONF_CONTRACTED_POWER_W) or 0)
            return self.async_create_entry(
                title="GausSolar",
                data=self._data,
                options={CONF_CONTRACTED_POWER_W: watts} if watts > 0 else {},
            )
        return self.async_show_form(step_id="contract", data_schema=CONTRACT_SCHEMA)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        sources = await _energy_sources(self.hass)
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate(self.hass, user_input)
            if not errors:
                # The entry's update listener reloads GausSolar.
                return self.async_update_and_abort(
                    entry, data=_clean(user_input, sources)
                )
        suggested = user_input
        if suggested is None:
            suggested = dict(entry.data)
            if entry.data.get(CONF_USE_ENERGY):
                suggested.update(_from_energy(sources))
            elif not entry.data.get(CONF_GRID_SENSOR):
                # No grid meter chosen yet: propose the dashboard's.
                energy_values = _from_energy(sources)
                for key in (CONF_GRID_SENSOR, CONF_GRID_EXPORT_SENSOR):
                    if key in energy_values:
                        suggested[key] = energy_values[key]
            if not any(k in entry.data for k in CONTROL_SOURCE):
                # None chosen yet: propose a control source found since.
                suggested = {**_control_source_suggestions(self.hass), **suggested}
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(SCHEMA, suggested),
            errors=errors,
        )


# --- Circuits (config subentries) -------------------------------------------


def circuit_name(sub: ConfigSubentry) -> str:
    """A circuit's name (its title also shows its rating)."""
    return str(sub.data.get(CONF_NAME) or sub.title)


class CircuitSubentryFlow(ConfigSubentryFlow):
    """Add or edit a circuit: a meter (a clamp) on a line that feeds several
    consumers, and the current its breaker allows."""

    def _others(self) -> list[ConfigSubentry]:
        own = self._reconfigure_subentry_id if self.source == SOURCE_RECONFIGURE else None
        return [
            sub
            for sub in self._get_entry().subentries.values()
            if sub.subentry_type == SUBENTRY_CIRCUIT and sub.subentry_id != own
        ]

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        return await self._step("user", user_input, {})

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        subentry = self._get_reconfigure_subentry()
        return await self._step(
            "reconfigure", user_input, {CONF_NAME: circuit_name(subentry), **subentry.data}
        )

    async def _step(
        self, step_id: str, user_input: dict[str, Any] | None, previous: dict[str, Any]
    ) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            name = user_input.get(CONF_NAME, "").strip()
            sensor = user_input.get(CONF_CIRCUIT_SENSOR)
            limit = float(user_input.get(CONF_LIMIT_A) or 0)
            if not name:
                errors[CONF_NAME] = "name_required"
            elif any(circuit_name(sub).casefold() == name.casefold() for sub in self._others()):
                errors[CONF_NAME] = "name_in_use"
            unit = _unit_of(self.hass, sensor) if sensor else None
            if not sensor:
                errors[CONF_CIRCUIT_SENSOR] = "circuit_sensor_required"
            elif unit is None:
                errors[CONF_CIRCUIT_SENSOR] = "entity_not_found"
            elif unit not in CURRENT_UNITS + POWER_UNITS:
                errors[CONF_CIRCUIT_SENSOR] = "invalid_circuit_unit"
            elif any(sub.data.get(CONF_CIRCUIT_SENSOR) == sensor for sub in self._others()):
                errors[CONF_CIRCUIT_SENSOR] = "circuit_sensor_in_use"
            if limit <= 0:
                errors[CONF_LIMIT_A] = "circuit_limit_required"
            if not errors:
                data = {CONF_NAME: name, CONF_CIRCUIT_SENSOR: sensor, CONF_LIMIT_A: limit}
                # The title shows the rating in the integration's list.
                title = f"{name} · {limit:g} A"
                if self.source == SOURCE_RECONFIGURE:
                    # The entry's update listener reloads GausSolar.
                    return self.async_update_and_abort(
                        self._get_entry(),
                        self._get_reconfigure_subentry(),
                        title=title,
                        data=data,
                    )
                return self.async_create_entry(title=title, data=data)
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME): selector.TextSelector(),
                vol.Required(CONF_CIRCUIT_SENSOR): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        domain="sensor",
                        device_class=[SensorDeviceClass.CURRENT, SensorDeviceClass.POWER],
                    )
                ),
                vol.Required(CONF_LIMIT_A): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=1,
                        max=MAX_CIRCUIT_A,
                        step=1,
                        unit_of_measurement="A",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(schema, user_input or previous),
            errors=errors,
        )


# --- Consumers (config subentries) -----------------------------------------
#
# Air conditioners: after the thermostat, a multisplit indoor unit picks an
# outdoor unit already set up (its meter and circuit come with it) or a
# new one; a new one, or a single unit, then gets its meter (a device of
# the Energy dashboard, or any power sensor). Every consumer ends with the
# circuit it hangs from (one of the circuits set up, or the main panel),
# changed in the Energy dashboard too when its meter is there.

CONF_AC_MACHINE = "ac_machine"
CONF_ENERGY_METER = "energy_meter"
CONF_OTHER_METER = "other_meter"
NEW_MACHINE = "new"
NEW_MACHINE_LABEL = {"es": "Una máquina exterior nueva", "en": "A new outdoor unit"}
NO_METER_LABEL = {"es": "Sin medidor", "en": "No meter"}
MAIN_PANEL = "main"
MAIN_PANEL_LABEL = {"es": "Ninguno · cuadro general", "en": "None · main panel"}
# Words that make a dashboard device look like an air conditioner's meter.
_AC_WORDS = {"split", "aire", "aires", "ac", "aa", "clima", "climatizacion", "hvac", "air", "multisplit"}
#
# The form only asks how an appliance is wired, starting from its Home
# Assistant device:
#   1. type, name, area and device, and whether to measure its power now
#      (with the device's relay and meter);
#   2. relay, meter and nominal power (prefilled from the device, and the
#      power from the measurement, rounded up to the next 100 W);
#   3. storage heaters: internal probe, chosen among the device's probes,
#      shown with their current reading;
#   4. storage heaters: room probe (any temperature sensor that is not an
#      internal probe; may be shared).
# The 1/10 threshold and the max room temperature are stored with their
# defaults and changed later in the panel; so are Charge/Temper and the
# temper range (Charge until changed there).


def _device_sensors(
    hass: HomeAssistant, device_id: str, domain: str, device_class: str | None
) -> list[str]:
    """Enabled, non-diagnostic entities of a device (e.g. not the chip
    temperature of a Shelly)."""
    found = []
    for entry in er.async_entries_for_device(er.async_get(hass), device_id):
        if entry.domain != domain or entry.entity_category is not None:
            continue
        if device_class is not None:
            if (entry.device_class or entry.original_device_class) != device_class:
                continue
        found.append(entry.entity_id)
    return sorted(found)


def _celsius(hass: HomeAssistant, entity_id: str) -> float | None:
    state = hass.states.get(entity_id)
    if state is None:
        return None
    try:
        return float(state.state)
    except ValueError:
        return None


def _check_unit(
    hass: HomeAssistant, entity_id: str, allowed: tuple[str, ...], error: str
) -> str | None:
    unit = _unit_of(hass, entity_id)
    if unit is None:
        return "entity_not_found"
    if unit not in allowed:
        return error
    return None


def _round_up(watts: float) -> int:
    """Measured power rounded up to the next 100 W (1532 -> 1600)."""
    return int(math.ceil(watts / 100) * 100)


class ConsumerSubentryFlow(ConfigSubentryFlow):
    """Add or edit one consumer: a resistive load, a storage heater or an
    air conditioner (switched through its thermostat, a climate entity)."""

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._previous: dict[str, Any] = {}
        # Measuring the real power, asked for in step 1.
        self._appliance_input: dict[str, Any] = {}
        self._pending_errors: dict[str, str] = {}
        self._measure_task: asyncio.Task[float | None] | None = None
        self._measured: float | None = None
        # After the progress screen HA runs the next step with whatever the
        # frontend sent: that is not a submitted form.
        self._ignore_input = False

    # -- helpers ----------------------------------------------------------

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

    def _used_by_others(self, *keys: str) -> set[str]:
        return {
            sub.data[key]
            for sub in self._other_consumers()
            for key in keys
            if sub.data.get(key)
        }

    def _same_device(self) -> bool:
        return self._previous.get(CONF_DEVICE) == self._data[CONF_DEVICE]

    @property
    def _is_ac(self) -> bool:
        return self._data.get(CONF_KIND) == KIND_AIR_CONDITIONER

    @property
    def _control_domain(self) -> str:
        """What switches it: a relay, or an air conditioner's thermostat."""
        return "climate" if self._is_ac else "switch"

    # -- step 1: type, name, area, device ---------------------------------

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        return await self._step_start("user", user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        if not self._previous:
            subentry = self._get_reconfigure_subentry()
            self._previous = {**subentry.data, CONF_NAME: subentry.title}
        return await self._step_start("reconfigure", user_input)

    async def _step_start(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            measure = user_input.pop(CONF_MEASURE, False)
            name = user_input.get(CONF_NAME, "").strip()
            if not name:
                errors[CONF_NAME] = "name_required"
            elif any(
                sub.title.casefold() == name.casefold()
                for sub in self._other_consumers()
            ):
                errors[CONF_NAME] = "name_in_use"
            if dr.async_get(self.hass).async_get(user_input[CONF_DEVICE]) is None:
                errors[CONF_DEVICE] = "device_not_found"
            if not errors:
                self._data = {
                    CONF_NAME: name,
                    CONF_KIND: user_input[CONF_KIND],
                    CONF_DEVICE: user_input[CONF_DEVICE],
                }
                if user_input.get(CONF_AREA):
                    self._data[CONF_AREA] = user_input[CONF_AREA]
                self._appliance_input = {}
                self._measured = None
                if self._data[CONF_KIND] == KIND_AIR_CONDITIONER:
                    # Not measured: an air conditioner takes minutes to reach
                    # its real power.
                    return await self.async_step_appliance_ac()
                if measure:
                    return await self._start_measure()
                return await self.async_step_appliance()
        schema = vol.Schema(
            {
                vol.Required(CONF_KIND): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=list(KINDS),
                        translation_key=CONF_KIND,
                        mode=selector.SelectSelectorMode.LIST,
                    )
                ),
                vol.Required(CONF_NAME): selector.TextSelector(),
                vol.Optional(CONF_AREA): selector.AreaSelector(),
                vol.Required(CONF_DEVICE): selector.DeviceSelector(
                    selector.DeviceSelectorConfig(
                        entity=[
                            selector.EntityFilterSelectorConfig(domain="switch"),
                            selector.EntityFilterSelectorConfig(domain="climate"),
                        ]
                    )
                ),
                vol.Optional(CONF_MEASURE, default=False): selector.BooleanSelector(),
            }
        )
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or self._previous
            ),
            errors=errors,
        )

    # -- step 2: relay, meter, nominal power ------------------------------

    def _appliance_suggestions(self) -> dict[str, Any]:
        if self._same_device():
            return self._previous
        device = self._data[CONF_DEVICE]
        taken = self._used_by_others(CONF_SWITCH)
        suggested: dict[str, Any] = {}
        switches = [
            e for e in _device_sensors(self.hass, device, self._control_domain, None)
            if e not in taken
        ]
        if switches:
            suggested[CONF_SWITCH] = switches[0]
        if self._is_ac:
            # Its meter is rarely on its own device (a clamp on the outdoor
            # unit, maybe shared by a multisplit): asked on its own screen.
            suggested[CONF_AC_SYSTEM] = self._previous.get(CONF_AC_SYSTEM, AC_SINGLE)
        else:
            meters = _device_sensors(
                self.hass, device, "sensor", SensorDeviceClass.POWER
            )
            if meters:
                suggested[CONF_POWER_SENSOR] = meters[0]
        for key in (CONF_NOMINAL_POWER_W,):
            if key in self._previous:
                suggested[key] = self._previous[key]
        return suggested

    async def async_step_appliance(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        return await self._step_appliance("appliance", user_input)

    async def async_step_appliance_ac(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """The same form for an air conditioner: its thermostat, not a relay."""
        return await self._step_appliance("appliance_ac", user_input)

    async def async_step_appliance_measured(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """The same form, saying what was measured."""
        return await self._step_appliance("appliance_measured", user_input)

    async def _step_appliance(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> SubentryFlowResult:
        taken = self._used_by_others(CONF_SWITCH)
        errors: dict[str, str] = self._pending_errors
        self._pending_errors = {}
        if self._ignore_input:
            self._ignore_input = False
            user_input = None
        if user_input is not None:
            switch = user_input[CONF_SWITCH]
            if self.hass.states.get(switch) is None and (
                er.async_get(self.hass).async_get(switch) is None
            ):
                errors[CONF_SWITCH] = "entity_not_found"
            elif switch.split(".")[0] != self._control_domain:
                errors[CONF_SWITCH] = "wrong_control"
            elif switch in taken:
                errors[CONF_SWITCH] = "switch_in_use"
            meter = user_input.get(CONF_POWER_SENSOR)
            if meter:
                error = _check_unit(
                    self.hass, meter, POWER_UNITS, "invalid_power_unit"
                )
                if error:
                    errors[CONF_POWER_SENSOR] = error
            power = float(user_input.get(CONF_NOMINAL_POWER_W) or 0)
            if CONF_NOMINAL_POWER_W not in user_input:
                errors[CONF_NOMINAL_POWER_W] = "nominal_power_required"
            elif power < MIN_NOMINAL_POWER_W:
                errors[CONF_NOMINAL_POWER_W] = "nominal_power_too_low"
            if not errors:
                self._data.update(
                    {
                        CONF_SWITCH: switch,
                        CONF_NOMINAL_POWER_W: power,
                        CONF_CUTOFF_PCT: float(
                            self._previous.get(CONF_CUTOFF_PCT, DEFAULT_CUTOFF_PCT)
                        ),
                    }
                )
                if self._is_ac:
                    self._data[CONF_AC_SYSTEM] = user_input.get(
                        CONF_AC_SYSTEM, AC_SINGLE
                    )
                    if (
                        self._data[CONF_AC_SYSTEM] == AC_MULTISPLIT
                        and self._machines()
                    ):
                        return await self.async_step_ac_machine()
                    return await self.async_step_ac_meter()
                if meter:
                    self._data[CONF_POWER_SENSOR] = meter
                else:
                    self._data.pop(CONF_POWER_SENSOR, None)
                if self._data[CONF_KIND] == KIND_STORAGE_HEATER:
                    return await self.async_step_internal_probe()
                return await self.async_step_circuit()
        fields: dict[Any, Any] = {
            vol.Required(CONF_SWITCH): selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain=self._control_domain, exclude_entities=sorted(taken)
                )
            ),
        }
        if self._is_ac:
            fields[vol.Required(CONF_AC_SYSTEM, default=AC_SINGLE)] = (
                selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=list(AC_SYSTEMS),
                        translation_key=CONF_AC_SYSTEM,
                        mode=selector.SelectSelectorMode.LIST,
                    )
                )
            )
        if not self._is_ac:
            # An air conditioner's meter is asked on its own screen.
            fields[vol.Optional(CONF_POWER_SENSOR)] = selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain="sensor", device_class=SensorDeviceClass.POWER
                )
            )
        schema = vol.Schema(
            {
                **fields,
                vol.Optional(CONF_NOMINAL_POWER_W): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0,
                        max=MAX_NOMINAL_POWER_W,
                        step=1,
                        unit_of_measurement="W",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
            }
        )
        placeholders = {"name": self._data[CONF_NAME]}
        if step_id == "appliance_measured":
            placeholders["watts"] = str(round(self._measured or 0))
            placeholders["proposed"] = str(_round_up(self._measured or 0))
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                schema,
                user_input or self._appliance_input or self._appliance_suggestions(),
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    # -- measuring the real power (optional, asked for in step 1) -----------

    async def _start_measure(self) -> SubentryFlowResult:
        """Measure with the relay and meter step 2 would propose."""
        suggested = dict(self._appliance_suggestions())
        switch = suggested.get(CONF_SWITCH)
        meter = suggested.get(CONF_POWER_SENSOR)
        if (
            not switch
            or not meter
            or switch in self._used_by_others(CONF_SWITCH)
            or self.hass.states.get(switch) is None
            or self.hass.states.get(meter) is None
        ):
            self._pending_errors = {"base": "measure_not_possible"}
            return await self.async_step_appliance()
        self._appliance_input = suggested
        return await self.async_step_measure()

    def _manager(self):
        entry = self._get_entry()
        if entry.state is ConfigEntryState.LOADED:
            return entry.runtime_data
        return None

    async def async_step_measure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Relay on for a short while and read the meter (progress shown)."""
        if self._measure_task is None:
            data = self._appliance_input
            manager = self._manager()
            self._measure_task = self.hass.async_create_task(
                async_measure(
                    self.hass,
                    data[CONF_SWITCH],
                    data[CONF_POWER_SENSOR],
                    manager.hold_relay if manager else None,
                )
            )
        if not self._measure_task.done():
            return self.async_show_progress(
                step_id="measure",
                progress_action="measuring",
                progress_task=self._measure_task,
                description_placeholders={"name": self._data[CONF_NAME]},
            )
        try:
            self._measured = self._measure_task.result()
        except Exception:  # noqa: BLE001 - the user is told, the flow goes on
            self._measured = None
        self._measure_task = None
        self._ignore_input = True
        if self._measured is None or self._measured < NO_CONSUMPTION_W:
            self._pending_errors = {"base": "no_consumption"}
            return self.async_show_progress_done(next_step_id="appliance")
        self._appliance_input[CONF_NOMINAL_POWER_W] = _round_up(self._measured)
        return self.async_show_progress_done(next_step_id="appliance_measured")

    # -- step 3: internal probe (storage heaters) -------------------------

    def _probe_candidates(self) -> list[str]:
        """The device's °C probes that no other consumer uses."""
        taken = self._used_by_others(
            CONF_INTERNAL_TEMP_SENSOR, CONF_ROOM_TEMP_SENSOR
        )
        found = [
            e
            for e in _device_sensors(
                self.hass,
                self._data[CONF_DEVICE],
                "sensor",
                SensorDeviceClass.TEMPERATURE,
            )
            if e not in taken and _unit_of(self.hass, e) == TEMPERATURE_UNIT
        ]
        own = self._previous.get(CONF_INTERNAL_TEMP_SENSOR)
        if own and self._same_device() and own not in found and own not in taken:
            found.append(own)
        return found

    def _probe_label(self, entity_id: str) -> str:
        state = self.hass.states.get(entity_id)
        name = state.name if state else entity_id
        value = _celsius(self.hass, entity_id)
        reading = (
            f"{value:.1f} {TEMPERATURE_UNIT}"
            if value is not None
            else (state.state if state else "?")
        )
        return f"{name} · {entity_id} · {reading}"

    def _probe_suggestion(self, candidates: list[str]) -> str | None:
        own = self._previous.get(CONF_INTERNAL_TEMP_SENSOR)
        if self._same_device():
            if own in candidates:
                return own
            if self._previous.get(CONF_KIND) == KIND_STORAGE_HEATER and not own:
                return PROBE_NONE  # It was saved without an internal probe.
        readings = sorted(
            (
                (value, entity_id)
                for entity_id in candidates
                if (value := _celsius(self.hass, entity_id)) is not None
            ),
            reverse=True,
        )
        if len(readings) >= 2 and readings[0][0] - readings[1][0] >= PROBE_HOTTER_BY_C:
            return readings[0][1]
        return None

    async def async_step_internal_probe(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        candidates = self._probe_candidates()
        errors: dict[str, str] = {}
        if user_input is not None:
            choice = user_input[CONF_INTERNAL_TEMP_SENSOR]
            if choice == PROBE_REFRESH:
                user_input = None  # Show the form again with fresh readings.
            elif choice == PROBE_NONE:
                self._data.pop(CONF_INTERNAL_TEMP_SENSOR, None)
                return await self.async_step_room_probe()
            elif choice not in candidates:
                errors[CONF_INTERNAL_TEMP_SENSOR] = "probe_in_use"
            else:
                self._data[CONF_INTERNAL_TEMP_SENSOR] = choice
                return await self.async_step_room_probe()
        options = [
            selector.SelectOptionDict(value=e, label=self._probe_label(e))
            for e in candidates
        ] + [
            selector.SelectOptionDict(value=PROBE_NONE, label=PROBE_NONE),
            selector.SelectOptionDict(value=PROBE_REFRESH, label=PROBE_REFRESH),
        ]
        schema = vol.Schema(
            {
                vol.Required(CONF_INTERNAL_TEMP_SENSOR): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=options,
                        translation_key="internal_probe",
                        mode=selector.SelectSelectorMode.LIST,
                    )
                )
            }
        )
        suggestion = self._probe_suggestion(candidates)
        return self.async_show_form(
            step_id="internal_probe",
            data_schema=self.add_suggested_values_to_schema(
                schema,
                {CONF_INTERNAL_TEMP_SENSOR: suggestion} if suggestion else {},
            ),
            errors=errors,
            description_placeholders={"name": self._data[CONF_NAME]},
        )

    # -- step 4: room probe (storage heaters) -----------------------------

    async def async_step_room_probe(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        internal = self._data.get(CONF_INTERNAL_TEMP_SENSOR)
        blocked = self._used_by_others(CONF_INTERNAL_TEMP_SENSOR)
        if internal:
            blocked.add(internal)
        errors: dict[str, str] = {}
        if user_input is not None:
            room = user_input.get(CONF_ROOM_TEMP_SENSOR)
            if room:
                if room in blocked:
                    errors[CONF_ROOM_TEMP_SENSOR] = "probe_is_internal"
                else:
                    error = _check_unit(
                        self.hass,
                        room,
                        (TEMPERATURE_UNIT,),
                        "invalid_temperature_unit",
                    )
                    if error:
                        errors[CONF_ROOM_TEMP_SENSOR] = error
            if not errors:
                if room:
                    self._data[CONF_ROOM_TEMP_SENSOR] = room
                self._data[CONF_MAX_ROOM_TEMP_C] = float(
                    self._previous.get(CONF_MAX_ROOM_TEMP_C, DEFAULT_MAX_ROOM_TEMP_C)
                )
                return await self.async_step_circuit()
        suggested: dict[str, Any] = {}
        own = self._previous.get(CONF_ROOM_TEMP_SENSOR)
        if own and own not in blocked:
            suggested[CONF_ROOM_TEMP_SENSOR] = own
        elif not own:
            # By elimination: the device's other probe, if there is exactly one.
            rest = [
                e
                for e in _device_sensors(
                    self.hass,
                    self._data[CONF_DEVICE],
                    "sensor",
                    SensorDeviceClass.TEMPERATURE,
                )
                if e not in blocked
                and _unit_of(self.hass, e) == TEMPERATURE_UNIT
            ]
            if len(rest) == 1:
                suggested[CONF_ROOM_TEMP_SENSOR] = rest[0]
        schema = vol.Schema(
            {
                vol.Optional(CONF_ROOM_TEMP_SENSOR): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        domain="sensor",
                        device_class=SensorDeviceClass.TEMPERATURE,
                        exclude_entities=sorted(blocked),
                    )
                )
            }
        )
        return self.async_show_form(
            step_id="room_probe",
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or suggested
            ),
            errors=errors,
            description_placeholders={"name": self._data[CONF_NAME]},
        )

    # -- air conditioners: outdoor unit (multisplit) and meter -----------------

    def _machines(self) -> dict[str, list[str]]:
        """Outdoor units of the other multisplit consumers, by their meter
        ("" = none), with the names of their indoor units."""
        machines: dict[str, list[str]] = {}
        for sub in self._other_consumers():
            if (
                sub.data.get(CONF_KIND) == KIND_AIR_CONDITIONER
                and sub.data.get(CONF_AC_SYSTEM) == AC_MULTISPLIT
            ):
                machines.setdefault(sub.data.get(CONF_POWER_SENSOR) or "", []).append(sub.title)
        return machines

    def _machine_unit(self, meter: str) -> dict[str, Any] | None:
        """An indoor unit of the outdoor unit with this meter (None: gone,
        deleted while the form was open)."""
        return next(
            (
                sub.data
                for sub in self._other_consumers()
                if sub.data.get(CONF_AC_SYSTEM) == AC_MULTISPLIT
                and (sub.data.get(CONF_POWER_SENSOR) or "") == meter
            ),
            None,
        )

    async def _energy_devices(self) -> list[dict[str, Any]]:
        try:
            return await energy.async_devices(self.hass)
        except Exception:  # noqa: BLE001 - not an API meant for integrations
            return []

    def _label(self, entity_id: str, devices: list[dict[str, Any]]) -> str:
        """A meter as the user knows it: its name in the dashboard."""
        device = energy.meter_device(devices, entity_id, None)
        if device and device.get("name"):
            return str(device["name"])
        state = self.hass.states.get(entity_id)
        return state.name if state else entity_id

    async def async_step_ac_machine(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Multisplit: one of the outdoor units already set up, or a new one.
        Its meter and circuit belong to the outdoor unit: asked once."""
        machines = self._machines()
        if user_input is not None:
            choice = user_input[CONF_AC_MACHINE]
            if choice == NEW_MACHINE:
                return await self.async_step_ac_meter()
            meter = choice.removeprefix("m:")
            unit = self._machine_unit(meter)
            if unit is None:
                # That outdoor unit is gone: ask again with what is left.
                if not machines:
                    return await self.async_step_ac_meter()
                return await self.async_step_ac_machine()
            for key in (CONF_POWER_SENSOR, CONF_CIRCUIT, CONF_ENERGY_PARENT):
                if unit.get(key):
                    self._data[key] = unit[key]
                else:
                    self._data.pop(key, None)
            return self._finish()
        devices = await self._energy_devices()
        language = "es" if self.hass.config.language.startswith("es") else "en"
        options = [
            selector.SelectOptionDict(
                value=f"m:{meter}",
                label=(self._label(meter, devices) if meter else NO_METER_LABEL[language])
                + " · "
                + ", ".join(units),
            )
            for meter, units in machines.items()
        ]
        options.append(selector.SelectOptionDict(value=NEW_MACHINE, label=NEW_MACHINE_LABEL[language]))
        previous = self._previous.get(CONF_POWER_SENSOR) or ""
        default = f"m:{previous}" if self._previous and previous in machines else options[0]["value"]
        schema = vol.Schema(
            {
                vol.Required(CONF_AC_MACHINE, default=default): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=options, mode=selector.SelectSelectorMode.LIST
                    )
                )
            }
        )
        return self.async_show_form(
            step_id="ac_machine",
            data_schema=schema,
            description_placeholders={"name": self._data[CONF_NAME]},
        )

    def _guess_ac_meter(self, devices: list[dict[str, Any]]) -> str | None:
        """The dashboard device in the air conditioner's room that looks like
        one (split, aire, AC...), if there is exactly one."""
        registry = er.async_get(self.hass)
        devreg = dr.async_get(self.hass)
        own = devreg.async_get(self._data[CONF_DEVICE])
        area = self._data.get(CONF_AREA) or (own.area_id if own else None)
        if area is None:
            return None
        found = []
        for device in devices:
            meter = device.get("stat_rate")
            entry = registry.async_get(meter) if meter else None
            if entry is None:
                continue
            meter_area = entry.area_id
            if meter_area is None and entry.device_id:
                parent = devreg.async_get(entry.device_id)
                meter_area = parent.area_id if parent else None
            words = _AC_WORDS & (
                set(re.split(r"[^a-z0-9]+", str(device.get("name") or "").lower()))
                | set(re.split(r"[^a-z0-9]+", meter.lower()))
            )
            if meter_area == area and words:
                found.append(meter)
        return found[0] if len(found) == 1 else None

    async def async_step_ac_meter(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """The meter of the outdoor unit: a device of the Energy dashboard, or
        any power sensor."""
        devices = await self._energy_devices()
        # Meters of other air conditioners' outdoor units: not this one's.
        others = {
            sub.data[CONF_POWER_SENSOR]
            for sub in self._other_consumers()
            if sub.data.get(CONF_KIND) == KIND_AIR_CONDITIONER and sub.data.get(CONF_POWER_SENSOR)
        }
        errors: dict[str, str] = {}
        if user_input is not None:
            listed = user_input.get(CONF_ENERGY_METER)
            other = user_input.get(CONF_OTHER_METER)
            if listed and other and listed != other:
                errors["base"] = "meter_choose_one"
            meter = listed or other
            if other and not errors:
                error = _check_unit(self.hass, other, POWER_UNITS, "invalid_power_unit")
                if error:
                    errors[CONF_OTHER_METER] = error
            if meter and meter in others and not errors:
                errors["base"] = "meter_of_other_machine"
            if not errors:
                if meter:
                    self._data[CONF_POWER_SENSOR] = meter
                else:
                    self._data.pop(CONF_POWER_SENSOR, None)
                return await self.async_step_circuit()
        options = [
            selector.SelectOptionDict(value=str(d["stat_rate"]), label=str(d.get("name") or d["stat_rate"]))
            for d in devices
            if d.get("stat_rate") and d["stat_rate"] not in others
        ]
        listed_meters = {o["value"] for o in options}
        fields: dict[Any, Any] = {}
        if options:
            fields[vol.Optional(CONF_ENERGY_METER)] = selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=options, mode=selector.SelectSelectorMode.DROPDOWN
                )
            )
        fields[vol.Optional(CONF_OTHER_METER)] = selector.EntitySelector(
            selector.EntitySelectorConfig(
                domain="sensor", device_class=SensorDeviceClass.POWER
            )
        )
        suggested: dict[str, Any] = {}
        previous = self._previous.get(CONF_POWER_SENSOR) if self._previous else None
        if user_input is not None:
            suggested = user_input
        elif previous:
            key = CONF_ENERGY_METER if previous in listed_meters else CONF_OTHER_METER
            suggested[key] = previous
        else:
            guess = self._guess_ac_meter(devices)
            if guess in listed_meters:
                suggested[CONF_ENERGY_METER] = guess
        return self.async_show_form(
            step_id="ac_meter",
            data_schema=self.add_suggested_values_to_schema(vol.Schema(fields), suggested),
            errors=errors,
            description_placeholders={"name": self._data[CONF_NAME]},
        )

    # -- the circuit it hangs from ---------------------------------------------

    async def async_step_circuit(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """One of the circuits set up, or none (the main panel). Without
        circuits it is not asked. In the Energy dashboard the consumer goes
        inside its circuit (GausSolar's entries on reload; an entry the
        user added, here)."""
        circuits = {
            sub.subentry_id: sub
            for sub in self._get_entry().subentries.values()
            if sub.subentry_type == SUBENTRY_CIRCUIT
        }
        if not circuits:
            # Nothing to choose: what it hung from before circuits stays.
            if self._previous.get(CONF_ENERGY_PARENT):
                self._data[CONF_ENERGY_PARENT] = self._previous[CONF_ENERGY_PARENT]
            return self._finish()
        if user_input is not None:
            choice = user_input.get(CONF_CIRCUIT)
            self._data.pop(CONF_ENERGY_PARENT, None)
            circuit = circuits.get(choice or "")
            if circuit is None:
                self._data.pop(CONF_CIRCUIT, None)
            else:
                self._data[CONF_CIRCUIT] = circuit.subentry_id
            await self._set_energy_parent(circuit)
            return self._finish()
        language = "es" if self.hass.config.language.startswith("es") else "en"
        options = [
            selector.SelectOptionDict(value=MAIN_PANEL, label=MAIN_PANEL_LABEL[language])
        ] + [
            selector.SelectOptionDict(
                value=sub_id, label=f"{circuit_name(sub)} ({sub.data.get(CONF_LIMIT_A, 0):g} A)"
            )
            for sub_id, sub in circuits.items()
        ]
        current = self._previous.get(CONF_CIRCUIT)
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_CIRCUIT, default=current if current in circuits else MAIN_PANEL
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=options, mode=selector.SelectSelectorMode.LIST
                    )
                )
            }
        )
        return self.async_show_form(
            step_id="circuit",
            data_schema=schema,
            description_placeholders={"name": self._data[CONF_NAME]},
        )

    async def _set_energy_parent(self, circuit: ConfigSubentry | None) -> None:
        """Put the consumer's meter inside its circuit's in the dashboard,
        if both are there (never fails the form)."""
        meter = self._data.get(CONF_POWER_SENSOR)
        if not meter:
            return
        try:
            counter_entry = find_counter(self.hass, meter)
            counter = counter_entry.entity_id if counter_entry else None
            parent = None
            if circuit is not None:
                parent_entry = find_counter(self.hass, circuit.data[CONF_CIRCUIT_SENSOR])
                parent = parent_entry.entity_id if parent_entry else None
                if parent is None:
                    return
            await energy.async_set_parent(self.hass, meter, counter, parent)
        except Exception:  # noqa: BLE001 - not an API meant for integrations
            return

    # -- finish -----------------------------------------------------------

    def _finish(self) -> SubentryFlowResult:
        title = self._data.pop(CONF_NAME)
        if self.source == SOURCE_RECONFIGURE:
            # The entry's update listener reloads GausSolar.
            return self.async_update_and_abort(
                self._get_entry(),
                self._get_reconfigure_subentry(),
                title=title,
                data=self._data,
            )
        return self.async_create_entry(title=title, data=self._data)
