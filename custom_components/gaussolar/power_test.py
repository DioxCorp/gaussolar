"""Measure a consumer's real power: relay on for a short while, read its meter.

Used by the consumer form ("Measure power"). The relay is switched on,
left SETTLE seconds to reach full power, then the meter is read once a
second for MEASURE seconds; the median is the result. The relay is always
put back as it was, also on errors. While measuring, GausSolar's arbiter
leaves that relay alone (see GausSolarManager.hold_relay).
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import logging
from statistics import median

from homeassistant.const import ATTR_ENTITY_ID, ATTR_UNIT_OF_MEASUREMENT, STATE_ON
from homeassistant.core import HomeAssistant

from .engine import PowerReading, to_watts

_LOGGER = logging.getLogger(__name__)

SETTLE_S = 5
MEASURE_S = 15
# Below this the load is not drawing (for example, already hot).
NO_CONSUMPTION_W = 50


def _watts(hass: HomeAssistant, meter: str) -> float | None:
    state = hass.states.get(meter)
    if state is None:
        return None
    try:
        value = float(state.state)
    except ValueError:
        return None  # Unavailable or unknown: no reading.
    return to_watts(
        PowerReading(value, state.attributes.get(ATTR_UNIT_OF_MEASUREMENT, "W"))
    )


async def async_measure(
    hass: HomeAssistant,
    switch: str,
    meter: str,
    hold: Callable[[str], Callable[[], None]] | None = None,
) -> float | None:
    """Median power in W while the relay is on, or None without readings."""
    state = hass.states.get(switch)
    was_on = state is not None and state.state == STATE_ON
    release = hold(switch) if hold else None
    readings: list[float] = []
    try:
        await hass.services.async_call(
            "switch", "turn_on", {ATTR_ENTITY_ID: switch}, blocking=True
        )
        await asyncio.sleep(SETTLE_S)
        for _ in range(MEASURE_S):
            value = _watts(hass, meter)
            if value is not None:
                readings.append(value)
            await asyncio.sleep(1)
    finally:
        if not was_on:
            try:
                await hass.services.async_call(
                    "switch", "turn_off", {ATTR_ENTITY_ID: switch}, blocking=True
                )
            except Exception:  # noqa: BLE001 - logged, the flow goes on
                _LOGGER.exception("Could not switch %s off after measuring", switch)
        if release:
            release()
    result = median(readings) if readings else None
    _LOGGER.info("Measured %s with %s: %s W", switch, meter, result)
    return result
