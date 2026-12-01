"""Read-only probe queries for the industry-attributions step.

Guard/preview counts, rolling-column repair detection, and downstream
missing-date detection. All functions are read-only (no writes).

The read-side SELECTs live in sql views (rendered via
_common.sql_views, by attributions.runner / this module):
  analysis/market_beta/attributions/queries/count_source
  analysis/market_beta/attributions/queries/preview_dimensions
  analysis/market_beta/attributions/queries/preview_member_dimensions
  analysis/market_beta/attributions/queries/count_member_indices
  analysis/market_beta/attributions/queries/fetch_lookback_date
  analysis/market_beta/attributions/queries/rolling_backfill_dates
The incremental gap detection (a primary-key check against this step's
own target table, per (date, industry) unit) stays inline below.
"""
from __future__ import annotations

import datetime
import logging
from typing import Set

import asyncpg

from _common.sql_views import render_sql_view
from analysis.market_beta.attributions.config import MAP_TABLE

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
#  Guard + preview queries
# ---------------------------------------------------------------------------
# Rendered from sql views at the call sites (attributions.runner):
#   count_source                 — analysis/market_beta/attributions/
#                                  queries/count_source
#   preview_dimensions           — analysis/market_beta/attributions/
#                                  queries/preview_dimensions
#   preview_member_dimensions    — analysis/market_beta/attributions/
#                                  queries/preview_member_dimensions
#   count_member_indices         — analysis/market_beta/attributions/
#                                  queries/count_member_indices


# ---------------------------------------------------------------------------
#  Rolling-column repair detection
#
#  find_rolling_backfill_dates() returns the dates whose stored rows
#  SHOULD have rolling price data (broad-market benchmark,
#  benchmark_shared_weight > 0) but have a NULL rolling_252d/120d column
#  that a recompute can actually FIX — e.g. after an ALTER TABLE ADD
#  COLUMN or an interrupted run. The caller re-derives exactly these
#  dates in place (run_attributions repair mode: per date batch, ONE
#  transaction purges the batch's rows and re-inserts them), so the
#  table is never truncated and a killed repair resumes at the dates
#  whose NULL rows are still stored.
#
#  The predicate (view rolling_backfill_dates) excludes PERMANENT NULLs:
#  when the benchmark itself has no close on the row's date the
#  decomposition legitimately leaves the rolling columns NULL and every
#  recompute re-inserts NULL. The former whole-table EXISTS guard counted
#  those too, so it fired on EVERY up-to-date run and force-truncated a
#  healthy table (2026-11-20 13:10 and 2026-11-24 03:41: 2 permanent rows
#  at 2021-04-06 for 399001 / 399006); each truncated rebuild was then
#  killed mid-way and left 900-1,600 dates to catch up.
# ---------------------------------------------------------------------------


async def find_rolling_backfill_dates(conn) -> Set[datetime.date]:
    """Dates whose broad-market rows have a recompute-fixable NULL rolling
    price column (see the section comment).

    A row counts only when the benchmark HAS a close on the row's date;
    rows whose benchmark has no close are legitimately NULL forever. An
    empty set is the steady state. A failing probe logs and returns an
    empty set (never turns a probe error into a failed pipeline run).
    """
    view = render_sql_view(
        "analysis/market_beta/attributions/queries/rolling_backfill_dates")
    try:
        rows = await conn.fetch(view.sql, *view.params)
    except Exception as exc:  # noqa: BLE001 — probe must not sink the run
        logger.warning("    -> rolling-backfill probe failed "
                       f"({type(exc).__name__}: {exc}) — treating as "
                       "nothing to repair")
        return set()
    return {r["date"] for r in rows}


async def find_missing_attribution_dates(
        conn: asyncpg.Connection) -> Set[datetime.date]:
    """Dates holding at least one (date, industry_id) unit whose
    primary-key rows are missing (see the section comment).

    Downstream-date detection for the no-corr mode of
    analysis.market_beta: when the correlations step is skipped, the
    incremental target dates for attributions / etf_contribution are the
    source (cross_stats) dates whose rows are not fully stored yet —
    never written, or half-written by a run that died between row
    classes. Unlike the rolling probe above this one must NOT fail soft:
    an empty result here means "nothing to do".
    """
    async with conn.transaction():
        await conn.execute(_DETECT_WORK_MEM_SQL)
        rows = await conn.fetch(_MISSING_PK_DATES_SQL)
    return {r["date"] for r in rows}


# ---------------------------------------------------------------------------
#  Incremental gap detection — per (date, industry) unit, on the primary key
#
#  Until 2026-11-26 a date counted as covered when ANY row held it. The
#  step writes three row classes per date (broad-market trading_amt rows,
#  member-index trading_amt rows, the equal-variant copy of both), so a
#  run killed between classes left half-written dates that no later
#  incremental run ever re-targeted (2026-11-24..26: 780 dates held
#  broad-market rows only — 0 member-index rows, 0 equal rows).
#
#  A (date, industry_id) unit is COMPLETE only when every primary-key row
#  the three INSERTs emit is stored:
#    broad-market  — one trading_amt row per stats.cross_stats INDUSTRY
#                    grain source row (the INSERT drives from
#                    industry_shared: one output row per source row);
#    member-index  — one trading_amt row per (map pair, date where that
#                    member index has a non-NULL close) on the grid dates
#                    — the exact predicate of MEMBER_INDEX_INSERT_SQL_;
#    equal-variant — one equal row per trading_amt row
#                    (EQUAL_INSERT_SQL_ copies all of them).
#  Each rule is an anti-join on the table's PK — the same key the INSERTs
#  use for ON CONFLICT DO NOTHING — so a date the write loop completes
#  re-detects as covered: nothing here re-triggers forever. A date is
#  returned when ANY of its units has a gap; the runner then writes all
#  three classes for that date, the already-stored rows being no-ops.
#
#  The member-index rule reads the map as it was BEFORE this run's
#  authoritative rebuild, so pairs the rebuild adds surface one run later
#  (cheap: member + equal rows only).
#
#  work_mem: the three anti-joins hash whole key sets (the industry grain
#  and both attribution variants, ~5-10M rows each once the table is
#  complete). At the server default (4MB) the broad one multi-batches to
#  temp files — 130s measured live 2026-11-26; at the pipeline's 512MB it
#  is one in-memory hash (3.4s). SET LOCAL scopes the bump to the
#  detection's own transaction.
# ---------------------------------------------------------------------------
_DETECT_WORK_MEM_SQL = "SET LOCAL work_mem = '512MB'"

_MISSING_PK_DATES_SQL = """
WITH grid AS MATERIALIZED (
    -- The date universe: every date the source grain has rows for (the
    -- member-index rule must use the SAME dates the member INSERT gets).
    SELECT DISTINCT date FROM stats.cross_stats
    WHERE sec_type = 'industry'
),
source_keys AS MATERIALIZED (
    -- broad-market rows the step emits: one per industry-grain source row
    SELECT date, code AS industry_id, benchmark_code
    FROM stats.cross_stats
    WHERE sec_type = 'industry'
      AND code_sec_shared_weight IS NOT NULL
),
member_keys AS MATERIALIZED (
    -- member-index rows the step emits: one per (map pair, close date)
    SELECT ibs.date, m.industry_id, m.benchmark_code
    FROM {map_table} m
    JOIN stats.index_basic_stats ibs
        ON ibs.code = m.benchmark_code
       AND ibs.close IS NOT NULL
    JOIN grid g ON g.date = ibs.date
),
trading_amt_keys AS MATERIALIZED (
    SELECT date, industry_id, benchmark_code
    FROM analysis.industry_attributions
    WHERE attribution_type = 'trading_amt'
),
equal_keys AS MATERIALIZED (
    SELECT date, industry_id, benchmark_code
    FROM analysis.industry_attributions
    WHERE attribution_type = 'equal'
),
gaps AS MATERIALIZED (
    -- (date, industry) units missing broad-market rows
    SELECT s.date, s.industry_id
    FROM source_keys s
    LEFT JOIN trading_amt_keys t
        ON t.date = s.date
       AND t.industry_id = s.industry_id
       AND t.benchmark_code = s.benchmark_code
    WHERE t.date IS NULL
    UNION ALL
    -- units missing member-index rows
    SELECT m.date, m.industry_id
    FROM member_keys m
    LEFT JOIN trading_amt_keys t
        ON t.date = m.date
       AND t.industry_id = m.industry_id
       AND t.benchmark_code = m.benchmark_code
    WHERE t.date IS NULL
    UNION ALL
    -- units missing equal-variant rows (every trading_amt row is copied)
    SELECT t.date, t.industry_id
    FROM trading_amt_keys t
    LEFT JOIN equal_keys e
        ON e.date = t.date
       AND e.industry_id = t.industry_id
       AND e.benchmark_code = t.benchmark_code
    WHERE e.date IS NULL
)
SELECT DISTINCT date
FROM gaps
ORDER BY date
""".format(map_table=MAP_TABLE)


# ---------------------------------------------------------------------------
#  Incremental lookback resolution (B-A5 cap)
# ---------------------------------------------------------------------------

# The lookback SELECT lives in the sql view
# analysis/market_beta/attributions/queries/fetch_lookback_date: the
# LOOKBACK_TRADING_DAYS-th broad-benchmark trading date strictly before
# the earliest target date (the subquery takes the N NEWEST DISTINCT
# dates; MIN over that window is exactly the Nth-prior trading date,
# falling back to the earliest index-history date when history is shorter
# than the lookback so the bound never truncates warm-up).


async def fetch_incremental_lookback_date(conn, min_date: datetime.date) -> datetime.date:
    """Trading-day-precise lookback start for the warm-up staging.

    Resolves the date LOOKBACK_TRADING_DAYS broad-benchmark trading days
    before ``min_date`` and shifts it back by
    LOOKBACK_EXTRA_CALENDAR_DAYS so a stock's LAG(close) at the boundary
    row survives suspensions up to ~45 extra calendar days (see config.py).
    The result is passed as a plain date parameter — a plan-time
    constant (a scalar subquery would be re-evaluated per outer row).
    """
    from analysis.market_beta.attributions.config import (
        LOOKBACK_EXTRA_CALENDAR_DAYS,
        LOOKBACK_TRADING_DAYS,
    )

    view = render_sql_view(
        "analysis/market_beta/attributions/queries/fetch_lookback_date",
        min_date=min_date,
        lookback_days=LOOKBACK_TRADING_DAYS,
    )
    resolved = await conn.fetchval(view.sql, *view.params)
    if resolved is None:
        return datetime.date(1900, 1, 1)
    return resolved - datetime.timedelta(days=LOOKBACK_EXTRA_CALENDAR_DAYS)
