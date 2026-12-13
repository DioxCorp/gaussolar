"""Simulated appliances for the GausSolar TEST Home Assistant only."""

from __future__ import annotations

from dataclasses import dataclass

DOMAIN = "gaussolar_sim"

ROOM_TEMP_ENTITY = "input_number.sim_room_temp"  # From dev/packages.
DEFAULT_ROOM_TEMP_C = 18.0
STANDBY_W = 8.0  # Draw while its own thermostat has cut.
TICK_S = 10
HEAT_C_PER_TICK = 1.5  # Fast on purpose: ~10 min from cold to cut.
COOL_FRACTION_PER_TICK = 0.02
THERMOSTAT_CUT_C = 90.0
THERMOSTAT_RESUME_C = 80.0


@dataclass(frozen=True)
class Appliance:
    key: str
    name: str
    power_w: float
    probes: bool
    internal_is_second: bool = False  # Add-on probe order, as on a Shelly.


APPLIANCES = (
    Appliance("water_heater", "Sim Termo", 2000, probes=False),
    Appliance("radiator_1", "Sim Radiador 1", 1600, probes=True),
    Appliance(
        "radiator_2", "Sim Radiador 2", 1600, probes=True, internal_is_second=True
    ),
    Appliance("radiator_3", "Sim Radiador 3", 1000, probes=False),
)
