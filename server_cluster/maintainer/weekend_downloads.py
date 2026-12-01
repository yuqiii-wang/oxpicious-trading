"""server_cluster.maintainer.weekend_downloads — the Saturday-night
weekend downloads fire.

The nightly chain (``pipeline.py``) fires TRADING days only — a weekly
task anchored to the WEEKEND cannot ride it (Saturday is never a
trading day, so the chain's pass skips the whole day). This job is the
weekend cadence owner: one fire group on the shared
:class:`~server_cluster.maintainer.scheduler.MaintenanceScheduler`
(default 20:00 Asia/Shanghai) that fires EVERY day but only drives on
SATURDAYS — the same weekend gate the 05:00 non-daily backfill uses
(``server_cluster/maintainer/non_daily.py``), so the re-runs never race
the trading-day chain. A missed fire is not caught up (the scheduler
rule); the next Saturday covers it, and the monitor area's Saturday
05:00 non-daily backfill is the mid-week-gap catch-up for genuinely
stale data (the pe service's ``db_source_freshness`` check,
``max_age_days`` 9).

The job drives ``scripts/orchestration/downloads_weekend.json`` through
the monitor area's orchestration runner (the pipeline job's tier-drive
pattern, reusing its :class:`~server_cluster.maintainer.pipeline.
MonitorOrchestrationClient`): adopt an already-in-flight run of the
same file (a manual / UI-triggered run — waited out, never raced),
else start one posted with ``arrange`` AND ``force`` — the arrangement
verdicts still upsert (the Monitor UI's Orchestration board stays
fresh) but the calendar-boundary skip is bypassed: THIS job is the
cadence (the arrangement's weekly boundary derives from the last
success's weekday, which would re-anchor the sweep to whatever day the
previous run landed on — the Monday anchoring this tier exists to
break) — then poll it to its exit under a wait cap. The tier's steps
carry their own in-module gates (``WEEKLY_GATE_DAYS`` +
today-is-Saturday in ``downloads.stock.sse.pe``), so an off-cadence
manual run of the file stays a no-op.

One ``monitor.service_audit`` row records every pass (a non-Saturday
skip included, like every gated maintainer job). A tier that exceeds
the wait cap, or whose run the monitor loses TWICE, fails the pass
(ok=False + the caution trail) — it never aborts anything else:
weekend nights hold no dependents.

``MAINTAINER_WEEKEND_DOWNLOADS_AT`` (env, ``HH:MM`` China time)
overrides the fire time for testing;
``MAINTAINER_WEEKEND_TIER_TIMEOUT_S`` (env, seconds) the wait cap.
"""
from __future__ import annotations

import logging
import os
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from server_cluster.maintainer.jobs import JobResult, MaintenanceJob, \
    PassAudit
from server_cluster.maintainer.pipeline import (
    MonitorOrchestrationClient, MonitorOrchestrationError, RunConflictError,
    RunLostError, TierOutcome)

logger = logging.getLogger(__name__)

CHINA_TZ = ZoneInfo("Asia/Shanghai")

DEFAULT_FIRE_AT = "20:00"
FIRE_AT_ENV = "MAINTAINER_WEEKEND_DOWNLOADS_AT"
TIER_TIMEOUT_ENV = "MAINTAINER_WEEKEND_TIER_TIMEOUT_S"
# The SSE stock PE anchor crawl is ~1-2h over the 77 important codes
# (the anti-bot pacing dominates); 4h is the generous cap — a weekend
# night holds nothing after it, so overshooting costs nothing but a
# late caution.
DEFAULT_TIER_TIMEOUT_S = 4 * 3600.0

_TIER_POLL_S = 30.0

# The tier file this job drives (scripts/orchestration/<stem>.json).
TIER_FILE = "downloads_weekend"

# Saturday — the weekend fire day (weekday(): Monday == 0).
_BACKFILL_WEEKDAY = 5

AUDIT_SERVICE = "server_cluster.maintainer.weekend_downloads"
AUDIT_EXIT_REASON = "weekend downloads tier"

# How long a status poll may keep failing to REACH the monitor
# (connection refused while the supervisor respawns it) before the pass
# fails — the nightly chain's window
# (``_DEFAULT_MONITOR_UNREACHABLE_S`` in pipeline.py), mirrored here.
_MONITOR_UNREACHABLE_S = 600.0


class WeekendDownloadsRunRequest(BaseModel):
    """The job's on-demand run body (the scheduled fire uses the
    default: no force — Saturday gate on)."""

    force: bool = Field(default=False, description="Drive even when "
                        "today is not Saturday (the testing/manual "
                        "escape hatch; the tier steps' own gates still "
                        "apply — a non-Saturday drive stays a no-op "
                        "unless the step's gate also passes).")


class WeekendDownloadsJob(MaintenanceJob):
    """The Saturday-night weekend downloads — drive the
    ``downloads_weekend`` tier file through the monitor area's
    orchestration runner and poll it to its exit."""

    name = "weekend_downloads"
    description = ("Saturday 20:00 (China time) weekend downloads: "
                   "drives scripts/orchestration/downloads_weekend.json "
                   "through the monitor area's /orchestration runner "
                   "(arrange+force — the job is the cadence; the steps' "
                   "own weekly gates keep off-cadence manual runs "
                   "no-ops) and polls the run to its exit under a 4h "
                   "wait cap. Non-Saturday fires skip (force bypasses); "
                   "missed fires are covered by the next Saturday (the "
                   "05:00 non-daily backfill catches a genuinely stale "
                   "sweep mid-week).")

    def __init__(self, base_url: str | None = None) -> None:
        super().__init__()
        self._client = MonitorOrchestrationClient(base_url)
        self._request = WeekendDownloadsRunRequest()
        self.fire_at = os.environ.get(FIRE_AT_ENV, DEFAULT_FIRE_AT)

    def run(self, request: WeekendDownloadsRunRequest | None = None
            ) -> JobResult:
        self._request = request or WeekendDownloadsRunRequest()
        try:
            return super().run()
        finally:
            self._request = WeekendDownloadsRunRequest()

    def _run(self) -> tuple[list[str], str]:
        started = datetime.now(timezone.utc)
        today = datetime.now(CHINA_TZ).date()
        if today.weekday() != _BACKFILL_WEEKDAY and not self._request.force:
            detail = (f"not Saturday ({today.isoformat()}) — weekend "
                      "downloads skipped (force bypasses)")
            logger.info("weekend downloads: %s", detail)
            PassAudit().record(AUDIT_SERVICE, started, True,
                               AUDIT_EXIT_REASON)
            return [], detail
        outcome = self._drive_tier()
        ok = outcome.state == "ok"
        detail = (f"{TIER_FILE}: {outcome.state}"
                  + (f" ({outcome.detail})" if outcome.detail else ""))
        PassAudit().record(AUDIT_SERVICE, started, ok, AUDIT_EXIT_REASON)
        logger.info("weekend downloads: %s", detail)
        if not ok:
            raise RuntimeError(detail)
        return [], detail

    # ------------------------------------------------------------------
    # the tier drive (the pipeline job's pattern, right-sized: a
    # weekend night holds no dependents, so a failure fails THIS pass
    # and stops — no chain, no stage gates, no pass state file)
    # ------------------------------------------------------------------

    def _drive_tier(self) -> TierOutcome:
        """Adopt an in-flight run of the tier file or start one, poll it
        to its exit under the wait cap. A run LOST mid-poll (a monitor
        restart wiped its in-memory run table) is recovered ONCE by
        re-adopting or re-starting; a second loss fails the pass. A poll
        the monitor could not be REACHED for rides out its restart
        window (``_MONITOR_UNREACHABLE_S``) before it fails — the pass
        must not die of the very restart the runner treats as routine."""
        tag = self._acquire_run()
        deadline = time.monotonic() + self._tier_timeout_s()
        lost_once = False
        unreachable_since: float | None = None
        while True:
            try:
                status = self._client.status(tag)
            except RunLostError as exc:
                if lost_once:
                    raise
                lost_once = True
                logger.warning("weekend downloads: %s run lost (%s) — "
                               "recovering once by re-adopt/re-start",
                               TIER_FILE, exc)
                tag = self._acquire_run()
                unreachable_since = None
                continue
            except MonitorOrchestrationError as exc:
                if exc.status_code is not None:
                    raise  # the monitor ANSWERED — a definite failure
                now = time.monotonic()
                if unreachable_since is None:
                    unreachable_since = now
                    logger.warning(
                        "weekend downloads: %s status poll cannot reach "
                        "the monitor (%s) — riding out its restart "
                        "window for up to %.0fs", TIER_FILE, exc,
                        _MONITOR_UNREACHABLE_S)
                if now - unreachable_since >= _MONITOR_UNREACHABLE_S:
                    raise
                time.sleep(_TIER_POLL_S)
                continue
            unreachable_since = None
            if status.state != "running":
                break
            if time.monotonic() >= deadline:
                raise MonitorOrchestrationError(
                    f"{TIER_FILE} still running after "
                    f"{self._tier_timeout_s():.0f}s wait cap")
            time.sleep(_TIER_POLL_S)
        failed = [s for s in status.steps if s.state == "failed"]
        failed_names = ", ".join(s.script for s in failed)
        if status.state == "failed" or failed:
            logger.warning("weekend downloads: %s %s (%d step(s) failed)",
                           TIER_FILE, status.state, len(failed))
        return TierOutcome(
            file=TIER_FILE,
            state="ok" if status.state == "done" else "failed",
            failed_steps=len(failed),
            detail=(f"{len(status.steps)} step(s)"
                    + (f", failed: {failed_names}" if failed else "")))

    def _acquire_run(self) -> str:
        """Adopt an already-in-flight run of the tier file, else start
        one — arrange+force (verdicts upsert, nothing skipped; the job
        IS the cadence). A 409 on start means somebody raced us to the
        file: adopt theirs."""
        tag = self._client_in_flight()
        if tag is not None:
            logger.info("weekend downloads: %s adopting in-flight run %s",
                        TIER_FILE, tag)
            return tag
        try:
            tag = self._client.start(TIER_FILE, arrange=True,
                                     force=True).tag
            logger.info("weekend downloads: %s started (%s)", TIER_FILE,
                        tag)
            return tag
        except RunConflictError:
            tag = self._client_in_flight()
            if tag is None:
                raise
            logger.info("weekend downloads: %s adopting in-flight run %s "
                        "(409)", TIER_FILE, tag)
            return tag

    def _client_in_flight(self) -> str | None:
        for run in self._client.in_flight():
            if run.file == TIER_FILE:
                return run.tag
        return None

    @staticmethod
    def _tier_timeout_s() -> float:
        raw = os.environ.get(TIER_TIMEOUT_ENV)
        if raw is None:
            return DEFAULT_TIER_TIMEOUT_S
        try:
            return max(0.0, float(raw))
        except ValueError:
            logger.warning("%s=%r unreadable — using %.0f",
                           TIER_TIMEOUT_ENV, raw, DEFAULT_TIER_TIMEOUT_S)
            return DEFAULT_TIER_TIMEOUT_S
