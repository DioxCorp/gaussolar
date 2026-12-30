"""Pure-Python decision engine. MUST NOT import homeassistant.

All the rules (start margin, delays, LIFO shutdown, priorities, 1/10 cutoff,
battery gating) live here so they can be unit tested without Home Assistant.
See docs/DECISIONES.md.

The engine never reads the clock: every call receives ``now`` from the caller,
so tests can simulate time and the HA glue decides when to evaluate.

Implemented so far: data model, the start rule (margin, 10-minute hold that
tolerates short dips, strict priority, P_nom reservation) and shutdown
(staggered LIFO on low production, everything off after a long loss of the
production reading), the 1/10 cutoff, the Templar target and loads with an
invalid reading (NO_READING), the daily cycle reset and the low-battery
limit on simultaneous loads, and the manual modes (Automatic, Forced, Off).
Forced + Templar is a thermostat on the internal probe: heat up to the top
of the range, rest until it falls below the bottom, again and again.

Times are naive local datetimes (the HA glue passes local time), so the
cycle reset happens at the configured wall-clock time.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta
from enum import Enum

DEFAULT_START_MARGIN = 1.25
DEFAULT_START_DELAY = timedelta(minutes=5)
DEFAULT_START_DIP_TOLERANCE = timedelta(minutes=1)
DEFAULT_STOP_DELAY = timedelta(minutes=1)
DEFAULT_PRODUCTION_UNAVAILABLE_TIMEOUT = timedelta(minutes=5)
DEFAULT_HANDOVER_DELAY = timedelta(minutes=1)
# Air conditioners: once every unit of a compressor (outdoor unit) is off,
# none of them starts again for this long (restarting is what wears it).
DEFAULT_COMPRESSOR_REST = timedelta(minutes=5)
# After a unit of a compressor starts or stops, the compressor's meter is
# not trusted for this long (start-up peak; it keeps running for minutes
# after an order to stop): the reservations count instead.
DEFAULT_COMPRESSOR_SETTLE = timedelta(minutes=5)
# Battery limits: below each threshold (%), at most that many loads ON at
# once (Forced included). At or above the last threshold there is no limit.
DEFAULT_BATTERY_LIMITS: tuple[tuple[float, int], ...] = ((40.0, 1), (75.0, 2))
DEFAULT_CYCLE_RESET_TIME = time(6, 0)
DEFAULT_CUTOFF_GRACE = timedelta(minutes=1)
DEFAULT_CUTOFF_HOLD = timedelta(minutes=1)
DEFAULT_CUTOFF_RATIO = 0.10
DEFAULT_LOAD_READING_TOLERANCE = timedelta(minutes=1)
# Contracted power: margin kept below it for a start, and how long the grid
# draw may stay above it before the last load is cut (then one per delay).
DEFAULT_CONTRACT_SAFETY_W = 300.0
DEFAULT_OVERLOAD_DELAY = timedelta(seconds=10)
# A Forced load cut for an overload waits paused; it comes back once the
# grid (and its circuits) have room for it this long.
DEFAULT_OVERLOAD_RESUME_DELAY = timedelta(minutes=2)
# A fallback reset (fixed time) never comes sooner than this after the last
# reset, so an external reset time (e.g. midnight) and the fixed one (06:00)
# never make two resets in one day.
MIN_RESET_GAP = timedelta(hours=12)
# Internal probe readings above this are invalid (never read as "cold").
INTERNAL_PROBE_MAX_VALID_C = 125.0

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


@dataclass(frozen=True)
class LoadReading:
    """Current readings of one load. None = unavailable or not configured."""

    power_w: float | None = None
    internal_temp_c: float | None = None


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
    # Shorter start wait when a load hands its slot over to the next one.
    handover_delay: timedelta = DEFAULT_HANDOVER_DELAY
    stop_delay: timedelta = DEFAULT_STOP_DELAY
    compressor_rest: timedelta = DEFAULT_COMPRESSOR_REST
    compressor_settle: timedelta = DEFAULT_COMPRESSOR_SETTLE
    production_unavailable_timeout: timedelta = (
        DEFAULT_PRODUCTION_UNAVAILABLE_TIMEOUT
    )
    battery_limits: tuple[tuple[float, int], ...] = DEFAULT_BATTERY_LIMITS
    # A battery state-of-charge sensor is configured (else no battery rules).
    has_battery_sensor: bool = False
    cycle_reset_time: time = DEFAULT_CYCLE_RESET_TIME
    # Contracted power (W) and the grid draw it is checked against (passed
    # to evaluate); None = no limit.
    contracted_power_w: float | None = None
    contract_safety_w: float = DEFAULT_CONTRACT_SAFETY_W
    overload_delay: timedelta = DEFAULT_OVERLOAD_DELAY
    overload_resume_delay: timedelta = DEFAULT_OVERLOAD_RESUME_DELAY
    cutoff_grace: timedelta = DEFAULT_CUTOFF_GRACE
    cutoff_hold: timedelta = DEFAULT_CUTOFF_HOLD
    load_reading_tolerance: timedelta = DEFAULT_LOAD_READING_TOLERANCE
    # From this battery level up, the measured base load (passed to
    # evaluate) replaces base_load_w; None = always the fixed one.
    measured_base_from_pct: float | None = None

    def __post_init__(self) -> None:
        if not math.isfinite(self.base_load_w) or self.base_load_w < 0:
            raise ValueError("base_load_w must be >= 0")
        if self.measured_base_from_pct is not None and not (
            0 < self.measured_base_from_pct <= 100
        ):
            raise ValueError("measured_base_from_pct must be in (0, 100]")
        if not math.isfinite(self.start_margin) or self.start_margin < 1.0:
            raise ValueError("start_margin must be >= 1.0")
        for name in (
            "start_delay",
            "start_dip_tolerance",
            "handover_delay",
            "stop_delay",
            "compressor_rest",
            "compressor_settle",
            "production_unavailable_timeout",
            "cutoff_grace",
            "cutoff_hold",
            "load_reading_tolerance",
            "overload_delay",
            "overload_resume_delay",
        ):
            if getattr(self, name) < timedelta(0):
                raise ValueError(f"{name} must not be negative")
        if self.contracted_power_w is not None and (
            not math.isfinite(self.contracted_power_w) or self.contracted_power_w <= 0
        ):
            raise ValueError("contracted_power_w must be > 0")
        if not math.isfinite(self.contract_safety_w) or self.contract_safety_w < 0:
            raise ValueError("contract_safety_w must be >= 0")
        previous_pct, previous_max = -1.0, 0
        for pct, max_loads in self.battery_limits:
            if not 0 <= pct <= 100 or pct <= previous_pct:
                raise ValueError(
                    "battery_limits thresholds must be ascending, between 0 and 100"
                )
            if max_loads < 1 or max_loads < previous_max:
                raise ValueError(
                    "battery_limits max loads must be >= 1 and not decreasing"
                )
            previous_pct, previous_max = pct, max_loads


@dataclass(frozen=True)
class CircuitConfig:
    """A circuit (a floor, a line) with a breaker: its current limit and the
    loads fed by it. Measured by a meter of its own (passed to evaluate)."""

    circuit_id: str
    limit_a: float
    load_ids: frozenset[str]

    def __post_init__(self) -> None:
        if not math.isfinite(self.limit_a) or self.limit_a <= 0:
            raise ValueError("limit_a must be > 0")


@dataclass(frozen=True)
class CircuitReading:
    """Current through a circuit and its voltage (None = unavailable)."""

    current_a: float | None
    voltage_v: float | None = None


DEFAULT_VOLTAGE_V = 230.0


class Purpose(Enum):
    """Why a load is switched on (exclusive, chosen per load)."""

    CHARGE = "charge"  # until its own thermostat cuts (1/10 rule)
    TEMPER = "temper"  # until the internal probe reaches temper_target_c


class ForcedTemperPhase(Enum):
    """Where a load in Forced + Templar is in its heat/rest cycle."""

    FRESH = "fresh"  # just forced: heats if below the top of the range
    HEATING = "heating"  # ON until the internal probe reaches the top
    RESTING = "resting"  # OFF until the internal probe falls below the bottom


@dataclass(frozen=True)
class LoadConfig:
    """One managed load ("consumidor"). Lower ``priority`` number starts first.

    ``has_power_meter``: a power sensor of its own is configured; enables the
    1/10 rule. ``compressor``: an air conditioner, with the id of the
    compressor (outdoor unit) it shares with others (a multisplit) or has
    to itself. Its ``nominal_power_w`` is what it is expected to draw once
    started; its reading's ``power_w`` is the compressor's meter (None:
    none), shared by every unit on it. No 1/10 rule: it keeps its
    temperature by itself. Templar needs an internal probe and a target temperature
    (the top of its range). ``temper_min_c`` is the bottom of the range: only
    Forced + Templar uses it, to heat again once the probe falls below it
    (None: heat again as soon as it is below the target).
    """

    load_id: str
    nominal_power_w: float
    priority: int
    purpose: Purpose = Purpose.CHARGE
    has_power_meter: bool = False
    cutoff_ratio: float = DEFAULT_CUTOFF_RATIO
    temper_target_c: float | None = None
    temper_min_c: float | None = None
    compressor: str | None = None

    def __post_init__(self) -> None:
        if not self.load_id:
            raise ValueError("load_id must not be empty")
        if not math.isfinite(self.nominal_power_w) or self.nominal_power_w <= 0:
            raise ValueError("nominal_power_w must be > 0")
        if not 0 < self.cutoff_ratio < 1:
            raise ValueError("cutoff_ratio must be between 0 and 1")
        if self.purpose is Purpose.TEMPER:
            target = self.temper_target_c
            if target is None or not 0 < target <= INTERNAL_PROBE_MAX_VALID_C:
                raise ValueError(
                    "temper_target_c must be > 0 and "
                    f"<= {INTERNAL_PROBE_MAX_VALID_C} for Templar"
                )
            low = self.temper_min_c
            if low is not None and not 0 <= low < target:
                raise ValueError("temper_min_c must be >= 0 and below temper_target_c")
        elif self.temper_target_c is not None or self.temper_min_c is not None:
            raise ValueError("temper_target_c and temper_min_c are only for Templar")
        if self.compressor is not None and (
            self.has_power_meter or self.purpose is not Purpose.CHARGE
        ):
            raise ValueError(
                "an air conditioner has no meter of its own and no Templar"
            )

    @property
    def temper_restart_c(self) -> float:
        """Forced + Templar heats again below this temperature."""
        if self.temper_min_c is not None:
            return self.temper_min_c
        assert self.temper_target_c is not None
        return self.temper_target_c

    def reading_is_valid(self, reading: LoadReading | None) -> bool:
        """True if every reading this load needs is usable."""
        if self.has_power_meter:
            power = None if reading is None else reading.power_w
            if power is None or not math.isfinite(power):
                return False
        if self.purpose is Purpose.TEMPER:
            temp = None if reading is None else reading.internal_temp_c
            if (
                temp is None
                or not math.isfinite(temp)
                or temp > INTERNAL_PROBE_MAX_VALID_C
            ):
                return False
        return True


# --------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------


class Action(Enum):
    TURN_ON = "turn_on"
    TURN_OFF = "turn_off"


class Mode(Enum):
    """Manual mode of a load, chosen by the user day to day."""

    AUTO = "auto"  # the engine decides
    FORCED = "forced"  # ON until the user changes it; takes a slot
    OFF = "off"  # OFF until the user changes it


class LoadState(Enum):
    """What a load is doing, for the UI."""

    CHARGING = "charging"  # Carga, ON with surplus
    TEMPERING = "tempering"  # Templar, ON with surplus
    WAITING = "waiting"  # wants to run, OFF until there is surplus
    DISCHARGED = "discharged"  # finished until the cycle reset
    NO_READING = "no_reading"  # a sensor it needs is invalid; skipped
    FORCED = "forced"  # Forced mode: ON whatever the surplus
    OFF = "off"  # Off mode


@dataclass(frozen=True)
class Command:
    """An order for the relay arbiter."""

    load_id: str
    action: Action


# --------------------------------------------------------------------------
# Engine
# --------------------------------------------------------------------------


def _valid_pct(value: float | None) -> bool:
    return value is not None and math.isfinite(value) and 0 <= value <= 100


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
        # Base load used in the last evaluation, and whether it was measured.
        self._base_load_w = config.base_load_w
        self._base_measured = False
        self._loads = sorted(loads, key=lambda load: load.priority)
        self._by_id = {load.load_id: load for load in self._loads}
        # Loads ON in Automatic mode, in start order (LIFO shutdown).
        self._on: list[str] = []
        # Manual modes; a load not listed is AUTO. FORCED loads are ON
        # (outside self._on: no automatic rule switches them off).
        self._modes: dict[str, Mode] = {}
        # Forced loads in Templar: their heat/rest phase. Only HEATING is ON.
        self._forced_temper: dict[str, ForcedTemperPhase] = {}
        # Forced + Templar heating: since when its relay is ON (1/10 grace).
        self._forced_heat_since: dict[str, datetime] = {}
        self._on_since: dict[str, datetime] = {}
        # 1/10 rule: loads past their grace period, and since when below 1/10.
        self._past_grace: set[str] = set()
        self._below_since: dict[str, datetime] = {}
        # Invalid readings: since when, and loads already marked NO_READING.
        self._invalid_since: dict[str, datetime] = {}
        self._no_reading: set[str] = set()
        # Finished until the cycle reset.
        self._discharged: set[str] = set()
        # Start-condition timer for the current candidate.
        self._candidate_id: str | None = None
        self._condition_since: datetime | None = None
        # Start of the current dip (below threshold or unavailable), if any.
        self._dip_since: datetime | None = None
        # Since when production does not cover base + loads ON.
        self._shortfall_since: datetime | None = None
        # Since when the production reading is unavailable.
        self._unavailable_since: datetime | None = None
        # Next daily cycle reset; set on the first evaluation.
        self._next_reset: datetime | None = None
        # Reset time given from outside (a price-based control source);
        # None = the fixed cycle_reset_time. And when the last reset was.
        self._external_reset: datetime | None = None
        self._last_reset: datetime | None = None
        # A load just handed its slot over (finished on its own): since when.
        # The next start then needs only ``handover_delay``.
        self._handover_since: datetime | None = None
        # Battery: current verdicts, and since when there are too many ON.
        self._battery_low = False
        self._battery_max_loads: int | None = None
        self._battery_shed_since: datetime | None = None
        # Air conditioners: units ON at the last evaluation, when a unit of
        # each compressor last started or stopped, since when each
        # compressor has every unit OFF, and each one's metered power.
        self._ac_on: frozenset[str] = frozenset()
        self._compressor_changed_at: dict[str, datetime] = {}
        self._compressor_off_since: dict[str, datetime] = {}
        self._compressor_power: dict[str, float] = {}
        self._compressors_running: set[str] = set()
        self._now: datetime | None = None
        # Bad weather ahead (set by the glue): the cycle reset keeps Forced
        # loads, and brings back to Forced the ones that finished on their
        # own (full) during the cycle (``_refill``).
        self._keep_forced = False
        self._refill: set[str] = set()
        # Forced loads in Charge whose own thermostat has cut (1/10 rule):
        # relay still ON, but they take no slot until they draw again.
        self._forced_idle: set[str] = set()
        # Grid draw (W, from the grid; None = unavailable) at the last
        # evaluation, and since when it is above the contracted power.
        self._grid_w: float | None = None
        self._overload_since: datetime | None = None
        # Price-based control source (set by the glue). Cheap grid: Charge
        # loads may run on the grid up to the contracted power. Stop loads
        # (price peak): every load off but the air conditioners; Forced
        # ones stay Forced, paused. Requested vs applied, to act on changes.
        self._cheap_requested = False
        self._stop_requested = False
        self._cheap = False
        self._peak = False
        # Circuits with a current limit, their readings at the last
        # evaluation, and since when each one is above its limit.
        self._circuits: dict[str, CircuitConfig] = {}
        self._circuit_readings: dict[str, CircuitReading] = {}
        self._circuit_over_since: dict[str, datetime] = {}
        # Forced loads cut for an overload (contracted power or a circuit):
        # still Forced, OFF until there is room again. Value: since when it
        # fits (None: it does not fit now).
        self._paused: dict[str, datetime | None] = {}

    # -- read-only views ---------------------------------------------------

    @property
    def active_load_ids(self) -> tuple[str, ...]:
        """Loads ON in Automatic mode, in start order."""
        return tuple(self._on)

    @property
    def forced_load_ids(self) -> tuple[str, ...]:
        """Loads in Forced mode (always ON), in priority order."""
        return tuple(
            load.load_id
            for load in self._loads
            if self._modes.get(load.load_id) is Mode.FORCED
        )

    @property
    def relays_on(self) -> frozenset[str]:
        """Every load whose relay must be ON: Forced plus Automatic ON.

        A Forced + Templar load is ON only while heating: resting, just
        forced or without a valid probe it is OFF and frees its slot.
        """
        forced = {
            load_id
            for load_id in self.forced_load_ids
            if self._forced_temper.get(load_id, ForcedTemperPhase.HEATING)
            is ForcedTemperPhase.HEATING
            and load_id not in self._no_reading
            and not (self._peak and self._by_id[load_id].compressor is None)
            and load_id not in self._paused
        }
        return frozenset(self._on) | forced

    @property
    def paused_load_ids(self) -> frozenset[str]:
        """Forced loads cut for an overload, waiting for room to come back."""
        return frozenset(self._paused)

    def forced_temper_phase(self, load_id: str) -> ForcedTemperPhase | None:
        """Heat/rest phase of a Forced + Templar load (None otherwise)."""
        return self._forced_temper.get(load_id)

    @property
    def forced_temper_phases(self) -> dict[str, ForcedTemperPhase]:
        """Heating or resting Forced + Templar loads (to persist them)."""
        return {
            load_id: phase
            for load_id, phase in self._forced_temper.items()
            if phase is not ForcedTemperPhase.FRESH
        }

    @property
    def forced_idle_ids(self) -> frozenset[str]:
        """Forced loads whose own thermostat has cut: ON, drawing nothing,
        taking no slot."""
        return frozenset(self._forced_idle)

    @property
    def slot_load_ids(self) -> frozenset[str]:
        """Loads taking a slot: every load ON but a Forced one whose own
        thermostat has cut (it takes its slot back when it draws again)."""
        return self.relays_on - self._forced_idle

    @property
    def committed_power_w(self) -> float:
        """Sum of P_nom of every load taking a slot, Forced included (but
        not a Forced load whose own thermostat has cut).

        Air conditioners: per compressor, its metered power once no unit
        has started or stopped for ``compressor_settle``; until then, or
        without a reading, the sum of the P_nom of its units ON.
        """
        total: float = 0
        compressors: dict[str, list[LoadConfig]] = {}
        for load_id in self.slot_load_ids:
            load = self._by_id[load_id]
            if load.compressor is None:
                total += load.nominal_power_w
            else:
                compressors.setdefault(load.compressor, []).append(load)
        for compressor, units in compressors.items():
            measured = self._compressor_power.get(compressor)
            if measured is not None and self._settled(compressor):
                total += measured
            else:
                total += sum(unit.nominal_power_w for unit in units)
        return total

    def _settled(self, compressor: str) -> bool:
        """No unit of it started or stopped for ``compressor_settle``."""
        changed = self._compressor_changed_at.get(compressor)
        return (
            self._now is not None
            and changed is not None
            and self._now - changed >= self._config.compressor_settle
        )

    def compressor_resting_until(self, load_id: str) -> datetime | None:
        """An air conditioner whose compressor stopped too recently to
        start again: until when (None: it may start)."""
        load = self._by_id[load_id]
        if load.compressor is None:
            return None
        since = self._compressor_off_since.get(load.compressor)
        if since is None:
            return None
        until = since + self._config.compressor_rest
        if self._now is not None and self._now >= until:
            return None
        return until

    def mode(self, load_id: str) -> Mode:
        """Manual mode of one load."""
        self._by_id[load_id]  # KeyError for unknown loads
        return self._modes.get(load_id, Mode.AUTO)

    @property
    def modes(self) -> dict[str, Mode]:
        """Loads not in Automatic mode (to persist them)."""
        return dict(self._modes)

    def load_state(self, load_id: str) -> LoadState:
        """State of one load. A load switched off for lack of surplus is WAITING."""
        load = self._by_id[load_id]
        mode = self._modes.get(load_id, Mode.AUTO)
        if mode is Mode.FORCED:
            phase = self._forced_temper.get(load_id)
            if phase is not None and load_id in self._no_reading:
                return LoadState.NO_READING
            if phase is ForcedTemperPhase.RESTING:
                return LoadState.DISCHARGED
            return LoadState.FORCED
        if mode is Mode.OFF:
            return LoadState.OFF
        if load_id in self._no_reading:
            return LoadState.NO_READING
        if load_id in self._discharged:
            return LoadState.DISCHARGED
        if load_id in self._on:
            if load.purpose is Purpose.TEMPER:
                return LoadState.TEMPERING
            return LoadState.CHARGING
        return LoadState.WAITING

    def next_candidate(self) -> LoadConfig | None:
        """Highest-priority load waiting to start. Strict: never skips ahead.

        Loads that are DISCHARGED or NO_READING are not waiting, so they are
        passed over; a load that just doesn't fit is never passed over.
        """
        for load in self._loads:
            if self._cheap and not self._runs_on_cheap_grid(load):
                continue
            if self.load_state(load.load_id) is LoadState.WAITING:
                return load
        return None

    @staticmethod
    def _runs_on_cheap_grid(load: LoadConfig) -> bool:
        """On the cheap grid only Charge loads run (storage heaters in
        Charge, resistive loads): no Templar, no air conditioners."""
        return load.purpose is Purpose.CHARGE and load.compressor is None

    def next_check_at(self) -> datetime | None:
        """Earliest moment a pending timer expires, so the glue can re-evaluate."""
        config = self._config
        deadlines = []
        if self._condition_since is not None:
            deadlines.append(self._condition_since + self._start_wait())
        if self._shortfall_since is not None:
            deadlines.append(self._shortfall_since + config.stop_delay)
        if self._unavailable_since is not None and self._on:
            deadlines.append(
                self._unavailable_since + config.production_unavailable_timeout
            )
        for load_id, since in self._invalid_since.items():
            if load_id not in self._no_reading:
                deadlines.append(since + config.load_reading_tolerance)
        for load_id in self._on:
            if not self._by_id[load_id].has_power_meter:
                continue
            if load_id in self._below_since:
                deadlines.append(self._below_since[load_id] + config.cutoff_hold)
            elif load_id not in self._past_grace:
                deadlines.append(self._on_since[load_id] + config.cutoff_grace)
        for load_id, since in self._forced_heat_since.items():
            if not self._by_id[load_id].has_power_meter or load_id in self._forced_idle:
                continue  # idle: waits for its reading to rise, no deadline
            if load_id in self._paused or (
                self._peak and self._by_id[load_id].compressor is None
            ):
                continue  # paused: not checked, its timers start again on return
            if load_id in self._below_since:
                deadlines.append(self._below_since[load_id] + config.cutoff_hold)
            elif load_id not in self._past_grace:
                deadlines.append(since + config.cutoff_grace)
        if self._battery_shed_since is not None:
            deadlines.append(self._battery_shed_since + config.stop_delay)
        for since in self._compressor_off_since.values():
            deadlines.append(since + config.compressor_rest)
        if self._overload_since is not None:
            deadlines.append(self._overload_since + config.overload_delay)
        for since in self._circuit_over_since.values():
            deadlines.append(since + config.overload_delay)
        for changed in self._compressor_changed_at.values():
            deadlines.append(changed + config.compressor_settle)
        if self._next_reset is not None and (
            self._discharged or self._refill or set(self._modes) - set(self._forced_temper)
        ):
            deadlines.append(self._next_reset)
        # A deadline at or before the last evaluation was already handled by
        # it: handing it to the glue would fire at once, re-evaluate with
        # nothing new and ask again, a busy loop.
        if self._now is not None:
            deadlines = [d for d in deadlines if d > self._now]
        return min(deadlines, default=None)

    @property
    def start_countdown(self) -> tuple[str, datetime] | None:
        """The load waiting for its start count and when it ends, if any."""
        if self._candidate_id is None or self._condition_since is None:
            return None
        return self._candidate_id, self._condition_since + self._start_wait()

    @property
    def resume_countdown(self) -> tuple[str, datetime] | None:
        """The paused Forced load that comes back next (the highest priority
        one with room, see _check_resume) and when, if any is counting."""
        for load in self._loads:
            since = self._paused.get(load.load_id)
            if since is not None:
                return load.load_id, since + self._config.overload_resume_delay
        return None

    @property
    def config(self) -> GlobalConfig:
        return self._config

    @property
    def grid_w(self) -> float | None:
        return self._grid_w

    @property
    def base_load_w(self) -> float:
        """Base load used in the last evaluation (fixed or measured)."""
        return self._base_load_w

    @property
    def base_measured(self) -> bool:
        """The last evaluation used the measured base load."""
        return self._base_measured

    @property
    def battery_low(self) -> bool:
        """Battery below the lowest limit, or unreadable (last evaluation)."""
        return self._battery_low

    @property
    def battery_max_loads(self) -> int | None:
        """Loads allowed ON at once by the battery now; None = no limit."""
        return self._battery_max_loads

    @property
    def next_reset(self) -> datetime | None:
        """Next scheduled cycle reset (None before the first evaluation)."""
        return self._next_reset

    def next_reset_after(self, moment: datetime) -> datetime:
        """First cycle reset strictly after ``moment``: the external reset
        time if there is one ahead, else the fixed time (but not sooner than
        MIN_RESET_GAP after the last reset)."""
        if self._external_reset is not None and self._external_reset > moment:
            return self._external_reset
        candidate = datetime.combine(moment.date(), self._config.cycle_reset_time)
        while candidate <= moment or (
            self._last_reset is not None and candidate - self._last_reset < MIN_RESET_GAP
        ):
            candidate += timedelta(days=1)
        return candidate

    def set_external_reset(self, moment: datetime | None) -> None:
        """Next cycle reset given from outside (None: the fixed time)."""
        self._external_reset = moment
        if self._next_reset is not None and self._now is not None:
            self._next_reset = self.next_reset_after(self._now)

    @property
    def last_reset(self) -> datetime | None:
        return self._last_reset

    def restore_last_reset(self, moment: datetime | None) -> None:
        self._last_reset = moment

    @property
    def discharged_load_ids(self) -> frozenset[str]:
        """Loads finished until the next cycle reset (to persist them)."""
        return frozenset(self._discharged)

    @property
    def priority_order(self) -> tuple[str, ...]:
        """Load ids, highest priority first."""
        return tuple(load.load_id for load in self._loads)

    def reorder(self, load_ids: Sequence[str]) -> None:
        """New priority order (highest first), applied at once.

        Must name every load exactly once. Loads ON stay ON; the start
        countdown starts over if the next load in line changes.
        """
        if sorted(load_ids) != sorted(self._by_id):
            raise ValueError("the new order must list every load exactly once")
        self._loads = [
            replace(self._by_id[load_id], priority=n)
            for n, load_id in enumerate(load_ids)
        ]
        self._by_id = {load.load_id: load for load in self._loads}
        candidate = self.next_candidate()
        if candidate is None or candidate.load_id != self._candidate_id:
            self._reset_start_timer()

    def restore_discharged(self, load_ids: Iterable[str]) -> None:
        """Mark loads as DISCHARGED again after a restart.

        The caller only restores them if the cycle reset that was due when
        they were saved has not passed yet. Unknown ids are ignored (the
        consumer may have been deleted meanwhile); loads ON are left alone.
        """
        for load_id in load_ids:
            if load_id in self._by_id and load_id not in self._on:
                self._discharged.add(load_id)

    def restore_running(self, running: Sequence[tuple[str, datetime]]) -> None:
        """Put back loads that were ON in Automatic, with when they started.

        Only right after creating the engine, for a reload of the
        configuration or a short restart of Home Assistant (the caller
        checks the relays really are ON). Given in
        start order, so LIFO shutdown stays the same. Unknown ids, loads in
        a manual mode and DISCHARGED loads are ignored.
        """
        for load_id, since in running:
            if (
                load_id in self._by_id
                and load_id not in self._on
                and load_id not in self._modes
                and load_id not in self._discharged
            ):
                self._on.append(load_id)
                self._on_since[load_id] = since

    @property
    def start_timer(self) -> tuple[str, datetime, bool] | None:
        """The start count to save across a restart: the load, since when
        its condition holds, and whether it is a handover (short wait)."""
        if self._candidate_id is None or self._condition_since is None:
            return None
        return self._candidate_id, self._condition_since, self._handover_since is not None

    def restore_start_timer(self, load_id: str, since: datetime, handover: bool) -> None:
        """Put back a start count saved before a restart or a reload, so the
        wait goes on where it was. If that load is no longer the next one,
        the first evaluation starts the count again, as usual."""
        if load_id not in self._by_id:
            return
        self._candidate_id = load_id
        self._condition_since = since
        self._dip_since = None
        self._handover_since = since if handover else None

    @property
    def running_since(self) -> list[tuple[str, datetime]]:
        """Loads ON in Automatic with their start time, in start order."""
        return [(load_id, self._on_since[load_id]) for load_id in self._on]

    def restore_modes(
        self,
        modes: Mapping[str, Mode],
        phases: Mapping[str, ForcedTemperPhase] | None = None,
    ) -> None:
        """Put the manual modes back after a restart, without commands.

        Only right after creating the engine (nothing ON yet): Forced loads
        are then reported in :attr:`relays_on` and the caller switches them
        on. A Forced + Templar load goes on with its saved phase: heating up
        to the top, or resting until below the bottom (also when the phase
        is not known). Unknown ids are ignored.
        """
        phases = phases or {}
        for load_id, mode in modes.items():
            if load_id in self._by_id and load_id not in self._on:
                self._set_mode_quietly(load_id, mode)
                if load_id in self._forced_temper:
                    self._forced_temper[load_id] = (
                        ForcedTemperPhase.HEATING
                        if phases.get(load_id) is ForcedTemperPhase.HEATING
                        else ForcedTemperPhase.RESTING
                    )

    def set_mode(self, load_id: str, mode: Mode) -> list[Command]:
        """Change the manual mode of one load; returns the relay command, if any.

        Forced: ON at once and until changed, whatever the surplus, battery,
        readings or its own thermostat; it takes a slot. Forced + Templar:
        the next evaluation switches it ON if the probe is below the top of
        the range (see :meth:`_check_forced_temper`). Off: OFF at once.
        Back to Automatic: the load is switched off (if it was ON) and
        starts again from WAITING with the normal rules.
        """
        old = self.mode(load_id)
        self._refill.discard(load_id)  # the user's choice from now on
        if mode is old:
            return []
        was_on = load_id in self.relays_on
        if load_id in self._on:
            self._turn_off(load_id)  # bookkeeping only; the relay is handled below
            self._reset_start_timer()
        self._set_mode_quietly(load_id, mode)
        now_on = load_id in self.relays_on
        if now_on and not was_on:
            return self._hold_forced([Command(load_id, Action.TURN_ON)])
        if was_on and not now_on:
            return [Command(load_id, Action.TURN_OFF)]
        return []

    def switched_from_outside(self, load_id: str, on: bool) -> None:
        """Someone else switched the relay (a button on the relay, its app,
        Home Assistant): that is taken as the user's choice.

        Switched ON: the load goes to Forced, so it is not switched off.
        Switched OFF: the load goes back to Automatic and WAITING, with its
        normal wait before it starts again. The relay already is where the
        user left it, so no command is returned.
        """
        if load_id not in self._by_id:
            return
        self._refill.discard(load_id)
        if load_id in self._on:
            self._turn_off(load_id)  # bookkeeping only
            self._reset_start_timer()
        self._set_mode_quietly(load_id, Mode.FORCED if on else Mode.AUTO)
        if on and load_id in self._forced_temper:
            # Switched ON by hand: heats up to the top of the range.
            self._forced_temper[load_id] = ForcedTemperPhase.HEATING

    def set_purpose(
        self,
        load_id: str,
        purpose: Purpose,
        target_c: float | None = None,
        min_c: float | None = None,
    ) -> list[Command]:
        """Change Charge/Templar (and the Templar range) of one load.

        The load gets a fresh start: no longer DISCHARGED or NO_READING, so
        it is checked again against its new goal. Nothing is switched just
        for the change: a load ON stays ON (Forced too, it keeps heating
        towards its new range) and a waiting load keeps its wait. A Forced
        load that was resting decides again against its new range.
        """
        old = self._by_id[load_id]
        new = replace(
            old,
            purpose=purpose,
            temper_target_c=target_c if purpose is Purpose.TEMPER else None,
            temper_min_c=min_c if purpose is Purpose.TEMPER else None,
        )
        if new == old:
            return []
        was_on = load_id in self.relays_on
        self._loads = [new if load.load_id == load_id else load for load in self._loads]
        self._by_id[load_id] = new
        self._discharged.discard(load_id)
        self._no_reading.discard(load_id)
        self._invalid_since.pop(load_id, None)
        self._below_since.pop(load_id, None)
        if self._modes.get(load_id) is Mode.FORCED:
            self._set_mode_quietly(load_id, Mode.FORCED)
            if was_on and load_id in self._forced_temper:
                # Already heating: no OFF then ON, it heats on to the new top.
                self._forced_temper[load_id] = ForcedTemperPhase.HEATING
        now_on = load_id in self.relays_on
        if now_on and not was_on:
            # A Forced load that does not fit waits, as in set_mode.
            return self._hold_forced([Command(load_id, Action.TURN_ON)])
        if was_on and not now_on:
            return [Command(load_id, Action.TURN_OFF)]
        return []

    def _set_mode_quietly(self, load_id: str, mode: Mode) -> None:
        if mode is Mode.AUTO:
            self._modes.pop(load_id, None)
        else:
            self._modes[load_id] = mode
        if mode is Mode.FORCED and self._by_id[load_id].purpose is Purpose.TEMPER:
            self._forced_temper[load_id] = ForcedTemperPhase.FRESH
        else:
            self._forced_temper.pop(load_id, None)
        self._forced_heat_since.pop(load_id, None)
        self._below_since.pop(load_id, None)
        self._past_grace.discard(load_id)
        self._forced_idle.discard(load_id)
        self._paused.pop(load_id, None)
        # A manual mode overrides the automatic bookkeeping of the load.
        self._discharged.discard(load_id)
        self._no_reading.discard(load_id)
        self._invalid_since.pop(load_id, None)
        if self._candidate_id == load_id:
            self._reset_start_timer()

    @property
    def keep_forced(self) -> bool:
        return self._keep_forced

    def set_keep_forced(self, keep: bool) -> None:
        """Bad weather ahead: the next cycle reset keeps Forced loads."""
        self._keep_forced = keep

    @property
    def refill_load_ids(self) -> frozenset[str]:
        """Forced loads that finished on their own this cycle (to persist)."""
        return frozenset(self._refill)

    def restore_refill(self, load_ids: Iterable[str]) -> None:
        self._refill = {i for i in load_ids if i in self._by_id}

    def reset_cycle(self) -> list[Command]:
        """Start a new cycle: DISCHARGED loads go back to WAITING, and every
        load in Forced or Off goes back to Automatic (Forced ones are
        switched off and wait like the rest). Forced + Templar is kept: it
        is meant to run for days (an empty house).

        With bad weather ahead (:meth:`set_keep_forced`) Forced loads stay
        Forced, and the ones that left Forced on their own this cycle (a
        water heater that filled up) go back to Forced and ON.

        Runs by itself at ``cycle_reset_time`` and can be called by hand.
        Loads ON or NO_READING are left as they are.
        """
        keep = self._keep_forced
        refill = self._refill if keep else set()
        self._refill = set()
        commands = []
        for load_id in list(self._modes):
            if load_id in self._forced_temper:
                continue
            if keep and self._modes[load_id] is Mode.FORCED:
                continue
            commands.extend(self.set_mode(load_id, Mode.AUTO))
        self._discharged.clear()
        for load in self._loads:
            if load.load_id in refill and self.mode(load.load_id) is Mode.AUTO:
                commands.extend(self.set_mode(load.load_id, Mode.FORCED))
        return commands

    # -- decisions -----------------------------------------------------------

    def evaluate(
        self,
        now: datetime,
        production_w: float | None,
        readings: Mapping[str, LoadReading] | None = None,
        battery_pct: float | None = None,
        grid_w: float | None = None,
        circuits: Mapping[str, CircuitReading] | None = None,
        measured_base_w: float | None = None,
    ) -> list[Command]:
        """Decide what to do now.

        ``measured_base_w``: the house's own load measured now (average,
        without GausSolar's loads); used instead of the fixed base load
        while the battery is at or above ``measured_base_from_pct``.
        None = no valid measurement (the fixed one is used).

        ``circuits``: current through each circuit with a limit, by id.

        ``grid_w``: power drawn from the grid in W (negative when sending to
        it), checked against ``contracted_power_w``; None = unavailable.

        ``production_w``: total production in W, None = unavailable.
        ``readings``: current readings of each load, by load id. A load that
        needs a reading and has none here counts as invalid.
        ``battery_pct``: battery state of charge; None = unavailable (counts
        as low when a battery sensor is configured).

        Per-load checks (invalid readings, Templar target, 1/10 rule) come
        first; then the low-battery limit; then shutdown for low or missing
        production; then the start rule. A load is never started in a call
        that switches one off.
        """
        readings = readings or {}
        self._now = now
        self._grid_w = grid_w if grid_w is not None and math.isfinite(grid_w) else None
        self._circuit_readings = dict(circuits or {})
        self._base_measured = self._use_measured_base(battery_pct, measured_base_w)
        self._base_load_w = (
            max(0.0, measured_base_w)
            if self._base_measured and measured_base_w is not None
            else self._config.base_load_w
        )
        self._track_compressors(now, readings)
        commands = self._hold_forced(
            self._evaluate(now, production_w, readings, battery_pct)
        )
        self._track_compressors(now, readings)
        return commands

    def _use_measured_base(
        self, battery_pct: float | None, measured_base_w: float | None
    ) -> bool:
        threshold = self._config.measured_base_from_pct
        return (
            threshold is not None
            and measured_base_w is not None
            and math.isfinite(measured_base_w)
            and _valid_pct(battery_pct)
            and battery_pct >= threshold  # type: ignore[operator]
        )

    def _track_compressors(
        self, now: datetime, readings: Mapping[str, LoadReading]
    ) -> None:
        """Air conditioners: units ON, compressors stopped, metered power."""
        ac_on = frozenset(
            load_id
            for load_id in self.relays_on
            if self._by_id[load_id].compressor is not None
        )
        for load_id in ac_on ^ self._ac_on:
            self._compressor_changed_at[self._by_id[load_id].compressor] = now
        self._ac_on = ac_on
        running = {self._by_id[load_id].compressor for load_id in ac_on}
        for load in self._loads:
            if load.compressor is None:
                continue
            reading = readings.get(load.load_id)
            power = None if reading is None else reading.power_w
            if power is not None and math.isfinite(power) and power >= 0:
                self._compressor_power[load.compressor] = power
            elif reading is not None:
                self._compressor_power.pop(load.compressor, None)
        for compressor in self._compressors_running - running:
            self._compressor_off_since[compressor] = now
        for compressor in running:
            self._compressor_off_since.pop(compressor, None)
        self._compressors_running = running
        for compressor, since in list(self._compressor_off_since.items()):
            if now - since >= self._config.compressor_rest:
                del self._compressor_off_since[compressor]

    def _evaluate(
        self,
        now: datetime,
        production_w: float | None,
        readings: Mapping[str, LoadReading],
        battery_pct: float | None,
    ) -> list[Command]:
        if self._next_reset is None:
            self._next_reset = self.next_reset_after(now)
        elif now >= self._next_reset:
            self._last_reset = self._next_reset
            self._next_reset = self.next_reset_after(now)
            commands = self.reset_cycle()
            if commands:
                return commands
        commands = self._apply_control(now, production_w)
        if commands:
            return commands
        command = self._check_overload(now)
        if command is None:
            command = self._check_circuits(now)
        if command is not None:
            return [command]
        commands = self._check_resume(now)
        if commands:
            return commands
        commands = self._check_loads(now, readings)
        if commands:
            return commands

        # Battery limit: shed down to it, last started first, one load per
        # stop_delay. Forced loads count but are never shed.
        self._battery_max_loads = self._battery_limit(battery_pct)
        self._battery_low = self._is_battery_low(battery_pct)
        if (
            self._battery_max_loads is not None
            and self._on
            and len(self.slot_load_ids) > self._battery_max_loads
        ):
            if self._battery_shed_since is None:
                self._battery_shed_since = now
            if now - self._battery_shed_since >= self._config.stop_delay:
                self._battery_shed_since = now
                return [self._turn_off_last()]
        else:
            self._battery_shed_since = None

        if production_w is None:
            self._shortfall_since = None
            if self._unavailable_since is None:
                self._unavailable_since = now
            if (
                self._on
                and not self._cheap
                and now - self._unavailable_since
                >= self._config.production_unavailable_timeout
            ):
                return self._turn_off_all()
            return self._evaluate_start(now, None, readings)

        self._unavailable_since = None

        if (
            self._on
            and not self._cheap
            and production_w < self._base_load_w + self.committed_power_w
        ):
            if self._shortfall_since is None:
                self._shortfall_since = now
            if now - self._shortfall_since >= self._config.stop_delay:
                # One load per stop_delay: the next one needs another full wait.
                self._shortfall_since = now
                return [self._turn_off_last()]
            return []

        self._shortfall_since = None
        return self._evaluate_start(now, production_w, readings)

    # -- contracted power ------------------------------------------------------

    # -- price-based control source -----------------------------------------

    def set_cheap_grid(self, on: bool) -> None:
        """Cheap grid window: Charge loads may start on the grid while they
        fit under the contracted power (needs a contracted power)."""
        self._cheap_requested = on

    def set_stop_loads(self, on: bool) -> None:
        """Price peak: every load off except the air conditioners, Forced
        ones too (they stay Forced and come back afterwards); nothing starts."""
        self._stop_requested = on

    @property
    def cheap_grid(self) -> bool:
        """Running on the cheap grid now (last evaluation)."""
        return self._cheap

    @property
    def stopped_for_peak(self) -> bool:
        return self._peak

    def _apply_control(self, now: datetime, production_w: float | None) -> list[Command]:
        """Act on changes of the control source."""
        commands: list[Command] = []
        peak = self._stop_requested
        if peak != self._peak:
            before = self.relays_on
            self._peak = peak
            if peak:
                for load_id in reversed(list(self._on)):
                    if self._by_id[load_id].compressor is None:
                        commands.append(self._turn_off(load_id))
            else:
                for load_id in self.forced_load_ids:
                    # Back from the pause: a fresh start for its own checks.
                    if load_id in self._forced_temper:
                        self._forced_temper[load_id] = ForcedTemperPhase.FRESH
                    self._forced_heat_since.pop(load_id, None)
                    self._below_since.pop(load_id, None)
                    self._past_grace.discard(load_id)
                    self._forced_idle.discard(load_id)
            after = self.relays_on
            on_ids = {c.load_id for c in commands}
            commands += [
                Command(i, Action.TURN_OFF) for i in sorted(before - after - on_ids)
            ]
            commands += [Command(i, Action.TURN_ON) for i in sorted(after - before)]
            self._reset_start_timer()
        cheap = self._cheap_requested and self._config.contracted_power_w is not None
        if cheap != self._cheap:
            self._cheap = cheap
            self._reset_start_timer()
            self._shortfall_since = None
            self._battery_shed_since = None
            if not cheap:
                # Window over: what the sun does not cover goes off now,
                # last started first.
                production = production_w or 0.0
                while (
                    self._on
                    and production < self._base_load_w + self.committed_power_w
                ):
                    commands.append(self._turn_off(self._on[-1]))
        return commands

    @property
    def over_contract(self) -> bool:
        """The grid draw is above the contracted power (last evaluation)."""
        return self._overload_since is not None

    def _fits_contract(self, load: LoadConfig) -> bool:
        """Grid draw + start margin x its power stays below the contracted
        power minus the safety margin. No limit: always; no grid reading:
        never."""
        limit = self._config.contracted_power_w
        if limit is None:
            return True
        if self._grid_w is None:
            return False
        return (
            self._grid_w + self._config.start_margin * load.nominal_power_w
            <= limit - self._config.contract_safety_w
        )

    def _check_overload(self, now: datetime) -> Command | None:
        """Above the contracted power for ``overload_delay``: cut one load,
        then another after each delay while it lasts. Forced loads too (the
        installation comes first); air conditioners last. A cut load goes
        back to Automatic and WAITING. Without a grid reading nothing is cut.
        """
        limit = self._config.contracted_power_w
        if limit is None or self._grid_w is None or self._grid_w <= limit:
            self._overload_since = None
            return None
        if self._overload_since is None:
            self._overload_since = now
        if now - self._overload_since < self._config.overload_delay:
            return None
        victim = self._overload_victim()
        if victim is None:
            return None
        self._overload_since = now
        return self._cut(victim)

    def _cut(self, victim: str) -> Command | None:
        """Switch one load off for an overload. Automatic: back to WAITING.
        Forced: stays Forced, paused until there is room again."""
        if victim in self._on:
            command = self._turn_off(victim)
            self._reset_start_timer()
            return command
        self._paused[victim] = None
        self._forced_idle.discard(victim)
        return Command(victim, Action.TURN_OFF)

    def _forced_fits(self, load: LoadConfig, extra_w: float = 0.0) -> bool:
        """A Forced load may switch on now: the grid draw (plus ``extra_w``
        switched on with it) plus its power stays below the contracted power
        minus the safety margin, and its circuits stay within their limit.
        No start margin: its power is known. No limit or no reading: yes, a
        Forced load is never held back by a missing reading."""
        limit = self._config.contracted_power_w
        if (
            limit is not None
            and self._grid_w is not None
            and self._grid_w + extra_w + load.nominal_power_w
            > limit - self._config.contract_safety_w
        ):
            return False
        for circuit in self._circuits.values():
            if load.load_id not in circuit.load_ids:
                continue
            current = self._circuit_current(circuit.circuit_id)
            if current is None:
                continue
            amps, volts = current
            if amps + load.nominal_power_w / volts > circuit.limit_a:
                return False
        return True

    def _hold_forced(self, commands: list[Command]) -> list[Command]:
        """A Forced load about to switch on that does not fit (contracted
        power, circuits) is not switched on: it waits paused, still Forced,
        and comes back with the overload pauses (see _check_resume)."""
        kept: list[Command] = []
        extra = 0.0
        for command in commands:
            load_id = command.load_id
            if (
                command.action is Action.TURN_ON
                and load_id not in self._on
                and self._modes.get(load_id) is Mode.FORCED
            ):
                load = self._by_id[load_id]
                if not self._forced_fits(load, extra):
                    self._paused[load_id] = None
                    self._forced_idle.discard(load_id)
                    continue
                extra += load.nominal_power_w
            kept.append(command)
        return kept

    def _check_resume(self, now: datetime) -> list[Command]:
        """A paused Forced load comes back, highest priority first, once the
        grid and its circuits have room for it (see _forced_fits) for
        ``overload_resume_delay``. One at a time; never during an overload
        or, for a non-air conditioner, during a price peak."""
        if not self._paused:
            return []
        if self._overload_since is not None or self._circuit_over_since:
            for load_id in self._paused:
                self._paused[load_id] = None
            return []
        for load in self._loads:
            load_id = load.load_id
            if load_id not in self._paused:
                continue
            if (self._peak and load.compressor is None) or not self._forced_fits(load):
                self._paused[load_id] = None
                continue
            since = self._paused[load_id]
            if since is None:
                self._paused[load_id] = now
                continue
            if now - since < self._config.overload_resume_delay:
                continue
            before = self.relays_on
            del self._paused[load_id]
            # Back from the pause: a fresh start for its own checks.
            if load_id in self._forced_temper:
                self._forced_temper[load_id] = ForcedTemperPhase.FRESH
            self._forced_heat_since.pop(load_id, None)
            self._below_since.pop(load_id, None)
            self._past_grace.discard(load_id)
            # The next one waits again with this load back on.
            for other in self._paused:
                self._paused[other] = None
            return [Command(i, Action.TURN_ON) for i in sorted(self.relays_on - before)]
        return []

    # -- circuits ----------------------------------------------------------------

    def set_circuits(self, circuits: Iterable[CircuitConfig]) -> None:
        """Circuits with a current limit (unknown load ids are ignored)."""
        self._circuits = {
            c.circuit_id: replace(c, load_ids=frozenset(c.load_ids) & set(self._by_id))
            for c in circuits
        }
        for circuit_id in list(self._circuit_over_since):
            if circuit_id not in self._circuits:
                del self._circuit_over_since[circuit_id]

    @property
    def circuits(self) -> dict[str, CircuitConfig]:
        return dict(self._circuits)

    def circuit_over(self, circuit_id: str) -> bool:
        """The circuit is above its limit (last evaluation)."""
        return circuit_id in self._circuit_over_since

    def _circuit_current(self, circuit_id: str) -> tuple[float, float] | None:
        """(current A, voltage V) of a circuit, or None without a reading."""
        reading = self._circuit_readings.get(circuit_id)
        if reading is None or reading.current_a is None:
            return None
        if not math.isfinite(reading.current_a) or reading.current_a < 0:
            return None
        voltage = reading.voltage_v
        if voltage is None or not math.isfinite(voltage) or voltage < 100:
            voltage = DEFAULT_VOLTAGE_V
        return reading.current_a, voltage

    def _fits_circuits(self, load: LoadConfig) -> bool:
        """Current + start margin x its current stays within the limit of
        every circuit feeding it. No reading of such a circuit: never."""
        for circuit in self._circuits.values():
            if load.load_id not in circuit.load_ids:
                continue
            current = self._circuit_current(circuit.circuit_id)
            if current is None:
                return False
            amps, volts = current
            extra = self._config.start_margin * load.nominal_power_w / volts
            if amps + extra > circuit.limit_a:
                return False
        return True

    def _check_circuits(self, now: datetime) -> Command | None:
        """A circuit above its limit for ``overload_delay``: cut one of its
        loads, in the same order as for the contracted power. Without a
        reading nothing is cut."""
        for circuit in self._circuits.values():
            circuit_id = circuit.circuit_id
            current = self._circuit_current(circuit_id)
            if current is None or current[0] <= circuit.limit_a:
                self._circuit_over_since.pop(circuit_id, None)
                continue
            since = self._circuit_over_since.setdefault(circuit_id, now)
            if now - since < self._config.overload_delay:
                continue
            victim = self._overload_victim(circuit.load_ids)
            if victim is None:
                continue
            self._circuit_over_since[circuit_id] = now
            return self._cut(victim)
        return None

    def _overload_victim(self, members: frozenset[str] | None = None) -> str | None:
        """Automatic loads last started first, then Forced ones (lowest
        priority first); air conditioners after every other load. Only
        among ``members`` if given."""
        # A Forced load drawing nothing (its thermostat cut): cutting it
        # would not help.
        on = self.slot_load_ids
        if members is not None:
            on = on & members
        auto = [i for i in reversed(self._on) if i in on]
        forced = [
            load.load_id
            for load in reversed(self._loads)
            if load.load_id in on and load.load_id not in self._on
        ]
        def is_ac(load_id: str) -> bool:
            return self._by_id[load_id].compressor is not None
        for group in (
            [i for i in auto if not is_ac(i)],
            [i for i in forced if not is_ac(i)],
            [i for i in auto if is_ac(i)],
            [i for i in forced if is_ac(i)],
        ):
            if group:
                return group[0]
        return None

    def _battery_limit(self, battery_pct: float | None) -> int | None:
        """Loads allowed ON at once by the battery; None = no limit.

        Configured but without a valid reading: the strictest limit.
        """
        limits = self._config.battery_limits
        if not self._config.has_battery_sensor or not limits or self._cheap:
            return None
        if not _valid_pct(battery_pct):
            return limits[0][1]
        for threshold_pct, max_loads in limits:
            if battery_pct < threshold_pct:
                return max_loads
        return None

    def _is_battery_low(self, battery_pct: float | None) -> bool:
        """Below the lowest limit, or configured but without a valid reading."""
        limits = self._config.battery_limits
        if not self._config.has_battery_sensor or not limits:
            return False
        if not _valid_pct(battery_pct):
            return True
        return battery_pct < limits[0][0]

    def _check_loads(
        self, now: datetime, readings: Mapping[str, LoadReading]
    ) -> list[Command]:
        """Invalid readings, Templar target and 1/10 rule, load by load."""
        config = self._config
        commands = []
        for load in self._loads:
            load_id = load.load_id
            if (
                self._peak
                and load.compressor is None
                and self._modes.get(load_id) is Mode.FORCED
            ):
                continue  # paused for the price peak
            if load_id in self._paused:
                continue  # paused for an overload
            if load_id in self._forced_temper:
                command = self._check_forced_temper(now, load, readings.get(load_id))
                if command is not None:
                    commands.append(command)
                continue
            if self._modes.get(load_id) is Mode.FORCED:
                command = self._check_forced_charge(now, load, readings.get(load_id))
                if command is not None:
                    commands.append(command)
                continue
            if load_id in self._discharged or load_id in self._modes:
                continue
            reading = readings.get(load_id)

            # Invalid reading: tolerated for a while, then NO_READING.
            if not load.reading_is_valid(reading):
                since = self._invalid_since.setdefault(load_id, now)
                if (
                    load_id not in self._no_reading
                    and now - since >= config.load_reading_tolerance
                ):
                    self._no_reading.add(load_id)
                    if load_id in self._on:
                        commands.append(self._turn_off(load_id))
                        self._open_handover(now)
                continue
            self._invalid_since.pop(load_id, None)
            self._no_reading.discard(load_id)

            # Templar: target reached -> DISCHARGED (also if not even started).
            if (
                load.purpose is Purpose.TEMPER
                and reading.internal_temp_c >= load.temper_target_c
            ):
                if load_id in self._on:
                    commands.append(self._turn_off(load_id))
                    self._open_handover(now)
                self._discharged.add(load_id)
                continue

            # 1/10 rule: after the grace period, below cutoff for cutoff_hold.
            if load_id not in self._on or not load.has_power_meter:
                continue
            if now - self._on_since[load_id] < config.cutoff_grace:
                continue
            self._past_grace.add(load_id)
            if reading.power_w < load.cutoff_ratio * load.nominal_power_w:
                below_since = self._below_since.setdefault(load_id, now)
                if now - below_since >= config.cutoff_hold:
                    commands.append(self._turn_off(load_id))
                    self._discharged.add(load_id)
                    self._open_handover(now)
            else:
                self._below_since.pop(load_id, None)
        return commands

    def _check_forced_charge(
        self, now: datetime, load: LoadConfig, reading: LoadReading | None
    ) -> Command | None:
        """Forced in Charge (a water heater, a storage heater) stays ON
        until the user changes it. Once its own thermostat cuts (1/10 rule)
        it takes no slot, so another load can use the surplus; as soon as
        it draws again (1/10 of P_nom or more) it takes its slot back, ahead
        of every Automatic load (the last one started goes if there is not
        enough production). Without a power reading it keeps its slot.
        """
        load_id = load.load_id
        self._forced_heat_since.setdefault(load_id, now)
        if (
            reading is not None
            and reading.power_w is not None
            and load_id in self._forced_idle
            and reading.power_w >= load.cutoff_ratio * load.nominal_power_w
        ):
            self._forced_idle.discard(load_id)
            self._below_since.pop(load_id, None)
            return None
        if reading is None or reading.power_w is None:
            self._forced_idle.discard(load_id)
            self._below_since.pop(load_id, None)
            return None
        if load_id not in self._forced_idle and self._stopped_drawing(now, load, reading):
            self._forced_idle.add(load_id)
            self._open_handover(now)
        return None

    def _stopped_drawing(
        self, now: datetime, load: LoadConfig, reading: LoadReading
    ) -> bool:
        """1/10 rule for a heating Forced + Templar load: its own knob cut
        before the top of the range. After the grace period, below 1/10 of
        P_nom for cutoff_hold. Without a meter or a power reading: never.
        """
        load_id = load.load_id
        since = self._forced_heat_since.get(load_id)
        if since is None or not load.has_power_meter or reading.power_w is None:
            self._below_since.pop(load_id, None)
            return False
        if now - since < self._config.cutoff_grace:
            return False
        self._past_grace.add(load_id)
        if reading.power_w >= load.cutoff_ratio * load.nominal_power_w:
            self._below_since.pop(load_id, None)
            return False
        below_since = self._below_since.setdefault(load_id, now)
        return now - below_since >= self._config.cutoff_hold

    def _check_forced_temper(
        self, now: datetime, load: LoadConfig, reading: LoadReading | None
    ) -> Command | None:
        """Forced + Templar: a thermostat on the internal probe, whatever the
        surplus. Heats up to the top of the range, rests until the probe is
        below the bottom. Without a valid probe for a while: OFF, NO_READING.
        """
        load_id = load.load_id
        was_on = load_id in self.relays_on
        if not load.reading_is_valid(reading):
            since = self._invalid_since.setdefault(load_id, now)
            if (
                load_id not in self._no_reading
                and now - since >= self._config.load_reading_tolerance
            ):
                self._no_reading.add(load_id)
                # Back with a valid probe: decide again from the top.
                self._forced_temper[load_id] = ForcedTemperPhase.FRESH
                self._forced_heat_since.pop(load_id, None)
                self._below_since.pop(load_id, None)
                self._past_grace.discard(load_id)
                if was_on:
                    return Command(load_id, Action.TURN_OFF)
            return None
        self._invalid_since.pop(load_id, None)
        self._no_reading.discard(load_id)
        assert reading is not None and reading.internal_temp_c is not None
        assert load.temper_target_c is not None
        temp = reading.internal_temp_c
        phase = self._forced_temper[load_id]
        if phase is ForcedTemperPhase.FRESH:
            phase = (
                ForcedTemperPhase.HEATING
                if temp < load.temper_target_c
                else ForcedTemperPhase.RESTING
            )
        elif phase is ForcedTemperPhase.HEATING and (
            temp >= load.temper_target_c or self._stopped_drawing(now, load, reading)
        ):
            phase = ForcedTemperPhase.RESTING
        elif phase is ForcedTemperPhase.RESTING and temp < load.temper_restart_c:
            phase = ForcedTemperPhase.HEATING
        self._forced_temper[load_id] = phase
        now_on = phase is ForcedTemperPhase.HEATING
        if now_on:
            self._forced_heat_since.setdefault(load_id, now)
        else:
            self._forced_heat_since.pop(load_id, None)
            self._below_since.pop(load_id, None)
            self._past_grace.discard(load_id)
        if now_on and not was_on:
            return Command(load_id, Action.TURN_ON)
        if was_on and not now_on:
            self._open_handover(now)
            return Command(load_id, Action.TURN_OFF)
        return None

    def _evaluate_start(
        self,
        now: datetime,
        production_w: float | None,
        readings: Mapping[str, LoadReading],
    ) -> list[Command]:
        """Start rule.

        The start condition must hold for ``start_delay``. A dip (production
        below the threshold or unavailable) shorter than or equal to
        ``start_dip_tolerance`` is ignored: the count keeps running. A longer
        dip restarts the count. A load never starts while in a dip, nor while
        one of its own readings is invalid. With low battery nothing starts
        once the limit is reached, and the count only runs while it is not.
        """
        # While a Forced load waits to come back, nothing new starts.
        candidate = None if self._peak or self._paused else self.next_candidate()
        if candidate is None or (
            self._battery_max_loads is not None
            and len(self.slot_load_ids) >= self._battery_max_loads
        ):
            self._reset_start_timer()
            return []

        if self._candidate_id is not None and self._candidate_id != candidate.load_id:
            self._reset_start_timer()

        # A handover only counts if the surplus is there right away.
        if (
            self._handover_since is not None
            and self._condition_since is None
            and now - self._handover_since > self._config.start_dip_tolerance
        ):
            self._handover_since = None

        condition_met = (self._cheap and self._fits_contract(candidate)) or (
            production_w is not None
            and production_w
            >= start_threshold_w(
                self._base_load_w,
                self.committed_power_w,
                candidate.nominal_power_w,
                self._config.start_margin,
            )
            and self._fits_contract(candidate)
        )
        condition_met = condition_met and self._fits_circuits(candidate)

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

        if now - self._condition_since < self._start_wait():
            return []
        if self.compressor_resting_until(candidate.load_id) is not None:
            return []
        if not candidate.reading_is_valid(readings.get(candidate.load_id)):
            return []

        self._reset_start_timer()
        return [self._turn_on(candidate.load_id, now)]

    # -- bookkeeping ---------------------------------------------------------

    def _turn_on(self, load_id: str, now: datetime) -> Command:
        self._on.append(load_id)
        self._on_since[load_id] = now
        return Command(load_id, Action.TURN_ON)

    def _turn_off(self, load_id: str) -> Command:
        self._on.remove(load_id)
        self._on_since.pop(load_id, None)
        self._past_grace.discard(load_id)
        self._below_since.pop(load_id, None)
        return Command(load_id, Action.TURN_OFF)

    def _turn_off_last(self) -> Command:
        """LIFO: the last load started goes back to WAITING."""
        command = self._turn_off(self._on[-1])
        self._reset_start_timer()
        return command

    def _turn_off_all(self) -> list[Command]:
        """Every load ON goes back to WAITING, last started first."""
        commands = [self._turn_off(load_id) for load_id in list(reversed(self._on))]
        self._shortfall_since = None
        self._reset_start_timer()
        return commands

    def _start_wait(self) -> timedelta:
        """Wait before a start: short when a load has just handed over."""
        if self._handover_since is not None or self._cheap:
            return min(self._config.handover_delay, self._config.start_delay)
        return self._config.start_delay

    def _open_handover(self, now: datetime) -> None:
        """A load left its slot on its own (finished, or no reading): the
        next one may start after ``handover_delay`` if the surplus is there.
        """
        self._handover_since = now

    def _reset_start_timer(self) -> None:
        self._candidate_id = None
        self._condition_since = None
        self._dip_since = None
        self._handover_since = None
