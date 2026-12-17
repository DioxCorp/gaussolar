"""Air conditioners: switched through their own thermostat (climate)."""

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.gaussolar.const import (
    CONF_BASE_LOAD_W,
    CONF_CUTOFF_PCT,
    CONF_DEVICE,
    CONF_KIND,
    CONF_NOMINAL_POWER_W,
    CONF_POWER_SENSOR,
    CONF_PRODUCTION_SENSORS,
    CONF_SWITCH,
    DOMAIN,
    SUBENTRY_CONSUMER,
)
from custom_components.gaussolar.panel import snapshot

from .test_manager import W, advance, auto_enable_custom_integrations, midday, relays, state  # noqa: F401

AC = "climate.ac"
MODES = ["off", "heat_cool", "cool", "heat", "fan_only", "dry"]


def set_ac(hass: HomeAssistant, mode: str, power: float | None = None) -> None:
    """The air conditioner's thermostat (and its meter) as the dongle reports."""
    hass.states.async_set(
        AC,
        mode,
        {"hvac_modes": MODES, "current_temperature": 19.5, "temperature": 22.0},
    )
    if power is None:
        power = 0 if mode == "off" else 900
    hass.states.async_set("sensor.ac_power", str(power), W)


@pytest.fixture
async def thermostat(hass: HomeAssistant) -> list[ServiceCall]:
    """Fake climate.set_hvac_mode that really changes the thermostat."""
    calls: list[ServiceCall] = []
    assert await async_setup_component(hass, "climate", {})

    async def handle(call: ServiceCall) -> None:
        calls.append(call)
        set_ac(hass, call.data["hvac_mode"])

    hass.services.async_register("climate", "set_hvac_mode", handle)
    set_ac(hass, "off")
    return calls


async def setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={CONF_PRODUCTION_SENSORS: ["sensor.pv"], CONF_BASE_LOAD_W: 600.0},
        subentries_data=[
            ConfigSubentryData(
                data={
                    CONF_KIND: "air_conditioner",
                    CONF_DEVICE: "device_ac",
                    CONF_SWITCH: AC,
                    CONF_POWER_SENSOR: "sensor.ac_power",
                    CONF_NOMINAL_POWER_W: 1000.0,
                    CONF_CUTOFF_PCT: 10.0,
                },
                subentry_type=SUBENTRY_CONSUMER,
                title="Split",
                unique_id=None,
            )
        ],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def ac_id(entry) -> str:
    return entry.runtime_data.consumers[0].id


async def test_starts_in_the_chosen_mode_and_stays_on_at_its_setpoint(
    hass, freezer, relays, thermostat
):
    midday(freezer)
    await setup(hass)
    hass.states.async_set("sensor.pv", "3000", W)  # 600 + 1.25 x 1000 = 1850
    await advance(hass, freezer, 4.5)
    assert state(hass, AC) == "off"
    await advance(hass, freezer, 1)  # 5-minute start wait
    assert state(hass, AC) == "heat"  # the default mode
    assert [c.data["hvac_mode"] for c in thermostat] == ["heat"]
    assert state(hass, "sensor.split_state") == "charging"

    # At its setpoint an inverter draws very little: not "finished".
    set_ac(hass, "heat", power=30)
    await advance(hass, freezer, 10)
    assert state(hass, AC) == "heat"
    assert state(hass, "sensor.split_state") == "charging"


async def test_switched_off_through_its_thermostat_when_production_falls(
    hass, freezer, relays, thermostat
):
    midday(freezer)
    await setup(hass)
    hass.states.async_set("sensor.pv", "3000", W)
    await advance(hass, freezer, 5.5)
    assert state(hass, AC) == "heat"
    hass.states.async_set("sensor.pv", "800", W)
    await advance(hass, freezer, 1.5)
    assert state(hass, AC) == "off"
    assert thermostat[-1].data["hvac_mode"] == "off"
    assert state(hass, "sensor.split_state") == "waiting"


async def test_changing_the_mode_while_on_sends_it_without_switching_off(
    hass, freezer, relays, thermostat
):
    midday(freezer)
    entry = await setup(hass)
    hass.states.async_set("sensor.pv", "3000", W)
    await advance(hass, freezer, 5.5)
    thermostat.clear()
    entry.runtime_data.set_ac_mode(ac_id(entry), "cool")
    await hass.async_block_till_done()
    assert [c.data["hvac_mode"] for c in thermostat] == ["cool"]
    assert state(hass, AC) == "cool"
    await advance(hass, freezer, 2)
    assert state(hass, AC) == "cool"  # not corrected back to heat


async def test_the_chosen_mode_is_kept_across_a_reload(hass, relays, thermostat):
    entry = await setup(hass)
    entry.runtime_data.set_ac_mode(ac_id(entry), "cool")
    await hass.async_block_till_done()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    manager = entry.runtime_data
    assert manager.ac_mode_of(manager.consumers[0]) == "cool"


async def test_switched_on_with_the_remote_becomes_forced(
    hass, freezer, relays, thermostat
):
    midday(freezer)
    await setup(hass)
    set_ac(hass, "cool")  # the remote, no sun
    await advance(hass, freezer, 1)
    assert state(hass, "sensor.split_state") == "forced"
    assert state(hass, "select.split_mode") == "forced"
    assert state(hass, AC) == "cool"  # its own mode is respected
    set_ac(hass, "off")  # off with the remote: back to Automatic
    await advance(hass, freezer, 1)
    assert state(hass, "select.split_mode") == "auto"
    assert state(hass, AC) == "off"


async def test_unavailable_thermostat_is_not_taken_as_off(
    hass, freezer, relays, thermostat
):
    midday(freezer)
    await setup(hass)
    hass.states.async_set("sensor.pv", "3000", W)
    await advance(hass, freezer, 5.5)
    assert state(hass, AC) == "heat"
    hass.states.async_set(AC, "unavailable")
    await advance(hass, freezer, 0.5)
    assert state(hass, "select.split_mode") == "auto"  # not outside switching
    set_ac(hass, "heat")
    await advance(hass, freezer, 0.5)
    assert state(hass, "select.split_mode") == "auto"


async def test_panel_shows_mode_setpoint_and_room(hass, relays, thermostat):
    entry = await setup(hass)
    data = snapshot(hass, entry.runtime_data)
    ac = data["consumers"][0]
    assert ac["kind"] == "air_conditioner"
    assert ac["ac_mode"] == "heat"
    assert ac["ac_modes"] == ["heat", "cool"]
    assert ac["room_temp_c"] == 19.5
    assert ac["target_temp_c"] == 22.0
    assert ac["can_temper"] is False


async def test_set_ac_mode_over_websocket(hass, hass_ws_client, relays, thermostat):
    entry = await setup(hass)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "gaussolar/set_ac_mode", "consumer_id": ac_id(entry), "ac_mode": "cool"}
    )
    assert (await client.receive_json())["success"]
    await client.send_json_auto_id(
        {"type": "gaussolar/set_ac_mode", "consumer_id": ac_id(entry), "ac_mode": "dry"}
    )
    assert not (await client.receive_json())["success"]
    # A thermostat without "cool": refused.
    hass.states.async_set(AC, "off", {"hvac_modes": ["off", "heat"]})
    await client.send_json_auto_id(
        {"type": "gaussolar/set_ac_mode", "consumer_id": ac_id(entry), "ac_mode": "cool"}
    )
    result = await client.receive_json()
    assert result["error"]["code"] == "invalid_ac_mode"


async def test_reserves_half_its_maximum_then_trusts_its_meter(
    hass, freezer, relays, thermostat
):
    midday(freezer)
    await setup(hass)  # maximum 1000 W
    hass.states.async_set("sensor.pv", "3000", W)
    await advance(hass, freezer, 5.5)
    assert state(hass, AC) == "heat"
    set_ac(hass, "heat", power=1400)  # start-up peak: not trusted yet
    await advance(hass, freezer, 1)
    assert state(hass, "sensor.gaussolar_committed_power") == "500.0"
    await advance(hass, freezer, 4.5)
    assert state(hass, "sensor.gaussolar_committed_power") == "1400.0"


async def test_compressor_rests_before_starting_again(
    hass, freezer, relays, thermostat
):
    midday(freezer)
    await setup(hass)
    hass.states.async_set("sensor.pv", "3000", W)
    await advance(hass, freezer, 5.5)
    hass.states.async_set("sensor.pv", "800", W)
    await advance(hass, freezer, 1.5)
    assert state(hass, AC) == "off"
    # Sun again at once: not before the 5-minute rest (nor the start wait).
    hass.states.async_set("sensor.pv", "3000", W)
    await advance(hass, freezer, 4.5)
    assert state(hass, AC) == "off"
    await advance(hass, freezer, 1.5)
    assert state(hass, AC) == "heat"
