"""server_cluster.monitor.non_daily — the non-daily tasks' completeness
checker + weekend backfill driver.

The CONCEPTS come from the orchestration tier files: the non-daily tiers
(:data:`NON_DAILY_TIERS` — downloads weekly/weekend/monthly/quarterly/
semiannual/once, builds monthly/semiannual/once, strategy weekend/once,
monitoring occasionally) ride the nightly chain (downloads_weekend and
strategy_weekend are the exceptions — the Saturday-night weekend tiers
the maintainer's weekend_downloads and strategy_weekend jobs drive), but
their own cadence guards make
off-cadence
runs no-ops (quarterly compositions refresh only around the quarter
start — the arrangement fires them one week after the boundary,
semiannual dividends at half-year boundaries) — so a FAILED cadence
window leaves the task's related data missing for weeks, invisible to
the nightly self-heal. HOW each task runs comes from the same registry
the chain uses: the tier step's module + args, plus the per-task rerun
force args declared in the check config.

The CHECK is grounded in the DAILY DATA IDENTITIES — the universe the
daily pipelines say exists (stats.index_identity / stats.etf_identity /
stats.stock_identity latest-date codes, per-view SQL under
database/sql_views/server_cluster/monitor/non_daily/) compared against
what the non-daily task has loaded (stats.sec_composition snapshots,
stats.stock_dividends freshness, sec_importance_ranks as-of, temps
snapshot files). Configs live in the git-reviewed static tree
database/sql/monitoring/static/non_daily_checks/<dotted.service>.json;
tasks without a config are schedule/last-run monitored only.

The POLICY: a check that finds missing data sets ``next_check_at`` to
the NEXT Saturday 05:00 Asia/Shanghai — the maintainer's
``non_daily_backfill`` job fires then (weekends only, so re-runs never
race the trading-day nightly chain) and re-runs each due task through
this area's run registry (module + tier args + rerun_args — the force
flags that bypass the tasks' own cache guards mid-cadence); a
still-missing task retries ONE WEEK later, until all the data is done
loaded (no attempt cap — ``attempts`` just counts). Every verdict lands
in ``monitor.non_daily_task_state``; every re-run is a real registry
child with its own monitor.service_audit row.

priority give-way: the Saturday gate keeps the SCHEDULED drive off the
chain, but an on-demand drive (``force`` escape hatch) can overlap a
higher-priority run (the nightly chain, a manual run, a finish pass) —
and both sides contend for the machine and the anti-bot-guarded query
destinations. Each re-run therefore gives way to the runner's priority
board (:meth:`orchestration.OrchestrationRunner.priority_claims` —
every claim ranked by its service_config ``priority``: downloads
outrank non-downloads, then frequency): it waits out a strictly
higher-priority run BEFORE its submit, and one arriving MID-RUN stops
the child (registry stop) until it finishes, then resumes it as a
fresh child of the same tag — the force args make the resumed run
pick up where the stop left off. The re-run also holds back on a
SAME-SRC claim (its tier step's ``src_host`` — same-src children never
overlap regardless of rank, the equal-priority case the rank alone
cannot order) and its own in-flight child sits ON the board
(register_claim / release_claim), so the runner's steps give way to it
symmetrically. Equal-priority, different-src claims never give way;
each stop shows up as the rerun record's ``yields`` count.

Endpoints (sync ``def`` on purpose — a check pass / re-run drive is
minutes-long blocking work run on the threadpool, like the maintainer's
run endpoints; an async def would wedge the event loop):
 - ``GET  /non-daily``          — the inventory + current state.
 - ``POST /non-daily/reap``     — the dead-run reaper alone (a progress
   reader's pre-read; the inventory reaps on its own).
 - ``POST /non-daily/evaluate`` — one check pass, verdicts upserted.
 - ``POST /non-daily/backfill`` — the weekend drive (evaluate; re-run
   each due task; re-check; record attempt + next weekly gate).
"""
from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from datetime import date, datetime, timedelta, timezone
from datetime import time as clock_time
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from _common.db_commons import get_db_connection_async
from _common.labels import NON_DAILY_RUN_STATE_CODE, NON_DAILY_STATE_CODE
from _common.service_heartbeat import STALE_AFTER_S, priority_for, \
    start_time_clock_for
from _common.sql_views import render_sql_view
from _common.sql_writes import render_sql_write
from .data_definitions import (
    NonDailyBackfillRequest, NonDailyBackfillResponse, NonDailyBackfillRerun,
    NonDailyEvaluateResponse, NonDailyInventoryResponse, NonDailyReapResponse,
    NonDailyTaskRow)
from .orchestration import OrchestrationRunner
from .step_router import OwningStepsClient, StepRouter, UnroutedModuleError

logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parents[2]
CHINA_TZ = ZoneInfo("Asia/Shanghai")

# The check-config static tree (git-reviewed, read-only — no UI write
# path, like external_request_config).
CHECKS_DIR = (_REPO_ROOT / "database" / "sql" / "monitoring" / "static"
              / "non_daily_checks")

# The inventory's tier files (NIGHTLY_CHAIN minus the daily tiers — the
# "concepts" this surface monitors). Kept explicit and deliberate, in
# chain order. (The FORMER analysis_weekly tier is gone 2026-11-21 —
# the hindsight-oracle pipeline moved INTO analysis_daily as step 13;
# the tier NAME is reused since 2026-12-13 for the weekly holiday /
# weekend study, listed below beside analysis_monthly.)
NON_DAILY_TIERS: list[str] = [
    "monitoring_occasionally",
    "downloads_weekly",
    # the Saturday-night weekend tier (2026-11-30 — the SSE stock PE
    # anchor crawl moved here from downloads_weekly; the maintainer's
    # weekend_downloads job drives it, the trading-day chain never
    # touches it, but the completeness check + weekend backfill
    # monitor its step the same way)
    "downloads_weekend",
    "downloads_monthly",
    "downloads_quarterly",
    "downloads_semiannually",
    "downloads_once",
    "builds_monthly",
    "builds_semiannually",
    "builds_once",
    # strategy_weekend (the Saturday-night weekly Train Model + the full
    # strategy run, 2026-12-01 — the former strategy_weekly tier, moved
    # off the chain like downloads_weekend; the maintainer's
    # strategy_weekend job drives it) is listed for the inventory's
    # completeness: it has no completeness check config (schedule /
    # last-run monitored only, like strategy_once) and is never re-run
    # by the backfill.
    "strategy_weekend",
    # the MONTHLY premium-curve rules review (2026-12-08) — in the
    # chain (after analysis_daily), listed for the inventory's
    # completeness like the monthly downloads/builds tiers; it has no
    # completeness check config (the daily data check already covers
    # the premium curves' freshness daily) and is never re-run by the
    # backfill (a missed month re-drives on the next nightly pass — the
    # arrangement keeps the step due until it succeeds).
    "analysis_monthly",
    # the WEEKLY holiday / weekend study (2026-12-13) — in the chain
    # beside analysis_monthly and listed for the inventory's
    # completeness the same way: no completeness check config, never
    # re-run by the backfill (the arrangement keeps a due weekly step
    # due until a normal exit — a missed week re-drives the next
    # trading night).
    "analysis_weekly",
    "strategy_once",
]

# Tiers whose tasks the weekend backfill may re-run. downloads_once
# (heavy serial seed loads — the hardware-overheat note), strategy_once
# (the one-time backtest, not data loading), strategy_weekend (a model
# study + a strategy run, not data loading — the strategy_weekend job
# IS its cadence) and monitoring_occasionally (alert-only) are listed in
# the inventory but never re-run.
RERUN_ELIGIBLE_TIERS: set[str] = {
    "downloads_weekly",
    # the Saturday-night weekend tier (the SSE stock PE anchor crawl,
    # 2026-11-30): the backfill's rerun re-drives its step the same way
    # — a genuinely stale sweep (> 9d) caught up the NEXT Saturday
    # 05:00, hours before the weekend job's own 20:00 fire.
    "downloads_weekend",
    "downloads_monthly", "downloads_quarterly", "downloads_semiannually",
    "builds_monthly", "builds_semiannually", "builds_once",
}

# The backfill's fire anchor: Saturday 05:00 China time (the maintainer
# job's own fire time — after the 03:30 maintenance pass, on a
# non-trading day so the re-runs never race the nightly chain). Read
# from the maintainer job's service_config start_time
# (server_cluster/maintainer/non_daily.json — 2026-12-08, single source
# for both sides of the mirror) with the former hardcoded 05:00 as the
# fail-soft fallback.
_BACKFILL_ANCHOR = start_time_clock_for(
    "server_cluster.maintainer.non_daily", fallback=clock_time(5, 0))
_BACKFILL_HOUR, _BACKFILL_MINUTE = _BACKFILL_ANCHOR.hour, _BACKFILL_ANCHOR.minute
_RETRY_INTERVAL = timedelta(days=7)

# The missing-detail JSON sample cap (enough to eyeball, never the list).
_DETAIL_SAMPLE = 25

# Registry poll cadence for a re-run's completion (the orchestration
# runner's own step cadence).
_RERUN_POLL_S = 2.0

# Lane-wait log cadence (polls between "still waiting" lines — ~60s at
# the poll cadence) and the cap on waiting out a give-way-stopped
# child's exit (SIGTERM grace then SIGKILL bounds the child; the cap
# only guards a stalled registry sweep).
_LANE_LOG_EVERY = 30
_STOP_EXIT_CAP_S = 300.0

# How long the re-run's OWNING server may stay unreachable before the
# rerun is abandoned with an unknown exit (the orchestration runner's
# _AREA_UNREACHABLE_CAP_S, same lost-run semantics — the loop must
# never spin forever: the backfill request's thread holds the
# _backfill_lock).
_UNREACHABLE_CAP_S = 120.0

_STATE_VIEW = "server_cluster/monitor/non_daily/task_state"
# what remains in each task's ledger (the not-done sample, failed first)
_REMAINING_VIEW = "server_cluster/monitor/non_daily/remaining"
# rows per service per level in that sample (an eyeball list — the exact
# counts ride the task_state view)
_REMAINING_SAMPLE = 25
_UPSERT_WRITE = ("server_cluster/monitor/non_daily/non_daily_task_state/"
                 "upsert_state")
_RECORD_RERUN_WRITE = ("server_cluster/monitor/non_daily/"
                       "non_daily_task_state/record_rerun")
# the chunk-ledger reaper (the evaluate pass's first act — a chunked
# run still marked running whose heartbeat is dead is interrupted, and
# its running chunks fall back to pending for the next resume)
_REAP_RUN_WRITE = ("server_cluster/monitor/non_daily/non_daily_task_state/"
                   "reap_run")
_REAP_CHUNKS_WRITE = ("server_cluster/monitor/non_daily/"
                      "non_daily_progress/reap_running_chunks")

# Reserved params the checker itself consumes; everything else in a
# config's params is passed to the view renderer as a slot arg.
RESERVED_VIEW_PARAMS = {"view", "max_age_days", "min_bytes", "dir",
                        "pattern", "start"}


class NonDailyCheckConfig(BaseModel):
    """One task's check config file from the static tree."""

    service: str
    check: str = Field(description="db_universe_coverage | "
                        "db_source_freshness | db_asof_current | "
                        "snapshot_fresh | months_present")
    params: dict = Field(default_factory=dict)
    rerun_args: list[str] = Field(default_factory=list)
    notes: str | None = None

    @classmethod
    def load_all(cls) -> dict[str, "NonDailyCheckConfig"]:
        """Every config in the static tree, keyed by service. A
        malformed file is logged and skipped — it must never take the
        inventory down."""
        configs: dict[str, NonDailyCheckConfig] = {}
        for path in sorted(CHECKS_DIR.rglob("*.json")):
            try:
                cfg = cls.model_validate(json.loads(
                    path.read_text(encoding="utf-8")))
            except (OSError, ValueError) as exc:
                logger.warning("non-daily check config unreadable (%s): "
                               "%s", path.name, exc)
                continue
            configs[cfg.service] = cfg
        return configs


class CheckVerdict(BaseModel):
    """One check's outcome, as upserted into the state table."""

    state: str = Field(description="complete | missing | check_failed "
                        "(label key of the non_daily_state domain)")
    missing_count: int = 0
    missing_detail: dict = Field(default_factory=dict)


def service_tier_map() -> dict[str, str]:
    """service -> its non-daily tier file stem, from the tier files
    (the step's script IS the dotted service name)."""
    mapping: dict[str, str] = {}
    for tier in NON_DAILY_TIERS:
        try:
            plan = OrchestrationRunner.plan(tier)
        except HTTPException:
            logger.warning("non-daily: tier %s unreadable", tier)
            continue
        for step in plan.steps:
            mapping.setdefault(step.script, tier)
    return mapping


class NonDailyOps:
    """The checker + backfill driver (one instance per server, mounted
    on ``app.state.non_daily``; thread-safe — the router resolves the
    instance off app.state)."""

    def __init__(self, step_router: StepRouter,
                 orchestration: OrchestrationRunner) -> None:
        # Re-runs execute at the OWNING server (the 2026-11-21 scope-
        # ownership unification — the same route the orchestration
        # runner's steps take; no local registry handle any more).
        self._router = step_router
        self._steps = OwningStepsClient()
        self._orchestration = orchestration
        self._backfill_lock = threading.Lock()

    # ------------------------------------------------------------------
    # inventory (GET /non-daily)
    # ------------------------------------------------------------------

    def inventory(self) -> NonDailyInventoryResponse:
        """Every non-daily tier's tasks: the orchestration steps merged
        with their check configs and current state rows. A chunked run
        still marked running whose child is gone is REAPED first (the
        evaluate pass's own reaper): a killed crawl must read
        interrupted — its running rows back to pending — the moment
        progress is checked, not only at the next evaluate."""
        configs = NonDailyCheckConfig.load_all()
        self.reap_dead_runs()
        states = self._fetch_states()
        remaining = self._fetch_remaining()
        rows: list[NonDailyTaskRow] = []
        for tier in NON_DAILY_TIERS:
            try:
                plan = OrchestrationRunner.plan(tier)
            except HTTPException:
                continue  # logged by service_tier_map's pass
            for step in plan.steps:
                cfg = configs.get(step.script)
                state = states.get(step.script, {})
                open_items = remaining.get(step.script, {"chunks": [], "units": []})
                rows.append(NonDailyTaskRow(
                    service=step.script, tier=tier, step=step.num,
                    script=step.script, args=step.args,
                    check=cfg.check if cfg else None,
                    rerun_args=cfg.rerun_args if cfg else [],
                    rerun_eligible=tier in RERUN_ELIGIBLE_TIERS,
                    state=state.get("state_label", "unknown"),
                    state_code=state.get("state",
                                         NON_DAILY_STATE_CODE["unknown"]),
                    missing_count=state.get("missing_count", 0),
                    missing_detail=state.get("missing_detail"),
                    attempts=state.get("attempts", 0),
                    last_check_at=_iso_or_none(state.get("last_check_at")),
                    last_rerun_at=_iso_or_none(state.get("last_rerun_at")),
                    next_check_at=_iso_or_none(state.get("next_check_at")),
                    run_state=state.get("run_state", 0),
                    run_state_label=state.get("run_state_label"),
                    run_started_at=_iso_or_none(
                        state.get("run_started_at")),
                    run_updated_at=_iso_or_none(
                        state.get("run_updated_at")),
                    chunk_kind=state.get("chunk_kind"),
                    chunks_total=state.get("chunks_total", 0),
                    chunks_done=state.get("chunks_done", 0),
                    chunks_running=state.get("chunks_running", 0),
                    chunks_failed=state.get("chunks_failed", 0),
                    chunks_pending=state.get("chunks_pending", 0),
                    units_total=state.get("units_total", 0),
                    units_done=state.get("units_done", 0),
                    units_running=state.get("units_running", 0),
                    units_failed=state.get("units_failed", 0),
                    units_pending=state.get("units_pending", 0),
                    ledger_finished=state.get("ledger_finished"),
                    remaining_chunks=list(open_items["chunks"]),
                    remaining_units=list(open_items["units"])))
        return NonDailyInventoryResponse(tasks=rows)

    # ------------------------------------------------------------------
    # evaluate (POST /non-daily/evaluate)
    # ------------------------------------------------------------------

    def evaluate(self) -> NonDailyEvaluateResponse:
        """One check pass over every configured task — verdicts upserted
        into monitor.non_daily_task_state (a passing check resets the
        backfill attempt counter)."""
        configs = NonDailyCheckConfig.load_all()
        verdicts = asyncio.run(self._evaluate_configs(configs))
        counts = {"complete": 0, "missing": 0, "check_failed": 0}
        for verdict in verdicts.values():
            counts[verdict.state] = counts.get(verdict.state, 0) + 1
        logger.info("non-daily evaluate: %d task(s): %s", len(verdicts),
                    ", ".join(f"{k} {v}" for k, v in counts.items()))
        return NonDailyEvaluateResponse(
            evaluated=len(verdicts), complete=counts["complete"],
            missing=counts["missing"],
            check_failed=counts["check_failed"])

    async def _evaluate_configs(
            self, configs: dict[str, NonDailyCheckConfig]
    ) -> dict[str, CheckVerdict]:
        """Run each config's check and upsert its verdict (one shared
        connection; a task's failure is its own check_failed verdict,
        never the pass's). The chunk-ledger reaper runs first: a
        chunked run still marked running whose service heartbeat is
        dead is interrupted (its running chunks fall back to pending),
        so the verdicts and the backfill's due scan see the true
        resume state."""
        tiers = service_tier_map()
        verdicts: dict[str, CheckVerdict] = {}
        conn = await get_db_connection_async()
        try:
            reaped = await self._reap_stale_runs(conn)
            if reaped:
                logger.info("non-daily evaluate: reaped %d interrupted "
                            "chunked run(s)", reaped)
            for cfg in configs.values():
                verdict = await self._check_one(conn, cfg)
                verdicts[cfg.service] = verdict
                await self._upsert_state(
                    conn, cfg, tiers.get(cfg.service, "unknown"), verdict)
        finally:
            await conn.close()
        return verdicts

    async def _reap_stale_runs(self, conn) -> int:
        """Interrupt every chunked run whose child is gone: run_state
        running + no live heartbeat (the STALE_AFTER_S bound) ->
        interrupted, and its running chunks back to pending (the next
        begin() resumes the ledger). Returns the re-set chunk count."""
        reap_run = render_sql_write(_REAP_RUN_WRITE, STALE_AFTER_S)
        await conn.execute(reap_run.sql, *reap_run.params)
        reap_chunks = render_sql_write(_REAP_CHUNKS_WRITE)
        status = await conn.execute(reap_chunks.sql, *reap_chunks.params)
        # asyncpg's execute status ("UPDATE 3") carries the row count
        parts = status.split()
        return int(parts[-1]) if len(parts) > 1 and parts[0] == "UPDATE" \
            else 0

    def reap_dead_runs(self) -> int:
        """The reaper on the inventory's own connection (sync face —
        best-effort: a failed reap is logged and the read goes on, so
        checking progress can never fail on it)."""
        try:
            return asyncio.run(self._reap_stale_runs_async())
        except Exception:  # noqa: BLE001 — the read must not fail
            logger.warning("non-daily inventory: stale-run reap failed",
                           exc_info=True)
            return 0

    async def _reap_stale_runs_async(self) -> int:
        conn = await get_db_connection_async()
        try:
            return await self._reap_stale_runs(conn)
        finally:
            await conn.close()

    # ------------------------------------------------------------------
    # the checks
    # ------------------------------------------------------------------

    async def _check_one(self, conn,
                         cfg: NonDailyCheckConfig) -> CheckVerdict:
        try:
            if cfg.check == "db_universe_coverage":
                return await self._check_universe(conn, cfg)
            if cfg.check == "db_source_freshness":
                return await self._check_source_fresh(conn, cfg)
            if cfg.check == "db_asof_current":
                return await self._check_asof(conn, cfg)
            if cfg.check == "snapshot_fresh":
                return self._check_snapshot(cfg)
            if cfg.check == "months_present":
                return self._check_months(cfg)
            return CheckVerdict(
                state="check_failed",
                missing_detail={"error": f"unknown check {cfg.check!r}"})
        except Exception as exc:  # noqa: BLE001 — one task's check
            logger.exception(  # failure is its own verdict
                "non-daily check failed for %s", cfg.service)
            return CheckVerdict(
                state="check_failed",
                missing_detail={"error": f"{type(exc).__name__}: {exc}"})

    async def _check_universe(self, conn,
                              cfg: NonDailyCheckConfig) -> CheckVerdict:
        """Identity codes whose target-table coverage is stale/absent —
        the view returns one row per missing code."""
        sql, params = self._render_view(cfg)
        rows = await conn.fetch(sql, *params)
        codes = [str(r["code"]) for r in rows]
        if not codes:
            return CheckVerdict(state="complete")
        return CheckVerdict(
            state="missing", missing_count=len(codes),
            missing_detail={"codes": codes[:_DETAIL_SAMPLE]})

    async def _check_source_fresh(self, conn,
                                  cfg: NonDailyCheckConfig) -> CheckVerdict:
        """The target table's per-source last_updated age vs the
        configured max_age_days window."""
        max_age = float(cfg.params.get("max_age_days", 0))
        sql, params = self._render_view(cfg)
        row = await conn.fetchrow(sql, *params)
        n_rows = int(row["n_rows"] or 0)
        age_days = float(row["age_days"] or 0)
        if n_rows > 0 and age_days <= max_age:
            return CheckVerdict(
                state="complete",
                missing_detail={"n_rows": n_rows,
                                "age_days": round(age_days, 1)})
        return CheckVerdict(
            state="missing", missing_count=1,
            missing_detail={"n_rows": n_rows,
                            "age_days": round(age_days, 1),
                            "max_age_days": max_age})

    async def _check_asof(self, conn,
                          cfg: NonDailyCheckConfig) -> CheckVerdict:
        """A monthly rebuild table's max(as_of) vs the current month."""
        sql, params = self._render_view(cfg)
        row = await conn.fetchrow(sql, *params)
        max_asof = row["max_as_of"]
        month_start = row["month_start"]
        if isinstance(month_start, datetime):
            month_start = month_start.date()  # date_trunc yields timestamp
        if max_asof is not None and max_asof >= month_start:
            return CheckVerdict(
                state="complete",
                missing_detail={"max_as_of": max_asof.isoformat()})
        return CheckVerdict(
            state="missing", missing_count=1,
            missing_detail={
                "max_as_of": max_asof.isoformat() if max_asof else None,
                "month_start": month_start.isoformat()})

    def _check_snapshot(self, cfg: NonDailyCheckConfig) -> CheckVerdict:
        """The newest temps snapshot file: present, big enough, fresh
        enough (mtime age vs max_age_days)."""
        root = _REPO_ROOT / str(cfg.params.get("dir", ""))
        pattern = str(cfg.params.get("pattern", "*"))
        min_bytes = int(cfg.params.get("min_bytes", 1))
        max_age_days = float(cfg.params.get("max_age_days", 0))
        newest: Path | None = None
        newest_mtime: float | None = None
        for path in root.glob(pattern):
            try:
                stat = path.stat()
            except OSError:
                continue
            if stat.st_size < min_bytes:
                continue
            if newest_mtime is None or stat.st_mtime > newest_mtime:
                newest, newest_mtime = path, stat.st_mtime
        now = time.time()
        if newest is not None and (now - (newest_mtime or 0)) <= (
                max_age_days * 86400.0):
            return CheckVerdict(state="complete")
        detail: dict = {"dir": str(cfg.params.get("dir", ""))}
        if newest is None:
            detail["error"] = "no snapshot file matches"
        else:
            detail["newest"] = newest.name
            detail["age_days"] = round((now - (newest_mtime or 0))
                                       / 86400.0, 1)
            detail["max_age_days"] = max_age_days
        return CheckVerdict(state="missing", missing_count=1,
                            missing_detail=detail)

    def _check_months(self, cfg: NonDailyCheckConfig) -> CheckVerdict:
        """Expected month dirs (start..last completed month) present on
        disk — the CFFEX archive's own range rule (day <= 5 means the
        previous month may still be publishing: two months back)."""
        root = _REPO_ROOT / str(cfg.params.get("dir", ""))
        start = str(cfg.params.get("start", ""))
        year, month = (int(x) for x in start.split("-"))
        last = self._last_completed_month(date.today())
        missing: list[str] = []
        cursor = date(year, month, 1)
        while (cursor.year, cursor.month) <= last:
            if not (root / f"{cursor.year:04d}{cursor.month:02d}").is_dir():
                missing.append(f"{cursor.year:04d}-{cursor.month:02d}")
            cursor = _next_month(cursor)
        if not missing:
            return CheckVerdict(state="complete")
        return CheckVerdict(
            state="missing", missing_count=len(missing),
            missing_detail={"months": missing[:_DETAIL_SAMPLE]})

    @staticmethod
    def _last_completed_month(today: date) -> tuple[int, int]:
        """The last CFFEX-archive-complete month: within the first 5
        days the previous month may still be publishing, so the safe
        target is two months back (the module's own rule)."""
        back = 2 if today.day <= 5 else 1
        cursor = date(today.year, today.month, 1)
        for _ in range(back):
            cursor = _prev_month(cursor)
        return cursor.year, cursor.month

    @staticmethod
    def _render_view(cfg: NonDailyCheckConfig) -> tuple[str, list]:
        """(sql, params) for the config's view — every non-reserved
        param rides the renderer as a slot arg (grace_days, exchange,
        source, ...)."""
        view = render_sql_view(str(cfg.params["view"]), **{
            key: value for key, value in cfg.params.items()
            if key not in RESERVED_VIEW_PARAMS})
        return view.sql, list(view.params)

    # ------------------------------------------------------------------
    # state persistence
    # ------------------------------------------------------------------

    async def _upsert_state(self, conn, cfg: NonDailyCheckConfig,
                            tier: str, verdict: CheckVerdict) -> None:
        write = render_sql_write(
            _UPSERT_WRITE, cfg.service, tier,
            NON_DAILY_STATE_CODE[verdict.state], cfg.check,
            verdict.missing_count, json.dumps(verdict.missing_detail),
            (self._next_check_at() if verdict.state == "missing"
             else None))
        await conn.execute(write.sql, *write.params)

    async def _record_rerun(self, conn, service: str) -> None:
        write = render_sql_write(_RECORD_RERUN_WRITE, service,
                                 self._next_check_at())
        await conn.execute(write.sql, *write.params)

    def _fetch_states(self) -> dict[str, dict]:
        """The current state rows, keyed by service (sync face over the
        shared view — the inventory + backfill reads)."""
        return asyncio.run(self._fetch_states_async())

    async def _fetch_states_async(self) -> dict[str, dict]:
        view = render_sql_view(_STATE_VIEW)
        conn = await get_db_connection_async()
        try:
            rows = await conn.fetch(view.sql, *view.params)
        finally:
            await conn.close()
        states: dict[str, dict] = {}
        for row in rows:
            state = dict(row)
            detail = state.get("missing_detail")
            state["missing_detail"] = (json.loads(detail)
                                       if isinstance(detail, str)
                                       else detail)
            states[str(state["service"])] = state
        return states

    def _fetch_remaining(self) -> dict[str, dict[str, list[str]]]:
        """The capped not-done sample per service (sync face over the
        remaining view): service -> {chunks: [...], units: [...]} —
        what remains at the resume grain and at the data grain, failed
        first."""
        return asyncio.run(self._fetch_remaining_async())

    async def _fetch_remaining_async(
            self) -> dict[str, dict[str, list[str]]]:
        view = render_sql_view(_REMAINING_VIEW, sample=_REMAINING_SAMPLE)
        conn = await get_db_connection_async()
        try:
            rows = await conn.fetch(view.sql, *view.params)
        finally:
            await conn.close()
        out: dict[str, dict[str, list[str]]] = {}
        for row in rows:
            items = out.setdefault(
                str(row["service"]), {"chunks": [], "units": []})
            # parent_key set = a data unit; NULL = a top-level chunk
            level = "units" if row["parent_key"] is not None else "chunks"
            items[level].append(str(row["chunk_key"]))
        return out

    # ------------------------------------------------------------------
    # backfill (POST /non-daily/backfill)
    # ------------------------------------------------------------------

    def backfill(self, req: NonDailyBackfillRequest
                 ) -> NonDailyBackfillResponse:
        """The weekend drive: evaluate every task, then re-run each DUE
        missing re-run-eligible task (state missing, next_check_at
        arrived) through the run registry — module + tier step args +
        rerun_args — poll it to its exit, re-check the task, and record
        the attempt + the next weekly gate. ONE drive at a time."""
        if not self._backfill_lock.acquire(blocking=False):
            raise HTTPException(
                status_code=409,
                detail="a non-daily backfill drive is already running")
        try:
            return self._backfill_locked(req)
        finally:
            self._backfill_lock.release()

    def _backfill_locked(self, req: NonDailyBackfillRequest
                         ) -> NonDailyBackfillResponse:
        configs = NonDailyCheckConfig.load_all()
        asyncio.run(self._evaluate_configs(configs))
        states = self._fetch_states()
        now = datetime.now(CHINA_TZ)
        due: list[tuple[str, dict]] = []
        for service, state in sorted(states.items()):
            if state.get("state_label") != "missing":
                continue
            if state.get("tier") not in RERUN_ELIGIBLE_TIERS:
                continue
            due_at = _as_shanghai(state.get("next_check_at"))
            if due_at is not None and due_at <= now:
                due.append((service, state))
        reruns: list[NonDailyBackfillRerun] = []
        for service, state in due:
            step = self._tier_step(service)
            if step is None:
                logger.warning("non-daily backfill: %s not found in its "
                               "tier file — skipping", service)
                continue
            cfg = configs.get(service)
            args = list(step.args) + (list(cfg.rerun_args)
                                      if cfg else [])
            record = NonDailyBackfillRerun(
                service=service, tier=step.tier, module=step.script,
                args=args, dry_run=req.dry_run)
            # a STILL-RUNNING chunked repair is not re-driven: the
            # evaluate pass's reaper already flipped dead runs to
            # interrupted, so run_state=1 means a live child holds the
            # repair set — spawning again would only dedupe (or worse,
            # double-run a no-parallel-guard module). The ledger shows
            # its progress; the interrupted ones ARE driven (the fresh
            # child resumes past the ledger's done chunks).
            if state.get("run_state") == NON_DAILY_RUN_STATE_CODE["running"]:
                record.submitted = False
                logger.info("non-daily backfill: %s repair already in "
                            "flight (%d/%d chunks done) — not re-driven",
                            service, state.get("chunks_done", 0),
                            state.get("chunks_total", 0))
                reruns.append(record)
                continue
            record.resumed = (
                state.get("run_state")
                == NON_DAILY_RUN_STATE_CODE["interrupted"])
            record.chunks_done_at_drive = state.get("chunks_done", 0)
            if not req.dry_run:
                record.submitted, record.exit_code, record.yields = (
                    self._drive_rerun(service, step.script, args,
                                      step.src_host))
                record.state_after = self._recheck_one(configs, service)
            reruns.append(record)
        yields = sum(r.yields for r in reruns)
        inflight = sum(1 for r in reruns
                       if not r.submitted and not req.dry_run)
        detail = (f"{len(due)} due task(s), "
                  f"{'dry run' if req.dry_run else f'{len(reruns)} driven'}"
                  f": {', '.join(r.service for r in reruns) or 'none'}")
        if inflight:
            detail += f"; {inflight} already in flight (not re-driven)"
        if yields:
            detail += (f"; {yields} give-way stop(s) (higher-priority "
                       f"runs)")
        logger.info("non-daily backfill: %s", detail)
        return NonDailyBackfillResponse(
            evaluated=len(configs),
            missing=sum(1 for s in states.values()
                        if s.get("state_label") == "missing"),
            due=[service for service, _ in due], reruns=reruns,
            detail=detail)

    def _drive_rerun(self, service: str, module: str, args: list[str],
                     src_host: str | None) -> tuple[bool, int | None, int]:
        """Submit one re-run AT ITS OWNING AREA SERVER (POST /jobs/run
        there — its registry dedupes, the per-service max_parallel and
        the module's single-instance lock all still apply) and poll it
        to its exit there. The re-run GIVES WAY to the orchestration
        priority board (the module's service_config ``priority`` plus
        the tier step's ``src_host``): it waits out a strictly
        higher-priority orchestration run — or ANY same-src run —
        before its submit, and one arriving MID-RUN stops the child
        (owning-server stop), waits the blocker out, and resumes it as
        a fresh child of the same tag — the chunk ledger (the fresh
        child's ChunkProgress.begin reconciles the predecessor's done
        chunks) makes the resumed run pick up where the stop left off.
        The running child
        sits ON the board (register_claim; released in a finally) so
        the runner's own steps give way to it symmetrically. Records
        the attempt + next weekly gate whatever the exit. Returns
        (submitted, exit_code, yields)."""
        label = f"non-daily rerun {service}"
        tag = (f"non-daily:{service}:"
               f"{datetime.now(CHINA_TZ).strftime('%Y%m%d')}")
        priority = priority_for(module)
        yields = 0
        self._wait_priority_clear(priority, src_host, tag, label)
        try:
            route = self._router.route(module)
        except UnroutedModuleError as exc:
            logger.error("non-daily backfill: %s unrouted (%r) — "
                         "not submitted", service, exc)
            return False, None, 0
        try:
            entry_tag, already = self._steps.submit(route, module, args,
                                                    tag)
        except Exception:  # noqa: BLE001 — one task's submit failure
            logger.exception(  # must not abort the drive
                "non-daily backfill: submit failed for %s at %s", service,
                route.base_url)
            return False, None, 0
        if already:
            logger.info("non-daily backfill: %s deduped to an in-flight "
                        "run (%s)", service, entry_tag)
        # On the board from submit to exit — the runner's steps see
        # this re-run's priority rank and src_host like any other run's
        # child; the finally releases it on EVERY exit path (exit,
        # abandon, resume-submit failure, an escaped exception).
        self._orchestration.register_claim(tag, priority, src_host, label)
        try:
            code: int | None = None
            unreachable_since: float | None = None
            while True:
                try:
                    status = self._steps.status_many(
                        route, [entry_tag]).get(entry_tag)
                    unreachable_since = None
                except Exception:  # noqa: BLE001 — owning server
                    # unreachable: bounded like the chain (a dead area
                    # fails the rerun like a lost run)
                    now_mono = time.monotonic()
                    if unreachable_since is None:
                        unreachable_since = now_mono
                    elif (now_mono - unreachable_since
                            >= _UNREACHABLE_CAP_S):
                        logger.error(
                            "non-daily backfill: %s owning server %s "
                            "unreachable for %.0fs — rerun abandoned "
                            "(unknown exit; the audit row stays open)",
                            service, route.base_url,
                            now_mono - unreachable_since)
                        code = None
                        break
                    logger.warning(
                        "non-daily backfill: status poll of %s at %s "
                        "failed; retrying (%.0fs)", service,
                        route.base_url, now_mono - unreachable_since)
                    time.sleep(_RERUN_POLL_S)
                    continue
                if status is not None and status.get("running", True):
                    blocker = self._priority_blocker(priority, src_host,
                                                     tag)
                    if blocker is None:
                        time.sleep(_RERUN_POLL_S)
                        continue
                    yields += 1
                    logger.warning(
                        "non-daily backfill: %s (P%d) — %s — stopping "
                        "to give way (yield %d)", label, priority,
                        blocker, yields)
                    try:
                        self._steps.stop(route, entry_tag)
                    except Exception as exc:  # noqa: BLE001 — the stop
                        # is best effort; the await bounds it
                        logger.warning(
                            "non-daily backfill: stop of %s at %s "
                            "failed: %s", service, route.base_url, exc)
                    self._await_run_exit(entry_tag, route, label)
                    self._wait_priority_clear(priority, src_host, tag,
                                              label)
                    try:
                        entry_tag, already = self._steps.submit(
                            route, module, args, tag)
                    except Exception:  # noqa: BLE001 — a failed resume
                        # is the rerun's own failure
                        logger.exception(
                            "non-daily backfill: resume submit failed "
                            "for %s", service)
                        code = None
                        break
                    logger.info("non-daily backfill: %s resumed (%s)",
                                service, entry_tag)
                    continue
                code = status.get("exit_code") if status else None
                break
        finally:
            self._orchestration.release_claim(tag)
        asyncio.run(self._record_rerun_async(service))
        logger.info("non-daily backfill: %s rerun exit %s (%d give-way "
                    "stop(s))", label, code, yields)
        return True, code, yields

    # ------------------------------------------------------------------
    # priority give-way (the runner holds the priority board)
    # ------------------------------------------------------------------

    def _priority_blocker(self, priority: int, src_host: str | None,
                          own_tag: str) -> str | None:
        """The blocker for this re-run on the orchestration board, if
        any (None = clear to run): a claim STRICTLY above ``priority``
        as before, or any claim on the SAME ``src_host`` — same-src
        children never overlap regardless of rank (the equal-priority
        case the rank alone cannot order). ``own_tag`` excludes this
        re-run's own registered claim; equal-priority, different-src
        claims never block."""
        board = self._orchestration.priority_claims(own_tag)
        top = max((p for p in board.claims if p > priority), default=None)
        if top is not None:
            return f"{board.claims[top][0]} [P{top}]"
        if src_host:
            busy = board.src_claims.get(src_host)
            if busy:
                return f"src {src_host} busy: {busy[0]}"
        return None

    def _wait_priority_clear(self, priority: int, src_host: str | None,
                             tag: str, label: str) -> None:
        """Block while a strictly higher-priority — or same-src —
        orchestration run is in flight (the give-way BEFORE a submit —
        the blocker finishes, then the non-daily task starts/resumes)."""
        blocker = self._priority_blocker(priority, src_host, tag)
        if blocker is None:
            return
        logger.info("non-daily backfill: %s (P%d) giving way to "
                    "run %s — waiting", label, priority, blocker)
        polls = 0
        while True:
            blocker = self._priority_blocker(priority, src_host, tag)
            if blocker is None:
                break
            polls += 1
            if polls % _LANE_LOG_EVERY == 0:
                logger.info("non-daily backfill: %s blocker %s still "
                            "running — waiting", label, blocker)
            time.sleep(_RERUN_POLL_S)
        logger.info("non-daily backfill: %s priority board clear — "
                    "resuming", label)

    def _await_run_exit(self, entry_tag: str, route, label: str) -> None:
        """Poll one tag AT ITS OWNING SERVER to its exit (a give-way-
        stopped child: SIGTERM grace then SIGKILL bounds the child; the
        cap only guards a stalled registry sweep)."""
        deadline = time.monotonic() + _STOP_EXIT_CAP_S
        while time.monotonic() < deadline:
            try:
                status = self._steps.status_many(
                    route, [entry_tag]).get(entry_tag)
            except Exception:  # noqa: BLE001 — unreachable: keep waiting
                status = {"running": True}
            if status is None or not status.get("running", True):
                return
            time.sleep(_RERUN_POLL_S)
        logger.error("non-daily backfill: %s stopped child %s still "
                     "running at the %ss cap", label, entry_tag,
                     _STOP_EXIT_CAP_S)

    async def _record_rerun_async(self, service: str) -> None:
        conn = await get_db_connection_async()
        try:
            await self._record_rerun(conn, service)
        finally:
            await conn.close()

    def _recheck_one(self, configs: dict[str, NonDailyCheckConfig],
                     service: str) -> str:
        cfg = configs.get(service)
        if cfg is None:
            return "unknown"
        verdicts = asyncio.run(self._evaluate_configs({service: cfg}))
        return verdicts[service].state

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _tier_step(service: str):
        """The service's (tier, step) from the non-daily tier files —
        the module + args the backfill re-runs (its give-way priority
        comes from the module's service_config entry, not the step; its
        give-way src_host comes from the step itself). None when
        absent."""

        class _TierStep(BaseModel):
            tier: str
            script: str
            args: list[str] = Field(default_factory=list)
            src_host: str | None = None

        for tier in NON_DAILY_TIERS:
            try:
                plan = OrchestrationRunner.plan(tier)
            except HTTPException:
                continue
            for step in plan.steps:
                if step.script == service:
                    return _TierStep(tier=tier, script=step.script,
                                     args=list(step.args),
                                     src_host=step.src_host)
        return None

    @staticmethod
    def _next_check_at() -> datetime:
        """The next Saturday 05:00 Asia/Shanghai STRICTLY after now —
        the missing-state re-check gate; the drive itself bumps it +7d
        per attempt (the weekly retry interval)."""
        now = datetime.now(CHINA_TZ)
        days_ahead = (5 - now.weekday()) % 7  # Saturday == 5
        candidate = (now + timedelta(days=days_ahead)).replace(
            hour=_BACKFILL_HOUR, minute=_BACKFILL_MINUTE, second=0,
            microsecond=0)
        if candidate <= now:
            candidate += _RETRY_INTERVAL
        return candidate


def _next_month(cursor: date) -> date:
    year, month = cursor.year, cursor.month + 1
    if month > 12:
        year, month = year + 1, 1
    return date(year, month, 1)


def _prev_month(cursor: date) -> date:
    year, month = cursor.year, cursor.month - 1
    if month < 1:
        year, month = year - 1, 12
    return date(year, month, 1)


def _as_shanghai(value) -> datetime | None:
    """A state-row timestamptz as a Shanghai-aware datetime (asyncpg
    returns aware UTC datetimes; a naive one is treated as UTC)."""
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _iso_or_none(value) -> str | None:
    return value.isoformat() if isinstance(value, datetime) else None


router = APIRouter(tags=["non-daily"])


@router.get("/non-daily", response_model=NonDailyInventoryResponse)
def non_daily_inventory(request: Request) -> NonDailyInventoryResponse:
    return request.app.state.non_daily.inventory()


@router.post("/non-daily/reap", response_model=NonDailyReapResponse)
def non_daily_reap(request: Request) -> NonDailyReapResponse:
    """The dead-run reaper alone: a chunked run still marked running
    whose child is gone (no live heartbeat — a recorded stop, or a
    beat older than the staleness bound) is set interrupted, its
    running rows back to pending. A progress READER asks for it right
    before it reads (the board's and the stream's polls, throttled on
    the API side) — before this the only regular reaper was the
    Saturday evaluate pass, so a killed crawl read `running` on the
    board for days."""
    ops: NonDailyOps = request.app.state.non_daily
    return NonDailyReapResponse(reaped_chunks=ops.reap_dead_runs())


@router.post("/non-daily/evaluate",
             response_model=NonDailyEvaluateResponse)
def non_daily_evaluate(request: Request) -> NonDailyEvaluateResponse:
    return request.app.state.non_daily.evaluate()


@router.post("/non-daily/backfill", response_model=NonDailyBackfillResponse)
def non_daily_backfill(request: Request,
                       req: NonDailyBackfillRequest | None = None
                       ) -> NonDailyBackfillResponse:
    return request.app.state.non_daily.backfill(
        req or NonDailyBackfillRequest())
