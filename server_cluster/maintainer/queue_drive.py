"""server_cluster.maintainer.queue_drive — the proactive queue driver.

User-directed 2026-12-10 ("make maintainer check and arrange queue task
to run more proactively, such as 10 mins check, if there are just a few
tasks in running, but some diff download src tasks are in queue, bring
them to run"), 2026-12-13 ("the maintainer can re-prioritize tasks and
clear due status, etc, and re-arrange to pick up tasks from to run
queue") and 2026-12-13 ("downloads type of tasks of non-conflicting
should run in parallel and on last time not started due (past due)
should just start as long as detected by maintainer orchestration"): an
INTERVAL job (every 10 min — the maintenance scheduler's first
non-daily cadence) that CHECKS + ARRANGES the chain's tiers and brings
the to-run queue's outstanding work to run — at each service's own
scheduled start, or at once when data is missing — instead of letting
everything sit until the nightly chain's 21:00 drive (user-directed
2026-12-11 "should not start from 17:00?" / "they should start 15:30;
17:00, 21:00"): the 15:30 sources are driven from 15:30, the 17:00
publishers from 17:00, and the 21:00 chain then finds most of the
download tier already done.

THE UNIVERSE IS THE WHOLE CHAIN (2026-12-13 — until then the download
tier alone): every daily-chain task (downloads, builds, analysis,
strategy) plus every DOWNLOAD of the non-daily tiers
(``downloads_weekly`` / ``downloads_monthly`` / ... / ``downloads_once``
— the weekly CSIndex PE sweep past its Saturday boundary, the once
szse reports crawl never succeeded). A non-daily task that is NOT a
download (a semiannual build, the monthly analysis review, the once
strategy backtest) stays the chain's own charge: its order there is
interleaved with the tiers that feed it, and none of them is
latency-sensitive. Downloads ride here whatever their tier — a past-due
one starts on the detection tick (its START rule below; the PE
throttle backoff still stands in front of the service itself).

1. **Idle-enough gate** — at most :data:`ProactiveQueueDriveJob.
   _BUSY_TASK_LIMIT` live DAILY tasks (a heartbeat row with no stop
   record and a beat inside the staleness window — the parallel guard's
   liveness rule). Residents are not tasks, and neither is a NON-DAILY
   task (2026-12-11, user-directed "non-daily task do not block daily
   tasks"): an archive crawl or a composition re-run running for hours
   never keeps the daily downloads waiting. Non-conflicting downloads
   run in parallel once the drive is going (the engine's width cap +
   one-slot-per-source rule — user-directed 2026-12-13).
2. **The 10-minute CHECK** — EVERY pass first re-arranges the chain's
   tiers (the task driver's opening arrangement: the arrangement rows
   are the arranger's arrange-time snapshots, so without the re-arrange
   a service whose ``start_time`` just passed would stay "ran since
   arranged" on stale rows, and a hole that appeared since the last
   pass would stay invisible). The check is round the clock: a
   missing-data row can appear at any hour. A failed arrange is
   fail-soft here, as it always was ("arrange unavailable — reading
   the stored rows").
3. **Outstanding gate** — the task driver's PROACTIVE readiness rule
   (:mod:`server_cluster.maintainer.task_driver`): a task arranged DUE
   whose last normal exit predates the arrangement (state due + no
   success since arranged — the board's to-run-queue test), with its
   ``dependent_prev_task`` data loaded. A row whose verdict carries
   MISSING-DATA evidence (db_missing / csv_missing / csv_present /
   check_failed) does NOT wait for its scheduled start — user-directed
   2026-12-13 "if there is missing data/date, should not care about
   next due, but by orchestration priority to run soon": it starts on
   the next tick, in the queue's priority order (the arranger stores a
   due repair row at its service_config rank plus the repair bonus —
   repairs first), held only by the rerun window (1h) after a clean
   run and by the failure backoff (1h after a non-normal exit). A row
   due by the calendar alone (PAST DUE — its boundary has passed)
   starts on the detection tick too: a DAILY one once its own
   ``start_time`` boundary after the last success has passed
   (:func:`_common.service_heartbeat.daily_due_at` — the daily skip
   rule, user-directed 2026-12-10 and 2026-12-11), a weekly / monthly /
   once download as soon as its row reads due. A step whose TIER FILE
   carries its own publish gate (``not_before`` — the 17:00 zhipu /
   gov news steps) starts all the same: the runner holds the step
   until the gate and runs it there (the detection is the driver's,
   the timing stays the step's). The pre-check's expected session
   rolls over at each service's OWN ``start_time``, so on a trading
   day nothing is "missing" for a 21:00 stage before 21:00 — only a
   real hole pulls a build / analysis / strategy task forward.
4. **The weekend rule, DAILY-ONLY** (user-directed 2026-12-12 "for
   daily download tasks in orchestration, let skip weekend and public
   holiday (unless there is missing date and codes), daily only"): on a
   weekend / public holiday the DAILY-freq tasks are admitted only when
   their verdict carries MISSING-DATA evidence (the weekend backfill) —
   a calendar-basis daily row is due only by cadence, and nothing
   publishes on a weekend / holiday to fetch. Weekly / monthly / once
   downloads are NOT weekend-gated: their boundary being past is the
   whole condition (the 2026-12-13 pickup of the weekly PE sweep).
5. **Beside a chain pass** — a pass running (or an interrupted record
   the startup resume owns) is no stand-down (2026-12-13: a partial
   manual pass used to freeze every other due task for its whole
   length — the queue driver itself sat among the jobs held behind
   it). The drivers share one drive group (:data:`task_driver.
   _DRIVE_GROUP` — neither pre-empts the other), a task one of them
   holds is left to it (the runner's per-step 409, the live
   heartbeat), and the queue driver returns at once when nothing of
   its own is live. BESIDE A PASS the drive narrows itself to
   DOWNLOADS (any tier): the builds / analysis / strategy work is that
   pass's own charge, in its order. What stays a hard stand-down is
   only the 30 minutes before the nightly fire
   (:data:`ProactiveQueueDriveJob._CHAIN_FIRE_STANDDOWN`) — the
   chain's own drive must start clean. A task with no cadence window
   (``occasionally`` — ``database.monitoring`` rides the chain's first
   tier) is due every pass by definition and stays the chain pass's
   own charge.

THE DRIVE IS TASK-LEVEL (2026-12-13, user-directed "in service config
to consolidate orchestration"): each outstanding task starts as its own
task-level run on the monitor's runner (``only_services``), never the
whole tier file — one outstanding task never re-runs its whole tier
(the 2026-12-11 audit trail shows twelve such whole-tier drives in one
afternoon). A task another surface already holds is simply left to it
(the runner's per-step 409). The drive polls what it started up to
:data:`ProactiveQueueDriveJob._DRIVE_WAIT_CAP_S` and starts whatever
else comes ready meanwhile; past the cap the runs are LEFT RUNNING
(never killed). The steps spawn incremental (the tier file's argv — no
``--force``) and the PE throttle backoff stands in front of every
service start regardless of surface, so a proactive drive is
incremental-only like every other drive.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from _common._holidays_and_weekdays import is_trading_day
from _common.db_commons import get_db_connection_async
from _common.service_heartbeat import freq_for, is_resident_for
from _common.sql_views import render_sql_view
from server_cluster.maintainer.jobs import MaintenanceJob, PassAudit
from server_cluster.maintainer.pipeline import (DAILY_CHAIN,
                                                NIGHTLY_CHAIN,
                                                NightlyPipelineJob)
from server_cluster.maintainer.scheduler import next_fire_for
from server_cluster.maintainer.task_driver import TaskDriver
from server_cluster.maintainer.task_graph import TaskGraph

logger = logging.getLogger(__name__)

CHINA_TZ = ZoneInfo("Asia/Shanghai")

# The daily-chain tiers — a task of one of these rides the queue driver
# by its own verdict; a task of a NON-daily tier only as a DOWNLOAD.
_DAILY_TIERS = frozenset(DAILY_CHAIN)


def _is_trading_day_fail_closed(d: date) -> bool:
    """Is ``d`` an A-share trading day? FAILS CLOSED on an unreadable
    holiday table (the chain gate's own convention —
    ``maintainer.pipeline.trading_day_at``): a day the calendar cannot
    vouch for reads as non-trading, so the daily downloads stand down
    on it."""
    try:
        return is_trading_day(d)
    except Exception:  # noqa: BLE001 — the calendar itself failed
        logger.exception("trading-day check failed — failing closed")
        return False


class ProactiveQueueDriveJob(MaintenanceJob):
    """The 10-minute check-arrange-drive of the chain's to-run queue."""

    name = "proactive_queue"
    description = (
        "Proactive queue drive, every 10 min: re-arrange the chain's "
        "tiers each pass and start every outstanding task as its own "
        "task-level run (arranged due, no success since, its "
        "dependent_prev_task data loaded) — the daily chain's tasks, "
        "plus every DOWNLOAD of the non-daily tiers past its boundary "
        "(the weekly PE sweep, the once szse crawl). A row with "
        "missing-data evidence starts on the next tick regardless of "
        "its scheduled start, at repair priority; a past-due row starts "
        "on the detection tick (a daily one at its own start_time); "
        "non-conflicting downloads run in parallel. A task that failed "
        "inside the last hour waits the backoff; a gap that persisted "
        "through a clean run is scheduled to its next start by the "
        "arranger. Weekends / holidays stand down for DAILY tasks "
        "except missing-data rows. Beside a chain pass the drive "
        "narrows to downloads; it stands down only for the 30 min "
        "before the chain fires.")
    audit_service = "server_cluster.maintainer.proactive_queue"
    audits_self = True
    interval_min = 10
    catch_up_priority = 45
    lane = "proactive"
    freq = "10min"

    _BUSY_TASK_LIMIT = 2
    """Idle-enough threshold — "just a few tasks in running" (user
    2026-12-10): at most this many live DAILY tasks for the drive to
    add the chain's due tasks."""
    _STALE_AFTER_S = 240
    """Beat staleness for "live" (the parallel guard's / the board's
    running-test window)."""
    _CHAIN_FIRE_STANDDOWN = timedelta(minutes=30)
    """No NEW drive starts this close to the nightly chain's fire (the
    chain adopts an in-flight same-tier run, so the overlap itself is
    safe — this only keeps the chain's own drive clean)."""
    _DRIVE_WAIT_CAP_S = 90 * 60
    """Poll cap for ONE drive. Past it the task-runs are LEFT RUNNING
    (never killed) and reported — a later pass reads the live tasks
    (the idle gate) and stands aside until they exit."""

    _VIEW_LIVE = "server_cluster/maintainer/proactive_queue/live_tasks"

    def __init__(self, pipeline: NightlyPipelineJob) -> None:
        super().__init__()
        self._pipeline = pipeline

    # ------------------------------------------------------------------
    # stand-down (the queue's held reason)
    # ------------------------------------------------------------------

    def catch_up_hold(self) -> str | None:
        """Why a drive must not start now: the nightly fire too close.
        A chain pass that is running — or an interrupted record the
        startup resume owns — is NO stand-down: beside a pass the drive
        narrows itself to downloads (:meth:`_admit`), and the two
        drivers share one drive group, so neither pre-empts the other."""
        nxt = next_fire_for(self._pipeline.fire_at)
        if datetime.now(CHINA_TZ) >= nxt - self._CHAIN_FIRE_STANDDOWN:
            return (f"the nightly chain fires at {self._pipeline.fire_at} "
                    "— standing down")
        return None

    @staticmethod
    def _admit(task, row, holiday: bool, pass_live: bool) -> bool:
        """The pass's admission, on top of the driver's readiness rule.
        Beside a chain pass, DOWNLOADS only (the pass owns the builds /
        analysis / strategy work in its own order). A non-daily tier's
        task rides only as a download — BY NAME PREFIX (the user's
        "downloads type of tasks": a weekly / monthly / once
        ``downloads.*`` task past its boundary; ``TaskSpec.
        is_daily_download`` would exclude it, being the DAILY-download
        rule) — never a semiannual build or a monthly analysis review:
        the chain interleaves those with the tiers that feed them. On a
        weekend / holiday the DAILY-freq tasks need missing-data
        evidence (the 2026-12-12 rule is daily-only — a weekly
        download past its boundary starts all the same)."""
        if pass_live and not task.service.startswith("downloads."):
            return False
        if task.tier not in _DAILY_TIERS:
            return task.service.startswith("downloads.")
        if holiday:
            return bool(row.missing_data) or task.freq != "daily"
        return True

    # ------------------------------------------------------------------
    # the pass
    # ------------------------------------------------------------------

    def _run(self) -> tuple[list[str], str]:
        started = datetime.now(timezone.utc)
        try:
            detail = self._drive_pass()
        except Exception as exc:
            PassAudit().record(self.audit_service, started, False,
                               f"{type(exc).__name__}: {exc}")
            raise
        PassAudit().record(self.audit_service, started, True, detail)
        return [], detail

    def _drive_pass(self) -> str:
        """One check-then-drive pass; the return line is the audit exit
        reason AND the JobResult detail."""
        hold = self.catch_up_hold()
        if hold is not None:
            # Re-checked at dispatch (queue_hold) — the world may have
            # moved between the pop and this run (e.g. the chain just
            # started). A stand-down pass is a normal no-op.
            return f"stand-down: {hold}"

        now_cn = datetime.now(CHINA_TZ)
        live = self._fetch_live_tasks()
        if len(live) > self._BUSY_TASK_LIMIT:
            return (f"idle skip: {len(live)} daily task(s) running "
                    f"(limit {self._BUSY_TASK_LIMIT}): "
                    + " ".join(sorted(live)[:6]))

        # Beside a chain pass (running, or an interrupted record the
        # startup resume owns) the drive narrows to DOWNLOADS — see
        # :meth:`_admit` and the module docstring.
        last = self._pipeline.last_pass()
        pass_live = bool(last.running
                         or (last.exists and last.ended is None))

        # The weekend rule, DAILY-ONLY (see :meth:`_admit`).
        holiday = not _is_trading_day_fail_closed(now_cn.date())
        graph = TaskGraph.load(NIGHTLY_CHAIN, NIGHTLY_CHAIN)
        driver = TaskDriver.proactive(
            self._pipeline, graph, label="proactive queue",
            admit=lambda task, row: self._admit(
                task, row, holiday, pass_live),
            arrange_first=True)
        result = driver.drive(stop=self._stop_after(
            time.monotonic() + self._DRIVE_WAIT_CAP_S))

        prefix = self._arranged_prefix(driver)
        if result.abort is not None:
            raise RuntimeError(f"{prefix}task drive aborted — "
                               f"{result.abort.detail}")
        if not result.started:
            return (f"{prefix}nothing outstanding in the chain"
                    + (" (non-trading day — daily missing-data rows only)"
                       if holiday else "")
                    + (" (a chain pass owns the non-download work)"
                       if pass_live else "")
                    + " — nothing to drive")
        logger.info("proactive queue: %d due task(s) picked up: %s",
                    len(result.started), " ".join(result.started))
        left = result.left_running
        detail = (f"{prefix}picked up {len(result.started)} task(s) "
                  f"({' '.join(result.started)}): {len(result.ran)} ran, "
                  f"{len(result.failed)} failed"
                  + (f", {len(left)} left running past the "
                     f"{self._DRIVE_WAIT_CAP_S:.0f}s cap: {' '.join(left)}"
                     if left else "")
                  + f" in {result.duration_s:.0f}s")
        log_fn = logger.warning if (result.failed or left) \
            else logger.info
        log_fn("proactive queue: %s", detail)
        return detail

    @staticmethod
    def _stop_after(deadline: float):
        """The task driver's stop predicate: True past ``deadline``
        (the drive's wait cap — its live task-runs are left running)."""
        return lambda: time.monotonic() >= deadline

    @staticmethod
    def _arranged_prefix(driver: TaskDriver) -> str:
        """The CHECK's detail prefix (the opening arrangement's
        summary, as the old per-pass arrange reported it)."""
        answer = driver.arranged
        if "unavailable" in answer:
            return f"arrange unavailable ({answer['unavailable']}); "
        if not answer:
            return "arranged (no summary); "
        return (f"arranged the chain tiers ({answer.get('due', '?')} due "
                f"of {answer.get('services', '?')}"
                + (f", {len(answer['scheduled_services'])} persisting "
                   "gap(s) scheduled"
                   if answer.get("scheduled_services") else "")
                + "); ")

    # ------------------------------------------------------------------
    # the gate read (one grouped pass — never a per-service loop)
    # ------------------------------------------------------------------

    def _fetch_live_tasks(self) -> set[str]:
        """The live DAILY tasks: residents are always live (not "tasks" —
        the arranger's rule) and a NON-DAILY task is not counted against
        the idle gate (non-daily work never blocks daily work)."""
        view = render_sql_view(self._VIEW_LIVE,
                               stale_after_s=self._STALE_AFTER_S)
        rows = asyncio.run(self._fetch(view.sql, list(view.params)))
        return {str(r["service"]) for r in rows
                if not is_resident_for(str(r["service"]))
                and freq_for(str(r["service"])) == "daily"}

    @staticmethod
    async def _fetch(sql: str, params: list) -> list:
        conn = await get_db_connection_async()
        try:
            return await conn.fetch(sql, *params)
        finally:
            await conn.close()
