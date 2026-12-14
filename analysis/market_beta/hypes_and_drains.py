"""Internal hypes_and_drains step for analysis.market_beta.

Pre-computes the top-5 (HYPE) + bottom-5 (DRAIN) industries ranked by their
hype (industry_return - benchmark_return) relative to a BROAD-MARKET benchmark
over a trailing window, for every (date, benchmark_code, period, weighting).

Populates analysis.industry_hypes_and_drains with 10 rows per
(date, benchmark_code, period, weighting): rank 1..5 HYPE + rank 1..5 DRAIN.

BENCHMARKS
  Uses ALL broad-market benchmarks that appear in analysis.industry_attributions
  (i.e. all benchmark_codes with is_broad_market=TRUE in stats.sec_index_tags).
  This is the SAME set offered by the Benchmark Attribution dropdown — the UI
  reuses the same Autocomplete.

METHODOLOGY (hype = industry_return - benchmark_return)
  The industry return is the SHARED PORTFOLIO's return (the benchmark
  members that belong to the industry), recovered by inverting the daily
  return-decomposition identity — NOT by inverting the materialized
  rolling_{N}days_price column. Inverting the rolling column amplifies
  its construction artifacts (clamped / NULL->0 daily returns, exp/ln
  compounding) by (1-swf)/swf, which for narrow industries (swf < 1%)
  yields +-hundreds-of-percent noise that flooded both ranking sides
  (fixed 2026-09-13; the daily identity inverts cleanly because the
  non-industry daily price column was built FROM it).

  For each (date, industry, benchmark, period N):
    bench_return_1d       = close[t] / close[t-1] - 1
    non_industry_return_1d = benchmark_non_this_industry_price[t]
                             / close[t-1] - 1
                             (the build materializes the level as
                             price[t] = close[t-1] * (1 + r_t) — dividing
                             by the PREVIOUS BENCHMARK CLOSE recovers r_t
                             exactly; dividing by the industry price's own
                             previous level instead compounds a cross-term
                             that random-walks to ~±20% error over the
                             window and flips industries between sides)
    swf                    = benchmark_shared_weight / 100.0
    shared_return_1d       = (bench_return_1d
                              - (1 - swf) * non_industry_return_1d) / swf
    industry_return_Nd     = 100 * exp(SUM ln(1 + shared_return_1d))
                             over the trailing N trading-day rows - 100
                             (window must be FULL — COUNT = N; daily
                             returns outside (-0.5, 0.5] contribute 0,
                             the same convention as the attributions
                             build's rolling columns)
    benchmark_return_Nd    = benchmark.close[t] / benchmark.close[t-N] - 1
    hype                   = industry_return_Nd - benchmark_return_Nd

  Positive hype = HYPE (industry's shared stocks outperformed the benchmark);
  negative = DRAIN (underperformed).

  Industries with a NULL shared_return_Nd (swf = 0, no overlap with the
  benchmark, or insufficient history for the full N-row window) are
  excluded from ranking.

WEIGHTING VARIANTS
  Two weighting variants are materialized, one per attribution_type:
    'equal'       (attribution_type='equal'):       metric_value = hype
    'amt'         (attribution_type='trading_amt'): metric_value = hype * shared_trading_amt

  The daily decomposition inputs (shared weight / non-industry price /
  non-industry trading amount) are IDENTICAL on both attribution_types'
  rows — the attributions build writes the same daily columns per type —
  so ONE input frame (attribution_type='trading_amt', the canonical set
     the count_source guard query has always keyed on) feeds BOTH
     weightings; only metric_value differs. Emitting a weighting for a (benchmark, date,
  industry) present in either type's rows therefore matches the former
  per-type INSERTs (both types are always written over the same keys by
  run_attributions).

PERIODS: {5, 20, 60, 120, 252, 504}. 120d is the UI default. The 120d
column on industry_attributions is added by 08_industry_hypes_and_drains.sql
and populated by the attributions step (ROLLING_WINDOWS includes 120).

INCREMENTAL MODE (2026-11-25 — the daily run's dominant cost)
  The step used to truncate-then-recompute on EVERY run (~18 min: the
  full-history frames + 8.3M-row ranking rebuild) even though a daily
  run only adds one trading date. Rankings are deterministic per-date
  functions of source rows at or before that date (trailing windows),
  so the mode is now the repo default:
    - missing-date detection: guard-scope source dates not covered by a
      per-date ranking in the table, floored at the table's own
      MIN(date) (pre-first-window dates legitimately emit nothing; an
      empty table falls back to a full build);
    - refresh dates: the dates whose industry_attributions rows the
      attributions step REWROTE this run are re-ranked as well (the
      caller passes run_attributions' return value), widened forward
      over the trailing windows they reach — the missing-date scan
      alone only sees dates with NO ranking, so a replaced date would
      keep rankings derived from its old rows;
    - warm-up-scoped fetch: the frames are fetched from the
      LOOKBACK_TRADING_DAYS (510td, covering the 504-day window) +
      45d-margin date before the earliest missing date — reuses the
      attributions step's fetch_incremental_lookback_date;
    - write boundary: the computed frame is filtered to the missing
      dates, those dates' rows (if any) are purged (racing-writer
      insurance), and the slice is COPY-inserted;
    - seasonal: only the affected 'YYYY-MM' months are purged +
      re-fetched from the stored per-date rows + re-ranked (a month's
      peak depends on ALL its dates, never just the new ones).
  force=True keeps the full truncate-then-recompute (called after an
  attributions force rebuild changed historical values).

PIPELINE (pandas vectorized — migrated 2026-09-25 from the former
per-(benchmark, period, weighting) server-side INSERT...SELECT, whose
CASE WHEN guards + window arithmetic now live here):
  1. Guard: bail out if industry_attributions has no broad-market rows
     with daily non-industry price data.
  2. Mode: incremental (default) detects the missing dates first and
     skips everything when there are none — the steady-state daily run
     costs seconds. force skips detection.
  3. Fetch three RAW frames (no SQL-side computation), scoped to the
     510td+45d warm-up floor in incremental mode, full history in force:
       bench_daily  — (benchmark, date) close + trading_amount;
       attr_daily   — (benchmark, date, industry) daily decomposition
                      columns;
       label pairs  — industry_id -> industry_label.
  4. Vectorized compute (cudf.pandas-accelerated under the __main__
     bootstrap): LAG returns via groupby shift, the daily identity
     inversion, per-period exp/ln rolling compounding via
     grouped_rolling_agg (FULL-window gate = rolling count == N),
     hype / metric_value per weighting, and the HYPE/DRAIN top-5 via
     stable sort + groupby cumcount. Incremental: filter the frame to
     the missing dates.
  5. Write: force truncates + ONE chunked CSV COPY into
     industry_hypes_and_drains; incremental purges the missing dates'
     rows (idempotence insurance) + COPY-inserts the slice (rank on
     UNROUNDED metric_value, store ROUNDed to 6 — the former SQL ranked
     pre-ROUND and rounded in the final SELECT, identical).
  6. Upsert analysis.analysis_identity + sanity summary.
  7. Seasonal (monthly) aggregation — same compute from the stored
     (rounded) per-date rows: per (month, benchmark, period, weighting,
     side, industry) peak = MAX (HYPE) / MIN (DRAIN), rank top-5.
     force: truncate + rebuild all months; incremental: purge + rebuild
     only the affected months.

Tie note: the former ROW_NUMBER() ORDER BY metric_value DESC/ASC had no
deterministic tiebreak (Postgres leaves equal-key order unspecified); the
stable-sort + cumcount equivalent keeps the input row order for exact
ties (measure-zero at the rank-5 boundary; metrics stored at 6dp).

This module is an INTERNAL step of analysis.market_beta — it is
invoked from __main__.py after the attributions step, reusing the same DB
connection. It is NOT a standalone runnable.
"""
from __future__ import annotations

import datetime
import gc
import time
from bisect import bisect_right
from collections.abc import Collection

import numpy as np
import pandas as pd

from _common.build_commons import (
    rec_cols,
    truncate_table_async,
)
from _common.sql_views import render_sql_view
from _common.db_commons import (
    chunked_purge_async,
    copy_frame_chunked_async,
)
from _common.df_utils import (
    epoch_col_to_dt64,
    grouped_rolling_agg,
    host_array,
)
from _common.labels import (
    RANK_SIDE_CODE,
    WEIGHTING_CODE,
    WEIGHTING_LABEL,
)
from analysis._common import upsert_analysis_identity
from analysis.market_beta.attributions.queries import (
    fetch_incremental_lookback_date,
)

import logging
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
#  Configuration
# ---------------------------------------------------------------------------

TABLE = "analysis.industry_hypes_and_drains"
SEASONAL_TABLE = "analysis.industry_hypes_seasonal"
ANALYSIS_NAME = "industry_hypes_and_drains"
ANALYSIS_DESCRIPTION = (
    "Pre-computed top-5 (HYPE) + bottom-5 (DRAIN) industries ranked by "
    "hype (industry_return - benchmark_return) relative to a BROAD-MARKET "
    "benchmark over a trailing window. One row per (date, benchmark_code, "
    "period_days, weighting, rank_side, rank). Two weighting variants: "
    "'equal' (metric_value = hype, attribution_type='equal') and 'amt' "
    "(metric_value = hype * shared_trading_amt, attribution_type="
    "'trading_amt'). hype = industry_return_Nd - benchmark_return_Nd "
    "where industry_return_Nd is the shared portfolio's trailing-N-day "
    "return, recovered by inverting the DAILY decomposition identity "
    "(shared_return_1d = (bench_1d - (1-swf)*non_ind_1d) / swf, swf = "
    "benchmark_shared_weight / 100) and compounding over the full N-row "
    "window — never by inverting the materialized rolling column, whose "
    "construction artifacts the 1/swf inversion would amplify into noise. "
    "period_days in {5, 20, 60, 120, 252, 504} (120 default). Built by "
    "analysis.market_beta.hypes_and_drains (internal step: incremental "
    "missing-date recompute with a 510td-scoped warm-up fetch; force "
    "truncates and rebuilds from full history). Depends on "
    "analysis.industry_attributions (incl. the daily "
    "benchmark_non_this_industry_price column) being populated first."
)

# Trailing windows (trading days). Must match the rolling_{N}days_price
# columns materialized in analysis.industry_attributions (see
# attributions.ROLLING_WINDOWS). 120d is the UI default.
PERIODS: tuple[int, ...] = (5, 20, 60, 120, 252, 504)

# Output column order (mirrors the former INSERT column list).
HD_COLUMNS: list[str] = [
    "date", "benchmark_code", "period_days", "weighting", "rank_side",
    "rank", "industry_id", "industry_label", "metric_value",
    "shared_trading_amt", "benchmark_return_nd", "industry_return_nd",
    "benchmark_shared_weight",
]
HD_FLOAT_COLUMNS = [
    "metric_value", "shared_trading_amt", "benchmark_return_nd",
    "industry_return_nd", "benchmark_shared_weight",
]
SEASONAL_COLUMNS: list[str] = [
    "season_qkey", "season_year", "season_month", "season_start",
    "season_end", "benchmark_code", "period_days", "weighting",
    "rank_side", "rank", "industry_id", "industry_label",
    "peak_metric_value",
]
SEASONAL_FLOAT_COLUMNS = ["peak_metric_value"]

# The rolling-window partition of the daily identity inversion: one
# series per (benchmark, industry) — the former per-benchmark INSERT's
# PARTITION BY industry_id, scoped by its benchmark_code parameter.
_GROUP_KEYS = ["benchmark_code", "industry_id"]


# ---------------------------------------------------------------------------
#  Raw-input SQL (fetch only — every computation lives in pandas below)
# ---------------------------------------------------------------------------

# The read-side fetches live in sql views (rendered via
# _common.sql_views):
#
#   analysis/market_beta/hypes_and_drains/broad_market_benchmarks — all
#     broad-market benchmark codes that have industry_attributions data
#     (filter on attribution_type='trading_amt' to avoid duplicate
#     benchmarks — each benchmark appears once per attribution_type).
#
#   analysis/market_beta/hypes_and_drains/count_source — the guard: bail
#     out early if industry_attributions is empty / missing OR the DAILY
#     non-this-industry price column (the raw material for the daily
#     identity inversion) has not been populated; filter on
#     attribution_type='trading_amt' to avoid duplicate counting.
#
#   analysis/market_beta/hypes_and_drains/bench_daily — per-(benchmark,
#     date) benchmark legs (close + trading_amount); the LAG returns (1d +
#     per-period Nd) are computed in pandas (_compute_bench_frame) with
#     the former CTE's NULLIF/CASE semantics. Rows keep close IS NOT NULL
#     so the row space — and thus every LAG window position — is
#     identical.
#
#   analysis/market_beta/hypes_and_drains/attr_daily — (benchmark, date,
#     industry) daily decomposition legs, attribution_type='trading_amt'
#     only — BOTH weightings read these identical daily columns (see the
#     module docstring's WEIGHTING VARIANTS); the 'equal' rows would
#     duplicate the same values. The broad-market scope is an IN-subquery,
#     NOT a JOIN: sec_index_tags is keyed (code, sector_id, industry_id)
#     and a benchmark can carry SEVERAL broad-market tag rows (e.g.
#     000001 = BROAD_SSE + benchmark_broadmarket) — a JOIN would fan every
#     attribution row out per tag row (the former per-benchmark INSERT
#     never joined this table; only its DISTINCT benchmark-list /
#     >0-count guard queries did, whose semantics absorb the fan-out).
#     The shared_return_1d inversion + per-period compounding are computed
#     in pandas (_compute_shared_daily / _compute_shared_nd).
#
#   analysis/market_beta/hypes_and_drains/industry_labels —
#     industry_id -> industry_label pairs (the former industry_label CTE).


# ---------------------------------------------------------------------------
#  Fetch
# ---------------------------------------------------------------------------

async def _fetch_frames(conn, read_conn, benchmark_codes: list[str], *,
                        min_date: datetime.date) -> tuple[
        pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Fetch the three raw frames (epoch-transport + float casts).

    ``conn`` serves the attr_daily read (analysis.industry_attributions —
    the attributions step wrote it THIS run, so it must not ride the
    replica); ``read_conn`` (lag-gated replica route) serves the two
    SOURCE reads. Dates arrive as native float8
    (extract(epoch)::float8 — the DB-read convention) and are
    materialized to datetime64[us] in ONE host pass; NUMERIC legs arrive
    as Decimal and are cast to float64 vectorized.

    ``min_date`` is the inclusive fetch floor: the 510td+45d warm-up
    start of the earliest missing target date (incremental) or
    1900-01-01 (force — whole history, predicate matches every row).
    """
    # bench_daily view: analysis/market_beta/hypes_and_drains/bench_daily;
    # attr_daily view: analysis/market_beta/hypes_and_drains/attr_daily;
    # industry_labels view: analysis/market_beta/hypes_and_drains/industry_labels.
    view_bench = render_sql_view(
        "analysis/market_beta/hypes_and_drains/bench_daily",
        benchmark_codes=benchmark_codes,
        min_date=min_date,
    )
    # SOURCE read (stats.index_basic_stats) — read conn.
    bench_rows = await read_conn.fetch(view_bench.sql, *view_bench.params)
    view_attr = render_sql_view(
        "analysis/market_beta/hypes_and_drains/attr_daily",
        min_date=min_date,
    )
    # Written by the attributions step earlier this run — own conn.
    attr_rows = await conn.fetch(view_attr.sql, *view_attr.params)
    view_labels = render_sql_view(
        "analysis/market_beta/hypes_and_drains/industry_labels",
    )
    # SOURCE read (stats.sec_classification) — read conn.
    label_rows = await read_conn.fetch(view_labels.sql)

    bench_df = pd.DataFrame(
        rec_cols(bench_rows),
        columns=["benchmark_code", "date", "close", "trading_amount"],
    )
    attr_df = pd.DataFrame(
        rec_cols(attr_rows),
        columns=["benchmark_code", "date", "industry_id",
                 "benchmark_shared_weight", "non_ind_price", "non_ind_amt"],
    )
    label_df = pd.DataFrame(
        rec_cols(label_rows),
        columns=["industry_id", "industry_label"],
    )

    for df in (bench_df, attr_df):
        df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    for col in ("close", "trading_amount"):
        bench_df[col] = bench_df[col].astype(float)
    for col in ("benchmark_shared_weight", "non_ind_price", "non_ind_amt"):
        attr_df[col] = attr_df[col].astype(float)
    return bench_df, attr_df, label_df


# ---------------------------------------------------------------------------
#  Compute (pure pandas / cuDF — vectorized)
# ---------------------------------------------------------------------------

def _compute_bench_frame(bench_df: pd.DataFrame) -> pd.DataFrame:
    """Add the benchmark LAG legs: prev close, 1d return, per-period Nd
    returns (the former bench_daily CTE).

    ``close / NULLIF(LAG(close[, N]) OVER (ORDER BY date), 0) - 1`` becomes
    a groupby shift + a zero-masked divisor (a NULL/zero lag -> NaN return,
    identical to the SQL CASE/NULLIF outcome).
    """
    df = bench_df.sort_values(
        ["benchmark_code", "date"], kind="mergesort"
    ).reset_index(drop=True)
    g = df.groupby("benchmark_code", sort=False)["close"]
    prev_close = g.shift(1)
    df["bench_prev_close"] = prev_close
    safe_prev = prev_close.where(prev_close != 0.0)
    df["bench_return_1d"] = df["close"] / safe_prev - 1.0
    for n in PERIODS:
        lag_n = g.shift(n)
        df[f"bench_return_nd_{n}"] = (
            df["close"] / lag_n.where(lag_n != 0.0) - 1.0
        )
    return df


def _compute_shared_daily(attr_df: pd.DataFrame,
                          bench_df: pd.DataFrame) -> pd.DataFrame:
    """Invert the DAILY decomposition identity per (benchmark, industry,
    date) — the former shared_daily CTE.

    NULL on any leg (weight NULL/0, bench prev close NULL/0, price NULL)
    -> NULL shared_return_1d, exactly the former CASE WHEN guard; the
    bench 1d return is non-NULL whenever that guard passes (close is
    NOT NULL in the bench row space), so it needs no extra leg.
    """
    m = attr_df.merge(
        bench_df[["benchmark_code", "date", "bench_prev_close",
                  "bench_return_1d", "trading_amount",
                  *[f"bench_return_nd_{n}" for n in PERIODS]]],
        on=["benchmark_code", "date"], how="inner",
    )
    m = m.sort_values(
        ["benchmark_code", "industry_id", "date"], kind="mergesort"
    ).reset_index(drop=True)

    weight = m["benchmark_shared_weight"]
    swf = weight / 100.0
    safe_prev = m["bench_prev_close"].where(m["bench_prev_close"] != 0.0)
    non_ind_1d = m["non_ind_price"] / safe_prev - 1.0
    guard = (
        weight.notna()
        & (weight != 0.0)
        & m["bench_prev_close"].notna()
        & (m["bench_prev_close"] != 0.0)
        & m["non_ind_price"].notna()
    )
    m["shared_return_1d"] = (
        (m["bench_return_1d"] - (1.0 - swf) * non_ind_1d) / swf
    ).where(guard)
    return m


def _compute_shared_nd(m: pd.DataFrame, n: int) -> pd.Series:
    """Compound the shared daily returns over the trailing n trading-day
    rows — the former shared_nd CTE, one window at a time.

    Window must be FULL: COUNT(shared_return_1d) OVER wnd = n (the
    ROWS-window clamps at the partition head, so partial heads fail the
    count too) — rolling(n, min_periods=n).count() == n is the same
    predicate. Daily returns outside (-0.5, 0.5] and NULLs contribute 0
    to the ln sum (the former inner CASE WHEN -> ELSE 0). np.log(1.0 + r)
    mirrors ln(1.0 + r) operation-for-operation.
    """
    r = m["shared_return_1d"]
    in_band = (r > -0.5) & (r <= 0.5)
    m["_ln_term"] = np.log(1.0 + r.where(in_band, 0.0))
    full_count = grouped_rolling_agg(
        m, _GROUP_KEYS, "shared_return_1d", n,
        min_periods=n, agg="count", sort=False,
    )
    ln_sum = grouped_rolling_agg(
        m, _GROUP_KEYS, "_ln_term", n,
        min_periods=n, agg="sum", sort=False,
    )
    nd = 100.0 * np.exp(ln_sum) - 100.0
    return nd.where(full_count == float(n))


def _rank_top5(part: pd.DataFrame, *, side: int) -> pd.DataFrame:
    """Top-5 rows of one (period, weighting) slice by metric_value —
    the former ranked CTE's ROW_NUMBER per date (DESC for HYPE, ASC for
    DRAIN), scoped here per (benchmark, date). ``side`` is the
    static.label_dim 'rank_side' SMALLINT code (0 HYPE / 1 DRAIN).

    Stable sort + groupby cumcount: equal metrics keep input row order
    (the SQL left equal-key order to the planner — see the docstring's
    tie note).
    """
    ascending = side == RANK_SIDE_CODE["DRAIN"]
    ordered = part.sort_values(
        ["benchmark_code", "date", "metric_value"],
        ascending=[True, True, ascending], kind="mergesort",
    )
    rank = ordered.groupby(
        ["benchmark_code", "date"], sort=False
    ).cumcount() + 1
    top = ordered[rank <= 5].copy()
    top["rank_side"] = np.int16(side)
    top["rank"] = rank[rank <= 5].astype("int64")
    return top


def _compute_hypes_and_drains(
    bench_df: pd.DataFrame,
    attr_df: pd.DataFrame,
    label_df: pd.DataFrame,
) -> pd.DataFrame:
    """Full per-date ranking frame for ALL (benchmark, period, weighting).

    One vectorized pass replaces the former benchmarks x periods x
    weightings INSERT loop: the daily legs are computed once, the
    per-period compounding once per window, and each (period, weighting)
    slice is ranked + emitted with the same columns / rounding the
    former INSERT SELECT produced.
    """
    if attr_df.empty or bench_df.empty:
        return pd.DataFrame(columns=HD_COLUMNS)

    m = _compute_shared_daily(attr_df, _compute_bench_frame(bench_df))
    if m.empty:
        return pd.DataFrame(columns=HD_COLUMNS)

    # Per-period compounded shared returns (one grouped-rolling pass each).
    for n in PERIODS:
        m[f"shared_return_nd_{n}"] = _compute_shared_nd(m, n)
    m = m.drop(columns=["_ln_term"])

    bench_amt = m["trading_amount"]
    non_amt = m["non_ind_amt"]
    amt_diff = bench_amt - non_amt
    shared_trading_amt = amt_diff.where(
        bench_amt.notna() & non_amt.notna() & (amt_diff > 0.0)
    )

    parts: list[pd.DataFrame] = []
    for n in PERIODS:
        bench_nd = m[f"bench_return_nd_{n}"]
        industry_nd = m[f"shared_return_nd_{n}"] / 100.0
        hype = industry_nd - bench_nd
        base_ok = m[f"shared_return_nd_{n}"].notna() & bench_nd.notna()
        for weighting in (WEIGHTING_CODE["equal"], WEIGHTING_CODE["amt"]):
            metric = (hype if weighting == WEIGHTING_CODE["equal"]
                      else hype * shared_trading_amt)
            part = pd.DataFrame({
                "date": m["date"],
                "benchmark_code": m["benchmark_code"],
                "period_days": np.int64(n),
                "weighting": np.int16(weighting),
                "industry_id": m["industry_id"],
                "metric_value": metric,
                "shared_trading_amt": shared_trading_amt,
                "benchmark_return_nd": bench_nd,
                "industry_return_nd": industry_nd,
                "benchmark_shared_weight": m["benchmark_shared_weight"],
            })
            part = part[base_ok & part["metric_value"].notna()]
            if part.empty:
                continue
            parts.append(_rank_top5(part, side=RANK_SIDE_CODE["HYPE"]))
            parts.append(_rank_top5(part, side=RANK_SIDE_CODE["DRAIN"]))

    if not parts:
        return pd.DataFrame(columns=HD_COLUMNS)

    out = pd.concat(parts, ignore_index=True)
    # COALESCE(il.industry_label, r.industry_id) — the former final-SELECT
    # join against the DISTINCT label pairs (a duplicated pair would fan
    # out identically there).
    if not label_df.empty:
        out = out.merge(label_df, on="industry_id", how="left")
        out["industry_label"] = out["industry_label"].fillna(
            out["industry_id"])
    else:
        out["industry_label"] = out["industry_id"]

    # Storage rounding — the former ROUND(...::numeric, k) per column.
    # Ranked on UNROUNDED metric_value above; rounding happens here (the
    # SQL rounded in the final SELECT, after ranked).
    for col, ndp in (
        ("metric_value", 6), ("shared_trading_amt", 4),
        ("benchmark_return_nd", 6), ("industry_return_nd", 6),
        ("benchmark_shared_weight", 4),
    ):
        out[col] = np.round(out[col].astype(float), ndp)
    out = out[HD_COLUMNS]
    out["rank"] = out["rank"].astype("int64")
    out["period_days"] = out["period_days"].astype("int64")
    return out


def _compute_seasonal(hd_df: pd.DataFrame) -> pd.DataFrame:
    """Monthly (seasonal) top-5 re-ranking from the stored per-date rows.

    The former _SEASONAL_INSERT_SQL: per (month, benchmark, period,
    weighting, side, industry) peak_metric_value = MAX (HYPE) / MIN (DRAIN)
    of the (already 6dp-rounded) metric_value, then ROW_NUMBER per
    (month, benchmark, period, weighting, side) — DESC for HYPE, ASC for
    DRAIN — keeping rank <= 5. season_year/month/qkey/start/end are pure
    functions of the month bucket (host numpy, no per-group aggregation).
    """
    if hd_df.empty:
        return pd.DataFrame(columns=SEASONAL_COLUMNS)

    df = hd_df
    months = host_array(df["date"].to_numpy()).astype("datetime64[M]")
    df = df.assign(season_qkey=months.astype(str))

    gk = ["season_qkey", "benchmark_code", "period_days", "weighting",
          "rank_side", "industry_id"]
    parts: list[pd.DataFrame] = []
    for side, agg in ((RANK_SIDE_CODE["HYPE"], "max"),
                      (RANK_SIDE_CODE["DRAIN"], "min")):
        sub = df[df["rank_side"] == side]
        if sub.empty:
            continue
        gb = sub.groupby(gk, sort=False)
        monthly = pd.concat([
            gb["metric_value"].agg(agg).rename("peak_metric_value"),
            gb["industry_label"].max().rename("industry_label"),
        ], axis=1).reset_index()

        ascending = side == RANK_SIDE_CODE["DRAIN"]
        ordered = monthly.sort_values(
            ["season_qkey", "benchmark_code", "period_days", "weighting",
             "rank_side", "peak_metric_value"],
            ascending=[True] * 5 + [ascending], kind="mergesort",
        )
        rank = ordered.groupby(
            ["season_qkey", "benchmark_code", "period_days", "weighting",
             "rank_side"], sort=False
        ).cumcount() + 1
        top = ordered[rank <= 5].copy()
        top["rank"] = rank[rank <= 5].astype("int64")
        parts.append(top)

    if not parts:
        return pd.DataFrame(columns=SEASONAL_COLUMNS)

    out = pd.concat(parts, ignore_index=True)
    # Month parts from the qkey ('YYYY-MM', matching to_char(date,'YYYY-MM')).
    qm = host_array(out["season_qkey"].to_numpy()).astype("datetime64[M]")
    out["season_year"] = (
        qm.astype("datetime64[Y]").astype("int64") + 1970
    ).astype("int64")
    out["season_month"] = ((qm.astype("int64") % 12) + 1).astype("int64")
    out["season_start"] = qm.astype("datetime64[D]").astype("datetime64[us]")
    out["season_end"] = (
        (qm + np.timedelta64(1, "M")).astype("datetime64[D]")
        - np.timedelta64(1, "D")
    ).astype("datetime64[us]")
    out["peak_metric_value"] = np.round(
        out["peak_metric_value"].astype(float), 6)
    out = out[SEASONAL_COLUMNS]
    for col in ("season_year", "season_month", "period_days", "rank"):
        out[col] = out[col].astype("int64")
    return out


# ---------------------------------------------------------------------------
#  Pipeline
# ---------------------------------------------------------------------------

def _extend_refresh_forward(
    refresh: set[datetime.date], axis: list[datetime.date],
) -> set[datetime.date]:
    """Widen a refresh set over the trailing windows it reaches.

    A ranking at date D is a function of the daily rows in the longest
    window (max(PERIODS) trading days) ending at D, so a row rewritten at
    date E also invalidates the rankings of every source date from E up
    to max(PERIODS) trading days after E. ``axis`` is the sorted source
    date axis (view .../hypes_and_drains/source_dates); refresh dates off
    the axis (rows that emit no ranking) are kept and extend nothing.
    """
    if not axis:
        return set(refresh)
    lo, hi = min(refresh), max(refresh)
    j = bisect_right(axis, hi) - 1  # last axis date <= hi
    if j >= 0:
        hi = max(hi, axis[min(j + max(PERIODS), len(axis) - 1)])
    return set(refresh) | {d for d in axis if lo <= d <= hi}


async def run_hypes_and_drains(
    conn,
    *,
    read_conn,
    force: bool = False,
    refresh_dates: Collection[datetime.date] = (),
) -> None:
    """Run the industry hypes & drains ranking pipeline.

    Reuses the caller's DB connection. ``read_conn`` (the lag-gated
    replica read route) serves the SOURCE fetches (bench_daily,
    industry_labels) inside _fetch_frames; every read of
    analysis.industry_attributions — written by the attributions step
    earlier this run — and ALL writes stay on ``conn``. Incremental
    (default) detects the
    missing target dates first, fetches only their 510td warm-up window,
    computes, and COPY-inserts the slice — the steady-state daily run
    (one new trading date) costs seconds instead of the former ~18-min
    full rebuild. force=True keeps the truncate-then-recompute full
    rebuild (required after an attributions FORCE run changed historical
    values, or on an empty table).

    Args:
        force: when True, truncate + full recompute. Default incremental.
        refresh_dates: dates whose industry_attributions rows the caller
            (run_attributions) REWROTE this run. Their rankings are
            re-derived even though the table already holds rows for them
            — rankings are a function of the stored attributions rows,
            so a date whose rows were replaced (an in-place repair, or a
            catch-up that re-created them after a truncated rebuild)
            would otherwise keep rankings derived from the old rows
            forever: the missing-date detection only ever sees dates
            with NO ranking. The set is widened forward over the
            trailing windows it reaches (_extend_refresh_forward), then
            unioned with the missing dates; the incremental write already
            purges its target dates first, so no extra machinery is
            needed. A set that ends up covering the whole source axis
            takes the full-rebuild write (truncate + one COPY).

    Pipeline
      1. Guard: bail out if industry_attributions has no broad-market rows
         with daily non-industry price data.
      2. Fetch all broad-market benchmark codes.
      3. Mode: incremental detects missing dates (empty result + populated
         table = up to date, early exit; empty table = full build).
      4. Fetch + compute the per-date HYPE/DRAIN rankings (pandas);
         incremental filters the frame to the target dates.
      5. Write: force truncates + CSV-COPY; incremental purges the target
         dates' rows + CSV-COPY.
      6. Upsert analysis.analysis_identity.
      7. Sanity summary by (benchmark_code, period, weighting).
      8. Seasonal (monthly) aggregation — all months (force) or the
         affected months only (incremental).
    """
    t0 = time.time()
    logger.info("\n" + "=" * 78)
    logger.info("  INDUSTRY HYPES & DRAINS (internal step of market_beta)")
    logger.info("=" * 78)

    # ---- Step 1: guard -----------------------------------------------
    # count_source view: analysis/market_beta/hypes_and_drains/count_source.
    view_count = render_sql_view(
        "analysis/market_beta/hypes_and_drains/count_source",
    )
    n_src = await conn.fetchval(view_count.sql)
    if not n_src:
        logger.info("\n[hd1/6] industry_attributions has no broad-market rows "
              "with daily non-industry price data — nothing to rank. "
              "Skipping hypes_and_drains step.")
        return
    logger.info(f"\n[hd1/6] Source analysis.industry_attributions: "
          f"{n_src:,} broad-market rows with daily non-industry price data.")

    # ---- Step 2: fetch broad-market benchmark codes -----------------
    # broad_market_benchmarks view:
    # analysis/market_beta/hypes_and_drains/broad_market_benchmarks.
    view_benchmarks = render_sql_view(
        "analysis/market_beta/hypes_and_drains/broad_market_benchmarks",
    )
    benchmark_codes = [
        r["benchmark_code"] for r in await conn.fetch(view_benchmarks.sql)
    ]
    logger.info(f"\n[hd2/6] Found {len(benchmark_codes)} broad-market benchmarks: "
          f"{', '.join(benchmark_codes)}")

    # ---- Step 3: mode + missing-date detection -----------------------
    # table_coverage view: analysis/market_beta/hypes_and_drains/
    # table_coverage; find_missing_dates view: .../find_missing_dates.
    # An empty table forces the full build (the detection floors at the
    # table's own MIN(date), which is NULL when empty). An empty missing
    # set on a populated table is the steady-state early exit — the
    # former always-full recompute was the daily run's dominant cost.
    target_dates: list[datetime.date] = []
    if force:
        logger.info("\n[hd3/6] FORCE mode — full recompute (truncate + "
              "rebuild from full history).")
    else:
        view_cov = render_sql_view(
            "analysis/market_beta/hypes_and_drains/table_coverage",
        )
        cov = await conn.fetchrow(view_cov.sql)
        if not cov or not cov["n_rows"]:
            logger.info("\n[hd3/6] Table empty — full build (force).")
            force = True
        else:
            view_missing = render_sql_view(
                "analysis/market_beta/hypes_and_drains/find_missing_dates",
            )
            missing = [r["date"] for r in await conn.fetch(view_missing.sql)]
            refresh = set(refresh_dates)
            if refresh:
                # Trailing windows: a changed daily row at date E also
                # changes every ranking up to the longest period (504
                # trading days) AFTER E, so the refresh set is extended
                # forward over the source axis (view .../source_dates).
                view_axis = render_sql_view(
                    "analysis/market_beta/hypes_and_drains/source_dates",
                )
                axis = sorted(r["date"] for r in await conn.fetch(
                    view_axis.sql, *view_axis.params))
                refresh = _extend_refresh_forward(refresh, axis)
            # Never-ranked dates ∪ the dates whose attributions rows were
            # rewritten this run (refresh_dates — see the docstring).
            target_dates = sorted(set(missing) | refresh)
            if not target_dates:
                logger.info(f"\n[hd3/6] Per-date rankings cover all "
                      f"{cov['n_rows']:,} rows' source dates "
                      f"({cov['min_date']} .. {cov['max_date']}) — "
                      f"up to date; nothing to do.")
                logger.info(f"\n  hypes_and_drains wall time: "
                            f"{time.time() - t0:.1f}s")
                return
            n_refreshed = len(target_dates) - len(missing)
            logger.info(f"\n[hd3/6] Incremental mode — {len(target_dates)} "
                  f"date(s) to rank "
                  f"({target_dates[0]} .. {target_dates[-1]})"
                  + (f": {len(missing)} never ranked, {n_refreshed} whose "
                     f"attributions rows were rewritten this run or fall "
                     f"in their trailing windows"
                     if n_refreshed else " (missing)"))
            # Whole-axis shortcut: a table-wide rebuild arriving through
            # the in-place path (every date re-derived) is the force
            # rebuild's own rows — truncate + ONE COPY, no multi-million
            # row purge. The axis is floored at the table's MIN(date)
            # exactly like find_missing_dates (earlier source dates
            # legitimately emit no ranking).
            axis_floored = [d for d in axis if d >= cov["min_date"]] \
                if refresh else []
            if axis_floored and set(target_dates) >= set(axis_floored):
                logger.info("    -> targets cover the whole source axis "
                            f"({len(axis_floored):,} dates) — full rebuild "
                            "(truncate + one COPY, no purge).")
                force = True

    # ---- Step 4: fetch raw frames + vectorized compute --------------
    if force:
        fetch_floor = datetime.date(1900, 1, 1)
    else:
        # Warm-up floor: the 510td (max PERIODS 504 + margin) + 45d
        # suspension slack before the earliest missing date — reuses the
        # attributions step's incremental lookback resolution. SOURCE
        # calendar read (stats.index_basic_stats x sec_index_tags) —
        # read conn (a lag-stale floor only widens the warm-up fetch).
        fetch_floor = await fetch_incremental_lookback_date(
            read_conn, target_dates[0])
        logger.info(f"        -> fetching source frames from {fetch_floor} "
              f"(510td warm-up + suspension margin)")
    bench_df, attr_df, label_df = await _fetch_frames(
        conn, read_conn, benchmark_codes, min_date=fetch_floor)
    logger.info(f"[hd4/6] Fetched bench={len(bench_df):,} rows, "
          f"attr={len(attr_df):,} rows, labels={len(label_df):,} — "
          f"computing rankings (periods={list(PERIODS)})...")
    hd_df = _compute_hypes_and_drains(bench_df, attr_df, label_df)
    del bench_df, attr_df
    gc.collect()
    if not force:
        # Write boundary filter: the frames carry the 510td warm-up dates
        # too; only the missing dates' rows are new (deterministic
        # per-date compute — the warm-up dates' stored rows are already
        # identical to what this pass would emit for them).
        keep = np.array(sorted(target_dates),
                        dtype="datetime64[s]").astype("datetime64[us]")
        hd_df = hd_df[hd_df["date"].isin(keep)]
    logger.info(f"        -> {len(hd_df):,} ranked rows "
          f"({time.time() - t0:.1f}s)")

    # ---- Step 5: write (force: truncate+COPY / incr: purge+COPY) ----
    if force:
        logger.info(f"\n[hd5/6] Truncating {TABLE} (full recompute)...")
        await truncate_table_async(conn, TABLE)
    else:
        # Purge-then-COPY on the target dates: idempotence insurance for
        # a racing writer (a stopped-but-still-committing previous run
        # could hold target-date rows; the COPY has no ON CONFLICT) — and
        # the replace side for refresh_dates, whose stored rankings are
        # stale by definition. The never-ranked dates normally delete 0.
        logger.info(f"\n[hd5/6] Incremental write — purging target "
                    f"dates' rows in {TABLE}, then COPY-inserting the "
                    f"slice...")
        await chunked_purge_async(
            conn, TABLE,
            where_sql="date = ANY($1::date[])",
            params=(sorted(target_dates),),
            key_column="benchmark_code",
        )
    if not hd_df.empty:
        n_inserted = await copy_frame_chunked_async(
            conn, TABLE, hd_df,
            columns=HD_COLUMNS,
            numeric_cols=HD_FLOAT_COLUMNS + ["period_days", "rank"],
            round_to=None,  # pre-rounded per column in _compute_*
            date_cols=["date"],
            label="[hd5/6]",
        )
        logger.info(f"        inserted {n_inserted:,} rows")
    else:
        logger.info("        no rows to insert.")

    # ---- Step 6: upsert analysis_identity ---------------------------
    await upsert_analysis_identity(
        conn,
        name=ANALYSIS_NAME,
        detail_name=ANALYSIS_NAME,
        description=ANALYSIS_DESCRIPTION,
    )

    # ---- Step 7: sanity summary -------------------------------------
    # The SELECT lives in the sql view
    # analysis/market_beta/hypes_and_drains/summary_by_benchmark.
    view = render_sql_view(
        "analysis/market_beta/hypes_and_drains/summary_by_benchmark",
    )
    summary = await conn.fetch(view.sql)
    logger.info("\n      Summary by (benchmark, period, weighting) [first 60]:")
    for r in summary:
        logger.info(f"        {r['benchmark_code']} {r['period_days']:>3d}d "
              f"{WEIGHTING_LABEL[r['weighting']]:5s}: "
              f"{r['n_rows']:>7,} rows . "
              f"{r['n_industries']:>3} ind . "
              f"{r['first_date']} -> {r['last_date']} . "
              f"avg_metric={r['avg_metric']}")

    logger.info(f"\n  hypes_and_drains wall time: {time.time() - t0:.1f}s")

    # ---- Seasonal (monthly) aggregation -----------------------------
    # force: full truncate + rebuild from the computed frame; incremental:
    # month-scoped purge + re-aggregation of only the affected months
    # (a month's peak depends on ALL its stored per-date rows, so the
    # slice-only hd_df must never feed a whole-table seasonal rebuild).
    if force:
        await run_hypes_and_drains_seasonal(conn, hd_df)
    else:
        months = sorted({d.strftime("%Y-%m") for d in target_dates})
        await run_hypes_and_drains_seasonal(conn, months=months)


# ---------------------------------------------------------------------------
#  Seasonal (monthly) aggregation pipeline
# ---------------------------------------------------------------------------

async def run_hypes_and_drains_seasonal(
    conn,
    hd_df: pd.DataFrame | None = None,
    *,
    months: list[str] | None = None,
) -> None:
    """Aggregate per-date rankings into per-month (seasonal) rankings.

    Full mode (default) truncates analysis.industry_hypes_seasonal and
    inserts one row per (season_qkey, benchmark_code, period_days,
    rank_side, rank) — 10 rows per (month, benchmark, period): 5 HYPE +
    5 DRAIN.

    Ranking method:
      HYPE:  peak_metric_value = MAX(metric_value) in the month.
      DRAIN: peak_metric_value = MIN(metric_value) in the month.
    Industries are ranked by peak_metric_value (DESC for HYPE, ASC for
    DRAIN) and the top-5 per side are kept.

    Must be called AFTER run_hypes_and_drains has populated the per-date
    table. ``hd_df`` (the computed per-date frame) is passed by the
    pipeline to avoid re-reading the table; when omitted the stored rows
    are fetched instead (standalone re-runs).

    Month-scoped incremental mode (``months``): re-aggregates ONLY the
    listed 'YYYY-MM' season_qkeys — purges their seasonal rows, fetches
    their stored per-date rows (ALL dates of each month: a month's peak
    depends on all of them, never just the new dates), re-ranks and
    re-inserts without truncating the table. ``hd_df`` is ignored in
    this mode (the caller's slice holds only the new dates' rows).
    """
    t0 = time.time()
    logger.info("\n" + "=" * 78)
    logger.info("  INDUSTRY HYPES & DRAINS — SEASONAL (monthly) aggregation")
    logger.info("=" * 78)

    # ---- Source rows (pipeline frame / stored table / month slice) ----
    truncate = True
    if months is not None:
        logger.info(f"\n[hd-s0/3] Incremental month-scoped "
                    f"re-aggregation: {', '.join(months)}")
        await chunked_purge_async(
            conn, SEASONAL_TABLE,
            where_sql="season_qkey = ANY($1::text[])",
            params=(list(months),),
            key_column="benchmark_code",
        )
        # seasonal_source_rows_months view:
        # analysis/market_beta/hypes_and_drains/seasonal_source_rows_months.
        view = render_sql_view(
            "analysis/market_beta/hypes_and_drains/"
            "seasonal_source_rows_months",
            season_qkeys=list(months),
        )
        rows = await conn.fetch(view.sql, *view.params)
        hd_df = pd.DataFrame(rec_cols(rows), columns=[
            "date", "benchmark_code", "period_days", "weighting",
            "rank_side", "industry_id", "industry_label", "metric_value",
        ])
        hd_df["date"] = epoch_col_to_dt64(hd_df["date"], index=hd_df.index)
        hd_df["metric_value"] = hd_df["metric_value"].astype(float)
        truncate = False
    elif hd_df is None:
        # The SELECT lives in the sql view
        # analysis/market_beta/hypes_and_drains/seasonal_source_rows.
        view = render_sql_view(
            "analysis/market_beta/hypes_and_drains/seasonal_source_rows",
        )
        rows = await conn.fetch(view.sql)
        hd_df = pd.DataFrame(rec_cols(rows), columns=[
            "date", "benchmark_code", "period_days", "weighting",
            "rank_side", "industry_id", "industry_label", "metric_value",
        ])
        hd_df["date"] = epoch_col_to_dt64(hd_df["date"], index=hd_df.index)
        hd_df["metric_value"] = hd_df["metric_value"].astype(float)

    # ---- Compute monthly re-ranking ----------------------------------
    seasonal_df = _compute_seasonal(hd_df)
    del hd_df
    gc.collect()

    # ---- Truncate (full mode only) + COPY -----------------------------
    if truncate:
        logger.info(f"\n[hd-s1/3] Truncating {SEASONAL_TABLE}...")
        await truncate_table_async(conn, SEASONAL_TABLE)
    else:
        logger.info(f"\n[hd-s1/3] Incremental — months purged; inserting "
                    f"re-ranked rows...")
    if not seasonal_df.empty:
        logger.info("[hd-s2/3] Copying monthly rankings...")
        n_inserted = await copy_frame_chunked_async(
            conn, SEASONAL_TABLE, seasonal_df,
            columns=SEASONAL_COLUMNS,
            numeric_cols=SEASONAL_FLOAT_COLUMNS
                         + ["season_year", "season_month", "period_days",
                            "rank"],
            round_to=None,
            date_cols=["season_start", "season_end"],
            partition_key="season_qkey",
            label="[hd-s2/3]",
        )
        logger.info(f"  inserted {n_inserted:,} seasonal ranking rows "
              f"({time.time() - t0:.1f}s)")
    else:
        logger.info(f"[hd-s2/3] no seasonal rows to insert "
              f"({time.time() - t0:.1f}s)")

    # ---- Summary -----------------------------------------------------
    # The SELECT lives in the sql view
    # analysis/market_beta/hypes_and_drains/seasonal_summary.
    view = render_sql_view(
        "analysis/market_beta/hypes_and_drains/seasonal_summary",
    )
    summary = await conn.fetch(view.sql)
    logger.info("\n      Seasonal summary by (benchmark, period) [first 30]:")
    for r in summary:
        logger.info(f"        {r['benchmark_code']} {r['period_days']:>3d}d: "
              f"{r['n_seasons']:>2} seasons . "
              f"{r['n_rows']:>5,} rows . "
              f"{r['n_industries']:>3} ind . "
              f"{r['first_season']} -> {r['last_season']}")

    logger.info(f"\n  seasonal aggregation wall time: {time.time() - t0:.1f}s")
