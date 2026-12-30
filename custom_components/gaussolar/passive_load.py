"""The house's own load, measured: what it draws without GausSolar's loads.

Pure Python (no Home Assistant imports). Used instead of the fixed base load
while the battery is high (see "Consumo base medido con la batería alta" in
DECISIONES.md).
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Iterable
from datetime import datetime, timedelta
from itertools import chain, islice

PASSIVE_LOAD_WINDOW = timedelta(minutes=5)


def passive_load_w(
    production_w: float | None,
    grid_w: float | None,
    battery_w: float | None,
    loads_w: Iterable[float | None],
) -> float | None:
    """Production + grid (drawn - sent) + battery (discharge - charge) -
    GausSolar's loads. None when any reading is missing."""
    values = [production_w, grid_w, battery_w]
    loads = list(loads_w)
    if any(v is None or not math.isfinite(v) for v in [*values, *loads]):
        return None
    return sum(values) - sum(loads)  # type: ignore[arg-type]


class PassiveLoadAverage:
    """Time-weighted average of the last ``window``.

    Each sample holds until the next one. The average is only given once the
    samples cover the whole window and none in it is missing (None).
    """

    def __init__(self, window: timedelta = PASSIVE_LOAD_WINDOW) -> None:
        self._window = window
        self._samples: deque[tuple[datetime, float | None]] = deque()

    def clear(self) -> None:
        self._samples.clear()

    def add(self, now: datetime, value: float | None) -> None:
        if self._samples and now < self._samples[-1][0]:
            self._samples.clear()  # the clock went back: start again
        if self._samples and self._samples[-1][0] == now:
            self._samples[-1] = (now, value)
        elif not self._samples or self._samples[-1][1] != value:
            # Each sample holds until the next one: a repeated value adds
            # nothing, so only changes are kept (fewer samples to walk).
            self._samples.append((now, value))
        start = now - self._window
        # Keep the last sample at or before the window's start.
        while len(self._samples) > 1 and self._samples[1][0] <= start:
            self._samples.popleft()

    def average(self, now: datetime) -> float | None:
        start = now - self._window
        if not self._samples or self._samples[0][0] > start:
            return None
        total = 0.0
        untils = chain(islice((at for at, _ in self._samples), 1, None), (now,))
        for (since, value), until in zip(self._samples, untils):
            since = max(since, start)
            if until <= since:
                continue
            if value is None:
                return None
            total += value * (until - since).total_seconds()
        return total / self._window.total_seconds()
