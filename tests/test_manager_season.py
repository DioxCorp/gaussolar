"""Season (Heat or Cool) for the whole installation, consumers added while
on, and air conditioners whose mode is changed from outside."""

from datetime import timedelta

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.config_entries import ConfigSubentry, ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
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
from custom_components.gaussolar.engine import Mode

from .test_manager import (  # noqa: F401
    W,
    advance,
    auto_enable_custom_integrations,
    consumer,
    midday,
    relays,
    state,
)
from .test_manager_ac import AC, set_ac, thermostat  # noqa: F401


def ac_consumer() -> ConfigSubentryData:
    return ConfigSubentryData(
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


def water_heater() -> ConfigSubentryData:
    termo = consumer("termo", "Termo")
    termo["data"][CONF_KIND] = "resistive_load"
    return termo


async def setup(hass: HomeAssistant) -> MockConfigEntry:
    hass.states.async_set("switch.termo", "off")
    hass.states.async_set("sensor.termo_power", "0", W)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={CONF_PRODUCTION_SENSORS: ["sensor.pv"], CONF_BASE_LOAD_W: 600.0},
        subentries_data=[ac_consumer(), consumer("rad1", "Radiador 1"), water_heater()],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def ids(entry) -> dict[str, str]:
    return {c.name: c.id for c in entry.runtime_data.consumers}


async def test_cool_sends_air_conditioners_to_cool_and_heaters_off(
    hass, freezer, relays, thermostat
):
    midday(freezer)
    entry = await setup(hass)
    manager = entry.runtime_data
    by_name = ids(entry)
    hass.states.async_set("sensor.pv", "3000", W)
    await advance(hass, freezer, 5.5)
    assert state(hass, AC) == "heat"  # Heat by default
    manager.set_mode(by_name["Termo"], Mode.FORCED)

    manager.set_season("cool")
    await hass.async_block_till_done()
    assert state(hass, AC) == "cool"  # sent at once, not switched off
    assert manager.mode_of(by_name["Radiador 1"]) is Mode.OFF
    assert manager.mode_of(by_name["Termo"]) is Mode.FORCED  # left alone
    assert state(hass, "select.gaussolar_season") == "cool"

    manager.set_season("heat")
    await hass.async_block_till_done()
    assert state(hass, AC) == "heat"
    assert manager.mode_of(by_name["Radiador 1"]) is Mode.AUTO


async def test_new_air_conditioner_starts_in_the_season_mode(
    hass, freezer, relays, thermostat
):
    midday(freezer)
    entry = await setup(hass)
    entry.runtime_data.set_season("cool")
    hass.states.async_set("sensor.pv", "3000", W)
    await advance(hass, freezer, 5.5)
    assert state(hass, AC) == "cool"


async def test_season_survives_a_reload(hass, freezer, relays, thermostat):
    midday(freezer)
    entry = await setup(hass)
    entry.runtime_data.set_season("cool")
    await hass.async_block_till_done()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    manager = entry.runtime_data
    assert manager.season == "cool"
    assert manager.mode_of(ids(entry)["Radiador 1"]) is Mode.OFF


async def test_heaters_stay_off_in_cool_after_the_cycle_reset(
    hass, freezer, relays, thermostat
):
    before = dt_util.now().replace(hour=5, minute=50, second=0, microsecond=0)
    freezer.move_to(dt_util.as_utc(before))
    entry = await setup(hass)
    manager = entry.runtime_data
    manager.set_season("cool")
    await advance(hass, freezer, 15)  # past 06:00
    assert manager.mode_of(ids(entry)["Radiador 1"]) is Mode.OFF


async def test_heaters_stay_off_in_cool_after_a_restart_past_the_reset(
    hass, freezer, relays, thermostat
):
    """Home Assistant down over the cycle reset, with no Forced + Templar
    load saved: the heaters still come back Off in Cool."""
    midday(freezer)
    entry = await setup(hass)
    entry.runtime_data.set_season("cool")
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    freezer.tick(timedelta(days=1))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    manager = entry.runtime_data
    assert manager.engine.forced_temper_phases == {}
    assert manager.mode_of(ids(entry)["Radiador 1"]) is Mode.OFF


async def test_mode_changed_from_outside_makes_it_forced(
    hass, freezer, relays, thermostat
):
    midday(freezer)
    entry = await setup(hass)
    manager = entry.runtime_data
    split = ids(entry)["Split"]
    hass.states.async_set("sensor.pv", "3000", W)
    await advance(hass, freezer, 5.5)
    assert state(hass, AC) == "heat"
    assert manager.mode_of(split) is Mode.AUTO
    await advance(hass, freezer, 1.5)  # past GausSolar's own order
    set_ac(hass, "dry")  # the remote
    await hass.async_block_till_done()
    assert manager.mode_of(split) is Mode.FORCED
    hass.states.async_set("sensor.pv", "0", W)
    await advance(hass, freezer, 3)
    assert state(hass, AC) == "dry"  # Forced, in the user's mode


async def test_consumer_added_while_on_stays_on_forced(hass, freezer, relays, thermostat):
    midday(freezer)
    entry = await setup(hass)
    await advance(hass, freezer, 1)
    hass.states.async_set("switch.rad2", "on")
    hass.states.async_set("sensor.rad2_power", "1600", W)
    hass.config_entries.async_add_subentry(
        entry,
        ConfigSubentry(
            data=consumer("rad2", "Radiador 2")["data"],
            subentry_type=SUBENTRY_CONSUMER,
            title="Radiador 2",
            unique_id=None,
        ),
    )
    await hass.async_block_till_done()
    await advance(hass, freezer, 2)
    manager = entry.runtime_data
    assert manager.mode_of(ids(entry)["Radiador 2"]) is Mode.FORCED
    assert state(hass, "switch.rad2") == "on"
    # The others are not new: a radiator on at a reload is still switched off.
    assert state(hass, "switch.rad1") == "off"
