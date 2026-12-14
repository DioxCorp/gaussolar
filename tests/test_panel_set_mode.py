"""The panel changes a consumer's mode (Automatic, Forced, Off)."""

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from .test_manager import W, auto_enable_custom_integrations, relays, state  # noqa: F401
from .test_manager_modes import setup


async def set_mode(hass, hass_ws_client, consumer: str, mode: str) -> dict:
    entry = hass.config_entries.async_entries("gaussolar")[0]
    consumer_id = next(c.id for c in entry.runtime_data.consumers if c.name == consumer)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "gaussolar/set_mode", "consumer_id": consumer_id, "mode": mode})
    result = await client.receive_json()
    await hass.async_block_till_done()
    return result


async def test_forced_and_back_from_the_panel(hass, hass_ws_client, relays):
    await setup(hass)
    assert (await set_mode(hass, hass_ws_client, "Termo", "forced"))["success"]
    assert state(hass, "switch.rad2") == "on"
    assert state(hass, "select.termo_mode") == "forced"
    assert (await set_mode(hass, hass_ws_client, "Salon", "forced"))["success"]
    assert state(hass, "climate.salon") == "heat"
    assert (await set_mode(hass, hass_ws_client, "Termo", "off"))["success"]
    assert state(hass, "switch.rad2") == "off"
    assert state(hass, "select.termo_mode") == "off"
    assert (await set_mode(hass, hass_ws_client, "Termo", "auto"))["success"]
    assert state(hass, "select.termo_mode") == "auto"


async def test_refused_while_stopped_or_unknown(hass, hass_ws_client, relays):
    entry = await setup(hass)
    await entry.runtime_data.async_set_automatic(False)
    await hass.async_block_till_done()
    result = await set_mode(hass, hass_ws_client, "Termo", "forced")
    assert not result["success"] and result["error"]["code"] == "stopped"
    assert state(hass, "switch.rad2") == "off"
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "gaussolar/set_mode", "consumer_id": "nope", "mode": "forced"})
    assert (await client.receive_json())["error"]["code"] == "not_found"
    await client.send_json_auto_id({"type": "gaussolar/set_mode", "consumer_id": "nope", "mode": "turbo"})
    assert not (await client.receive_json())["success"]
