"""Glue between Home Assistant and the decision engine.

Reads the configured sensors, feeds the engine, sends its relay commands and
keeps each relay as the engine decided (single arbiter). Event-driven: it
evaluates on every state change of a sensor or relay it uses and at the
engine's next deadline; a slow 1-minute heartbeat only re-checks the relays.

On start every managed relay that is ON is switched off and loads start
again from WAITING, except those saved as DISCHARGED before the restart
(until the cycle reset that was due when they were saved).
"""

from __future__ import annotations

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
)
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.event import (
    async_track_point_in_time,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_BASE_LOAD_W,
    CONF_BATTERY_SENSOR,
    CONF_CUTOFF_PCT,
    CONF_INTERNAL_TEMP_SENSOR,
    CONF_NOMINAL_POWER_W,
    CONF_POWER_SENSOR,
    CONF_PRODUCTION_SENSORS,
    CONF_SWITCH,
    DEFAULT_CUTOFF_PCT,
    DOMAIN,
    SUBENTRY_CONSUMER,
)
from .engine import (
    Action,
    Command,
    Engine,
    GlobalConfig,
    LoadConfig,
    LoadReading,
    LoadState,
    PowerReading,
    to_watts,
    total_production_w,
)

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
# The arbiter re-sends a relay order at most this often per relay.
ENFORCE_INTERVAL = timedelta(minutes=1)
HEARTBEAT = timedelta(minutes=1)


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
        self.switch: str = data[CONF_SWITCH]
        self.power_sensor: str | None = data.get(CONF_POWER_SENSOR)
        self.internal_probe: str | None = data.get(CONF_INTERNAL_TEMP_SENSOR)
        self.nominal_power_w: float = data[CONF_NOMINAL_POWER_W]
        self.cutoff_ratio: float = (
            data.get(CONF_CUTOFF_PCT, DEFAULT_CUTOFF_PCT) / 100
        )


class GausSolarManager:
    """Single arbiter for every relay of one GausSolar entry."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        data = entry.data
        self.production_sensors: list[str] = list(data[CONF_PRODUCTION_SENSORS])
        self.battery_sensor: str | None = data.get(CONF_BATTERY_SENSOR)
        # Priority: order in which consumers were added (until the panel).
        self.consumers: list[Consumer] = [
            Consumer(sub.subentry_id, sub.title, dict(sub.data))
            for sub in entry.subentries.values()
            if sub.subentry_type == SUBENTRY_CONSUMER
        ]
        self.engine = Engine(
            GlobalConfig(
                base_load_w=data[CONF_BASE_LOAD_W],
                has_battery_sensor=self.battery_sensor is not None,
            ),
            [
                LoadConfig(
                    load_id=c.id,
                    nominal_power_w=c.nominal_power_w,
                    priority=n,
                    has_power_meter=c.power_sensor is not None,
                    cutoff_ratio=c.cutoff_ratio,
                )
                for n, c in enumerate(self.consumers)
            ],
        )
        self.production_w: float | None = None
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}"
        )
        self._saved_discharged: frozenset[str] = frozenset()
        self._last_enforced: dict[str, datetime] = {}
        self._unsubs: list[CALLBACK_TYPE] = []
        self._timer: CALLBACK_TYPE | None = None
        self._listeners: list[Callable[[], None]] = []

    # -- life cycle -----------------------------------------------------------

    async def async_start(self) -> None:
        await self._restore()
        for consumer in self.consumers:
            if self._relay_state(consumer) == STATE_ON:
                _LOGGER.info("Start: switching off %s (%s)", consumer.name, consumer.switch)
                await self._call(consumer, SERVICE_TURN_OFF)
        watched = set(self.production_sensors)
        if self.battery_sensor:
            watched.add(self.battery_sensor)
        for consumer in self.consumers:
            watched.add(consumer.switch)
            for entity_id in (consumer.power_sensor, consumer.internal_probe):
                if entity_id:
                    watched.add(entity_id)
        self._unsubs.append(
            async_track_state_change_event(self.hass, sorted(watched), self._on_change)
        )
        self._unsubs.append(
            async_track_time_interval(self.hass, self._on_heartbeat, HEARTBEAT)
        )
        self._evaluate()

    async def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self._timer:
            self._timer()
            self._timer = None
        await self._save()

    # -- persistence -------------------------------------------------------

    async def _restore(self) -> None:
        saved = await self._store.async_load()
        if not saved:
            return
        until = dt_util.parse_datetime(saved.get("discharged_until") or "")
        if until is None or dt_util.now() >= until:
            return  # The cycle reset has passed since they were saved.
        self.engine.restore_discharged(saved.get("discharged", []))
        self._saved_discharged = self.engine.discharged_load_ids

    async def _save(self) -> None:
        discharged = self.engine.discharged_load_ids
        next_reset = self.engine.next_reset
        await self._store.async_save(
            {
                "discharged": sorted(discharged),
                "discharged_until": (
                    _aware(next_reset).isoformat() if next_reset else None
                ),
            }
        )
        self._saved_discharged = discharged

    # -- evaluation --------------------------------------------------------

    @callback
    def _on_change(self, event: Event) -> None:
        self._evaluate()

    @callback
    def _on_heartbeat(self, now: datetime) -> None:
        self._evaluate()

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
        for consumer in self.consumers:
            power = (
                to_watts(_power_reading(self.hass, consumer.power_sensor))
                if consumer.power_sensor
                else None
            )
            readings[consumer.id] = LoadReading(
                power_w=power,
                internal_temp_c=_float_state(self.hass, consumer.internal_probe),
            )
        battery = _float_state(self.hass, self.battery_sensor)
        commands = self.engine.evaluate(
            _naive_local(now), self.production_w, readings, battery
        )
        for command in commands:
            self._send(command, now)
        self._enforce(now, {c.load_id for c in commands})
        self._schedule()
        if self.engine.discharged_load_ids != self._saved_discharged:
            self._saved_discharged = self.engine.discharged_load_ids
            self.hass.async_create_task(self._save())
        for listener in self._listeners:
            listener()

    def _schedule(self) -> None:
        if self._timer:
            self._timer()
            self._timer = None
        deadline = self.engine.next_check_at()
        if deadline is not None:
            self._timer = async_track_point_in_time(
                self.hass, self._on_deadline, _aware(deadline)
            )

    # -- relays ------------------------------------------------------------

    def _consumer(self, load_id: str) -> Consumer:
        return next(c for c in self.consumers if c.id == load_id)

    def _relay_state(self, consumer: Consumer) -> str | None:
        state = self.hass.states.get(consumer.switch)
        return state.state if state else None

    def _send(self, command: Command, now: datetime) -> None:
        consumer = self._consumer(command.load_id)
        service = SERVICE_TURN_ON if command.action is Action.TURN_ON else SERVICE_TURN_OFF
        _LOGGER.info("%s: %s (%s)", consumer.name, service, consumer.switch)
        self._last_enforced[consumer.id] = now
        self.hass.async_create_task(self._call(consumer, service))

    def _enforce(self, now: datetime, just_sent: set[str]) -> None:
        """Put back any relay that is not as the engine decided."""
        active = set(self.engine.active_load_ids)
        for consumer in self.consumers:
            if consumer.id in just_sent:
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
        try:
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
