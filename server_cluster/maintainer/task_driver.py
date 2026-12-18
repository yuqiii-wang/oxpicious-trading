"""server_cluster.maintainer.task_driver — the dependency-driven TASK
driver.

THE READINESS RULE (user-directed 2026-12-13: "every service config
orchestration of a task besides a start time, also has a
dependent_prev_task field, that on all data loaded shall start" — "check
daily task downloads must be of higher priority, for many tasks are
dependent on full daily downloads"). A task STARTS when ALL of these
hold — and the driver starts every such task it can, in start order,
each tick of the loop:

1. OUTSTANDING — the Monitor UI's to-run-queue test on the task's
   arrangement row: arranged DUE with no normal exit since the
   arrangement (the data pre-check's verdict, or the freq-calendar
   rule), and not live-running anywhere.
2. (the PROACTIVE mode alone) ITS START HAS COME — between passes a
   DAILY task due by the calendar alone waits for its own
   service_config ``start_time`` after its last success
   (:func:`_common.service_heartbeat.daily_due_at`, the proactive queue
   driver's rule), so nothing runs before its stage is due. A row whose
   verdict carries MISSING-DATA evidence (db_missing / csv_missing /
   csv_present / check_failed) does NOT wait — user-directed 2026-12-13
   "if there is missing data/date, should not care about next due, but
   by orchestration priority to run soon": it starts with the next
   tick, in the queue's priority order (repairs first), held only by
   the rerun window (1h) after a clean run and by THE FAILURE BACKOFF
   (1h after a non-normal exit — a fault is not sent out again on
   every 10-minute tick), and a task with no cadence window
   (occasionally / on_demand — due every pass by definition) is the
   chain pass's own charge, never the queue driver's. The arranger
   clears a persisting gap's due status between attempts
   (server_cluster/monitor/arrangement.py — the gap memory). A nightly
   drain pass starts every due task at once, as the tier runner always
   did (its start_time is the between-passes rule, never a hold a
   stage could start without).
3. ALL DATA LOADED — every task its ``dependent_prev_task`` names is
   SETTLED (:meth:`TaskDriver._status`): not live, and either not
   outstanding (its data is there) or finished in this pass. A
   dependency that FAILED (non-zero after the repair rounds) or was
   blocked never counts as loaded — its dependents are BLOCKED, with a
   caution (never analysis over failed builds, never builds over failed
   downloads).
4. CAPACITY — the daily downloads run in parallel like the tier runner
   always ran them (no two on one source host, inside the runner's
   width cap). Every other task runs in one of two pools by its
   service_config ``resource_class``: the machine's SERIAL slot (gpu,
   the default — one at a time, as every non-download tier always was;
   ``MAINTAINER_TASK_NON_DOWNLOAD_PARALLEL`` overrides) or the small IO
   pool beside it (``io`` — the cloud-LLM news QA builds, API-bound for
   hours: the data stages never queue behind them; both caps
   env-overridable).

OVER ALL FOUR RIDES AN ACTIVE HALT (POST /halt on the maintainer,
:mod:`server_cluster.maintainer.halt` — user-directed 2026-12-15 "add
a request api, halt, by which maintainer can pause currently running
services and put them in queue, it can takes scope what kinds of
services to pause, such as only move non downloads services to
queue"): the scope's tasks read ``held`` — never started while the
halt lives (the scope's freed capacity goes to the work outside it),
a run the halt's stop leg stopped settles ``held`` (never a repair
round, never a failure — the exit is the halt's), dependents wait
behind the held mark, and the plan face shows state ``held`` with the
scope and the resume time. The tasks keep their due rows — the
engine's pickup (the queue driver's tick, the chain passes) runs them
again after the halt lifts.

Each task runs as its own TASK-level run on the monitor's runner
(``only_services`` — server_cluster/monitor/orchestration.py), so one
outstanding task never re-runs its whole tier and a three-hour step
never vetoes its tier-mates.

PRIORITY IS THE START ORDER, NOT ONLY A GIVE-WAY RANK: the daily
downloads are the first band (:meth:`TaskGraph.band`) — they start
before any build whatever else is ready, and a running build can never
keep one waiting (the proactive queue driver used to stand down while
ANY chain pass ran; one 8-hour LLM build froze every download).
Within a band the order is the arrangement row's STORED priority
(:meth:`TaskDriver._effective_priority`) — the service_config rank plus
the arranger's repair bonus while the row is due on missing data, so
repairs go first. Every engine start rides ONE drive group
(:data:`_DRIVE_GROUP`): the chain pass's runs and the queue driver's
never stop each other under the runner's give-way.

TWO MODES, ONE LOOP:
 - ``drain`` (the nightly chain pass, the 07:15 backfill, a finish /
   re-drive): drive every outstanding task of the pass's tiers — and of
   the closure of their dependencies (:mod:`.task_graph`) — to its end.
   A non-zero exit is retried up to :data:`REPAIR_ROUNDS` times; a
   CLEAN exit settles the task even when a gap it cannot close remains
   (the SSE snapshot endpoint serves today's snapshot only — the old
   stage gate's "a normal exit since the arrangement"), and the
   persistent gaps are cautioned at the end. A gap the arranger has
   SCHEDULED (it persisted through a clean run — cleared for the
   queue) is still outstanding here: the nightly chain and the 07:15
   backfill are the systematic retry points. The stage gates' DATA
   phase is kept: before the first task of a gated stage (builds /
   analysis / strategy) starts, the upstream stage's missing dates and
   codes are read and the owning tiers are re-run in-queue once.
 - ``proactive`` (the 10-minute queue driver): start the ready tasks
   of the DAILY CHAIN — downloads, builds, analysis, strategy, whatever
   their arrangement rows make outstanding — and poll what it started.
   With nothing of its own live the drive returns at once: what runs
   under another surface, or waits for capacity that surface holds, is
   the next tick's. Tasks individually, never a tier file.

Fail-soft: a task-run 409 (another surface just started it) leaves the
task to that surface; a board read or an unreachable monitor ABORTS the
drive (``DriveResult.abort`` — the chain records its tiers truthfully
and its re-drive machinery owns the retry), as the old tier poll did.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from collections.abc import Callable
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from _common.caution_log import record_service_error
from _common.db_commons import get_db_connection_async
from _common.labels import (ORCHESTRATION_PLAN_BASIS_CODE,
                            ORCHESTRATION_PLAN_STATE_CODE)
from _common.service_heartbeat import (DAILY_RERUN_WINDOW,
                                       EXIT_ALREADY_RUNNING, daily_due_at)
from _common.sql_views import render_sql_view
from server_cluster.maintainer.pipeline import (
    LOST_RUN, _DEFAULT_STAGE_GATE_WAIT_S, _START_ADOPT_GRACE_S,
    _START_ADOPT_POLL_S, _STAGE_GATE_WAIT_ENV, _TIER_POLL_S,
    LostRunVerdict, MonitorOrchestrationError, NightlyPipelineJob,
    RunConflictError, RunLostError, RunPoller, STAGE_GATES, StageGate,
    TierOutcome, TierRunStatus, TierWaitCapError)
from server_cluster.maintainer.halt import HALTS
from server_cluster.maintainer.stage_completeness import StageGapOutcome
from server_cluster.maintainer.task_graph import (
    BAND_DAILY_DOWNLOAD, TaskGraph, TaskSpec, TierFileError)

logger = logging.getLogger(__name__)

CHINA_TZ = ZoneInfo("Asia/Shanghai")

_CAUTION_SERVICE = "server_cluster.maintainer"

MODE_DRAIN = "drain"
MODE_PROACTIVE = "proactive"

FACE_CHAIN = "chain"
FACE_QUEUE = "queue"
"""Whose rule a task-plan read (:meth:`TaskDriver.planner`) answers to.
``chain`` (the default) is the nightly DRAIN rule — what the next chain
pass would run first, where a dependency whose persisting gap the chain
passes retry reads not-loaded. ``queue`` is the proactive QUEUE rule —
the to-run queue's own test, where a gap-scheduled dependency's data
counts as loaded (the arranger cleared the row for the queue), so a
queue row never claims to wait on a dependency the queue itself will
not run."""

REPAIR_ROUNDS = 2
"""Re-runs of a task whose run exited NON-ZERO before it counts as
failed (the old stage gate's two re-run rounds). A clean exit is never
repeated inside one pass — that repeat was the 2026-12-11 re-drive
loop."""

_CLEAN_EXITS = (0, EXIT_ALREADY_RUNNING)

# The verdict bases that are MISSING-DATA evidence — a task due on one
# of them starts at any hour (a gap is repaired whenever it is found);
# one due by the calendar alone waits for its scheduled start.
_MISSING_DATA_BASES = frozenset((
    ORCHESTRATION_PLAN_BASIS_CODE["db_missing"],
    ORCHESTRATION_PLAN_BASIS_CODE["csv_missing"],
    ORCHESTRATION_PLAN_BASIS_CODE["csv_present"],
    ORCHESTRATION_PLAN_BASIS_CODE["check_failed"],
))
_DUE_CODE = ORCHESTRATION_PLAN_STATE_CODE["due"]

# The freqs whose verdict a cadence boundary decides (a mirror of the
# arranger's — server_cluster/monitor/arrangement.py). A task of any
# OTHER freq (occasionally / on_demand) is due EVERY pass by definition:
# nothing to wait for, no window to lapse — the chain pass's own charge.
_BOUNDARY_FREQS = frozenset({
    "daily", "weekly", "monthly", "quarterly", "semiannually", "annually",
    "once"})

# Mirror of the monitor runner's per-run concurrent-children cap
# (ORCHESTRATION_MAX_WAVE_WIDTH in server_cluster/monitor/orchestration.py
# — a task-level run holds one service, so the machine-wide bound on
# parallel downloads is the driver's to keep).
_WIDTH_CAP_ENV = "ORCHESTRATION_MAX_WAVE_WIDTH"
_DEFAULT_WIDTH_CAP = 8

# THE TWO NON-DOWNLOAD POOLS. A task that holds the machine's SERIAL
# slot (service_config resource_class gpu — the default: RAM / VRAM /
# DB-write bound) runs one at a time, as every non-download tier always
# was all-serial. A NON-download task of resource_class ``io`` (the
# cloud-LLM news QA builds: API-bound for 1-8 HOURS per run —
# builds.text.industry_news / macro_news in the 2026-12-07..13 audit
# trail — holding ~no GPU and ~no RAM) has its own small pool BESIDE
# that slot, so the data stages never queue behind a rate-limited API
# call: with one serial slot the graph's order alone left every
# analysis and strategy task waiting 6-8h for the text line every
# night. The io pool's own cap keeps those builds serial among
# themselves (they share one API rate limit). Both env-overridable.
_NON_DOWNLOAD_PARALLEL_ENV = "MAINTAINER_TASK_NON_DOWNLOAD_PARALLEL"
_DEFAULT_NON_DOWNLOAD_PARALLEL = 1
_IO_PARALLEL_ENV = "MAINTAINER_TASK_IO_PARALLEL"
_DEFAULT_IO_PARALLEL = 1

# The arrangement (the data pre-checks) is refreshed when a task exits
# — a dependent's verdict must see the data its dependency just loaded
# (csv_present / db_missing flip) — at most this often while runs are
# live, and once more, always, before the drive concludes.
_REARRANGE_MIN_GAP_S = 60.0

# A heartbeat beat younger than this is live (the board's window).
_BEAT_WINDOW_S = 240.0
_BOARD_ATTEMPTS = 3
_BOARD_RETRY_S = 5.0

# An arrangement pass the monitor turns away (409 — another pass, a
# manual "Arrange now" included, held the arranger past its
# ARRANGE_WAIT_S): retried this often, this many times, before the
# drive gives up. Two drivers (the chain pass and the queue driver) and
# the Monitor UI's button now arrange against one arranger — a rare
# collision must never abort a night's chain.
_ARRANGE_ATTEMPTS = 3
_ARRANGE_RETRY_S = 20.0

# The drive group every task-engine run rides under — the chain pass's
# drain and the queue driver's start alike. Runs of one drive group
# never STOP each other under the runner's give-way (a strictly-higher
# step arriving mid-run): the engine's own order and pools decide what
# runs beside what, so a queue-driver download starting beside a chain
# build is the design, not a pre-emption. The same-source rule still
# applies across and within groups.
_DRIVE_GROUP = "task-engine"

# The task board read: one pass over the universe's services.
_BOARD_VIEW = "server_cluster/maintainer/task_driver/board"

_SETTLED = frozenset({"ok", "skipped"})
# "held" IS decided: an active halt has taken the task out of the
# drive's open set (its tier classifies not_run/failed over it).
_DECIDED = _SETTLED | {"failed", "blocked", "held"}


def _width_cap() -> int:
    raw = os.environ.get(_WIDTH_CAP_ENV)
    if raw is None:
        return _DEFAULT_WIDTH_CAP
    try:
        cap = int(raw)
    except ValueError:
        return _DEFAULT_WIDTH_CAP
    return cap if cap >= 1 else _DEFAULT_WIDTH_CAP


def _cap_from_env(env: str, default: int) -> int:
    raw = os.environ.get(env)
    if raw is None:
        return default
    try:
        cap = int(raw)
    except ValueError:
        cap = 0
    if cap < 1:
        logger.warning("%s=%r unreadable — using %d", env, raw, default)
        return default
    return cap


def _non_download_parallel() -> int:
    return _cap_from_env(_NON_DOWNLOAD_PARALLEL_ENV,
                         _DEFAULT_NON_DOWNLOAD_PARALLEL)


def _io_parallel() -> int:
    return _cap_from_env(_IO_PARALLEL_ENV, _DEFAULT_IO_PARALLEL)


def _external_wait_s() -> float:
    """How long the drive waits out tasks another surface holds LIVE
    (a manual run's child, a tier an earlier pass never reached) — the
    stage gate's own wait, same env."""
    raw = os.environ.get(_STAGE_GATE_WAIT_ENV)
    if raw is None:
        return _DEFAULT_STAGE_GATE_WAIT_S
    try:
        return max(0.0, float(raw))
    except ValueError:
        return _DEFAULT_STAGE_GATE_WAIT_S


class BoardRow(BaseModel):
    """One task's arrangement row joined to its live heartbeat and its
    audit-trail last success (the Monitor UI's Orchestration board's
    own joined read, for one service)."""

    service: str
    state: int | None = Field(default=None, description="The "
                               "orchestration_plan_state code; None when "
                               "the service holds no arrangement row (a "
                               "resident, or never arranged).")
    basis: int = 0
    arranged_at: datetime | None = None
    due_at: datetime | None = Field(
        default=None, description="The row's next SCHEDULED start (the "
        "calendar boundary the verdict keys on; None = no boundary).")
    last_success: datetime | None = None
    last_failure: datetime | None = Field(
        default=None, description="The audit trail's newest NON-normal "
                                  "exit — the failure backoff's clock.")
    live: bool = False
    priority: int = Field(
        default=0, description="The arrangement row's stored QUEUE "
                               "priority: the service_config rank, plus "
                               "the arranger's repair bonus while the "
                               "row is due on missing data (0 = no row).")
    gap_scheduled: bool = Field(
        default=False, description="The arranger's gap memory: the row's "
                                   "gap persisted through a clean run and "
                                   "its due status is cleared for the "
                                   "queue (the chain passes retry it).")

    @property
    def due(self) -> bool:
        """Arranged DUE with no normal exit since the arrangement — the
        to-run-queue test of the board and of the old stage gate."""
        return self.state == _DUE_CODE and not (
            self.arranged_at is not None
            and self.last_success is not None
            and self.last_success > self.arranged_at)

    @property
    def missing_data(self) -> bool:
        return self.basis in _MISSING_DATA_BASES

    @property
    def recently_failed(self) -> bool:
        """Its newest outcome is a NON-normal exit (failed after its
        last success, or never succeeded)."""
        return self.last_failure is not None and (
            self.last_success is None or self.last_failure > self.last_success)


class TaskAttempt(BaseModel):
    """A task's runs inside one drive."""

    attempts: int = 0
    last_exit: int | None = None
    tag: str | None = None
    started_at: datetime | None = None


class TaskPlanRow(BaseModel):
    """One task's live evaluation — the read-only face the Monitor UI's
    to-run queue annotates each row with (GET /task-plan on the
    maintainer)."""

    service: str
    tier: str
    steps: list[str]
    band: int = Field(description="0 daily download | 1 other daily / "
                                 "pass tier | 2 never started")
    priority: int
    dependent_prev_task: list[str] = Field(default_factory=list,
                                           description="The service_config "
                                                       "entries as written.")
    missing_data: bool = Field(
        default=False, description="A REPAIR row: the arranger stored it "
                                   "at repair priority (due on missing "
                                   "data) — the queue runs it first.")
    state: str = Field(description="running | ready | waiting | not_due | "
                                   "resident | not_daily | held")
    waiting_on: list[str] = Field(default_factory=list, description="The "
                                  "dependencies whose data is not loaded "
                                  "yet.")
    depends_on: list[str] = Field(default_factory=list, description="Every "
                                  "dependency the graph resolved for this "
                                  "task — the service_config "
                                  "dependent_prev_task entries plus the "
                                  "tier after ordering, resolved into "
                                  "service names (the Monitor UI's "
                                  "dependency-chain face).")
    due_at: datetime | None = Field(
        default=None, description="The arrangement row's next scheduled "
        "start (None = no boundary).")
    reason: str = ""


class _StageData(BaseModel):
    """The stage gates' data phase for one gated stage of a drive."""

    phase: str = "unread"   # unread | rerun | done
    gaps: list[StageGapOutcome] = Field(default_factory=list)
    rerun_tiers: list[str] = Field(default_factory=list)


class DriveAbort(BaseModel):
    """Why a drive stopped early (an orchestration failure)."""

    tier: str = ""
    detail: str = ""
    wait_capped: bool = False


class DriveResult(BaseModel):
    """What one drive did."""

    started: list[str] = Field(default_factory=list,
                               description="Tasks this drive started, in "
                                           "start order.")
    ran: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list, description="Tasks that "
                            "ran clean and left a gap they could not "
                            "close (still due after the run).")
    failed: list[str] = Field(default_factory=list)
    blocked: list[str] = Field(default_factory=list)
    blocked_on: dict[str, list[str]] = Field(default_factory=dict)
    halted: list[str] = Field(default_factory=list, description="Tasks "
                              "stopped or withheld by an active halt "
                              "(POST /halt) — back in the to-run queue "
                              "for the pickup after the halt lifts.")
    data_gap_notes: list[str] = Field(default_factory=list)
    left_running: list[str] = Field(default_factory=list)
    undecided: list[str] = Field(default_factory=list, description="Set "
                               "only on an abort: the tasks that had "
                               "not settled when the drive stopped.")
    abort: DriveAbort | None = None
    duration_s: float = 0.0

    def blocked_detail(self, blocked: list[str]) -> str:
        return "; ".join(
            f"{s} waits on {', '.join(self.blocked_on.get(s, ())) or '?'}"
            for s in blocked)

    def tier_outcome(self, graph: TaskGraph, tier: str) -> TierOutcome:
        """One pass tier's outcome from its tasks' terminal states —
        the chain record's shape (ok | failed | not_run). A HELD task
        (an active halt) classifies like a blocked one — the tier
        cannot read ok over work the halt stopped — with its own
        detail."""
        services = graph.services_of_tier(tier)
        failed = [s for s in services if s in self.failed]
        blocked = [s for s in services if s in self.blocked]
        held = [s for s in services if s in self.halted]
        ran = [s for s in services if s in self.ran]
        if failed or blocked or held:
            if (blocked or held) and not failed and not ran:
                if held and not blocked:
                    # Nothing of the tier ran and the halt holds it:
                    # the work is queued, not gated — say which.
                    return TierOutcome(
                        file=tier, state="not_run",
                        failed_steps=len(held),
                        detail="halted by operator (POST /halt): "
                               + ", ".join(held))
                # Nothing of the tier ran: it (and everything behind
                # it) stayed unrun behind an unfinished dependency —
                # the old stage gate's refusal, task-exact.
                return TierOutcome(
                    file=tier, state="not_run",
                    failed_steps=len(blocked),
                    detail="stage gate: "
                           + self.blocked_detail(blocked))
            detail = (f"{len(services)} task(s): {len(ran)} ok; failed "
                      f"/ blocked: {', '.join(failed + blocked)}"
                      if failed or blocked else
                      f"{len(services)} task(s): {len(ran)} ok")
            if held:
                detail += (f"; halted: {', '.join(held)}")
            return TierOutcome(
                file=tier, state="failed",
                failed_steps=len(failed) + len(blocked) + len(held),
                detail=detail)
        if self.abort is not None:
            unsettled = [s for s in services if s in self.undecided]
            if unsettled:
                where = (f"chain aborted at {self.abort.tier}: "
                         if self.abort.tier else "chain aborted: ")
                if not ran:
                    return TierOutcome(
                        file=tier, state="not_run",
                        detail=f"{where}{len(unsettled)} task(s) never "
                               f"settled — {self.abort.detail}")
                return TierOutcome(
                    file=tier, state="failed",
                    failed_steps=len(unsettled),
                    detail=f"{where}{len(unsettled)} task(s) not settled "
                           f"({len(ran)} ran) — {self.abort.detail}")
        gaps = sum(1 for s in ran if s in self.gaps)
        return TierOutcome(
            file=tier, state="ok",
            detail=f"{len(services)} task(s): {len(ran)} run, "
                   f"{len(services) - len(ran)} not due"
                   + (f", {gaps} with a persisting gap" if gaps else ""))


class TaskDriveAbort(Exception):
    """The drive stopped on an orchestration failure mid-loop (raised
    by the poll, folded into ``DriveResult.abort`` by :meth:`drive`)."""

    def __init__(self, message: str, tier: str, cause: Exception) -> None:
        super().__init__(message)
        self.tier = tier
        self.cause = cause


class TaskDriver:
    """One drive over a :class:`TaskGraph` — the nightly chain's drain
    pass and the proactive queue driver's start both go through here
    (``mode``). Construct through :meth:`TaskDriver.drain` /
    :meth:`TaskDriver.proactive` / :meth:`TaskDriver.planner`."""

    def __init__(self, job: NightlyPipelineJob, graph: TaskGraph, *,
                 mode: str, label: str, honor_deps: bool = True,
                 admit: Callable[[TaskSpec, BoardRow], bool] | None = None,
                 arrange_first: bool = True
                 ) -> None:
        if mode not in (MODE_DRAIN, MODE_PROACTIVE):
            raise ValueError(f"unknown task driver mode {mode!r}")
        self._job = job
        self._client = job.orchestration_client()
        self._graph = graph
        self._mode = mode
        self._label = label
        self._honor_deps = honor_deps
        # Whether the drive OPENS with an arrangement pass (False: read
        # the stored rows — the proactive driver outside its window,
        # where the probes are not worth it every 10 minutes).
        self._arrange_first = arrange_first
        # The last arrangement's summary (the arranger's answer).
        self.arranged: dict = {}
        # An extra per-task admission (the proactive driver's
        # non-trading-day rule: missing-data rows only).
        self._admit: Callable[[TaskSpec, BoardRow], bool] = (
            admit or (lambda task, row: True))
        self._group = _DRIVE_GROUP
        self._width_cap = _width_cap()
        self._non_download_parallel = _non_download_parallel()
        self._io_parallel = _io_parallel()
        self._attempts: dict[str, TaskAttempt] = {}
        self._pollers: dict[str, RunPoller] = {}
        # Tasks whose start the runner refused this tick (409 — another
        # run holds the step): they read "running" for this tick and are
        # retried the next, never blocked as unsettled.
        self._held: set[str] = set()
        # The read-only plan face (:meth:`planner`): residents always
        # live, so as a DEPENDENCY they count as loaded there — the
        # drive's drain rule (spawn the resident's tier step) is about
        # driving, not about whether data can flow.
        self._plan_only = False
        # Whose rule the plan reads (FACE_CHAIN | FACE_QUEUE; only the
        # planner sets it — a drive has no face).
        self._face = FACE_CHAIN
        self._terminal: dict[str, str] = {}   # ok | failed | blocked | skipped
        self._stage_data: dict[str, _StageData] = {}
        self._arrange_dirty = False
        self._last_arrange = 0.0
        self._board: dict[str, BoardRow] = {}
        self._result = DriveResult()

    # ------------------------------------------------------------------
    # constructors
    # ------------------------------------------------------------------

    @classmethod
    def drain(cls, job: NightlyPipelineJob, graph: TaskGraph, *,
              label: str, honor_deps: bool = True) -> "TaskDriver":
        return cls(job, graph, mode=MODE_DRAIN, label=label,
                   honor_deps=honor_deps)

    @classmethod
    def proactive(cls, job: NightlyPipelineJob, graph: TaskGraph, *,
                  label: str,
                  admit: Callable[[TaskSpec, BoardRow], bool] | None = None,
                  arrange_first: bool = True
                  ) -> "TaskDriver":
        return cls(job, graph, mode=MODE_PROACTIVE, label=label,
                   admit=admit, arrange_first=arrange_first)

    @classmethod
    def planner(cls, job: NightlyPipelineJob, graph: TaskGraph, *,
                face: str = FACE_CHAIN) -> "TaskDriver":
        """A driver that never drove — its :meth:`plan` is the live
        read-only evaluation of the graph (the task-plan API face).
        ``face`` picks whose rule the evaluation answers to
        (:data:`FACE_CHAIN` / :data:`FACE_QUEUE`) — the same graph read
        through the nightly chain's readiness or through the to-run
        queue's own, which differ exactly on a gap-scheduled
        dependency: the chain retries it first (so its dependent reads
        "waiting" there), the queue treats its data as loaded (so the
        dependent reads ready there)."""
        if face not in (FACE_CHAIN, FACE_QUEUE):
            raise ValueError(f"unknown task-plan face {face!r}")
        driver = cls(job, graph,
                     mode=MODE_PROACTIVE if face == FACE_QUEUE
                     else MODE_DRAIN,
                     label=f"task plan ({face})")
        driver._plan_only = True
        driver._face = face
        return driver

    # ------------------------------------------------------------------
    # the board
    # ------------------------------------------------------------------

    @staticmethod
    async def _fetch(sql: str, params: list) -> list:
        conn = await get_db_connection_async()
        try:
            return await conn.fetch(sql, *params)
        finally:
            await conn.close()

    def _read_board(self) -> dict[str, BoardRow]:
        """Every universe task's row in ONE query. A read that keeps
        failing aborts the drive (never fails OPEN: an unread board
        read as "everything settled" would skip a night's work)."""
        view = render_sql_view(
            _BOARD_VIEW, services=sorted(self._graph.tasks),
            beat_window_s=_BEAT_WINDOW_S)
        for attempt in range(1, _BOARD_ATTEMPTS + 1):
            try:
                rows = asyncio.run(self._fetch(view.sql, list(view.params)))
                self._board = {
                    str(r["service"]): BoardRow(
                        service=str(r["service"]), state=r["state"],
                        basis=int(r["basis"] or 0),
                        arranged_at=r["arranged_at"],
                        due_at=r["due_at"],
                        last_success=r["last_success"],
                        last_failure=r["last_failure"],
                        live=bool(r["live"]),
                        priority=int(r["priority"] or 0),
                        gap_scheduled=bool(r["gap_scheduled"]))
                    for r in rows}
                return self._board
            except Exception as exc:  # noqa: BLE001 — retried, then abort
                if attempt < _BOARD_ATTEMPTS:
                    logger.warning("%s: task board read failed (%r) — "
                                   "retrying", self._label, exc)
                    time.sleep(_BOARD_RETRY_S)
                    continue
                raise MonitorOrchestrationError(
                    f"task board read failed after {attempt} attempt(s): "
                    f"{exc!r}") from exc
        raise AssertionError("unreachable")

    def _arrange(self) -> None:
        """Refresh the universe's arrangement (each task's data
        pre-check / calendar verdict — and, since 2026-12-13, the gap
        memory and the repair priority) — the monitor area's arranger,
        as the chain's per-tier arrange always did. A pass the monitor
        turns away (409) is retried: the arranger serializes passes
        with a wait of its own and a collision is only ever a matter of
        seconds."""
        for attempt in range(1, _ARRANGE_ATTEMPTS + 1):
            try:
                answer = self._client.arrange(self._graph.tiers)
            except RunConflictError as exc:
                if attempt == _ARRANGE_ATTEMPTS:
                    raise
                logger.warning("%s: the arrangement pass was turned away "
                               "(%s) — retrying in %.0fs", self._label,
                               exc, _ARRANGE_RETRY_S)
                time.sleep(_ARRANGE_RETRY_S)
                continue
            self.arranged = answer if isinstance(answer, dict) else {}
            self._arrange_dirty = False
            self._last_arrange = time.monotonic()
            return
        raise AssertionError("unreachable")

    # ------------------------------------------------------------------
    # the readiness rule
    # ------------------------------------------------------------------

    def _status(self, service: str, board: dict[str, BoardRow],
                now: datetime) -> str:
        """One task's state in this drive: running | ok | failed |
        blocked | held | skipped | outstanding | settled
        (:meth:`_outstanding` / :meth:`_settled` are the two tests the
        rule is written in; ``held`` is an active halt's
        :meth:`HaltRegistry.holds` mark — POST /halt on the
        maintainer)."""
        state = self._terminal.get(service)
        if state is not None:
            return state
        if service in self._pollers:
            return "running"
        if service in self._held:
            return "running"   # a 409 this tick: another run holds it
        task = self._graph.task(service)
        if task is None:
            return "skipped"
        if not task.is_resident and HALTS.holds(service, now) is not None:
            # An ACTIVE HALT holds the task out of the drive: never
            # started (the scope's freed capacity stays outside the
            # scope), never settled — its dependents read not-loaded
            # and wait with it. Back in the queue when the halt lifts.
            return "held"
        row = board.get(service)
        if not task.is_resident and row is not None and row.live:
            return "running"   # another surface's child
        attempt = self._attempts.get(service)
        if attempt is not None and attempt.attempts > 0:
            # Ran in this pass. A run LOST under the poll (exit unknown)
            # reads clean when a normal exit landed after it started.
            if attempt.last_exit in _CLEAN_EXITS or (
                    attempt.last_exit is None
                    and attempt.started_at is not None
                    and row is not None and row.last_success is not None
                    and row.last_success >= attempt.started_at):
                # a gap it could not close is tolerated
                return self._settle_ok(service)
            if attempt.attempts > REPAIR_ROUNDS:
                return self._settle_failed(service)
            if self._mode == MODE_PROACTIVE:
                # The queue driver never repairs in place: a failed
                # task-run is reported, and the retry is a later tick
                # (behind the failure backoff below).
                return self._settle_failed(service)
            return "outstanding"   # a non-zero / unknown exit: a repair round
        if task.is_resident:
            if self._plan_only:
                return "settled"   # always live — its data flows
            # Spawned every drain pass, never arranged (no row).
            return "outstanding" if self._mode == MODE_DRAIN else "skipped"
        if not self._graph.startable(service):
            return "skipped"
        if row is None or not row.due:
            if (self._mode == MODE_DRAIN and row is not None
                    and row.gap_scheduled):
                # THE CHAIN PASSES RETRY A PERSISTING GAP: the nightly
                # chain and the 07:15 backfill are the systematic retry
                # points (a late-publishing source's session lands
                # there). The arranger's scheduling cleared the row for
                # the QUEUE — no 10-minute re-probing, nothing parked in
                # the to-run queue — never for a drain pass.
                return "outstanding"
            return "settled"
        if self._mode == MODE_PROACTIVE:
            # THE QUEUE DRIVER'S BETWEEN-PASSES RULE, for every daily
            # task (user-directed 2026-12-13 "the maintainer can
            # re-prioritize tasks and clear due status, etc, and
            # re-arrange to pick up tasks from to run queue" — until
            # then the download tier alone rode it):
            if task.freq not in _BOUNDARY_FREQS:
                # Due by definition (no cadence window), not by data or
                # a lapsed window: the CHAIN PASS's own charge —
                # monitoring_occasionally rides the daily chain. Sent
                # out here it would run on every 10-minute tick.
                return "settled"
            if row.recently_failed and now - row.last_failure \
                    < DAILY_RERUN_WINDOW:
                # THE FAILURE BACKOFF: a task that exited non-normal
                # inside the last hour is not sent out again on every
                # 10-minute tick — a real fault would otherwise be
                # hammered all day (the nightly drain pass and the
                # 07:15 backfill still retry it at once).
                return "settled"
            if row.missing_data:
                # A gap is repaired at any hour — the service's own
                # start_time boundary does not apply (user-directed
                # 2026-12-13 "if there is missing data/date, should not
                # care about next due, but by orchestration priority to
                # run soon"): the row starts with the next tick, in the
                # queue's priority order (repairs first). Only the rerun
                # window (1h) after a clean run holds it — the arranger
                # then schedules the persisting gap to its next start.
                if (row.last_success is not None and now - row.last_success
                        < DAILY_RERUN_WINDOW):
                    return "settled"
            elif task.freq == "daily" and row.last_success is not None \
                    and daily_due_at(row.last_success, service) > now:
                return "settled"   # due by the calendar alone: waits for its start
        if not self._admit(task, row):
            return "settled"
        return "outstanding"

    def _outstanding(self, service: str, board: dict[str, BoardRow],
                     now: datetime) -> bool:
        return self._status(service, board, now) == "outstanding"

    def _settled(self, service: str, board: dict[str, BoardRow],
                 now: datetime) -> bool:
        """Whether the dependency's data counts as LOADED: finished in
        this drive (ok / skipped) or simply not due (``settled`` —
        :meth:`_settle_lazy` persists that as ``skipped`` on the loop's
        next pass; the plan face has no loop, so the raw state must
        count here too — until 2026-12-13 it did not, and the plan read
        every not-due dependency as "not loaded")."""
        return self._status(service, board, now) in _SETTLED | {"settled"}

    def _waiting_on(self, service: str, board: dict[str, BoardRow],
                    now: datetime) -> list[str]:
        """The dependencies whose data is not loaded yet — empty when
        the drive ignores the graph (``gates: false``)."""
        if not self._honor_deps:
            return []
        return sorted(dep for dep in self._graph.deps[service]
                      if not self._settled(dep, board, now))

    def _undecided(self) -> list[str]:
        """Tasks neither terminal nor live under this driver, in start
        order."""
        return [s for s in self._graph.sorted_services()
                if s not in self._terminal and s not in self._pollers]

    def _task(self, service: str) -> TaskSpec:
        task = self._graph.task(service)
        if task is None:  # pragma: no cover — the universe holds its names
            raise KeyError(service)
        return task

    def _pool_of(self, service: str) -> str:
        """downloads | io | machine — the pool a task's capacity is
        counted in. A DOWNLOAD is a downloads-pool task BY NAME PREFIX,
        whatever its freq (user-directed 2026-12-13 "downloads type of
        tasks of non-conflicting should run in parallel": until then a
        weekly / monthly / once ``downloads.*`` task classified into the
        machine pool here — a live weekly PE sweep held the machine's
        serial slot for its whole run and silently serialized every
        other non-daily download behind it)."""
        task = self._task(service)
        if task.is_download:
            return "downloads"
        return "io" if not task.holds_machine_slot else "machine"

    def _capacity(self, service: str,
                  board: dict[str, BoardRow]) -> tuple[bool, str]:
        """(may start, why not): the downloads' host rule and width
        cap — ANY download, by name prefix (see :meth:`_pool_of`) — and
        the non-download pools: a task another surface holds LIVE
        counts against its pool too (never two machine-slot steps
        because one of them is a manual run)."""
        task = self._task(service)
        live = list(self._pollers)
        if task.is_download:
            downloads = [s for s in live if self._task(s).is_download]
            if len(downloads) >= self._width_cap:
                return False, (f"{len(downloads)} download(s) live (cap "
                               f"{self._width_cap})")
            busy: set[str] = set()
            for other in downloads:
                busy |= self._task(other).src_hosts
            for other, spec in self._graph.tasks.items():
                row = board.get(other)
                if (other not in self._pollers and spec.is_download
                        and not spec.is_resident and row is not None
                        and row.live):
                    busy |= spec.src_hosts   # another surface's download
            clash = sorted(task.src_hosts & busy)
            if clash:
                return False, f"source {clash[0]} busy"
            return True, ""
        pool = self._pool_of(service)
        held = [s for s in live if self._pool_of(s) == pool]
        held += [s for s, spec in self._graph.tasks.items()
                 if s not in self._pollers and not spec.is_resident
                 and board.get(s) is not None and board[s].live
                 and self._pool_of(s) == pool]
        cap = (self._io_parallel if pool == "io"
               else self._non_download_parallel)
        if len(held) >= cap:
            return False, (f"{len(held)} task(s) live in the {pool} "
                           f"pool (cap {cap}): {' '.join(held[:3])}")
        return True, ""

    # ------------------------------------------------------------------
    # the stage gates' data phase
    # ------------------------------------------------------------------

    def _stage_data_clear(self, service: str, board: dict[str, BoardRow],
                          now: datetime) -> bool:
        """Whether the gated stage's data phase is over — asked of the
        first task of that stage about to start. It reads the upstream
        stage's missing dates / codes once, re-runs the owning tiers IN
        QUEUE (their tasks go back to undecided), re-reads when they
        settle, and lets the stage PROCEED whatever persists (a caution
        names the gaps — a data gap never blocks a tier)."""
        task = self._task(service)
        spec = STAGE_GATES.get(task.stage)
        if spec is None:
            return True
        stage = self._stage_data.setdefault(task.stage, _StageData())
        if stage.phase == "done":
            return True
        gate = StageGate(self._job, task.tier, spec)
        if stage.phase == "unread":
            outcomes = gate.read_data_stage_fail_open()
            stage.gaps = gate.gap_items(outcomes) if outcomes else []
            stage.rerun_tiers = gate.tiers_holding_data(stage.gaps)
            if not stage.gaps or not stage.rerun_tiers:
                stage.phase = "done"
                if stage.gaps:
                    gate.note_data_gaps(stage.gaps)
                else:
                    logger.info("%s: stage data before %s* complete — the "
                                "stage may start", self._label, task.stage)
                return True
            logger.warning(
                "%s: stage data gaps before %s* (%s): re-running %s "
                "in-queue", self._label, task.stage,
                ", ".join(f"{o.item} ({o.missing_dates} date(s), "
                          f"{o.missing_codes} code(s))" for o in stage.gaps),
                ", ".join(stage.rerun_tiers))
            for tier in stage.rerun_tiers:
                self._reopen(tier)
            stage.phase = "rerun"
            return False
        if any(not self._tier_decided(tier, board, now)
               for tier in stage.rerun_tiers):
            return False   # the in-queue repair is still running
        stage.phase = "done"
        try:
            stage.gaps = gate.gap_items(gate.read_data_stage())
        except Exception as exc:  # noqa: BLE001 — the first reading stands
            logger.warning("%s: stage data re-read failed (%r) — the first "
                           "reading's gaps stand", self._label, exc)
        if stage.gaps:
            gate.note_data_gaps(stage.gaps)
        else:
            logger.info("%s: stage data before %s* complete after the "
                        "in-queue repair round", self._label, task.stage)
        return True

    def _tier_decided(self, tier: str, board: dict[str, BoardRow],
                      now: datetime) -> bool:
        """Whether every task of the tier has left the drive's open
        set (settled, failed or blocked — nothing live or outstanding)."""
        return all(self._status(s, board, now) in _DECIDED
                   for s in self._graph.services_of_tier(tier))

    def _reopen(self, tier: str) -> None:
        """Send a tier's tasks back to undecided so the still-due ones
        run again (the data phase's in-queue repair)."""
        if tier not in self._graph.tiers:
            try:
                self._graph = self._graph.extend([tier])
            except TierFileError as exc:
                logger.warning("%s: cannot re-open tier %s — %s",
                               self._label, tier, exc)
                return
        services = set(self._graph.services_of_tier(tier))
        for service in services:
            self._attempts.pop(service, None)
            self._terminal.pop(service, None)
        self._result.failed = [s for s in self._result.failed
                               if s not in services]
        self._result.blocked = [s for s in self._result.blocked
                                if s not in services]
        self._result.halted = [s for s in self._result.halted
                               if s not in services]

    # ------------------------------------------------------------------
    # start / finish
    # ------------------------------------------------------------------

    def _start(self, service: str) -> bool:
        """Start one task as its own task-level run on the monitor's
        runner. False when another surface holds the step (409) — the
        task is left to it."""
        task = self._task(service)
        try:
            accepted = self._client.start(
                task.tier, arrange=False, only_services=[service],
                group=self._group)
        except RunConflictError as exc:
            # Another run holds the step. It may not have spawned its
            # child yet (no heartbeat): read "running" this tick and ask
            # again the next — never start over it, never block it.
            self._held.add(service)
            logger.info("%s: task %s is already in flight under another "
                        "run — left to it (%s)", self._label, service, exc)
            return False
        except MonitorOrchestrationError as exc:
            if exc.status_code is not None:
                raise
            tag = self._adopt_late_start(service, exc)
            if tag is None:
                raise
        else:
            tag = accepted.tag
        attempt = self._attempts.setdefault(service, TaskAttempt())
        attempt.attempts += 1
        attempt.tag = tag
        attempt.started_at = datetime.now(timezone.utc)
        self._pollers[service] = RunPoller(
            self._job, task.tier, self._label, tag,
            recover=lambda exc, s=service: self._recover_lost(s, exc))
        self._result.started.append(service)
        logger.info("%s: task %s (%s#%s, P%d) started (%s)", self._label,
                    service, task.tier, ",".join(task.step_nums),
                    task.priority, tag)
        return True

    def _adopt_late_start(self, service: str, exc: Exception) -> str | None:
        """A start whose outcome is unknown (the POST timed out while
        the monitor was mid-restart): watch its in-flight list for the
        task-run the slow POST starts server-side and adopt that one."""
        task = self._task(service)
        logger.warning("%s: task %s start outcome unknown (%s) — watching "
                       "for a late-starting run for %.0fs", self._label,
                       service, exc, _START_ADOPT_GRACE_S)
        deadline = time.monotonic() + _START_ADOPT_GRACE_S
        while time.monotonic() < deadline:
            time.sleep(_START_ADOPT_POLL_S)
            try:
                runs = self._client.in_flight()
            except MonitorOrchestrationError:
                continue
            for run in runs:
                if (run.file == task.tier and run.scope == "tasks"
                        and run.services == [service]):
                    logger.info("%s: task %s adopting late-started run %s",
                                self._label, service, run.tag)
                    return run.tag
        return None

    def _recover_lost(self, service: str,
                      lost: RunLostError) -> LostRunVerdict:
        """A task-run LOST under the poll (the monitor restarted and
        wiped its run table): the child is the OWNING area's and runs
        on. Wait its heartbeat out — bounded by its tier's wait cap —
        then report the run as gone (exit unknown: the next board read
        decides — still due with no success since is a repair round,
        anything else is settled). Never re-start it over a live child:
        the newcomer would only dedupe onto it (exit 10) and the task
        would read finished while its real child was still writing."""
        task = self._task(service)
        # A resident's heartbeat is its always-live process, never the
        # one-shot child's: that step is a brief snapshot — give it a
        # short grace and let the next reading decide.
        cap_s = (2 * _TIER_POLL_S if task.is_resident
                 else self._job._tier_timeout_s(task.tier))
        waited = 0.0
        while waited < cap_s:
            row = self._read_board().get(service)
            if row is None or not row.live:
                break
            time.sleep(_TIER_POLL_S)
            waited += _TIER_POLL_S
        logger.warning("%s: task %s run lost by a monitor restart (%s) — "
                       "its child is gone, the next reading decides",
                       self._label, service, lost)
        return LostRunVerdict(gone=True)

    def _finish(self, service: str, status: TierRunStatus | None) -> None:
        """Book-keep one task-run's exit."""
        poller = self._pollers.pop(service, None)
        attempt = self._attempts.setdefault(service, TaskAttempt())
        task = self._graph.task(service)
        tier = task.tier if task is not None else ""
        self._arrange_dirty = True
        if status is None or status.state == LOST_RUN:
            attempt.last_exit = None   # exit unknown — the board decides
            if HALTS.holds(service) is not None:
                # The halt's stop leg addressed the run and the monitor
                # restarted over the loss: the hold settles the task.
                self._settle_held(service)
            return
        failed = [s for s in status.steps if s.state == "failed"]
        if HALTS.holds(service) is not None and (
                status.state != "done" or failed):
            # An ACTIVE HALT stopped this run (POST /halt's stop leg —
            # the exit is the halt's): never a repair round, never a
            # failure — the task is back in the to-run queue for the
            # pickup after the halt lifts, its dependents following the
            # held mark. A run that finished CLEAN at the halt's instant
            # keeps its normal ok bookkeeping below — the work is done.
            logger.info("%s: task %s (%s) stopped by the active halt "
                        "after %s — queued", self._label, service, tier,
                        f"{poller.elapsed_s:.0f}s" if poller is not None
                        else "?")
            self._settle_held(service)
            return
        codes = [s.exit_code for s in status.steps if s.exit_code is not None]
        attempt.last_exit = max(codes) if codes else None
        bucket = self._job._failed_by_tier.setdefault(tier, set())
        took = f"{poller.elapsed_s:.0f}s" if poller is not None else "?"
        if not failed and status.state == "done":
            bucket.discard(service)
            logger.info("%s: task %s (%s) done in %s", self._label, service,
                        tier, took)
            self._settle_ok(service)
        elif attempt.attempts > REPAIR_ROUNDS:
            bucket.add(service)
            logger.error("%s: task %s (%s) FAILED after %d attempt(s) "
                         "(last exit %s)", self._label, service, tier,
                         attempt.attempts, attempt.last_exit)
            self._settle_failed(service)
        else:
            bucket.add(service)
            logger.warning("%s: task %s (%s) exited %s after %s — repair "
                           "round %d/%d", self._label, service, tier,
                           attempt.last_exit, took, attempt.attempts,
                           REPAIR_ROUNDS)

    def _settle_ok(self, service: str) -> str:
        """Record a CLEAN exit (the ONE place the verdict is written —
        :meth:`_finish` for a run the poll saw exit, :meth:`_status` for
        one the board read settled after a lost run)."""
        self._terminal[service] = "ok"
        if service not in self._result.ran:
            self._result.ran.append(service)
        return "ok"

    def _settle_failed(self, service: str) -> str:
        """Record a task FAILED (non-zero past the repair rounds) — its
        dependents are blocked off this mark."""
        self._terminal[service] = "failed"
        if service not in self._result.failed:
            self._result.failed.append(service)
        return "failed"

    def _settle_held(self, service: str) -> str:
        """Record a task HELD by an active halt (:meth:`_finish` for a
        run the halt's stop leg stopped, :meth:`_loop` for one the
        halt withheld before its start) — terminal for this pass,
        queued: the task keeps its due row and the engine's pickup
        runs it after the halt lifts."""
        self._terminal[service] = "held"
        if service not in self._result.halted:
            self._result.halted.append(service)
        return "held"

    def _mark_pass_tiers(self) -> None:
        """Keep the chain record's completed marks truthful as tasks
        settle (a restart mid-pass resumes from what really finished).
        A HELD task unmarks its tier as a failed/blocked one does —
        the pass cannot call the tier done over work the halt queued."""
        for tier in self._graph.pass_tiers:
            services = self._graph.services_of_tier(tier)
            if not services:
                continue
            if any(self._terminal.get(s) in ("failed", "blocked", "held")
                   for s in services):
                self._job._unmark_completed(tier)
            elif all(s in self._terminal for s in services):
                self._job._mark_completed(tier)

    # ------------------------------------------------------------------
    # one tick
    # ------------------------------------------------------------------

    def _settle_lazy(self, board: dict[str, BoardRow], now: datetime
                     ) -> None:
        """Give every task the drive already holds the verdict of its
        terminal mark: a settled one (not due, or due by the calendar
        before its scheduled start) is skipped for this pass."""
        for service in self._undecided():
            if self._status(service, board, now) == "settled":
                self._terminal[service] = "skipped"

    def _effective_priority(self, service: str,
                            board: dict[str, BoardRow]) -> int:
        """The rank the START order and the plan read: the arrangement
        row's stored queue priority (service_config, plus the arranger's
        repair bonus while the row is due on missing data), the config
        rank when the task holds no row."""
        row = board.get(service)
        if row is not None and row.priority > 0:
            return row.priority
        return self._task(service).priority

    def _start_order(self, board: dict[str, BoardRow]) -> list[str]:
        """The universe in start order with the queue's own
        re-prioritization: band first, then the effective priority
        (repairs before the routine rows of their band), then the
        chain's tier order."""
        def key(service: str) -> tuple[int, int, int, int]:
            band, _neg, rank, step = self._graph.order_key(service)
            return (band, -self._effective_priority(service, board),
                    rank, step)
        return sorted(self._graph.tasks, key=key)

    def _start_ready(self, board: dict[str, BoardRow],
                     now: datetime) -> int:
        """Start every READY task in start order. Returns how many."""
        started = 0
        for service in self._start_order(board):
            if not self._outstanding(service, board, now):
                continue
            if self._waiting_on(service, board, now):
                continue
            if (self._honor_deps and not self._stage_data_clear(
                    service, board, now)):
                continue
            ok, _why = self._capacity(service, board)
            if not ok:
                continue
            if self._start(service):
                started += 1
        return started

    def _poll_some(self) -> None:
        """Poll every live task-run once; returns as soon as one has
        exited (its bookkeeping done), else after one tick."""
        exited = False
        for service in list(self._pollers):
            poller = self._pollers[service]
            try:
                status = poller.poll()
            except MonitorOrchestrationError as exc:
                self._pollers.pop(service, None)
                task = self._graph.task(service)
                tier = task.tier if task is not None else service
                raise TaskDriveAbort(f"{tier}: {exc}", tier, exc) from exc
            if status is not None:
                self._finish(service, status)
                exited = True
        if not exited:
            time.sleep(_TIER_POLL_S)

    def _block_stalled(self, board: dict[str, BoardRow],
                       now: datetime) -> bool:
        """Nothing is live and nothing is startable, yet tasks remain
        undecided: a task whose dependency FAILED, is BLOCKED or is
        HELD by an active halt can never start in this pass — mark it
        blocked so its own dependents resolve in turn (to a fixpoint).
        What is left is waiting on a task another surface holds live.
        Returns whether anything changed."""
        changed = False
        while True:
            mark = [
                service for service in self._undecided()
                if self._status(service, board, now) == "outstanding"
                and any(self._terminal.get(d) in ("failed", "blocked",
                                                  "held")
                        for d in self._waiting_on(service, board, now))]
            if not mark:
                return changed
            for service in mark:
                self._block(service, self._waiting_on(service, board, now))
            changed = True

    def _block(self, service: str, waits_on: list[str]) -> None:
        self._result.blocked_on[service] = waits_on or ["unresolved"]
        self._terminal[service] = "blocked"
        self._result.blocked.append(service)

    # ------------------------------------------------------------------
    # the drive
    # ------------------------------------------------------------------

    def drive(self, stop: Callable[[], bool] | None = None) -> DriveResult:
        """Run the loop to its end: arrange, start every ready task,
        poll, re-arrange as tasks exit, until no task is outstanding or
        live. ``stop`` (the proactive driver's wait cap) ends the drive
        with its live task-runs LEFT RUNNING. An orchestration failure
        does not raise: it is ``DriveResult.abort``."""
        started_at = time.monotonic()
        try:
            self._loop(stop)
        except TaskDriveAbort as abort:
            self._note_abort(abort.tier, abort.cause)
        except MonitorOrchestrationError as exc:
            self._note_abort("", exc)
        # Whatever is still live (a stop() with runs going, an abort) is
        # the runner's now — never killed, reported to the caller.
        self._result.left_running = sorted(self._pollers)
        # The duration is set BEFORE the summary is logged (_conclude
        # reads this field): assigned after it, the drive line always
        # read "in 0s" — the 2026-12-14 pass's summary did, and the
        # zero read as a second empty drive instead of the ~2.8h one.
        self._result.duration_s = time.monotonic() - started_at
        self._conclude()
        return self._result

    def _require_task_runner(self) -> None:
        """Refuse to drive a monitor still on the runner before
        2026-12-13: it ignores ``only_services``, so every "task" start
        would launch its WHOLE tier. Both residents restart off the same
        edits and the maintainer may come up first — wait for the
        monitor's restart (bounded by the monitor-unreachable window)
        before the first start; past it the drive aborts and the
        chain's re-drive / the queue driver's next tick retry."""
        deadline = time.monotonic() + self._job._monitor_unreachable_s()
        warned = False
        while True:
            try:
                ready = self._client.supports_task_runs()
            except MonitorOrchestrationError as exc:
                if exc.status_code is not None:
                    raise
                ready = False   # unreachable: its restart is under way
            if ready:
                return
            if time.monotonic() >= deadline:
                raise MonitorOrchestrationError(
                    "the monitor area does not serve task-level runs yet "
                    "(it is still on the runner before 2026-12-13 — its "
                    "restart is pending): no task started")
            if not warned:
                warned = True
                logger.warning(
                    "%s: the monitor area is not on the task-level runner "
                    "yet — waiting for its restart, up to %.0fs",
                    self._label, self._job._monitor_unreachable_s())
            time.sleep(_TIER_POLL_S)

    def _loop(self, stop: Callable[[], bool] | None) -> None:
        self._require_task_runner()
        if self._arrange_first:
            if self._mode != MODE_PROACTIVE:
                self._arrange()
            else:
                # The proactive driver's old arrange check was fail-soft:
                # an unavailable arrange reads the stored rows.
                try:
                    self._arrange()
                except MonitorOrchestrationError as exc:
                    logger.warning("%s: the arrange check failed (%s) — "
                                   "reading the stored rows", self._label,
                                   exc)
                    self.arranged = {"unavailable": type(exc).__name__}
        external_since: float | None = None
        announced: tuple[str, ...] = ()
        while True:
            self._held.clear()
            if self._arrange_dirty and (
                    not self._pollers or time.monotonic()
                    - self._last_arrange >= _REARRANGE_MIN_GAP_S):
                self._arrange()
            board = self._read_board()
            now = datetime.now(CHINA_TZ)
            self._settle_lazy(board, now)
            self._start_ready(board, now)
            if self._pollers:
                external_since = None
                announced = ()
                if stop is not None and stop():
                    # NEVER kill them: the runner keeps each task-run; a
                    # later pass reads the live tasks.
                    break
                self._poll_some()
                self._mark_pass_tiers()
                continue
            # Nothing of this drive is live.
            if self._undecided() and stop is not None and stop():
                break
            if self._mode == MODE_PROACTIVE:
                # What is still undecided runs under ANOTHER surface or
                # waits for capacity that surface holds: left to it and
                # to the next tick. The queue driver never waits a
                # chain pass out (its 10-minute check goes on beside
                # it) and never blocks a task for not fitting THIS tick.
                return
            waiting = [s for s in self._undecided()
                       if self._status(s, board, now) == "running"]
            if waiting:
                tick = time.monotonic()
                external_since = (tick if external_since is None
                                  else external_since)
                if tick - external_since < _external_wait_s():
                    if tuple(waiting) != announced:
                        announced = tuple(waiting)
                        logger.warning("%s: holding, live running under "
                                       "another surface: %s", self._label,
                                       ", ".join(waiting))
                    time.sleep(_TIER_POLL_S)
                    continue
                logger.warning("%s: %s still live running after %.0fs — "
                               "treated as unsettled", self._label,
                               ", ".join(waiting), _external_wait_s())
            external_since = None
            # An active halt's withheld tasks settle HELD (never
            # blocked): the pass reports them queued, their dependents
            # block behind the held mark below.
            for service in self._undecided():
                if HALTS.holds(service, now) is not None:
                    self._settle_held(service)
            self._block_stalled(board, now)
            stuck = self._undecided()
            if not stuck:
                return
            # Waited out, or waiting on nothing the drive can settle:
            # what is still undecided can never start in this pass.
            logger.error("%s: %d task(s) cannot settle in this pass — %s",
                         self._label, len(stuck), " ".join(stuck))
            for service in stuck:
                self._block(service, self._waiting_on(service, board, now))
            self._block_stalled(board, now)
            for service in self._undecided():   # defensive — none left
                self._block(service, [])
            return

    def _note_abort(self, tier: str, cause: Exception) -> None:
        """Fold an orchestration failure into the result: what had not
        settled when the drive stopped is the caller's to record."""
        logger.error("%s: task drive ABORTED%s — %s", self._label,
                     f" at {tier}" if tier else "", cause)
        self._result.abort = DriveAbort(
            tier=tier, detail=str(cause),
            wait_capped=isinstance(cause, TierWaitCapError))
        unsettled = set(self._undecided()) | set(self._pollers)
        self._result.undecided = [s for s in self._graph.sorted_services()
                                  if s in unsettled]
        self._result.left_running = sorted(self._pollers)

    def _final_reading(self) -> None:
        """A FRESH arrangement + board reading before the drive is
        classified: the last task's exit must be seen by the pre-checks
        (a clean run that left a gap reads still due; a dependent's
        verdict flips on the data its dependency just loaded)."""
        try:
            if self._arrange_dirty:
                self._arrange()
            self._read_board()
        except MonitorOrchestrationError as exc:
            logger.warning("%s: final board reading failed (%s) — the "
                           "last reading stands", self._label, exc)

    def _conclude(self) -> None:
        """Classify the drive's clean runs (a persisting gap is not a
        failure) and caution what the operator must know."""
        self._final_reading()
        for service in self._result.ran:
            row = self._board.get(service)
            if row is not None and row.due:
                self._result.gaps.append(service)
        for stage, state in self._stage_data.items():
            if state.gaps:
                self._result.data_gap_notes.append(
                    f"before {stage}* {len(state.gaps)} gap item(s): "
                    + ", ".join(f"{o.item} ({o.missing_dates} date(s), "
                                f"{o.missing_codes} code(s))"
                                for o in state.gaps))
        if self._result.blocked:
            record_service_error(
                f"{self._label}: {len(self._result.blocked)} task(s) not "
                f"started — "
                f"{self._result.blocked_detail(self._result.blocked)}",
                dedupe_key="task-driver:blocked",
                detail={"blocked": self._result.blocked,
                        "waits_on": self._result.blocked_on},
                service=_CAUTION_SERVICE)
        if self._result.failed:
            record_service_error(
                f"{self._label}: task(s) FAILED"
                + (" (the queue driver retries them after the 1h "
                   "failure backoff)" if self._mode == MODE_PROACTIVE
                   else f" after {REPAIR_ROUNDS} repair round(s)")
                + f": {' '.join(self._result.failed)}",
                dedupe_key="task-driver:failed",
                detail={"failed": self._result.failed},
                service=_CAUTION_SERVICE)
        if self._result.gaps and self._mode == MODE_DRAIN:
            record_service_error(
                f"{self._label}: task(s) ran clean but a gap persists "
                f"(the stage proceeds): {' '.join(self._result.gaps)}",
                dedupe_key="task-driver:gaps",
                detail={"gaps": self._result.gaps},
                service=_CAUTION_SERVICE, severity="warning")
        if self._result.halted:
            logger.warning(
                "%s: %d task(s) HELD by an active halt (POST /halt) — "
                "queued for the pickup after it lifts: %s", self._label,
                len(self._result.halted), " ".join(self._result.halted))
        logger.info(
            "%s drive: %d task(s) started, %d ran, %d with a persisting "
            "gap, %d failed, %d blocked, %d held in %.0fs%s", self._label,
            len(self._result.started), len(self._result.ran),
            len(self._result.gaps), len(self._result.failed),
            len(self._result.blocked), len(self._result.halted),
            self._result.duration_s,
            f"; ABORTED: {self._result.abort.detail}"
            if self._result.abort is not None else "")

    # ------------------------------------------------------------------
    # the read-only plan (the task-plan API face)
    # ------------------------------------------------------------------

    @staticmethod
    def _scheduled_start_note(task: TaskSpec, row: BoardRow | None,
                              now: datetime) -> str:
        """The plan's note on a row that is due by the calendar alone
        ahead of its scheduled start (empty when it does not apply): the
        chain pass starts such a task whenever it runs, the queue driver
        at the start itself."""
        if (row is None or row.missing_data or row.last_success is None
                or task.freq != "daily"):
            return ""
        due = daily_due_at(row.last_success, task.service)
        if due <= now:
            return ""
        return (f"due by the calendar — the queue driver starts it at "
                f"its scheduled start {due:%H:%M}; the chain pass "
                "whenever it runs")

    def _queue_hold_reason(self, task: TaskSpec, row: BoardRow | None,
                           now: datetime) -> str:
        """The queue face's honest why-not-running line for a row the
        proactive rule holds (:data:`FACE_QUEUE` — empty when none
        applies). Mirrors the holds of :meth:`_status` in proactive
        mode: the persisting gap's schedule, the no-cadence charge, the
        failure backoff, the rerun window and the scheduled start."""
        if row is None:
            return ""
        if row.gap_scheduled:
            # The board's due_at is a UTC timestamptz — show it Shanghai.
            when = (f" {row.due_at.astimezone(CHINA_TZ):%a %H:%M}"
                    if row.due_at is not None else "")
            return ("persisting gap — the arranger scheduled its next "
                    f"start{when} Shanghai; the to-run queue leaves it, "
                    "the chain passes retry it")
        if task.freq not in _BOUNDARY_FREQS:
            return ("no cadence window — due every pass: the chain "
                    "pass's own charge")
        if not row.due:
            return ""   # simply not due — the default line stands
        if row.recently_failed and row.last_failure is not None \
                and now - row.last_failure < DAILY_RERUN_WINDOW:
            mins = int((now - row.last_failure).total_seconds() // 60)
            return (f"failed {mins} min ago — the 1h failure backoff "
                    "holds the retry")
        if row.missing_data and row.last_success is not None \
                and now - row.last_success < DAILY_RERUN_WINDOW:
            mins = int((now - row.last_success).total_seconds() // 60)
            return (f"ran clean {mins} min ago — the 1h rerun window "
                    "holds the re-run")
        if task.freq == "daily":
            return self._scheduled_start_note(task, row, now)
        return ""

    def plan(self) -> list[TaskPlanRow]:
        """Every task's live evaluation against the board as it stands
        — what the next drive would start, what waits and on what. The
        rows come in the driver's own start order (the queue's
        re-prioritization included)."""
        board = self._read_board()
        now = datetime.now(CHINA_TZ)
        rows: list[TaskPlanRow] = []
        for service in self._start_order(board):
            task = self._task(service)
            row = board.get(service)
            status = self._status(service, board, now)
            waiting = self._waiting_on(service, board, now)
            state, reason = "not_due", "data present / within its window"
            if not self._graph.startable(service):
                state = "not_daily"
                reason = ("outside the daily rule — the daily driver "
                          "never starts it")
            elif task.is_resident:
                state = "resident"
                reason = ("always live; its tier step spawns once per "
                          "drain pass")
            elif status == "held":
                # An ACTIVE HALT (POST /halt): the task and everything
                # behind it queue until the hold lifts — the honest
                # face the board and the dependency chain show.
                state = "held"
                hold = HALTS.holds(service)
                reason = "halted by operator (POST /halt"
                if hold is not None:
                    reason += f", scope {hold.scope}"
                    reason += (f", resumes at "
                               f"{hold.resume_at.astimezone(CHINA_TZ):%H:%M} "
                               "Shanghai" if hold.resume_at is not None
                               else ", until POST /halt/resume")
                reason += ")"
            elif status == "running":
                state = "running"
                reason = ("" if not waiting else
                          "running although not loaded: "
                          + ", ".join(waiting))
            elif status == "outstanding":
                if waiting:
                    state = "waiting"
                    reason = ("waits for its dependencies' data: "
                              + ", ".join(waiting))
                else:
                    state = "ready"
                    reason = (
                        "a persisting gap — the next chain pass retries "
                        "it (the arranger cleared it for the queue driver)"
                        if row is not None and row.gap_scheduled else
                        self._scheduled_start_note(task, row, now)
                        or "all data loaded — starts with the next drive")
            if self._face == FACE_QUEUE and state == "not_due" \
                    and not task.is_resident:
                hold = self._queue_hold_reason(task, row, now)
                if hold:
                    reason = hold
            rows.append(TaskPlanRow(
                service=service, tier=task.tier,
                steps=list(task.step_nums), band=self._graph.band(service),
                priority=self._effective_priority(service, board),
                dependent_prev_task=list(task.dep_entries),
                depends_on=sorted(self._graph.deps[service]),
                due_at=row.due_at if row is not None else None,
                # A repair row IS the stored bonus: its arrangement row
                # ranks above the service's config rank.
                missing_data=bool(row is not None
                                  and row.priority > task.priority),
                state=state, waiting_on=waiting, reason=reason))
        return rows
