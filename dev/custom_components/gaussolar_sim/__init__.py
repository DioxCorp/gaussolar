"""GausSolar Sim: simulated appliances for the TEST Home Assistant.

Never install this in a production Home Assistant.
"""

from __future__ import annotations

from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval

from .const import APPLIANCES, DEFAULT_ROOM_TEMP_C, ROOM_TEMP_ENTITY, TICK_S
from .model import SimAppliance

PLATFORMS = [Platform.SENSOR, Platform.SWITCH]


def _room_c(hass: HomeAssistant) -> float:
    state = hass.states.get(ROOM_TEMP_ENTITY)
    try:
        return float(state.state) if state else DEFAULT_ROOM_TEMP_C
    except ValueError:
        return DEFAULT_ROOM_TEMP_C


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    sims = {a.key: SimAppliance(a, _room_c(hass)) for a in APPLIANCES}
    entry.runtime_data = sims

    @callback  # Runs in the event loop: entities write their state here.
    def tick(_now) -> None:
        room = _room_c(hass)
        for sim in sims.values():
            sim.tick(room)

    entry.async_on_unload(
        async_track_time_interval(hass, tick, timedelta(seconds=TICK_S))
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
