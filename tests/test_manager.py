"""End-to-end tests of the HA glue: sensors -> engine -> relays."""

from datetime import timedelta

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.gaussolar.engine import Mode
from custom_components.gaussolar.const import (
    CONF_BASE_LOAD_W,
    CONF_BATTERY_SENSOR,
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

W = {"device_class": "power", "unit_of_measurement": "W"}


def midday(freezer) -> None:
    """Noon local time, far from the 06:00 cycle reset, for tests that
    run several minutes and keep a load Forced."""
    from homeassistant.util import dt as dt_util

    noon = dt_util.now().replace(hour=12, minute=0, second=0, microsecond=0)
    freezer.move_to(dt_util.as_utc(noon))


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    return


@pytest.fixture(autouse=True)
async def relays(hass: HomeAssistant) -> list[ServiceCall]:
    """Fake switch services that really change the relay state, and the
    radiators' meters follow their relay (1600 W while ON)."""
    calls: list[ServiceCall] = []
    # Loaded first, so its services are replaced by the fakes below
    # (GausSolar has a switch of its own).
    assert await async_setup_component(hass, "switch", {})

    async def handle(call: ServiceCall) -> None:
        calls.append(call)
        new = "on" if call.service == "turn_on" else "off"
        ids = call.data["entity_id"]
        for entity_id in [ids] if isinstance(ids, str) else ids:
            hass.states.async_set(entity_id, new)
            key = entity_id.split(".")[1]
            hass.states.async_set(
                f"sensor.{key}_power", "1600" if new == "on" else "0", W
            )

    hass.services.async_register("switch", "turn_on", handle)
    hass.services.async_register("switch", "turn_off", handle)
    for key in ("rad1", "rad2"):
        hass.states.async_set(f"switch.{key}", "off")
        hass.states.async_set(f"sensor.{key}_power", "0", W)
    hass.states.async_set("sensor.pv", "0", W)
    hass.states.async_set(
        "sensor.battery", "90", {"device_class": "battery", "unit_of_measurement": "%"}
    )
    return calls


def consumer(key: str, title: str) -> ConfigSubentryData:
    return ConfigSubentryData(
        data={
            CONF_KIND: "storage_heater",
            CONF_DEVICE: f"device_{key}",
            CONF_SWITCH: f"switch.{key}",
            CONF_POWER_SENSOR: f"sensor.{key}_power",
            CONF_NOMINAL_POWER_W: 1600.0,
            CONF_CUTOFF_PCT: 10.0,
        },
        subentry_type=SUBENTRY_CONSUMER,
        title=title,
        unique_id=None,
    )


async def setup(hass: HomeAssistant, battery: bool = False) -> MockConfigEntry:
    data = {CONF_PRODUCTION_SENSORS: ["sensor.pv"], CONF_BASE_LOAD_W: 600.0}
    if battery:
        data[CONF_BATTERY_SENSOR] = "sensor.battery"
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data=data,
        # These tests were written with the old 10-minute start wait.
        options={"start_delay_min": 10},
        subentries_data=[consumer("rad1", "Radiador 1"), consumer("rad2", "Radiador 2")],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def advance(hass: HomeAssistant, freezer, minutes: float) -> None:
    """Move the clock forward in 10 s steps, like real sensors updating."""
    for _ in range(int(minutes * 6)):
        freezer.tick(timedelta(seconds=10))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()


def state(hass: HomeAssistant, entity_id: str) -> str:
    return hass.states.get(entity_id).state


async def test_relay_on_at_start_is_switched_off(hass, relays):
    hass.states.async_set("switch.rad1", "on")
    await setup(hass)
    assert state(hass, "switch.rad1") == "off"
    assert state(hass, "sensor.radiador_1_state") == "waiting"


async def test_starts_after_10_minutes_of_surplus_in_priority_order(
    hass, freezer, relays
):
    await setup(hass)
    # 600 base + 1.25 x 1600 = 2600 W for the first radiator.
    hass.states.async_set("sensor.pv", "3000", W)
    await advance(hass, freezer, 9.5)
    assert state(hass, "switch.rad1") == "off"
    await advance(hass, freezer, 1)
    assert state(hass, "switch.rad1") == "on"
    assert state(hass, "switch.rad2") == "off"
    assert state(hass, "sensor.radiador_1_state") == "charging"
    assert state(hass, "sensor.radiador_2_state") == "waiting"
    assert state(hass, "sensor.gaussolar_committed_power") == "1600.0"
    assert state(hass, "sensor.gaussolar_solar_production") == "3000.0"


async def test_low_production_switches_off_after_one_minute(hass, freezer, relays):
    await setup(hass)
    hass.states.async_set("sensor.pv", "3000", W)
    await advance(hass, freezer, 10.5)
    assert state(hass, "switch.rad1") == "on"
    hass.states.async_set("sensor.pv", "1000", W)  # < 600 + 1600
    await advance(hass, freezer, 0.5)
    assert state(hass, "switch.rad1") == "on"
    await advance(hass, freezer, 1)
    assert state(hass, "switch.rad1") == "off"
    assert state(hass, "sensor.radiador_1_state") == "waiting"


async def test_relay_switched_on_by_hand_becomes_forced(hass, freezer, relays):
    midday(freezer)
    entry = await setup(hass)
    manager = entry.runtime_data
    rad2 = manager.consumers[1].id
    # Someone presses the relay's own button (or uses its app).
    hass.states.async_set("switch.rad2", "on")
    hass.states.async_set("sensor.rad2_power", "1600", W)  # and it draws
    await advance(hass, freezer, 5)
    assert state(hass, "switch.rad2") == "on"
    assert manager.mode_of(rad2) is Mode.FORCED
    assert state(hass, "sensor.radiador_2_state") == "forced"
    assert not [c for c in relays if c.service == "turn_off"]


async def test_relay_switched_off_by_hand_goes_back_to_automatic(hass, freezer, relays):
    entry = await setup(hass)
    manager = entry.runtime_data
    rad1 = manager.consumers[0].id
    hass.states.async_set("sensor.pv", "3000", W)
    await advance(hass, freezer, 10.5)
    assert state(hass, "switch.rad1") == "on"
    hass.states.async_set("switch.rad1", "off")  # Switched off by hand.
    await advance(hass, freezer, 5)
    assert state(hass, "switch.rad1") == "off"  # Not switched back on...
    assert manager.mode_of(rad1) is Mode.AUTO
    assert state(hass, "sensor.radiador_1_state") == "waiting"
    assert state(hass, "sensor.gaussolar_committed_power") == "0"
    await advance(hass, freezer, 6)  # ...until its normal 10 minutes.
    assert state(hass, "switch.rad1") == "on"


async def test_forced_relay_switched_off_by_hand_goes_back_to_automatic(
    hass, freezer, relays
):
    entry = await setup(hass)
    manager = entry.runtime_data
    rad2 = manager.consumers[1].id
    manager.set_mode(rad2, Mode.FORCED)
    await hass.async_block_till_done()
    assert state(hass, "switch.rad2") == "on"
    await advance(hass, freezer, 2)  # Past GausSolar's own order.
    hass.states.async_set("switch.rad2", "off")
    await advance(hass, freezer, 3)
    assert state(hass, "switch.rad2") == "off"
    assert manager.mode_of(rad2) is Mode.AUTO


async def test_discharged_is_remembered_across_a_restart(hass, freezer, relays):
    entry = await setup(hass)
    hass.states.async_set("sensor.pv", "3000", W)
    await advance(hass, freezer, 10.5)
    assert state(hass, "switch.rad1") == "on"
    # Its own thermostat cuts: standby draw, below 1/10 for a minute.
    hass.states.async_set("sensor.rad1_power", "8", W)
    await advance(hass, freezer, 2.5)
    assert state(hass, "sensor.radiador_1_state") == "discharged"
    assert state(hass, "switch.rad1") == "off"

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert state(hass, "sensor.radiador_1_state") == "discharged"
    # Radiador 1 handed its slot over: Radiador 2 started after one minute.
    assert state(hass, "sensor.radiador_2_state") == "charging"


async def test_battery_low_sensor_only_with_a_battery(hass, relays):
    await setup(hass)
    assert hass.states.get("binary_sensor.gaussolar_low_battery") is None


async def test_battery_low_sensor(hass, relays):
    await setup(hass, battery=True)
    assert state(hass, "binary_sensor.gaussolar_low_battery") == "off"
    hass.states.async_set(
        "sensor.battery", "30", {"device_class": "battery", "unit_of_measurement": "%"}
    )
    await hass.async_block_till_done()
    assert state(hass, "binary_sensor.gaussolar_low_battery") == "on"



async def test_panel_shows_the_start_countdown(hass, freezer, relays):
    from custom_components.gaussolar.panel import snapshot

    entry = await setup(hass)
    manager = entry.runtime_data
    assert snapshot(hass, manager)["starting"] is None
    hass.states.async_set("sensor.pv", "3000", W)
    await advance(hass, freezer, 2)
    starting = snapshot(hass, manager)["starting"]
    assert starting["id"] == manager.consumers[0].id
    wait = manager.engine.config.start_delay.total_seconds()
    assert wait - 2 * 60 - 5 <= starting["in_s"] <= wait - 2 * 60 + 5
    await advance(hass, freezer, wait / 60)
    assert state(hass, "switch.rad1") == "on"
    starting = snapshot(hass, manager)["starting"]
    assert starting is None or starting["id"] != manager.consumers[0].id
