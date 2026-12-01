"""Broad-market benchmark SQL for the industry-attributions step.

Shared composition CTEs (latest/holdings/industry_stocks/benchmark_shared)
plus the MERGED broad-market computation — the non_this_industry_* return
decomposition — as three statements:

  build_warmup_ctas_sql()   — ONE pass per run: the return decomposition
                              over the whole needed range into the session
                              temp table WARMUP_TEMP_TABLE (per (industry,
                              benchmark, date): bench_prev_close +
                              non_industry_return).
  build_computed_ctas_sql() — ONE pass per run: the daily price and the
                              rolling_Xdays_price windows over the staged
                              series into the session temp table
                              COMPUTED_TEMP_TABLE.
  MERGED_BROAD_MARKET_INSERT_SQL — per date batch: joins the staged rows
                              onto the stats.cross_stats industry grain
                              and INSERTs the trading_amt rows.

The CTE bodies are the former single-statement template's, verbatim —
only regrouped — so the staged form computes what the per-batch form
computed.

WHY STAGED (2026-11-26). The per-batch form re-derived the whole chain
for EVERY date batch, and the chain's cost is proportional to
(needed pairs × RANGE DAYS) with the range open upward (``date >=
lookback``): a batch aggregated everything from its own 510td lookback
up to the LATEST source date. A batch anchored two years back therefore
aggregated ~1,400 days to write 20 (observed 780-840 s vs ~270 s for a
batch at the frontier), and a 1,670-date rebuild re-aggregated ~92,000
pair-days to emit 2,180 — 11-17 h, paid again after every kill. The
chain has no cross-date dependency beyond one LAG row, so it runs once
over [run lookback, last target date] and every batch reads the staged
rows. Trailing-ROW windows make a target's value depend only on its own
preceding rows, so staging is value-identical to the per-batch form —
it only ever ADDS history ahead of a batch's first date, where the old
per-batch cap could leave a window short for a benchmark with missing
trading days.

SOURCE DEDUPE (2026-09-04): the weights and the trading-amount split are
NOT recomputed here anymore — they are read straight from
``stats.cross_stats`` (sec_type='industry', built by builds.cross_stats):

  industry_shared_weight      = cs.code_sec_shared_weight   (SUM of member
                                indices' pair shared weights — the former
                                SUM-over-pair-rows aggregation)
  benchmark_non_this_industry_trading_amt = cs.non_shared_trading_amount
                                (benchmark − shared turnover split — the
                                former stock_liquidity_margin fan-out with
                                the EXISTS close probe)

What REMAINS here is the attribution-specific return decomposition
(shared_portfolio returns, non_industry_returns, rolling_*days_price) —
not cross-security sharing logic, so it stays in analysis.industry_attributions.
It still needs the composition CTEs: shared_stocks feeds the weighted
shared return, and ``benchmark_shared`` is recomputed RAW (NULL when the
benchmark shares no stock with the industry union) because the
cross_stats stored value is COALESCED to 0 — a 0 would flip the
NULL-return case into a full bench return and change the decomposition.
"""
from __future__ import annotations

from analysis.market_beta.attributions.config import (
    COMPUTED_TEMP_TABLE,
    LOOKBACK_EXTRA_CALENDAR_DAYS,
    LOOKBACK_TRADING_DAYS,
    ROLLING_WINDOWS,
    WARMUP_TEMP_TABLE,
)


# ---------------------------------------------------------------------------
#  Composition CTEs — shared between the broad-market statements and the
#  member-index map populate. Defined once to avoid duplication.
#
#  CTE chain:
#    latest            — latest snapshot_date per index code (source_type
#                        ='index', stock_code NOT NULL).
#    holdings          — latest-snapshot holdings (code, stock_code,
#                        weight_pct) for indices.
#    industry_stocks   — DISTINCT (industry_id, stock_code) across all member
#                        indices (the UNION of stocks held by ANY industry
#                        member). Each stock counted once per industry.
#    benchmark_shared  — per (industry_id, benchmark_code): SUM(benchmark
#                        weight_pct) on the industry's union stocks.
#                        Constant across dates. Pairs with no overlap are
#                        absent (NULL after LEFT JOIN -> coerced to 0).
_COMPOSITION_CTES = """latest AS (
    SELECT code, MAX(snapshot_date) AS max_date
    FROM stats.sec_composition
    WHERE source_type = 'index'
      AND stock_code IS NOT NULL
    GROUP BY code
),
holdings AS (
    SELECT sc.code, sc.stock_code, sc.weight_pct
    FROM stats.sec_composition sc
    JOIN latest ld
        ON sc.code = ld.code AND sc.snapshot_date = ld.max_date
    WHERE sc.source_type = 'index'
      AND sc.stock_code IS NOT NULL
),
industry_stocks AS (
    SELECT DISTINCT cls.industry_id, h.stock_code
    FROM holdings h
    JOIN stats.sec_classification cls
        ON cls.code = h.code AND cls.type = 'index'
    WHERE cls.industry_id IS NOT NULL
      AND cls.industry_id <> ''
      AND cls.is_active = TRUE
      AND cls.is_industry_not_strategy = TRUE
      {industry_filter}
),
benchmark_shared AS (
    SELECT
        ist.industry_id,
        h.code AS benchmark_code,
        SUM(h.weight_pct) AS benchmark_shared_weight
    FROM industry_stocks ist
    JOIN holdings h ON h.stock_code = ist.stock_code
    GROUP BY ist.industry_id, h.code
)"""


def _format_composition_ctes(industry_filter: str = "") -> str:
    """Format _COMPOSITION_CTES with the given industry_filter placeholder."""
    return _COMPOSITION_CTES.format(industry_filter=industry_filter)


# ---------------------------------------------------------------------------
#  CTE blocks of the broad-market computation
# ---------------------------------------------------------------------------

_BROAD_CODES_CTE = """broad_codes AS (
    SELECT DISTINCT code
    FROM stats.sec_index_tags
    WHERE is_broad_market = TRUE
)"""

_INDUSTRY_SHARED_CTE = """industry_shared AS (
    -- Weights + trading split + the CONSOLIDATED offset primitive at
    -- INDUSTRY grain, straight from stats.cross_stats (builds.cross_stats):
    -- code_sec_shared_weight is ALREADY the SUM of member indices' pair
    -- shared weights (former trading_amt aggregation, rounded 4dp at
    -- build time), non_shared_trading_amount the benchmark − shared
    -- turnover split, and the two code_price_with_benchmark_offset*
    -- columns the pair-grain offsets SUMmed over member indices (the
    -- consolidated benchmark-offset view — no local recomputation).
    SELECT
        cs.code AS industry_id,
        cs.benchmark_code,
        cs.date,
        cs.code_sec_shared_weight AS industry_shared_weight,
        cs.non_shared_trading_amount,
        cs.code_price_with_benchmark_offset,
        cs.code_price_with_benchmark_offset_by_weighted_amt
    FROM stats.cross_stats cs
    WHERE cs.sec_type = 'industry'
      AND cs.code_sec_shared_weight IS NOT NULL
      {date_filter}
)"""

# Non-this-industry price decomposition: the shared-stock portfolio
# returns (stock_daily → stock_returns → shared_portfolio) and the
# per-(pair, date) non-industry return.
_RETURN_DECOMPOSITION_CTES = """{needed_pairs_cte}shared_stocks AS (
    SELECT DISTINCT
        ist.industry_id,
        h.code AS benchmark_code,
        h.stock_code,
        h.weight_pct
    FROM industry_stocks ist
    JOIN holdings h ON h.stock_code = ist.stock_code
    {pair_filter}
    WHERE h.code IN (SELECT code FROM broad_codes)
),
unique_stock_codes AS (
    SELECT DISTINCT stock_code FROM shared_stocks
),
stock_daily AS MATERIALIZED (
    SELECT
        usc.stock_code,
        sbs.date,
        sbs.close,
        LAG(sbs.close) OVER w AS prev_close
    FROM unique_stock_codes usc
    JOIN stats.stock_basic_stats sbs ON sbs.code = usc.stock_code
    WHERE sbs.close IS NOT NULL
      {stock_hist_filter}
    WINDOW w AS (PARTITION BY usc.stock_code ORDER BY sbs.date)
),
stock_returns AS MATERIALIZED (
    SELECT
        stock_code,
        date,
        CASE
            WHEN prev_close IS NOT NULL AND prev_close != 0
            THEN (close - prev_close) / prev_close
            ELSE NULL
        END AS stock_return
    FROM stock_daily
),
bench_daily AS (
    SELECT
        code AS benchmark_code,
        date,
        close,
        LAG(close) OVER w AS prev_close
    FROM stats.index_basic_stats
    WHERE code IN (SELECT code FROM broad_codes)
      AND close IS NOT NULL
      {bench_hist_filter}
    WINDOW w AS (PARTITION BY code ORDER BY date)
),
bench_returns AS (
    SELECT
        benchmark_code,
        date,
        close,
        prev_close
    FROM bench_daily
),
shared_portfolio AS MATERIALIZED (
    SELECT
        ss.industry_id,
        ss.benchmark_code,
        sr.date,
        SUM(ss.weight_pct * sr.stock_return)
            / NULLIF(SUM(ss.weight_pct) FILTER (WHERE sr.stock_return IS NOT NULL), 0)
            AS shared_return
    FROM shared_stocks ss
    JOIN stock_returns sr ON sr.stock_code = ss.stock_code
    GROUP BY ss.industry_id, ss.benchmark_code, sr.date
),
non_industry_returns AS MATERIALIZED (
    SELECT
        br.benchmark_code,
        bsw.industry_id,
        br.date,
        br.prev_close AS bench_prev_close,
        sp.shared_return,
        bsw.benchmark_shared_weight,
        CASE
            WHEN br.prev_close IS NULL OR br.prev_close = 0 THEN NULL
            WHEN bsw.benchmark_shared_weight IS NULL THEN NULL
            WHEN bsw.benchmark_shared_weight >= 95 THEN NULL
            WHEN bsw.benchmark_shared_weight = 0 OR sp.shared_return IS NULL THEN
                (br.close - br.prev_close) / br.prev_close
            ELSE
                (
                    (br.close - br.prev_close) / br.prev_close
                    - (bsw.benchmark_shared_weight / 100.0) * sp.shared_return
                ) / (1.0 - bsw.benchmark_shared_weight / 100.0)
        END AS non_industry_return
    FROM bench_returns br
    JOIN benchmark_shared bsw
        ON bsw.benchmark_code = br.benchmark_code
    {pairs_filter}
    LEFT JOIN shared_portfolio sp
        ON sp.benchmark_code = br.benchmark_code
       AND sp.industry_id = bsw.industry_id
       AND sp.date = br.date
)"""

# Daily price + the rolling_Xdays_price windows over the staged series.
_COMPUTED_CTE = """computed AS MATERIALIZED (
    SELECT
        nir.industry_id,
        nir.benchmark_code,
        nir.date,
        CASE
            WHEN nir.bench_prev_close IS NOT NULL
                 AND nir.non_industry_return IS NOT NULL
                 AND abs(nir.non_industry_return) <= 0.5
            THEN nir.bench_prev_close * (1 + nir.non_industry_return)
            ELSE NULL
        END AS non_this_industry_price,
{rolling_select}
    FROM non_industry_returns nir
)"""


# ---------------------------------------------------------------------------
#  Rolling price expression
#
#  Non-this-industry price / rolling_Xdays_price / trading_amt computation.
#  Computed ONLY for broad-market benchmarks (sec_index_tags.is_broad_market);
#  for non-broad benchmarks the columns remain NULL.
#
#  Return-based decomposition:
#    shared_portfolio_return = SUM(weight × stock_return) / SUM(weight)
#      for stocks shared between the benchmark and the industry union.
#    non_industry_return = (bench_return - swf × shared_return) / (1 - swf)
#      where swf = benchmark_shared_weight / 100.
#    price (today)  = bench_prev_close × (1 + non_industry_return)
#    rolling_Xdays_price = 100 × exp(sum(ln(1 + non_industry_return))) over
#                      the trailing X-day window ending on `date`. NULL
#                      returns are treated as 0 so the cumprod carries
#                      forward; returns outside [-0.5, 0.5] also treated as 0
#                      to prevent compounding artifacts.
#    trading_amt    = bench.trading_amount - SUM(shared_stock.trading_amount)
def _rolling_price_expr(window: int) -> str:
    """Generate the SQL expression for one rolling X-day price column.

    Computes ``100 × exp(sum(ln(1+r)))`` over the trailing X-day window
    (ROWS BETWEEN (X-1) PRECEDING AND CURRENT ROW). Returns outside
    [-0.5, 0.5] are treated as 0 to prevent artifacts from compounding.
    NULL returns also treated as 0 so the cumprod carries forward.
    """
    return f"""        100.0 * exp(
            SUM(CASE
                WHEN nir.non_industry_return IS NOT NULL
                     AND nir.non_industry_return > -0.5
                     AND nir.non_industry_return <= 0.5
                THEN ln(1.0 + nir.non_industry_return)
                ELSE 0
            END) OVER (
                PARTITION BY nir.industry_id, nir.benchmark_code
                ORDER BY nir.date
                ROWS BETWEEN {window - 1} PRECEDING AND CURRENT ROW
            )
        ) AS non_this_industry_rolling_{window}days_price"""


def _rolling_select() -> str:
    return ",\n        ".join(_rolling_price_expr(w) for w in ROLLING_WINDOWS)


def _rolling_cols() -> str:
    return ",\n".join(
        f"     benchmark_non_this_industry_rolling_{w}days_price"
        for w in ROLLING_WINDOWS
    )


def _rolling_select_cols() -> str:
    return ",\n".join(
        f"    c.non_this_industry_rolling_{w}days_price"
        for w in ROLLING_WINDOWS
    )


# ---------------------------------------------------------------------------
#  The three statements
# ---------------------------------------------------------------------------

# ONE pass per run. Parameters:
#   $1::date[]  — EVERY date the run will write (needed_pairs = the pairs
#                 occurring at any of them: the only pairs the INSERT can
#                 emit; pruning the heavy chain to these keeps the
#                 computed rolling windows value-identical — windows are
#                 partitioned per pair — while cutting the fan-out ~4x).
#   $2::date    — history start: LOOKBACK_TRADING_DAYS (510) broad-benchmark
#                 trading days before the earliest target date, shifted
#                 back by LOOKBACK_EXTRA_CALENDAR_DAYS for per-stock LAG
#                 suspension slack (fetch_incremental_lookback_date).
#   $3::date    — history end = the LAST target date. Trailing windows
#                 never read past their own row, so later source rows are
#                 dead work (the former statement had no upper bound and
#                 aggregated up to the latest source date from EVERY
#                 batch's lookback).
_WARMUP_CTAS_SQL_TEMPLATE = """
CREATE TEMP TABLE {warmup_table} AS
WITH {composition_ctes},
{broad_codes_cte},
{return_decomposition_ctes}
SELECT
    nir.industry_id,
    nir.benchmark_code,
    nir.date,
    nir.bench_prev_close,
    nir.non_industry_return
FROM non_industry_returns nir
"""

# ONE pass per run: the daily price + rolling windows over the staged
# series (one sort per pair). The passthrough CTE keeps the computed
# block's text unchanged — unqualified names would not resolve to the
# temp table.
_COMPUTED_CTAS_SQL_TEMPLATE = """
CREATE TEMP TABLE {computed_table} AS
WITH non_industry_returns AS (
    SELECT * FROM {warmup_table}
),
{computed_cte}
SELECT * FROM computed
"""

# Per date batch: the cross_stats industry grain at the batch's dates
# LEFT JOINed onto the composition-derived benchmark weight and the
# staged decomposition. ``c`` is restricted to the batch's dates so the
# staged table is never the hash side. Parameters:
#   $1::date[]  — the batch's dates.
_MERGED_BROAD_MARKET_INSERT_SQL_TEMPLATE = """
WITH {composition_ctes},
{industry_shared_cte}
INSERT INTO analysis.industry_attributions
    (industry_id, benchmark_code, date, attribution_type,
     industry_shared_weight, benchmark_shared_weight,
     benchmark_non_this_industry_price,
{rolling_cols},
     benchmark_non_this_industry_trading_amt,
     code_price_with_benchmark_offset,
     code_price_with_benchmark_offset_by_weighted_amt)
SELECT
    isw.industry_id,
    isw.benchmark_code,
    isw.date,
    'trading_amt' AS attribution_type,
    isw.industry_shared_weight,
    COALESCE(ROUND(bsw.benchmark_shared_weight, 4), 0) AS benchmark_shared_weight,
    c.non_this_industry_price,
{rolling_select_cols},
    isw.non_shared_trading_amount
        AS benchmark_non_this_industry_trading_amt,
    isw.code_price_with_benchmark_offset,
    isw.code_price_with_benchmark_offset_by_weighted_amt
FROM industry_shared isw
LEFT JOIN benchmark_shared bsw
    ON bsw.industry_id = isw.industry_id
   AND bsw.benchmark_code = isw.benchmark_code
LEFT JOIN (
    SELECT * FROM {computed_table}
    WHERE date = ANY($1::date[])
) c
    ON c.industry_id = isw.industry_id
   AND c.benchmark_code = isw.benchmark_code
   AND c.date = isw.date
{on_conflict}
"""

# Warm-up slot values (B-A5 cap, implemented 2026-08-30): needed-pairs
# pruning + trading-day-precise lookback ($2) with the last-target upper
# bound ($3).
_WARMUP_SLOTS = dict(
    needed_pairs_cte="""needed_pairs AS MATERIALIZED (
    -- Industry-grain pairs with cross_stats rows at the TARGET dates: the
    -- only pairs the final INSERT can emit. Pruning the heavy warm-up
    -- chain to these keeps computed rolling windows bit-identical
    -- (windows are partitioned per pair) while cutting the fan-out ~4x.
    SELECT DISTINCT cs.code AS industry_id, cs.benchmark_code
    FROM stats.cross_stats cs
    WHERE cs.sec_type = 'industry'
      AND cs.code_sec_shared_weight IS NOT NULL
      AND cs.date = ANY($1::date[])
),
""",
    pair_filter=(
        "JOIN needed_pairs np\n"
        "        ON np.industry_id = ist.industry_id\n"
        "       AND np.benchmark_code = h.code"
    ),
    pairs_filter=(
        "JOIN needed_pairs npf\n"
        "        ON npf.industry_id = bsw.industry_id\n"
        "       AND npf.benchmark_code = br.benchmark_code"
    ),
    stock_hist_filter=(
        "AND sbs.date >= $2::date\n      AND sbs.date <= $3::date"
    ),
    bench_hist_filter=(
        "AND date >= $2::date\n      AND date <= $3::date"
    ),
)


def build_warmup_ctas_sql() -> str:
    """The once-per-run warm-up staging statement (see its template)."""
    return _WARMUP_CTAS_SQL_TEMPLATE.format(
        warmup_table=WARMUP_TEMP_TABLE,
        composition_ctes=_format_composition_ctes(""),
        broad_codes_cte=_BROAD_CODES_CTE,
        return_decomposition_ctes=_RETURN_DECOMPOSITION_CTES.format(
            **_WARMUP_SLOTS),
    )


def build_computed_ctas_sql() -> str:
    """The once-per-run rolling-window statement over the staged series."""
    return _COMPUTED_CTAS_SQL_TEMPLATE.format(
        warmup_table=WARMUP_TEMP_TABLE,
        computed_table=COMPUTED_TEMP_TABLE,
        computed_cte=_COMPUTED_CTE.format(rolling_select=_rolling_select()),
    )


# Idempotency guard for the per-batch INSERT: a racing writer can already
# hold a target-date row — a stopped-but-still-committing previous run
# (SIGTERM stays pending while asyncpg awaits a long INSERT, so its
# batches keep committing after the supervisor declared it dead) or a
# killed run's partially-committed batches. Values are deterministic
# functions of the same source data, so skipping an existing row is a
# no-op refresh — the same rationale as the target-date pruning
# (2026-11-20 UniqueViolation incident: (AI, 932000, 2020-07-02,
# trading_amt) inserted by a batch of the dying run).
_ON_CONFLICT_DO_NOTHING = (
    "\nON CONFLICT (industry_id, benchmark_code, date, attribution_type) "
    "DO NOTHING"
)

# Per date batch (every mode — force rebuild, incremental, in-place
# repair: one statement per batch, reading the staged rows).
MERGED_BROAD_MARKET_INSERT_SQL = (
    _MERGED_BROAD_MARKET_INSERT_SQL_TEMPLATE.format(
        composition_ctes=_format_composition_ctes(""),
        industry_shared_cte=_INDUSTRY_SHARED_CTE.format(
            date_filter="AND cs.date = ANY($1::date[])"),
        computed_table=COMPUTED_TEMP_TABLE,
        rolling_cols=_rolling_cols(),
        rolling_select_cols=_rolling_select_cols(),
        on_conflict=_ON_CONFLICT_DO_NOTHING,
    )
)

# Session temp-table lifecycle (staging is idempotent: drop, recreate,
# drop again when the step ends). ANALYZE gives the per-batch INSERT real
# row counts for the staged table.
DROP_WARMUP_TEMP_TABLE_SQL = (
    f"DROP TABLE IF EXISTS pg_temp.{WARMUP_TEMP_TABLE}")
DROP_COMPUTED_TEMP_TABLE_SQL = (
    f"DROP TABLE IF EXISTS pg_temp.{COMPUTED_TEMP_TABLE}")
ANALYZE_COMPUTED_TEMP_TABLE_SQL = f"ANALYZE pg_temp.{COMPUTED_TEMP_TABLE}"


# Re-exported for the member-index SQL module (shared composition CTEs).
__all__ = [
    "MERGED_BROAD_MARKET_INSERT_SQL",
    "build_warmup_ctas_sql",
    "build_computed_ctas_sql",
    "DROP_WARMUP_TEMP_TABLE_SQL",
    "DROP_COMPUTED_TEMP_TABLE_SQL",
    "ANALYZE_COMPUTED_TEMP_TABLE_SQL",
    "LOOKBACK_EXTRA_CALENDAR_DAYS",
    "LOOKBACK_TRADING_DAYS",
    "_format_composition_ctes",
]
