"""next_check_at never hands the glue a deadline at or before the last
evaluation: such a deadline fires at once, re-evaluates with nothing new and
asks again, a busy loop (HA core at 100 % of a core, see 0.6.2)."""

from datetime import datetime, timedelta

from gaussolar_engine import Engine, GlobalConfig, LoadConfig, LoadReading, Mode

T0 = datetime(2026, 12, 30, 12, 0, 0)
HEATER = LoadConfig("heater", 2000, priority=1, has_power_meter=True)
PLENTY = 100_000.0


def s(value: float) -> timedelta:
    return timedelta(seconds=value)


def engine(contract: float | None = 5750) -> Engine:
    return Engine(GlobalConfig(base_load_w=300, contracted_power_w=contract), (HEATER,))


def run(e, start, end, grid=0.0, power=2000.0, step=10):
    """Evaluate every ``step`` seconds, checking the deadline each time."""
    now = start
    while now <= end:
        e.evaluate(now, PLENTY, {"heater": LoadReading(power_w=power)}, None, grid)
        deadline = e.next_check_at()
        assert deadline is None or deadline > now, (now, deadline)
        now += s(step)


def test_forced_load_paused_for_the_price_peak_leaves_no_past_deadline():
    e = engine()
    e.set_mode("heater", Mode.FORCED)
    run(e, T0, T0 + s(30))  # on, inside its grace period
    assert "heater" in e.relays_on
    e.set_stop_loads(True)
    run(e, T0 + s(40), T0 + s(1800))  # paused well past grace and hold
    assert "heater" not in e.relays_on
    e.set_stop_loads(False)
    run(e, T0 + s(1810), T0 + s(2400))
    assert "heater" in e.relays_on


def test_forced_load_paused_for_an_overload_leaves_no_past_deadline():
    e = engine()
    e.set_mode("heater", Mode.FORCED)
    run(e, T0, T0 + s(30))
    assert "heater" in e.relays_on
    # The house draws over the contract: the Forced load is paused.
    run(e, T0 + s(40), T0 + s(1800), grid=7000.0)
    assert "heater" not in e.relays_on
    assert "heater" in e.paused_load_ids


def test_forced_load_below_cutoff_then_paused_leaves_no_past_deadline():
    e = engine()
    e.set_mode("heater", Mode.FORCED)
    run(e, T0, T0 + s(600))  # past grace
    run(e, T0 + s(610), T0 + s(620), power=10.0)  # below 1/10: hold counting
    e.set_stop_loads(True)
    run(e, T0 + s(630), T0 + s(1800), power=10.0)
