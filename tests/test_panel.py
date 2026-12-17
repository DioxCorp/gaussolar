"""Tests of the GausSolar panel's websocket API and its registration."""

from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant

from .test_manager import W, advance, auto_enable_custom_integrations, relays, setup  # noqa: F401


async def subscribe(hass_ws_client, hass):
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "gaussolar/subscribe"})
    result = await client.receive_json()
    assert result["success"], result
    event = await client.receive_json()
    return client, event["event"]


async def test_subscribe_sends_a_snapshot_in_priority_order(hass, hass_ws_client, relays):
    await setup(hass, battery=True)
    hass.states.async_set("sensor.pv", "3000", W)
    await hass.async_block_till_done()
    client, data = await subscribe(hass_ws_client, hass)
    # The state change above may arrive first; take the latest snapshot.
    assert [c["name"] for c in data["consumers"]] == ["Radiador 1", "Radiador 2"]
    first = data["consumers"][0]
    assert first["state"] == "waiting"
    assert first["mode"] == "auto"
    assert first["kind"] == "storage_heater"
    assert first["nominal_power_w"] == 1600.0
    assert first["power_w"] == 0.0
    assert data["has_battery"] is True
    assert data["battery_pct"] == 90.0
    assert data["battery_max_loads"] is None  # 90 %: no limit


async def test_reorder_changes_priority_and_is_kept_across_a_reload(
    hass, hass_ws_client, freezer, relays
):
    entry = await setup(hass)
    client, data = await subscribe(hass_ws_client, hass)
    ids = [c["id"] for c in data["consumers"]]
    await client.send_json_auto_id({"type": "gaussolar/reorder", "order": ids[::-1]})
    while True:
        msg = await client.receive_json()
        if msg.get("type") == "result":
            assert msg["success"], msg
            break
    manager = entry.runtime_data
    assert [c.id for c in manager.consumers] == ids[::-1]
    # Radiador 2 now starts first.
    hass.states.async_set("sensor.pv", "3000", W)
    await advance(hass, freezer, 10.5)
    assert hass.states.get("switch.rad2").state == "on"
    assert hass.states.get("switch.rad1").state == "off"
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert [c.id for c in entry.runtime_data.consumers] == ids[::-1]


async def test_reorder_rejects_an_incomplete_order(hass, hass_ws_client, relays):
    await setup(hass)
    client, data = await subscribe(hass_ws_client, hass)
    await client.send_json_auto_id(
        {"type": "gaussolar/reorder", "order": [data["consumers"][0]["id"]]}
    )
    while True:
        msg = await client.receive_json()
        if msg.get("type") == "result":
            break
    assert not msg["success"]
    assert msg["error"]["code"] == "invalid_order"


async def test_panel_commands_are_for_admins_only(
    hass, hass_ws_client, hass_read_only_access_token, relays
):
    await setup(hass)
    client = await hass_ws_client(hass, hass_read_only_access_token)
    await client.send_json_auto_id({"type": "gaussolar/subscribe"})
    msg = await client.receive_json()
    assert not msg["success"]
    assert msg["error"]["code"] == "unauthorized"


async def test_panel_is_registered_for_admins_when_the_frontend_runs(
    hass: HomeAssistant, relays
):
    hass.config.components.add("frontend")
    with (
        patch("homeassistant.components.panel_custom.async_register_panel") as register,
        patch.object(hass, "http", create=True) as http,
        patch("homeassistant.components.frontend.async_remove_panel") as remove,
        patch("homeassistant.components.frontend.async_panel_exists", return_value=False),
    ):
        http.async_register_static_paths = _async_noop
        entry = await setup(hass)
        assert register.call_args.kwargs["require_admin"] is True
        assert register.call_args.kwargs["frontend_url_path"] == "gaussolar"
        assert register.call_args.kwargs["module_url"].startswith(
            "/gaussolar_static/gaussolar-panel.js?v="
        )
        # A reload (e.g. after saving settings) keeps the panel.
        assert await hass.config_entries.async_unload(entry.entry_id)
        remove.assert_not_called()
        # Deleting GausSolar takes it away.
        assert await hass.config_entries.async_remove(entry.entry_id)
        remove.assert_called_once()


async def _async_noop(*args, **kwargs):
    return None

