"""History of the consumers' states for the panel's bar chart.

The states come from Home Assistant's own history (the recorder), from each
consumer's state sensor, so nothing extra is stored. It is kept as long as
the recorder keeps its history (10 days by default).
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .manager import GausSolarManager

DEFAULT_KEEP_DAYS = 10
NO_DATA = "no_data"


def spans(
    changes: list[tuple[datetime, str]], start: datetime, end: datetime
) -> list[dict[str, Any]]:
    """Turn state changes into back-to-back spans that cover start..end.

    Times before ``start`` are clipped to it; unknown, unavailable or missing
    states become ``no_data``. Consecutive spans in the same state are merged.
    Times are milliseconds since the epoch, for the browser.
    """
    points: list[tuple[int, str]] = []
    for when, state in sorted(changes, key=lambda change: change[0]):
        if when >= end:
            break
        if state in (STATE_UNKNOWN, STATE_UNAVAILABLE, "", None):
            state = NO_DATA
        moment = _ms(max(when, start))
        if points and points[-1][0] == moment:
            points.pop()  # Only the last state at one instant counts.
        points.append((moment, state))
    if not points or points[0][0] > _ms(start):
        points.insert(0, (_ms(start), NO_DATA))
    result: list[dict[str, Any]] = []
    for moment, state in points:
        if result and result[-1]["state"] == state:
            continue
        result.append({"state": state, "start": moment})
    for index, span in enumerate(result):
        span["end"] = result[index + 1]["start"] if index + 1 < len(result) else _ms(end)
    return result


def _ms(moment: datetime) -> int:
    return int(moment.timestamp() * 1000)


def period(day: str | None, now: datetime) -> tuple[datetime, datetime]:
    """The last 24 hours, or one whole local day (YYYY-MM-DD)."""
    if day is None:
        return now - timedelta(hours=24), now
    first = datetime.combine(date.fromisoformat(day), time(), dt_util.get_default_time_zone())
    following = datetime.combine(
        date.fromisoformat(day) + timedelta(days=1), time(), dt_util.get_default_time_zone()
    )
    return first, min(following, now)


def keep_days(hass: HomeAssistant) -> int:
    from homeassistant.components.recorder import get_instance

    try:
        return int(get_instance(hass).keep_days)
    except (KeyError, AttributeError, TypeError, ValueError):
        return DEFAULT_KEEP_DAYS


def available_days(hass: HomeAssistant, now: datetime) -> list[str]:
    """Today and the days the recorder still keeps, newest first."""
    today = now.date()
    return [(today - timedelta(days=offset)).isoformat() for offset in range(keep_days(hass) + 1)]


async def async_history(
    hass: HomeAssistant, manager: GausSolarManager, day: str | None
) -> dict[str, Any]:
    """Spans of every consumer, in priority order, for the panel."""
    from homeassistant.components.recorder import get_instance, history

    now = dt_util.now()
    start, end = period(day, now)
    registry = er.async_get(hass)
    entity_ids: dict[str, str] = {}
    for consumer in manager.consumers:
        entity_id = registry.async_get_entity_id("sensor", "gaussolar", f"{consumer.id}_state")
        if entity_id:
            entity_ids[consumer.id] = entity_id
    found: dict[str, list[Any]] = {}
    if entity_ids and start < end:
        found = await get_instance(hass).async_add_executor_job(
            lambda: history.get_significant_states(
                hass,
                start,
                end,
                list(entity_ids.values()),
                include_start_time_state=True,
                significant_changes_only=False,
                no_attributes=True,
            )
        )
    consumers = []
    for consumer in manager.consumers:
        states = found.get(entity_ids.get(consumer.id, ""), [])
        changes = [(state.last_changed, state.state) for state in states]
        consumers.append(
            {"id": consumer.id, "name": consumer.name, "spans": spans(changes, start, end)}
        )
    return {
        "day": day,
        "start": _ms(start),
        "end": _ms(end),
        "days": available_days(hass, now),
        "consumers": consumers,
    }
