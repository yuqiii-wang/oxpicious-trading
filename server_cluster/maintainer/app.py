"""server_cluster.maintainer.app — the maintenance server's lean app.

One lean FastAPI (the config-area own-app shape): liveness, the job
catalogue with each job's last result, and a run-on-demand trigger for
a single job or the shared schedule. ONE scheduler daemon thread owns
every fire — jobs declare their own ``fire_at`` group (03:30 shared
maintenance, 07:00 fleet bring-up, 12:00 crypto daily tier, 21:00
nightly pipeline chain, 20:00 Saturday weekend downloads + the
strategy weekly task + the news weekly task — one fire group the
serial scheduler runs in
registration order); the API shares the same job objects, so an
on-demand run refreshes ``last_result`` everywhere.
"""
from __future__ import annotations

import logging
import os
import time
from datetime import datetime
from typing import Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from server_cluster._common.config import AreaConfig, ClusterConfig
from server_cluster._common.process_manager import ProcessManager
from server_cluster.maintainer.backfill_latest import LatestSessionBackfillJob
from server_cluster.maintainer.cache_drop import build_cache_drop_router
from server_cluster.maintainer.bring_up import FleetBringUpJob
from server_cluster.maintainer.crypto_daily import CryptoDailyJob
from server_cluster.maintainer.daily_check import DailyDataCheckJob
from server_cluster.maintainer.halt import build_halt_router
from server_cluster.maintainer.archive_repair import (
    ArchiveRepairJob, ArchiveRepairPlanResponse,
    ArchiveRepairStateResponse)
from server_cluster.maintainer.jobs import (DbTableAuditArchiveJob,
                                            HostHealthArchiveJob,
                                            JobResult, LogCleanupJob,
                                            StatsDbBackupJob)
from server_cluster.maintainer.news_weekend import NewsWeekendJob
from server_cluster.maintainer.non_daily import (NonDailyBackfillJob,
                                                 NonDailyBackfillRunRequest)
from server_cluster.maintainer.non_daily_tiers import NonDailyTiersJob
from server_cluster.maintainer.pipeline import (DAILY_CHAIN, NIGHTLY_CHAIN,
                                                NightlyPipelineJob,
                                                PipelineLastPass,
                                                PipelineRunRequest)
from server_cluster.maintainer.processes import build_router
from server_cluster.maintainer.queue_drive import ProactiveQueueDriveJob
from server_cluster.maintainer.recycle import RecycleCoordinator, \
    build_recycle_router
from server_cluster.maintainer.scheduler import (JobScheduleStatus,
                                                 MaintenanceScheduler,
                                                 QueueSnapshot)
from server_cluster.maintainer.stage_completeness import (
    PersistedReading, StageCompletenessReader)
from server_cluster.maintainer.strategy_weekend import StrategyWeekendJob
from server_cluster.maintainer.task_driver import (FACE_CHAIN, FACE_QUEUE,
                                                   TaskDriver, TaskPlanRow)
from server_cluster.maintainer.task_graph import TaskGraph
from server_cluster.maintainer.weekend_downloads import WeekendDownloadsJob
from server_cluster.maintainer.weekend_tier import (
    SaturdayTierJob, WeekendTierRunRequest)

logger = logging.getLogger(__name__)

_STARTED_AT = time.time()


class MaintainerHealthResponse(BaseModel):
    service: str
    area: str
    pid: int
    uptime_s: float


class JobListResponse(BaseModel):
    jobs: list[JobScheduleStatus]
    queue: QueueSnapshot


class TaskPlanResponse(BaseModel):
    """GET /task-plan — the task engine's live, READ-ONLY evaluation of
    the nightly chain's dependency graph (2026-12-13): every task of the
    daily chain and its dependency closure, in start order, each with
    its band, priority, service_config ``dependent_prev_task``, the
    resolved dependency set, what it waits on and why it is not
    starting. Nothing is arranged or started — one board read (the same
    rows the Monitor UI's Orchestration board shows). ``face`` picks
    whose readiness rule the evaluation answers to (chain | queue —
    they differ on a gap-scheduled dependency)."""

    tiers: list[str] = Field(default_factory=list, description="The "
                             "nightly chain's tier files the plan is over.")
    face: str = Field(default=FACE_CHAIN, description="The readiness "
                      "rule the rows answer to: chain (the nightly "
                      "drain — the default) or queue (the proactive "
                      "to-run queue's own rule).")
    tasks: list[TaskPlanRow] = Field(default_factory=list)


class StageCompletenessResponse(BaseModel):
    """The stage data-completeness reading (GET serves the last
    persisted one — the stage gates' and the daily check's most recent
    read; POST /stage-completeness/check re-reads live first)."""

    present: bool = Field(description="False before the first reading "
                          "(no state file yet).")
    checked_at: Optional[datetime] = None
    total_gap_items: int = 0
    outcomes: list = Field(default_factory=list,
                           description="StageGapOutcome dicts, run "
                           "order (the merged panel's gaps table).")


class MaintenanceApp:
    """Composition for the maintainer area: the job catalogue + the
    scheduler + the wired FastAPI (one instance per server)."""

    def __init__(self, config: AreaConfig,
                 cluster: Optional[ClusterConfig] = None) -> None:
        self.config = config
        self.processes = ProcessManager(config)
        # The high-workload RECYCLE coordinator (2026-12-08): the action
        # face the monitor's WorkloadWatch POSTs — kill, wait
        # recycle_wait_s, restart; its pending plans resume on boot.
        self.recycle = RecycleCoordinator(config, self.processes)
        self.pipeline = NightlyPipelineJob()
        # The nightly NON-DAILY tiers (2026-12-11, user-directed
        # "non-daily task do not block daily tasks"): the weekly /
        # monthly / quarterly / semiannual / once downloads, the cadence
        # builds, the monthly analysis and the one-time strategy tiers
        # that left the chain pass — their own lane, after the daily
        # pass (the after_job handover), never on the chain lock.
        self.non_daily_tiers = NonDailyTiersJob(self.pipeline)
        self.non_daily_backfill = NonDailyBackfillJob()
        self.weekend_downloads = WeekendDownloadsJob()
        self.strategy_weekend = StrategyWeekendJob()
        self.news_weekend = NewsWeekendJob()
        self.crypto_daily = CryptoDailyJob()
        # Daily check shares the pipeline instance so it holds in the
        # queue while a nightly chain pass is running/resuming instead of
        # auditing unfinished analysis/strategy tables mid-chain.
        self.daily_data_check = DailyDataCheckJob(self.pipeline)
        # The backfill job shares the pipeline instance — its chain
        # trigger rides the ONE chain lock, never a second one.
        self.backfill_latest = LatestSessionBackfillJob(self.pipeline)
        # The proactive queue driver (2026-12-10, user-directed): the
        # 10-minute interval job that brings the board's outstanding due
        # download tasks to run while the host is underloaded — it reads
        # the pipeline's chain hold/fire time to stand down around the
        # nightly chain.
        self.proactive_queue = ProactiveQueueDriveJob(self.pipeline)
        # The on-demand archive repair pass (2026-12-17, user-directed
        # "by maintainer to send request with arg of archive option to
        # trigger archive build and analysis calculation"): walks the
        # tiers' builds./analysis. steps serially, each run with
        # --archive through its owning area server, yielding between
        # steps to the nightly chain. Shares the pipeline instance for
        # the chain hold.
        self.archive_repair = ArchiveRepairJob(self.pipeline)
        # The 03:30 housekeeping and the daily check ride the lightweight
        # lane; the chain and the backfill the orchestration lane; every
        # non-daily driver the non_daily lane (they never sit in front
        # of a daily job); the proactive driver its own.
        self.jobs: list = [LogCleanupJob(), StatsDbBackupJob(),
                           DbTableAuditArchiveJob(), HostHealthArchiveJob(),
                           FleetBringUpJob(),
                           self.daily_data_check, self.backfill_latest,
                           self.pipeline, self.non_daily_tiers,
                           self.non_daily_backfill,
                           self.weekend_downloads, self.strategy_weekend,
                           self.news_weekend, self.crypto_daily,
                           self.proactive_queue, self.archive_repair]
        # Unified queue-driven scheduler (2026-12-08): non-blocking
        # ticker + one worker lane each (lightweight / orchestration /
        # non_daily / proactive). Handles both
        # startup catch-up and runtime past-due fires, keeping held jobs
        # queued until blockers finish.
        self.scheduler = MaintenanceScheduler(self.jobs)
        self.pipeline.set_on_pass_finished(self.scheduler.wake)
        self.app = self._build_app()

    def _build_app(self) -> FastAPI:
        app = FastAPI(
            title=f"server-cluster-{self.config.area}",
            description="Resident maintenance API: the cluster's "
            "schedules — daily maintenance jobs (03:30), the fleet "
            "bring-up (07:00), the morning data audit (07:00: the UI "
            "API health + every daily_data_checks item's latest-"
            "loaded-vs-frontier check, stale items to the Cautions "
            "tab), the missing-session backfill (07:15: purge a "
            "partial latest-CLOSED-session's rows per daily-bar family "
            "and run downloads→builds→analysis through the pipeline "
            "job to fill it), the nightly pipeline chain (21:00 "
            "China time on A-share trading days: monitoring → "
            "downloads → builds → news → analysis → strategy driven "
            "through the monitor area's orchestration runner; stage "
            "gates hold the builds until the daily downloads are "
            "finished (none live-running, none in the to-run queue — the "
            "non-daily download tiers hold nothing), analysis until the "
            "daily builds are, and strategy "
            "until the daily analysis is; an "
            "interrupted pass resumes on restart and an aborted one "
            "re-drives itself, and the recovery surface GET "
            "/pipeline/last-pass + POST /pipeline/finish covers failed, "
            "wait-capped or interrupted passes), the nightly NON-DAILY "
            "tiers (since 2026-12-11, user-directed 'non-daily task do "
            "not block daily tasks': the non_daily_tiers job drives the "
            "weekly / monthly / quarterly / semiannual / once downloads, "
            "the cadence builds, the monthly analysis and the one-time "
            "strategy tiers on their OWN lane once the daily pass has "
            "ended — never on the chain lock, so no non-daily tier can "
            "hold or abort the daily tiers, the daily check or the "
            "backfill), the Saturday "
            "non-daily backfill (05:00 China time: the monitor area's "
            "/non-daily completeness checks + weekend re-runs of "
            "missing monthly/quarterly/semiannual tasks, weekly retry "
            "until loaded), and the Saturday-night weekend downloads "
            "(20:00 China time: the maintainer's weekend_downloads job "
            "drives scripts/orchestration/downloads_weekend.json — the "
            "SSE stock PE anchor crawl's weekly sweep, moved off the "
            "Monday-anchored downloads_weekly tier 2026-11-30 — "
            "arrange+force, polled to its exit), the Saturday-night "
            "strategy weekly task (the same 20:00 fire group, handed "
            "over from the weekend downloads: the maintainer's "
            "strategy_weekend job drives scripts/orchestration/"
            "strategy_weekend.json — the weekend catch-up strategy run "
            "(the plain incremental run over the index universe; the "
            "weekly Train Model + its conditional gate were removed "
            "2026-12-10 — the trainer is UI-triggered only and trains "
            "the weight matrix for one security) — "
            "arrange+force, polled to its exit), the Saturday-night "
            "news weekly task (the same 20:00 fire group, handed "
            "over from the strategy weekly task: the maintainer's "
            "news_weekend job drives scripts/orchestration/"
            "news_weekend.json — builds.text.weekend_impact, the "
            "weekend mode of the news-and-AI-daily feature: what the "
            "week's accumulated news and QA could have impact on the "
            "financial market (llm.llm_qa category 'weekend_impact'; "
            "stored rows only, no crawls) — arrange+force, polled to "
            "its exit), and the every-day crypto tier (12:00 China time on "
            "NON-trading days: the maintainer's crypto_daily job drives "
            "scripts/orchestration/crypto_daily.json — "
            "downloads.macro.gold_silver (the Binance-mirror BTC/ETH "
            "daily klines are UTC-day bars on a 24/7 market; the "
            "trading-day nights are the chain's own downloads_daily "
            "step 31 → builds_daily step 12) then builds.macro — "
            "arrange+force, polled to its exit), and, since "
            "2026-12-10, the proactive queue driver (the maintainer's "
            "proactive_queue job — a 10-minute INTERVAL cadence, the "
            "scheduler's first non-daily one, own proactive lane: "
            "when at most 2 non-resident tasks run and downloads_daily "
            "holds due tasks past their scheduled start (arranged due, "
            "no success since), start each as its own task-level run so "
            "queued download sources run ahead of the nightly chain — "
            "one task per run, never the whole tier file (2026-12-13); "
            "stands down while a chain pass runs/resumes (the task "
            "engine drives the outstanding daily downloads itself) and "
            "for 30 min before its fire) — plus, since "
            "2026-12-06, the STARTUP CATCH-UP (on every maintainer "
            "start, one daemon pass re-checks every scheduled job's "
            "monitor.service_audit trail against its most recent "
            "PASSED fire, queues the fires that found no live server "
            "— the silent day-long gaps the scheduler never caught up "
            "— and runs them highest catch_up_priority first after a "
            "settle: bring-up 90, backfill 85, the nightly chain 80 "
            "standing aside for its own startup resume/re-drive, "
            "daily check 70, non-daily 50, the Saturday trio + crypto "
            "40, the 03:30 housekeeping 10; "
            "MAINTAINER_CATCH_UP_DISABLED=1 skips it) — plus "
            "run-on-demand over the same job objects, and, since "
            "2026-11-13, the cluster's ONE resident-process EXECUTOR "
            "(the monitor/downloader detectors POST their restarts "
            "here instead of spawning in-process) — plus, since "
            "2026-12-08, the high-workload RECYCLE face (POST "
            "/processes/{service}/recycle: the monitor's WorkloadWatch "
            "asks a continuously-high process be killed, rested two "
            "minutes and restarted) — plus, since 2026-12-15, the "
            "HALT face (POST /halt: pause the RUNNING orchestrated "
            "tasks of a scope — all | downloads | non_downloads | a "
            "dotted service prefix, typically non_downloads, the "
            "computation-intensive stages — into the to-run queue; "
            "the task engine holds the scope's due tasks meanwhile "
            "and the queue pickup resumes them when the halt lifts) — "
            "plus, since 2026-12-17, the ARCHIVE REPAIR pass (the "
            "on-demand archive_repair job, never scheduled: POST "
            "/jobs/archive_repair/run walks the orchestration tiers' "
            "builds./analysis. steps serially, each run with --archive "
            "— the full-history source-vs-DB repair of "
            "_common.archive_compare — through its owning area server, "
            "yielding between steps to the nightly chain; GET "
            "/archive-repair/plan echoes the resolved plan, GET "
            "/archive-repair/state the pass progress).",
            version="1.0.0",
        )

        @app.on_event("startup")
        async def _start_threads() -> None:
            # An interrupted nightly chain (the live pass's state file)
            # resumes on a daemon thread — the in-flight tier, if any,
            # is adopted first, never raced; an ABORTED pass re-drives
            # itself (AbortedPassRedrive, after its settle delay).
            self.pipeline.resume_if_incomplete()
            # And an interrupted archive repair pass (the maintainer
            # died mid-walk) resumes the same way — from its first
            # non-terminal step; an ENDED record is the next POST's.
            self.archive_repair.resume_if_incomplete()
            # Start the unified queue-driven scheduler (ticker + one
            # worker lane each: lightweight / orchestration / non_daily /
            # proactive): catches up past-due fires after settle AND
            # keeps detecting/queuing past-due fires throughout uptime.
            self.scheduler.start()
            # And the interrupted high-workload recycles (a maintainer
            # restart between a plan's kill leg and its restart leg):
            # each pending plan's restart leg re-fires after the settle
            # guard — never left desired-stopped forever.
            self.recycle.resume_pending()

        @app.on_event("shutdown")
        async def _stop_threads() -> None:
            self.scheduler.stop()

        app.include_router(build_router(self.processes))
        # The high-workload RECYCLE face (2026-12-08): the monitor's
        # WorkloadWatch POSTs /processes/{service}/recycle here — kill,
        # two minutes, restart (see server_cluster/maintainer/recycle.py).
        app.include_router(build_recycle_router(self.recycle))
        # The cache-watermark drop EXECUTOR (2026-12 migration): the
        # monitor-area computer_monitor trigger POSTs /cache-drop when
        # memory use crosses the high watermark; this server runs the
        # root helper under the scoped sudo -n NOPASSWD entry.
        app.include_router(build_cache_drop_router())
        # The HALT face (2026-12-15): POST /halt pauses a scope's
        # running orchestrated tasks (all | downloads | non_downloads |
        # a dotted service prefix) into the to-run queue — the hold
        # registers on the shared registry first, the running children
        # stop at their owning servers, and the task engine's pickup
        # (the queue driver / the chain passes) brings them back when
        # the halt lifts (POST /halt/resume, GET /halt).
        app.include_router(build_halt_router(self.pipeline))

        @app.get("/health", response_model=MaintainerHealthResponse)
        async def health() -> MaintainerHealthResponse:
            return MaintainerHealthResponse(
                service=self.config.service, area=self.config.area,
                pid=os.getpid(), uptime_s=time.time() - _STARTED_AT)

        @app.get("/stats")
        async def stats() -> dict:
            health_row = await health()
            return {**health_row.model_dump(), "role": "maintenance",
                    "jobs": [j.name for j in self.jobs]}

        @app.get("/jobs", response_model=JobListResponse)
        def jobs() -> JobListResponse:
            return JobListResponse(
                jobs=self.scheduler.job_statuses(refresh_db=True),
                queue=self.scheduler.queue_snapshot(refresh_db=False),
            )

        @app.get("/queue", response_model=QueueSnapshot)
        def queue() -> QueueSnapshot:
            return self.scheduler.queue_snapshot(refresh_db=True)

        # THE TASK PLAN (2026-12-13): what the next drive would start,
        # what waits and on what — the dependency graph's face for the
        # Monitor UI's to-run queue. ``face=queue`` reads the graph
        # through the PROACTIVE queue driver's rule (the board's
        # annotation face — a gap-scheduled dependency counts loaded);
        # the default ``chain`` is the nightly drain's. A sync ``def``:
        # the board read rides asyncio.run (the threadpool, like /jobs).
        @app.get("/task-plan", response_model=TaskPlanResponse)
        def task_plan(face: str = FACE_CHAIN) -> TaskPlanResponse:
            if face not in (FACE_CHAIN, FACE_QUEUE):
                raise HTTPException(
                    status_code=422,
                    detail=f"unknown face {face!r} — "
                           f"{FACE_CHAIN} | {FACE_QUEUE}")
            return TaskPlanResponse(
                tiers=list(DAILY_CHAIN), face=face,
                tasks=TaskDriver.planner(
                    self.pipeline,
                    TaskGraph.load(DAILY_CHAIN, NIGHTLY_CHAIN),
                    face=face).plan())

        # THE ARCHIVE REPAIR faces (2026-12-17): the plan echo (the
        # resolved step list — the dry-run view, nothing executed) and
        # the live progress face of the on-demand archive-repair job.
        # Both sync ``def`` on the threadpool like /jobs — the plan
        # build reads the tier files per call.
        @app.get("/archive-repair/plan",
                 response_model=ArchiveRepairPlanResponse)
        def archive_repair_plan() -> ArchiveRepairPlanResponse:
            return self.archive_repair.plan_face()

        @app.get("/archive-repair/state",
                 response_model=ArchiveRepairStateResponse)
        def archive_repair_state() -> ArchiveRepairStateResponse:
            return self.archive_repair.state_face()

        # The stage data-completeness face (2026-12-09): the last
        # reading the stage gates' data phase / the daily check /
        # a manual check persisted. GET is instant (the state file);
        # the CHECK endpoint is sync ``def`` on purpose (it IS a read
        # pass — one shared connection, statement-capped, the
        # threadpool keeps the API live meanwhile).
        @app.get("/stage-completeness",
                 response_model=StageCompletenessResponse)
        def stage_completeness() -> StageCompletenessResponse:
            persisted = StageCompletenessReader.load_persisted()
            if persisted is None:
                return StageCompletenessResponse(present=False)
            return StageCompletenessResponse(
                present=True, checked_at=persisted.checked_at,
                total_gap_items=persisted.total_gap_items,
                outcomes=[o.model_dump(mode="json")
                          for o in persisted.outcomes])

        @app.post("/stage-completeness/check",
                  response_model=StageCompletenessResponse)
        def stage_completeness_check() -> StageCompletenessResponse:
            reading = StageCompletenessReader().read_sync()
            return StageCompletenessResponse(
                present=True, checked_at=reading.checked_at,
                total_gap_items=reading.total_gap_items,
                outcomes=[o.model_dump(mode="json")
                          for o in reading.outcomes])

        # The run endpoints are sync ``def`` on purpose: a job pass is
        # minutes-to-hours-long blocking work (a whole-tree mirror
        # walk, a full tier chain), and an async def would run it on
        # the event loop, wedging every other endpoint until the pass
        # ends. FastAPI runs sync endpoints on the threadpool, so the
        # API stays live meanwhile.
        @app.post("/jobs/{name}/run", response_model=JobResult)
        def run_job(name: str,
                    req: Optional[PipelineRunRequest] = None) -> JobResult:
            job = next((j for j in self.jobs if j.name == name), None)
            if job is None:
                raise HTTPException(
                    status_code=404, detail=f"no job named {name!r} — "
                    f"known: {[j.name for j in self.jobs]}")
            if isinstance(job, (NightlyPipelineJob, NonDailyBackfillJob,
                                NonDailyTiersJob)):
                result = job.run(req)
            elif isinstance(job, SaturdayTierJob):
                # The Saturday tier jobs take the force flag alone (the
                # chain's tiers / gates fields mean nothing to them).
                result = job.run(WeekendTierRunRequest(
                    force=bool(req and req.force)))
            else:
                result = job.run()
            self.scheduler.note_manual_run(job)
            return result

        @app.post("/jobs/run-all", response_model=list[JobResult])
        def run_all() -> list:
            return self.scheduler.run_all()

        # The nightly chain's recovery surface — an operator reads the
        # last pass's record and finishes what remains (an ABORTED pass
        # needs no such call: it re-drives itself). GET is instant;
        # finish is a sync ``def``
        # like the run endpoints (it IS a chain pass, hours-long).
        @app.get("/pipeline/last-pass", response_model=PipelineLastPass)
        async def pipeline_last_pass() -> PipelineLastPass:
            return self.pipeline.last_pass()

        @app.post("/pipeline/finish", response_model=JobResult)
        def pipeline_finish() -> JobResult:
            return self.pipeline.finish_incomplete()

        return app


def create_maintainer_app(config: AreaConfig,
                          cluster: Optional[ClusterConfig] = None) -> FastAPI:
    """The ``__main__`` entry — the config-area factory shape."""
    return MaintenanceApp(config, cluster).app
