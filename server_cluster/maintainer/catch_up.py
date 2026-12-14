"""server_cluster.maintainer.catch_up — the startup catch-up pass.

A maintainer fire that found no live server leaves no trace of its own
(the scheduler computes a fire it slept past as TOMORROW's) — the
MissedFireGuard cautions on the job's next ACTUAL run, which without
help is the NEXT scheduled fire, a day later. This module closes the
gap at STARTUP: after the scheduler arms and the pipeline job's own
startup recovery (interrupted-pass resume / aborted-pass re-drive) is
decided, one daemon thread

1. reads every scheduled job's PROGRESS — its latest
   ``monitor.service_audit`` pass row vs the job's most recent PASSED
   fire (today's ``effective_fire_at`` if now is past it, else
   yesterday's — the MissedFireGuard comparison shape). Every fire
   writes a row (a cadence skip included), so "no row at/after the
   fire" means that fire found no live server;
2. rebuilds the TO-RUN QUEUE from the missed jobs, ranked by the job's
   ``catch_up_priority`` (higher first; the stable sort keeps
   registration order within a rank, so the Saturday handover trio
   stays sequenced), each entry still subject to its job's
   ``catch_up_hold()`` stand-aside (the pipeline / backfill stand
   aside for the startup resume and re-drive);
3. after a settle delay (the fleet's residents are still booting when
   the maintainer starts — the first queued job, the bring-up, needs
   the monitor server answering), runs the queue SERIALLY, each pass
   through the job's guarded ``run()`` with default args (arranged /
   incremental everywhere; a failure is that job's ``ok=False`` result
   — the queue moves on) — and records ONE ``monitor.service_audit``
   row for itself, written only when the queue was non-empty.

A progress read that FAILS catches up NOTHING (log + caution — never
run every job blind because the trail was unreadable). Jobs the
scheduler never fires (``scheduled`` False) and jobs without an
``audit_service`` cannot be judged and are left to their own surfaces.

``MAINTAINER_CATCH_UP_SETTLE_S`` (env, seconds) overrides the settle
delay (default 120); ``MAINTAINER_CATCH_UP_DISABLED=1`` skips the whole
startup catch-up.
"""
from __future__ import annotations

import asyncio
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from _common.caution_log import record_service_error
from _common.db_commons import get_db_connection_async
from _common.sql_views import render_sql_view
from server_cluster.maintainer.jobs import MaintenanceJob, PassAudit
from server_cluster.maintainer.scheduler import effective_fire_at

logger = logging.getLogger(__name__)

CHINA_TZ = ZoneInfo("Asia/Shanghai")

# The progress read — the MissedFireGuard's own view (one service's
# latest monitor.service_audit pass start).
_LAST_PASS_VIEW = "server_cluster/maintainer/jobs/last_pass_started_at"

AUDIT_SERVICE = "server_cluster.maintainer.catch_up"
AUDIT_EXIT_REASON = "startup catch-up pass"

SETTLE_ENV = "MAINTAINER_CATCH_UP_SETTLE_S"
DEFAULT_SETTLE_S = 120.0
DISABLE_ENV = "MAINTAINER_CATCH_UP_DISABLED"


class CatchUpEntry(BaseModel):
    """One queued job — the queue log line's atoms."""

    job: str
    audit_service: str
    fire_at: str = Field(description="The job's effective HH:MM fire "
                         "time (China).")
    due_fire: datetime = Field(description="The most recent PASSED fire "
                               "(China local) — the instant the job's "
                               "trail must reach.")
    last_pass_started_at: datetime | None = Field(description="The "
                                                  "latest pass row's "
                                                  "start (None = no row "
                                                  "ever).")
    priority: int


class StartupCatchUp:
    """The maintainer's startup catch-up — check every scheduled job's
    progress, rebuild the to-run queue from the missed fires, run it
    highest-priority first (one daemon thread; started from the app's
    startup hook next to the pipeline's resume)."""

    def __init__(self, jobs: list[MaintenanceJob]) -> None:
        self._jobs = jobs
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------------
    # lifecycle
    # ------------------------------------------------------------------

    def start(self) -> None:
        if self._thread is not None or _disabled():
            return
        self._thread = threading.Thread(
            target=self._loop, name="cluster-maintainer-catch-up",
            daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        started = datetime.now(timezone.utc)
        try:
            settle_s = _settle_s()
            if settle_s > 0:
                time.sleep(settle_s)
            queue = self.plan()
            if not queue:
                logger.info("startup catch-up: nothing missed — every "
                            "scheduled job has a pass at/after its most "
                            "recent passed fire")
                return
            logger.warning(
                "startup catch-up: %d missed job(s), running "
                "highest-priority first: %s", len(queue), "; ".join(
                    f"{e.job} (P{e.priority}, fire {e.fire_at}, last "
                    f"pass {_fmt_last(e.last_pass_started_at)})"
                    for e in queue))
            ok = True
            for entry in queue:
                job = next((j for j in self._jobs
                            if j.name == entry.job), None)
                if job is None:
                    continue
                result = job.run()
                ok = ok and result.ok
                (logger.warning if not result.ok else logger.info)(
                    "startup catch-up: %s — %s (%.1fs, ok=%s)",
                    entry.job, result.detail, result.duration_s,
                    result.ok)
            PassAudit().record(AUDIT_SERVICE, started, ok,
                               AUDIT_EXIT_REASON)
        except Exception:  # noqa: BLE001 — the thread reports only
            logger.exception("startup catch-up failed")  # its own log

    # ------------------------------------------------------------------
    # the plan — what to run, by progress
    # ------------------------------------------------------------------

    def plan(self) -> list[CatchUpEntry]:
        """The to-run queue: every scheduled job whose latest
        ``monitor.service_audit`` pass predates its most recent passed
        fire (no row at/after the fire = that fire found no live
        server), minus the jobs whose ``catch_up_hold()`` stands aside,
        ranked ``catch_up_priority`` first (stable — registration order
        within a rank). A progress read that fails catches up NOTHING:
        logged AND cautioned, never run blind."""
        try:
            progress = asyncio.run(self._read_progress())
        except Exception as exc:  # noqa: BLE001 — fail safe: no read,
            logger.exception(  # no catch-up
                "startup catch-up: progress read failed — catching up "
                "nothing")
            record_service_error(
                "startup catch-up: progress read failed — no job "
                "caught up",
                dedupe_key="catch-up:progress-read",
                detail={"error": f"{type(exc).__name__}: {exc}"},
                service="server_cluster.maintainer", severity="warning")
            return []
        entries: list[CatchUpEntry] = []
        for job in self._jobs:
            if not job.scheduled or not job.audit_service:
                continue  # not scheduler-fired / not judgeable
            fire_at = effective_fire_at(job)
            due_fire = self._due_fire(fire_at)
            last = progress.get(job.audit_service)
            if last is not None and last >= due_fire:
                continue  # the fire was serviced
            hold = job.catch_up_hold()
            if hold is not None:
                logger.info("startup catch-up: %s missed its %s fire "
                            "but stands aside — %s", job.name, fire_at,
                            hold)
                continue
            entries.append(CatchUpEntry(
                job=job.name, audit_service=job.audit_service,
                fire_at=fire_at, due_fire=due_fire, last_pass_started_at=last,
                priority=job.catch_up_priority))
        # Stable sort: equal ranks keep registration order (the Saturday
        # handover trio weekend_downloads -> strategy_weekend ->
        # news_weekend must stay sequenced).
        return sorted(entries, key=lambda e: -e.priority)

    @staticmethod
    def _due_fire(fire_at: str) -> datetime:
        """The most recent PASSED fire (China local) for ``HH:MM`` —
        today's when now is past it, else yesterday's (the
        MissedFireGuard._previous_fires shape)."""
        hh, mm = (int(part) for part in fire_at.split(":"))
        now = datetime.now(CHINA_TZ)
        today = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        return today if now >= today else today - timedelta(days=1)

    async def _read_progress(self) -> dict[str, datetime]:
        """Service -> the latest pass row's start (ONE asyncpg
        connection, the view per service — the daily-check pattern),
        over the scheduler-fired jobs that carry an audit service."""
        services = sorted({job.audit_service for job in self._jobs
                           if job.scheduled and job.audit_service})
        out: dict[str, datetime] = {}
        conn = await get_db_connection_async()
        try:
            for service in services:
                view = render_sql_view(_LAST_PASS_VIEW, service=service)
                rows = await conn.fetch(view.sql, *view.params)
                if rows and rows[0][0] is not None:
                    out[service] = rows[0][0]
        finally:
            await conn.close()
        return out


def _settle_s() -> float:
    """The settle delay before the queue runs (the fleet's residents
    are still booting at maintainer start)."""
    raw = os.environ.get(SETTLE_ENV)
    if raw is None:
        return DEFAULT_SETTLE_S
    try:
        return max(0.0, float(raw))
    except ValueError:
        logger.warning("%s=%r unreadable — using %.0fs",
                       SETTLE_ENV, raw, DEFAULT_SETTLE_S)
        return DEFAULT_SETTLE_S


def _disabled() -> bool:
    """``MAINTAINER_CATCH_UP_DISABLED=1`` skips the whole startup
    catch-up (the operator's escape hatch)."""
    return os.environ.get(DISABLE_ENV, "").strip() == "1"


def _fmt_last(last: datetime | None) -> str:
    """The queue log line's last-pass stamp (China local; 'none' when
    the job has no pass row at all)."""
    if last is None:
        return "none"
    return last.astimezone(CHINA_TZ).isoformat(timespec="seconds")
