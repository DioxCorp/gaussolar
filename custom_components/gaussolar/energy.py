"""Energy dashboard: each consumer becomes an individual device.

For a consumer with its own meter, the kWh counter of that same meter
(same device, same channel) is used. Entities of other integrations are
never changed: a counter that is disabled is not enabled here; the
consumer gets an estimate instead, and a repair issue tells the user which
counters they can enable. A consumer without a meter of its own (none, or
one shared with other consumers) gets an estimated counter: nominal power
times the time its relay is on (see sensor.ConsumerEnergySensor).

The indoor units of a multisplit share one meter (a clamp on the outdoor
unit): its counter is added once, for all of them, named after them all.

Each circuit (the meter on a line feeding several consumers) is added too,
with its own kWh counter, and the consumers on it are put inside it
("upstream" device in the dashboard), so both say the same.

Only entries added by GausSolar are ever changed or removed; an entry the
user added, or removed by hand, is left alone. The energy preferences are
not an API meant for integrations: any failure is logged and skipped.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from collections.abc import Awaitable, Callable, Iterable, Mapping
from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.const import UnitOfEnergy
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_track_entity_registry_updated_event
from homeassistant.helpers.storage import Store

from .const import (
    AC_MULTISPLIT,
    CONF_ENERGY_DASHBOARD,
    CURRENT_UNITS,
    DOMAIN,
    POWER_UNITS,
)

ISSUE_DISABLED_COUNTERS = "disabled_counters"

if TYPE_CHECKING:
    from .manager import Circuit, Consumer, GausSolarManager

_LOGGER = logging.getLogger(__name__)

ENERGY_KEY = "energy"
STORAGE_VERSION = 1
ENERGY_UNITS = {unit.value for unit in UnitOfEnergy}
# Tokens of a counter of energy sent back (returned), never consumption;
# also in Spanish, as entity ids are made from translated names.
_RETURNED = {
    "ret", "returned", "return", "export", "exported",
    "retorno", "devuelta", "devuelto", "vertida", "vertido", "exportada", "exportado",
}
_TOKEN = re.compile(r"[^a-z0-9]+")


def _tokens(text: str | None) -> set[str]:
    return {t for t in _TOKEN.split((text or "").lower()) if t}


def _is_counter(entry: er.RegistryEntry) -> bool:
    device_class = entry.device_class or entry.original_device_class
    if device_class != SensorDeviceClass.ENERGY:
        return False
    if entry.unit_of_measurement and entry.unit_of_measurement not in ENERGY_UNITS:
        return False
    words = _tokens(entry.unique_id) | _tokens(entry.original_name) | _tokens(entry.entity_id)
    return not words & _RETURNED


def find_counter(hass: HomeAssistant, power_sensor: str) -> er.RegistryEntry | None:
    """The kWh counter of the same meter and channel as the power sensor.

    Channels are told apart by the unique id (for example "switch:0" or
    phase "a"): the counter sharing most of its words with the power
    sensor wins. A tie means it cannot be told: None.
    """
    registry = er.async_get(hass)
    power = registry.async_get(power_sensor)
    if power is None or power.device_id is None:
        return None
    candidates = [
        e
        for e in er.async_entries_for_device(
            registry, power.device_id, include_disabled_entities=True
        )
        if e.domain == "sensor" and _is_counter(e)
    ]
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]
    words = _tokens(power.unique_id)
    scored = sorted(
        ((len(words & _tokens(e.unique_id)), e) for e in candidates),
        key=lambda pair: pair[0],
        reverse=True,
    )
    if scored[0][0] == scored[1][0]:
        return None
    return scored[0][1]


def _shared_meters(manager: GausSolarManager) -> set[str]:
    """Meters shared by several consumers, other than a multisplit's."""
    count = Counter(c.power_sensor for c in manager.consumers if c.power_sensor)
    return {
        sensor
        for sensor, n in count.items()
        if n > 1 and not _is_multisplit_meter(manager, sensor)
    }


def _sharing(manager: GausSolarManager, power_sensor: str) -> list[Consumer]:
    return [c for c in manager.consumers if c.power_sensor == power_sensor]


def _is_multisplit_meter(manager: GausSolarManager, power_sensor: str) -> bool:
    """Only the units of one multisplit use it."""
    return all(
        c.is_air_conditioner and c.ac_system == AC_MULTISPLIT
        for c in _sharing(manager, power_sensor)
    )


def meter_counter(
    hass: HomeAssistant, manager: GausSolarManager, consumer: Consumer
) -> er.RegistryEntry | None:
    """The consumer's kWh counter (a multisplit's: shared by its units), or
    None if it needs an estimate."""
    if not consumer.power_sensor or consumer.power_sensor in _shared_meters(manager):
        return None
    counter = find_counter(hass, consumer.power_sensor)
    if counter is None or counter.disabled_by is not None:
        return None  # Disabled: never enabled here (see disabled_counters).
    return counter


def needs_estimate(
    hass: HomeAssistant, manager: GausSolarManager, consumer: Consumer
) -> bool:
    return meter_counter(hass, manager, consumer) is None


def _store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.energy.{entry_id}")


def unit_of(hass: HomeAssistant, entity_id: str) -> str | None:
    """Unit of a sensor: from the registry (kept while it is unavailable)
    or, failing that, its state."""
    entry = er.async_get(hass).async_get(entity_id)
    if entry is not None and entry.unit_of_measurement:
        return entry.unit_of_measurement
    state = hass.states.get(entity_id)
    return state.attributes.get("unit_of_measurement") if state else None


def circuit_counter(hass: HomeAssistant, circuit: Circuit) -> er.RegistryEntry | None:
    """The kWh counter of a circuit's meter (same device and channel), or
    None if it has none (it is not added to the dashboard then)."""
    counter = find_counter(hass, circuit.sensor)
    if counter is None or counter.disabled_by is not None:
        return None
    return counter


def disabled_counters(hass: HomeAssistant, manager: GausSolarManager) -> list[str]:
    """Energy counters of the meters GausSolar uses that came disabled by
    their integration: the user may enable them (GausSolar does not)."""
    found: list[str] = []
    sensors = [c.sensor for c in manager.circuits] + [
        c.power_sensor
        for c in manager.consumers
        if c.power_sensor and c.power_sensor not in _shared_meters(manager)
    ]
    for sensor in dict.fromkeys(sensors):
        counter = find_counter(hass, sensor)
        if (
            counter is not None
            and counter.disabled_by is er.RegistryEntryDisabler.INTEGRATION
            and counter.entity_id not in found
        ):
            found.append(counter.entity_id)
    return found


def _update_issue(hass: HomeAssistant, manager: GausSolarManager) -> None:
    """A repair issue listing the counters worth enabling (none: removed)."""
    counters = disabled_counters(hass, manager)
    if not counters:
        ir.async_delete_issue(hass, DOMAIN, ISSUE_DISABLED_COUNTERS)
        return
    ir.async_create_issue(
        hass,
        DOMAIN,
        ISSUE_DISABLED_COUNTERS,
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=ISSUE_DISABLED_COUNTERS,
        translation_placeholders={"entities": "\n".join(f"- {c}" for c in counters)},
    )


@callback
def async_watch_counters(
    hass: HomeAssistant, manager: GausSolarManager
) -> Callable[[], None]:
    """When the user enables one of the listed counters, reload GausSolar,
    so it is used instead of the estimate and the issue goes away. (Home
    Assistant reloads the counter's own integration, not GausSolar.)"""
    if "energy" not in hass.config.components or not manager.entry.data.get(
        CONF_ENERGY_DASHBOARD, True
    ):
        return lambda: None
    counters = disabled_counters(hass, manager)
    if not counters:
        return lambda: None

    @callback
    def changed(event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        if event.data["action"] != "update" or "disabled_by" not in event.data.get(
            "changes", {}
        ):
            return
        counter = er.async_get(hass).async_get(event.data["entity_id"])
        if counter is not None and counter.disabled_by is None:
            hass.config_entries.async_schedule_reload(manager.entry.entry_id)

    return async_track_entity_registry_updated_event(hass, counters, changed)


def consumer_parent(hass: HomeAssistant, manager: GausSolarManager, consumer: Consumer) -> str | None:
    """The dashboard device (kWh counter) a consumer goes inside: its
    circuit's; without a circuit, what it was put in before circuits."""
    if consumer.circuit is None:
        return consumer.energy_parent
    circuit = next((c for c in manager.circuits if c.id == consumer.circuit), None)
    counter = circuit_counter(hass, circuit) if circuit else None
    return counter.entity_id if counter else None


def _wanted(hass: HomeAssistant, manager: GausSolarManager) -> dict[str, dict[str, Any]]:
    """Per circuit, then per consumer (or multisplit): the entry GausSolar
    wants in the energy dashboard. Circuits first: consumers go inside."""
    registry = er.async_get(hass)
    wanted: dict[str, dict[str, Any]] = {}
    for circuit in manager.circuits:
        counter = circuit_counter(hass, circuit)
        if counter is None:
            _LOGGER.info("Circuit %s: its meter has no energy counter, not in the energy dashboard", circuit.name)
            continue
        wanted[f"circuit:{circuit.id}"] = {
            "stat": counter.entity_id,
            "rate": circuit.sensor if unit_of(hass, circuit.sensor) in POWER_UNITS else None,
            "name": circuit.name,
            "parent": None,
        }
    for consumer in manager.consumers:
        counter = meter_counter(hass, manager, consumer)
        rate = None
        key, name = consumer.id, consumer.name
        parent = consumer_parent(hass, manager, consumer)
        if counter is not None and consumer.power_sensor:
            units = _sharing(manager, consumer.power_sensor)
            if len(units) > 1:
                if units[0] is not consumer:
                    continue  # Added once, with the first unit.
                key = f"{AC_MULTISPLIT}:{consumer.power_sensor}"
                name = " + ".join(unit.name for unit in units)
                parent = next(
                    (p for u in units if (p := consumer_parent(hass, manager, u))), None
                )
        if counter is not None:
            stat = counter.entity_id
            rate = consumer.power_sensor
        else:
            stat = registry.async_get_entity_id(
                "sensor", DOMAIN, f"{consumer.id}_{ENERGY_KEY}"
            )
            if stat is None:
                continue
        wanted[key] = {
            "stat": stat,
            "rate": rate,
            "name": name,
            "parent": parent,
        }
    return wanted


async def async_sync(hass: HomeAssistant, manager: GausSolarManager) -> None:
    """Add, update or remove GausSolar's entries in the energy dashboard
    (only if the user chose so in the form; otherwise take out the ones it
    added before)."""
    if "energy" not in hass.config.components:
        return
    if not manager.entry.data.get(CONF_ENERGY_DASHBOARD, True):
        ir.async_delete_issue(hass, DOMAIN, ISSUE_DISABLED_COUNTERS)
        await async_remove_all(hass, manager.entry.entry_id)
        return
    _update_issue(hass, manager)
    try:
        await _async_sync(hass, manager)
    except Exception:  # noqa: BLE001 - never let this stop GausSolar
        _LOGGER.warning(
            "Could not update the energy dashboard; add the consumers by hand",
            exc_info=True,
        )


async def _async_sync(hass: HomeAssistant, manager: GausSolarManager) -> None:
    from homeassistant.components.energy.data import async_get_manager

    energy = await async_get_manager(hass)
    devices: list[dict[str, Any]] = [
        dict(d) for d in ((energy.data or {}).get("device_consumption") or [])
    ]
    store = _store(hass, manager.entry.entry_id)
    records: dict[str, dict[str, Any]] = (await store.async_load() or {}).get(
        "consumers", {}
    )
    wanted = _wanted(hass, manager)
    changed = False

    for consumer_id, record in list(records.items()):
        want = wanted.get(consumer_id)
        same = want is not None and all(
            want[key] == record.get(key) for key in ("stat", "rate", "name", "parent")
        )
        if same:
            continue
        if record.get("added"):
            before = len(devices)
            devices = [d for d in devices if d.get("stat_consumption") != record["stat"]]
            changed |= len(devices) != before
        del records[consumer_id]

    present = {d.get("stat_consumption") for d in devices}
    for consumer_id, want in wanted.items():
        if consumer_id in records:
            continue
        added = want["stat"] not in present
        if added:
            device: dict[str, Any] = {
                "stat_consumption": want["stat"],
                "name": want["name"],
            }
            if want["rate"]:
                device["stat_rate"] = want["rate"]
            parent = want["parent"] if want["parent"] != want["stat"] else None
            if parent and parent in present:
                device["included_in_stat"] = parent
            elif parent:
                _LOGGER.warning(
                    "%s: %s is not an individual device in the energy "
                    "dashboard, so it cannot contain it",
                    want["name"],
                    parent,
                )
            devices.append(device)
            present.add(want["stat"])
            changed = True
            _LOGGER.info("%s: added to the energy dashboard", want["name"])
        records[consumer_id] = {**want, "added": added}

    if changed:
        await energy.async_update({"device_consumption": devices})
    await store.async_save({"consumers": records})


async def async_remove_all(hass: HomeAssistant, entry_id: str) -> None:
    """GausSolar removed: take out the entries it added."""
    store = _store(hass, entry_id)
    try:
        records = (await store.async_load() or {}).get("consumers", {})
        added = {r["stat"] for r in records.values() if r.get("added")}
        if added and "energy" in hass.config.components:
            from homeassistant.components.energy.data import async_get_manager

            energy = await async_get_manager(hass)
            devices = (energy.data or {}).get("device_consumption") or []
            kept = [d for d in devices if d.get("stat_consumption") not in added]
            if len(kept) != len(devices):
                await energy.async_update({"device_consumption": kept})
    except Exception:  # noqa: BLE001
        _LOGGER.warning("Could not clean the energy dashboard", exc_info=True)
    await store.async_remove()


# --- Circuits (devices holding others in the dashboard) ---------------------


async def async_devices(hass: HomeAssistant) -> list[dict[str, Any]]:
    """The dashboard's individual devices (empty without Energy)."""
    if "energy" not in hass.config.components:
        return []
    from homeassistant.components.energy.data import async_get_manager

    energy = await async_get_manager(hass)
    return [dict(d) for d in ((energy.data or {}).get("device_consumption") or [])]


def _pick(candidates: list[er.RegistryEntry], words: set[str]) -> str | None:
    """One sensor of the device: the only one, or the one sharing most
    words with the counter (another channel otherwise). A tie: None."""
    if len(candidates) == 1:
        return candidates[0].entity_id
    scored = sorted(
        ((len(words & _tokens(e.unique_id)), e) for e in candidates),
        key=lambda pair: pair[0],
        reverse=True,
    )
    if not scored or scored[0][0] == scored[1][0]:
        return None
    return scored[0][1].entity_id


def meter_sensors(
    hass: HomeAssistant, sensor: str
) -> tuple[str | None, str | None, str | None]:
    """How a circuit's meter is read: (current A, power W, voltage V).

    The sensor chosen is its current or its power; the voltage, if any, is
    the one of the same meter and channel."""
    unit = unit_of(hass, sensor)
    current = sensor if unit in CURRENT_UNITS else None
    power = sensor if current is None else None
    registry = er.async_get(hass)
    entry = registry.async_get(sensor)
    if entry is None or entry.device_id is None:
        return current, power, None
    voltages = [
        e
        for e in er.async_entries_for_device(registry, entry.device_id)
        if e.domain == "sensor"
        and (e.device_class or e.original_device_class) == SensorDeviceClass.VOLTAGE
        and e.unit_of_measurement == "V"
    ]
    return current, power, _pick(voltages, _tokens(entry.unique_id))


# --- Sources: solar, grid and battery sensors of the dashboard --------------


def sources_from_prefs(sources: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """The live sensors the dashboard uses: solar power (all inverters),
    grid power (positive = from the grid), battery state of charge and
    battery power (positive = discharging).
    A grid meter giving drawn and sent power apart also has them as
    ``grid_from`` and ``grid_to`` (``grid`` is then Home Assistant's net)."""
    solar = [
        str(s["stat_rate"]) for s in sources if s.get("type") == "solar" and s.get("stat_rate")
    ]
    grid = next(
        (str(s["stat_rate"]) for s in sources if s.get("type") == "grid" and s.get("stat_rate")),
        None,
    )
    power = next(
        (s.get("power_config") or {} for s in sources if s.get("type") == "grid" and s.get("stat_rate")),
        {},
    )
    battery = next(
        (str(s["stat_soc"]) for s in sources if s.get("type") == "battery" and s.get("stat_soc")),
        None,
    )
    battery_power = next(
        (str(s["stat_rate"]) for s in sources if s.get("type") == "battery" and s.get("stat_rate")),
        None,
    )
    return {
        "production": solar,
        "grid": grid,
        "grid_from": power.get("stat_rate_from") if power.get("stat_rate_to") else None,
        "grid_to": power.get("stat_rate_to") if power.get("stat_rate_from") else None,
        "battery": battery,
        "battery_power": battery_power,
    }


async def async_sources(hass: HomeAssistant) -> dict[str, Any]:
    """The dashboard's sources (nothing without Energy)."""
    if "energy" not in hass.config.components:
        return sources_from_prefs([])
    from homeassistant.components.energy.data import async_get_manager

    energy = await async_get_manager(hass)
    return sources_from_prefs((energy.data or {}).get("energy_sources") or [])


_LISTENER = f"{DOMAIN}_energy_listener"


async def async_on_change(
    hass: HomeAssistant, listener: Callable[[], Awaitable[None]] | None
) -> None:
    """Call ``listener`` when the dashboard's preferences change (None: stop).

    The dashboard cannot forget a listener, so one is registered for good
    and passes the call on to the current one.
    """
    if "energy" not in hass.config.components:
        return
    holder: dict[str, Any] | None = hass.data.get(_LISTENER)
    if holder is None:
        from homeassistant.components.energy.data import async_get_manager

        holder = hass.data[_LISTENER] = {"listener": None}

        async def relay() -> None:
            if holder["listener"] is not None:
                await holder["listener"]()

        (await async_get_manager(hass)).async_listen_updates(relay)
    holder["listener"] = listener


# --- Where a consumer's meter hangs from (the form) -------------------------


def meter_device(
    devices: Iterable[Mapping[str, Any]], meter: str | None, counter: str | None
) -> Mapping[str, Any] | None:
    """The dashboard device of a meter: by its power sensor or kWh counter."""
    for device in devices:
        if (meter and device.get("stat_rate") == meter) or (
            counter and device.get("stat_consumption") == counter
        ):
            return device
    return None
