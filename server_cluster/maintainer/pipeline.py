"""server_cluster.maintainer.pipeline — the nightly pipeline chain.

MIGRATED from the sh tier (``main_run.sh`` → ``scripts/<tier>.sh`` →
``scripts/run_steps.sh``, retired 2026-11): the schedule now belongs
to the maintainer — this job is a fire group of its own on the shared
:class:`~server_cluster.maintainer.scheduler.MaintenanceScheduler`
(default 21:00 Asia/Shanghai on every TRADING day — the whole pass
skips on non-trading days. History of the fire time: the sh-guard-
inherited 18:00 start had been kept to stay past the CSIndex quote
sweep's ``EOD_EXPECT_HOUR = 17`` publish gate; it moved to 16:00 on
2026-11-20 by the owner's call, accepting that a sweep started before
17:00 expects the PREVIOUS session — and the 2026-11-16..20 fires then
aborted at the then-6h tier cap (since fixed by the downloads_daily
11h override). Since 2026-11-28 that cost is gone: the sweep step
carries ``not_before "17:00"`` (scripts/orchestration/downloads_daily
.json), so it starts after the gate and expects TODAY's session; the
downloads tier's long pole is then the sweep (2.7-8.5h at the
anti-bot pacing), the builds start when it ends, and the chain still
finishes before the 09:30 open. It moved to 21:00 on 2026-12-04 (the
owner's call): every start is then past the 17:00 gate, the same-night
CSI frontier is unchanged, and the chain runs later into the night.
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

THE NON-DAILY TIERS ARE NOT IN THIS PASS (2026-12-11, user-directed
"non-daily task do not block daily tasks"): the weekly / monthly /
quarterly / semiannual / once downloads, the cadence builds, the
monthly analysis tier and the one-time strategy tier
(:data:`NON_DAILY_CHAIN`) are driven by
:class:`~server_cluster.maintainer.non_daily_tiers.NonDailyTiersJob` in
its own scheduler lane once the daily pass has ended — outside the
chain lock, so the 07:00 daily check and the 07:15 backfill never wait
on an archive crawl, and a non-daily tier's wait cap aborts nothing
daily. This pass runs :data:`DAILY_CHAIN` alone.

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

THE TASK ENGINE (2026-12-13, user-directed "in service config to
consolidate orchestration, every service config orchestration of a
task besides a start time, also has a dependent_prev_task field, that
on all data loaded shall start" — "check daily task downloads must be
of higher priority, for many tasks are dependent on full daily
downloads"): the pass now drives TASKS, not tier files
(:mod:`~server_cluster.maintainer.task_graph` +
:mod:`~server_cluster.maintainer.task_driver` — :meth:`NightlyPipelineJob.
_run_task_chain`). The unit is (tier, service); WHAT must be loaded
before a task starts is its service_config ``dependent_prev_task``
(a service name, a rooted dotted prefix, or a bare tier name — a build
says ``downloads_daily`` for the full daily downloads); the DAILY
DOWNLOADS are the first start band, each task is its own task-level
run on the monitor's runner, and a task another surface holds is left
to it. It replaces the tier-serial loop below, whose failures the
2026-12-08..13 audit trail shows: one outstanding task re-ran its
WHOLE tier, a resumed pass holding the chain lock refused the next
day's fire (no download ran — a permanent hole), and one 8-hour
cloud-LLM build froze every download behind the stage gates.
``MAINTAINER_PIPELINE_TASK_ENGINE=0`` restores the tier-serial loop
(the rollback).

STAGE GATES (2026-11-28; the downloads gate 2026-12-04, user rule "all
builds start from after all daily downloads have finished every biz
date, then analysis is after builds" — "only daily needs to follow the
rule, not for non-daily tasks"): builds start only once the DAILY
downloads are FINISHED — no ``downloads_daily`` service live-running
and none left in the to-run queue; the non-daily download tiers hold
nothing — analysis only once every DAILY ``builds.*`` service is
(``builds_daily`` and the news tier's ``builds.text.*`` steps), and
strategy only once every ``analysis_daily`` step is (daily tasks only:
a cadence build or the monthly analysis tier holds nothing); the same
two sections
the Monitor UI's Orchestration board shows. The chain is serial, so its
own tiers already order themselves; the gate (:class:`StageGate`)
closes what that did not cover: a tier whose step FAILED (the chain
used to walk on into the next stage) and services running or queued
outside the pass. It waits out live-running services, re-runs the
chain tiers that still hold a queued service (at most twice), and
otherwise refuses to start the stage — the gated tier and everything
after it stay unrun and the pass ends failed with a caution. The
downloads gate judges the daily tier's services only, and never a
resident (the always-live stream pollers carry ``downloads.`` names and
never finish — :data:`STAGE_GATES`). ``{"gates": false}`` on a manual
run bypasses the gates.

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
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from _common._holidays_and_weekdays import is_trading_day
from _common.caution_log import record_service_error
from _common.db_commons import get_db_connection_async
from _common.internal_request import InternalRequestError, request_json
from _common.labels import ORCHESTRATION_PLAN_STATE_CODE
from _common.service_heartbeat import is_resident_for, start_time_in_config
from _common.sql_views import render_sql_view
from server_cluster.maintainer.bring_up import monitor_base_url
from server_cluster.maintainer.jobs import (JobResult, MaintenanceJob,
                                            MissedFireGuard, PassAudit)
from server_cluster.maintainer.stage_completeness import (
    StageCompletenessReader, StageGapOutcome, expected_sessions)
from server_cluster.maintainer.task_graph import TaskGraph

logger = logging.getLogger(__name__)

CHINA_TZ = ZoneInfo("Asia/Shanghai")

# The fire time (China local) and the audit trail constants. The 21:00
# fire (2026-12-04, the owner's call "if it starts by fixed time, let it
# be 21:00") is past the CSIndex sweep's 17:00 publish gate, so the
# sweep starts at once and still expects TODAY's session; the long pole
# then ends 23:40-05:30 at the observed 2.7-8.5h sweep and the chain's
# tail can press the 09:30 open on the heaviest nights.
DEFAULT_FIRE_AT = "21:00"
FIRE_AT_ENV = "MAINTAINER_PIPELINE_AT"
TIER_TIMEOUT_ENV = "MAINTAINER_PIPELINE_TIER_TIMEOUT_S"
DEFAULT_TIER_TIMEOUT_S = 6 * 3600
# Per-tier wait-cap overrides, seconds. downloads_daily carries the
# CSIndex full-universe sweep (~510 codes at the deliberate anti-bot
# pacing — ~8.5h observed 2026-11-17..20, plus the other steps), which
# the 6h default can NEVER fit: every 2026-11-16..20 chain aborted at
# the cap with builds/analysis never reached. 11h from the 21:00 fire
# (2026-12-04; from the earlier 16:00 fire the sweep waited out its
# 17:00 gate first) leaves the tier done by ~08:00 at the worst
# observed sweep; the chain's tail can press the 09:30 open on the
# heaviest nights. The env override (testing) wins over both.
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
    # the tier's slot (after the daily builds and the non-daily download
    # tiers) is still before the 09:30 open.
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
    # is waited out instead of aborting the pass. The price: a tier that
    # runs past the NEXT fire makes that fire's pass refuse itself (one chain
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

# The give-way park budget — TOTAL time a tier may sit with every live
# step in waiting_priority (the orchestrator's own priority give-way
# holding the tier for a strictly higher-priority run) without any of
# it counting against the tier's wait cap. 2026-12-12: the Saturday
# 20:00 downloads_weekend PE sweep (P160) SIGKILLed news_daily's last
# builds.text step 5.5h in and parked the tier; the park burned the
# tier's 12h cap and the chain ABORTED at 22:13 — THREE MINUTES before
# the board cleared (22:16), taking that night's analysis_daily +
# strategy_daily with it. The park is not the tier's runtime: the cap
# clock now only ticks while a step is actually live. Still bounded
# (a stuck priority board must not wedge the chain — it also blocks
# the next fire's pass): 6h covers the heaviest observed weekend sweep
# give-ways with headroom. Env-overridable.
_PARKED_WAIT_CAP_ENV = "MAINTAINER_PIPELINE_PARKED_WAIT_CAP_S"
_DEFAULT_PARKED_WAIT_CAP_S = 6.0 * 3600.0

# THE TASK ENGINE switch (2026-12-13). Default ON: the nightly pass
# drives TASKS through their service_config ``dependent_prev_task``
# graph (server_cluster/maintainer/task_driver.py — the daily downloads
# first, a task when all the data it depends on is loaded, each task
# its own task-level run on the monitor's runner). "0" restores the
# tier-serial loop the engine replaced (whole tier files in chain
# order behind the stage gates) — the rollback, not a second mode to
# grow: the failures the engine closes are the tier-serial loop's (one
# outstanding task re-running its whole tier; a resumed pass refusing
# the next day's fire; one slow build freezing every download).
_TASK_ENGINE_ENV = "MAINTAINER_PIPELINE_TASK_ENGINE"

_STATE_DIR = Path(__file__).resolve().parents[1] / "_state"
_STATE_FILE = _STATE_DIR / "nightly_pipeline.json"

# The tier files (read here only for their step scripts — the stage
# gate maps a still-queued service back to the tier that holds it).
_ORCHESTRATION_DIR = Path(__file__).resolve().parents[2] / "scripts" / \
    "orchestration"


class StageGateSpec(BaseModel):
    """One stage gate's rule — which services of the stage BEFORE the
    gated stage must be finished before it may start.

    ``prefix`` reads those services off the stage_unfinished sql view
    (every service under the name prefix). ``tiers`` narrows the gate to
    the step scripts of those chain tiers under the prefix; empty means
    every service the prefix matches. The DAILY rule binds DAILY tasks
    only (user, 2026-12-04: "only daily needs to follow the rule, not
    for non-daily tasks"; 2026-12-11: "non-daily task do not block
    daily tasks"), so EVERY gate names the daily tier of the stage
    before it alone: builds wait for ``downloads_daily`` only — the
    weekly / monthly / quarterly / semiannual / once downloads never
    hold the builds, nor the Saturday-only weekend tier
    (``downloads.stock.sse.pe``), the news tier's crawls (which run
    AFTER the builds by design, 2026-11-28), or an archive crawl running
    for days beside the chain; analysis waits for the DAILY builds only
    — ``builds_daily`` and the news tier's ``builds.text.*`` steps
    (analysis reads text.news) — never a cadence build; strategy for
    ``analysis_daily`` only.

    ``data_session_lag`` steps the DATA phase's expected (session,
    prev) pair back that many closed sessions: the builds gate reads
    1 — its downloads-stage items read the bars tables that the GATED
    builds tier itself loads (downloads fetch files; basic_stats rows
    land in builds_daily, after the gate), so the latest closed
    session's rows are structurally absent at the 21:00 fire and
    judging them there is a guaranteed nightly false gap (observed
    every night since the data phase landed 2026-12-09: a no-op
    downloads re-run + a recurring caution). lag=1 demands everything
    through the session the COMPLETED passes hold — a real gap there
    (a previous night's abort) still re-runs the fetch usefully; the
    07:00 daily check keeps judging the latest closed session, by
    which the overnight chain's builds have landed it."""

    prefix: str
    tiers: tuple[str, ...] = ()
    data_session_lag: int = 0


# THE STAGE GATES — the gated stage (its tier files' name prefix) and
# the services that must be FINISHED before that stage's first tier may
# start in a pass: builds never start while a DAILY download is
# live-running or still in the to-run queue (user rule, 2026-12-04: "all
# builds start from after all daily downloads have finished every biz
# date, then analysis is after builds" — daily tasks only: the
# non-daily download tiers hold nothing), analysis never while a DAILY
# build is, strategy never while a DAILY analysis step is (user rule,
# 2026-11-28; daily-only 2026-12-11). The non-daily tiers are not part
# of the nightly pass at all — :class:`~server_cluster.maintainer.
# non_daily_tiers.NonDailyTiersJob` drives them in their own lane after
# the daily pass, never holding the chain lock the daily jobs wait on.
# A "finished" stage is judged by the Monitor UI's Orchestration board's
# own two active sections (StageGate / the stage_unfinished sql view).
# RESIDENTS never count in any gate: an always-live service has no
# "finished" (the stream pollers — ``downloads.stream.*.price`` also
# ride downloads_daily as its --options-eod step — beat around the clock;
# a gate that read them would hold the builds every night).
STAGE_GATES: dict[str, StageGateSpec] = {
    # data_session_lag=1: the gate's data phase judges the bars
    # through the PREVIOUS session — the gated builds tier is the
    # first loader of the latest closed session's rows (see the spec).
    "builds": StageGateSpec(prefix="downloads.", tiers=("downloads_daily",),
                            data_session_lag=1),
    # Every DAILY tier before analysis that carries `builds.*` services:
    # builds_daily and the news tier's builds.text.* steps (analysis
    # reads text.news — an unfinished news build still holds it).
    "analysis": StageGateSpec(prefix="builds.",
                              tiers=("builds_daily", "news_daily")),
    "strategy": StageGateSpec(prefix="analysis.", tiers=("analysis_daily",)),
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

# The canonical chain — tier file stems under scripts/orchestration/, in
# run order (the display mirrors: the Express API's TIER_RUN_ORDER,
# scripts/orchestration/README.md). Since 2026-12-11 (user-directed
# "non-daily task do not block daily tasks") it is TWO passes on TWO
# scheduler lanes: the nightly job runs the DAILY tiers under its chain
# lock, and the NON-DAILY tiers follow in their own lane
# (server_cluster/maintainer/non_daily_tiers.py — NonDailyTiersJob),
# never holding that lock. Until then they sat in ONE serial pass
# between the daily builds and the daily news / analysis / strategy
# tiers: the 2026-12-10 downloads_once outlived its 6h wait cap at
# 07:47, the chain aborted on it, that night's analysis and strategy
# tiers never ran, and the 07:00 daily check and the 07:15 backfill
# waited behind it. Both passes are trading-day gated; the tiers' own
# incremental guards make off-cadence runs no-ops (monthly tasks refresh
# on the 1st, quarterly one week after the quarter start — the
# arrangement's quarterly boundary), so nothing else needs a per-tier
# gate.
DAILY_CHAIN: list[str] = [
    # monitoring first — alert-only (replica lag, WAL pinning) and
    # never blocks the scheduled work
    "monitoring_occasionally",
    "downloads_daily",
    # THE DAILY BUILDS start right after THE DAILY DOWNLOADS (user rule,
    # 2026-12-04: "all builds start from after all daily downloads have
    # finished every biz date" — "only daily needs to follow the rule,
    # not for non-daily tasks"). Whatever a non-daily downloader feeds a
    # daily build lands for the next night's incremental run.
    "builds_daily",
    # the news tier (2026-11-28): the zhihu / gov news crawls and the
    # text build that loads them — after the daily builds (nothing there
    # reads them, so a slow crawl no longer holds the builds) and before
    # analysis (whose news steps read text.news)
    "news_daily",
    "analysis_daily",
    # (the FORMER analysis_weekly tier — the hindsight-oracle pipeline
    # — moved INTO analysis_daily as step 13, 2026-11-21: the daily
    # incremental diffs the oracle table; its WEEKLY_GATE_DAYS gate
    # retired with the tier. The tier NAME is reused since 2026-12-13
    # for the weekly holiday / weekend study — see the entry further
    # down, before analysis_monthly)
    # the nightly singleton strategy (all-families portfolio on the
    # naive weight matrix) runs AFTER the analysis tiers that produce
    # its signal history
    "strategy_daily",
    # (the weekly Train Model — the former strategy_weekend tier, which
    # rode every pass on the arranger's 7-day calendar rule — moved to
    # the Saturday-night strategy_weekend tier 2026-12-01, driven by the
    # maintainer's strategy_weekend job. That step was REMOVED
    # 2026-12-10 — Train Model is UI-triggered only and trains the
    # weight matrix for one security; the weekend job now drives the
    # plain incremental catch-up run, and the universe-wide incremental
    # run here picks a shipped matrix up as a NEW run.)
]

# The NON-DAILY tiers of the canonical chain — NonDailyTiersJob's pass,
# in the relative order they kept inside the old single chain. They
# start once the daily pass has ended (the job's handover hold) and
# hold nothing daily: whatever they feed a daily tier lands on the next
# night's incremental run.
NON_DAILY_CHAIN: list[str] = [
    # the NON-DAILY downloads ride after the daily builds and before the
    # cadence builds that consume them; each is a no-op off its cadence
    # (the weekly CSIndex PE step's own WEEKLY_GATE_DAYS gate in
    # downloads.index.csindex.pe; monthly tasks refresh on the 1st,
    # quarterly one week after the quarter start — the arrangement's
    # quarterly boundary). (The SSE stock PE anchor crawl left the weekly
    # tier 2026-11-30 — it is the Saturday-night downloads_weekend tier
    # now, driven by the maintainer's weekend_downloads job, since the
    # trading-day-only chain cannot fire a weekend cadence.)
    "downloads_weekly",
    "downloads_monthly",
    "downloads_quarterly",
    "downloads_semiannually",
    "downloads_once",
    "builds_semiannually",
    "builds_once",
    # monthly importance ranks run AFTER the daily/once builds whose
    # turnover outputs feed them (the build's monthly guard makes
    # non-first runs of the month a no-op)
    "builds_monthly",
    # the WEEKLY holiday / weekend study (2026-12-13, user-directed):
    # how the market trades around its closures — every closure
    # categorized weekend / short holiday / long holiday (5+ closed
    # sessions, or two holiday closures bridged by fewer than 5
    # sessions), each session's position against the next holiday, and
    # per run scope the cross-section's return / turnover per session.
    # The arrangement's calendar-weekly boundary makes it due 7 days
    # after its last normal exit (the first trading night at/after
    # re-drives it); its two steps are the index universe and the
    # important stocks.
    "analysis_weekly",
    # the MONTHLY premium-curve rules review (2026-12-08): the
    # equity-bond / bond-equity premium valuation curves' review +
    # history-performance pass — the arrangement's calendar-monthly
    # boundary makes it due on the 1st (the first trading night at/after
    # re-drives it), and its rules-fingerprint gate makes the pass
    # --force (rules adjusted since last month) or plain incremental.
    # After analysis_daily: its sources (analysis.pe, builds.bond) are
    # done by then.
    "analysis_monthly",
    # the one-time strategy backtest — after the tiers whose history it
    # reads
    "strategy_once",
]

# The whole canonical order — the daily pass's tiers, then the non-daily
# ones: the name validation of a manual run's ``tiers`` and the order a
# pass record's remaining tiers resume / finish in (daily first, so a
# record written by the former single chain runs its daily tiers before
# any non-daily one).
NIGHTLY_CHAIN: list[str] = DAILY_CHAIN + NON_DAILY_CHAIN


class PipelineRunRequest(BaseModel):
    """A chain pass's scope — the manual-run body; the scheduled fire
    uses the default (the DAILY chain, gates on)."""

    tiers: list[str] = Field(default_factory=list, description="Tier "
                             "files to run (kept in CHAIN order however "
                             "listed); empty = the DAILY chain — the "
                             "non-daily tiers are the non_daily_tiers "
                             "job's.")
    force: bool = Field(default=False, description="Bypass the "
                        "trading-day gate (the old FORCE_DOWNLOADS=1).")
    redrive: bool = Field(default=False, description="This pass re-drives "
                          "an ABORTED pass (AbortedPassRedrive / "
                          "finish_incomplete): it carries the re-drive "
                          "count over and audits under its own reason.")
    gates: bool = Field(default=True, description="Honor the STAGE GATES: "
                        "builds start only once the daily downloads are "
                        "finished (none live-running, none in the to-run "
                        "queue — the non-daily download tiers hold "
                        "nothing), analysis only once the daily builds "
                        "are, strategy only once the daily analysis is. "
                        "False bypasses "
                        "them — a deliberate manual re-run's escape "
                        "hatch.")
    resuming: bool = Field(default=False, description="Resuming an "
                           "interrupted pass on startup — preserves the "
                           "original pass state's date/started_at/tiers/"
                           "completed/outcomes and attributes the audit "
                           "row to the original pass start so a late "
                           "resume never masks the next day's 21:00 fire.")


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
    """One in-flight orchestration run (the monitor's adoption view).
    ``scope`` tells a WHOLE-TIER run from a task-level one: only the
    former stands for the tier and is ever adopted as "the tier ran"."""

    tag: str
    file: str
    scope: str = Field(default="tier", description="tier | tasks")
    services: list[str] = Field(default_factory=list, description=(
        "The step scripts a task-level run holds (empty on a whole-tier "
        "run)."))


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
              force: bool = False,
              only_services: list[str] | None = None,
              group: str | None = None) -> TierRunAccepted:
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
        cadence, so the calendar boundary must not skip its steps).

        ``only_services`` makes it a TASK-level run — only the tier's
        steps of those services, the one the dependency-driven task
        driver posts per ready task (the driver arranges separately
        through :meth:`arrange`, so it passes ``arrange=False``);
        ``group`` is its drive group."""
        doc = self._request("POST", "/orchestration/run",
                            {"file": file, "arrange": arrange,
                             "force": force,
                             "only_services": list(only_services or ()),
                             "group": group},
                            timeout_s=_START_TIMEOUT_S)
        return TierRunAccepted.model_validate(doc)

    def arrange(self, tiers: list[str]) -> dict:
        """One arrangement pass over ``tiers`` — the run path's arrange
        side on its own (POST /arrangement/refresh): upsert every step
        service's run / don't-run verdict without starting anything.
        The dependency-driven task driver refreshes the verdicts as its
        tasks exit (a dependent's verdict must see the data its
        dependency just loaded: csv_present / db_missing flip)."""
        return self._request("POST", "/arrangement/refresh",
                             {"tiers": list(tiers)},
                             timeout_s=_START_TIMEOUT_S)

    def supports_task_runs(self) -> bool:
        """Whether the monitor's runner serves TASK-level runs — read off
        the in-flight face's ``task_runs`` flag. False when the monitor
        is still on the runner before 2026-12-13 (the flag is absent):
        that one ignores ``only_services`` and would start a WHOLE tier
        per task, so the task driver refuses to drive until the monitor
        has restarted onto the task-level runner."""
        try:
            doc = self._request("GET", "/orchestration/in-flight")
        except RunLostError:
            return False
        return bool(isinstance(doc, dict) and doc.get("task_runs"))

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


LOST_RUN = "lost"
"""The run state :class:`RunPoller` reports for a run LOST under the
poll whose recovery found it gone (the caller reads the outcome off
the board — the task driver's lost task-run)."""


class LostRunVerdict(BaseModel):
    """What the recovery of a LOST run decided: ``tag`` — a new run to
    keep polling (the tier was re-adopted or re-started), or ``gone``
    — the run and its child are gone and the outcome is read elsewhere
    (the task driver waits the child's heartbeat out and lets the next
    board reading decide). An empty verdict re-raises the loss."""

    tag: str | None = None
    gone: bool = False


class RunPoller:
    """One run's status poll — the lost-run and unreachable-monitor
    handling of the tier loop, as a per-run object so SEVERAL runs can
    be polled side by side (the dependency-driven task driver holds one
    task-run per ready task).

    :meth:`poll` answers None while the run is still going (the caller
    sleeps a tick), the final :class:`TierRunStatus` once it exited.
    It raises on what the old loop raised on: a run lost TWICE, a
    monitor unreachable past its restart window, a wait cap. The wait
    cap is TWO clocks (2026-12-12): the RUN budget ticks only while a
    step of the run is actually live, and time the orchestrator itself
    PARKED the run for (every live step in ``waiting_priority`` — the
    priority give-way) burns the separate parked budget — a give-way
    park is not the run's runtime and must not decide its cap."""

    def __init__(self, job: "NightlyPipelineJob", tier: str, label: str,
                 tag: str,
                 recover: Callable[[RunLostError], LostRunVerdict]) -> None:
        self._job = job
        self._tier = tier
        self._label = label
        self.tag = tag
        self._recover = recover
        timeout_s = job._tier_timeout_s(tier)
        self._timeout_s = timeout_s
        self.run_budget_s = timeout_s
        self.parked_budget_s = job._parked_wait_cap_s()
        self._last_tick = time.monotonic()
        self._started = self._last_tick
        self._lost_once = False
        self._unreachable_since: float | None = None

    @property
    def elapsed_s(self) -> float:
        """Seconds since the poll began (or since its last recovery)."""
        return time.monotonic() - self._started

    def poll(self) -> TierRunStatus | None:
        """One status poll (see the class docstring for the contract)."""
        while True:
            try:
                status = self._job._client.status(self.tag)
            except RunLostError as exc:
                if self._lost_once:
                    raise
                self._lost_once = True
                verdict = self._recover(exc)
                if verdict.gone:
                    return TierRunStatus(tag=self.tag, file=self._tier,
                                         state=LOST_RUN, steps=[])
                if verdict.tag is None:
                    raise  # the recovery failed — the loss stands
                self.tag = verdict.tag
                self._unreachable_since = None
                self._last_tick = time.monotonic()  # recovery took its
                self._started = self._last_tick     # own time — budgets
                return None                         # start over
            except MonitorOrchestrationError as exc:
                if exc.status_code is not None:
                    raise  # the monitor ANSWERED — a definite failure
                # Transport-level: the monitor may be RESTARTING under
                # the supervisor (its run table dies with it — the next
                # successful poll answers 404 and the lost-run recovery
                # takes over). Retry through the window, then abort.
                now = time.monotonic()
                if self._unreachable_since is None:
                    self._unreachable_since = now
                    logger.warning(
                        "%s: %s status poll cannot reach the monitor "
                        "(%s) — riding out its restart window for up "
                        "to %.0fs", self._label, self._tier, exc,
                        self._job._monitor_unreachable_s())
                if (now - self._unreachable_since
                        >= self._job._monitor_unreachable_s()):
                    raise
                return None
            self._unreachable_since = None
            if status.state != "running":
                return status
            now = time.monotonic()
            tick = now - self._last_tick
            self._last_tick = now
            parked = self._job._all_live_steps_parked(status)
            if parked:
                self.parked_budget_s -= tick
            else:
                self.run_budget_s -= tick
            if self.run_budget_s <= 0.0:
                raise TierWaitCapError(
                    f"{self._tier} still running after "
                    f"{self._timeout_s:.0f}s wait cap")
            if self.parked_budget_s <= 0.0:
                raise TierWaitCapError(
                    f"{self._tier} parked in waiting_priority for over "
                    f"{self._job._parked_wait_cap_s():.0f}s (priority "
                    f"give-way never cleared)")
            return None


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


def trading_day_at(fire_at: datetime | None) -> bool:
    """Is the China date of ``fire_at`` (the queued fire instant — None
    = now) an A-share trading day? A fire delayed past midnight is
    judged on its own date, so a Friday 21:00 fire starting at Saturday
    00:10 still runs Friday's pass. Fails CLOSED on an unreadable
    holiday table. The nightly chain pass and the non-daily tiers pass
    share it."""
    target_day = (fire_at.astimezone(CHINA_TZ).date()
                  if fire_at is not None
                  else datetime.now(CHINA_TZ).date())
    try:
        return is_trading_day(target_day)
    except Exception:  # noqa: BLE001
        logger.exception("trading-day check failed — failing closed")
        return False


def tier_scripts(tier: str) -> list[str]:
    """A tier file's step scripts, in step order — read straight off
    scripts/orchestration/ (the stage gate maps a still-queued service
    back to the tier that holds it; the proactive queue driver reads the
    tier's daily start_times off the same list). An unreadable file is
    no scripts; the gate then reports the services as held by no
    tier."""
    try:
        doc = json.loads((_ORCHESTRATION_DIR / f"{tier}.json").read_text(
            encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [str(step.get("script")) for step in doc.values()
            if isinstance(step, dict)]


def _chain_tier_services(tiers: tuple[str, ...],
                         prefix: str) -> frozenset[str]:
    """The step scripts of the given chain ``tiers`` under ``prefix`` —
    what a tier-scoped stage gate judges (:class:`StageGateSpec`) in
    place of every service the prefix names. Every stage gate names the
    DAILY tier of the stage before it alone (user-directed 2026-12-11
    "non-daily task do not block daily tasks"): the non-daily download
    tiers, the archive backfills, the cadence builds and the off-chain
    weekend tier hold nothing."""
    return frozenset(
        script for tier in tiers for script in tier_scripts(tier)
        if script.startswith(prefix))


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
    (:data:`STAGE_GATES`: before builds — the daily downloads; before
    analysis — every ``builds.*`` service; before strategy — every
    ``analysis.*`` one). A stage is FINISHED when no
    service of it is live-running, none sits in the Monitor UI's
    Orchestration board's To-run queue, and none exited non-zero in
    this pass's own runs (the audit trail notes "normal" for every
    CLEAN exit, a ``sys.exit(1)`` included, which would take such a
    step out of the queue — the runner's own verdict closes that). The
    chain's tiers are serial, so its own earlier stages have ended by
    the time it gets here — the gate closes the gaps that let a stage
    start over an unfinished one: a tier whose step FAILED (the chain
    walked on), and services running or queued outside the pass (a
    manual run, an orphaned child, a tier an earlier aborted pass never
    reached). What a gate holds on is :meth:`_judges` — residents
    never, and under a tier-scoped rule the named chain tiers'
    services only (the downloads gate judges the daily tier alone).

    :meth:`pass_through` waits out live-running services (another
    run's children), CLEARS the queue itself — the chain tiers before
    the gate that still hold an unfinished service are re-run
    (arranged, so only the still-due steps spawn; a service the
    arrangement holds as done although it exited non-zero cannot be
    re-run that way and stays unfinished), at most ``RERUN_ROUNDS``
    rounds — and when the stage is still unfinished after that, BLOCKS
    it: the gated tier and every tier after it are not run and the
    pass ends failed with a caution. Never builds over unfinished
    downloads, never analysis over unfinished builds, never strategy
    over unfinished analysis.
    """

    RERUN_ROUNDS = 2
    _POLL_S = 30.0
    # The data phase's re-run rounds (one — the arranged drive repairs
    # missing DATES via the pre-checks; a missing-CODE gap mostly
    # cannot spawn (the session reads present) and its repair stays
    # with backfill_latest's purge + force path — a purge never runs
    # inside the nightly chain).
    DATA_RERUN_ROUNDS = 1

    def __init__(self, job: "NightlyPipelineJob", stage_tier: str,
                 spec: StageGateSpec) -> None:
        self._job = job
        self.stage_tier = stage_tier
        self.spec = spec
        self.prefix = spec.prefix
        self._reader = StageUnfinishedReader()
        # What the gate holds on: under a tier-scoped rule the services
        # of the named chain tiers (None = every service under the
        # prefix), residents never.
        self._scoped_services: frozenset[str] | None = (
            _chain_tier_services(spec.tiers, spec.prefix)
            if spec.tiers else None)
        # The outcomes of the tiers re-run to clear the stage — kept on
        # the gate so the caller still has them when a re-run raises.
        self.reruns: list[TierOutcome] = []
        # The data phase's persistent gaps (the StageGapOutcomes that
        # stayed after the in-queue repair round) — the caller folds
        # them into the pass summary; never a block.
        self.data_gaps: list[StageGapOutcome] = []

    def _judges(self, service: str) -> bool:
        """Whether an unfinished ``service`` holds this gate: never a
        resident (always live — it has no "finished"), and under a
        tier-scoped rule only a service of the named chain tiers."""
        if is_resident_for(service):
            return False
        return (self._scoped_services is None
                or service in self._scoped_services)

    @classmethod
    def before(cls, tiers: list[str], index: int,
               job: "NightlyPipelineJob") -> "StageGate | None":
        """The gate standing before ``tiers[index]`` — None unless that
        tier is the pass's FIRST tier of a gated stage."""
        tier = tiers[index]
        for stage, spec in STAGE_GATES.items():
            if (tier.startswith(f"{stage}_") and not any(
                    t.startswith(f"{stage}_") for t in tiers[:index])):
                return cls(job, tier, spec)
        return None

    def pass_through(self) -> str | None:
        """None when the stage may start; else why it is blocked. The
        tiers re-run along the way are in :attr:`reruns`."""
        rounds = 0
        live_since: float | None = None
        announced: tuple[str, ...] = ()
        while True:
            unfinished = [u for u in self._reader.read(self.prefix)
                          if self._judges(u.service)]
            live = tuple(u.service for u in unfinished if u.running)
            # Unfinished = the board's to-run queue PLUS what the runner
            # itself saw exit non-zero in this pass.
            queued = sorted(
                {u.service for u in unfinished if u.queued}
                | {service
                   for service in self._job.stage_failures(self.prefix)
                   if self._judges(service)})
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
                # The DATA phase (2026-12-09, user-directed: the
                # maintainer checks missing dates and missing codes of
                # the upstream stage when its builds/downloads are to
                # run in queue): the services finished — now the rows.
                # Gaps re-run the owning tiers in-queue (one round);
                # persistent gaps proceed with a caution — data gaps
                # never block a tier (a source-side hole must not wedge
                # the chain; backfill_latest's purge + force remains
                # the missing-code repair net at 07:15).
                self._check_data()
                if not self.data_gaps:
                    logger.info("nightly pipeline: stage gate before %s "
                                "— %s* finished, the stage may start",
                                self.stage_tier, self.prefix)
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
                if wanted.intersection(tier_scripts(tier))]

    # ------------------------------------------------------------------
    # the data phase — the upstream stage's missing dates / missing codes
    # ------------------------------------------------------------------

    def read_data_stage(self) -> list[StageGapOutcome]:
        """The DATA phase's one reading: every stage-completeness item
        of the upstream stage over the expected (session, prev) pair
        the spec names (``data_session_lag``). Raises on a failed
        read — the callers own the fail-open."""
        stage = self.prefix.rstrip(".")
        # The spec's session lag (the builds gate reads one session
        # back — its items' loader is the gated tier itself; see
        # StageGateSpec.data_session_lag).
        sessions = expected_sessions(lag=self.spec.data_session_lag)
        # read_sync returns the PersistedReading model — iterate its
        # .outcomes, never the model (pydantic v2 iteration yields
        # (field_name, value) tuples: the 2026-12-10 00:30 crash,
        # 'tuple' object has no attribute 'has_gaps').
        return list(StageCompletenessReader().read_sync(
            stage, sessions=sessions).outcomes)

    def read_data_stage_fail_open(self) -> list[StageGapOutcome] | None:
        """:meth:`read_data_stage` FAILING OPEN: a failed read is
        logged AND put on the caution trail and answers None — the gate
        that relied on it then lets its stage start unread (a gate must
        never deadlock the chain on its own read, but it must not pass
        silently either)."""
        stage = self.prefix.rstrip(".")
        try:
            return self.read_data_stage()
        except Exception as exc:  # noqa: BLE001 — fail open + caution
            logger.exception("nightly pipeline: stage gate data phase "
                             "read failed for %r — the stage starts "
                             "unread", stage)
            record_service_error(
                f"nightly pipeline stage gate data phase read failed "
                f"({stage}) — its gate let the stage start unread",
                dedupe_key=f"stage-gate-data-read:{stage}",
                detail={"stage": stage, "error": repr(exc)},
                service="server_cluster.maintainer", severity="warning")
            return None

    @staticmethod
    def gap_items(outcomes: list[StageGapOutcome]
                  ) -> list[StageGapOutcome]:
        """The reading's gap items."""
        return [o for o in outcomes if o.has_gaps]

    def tiers_holding_data(self, gaps: list[StageGapOutcome]) -> list[str]:
        """The chain tiers BEFORE the gated tier that own one of the
        gapped items, in chain order (an item's ``tier`` field — the
        run that fills its gaps). A gated tier outside the canonical
        chain holds nothing."""
        wanted = {o.tier for o in gaps}
        try:
            before = NIGHTLY_CHAIN[:NIGHTLY_CHAIN.index(self.stage_tier)]
        except ValueError:
            return []
        return [tier for tier in before if tier in wanted]

    def note_data_gaps(self, gaps: list[StageGapOutcome]) -> None:
        """Gaps that PERSIST after the in-queue repair round: a warning
        caution names them and the pass PROCEEDS — never a data block
        (the missing-code repair net is backfill_latest's purge + force
        at 07:15, never a purge inside the nightly chain)."""
        stage = self.prefix.rstrip(".")
        logger.warning(
            "nightly pipeline: stage gate before %s — %s data gaps "
            "persist, the stage PROCEEDS (never a data block): %s",
            self.stage_tier, stage,
            ", ".join(f"{o.item} ({o.missing_dates} date(s), "
                      f"{o.missing_codes} code(s))" for o in gaps))
        record_service_error(
            f"nightly pipeline stage gate: {stage} data gaps persist "
            f"before {self.stage_tier} (the stage proceeds)",
            dedupe_key=f"stage-gate-data:{stage}",
            detail={
                "stage": stage,
                "rerun_tiers": [o.file for o in self.reruns],
                "gaps": [
                    {"item": o.item, "tier": o.tier,
                     "missing_dates": o.missing_dates,
                     "missing_codes": o.missing_codes,
                     "sample": o.sample}
                    for o in gaps],
            },
            service="server_cluster.maintainer", severity="warning")

    def _check_data(self) -> None:
        """The gate's data phase (``self.data_gaps`` carries the
        persistent gaps after this): read the upstream stage's
        stage-completeness items; gap items re-run their owning chain
        tiers IN QUEUE (one round — the arranged drive repairs missing
        DATES via the pre-checks), then the reading repeats; gaps that
        persist log a warning caution and the pass PROCEEDS (a data
        gap never blocks a tier — the missing-code repair net is
        backfill_latest's purge + force at 07:15, never a purge inside
        the nightly chain). A failed read fails open + cautions (the
        StageUnfinishedReader rule — the gate must never deadlock the
        chain on its own read)."""
        stage = self.prefix.rstrip(".")
        outcomes = self.read_data_stage_fail_open()
        if outcomes is None:
            return
        self.data_gaps = self.gap_items(outcomes)
        if not self.data_gaps:
            logger.info("nightly pipeline: stage gate before %s — %s "
                        "data complete (%d item(s))", self.stage_tier,
                        stage, len(outcomes))
            return
        for _ in range(self.DATA_RERUN_ROUNDS):
            tiers = self.tiers_holding_data(self.data_gaps)
            if not tiers:
                logger.warning(
                    "nightly pipeline: stage gate before %s — %s data "
                    "gaps but no chain tier before it owns them: %s",
                    self.stage_tier, stage,
                    ", ".join(o.item for o in self.data_gaps))
                break
            logger.warning(
                "nightly pipeline: stage gate before %s — %s data gaps "
                "(%s): re-running %s in-queue (round %d/%d)",
                self.stage_tier, stage,
                ", ".join(f"{o.item}"
                          f" ({o.missing_dates} date(s),"
                          f" {o.missing_codes} code(s))"
                          for o in self.data_gaps),
                ", ".join(tiers), _ + 1, self.DATA_RERUN_ROUNDS)
            for tier in tiers:
                # An orchestration failure here aborts the chain like
                # any tier's (the caller catches it; the outcome stays
                # on this gate via self.reruns).
                self.reruns.append(self._job._run_tier(tier))
            try:
                outcomes = self.read_data_stage()
            except Exception as exc:  # noqa: BLE001 — keep the first
                logger.warning("nightly pipeline: stage gate data "
                               "re-read failed for %r (%r)", stage, exc)
                break  # reading's gaps; the re-read is best-effort.
            self.data_gaps = self.gap_items(outcomes)
            if not self.data_gaps:
                logger.info("nightly pipeline: stage gate before %s — "
                            "%s data complete after the in-queue "
                            "repair round", self.stage_tier, stage)
                return
        self.note_data_gaps(self.data_gaps)

    def _tiers_holding_data(self) -> list[str]:
        """The chain tiers BEFORE the gated tier that own one of the
        gapped items, in chain order (an item's ``tier`` field — the
        run that fills its gaps)."""
        return self.tiers_holding_data(self.data_gaps)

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


class _TaskChainRun(BaseModel):
    """What the task engine's pass settled, in the terms the tier-serial
    loop produced them (the pass record, the abort / re-drive and the
    pass-summary code below are shared by both paths)."""

    outcomes: list[TierOutcome] = Field(default_factory=list)
    aborted: str | None = None
    redrivable: bool = False
    blocked: str | None = None
    data_gap_notes: list[str] = Field(default_factory=list)


class NightlyPipelineJob(MaintenanceJob):
    """The nightly tier chain — one serial pass over the DAILY tiers
    (:data:`DAILY_CHAIN`, or the requested subset), each tier driven
    through the monitor area's orchestration runner over HTTP and
    polled to its exit. Own fire group on the shared scheduler (21:00
    China time, trading days only). The non-daily tiers follow it in
    their own lane (NonDailyTiersJob)."""

    name = "nightly_pipeline"
    audits_self = True
    audit_service = AUDIT_SERVICE
    catch_up_priority = 80
    lane = "orchestration"
    # The log / caution prefix of a tier drive — the chain pass's own;
    # the non-daily tiers job passes its own, so the two passes read
    # apart in the logs and on the caution trail.
    _CHAIN_LABEL = "nightly pipeline"
    description = ("Nightly 21:00 (trading-day) pipeline chain: "
                   "monitoring → downloads → builds → news → analysis → "
                   "strategy DAILY tier files, run serially through the "
                   "monitor area's /orchestration runner (run_steps "
                   "semantics — step failures counted, never fatal; a "
                   "timed-out tier, or one the monitor loses twice, "
                   "aborts the chain, which then re-drives itself). "
                   "Stage gates hold the builds until the daily "
                   "downloads are finished, analysis until the daily "
                   "builds are, and strategy until the daily analysis is "
                   "(the non-daily tiers hold nothing and follow in the "
                   "non_daily_tiers job's own lane). "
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
        self._on_pass_finished: Callable[[], None] | None = None
        # Fire time: env override → the job's service_config start_time
        # (server_cluster/maintainer/pipeline.json — the 2026-12-08
        # migration of the hardcoded DEFAULT_FIRE_AT; the nightly-chain
        # stages' own start_time entries key on this boundary) → the
        # constant as the fail-soft fallback.
        self.fire_at = (os.environ.get(FIRE_AT_ENV)
                        or start_time_in_config(AUDIT_SERVICE)
                        or DEFAULT_FIRE_AT)

    def set_on_pass_finished(self, callback: Callable[[], None] | None) -> None:
        """Hook called right after the chain lock releases so the
        scheduler wakes any held jobs (daily_data_check, backfill,
        queued next-day chain) immediately."""
        self._on_pass_finished = callback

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
            if self._on_pass_finished is not None:
                try:
                    self._on_pass_finished()
                except Exception:  # noqa: BLE001 — wake is best-effort
                    logger.debug("on_pass_finished callback raised",
                                 exc_info=True)

    def catch_up_hold(self) -> str | None:
        """The startup catch-up stands aside while this job's OWN
        startup surfaces own the work: a chain pass running now, or a
        live (interrupted, ``ended`` unset) pass record — the startup
        resume continues it, an aborted one re-drives itself. A fire
        that never STARTED a pass (no record, no audit row) stays
        catch-up's: the catch-up runs the whole chain."""
        last = self.last_pass()
        if last.running:
            return "a chain pass is running"
        if last.exists and last.ended is None:
            return ("an interrupted pass record is live — the startup "
                    "resume owns it")
        return None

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
        audit_started = started
        prior_outcomes: list[TierOutcome] = []
        if self._request.resuming:
            existing = self._read_state()
            if existing is not None:
                prior_outcomes = list(existing.outcomes)
                try:
                    orig = datetime.fromisoformat(existing.started_at)
                    if orig.tzinfo is None:
                        orig = orig.replace(tzinfo=CHINA_TZ)
                    audit_started = orig.astimezone(timezone.utc)
                except ValueError:
                    pass
            else:
                self._write_state(tiers, redrives=self._redrive_count())
        else:
            self._write_state(tiers, redrives=self._redrive_count())
        # The runner's own non-zero exits are read per pass.
        self._failed_by_tier = {}
        outcomes: list[TierOutcome] = []
        aborted: str | None = None
        redrivable = False
        blocked: str | None = None
        data_gap_notes: list[str] = []
        if self._task_engine_on():
            # THE TASK ENGINE (2026-12-13): the pass's tasks, in the
            # order of their service_config dependent_prev_task — the
            # daily downloads first, a task when all the data it
            # depends on is loaded (server_cluster/maintainer/
            # task_driver.py). The stage gates' queue / live phases
            # are the dependencies themselves; their DATA phase
            # still runs before each gated stage.
            chain = self._run_task_chain(tiers)
            outcomes, aborted = chain.outcomes, chain.aborted
            redrivable, blocked = chain.redrivable, chain.blocked
            data_gap_notes = chain.data_gap_notes
        else:
            # The tier-serial loop the task engine replaced
            # (MAINTAINER_PIPELINE_TASK_ENGINE=0) — kept as the
            # rollback: whole tier files in chain order behind the
            # stage gates.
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
                    if gate.data_gaps:
                        data_gap_notes.append(
                            f"{gate.prefix}* {len(gate.data_gaps)} gap "
                            f"item(s): " + ", ".join(
                                f"{o.item} ({o.missing_dates} date(s), "
                                f"{o.missing_codes} code(s))"
                                for o in gate.data_gaps))
                    if blocked is not None:
                        # The stage gate refused: the gated tier and every
                        # tier after it stay unrun — never builds over
                        # unfinished downloads, never analysis over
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
        merged_outcomes = (_merge_outcomes(prior_outcomes, outcomes)
                           if prior_outcomes else outcomes)
        detail = self._summary(merged_outcomes)
        if data_gap_notes:
            detail += (" · stage data gaps (proceeded, re-run in "
                       "queue): " + "; ".join(data_gap_notes))
        ok = (aborted is None and blocked is None
              and not any(o.state == "failed" for o in outcomes))
        self._end_state(merged_outcomes, "aborted" if aborted else "failed",
                        wait_capped=aborted is not None and not redrivable)
        PassAudit().record(AUDIT_SERVICE, audit_started, ok,
                           AUDIT_EXIT_REASON_REDRIVE if self._request.redrive
                           else AUDIT_EXIT_REASON)
        logger.info("nightly pipeline pass: %s", detail)
        # The automatic re-drive is armed by run() once the chain lock
        # is released — its eligibility reads that lock.
        self._redrive_after = aborted if redrivable else None
        if not ok:
            raise RuntimeError(detail)
        return [], detail

    # ------------------------------------------------------------------
    # the task engine (the default pass)
    # ------------------------------------------------------------------

    @staticmethod
    def _task_engine_on() -> bool:
        """Whether a pass runs through the dependency-driven task
        engine (the default) or the tier-serial loop it replaced
        (``MAINTAINER_PIPELINE_TASK_ENGINE=0`` — the rollback)."""
        return os.environ.get(_TASK_ENGINE_ENV, "").strip() != "0"

    def orchestration_client(self) -> MonitorOrchestrationClient:
        """The monitor area's ``/orchestration`` face this job drives
        through — shared with the task driver and the proactive queue
        driver (one client, one set of typed errors)."""
        return self._client

    def _run_task_chain(self, tiers: list[str]) -> _TaskChainRun:
        """One pass through THE TASK ENGINE: the pass's tiers' tasks
        plus the closure of their dependencies (:mod:`.task_graph`),
        driven by :class:`~server_cluster.maintainer.task_driver.
        TaskDriver` in drain mode — every outstanding task started in
        the graph's order once the data it depends on is loaded, each
        as its own task-level run, polled to its exit; a non-zero exit
        repaired up to the driver's rounds; a dependency that fails or
        stays unfinished BLOCKING exactly its own dependents (the old
        stage gate's refusal, task-exact — a failing text build no
        longer holds the eighteen analysis steps that read no text).

        The result is mapped onto the pass record's per-tier outcomes:
        a pass tier is ok when none of its tasks failed or was blocked;
        a DEPENDENCY tier outside the pass's own list (one the closure
        pulled in) is recorded only when something went wrong in it.
        An orchestration failure inside the drive aborts the pass like
        the tier loop's did — the aborting tier failed, what had not
        settled by then not_run — and the automatic re-drive owns the
        retry (a wait-cap abort excepted, as before)."""
        from server_cluster.maintainer.task_driver import TaskDriver

        graph = TaskGraph.load(tiers, NIGHTLY_CHAIN)
        driver = TaskDriver.drain(
            self, graph, label=self._CHAIN_LABEL,
            honor_deps=self._request.gates)
        result = driver.drive()
        outcomes = [result.tier_outcome(graph, tier) for tier in tiers]
        pulled = [
            result.tier_outcome(graph, tier) for tier in NIGHTLY_CHAIN
            if tier not in tiers and any(
                s in result.failed or s in result.blocked
                for s in graph.services_of_tier(tier))]
        chain = _TaskChainRun(
            outcomes=_merge_outcomes(outcomes, pulled),
            blocked=(result.blocked_detail(result.blocked)
                     if result.blocked else None),
            data_gap_notes=list(result.data_gap_notes))
        if result.abort is not None:
            chain.aborted = (f"{result.abort.tier or 'the task engine'}: "
                             f"{result.abort.detail}")
            chain.redrivable = not result.abort.wait_capped
        return chain

    def _resolve_tiers(self) -> list[str]:
        """The pass's tiers — the requested subset kept in CHAIN order
        (any tier of the canonical chain, daily or not: a manual run may
        still drive a non-daily tier through the chain job, the escape
        hatch), or the DAILY chain for the scheduled fire's pass (the
        non-daily tiers are NonDailyTiersJob's). Unknown names fail the
        pass fast."""
        if not self._request.tiers:
            return list(DAILY_CHAIN)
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

    def _is_trading_day(self) -> bool:
        """Is the fire's China date an A-share trading day?"""
        return trading_day_at(self._for_fire_at)

    def drive_tier(self, tier: str,
                   label: str = _CHAIN_LABEL) -> TierOutcome:
        """Drive ONE tier to its exit — the shared tier primitive: the
        chain pass, its stage gates' re-runs and the non-daily tiers
        job all go through here (adopt-or-start, the wait cap, the
        lost-run recovery; see :meth:`_run_tier`). ``label`` is the
        drive's log / caution prefix."""
        return self._run_tier(tier, label)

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

    @staticmethod
    def _parked_wait_cap_s() -> float:
        raw = os.environ.get(_PARKED_WAIT_CAP_ENV)
        if raw is None:
            return _DEFAULT_PARKED_WAIT_CAP_S
        try:
            return max(0.0, float(raw))
        except ValueError:
            logger.warning("%s=%r unreadable — using %.0f",
                           _PARKED_WAIT_CAP_ENV, raw,
                           _DEFAULT_PARKED_WAIT_CAP_S)
            return _DEFAULT_PARKED_WAIT_CAP_S

    @staticmethod
    def _all_live_steps_parked(status: TierRunStatus) -> bool:
        """The tier run is wholly parked by the priority give-way: it
        is still ``running`` but NOTHING is executing — no step is
        ``running`` or ``queued_resource``, and at least one step sits
        in ``waiting_priority`` (held back for a strictly
        higher-priority run; ``pending`` steps behind it in the serial
        lane are on the same park — the runner that holds them is the
        one waiting). An all-``pending`` board (run start, the width
        cap) is the tier's own runtime and keeps the run budget
        ticking; so does a ``queued_resource`` step (its own VRAM/RAM
        retry)."""
        states = {s.state for s in status.steps}
        return ("waiting_priority" in states
                and "running" not in states
                and "queued_resource" not in states)

    def _run_tier(self, tier: str,
                  label: str = _CHAIN_LABEL) -> TierOutcome:
        """Drive one tier: adopt an already-in-flight run of the same
        file (a manual / UI-triggered run — waited out, never raced),
        else start one, then poll it to its exit under the wait cap. A
        run LOST mid-poll (monitor restart wiped its in-memory table)
        is recovered ONCE by re-adopting or re-starting the tier; a
        second loss aborts the chain (the monitor is too unstable to
        trust a completion signal from). A poll the monitor could not
        be REACHED for rides out its restart window
        (``_monitor_unreachable_s``) before it aborts — the chain must
        not die of the very restart the runner treats as routine. The
        poll itself is :class:`RunPoller` (the two-clock wait cap —
        the tier-serial path and the dependency-driven task driver share
        it). ``label`` prefixes the drive's log lines and cautions
        (the chain's own, or the non-daily pass's through
        :meth:`drive_tier`)."""
        tag = self._acquire_run(tier, label)
        poller = RunPoller(
            self, tier, label, tag,
            recover=lambda exc: self._legacy_recover(tier, exc, label))
        status: TierRunStatus | None = None
        while status is None:
            status = poller.poll()
            if status is None:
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
                f"{label} tier {tier} failed "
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
            logger.warning("%s: %s %s (%d step(s) failed)",
                           label, tier, status.state, failed_steps)
        return TierOutcome(
            file=tier,
            state="ok" if status.state == "done" else "failed",
            failed_steps=failed_steps,
            detail=f"{len(status.steps)} step(s)")

    def _adopt_in_flight(self, file: str) -> str | None:
        """The in-flight WHOLE-TIER run tag for ``file``, if any — the
        flock-await replacement (a same-file tier run anywhere is
        waited out here). A task-level run (scope ``tasks`` — the
        dependency-driven task driver's, one task each) is never
        adopted: it does not stand for the tier."""
        for run in self._client.in_flight():
            if run.file == file and run.scope == "tier":
                return run.tag
        return None

    def _in_flight_through_restart_window(self, tier: str,
                                          label: str = _CHAIN_LABEL
                                          ) -> str | None:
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
                        "%s: %s in-flight read cannot reach "
                        "the monitor (%s) — riding out its restart window "
                        "for up to %.0fs", label, tier, exc,
                        self._monitor_unreachable_s())
                if now - unreachable_since >= self._monitor_unreachable_s():
                    raise
                time.sleep(_TIER_POLL_S)

    def _acquire_run(self, tier: str,
                     label: str = _CHAIN_LABEL) -> str:
        """Adopt an already-in-flight run of ``tier``'s file, else start
        one — the entry and the lost-run recovery share this contract
        (a 409 on start means somebody raced us to it: adopt theirs). A
        TRANSPORT-level start failure leaves the outcome unknown (the
        POST may be mid-arrangement server-side — 2026-11-25: a 15s
        client timeout aborted the chain while the run started 38s
        later); the in-flight list is watched for the late run before
        the failure stands.

        TASK-level runs of the file (the dependency-driven task driver's)
        are never adopted — a whole-tier run would overlap the steps
        they hold, which the runner refuses — so they are waited out
        first (:meth:`_wait_task_runs`)."""
        tag = self._in_flight_through_restart_window(tier, label)
        if tag is not None:
            logger.info("%s: %s adopting in-flight run %s",
                        label, tier, tag)
            return tag
        if not self._wait_task_runs(tier, label):
            raise MonitorOrchestrationError(
                f"{tier}: its task-level runs are still in flight after "
                f"{self._tier_timeout_s(tier):.0f}s — a whole-tier run "
                f"cannot start over them")
        try:
            tag = self._client.start(tier).tag
            logger.info("%s: %s started (%s)", label, tier, tag)
            return tag
        except RunConflictError:
            tag = self._in_flight_through_restart_window(tier, label)
            if tag is not None:
                logger.info("%s: %s adopting in-flight run %s "
                            "(409)", label, tier, tag)
                return tag
            # No whole-tier run to adopt: a task-level run took a step
            # in the race — wait it out and start once more.
            if not self._wait_task_runs(tier, label):
                raise
            tag = self._client.start(tier).tag
            logger.info("%s: %s started (%s) behind its task-level "
                        "run(s)", label, tier, tag)
            return tag
        except MonitorOrchestrationError as exc:
            if exc.status_code is not None:
                raise  # the monitor ANSWERED — a definite failure
            late = self._adopt_late_start(tier, exc, label)
            if late is None:
                raise
            return late

    def _wait_task_runs(self, tier: str,
                        label: str = _CHAIN_LABEL) -> bool:
        """Wait out the TASK-level runs in flight for ``tier``'s file
        (a whole-tier run overlaps the steps they hold). True when none
        is left; False at the tier's wait cap (the caller fails the
        start — never a blind start over a live step)."""
        deadline = time.monotonic() + self._tier_timeout_s(tier)
        warned = False
        while True:
            try:
                tags = [run.tag for run in self._client.in_flight()
                        if run.file == tier and run.scope != "tier"]
            except MonitorOrchestrationError as exc:
                if exc.status_code is not None:
                    raise
                tags = []  # unreachable — the start that follows fails
            if not tags:
                return True
            if time.monotonic() >= deadline:
                return False
            if not warned:
                warned = True
                logger.info("%s: %s waiting for its in-flight task-level "
                            "run(s) %s", label, tier, " ".join(tags))
            time.sleep(_TIER_POLL_S)

    def _legacy_recover(self, tier: str, lost: RunLostError,
                        label: str = _CHAIN_LABEL) -> LostRunVerdict:
        """:class:`RunPoller`'s recovery for a whole-tier run:
        re-adopt or re-start the tier (:meth:`_recover_lost_run`); an
        empty verdict re-raises the original loss, as the tier loop
        always did."""
        return LostRunVerdict(tag=self._recover_lost_run(tier, lost, label))

    def _adopt_late_start(self, tier: str,
                          exc: MonitorOrchestrationError,
                          label: str = _CHAIN_LABEL) -> str | None:
        """Resolve an unknown-outcome start: poll the monitor's
        in-flight list for ``_START_ADOPT_GRACE_S`` and adopt the run
        the slow POST starts server-side; None when none appears (the
        caller keeps the failure). In-flight poll failures keep waiting
        — the same restart window that broke the start can blip this
        list."""
        logger.warning("%s: %s start outcome unknown (%s) "
                       "— watching for a late-starting run for %.0fs",
                       label, tier, exc, _START_ADOPT_GRACE_S)
        deadline = time.monotonic() + _START_ADOPT_GRACE_S
        while time.monotonic() < deadline:
            time.sleep(_START_ADOPT_POLL_S)
            try:
                tag = self._adopt_in_flight(tier)
            except MonitorOrchestrationError:
                continue
            if tag is not None:
                logger.info("%s: %s adopting late-started "
                            "run %s", label, tier, tag)
                return tag
        return None

    def _recover_lost_run(self, tier: str,
                          lost: RunLostError,
                          label: str = _CHAIN_LABEL) -> str | None:
        """One recovery attempt after the polled run vanished (404 — a
        monitor restart wiped its in-memory run table; the run's child
        processes died with it, or keep running unpolled as orphans the
        409 path below guards against re-racing). Re-adopt the file's
        in-flight run if one exists, else start a fresh one — tiers are
        incremental, so a partial pre-restart pass only re-does missing
        work. Returns the new tag, or None when recovery itself failed
        (caller aborts the pass)."""
        logger.warning("%s: %s run lost (%s) — recovering "
                       "by re-adopt/re-start", label, tier, lost)
        record_service_error(
            f"{label} tier {tier} run lost by monitor restart "
            f"— recovering once by re-adopt/re-start",
            dedupe_key=f"tier-runlost:{tier}",
            detail={"tier": tier, "lost": str(lost)},
            service="server_cluster.maintainer",
        )
        try:
            return self._acquire_run(tier, label)
        except MonitorOrchestrationError as exc:
            logger.error("%s: %s lost-run recovery failed "
                         "(%s)", label, tier, exc)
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
        # ``remaining`` is in canonical-chain order — the daily tiers
        # first: a record written by the former single chain (the
        # 2026-12-10 pass aborted at downloads_once) finishes its daily
        # tiers before any non-daily one.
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
                tiers=remaining, force=True, resuming=True))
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
