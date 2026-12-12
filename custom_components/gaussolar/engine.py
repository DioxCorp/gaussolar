"""Pure-Python decision engine. MUST NOT import homeassistant.

All the rules (start margin, delays, LIFO shutdown, priorities, 1/10 cutoff,
battery gating) live here so they can be unit tested without Home Assistant.
See docs/DECISIONES.md.

The engine never reads the clock: every call receives ``now`` from the caller,
so tests can simulate time and the HA glue decides when to evaluate.

Implemented so far: data model, the start rule (margin, 10-minute hold that
tolerates short dips, strict priority, P_nom reservation) and shutdown
(staggered LIFO on low production, everything off after a long loss of the
production reading).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from enum import Enum

DEFAULT_START_MARGIN = 1.25
DEFAULT_START_DELAY = timedelta(minutes=10)
DEFAULT_START_DIP_TOLERANCE = timedelta(minutes=1)
DEFAULT_STOP_DELAY = timedelta(minutes=1)
DEFAULT_PRODUCTION_UNAVAILABLE_TIMEOUT = timedelta(minutes=5)
DEFAULT_BATTERY_LOW_THRESHOLD_PCT = 50.0
DEFAULT_LOW_BATTERY_MAX_LOADS = 1
DEFAULT_CYCLE_RESET_TIME = time(6, 0)

_UNIT_FACTORS = {"W": 1.0, "kW": 1000.0}


# --------------------------------------------------------------------------
# Inputs
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class PowerReading:
    """One power sensor reading. ``value`` is None when unavailable."""

    value: float | None
    unit: str = "W"


def to_watts(reading: PowerReading) -> float | None:
    """Convert a reading to W. Unavailable, non-finite or unknown-unit -> None.

    None means "invalid", never zero.
    """
    if reading.value is None or not math.isfinite(reading.value):
        return None
    factor = _UNIT_FACTORS.get(reading.unit)
    if factor is None:
        return None
    return reading.value * factor


def total_production_w(readings: Sequence[PowerReading]) -> float | None:
    """Sum one or more production sensors in W.

    If any sensor is invalid the total is unavailable (None): a partial sum
    would under-report production.
    """
    if not readings:
        raise ValueError("at least one production sensor is required")
    total = 0.0
    for reading in readings:
        watts = to_watts(reading)
        if watts is None:
            return None
        total += watts
    return total


# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class GlobalConfig:
    """Installation-wide settings (see "Modelo de datos" in DECISIONES.md)."""

    base_load_w: float
    start_margin: float = DEFAULT_START_MARGIN
    start_delay: timedelta = DEFAULT_START_DELAY
    start_dip_tolerance: timedelta = DEFAULT_START_DIP_TOLERANCE
    stop_delay: timedelta = DEFAULT_STOP_DELAY
    production_unavailable_timeout: timedelta = (
        DEFAULT_PRODUCTION_UNAVAILABLE_TIMEOUT
    )
    battery_low_threshold_pct: float = DEFAULT_BATTERY_LOW_THRESHOLD_PCT
    low_battery_max_loads: int = DEFAULT_LOW_BATTERY_MAX_LOADS
    cycle_reset_time: time = DEFAULT_CYCLE_RESET_TIME

    def __post_init__(self) -> None:
        if not math.isfinite(self.base_load_w) or self.base_load_w < 0:
            raise ValueError("base_load_w must be >= 0")
        if not math.isfinite(self.start_margin) or self.start_margin < 1.0:
            raise ValueError("start_margin must be >= 1.0")
        for name in (
            "start_delay",
            "start_dip_tolerance",
            "stop_delay",
            "production_unavailable_timeout",
        ):
            if getattr(self, name) < timedelta(0):
                raise ValueError(f"{name} must not be negative")
        if not 0 <= self.battery_low_threshold_pct <= 100:
            raise ValueError("battery_low_threshold_pct must be between 0 and 100")
        if self.low_battery_max_loads < 1:
            raise ValueError("low_battery_max_loads must be >= 1")


@dataclass(frozen=True)
class LoadConfig:
    """One managed load. Lower ``priority`` number starts first."""

    load_id: str
    nominal_power_w: float
    priority: int

    def __post_init__(self) -> None:
        if not self.load_id:
            raise ValueError("load_id must not be empty")
        if not math.isfinite(self.nominal_power_w) or self.nominal_power_w <= 0:
            raise ValueError("nominal_power_w must be > 0")


# --------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------


class Action(Enum):
    TURN_ON = "turn_on"
    TURN_OFF = "turn_off"


class LoadState(Enum):
    """What a load is doing, for the UI.

    Only CHARGING and WAITING exist so far; DISCHARGED (finished until the
    cycle reset), FORCED and OFF arrive with the 1/10 rule and the modes.
    """

    CHARGING = "charging"  # ON, using surplus
    WAITING = "waiting"  # wants to charge, OFF until there is surplus


@dataclass(frozen=True)
class Command:
    """An order for the relay arbiter."""

    load_id: str
    action: Action


# --------------------------------------------------------------------------
# Engine
# --------------------------------------------------------------------------


def start_threshold_w(
    base_load_w: float,
    committed_w: float,
    nominal_power_w: float,
    start_margin: float,
) -> float:
    """P_base + sum(P_active) + margin x P_nom(new). Margin only on the new load."""
    return base_load_w + committed_w + start_margin * nominal_power_w


class Engine:
    """Single decision maker for all loads.

    Call :meth:`evaluate` on every relevant state change and at
    :meth:`next_check_at`. It returns the commands to send.
    """

    def __init__(self, config: GlobalConfig, loads: Iterable[LoadConfig]) -> None:
        loads = list(loads)
        ids = [load.load_id for load in loads]
        if len(set(ids)) != len(ids):
            raise ValueError("load ids must be unique")
        priorities = [load.priority for load in loads]
        if len(set(priorities)) != len(priorities):
            raise ValueError("load priorities must be unique")

        self._config = config
        self._loads = sorted(loads, key=lambda load: load.priority)
        self._by_id = {load.load_id: load for load in self._loads}
        # Loads ON, in the order they were started (LIFO shutdown).
        self._on: list[str] = []
        # Start-condition timer for the current candidate.
        self._candidate_id: str | None = None
        self._condition_since: datetime | None = None
        # Start of the current dip (below threshold or unavailable), if any.
        self._dip_since: datetime | None = None
        # Since when production does not cover base + loads ON.
        self._shortfall_since: datetime | None = None
        # Since when the production reading is unavailable.
        self._unavailable_since: datetime | None = None

    # -- read-only views ---------------------------------------------------

    @property
    def active_load_ids(self) -> tuple[str, ...]:
        """Loads ON, in start order."""
        return tuple(self._on)

    @property
    def committed_power_w(self) -> float:
        """Sum of P_nom of every load ON (reserved from the moment of the order)."""
        return sum(self._by_id[load_id].nominal_power_w for load_id in self._on)

    def load_state(self, load_id: str) -> LoadState:
        """State of one load. A load switched off for lack of surplus is WAITING."""
        if load_id not in self._by_id:
            raise KeyError(load_id)
        return LoadState.CHARGING if load_id in self._on else LoadState.WAITING

    def next_candidate(self) -> LoadConfig | None:
        """Highest-priority load that is OFF. Strict: never skips ahead."""
        for load in self._loads:
            if load.load_id not in self._on:
                return load
        return None

    def next_check_at(self) -> datetime | None:
        """Earliest moment a pending timer expires, so the glue can re-evaluate."""
        deadlines = []
        if self._condition_since is not None:
            deadlines.append(self._condition_since + self._config.start_delay)
        if self._shortfall_since is not None:
            deadlines.append(self._shortfall_since + self._config.stop_delay)
        if self._unavailable_since is not None and self._on:
            deadlines.append(
                self._unavailable_since + self._config.production_unavailable_timeout
            )
        return min(deadlines, default=None)

    # -- decisions -----------------------------------------------------------

    def evaluate(self, now: datetime, production_w: float | None) -> list[Command]:
        """Decide what to do with the current production (W, None = unavailable).

        Shutdown is checked first; a load is never started in the same call
        that switches one off, nor while production is short or unavailable.
        """
        if production_w is None:
            self._shortfall_since = None
            if self._unavailable_since is None:
                self._unavailable_since = now
            if (
                self._on
                and now - self._unavailable_since
                >= self._config.production_unavailable_timeout
            ):
                return self._turn_off_all()
            return self._evaluate_start(now, None)

        self._unavailable_since = None

        if self._on and production_w < self._config.base_load_w + self.committed_power_w:
            if self._shortfall_since is None:
                self._shortfall_since = now
            if now - self._shortfall_since >= self._config.stop_delay:
                # One load per stop_delay: the next one needs another full wait.
                self._shortfall_since = now
                return [self._turn_off_last()]
            return []

        self._shortfall_since = None
        return self._evaluate_start(now, production_w)

    def _evaluate_start(self, now: datetime, production_w: float | None) -> list[Command]:
        """Start rule.

        The start condition must hold for ``start_delay``. A dip (production
        below the threshold or unavailable) shorter than or equal to
        ``start_dip_tolerance`` is ignored: the count keeps running. A longer
        dip restarts the count. A load never starts while in a dip.
        """
        candidate = self.next_candidate()
        if candidate is None:
            self._reset_start_timer()
            return []

        if self._candidate_id != candidate.load_id:
            self._reset_start_timer()

        condition_met = production_w is not None and production_w >= start_threshold_w(
            self._config.base_load_w,
            self.committed_power_w,
            candidate.nominal_power_w,
            self._config.start_margin,
        )

        # Dip ended (or still going) and lasted too long: start over.
        if (
            self._dip_since is not None
            and now - self._dip_since > self._config.start_dip_tolerance
        ):
            self._reset_start_timer()

        if not condition_met:
            if self._condition_since is not None and self._dip_since is None:
                self._dip_since = now
            return []

        self._dip_since = None
        if self._condition_since is None:
            self._candidate_id = candidate.load_id
            self._condition_since = now

        if now - self._condition_since < self._config.start_delay:
            return []

        self._on.append(candidate.load_id)
        self._reset_start_timer()
        return [Command(candidate.load_id, Action.TURN_ON)]

    def _turn_off_last(self) -> Command:
        """LIFO: the last load started goes back to WAITING."""
        load_id = self._on.pop()
        self._reset_start_timer()
        return Command(load_id, Action.TURN_OFF)

    def _turn_off_all(self) -> list[Command]:
        """Every load ON goes back to WAITING, last started first."""
        commands = [
            Command(load_id, Action.TURN_OFF) for load_id in reversed(self._on)
        ]
        self._on.clear()
        self._shortfall_since = None
        self._reset_start_timer()
        return commands

    def _reset_start_timer(self) -> None:
        self._candidate_id = None
        self._condition_since = None
        self._dip_since = None
