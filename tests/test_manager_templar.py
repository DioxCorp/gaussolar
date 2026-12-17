"""End-to-end tests of Charge/Templar chosen in the panel, and Forced + Templar."""

from datetime import datetime

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.util import dt as dt_util

from .test_manager import W, advance, auto_enable_custom_integrations, midday, relays, state  # noqa: F401
from .test_manager_modes import C, climate, reload, setup


async def set_purpose(hass, hass_ws_client, consumer: str, temper_range):
    """Send gaussolar/set_purpose for the consumer with this title."""
    entry = hass.config_entries.async_entries("gaussolar")[0]
    consumer_id = next(c.id for c in entry.runtime_data.consumers if c.name == consumer)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "gaussolar/set_purpose", "consumer_id": consumer_id, "temper_range": temper_range}
    )
    result = await client.receive_json()
    await hass.async_block_till_done()
    return result


async def set_purpose_directly(hass, consumer: str, temper_range) -> None:
    """Same as the panel command, without a websocket (its login breaks when time moves)."""
    manager = hass.config_entries.async_entries("gaussolar")[0].runtime_data
    manager.set_purpose(next(c.id for c in manager.consumers if c.name == consumer), temper_range)
    await hass.async_block_till_done()


def internal(hass, value: float) -> None:
    hass.states.async_set("sensor.rad1_internal", str(value), C)


async def test_templar_range_is_shown_and_kept_across_a_reload(hass, hass_ws_client, relays):
    entry = await setup(hass)
    result = await set_purpose(hass, hass_ws_client, "Salon", "60-90")
    assert result["success"], result
    assert hass.states.get("climate.salon").attributes["gaussolar_purpose"] == "60-90"
    await reload(hass, entry)
    manager = entry.runtime_data
    salon = next(c for c in manager.consumers if c.name == "Salon")
    assert manager.temper_range_of(salon) == "mid"  # the 60-90 slot
    # Back to Charge.
    assert (await set_purpose(hass, hass_ws_client, "Salon", None))["success"]
    assert hass.states.get("climate.salon").attributes["gaussolar_purpose"] == "charge"


async def test_only_a_storage_heater_with_a_probe_can_temper(hass, hass_ws_client, relays):
    await setup(hass)
    result = await set_purpose(hass, hass_ws_client, "Termo", "60-90")
    assert not result["success"]
    assert result["error"]["code"] == "invalid_purpose"
    result = await set_purpose(hass, hass_ws_client, "Salon", "10-20")
    assert not result["success"]


async def test_forced_templar_heats_rests_and_heats_again_without_sun(hass, freezer, relays):
    midday(freezer)
    await setup(hass)  # internal probe at 41 °C, no sun
    await set_purpose_directly(hass, "Salon", "60-90")
    await climate(hass, "set_hvac_mode", hvac_mode="heat")
    assert state(hass, "switch.rad1") == "on"
    assert state(hass, "sensor.salon_state") == "forced"
    internal(hass, 90)
    await hass.async_block_till_done()
    assert state(hass, "switch.rad1") == "off"
    assert state(hass, "sensor.salon_state") == "discharged"
    assert state(hass, "climate.salon") == "heat"  # still Forced
    internal(hass, 65)
    await advance(hass, freezer, 30)
    assert state(hass, "switch.rad1") == "off"  # within the range: rests
    internal(hass, 59)
    await hass.async_block_till_done()
    assert state(hass, "switch.rad1") == "on"


async def test_forced_templar_is_not_reset_at_six(hass, freezer, relays):
    local = datetime(2026, 12, 12, 5, 50, tzinfo=dt_util.get_default_time_zone())
    freezer.move_to(dt_util.as_utc(local))
    await setup(hass)
    await set_purpose_directly(hass, "Salon", "30-60")
    await climate(hass, "set_hvac_mode", hvac_mode="heat")
    await hass.services.async_call(
        "select", "select_option", {"entity_id": "select.termo_mode", "option": "forced"}, blocking=True
    )
    await advance(hass, freezer, 11)
    assert state(hass, "climate.salon") == "heat"
    assert state(hass, "switch.rad1") == "on"
    # Plain Forced still goes back to Automatic at 06:00.
    assert state(hass, "select.termo_mode") == "auto"


async def test_forced_templar_is_kept_across_a_reload(hass, hass_ws_client, relays):
    entry = await setup(hass)
    await set_purpose(hass, hass_ws_client, "Salon", "60-90")
    await climate(hass, "set_hvac_mode", hvac_mode="heat")
    assert state(hass, "switch.rad1") == "on"
    await reload(hass, entry)
    assert state(hass, "climate.salon") == "heat"
    # Reloaded while heating: the probe (41 °C) is below 60, so it heats.
    assert state(hass, "switch.rad1") == "on"
