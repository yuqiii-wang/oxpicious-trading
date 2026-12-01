"""server_cluster.maintainer.weekend_tier — the Saturday-night tier jobs'
shared body.

The nightly chain (``pipeline.py``) fires TRADING days only — a weekly
task anchored to the WEEKEND cannot ride it (Saturday is never a
trading day, so the chain's pass skips the whole day). A
:class:`SaturdayTierJob` is the weekend cadence owner for ONE
orchestration tier file: it joins the shared
:class:`~server_cluster.maintainer.scheduler.MaintenanceScheduler`'s
20:00 Asia/Shanghai fire group (fires every day) and drives only on
SATURDAYS — the same weekend gate the 05:00 non-daily backfill uses
(``server_cluster/maintainer/non_daily.py``), so the re-runs never race
the trading-day chain.

FIRE-GROUP ORDER IS THE SEQUENCE. The scheduler is ONE thread that runs
a fire group's jobs serially in registration order
(``MaintenanceApp.jobs``) and computes a fire it slept past as
TOMORROW's — so a weekend job that must run AFTER another one does NOT
take its own later fire time: it would be missed whenever the earlier
job was still polling (the missed fire lands on the Sunday, where the
Saturday gate skips it). It shares the 20:00 group and is registered
after the job it follows. ``weekend_downloads`` (the SSE PE crawl) is
first; ``strategy_weekend`` (the weekly Train Model + the full strategy
run) hands over from it. A pass that starts past midnight still belongs
to the fire that woke it (:meth:`SaturdayTierJob._fire_date`).

The job drives its tier file through the monitor area's orchestration
runner (the pipeline job's tier-drive pattern, reusing its
:class:`~server_cluster.maintainer.pipeline.MonitorOrchestrationClient`):
adopt an already-in-flight run of the same file (a manual /
UI-triggered run — waited out, never raced), else start one posted with
``arrange`` AND ``force`` — the arrangement verdicts still upsert (the
Monitor UI's Orchestration board stays fresh) but the calendar-boundary
skip is bypassed: THIS job is the cadence (the arrangement's weekly
boundary derives from the last success's weekday, which would re-anchor
a weekly task to whatever day the previous run landed on) — then poll
it to its exit under a wait cap. The tier's steps carry their own
in-module gates where they have one, so an off-cadence manual run of
the file stays a no-op.

One ``monitor.service_audit`` row records every pass (a non-Saturday
skip included, like every gated maintainer job). A tier that exceeds
the wait cap, or whose run the monitor loses TWICE, fails the pass
(ok=False + the caution trail) — it never aborts anything else:
weekend nights hold no dependents.
"""
from __future__ import annotations

import logging
import os
import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from server_cluster.maintainer.jobs import JobResult, MaintenanceJob, \
    PassAudit
from server_cluster.maintainer.pipeline import (
    MonitorOrchestrationClient, MonitorOrchestrationError, RunConflictError,
    RunLostError, TierOutcome)

logger = logging.getLogger(__name__)

CHINA_TZ = ZoneInfo("Asia/Shanghai")

# The weekend fire group (China time) — every Saturday tier job joins it
# (the module docstring: the group's registration order is the sequence).
DEFAULT_FIRE_AT = "20:00"

_TIER_POLL_S = 30.0

# Saturday — the weekend fire day (weekday(): Monday == 0).
_SATURDAY_WEEKDAY = 5

# How long a status poll may keep failing to REACH the monitor
# (connection refused while the supervisor respawns it) before the pass
# fails — the nightly chain's window
# (``_DEFAULT_MONITOR_UNREACHABLE_S`` in pipeline.py), mirrored here.
_MONITOR_UNREACHABLE_S = 600.0


class WeekendTierRunRequest(BaseModel):
    """A Saturday tier job's on-demand run body (the scheduled fire uses
    the default: no force — Saturday gate on)."""

    force: bool = Field(default=False, description="Drive even when "
                        "today is not Saturday (the testing/manual "
                        "escape hatch; the tier steps' own gates still "
                        "apply — a non-Saturday drive stays a no-op "
                        "unless the step's gate also passes).")


class SaturdayTierJob(MaintenanceJob):
    """The Saturday-night driver of ONE orchestration tier file — the
    Saturday gate + the tier drive (adopt-or-start, poll to the exit
    under the wait cap). Subclasses set the class attributes below and
    ``name`` / ``description``; the base carries no tier-specific
    logic."""

    # The tier file this job drives (scripts/orchestration/<stem>.json).
    tier_file: str
    # The fire-time / wait-cap env overrides and their defaults.
    fire_at_env: str
    tier_timeout_env: str
    default_fire_at: str = DEFAULT_FIRE_AT
    default_tier_timeout_s: float
    # The log prefix + the non-Saturday skip wording.
    label: str
    # The monitor.service_audit row's service + exit reason.
    audit_service: str
    audit_reason: str

    def __init__(self, base_url: str | None = None) -> None:
        super().__init__()
        self._client = MonitorOrchestrationClient(base_url)
        self._request = WeekendTierRunRequest()
        self.fire_at = os.environ.get(self.fire_at_env, self.default_fire_at)

    def run(self, request: WeekendTierRunRequest | None = None
            ) -> JobResult:
        self._request = request or WeekendTierRunRequest()
        try:
            return super().run()
        finally:
            self._request = WeekendTierRunRequest()

    def _run(self) -> tuple[list[str], str]:
        started = datetime.now(timezone.utc)
        today = self._fire_date()
        if today.weekday() != _SATURDAY_WEEKDAY and not self._request.force:
            detail = (f"not Saturday ({today.isoformat()}) — {self.label} "
                      "skipped (force bypasses)")
            logger.info("%s: %s", self.label, detail)
            PassAudit().record(self.audit_service, started, True,
                               self.audit_reason)
            return [], detail
        outcome = self._drive_tier()
        ok = outcome.state == "ok"
        detail = (f"{self.tier_file}: {outcome.state}"
                  + (f" ({outcome.detail})" if outcome.detail else ""))
        PassAudit().record(self.audit_service, started, ok,
                           self.audit_reason)
        logger.info("%s: %s", self.label, detail)
        if not ok:
            raise RuntimeError(detail)
        return [], detail

    def _fire_date(self) -> date:
        """The China-calendar date of the fire this pass belongs to. The
        scheduler thread runs a fire group's jobs serially, so a job
        registered after a long one starts hours after the group's fire
        — a pass handed over past midnight still belongs to the fire
        that woke it (the Saturday), not to the new day."""
        now = datetime.now(CHINA_TZ)
        try:
            hh, mm = (int(part) for part in self.fire_at.split(":"))
        except ValueError:
            # An unreadable override: the scheduler logs it and fires at
            # its own fallback — the wall-clock date is the best answer.
            return now.date()
        fired_today = now.replace(hour=hh, minute=mm, second=0,
                                  microsecond=0)
        return now.date() if now >= fired_today else \
            now.date() - timedelta(days=1)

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
                logger.warning("%s: %s run lost (%s) — recovering once "
                               "by re-adopt/re-start", self.label,
                               self.tier_file, exc)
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
                        "%s: %s status poll cannot reach the monitor "
                        "(%s) — riding out its restart window for up "
                        "to %.0fs", self.label, self.tier_file, exc,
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
                    f"{self.tier_file} still running after "
                    f"{self._tier_timeout_s():.0f}s wait cap")
            time.sleep(_TIER_POLL_S)
        failed = [s for s in status.steps if s.state == "failed"]
        failed_names = ", ".join(s.script for s in failed)
        if status.state == "failed" or failed:
            logger.warning("%s: %s %s (%d step(s) failed)", self.label,
                           self.tier_file, status.state, len(failed))
        return TierOutcome(
            file=self.tier_file,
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
            logger.info("%s: %s adopting in-flight run %s", self.label,
                        self.tier_file, tag)
            return tag
        try:
            tag = self._client.start(self.tier_file, arrange=True,
                                     force=True).tag
            logger.info("%s: %s started (%s)", self.label, self.tier_file,
                        tag)
            return tag
        except RunConflictError:
            tag = self._client_in_flight()
            if tag is None:
                raise
            logger.info("%s: %s adopting in-flight run %s (409)",
                        self.label, self.tier_file, tag)
            return tag

    def _client_in_flight(self) -> str | None:
        for run in self._client.in_flight():
            if run.file == self.tier_file:
                return run.tag
        return None

    def _tier_timeout_s(self) -> float:
        raw = os.environ.get(self.tier_timeout_env)
        if raw is None:
            return self.default_tier_timeout_s
        try:
            return max(0.0, float(raw))
        except ValueError:
            logger.warning("%s=%r unreadable — using %.0f",
                           self.tier_timeout_env, raw,
                           self.default_tier_timeout_s)
            return self.default_tier_timeout_s
