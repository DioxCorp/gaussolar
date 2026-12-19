"""Bad weather on the day of the cycle reset: it keeps forced loads."""

from datetime import timedelta

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.gaussolar.const import (
    CONF_BASE_LOAD_W,
    CONF_PRODUCTION_SENSORS,
    CONF_WEATHER_ENTITY,
    DOMAIN,
)
from custom_components.gaussolar.engine import Mode
from custom_components.gaussolar.forecast import bad_weather_ahead

from .test_manager import (  # noqa: F401
    W,
    advance,
    auto_enable_custom_integrations,
    consumer,
    relays,
    state,
)

WEATHER = "weather.casa"


def forecast(*conditions: str) -> list[dict]:
    today = dt_util.now().replace(hour=12, minute=0, second=0, microsecond=0)
    return [
        {"datetime": (today + timedelta(days=n)).isoformat(), "condition": c}
        for n, c in enumerate(conditions)
    ]


@pytest.fixture
def weather(hass: HomeAssistant) -> dict:
    """Fake weather.get_forecasts; set ``weather["conditions"]``."""
    data = {"conditions": ("sunny", "sunny"), "calls": 0}

    async def handle(call: ServiceCall) -> dict:
        data["calls"] += 1
        return {WEATHER: {"forecast": forecast(*data["conditions"])}}

    hass.services.async_register(
        "weather", "get_forecasts", handle, supports_response=SupportsResponse.ONLY
    )
    return data


async def setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={
            CONF_PRODUCTION_SENSORS: ["sensor.pv"],
            CONF_BASE_LOAD_W: 600.0,
            CONF_WEATHER_ENTITY: WEATHER,
        },
        subentries_data=[consumer("rad1", "Radiador 1"), consumer("rad2", "Radiador 2")],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def evening(freezer) -> None:
    at = dt_util.now().replace(hour=22, minute=0, second=0, microsecond=0)
    freezer.move_to(dt_util.as_utc(at))


def test_bad_weather_looks_at_the_day_of_the_reset_only():
    today = dt_util.now().date()
    assert bad_weather_ahead(forecast("rainy", "snowy"), today) is True
    assert bad_weather_ahead(forecast("rainy", "partlycloudy"), today) is True
    assert bad_weather_ahead(forecast("rainy"), today) is True
    assert bad_weather_ahead(forecast("sunny", "rainy"), today) is False
    assert bad_weather_ahead(forecast("partlycloudy", "rainy"), today) is False
    assert bad_weather_ahead(None, today) is None
    assert bad_weather_ahead([{"datetime": "nonsense", "condition": "rainy"}], today) is None


async def test_forced_loads_kept_with_bad_weather(
    hass, freezer, relays, weather
):
    weather["conditions"] = ("rainy", "rainy", "rainy")
    evening(freezer)
    entry = await setup(hass)
    manager = entry.runtime_data
    assert manager.bad_weather is True
    assert state(hass, "binary_sensor.gaussolar_bad_weather_forced_loads_kept") == "on"
    rad1, rad2 = (c.id for c in manager.consumers)
    manager.set_mode(rad1, Mode.FORCED)
    manager.set_mode(rad2, Mode.FORCED)
    await advance(hass, freezer, 2)
    # radiator 2 fills up: its own thermostat cuts, it stays Forced and on.
    hass.states.async_set("sensor.rad2_power", "5", W)
    await advance(hass, freezer, 3)
    assert state(hass, "switch.rad2") == "on"
    assert manager.mode_of(rad2) is Mode.FORCED

    # Overnight, past 06:00 (the forecast is read again on the way).
    await advance(hass, freezer, 8 * 60 + 10)
    assert manager.mode_of(rad1) is Mode.FORCED
    assert manager.mode_of(rad2) is Mode.FORCED
    assert state(hass, "switch.rad2") == "on"
    assert weather["calls"] > 1


async def test_forced_loads_reset_with_good_weather(hass, freezer, relays, weather):
    weather["conditions"] = ("sunny", "sunny", "sunny")
    evening(freezer)
    entry = await setup(hass)
    manager = entry.runtime_data
    assert manager.bad_weather is False
    rad1 = manager.consumers[0].id
    manager.set_mode(rad1, Mode.FORCED)
    await advance(hass, freezer, 8 * 60 + 10)
    assert manager.mode_of(rad1) is Mode.AUTO
    assert state(hass, "switch.rad1") == "off"


async def test_a_good_day_after_does_not_matter(hass, freezer, relays, weather):
    # The night of 2026-12-18: rain on the day of the reset, partly cloudy
    # the day after. Only the day of the reset counts: forced loads stay.
    weather["conditions"] = ("cloudy", "rainy", "partlycloudy")
    evening(freezer)
    entry = await setup(hass)
    manager = entry.runtime_data
    assert manager.bad_weather is True
    rad1 = manager.consumers[0].id
    manager.set_mode(rad1, Mode.FORCED)
    await advance(hass, freezer, 8 * 60 + 10)
    assert manager.mode_of(rad1) is Mode.FORCED
    assert state(hass, "switch.rad1") == "on"


async def test_without_forecast_the_reset_is_normal(hass, freezer, relays):
    evening(freezer)
    entry = await setup(hass)  # no weather service at all
    manager = entry.runtime_data
    assert manager.bad_weather is None
    rad1 = manager.consumers[0].id
    manager.set_mode(rad1, Mode.FORCED)
    await advance(hass, freezer, 8 * 60 + 10)
    assert manager.mode_of(rad1) is Mode.AUTO


async def test_midnight_reset_judges_the_day_that_starts(hass, freezer, relays, weather):
    # Today sunny, tomorrow rainy. With a reset at midnight, the day that
    # counts is tomorrow.
    weather["conditions"] = ("sunny", "rainy", "sunny")
    at = dt_util.now().replace(hour=23, minute=20, second=0, microsecond=0)
    freezer.move_to(dt_util.as_utc(at))
    entry = await setup(hass)
    manager = entry.runtime_data
    midnight = (at + timedelta(days=1)).replace(hour=0, minute=0, tzinfo=None)
    manager.engine.set_external_reset(midnight)
    await advance(hass, freezer, 15)  # the forecast is read again at 23:50
    assert manager.bad_weather is True
    rad1 = manager.consumers[0].id
    manager.set_mode(rad1, Mode.FORCED)
    await advance(hass, freezer, 30)  # past midnight
    assert manager.mode_of(rad1) is Mode.FORCED
