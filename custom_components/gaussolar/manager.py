"""Glue between Home Assistant and the decision engine.

Reads the configured sensors, feeds the engine, sends its relay commands and
keeps each relay as the engine decided (single arbiter). Event-driven: it
evaluates on every state change of a sensor or relay it uses and at the
engine's next deadline; a slow 1-minute heartbeat only re-checks the relays.

On start every managed relay that is ON is switched off and loads start
again from WAITING, except those saved as DISCHARGED before the restart
(until the cycle reset that was due when they were saved). Manual modes
(Forced, Off) are kept the same way; Forced relays are switched on again.
The thermostat target of each storage heater and the priority order (set
in the GausSolar panel) are kept for good.

Automatic or Stopped (a global switch, also in the panel). Stopped is the
state of a new installation and the emergency stop: pressing it switches
every relay off once, sets every mode back to Auto, and from then on
GausSolar touches no relay. It keeps reading and deciding as if it were in
charge (a load it would have on counts as drawing its nominal power), and
logs what it would do and every relay switched from outside. Back in
Automatic, the engine starts afresh; a relay found on (switched by hand)
becomes Forced, so nothing in use is switched off.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_UNIT_OF_MEASUREMENT,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    EVENT_HOMEASSISTANT_STOP,
)
from homeassistant.core import CALLBACK_TYPE, CoreState, Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_track_point_in_time,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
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
    CONF_CIRCUIT,
    CONF_CIRCUIT_SENSOR,
    CONF_NAME,
    CONF_LIMIT_A,
    SUBENTRY_CIRCUIT,
    CONF_CUTOFF_PCT,
    AC_MULTISPLIT,
    AC_RUNNING_SHARE,
    AC_SINGLE,
    CONF_AC_SYSTEM,
    CONF_ENERGY_PARENT,
    CONF_INTERNAL_TEMP_SENSOR,
    CONF_KIND,
    CONF_MAX_ROOM_TEMP_C,
    CONF_NOMINAL_POWER_W,
    CONF_POWER_SENSOR,
    CONF_PRODUCTION_SENSORS,
    CONF_ROOM_TEMP_SENSOR,
    CONF_SWITCH,
    DEFAULT_CUTOFF_PCT,
    DEFAULT_MAX_ROOM_TEMP_C,
    DOMAIN,
    AC_MODES,
    DEFAULT_SEASON,
    SEASON_COOL,
    SEASONS,
    KIND_AIR_CONDITIONER,
    KIND_RESISTIVE_LOAD,
    KIND_STORAGE_HEATER,
    SUBENTRY_CONSUMER,
)
from . import energy
from .datalog import DataLog
from .forecast import bad_weather_ahead
from .passive_load import PassiveLoadAverage, passive_load_w
from .settings import Settings, SettingsError, temper_range_id
from .engine import (
    Action,
    CircuitConfig,
    CircuitReading,
    Command,
    Engine,
    ForcedTemperPhase,
    LoadConfig,
    LoadReading,
    LoadState,
    Mode,
    PowerReading,
    Purpose,
    to_watts,
    total_production_w,
)

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
# The arbiter re-sends a relay order at most this often per relay.
ENFORCE_INTERVAL = timedelta(minutes=1)
HEARTBEAT = timedelta(minutes=1)
# Shortest wait before a deadline re-evaluation (see _schedule).
_MIN_RECHECK = timedelta(seconds=1)
# How often the weather forecast is read.
FORECAST_REFRESH = timedelta(minutes=30)
# A reload, or a restart of Home Assistant, this soon after the previous
# stop keeps the loads that were ON and the start count (decided 2026-12-19;
# before, a restart always started again from WAITING).
RELOAD_WINDOW = timedelta(minutes=15)
# A new installation starts Stopped: it touches no relay until told to.
DEFAULT_AUTOMATIC = False
# A relay change this soon after GausSolar's own order is that order.
OWN_ORDER_WINDOW = timedelta(minutes=1)
# Sent after every change, for the panel (survives a reload of the entry).
SIGNAL_UPDATE = f"{DOMAIN}_update"


def _float_state(hass: HomeAssistant, entity_id: str | None) -> float | None:
    """Numeric state, or None if missing, unavailable or not a number."""
    if not entity_id:
        return None
    state = hass.states.get(entity_id)
    if state is None:
        return None
    try:
        return float(state.state)
    except ValueError:
        return None


def _power_reading(hass: HomeAssistant, entity_id: str) -> PowerReading:
    state = hass.states.get(entity_id)
    unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT, "W") if state else "W"
    return PowerReading(_float_state(hass, entity_id), unit)


def _parse_naive(text: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(text) if text else None
    except ValueError:
        return None


def _naive_local(moment: datetime) -> datetime:
    """The engine works in naive local time (see engine.py)."""
    return dt_util.as_local(moment).replace(tzinfo=None)


def _aware(moment: datetime) -> datetime:
    return moment.replace(tzinfo=dt_util.get_default_time_zone())


class Consumer:
    """One configured consumer, as the manager needs it."""

    def __init__(self, subentry_id: str, title: str, data: dict[str, Any]) -> None:
        self.id = subentry_id
        self.name = title
        # What switches it: a relay (switch), or for an air conditioner its
        # thermostat (climate).
        self.switch: str = data[CONF_SWITCH]
        self.power_sensor: str | None = data.get(CONF_POWER_SENSOR)
        self.internal_probe: str | None = data.get(CONF_INTERNAL_TEMP_SENSOR)
        self.area_id: str | None = data.get(CONF_AREA)
        self.kind: str = data.get(CONF_KIND, KIND_RESISTIVE_LOAD)
        self.room_probe: str | None = data.get(CONF_ROOM_TEMP_SENSOR)
        # The circuit (a circuit subentry's id) it hangs from; None: the main
        # panel. Consumers set up before circuits existed may still carry the
        # Energy dashboard device they hung from (kept there as it was).
        self.circuit: str | None = data.get(CONF_CIRCUIT)
        self.energy_parent: str | None = data.get(CONF_ENERGY_PARENT)
        self.max_room_temp_c: float = data.get(
            CONF_MAX_ROOM_TEMP_C, DEFAULT_MAX_ROOM_TEMP_C
        )
        # Air conditioners: their maximum power.
        self.nominal_power_w: float = data[CONF_NOMINAL_POWER_W]
        self.ac_system: str = data.get(CONF_AC_SYSTEM, AC_SINGLE)
        self.cutoff_ratio: float = (
            data.get(CONF_CUTOFF_PCT, DEFAULT_CUTOFF_PCT) / 100
        )

    @property
    def fingerprint(self) -> str:
        """What must not change for a load to stay ON across a reload."""
        return "|".join(
            str(value)
            for value in (
                self.kind,
                self.switch,
                self.power_sensor,
                self.nominal_power_w,
                self.cutoff_ratio,
                self.compressor,
            )
        )

    @property
    def expected_power_w(self) -> float:
        """What it draws when ON: an air conditioner, half its maximum."""
        if self.is_air_conditioner:
            return self.nominal_power_w * AC_RUNNING_SHARE
        return self.nominal_power_w

    @property
    def compressor(self) -> str | None:
        """Air conditioners: the compressor (outdoor unit) it runs on."""
        if not self.is_air_conditioner:
            return None
        if self.ac_system == AC_MULTISPLIT:
            return f"{AC_MULTISPLIT}:{self.power_sensor or ''}"
        return self.id

    @property
    def is_storage_heater(self) -> bool:
        return self.kind == KIND_STORAGE_HEATER

    @property
    def is_air_conditioner(self) -> bool:
        return self.kind == KIND_AIR_CONDITIONER

    @property
    def can_temper(self) -> bool:
        """Templar needs a storage heater with an internal probe."""
        return self.is_storage_heater and self.internal_probe is not None


class Circuit:
    """One configured circuit: a meter on a line feeding several consumers,
    and the current its breaker allows."""

    def __init__(self, subentry_id: str, title: str, data: dict[str, Any]) -> None:
        self.id = subentry_id
        # The title also shows the rating ("Segunda planta · 25 A").
        self.name: str = data.get(CONF_NAME) or title
        self.sensor: str = data[CONF_CIRCUIT_SENSOR]
        self.limit_a: float = float(data[CONF_LIMIT_A])


class GausSolarManager:
    """Single arbiter for every relay of one GausSolar entry."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        data = entry.data
        # Production, grid and battery: chosen in the form, or the ones the
        # Energy dashboard uses (read at start and whenever it changes).
        self.use_energy: bool = bool(data.get(CONF_USE_ENERGY))
        self.production_sensors: list[str] = list(data.get(CONF_PRODUCTION_SENSORS) or [])
        self.battery_sensor: str | None = data.get(CONF_BATTERY_SENSOR)
        # Battery power (+ discharging): only from the Energy dashboard.
        self.battery_power_sensor: str | None = None
        self.weather_entity: str | None = data.get(CONF_WEATHER_ENTITY)
        self.grid_sensor: str | None = data.get(CONF_GRID_SENSOR)
        self.grid_export_sensor: str | None = data.get(CONF_GRID_EXPORT_SENSOR)
        # Price-based control source (optional entities).
        self.cheap_grid_entity: str | None = data.get(CONF_CHEAP_GRID_ENTITY)
        self.stop_loads_entity: str | None = data.get(CONF_STOP_LOADS_ENTITY)
        self.reset_entity: str | None = data.get(CONF_RESET_ENTITY)
        self._external_reset: datetime | None = None
        # The day of the next cycle reset and the one after bad for solar
        # (None: unknown or no forecast); and the last daily forecast read.
        self.bad_weather: bool | None = None
        self._forecast: list[dict[str, Any]] | None = None
        # Priority: order in which consumers were added, until it is changed
        # in the panel (restored in _restore; new consumers go last).
        self.consumers: list[Consumer] = [
            Consumer(sub.subentry_id, sub.title, dict(sub.data))
            for sub in entry.subentries.values()
            if sub.subentry_type == SUBENTRY_CONSUMER
        ]
        # Circuits, and per circuit the sensors that measure it.
        self.circuits: list[Circuit] = [
            Circuit(sub.subentry_id, sub.title, dict(sub.data))
            for sub in entry.subentries.values()
            if sub.subentry_type == SUBENTRY_CIRCUIT
        ]
        self.circuit_info: dict[str, dict[str, str | None]] = {}
        self._circuit_configs: list[CircuitConfig] = self._make_circuits()
        # Installation settings (panel "Ajustes"): options + base load.
        self.settings = _load_settings(entry)
        # Templar range (a TEMPER_RANGE_IDS slot) per storage heater; not
        # listed = Charge. Chosen in the panel, kept until changed.
        self.purposes: dict[str, str] = {}
        # Mode each air conditioner is switched on in ("heat" or "cool"),
        # chosen in the panel; not listed = the season's mode.
        self.ac_modes: dict[str, str] = {}
        # Heat or Cool for the whole installation (panel); see SEASONS.
        self.season: str = DEFAULT_SEASON
        # Consumers added since GausSolar last saved (not in its order).
        self._new_ids: set[str] = set()
        self.engine = self._new_engine()
        # Stopped until the user switches it to Automatic (also when new).
        self.automatic = DEFAULT_AUTOMATIC
        self.log = DataLog(hass)
        # Last order GausSolar gave each relay: (state, when).
        # Last time GausSolar ordered each state, per consumer: a quick
        # OFF then ON sends both, and the relay reports both a moment later.
        self._ordered: dict[str, dict[str, datetime]] = {}
        # Relays being measured from the consumer form: left alone.
        self._held: set[str] = set()
        self.production_w: float | None = None
        # The house's own load, measured (used with a high battery).
        self._passive = PassiveLoadAverage()
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}"
        )
        self._saved_discharged: frozenset[str] = frozenset()
        # Loads ON when GausSolar was last stopped: (id, since, config).
        self._saved_running: list[dict[str, str]] = []
        self._saved_at: datetime | None = None
        # The start count when GausSolar was last stopped.
        self._saved_starting: dict[str, Any] | None = None
        self._saved_modes: dict[str, Mode] = {}
        self._saved_phases: dict[str, ForcedTemperPhase] = {}
        # Thermostat setpoint (informative) per storage heater, set by the user.
        self.targets: dict[str, float] = {}
        self._last_enforced: dict[str, datetime] = {}
        self._unsubs: list[CALLBACK_TYPE] = []
        self._timer: CALLBACK_TYPE | None = None
        self._listeners: list[Callable[[], None]] = []

    def _new_engine(self) -> Engine:
        """A fresh engine: every load waiting, in Auto, in priority order."""
        engine = Engine(
            self.settings.global_config(
                self.battery_sensor is not None, self.grid_sensor is not None
            ),
            [
                LoadConfig(
                    load_id=c.id,
                    nominal_power_w=c.expected_power_w,
                    priority=n,
                    # An air conditioner keeps its temperature by itself: its
                    # low draw at the setpoint is not "finished" (no 1/10).
                    has_power_meter=(
                        c.power_sensor is not None and not c.is_air_conditioner
                    ),
                    cutoff_ratio=c.cutoff_ratio,
                    compressor=c.compressor,
                    **self._purpose_kwargs(c),
                )
                for n, c in enumerate(self.consumers)
            ],
        )
        engine.set_keep_forced(bool(self.bad_weather))
        old = getattr(self, "engine", None)
        if old is not None:
            engine.restore_last_reset(old.last_reset)
        engine.set_external_reset(getattr(self, "_external_reset", None))
        engine.set_circuits(getattr(self, "_circuit_configs", []))
        return engine

    def temper_range_of(self, consumer: Consumer) -> str | None:
        """Templar range of a consumer, or None for Charge."""
        key = temper_range_id(self.purposes.get(consumer.id))
        return key if consumer.can_temper else None

    def temper_range_label(self, range_id: str) -> str:
        """The range's temperatures as text, e.g. "30-60"."""
        low, high = self.settings.temper_ranges[range_id]
        return f"{low:g}-{high:g}"

    def _purpose_kwargs(self, consumer: Consumer) -> dict[str, Any]:
        key = self.temper_range_of(consumer)
        if key is None:
            return {}
        low, high = self.settings.temper_ranges[key]
        return {
            "purpose": Purpose.TEMPER,
            "temper_target_c": high,
            "temper_min_c": low,
        }

    # -- life cycle -----------------------------------------------------------

    async def async_read_sources(self) -> None:
        """Following the Energy dashboard: read its sensors. Before the
        platforms are set up, so they see the battery and the grid."""
        if self.use_energy:
            await self._take_energy_sources()

    async def async_start(self) -> None:
        await self._refresh_forecast()
        await self._restore()
        # Saved also when Home Assistant stops, so a restart goes on where
        # it was (see _keep_running).
        self._unsubs.append(
            self.hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, self._on_ha_stop)
        )
        # During a restart the relays may not be loaded yet: take over once
        # Home Assistant has started (right away on a reload).
        self._unsubs.append(async_at_started(self.hass, self._take_over))

    async def _take_over(self, _hass: HomeAssistant | None = None) -> None:
        if self.automatic:
            self._keep_running()
            self._adopt_new()
            await self._take_relays()
        else:
            _LOGGER.info("Start: GausSolar is stopped; relays are left as they are")
        await self._start_watching()

    @callback
    def _on_ha_stop(self, _event: Event) -> None:
        self.hass.async_create_task(self._save())

    async def _take_energy_sources(self) -> None:
        """Use the sensors the Energy dashboard uses; reload GausSolar when
        the dashboard changes them (an inverter added, another meter)."""
        try:
            sources = await energy.async_sources(self.hass)
        except Exception:  # noqa: BLE001 - not an API meant for integrations
            _LOGGER.warning("Could not read the energy dashboard's sources", exc_info=True)
            sources = energy.sources_from_prefs([])
        self._energy_sources = sources
        self.production_sensors = list(sources["production"])
        self.grid_sensor = sources["grid"]
        self.grid_export_sensor = None  # The dashboard's net power already.
        self.battery_sensor = sources["battery"]
        self.battery_power_sensor = sources.get("battery_power")
        if not self.production_sensors:
            _LOGGER.warning(
                "The energy dashboard has no solar power sensor: nothing will start"
            )
        _LOGGER.info(
            "From the energy dashboard: production %s, grid %s, battery %s",
            ", ".join(self.production_sensors) or "-",
            self.grid_sensor or "-",
            self.battery_sensor or "-",
        )
        self.engine = self._new_engine()

        async def changed() -> None:
            try:
                now = await energy.async_sources(self.hass)
            except Exception:  # noqa: BLE001
                return
            if now != self._energy_sources:
                _LOGGER.info("The energy dashboard's sources changed: reloading")
                self.hass.config_entries.async_schedule_reload(self.entry.entry_id)

        await energy.async_on_change(self.hass, changed)

    def _make_circuits(self) -> list[CircuitConfig]:
        """The circuits for the engine: limit and the consumers on each; and
        the sensors that measure each one (its current, or its power, and
        the voltage of the same meter)."""
        configs = []
        for circuit in self.circuits:
            current, power, voltage = energy.meter_sensors(self.hass, circuit.sensor)
            self.circuit_info[circuit.id] = {
                "name": circuit.name,
                "current": current,
                "power": power,
                "voltage": voltage,
            }
            members = frozenset(c.id for c in self.consumers if c.circuit == circuit.id)
            configs.append(CircuitConfig(circuit.id, circuit.limit_a, members))
            _LOGGER.info(
                "Circuit %s, %g A: %s",
                circuit.name,
                circuit.limit_a,
                ", ".join(c.name for c in self.consumers if c.id in members) or "-",
            )
        return configs

    def circuit_readings(self) -> dict[str, CircuitReading]:
        """Current (A) and voltage of each limited circuit: its current
        sensor, or else its power sensor divided by the voltage."""
        readings = {}
        for stat, info in self.circuit_info.items():
            voltage = _float_state(self.hass, info["voltage"])
            current = None
            if info["current"]:
                current = _float_state(self.hass, info["current"])
                state = self.hass.states.get(info["current"])
                if current is not None and state is not None:
                    if state.attributes.get(ATTR_UNIT_OF_MEASUREMENT) == "mA":
                        current /= 1000
            elif info["power"]:
                watts = to_watts(_power_reading(self.hass, info["power"]))
                if watts is not None:
                    volts = voltage if voltage and voltage >= 100 else 230.0
                    current = abs(watts) / volts
            readings[stat] = CircuitReading(current, voltage)
        return readings

    def _keep_running(self) -> None:
        """A reload of the configuration (adding or editing a consumer) or a
        short restart of Home Assistant keeps the loads GausSolar had ON, as
        they were, and the start count where it was.

        Not after a longer stop (the sun may be another), nor for a consumer
        whose relay, meter, power or type changed, nor if its relay is not
        ON any more: those start again from WAITING.
        """
        if self._saved_at is None:
            return
        stopped_for = dt_util.utcnow() - self._saved_at
        if stopped_for > RELOAD_WINDOW:
            return
        by_id = {c.id: c for c in self.consumers}
        running: list[tuple[str, datetime]] = []
        for item in self._saved_running:
            consumer = by_id.get(item.get("id", ""))
            since = _parse_naive(item.get("since"))
            if (
                consumer is None
                or since is None
                or item.get("config") != consumer.fingerprint
                or self._relay_state(consumer) != STATE_ON
            ):
                continue
            running.append((consumer.id, since))
        self.engine.restore_running(running)
        for load_id, _ in self.engine.running_since:
            _LOGGER.info("Start: %s stays on", self._consumer(load_id).name)
        starting = self._saved_starting or {}
        load_id = starting.get("id")
        elapsed = starting.get("elapsed_s")
        if load_id in by_id and isinstance(elapsed, (int, float)):
            # The wait goes on: the time Home Assistant was down does not count.
            since = _naive_local(dt_util.now()) - timedelta(seconds=elapsed)
            self.engine.restore_start_timer(load_id, since, bool(starting.get("handover")))
            _LOGGER.info(
                "Start: %s goes on with its start count (%.0f s done)",
                by_id[load_id].name,
                elapsed,
            )

    def _adopt_new(self) -> None:
        """A consumer just added that is already on stays on, in Forced,
        as if it had been switched on by hand."""
        now = dt_util.now()
        for consumer in self.consumers:
            if consumer.id not in self._new_ids:
                continue
            if self._relay_state(consumer) != STATE_ON:
                continue
            if self.season == SEASON_COOL and consumer.is_storage_heater:
                continue  # Off in Cool, like every storage heater.
            _LOGGER.info("%s: added while on, now Forced", consumer.name)
            self.engine.switched_from_outside(consumer.id, True)
            self._log_event(now, consumer, "forced_on_add")
        self._new_ids = set()

    async def _take_relays(self) -> None:
        """Automatic start: relays as the engine wants (off unless Forced)."""
        forced = self.engine.relays_on
        for consumer in self.consumers:
            relay = self._relay_state(consumer)
            if consumer.id not in forced and relay == STATE_ON:
                _LOGGER.info("Start: switching off %s (%s)", consumer.name, consumer.switch)
                await self._call(consumer, SERVICE_TURN_OFF)
            elif consumer.id in forced and relay == STATE_OFF:
                _LOGGER.info("Start: %s is Forced, switching on (%s)", consumer.name, consumer.switch)
                self._last_enforced[consumer.id] = dt_util.now()
                await self._call(consumer, SERVICE_TURN_ON)

    async def _start_watching(self) -> None:
        watched = set(self.production_sensors)
        for entity_id in (self.battery_sensor, self.battery_power_sensor):
            if entity_id:
                watched.add(entity_id)
        for info in self.circuit_info.values():
            for key in ("current", "power", "voltage"):
                if info[key]:
                    watched.add(info[key])
        for entity_id in (
            self.grid_sensor,
            self.grid_export_sensor,
            self.cheap_grid_entity,
            self.stop_loads_entity,
            self.reset_entity,
        ):
            if entity_id:
                watched.add(entity_id)
        for consumer in self.consumers:
            watched.add(consumer.switch)
            for entity_id in (
                consumer.power_sensor,
                consumer.internal_probe,
                consumer.room_probe,
            ):
                if entity_id:
                    watched.add(entity_id)
        self._unsubs.append(
            async_track_state_change_event(self.hass, sorted(watched), self._on_change)
        )
        self._unsubs.append(
            async_track_time_interval(self.hass, self._on_heartbeat, HEARTBEAT)
        )
        if self.weather_entity:
            self._unsubs.append(
                async_track_time_interval(
                    self.hass, self._on_forecast_timer, FORECAST_REFRESH
                )
            )
        self._evaluate()

    async def _on_forecast_timer(self, now: datetime) -> None:
        await self._refresh_forecast()

    async def _refresh_forecast(self) -> None:
        """Read the daily forecast; with bad weather on the day of the next
        cycle reset, that reset keeps Forced loads. Any
        failure: unknown (normal reset)."""
        if not self.weather_entity:
            return
        forecast = None
        try:
            response = await self.hass.services.async_call(
                "weather",
                "get_forecasts",
                {ATTR_ENTITY_ID: self.weather_entity, "type": "daily"},
                blocking=True,
                return_response=True,
            )
            forecast = (response or {}).get(self.weather_entity, {}).get("forecast")
        except Exception:  # noqa: BLE001 - no forecast means the normal reset
            _LOGGER.debug("Could not read the forecast of %s", self.weather_entity, exc_info=True)
        self._forecast = forecast if isinstance(forecast, list) else None
        self._update_keep_forced()
        self._notify()

    def _bad_weather_from(self, day) -> bool | None:
        return bad_weather_ahead(self._forecast, day, dt_util.as_local)

    def _update_keep_forced(self) -> None:
        """Judge the day of the next reset (midnight or 06:00)."""
        if not self.weather_entity:
            return
        reset = self.engine.next_reset or self.engine.next_reset_after(
            _naive_local(dt_util.now())
        )
        verdict = self._bad_weather_from(reset.date())
        if verdict != self.bad_weather:
            _LOGGER.info("Bad weather on %s: %s", reset.date(), verdict)
        self.bad_weather = verdict
        self.engine.set_keep_forced(bool(verdict))

    async def async_stop(self) -> None:
        if self.use_energy:
            await energy.async_on_change(self.hass, None)
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self._timer:
            self._timer()
            self._timer = None
        await self._save()
        await self.log.async_flush()

    # -- persistence -------------------------------------------------------

    async def _restore(self) -> None:
        saved = await self._store.async_load()
        if not saved:
            return
        self.automatic = bool(saved.get("automatic", DEFAULT_AUTOMATIC))
        self._saved_running = list(saved.get("running", []))
        self._saved_at = dt_util.parse_datetime(saved.get("saved_at") or "")
        starting = saved.get("starting")
        self._saved_starting = starting if isinstance(starting, dict) else None
        ids = {c.id for c in self.consumers}
        if "order" in saved:
            self._new_ids = ids - set(saved["order"])
        if saved.get("season") in SEASONS:
            self.season = saved["season"]
        self.purposes = {
            k: temper_range_id(v)
            for k, v in saved.get("purposes", {}).items()
            if k in ids and temper_range_id(v) is not None
        }
        if self.purposes:
            self.engine = self._new_engine()
        self.ac_modes = {
            k: v for k, v in saved.get("ac_modes", {}).items() if k in ids and v in AC_MODES
        }
        saved_order = [i for i in saved.get("order", []) if i in ids]
        if saved_order:
            rest = [c.id for c in self.consumers if c.id not in saved_order]
            self._apply_order(saved_order + rest)
        self.targets = {
            k: float(v) for k, v in saved.get("targets", {}).items() if k in ids
        }
        modes = {}
        for load_id, value in saved.get("modes", {}).items():
            try:
                modes[load_id] = Mode(value)
            except ValueError:
                continue
        until = dt_util.parse_datetime(saved.get("discharged_until") or "")
        refill = [i for i in saved.get("refill", []) if i in ids]
        if until is None or dt_util.now() >= until:
            # The cycle reset has passed since they were saved: only Forced
            # + Templar is kept (it is not reset at the cycle reset), or
            # with bad weather every Forced load, and the ones that filled
            # up go back to Forced.
            keep = bool(self._bad_weather_from(dt_util.now().date()))
            modes = {
                load_id: mode
                for load_id, mode in modes.items()
                if mode is Mode.FORCED and (keep or load_id in self.purposes)
            }
            if keep:
                for load_id in refill:
                    modes.setdefault(load_id, Mode.FORCED)
            refill = []
        else:
            self.engine.restore_discharged(saved.get("discharged", []))
        self.engine.restore_refill(refill)
        self.engine.restore_last_reset(_parse_naive(saved.get("last_reset")))
        phases = {}
        for load_id, value in saved.get("forced_phases", {}).items():
            try:
                phases[load_id] = ForcedTemperPhase(value)
            except ValueError:
                continue
        if self.season == SEASON_COOL:
            # The cycle reset put them back in Automatic: Off again.
            for consumer in self.consumers:
                if consumer.is_storage_heater and consumer.id not in modes:
                    modes[consumer.id] = Mode.OFF
        if self.automatic:  # Stopped means every mode is Auto.
            self.engine.restore_modes(modes, phases)
        self._saved_discharged = self.engine.discharged_load_ids
        self._saved_modes = self.engine.modes
        self._saved_phases = self.engine.forced_temper_phases

    def _starting_to_save(self) -> dict[str, Any] | None:
        timer = self.engine.start_timer
        if timer is None:
            return None
        load_id, since, handover = timer
        elapsed = (_naive_local(dt_util.now()) - since).total_seconds()
        return {"id": load_id, "elapsed_s": max(0.0, elapsed), "handover": handover}

    async def _save(self) -> None:
        discharged = self.engine.discharged_load_ids
        modes = self.engine.modes
        next_reset = self.engine.next_reset
        phases = self.engine.forced_temper_phases
        self._saved_discharged = discharged
        self._saved_modes = modes
        self._saved_phases = phases
        await self._store.async_save(
            {
                "discharged": sorted(discharged),
                "modes": {k: v.value for k, v in sorted(modes.items())},
                # Forced + Templar: heating or resting, to go on after a restart.
                "forced_phases": {k: v.value for k, v in sorted(phases.items())},
                # Discharged loads and manual modes last until this reset.
                "discharged_until": (
                    _aware(next_reset).isoformat() if next_reset else None
                ),
                "targets": dict(sorted(self.targets.items())),
                "purposes": dict(sorted(self.purposes.items())),
                "ac_modes": dict(sorted(self.ac_modes.items())),
                "season": self.season,
                "refill": sorted(self.engine.refill_load_ids),
                "last_reset": (
                    self.engine.last_reset.isoformat() if self.engine.last_reset else None
                ),
                "order": list(self.engine.priority_order),
                "automatic": self.automatic,
                # For a reload of the configuration (see _keep_running).
                "running": [
                    {
                        "id": load_id,
                        "since": since.isoformat(),
                        "config": self._consumer(load_id).fingerprint,
                    }
                    for load_id, since in self.engine.running_since
                ],
                "starting": self._starting_to_save(),
                "saved_at": dt_util.utcnow().isoformat(),
            }
        )

    # -- evaluation --------------------------------------------------------

    @callback
    def _on_change(self, event: Event) -> None:
        self._note_outside_switching(event)
        self._evaluate()

    @callback
    def _note_outside_switching(self, event: Event) -> None:
        """A relay switched by someone other than GausSolar: logged, and in
        Automatic taken as a manual mode (ON -> Forced, OFF -> Automatic)."""
        entity_id = event.data["entity_id"]
        consumer = next((c for c in self.consumers if c.switch == entity_id), None)
        old, new = event.data.get("old_state"), event.data.get("new_state")
        if consumer is None or old is None or new is None or entity_id in self._held:
            return
        old_state = _on_off(consumer, old.state)
        new_state = _on_off(consumer, new.state)
        if new_state not in (STATE_ON, STATE_OFF) or old_state not in (STATE_ON, STATE_OFF):
            return
        now = dt_util.now()
        ordered_at = self._ordered.get(consumer.id, {}).get(new_state)
        own_order = ordered_at is not None and now - ordered_at < OWN_ORDER_WINDOW
        if new_state == old_state:
            if (
                consumer.is_air_conditioner
                and new_state == STATE_ON
                and new.state != old.state
                and not own_order
            ):
                # Its mode changed from outside (remote, its app, Home
                # Assistant): the user's choice, so Forced in that mode.
                _LOGGER.info(
                    "%s: mode changed to %s from outside GausSolar", consumer.name, new.state
                )
                self._log_event(now, consumer, "outside_mode")
                if self.automatic and self.engine.mode(consumer.id) is Mode.AUTO:
                    self.engine.switched_from_outside(consumer.id, True)
            return
        if own_order:
            return
        _LOGGER.info(
            "%s: relay %s switched %s from outside GausSolar", consumer.name, consumer.switch, new_state
        )
        self._log_event(now, consumer, f"outside_{new_state}")
        if self.automatic:
            # Taken as the user's choice: ON -> Forced, OFF -> Automatic.
            self.engine.switched_from_outside(consumer.id, new_state == STATE_ON)

    @callback
    def _on_heartbeat(self, now: datetime) -> None:
        self._evaluate()
        self._log_sample(dt_util.now())
        self.hass.async_create_task(self.log.async_flush())

    @callback
    def _on_deadline(self, now: datetime) -> None:
        self._timer = None
        self._evaluate()

    @callback
    def _evaluate(self) -> None:
        now = dt_util.now()
        self.production_w = total_production_w(
            [_power_reading(self.hass, e) for e in self.production_sensors]
        )
        readings = {}
        wanted_on = self.engine.relays_on
        for consumer in self.consumers:
            power = (
                to_watts(_power_reading(self.hass, consumer.power_sensor))
                if consumer.power_sensor
                else None
            )
            if (
                not self.automatic
                and power is not None
                and consumer.id in wanted_on
                and self._relay_state(consumer) != STATE_ON
            ):
                # Stopped: a load it would have on draws its nominal power
                # (an air conditioner: its reservation counts).
                power = None if consumer.is_air_conditioner else consumer.nominal_power_w
            readings[consumer.id] = LoadReading(
                power_w=power,
                internal_temp_c=_float_state(self.hass, consumer.internal_probe),
            )
        battery = _float_state(self.hass, self.battery_sensor)
        self._read_control_source()
        reset_due = self.engine.next_reset
        self._passive.add(now, self._passive_now())
        commands = self.engine.evaluate(
            _naive_local(now),
            self.production_w,
            readings,
            battery,
            self.grid_w(),
            self.circuit_readings(),
            self._passive.average(now),
        )
        if self.automatic:
            for command in commands:
                self._send(command, now)
            if reset_due is not None and self.engine.next_reset != reset_due:
                self._heaters_off_for_cool(now)
                self._update_keep_forced()  # now for the next reset's day
            self._enforce(now, {c.load_id for c in commands})
        else:
            for command in commands:
                consumer = self._consumer(command.load_id)
                _LOGGER.info(
                    "Stopped: would %s %s", _service(command).replace("_", " "), consumer.name
                )
                self._log_event(now, consumer, f"would_{_service(command)}")
        self._schedule()
        self._after_change()

    def battery_w(self) -> float | None:
        """Battery power in W, positive when discharging (None: unknown)."""
        if not self.battery_power_sensor:
            return None
        return to_watts(_power_reading(self.hass, self.battery_power_sensor))

    def _passive_now(self) -> float | None:
        """The house's own load now: production + grid + battery - what
        GausSolar's loads draw. A meter shared by several loads counts once;
        a load without a meter, or with no reading, counts as 0 only while
        its relay is off. None when anything is unknown."""
        loads: list[float | None] = []
        meters: dict[str, bool] = {}  # meter -> some load on it is on
        for consumer in self.consumers:
            on = self._relay_state(consumer) != STATE_OFF
            if consumer.power_sensor:
                meters[consumer.power_sensor] = meters.get(consumer.power_sensor, False) or on
            elif on:
                loads.append(None)
        for meter, on in meters.items():
            power = to_watts(_power_reading(self.hass, meter))
            loads.append(power if power is not None or on else 0.0)
        return passive_load_w(self.production_w, self.grid_w(), self.battery_w(), loads)

    @callback
    def _read_control_source(self) -> None:
        """Pass the control source's entities to the engine. Unavailable or
        missing = off, and the fixed reset time."""
        self.engine.set_cheap_grid(self._is_on(self.cheap_grid_entity))
        self.engine.set_stop_loads(self._is_on(self.stop_loads_entity))
        reset = self._reset_from_source()
        if reset != self._external_reset:
            _LOGGER.info("Next cycle reset from the control source: %s", reset)
            self._external_reset = reset
            self.engine.set_external_reset(reset)
            self._update_keep_forced()  # the reset's day may have changed

    def _is_on(self, entity_id: str | None) -> bool:
        if not entity_id:
            return False
        state = self.hass.states.get(entity_id)
        return state is not None and state.state == STATE_ON

    def _reset_from_source(self) -> datetime | None:
        if not self.reset_entity:
            return None
        state = self.hass.states.get(self.reset_entity)
        moment = dt_util.parse_datetime(state.state) if state else None
        if moment is None or moment.tzinfo is None:
            return None
        return _naive_local(moment)

    @callback
    def _after_change(self) -> None:
        """Save what must survive a restart, if it changed; refresh entities."""
        if (
            self.engine.discharged_load_ids != self._saved_discharged
            or self.engine.modes != self._saved_modes
            or self.engine.forced_temper_phases != self._saved_phases
        ):
            self.hass.async_create_task(self._save())
        self._notify()

    def start_countdown(self) -> tuple[str, float] | None:
        """The consumer counting down to its start, or a paused Forced one
        counting down to coming back, and the seconds left."""
        countdown = self.engine.start_countdown or self.engine.resume_countdown
        if countdown is None:
            return None
        load_id, at = countdown
        left = (at - _naive_local(dt_util.now())).total_seconds()
        return load_id, max(0.0, left)

    @callback
    def _notify(self) -> None:
        for listener in self._listeners:
            listener()
        async_dispatcher_send(self.hass, SIGNAL_UPDATE)

    def _schedule(self) -> None:
        if self._timer:
            self._timer()
            self._timer = None
        deadline = self.engine.next_check_at()
        if deadline is not None:
            # Never at or before now: it would fire at once, again and again.
            at = max(_aware(deadline), dt_util.now() + _MIN_RECHECK)
            self._timer = async_track_point_in_time(self.hass, self._on_deadline, at)

    # -- relays ------------------------------------------------------------

    def _consumer(self, load_id: str) -> Consumer:
        return next(c for c in self.consumers if c.id == load_id)

    def _relay_state(self, consumer: Consumer) -> str | None:
        """STATE_ON / STATE_OFF, or another state (unavailable) or None."""
        state = self.hass.states.get(consumer.switch)
        return _on_off(consumer, state.state) if state else None

    def _send(self, command: Command, now: datetime) -> None:
        consumer = self._consumer(command.load_id)
        service = _service(command)
        _LOGGER.info("%s: %s (%s)", consumer.name, service, consumer.switch)
        self._log_event(now, consumer, service)
        self._last_enforced[consumer.id] = now
        self.hass.async_create_task(self._call(consumer, service))

    def _enforce(self, now: datetime, just_sent: set[str]) -> None:
        """Put back any relay that is not as the engine decided."""
        active = self.engine.relays_on
        for consumer in self.consumers:
            if consumer.id in just_sent or consumer.switch in self._held:
                continue
            state = self._relay_state(consumer)
            if state not in (STATE_ON, STATE_OFF):
                continue  # Unavailable: nothing to correct now.
            wanted = STATE_ON if consumer.id in active else STATE_OFF
            if state == wanted:
                continue
            last = self._last_enforced.get(consumer.id)
            if last is not None and now - last < ENFORCE_INTERVAL:
                continue
            service = SERVICE_TURN_ON if wanted == STATE_ON else SERVICE_TURN_OFF
            _LOGGER.warning(
                "%s: relay %s is %s but GausSolar decided %s; correcting",
                consumer.name,
                consumer.switch,
                state,
                wanted,
            )
            self._last_enforced[consumer.id] = now
            self.hass.async_create_task(self._call(consumer, service))

    async def _call(self, consumer: Consumer, service: str) -> None:
        state = STATE_ON if service == SERVICE_TURN_ON else STATE_OFF
        self._ordered.setdefault(consumer.id, {})[state] = dt_util.now()
        try:
            if consumer.is_air_conditioner:
                # Its thermostat: on in the mode chosen in the panel, or off.
                hvac_mode = self.ac_mode_of(consumer) if state == STATE_ON else "off"
                await self.hass.services.async_call(
                    "climate",
                    "set_hvac_mode",
                    {ATTR_ENTITY_ID: consumer.switch, "hvac_mode": hvac_mode},
                    blocking=True,
                )
                return
            await self.hass.services.async_call(
                "switch", service, {ATTR_ENTITY_ID: consumer.switch}, blocking=True
            )
        except Exception:  # noqa: BLE001 - a failing relay must not stop the rest
            _LOGGER.exception("%s: could not %s %s", consumer.name, service, consumer.switch)

    # -- for entities ------------------------------------------------------

    @callback
    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    def state_of(self, consumer_id: str) -> LoadState:
        return self.engine.load_state(consumer_id)

    def mode_of(self, consumer_id: str) -> Mode:
        return self.engine.mode(consumer_id)

    def relay_on(self, consumer_id: str) -> bool:
        """Whether the relay really is on now."""
        return self._relay_state(self._consumer(consumer_id)) == STATE_ON

    def temperature(self, entity_id: str | None) -> float | None:
        return _float_state(self.hass, entity_id)

    def power(self, consumer: Consumer) -> float | None:
        """Measured power in W (None without a meter or a valid reading)."""
        if not consumer.power_sensor:
            return None
        return to_watts(_power_reading(self.hass, consumer.power_sensor))

    def grid_w(self) -> float | None:
        """Power drawn from the grid in W (None: no meter or no reading)."""
        if not self.grid_sensor:
            return None
        drawn = to_watts(_power_reading(self.hass, self.grid_sensor))
        if not self.grid_export_sensor or drawn is None:
            return drawn
        sent = to_watts(_power_reading(self.hass, self.grid_export_sensor))
        return None if sent is None else drawn - sent

    @property
    def battery_max_loads(self) -> int | None:
        return self.engine.battery_max_loads

    def target_of(self, consumer: Consumer) -> float:
        return self.targets.get(consumer.id, consumer.max_room_temp_c)

    @callback
    def set_mode(self, consumer_id: str, mode: Mode) -> None:
        """Manual mode chosen by the user (thermostat or mode selector)."""
        if not self.automatic:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="stopped"
            )
        consumer = self._consumer(consumer_id)
        _LOGGER.info("%s: mode %s", consumer.name, mode.value)
        now = dt_util.now()
        commands = self.engine.set_mode(consumer_id, mode)
        for command in commands:
            self._send(command, now)
        # Forced + Templar decides on the next evaluation (heat or rest).
        self._evaluate()

    @callback
    def set_purpose(self, consumer_id: str, temper_range: str | None) -> None:
        """Charge (None) or Templar in one of the range slots, from the panel.

        Raises ValueError for a consumer that cannot temper or an unknown
        range. Works also while stopped (no relay is touched then).
        """
        consumer = self._consumer(consumer_id)
        if temper_range is not None:
            if not consumer.can_temper:
                raise ValueError(f"{consumer.name} cannot temper")
            range_id = temper_range_id(temper_range)
            if range_id is None:
                raise ValueError(f"unknown Templar range {temper_range}")
            temper_range = range_id
            self.purposes[consumer_id] = temper_range
        else:
            self.purposes.pop(consumer_id, None)
        _LOGGER.info("%s: %s", consumer.name, f"Templar {temper_range}" if temper_range else "Charge")
        kwargs = self._purpose_kwargs(consumer)
        commands = self.engine.set_purpose(
            consumer_id,
            kwargs.get("purpose", Purpose.CHARGE),
            kwargs.get("temper_target_c"),
            kwargs.get("temper_min_c"),
        )
        if self.automatic:
            now = dt_util.now()
            for command in commands:
                self._send(command, now)
        self.hass.async_create_task(self._save())
        self._evaluate()

    @callback
    def save_settings(self, values: dict[str, Any]) -> bool:
        """New settings from the panel. Raises SettingsError for a bad value.

        Stored in the entry (the base load in its data, the rest in its
        options), which reloads GausSolar: loads that are ON stay ON.
        Returns False when nothing changed.
        """
        new = Settings.from_dict(values, self.settings)
        if new == self.settings:
            return False
        _LOGGER.info("Settings changed: %s", new)
        return self.hass.config_entries.async_update_entry(
            self.entry,
            data={**self.entry.data, CONF_BASE_LOAD_W: new.base_load_w},
            options=new.options(),
        )

    def room_temperature(self, consumer: Consumer) -> float | None:
        """Room probe, or for an air conditioner its thermostat's reading."""
        if consumer.is_air_conditioner:
            return self.ac_reading(consumer)[0]
        return _float_state(self.hass, consumer.room_probe)

    def ac_mode_of(self, consumer: Consumer) -> str:
        """Mode an air conditioner is switched on in ("heat" or "cool")."""
        return self.ac_modes.get(consumer.id, self.season)

    def ac_modes_offered(self, consumer: Consumer) -> list[str]:
        """The AC_MODES its thermostat has (all of them if unknown)."""
        state = self.hass.states.get(consumer.switch)
        modes = state.attributes.get("hvac_modes") if state else None
        if not modes:
            return list(AC_MODES)
        return [mode for mode in AC_MODES if mode in modes]

    def ac_reading(self, consumer: Consumer) -> tuple[float | None, float | None]:
        """Room temperature and setpoint, from the air conditioner's thermostat."""
        state = self.hass.states.get(consumer.switch)
        if state is None:
            return None, None

        def number(key: str) -> float | None:
            try:
                return float(state.attributes.get(key))
            except (TypeError, ValueError):
                return None

        return number("current_temperature"), number("temperature")

    @callback
    def set_ac_mode(self, consumer_id: str, mode: str) -> None:
        """Heat or Cool for an air conditioner, from the panel.

        Raises ValueError for a consumer that is not an air conditioner or a
        mode its thermostat does not have. If GausSolar has it on now, the
        new mode is sent at once (no off/on).
        """
        consumer = self._consumer(consumer_id)
        if not consumer.is_air_conditioner:
            raise ValueError(f"{consumer.name} is not an air conditioner")
        if mode not in self.ac_modes_offered(consumer):
            raise ValueError(f"{consumer.name} has no mode {mode}")
        self.ac_modes[consumer_id] = mode
        _LOGGER.info("%s: air conditioner mode %s", consumer.name, mode)
        if self.automatic and consumer_id in self.engine.relays_on:
            if self._relay_state(consumer) == STATE_ON:
                self.hass.async_create_task(self._call(consumer, SERVICE_TURN_ON))
        self.hass.async_create_task(self._save())
        self._notify()

    @callback
    def set_season(self, season: str) -> None:
        """Heat or Cool for the whole installation, from the panel.

        Every air conditioner goes to that mode (sent at once if it is on).
        Cool: every storage heater to Off. Heat: storage heaters in Off back
        to Automatic. Resistive loads are left alone.
        """
        if season not in SEASONS:
            raise ValueError(f"unknown season {season}")
        self.season = season
        _LOGGER.info("GausSolar: season %s", season)
        now = dt_util.now()
        for consumer in self.consumers:
            if consumer.is_air_conditioner:
                if season not in self.ac_modes_offered(consumer):
                    continue
                self.ac_modes[consumer.id] = season
                if self._relay_state(consumer) == STATE_ON and (
                    consumer.id in self.engine.relays_on
                ):
                    self.hass.async_create_task(self._call(consumer, SERVICE_TURN_ON))
            elif consumer.is_storage_heater and self.automatic:
                if season == SEASON_COOL:
                    mode = Mode.OFF
                elif self.engine.mode(consumer.id) is Mode.OFF:
                    mode = Mode.AUTO
                else:
                    continue
                for command in self.engine.set_mode(consumer.id, mode):
                    self._send(command, now)
        self.hass.async_create_task(self._save())
        self._evaluate()

    def _heaters_off_for_cool(self, now: datetime) -> None:
        """In Cool, storage heaters in Automatic go to Off (after the cycle
        reset, or when GausSolar is switched to Automatic)."""
        if self.season != SEASON_COOL or not self.automatic:
            return
        for consumer in self.consumers:
            if consumer.is_storage_heater and self.engine.mode(consumer.id) is Mode.AUTO:
                for command in self.engine.set_mode(consumer.id, Mode.OFF):
                    self._send(command, now)

    def _apply_order(self, order: list[str]) -> None:
        self.engine.reorder(order)
        by_id = {c.id: c for c in self.consumers}
        self.consumers = [by_id[i] for i in order]

    @callback
    def reorder(self, order: list[str]) -> None:
        """New priority order from the panel (raises ValueError if invalid)."""
        self._apply_order(list(order))
        _LOGGER.info("New priority order: %s", ", ".join(c.name for c in self.consumers))
        self.hass.async_create_task(self._save())
        self._evaluate()

    @callback
    def set_target(self, consumer_id: str, target_c: float) -> None:
        """Thermostat setpoint of a storage heater (informative, not a limit)."""
        self.targets[consumer_id] = target_c
        self.hass.async_create_task(self._save())
        self._notify()

    def relay_wanted_on(self, consumer_id: str) -> bool:
        """Whether GausSolar wants (or, stopped, would want) the relay on."""
        return consumer_id in self.engine.relays_on

    @callback
    def hold_relay(self, switch: str) -> Callable[[], None]:
        """Leave a relay alone while the consumer form measures it."""
        self._held.add(switch)

        @callback
        def release() -> None:
            self._held.discard(switch)
            self._last_enforced.clear()
            self._evaluate()

        return release

    # -- automatic / stop --------------------------------------------------

    async def async_set_automatic(self, automatic: bool) -> None:
        """Automatic: GausSolar takes the relays. Off: emergency stop."""
        if automatic == self.automatic:
            return
        self.automatic = automatic
        self.engine = self._new_engine()  # Modes back to Auto, timers afresh.
        self._last_enforced.clear()
        now = dt_util.now()
        if automatic:
            _LOGGER.info("GausSolar: Automatic")
            for consumer in self.consumers:
                if self._relay_state(consumer) == STATE_ON:
                    _LOGGER.info("%s was switched on by hand: now Forced", consumer.name)
                    self.engine.switched_from_outside(consumer.id, True)
                    self._log_event(now, consumer, "forced_on_resume")
            self._heaters_off_for_cool(now)
        else:
            _LOGGER.warning("GausSolar: STOP, switching every relay off")
            for consumer in self.consumers:
                self._log_event(now, consumer, "stop")
            await asyncio.gather(
                *(self._call(c, SERVICE_TURN_OFF) for c in self.consumers)
            )
        await self._save()
        self._evaluate()

    # -- data log ----------------------------------------------------------

    def _common(self) -> dict[str, Any]:
        return {
            "automatic": self.automatic,
            "production_w": self.production_w,
            "battery_pct": _float_state(self.hass, self.battery_sensor),
            "grid_w": self.grid_w(),
            "committed_w": self.engine.committed_power_w,
            "battery_w": self.battery_w(),
            "passive_w": self._passive.average(dt_util.now()),
            "base_load_w": self.engine.base_load_w,
            "cheap_grid": self.engine.cheap_grid,
            "stopped_for_peak": self.engine.stopped_for_peak,
        }

    def _log_event(self, now: datetime, consumer: Consumer, event: str) -> None:
        self.log.add(now, **self._common(), consumer=consumer.name, event=event)

    def _log_sample(self, now: datetime) -> None:
        common = self._common()
        for consumer in self.consumers:
            self.log.add(
                now,
                **common,
                consumer=consumer.name,
                relay=self._relay_state(consumer),
                gaussolar_wants=STATE_ON if self.relay_wanted_on(consumer.id) else STATE_OFF,
                state=self.state_of(consumer.id).value,
                mode=self.mode_of(consumer.id).value,
                power_w=self.power(consumer),
                internal_c=_float_state(self.hass, consumer.internal_probe),
                room_c=self.room_temperature(consumer),
            )


def _service(command: Command) -> str:
    return SERVICE_TURN_ON if command.action is Action.TURN_ON else SERVICE_TURN_OFF


def _load_settings(entry: ConfigEntry) -> Settings:
    """Stored settings; invalid stored values fall back to the defaults."""
    base = Settings(base_load_w=float(entry.data[CONF_BASE_LOAD_W]))
    try:
        return Settings.from_dict(dict(entry.options), base)
    except SettingsError as err:
        _LOGGER.warning("Invalid stored setting, using the defaults: %s", err)
        return base


def _on_off(consumer: Consumer, state: str) -> str:
    """A relay's state as is; an air conditioner's thermostat is ON in any
    mode but "off" (unavailable and unknown stay as they are)."""
    if not consumer.is_air_conditioner or state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return state
    return STATE_OFF if state == "off" else STATE_ON
