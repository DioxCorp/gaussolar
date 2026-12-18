"""Circuits from the Energy dashboard's hierarchy."""

import importlib.util
import sys
from pathlib import Path

_path = Path(__file__).parents[1] / "custom_components" / "gaussolar" / "circuits.py"
_spec = importlib.util.spec_from_file_location("gaussolar_circuits", _path)
circuits = importlib.util.module_from_spec(_spec)
sys.modules["gaussolar_circuits"] = circuits
_spec.loader.exec_module(circuits)

DEVICES = [
    {"stat_consumption": "sensor.floor_kwh", "name": "Second floor", "stat_rate": "sensor.floor_w"},
    {"stat_consumption": "sensor.pc_kwh", "name": "PC", "included_in_stat": "sensor.floor_kwh"},
    {"stat_consumption": "sensor.room_kwh", "name": "Room", "included_in_stat": "sensor.floor_kwh"},
    {"stat_consumption": "sensor.rad_kwh", "name": "Radiator", "stat_rate": "sensor.rad_w",
     "included_in_stat": "sensor.room_kwh"},
    {"stat_consumption": "sensor.heater_est", "name": "Heater", "included_in_stat": "sensor.floor_kwh"},
    {"stat_consumption": "sensor.fridge_kwh", "name": "Fridge"},
]


def test_devices_holding_others_are_circuits_with_every_consumer_below():
    found = circuits.find_circuits(
        DEVICES, {"rad": ["sensor.rad_w"], "heater": ["sensor.heater_est"], "fridge": ["sensor.fridge_kwh"]}
    )
    assert set(found) == {"sensor.floor_kwh", "sensor.room_kwh"}
    floor = found["sensor.floor_kwh"]
    assert floor.name == "Second floor"
    assert floor.power_sensor == "sensor.floor_w"
    assert floor.children == ("PC", "Room", "Heater")
    assert floor.load_ids == {"rad", "heater"}
    assert found["sensor.room_kwh"].load_ids == {"rad"}


def test_loops_and_unknown_parents_are_ignored():
    devices = [
        {"stat_consumption": "a", "included_in_stat": "b"},
        {"stat_consumption": "b", "included_in_stat": "a"},
        {"stat_consumption": "c", "included_in_stat": "missing"},
    ]
    found = circuits.find_circuits(devices, {"x": ["a"]})
    assert found["b"].load_ids == {"x"}
    assert "missing" not in found
