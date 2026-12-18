"""The house LOOKBACK CAP for history-counted statistics (2026-12-15).

User-directed: every statistic COUNTED OVER HISTORY — percentile /
quantile / rank-vs-own-history, historical sigma, expanding rank pools,
distributions and counts of percentage changes — looks back AT MOST
5 YEARS by default. The cap is a TRAILING window anchored at each row's
own date (never a today-anchored truncation), so stored rows stay
reproducible under incremental rebuilds.

Unit conventions:

- rows: 5 x 252 trading rows = 1260 (the TRADING_DAYS_PER_YEAR = 252
  convention of strategy/_trading.constants, mirrored here because
  ``_common`` must not import ``strategy``);
- calendar days: 5 x 365.25 = 1826 (the date-pool sites — rank pools,
  PE-percentile gates — evict on it).

Sites at or under the cap stay as they are; the cap never narrows what
a table holds, only how far back a statistic reaches. A site may exceed
it only as an explicit named exception with the reason stated where it
is passed.
"""
from __future__ import annotations

from datetime import date, timedelta

from pydantic import BaseModel, Field


class LookbackCap(BaseModel):
    """The maximum lookback of a history-counted statistic."""

    years: int = Field(default=5, ge=1)

    @property
    def rows(self) -> int:
        """The cap in trading rows (5 x 252 = 1260)."""
        return self.years * 252

    @property
    def days(self) -> int:
        """The cap in calendar days (5 x 365.25 = 1826)."""
        return int(self.years * 365.25)

    def since(self, as_of: date) -> date:
        """The earliest date a pool ending at ``as_of`` may hold."""
        return as_of - timedelta(days=self.days)

    def clamp_rows(self, window: int) -> int:
        """A requested row window clamped to the cap."""
        return min(int(window), self.rows)

    def clamp_days(self, days: int) -> int:
        """A requested calendar-day window clamped to the cap."""
        return min(int(days), self.days)


#: The production default every history-counted statistic reads.
MAX_LOOKBACK = LookbackCap()


__all__ = ["LookbackCap", "MAX_LOOKBACK"]
