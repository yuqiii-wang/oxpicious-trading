"""server_cluster.maintainer.pipeline — the nightly pipeline chain.

MIGRATED from the sh tier (``main_run.sh`` → ``scripts/<tier>.sh`` →
``scripts/run_steps.sh``, retired 2026-11): the schedule now belongs
to the maintainer — this job is a fire group of its own on the shared
:class:`~server_cluster.maintainer.scheduler.MaintenanceScheduler`
(default 16:00 Asia/Shanghai on every TRADING day — the whole pass
skips on non-trading days. History of the fire time: the sh-guard-
inherited 18:00 start had been kept to stay past the CSIndex quote
sweep's ``EOD_EXPECT_HOUR = 17`` publish gate; it moved to 16:00 on
2026-11-20 by the owner's call, accepting that a sweep started before
17:00 expects the PREVIOUS session — and the 2026-11-16..20 fires then
aborted at the then-6h tier cap (since fixed by the downloads_daily
11h override). Since 2026-11-28 that cost is gone: the sweep step
carries ``not_before "17:00"`` (scripts/orchestration/downloads_daily
.json), so it starts after the gate and expects TODAY's session; the
downloads tier's long pole is then 17:00 + the sweep (2.7-8.5h), the
builds start when it ends, and the chain still finishes before the
09:30 open.
EXECUTION
stays where the UI already drives it: each tier file under
``scripts/orchestration/`` runs serially through the monitor area's
OrchestrationRunner (``POST /orchestration/run`` — a real
``python -m`` child per step, run_steps semantics: step failures are
counted, never fatal to the tier).

Per tier the job ADOPTS an already-in-flight run of the same file (the
old per-tier flock await: a manual or UI-triggered run is waited out,
never raced), polls the run to its exit, and moves on. A tier that
exceeds the wait cap, or whose run the monitor loses TWICE (a monitor
restart wipes its in-memory run table — the FIRST loss recovers by
re-adopting or re-starting the tier), ABORTS the chain — dependents
never run on partial inputs.

SURVIVING RESTARTS (2026-11-28 — the 11-27 chain died of them): the
monitor's own restart window is ridden out, never fatal. A poll that
cannot REACH the monitor (transport-level — connection refused while
the supervisor respawns it) is retried for
``MAINTAINER_PIPELINE_MONITOR_UNREACHABLE_S`` (default 600 s) before
it aborts, the tier wait cap running meanwhile: one refused poll at
18:39:00 had aborted a chain whose downloads were all but done and left
13 tiers not run. And an ABORTED pass re-drives ITSELF
(:class:`AbortedPassRedrive`): after a settle delay the maintainer
finishes the pass's remaining tiers, at most ``MAX_REDRIVES`` times per
pass — the old design left the record on disk for the manual
``/pipeline/finish`` and the 21:00 check nobody had scheduled. A
WAIT-CAP abort is never re-driven (the tier showed it cannot finish
inside its cap; a blind retry would hold the chain — and the next
night's fire — for another cap), and a FAILED pass (every tier ran,
some step failed) stays the step-level machinery's.

STAGE GATES (2026-11-28): analysis starts only once every build is
FINISHED — no ``builds.*`` service live-running and none left in the
to-run queue — and strategy only once every ``analysis.*`` step is;
the same two sections the Monitor UI's Orchestration board shows. The
chain is serial, so its own tiers already order themselves; the gate
(:class:`StageGate`) closes what that did not cover: a builds tier
whose step FAILED (the chain used to walk on into analysis) and
builds running or queued outside the pass. It waits out live-running
services, re-runs the chain tiers that still hold a queued service
(at most twice), and otherwise refuses to start the stage — the
gated tier and everything after it stay unrun and the pass ends
failed with a caution. Downloads are not gated: a running or queued
download holds nothing (downloads can continue). ``{"gates": false}``
on a manual run bypasses the gates.

Recovery surface (what an operator drives):
 - ``GET  /pipeline/last-pass`` — the last pass's persisted record:
   per-tier outcomes, what remains, whether a chain is running now.
 - ``POST /pipeline/finish`` — finish the last pass's REMAINING tiers
   (failed + never-reached, chain order; the trading-day gate is off,
   the STAGE GATES apply like in any pass).
 - ``POST /jobs/nightly_pipeline/run`` with ``{"tiers": [...],
   "force": true}`` — rerun PARTICULAR tiers (empty ``tiers`` = the
   whole chain; ``force`` bypasses the trading-day gate — the old
   ``FORCE_DOWNLOADS=1``).

State: ``server_cluster/_state/nightly_pipeline.json``. Written as
tiers complete; an INTERRUPTED pass (maintainer died mid-chain — the
monitor revives it within one supervisor pass) resumes from the first
incomplete tier on startup. An ENDED pass with failures KEEPS its
record (``ended: "failed" | "aborted"``) as the finish endpoint's
worklist; a clean pass deletes the file. One ``monitor.service_audit``
row records every pass.

``MAINTAINER_PIPELINE_AT`` (env, ``HH:MM`` China time) overrides the
fire time for testing; ``MAINTAINER_PIPELINE_TIER_TIMEOUT_S`` (env,
seconds) the per-tier wait cap (default 6h;
:data:`TIER_TIMEOUT_S_OVERRIDES` widens downloads_daily).
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from _common._holidays_and_weekdays import is_trading_day
from _common.caution_log import record_service_error
from _common.db_commons import get_db_connection_async
from _common.internal_request import InternalRequestError, request_json
from _common.labels import ORCHESTRATION_PLAN_STATE_CODE
from _common.sql_views import render_sql_view
from server_cluster.maintainer.bring_up import monitor_base_url
from server_cluster.maintainer.jobs import (JobResult, MaintenanceJob,
                                            MissedFireGuard, PassAudit)

logger = logging.getLogger(__name__)

CHINA_TZ = ZoneInfo("Asia/Shanghai")

# The fire time (China local) and the audit trail constants.
DEFAULT_FIRE_AT = "16:00"
FIRE_AT_ENV = "MAINTAINER_PIPELINE_AT"
TIER_TIMEOUT_ENV = "MAINTAINER_PIPELINE_TIER_TIMEOUT_S"
DEFAULT_TIER_TIMEOUT_S = 6 * 3600
# Per-tier wait-cap overrides, seconds. downloads_daily carries the
# CSIndex full-universe sweep (~510 codes at the deliberate anti-bot
# pacing — ~8.5h observed 2026-11-17..20, plus the other steps), which
# the 6h default can NEVER fit: every 2026-11-16..20 chain aborted at
# the cap with builds/analysis never reached. 11h from the 16:00 fire
# leaves the tier done ~00:30-01:00 and the whole chain ~02:30-03:00,
# still before the 09:30 open. The env override (testing) wins over
# both.
TIER_TIMEOUT_S_OVERRIDES: dict[str, float] = {
    "downloads_daily": 11.0 * 3600.0,
    # downloads_weekly has carried the CSIndex index-PE sweep alone
    # since 2026-11-30 (the SSE stock PE anchor crawl moved to the
    # Saturday-night downloads_weekend tier, the maintainer's
    # weekend_downloads job) — ~4-6h at the anti-bot pacing. The 6h
    # default cap cannot fit a slow week: 9h from the tier's late-night
    # slot still leaves the chain done before the 09:30 open. (Kept at
    # 9h from the days the tier carried BOTH weekly PE sweeps.)
    "downloads_weekly": 9.0 * 3600.0,
    # news_daily (since 2026-11-28: the zhihu / gov news crawls +
    # builds.text, right before analysis) is minutes on a normal night
    # but a backlog crawl is hours — a 402-article gov crawl ran
    # 07:16->15:00 on 2026-11-28 at the source's own pacing. 12h from
    # the tier's ~20:00 slot (after the builds, which start when the
    # 17:00-gated CSIndex sweep ends) is still before the 09:30 open.
    "news_daily": 12.0 * 3600.0,
    # analysis_daily step 1 (analysis.market_beta) carries the industry
    # attributions rebuild: a big incremental tail is a ~9-11.5h job
    # (2026-11-21: 40,667s broad-market phase for 1369 dates, 11.7h
    # wall; 2026-11-26: ~20 dates per ~12min batch), and its per-batch
    # commits keep whatever progress a kill leaves — the cap only decides
    # whether the chain ABORTS at the tier (skipping steps 2-14 and the
    # strategy tiers) or waits it out: it never signals the tier's
    # children (a run that outlives it keeps going detached, and the next
    # pass's step dedupes onto it with exit 10). The long market_beta
    # kills of 2026-11-20..25 were NOT this cap — in the retained logs
    # (since 2026-11-16) it fired for downloads tiers and strategy_daily
    # only: twice the priority give-way (a downloads_once retry, P120,
    # stopping the P70 analysis step), once a WSL restart, the rest
    # signals no server logged.
    # Raised 12h -> 24h on 2026-11-26 so a catch-up longer than a night
    # is waited out instead of aborting the pass. The price: 24h from
    # the tier's ~19:30 slot ends ~19:30 the NEXT day, so a tier that runs
    # past the 16:00 fire makes that fire's pass refuse itself (one chain
    # at a time) — at 12h it always ended by ~07:30. No-op on normal
    # days: the incremental steps finish well inside the default.
    "analysis_daily": 24.0 * 3600.0,
}
AUDIT_SERVICE = "server_cluster.maintainer.pipeline"
AUDIT_EXIT_REASON = "nightly pipeline chain"
AUDIT_EXIT_REASON_REDRIVE = "nightly pipeline chain (auto re-drive)"

_TIER_POLL_S = 30.0
_REQUEST_TIMEOUT_S = 15.0
# POST /orchestration/run runs the ARRANGEMENT pre-check synchronously
# before it starts the run (17 data probes; 11.5s healthy, 36.7s observed
# 2026-11-25 under GPU load) — the 15s default timed out CLIENT-side,
# the chain ABORTED at a tier whose run then started server-side anyway
# (38s later), and the strategy tiers were skipped for the night. The
# start call gets its own generous timeout, and a transport-level start
# failure (outcome UNKNOWN) is resolved by watching the in-flight list
# for a late-starting run instead of aborting.
_START_TIMEOUT_S = 120.0
_START_ADOPT_GRACE_S = 90.0
_START_ADOPT_POLL_S = 5.0

# How long the chain keeps retrying a poll the monitor could not be
# REACHED for (connection refused / timeout — the supervisor respawns
# the monitor in seconds; a restart storm keeps it flapping for
# minutes). The runner tolerates 120s of area unreachability; the
# monitor carries the chain's whole run table, so its window is wider.
# Past it the poll failure aborts the chain as before. Env-overridable.
_MONITOR_UNREACHABLE_ENV = "MAINTAINER_PIPELINE_MONITOR_UNREACHABLE_S"
_DEFAULT_MONITOR_UNREACHABLE_S = 600.0

_STATE_DIR = Path(__file__).resolve().parents[1] / "_state"
_STATE_FILE = _STATE_DIR / "nightly_pipeline.json"

# The tier files (read here only for their step scripts — the stage
# gate maps a still-queued service back to the tier that holds it).
_ORCHESTRATION_DIR = Path(__file__).resolve().parents[2] / "scripts" / \
    "orchestration"

# THE STAGE GATES — the gated stage (its tier files' name prefix) and
# the services that must be FINISHED before that stage's first tier may
# start in a pass: analysis never starts while a build is live-running
# or still in the to-run queue, strategy never while an analysis step
# is (user rule, 2026-11-28). Downloads are no gated stage — a running
# or queued downloads.* step holds nothing (downloads can continue).
# A "finished" stage is judged by the Monitor UI's Orchestration board's
# own two active sections (StageGate / the stage_unfinished sql view).
STAGE_GATES: dict[str, str] = {
    "analysis": "builds.",
    "strategy": "analysis.",
}

# A stage gate waits out services of the preceding stage that another
# run has LIVE (a manual build, an orphaned child); past this the stage
# is blocked rather than started over them. Env-overridable.
_STAGE_GATE_WAIT_ENV = "MAINTAINER_PIPELINE_STAGE_GATE_WAIT_S"
_DEFAULT_STAGE_GATE_WAIT_S = 6 * 3600.0

# How old a pass record may be and still be the live one: its
# interrupted pass is resumed and its aborted pass re-driven at any
# hour inside this window, after midnight included — the chain's
# analysis and strategy tiers run there, and under the old calendar-day
# rule a 16:00 pass was already "yesterday's" at 00:01 (dropped, never
# resumed). Past it the record is stale.
_PASS_MAX_AGE_S = 36 * 3600.0

# The canonical chain — tier file stems under scripts/orchestration/,
# in run order (the display mirrors: the Express API's TIER_RUN_ORDER,
# scripts/orchestration/README.md). The WHOLE pass is trading-day
# gated; the tiers' own incremental guards make off-cadence runs
# no-ops (monthly tasks refresh on the 1st, quarterly one week after
# the quarter start — the arrangement's quarterly boundary), so nothing
# else needs a per-tier gate.
NIGHTLY_CHAIN: list[str] = [
    # monitoring first — alert-only (replica lag, WAL pinning) and
    # never blocks the scheduled work
    "monitoring_occasionally",
    "downloads_daily",
    # the weekly CSIndex PE tier rides every pass; the step's own weekly
    # gate (WEEKLY_GATE_DAYS in downloads.index.csindex.pe) makes
    # off-cadence fires no-ops. (The SSE stock PE anchor crawl left the
    # tier 2026-11-30 — it is the Saturday-night downloads_weekend tier
    # now, driven by the maintainer's weekend_downloads job, since the
    # trading-day-only chain cannot fire a weekend cadence.)
    "downloads_weekly",
    "downloads_monthly",
    "downloads_quarterly",
    "downloads_semiannually",
    "downloads_once",
    "builds_daily",
    "builds_semiannually",
    "builds_once",
    # monthly importance ranks run AFTER the daily/once builds whose
    # turnover outputs feed them (the build's monthly guard makes
    # non-first runs of the month a no-op)
    "builds_monthly",
    # the news tier (2026-11-28): the zhihu / gov news crawls and the
    # text build that loads them — after every builds tier (nothing
    # there reads them, so a slow crawl no longer holds the builds) and
    # before analysis (whose news steps read text.news)
    "news_daily",
    "analysis_daily",
    # (the former analysis_weekly tier — the hindsight-oracle pipeline
    # — moved INTO analysis_daily as step 13, 2026-11-21: the daily
    # incremental diffs the oracle table; its WEEKLY_GATE_DAYS gate
    # retired with the tier)
    # the nightly singleton strategy (all-families portfolio, comb on)
    # runs AFTER the analysis tiers that produce its signal history
    "strategy_daily",
    # (the weekly Train Model — the former strategy_weekly tier, which
    # rode every pass on the arranger's 7-day calendar rule — moved to
    # the Saturday-night strategy_weekend tier 2026-12-01, driven by the
    # maintainer's strategy_weekend job: the trading-day-only chain can
    # never fire a weekend cadence, and the calendar rule's weekday
    # floated with every manual Train Model. The weekend job's step 2
    # is the weekly FULL --force strategy run; the universe-wide
    # incremental run here picks a retrained config up as a NEW run.)
    "strategy_once",
]


class PipelineRunRequest(BaseModel):
    """A chain pass's scope — the manual-run body; the scheduled fire
    uses the default (the whole NIGHTLY_CHAIN, gates on)."""

    tiers: list[str] = Field(default_factory=list, description="Tier "
                             "files to run (kept in CHAIN order however "
                             "listed); empty = the whole NIGHTLY_CHAIN.")
    force: bool = Field(default=False, description="Bypass the "
                        "trading-day gate (the old FORCE_DOWNLOADS=1).")
    redrive: bool = Field(default=False, description="This pass re-drives "
                          "an ABORTED pass (AbortedPassRedrive / "
                          "finish_incomplete): it carries the re-drive "
                          "count over and audits under its own reason.")
    gates: bool = Field(default=True, description="Honor the STAGE GATES: "
                        "analysis starts only once every build is "
                        "finished (none live-running, none in the to-run "
                        "queue) and strategy only once analysis is. False "
                        "bypasses them — a deliberate manual re-run's "
                        "escape hatch.")


class TierOutcome(BaseModel):
    """One tier's result within a chain pass."""

    file: str
    state: str            # ok | failed | not_run
    failed_steps: int = 0
    detail: str = ""


class ChainState(BaseModel):
    """The on-disk pass record under ``server_cluster/_state/`` —
    written as tiers complete. A clean pass deletes it; a pass with
    failures keeps it (``ended`` set) as the finish endpoint's
    worklist; an interrupted pass (``ended`` None) is the startup
    resume's charge, an aborted one the automatic re-drive's."""

    date: str          # China-local YYYY-MM-DD of the pass
    started_at: str    # China-local ISO timestamp
    tiers: list[str]   # the pass's tier files, in run order
    completed: list[str] = Field(default_factory=list,
                                 description="Tiers whose outcome was "
                                 "ok.")
    outcomes: list[TierOutcome] = Field(default_factory=list,
                                        description="The full per-tier "
                                        "record, written at pass end.")
    ended: str | None = Field(default=None, description="None = in "
                              "flight / interrupted; else ok's pass file "
                              'is deleted — "failed" or "aborted" stay.')
    redrives: int = Field(default=0, description="Automatic re-drives of "
                          "this pass so far (AbortedPassRedrive."
                          "MAX_REDRIVES caps them).")
    wait_capped: bool = Field(default=False, description="The pass "
                              "aborted on a tier's WAIT CAP — never "
                              "auto re-driven.")


class PipelineLastPass(BaseModel):
    """The recovery surface's read: the last pass's record plus the
    live running flag (operators — and the automatic re-drive — decide
    off this)."""

    running: bool = Field(description="A chain pass is executing right "
                          "now (the finish/run endpoints would refuse).")
    exists: bool = Field(default=False, description="A pass state file "
                         "exists — false after a clean pass or before "
                         "today's fire.")
    date: str | None = None
    started_at: str | None = None
    ended: str | None = None
    tiers: list[TierOutcome] = Field(default_factory=list)
    remaining: list[str] = Field(default_factory=list,
                                 description="Tiers not yet ok — the "
                                 "finish endpoint's worklist.")
    redrives: int = Field(default=0, description="Automatic re-drives of "
                          "the pass so far.")
    wait_capped: bool = Field(default=False, description="The pass "
                              "aborted on a tier's wait cap (never auto "
                              "re-driven).")


class InFlightRun(BaseModel):
    """One in-flight orchestration run (the monitor's adoption view)."""

    tag: str
    file: str


class TierStepStatus(BaseModel):
    """One step within a tier run (the runner's per-step record)."""

    num: str
    script: str
    state: str            # pending | waiting_priority | running |
                          # queued_resource | done | failed |
                          # skipped_not_due
    tag: str | None = None
    exit_code: int | None = None


class TierRunAccepted(BaseModel):
    """A started (or adopted) tier run."""

    tag: str
    file: str


class TierRunStatus(BaseModel):
    """A tier run's polled status."""

    tag: str
    file: str
    state: str            # running | done | failed
    steps: list[TierStepStatus] = Field(default_factory=list)


class MonitorOrchestrationError(RuntimeError):
    """The monitor area's orchestration surface failed the chain
    (unreachable, bad answer, run lost, or wait cap exceeded).
    ``status_code`` mirrors :class:`InternalRequestError`: None on
    transport-level trouble (outcome UNKNOWN — the request may have
    been accepted server-side), the HTTP status of a definite
    non-2xx answer."""

    def __init__(self, message: str, *,
                 status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class RunConflictError(MonitorOrchestrationError):
    """A second run of the same tier file was refused (409) — the
    chain adopts the in-flight run instead."""


class RunLostError(MonitorOrchestrationError):
    """The monitored run's status vanished (404) — a monitor restart
    wiped its in-memory run table; the chain must not continue on
    partial inputs."""


class TierWaitCapError(MonitorOrchestrationError):
    """A tier outlived its wait cap. The chain aborts as on any
    orchestration failure, but the automatic re-drive leaves it alone:
    the tier showed it cannot finish inside its cap, and a blind retry
    would hold the chain — and the next night's fire — for another
    cap. Fix the tier, then POST /pipeline/finish."""


class MonitorOrchestrationClient:
    """The monitor area's ``/orchestration`` face (requests ride
    :mod:`_common.internal_request` — stdlib urllib under the hood, the
    fleet's no-new-dependency rule): list the in-flight tier runs,
    start one, poll one run's status. The HTTP statuses that carry
    chain semantics map to this module's typed errors here; everything
    else is the ONE generic orchestration failure."""

    def __init__(self, base_url: str | None = None) -> None:
        self._base_url = base_url

    def in_flight(self) -> list[InFlightRun]:
        doc = self._request("GET", "/orchestration/in-flight")
        return [InFlightRun.model_validate(r)
                for r in doc.get("runs", [])]

    def start(self, file: str, arrange: bool = True,
              force: bool = False) -> TierRunAccepted:
        """Start one tier run ARRANGED: the monitor area first upserts
        the tier's arrangement (monitor.orchestration_task_state — each
        step's DATA pre-check where one is declared: the latest closed
        sessions absent from its data table and whether their source
        csv is staged, server_cluster/monitor/pre_check.py; else the
        Shanghai-calendar rule over its service_config ``freq`` vs its
        last successful exit) and then skips the not-due steps (state
        skipped_not_due) instead of spawning them to internally no-op
        off-cadence — the maintainer arranges what to run, the Monitor
        UI's Orchestration page shows the arrangement. Each tier is
        arranged right before it runs, so a tier's pre-check sees the
        tiers before it: the builds tier reads the downloads tier's
        freshly staged csv. ``force`` still records the arrangement but
        runs every step (the weekend_downloads job's mode: it IS the
        cadence, so the calendar boundary must not skip its steps)."""
        doc = self._request("POST", "/orchestration/run",
                            {"file": file, "arrange": arrange,
                             "force": force},
                            timeout_s=_START_TIMEOUT_S)
        return TierRunAccepted.model_validate(doc)

    def status(self, tag: str) -> TierRunStatus:
        doc = self._request("GET", f"/orchestration/run/{tag}")
        return TierRunStatus.model_validate(doc)

    def _request(self, method: str, path: str,
                 body: dict | None = None,
                 timeout_s: float | None = None) -> list | dict:
        url = f"{self._base_url or monitor_base_url()}{path}"
        try:
            return request_json(method, url, json_body=body,
                                timeout_s=timeout_s or _REQUEST_TIMEOUT_S)
        except InternalRequestError as exc:
            if exc.status_code == 409:
                raise RunConflictError(
                    str(exc), status_code=exc.status_code) from exc
            if exc.status_code == 404 and method == "GET":
                raise RunLostError(
                    str(exc), status_code=exc.status_code) from exc
            raise MonitorOrchestrationError(
                str(exc), status_code=exc.status_code) from exc


class AbortedPassRedrive:
    """The automatic re-drive of an ABORTED chain pass.

    A pass aborts on infrastructure — the monitor unreachable past its
    restart window, a run lost twice under it, the chain thread's own
    restart — with its later tiers never run. Before 2026-11-28 that
    record sat on disk until an operator posted ``/pipeline/finish``
    (the 21:00 check the docs leaned on was never scheduled): the
    11-27 chain lost 13 tiers that way. :meth:`arm` starts a daemon
    thread that waits ``SETTLE_S`` (a restart storm must blow over),
    re-checks the eligibility and runs
    :meth:`NightlyPipelineJob.finish_incomplete` with ``redrive=True``.
    At most ``MAX_REDRIVES`` re-drives per pass — the count rides the
    pass record, so it survives the maintainer's own restarts; past it
    the manual surface stays.
    """

    SETTLE_S = 600.0
    MAX_REDRIVES = 2

    def __init__(self, pipeline: "NightlyPipelineJob") -> None:
        self._pipeline = pipeline

    @classmethod
    def eligible(cls, last: PipelineLastPass) -> tuple[bool, str]:
        """(eligible, why not) for re-driving the pass ``last``
        describes: an ENDED-aborted pass that is still the live one
        (younger than ``_PASS_MAX_AGE_S`` — at any hour, after midnight
        included) with tiers remaining, not wait-capped, under the
        re-drive cap, and no chain running now. An older aborted record
        is not re-driven — the next fire runs what is still due."""
        if last.running:
            return False, "a chain pass is running"
        if not last.exists:
            return False, "no pass state"
        if last.ended != "aborted":
            return False, f"the pass ended {last.ended!r}"
        age_s = _pass_age_s(last.started_at)
        if age_s is None or age_s > _PASS_MAX_AGE_S:
            return False, (f"the {last.date} pass is too old to re-drive")
        if last.wait_capped:
            return False, "a tier outlived its wait cap"
        if not last.remaining:
            return False, "no tier remains"
        if last.redrives >= cls.MAX_REDRIVES:
            return False, (f"{last.redrives} auto re-drive(s) used up — "
                           "POST /pipeline/finish is the manual path")
        return True, ""

    def arm(self, reason: str) -> None:
        """Arm one re-drive thread for the pass on disk — called when a
        pass ends aborted and by the maintainer's startup hook (a
        restart during the settle wait re-arms there)."""
        due, why = self.eligible(self._pipeline.last_pass())
        if not due:
            logger.info("nightly pipeline: aborted pass not auto "
                        "re-driven — %s", why)
            return
        logger.warning(
            "nightly pipeline: chain pass aborted (%s) — auto re-drive "
            "armed, finishing the remaining tier(s) in %.0fs", reason,
            self.SETTLE_S)
        threading.Thread(
            target=self._wait_and_finish,
            name="cluster-maintainer-pipeline-redrive",
            daemon=True).start()

    def _wait_and_finish(self) -> None:
        try:
            time.sleep(self.SETTLE_S)
            # Re-judged at wake-up: the pass may have been finished by
            # hand or superseded by a newer one meanwhile.
            due, why = self.eligible(self._pipeline.last_pass())
            if not due:
                logger.info("nightly pipeline: auto re-drive skipped — %s",
                            why)
                return
            result = self._pipeline.finish_incomplete(redrive=True)
            logger.info("nightly pipeline auto re-drive: %s (ok=%s)",
                        result.detail, result.ok)
        except Exception:  # noqa: BLE001 — the thread reports only
            logger.exception("nightly pipeline auto re-drive failed")


def _pass_age_s(started_at: str | None) -> float | None:
    """Seconds since a pass record's ``started_at`` (the China-local ISO
    timestamp ChainState writes) — None when it cannot be read."""
    if not started_at:
        return None
    try:
        started = datetime.fromisoformat(started_at)
    except ValueError:
        return None
    now = datetime.now(CHINA_TZ)
    if started.tzinfo is None:
        now = now.replace(tzinfo=None)
    return (now - started).total_seconds()


def _tier_scripts(tier: str) -> list[str]:
    """A tier file's step scripts, in step order — read straight off
    scripts/orchestration/ (the stage gate maps a still-queued service
    back to the tier that holds it). An unreadable file is no scripts;
    the gate then reports the services as held by no tier."""
    try:
        doc = json.loads((_ORCHESTRATION_DIR / f"{tier}.json").read_text(
            encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [str(step.get("script")) for step in doc.values()
            if isinstance(step, dict)]


def _merge_outcomes(outcomes: list[TierOutcome],
                    reruns: list[TierOutcome]) -> list[TierOutcome]:
    """Fold a stage gate's re-run outcomes into the pass's record: a
    tier already recorded takes its latest outcome; a tier outside the
    pass's own list (one the gate pulled in to clear the queue) is
    appended, in chain order."""
    pending = {outcome.file: outcome for outcome in reruns}
    merged = [pending.pop(outcome.file, outcome) for outcome in outcomes]
    merged += [pending[tier] for tier in NIGHTLY_CHAIN if tier in pending]
    return merged


def _fill_not_run(outcomes: list[TierOutcome], tiers: list[str],
                  reason: str) -> None:
    """Record ``tiers`` as never run in this pass, each with ``reason``
    (the chain stopped before them — an abort or a blocked stage gate)."""
    outcomes.extend(TierOutcome(file=tier, state="not_run", detail=reason)
                    for tier in tiers)


class UnfinishedService(BaseModel):
    """One service of a gated stage that is not finished yet — the
    Monitor UI's Orchestration board's two active sections, as flags
    (a service can be in both)."""

    service: str
    running: bool = Field(description="Heartbeat-live — the board's "
                        "Live running section.")
    queued: bool = Field(description="Arranged due with no normal exit "
                       "since the arrangement — the board's To-run "
                       "queue section.")


class StageUnfinishedReader:
    """The stage gate's DB face: one read of a stage's unfinished
    services through the stage_unfinished sql view (the board's own
    running / queued rules)."""

    _VIEW = "server_cluster/maintainer/pipeline/stage_unfinished"
    # The board's liveness window — a beat younger than this is live.
    BEAT_WINDOW_S = 240.0
    # A failed read is retried this many times, this far apart, before
    # the gate gives up on it.
    ATTEMPTS = 3
    RETRY_S = 5.0

    def read(self, prefix: str) -> list[UnfinishedService]:
        """The unfinished services named by ``prefix``. FAILS OPEN, but
        only after the retries: a DB outage then reads as "nothing
        unfinished" — logged AND put on the caution trail, since the
        gate that relied on it let its stage start unread (a gate must
        never deadlock the chain on its own read, but it must not pass
        silently either)."""
        for attempt in range(1, self.ATTEMPTS + 1):
            try:
                return asyncio.run(self._fetch(prefix))
            except Exception as exc:  # noqa: BLE001 — retried, then open
                if attempt < self.ATTEMPTS:
                    logger.warning(
                        "nightly pipeline: stage gate read for %r failed "
                        "(%r) — retrying", prefix, exc)
                    time.sleep(self.RETRY_S)
                    continue
                logger.exception(
                    "nightly pipeline: stage gate read failed for %r — "
                    "treating the stage as finished", prefix)
                record_service_error(
                    f"nightly pipeline stage gate read failed ({prefix}*) "
                    f"— its gate let the stage start unread",
                    dedupe_key=f"stage-gate-read:{prefix}",
                    detail={"prefix": prefix, "error": repr(exc)},
                    service="server_cluster.maintainer",
                    severity="warning")
        return []

    @classmethod
    async def _fetch(cls, prefix: str) -> list[UnfinishedService]:
        view = render_sql_view(
            cls._VIEW, prefix=prefix,
            due_code=ORCHESTRATION_PLAN_STATE_CODE["due"],
            beat_window_s=cls.BEAT_WINDOW_S)
        conn = await get_db_connection_async()
        try:
            rows = await conn.fetch(view.sql, *view.params)
        finally:
            await conn.close()
        return [UnfinishedService(
            service=str(row["service"]), running=bool(row["running"]),
            queued=bool(row["queued"])) for row in rows]


class StageGate:
    """The chain's STAGE GATE — the ordering rule between stages.

    A gate stands before the first tier of a gated stage in a pass
    (:data:`STAGE_GATES`: before analysis — every ``builds.*`` service
    — and before strategy — every ``analysis.*`` one). A stage is
    FINISHED when no service of it is live-running, none sits in the
    Monitor UI's Orchestration board's To-run queue, and none exited
    non-zero in this pass's own runs (the audit trail notes "normal"
    for every CLEAN exit, a ``sys.exit(1)`` included, which would take
    such a step out of the queue — the runner's own verdict closes
    that). The chain's tiers are serial, so its own builds have ended
    by the time it gets here — the gate closes the gaps that let
    analysis start over unfinished builds: a builds tier whose step
    FAILED (the chain walked on), and builds running or queued outside
    the pass (a manual run, an orphaned child, a tier an earlier
    aborted pass never reached).

    :meth:`pass_through` waits out live-running services (another
    run's children), CLEARS the queue itself — the chain tiers before
    the gate that still hold an unfinished service are re-run
    (arranged, so only the still-due steps spawn; a service the
    arrangement holds as done although it exited non-zero cannot be
    re-run that way and stays unfinished), at most ``RERUN_ROUNDS``
    rounds — and when the stage is still unfinished after that, BLOCKS
    it: the gated tier and every tier after it are not run and the
    pass ends failed with a caution. Never analysis over unfinished
    builds, never strategy over unfinished analysis. Downloads are not
    a gated stage: a running or queued ``downloads.*`` step holds
    nothing (downloads can continue).
    """

    RERUN_ROUNDS = 2
    _POLL_S = 30.0

    def __init__(self, job: "NightlyPipelineJob", stage_tier: str,
                 prefix: str) -> None:
        self._job = job
        self.stage_tier = stage_tier
        self.prefix = prefix
        self._reader = StageUnfinishedReader()
        # The outcomes of the tiers re-run to clear the stage — kept on
        # the gate so the caller still has them when a re-run raises.
        self.reruns: list[TierOutcome] = []

    @classmethod
    def before(cls, tiers: list[str], index: int,
               job: "NightlyPipelineJob") -> "StageGate | None":
        """The gate standing before ``tiers[index]`` — None unless that
        tier is the pass's FIRST tier of a gated stage."""
        tier = tiers[index]
        for stage, prefix in STAGE_GATES.items():
            if (tier.startswith(f"{stage}_") and not any(
                    t.startswith(f"{stage}_") for t in tiers[:index])):
                return cls(job, tier, prefix)
        return None

    def pass_through(self) -> str | None:
        """None when the stage may start; else why it is blocked. The
        tiers re-run along the way are in :attr:`reruns`."""
        rounds = 0
        live_since: float | None = None
        announced: tuple[str, ...] = ()
        while True:
            unfinished = self._reader.read(self.prefix)
            live = tuple(u.service for u in unfinished if u.running)
            # Unfinished = the board's to-run queue PLUS what the runner
            # itself saw exit non-zero in this pass.
            queued = sorted(
                {u.service for u in unfinished if u.queued}
                | self._job.stage_failures(self.prefix))
            if live:
                # Another run's children are still at work on the
                # stage: hold, bounded by the wait cap.
                now = time.monotonic()
                live_since = now if live_since is None else live_since
                if now - live_since >= self._wait_s():
                    return (f"{self.prefix}* still live running after "
                            f"{self._wait_s():.0f}s: {', '.join(live)}")
                if live != announced:
                    announced = live
                    logger.warning(
                        "nightly pipeline: stage gate before %s — "
                        "holding, live running: %s", self.stage_tier,
                        ", ".join(live))
                time.sleep(self._POLL_S)
                continue
            live_since = None
            announced = ()
            if not queued:
                return None
            if rounds >= self.RERUN_ROUNDS:
                return (f"{self.prefix}* unfinished after {rounds} re-run "
                        f"round(s) — still in the to-run queue or exiting "
                        f"non-zero: {', '.join(queued)}")
            tiers = self._tiers_holding(queued)
            if not tiers:
                return (f"{self.prefix}* unfinished but no chain tier "
                        f"before {self.stage_tier} holds it: "
                        f"{', '.join(queued)}")
            rounds += 1
            logger.warning(
                "nightly pipeline: stage gate before %s — %s* unfinished, "
                "in the to-run queue or exiting non-zero (%s): re-running "
                "%s (round %d/%d)", self.stage_tier, self.prefix,
                ", ".join(queued), ", ".join(tiers), rounds,
                self.RERUN_ROUNDS)
            for tier in tiers:
                # An orchestration failure here aborts the chain like
                # any tier's (the caller catches it; the outcomes so
                # far stay on this gate).
                self.reruns.append(self._job._run_tier(tier))

    def _tiers_holding(self, queued: list[str]) -> list[str]:
        """The chain tiers BEFORE the gated tier that hold one of the
        unfinished services, in chain order."""
        wanted = set(queued)
        return [tier for tier in NIGHTLY_CHAIN[
                :NIGHTLY_CHAIN.index(self.stage_tier)]
                if wanted.intersection(_tier_scripts(tier))]

    @staticmethod
    def _wait_s() -> float:
        raw = os.environ.get(_STAGE_GATE_WAIT_ENV)
        if raw is None:
            return _DEFAULT_STAGE_GATE_WAIT_S
        try:
            return max(0.0, float(raw))
        except ValueError:
            logger.warning("%s=%r unreadable — using %.0f",
                           _STAGE_GATE_WAIT_ENV, raw,
                           _DEFAULT_STAGE_GATE_WAIT_S)
            return _DEFAULT_STAGE_GATE_WAIT_S


class NightlyPipelineJob(MaintenanceJob):
    """The nightly tier chain — one serial pass over
    :data:`NIGHTLY_CHAIN` (or the requested subset), each tier driven
    through the monitor area's orchestration runner over HTTP and
    polled to its exit. Own fire group on the shared scheduler
    (default 16:00 China time, trading days only)."""

    name = "nightly_pipeline"
    description = ("Nightly 16:00 (trading-day) pipeline chain: "
                   "monitoring → downloads → builds → news → analysis → "
                   "strategy tier files, run serially through the "
                   "monitor area's /orchestration runner (run_steps "
                   "semantics — step failures counted, never fatal; a "
                   "timed-out tier, or one the monitor loses twice, "
                   "aborts the chain, which then re-drives itself). "
                   "Stage gates hold analysis until the builds are "
                   "finished and strategy until analysis is. "
                   "Non-trading days skip the whole pass; an "
                   "interrupted pass resumes on restart, a failed one "
                   "keeps its record for POST /pipeline/finish.")

    def __init__(self, base_url: str | None = None) -> None:
        super().__init__()
        self._client = MonitorOrchestrationClient(base_url)
        self._chain_lock = threading.Lock()
        self._request = PipelineRunRequest()
        self._redrive = AbortedPassRedrive(self)
        # Why the pass that just ended wants a re-drive — armed by run()
        # once the chain lock is released (None = no re-drive).
        self._redrive_after: str | None = None
        # tier → the services the runner saw a child of it exit NON-ZERO
        # in the pass's latest run of that tier (reset per pass) — what
        # the stage gates add to the board's to-run queue.
        self._failed_by_tier: dict[str, set[str]] = {}
        self.fire_at = os.environ.get(FIRE_AT_ENV, DEFAULT_FIRE_AT)

    def stage_failures(self, prefix: str) -> set[str]:
        """Services under ``prefix`` the runner saw exit non-zero in
        this pass — unfinished whatever the audit trail says of those
        exits (it notes "normal" for every clean one, a ``sys.exit(1)``
        included, which would drop the step out of the to-run queue)."""
        return {service
                for failed in self._failed_by_tier.values()
                for service in failed if service.startswith(prefix)}

    def _fold_reruns(self, reruns: list[TierOutcome],
                     outcomes: list[TierOutcome]) -> list[TierOutcome]:
        """Record a stage gate's re-run outcomes in the pass: each tier
        takes its latest outcome, and the completed marks follow it (a
        tier that failed on re-run is no longer completed)."""
        for outcome in reruns:
            if outcome.state == "ok":
                self._mark_completed(outcome.file)
            else:
                self._unmark_completed(outcome.file)
        return _merge_outcomes(outcomes, reruns)

    # ------------------------------------------------------------------
    # the guarded pass
    # ------------------------------------------------------------------

    def run(self, request: PipelineRunRequest | None = None) -> JobResult:
        """One guarded chain pass — ONE chain at a time (the old
        per-tier flock's whole-chain equivalent: a second concurrent
        chain is refused with ``ok=False``, never queued)."""
        if not self._chain_lock.acquire(blocking=False):
            return JobResult(
                job=self.name,
                started_at=datetime.now(timezone.utc),
                duration_s=0.0, ok=False,
                detail="a chain pass is already running — refusing a "
                       "second one")
        self._request = request or PipelineRunRequest()
        self._redrive_after = None
        try:
            return super().run()
        finally:
            self._request = PipelineRunRequest()
            self._chain_lock.release()
            # The automatic re-drive is armed only HERE, with the chain
            # lock released: its eligibility reads that very lock
            # (last_pass().running), so arming inside the pass always
            # read "a chain pass is running" and never started a thread.
            if self._redrive_after is not None:
                reason, self._redrive_after = self._redrive_after, None
                self._redrive.arm(reason)

    def _run(self) -> tuple[list[str], str]:
        started = datetime.now(timezone.utc)
        # The missed-fire tripwire first, on EVERY pass (a trading-day
        # skip writes its audit row too, so the next fire's comparison
        # stays honest — a weekend skip must not read as a missed fire).
        MissedFireGuard(AUDIT_SERVICE, self.fire_at, self.name).check()
        tiers = self._resolve_tiers()
        if not self._request.force and not self._is_trading_day():
            detail = (f"non-trading day — pass skipped "
                      f"({len(tiers)} tier(s) held; force bypasses)")
            logger.info("nightly pipeline: %s", detail)
            PassAudit().record(AUDIT_SERVICE, started, True,
                               AUDIT_EXIT_REASON)
            return [], detail
        self._write_state(tiers, redrives=self._redrive_count())
        # The runner's own non-zero exits are read per pass.
        self._failed_by_tier = {}
        outcomes: list[TierOutcome] = []
        aborted: str | None = None
        redrivable = False
        blocked: str | None = None
        for index, tier in enumerate(tiers):
            gate = (StageGate.before(tiers, index, self)
                    if self._request.gates else None)
            if gate is not None:
                try:
                    blocked = gate.pass_through()
                except MonitorOrchestrationError as exc:
                    aborted = f"{gate.stage_tier}: {exc}"
                    redrivable = not isinstance(exc, TierWaitCapError)
                    logger.error("nightly pipeline: chain ABORTED at its "
                                 "stage gate before %s (%s)",
                                 gate.stage_tier, exc)
                    # What the gate had re-run before it raised still
                    # counts (latest outcome + completed mark each).
                    outcomes = self._fold_reruns(gate.reruns, outcomes)
                    outcomes.append(TierOutcome(
                        file=gate.stage_tier, state="failed",
                        detail=f"chain aborted at its stage gate — {exc}"))
                    _fill_not_run(outcomes, tiers[index + 1:],
                                  f"chain aborted at {aborted}")
                    break
                outcomes = self._fold_reruns(gate.reruns, outcomes)
                if blocked is not None:
                    # The stage gate refused: the gated tier and every
                    # tier after it stay unrun — never analysis over
                    # unfinished builds, never strategy over unfinished
                    # analysis.
                    logger.error("nightly pipeline: STAGE GATE blocked %s "
                                 "— %s (it and the tiers after it are not "
                                 "run)", tier, blocked)
                    record_service_error(
                        f"nightly pipeline stage gate: {tier} not "
                        f"started — {blocked}",
                        dedupe_key=f"stage-gate:{tier}",
                        detail={"tier": tier, "gate": gate.prefix,
                                "reason": blocked,
                                "reruns": [
                                    {"tier": o.file, "state": o.state,
                                     "detail": o.detail}
                                    for o in gate.reruns]},
                        service="server_cluster.maintainer")
                    _fill_not_run(outcomes, tiers[index:],
                                  f"stage gate: {blocked}")
                    break
            try:
                outcome = self._run_tier(tier)
            except MonitorOrchestrationError as exc:
                aborted = f"{tier}: {exc}"
                # A wait-cap abort is the one abort the automatic
                # re-drive leaves alone (TierWaitCapError).
                redrivable = not isinstance(exc, TierWaitCapError)
                outcome = TierOutcome(
                    file=tier, state="failed",
                    detail=f"chain aborted — {exc}")
                logger.error("nightly pipeline: chain ABORTED at %s",
                             aborted)
            outcomes.append(outcome)
            if outcome.state == "ok":
                self._mark_completed(tier)
            if aborted is not None:
                _fill_not_run(outcomes, tiers[index + 1:],
                              f"chain aborted at {aborted}")
                break
        detail = self._summary(outcomes)
        ok = (aborted is None and blocked is None
              and not any(o.state == "failed" for o in outcomes))
        self._end_state(outcomes, "aborted" if aborted else "failed",
                        wait_capped=aborted is not None and not redrivable)
        PassAudit().record(AUDIT_SERVICE, started, ok,
                           AUDIT_EXIT_REASON_REDRIVE if self._request.redrive
                           else AUDIT_EXIT_REASON)
        logger.info("nightly pipeline pass: %s", detail)
        # The automatic re-drive is armed by run() once the chain lock
        # is released — its eligibility reads that lock.
        self._redrive_after = aborted if redrivable else None
        if not ok:
            raise RuntimeError(detail)
        return [], detail

    def _resolve_tiers(self) -> list[str]:
        """The pass's tiers — the requested subset kept in CHAIN order,
        or the whole chain. Unknown names fail the pass fast."""
        if not self._request.tiers:
            return list(NIGHTLY_CHAIN)
        requested = set(self._request.tiers)
        unknown = sorted(requested.difference(NIGHTLY_CHAIN))
        if unknown:
            raise ValueError(
                f"unknown tier(s) {unknown} — known: {NIGHTLY_CHAIN}")
        return [tier for tier in NIGHTLY_CHAIN if tier in requested]

    @staticmethod
    def _known_tiers(tiers: list[str], context: str) -> list[str]:
        """State-file tiers filtered to the known chain, chain order —
        a tier RENAMED since the state file was written (the 2026-11-16
        'downloads_seasonally' → 'downloads_quarterly' rename bricked
        that night's resume with a ValueError) must degrade to a
        warning, never block recovery. The manual-run path keeps the
        strict :meth:`_resolve_tiers` typo fail-fast."""
        unknown = [t for t in tiers if t not in NIGHTLY_CHAIN]
        if unknown:
            logger.warning("nightly pipeline: dropping unknown tier(s) "
                           "%s from the %s", unknown, context)
        known = set(tiers)
        return [t for t in NIGHTLY_CHAIN if t in known]

    @staticmethod
    def _is_trading_day() -> bool:
        """Today an A-share trading day? (the CN holiday table read;
        fail-closed like the old sh guard — an unreadable table skips
        the pass, it never unleashes it on a holiday)."""
        try:
            return is_trading_day(datetime.now(CHINA_TZ).date())
        except Exception:  # noqa: BLE001
            logger.exception("trading-day check failed — failing closed")
            return False

    @staticmethod
    def _monitor_unreachable_s() -> float:
        raw = os.environ.get(_MONITOR_UNREACHABLE_ENV)
        if raw is None:
            return _DEFAULT_MONITOR_UNREACHABLE_S
        try:
            return max(0.0, float(raw))
        except ValueError:
            logger.warning("%s=%r unreadable — using %.0f",
                           _MONITOR_UNREACHABLE_ENV, raw,
                           _DEFAULT_MONITOR_UNREACHABLE_S)
            return _DEFAULT_MONITOR_UNREACHABLE_S

    def _run_tier(self, tier: str) -> TierOutcome:
        """Drive one tier: adopt an already-in-flight run of the same
        file (a manual / UI-triggered run — waited out, never raced),
        else start one, then poll it to its exit under the wait cap. A
        run LOST mid-poll (monitor restart wiped its in-memory table)
        is recovered ONCE by re-adopting or re-starting the tier; a
        second loss aborts the chain (the monitor is too unstable to
        trust a completion signal from). A poll the monitor could not
        be REACHED for rides out its restart window
        (``_monitor_unreachable_s``) before it aborts — the chain must
        not die of the very restart the runner treats as routine."""
        tag = self._acquire_run(tier)
        timeout_s = self._tier_timeout_s(tier)
        deadline = time.monotonic() + timeout_s
        lost_once = False
        unreachable_since: float | None = None
        while True:
            try:
                status = self._client.status(tag)
            except RunLostError as exc:
                if lost_once:
                    raise
                lost_once = True
                recovered = self._recover_lost_run(tier, exc)
                if recovered is None:
                    raise
                tag = recovered
                unreachable_since = None
                continue
            except MonitorOrchestrationError as exc:
                if exc.status_code is not None:
                    raise  # the monitor ANSWERED — a definite failure
                # Transport-level: the monitor may be RESTARTING under
                # the supervisor (its run table dies with it — the next
                # successful poll answers 404 and the lost-run recovery
                # takes over). Retry through the window, then abort.
                now = time.monotonic()
                if unreachable_since is None:
                    unreachable_since = now
                    logger.warning(
                        "nightly pipeline: %s status poll cannot reach "
                        "the monitor (%s) — riding out its restart "
                        "window for up to %.0fs", tier, exc,
                        self._monitor_unreachable_s())
                if now - unreachable_since >= self._monitor_unreachable_s():
                    raise
                time.sleep(_TIER_POLL_S)
                continue
            unreachable_since = None
            if status.state != "running":
                break
            if time.monotonic() >= deadline:
                raise TierWaitCapError(
                    f"{tier} still running after "
                    f"{timeout_s:.0f}s wait cap")
            time.sleep(_TIER_POLL_S)
        failed = [s for s in status.steps if s.state == "failed"]
        # What the runner saw a child of this tier EXIT NON-ZERO (a
        # crash, a resource pre-check out of retries, a clean
        # sys.exit(1)) — the stage gates count these as unfinished
        # whatever the audit trail says (it notes "normal" for every
        # clean exit). A step abandoned WITHOUT an exit code (a lost
        # run, an unreachable owner) is not listed: its child may be
        # alive or may have finished on its own — the gate reads that
        # off the heartbeat / audit trail like any other run's.
        self._failed_by_tier[tier] = {
            s.script for s in failed if s.exit_code is not None}
        failed_steps = len(failed)
        if status.state == "failed" or failed_steps:
            # The per-tier failure is a caution too, with the failed step
            # names + exit codes (the pass summary counts only; the
            # runner's own per-step cautions land under each step's
            # service). Deduped per tier — a recurring bad tier bumps
            # one open row (monitor.caution_log, the Cautions tab).
            failed_names = ", ".join(s.script for s in failed)
            record_service_error(
                f"nightly pipeline tier {tier} failed "
                f"({status.state}, {len(failed)} step(s): {failed_names})",
                dedupe_key=f"tier-failed:{tier}",
                detail={
                    "tier": tier,
                    "run_state": status.state,
                    "failed_steps": [
                        {
                            "num": s.num,
                            "script": s.script,
                            "state": s.state,
                            "exit_code": s.exit_code,
                        }
                        for s in failed
                    ],
                },
                service="server_cluster.maintainer",
            )
            logger.warning("nightly pipeline: %s %s (%d step(s) failed)",
                           tier, status.state, failed_steps)
        return TierOutcome(
            file=tier,
            state="ok" if status.state == "done" else "failed",
            failed_steps=failed_steps,
            detail=f"{len(status.steps)} step(s)")

    def _adopt_in_flight(self, file: str) -> str | None:
        """The in-flight run tag for ``file``, if any — the flock-await
        replacement (a same-file run anywhere is waited out here)."""
        for run in self._client.in_flight():
            if run.file == file:
                return run.tag
        return None

    def _in_flight_through_restart_window(self, tier: str) -> str | None:
        """:meth:`_adopt_in_flight` riding out the monitor's restart
        window: a transport-level failure (connection refused while the
        supervisor respawns the monitor) is retried at the poll cadence
        for up to ``_monitor_unreachable_s`` before it propagates — the
        status poll's rule, for the read that OPENS a tier. A definite
        HTTP answer propagates at once."""
        unreachable_since: float | None = None
        while True:
            try:
                return self._adopt_in_flight(tier)
            except MonitorOrchestrationError as exc:
                if exc.status_code is not None:
                    raise
                now = time.monotonic()
                if unreachable_since is None:
                    unreachable_since = now
                    logger.warning(
                        "nightly pipeline: %s in-flight read cannot reach "
                        "the monitor (%s) — riding out its restart window "
                        "for up to %.0fs", tier, exc,
                        self._monitor_unreachable_s())
                if now - unreachable_since >= self._monitor_unreachable_s():
                    raise
                time.sleep(_TIER_POLL_S)

    def _acquire_run(self, tier: str) -> str:
        """Adopt an already-in-flight run of ``tier``'s file, else start
        one — the entry and the lost-run recovery share this contract
        (a 409 on start means somebody raced us to it: adopt theirs). A
        TRANSPORT-level start failure leaves the outcome unknown (the
        POST may be mid-arrangement server-side — 2026-11-25: a 15s
        client timeout aborted the chain while the run started 38s
        later); the in-flight list is watched for the late run before
        the failure stands."""
        tag = self._in_flight_through_restart_window(tier)
        if tag is not None:
            logger.info("nightly pipeline: %s adopting in-flight run %s",
                        tier, tag)
            return tag
        try:
            tag = self._client.start(tier).tag
            logger.info("nightly pipeline: %s started (%s)", tier, tag)
            return tag
        except RunConflictError:
            tag = self._in_flight_through_restart_window(tier)
            if tag is None:
                raise
            logger.info("nightly pipeline: %s adopting in-flight run %s "
                        "(409)", tier, tag)
            return tag
        except MonitorOrchestrationError as exc:
            if exc.status_code is not None:
                raise  # the monitor ANSWERED — a definite failure
            late = self._adopt_late_start(tier, exc)
            if late is None:
                raise
            return late

    def _adopt_late_start(self, tier: str,
                          exc: MonitorOrchestrationError) -> str | None:
        """Resolve an unknown-outcome start: poll the monitor's
        in-flight list for ``_START_ADOPT_GRACE_S`` and adopt the run
        the slow POST starts server-side; None when none appears (the
        caller keeps the failure). In-flight poll failures keep waiting
        — the same restart window that broke the start can blip this
        list."""
        logger.warning("nightly pipeline: %s start outcome unknown (%s) "
                       "— watching for a late-starting run for %.0fs",
                       tier, exc, _START_ADOPT_GRACE_S)
        deadline = time.monotonic() + _START_ADOPT_GRACE_S
        while time.monotonic() < deadline:
            time.sleep(_START_ADOPT_POLL_S)
            try:
                tag = self._adopt_in_flight(tier)
            except MonitorOrchestrationError:
                continue
            if tag is not None:
                logger.info("nightly pipeline: %s adopting late-started "
                            "run %s", tier, tag)
                return tag
        return None

    def _recover_lost_run(self, tier: str,
                          lost: RunLostError) -> str | None:
        """One recovery attempt after the polled run vanished (404 — a
        monitor restart wiped its in-memory run table; the run's child
        processes died with it, or keep running unpolled as orphans the
        409 path below guards against re-racing). Re-adopt the file's
        in-flight run if one exists, else start a fresh one — tiers are
        incremental, so a partial pre-restart pass only re-does missing
        work. Returns the new tag, or None when recovery itself failed
        (caller aborts the chain)."""
        logger.warning("nightly pipeline: %s run lost (%s) — recovering "
                       "by re-adopt/re-start", tier, lost)
        record_service_error(
            f"nightly pipeline tier {tier} run lost by monitor restart "
            f"— recovering once by re-adopt/re-start",
            dedupe_key=f"tier-runlost:{tier}",
            detail={"tier": tier, "lost": str(lost)},
            service="server_cluster.maintainer",
        )
        try:
            return self._acquire_run(tier)
        except MonitorOrchestrationError as exc:
            logger.error("nightly pipeline: %s lost-run recovery failed "
                         "(%s)", tier, exc)
            return None

    @staticmethod
    def _summary(outcomes: list[TierOutcome]) -> str:
        ok_n = sum(1 for o in outcomes if o.state == "ok")
        failed = [o for o in outcomes if o.state == "failed"]
        not_run = [o for o in outcomes if o.state == "not_run"]
        gated = [o.file for o in not_run
                 if o.detail.startswith("stage gate:")]
        aborted_rest = [o.file for o in not_run
                        if not o.detail.startswith("stage gate:")]
        parts = [f"{len(outcomes)} tier(s): {ok_n} ok"]
        if failed:
            parts.append("; failed: " + ", ".join(
                f"{o.file} ({o.failed_steps} step(s))" for o in failed))
        if aborted_rest:
            parts.append("; not run (chain aborted): "
                         + ", ".join(aborted_rest))
        if gated:
            parts.append("; not run (stage gate: the stage before it "
                         "is unfinished): " + ", ".join(gated))
        return "".join(parts)

    @staticmethod
    def _tier_timeout_s(tier: str) -> float:
        raw = os.environ.get(TIER_TIMEOUT_ENV)
        if raw is not None:
            try:
                return float(raw)
            except ValueError:
                logger.warning("%s=%r unreadable — using tier default",
                               TIER_TIMEOUT_ENV, raw)
        return TIER_TIMEOUT_S_OVERRIDES.get(
            tier, float(DEFAULT_TIER_TIMEOUT_S))

    # ------------------------------------------------------------------
    # the recovery surface (operators)
    # ------------------------------------------------------------------

    def last_pass(self) -> PipelineLastPass:
        """The last pass's record + the live running flag. ``exists``
        false after a clean pass (file deleted) or before any pass."""
        running = self._chain_lock.locked()
        record = self._read_state()
        if record is None:
            return PipelineLastPass(running=running, exists=False)
        remaining = [tier for tier in record.tiers
                     if tier not in record.completed]
        return PipelineLastPass(
            running=running, exists=True, date=record.date,
            started_at=record.started_at, ended=record.ended,
            tiers=record.outcomes, remaining=remaining,
            redrives=record.redrives, wait_capped=record.wait_capped)

    def finish_incomplete(self, redrive: bool = False) -> JobResult:
        """Finish the last pass's REMAINING tiers (failed +
        never-reached, chain order; the trading-day gate is off, the
        STAGE GATES apply like in any pass) — the on-demand
        catch-up an operator fires after a failed / aborted /
        interrupted pass, and what the automatic re-drive runs
        (``redrive=True``: the re-drive count carries over)."""
        record = self._read_state()
        if record is None:
            return JobResult(
                job=self.name,
                started_at=datetime.now(timezone.utc),
                duration_s=0.0, ok=True,
                detail="no pass state on disk — nothing to finish")
        remaining = self._known_tiers(
            [tier for tier in record.tiers
             if tier not in record.completed],
            f"{record.date} pass state")
        if not remaining:
            self._clear_state()
            return JobResult(
                job=self.name,
                started_at=datetime.now(timezone.utc),
                duration_s=0.0, ok=True,
                detail=f"pass of {record.date} has no remaining "
                       f"tiers — state cleared")
        logger.info("nightly pipeline: finishing remaining tier(s) of "
                    "the %s pass%s: %s", record.date,
                    " (auto re-drive)" if redrive else "",
                    ", ".join(remaining))
        return self.run(PipelineRunRequest(
            tiers=remaining, force=True, redrive=redrive))

    # ------------------------------------------------------------------
    # pass state (crash resume + the finish worklist)
    # ------------------------------------------------------------------

    def resume_if_incomplete(self) -> None:
        """Startup hook: if the live pass (younger than
        ``_PASS_MAX_AGE_S`` — at any hour, after midnight included) was
        interrupted mid-flight (state file survives with ``ended``
        unset — every normal pass end sets or deletes it), continue it
        from the first incomplete tier on a daemon thread. An ENDED
        pass is not startup's to RESUME — a FAILED one (every tier ran)
        is the step-level machinery's and a wait-capped abort must not
        be retried blind — but an ABORTED one re-drives itself
        (:class:`AbortedPassRedrive` judges the record), which also
        re-arms a re-drive whose settle wait this restart cut short."""
        record = self._read_state()
        if record is None:
            return
        age_s = _pass_age_s(record.started_at)
        if age_s is None or age_s > _PASS_MAX_AGE_S:
            logger.info("nightly pipeline: dropping stale pass state "
                        "from %s", record.date)
            self._clear_state()
            return
        if record.ended is not None:
            if record.ended == "aborted":
                self._redrive.arm("maintainer restart")
            return
        remaining = self._known_tiers(
            [t for t in record.tiers if t not in record.completed],
            f"{record.date} interrupted pass")
        if not remaining:
            self._clear_state()
            return
        logger.info("nightly pipeline: resuming interrupted pass — %d "
                    "tier(s) remain: %s", len(remaining),
                    ", ".join(remaining))
        threading.Thread(
            target=self._resume_pass, args=(remaining,),
            name="cluster-maintainer-pipeline-resume",
            daemon=True).start()

    def _resume_pass(self, remaining: list[str]) -> None:
        try:
            result = self.run(PipelineRunRequest(
                tiers=remaining, force=True))
            logger.info("nightly pipeline resume: %s (ok=%s)",
                        result.detail, result.ok)
        except Exception:  # noqa: BLE001 — the resume thread reports
            logger.exception("nightly pipeline resume failed")  # only

    def _write_state(self, tiers: list[str], redrives: int = 0) -> None:
        self._atomic_write(ChainState(
            date=datetime.now(CHINA_TZ).date().isoformat(),
            started_at=datetime.now(CHINA_TZ).isoformat(),
            tiers=list(tiers), redrives=redrives))

    def _redrive_count(self) -> int:
        """The new pass record's re-drive count: the previous record's
        + 1 when this pass re-drives the live (not stale) aborted pass,
        else 0 — a fresh pass (the nightly fire, a manual run) starts
        over. Judged by the pass's AGE, not the calendar day: a re-drive
        that crosses midnight must not reset the count."""
        if not self._request.redrive:
            return 0
        previous = self._read_state()
        age_s = _pass_age_s(previous.started_at) if previous else None
        if (previous is not None and previous.ended == "aborted"
                and age_s is not None and age_s <= _PASS_MAX_AGE_S):
            return previous.redrives + 1
        return 0

    def _mark_completed(self, file: str) -> None:
        record = self._read_state()
        if record is not None and file not in record.completed:
            record.completed.append(file)
            self._atomic_write(record)

    def _unmark_completed(self, file: str) -> None:
        """A tier that was completed and then failed on a stage gate's
        re-run is no longer done — it goes back on the worklist."""
        record = self._read_state()
        if record is not None and file in record.completed:
            record.completed.remove(file)
            self._atomic_write(record)

    def _end_state(self, outcomes: list[TierOutcome],
                   failed_state: str, wait_capped: bool = False) -> None:
        """A clean pass deletes its record; a pass with failures keeps
        it (outcomes + ended) as the finish endpoint's worklist."""
        record = self._read_state()
        if record is None:
            return
        if not any(o.state != "ok" for o in outcomes):
            self._clear_state()
            return
        record.outcomes = outcomes
        record.ended = failed_state
        record.wait_capped = wait_capped
        self._atomic_write(record)

    def _clear_state(self) -> None:
        try:
            _STATE_FILE.unlink(missing_ok=True)
        except OSError as exc:
            logger.warning("nightly pipeline state clear failed: %s", exc)

    @staticmethod
    def _read_state() -> ChainState | None:
        try:
            return ChainState.model_validate(json.loads(
                _STATE_FILE.read_text(encoding="utf-8")))
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as exc:
            logger.warning("nightly pipeline state unreadable (%s) — "
                           "treating as none", exc)
            return None

    @staticmethod
    def _atomic_write(record: ChainState) -> None:
        try:
            _STATE_DIR.mkdir(parents=True, exist_ok=True)
            _STATE_FILE.write_text(
                json.dumps(record.model_dump(), indent=2) + "\n",
                encoding="utf-8")
        except OSError as exc:
            logger.warning("nightly pipeline state write failed: %s", exc)
