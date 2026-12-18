"""Entry point for builds.industry (stats.industry_basic_stats).

Run via ``python -m builds.industry``.

Migrated from the former analysis/industry_sentiments (2026-08-24;
renamed analysis/market_beta): the per-industry
BASELINE aggregation is a stats-level table (mirroring builds.index /
builds.stock); the downstream analysis steps remain in
analysis.market_beta and read from stats.industry_basic_stats.

Pipeline
  1. Load (date, code, industry_id, open, high, low, close, pe, stock_num)
     from index_basic_stats LEFT JOIN index_valuation JOIN sec_classification
     (compositioned indices only; synthetic DUMMY_* indices skipped when
     empty), stock_num via LATERAL sec_composition latest-snapshot (no date
     filter — temporal extrapolation). pe == 0 is treated as no-data (NULL)
     so the mean never averages a 0-marker in. In incremental mode, filters
     to target_dates PLUS one first-close row per code (rebase anchor); in
     force mode, loads full history.
  2. Rebase each code's OHLC to 100 at its first available close (single
     per-index scale factor applied to open/high/low/close — the composite
     index OHLC convention).
  3. Classify pool_size from stock_num (small/mid/large; NULL -> 'all').
  4. Aggregate mean_open/mean_high/mean_low/mean_close (former mean_price
     rehooked to mean_close) + var_price/mean_pe per (date, industry_id,
     pool) — the composite rows, aggregation_src = 3 (all).
  5. SEPARATE SQL, per aggregation source (static.label_dim
     'aggregation_src'): total_trading_amount = SUM(trading_amount) per
     member universe — stock (2) over the UNION of stocks from member
     indices' compositions x stock_liquidity_margin; etf (1) over the
     member ETFs (ETF -> sec_classification.parent_index_code -> the
     parent index's industry + pool class) x etf_liquidity_margin.
  6. Merge + upsert stats.industry_basic_stats: THREE rows per
     (date, industry_id, pool_size) — aggregation_src = 3 (composite
     aggregates + combined stock+ETF turnover, the Margin Trends "All
     (SUM stock+ETF)" semantics), 2 (stock-only turnover) and 1 (etf-only
     turnover); the per-source rows carry ONLY total_trading_amount
     (+ keys + industry_label), their OHLC/PE/index_count columns stay
     NULL. Every composite-column consumer pins aggregation_src = 3.

Default (incremental) mode:
  Only dates present in stats.index_identity but NOT yet in
  stats.industry_basic_stats are (re)computed and upserted, PLUS dates
  already present whose distinct-industry count is below what the
  CURRENT member data supports (incomplete dates — the partial-write
  self-heal: a build that ran while member index rows were still
  streaming in left e.g. 2026-10-12 with 35 of 106 industries, and the
  date-grain missing-date skip alone would never retry it). Step 1 loads
  only target-date rows PLUS one first-close row per code (the rebase
  anchor) — full per-code history is NOT loaded, which saves ~99% of rows
  when target_dates is small.

--force mode:
  Truncates stats.industry_basic_stats first, then recomputes and inserts
  all rows.

--date YYYY-MM-DD mode:
  Recomputes and upserts ONLY that single date (it must exist in
  stats.index_identity), bypassing the missing-date skip — existing rows
  are refreshed through the upsert path (no truncation, no deletes).
  Mutually exclusive with --force.

--archive mode (user-directed 2026-12-16, _common.archive_compare):
  stats.index_identity (the source-of-record this build aggregates from
  — DB-only source) is key-compared against stats.industry_basic_stats
  over the FULL history and exactly the missing dates are recomputed
  through the same incremental path. The compare is DATE-grain — the
  planner's own grain: the table's PK is (industry_id, date, pool_size,
  aggregation_src) and pool_size / aggregation_src are DERIVED
  classifications (stock_num class / margin member universe), so the
  bare date grain is the comparable source key and a value compare
  would judge derived aggregates. In archive mode the key compare IS
  the plan: the _INCOMPLETE_DATES_SQL / _NULL_PE_DATES_SQL /
  _MARGIN_SOURCE_BACKFILL_DATES_SQL self-heal probes stay
  non-archive (they are coverage heuristics, not key gaps). DB-only
  dates (target dates with no source date) are reported by the plan,
  never deleted. Mutually exclusive with --force / --date (validated
  centrally).
"""
from __future__ import annotations


# Runtime bootstrap — pre-check → silence warnings → cudf.pandas hook →
# UTF-8 stdout. MUST run before the pandas import below (import hook).
from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

import asyncio
import datetime
import time
from typing import Optional, Set

import numpy as np

from _common._holidays_and_weekdays import is_trading_day
from _common.labels import AGGREGATION_SRC_CODE
from _common.build_commons import (
    copy_or_upsert_split_async,
    truncate_table_async,
    find_missing_analysis_dates,
    filter_rows_to_missing_dates_async,
    forced_date_scope,
    rec_col,
    rec_cols,
)
from _common.db_commons import batched_copy_by_key_async

import pandas as pd

from _common.df_utils import (  # noqa: E402
    compute_trading_amt_per_move, epoch_col_to_dt64, sanitize_for_db_insert,
)
from builds.industry.config import TABLE  # noqa: E402
from builds.industry.compute import (
    rebase_ohlc,
    aggregate_by_pool,
)

from _common.data_build import DataBuild

from _common.log_setup import setup_logging  # noqa: E402
logger = setup_logging("industry")


# ---------------------------------------------------------------------------
#  SQL queries (kept in __main__ — they are tightly coupled to the async
#  fetch flow and not reused elsewhere).
# ---------------------------------------------------------------------------

# Step 1 — load per-(date, code, industry_id, OHLC, pe, stock_num) rows.
# stock_num is the per-code sec_composition stock count (COUNT(DISTINCT
# stock_code) over the code's composition rows — NO date filter: temporal
# extrapolation, the current pool_size classification is used as a proxy
# for historical membership).
#
# stock_counts is MATERIALIZED and joined plainly (2026-12-09 slow-SQL
# audit, monitor.sql_audit d9cbc976 — 18 calls x 8.7s nightly): the
# former inlined-CTE-into-LATERAL shape re-ran the GroupAggregate once
# per OUTPUT row (plain-EXPLAIN cost 15.0e9; the materialized form runs
# the aggregate ONCE per call and hash/merge joins its ~1.2k-row result —
# measured family cost 33-147ms in temp_scripts/sql_audit_study/
# report_B_sec_comp_latest.md). The grouping stays GROUP BY code — the
# all-snapshot distinct count — NOT the market-beta chart's latest-
# snapshot DISTINCT ON: the 2026-12-09 probe (fix_probes_20261209.py P1)
# measured the two semantics differing for 120 of 427 index codes, so
# the grouping change would alter stock_num and shift pool_size
# classifications. Output rows are unchanged by this rewrite.
#
# DUMMY-INDEX FILTER: synthetic DUMMY_* indices (sec_classification.is_dummy
# = TRUE — placeholder parents for orphan ETFs) are skipped when empty,
# i.e. when they carry no index_basic_stats rows. They never do, so in
# practice all dummy indices are excluded; the guard keeps the intent
# explicit should a dummy ever gain data.
#
# Two variants share a common template:
#   * FULL          — every (date, code) row. Used in --force mode so the
#                     full rebase + aggregate runs over the complete history.
#   * INCREMENTAL   — only target_dates PLUS each code's FIRST available
#                     close (the rebase anchor). rebase_ohlc only needs
#                     each code's first close to compute the scale factor
#                     100 / first_close — intermediate dates are not
#                     needed. Saves ~99% of rows when target_dates is
#                     small. The first_close CTE filters close > 0 to
#                     match pandas' post-load filter
#                     (df = df[df["close"] > 0]) so the anchor matches the
#                     row pandas would pick as "first" after sorting.
_LOAD_INDEX_DATA_SQL_TEMPLATE = """
    WITH stock_counts AS MATERIALIZED (
        SELECT code,
               COUNT(DISTINCT stock_code) AS stock_num
        FROM stats.sec_composition
        WHERE source_type = 'index'
        GROUP BY code
    ){first_close_cte}
    SELECT
        extract(epoch from ib.date)::float8 AS date,
        ib.code,
        sc.industry_id,
        COALESCE(sc.industry_label, sc.industry_id) AS industry_label,
        ib.open,
        ib.high,
        ib.low,
        ib.close,
        iv.pe,
        latest.stock_num
    FROM stats.index_basic_stats ib
    JOIN stats.sec_classification sc
        ON sc.code = ib.code AND sc.type = 'index'
    LEFT JOIN stats.index_valuation iv
        ON iv.code = ib.code AND iv.date = ib.date
    LEFT JOIN stock_counts latest
        ON latest.code = ib.code{first_close_join}
    WHERE sc.industry_id IS NOT NULL
      AND sc.industry_id <> ''
      AND sc.is_active = TRUE
      AND ib.close IS NOT NULL
      AND NOT (
          sc.is_dummy = TRUE
          AND NOT EXISTS (
              SELECT 1 FROM stats.index_basic_stats ibx
              WHERE ibx.code = sc.code
                AND ibx.close IS NOT NULL
          )
      )
      AND EXISTS (
          SELECT 1 FROM stats.sec_composition sc3
          WHERE sc3.code = ib.code
            AND sc3.source_type = 'index'
      ){date_filter}
    ORDER BY ib.code, ib.date
"""

LOAD_INDEX_DATA_SQL_FULL = _LOAD_INDEX_DATA_SQL_TEMPLATE.format(
    first_close_cte="",
    first_close_join="",
    date_filter="",
)

LOAD_INDEX_DATA_SQL_INCREMENTAL = _LOAD_INDEX_DATA_SQL_TEMPLATE.format(
    first_close_cte=""",
    first_close AS (
        SELECT code, MIN(date) AS first_date
        FROM stats.index_basic_stats
        WHERE close IS NOT NULL AND close > 0
        GROUP BY code
    )""",
    first_close_join="""
    JOIN first_close fc ON fc.code = ib.code""",
    date_filter="""
      AND (ib.date = ANY($1::date[]) OR ib.date = fc.first_date)""",
)

# Incomplete-date detection (incremental mode): dates ALREADY present in
# industry_basic_stats whose distinct-industry count (pool 'all' = 3, the
# pool every computable industry lands in) is below the count computable
# from the CURRENT member data. A partial write happens when the build
# runs while member index rows are still streaming in (e.g. 2026-10-12
# landed with 35 of 106 industries); the date-grain missing-date skip
# then never retries it — this check re-targets such dates so the upsert
# refreshes them once the members arrive. It also backfills industries
# whose classification was added AFTER their member indices' history
# (e.g. BROAD_BSE: member 899050 has closes back to 2022 but the table
# only carries the industry from 2026-10-08). Dates must ALREADY be
# present in the table (JOIN actual, not LEFT JOIN): CN holidays that
# is_trading_day occasionally misclassifies never entered the table, and
# flagging them would build partial cross-border-only holiday rows. The
# classification filters mirror the load SQL above exactly (is_active,
# close non-NULL, compositioned, non-empty dummy guard) so the expected
# count equals what a recompute would actually produce — no permanent
# false targets.
_INCOMPLETE_DATES_SQL = """
    WITH expected AS (
        SELECT ib.date, COUNT(DISTINCT sc.industry_id) AS n_expected
        FROM stats.index_basic_stats ib
        JOIN stats.sec_classification sc
            ON sc.code = ib.code AND sc.type = 'index'
        WHERE sc.industry_id IS NOT NULL
          AND sc.industry_id <> ''
          AND sc.is_active = TRUE
          AND ib.close IS NOT NULL
          AND NOT (
              sc.is_dummy = TRUE
              AND NOT EXISTS (
                  SELECT 1 FROM stats.index_basic_stats ibx
                  WHERE ibx.code = sc.code
                    AND ibx.close IS NOT NULL
              )
          )
          AND EXISTS (
              SELECT 1 FROM stats.sec_composition sc3
              WHERE sc3.code = ib.code
                AND sc3.source_type = 'index'
          )
        GROUP BY ib.date
    ),
    actual AS (
        SELECT date, COUNT(DISTINCT industry_id) AS n_actual
        FROM stats.industry_basic_stats
        WHERE pool_size = 3
          AND aggregation_src = 3
        GROUP BY date
    )
    SELECT e.date
    FROM expected e
    JOIN actual a ON a.date = e.date
    WHERE a.n_actual < e.n_expected
"""

# Dates whose 'all'-pool rows hold NULL mean_pe while the member indices'
# pe HAS since landed in stats.index_valuation — the same
# present-but-unfinished shape as _INCOMPLETE_DATES_SQL: the build writes a
# date before the weekly CSIndex PE merge (downloads.index.csindex.pe) folds
# pe into the member rows, and the date-grain missing-date skip never
# retries it (2026-11-20..26: every date's mean_pe NULL, found 2026-11-27 —
# analysis.pe's industry leg starved).
#
# ``fed`` must admit a member EXACTLY as the Step-1 load does (close row,
# sec_composition EXISTS, dummy-exclusion — mirroring
# _LOAD_INDEX_DATA_SQL_TEMPLATE's WHERE): a pe carrier outside the
# aggregation pool (e.g. REGION_HK_LINK's composition-less cross-border
# indices) aggregates to a legitimately-NULL mean_pe forever, and flagging
# it would churn the date on every run. Once a date's recompute writes its
# mean_pe values (or no admissible member ever gains pe), the date leaves
# the set.
_NULL_PE_DATES_SQL = """
    WITH stored AS (
        SELECT date, industry_id
        FROM stats.industry_basic_stats
        WHERE pool_size = 3
          AND aggregation_src = 3
          AND mean_pe IS NULL
    ),
    fed AS (
        SELECT ib.date, sc.industry_id
        FROM stats.index_basic_stats ib
        JOIN stats.sec_classification sc
            ON sc.code = ib.code AND sc.type = 'index'
        JOIN stats.index_valuation iv
            ON iv.code = ib.code AND iv.date = ib.date
            AND iv.pe IS NOT NULL
        WHERE sc.industry_id IS NOT NULL
          AND sc.industry_id <> ''
          AND sc.is_active = TRUE
          AND ib.close IS NOT NULL
          AND NOT (
              sc.is_dummy = TRUE
              AND NOT EXISTS (
                  SELECT 1 FROM stats.index_basic_stats ibx
                  WHERE ibx.code = sc.code
                    AND ibx.close IS NOT NULL
              )
          )
          AND EXISTS (
              SELECT 1 FROM stats.sec_composition sc3
              WHERE sc3.code = ib.code
                AND sc3.source_type = 'index'
          )
        GROUP BY ib.date, sc.industry_id
    )
    SELECT DISTINCT s.date
    FROM stored s
    JOIN fed f ON f.date = s.date AND f.industry_id = s.industry_id
"""

# Per-source backfill detection (incremental mode): dates ALREADY present
# (their composite aggregation_src = 3 rows exist) whose per-source margin
# rows (aggregation_src 1 etf / 2 stock) are missing ENTIRELY — dates
# written before the 2026-12-18 aggregation_src split (every row the
# migration backfilled is src 3 alone) or a build from before the ETF arm
# existed. Re-targeting them lets the upsert backfill the per-source rows
# over the full history WITHOUT a --force rebuild. Date-level membership
# only: once ANY per-source row exists for the date the date leaves the
# set (industry-level per-source gaps are not flagged — a legitimate
# absence, e.g. an industry whose members have no margin-eligible ETFs,
# is indistinguishable from a partial write at that grain, and flagging
# it would churn the date on every run — the _NULL_PE_DATES_SQL lesson).
# The margin-source EXISTS guards the pre-margin-history tail: a date
# with no stock_liquidity_margin / etf_liquidity_margin rows at all can
# never grow per-source rows and must not flag (it would churn forever).
_MARGIN_SOURCE_BACKFILL_DATES_SQL = """
    WITH present AS (
        SELECT date
        FROM stats.industry_basic_stats
        WHERE pool_size = 3
          AND aggregation_src = 3
    ),
    per_source AS (
        SELECT DISTINCT date
        FROM stats.industry_basic_stats
        WHERE pool_size = 3
          AND aggregation_src IN (1, 2)
    )
    SELECT DISTINCT p.date
    FROM present p
    LEFT JOIN per_source ps ON ps.date = p.date
    WHERE ps.date IS NULL
      AND (
          EXISTS (
              SELECT 1 FROM stats.stock_liquidity_margin slm
              WHERE slm.date = p.date
          )
          OR EXISTS (
              SELECT 1 FROM stats.etf_liquidity_margin elm
              WHERE elm.date = p.date
          )
      )
"""

# Step 5a — materialize the per-pool union of stocks (latest snapshot per
# index code, no temporal filter) into a temp table. Each (industry, pool,
# stock) appears once.
POOL_UNION_TEMP_SQL = """
    CREATE TEMP TABLE _pu AS
    WITH index_counts AS (
        SELECT code AS index_code,
               COUNT(DISTINCT stock_code) AS stock_num
        FROM stats.sec_composition
        WHERE source_type = 'index'
        GROUP BY code
    ),
    index_stocks AS (
        SELECT
            ic.stock_num,
            sc.industry_id,
            COALESCE(sc.industry_label, sc.industry_id) AS industry_label,
            sc2.stock_code
        FROM index_counts ic
        JOIN stats.sec_classification sc
            ON sc.code = ic.index_code AND sc.type = 'index'
        JOIN stats.sec_composition sc2
            ON sc2.code = ic.index_code
           AND sc2.source_type = 'index'
        WHERE sc.industry_id IS NOT NULL AND sc.industry_id <> ''
          AND sc.is_active = TRUE
    )
    SELECT DISTINCT industry_id, industry_label,
           3::smallint AS pool_size, stock_code
    FROM index_stocks
    UNION ALL
    SELECT DISTINCT industry_id, industry_label,
           0::smallint AS pool_size, stock_code
    FROM index_stocks WHERE stock_num < 51
    UNION ALL
    SELECT DISTINCT industry_id, industry_label,
           1::smallint AS pool_size, stock_code
    FROM index_stocks WHERE stock_num >= 51 AND stock_num <= 180
    UNION ALL
    SELECT DISTINCT industry_id, industry_label,
           2::smallint AS pool_size, stock_code
    FROM index_stocks WHERE stock_num > 180
"""

# Step 5a (etf arm) — the per-pool union of the industry's member ETFs.
# Membership is the same two-hop hop analysis.margin_industry_stats' ETF
# side uses: ETF -> sec_classification.parent_index_code -> the parent
# index's industry_id + pool_size class (the parent's stock_num count).
# The parent filters mirror the stock arm / load SQL exactly (type =
# 'index', active, industryed, compositioned via index_counts); DUMMY_*
# parents (the placeholder parents of orphan ETFs — they carry an
# industry but no composition, hence no index_counts row) are excluded
# explicitly. ETF margin data lives in stats.etf_liquidity_margin (SSE
# margin-eligible ETFs; SZSE lists no margin ETFs).
ETF_POOL_UNION_TEMP_SQL = """
    CREATE TEMP TABLE _pu_etf AS
    WITH index_counts AS (
        SELECT code AS index_code,
               COUNT(DISTINCT stock_code) AS stock_num
        FROM stats.sec_composition
        WHERE source_type = 'index'
        GROUP BY code
    ),
    parent_indices AS (
        SELECT
            ic.stock_num,
            ic.index_code,
            sc.industry_id,
            COALESCE(sc.industry_label, sc.industry_id) AS industry_label
        FROM index_counts ic
        JOIN stats.sec_classification sc
            ON sc.code = ic.index_code AND sc.type = 'index'
        WHERE sc.industry_id IS NOT NULL AND sc.industry_id <> ''
          AND sc.is_active = TRUE
          AND sc.is_dummy = FALSE
    ),
    etf_members AS (
        SELECT
            pi.stock_num,
            pi.industry_id,
            pi.industry_label,
            sc.code AS etf_code
        FROM parent_indices pi
        JOIN stats.sec_classification sc
            ON sc.parent_index_code = pi.index_code AND sc.type = 'etf'
        WHERE sc.is_active = TRUE
    )
    SELECT DISTINCT industry_id, industry_label,
           3::smallint AS pool_size, etf_code
    FROM etf_members
    UNION ALL
    SELECT DISTINCT industry_id, industry_label,
           0::smallint AS pool_size, etf_code
    FROM etf_members WHERE stock_num < 51
    UNION ALL
    SELECT DISTINCT industry_id, industry_label,
           1::smallint AS pool_size, etf_code
    FROM etf_members WHERE stock_num >= 51 AND stock_num <= 180
    UNION ALL
    SELECT DISTINCT industry_id, industry_label,
           2::smallint AS pool_size, etf_code
    FROM etf_members WHERE stock_num > 180
"""

# Step 5b — final aggregation joins, one per aggregation source, each
# GROUP BY (date, industry_id, pool_size) -> SUM(trading_amount) with the
# source's label_dim code as a literal (no CASE). Each security counted
# once per (industry, pool) slice (union, not sum-per-index). The stock
# arm reads _pu x stock_liquidity_margin (aggregation_src = 2); the ETF
# arm reads _pu_etf x etf_liquidity_margin (aggregation_src = 1). The
# src-3 (all) total is the COMBINED stock+ETF sum — assembled in pandas
# (outer merge + add-with-mask), not in SQL. industry_label rides the
# GROUP BY (constant per industry in the union temp). In incremental
# mode the date filter ``AND slm.date = ANY($1::date[])`` is appended so
# only target dates are aggregated (the temp tables are
# date-independent).
_POOL_AMOUNT_JOIN_SQL_FULL = """
    SELECT
        extract(epoch from slm.date)::float8 AS date,
        pu.industry_id,
        pu.industry_label,
        pu.pool_size,
        2::smallint AS aggregation_src,
        SUM(slm.trading_amount) AS total_trading_amount
    FROM _pu pu
    JOIN stats.stock_liquidity_margin slm
        ON slm.code = pu.stock_code
    WHERE slm.trading_amount IS NOT NULL
    GROUP BY slm.date, pu.industry_id, pu.industry_label, pu.pool_size
"""

_POOL_AMOUNT_JOIN_SQL_INCREMENTAL = """
    SELECT
        extract(epoch from slm.date)::float8 AS date,
        pu.industry_id,
        pu.industry_label,
        pu.pool_size,
        2::smallint AS aggregation_src,
        SUM(slm.trading_amount) AS total_trading_amount
    FROM _pu pu
    JOIN stats.stock_liquidity_margin slm
        ON slm.code = pu.stock_code
    WHERE slm.trading_amount IS NOT NULL
      AND slm.date = ANY($1::date[])
    GROUP BY slm.date, pu.industry_id, pu.industry_label, pu.pool_size
"""

_POOL_ETF_AMOUNT_JOIN_SQL_FULL = """
    SELECT
        extract(epoch from elm.date)::float8 AS date,
        pu.industry_id,
        pu.industry_label,
        pu.pool_size,
        1::smallint AS aggregation_src,
        SUM(elm.trading_amount) AS total_trading_amount
    FROM _pu_etf pu
    JOIN stats.etf_liquidity_margin elm
        ON elm.code = pu.etf_code
    WHERE elm.trading_amount IS NOT NULL
    GROUP BY elm.date, pu.industry_id, pu.industry_label, pu.pool_size
"""

_POOL_ETF_AMOUNT_JOIN_SQL_INCREMENTAL = """
    SELECT
        extract(epoch from elm.date)::float8 AS date,
        pu.industry_id,
        pu.industry_label,
        pu.pool_size,
        1::smallint AS aggregation_src,
        SUM(elm.trading_amount) AS total_trading_amount
    FROM _pu_etf pu
    JOIN stats.etf_liquidity_margin elm
        ON elm.code = pu.etf_code
    WHERE elm.trading_amount IS NOT NULL
      AND elm.date = ANY($1::date[])
    GROUP BY elm.date, pu.industry_id, pu.industry_label, pu.pool_size
"""


class IndustryBuild(DataBuild):
    """``python -m builds.industry`` — composite industry OHLC build."""

    title = ("BUILD INDUSTRY BASIC STATS "
             "(composite rebased-to-100 OHLC per date x industry x pool_size, "
             "per-source margin rows by aggregation_src)")
    component = "industry"

    @staticmethod
    def _shape_amount_frame(amt_df: pd.DataFrame) -> pd.DataFrame:
        """Shape one per-source amount frame (date, industry_id,
        industry_label, pool_size, aggregation_src, total_trading_amount)
        for the merge/concat: total float64, date datetime64[ns] (the
        GPU-native merge dtype the main frame uses), pool/agg codes int16
        (the label_dim code dtype riding frames). Empty frames pass
        through unchanged (no columns to shape)."""
        if amt_df.empty:
            return amt_df
        amt_df["total_trading_amount"] = \
            amt_df["total_trading_amount"].astype(float)
        amt_df["date"] = epoch_col_to_dt64(
            amt_df["date"], unit="ns", index=amt_df.index)
        amt_df["pool_size"] = amt_df["pool_size"].astype("int16")
        amt_df["aggregation_src"] = amt_df["aggregation_src"].astype("int16")
        return amt_df

    def add_arguments(self, parser) -> None:
        self.add_force_arg(parser)
        self.add_date_arg(parser)
        # --archive (user-directed 2026-12-16): the repair run mode — its
        # --force/--date conflicts are validated centrally in
        # DataPipeline.parse_argv.
        self.add_archive_arg(parser)

    def apply_args(self) -> None:
        # --date / --force are mutually exclusive; parse the forced date early.
        self.forced_date = self.apply_date_force_args()

    def header_fields(self) -> dict:
        return {
            "index_table": TABLE,
            "mode": "FORCE (full recompute)" if self.args.force
                    else "ARCHIVE (full source-vs-DB comparison)"
                    if self.args.archive
                    else f"DATE MODE (forced single date: {self.forced_date})"
                    if self.forced_date is not None
                    else "incremental (missing dates only)",
        }

    async def run(self) -> None:
        args = self.args
        forced = self.forced_date
        # Dates detected as present-but-incomplete in incremental mode —
        # their rows must be REFRESHED by the upsert (Step 6 bypasses the
        # already-present skip check for them). Stays empty in --date /
        # --force modes.
        incomplete: Set[datetime.date] = set()

        conn = await self.open_conn()
        try:
            # ---- Step 0: determine target dates -------------------------------
            if forced is not None:
                # --date mode: bypass the DB missing-date skip — the forced date
                # is ALWAYS recomputed and upserted (existing rows refresh via
                # the upsert path below; no truncation, no deletes). The date
                # must exist in the source identity table, else there is no
                # source data to aggregate for it.
                logger.info(f"    -> --date mode: checking stats.index_identity for "
                      f"{forced}...")
                id_rows = await conn.fetch(
                    "SELECT DISTINCT date FROM stats.index_identity WHERE date = $1",
                    forced,
                )
                target_dates = forced_date_scope(
                    {r["date"] for r in id_rows}, forced,
                    source_label="stats.index_identity",
                )
            elif args.force:
                logger.info("\n[0/6] Force mode: truncating industry_basic_stats...")
                await truncate_table_async(conn, TABLE)
                target_dates: Optional[Set[datetime.date]] = None
                logger.info("    -> truncated; will recompute all rows")
            elif args.archive:
                # --archive (user-directed 2026-12-16): the key compare IS
                # the plan — stats.index_identity dates vs the target table
                # over the FULL history; the plan's missing dates drive the
                # same incremental load + rebase + aggregate path below.
                # The incomplete / NULL-mean_pe self-heal probes are
                # non-archive semantics (coverage heuristics, not key gaps).
                from _common.archive_compare import (
                    ArchiveComparison,
                    DbSourceAdapter,
                )

                logger.info("\n[0/6] ARCHIVE: comparing stats.index_identity "
                        f"vs {TABLE} over the FULL history (date grain — "
                        "pool_size is derived, so the PK pair grain is not "
                        "comparable)...")
                comparison = ArchiveComparison(
                    source=DbSourceAdapter(
                        "stats.index_identity", ("date",),
                        read_conn=conn,
                        label="stats.index_identity dates",
                    ),
                    target_table=TABLE,
                    conn=conn,
                    logger=logger,
                )
                plan = await comparison.run()
                # industry aggregates are an A-share trading-day series —
                # holiday source dates are skipped, not built (the same
                # filter the incremental plan applies).
                target_dates = {d for d in plan.recompute_dates
                                if is_trading_day(d)}
                logger.info(f"    -> archive plan: {len(target_dates)} "
                        "computable dates missing from the table")
                if not target_dates:
                    logger.info("    -> DB is up to date; nothing to do.")
                    return
            else:
                logger.info("\n[0/6] Detecting missing dates "
                      "(source: index_identity vs industry_basic_stats)...")
                target_dates = await find_missing_analysis_dates(
                    conn, TABLE, ["stats.index_identity"],
                )
                # index_identity still carries CN-holiday dates via cross-border
                # indices' REAL rows (e.g. 930604 中国互联网30 trades HK/US
                # sessions) — industry aggregates are A-share trading-day series,
                # so holiday targets are skipped, not built from a partial pool.
                target_dates = {d for d in target_dates if is_trading_day(d)}
                logger.info(f"    -> {len(target_dates)} dates missing from {TABLE}")
                # Dates present but INCOMPLETE (fewer industries than the
                # member data now supports — partial writes from a build that
                # ran mid-fetch; see _INCOMPLETE_DATES_SQL). Same trading-day
                # filter: cross-border member rows on CN holidays must not
                # flag a holiday as incomplete.
                inc_rows = await conn.fetch(_INCOMPLETE_DATES_SQL)
                incomplete = {r["date"] for r in inc_rows
                              if is_trading_day(r["date"])}
                if incomplete:
                    logger.info(f"    -> {len(incomplete)} INCOMPLETE dates "
                          f"(industry count below member-data count; "
                          f"recomputing): "
                          f"{', '.join(str(d) for d in sorted(incomplete))}")
                # NULL-mean_pe dates (member pe landed after the date was
                # built — see _NULL_PE_DATES_SQL): same refresh-by-upsert
                # treatment as the incomplete dates.
                nullpe_rows = await conn.fetch(_NULL_PE_DATES_SQL)
                nullpe = {r["date"] for r in nullpe_rows
                          if is_trading_day(r["date"])}
                if nullpe:
                    logger.info(f"    -> {len(nullpe)} NULL-mean_pe dates "
                          f"(member pe landed after the date was built; "
                          f"recomputing): "
                          f"{', '.join(str(d) for d in sorted(nullpe))}")
                    incomplete |= nullpe
                # Per-source margin backfill dates (see
                # _MARGIN_SOURCE_BACKFILL_DATES_SQL): dates written before
                # the 2026-12-18 aggregation_src split carry src-3 rows
                # alone — re-targeting them backfills the per-source rows
                # over the full history without a --force rebuild. The set
                # can be the WHOLE history on the first run after the
                # split, so the printed list caps at 10.
                msrc_rows = await conn.fetch(_MARGIN_SOURCE_BACKFILL_DATES_SQL)
                msrc = {r["date"] for r in msrc_rows
                        if is_trading_day(r["date"])}
                if msrc:
                    msrc_head = ', '.join(
                        str(d) for d in sorted(msrc)[:10])
                    logger.info(f"    -> {len(msrc)} per-source-margin-backfill "
                          f"dates (aggregation_src 1/2 rows missing entirely; "
                          f"recomputing): {msrc_head}"
                          f"{' ...' if len(msrc) > 10 else ''}")
                    incomplete |= msrc
                target_dates |= incomplete
                if not target_dates:
                    logger.info("    -> DB is up to date; nothing to do.")
                    return

            # ---- Step 1: load (date, code, industry_id, OHLC, pe, stock_num) --
            # In incremental mode, only target_dates + each code's first-close
            # row are loaded (rebase anchor) — full history is NOT loaded
            # because rebase_ohlc only needs the first close per code. In
            # force mode, full history is loaded for a complete recompute.
            incremental = (target_dates is not None and len(target_dates) > 0)
            if incremental:
                sorted_dates = sorted(target_dates)
                logger.info(f"\n[1/6] Loading (date, code, industry_id, OHLC, pe, "
                      f"stock_num) — INCREMENTAL: {len(sorted_dates)} target "
                      f"dates + first-close row per code (rebase anchor)...")
                rows = await conn.fetch(
                    LOAD_INDEX_DATA_SQL_INCREMENTAL, sorted_dates
                )
            else:
                logger.info("\n[1/6] Loading (date, code, industry_id, OHLC, pe, "
                      "stock_num) from index_basic_stats LEFT JOIN index_valuation "
                      "JOIN sec_classification (compositioned indices only), stock_num "
                      "via LATERAL sec_composition latest-snapshot (no date filter)...")
                rows = await conn.fetch(LOAD_INDEX_DATA_SQL_FULL)
                # Trading-day filter (same rationale as the target-date filter
                # above — cross-border member rows on CN holidays must not
                # produce partial-coverage industry aggregates). The SQL
                # returns date as extract(epoch)::float8, so decode to a
                # python date host-side before is_trading_day (a raw float
                # crashed it — epoch → UTC date is exact for PG dates).
                n_before = len(rows)
                rows = [
                    r for r in rows
                    if is_trading_day(
                        datetime.date(1970, 1, 1)
                        + datetime.timedelta(seconds=r["date"])
                    )
                ]
                if n_before != len(rows):
                    logger.info(f"    -> dropped {n_before - len(rows):,} non-trading-"
                          f"day source rows (CN holidays)")
            logger.info(f"    -> {len(rows):,} rows across "
                  f"{len(set(zip(rec_col(rows, 'industry_id'), rec_col(rows, 'code'))))} "
                  f"(industry, code) pairs")

            if not rows:
                logger.info("    -> no data; aborting.")
                return

            # Whole-column extraction + vectorized conversions (no per-row
            # float()/int() loops — NaN handling is delegated to the numeric
            # dtype; NULLs arrive as None → NaN in float columns automatically).
            df = pd.DataFrame(rec_cols(rows))
            df["open"] = df["open"].astype(float)
            df["high"] = df["high"].astype(float)
            df["low"] = df["low"].astype(float)
            df["close"] = df["close"].astype(float)
            df["pe"] = df["pe"].astype(float)
            # PE == 0 is a "no data" marker, never a real valuation (impossible
            # for a price>0 index; SZSE-style loss-making marker). Treat as NULL
            # so aggregate_by_pool's mean SKIPS it — a slice with no usable PE
            # lands NULL (empty in the UI), never 0.
            df["pe"] = df["pe"].where(df["pe"] != 0)
            df["stock_num"] = df["stock_num"].astype("Int64")
            # datetime64[ns] date column — GPU-native through the whole
            # pipeline. The date column arrives as NATIVE float8
            # (extract(epoch) in SQL) and epoch_col_to_dt64 materializes the
            # explicit [ns] unit in ONE host pass. Object-dtype python dates
            # would raise cuDF MixedTypeError and poison the frame into CPU
            # fallbacks (see compute.py docstring). Converted back to python
            # dates only at the DB-insert boundary. [ns] pins the resolution
            # (cudf.pandas dtype would otherwise depend on backend — a
            # mixed-resolution merge breaks under cudf.pandas).
            df["date"] = epoch_col_to_dt64(df["date"], unit="ns", index=df.index)
            # Drop rows with NaN/zero close (can't rebase from zero).
            df = df[df["close"].notna() & (df["close"] > 0)].copy()

            # ---- Step 2: rebase each code's OHLC to 100 at its first close ----
            logger.info("\n[2/6] Rebased-to-100 OHLC at per-index first available close "
                  "(history start, single scale factor per index)...")
            df = rebase_ohlc(df)
            logger.info(f"    -> rebased {len(df):,} rows across {df['code'].nunique()} "
                  f"indices")

            # ---- Incremental filter: keep only target_dates for aggregation -----
            if target_dates is not None and len(target_dates) > 0:
                n_before = len(df)
                # datetime64 isin needs Timestamp targets (python dates would
                # never match a datetime64 column).
                ts_targets = pd.to_datetime(sorted(target_dates))
                df = df[df["date"].isin(ts_targets)].reset_index(drop=True)
                logger.info(f"    -> incremental filter: {len(df):,} of {n_before:,} rows "
                      f"are in target_dates (rebase context rows dropped)")

            # ---- Step 3 + 4: classify pool_size + aggregate -------------------
            logger.info("\n[3/6] Classifying pool_size from stock_num "
                  "(small<51, mid 51-180, large >180; NULL->'all' only)...")
            logger.info("\n[4/6] Aggregating mean_open/high/low/close + var_price/mean_pe "
                  "per (date, industry_id, pool_size)...")
            result = aggregate_by_pool(df)
            logger.info(f"    -> {len(result):,} aggregated rows across "
                  f"{result['industry_id'].nunique()} industries x "
                  f"{result['pool_size'].nunique()} pool_size slices")

            # ---- Step 5: compute total_trading_amount via SQL, per
            #      aggregation source (stock union / ETF union) ---------------
            logger.info("\n[5/6] Computing total_trading_amount per aggregation_src "
                  "(stock union x stock_liquidity_margin, ETF union x "
                  "etf_liquidity_margin -> SUM per source)...")

            # 5a. Pool union temp tables — latest snapshot per code, no
            #     snapshot_date. _pu: the stocks composing the member
            #     indices (aggregation_src = 2 universe); _pu_etf: the
            #     member ETFs via parent_index_code (aggregation_src = 1).
            t_pool = time.time()
            await conn.execute("DROP TABLE IF EXISTS pg_temp._pu")
            await conn.execute("DROP TABLE IF EXISTS pg_temp._pu_etf")
            await conn.execute(POOL_UNION_TEMP_SQL)
            await conn.execute(ETF_POOL_UNION_TEMP_SQL)
            # Indexes for the join into each margin table
            await conn.execute("CREATE INDEX _pu_stock ON _pu (stock_code)")
            await conn.execute("CREATE INDEX _pu_etf_code ON _pu_etf (etf_code)")
            await conn.execute("ANALYZE _pu")
            await conn.execute("ANALYZE _pu_etf")
            n_pu = await conn.fetchval("SELECT COUNT(*) FROM _pu")
            n_pu_etf = await conn.fetchval("SELECT COUNT(*) FROM _pu_etf")
            logger.info(f"    [5a] _pu (stock union): {n_pu:,} rows | "
                  f"_pu_etf (ETF union): {n_pu_etf:,} rows "
                  f"({time.time() - t_pool:.1f}s)")

            # 5b. Per-source aggregation joins — direct union x margin table.
            #     In incremental mode, bind target_dates so the SQL only
            #     aggregates amounts for the dates we actually need.
            t_final = time.time()
            incremental_join = (target_dates is not None and len(target_dates) > 0)
            if incremental_join:
                sorted_dates = sorted(target_dates)
                stock_rows = await conn.fetch(
                    _POOL_AMOUNT_JOIN_SQL_INCREMENTAL, sorted_dates
                )
                etf_rows = await conn.fetch(
                    _POOL_ETF_AMOUNT_JOIN_SQL_INCREMENTAL, sorted_dates
                )
                logger.info(f"    [5b] Per-source join + GROUP BY (incremental, "
                      f"{len(sorted_dates)} target dates): stock "
                      f"{len(stock_rows):,} rows, etf {len(etf_rows):,} rows "
                      f"({time.time() - t_final:.1f}s)")
            else:
                stock_rows = await conn.fetch(_POOL_AMOUNT_JOIN_SQL_FULL)
                etf_rows = await conn.fetch(_POOL_ETF_AMOUNT_JOIN_SQL_FULL)
                logger.info(f"    [5b] Per-source join + GROUP BY (full): stock "
                      f"{len(stock_rows):,} rows, etf {len(etf_rows):,} rows "
                      f"({time.time() - t_final:.1f}s)")

            # Cleanup temp tables
            await conn.execute("DROP TABLE IF EXISTS pg_temp._pu")
            await conn.execute("DROP TABLE IF EXISTS pg_temp._pu_etf")

            # Whole-column extraction per source; NULLs arrive as None → NaN
            # via float dtype. An empty rows list builds a frame with NO
            # columns — the shaping would KeyError (2026-10-08 crash when
            # the upstream build had failed), so it runs only on rows.
            stock_df = self._shape_amount_frame(pd.DataFrame(rec_cols(stock_rows)))
            etf_df = self._shape_amount_frame(pd.DataFrame(rec_cols(etf_rows)))

            # 5c. The aggregation_src = 3 (all) total: stock + ETF combined
            #     per (date, industry_id, pool_size) — the Margin Trends
            #     "All (SUM stock+ETF)" semantics. add(fill_value=0) treats
            #     a missing side as 0; the notna-mask keeps NULL when
            #     NEITHER side has data (0 would fabricate turnover for a
            #     no-margin slice).
            amt_keys = ["date", "industry_id", "pool_size"]
            if stock_df.empty and etf_df.empty:
                combined_df = pd.DataFrame(
                    columns=amt_keys + ["total_trading_amount"])
            else:
                side_stock = (None if stock_df.empty else
                              stock_df[amt_keys + ["total_trading_amount"]])
                side_etf = (None if etf_df.empty else
                            etf_df[amt_keys + ["total_trading_amount"]])
                if side_etf is None:
                    combined_df = side_stock
                elif side_stock is None:
                    combined_df = side_etf
                else:
                    merged = side_stock.merge(
                        side_etf, on=amt_keys, how="outer",
                        suffixes=("_stock", "_etf"),
                    )
                    combined_df = merged[amt_keys].copy()
                    combined_df["total_trading_amount"] = (
                        merged["total_trading_amount_stock"]
                        .add(merged["total_trading_amount_etf"], fill_value=0)
                        .where(
                            merged["total_trading_amount_stock"].notna()
                            | merged["total_trading_amount_etf"].notna()
                        )
                    )

            # ---- Step 6: merge + upsert ---------------------------------------
            logger.info(f"\n[6/6] Merging composite + per-source rows, "
                  f"upserting into {TABLE}...")
            # The composite rows ARE the aggregation_src = 3 (all) slice.
            result["aggregation_src"] = np.int16(AGGREGATION_SRC_CODE["all"])
            if combined_df.empty:
                # No margin data at all — skip the merge (an empty frame
                # would have float64 dtypes for the key columns because
                # pandas defaults empty columns to float64, which then
                # clashes with result's dtypes and aborts the merge).
                # Just attach a NULL total_trading_amount column to result.
                result["total_trading_amount"] = None
            else:
                result = result.merge(
                    combined_df, on=["date", "industry_id", "pool_size"],
                    how="left",
                )
                # Rows without margin data keep NaN — the numeric pass of
                # sanitize_for_db_insert below converts NaN/inf -> None
                # (asyncpg SQL NULL); a pre-boundary .where(notna, None)
                # would cast the column to object and poison cudf ops.
            # The per-source rows (aggregation_src 2 stock / 1 etf) carry
            # ONLY total_trading_amount (+ keys + industry_label) — the
            # concat widens them with NaN composite columns (mean_*, var,
            # pe, index_count), which sanitize writes as SQL NULL.
            src_frames = [f for f in (stock_df, etf_df) if not f.empty]
            if src_frames:
                result = pd.concat([result] + src_frames, ignore_index=True)
                # index_count: int64 (composite rows) + all-NaN (per-source
                # rows, column absent in their frames) upcasts to float64 —
                # recast to nullable Int64 so sanitize's non-float numeric
                # branch keeps python ints for asyncpg's INTEGER column
                # (float values would be rejected). Emit-boundary cast —
                # the sanctioned Int64 spot (cudf-dtypes).
                result["index_count"] = result["index_count"].astype("Int64")
            # Partition-key-major layout: sort by industry_id (the table's
            # HASH partition key) so downstream sanitize + writes stream
            # whole-industry runs — matching the key-batched write pattern.
            # Sorts while date is still datetime64 (GPU-native sort); the
            # python-date conversion below must come AFTER it.
            result = result.sort_values(
                ["industry_id", "date", "pool_size", "aggregation_src"]
            ).reset_index(drop=True)

            # trading_amt_per_pct_change = total_trading_amount /
            # (mean_close - mean_open), signed — capital per unit of the
            # composite slice's open→close move. NULL when either input is
            # missing (e.g. no stock amount data) or the value overflows
            # NUMERIC(18,6); a flat composite day (den 0) floors to the raw
            # total (mov_ave_spread zero-denominator convention).
            compute_trading_amt_per_move(
                result,
                amount_col="total_trading_amount",
                open_col="mean_open",
                close_col="mean_close",
            )
            n_with_amt = result["total_trading_amount"].notna().sum()
            logger.info(f"    -> {len(result):,} total rows | "
                  f"{n_with_amt:,} with total_trading_amount | "
                  f"{len(result) - n_with_amt:,} without (NULL)")

            # Sanitize the aggregated result for asyncpg upsert. Replaces the
            # per-row iterrows dict construction (with manual float()/int()
            # casts + NaN->None) with a single vectorized pass: round (skipped),
            # inf->NaN, NaN->None, to_dict. The non-numeric columns
            # (industry_id, pool_size, industry_label) pass through unchanged.
            # date stays datetime64 on the frame (object-date columns poison
            # every cudf op with MixedTypeError fallbacks) and is materialized
            # to python datetime.date host-side via date_cols.
            data = sanitize_for_db_insert(
                result,
                numeric_cols=[
                    "index_count", "mean_open", "mean_high", "mean_low",
                    "mean_close", "var_price", "mean_pe", "total_trading_amount",
                    "trading_amt_per_pct_change",
                ],
                date_cols=["date"],
            )

            # Pre-check: skip already-present dates (safety net — the
            # find_missing_analysis_dates pre-check in Step 0 already filters
            # target_dates, but this catches any edge cases). In force mode the
            # table was truncated so every row is new — skip the check.
            # --date mode bypasses it too: already-present forced-date rows must
            # be REFRESHED via the upsert below, not skipped. Incomplete dates
            # bypass it for the same reason: their existing rows are exactly
            # what the recompute must overwrite (2026-10-17: this filter
            # discarded 286,958 repair rows as "already present", inserted 0).
            if not args.force and forced is None:
                if incomplete:
                    logger.info("    -> skip check bypassed for "
                          f"{len(incomplete)} incomplete-date targets "
                          "(upsert refreshes their existing rows)")
                else:
                    n_before = len(data)
                    data = await filter_rows_to_missing_dates_async(conn, TABLE, data)
                    n_skipped = n_before - len(data)
                    if n_skipped > 0:
                        logger.info(f"    -> skip check: {n_skipped:,} of {n_before:,} rows "
                              f"already present (skipped)")

            # Force mode: table is pre-truncated → key-batched COPY (whole
            # industry_id groups per chunk — the table's HASH partition key;
            # never splits an industry across chunks). Incremental mode:
            # copy_or_upsert_split_async splits at MAX(date) so new dates use
            # COPY and gaps use upsert.
            if args.force:
                n = await batched_copy_by_key_async(
                    conn, TABLE, data, key="industry_id", label="baseline",
                )
                logger.info(f"    -> key-batched COPY-inserted {n:,} rows")
            else:
                n_copied, n_upserted = await copy_or_upsert_split_async(
                    conn, TABLE, data,
                    key_columns=["date", "industry_id", "pool_size",
                                 "aggregation_src"],
                )
                n = n_copied + n_upserted
                via = "COPY" if n_copied > 0 and n_upserted == 0 else \
                      f"COPY+upsert ({n_copied}+{n_upserted})" if n_copied > 0 else \
                      "upsert"
                logger.info(f"    -> inserted {n:,} rows via {via}")

        finally:
            # Close with a timeout — after heavy bulk inserts the PostgreSQL
            # server can be saturated with WAL checkpoint I/O, making
            # conn.close() stall on the Terminate message + TCP teardown.
            await self.close_conn(conn)


if __name__ == "__main__":
    IndustryBuild().execute()
