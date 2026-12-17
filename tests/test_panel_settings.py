"""The panel's "Ajustes" tab reads and saves the installation settings."""

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from .test_manager import W, advance, auto_enable_custom_integrations, midday, relays, state  # noqa: F401
from .test_manager_modes import setup
from .test_manager_templar import set_purpose


async def ws(hass, hass_ws_client, message: dict, client=None) -> dict:
    client = client or await hass_ws_client(hass)
    await client.send_json_auto_id(message)
    result = await client.receive_json()
    await hass.async_block_till_done()
    return result


async def test_get_returns_values_and_defaults(hass, hass_ws_client, relays):
    await setup(hass)
    result = await ws(hass, hass_ws_client, {"type": "gaussolar/settings/get"})
    assert result["success"], result
    values, defaults = result["result"]["values"], result["result"]["defaults"]
    assert values["start_delay_min"] == 10  # set by the test entry
    assert defaults["start_delay_min"] == 5
    assert values["base_load_w"] == defaults["base_load_w"] == 600
    assert values["temper_mid"] == [60, 90]
    assert result["result"]["temper_range_ids"] == ["low", "mid", "high"]


async def test_saving_reloads_with_the_new_values_and_keeps_loads_on(
    hass, freezer, relays
):
    midday(freezer)
    entry = await setup(hass)
    hass.states.async_set("sensor.pv", "5000", W)
    await advance(hass, freezer, 10.5)
    assert state(hass, "switch.rad1") == "on"
    relays.clear()

    # What the panel's Save sends (gaussolar/settings/set).
    changed = entry.runtime_data.save_settings(
        {"start_delay_min": 3, "base_load_w": 700, "battery_mid_pct": 80}
    )
    assert changed is True
    await hass.async_block_till_done()
    manager = entry.runtime_data
    config = manager.engine.config
    assert config.start_delay.total_seconds() == 180
    assert config.base_load_w == 700
    assert config.battery_limits[1] == (80, 2)
    assert entry.data["base_load_w"] == 700
    assert entry.options["start_delay_min"] == 3
    assert state(hass, "switch.rad1") == "on"  # kept on through the reload
    assert relays == []
    # The same values again: nothing to save.
    assert manager.save_settings({"start_delay_min": 3}) is False


async def test_invalid_value_is_refused_and_nothing_changes(hass, hass_ws_client, relays):
    entry = await setup(hass)
    result = await ws(
        hass,
        hass_ws_client,
        {"type": "gaussolar/settings/set", "values": {"temper_low": [70, 40]}},
    )
    assert not result["success"]
    assert result["error"]["code"] == "invalid_setting"
    assert "temper_low" in result["error"]["message"]
    assert entry.runtime_data.settings.temper_low == (30, 60)


async def test_edited_range_changes_the_target_and_the_label(hass, hass_ws_client, relays):
    entry = await setup(hass)
    assert (await set_purpose(hass, hass_ws_client, "Salon", "low"))["success"]
    result = await ws(
        hass,
        hass_ws_client,
        {"type": "gaussolar/settings/set", "values": {"temper_low": [35, 55]}},
    )
    assert result["success"], result
    await hass.async_block_till_done()
    manager = entry.runtime_data
    salon = next(c for c in manager.consumers if c.name == "Salon")
    assert manager.temper_range_of(salon) == "low"
    load = next(l for l in manager.engine._loads if l.load_id == salon.id)
    assert (load.temper_min_c, load.temper_target_c) == (35, 55)
    assert hass.states.get("climate.salon").attributes["gaussolar_purpose"] == "35-55"


async def test_ranges_saved_by_an_older_version_are_kept(hass, hass_storage, relays):
    """Up to 0.2.0b6 the stored range was "60-90"; now it is the "mid" slot."""
    from custom_components.gaussolar.const import DOMAIN

    entry = await setup(hass)
    salon_id = next(c.id for c in entry.runtime_data.consumers if c.name == "Salon")
    await hass.config_entries.async_unload(entry.entry_id)
    hass_storage[f"{DOMAIN}.{entry.entry_id}"] = {
        "version": 1,
        "minor_version": 1,
        "key": f"{DOMAIN}.{entry.entry_id}",
        "data": {"automatic": True, "purposes": {salon_id: "60-90"}},
    }
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    manager = entry.runtime_data
    salon = next(c for c in manager.consumers if c.name == "Salon")
    assert manager.temper_range_of(salon) == "mid"
