"""PeriodWindow — data definition.

One weekly / monthly review window of the scheduled zhihu crawl
(:mod:`downloads.macro.zhihu.news.periods`)."""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from typing import Any, Dict

WEEKLY = "weekly"
MONTHLY = "monthly"

# Reviews about a period also land just AFTER it: weekly ones over the
# weekend / Monday after the Friday close, monthly ones at month end and
# in the first days of the next month. The acceptance window (and the
# force-refresh span) of a window runs to its last day + this grace.
WEEKLY_GRACE_DAYS = 1
MONTHLY_GRACE_DAYS = 5


@dataclass(frozen=True)
class PeriodWindow:
    """A calendar week (Mon..Sun) or calendar month the crawl asks about.

    *anchor* is the window's last trading day on or before the run date —
    the date the date-anchored query names and the artifact's
    ``target_date``. *key* identifies the window in the artifact filename.
    """
    kind: str                     # weekly | monthly
    start: datetime.date          # calendar first day
    end: datetime.date            # calendar last day
    anchor: datetime.date         # last trading day of the window so far

    def __post_init__(self) -> None:
        if self.kind not in (WEEKLY, MONTHLY):
            raise ValueError(f"unknown period kind: {self.kind!r}")

    @property
    def key(self) -> str:
        """``2026-W48`` for a week (ISO), ``2026-11`` for a month."""
        if self.kind == WEEKLY:
            iso_year, iso_week, _ = self.start.isocalendar()
            return f"{iso_year}-W{iso_week:02d}"
        return f"{self.start.year}-{self.start.month:02d}"

    @property
    def grace_days(self) -> int:
        """How long after the window's last day its reviews still land."""
        return WEEKLY_GRACE_DAYS if self.kind == WEEKLY else MONTHLY_GRACE_DAYS

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": self.kind, "key": self.key,
                "start": self.start.isoformat(), "end": self.end.isoformat(),
                "anchor": self.anchor.isoformat()}
