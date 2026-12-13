"""Physics of one simulated appliance (no Home Assistant imports)."""

from __future__ import annotations

from collections.abc import Callable

from .const import (
    COOL_FRACTION_PER_TICK,
    HEAT_C_PER_TICK,
    STANDBY_W,
    THERMOSTAT_CUT_C,
    THERMOSTAT_RESUME_C,
    Appliance,
)


class SimAppliance:
    def __init__(self, appliance: Appliance, room_c: float) -> None:
        self.appliance = appliance
        self.relay_on = False
        self.manual_cut = False  # "Termostato cortado" test switch.
        self.meter_fail = False
        self.probe_fail = False
        self.internal_c = room_c
        self.room_c = room_c
        self._auto_cut = False
        self._listeners: list[Callable[[], None]] = []

    @property
    def thermostat_cut(self) -> bool:
        return self.manual_cut or self._auto_cut

    @property
    def power_w(self) -> float:
        if not self.relay_on:
            return 0.0
        return STANDBY_W if self.thermostat_cut else self.appliance.power_w

    def listen(self, callback: Callable[[], None]) -> None:
        self._listeners.append(callback)

    def changed(self) -> None:
        for callback in self._listeners:
            callback()

    def tick(self, room_c: float) -> None:
        self.room_c = room_c
        if self.appliance.probes:
            if self.power_w > STANDBY_W:
                self.internal_c += HEAT_C_PER_TICK
            else:
                self.internal_c += (room_c - self.internal_c) * COOL_FRACTION_PER_TICK
            if self.internal_c >= THERMOSTAT_CUT_C:
                self._auto_cut = True
            elif self.internal_c <= THERMOSTAT_RESUME_C:
                self._auto_cut = False
        self.changed()

    @property
    def room_probe_c(self) -> float:
        """The probe outside the heater: the room, a bit warmer while on."""
        return self.room_c + (1.0 if self.power_w > STANDBY_W else 0.0)
