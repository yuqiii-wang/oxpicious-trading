"""Industry-attribution step of analysis.market_beta.

Industry-level composition overlap between each industry (as a group of
member indices) and each benchmark index. TWO classes of benchmarks are
materialized so the per-industry attribution bar chart shows both the
broad-market benchmarks AND the industry's own member indices.

Populates analysis.industry_attributions with one row per
(date, industry_id, benchmark_code). Benchmarks come from two sources:

  (A) BROAD-MARKET benchmarks (from the stats.cross_stats INDUSTRY grain):

    industry_shared_weight  = SUM(code_sec_shared_weight) across the member
                              indices in the industry, precomputed by
                              builds.cross_stats into the industry-grain
                              rows (code_sec_shared_weight there = SUM of
                              the members' pair-grain shared weights).
                              Each member contributes its OWN
                              weight on stocks shared with the benchmark, so
                              the sum is a clean "total member overlap" (can
                              exceed 1.0 — expected when summing multiple
                              member portfolios). Self-pairs (member ==
                              benchmark) are already excluded by
                              builds.cross_stats.

    benchmark_shared_weight = benchmark's weight on the UNION of stocks held
                              by ANY industry member (latest sec_composition
                              snapshot). Each stock counted ONCE (union), so
                              no double-counting even when multiple members
                              hold the same stock. In percent (0-100),
                              bounded [0, 100]. Recomputed from
                              sec_composition (NOT taken from
                              stats.cross_stats) because a naive
                              SUM of benchmark_sec_shared_weight across
                              members would double-count stocks held by
                              multiple members.

  (B) MEMBER-INDEX benchmarks (computed directly from sec_composition):

    For each industry, ALL of its non-broad member indices are also
    inserted as benchmarks. industry_shared_weight = SUM over other
    same-industry members N (N != M) of N's weight on stocks shared with
    the member index M. benchmark_shared_weight = M's weight on the
    industry stock union (typically ~100 since M is fully contained in its
    own industry). This is computed directly from sec_composition because
    the cross_stats pair grain only keeps the top-3 non-broad indices per
    industry as benchmarks — not enough for "all member indices".

    Broad-market codes are EXCLUDED from member-index rows (already
    materialized by the broad-market INSERT). The non_this_industry_*
    columns stay NULL for these rows (the return-based decomposition is
    only meaningful for broad-market benchmarks).

HYBRID AGGREGATION RATIONALE
  industry_shared_weight is a clean SUM (each member contributes a DISTINCT
  portfolio's weight, so summing is valid). benchmark_shared_weight is NOT
  a clean SUM — the benchmark's weight on a stock is the SAME regardless of
  which member we pair it with, so a stock held by N members would have its
  benchmark weight counted N times. Recomputing from the union of industry
  member stocks avoids this.

IMPLEMENTATION
  The aggregation is pure SQL, so the whole transform runs server-side as
  INSERT ... SELECT statements (one for broad-market benchmarks, one for
  member-index benchmarks) per DATE BATCH.

  The broad-market write is STAGED (2026-11-26): the non-this-industry
  return decomposition (stock returns, the shared-portfolio GROUP BY, the
  rolling_Xdays_price windows) is computed ONCE per run into session
  temp tables over [lookback, last target date] — LOOKBACK_TRADING_DAYS
  (510) broad-benchmark trading days before the earliest target date
  (504 window rows + LAG row + grid margin) shifted back 45 calendar
  days of per-stock LAG suspension slack — pruned to the (industry,
  benchmark) pairs that occur at the target dates (needed_pairs). Each
  date batch then INSERTs from the staged rows. The former per-batch
  INSERT re-derived that whole chain per batch over a range open up to
  the latest source date (a 1,670-date rebuild: 11-17 h). See
  sql_broad_market.py and warmup.py.

  Modes (run_attributions): force = TRUNCATE first, then every source
  date; incremental = target dates pruned to the ones genuinely absent
  from the table (find_missing_attribution_dates); repair = given dates
  re-derived in place, each batch purged + re-inserted in ONE
  transaction. Every INSERT carries ON CONFLICT DO NOTHING on the PK.

DEPENDENCY
  The broad-market INSERT reads the stats.cross_stats INDUSTRY grain, which
  is populated by builds.cross_stats. If that grain is
  empty (the upstream build has not been run), the broad-market INSERT
  produces no rows but the member-index INSERT still runs (it reads
  sec_composition directly). The step exits gracefully only if
  stats.cross_stats has no industry rows AND there are no member indices.

This package is an INTERNAL step of analysis.market_beta — it is
invoked from __main__.py after the sentiments + correlations steps,
reusing the same DB connection. It is NOT a standalone runnable.

Module layout
  config            — table names, identity metadata, rolling windows,
                      incremental lookback cap, index DDL, session tuning.
  sql_broad_market  — shared composition CTEs + the staged broad-market
                      statements (warm-up, rolling windows, per-batch
                      INSERT).
  warmup            — AttributionWarmup: the once-per-run staging.
  sql_member_index  — member-index map populate + per-date expansion SQL.
  sql_equal         — equal-variant copy INSERT.
  queries           — guard/preview counts, rolling-column repair
                      detection, missing-date detection, incremental
                      lookback resolution.
  runner            — run_attributions orchestration.
"""
from analysis.market_beta.attributions.config import (
    ANALYSIS_DESCRIPTION,
    ANALYSIS_NAME,
    ANALYZE_TABLE_SQL,
    COMPUTED_TEMP_TABLE,
    LOOKBACK_EXTRA_CALENDAR_DAYS,
    LOOKBACK_TRADING_DAYS,
    MAP_TABLE,
    ROLLING_WINDOWS,
    SET_MAINTENANCE_WORK_MEM_SQL,
    SET_WORK_MEM_SQL,
    TABLE,
    WARMUP_TEMP_TABLE,
    _CREATE_SECONDARY_INDEX_DDL,
    _SECONDARY_INDEXES,
)
from analysis.market_beta.attributions.queries import (
    fetch_incremental_lookback_date,
    find_missing_attribution_dates,
    find_rolling_backfill_dates,
)
from analysis.market_beta.attributions.runner import (
    run_attributions,
)
from analysis.market_beta.attributions.sql_broad_market import (
    MERGED_BROAD_MARKET_INSERT_SQL,
    _format_composition_ctes,
    _rolling_price_expr,
    build_computed_ctas_sql,
    build_warmup_ctas_sql,
)
from analysis.market_beta.attributions.sql_equal import (
    EQUAL_INSERT_SQL_FULL,
    EQUAL_INSERT_SQL_INCREMENTAL,
    _build_equal_insert_sql,
)
from analysis.market_beta.attributions.sql_member_index import (
    MEMBER_INDEX_INSERT_SQL_FULL,
    MEMBER_INDEX_INSERT_SQL_INCREMENTAL,
    MEMBER_INDEX_MAP_POPULATE_SQL,
    _build_member_index_insert_sql,
    _build_member_index_map_sql,
)
from analysis.market_beta.attributions.warmup import AttributionWarmup

__all__ = [
    # config
    "TABLE",
    "ANALYSIS_NAME",
    "ANALYSIS_DESCRIPTION",
    "MAP_TABLE",
    "ROLLING_WINDOWS",
    "LOOKBACK_TRADING_DAYS",
    "LOOKBACK_EXTRA_CALENDAR_DAYS",
    "SET_WORK_MEM_SQL",
    "SET_MAINTENANCE_WORK_MEM_SQL",
    "ANALYZE_TABLE_SQL",
    "WARMUP_TEMP_TABLE",
    "COMPUTED_TEMP_TABLE",
    # queries
    "find_rolling_backfill_dates",
    "find_missing_attribution_dates",
    "fetch_incremental_lookback_date",
    # runner
    "run_attributions",
    # broad-market SQL + warm-up staging
    "MERGED_BROAD_MARKET_INSERT_SQL",
    "build_warmup_ctas_sql",
    "build_computed_ctas_sql",
    "AttributionWarmup",
    "_format_composition_ctes",
    "_rolling_price_expr",
    # member-index SQL
    "MEMBER_INDEX_MAP_POPULATE_SQL",
    "MEMBER_INDEX_INSERT_SQL_FULL",
    "MEMBER_INDEX_INSERT_SQL_INCREMENTAL",
    "_build_member_index_map_sql",
    "_build_member_index_insert_sql",
    # equal SQL
    "EQUAL_INSERT_SQL_FULL",
    "EQUAL_INSERT_SQL_INCREMENTAL",
    "_build_equal_insert_sql",
]
