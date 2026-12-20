"""Minute-by-minute log of what GausSolar sees and decides.

One CSV file per day in <config>/gaussolar_log/, kept for KEEP_DAYS days,
downloadable from the GausSolar panel. Meant for reviewing a trial run:
every minute one row per consumer (relay, what GausSolar wants, state,
power, temperatures) plus one row per event (a relay order, an order it
would have given while stopped, a relay switched from outside GausSolar).

Written for spreadsheets in the Home Assistant language: Spanish uses ";"
between columns and a decimal comma, so Excel opens it directly.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import logging
from pathlib import Path
import re

from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

FOLDER = "gaussolar_log"
KEEP_DAYS = 7
DAY_FILE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

COLUMNS = (
    "time",
    "automatic",
    "production_w",
    "battery_pct",
    "committed_w",
    "consumer",
    "relay",
    "gaussolar_wants",
    "state",
    "mode",
    "power_w",
    "internal_c",
    "room_c",
    "event",
    # Added in 0.4: last, so older files keep their columns.
    "grid_w",
    "cheap_grid",
    "stopped_for_peak",
    # Added in 0.6: battery power (+ discharging), the house's own load
    # measured (5-minute average) and the base load in use.
    "battery_w",
    "passive_w",
    "base_load_w",
)


class DataLog:
    """Buffers rows and appends them to the day's file once a minute."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.folder = Path(hass.config.path(FOLDER))
        comma = (hass.config.language or "").startswith("es")
        self._sep = ";" if comma else ","
        self._decimal = "," if comma else "."
        self._rows: list[tuple[date, str]] = []

    def _cell(self, value: object) -> str:
        if value is None:
            return ""
        if isinstance(value, bool):
            return "1" if value else "0"
        if isinstance(value, float):
            text = f"{value:.1f}".removesuffix(".0")
            return text.replace(".", self._decimal)
        text = str(value)
        if self._sep in text or '"' in text or "\n" in text:
            text = '"' + text.replace('"', '""') + '"'
        return text

    def add(self, moment: datetime, **values: object) -> None:
        line = self._sep.join(
            self._cell(moment.strftime("%Y-%m-%d %H:%M:%S") if c == "time" else values.get(c))
            for c in COLUMNS
        )
        self._rows.append((moment.date(), line))

    async def async_flush(self) -> None:
        if not self._rows:
            return
        rows, self._rows = self._rows, []
        try:
            await self.hass.async_add_executor_job(self._write, rows)
        except OSError:
            _LOGGER.warning("Could not write the GausSolar log", exc_info=True)

    def _write(self, rows: list[tuple[date, str]]) -> None:
        self.folder.mkdir(exist_ok=True)
        by_day: dict[date, list[str]] = {}
        for day, line in rows:
            by_day.setdefault(day, []).append(line)
        for day, lines in by_day.items():
            path = self.folder / f"{day.isoformat()}.csv"
            new = not path.exists()
            with path.open("a", encoding="utf-8-sig" if new else "utf-8") as file:
                if new:
                    file.write(self._sep.join(COLUMNS) + "\n")
                file.write("\n".join(lines) + "\n")
        oldest = max(by_day) - timedelta(days=KEEP_DAYS - 1)
        for path in self.folder.glob("*.csv"):
            if DAY_FILE.match(path.stem) and date.fromisoformat(path.stem) < oldest:
                path.unlink(missing_ok=True)

    async def async_days(self) -> list[str]:
        def _list() -> list[str]:
            if not self.folder.is_dir():
                return []
            return sorted(
                (p.stem for p in self.folder.glob("*.csv") if DAY_FILE.match(p.stem)),
                reverse=True,
            )

        return await self.hass.async_add_executor_job(_list)

    async def async_read(self, day: str) -> str | None:
        if not DAY_FILE.match(day):
            return None
        path = self.folder / f"{day}.csv"

        def _read() -> str | None:
            return path.read_text(encoding="utf-8-sig") if path.is_file() else None

        return await self.hass.async_add_executor_job(_read)
