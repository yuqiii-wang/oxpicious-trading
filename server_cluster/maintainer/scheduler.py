"""server_cluster.maintainer.scheduler — queue-driven maintenance scheduler.

Replaces the legacy single-thread blocking ``sleep → run`` loop (which
silently dropped any fire group whose wall-clock time elapsed while an
earlier group held the thread) AND the one-shot startup-only catch-up
(which never re-checked at runtime and permanently dropped held jobs):

1. **Ticker thread** (``cluster-maintainer-ticker``, never blocked by
   running jobs): wakes on boot (after the fleet settle delay), at every
   fire boundary, every ``_TICK_RECHECK_S`` seconds, and immediately
   whenever any job finishes. On each tick it refreshes the DB-backed
   last-pass summary (``monitor.service_audit`` via
   ``server_cluster/maintainer/jobs/last_pass_summary``), computes each
   scheduled job's most recent passed fire (``due_fire``) and next fire
   (``next_fire_at``), and enqueues any job that is past due and not yet
   serviced — including a new day's fire arriving while yesterday's pass
   is still running.
2. **Priority-ordered worker lanes**:
   - ``lightweight`` (``log_cleanup``, ``stats_db_backup``,
     ``db_table_audit_archive``, ``host_health_archive``,
     ``fleet_bring_up``, ``daily_data_check``): fast housekeeping and
     bring-up never wait 12+ hours behind an overnight pipeline chain;
     ``daily_data_check`` holds in the queue until ``nightly_pipeline``
     finishes so it never emits false stale cautions mid-chain.
   - ``orchestration`` (``nightly_pipeline``, ``latest_session_backfill``):
     serial DAILY tier drivers — the chain pass and the backfill that
     ride the ONE chain lock.
   - ``non_daily`` (``non_daily_backfill``, ``weekend_downloads``,
     ``strategy_weekend``, ``news_weekend``, ``non_daily_tiers``): every
     NON-DAILY driver (2026-12-11, user-directed "non-daily task do not
     block daily tasks") — serial among themselves, never in front of a
     daily job; ``non_daily_tiers`` hands over from the nightly chain
     through ``MaintenanceJob.after_job`` (the daily tiers first).
   - ``proactive`` (``proactive_queue`` — the 2026-12-10 interval
     driver): its OWN lane so a long tier drive never delays a chain
     handover waiting behind it in the orchestration lane.
3. **Held jobs stay queued, never dropped**: when ``job.queue_hold()``
   returns a reason (e.g. ``latest_session_backfill`` or a queued next-
   night ``nightly_pipeline`` waiting on ``_chain_lock``, or
   ``daily_data_check`` waiting for the chain to land), the entry stays
   in ``held`` state until a running job finishes and wakes the workers.
4. **No duplicate dispatch**: right before a worker runs a queued entry
   for ``due_fire``, it re-checks DB + in-memory completion so a fire
   already satisfied by startup resume or a manual API run is dropped
   cleanly instead of re-executed.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from _common.caution_log import record_service_error
from _common.db_commons import get_db_connection_async
from _common.service_heartbeat import start_time_in_config
from _common.sql_views import render_sql_view
from server_cluster.maintainer.jobs import JobResult, MaintenanceJob, PassAudit

logger = logging.getLogger(__name__)

CHINA_TZ = ZoneInfo("Asia/Shanghai")

DEFAULT_FIRE_AT = "03:30"
_FIRE_AT_ENV = "MAINTAINER_FIRE_AT"
# The shared pass's service_config identity — its file carries the pass's
# ``start_time`` (the former hardcoded DEFAULT_FIRE_AT, migrated
# 2026-12-08; is_resident/freq/priority keep resolving from the
# maintainer resident's own file exactly as before the file existed).
_SHARED_PASS_SERVICE = "server_cluster.maintainer.scheduler"

# Startup catch-up controls (preserved from catch_up.py).
SETTLE_ENV = "MAINTAINER_CATCH_UP_SETTLE_S"
DEFAULT_SETTLE_S = 120.0
DISABLE_ENV = "MAINTAINER_CATCH_UP_DISABLED"
CATCH_UP_AUDIT_SERVICE = "server_cluster.maintainer.catch_up"
CATCH_UP_AUDIT_REASON = "startup catch-up pass"

# Periodic safety tick so a missed wall-clock boundary, DB recovery, or
# hold release is always noticed promptly even without an explicit wake.
_TICK_RECHECK_S = 60.0
_IDLE_RECHECK_S = 3600.0

# Small grace before fire_at so OS timer jitter (waking a few ms early)
# never causes double-firing or false past-due detection.
_FIRE_JITTER_GRACE = timedelta(seconds=15)

_LAST_PASS_SUMMARY_VIEW = "server_cluster/maintainer/jobs/last_pass_summary"
_STATE_DIR = Path(__file__).resolve().parents[1] / "_state"
_QUEUE_STATE_FILE = _STATE_DIR / "maintainer_queue.json"

_LANES: tuple[str, ...] = ("lightweight", "orchestration", "non_daily",
                           "proactive")


class LastPassSummary(BaseModel):
    """DB-backed last-pass metadata from ``monitor.service_audit`` —
    survives maintainer restarts."""

    started_at: datetime | None = None
    ended_at: datetime | None = None
    ok: bool | None = None
    exit_reason: str | None = None
    last_ok_started_at: datetime | None = None


class QueuedJobEntry(BaseModel):
    """One active or queued entry in the maintainer scheduler queue."""

    job: str
    lane: str
    priority: int
    fire_at: str
    due_fire: datetime
    reason: str = Field(description="scheduled | past_due | startup_catch_up | manual")
    enqueued_at: datetime
    state: str = Field(description="queued | held | running")
    hold_reason: str | None = None


class JobScheduleStatus(BaseModel):
    """One job's complete live + DB-backed schedule/progress status for
    ``GET /jobs``."""

    name: str
    description: str
    scheduled: bool
    fire_at: str | None = None
    lane: str = "lightweight"
    freq: str = Field(
        default="daily",
        description="The job's cadence (the service_config freq "
        "vocabulary) — daily, or weekly for the Saturday gates; the "
        "merged schedule panel's frequency filter key.")
    priority: int = 0
    state: str = Field(default="idle",
                       description="idle | queued | held | running")
    running_since: datetime | None = None
    hold_reason: str | None = None
    queued_for_fire: datetime | None = None
    queued_reason: str | None = None
    last_due_fire: datetime | None = None
    past_due: bool = False
    next_fire_at: datetime | None = None
    last_run: LastPassSummary | None = None
    last_result: JobResult | None = None


class QueueSnapshot(BaseModel):
    """The maintainer's live queue snapshot for ``GET /queue``."""

    checked_at: datetime
    running: list[QueuedJobEntry] = Field(default_factory=list)
    queued: list[QueuedJobEntry] = Field(default_factory=list)
    held: list[QueuedJobEntry] = Field(default_factory=list)
    past_due_count: int = 0


def _parse_fire_at(raw: str, source: str, default: str) -> tuple[int, int]:
    try:
        hh, mm = raw.split(":")
        return int(hh), int(mm)
    except ValueError:
        logger.warning("%s=%r unreadable — using %s", source, raw, default)
        hh, mm = default.split(":")
        return int(hh), int(mm)


def _fire_at_hour_minute() -> tuple[int, int]:
    """The SHARED pass's fire time (jobs with their own ``fire_at``
    resolve theirs in their own module — one env per fire). The
    boundary lives in the shared pass's service_config file
    (``server_cluster/maintainer/scheduler.json`` ``start_time``,
    2026-12-08 — the migration of the former hardcoded
    ``DEFAULT_FIRE_AT``): the env override wins, the config read is
    next (:func:`_common.service_heartbeat.start_time_in_config`), and
    the py constant stays only as the fail-soft fallback."""
    configured = (os.environ.get(_FIRE_AT_ENV)
                  or start_time_in_config(_SHARED_PASS_SERVICE)
                  or DEFAULT_FIRE_AT)
    return _parse_fire_at(configured, _FIRE_AT_ENV, DEFAULT_FIRE_AT)


def effective_fire_at(job: MaintenanceJob) -> str:
    """The job's normalized ``HH:MM`` fire time — its own ``fire_at`` or
    the shared default."""
    hh, mm = _fire_at_hour_minute()
    return job.fire_at or f"{hh:02d}:{mm:02d}"


def due_fire_for(fire_at: str, now: datetime | None = None) -> datetime:
    """The most recent PASSED fire (China local) for ``HH:MM`` — today's
    when now is at/past it, else yesterday's."""
    hh, mm = _parse_fire_at(fire_at, "fire_at", DEFAULT_FIRE_AT)
    now_cn = (now or datetime.now(CHINA_TZ)).astimezone(CHINA_TZ)
    today = now_cn.replace(hour=hh, minute=mm, second=0, microsecond=0)
    return today if now_cn >= today else today - timedelta(days=1)


def due_fire_for_interval(interval_min: int,
                          now: datetime | None = None) -> datetime:
    """The most recent PASSED interval-grid instant (China local) for an
    ``interval_min`` job — the UTC epoch floored to the interval, so the
    grid is wall-clock independent (a restart, a DST-free zone change or
    a drift never shifts when the next grid falls)."""
    now_cn = (now or datetime.now(CHINA_TZ)).astimezone(CHINA_TZ)
    step_s = interval_min * 60
    grid_ts = int(now_cn.timestamp()) // step_s * step_s
    return datetime.fromtimestamp(grid_ts, tz=timezone.utc).astimezone(
        CHINA_TZ)


def due_for_job(job: MaintenanceJob,
                now: datetime | None = None) -> tuple[str, datetime]:
    """(fire label, the most recent passed due instant) for a scheduled
    job — the daily ``HH:MM`` fire for fire-time jobs, the interval grid
    for ``interval_min`` jobs. The ONE place the two cadence models
    resolve; every scanner/panel read goes through it."""
    if job.interval_min:
        return (f"*/{job.interval_min}min",
                due_fire_for_interval(job.interval_min, now))
    label = effective_fire_at(job)
    return label, due_fire_for(label, now)


def next_fire_for(fire_at: str, now: datetime | None = None) -> datetime:
    """The next UPCOMING fire (China local) strictly after ``now``."""
    hh, mm = _parse_fire_at(fire_at, "fire_at", DEFAULT_FIRE_AT)
    now_cn = (now or datetime.now(CHINA_TZ)).astimezone(CHINA_TZ)
    target = now_cn.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if target <= now_cn:
        target += timedelta(days=1)
    return target


def _seconds_to_next_fire(fire_at: str,
                          now: datetime | None = None) -> float:
    """Seconds until the next ``fire_at`` China-time fire (today's if it
    has not passed yet, otherwise tomorrow's)."""
    now_cn = (now or datetime.now(CHINA_TZ)).astimezone(CHINA_TZ)
    return (next_fire_for(fire_at, now_cn) - now_cn).total_seconds()


def _settle_s() -> float:
    raw = os.environ.get(SETTLE_ENV)
    if raw is None:
        return DEFAULT_SETTLE_S
    try:
        return max(0.0, float(raw))
    except ValueError:
        logger.warning("%s=%r unreadable — using %.0fs",
                       SETTLE_ENV, raw, DEFAULT_SETTLE_S)
        return DEFAULT_SETTLE_S


def _catch_up_disabled() -> bool:
    return os.environ.get(DISABLE_ENV, "").strip() == "1"


def _fmt_dt(dt: datetime | None) -> str:
    if dt is None:
        return "none"
    return dt.astimezone(CHINA_TZ).isoformat(timespec="seconds")


class MaintenanceScheduler:
    """Queue-driven daily maintenance scheduler: one non-blocking ticker
    thread + one priority-ordered worker lane each (``lightweight`` /
    ``orchestration`` / ``non_daily`` / ``proactive``)."""

    def __init__(self, jobs: list[MaintenanceJob]) -> None:
        self._jobs: list[MaintenanceJob] = list(jobs)
        self._job_by_name: dict[str, MaintenanceJob] = {
            j.name: j for j in self._jobs
        }
        self._reg_index: dict[str, int] = {
            j.name: idx for idx, j in enumerate(self._jobs)
        }
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._tick_wake = threading.Event()
        self._lane_wakes: dict[str, threading.Event] = {
            lane: threading.Event() for lane in _LANES
        }
        self._ticker_thread: threading.Thread | None = None
        self._worker_threads: dict[str, threading.Thread] = {}

        # Queue & progress state (guarded by self._lock).
        self._pending: dict[str, QueuedJobEntry] = {}
        self._running: dict[str, QueuedJobEntry] = {}
        # Latest fire instant covered (or attempted in-process) per job name.
        self._serviced_fire: dict[str, datetime] = {}
        # DB-backed last-pass summary cache: audit_service -> LastPassSummary.
        self._db_last_runs: dict[str, LastPassSummary] = {}
        self._db_read_ok: bool = False
        self._last_checked_at: datetime = datetime.now(timezone.utc)
        self._boot_at: datetime = datetime.now(CHINA_TZ)
        self._startup_scan_done: bool = False

    # ------------------------------------------------------------------
    # fire group inspection (kept for API/caller compatibility)
    # ------------------------------------------------------------------

    def fire_groups(self) -> dict[str, list[MaintenanceJob]]:
        """Scheduled FIRE-TIME jobs grouped by effective fire time
        (registration order preserved within each group). Interval jobs
        (``interval_min``) join no daily group — their cadence is the
        interval grid, resolved per scan."""
        groups: dict[str, list[MaintenanceJob]] = {}
        for job in self._jobs:
            if job.scheduled and job.interval_min is None:
                groups.setdefault(effective_fire_at(job), []).append(job)
        return groups

    def default_group(self) -> list[MaintenanceJob]:
        """The shared-pass jobs (``fire_at`` unset, no interval) — the
        run-all set."""
        return [job for job in self._jobs
                if job.scheduled and job.fire_at is None
                and job.interval_min is None]

    # ------------------------------------------------------------------
    # lifecycle
    # ------------------------------------------------------------------

    def start(self) -> None:
        if self._ticker_thread is not None:
            return
        self._boot_at = datetime.now(CHINA_TZ)
        for lane in _LANES:
            worker = threading.Thread(
                target=self._worker_loop, args=(lane,),
                name=f"cluster-maintainer-worker-{lane}", daemon=True)
            worker.start()
            self._worker_threads[lane] = worker
        self._ticker_thread = threading.Thread(
            target=self._ticker_loop, name="cluster-maintainer-ticker",
            daemon=True)
        self._ticker_thread.start()
        groups = self.fire_groups()
        armed = "; ".join(
            f"{fire_at} [{', '.join(j.name for j in jobs)}]"
            for fire_at, jobs in sorted(groups.items()))
        wait_s, _ = self._next_fire()
        logger.info("maintenance scheduler armed (queue-driven, lanes=%s): "
                    "%s (next boundary in %.0f s)",
                    ",".join(_LANES), armed, wait_s)

    def stop(self) -> None:
        self._stop.set()
        self._tick_wake.set()
        for ev in self._lane_wakes.values():
            ev.set()
        if self._ticker_thread is not None:
            self._ticker_thread.join(timeout=2.0)
        for worker in self._worker_threads.values():
            worker.join(timeout=2.0)

    def wake(self) -> None:
        """Wake the ticker and both lane workers (e.g. right after a
        pipeline pass or manual run completes so held jobs re-evaluate
        immediately)."""
        self._tick_wake.set()
        for ev in self._lane_wakes.values():
            ev.set()

    def run_all(self) -> list[JobResult]:
        """One synchronous pass over the SHARED-pass jobs now (the API's
        run-all endpoint)."""
        results: list[JobResult] = []
        for job in self.default_group():
            result = job.run()
            self.note_manual_run(job)
            results.append(result)
        return results

    def note_manual_run(self, job: MaintenanceJob) -> None:
        """Called after an on-demand ``POST /jobs/{name}/run`` finishes so
        the scheduler refreshes its DB cache, drops any now-redundant
        queued entry for the same fire, and wakes held jobs."""
        now_cn = datetime.now(CHINA_TZ)
        if job.scheduled:
            _, due = due_for_job(job, now_cn)
            with self._lock:
                self._serviced_fire[job.name] = due
                pending = self._pending.get(job.name)
                if pending is not None and pending.due_fire <= due:
                    self._pending.pop(job.name, None)
        self._refresh_db_progress(caution_on_error=False)
        self._persist_queue_state()
        self.wake()

    # ------------------------------------------------------------------
    # public status / queue reads (for GET /jobs and GET /queue)
    # ------------------------------------------------------------------

    def job_statuses(self, refresh_db: bool = True) -> list[JobScheduleStatus]:
        """Full per-job live + DB-backed status list."""
        if refresh_db:
            self._refresh_db_progress(caution_on_error=False)
        now_cn = datetime.now(CHINA_TZ)
        out: list[JobScheduleStatus] = []
        with self._lock:
            for job in self._jobs:
                if job.scheduled:
                    fire_at, due = due_for_job(job, now_cn)
                    nxt = (due + timedelta(minutes=job.interval_min)
                           if job.interval_min
                           else next_fire_for(fire_at, now_cn))
                else:
                    fire_at = due = nxt = None
                last_run = (self._db_last_runs.get(job.audit_service)
                            if job.audit_service else None)
                running_entry = self._running.get(job.name)
                pending_entry = self._pending.get(job.name)
                running_since = job.running_since
                if running_since is not None or running_entry is not None:
                    state = "running"
                    hold_reason = None
                elif pending_entry is not None:
                    hold_reason = self._entry_hold(job)
                    state = "held" if hold_reason is not None else "queued"
                else:
                    state = "idle"
                    hold_reason = None
                past_due = (
                    job.scheduled and due is not None
                    and not self._is_fire_serviced_locked(job, due)
                )
                out.append(JobScheduleStatus(
                    name=job.name,
                    description=job.description,
                    scheduled=job.scheduled,
                    fire_at=fire_at,
                    lane=job.lane,
                    freq=job.freq,
                    priority=job.catch_up_priority,
                    state=state,
                    running_since=running_since,
                    hold_reason=hold_reason,
                    queued_for_fire=(pending_entry.due_fire
                                     if pending_entry is not None else None),
                    queued_reason=(pending_entry.reason
                                   if pending_entry is not None else None),
                    last_due_fire=due,
                    past_due=past_due,
                    next_fire_at=nxt,
                    last_run=last_run,
                    last_result=job.last_result,
                ))
        return out

    def queue_snapshot(self, refresh_db: bool = True) -> QueueSnapshot:
        """Live snapshot of running, runnable-queued, and held entries."""
        if refresh_db:
            self._refresh_db_progress(caution_on_error=False)
        now_cn = datetime.now(CHINA_TZ)
        running: list[QueuedJobEntry] = []
        queued: list[QueuedJobEntry] = []
        held: list[QueuedJobEntry] = []
        past_due_count = 0
        with self._lock:
            for job in self._jobs:
                if not job.scheduled:
                    continue
                _, due = due_for_job(job, now_cn)
                if not self._is_fire_serviced_locked(job, due):
                    past_due_count += 1
            for entry in sorted(self._running.values(), key=self._sort_key):
                running.append(entry.model_copy(update={"state": "running",
                                                        "hold_reason": None}))
            for entry in sorted(self._pending.values(), key=self._sort_key):
                job = self._job_by_name.get(entry.job)
                hold = self._entry_hold(job) if job is not None else None
                if hold is not None:
                    held.append(entry.model_copy(update={"state": "held",
                                                         "hold_reason": hold}))
                else:
                    queued.append(entry.model_copy(update={"state": "queued",
                                                           "hold_reason": None}))
            checked_at = self._last_checked_at
        return QueueSnapshot(
            checked_at=checked_at,
            running=running,
            queued=queued,
            held=held,
            past_due_count=past_due_count,
        )

    # ------------------------------------------------------------------
    # ticker loop — due detection & queuing (never executes jobs)
    # ------------------------------------------------------------------

    def _next_fire(self) -> tuple[float, list[MaintenanceJob]]:
        """(seconds until the earliest group's next fire, that group)."""
        now_cn = datetime.now(CHINA_TZ)
        best_s: float | None = None
        best_jobs: list[MaintenanceJob] = []
        for fire_at, jobs in self.fire_groups().items():
            seconds = _seconds_to_next_fire(fire_at, now_cn)
            if best_s is None or seconds < best_s:
                best_s, best_jobs = seconds, jobs
        if best_s is None:
            return _IDLE_RECHECK_S, []
        return best_s, best_jobs

    def _ticker_loop(self) -> None:
        # Warm the DB last-pass cache right away on this daemon thread
        # (never inside uvicorn's startup event loop) so GET /jobs has
        # DB-backed last runs even during the boot settle window.
        self._refresh_db_progress(caution_on_error=False)
        # Fleet residents may still be booting right after maintainer
        # start; wait the settle delay before the initial startup
        # catch-up scan so monitor /residents/ensure-up is reachable.
        settle_s = _settle_s()
        if settle_s > 0:
            if self._stop.wait(settle_s):
                return
        self._startup_scan()
        while not self._stop.is_set():
            wait_s, _ = self._next_fire()
            sleep_s = max(1.0, min(wait_s + 0.25, _TICK_RECHECK_S))
            self._tick_wake.wait(sleep_s)
            self._tick_wake.clear()
            if self._stop.is_set():
                break
            try:
                self._scan_and_enqueue(startup=False)
            except Exception:  # noqa: BLE001 — ticker must never die
                logger.exception("maintenance ticker scan raised")

    def _startup_scan(self) -> None:
        """Initial past-due scan at boot (replaces one-shot StartupCatchUp).
        Honors ``MAINTAINER_CATCH_UP_DISABLED=1`` by marking pre-boot due
        fires as skipped while still arming all future fires."""
        if _catch_up_disabled():
            now_cn = datetime.now(CHINA_TZ)
            with self._lock:
                for job in self._jobs:
                    if job.scheduled:
                        _, due = due_for_job(job, now_cn)
                        self._serviced_fire[job.name] = due
                self._startup_scan_done = True
            logger.info("startup catch-up disabled via %s=1 — pre-boot "
                        "due fires skipped; future fires remain armed",
                        DISABLE_ENV)
            return
        try:
            enqueued = self._scan_and_enqueue(startup=True)
            with self._lock:
                self._startup_scan_done = True
            if not enqueued:
                logger.info("startup catch-up: nothing missed — every "
                            "scheduled job has a pass at/after its most "
                            "recent passed fire")
            else:
                PassAudit().record(
                    CATCH_UP_AUDIT_SERVICE,
                    datetime.now(timezone.utc), True,
                    f"{CATCH_UP_AUDIT_REASON}: queued {len(enqueued)} job(s)")
        except Exception:  # noqa: BLE001 — never take down the ticker
            logger.exception("startup catch-up scan raised")

    def _scan_and_enqueue(self, *, startup: bool) -> list[QueuedJobEntry]:
        """Compare every scheduled job's ``due_fire`` against DB + in-memory
        progress; enqueue any past-due / newly-due job that is not yet
        serviced, running for that fire, or already queued."""
        db_ok = self._refresh_db_progress(caution_on_error=startup)
        now_cn = datetime.now(CHINA_TZ)
        now_utc = datetime.now(timezone.utc)
        added: list[QueuedJobEntry] = []

        with self._lock:
            self._last_checked_at = now_utc
            for job in self._jobs:
                if not job.scheduled:
                    continue
                fire_at, due = due_for_job(job, now_cn)

                # Fail safe when the DB audit trail is unreadable: never
                # unleash pre-boot / historical catch-ups blind, but DO
                # still fire scheduled boundaries reached since boot.
                if not db_ok and job.audit_service and due < self._boot_at:
                    continue

                if self._is_fire_serviced_locked(job, due):
                    # If a stale queued entry exists for an older fire,
                    # prune it now that the fire is satisfied.
                    existing = self._pending.get(job.name)
                    if existing is not None and existing.due_fire <= due:
                        self._pending.pop(job.name, None)
                    continue

                # Already actively running for this exact fire (or newer)?
                active = self._running.get(job.name)
                if active is not None and active.due_fire >= due:
                    continue

                # Already queued for this fire (or newer)?
                existing = self._pending.get(job.name)
                if existing is not None and existing.due_fire >= due:
                    continue

                lag_s = (now_cn - due).total_seconds()
                if startup:
                    reason = "startup_catch_up"
                elif lag_s > _TICK_RECHECK_S + 30.0:
                    reason = "past_due"
                else:
                    reason = "scheduled"

                hold = self._entry_hold(job)
                entry = QueuedJobEntry(
                    job=job.name,
                    lane=job.lane,
                    priority=job.catch_up_priority,
                    fire_at=fire_at,
                    due_fire=due,
                    reason=reason,
                    enqueued_at=now_utc,
                    state="held" if hold is not None else "queued",
                    hold_reason=hold,
                )
                self._pending[job.name] = entry
                added.append(entry)

        if added:
            ordered = sorted(added, key=self._sort_key)
            summary = "; ".join(
                f"{e.job} [{e.lane}, P{e.priority}, {e.reason}, "
                f"fire {_fmt_dt(e.due_fire)}"
                + (f", held: {e.hold_reason}" if e.hold_reason else "")
                + "]"
                for e in ordered
            )
            log_fn = logger.warning if (
                startup or any(e.reason == "past_due" for e in ordered)
            ) else logger.info
            log_fn("maintenance queue: enqueued %d job(s): %s",
                   len(ordered), summary)
            self._persist_queue_state()
            for ev in self._lane_wakes.values():
                ev.set()
        return added

    def _entry_hold(self, job: MaintenanceJob) -> str | None:
        """Why ``job``'s queued entry must wait (None = clear to run; the
        caller holds ``_lock``): its own runtime hold
        (:meth:`MaintenanceJob.queue_hold`), else its ``after_job``
        handover — the named job holds a queued or running entry here
        (or is running on demand)."""
        hold = job.queue_hold()
        if hold is not None or job.after_job is None:
            return hold
        if (self._job_by_name.get(job.after_job) is None
                or (job.after_job not in self._pending
                    and job.after_job not in self._running
                    and self._job_by_name[job.after_job].running_since
                    is None)):
            return None
        return f"waits for {job.after_job}"

    def _is_fire_serviced_locked(self, job: MaintenanceJob,
                                 due_fire: datetime) -> bool:
        """Whether ``due_fire`` is already covered by an in-memory record
        or a ``monitor.service_audit`` pass row (caller holds ``_lock``).
        A fire-time job's test is "a pass at/after the fire"; an interval
        job's is "a pass inside the trailing interval window" (at most
        one run per interval — a pass minutes before the grid instant
        still covers it, one from a previous interval does not)."""
        serviced = self._serviced_fire.get(job.name)
        if serviced is not None and serviced >= due_fire:
            return True
        if job.audit_service:
            summary = self._db_last_runs.get(job.audit_service)
            if summary is not None and summary.started_at is not None:
                if job.interval_min:
                    window_start = (due_fire
                                    - timedelta(minutes=job.interval_min)
                                    + _FIRE_JITTER_GRACE)
                else:
                    window_start = due_fire - _FIRE_JITTER_GRACE
                if summary.started_at.astimezone(CHINA_TZ) >= window_start:
                    return True
        return False

    # ------------------------------------------------------------------
    # worker loop — one thread per lane (lightweight / orchestration)
    # ------------------------------------------------------------------

    def _worker_loop(self, lane: str) -> None:
        wake_ev = self._lane_wakes[lane]
        while not self._stop.is_set():
            job, entry = self._pop_next_runnable(lane)
            if job is None or entry is None:
                wake_ev.wait(_TICK_RECHECK_S)
                wake_ev.clear()
                continue
            self._execute_entry(job, entry)

    def _pop_next_runnable(
        self, lane: str
    ) -> tuple[MaintenanceJob | None, QueuedJobEntry | None]:
        """Select the highest-priority unheld pending entry in ``lane``.
        Held entries remain in ``_pending`` (with refreshed ``hold_reason``)
        and are re-evaluated on the next wake."""
        with self._lock:
            candidates = sorted(
                (e for e in self._pending.values() if e.lane == lane),
                key=self._sort_key,
            )
            for entry in candidates:
                job = self._job_by_name.get(entry.job)
                if job is None:
                    self._pending.pop(entry.job, None)
                    continue
                if entry.job in self._running or job.running_since is not None:
                    continue
                hold = self._entry_hold(job)
                if hold is not None:
                    entry.state = "held"
                    entry.hold_reason = hold
                    continue
                # Claim it.
                self._pending.pop(entry.job, None)
                running = entry.model_copy(
                    update={"state": "running", "hold_reason": None})
                self._running[entry.job] = running
                return job, running
        return None, None

    def _execute_entry(self, job: MaintenanceJob,
                       entry: QueuedJobEntry) -> None:
        """Run one claimed queue entry after re-verifying the fire wasn't
        already serviced while it waited (e.g. startup resume or manual
        run)."""
        try:
            self._refresh_db_progress(caution_on_error=False)
            with self._lock:
                already_done = self._is_fire_serviced_locked(
                    job, entry.due_fire)
            if already_done:
                logger.info(
                    "maintenance queue: skipping %s for fire %s — already "
                    "serviced while waiting in queue",
                    job.name, _fmt_dt(entry.due_fire))
                return

            self._persist_queue_state()
            job.set_fire_context(entry.due_fire)
            result = job.run()
            with self._lock:
                self._serviced_fire[job.name] = entry.due_fire
            log_fn = logger.warning if not result.ok else logger.info
            log_fn(
                "maintenance pass [%s, %s, fire %s]: %s — %s (%.1fs, ok=%s)",
                entry.lane, entry.reason, _fmt_dt(entry.due_fire),
                result.job, result.detail, result.duration_s, result.ok)
        except Exception:  # noqa: BLE001 — worker must never die
            logger.exception("maintenance job %s raised in queue worker",
                             job.name)
            with self._lock:
                self._serviced_fire[job.name] = entry.due_fire
        finally:
            with self._lock:
                self._running.pop(job.name, None)
            self._refresh_db_progress(caution_on_error=False)
            self._persist_queue_state()
            # Wake ticker + other lane (e.g. daily_data_check held while
            # nightly_pipeline ran, or next-day nightly_pipeline queued).
            self.wake()

    # ------------------------------------------------------------------
    # DB last-pass summary + queue state persistence
    # ------------------------------------------------------------------

    def _refresh_db_progress(self, *, caution_on_error: bool) -> bool:
        services = sorted({job.audit_service for job in self._jobs
                           if job.audit_service})
        if not services:
            return True
        try:
            summaries = asyncio.run(self._fetch_last_passes(services))
        except Exception as exc:  # noqa: BLE001 — fail safe
            logger.warning("maintenance scheduler: DB progress read failed "
                           "(%s)", exc)
            if caution_on_error:
                record_service_error(
                    "maintenance scheduler: progress read failed — past-due "
                    "catch-up deferred",
                    dedupe_key="catch-up:progress-read",
                    detail={"error": f"{type(exc).__name__}: {exc}"},
                    service="server_cluster.maintainer", severity="warning")
            with self._lock:
                self._db_read_ok = False
            return False
        with self._lock:
            self._db_last_runs = summaries
            self._db_read_ok = True
        return True

    @staticmethod
    async def _fetch_last_passes(
        services: list[str],
    ) -> dict[str, LastPassSummary]:
        view = render_sql_view(_LAST_PASS_SUMMARY_VIEW, services=services)
        conn = await get_db_connection_async()
        try:
            rows = await conn.fetch(view.sql, *view.params)
        finally:
            await conn.close()
        out: dict[str, LastPassSummary] = {}
        for row in rows:
            service = str(row["service"])
            out[service] = LastPassSummary(
                started_at=row["last_started_at"],
                ended_at=row["last_ended_at"],
                ok=row["last_ok"],
                exit_reason=row["last_exit_reason"],
                last_ok_started_at=row["last_ok_started_at"],
            )
        return out

    def _persist_queue_state(self) -> None:
        """Best-effort atomic snapshot of the live queue to
        ``server_cluster/_state/maintainer_queue.json`` for diagnostics."""
        try:
            snap = self.queue_snapshot(refresh_db=False)
            _STATE_DIR.mkdir(parents=True, exist_ok=True)
            _QUEUE_STATE_FILE.write_text(
                json.dumps(snap.model_dump(mode="json"), indent=2) + "\n",
                encoding="utf-8")
        except OSError as exc:
            logger.debug("maintainer queue state write failed: %s", exc)

    def _sort_key(self, entry: QueuedJobEntry) -> tuple[int, int, str]:
        return (-entry.priority,
                self._reg_index.get(entry.job, 999),
                entry.job)
