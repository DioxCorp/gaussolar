"""Weather forecast: is the day of the cycle reset bad for solar? Pure Python.

Home Assistant's daily forecast (weather.get_forecasts, type daily) gives a
condition per day. With bad weather ahead the cycle reset keeps the loads
the user forced (see Engine.set_keep_forced), so a water heater or a
radiator does not have to be forced again by hand every morning in winter.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, datetime
from typing import Any

# Little or no sun: cloudy, rain, snow, fog, storms. Sunny or partly cloudy
# days, and any condition not listed, are not bad (the normal reset).
BAD_CONDITIONS = frozenset(
    {
        "cloudy",
        "fog",
        "hail",
        "lightning",
        "lightning-rainy",
        "pouring",
        "rainy",
        "snowy",
        "snowy-rainy",
        "windy-variant",  # windy and cloudy
    }
)


def _day(entry: Mapping[str, Any], tz_convert) -> date | None:
    text = entry.get("datetime")
    if not isinstance(text, str):
        return None
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    return tz_convert(moment).date()


def bad_weather_ahead(
    forecast: Iterable[Mapping[str, Any]] | None,
    today: date,
    tz_convert=lambda moment: moment,
) -> bool | None:
    """True if ``today`` (the day the cycle reset starts) has a bad
    condition; False if it does not; None if the forecast does not cover it.
    Only that day counts (decided 2026-12-19; before, the next one too).

    ``tz_convert`` turns each forecast time into local time (the glue
    passes Home Assistant's), so a day is the local calendar day.
    """
    by_day: dict[date, str] = {}
    for entry in forecast or ():
        day = _day(entry, tz_convert)
        condition = entry.get("condition")
        if day is not None and isinstance(condition, str) and day not in by_day:
            by_day[day] = condition
    if today not in by_day:
        return None
    return by_day[today] in BAD_CONDITIONS
