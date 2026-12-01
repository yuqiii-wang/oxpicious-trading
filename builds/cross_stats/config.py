"""Configuration constants for builds.cross_stats.

Pure constants — no SQL building, no I/O.
"""
from __future__ import annotations

# ---------------------------------------------------------------------------
#  Tables
# ---------------------------------------------------------------------------
TABLE = "stats.cross_stats"
DATES_MAP_TABLE = "stats.cross_stats_dates"
# Per-(sec_type, code) rollup the API reads instead of re-aggregating the
# main table per request (~30s live). Maintained by _summary.py — see
# database/sql/stats/15_cross_stats_code_summary.sql.
SUMMARY_TABLE = "stats.cross_stats_code_summary"
# Per-(sec_type, benchmark_code, code) rollup of the LATEST
# code_sec_shared_weight — the sec-alloc-live attribution cs_weight read
# (was a ~28s DISTINCT ON scan of the main table per request). Maintained
# by _summary.py — see
# database/sql/stats/21_cross_stats_benchmark_weight_summary.sql.
WEIGHT_SUMMARY_TABLE = "stats.cross_stats_benchmark_weight_summary"

# Secondary (sec_type, date) index — NOT in the DDL; post-created by the
# pipeline after the bulk COPY (a live-maintained index costs far more
# during a multi-million-row load than one rebuild at the end).
SEC_TYPE_DATE_INDEX = "idx_cross_stats_sec_type_date"
SEC_TYPE_DATE_INDEX_SQL = (
    f"CREATE INDEX IF NOT EXISTS {SEC_TYPE_DATE_INDEX} "
    f"ON {TABLE} (sec_type, date)"
)

# ---------------------------------------------------------------------------
#  Pair-grain universe (parity with the migrated sec_alloc pipeline)
# ---------------------------------------------------------------------------
# Benchmark selection: keep ALL broad-market indices + top-N highest-traded
# non-broad indices (ranked by aggregate ETF turnover). Bounds the
# subject x benchmark cross product while retaining the most liquid
# sector/industry benchmarks.
TOP_N_NON_BROAD = 3

# Rolling-correlation windows (trading days); materialized ONLY on the
# stride-20 grid. min_periods = max(2N/3, 3) allows up to 1/3 NaN.
CORR_WINDOWS = (20, 60, 252)
COMPUTE_CORR: bool = False  # corr OFF by default (dedicated --corr build)

# ---------------------------------------------------------------------------
#  Incremental target-date completeness gate (runner step 1)
# ---------------------------------------------------------------------------
# A target date is registered on its FIRST write and never revisited. It
# used to be written as soon as ANY broad index had a close for it — the
# same evening, from the SSE/SZSE EOD alone, because the CSIndex EOD lands
# only the next day — so every such date was registered with SSE-only
# subjects and no CSI benchmark (930903 among them). A date inside the
# last DATE_CLOSE_REF_DAYS is now HELD until the share of index codes
# holding a close reaches DATE_CLOSE_QUORUM_PCT of the reference count
# (the window maximum — 523 of 523 on a complete day, ~258 on the
# evening's SSE-only state), and written best-effort with a warning once
# it is DATE_HOLD_PATIENCE_BD trading days old, so a date whose source
# never completes does not stay missing forever. Older dates are not
# judged (any closes make them writable, as before).
DATE_CLOSE_QUORUM_PCT: int = 95
DATE_CLOSE_REF_DAYS: int = 45
DATE_HOLD_PATIENCE_BD: int = 3

# ---------------------------------------------------------------------------
#  Industry grain (parity with the migrated broad-market attributions)
# ---------------------------------------------------------------------------
# Session tuning for the big industry INSERT...SELECT (hash aggregate over
# the cross_stats pair rows + liquidity join). Session-scoped.
SET_WORK_MEM_SQL = "SET work_mem = '512MB'"
SET_MAINTENANCE_WORK_MEM_SQL = "SET maintenance_work_mem = '512MB'"

_DESCRIPTION = (
    "Cross-security composition overlap + non-shared-turnover stats "
    "(stats.cross_stats). PAIR grain (sec_type='index'): per "
    "(code, benchmark_code, date) — code_sec_shared_weight and "
    "benchmark_sec_shared_weight from the LATEST stats.sec_composition "
    "snapshot overlap (stocks held by BOTH subject and benchmark; "
    "zero-overlap pairs explicit (0,0)); corr_20d/60d/252d Pearson close "
    "correlations on stride-20 grid dates (--corr build). ETF-market "
    "liquidity is NOT stored — the amounts are verbatim "
    "stats.index_exts.total_etf_trading_amount copies and the bench/code "
    "ratio (+ MA5) derives from them, so consumers join index_exts at "
    "read time. INDUSTRY grain (sec_type='industry', code=industry_id): "
    "industry union overlap vs broad-market benchmarks — "
    "code_sec_shared_weight = SUM of member indices' pair shared weights "
    "(can exceed 100), benchmark_sec_shared_weight = benchmark weight on "
    "the industry stock UNION (union, no member double-counting), plus "
    "non_shared_trading_amount = benchmark turnover (stats."
    "index_basic_stats) − shared-stock turnover (stock contributes only "
    "with a non-NULL close that date; the former "
    "benchmark_non_this_industry_trading_amt — split inputs not "
    "materialized). Temporal convention: LATEST composition snapshot for "
    "ALL dates. Built by builds.cross_stats (incremental missing-dates / "
    "--force / --corr)."
)


def description() -> str:
    return _DESCRIPTION
