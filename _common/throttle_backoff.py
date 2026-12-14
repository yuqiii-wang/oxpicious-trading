"""throttle_backoff — the T+1 backoff ledger every start of a PE process
passes (user-directed 2026-12-05: "if last time got 429 or 400 or other
err that repeatedly failed indicative of too many requests, wait t+1 day
to start again").

The downloads proxy swallows request failures (it logs and audits them;
the caller sees ``None``), so a rate-limited sweep used to run to its
end and EXIT NORMAL — satisfying its cadence gate while the items it
never fetched stayed behind. A sweep now STOPS at the throttle verdict
(``downloads._common/gating.ThrottleVerdict``) and records itself a
throttled exit; THIS module is the reading side of that record, shared
by every surface that starts such a process — the service's own
in-module gate, the maintainer's weekend tier job — so they all read
one ledger:

  * the ledger is ``monitor.service_audit`` itself: a throttled run's
    row carries the ``exit_reason`` marker ``THROTTLE_EXIT_PREFIX``
    (``'source throttled: ...'``) and its exit date on the China
    calendar is day T;
  * :meth:`ThrottleBackoff.blocked_on` is the T+1 rule — no start of the
    service on day T itself, whichever surface fires it (the nightly
    chain, the weekend tier job, the non-daily backfill, a manual run);
  * :meth:`ThrottleBackoff.retry_due` names the outstanding T+1 start:
    the throttled run is still the service's latest run and today is
    past T. A cadence gate stands aside for it (the weekly PE sweeps'
    in-module gate; the maintainer's Saturday-only tier job drives the
    tier on that day instead of skipping);
  * a run AFTER the throttled one clears the retry (the start happened)
    — whatever its own outcome wrote to the ledger.

Lives in ``_common`` (not ``downloads._common``) on purpose: the
maintainer reads it without importing the downloads package.
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime
from typing import Any, Optional
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from _common.db_commons import get_db_connection_async
from _common.sql_views import render_sql_view

__all__ = [
    "BACKOFF_EXIT_PREFIX",
    "CHINA_TZ",
    "THROTTLE_EXIT_PREFIX",
    "ThrottleBackoff",
    "china_today",
    "fetch_view_row",
]

CHINA_TZ = ZoneInfo("Asia/Shanghai")

_THROTTLE_LEDGER_VIEW = "_common/throttle_backoff/throttle_ledger"

# The exit_reason prefix that marks a source-throttled run in
# monitor.service_audit — the backoff's ledger key.
THROTTLE_EXIT_PREFIX = "source throttled"
# The exit_reason prefix of a start the backoff held (a no-op that must
# not read as a cadence-gated sweep's success).
BACKOFF_EXIT_PREFIX = "throttle backoff"


def china_today() -> date:
    """The China calendar date — the backoff's day arithmetic (a run that
    ends after midnight China time belongs to the next day)."""
    return datetime.now(CHINA_TZ).date()


def fetch_view_row(view_name: str, **args: Any) -> dict[str, Any] | None:
    """First row of a rendered sql view over a short-lived asyncpg
    connection, or None when it returns no row — the sync-face pattern of
    the maintainer jobs (a sync caller with no live event loop: the
    gates run at the start of a ``run()``, before any fetch). Shared by
    the gate reads of this module and of
    ``downloads._common.gating.days_since_last_normal_exit``."""
    view = render_sql_view(view_name, **args)

    async def _fetch() -> list:
        conn = await get_db_connection_async()
        try:
            return await conn.fetch(view.sql, *view.params)
        finally:
            await conn.close()

    rows = asyncio.run(_fetch())
    return dict(rows[0]) if rows else None


class ThrottleBackoff(BaseModel):
    """The throttle ledger's state for ONE service — what its latest
    source-throttled run means for a start made today.

    ``throttled_on`` is that run's exit date on the China calendar (day
    T); ``is_latest`` tells whether that throttled run is still the
    service's latest run (nothing has run since — the T+1 start is still
    outstanding). An empty model = no throttled run on record.
    """

    throttled_on: Optional[date] = None
    reason: str = ""
    is_latest: bool = False

    @classmethod
    def read(cls, service: str) -> "ThrottleBackoff":
        """The service's ledger state off monitor.service_audit (one read
        of the throttle_ledger view). The current run's still-open row
        is excluded by the view."""
        row = fetch_view_row(
            _THROTTLE_LEDGER_VIEW, service=service,
            throttle_prefix=THROTTLE_EXIT_PREFIX)
        if row is None or row["throttled_ended_at"] is None:
            return cls()
        ended_at = row["throttled_ended_at"]
        return cls(
            throttled_on=ended_at.astimezone(CHINA_TZ).date(),
            reason=row["throttled_reason"] or "",
            is_latest=row["latest_id"] == row["throttled_id"],
        )

    def blocked_on(self, today: date) -> bool:
        """The T+1 rule: no start on day T itself (or before it)."""
        return self.throttled_on is not None and today <= self.throttled_on

    def retry_due(self, today: date) -> bool:
        """The outstanding T+1 start of a run that is still the latest —
        the start a cadence gate stands aside for (a throttled Saturday
        crawl retries Sunday even though its last NORMAL exit is only a
        day old)."""
        return (self.is_latest and self.throttled_on is not None
                and today > self.throttled_on)

    def backoff_reason(self) -> str:
        """The audit trail's exit_reason of a start the backoff held."""
        return (f"{BACKOFF_EXIT_PREFIX}: last run was source-throttled "
                f"on {self.throttled_on.isoformat() if self.throttled_on else '?'} "
                f"({self.reason}) — next start not before T+1")
