"""server_cluster.maintainer.weekend_tier — the job-driven tier jobs'
shared body.

The nightly chain (``pipeline.py``) fires TRADING days only — a weekly
task anchored to the WEEKEND cannot ride it (Saturday is never a
trading day, so the chain's pass skips the whole day). A
:class:`SaturdayTierJob` is the cadence owner for ONE orchestration
tier file the chain cannot reach: it joins the shared
:class:`~server_cluster.maintainer.scheduler.MaintenanceScheduler`'s
20:00 Asia/Shanghai fire group (fires every day) and drives only on
SATURDAYS — the same weekend gate the 05:00 non-daily backfill uses
(``server_cluster/maintainer/non_daily.py``), so the re-runs never race
the trading-day chain. The tier drive is cadence-agnostic and so is the
gate's SHAPE (``_skip_reason`` — the fire date in, a skip reason or
None out): the every-day crypto tier job
(:mod:`server_cluster.maintainer.crypto_daily`) subclasses it with the
inverse gate — skip TRADING days, whose nights are the chain's own
downloads_daily / builds_daily steps.

FIRE-GROUP ORDER IS THE SEQUENCE. The scheduler is ONE thread that runs
a fire group's jobs serially in registration order
(``MaintenanceApp.jobs``) and computes a fire it slept past as
TOMORROW's — so a weekend job that must run AFTER another one does NOT
take its own later fire time: it would be missed whenever the earlier
job was still polling (the missed fire lands on the Sunday, where the
Saturday gate skips it). It shares the 20:00 group and is registered
after the job it follows. ``weekend_downloads`` (the SSE PE crawl) is
first; ``strategy_weekend`` (the weekend strategy catch-up run)
hands over from it. A pass that starts past midnight still belongs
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

THROTTLE T+1 RE-DRIVE (2026-12-05; user-directed "if last time got 429
or 400 or other err that repeatedly failed indicative of too many
requests, wait t+1 day to start again"): a Saturday-only cadence would
turn a source-throttled pass into a WEEK's wait (the next Saturday), so
a non-Saturday fire no longer skips outright — it first asks the
throttle ledger (:mod:`_common.throttle_backoff`) whether a step of the
tier is due its outstanding T+1 start (the throttled run is still the
service's latest, and today is past its exit day) and drives the tier
that day. The step's own gates let that start through (the weekly gate
stands aside for the outstanding retry — downloads.stock.sse.pe); a
retry that is throttled again re-arms the ledger, so the re-drive
repeats daily until a pass succeeds. A tier with no throttled step
skips exactly as before, and a failed ledger read reads as no retry
due (the skip must never fail the pass).
"""
from __future__ import annotations

import logging
import os
import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from _common.service_heartbeat import start_time_in_config
from _common.throttle_backoff import ThrottleBackoff, china_today
from server_cluster.maintainer.jobs import JobResult, MaintenanceJob, \
    MissedFireGuard, PassAudit
from server_cluster.maintainer.pipeline import (
    MonitorOrchestrationClient, MonitorOrchestrationError, RunConflictError,
    RunLostError, TierOutcome, tier_scripts)

logger = logging.getLogger(__name__)

CHINA_TZ = ZoneInfo("Asia/Shanghai")

# The weekend fire group (China time) — every Saturday tier job joins it
# (the module docstring: the group's registration order is the sequence).
DEFAULT_FIRE_AT = "20:00"

_TIER_POLL_S = 30.0

# How long a whole-tier start waits out the tier file's TASK-level runs
# (the task driver's — a whole-tier run overlaps their steps).
_TASK_RUN_WAIT_S = 30 * 60.0

# Saturday — the weekend fire day (weekday(): Monday == 0).
_SATURDAY_WEEKDAY = 5

# How long a status poll may keep failing to REACH the monitor
# (connection refused while the supervisor respawns it) before the pass
# fails — the nightly chain's window
# (``_DEFAULT_MONITOR_UNREACHABLE_S`` in pipeline.py), mirrored here.
_MONITOR_UNREACHABLE_S = 600.0


class WeekendTierRunRequest(BaseModel):
    """A job-driven tier's on-demand run body (the scheduled fire uses
    the default: no force — the cadence gate on)."""

    force: bool = Field(default=False, description="Drive even when "
                        "the cadence gate would skip (a non-Saturday "
                        "fire, a trading day — the testing/manual "
                        "escape hatch; the tier steps' own gates still "
                        "apply where they have one).")


class SaturdayTierJob(MaintenanceJob):
    """The driver of ONE orchestration tier file for a cadence the
    trading-day chain cannot fire — the cadence gate (:meth:
    `_skip_reason`, the Saturday check in the base) + the tier drive
    (adopt-or-start, poll to the exit under the wait cap). Subclasses
    set the class attributes below and ``name`` / ``description``;
    the base carries no tier-specific logic."""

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
    # The pass writes its own audit row (custom exit reason) — the
    # guarded run() must not add a second one.
    audits_self = True
    # The startup catch-up's rank (catch_up.py): the Saturday trio and
    # the crypto tier share one rank — the stable sort keeps the trio's
    # registration (handover) order, crypto registered last stays last.
    catch_up_priority = 40
    lane = "orchestration"
    # The Saturday gate IS the weekly cadence (the UI's frequency
    # filter) — the job fires daily at its fire_at but drives once a
    # week; an every-day subclass (crypto_daily) overrides back.
    freq = "weekly"
    # Whether the pass opens with the missed-fire tripwire (jobs.py —
    # best-effort, never fatal). The Saturday cadences leave it off: a
    # missed Saturday fire is covered by the next Saturday (plus the
    # 05:00 non-daily backfill). An EVERY-DAY tier job turns it on —
    # there a missed fire is a real data gap the next fire only heals a
    # day later, and the trail must say so.
    missed_fire_guard: bool = False

    def __init__(self, base_url: str | None = None) -> None:
        super().__init__()
        self._client = MonitorOrchestrationClient(base_url)
        self._request = WeekendTierRunRequest()
        # Fire time: env override → the job's own service_config
        # start_time (server_cluster/maintainer/<job>.json — the
        # 2026-12-08 migration of the shared DEFAULT_FIRE_AT; the
        # handover trio's files MUST stay equal — the sequence is the
        # registration order) → the class default as the fail-soft
        # fallback.
        self.fire_at = (os.environ.get(self.fire_at_env)
                        or start_time_in_config(self.audit_service)
                        or self.default_fire_at)

    def run(self, request: WeekendTierRunRequest | None = None
            ) -> JobResult:
        self._request = request or WeekendTierRunRequest()
        try:
            return super().run()
        finally:
            self._request = WeekendTierRunRequest()

    def _run(self) -> tuple[list[str], str]:
        started = datetime.now(timezone.utc)
        if self.missed_fire_guard:
            MissedFireGuard(self.audit_service, self.fire_at,
                            self.name).check()
        today = self._fire_date()
        if not self._request.force:
            skip = self._skip_reason(today)
            if skip is not None:
                detail = f"{skip} — {self.label} skipped (force bypasses)"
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
        """The China-calendar date of the fire this pass belongs to. Uses
        the queued fire instant when delayed/caught up, else falls back
        to the fire group's wall-clock slot (so a pass handed over past
        midnight still belongs to the fire that woke it)."""
        if self._for_fire_at is not None:
            return self._for_fire_at.astimezone(CHINA_TZ).date()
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

    def _skip_reason(self, today: date) -> str | None:
        """The fire's skip reason for ``today`` — None drives the tier
        (the force flag is the caller's, never re-checked here). The
        base gate is the SATURDAY cadence: a non-Saturday fire skips
        UNLESS one of the tier's steps is due its outstanding T+1 start
        after a source-throttled run (the throttle ledger) — that start
        the day's fire re-drives. A subclass with a different cadence
        overrides this (crypto_daily: the inverse gate — skip TRADING
        days, whose nights are the chain's own daily steps)."""
        if today.weekday() == _SATURDAY_WEEKDAY:
            return None
        retry = self._throttle_retry_services()
        if retry:
            logger.info("%s: not Saturday (%s), but %s is due its T+1 start "
                        "after a source-throttled run — driving %s today",
                        self.label, today.isoformat(), ", ".join(retry),
                        self.tier_file)
            return None
        return f"not Saturday ({today.isoformat()})"

    def _throttle_retry_services(self) -> list[str]:
        """The tier's step services due their outstanding T+1 start — a
        source-throttled run is still the service's latest and today is
        past its exit day (:mod:`_common.throttle_backoff`). Read on a
        non-Saturday fire only; a failed read is logged and reads as no
        retry due (the scheduled skip must never fail on it)."""
        try:
            today = china_today()
            return [service
                    for service in tier_scripts(self.tier_file)
                    if ThrottleBackoff.read(service).retry_due(today)]
        except Exception:  # noqa: BLE001 — the ledger is advisory here
            logger.warning("%s: throttle ledger read failed — reading no "
                           "T+1 retry due", self.label, exc_info=True)
            return []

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
        file: adopt theirs (a whole-tier run), or — when a task-level
        run took a step in the race — wait it out and start once more
        behind it."""
        tag = self._client_in_flight()
        if tag is not None:
            logger.info("%s: %s adopting in-flight run %s", self.label,
                        self.tier_file, tag)
            return tag
        self._wait_task_runs()
        try:
            tag = self._client.start(self.tier_file, arrange=True,
                                     force=True).tag
            logger.info("%s: %s started (%s)", self.label, self.tier_file,
                        tag)
            return tag
        except RunConflictError:
            tag = self._client_in_flight()
            if tag is not None:
                logger.info("%s: %s adopting in-flight run %s (409)",
                            self.label, self.tier_file, tag)
                return tag
            self._wait_task_runs()
            tag = self._client.start(self.tier_file, arrange=True,
                                     force=True).tag
            logger.info("%s: %s started (%s) behind its task-level "
                        "run(s)", self.label, self.tier_file, tag)
            return tag

    def _client_in_flight(self) -> str | None:
        """The in-flight WHOLE-TIER run tag for the tier file. A
        task-level run (scope ``tasks`` — the dependency-driven task
        driver's, one task each, 2026-12-13) does not stand for the
        tier and is never adopted: it is waited out by
        :meth:`_wait_task_runs` before a whole-tier start."""
        for run in self._client.in_flight():
            if run.file == self.tier_file and run.scope == "tier":
                return run.tag
        return None

    def _wait_task_runs(self) -> None:
        """Wait out the tier file's TASK-level runs (a whole-tier run
        overlaps the steps they hold — the runner would refuse the
        start with 409), at most :data:`_TASK_RUN_WAIT_S`; past it the
        start is attempted anyway and the runner's 409 stands."""
        deadline = time.monotonic() + _TASK_RUN_WAIT_S
        warned = False
        while True:
            tags = [run.tag for run in self._client.in_flight()
                    if run.file == self.tier_file and run.scope != "tier"]
            if not tags or time.monotonic() >= deadline:
                return
            if not warned:
                warned = True
                logger.info("%s: %s waiting for its in-flight task-level "
                            "run(s) %s", self.label, self.tier_file,
                            " ".join(tags))
            time.sleep(_TIER_POLL_S)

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
