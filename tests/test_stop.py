"""Automatic / Stopped (emergency stop), observing and the data log."""

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from custom_components.gaussolar import manager as manager_module
from custom_components.gaussolar.engine import Mode

from .test_manager import midday, W, advance, auto_enable_custom_integrations, relays, setup, state  # noqa: F401


@pytest.fixture
def new_install(monkeypatch):
    """A first installation: GausSolar starts Stopped."""
    monkeypatch.setattr(manager_module, "DEFAULT_AUTOMATIC", False)


async def log_text(entry) -> str:
    manager = entry.runtime_data
    await manager.log.async_flush()
    days = await manager.log.async_days()
    return "".join([await manager.log.async_read(day) for day in days])


async def test_new_install_is_stopped_and_only_observes(hass, freezer, relays, new_install):
    hass.states.async_set("switch.rad1", "on")  # Switched on by hand.
    entry = await setup(hass)
    assert entry.runtime_data.automatic is False
    assert state(hass, "switch.gaussolar_automatic") == "off"
    assert state(hass, "switch.rad1") == "on"  # Left alone.
    hass.states.async_set("sensor.pv", "6000", W)
    await advance(hass, freezer, 10.5)
    # It would have switched Radiador 1 on (it is on already) and later
    # Radiador 2, but it touches no relay.
    assert state(hass, "switch.rad2") == "off"
    assert not [c for c in relays]
    assert entry.runtime_data.relay_wanted_on(
        next(c.id for c in entry.runtime_data.consumers if c.name == "Radiador 1")
    )
    assert "would_turn_on" in await log_text(entry)


async def test_modes_cannot_change_while_stopped(hass, relays, new_install):
    await setup(hass)
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "climate", "set_hvac_mode",
            {"entity_id": "climate.radiador_1", "hvac_mode": "heat"},
            blocking=True,
        )


async def test_stop_switches_everything_off_and_modes_back_to_auto(hass, freezer, relays):
    entry = await setup(hass)
    manager = entry.runtime_data
    rad1, rad2 = (c.id for c in manager.consumers)
    hass.states.async_set("sensor.pv", "3000", W)
    await advance(hass, freezer, 10.5)
    manager.set_mode(rad2, Mode.FORCED)
    await hass.async_block_till_done()
    assert state(hass, "switch.rad1") == "on"
    assert state(hass, "switch.rad2") == "on"

    await manager.async_set_automatic(False)
    await hass.async_block_till_done()
    assert state(hass, "switch.rad1") == "off"
    assert state(hass, "switch.rad2") == "off"
    assert manager.mode_of(rad2) is Mode.AUTO
    assert state(hass, "switch.gaussolar_automatic") == "off"
    assert "stop" in await log_text(entry)

    # Stays stopped across a restart, and touches nothing.
    hass.states.async_set("switch.rad1", "on")  # By hand.
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.automatic is False
    await advance(hass, freezer, 2)
    assert state(hass, "switch.rad1") == "on"


async def test_resume_turns_hand_switched_relays_into_forced(hass, freezer, relays, new_install):
    midday(freezer)
    entry = await setup(hass)
    manager = entry.runtime_data
    rad1, rad2 = (c.id for c in manager.consumers)
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.rad1"}, blocking=True)
    await hass.async_block_till_done()
    assert "outside_on" in await log_text(entry)

    await manager.async_set_automatic(True)
    await hass.async_block_till_done()
    assert manager.mode_of(rad1) is Mode.FORCED
    assert manager.mode_of(rad2) is Mode.AUTO
    await advance(hass, freezer, 2)
    assert state(hass, "switch.rad1") == "on"
    assert state(hass, "switch.rad2") == "off"
    assert state(hass, "switch.gaussolar_automatic") == "on"


async def test_data_log_every_minute_and_download(hass, hass_ws_client, freezer, relays):
    await setup(hass)
    hass.states.async_set("sensor.pv", "2500", W)
    await advance(hass, freezer, 3)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "gaussolar/log/days"})
    days = (await client.receive_json())["result"]["days"]
    assert len(days) == 1
    await client.send_json_auto_id({"type": "gaussolar/log/day", "day": days[0]})
    result = (await client.receive_json())["result"]
    assert result["filename"] == f"gaussolar-{days[0]}.csv"
    lines = result["content"].splitlines()
    assert lines[0].startswith("time,automatic,production_w")
    header = lines[0].split(",")
    rows = [dict(zip(header, line.split(","))) for line in lines[1:]]
    samples = [
        line
        for line, row in zip(lines[1:], rows)
        if row["consumer"] == "Radiador 1" and not row["event"]
    ]
    assert len(samples) >= 2  # One per minute.
    assert ",2500," in samples[-1]
    await client.send_json_auto_id({"type": "gaussolar/log/day", "day": "../secrets"})
    assert (await client.receive_json())["error"]["code"] == "not_found"


async def test_panel_stop_button(hass, hass_ws_client, relays):
    entry = await setup(hass)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "gaussolar/set_automatic", "automatic": False})
    assert (await client.receive_json())["success"]
    assert entry.runtime_data.automatic is False
