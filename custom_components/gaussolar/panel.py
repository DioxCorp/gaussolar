"""The GausSolar panel in the sidebar (admins only) and its websocket API.

The panel is a plain web component served from ``frontend/`` (no build step,
no third-party cards). It subscribes to ``gaussolar/subscribe`` for a live
snapshot, saves the priority order with ``gaussolar/reorder`` and Charge or
a Templar range per storage heater with ``gaussolar/set_purpose`` and the
manual mode of any consumer with ``gaussolar/set_mode``.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import AC_MODES, DOMAIN, SEASONS
from .engine import Mode
from .manager import SIGNAL_UPDATE, GausSolarManager
from .settings import TEMPER_RANGE_IDS, Settings, SettingsError
from .state_history import async_history

PANEL_URL_PATH = DOMAIN
PANEL_COMPONENT = "gaussolar-panel"
STATIC_URL = f"/{DOMAIN}_static"
FRONTEND_DIR = Path(__file__).parent / "frontend"
PANEL_FILE = "gaussolar-panel.js"
_STATIC_REGISTERED = f"{DOMAIN}_static_registered"


@callback
def async_register_websocket(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_subscribe)
    websocket_api.async_register_command(hass, ws_reorder)
    websocket_api.async_register_command(hass, ws_set_purpose)
    websocket_api.async_register_command(hass, ws_set_mode)
    websocket_api.async_register_command(hass, ws_set_ac_mode)
    websocket_api.async_register_command(hass, ws_set_automatic)
    websocket_api.async_register_command(hass, ws_set_season)
    websocket_api.async_register_command(hass, ws_log_days)
    websocket_api.async_register_command(hass, ws_log_day)
    websocket_api.async_register_command(hass, ws_history)
    websocket_api.async_register_command(hass, ws_settings_get)
    websocket_api.async_register_command(hass, ws_settings_set)


async def async_register_panel(hass: HomeAssistant) -> None:
    """Add the sidebar panel. Needs the frontend (always there in a real HA)."""
    if "frontend" not in hass.config.components:
        return
    # Imported here: the frontend is not loaded in every environment.
    from homeassistant.components import frontend, panel_custom
    from homeassistant.components.http import StaticPathConfig

    # Kept across reloads (saving settings reloads GausSolar): taking it out
    # would throw the user out of the panel they are using.
    if frontend.async_panel_exists(hass, PANEL_URL_PATH):
        return

    if not hass.data.get(_STATIC_REGISTERED):
        await hass.http.async_register_static_paths(
            [StaticPathConfig(STATIC_URL, str(FRONTEND_DIR), cache_headers=False)]
        )
        hass.data[_STATIC_REGISTERED] = True
    source = await hass.async_add_executor_job((FRONTEND_DIR / PANEL_FILE).read_bytes)
    version = hashlib.sha256(source).hexdigest()[:12]
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL_PATH,
        webcomponent_name=PANEL_COMPONENT,
        sidebar_title="GausSolar",
        sidebar_icon="mdi:solar-power-variant",
        module_url=f"{STATIC_URL}/{PANEL_FILE}?v={version}",
        require_admin=True,
    )


@callback
def async_remove_panel(hass: HomeAssistant) -> None:
    if "frontend" not in hass.config.components:
        return
    from homeassistant.components import frontend

    frontend.async_remove_panel(hass, PANEL_URL_PATH, warn_if_unknown=False)


def _manager(hass: HomeAssistant) -> GausSolarManager | None:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            return entry.runtime_data
    return None


def _ac_fields(manager: GausSolarManager, consumer) -> dict[str, Any]:
    """Air conditioners: the mode GausSolar uses, the ones it can, setpoint."""
    if not consumer.is_air_conditioner:
        return {}
    return {
        "ac_mode": manager.ac_mode_of(consumer),
        "ac_modes": manager.ac_modes_offered(consumer),
        "target_temp_c": manager.ac_reading(consumer)[1],
    }


def snapshot(hass: HomeAssistant, manager: GausSolarManager) -> dict[str, Any]:
    """Everything the panel shows, consumers in priority order."""
    engine = manager.engine
    areas = ar.async_get(hass)
    consumers = []
    for consumer in manager.consumers:
        area = areas.async_get_area(consumer.area_id) if consumer.area_id else None
        consumers.append(
            {
                "id": consumer.id,
                "name": consumer.name,
                "kind": consumer.kind,
                "area": area.name if area else None,
                "state": engine.load_state(consumer.id).value,
                "mode": engine.mode(consumer.id).value,
                "relay_on": manager.relay_on(consumer.id),
                "wanted_on": manager.relay_wanted_on(consumer.id),
                "paused": consumer.id in manager.engine.paused_load_ids,
                "nominal_power_w": consumer.nominal_power_w,
                "power_w": manager.power(consumer),
                "room_temp_c": manager.room_temperature(consumer),
                "internal_temp_c": manager.temperature(consumer.internal_probe),
                "can_temper": consumer.can_temper,
                "temper_range": manager.temper_range_of(consumer),
                **_ac_fields(manager, consumer),
            }
        )
    readings = manager.circuit_readings()
    countdown = manager.start_countdown()
    return {
        "starting": {"id": countdown[0], "in_s": round(countdown[1], 1)}
        if countdown
        else None,
        "automatic": manager.automatic,
        "season": manager.season,
        "bad_weather": manager.bad_weather,
        "production_w": manager.production_w,
        "committed_power_w": engine.committed_power_w,
        "has_battery": manager.battery_sensor is not None,
        "battery_pct": manager.temperature(manager.battery_sensor),
        "battery_low": engine.battery_low,
        "base_load_w": engine.base_load_w,
        "base_measured": engine.base_measured,
        "battery_max_loads": manager.battery_max_loads,
        "has_grid": manager.grid_sensor is not None,
        "grid_w": manager.grid_w(),
        "contracted_power_w": engine.config.contracted_power_w,
        "over_contract": engine.over_contract,
        "circuits": [
            {
                "id": config.circuit_id,
                "name": manager.circuit_info.get(config.circuit_id, {}).get("name"),
                "current_a": readings[config.circuit_id].current_a
                if config.circuit_id in readings
                else None,
                "limit_a": config.limit_a,
                "over": engine.circuit_over(config.circuit_id),
            }
            for config in engine.circuits.values()
        ],
        "cheap_grid": engine.cheap_grid,
        "stopped_for_peak": engine.stopped_for_peak,
        "consumers": consumers,
        "temper_ranges": [
            {"id": range_id, "low": low, "high": high}
            for range_id, (low, high) in manager.settings.temper_ranges.items()
        ],
    }


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/subscribe"})
@websocket_api.require_admin
@callback
def ws_subscribe(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send a snapshot now and after every change (also across reloads)."""
    if _manager(hass) is None:
        connection.send_error(msg["id"], "not_loaded", "GausSolar is not running")
        return

    @callback
    def send() -> None:
        manager = _manager(hass)
        if manager is not None:
            connection.send_message(
                websocket_api.event_message(msg["id"], snapshot(hass, manager))
            )

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(
        hass, SIGNAL_UPDATE, send
    )
    connection.send_result(msg["id"])
    send()


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/reorder",
        vol.Required("order"): [str],
    }
)
@websocket_api.require_admin
@callback
def ws_reorder(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Save a new priority order (highest first)."""
    manager = _manager(hass)
    if manager is None:
        connection.send_error(msg["id"], "not_loaded", "GausSolar is not running")
        return
    try:
        manager.reorder(msg["order"])
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_order", str(err))
        return
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/set_purpose",
        vol.Required("consumer_id"): str,
        # None = Charge; otherwise a Templar range slot (see TEMPER_RANGE_IDS).
        vol.Required("temper_range"): vol.Any(None, str),
    }
)
@websocket_api.require_admin
@callback
def ws_set_purpose(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Charge or Templar (with its range) for one storage heater."""
    manager = _manager(hass)
    if manager is None:
        connection.send_error(msg["id"], "not_loaded", "GausSolar is not running")
        return
    if msg["consumer_id"] not in {c.id for c in manager.consumers}:
        connection.send_error(msg["id"], "not_found", "Unknown consumer")
        return
    try:
        manager.set_purpose(msg["consumer_id"], msg["temper_range"])
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_purpose", str(err))
        return
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/set_mode",
        vol.Required("consumer_id"): str,
        vol.Required("mode"): vol.In([mode.value for mode in Mode]),
    }
)
@websocket_api.require_admin
@callback
def ws_set_mode(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Automatic, Forced or Off for one consumer: the same as its thermostat
    or mode selector. Refused while GausSolar is stopped."""
    manager = _manager(hass)
    if manager is None:
        _not_loaded(connection, msg["id"])
        return
    if msg["consumer_id"] not in {c.id for c in manager.consumers}:
        connection.send_error(msg["id"], "not_found", "Unknown consumer")
        return
    if not manager.automatic:
        connection.send_error(msg["id"], "stopped", "GausSolar is stopped")
        return
    manager.set_mode(msg["consumer_id"], Mode(msg["mode"]))
    connection.send_result(msg["id"])


def _not_loaded(connection: websocket_api.ActiveConnection, msg_id: int) -> None:
    connection.send_error(msg_id, "not_loaded", "GausSolar is not running")


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/set_automatic",
        vol.Required("automatic"): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_set_automatic(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Automatic (GausSolar takes the relays) or Stop (all off, hands off)."""
    manager = _manager(hass)
    if manager is None:
        _not_loaded(connection, msg["id"])
        return
    await manager.async_set_automatic(msg["automatic"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/set_season",
        vol.Required("season"): vol.In(list(SEASONS)),
    }
)
@websocket_api.require_admin
@callback
def ws_set_season(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Heat or Cool for the whole installation."""
    manager = _manager(hass)
    if manager is None:
        _not_loaded(connection, msg["id"])
        return
    manager.set_season(msg["season"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/log/days"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_log_days(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Days with a data log, newest first."""
    manager = _manager(hass)
    if manager is None:
        _not_loaded(connection, msg["id"])
        return
    await manager.log.async_flush()
    connection.send_result(msg["id"], {"days": await manager.log.async_days()})


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/log/day", vol.Required("day"): str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_log_day(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """The CSV of one day (YYYY-MM-DD)."""
    manager = _manager(hass)
    if manager is None:
        _not_loaded(connection, msg["id"])
        return
    await manager.log.async_flush()
    content = await manager.log.async_read(msg["day"])
    if content is None:
        connection.send_error(msg["id"], "not_found", "No log for that day")
        return
    connection.send_result(
        msg["id"], {"filename": f"gaussolar-{msg['day']}.csv", "content": content}
    )


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/history", vol.Optional("day"): vol.Any(None, str)}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_history(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """States of every consumer over today, one day (YYYY-MM-DD) or the last 24 h."""
    manager = _manager(hass)
    if manager is None:
        _not_loaded(connection, msg["id"])
        return
    try:
        result = await async_history(hass, manager, msg.get("day"))
    except ValueError:
        connection.send_error(msg["id"], "invalid_day", "Use YYYY-MM-DD")
        return
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/settings/get"})
@websocket_api.require_admin
@callback
def ws_settings_get(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """The installation settings, with their defaults (panel "Ajustes")."""
    manager = _manager(hass)
    if manager is None:
        connection.send_error(msg["id"], "not_loaded", "GausSolar is not running")
        return
    connection.send_result(
        msg["id"],
        {
            "values": manager.settings.as_dict(),
            "defaults": Settings(base_load_w=manager.settings.base_load_w).as_dict(),
            "has_battery": manager.battery_sensor is not None,
            "has_grid": manager.grid_sensor is not None,
            "temper_range_ids": list(TEMPER_RANGE_IDS),
        },
    )


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/settings/set", vol.Required("values"): dict}
)
@websocket_api.require_admin
@callback
def ws_settings_set(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Save the settings; GausSolar reloads with them (loads ON stay ON)."""
    manager = _manager(hass)
    if manager is None:
        connection.send_error(msg["id"], "not_loaded", "GausSolar is not running")
        return
    try:
        changed = manager.save_settings(msg["values"])
    except SettingsError as err:
        connection.send_error(msg["id"], "invalid_setting", str(err))
        return
    connection.send_result(msg["id"], {"changed": changed})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/set_ac_mode",
        vol.Required("consumer_id"): str,
        vol.Required("ac_mode"): vol.In(list(AC_MODES)),
    }
)
@websocket_api.require_admin
@callback
def ws_set_ac_mode(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Heat or Cool: the mode GausSolar switches an air conditioner on in."""
    manager = _manager(hass)
    if manager is None:
        connection.send_error(msg["id"], "not_loaded", "GausSolar is not running")
        return
    if msg["consumer_id"] not in {c.id for c in manager.consumers}:
        connection.send_error(msg["id"], "not_found", "Unknown consumer")
        return
    try:
        manager.set_ac_mode(msg["consumer_id"], msg["ac_mode"])
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_ac_mode", str(err))
        return
    connection.send_result(msg["id"])
