"""Installation settings changed from the panel's "Ajustes" tab.

Pure Python (no Home Assistant imports): the values, their defaults and
limits, and how they become the engine's ``GlobalConfig``. Stored in the
config entry's options; the base load stays in the entry's data, where the
setup form puts it.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, fields, replace
from datetime import timedelta
from typing import Any

from .engine import GlobalConfig

# Templar ranges: three slots whose temperatures can be changed. A storage
# heater stores the slot id; its label comes from the current temperatures.
TEMPER_RANGE_IDS = ("low", "mid", "high")
# Ids used up to 0.2.0b6, when the ranges could not be changed.
LEGACY_TEMPER_RANGE_IDS = {"30-60": "low", "60-90": "mid", "90-120": "high"}
MAX_TEMPER_C = 120.0


class SettingsError(ValueError):
    """An invalid value: ``field`` is the setting it belongs to."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(f"{field}: {message}")
        self.field = field


@dataclass(frozen=True)
class Settings:
    """Every setting, with its default (see "Modelo de datos")."""

    base_load_w: float = 900.0
    start_delay_min: float = 5.0
    handover_delay_min: float = 1.0
    stop_delay_min: float = 1.0
    start_dip_tolerance_min: float = 1.0
    start_margin: float = 1.25
    # From this battery level up, the base load is measured (0 = never).
    measured_base_from_pct: float = 90.0
    compressor_rest_min: float = 5.0
    # Contracted power (0 = no limit; needs a grid meter), the margin kept
    # below it to start a load, and how long above it before a cut.
    contracted_power_w: float = 0.0
    contract_safety_w: float = 300.0
    overload_cut_s: float = 10.0
    battery_low_pct: float = 40.0
    battery_low_max_loads: int = 1
    battery_mid_pct: float = 75.0
    battery_mid_max_loads: int = 2
    temper_low: tuple[float, float] = (30.0, 60.0)
    temper_mid: tuple[float, float] = (60.0, 90.0)
    temper_high: tuple[float, float] = (90.0, 120.0)

    def __post_init__(self) -> None:
        _number("base_load_w", self.base_load_w, 0, 100_000)
        _number("start_delay_min", self.start_delay_min, 1, 60)
        _number("handover_delay_min", self.handover_delay_min, 0, 10)
        if self.handover_delay_min > self.start_delay_min:
            raise SettingsError(
                "handover_delay_min", "must not be longer than the start wait"
            )
        _number("stop_delay_min", self.stop_delay_min, 0.5, 10)
        _number("start_dip_tolerance_min", self.start_dip_tolerance_min, 0, 5)
        if self.start_dip_tolerance_min >= self.start_delay_min:
            raise SettingsError(
                "start_dip_tolerance_min", "must be shorter than the start wait"
            )
        _number("start_margin", self.start_margin, 1, 3)
        _number("measured_base_from_pct", self.measured_base_from_pct, 0, 100)
        _number("compressor_rest_min", self.compressor_rest_min, 0, 30)
        _number("contracted_power_w", self.contracted_power_w, 0, 100_000)
        _number("contract_safety_w", self.contract_safety_w, 0, 5_000)
        _number("overload_cut_s", self.overload_cut_s, 2, 120)
        if 0 < self.contracted_power_w <= self.contract_safety_w:
            raise SettingsError(
                "contract_safety_w", "must be below the contracted power"
            )
        _number("battery_low_pct", self.battery_low_pct, 1, 100)
        _number("battery_mid_pct", self.battery_mid_pct, 1, 100)
        if self.battery_mid_pct <= self.battery_low_pct:
            raise SettingsError(
                "battery_mid_pct", "must be above the first battery threshold"
            )
        _whole("battery_low_max_loads", self.battery_low_max_loads, 1, 20)
        _whole("battery_mid_max_loads", self.battery_mid_max_loads, 1, 20)
        if self.battery_mid_max_loads < self.battery_low_max_loads:
            raise SettingsError(
                "battery_mid_max_loads", "must not be below the first tier's loads"
            )
        for range_id in TEMPER_RANGE_IDS:
            name = f"temper_{range_id}"
            low, high = getattr(self, name)
            _number(name, low, 0, MAX_TEMPER_C)
            _number(name, high, 0, MAX_TEMPER_C)
            if low >= high:
                raise SettingsError(name, "the bottom must be below the top")

    # -- conversions -------------------------------------------------------

    @classmethod
    def from_dict(cls, values: dict[str, Any], base: Settings | None = None) -> Settings:
        """Settings from stored or sent values; missing ones keep ``base``."""
        base = base or cls()
        changes: dict[str, Any] = {}
        for item in fields(cls):
            if item.name not in values:
                continue
            value = values[item.name]
            try:
                if item.name.startswith("temper_"):
                    low, high = value
                    changes[item.name] = (float(low), float(high))
                elif item.name.endswith("_max_loads"):
                    if isinstance(value, bool) or float(value) != int(value):
                        raise ValueError
                    changes[item.name] = int(value)
                else:
                    if isinstance(value, bool):
                        raise ValueError
                    changes[item.name] = float(value)
            except (TypeError, ValueError):
                raise SettingsError(item.name, "invalid value") from None
        return replace(base, **changes)

    def as_dict(self) -> dict[str, Any]:
        values = asdict(self)
        for range_id in TEMPER_RANGE_IDS:
            values[f"temper_{range_id}"] = list(values[f"temper_{range_id}"])
        return values

    def options(self) -> dict[str, Any]:
        """What goes into the entry's options (all but the base load)."""
        values = self.as_dict()
        values.pop("base_load_w")
        return values

    @property
    def temper_ranges(self) -> dict[str, tuple[float, float]]:
        return {i: getattr(self, f"temper_{i}") for i in TEMPER_RANGE_IDS}

    def global_config(
        self, has_battery_sensor: bool, has_grid_meter: bool = False
    ) -> GlobalConfig:
        return GlobalConfig(
            base_load_w=self.base_load_w,
            start_margin=self.start_margin,
            start_delay=timedelta(minutes=self.start_delay_min),
            handover_delay=timedelta(minutes=self.handover_delay_min),
            stop_delay=timedelta(minutes=self.stop_delay_min),
            start_dip_tolerance=timedelta(minutes=self.start_dip_tolerance_min),
            compressor_rest=timedelta(minutes=self.compressor_rest_min),
            battery_limits=(
                (self.battery_low_pct, self.battery_low_max_loads),
                (self.battery_mid_pct, self.battery_mid_max_loads),
            ),
            has_battery_sensor=has_battery_sensor,
            contracted_power_w=(
                self.contracted_power_w
                if has_grid_meter and self.contracted_power_w > 0
                else None
            ),
            contract_safety_w=self.contract_safety_w,
            overload_delay=timedelta(seconds=self.overload_cut_s),
            measured_base_from_pct=(
                self.measured_base_from_pct
                if has_battery_sensor and self.measured_base_from_pct > 0
                else None
            ),
        )


def temper_range_id(value: str | None) -> str | None:
    """A stored range id, also from before the ranges could be changed."""
    if value in TEMPER_RANGE_IDS:
        return value
    return LEGACY_TEMPER_RANGE_IDS.get(value or "")


def _number(field: str, value: float, low: float, high: float) -> None:
    if not isinstance(value, (int, float)) or not math.isfinite(value):
        raise SettingsError(field, "invalid value")
    if not low <= value <= high:
        raise SettingsError(field, f"must be between {low:g} and {high:g}")


def _whole(field: str, value: int, low: int, high: int) -> None:
    if not isinstance(value, int) or not low <= value <= high:
        raise SettingsError(field, f"must be a whole number from {low} to {high}")
