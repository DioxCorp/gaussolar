"""Tests for the consumer subentry flow (add / edit a consumer)."""

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant import config_entries
from homeassistant.config_entries import ConfigSubentry, ConfigSubentryData
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
)

from custom_components.gaussolar import energy
from custom_components.gaussolar.const import (
    CONF_ENERGY_PARENT,
    CONF_AC_SYSTEM,
    CONF_AREA,
    CONF_BASE_LOAD_W,
    CONF_CUTOFF_PCT,
    CONF_DEVICE,
    CONF_CIRCUIT,
    CONF_CIRCUIT_SENSOR,
    CONF_LIMIT_A,
    SUBENTRY_CIRCUIT,
    CONF_MEASURE,
    CONF_INTERNAL_TEMP_SENSOR,
    CONF_KIND,
    CONF_MAX_ROOM_TEMP_C,
    CONF_NAME,
    CONF_NOMINAL_POWER_W,
    CONF_POWER_SENSOR,
    CONF_PRODUCTION_SENSORS,
    CONF_ROOM_TEMP_SENSOR,
    CONF_SWITCH,
    DOMAIN,
    SUBENTRY_CONSUMER,
)

STORAGE = "storage_heater"
RESISTIVE = "resistive_load"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    return


def add_device(hass: HomeAssistant, key: str, probes: tuple[float, ...] = ()) -> str:
    """A Shelly-like device: relay, power meter, add-on probes and a
    diagnostic chip temperature. Returns the device id."""
    vendor = MockConfigEntry(domain="vendor")
    vendor.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=vendor.entry_id, identifiers={("vendor", key)}, name=key
    )
    registry = er.async_get(hass)

    def entity(domain, uid, object_id, state, category=None, **attrs):
        registry.async_get_or_create(
            domain,
            "vendor",
            f"{key}_{uid}",
            suggested_object_id=object_id,
            device_id=device.id,
            original_device_class=attrs.get("device_class"),
            unit_of_measurement=attrs.get("unit_of_measurement"),
            entity_category=category,
        )
        hass.states.async_set(f"{domain}.{object_id}", state, attrs)

    entity("switch", "relay", key, "off")
    entity(
        "sensor", "power", f"{key}_power", "0",
        device_class="power", unit_of_measurement="W",
    )
    for n, value in enumerate(probes):
        suffix = "" if n == 0 else f"_{n + 1}"
        entity(
            "sensor", f"temp{n}", f"{key}_temperature{suffix}", str(value),
            device_class="temperature", unit_of_measurement="°C",
        )
    entity(
        "sensor", "chip", f"{key}_device_temperature", "45",
        category=EntityCategory.DIAGNOSTIC,
        device_class="temperature", unit_of_measurement="°C",
    )
    return device.id


@pytest.fixture
def devices(hass: HomeAssistant) -> dict[str, str]:
    hass.states.async_set(
        "sensor.room", "21", {"device_class": "temperature", "unit_of_measurement": "°C"}
    )
    return {
        "p0": add_device(hass, "p0", probes=(82.1, 17.4)),  # Charged recently.
        "p1": add_device(hass, "p1", probes=(7.9, 7.9)),  # Cold room.
        "p2": add_device(hass, "p2"),  # No probes.
        "boiler": add_device(hass, "boiler"),
    }


P0_DATA = {
    CONF_KIND: STORAGE,
    CONF_SWITCH: "switch.p0",
    CONF_POWER_SENSOR: "sensor.p0_power",
    CONF_NOMINAL_POWER_W: 1900.0,
    CONF_CUTOFF_PCT: 10.0,
    CONF_INTERNAL_TEMP_SENSOR: "sensor.p0_temperature",
    CONF_ROOM_TEMP_SENSOR: "sensor.p0_temperature_2",
    CONF_MAX_ROOM_TEMP_C: 23.0,
}


@pytest.fixture
def entry(hass: HomeAssistant, devices) -> MockConfigEntry:
    """GausSolar with one consumer already added: p0 as a storage heater."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={CONF_PRODUCTION_SENSORS: ["sensor.pv1"], CONF_BASE_LOAD_W: 600.0},
        subentries_data=[
            ConfigSubentryData(
                data={**P0_DATA, CONF_DEVICE: devices["p0"]},
                subentry_type=SUBENTRY_CONSUMER,
                title="Radiador P0",
                unique_id=None,
            )
        ],
    )
    entry.add_to_hass(hass)
    return entry


def consumers(entry: MockConfigEntry) -> dict[str, dict]:
    return {sub.title: dict(sub.data) for sub in entry.subentries.values()}


def suggested(result, field: str):
    for key in result["data_schema"].schema:
        if key == field:
            return (key.description or {}).get("suggested_value")
    raise KeyError(field)


def excluded(result, field: str) -> list[str]:
    for key, value in result["data_schema"].schema.items():
        if key == field:
            return value.config.get("exclude_entities", [])
    raise KeyError(field)


def options(result, field: str) -> list[str]:
    for key, value in result["data_schema"].schema.items():
        if key == field:
            return [o["value"] for o in value.config["options"]]
    raise KeyError(field)


async def start(hass, entry, kind, name, device_id, area=None):
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_CONSUMER),
        context={"source": config_entries.SOURCE_USER},
    )
    assert result["step_id"] == "user"
    data = {CONF_KIND: kind, CONF_NAME: name, CONF_DEVICE: device_id}
    if area:
        data[CONF_AREA] = area
    return await step(hass, result, data)


@pytest.fixture
def dashboard(monkeypatch) -> dict:
    """A fake Energy dashboard: its devices (the form only reads them)."""
    data = {"devices": []}

    async def devices(hass):
        return [dict(d) for d in data["devices"]]

    monkeypatch.setattr(energy, "async_devices", devices)
    return data


async def step(hass, result, user_input):
    return await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input
    )


async def test_resistive_load_prefills_relay_and_meter_from_the_device(
    hass, entry, devices
):
    result = await start(hass, entry, RESISTIVE, "Termo", devices["boiler"])
    assert result["step_id"] == "appliance"
    assert suggested(result, CONF_SWITCH) == "switch.boiler"
    assert suggested(result, CONF_POWER_SENSOR) == "sensor.boiler_power"
    assert suggested(result, CONF_NOMINAL_POWER_W) is None  # Must be typed.

    result = await step(
        hass,
        result,
        {
            CONF_SWITCH: "switch.boiler",
            CONF_POWER_SENSOR: "sensor.boiler_power",
            CONF_NOMINAL_POWER_W: 1700,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert consumers(entry)["Termo"] == {
        CONF_KIND: RESISTIVE,
        CONF_DEVICE: devices["boiler"],
        CONF_SWITCH: "switch.boiler",
        CONF_POWER_SENSOR: "sensor.boiler_power",
        CONF_NOMINAL_POWER_W: 1700.0,
        CONF_CUTOFF_PCT: 10.0,  # Default, not asked.
    }


async def test_nominal_power_below_500_w_is_an_error(hass, entry, devices):
    result = await start(hass, entry, RESISTIVE, "Termo", devices["boiler"])
    result = await step(
        hass, result, {CONF_SWITCH: "switch.boiler", CONF_NOMINAL_POWER_W: 499}
    )
    assert result["step_id"] == "appliance"
    assert result["errors"] == {CONF_NOMINAL_POWER_W: "nominal_power_too_low"}


def add_circuit(hass, entry, title="Segunda planta", limit=25.0) -> str:
    sub = ConfigSubentry(
        data={CONF_CIRCUIT_SENSOR: "sensor.floor_current", CONF_LIMIT_A: limit},
        subentry_type=SUBENTRY_CIRCUIT,
        title=title,
        unique_id=None,
    )
    hass.config_entries.async_add_subentry(entry, sub)
    return sub.subentry_id


async def test_without_circuits_the_circuit_is_not_asked(hass, entry, devices, dashboard):
    result = await start(hass, entry, RESISTIVE, "Termo", devices["boiler"])
    result = await step(
        hass, result,
        {CONF_SWITCH: "switch.boiler", CONF_POWER_SENSOR: "sensor.boiler_power", CONF_NOMINAL_POWER_W: 1700},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert CONF_CIRCUIT not in consumers(entry)["Termo"]


async def test_circuit_step_lists_only_the_circuits_set_up(hass, entry, devices, dashboard):
    floor = add_circuit(hass, entry)
    result = await start(hass, entry, RESISTIVE, "Termo", devices["boiler"])
    result = await step(
        hass, result,
        {CONF_SWITCH: "switch.boiler", CONF_POWER_SENSOR: "sensor.boiler_power", CONF_NOMINAL_POWER_W: 1700},
    )
    assert result["step_id"] == "circuit"
    assert options(result, CONF_CIRCUIT) == ["main", floor]
    result = await step(hass, result, {CONF_CIRCUIT: floor})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert consumers(entry)["Termo"][CONF_CIRCUIT] == floor


async def test_main_panel_leaves_the_dashboard_alone(hass, entry, devices, dashboard):
    add_circuit(hass, entry)
    result = await start(hass, entry, RESISTIVE, "Termo", devices["boiler"])
    result = await step(
        hass, result,
        {CONF_SWITCH: "switch.boiler", CONF_POWER_SENSOR: "sensor.boiler_power", CONF_NOMINAL_POWER_W: 1700},
    )
    result = await step(hass, result, {CONF_CIRCUIT: "main"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert CONF_CIRCUIT not in consumers(entry)["Termo"]
    # The form never rewrites Energy dashboard entries (GausSolar's own are
    # updated on reload; the user's are left as they are).
    assert CONF_ENERGY_PARENT not in consumers(entry)["Termo"]


async def test_relay_belongs_to_one_consumer_but_meter_may_be_shared(
    hass, entry, devices
):
    result = await start(hass, entry, RESISTIVE, "Otro", devices["boiler"])
    # p0's relay is hidden from the relay list; no meter is hidden.
    assert excluded(result, CONF_SWITCH) == ["switch.p0"]
    assert excluded(result, CONF_POWER_SENSOR) == []

    result = await step(
        hass,
        result,
        {
            CONF_SWITCH: "switch.boiler",
            CONF_POWER_SENSOR: "sensor.p0_power",
            CONF_NOMINAL_POWER_W: 1000,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_storage_heater_full_flow_with_hottest_probe_preselected(
    hass, devices
):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, data={})
    entry.add_to_hass(hass)
    result = await start(hass, entry, STORAGE, "Radiador P0", devices["p0"])
    result = await step(
        hass,
        result,
        {
            CONF_SWITCH: "switch.p0",
            CONF_POWER_SENSOR: "sensor.p0_power",
            CONF_NOMINAL_POWER_W: 1900,
        },
    )
    assert result["step_id"] == "internal_probe"
    # The device's two add-on probes, never its chip temperature.
    assert options(result, CONF_INTERNAL_TEMP_SENSOR) == [
        "sensor.p0_temperature",
        "sensor.p0_temperature_2",
        "none",
        "refresh",
    ]
    # 82.1 °C vs 17.4 °C: the hot one is preselected.
    assert suggested(result, CONF_INTERNAL_TEMP_SENSOR) == "sensor.p0_temperature"

    result = await step(
        hass, result, {CONF_INTERNAL_TEMP_SENSOR: "sensor.p0_temperature"}
    )
    assert result["step_id"] == "room_probe"
    # By elimination, the other probe of the device.
    assert suggested(result, CONF_ROOM_TEMP_SENSOR) == "sensor.p0_temperature_2"

    result = await step(
        hass, result, {CONF_ROOM_TEMP_SENSOR: "sensor.p0_temperature_2"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    data = consumers(entry)["Radiador P0"]
    assert data[CONF_INTERNAL_TEMP_SENSOR] == "sensor.p0_temperature"
    assert data[CONF_ROOM_TEMP_SENSOR] == "sensor.p0_temperature_2"
    assert data[CONF_MAX_ROOM_TEMP_C] == 23.0  # Default, not asked.
    assert data[CONF_CUTOFF_PCT] == 10.0


async def test_equal_probes_preselect_nothing_and_refresh_rereads(
    hass, entry, devices
):
    result = await start(hass, entry, STORAGE, "Radiador P1", devices["p1"])
    result = await step(
        hass, result, {CONF_SWITCH: "switch.p1", CONF_NOMINAL_POWER_W: 1600}
    )
    assert result["step_id"] == "internal_probe"
    assert suggested(result, CONF_INTERNAL_TEMP_SENSOR) is None

    # The user warms one probe by hand and asks to read again.
    hass.states.async_set(
        "sensor.p1_temperature_2",
        "31.0",
        {"device_class": "temperature", "unit_of_measurement": "°C"},
    )
    result = await step(hass, result, {CONF_INTERNAL_TEMP_SENSOR: "refresh"})
    assert result["step_id"] == "internal_probe"
    assert result["errors"] == {}
    assert suggested(result, CONF_INTERNAL_TEMP_SENSOR) == "sensor.p1_temperature_2"


async def test_storage_heater_without_internal_probe(hass, entry, devices):
    result = await start(hass, entry, STORAGE, "Radiador P2", devices["p2"])
    result = await step(
        hass, result, {CONF_SWITCH: "switch.p2", CONF_NOMINAL_POWER_W: 800}
    )
    assert options(result, CONF_INTERNAL_TEMP_SENSOR) == ["none", "refresh"]
    result = await step(hass, result, {CONF_INTERNAL_TEMP_SENSOR: "none"})
    assert result["step_id"] == "room_probe"
    assert suggested(result, CONF_ROOM_TEMP_SENSOR) is None
    result = await step(hass, result, {CONF_ROOM_TEMP_SENSOR: "sensor.room"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    data = consumers(entry)["Radiador P2"]
    assert CONF_INTERNAL_TEMP_SENSOR not in data
    assert data[CONF_ROOM_TEMP_SENSOR] == "sensor.room"


async def test_internal_probes_are_exclusive_room_probes_may_be_shared(
    hass, entry, devices
):
    # A second consumer on p0: both of its probes are already used (one as
    # internal, one as room probe), so neither is offered as internal.
    hass.states.async_set("switch.extra", "off")
    result = await start(hass, entry, STORAGE, "Radiador bis", devices["p0"])
    result = await step(
        hass, result, {CONF_SWITCH: "switch.extra", CONF_NOMINAL_POWER_W: 1000}
    )
    assert options(result, CONF_INTERNAL_TEMP_SENSOR) == ["none", "refresh"]

    result = await step(hass, result, {CONF_INTERNAL_TEMP_SENSOR: "none"})
    # Another consumer's internal probe is hidden from the room probes...
    assert excluded(result, CONF_ROOM_TEMP_SENSOR) == ["sensor.p0_temperature"]
    # ...but its room probe may be shared.
    result = await step(
        hass, result, {CONF_ROOM_TEMP_SENSOR: "sensor.p0_temperature_2"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize(
    ("name", "error"), [("  ", "name_required"), ("radiador p0", "name_in_use")]
)
async def test_invalid_names(hass, entry, devices, name, error):
    result = await start(hass, entry, RESISTIVE, name, devices["boiler"])
    assert result["step_id"] == "user"
    assert result["errors"] == {CONF_NAME: error}


async def test_edit_keeps_own_entities_and_stored_defaults(hass, entry, devices):
    subentry_id = next(iter(entry.subentries))
    sub = entry.subentries[subentry_id]
    hass.config_entries.async_update_subentry(
        entry,
        sub,
        data={**sub.data, CONF_CUTOFF_PCT: 15.0, CONF_MAX_ROOM_TEMP_C: 21.0},
    )
    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    assert result["step_id"] == "reconfigure"
    assert suggested(result, CONF_NAME) == "Radiador P0"
    result = await step(
        hass,
        result,
        {
            CONF_KIND: STORAGE,
            CONF_NAME: "Radiador P0",
            CONF_DEVICE: devices["p0"],
            CONF_AREA: "dormitorio",
        },
    )
    assert suggested(result, CONF_NOMINAL_POWER_W) == 1900.0
    result = await step(
        hass, result, {CONF_SWITCH: "switch.p0", CONF_NOMINAL_POWER_W: 2000}
    )
    # Its own probes are still offered and its choice is kept.
    assert "sensor.p0_temperature" in options(result, CONF_INTERNAL_TEMP_SENSOR)
    assert suggested(result, CONF_INTERNAL_TEMP_SENSOR) == "sensor.p0_temperature"
    result = await step(
        hass, result, {CONF_INTERNAL_TEMP_SENSOR: "sensor.p0_temperature"}
    )
    assert suggested(result, CONF_ROOM_TEMP_SENSOR) == "sensor.p0_temperature_2"
    result = await step(
        hass, result, {CONF_ROOM_TEMP_SENSOR: "sensor.p0_temperature_2"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    data = consumers(entry)["Radiador P0"]
    assert data[CONF_NOMINAL_POWER_W] == 2000.0
    assert data[CONF_AREA] == "dormitorio"
    assert data[CONF_CUTOFF_PCT] == 15.0
    assert data[CONF_MAX_ROOM_TEMP_C] == 21.0


async def test_edit_storage_heater_into_resistive_load_drops_probes(
    hass, entry, devices
):
    subentry_id = next(iter(entry.subentries))
    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    result = await step(
        hass,
        result,
        {CONF_KIND: RESISTIVE, CONF_NAME: "Radiador P0", CONF_DEVICE: devices["p0"]},
    )
    result = await step(
        hass, result, {CONF_SWITCH: "switch.p0", CONF_NOMINAL_POWER_W: 1900}
    )
    assert result["type"] is FlowResultType.ABORT
    data = consumers(entry)["Radiador P0"]
    assert data[CONF_KIND] == RESISTIVE
    for key in (CONF_INTERNAL_TEMP_SENSOR, CONF_ROOM_TEMP_SENSOR, CONF_MAX_ROOM_TEMP_C):
        assert key not in data


async def test_consumers_keep_the_order_they_were_added(hass, entry, devices):
    for name, key in (("Termo", "boiler"), ("Radiador P2", "p2")):
        result = await start(hass, entry, RESISTIVE, name, devices[key])
        result = await step(
            hass, result, {CONF_SWITCH: f"switch.{key}", CONF_NOMINAL_POWER_W: 1000}
        )
        assert result["type"] is FlowResultType.CREATE_ENTRY
    assert list(consumers(entry)) == ["Radiador P0", "Termo", "Radiador P2"]


@pytest.fixture
def fake_relay(hass: HomeAssistant, monkeypatch):
    """switch.boiler really switches; its meter reads `draw` while on.
    Measuring takes no real time."""
    from types import SimpleNamespace

    from custom_components.gaussolar import power_test

    async def no_wait(_seconds):
        return None

    monkeypatch.setattr(power_test, "asyncio", SimpleNamespace(sleep=no_wait))
    draw = {"w": "1532"}

    async def handle(call):
        on = call.service == "turn_on"
        hass.states.async_set("switch.boiler", "on" if on else "off")
        hass.states.async_set(
            "sensor.boiler_power", draw["w"] if on else "0",
            {"device_class": "power", "unit_of_measurement": "W"},
        )

    hass.services.async_register("switch", "turn_on", handle)
    hass.services.async_register("switch", "turn_off", handle)
    return draw


async def start_measuring(
    hass, entry, name, device_id, *, source="user", subentry_id=None,
    switch="switch.boiler", meter="sensor.boiler_power",
):
    """Step 2 with "Measure the power now", through the progress screen."""
    if source == "user":
        result = await hass.config_entries.subentries.async_init(
            (entry.entry_id, SUBENTRY_CONSUMER),
            context={"source": config_entries.SOURCE_USER},
        )
    else:
        result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    result = await step(
        hass, result, {CONF_KIND: RESISTIVE, CONF_NAME: name, CONF_DEVICE: device_id}
    )
    assert result["step_id"] == "appliance"
    chosen = {CONF_SWITCH: switch, CONF_MEASURE: True}
    if meter:
        chosen[CONF_POWER_SENSOR] = meter
    result = await step(hass, result, chosen)
    while result["type"] is FlowResultType.SHOW_PROGRESS:
        await hass.async_block_till_done()
        # The frontend may send anything here: it is not a submitted form.
        result = await step(hass, result, {})
    return result


@pytest.mark.parametrize(("draw", "proposed"), [("1532", 1600), ("1500", 1500), ("901", 1000)])
async def test_measure_in_step_2_prefills_the_power_rounded_up(
    hass, entry, devices, fake_relay, draw, proposed
):
    fake_relay["w"] = draw
    result = await start_measuring(hass, entry, "Termo", devices["boiler"])
    assert result["step_id"] == "appliance_measured"
    assert result["errors"] == {}
    assert result["description_placeholders"]["watts"] == draw
    assert result["description_placeholders"]["proposed"] == str(proposed)
    assert suggested(result, CONF_SWITCH) == "switch.boiler"
    assert suggested(result, CONF_POWER_SENSOR) == "sensor.boiler_power"
    assert suggested(result, CONF_NOMINAL_POWER_W) == proposed
    assert hass.states.get("switch.boiler").state == "off"
    # Nothing is saved until the form is sent; the value can be changed.
    assert "Termo" not in consumers(entry)
    result = await step(
        hass, result,
        {CONF_SWITCH: "switch.boiler", CONF_POWER_SENSOR: "sensor.boiler_power", CONF_NOMINAL_POWER_W: 1700},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    saved = consumers(entry)["Termo"]
    assert saved[CONF_NOMINAL_POWER_W] == 1700
    assert CONF_MEASURE not in saved


async def test_measure_without_consumption_warns(hass, entry, devices, fake_relay):
    fake_relay["w"] = "3"  # Already hot: its thermostat has cut it.
    result = await start_measuring(hass, entry, "Termo", devices["boiler"])
    assert result["step_id"] == "appliance"
    assert result["errors"] == {"base": "no_consumption"}
    assert suggested(result, CONF_SWITCH) == "switch.boiler"
    assert suggested(result, CONF_NOMINAL_POWER_W) is None
    assert hass.states.get("switch.boiler").state == "off"


async def test_measure_needs_a_meter(hass, entry, devices):
    result = await start_measuring(hass, entry, "Termo", devices["boiler"], meter=None)
    assert result["step_id"] == "appliance"
    assert result["errors"] == {CONF_POWER_SENSOR: "measure_needs_meter"}
    assert hass.states.get("switch.boiler").state != "on"
    result = await step(hass, result, {CONF_SWITCH: "switch.boiler"})
    assert result["errors"] == {CONF_NOMINAL_POWER_W: "nominal_power_required"}


async def test_nothing_is_switched_before_the_relay_is_confirmed(
    hass, entry, devices, fake_relay
):
    calls = async_capture_events(hass, "call_service")
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_CONSUMER),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await step(
        hass, result, {CONF_KIND: RESISTIVE, CONF_NAME: "Termo", CONF_DEVICE: devices["boiler"]}
    )
    await hass.async_block_till_done()
    assert result["step_id"] == "appliance"
    assert CONF_MEASURE in result["data_schema"].schema
    assert calls == []


async def test_measure_when_editing_uses_the_stored_relay_and_meter(
    hass, entry, devices, fake_relay
):
    result = await start(hass, entry, RESISTIVE, "Termo", devices["boiler"])
    result = await step(
        hass, result,
        {CONF_SWITCH: "switch.boiler", CONF_POWER_SENSOR: "sensor.boiler_power", CONF_NOMINAL_POWER_W: 900},
    )
    subentry_id = next(
        sid for sid, sub in entry.subentries.items() if sub.title == "Termo"
    )
    result = await start_measuring(
        hass, entry, "Termo", devices["boiler"], source="reconfigure", subentry_id=subentry_id
    )
    assert result["step_id"] == "appliance_measured"
    assert suggested(result, CONF_NOMINAL_POWER_W) == 1600


# -- air conditioners ----------------------------------------------------------


def add_ac_device(hass: HomeAssistant, name: str = "split") -> str:
    """A Midea-like Wi-Fi dongle: thermostat and power meter, no relay."""
    vendor = MockConfigEntry(domain="vendor")
    vendor.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=vendor.entry_id, identifiers={("vendor", name)}, name=name
    )
    registry = er.async_get(hass)
    registry.async_get_or_create(
        "climate", "vendor", f"{name}_climate", suggested_object_id=name, device_id=device.id
    )
    hass.states.async_set(f"climate.{name}", "off", {"hvac_modes": ["off", "cool", "heat"]})
    registry.async_get_or_create(
        "sensor", "vendor", f"{name}_power", suggested_object_id=f"{name}_power",
        device_id=device.id, original_device_class="power", unit_of_measurement="W",
    )
    hass.states.async_set(
        f"sensor.{name}_power", "0", {"device_class": "power", "unit_of_measurement": "W"}
    )
    return device.id


async def test_air_conditioner_asks_for_its_thermostat_then_its_meter(hass, entry, devices):
    device_id = add_ac_device(hass)
    result = await start(hass, entry, "air_conditioner", "Split", device_id)
    assert result["step_id"] == "appliance_ac"
    assert suggested(result, CONF_SWITCH) == "climate.split"
    assert suggested(result, CONF_AC_SYSTEM) == "single"
    result = await step(hass, result, {CONF_SWITCH: "climate.split", CONF_NOMINAL_POWER_W: 1000})
    assert result["step_id"] == "ac_meter"
    result = await step(hass, result, {"other_meter": "sensor.split_power"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert consumers(entry)["Split"] == {
        CONF_KIND: "air_conditioner",
        CONF_DEVICE: device_id,
        CONF_SWITCH: "climate.split",
        CONF_POWER_SENSOR: "sensor.split_power",
        CONF_NOMINAL_POWER_W: 1000.0,
        CONF_CUTOFF_PCT: 10.0,
        CONF_AC_SYSTEM: "single",
    }


async def test_air_conditioner_meter_from_the_energy_dashboard(hass, entry, devices, dashboard):
    area = ar.async_get(hass).async_create("Alvaro")
    device_id = add_ac_device(hass)
    meter_device = add_ac_device(hass, "plug")  # a meter elsewhere, in the same room
    dr.async_get(hass).async_update_device(meter_device, area_id=area.id)
    dashboard["devices"] = [
        {"stat_consumption": "sensor.floor_kwh", "name": "Segunda planta"},
        {"stat_consumption": "sensor.pc_kwh", "name": "PC Alvaro", "stat_rate": "sensor.split_power"},
        {"stat_consumption": "sensor.plug_kwh", "name": "Split Alvaro", "stat_rate": "sensor.plug_power",
         "included_in_stat": "sensor.floor_kwh"},
    ]
    result = await start(hass, entry, "air_conditioner", "AC Alvaro", device_id, area=area.id)
    result = await step(hass, result, {CONF_SWITCH: "climate.split", CONF_NOMINAL_POWER_W: 1300})
    assert result["step_id"] == "ac_meter"
    assert suggested(result, "energy_meter") == "sensor.plug_power"
    result = await step(hass, result, {"energy_meter": "sensor.plug_power"})
    assert result["type"] is FlowResultType.CREATE_ENTRY  # no circuits to choose
    assert consumers(entry)["AC Alvaro"][CONF_POWER_SENSOR] == "sensor.plug_power"


async def test_multisplit_outdoor_unit_is_set_up_once(hass, entry, devices):
    meter = "sensor.shelly_clamp"  # a meter on another device
    hass.states.async_set(meter, "40", {"device_class": "power", "unit_of_measurement": "W"})
    device_a = add_ac_device(hass, "split_a")
    result = await start(hass, entry, "air_conditioner", "Split A", device_a)
    result = await step(
        hass, result,
        {CONF_SWITCH: "climate.split_a", CONF_AC_SYSTEM: "multisplit", CONF_NOMINAL_POWER_W: 1200},
    )
    assert result["step_id"] == "ac_meter"  # no outdoor unit yet
    result = await step(hass, result, {"other_meter": meter})
    assert result["type"] is FlowResultType.CREATE_ENTRY

    device_b = add_ac_device(hass, "split_b")
    result = await start(hass, entry, "air_conditioner", "Split B", device_b)
    result = await step(
        hass, result,
        {CONF_SWITCH: "climate.split_b", CONF_AC_SYSTEM: "multisplit", CONF_NOMINAL_POWER_W: 1200},
    )
    assert result["step_id"] == "ac_machine"
    assert options(result, "ac_machine") == [f"m:{meter}", "new"]
    result = await step(hass, result, {"ac_machine": f"m:{meter}"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    saved = consumers(entry)
    assert saved["Split A"][CONF_POWER_SENSOR] == saved["Split B"][CONF_POWER_SENSOR] == meter
    assert saved["Split B"][CONF_AC_SYSTEM] == "multisplit"


async def test_an_outdoor_unit_deleted_while_choosing_it(hass, entry, devices):
    meter = "sensor.shelly_clamp"
    hass.states.async_set(meter, "40", {"device_class": "power", "unit_of_measurement": "W"})
    result = await start(hass, entry, "air_conditioner", "Split A", add_ac_device(hass, "split_a"))
    result = await step(
        hass, result,
        {CONF_SWITCH: "climate.split_a", CONF_AC_SYSTEM: "multisplit", CONF_NOMINAL_POWER_W: 1200},
    )
    result = await step(hass, result, {"other_meter": meter})
    result = await start(hass, entry, "air_conditioner", "Split B", add_ac_device(hass, "split_b"))
    result = await step(
        hass, result,
        {CONF_SWITCH: "climate.split_b", CONF_AC_SYSTEM: "multisplit", CONF_NOMINAL_POWER_W: 1200},
    )
    assert result["step_id"] == "ac_machine"
    # Split A is deleted while the form is open: no crash, its meter is asked.
    split_a = next(s for s in entry.subentries.values() if s.title == "Split A")
    hass.config_entries.async_remove_subentry(entry, split_a.subentry_id)
    result = await step(hass, result, {"ac_machine": f"m:{meter}"})
    assert result["step_id"] == "ac_meter"


async def test_a_meter_of_another_outdoor_unit_is_refused(hass, entry, devices):
    for name, system in (("Split A", "single"), ("Split B", "single")):
        key = name.lower().replace(" ", "_")
        result = await start(hass, entry, "air_conditioner", name, add_ac_device(hass, key))
        result = await step(
            hass, result, {CONF_SWITCH: f"climate.{key}", CONF_AC_SYSTEM: system, CONF_NOMINAL_POWER_W: 1200}
        )
        result = await step(hass, result, {"other_meter": "sensor.split_a_power"})
    assert result["errors"] == {"base": "meter_of_other_machine"}


async def test_air_conditioner_is_never_measured(hass, entry, devices):
    device_id = add_ac_device(hass)
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_CONSUMER),
        context={"source": config_entries.SOURCE_USER},
    )
    result = await step(
        hass, result,
        {CONF_KIND: "air_conditioner", CONF_NAME: "Split", CONF_DEVICE: device_id},
    )
    assert result["step_id"] == "appliance_ac"
    assert CONF_MEASURE not in result["data_schema"].schema
