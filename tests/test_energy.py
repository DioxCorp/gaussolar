"""Energy dashboard: each consumer as an individual device."""

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.gaussolar.const import (
    CONF_AC_SYSTEM,
    CONF_BASE_LOAD_W,
    CONF_CIRCUIT,
    CONF_CIRCUIT_SENSOR,
    CONF_ENERGY_PARENT,
    CONF_LIMIT_A,
    SUBENTRY_CIRCUIT,
    CONF_KIND,
    CONF_POWER_SENSOR,
    CONF_SWITCH,
    CONF_PRODUCTION_SENSORS,
    DOMAIN,
)

from .test_manager import (  # noqa: F401
    W,
    advance,
    auto_enable_custom_integrations,
    consumer,
    relays,
)

MAC = "aabbccddeeff"


def meter(
    hass: HomeAssistant, channels: tuple[str, ...] = ("0", "1"), kwh_disabled: bool = False
) -> MockConfigEntry:
    """A two-channel meter like a Shelly Plus 2PM: power and kWh on (or the
    kWh counter disabled by its integration); returned energy disabled."""
    entry = MockConfigEntry(domain="shelly")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("shelly", MAC)}
    )
    registry = er.async_get(hass)
    for n, channel in enumerate(channels):
        key = f"rad{n + 1}"
        hass.states.async_remove(f"sensor.{key}_power")  # Free the entity id.
        registry.async_get_or_create(
            "sensor", "shelly", f"{MAC}-switch:{channel}-power",
            config_entry=entry, device_id=device.id,
            suggested_object_id=f"{key}_power",
            original_device_class="power", unit_of_measurement="W",
        )
        for kind in ("energy", "ret_energy"):
            registry.async_get_or_create(
                "sensor", "shelly", f"{MAC}-switch:{channel}-{kind}",
                config_entry=entry, device_id=device.id,
                suggested_object_id=f"{key}_{kind}",
                original_device_class="energy", unit_of_measurement="kWh",
                disabled_by=(
                    er.RegistryEntryDisabler.INTEGRATION
                    if kind == "ret_energy" or kwh_disabled
                    else None
                ),
            )
        hass.states.async_set(f"sensor.{key}_power", "0", W)
    return entry


def energy_prefs(hass_storage, devices: list[dict]) -> None:
    hass_storage["energy"] = {
        "version": 1,
        "minor_version": 3,
        "key": "energy",
        "data": {
            "energy_sources": [],
            "device_consumption": devices,
            "device_consumption_water": [],
            "device_consumption_gas": [],
        },
    }


async def devices(hass: HomeAssistant) -> list[dict]:
    from homeassistant.components.energy.data import async_get_manager

    return (await async_get_manager(hass)).data["device_consumption"]


async def setup(hass: HomeAssistant, *subentries) -> MockConfigEntry:
    hass.config.components.add("energy")
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={CONF_PRODUCTION_SENSORS: ["sensor.pv"], CONF_BASE_LOAD_W: 600.0},
        options={"start_delay_min": 10},  # written with the old 10-minute wait
        subentries_data=list(subentries)
        or [consumer("rad1", "Radiador 1"), consumer("rad2", "Radiador 2")],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_a_disabled_counter_is_not_enabled_but_reported(hass, hass_storage, relays):
    from homeassistant.helpers import issue_registry as ir

    meter(hass, kwh_disabled=True)
    energy_prefs(hass_storage, [])
    await setup(hass)
    registry = er.async_get(hass)
    for key in ("rad1", "rad2"):
        # Another integration's entity: left as it is.
        assert registry.async_get(f"sensor.{key}_energy").disabled_by is not None
    # An estimate is used meanwhile.
    assert [d["stat_consumption"] for d in await devices(hass)] == [
        "sensor.radiador_1_estimated_energy",
        "sensor.radiador_2_estimated_energy",
    ]
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "disabled_counters")
    assert issue is not None
    assert issue.translation_placeholders["entities"] == "- sensor.rad1_energy\n- sensor.rad2_energy"
    # The user enables one: GausSolar reloads and uses it.
    registry.async_update_entity("sensor.rad1_energy", disabled_by=None)
    await hass.async_block_till_done()
    assert sorted(d["stat_consumption"] for d in await devices(hass)) == [
        "sensor.rad1_energy",
        "sensor.radiador_2_estimated_energy",
    ]
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "disabled_counters")
    assert issue.translation_placeholders["entities"] == "- sensor.rad2_energy"


async def test_the_dashboard_can_be_left_alone(hass, hass_storage, relays):
    meter(hass)
    energy_prefs(hass_storage, [])
    entry = await setup(hass)
    assert len(await devices(hass)) == 2
    hass.config_entries.async_update_entry(entry, data={**entry.data, "energy_dashboard": False})
    await hass.async_block_till_done()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert await devices(hass) == []  # what it had added is taken out


async def test_meter_counter_is_added(hass, hass_storage, relays):
    meter(hass)
    energy_prefs(hass_storage, [])
    await setup(hass)
    assert await devices(hass) == [
        {"stat_consumption": "sensor.rad1_energy", "name": "Radiador 1", "stat_rate": "sensor.rad1_power"},
        {"stat_consumption": "sensor.rad2_energy", "name": "Radiador 2", "stat_rate": "sensor.rad2_power"},
    ]
    # With its own meter, no estimated counter.
    assert hass.states.get("sensor.radiador_1_estimated_energy") is None


async def test_entry_added_by_hand_is_kept(hass, hass_storage, relays):
    meter(hass)
    mine = {"stat_consumption": "sensor.rad1_energy", "name": "Mi radiador"}
    energy_prefs(hass_storage, [mine])
    entry = await setup(hass)
    assert (await devices(hass))[0] == mine
    assert len(await devices(hass)) == 2
    # Removing the consumer leaves the user's entry alone.
    for sub in list(entry.subentries.values()):
        hass.config_entries.async_remove_subentry(entry, sub.subentry_id)
    await hass.async_block_till_done()
    assert await devices(hass) == [mine]


async def test_removed_consumer_is_taken_out(hass, hass_storage, relays):
    meter(hass)
    energy_prefs(hass_storage, [])
    entry = await setup(hass)
    rad2 = next(s for s in entry.subentries.values() if s.title == "Radiador 2")
    hass.config_entries.async_remove_subentry(entry, rad2.subentry_id)
    await hass.async_block_till_done()
    assert [d["stat_consumption"] for d in await devices(hass)] == ["sensor.rad1_energy"]


async def test_entry_removed_by_hand_is_not_added_again(hass, hass_storage, relays):
    from homeassistant.components.energy.data import async_get_manager

    meter(hass)
    energy_prefs(hass_storage, [])
    entry = await setup(hass)
    manager = await async_get_manager(hass)
    await manager.async_update({"device_consumption": (await devices(hass))[1:]})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert [d["stat_consumption"] for d in await devices(hass)] == ["sensor.rad2_energy"]


async def test_gaussolar_removed_takes_its_entries_out(hass, hass_storage, relays):
    meter(hass)
    other = {"stat_consumption": "sensor.fridge_energy"}
    energy_prefs(hass_storage, [other])
    entry = await setup(hass)
    assert len(await devices(hass)) == 3
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert await devices(hass) == [other]


async def test_no_meter_gets_an_estimate(hass, hass_storage, freezer, relays):
    energy_prefs(hass_storage, [])
    sub = consumer("rad1", "Radiador 1")
    del sub["data"][CONF_POWER_SENSOR]
    await setup(hass, sub)
    entity = "sensor.radiador_1_estimated_energy"
    assert await devices(hass) == [{"stat_consumption": entity, "name": "Radiador 1"}]
    assert float(hass.states.get(entity).state) == 0
    hass.states.async_set("sensor.pv", "3000", W)
    await advance(hass, freezer, 10.5)
    assert hass.states.get("switch.rad1").state == "on"
    await advance(hass, freezer, 30)
    # 1600 W for about half an hour.
    assert float(hass.states.get(entity).state) == pytest.approx(0.8, abs=0.05)


async def test_the_estimate_is_kept_up_to_the_reload(hass, hass_storage, freezer, relays):
    energy_prefs(hass_storage, [])
    sub = consumer("rad1", "Radiador 1")
    del sub["data"][CONF_POWER_SENSOR]
    entry = await setup(hass, sub)
    entity = "sensor.radiador_1_estimated_energy"
    hass.states.async_set("sensor.pv", "3000", W)
    await advance(hass, freezer, 10.5)
    assert hass.states.get("switch.rad1").state == "on"
    # 33 minutes on: the last 3 since the 5-minute update.
    await advance(hass, freezer, 33)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert float(hass.states.get(entity).state) == pytest.approx(1.6 * 33 / 60, abs=0.02)


async def test_shared_meter_gets_an_estimate(hass, hass_storage, relays):
    meter(hass)
    energy_prefs(hass_storage, [])
    rad2 = consumer("rad2", "Radiador 2")
    rad2["data"][CONF_POWER_SENSOR] = "sensor.rad1_power"
    await setup(hass, consumer("rad1", "Radiador 1"), rad2)
    assert [d["stat_consumption"] for d in await devices(hass)] == [
        "sensor.radiador_1_estimated_energy",
        "sensor.radiador_2_estimated_energy",
    ]


async def test_included_in_a_floor_meter(hass, hass_storage, relays):
    meter(hass)
    floor = {"stat_consumption": "sensor.floor_energy"}
    energy_prefs(hass_storage, [floor])
    rad1 = consumer("rad1", "Radiador 1")
    rad1["data"][CONF_ENERGY_PARENT] = "sensor.floor_energy"
    rad2 = consumer("rad2", "Radiador 2")
    rad2["data"][CONF_ENERGY_PARENT] = "sensor.not_in_energy"
    await setup(hass, rad1, rad2)
    found = {d["stat_consumption"]: d for d in await devices(hass)}
    assert found["sensor.rad1_energy"]["included_in_stat"] == "sensor.floor_energy"
    assert "included_in_stat" not in found["sensor.rad2_energy"]


async def test_own_counter_as_parent_is_ignored(hass, hass_storage, relays, caplog):
    meter(hass)
    energy_prefs(hass_storage, [])
    rad1 = consumer("rad1", "Radiador 1")
    rad1["data"][CONF_ENERGY_PARENT] = "sensor.rad1_energy"
    await setup(hass, rad1)
    assert await devices(hass) == [
        {"stat_consumption": "sensor.rad1_energy", "name": "Radiador 1", "stat_rate": "sensor.rad1_power"}
    ]
    assert "cannot contain it" not in caplog.text


def multisplit_unit(key: str, title: str, power_sensor: str):
    unit = consumer(key, title)
    unit["data"][CONF_KIND] = "air_conditioner"
    unit["data"][CONF_SWITCH] = f"climate.{key}"
    unit["data"][CONF_AC_SYSTEM] = "multisplit"
    unit["data"][CONF_POWER_SENSOR] = power_sensor
    return unit


async def test_multisplit_meter_is_added_once_for_all_its_units(
    hass, hass_storage, relays
):
    meter(hass)
    energy_prefs(hass_storage, [])
    await setup(
        hass,
        multisplit_unit("ac1", "Aire Salón", "sensor.rad1_power"),
        multisplit_unit("ac2", "Aire Dormitorio", "sensor.rad1_power"),
    )
    assert await devices(hass) == [
        {
            "stat_consumption": "sensor.rad1_energy",
            "stat_rate": "sensor.rad1_power",
            "name": "Aire Salón + Aire Dormitorio",
        }
    ]
    registry = er.async_get(hass)
    assert registry.async_get("sensor.rad1_energy").disabled_by is None
    # Measured: no estimate for its units.
    assert hass.states.get("sensor.aire_salon_estimated_energy") is None


async def test_meter_shared_with_other_loads_gets_estimates(
    hass, hass_storage, relays
):
    meter(hass)
    energy_prefs(hass_storage, [])
    rad2 = consumer("rad2", "Radiador 2")
    rad2["data"][CONF_POWER_SENSOR] = "sensor.rad1_power"
    await setup(hass, multisplit_unit("ac1", "Aire Salón", "sensor.rad1_power"), rad2)
    assert [d["stat_consumption"] for d in await devices(hass)] == [
        "sensor.aire_salon_estimated_energy",
        "sensor.radiador_2_estimated_energy",
    ]


async def test_circuit_is_added_with_its_consumers_inside(hass, hass_storage, relays):
    # Channel 2 of the meter measures the floor's line: the circuit.
    meter(hass, ("0", "1", "2"))
    energy_prefs(hass_storage, [])
    circuit = {
        "data": {CONF_CIRCUIT_SENSOR: "sensor.rad3_power", CONF_LIMIT_A: 25.0},
        "subentry_type": SUBENTRY_CIRCUIT,
        "title": "Segunda planta",
        "unique_id": None,
        "subentry_id": "floor",
    }
    rad2 = consumer("rad2", "Radiador 2")
    rad2["data"][CONF_CIRCUIT] = "floor"
    # Hung from a dashboard device before circuits existed: kept.
    rad1 = consumer("rad1", "Radiador 1")
    rad1["data"][CONF_ENERGY_PARENT] = "sensor.rad3_energy"
    await setup(hass, circuit, rad1, rad2)
    assert await devices(hass) == [
        {"stat_consumption": "sensor.rad3_energy", "name": "Segunda planta", "stat_rate": "sensor.rad3_power"},
        {"stat_consumption": "sensor.rad1_energy", "name": "Radiador 1", "stat_rate": "sensor.rad1_power",
         "included_in_stat": "sensor.rad3_energy"},
        {"stat_consumption": "sensor.rad2_energy", "name": "Radiador 2", "stat_rate": "sensor.rad2_power",
         "included_in_stat": "sensor.rad3_energy"},
    ]


async def test_a_returned_energy_counter_named_in_spanish_is_not_consumption(hass):
    registry = er.async_get(hass)
    entry = MockConfigEntry(domain="mirror")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("mirror", "floor")}
    )

    def add(key, device_class, unit):
        return registry.async_get_or_create(
            "sensor", "mirror", f"sensor.floor_{key}", device_id=device.id,
            original_device_class=device_class, unit_of_measurement=unit,
            suggested_object_id=f"floor_{key}",
        ).entity_id

    current = add("intensidad_de_corriente", "current", "A")
    counter = add("energia", "energy", "kWh")
    add("retorno_de_energia", "energy", "kWh")
    from custom_components.gaussolar.energy import find_counter

    assert find_counter(hass, current).entity_id == counter
