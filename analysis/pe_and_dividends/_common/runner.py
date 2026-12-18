"""Shared run machinery for the TWO pe_and_dividends processes.

(2026-12-17, user-directed "split analysis.pe_and_dividends to two main
processes to pe and dividends, pe is a weekly analysis task, dividend is
a monthly analysis task".) The former single ``analysis.pe_and_dividends``
nightly process is split into two independent entry points over this one
shared machinery:

  - ``analysis.pe_and_dividends.pe``         — the PE process: the 'pe'
    stage only (analysis.pe + the pe_pct bands / pe_pct_streaks /
    pe_ratio internal steps) — a WEEKLY analysis task
    (analysis_weekly tier).
  - ``analysis.pe_and_dividends.dividends``  — the dividends process:
    the 'dividends' / 'tech' / 'deliveries' stages (analysis.dividends +
    the dividend_est estimation curve + the dividend_deliveries rolling
    audit) — a MONTHLY analysis task (analysis_monthly tier).

Both processes iterate the same four sec_types (index / etf / stock /
industry — 'industry' last: its dividend stage cross-sectional-means the
member indices' own analysis.dividends rows) and share:

  - the per-sec_type processors (fully stage-parameterized — each only
    fetches / computes / writes what its ``metrics`` selection names)
  - the split write helpers (analysis.pe / analysis.dividends per metric
    column of the combined detail frame)
  - the per-key missing-date detection (the 2026-12-07 caution-19708
    per-key pe probe + the date-grain dividends/tech probes)
  - the --archive pe-stage full-history key compare
  - the weekly pe_stage_due gate (index / industry — their ONLY pe
    source is the weekly CSIndex peg merge; the gate keeps protecting a
    weekly run fired after a failed merge from a full fetch that would
    write nothing)

Import note: this module imports pandas at the top — it must only be
imported AFTER ``bootstrap_runtime()`` has run. Both entry points
(their ``__main__.py`` files) do that as their first statement; the
``pe`` / ``dividends`` package ``__init__`` files stay import-light
(docstring only) so ``python -m analysis.pe_and_dividends.pe`` never
pulls pandas before the bootstrap.
"""
from __future__ import annotations

import sys

from _common.build_commons import (
    find_missing_analysis_dates,
)
from _common.db_commons import (
    copy_or_upsert_split_async,
    copy_frame_chunked_async,
    chunked_purge_async,
)

import pandas as pd

from analysis._common.sanitize import sanitize_for_db_insert
from _common.df_utils import to_dt64
from _common.df_utils.sanitize import host_unique, safe_columns
from _common.importance import order_codes_or_sorted_async
from analysis.pe_and_dividends._common import build_detail_rows
from analysis.pe_and_dividends._common.codes_summary import (
    refresh_pe_codes_summary,
)
from analysis.pe_and_dividends._common.config import (
    SEC_TYPES,
    SEC_TYPE_IDENTITY_TABLE,
)
from analysis.pe_and_dividends._common.fetch import (
    fetch_active_codes,
    fetch_index_pe_and_close,
    fetch_latest_index_composition,
    fetch_stock_dividends,
    fetch_constituent_closes,
    fetch_etf_close_and_dividends,
    fetch_pe_missing_dates,
    fetch_stock_close,
    fetch_trading_dates,
    fetch_industry_pe_and_close,
    fetch_industry_member_yields,
    pe_stage_due,
)
from analysis.pe_and_dividends.dividends.compute import (
    compute_trailing_12m_dps,
    compute_index_dividend_yield,
    compute_simple_dividend_yield,
    compute_industry_dividend_yield,
)
from analysis.pe_and_dividends.dividends.config import (
    ANALYSIS_NAME_DELIVERIES,
    ANALYSIS_NAME_DIVIDENDS,
    ANALYSIS_NAME_TECH,
    DELIVERIES_TABLE,
    DESCRIPTION_DELIVERIES,
    DESCRIPTION_DIVIDENDS,
    DESCRIPTION_TECH,
    DIVIDENDS_TABLE,
    TECH_TABLE,
)
from analysis.pe_and_dividends.dividends.deliveries import (
    run_dividend_deliveries,
)
from analysis.pe_and_dividends.dividends.tech_stats import run_dividend_tech
from analysis.pe_and_dividends.pe.compute import clean_pe
from analysis.pe_and_dividends.pe.config import (
    ANALYSIS_NAME_PE,
    DESCRIPTION_PE,
    PE_RATIO_TABLE,
    PE_TABLE,
)
from analysis.pe_and_dividends.pe.pct_bands import run_pe_pct_bands
from analysis.pe_and_dividends.pe.pct_streaks import run_pe_pct_streaks
from analysis.pe_and_dividends.pe.ratio import (
    pe_ratio_pending,
    run_pe_ratio,
)

from _common.log_setup import setup_logging
from _common.data_analysis import DataAnalysis
from _common.labels import SEC_TYPE_CODE

logger = setup_logging("pe_and_dividends")

# The per-metric stage keys (the analysis_forecasts --forecast-metrics
# pattern): the split tables run as independent stages. The two
# processes partition this vocabulary — 'pe' is the weekly PE process's
# stage; 'dividends' / 'tech' / 'deliveries' are the monthly dividends
# process's.
STAGE_NAMES = ("pe", "dividends", "tech", "deliveries")


def _normalize_stock_codes(df, col: str) -> None:
    """Normalize a stock-code column in-place by stripping exchange suffixes.

    Vectorized str ops (two kernels total) — replaces the former per-row
    .apply, which paid one proxy Series.__getitem__ fallback per cell."""
    if col in safe_columns(df):
        df[col] = df[col].str.upper().str.replace(
            r"\.(SS|SZ|SH|BJ|HK)$", "", regex=True
        )


async def _process_index(
    conn, read_conn, pool, *, force: bool, metrics: frozenset[str],
    target_dates_pe: set | None,
    target_dates_dy: set | None,
    target_dates_tech: set | None,
    code: str | None = None,
    codes: set | None = None,
) -> int:
    """Process sec_type='index' for the selected metric stages.

    ``read_conn`` (the caller's lag-gated read route) carries the SRC
    fetches; ``conn`` keeps the writes and the same-run RAW steps.

    ``code`` (single-code mode, --code): bypasses the active-universe
    pre-filter and recomputes ALL rows for that one code (upsert).
    ``codes`` (--archive mode): the comparison plan's code set — the
    fetch runs past the active-universe recency window.
    """
    st = "index"
    if "tech" in metrics:
        logger.info(f"\n  [{st}] tech stage: etf-only for now; skipping.")
    if "deliveries" in metrics:
        logger.info(f"\n  [{st}] deliveries stage: etf/stock only (an index "
              f"has no per-share deliveries); skipping.")
    if code is not None:
        code_list = [code]
        logger.info(f"\n  [{st}] SINGLE-CODE mode: processing {code}")
    elif codes is not None:
        # --archive: the plan's codes (recency pre-filter bypassed).
        code_list = sorted(codes)
        logger.info(f"\n  [{st}]   {len(code_list):,} archive plan codes")
        if not code_list:
            logger.info(f"  [{st}]   empty archive plan; skipping.")
            return 0
    else:
        logger.info(f"\n  [{st}] Fetching active codes...")
        # SRC reads (stats identity + importance ranks) — read conn
        codes = await fetch_active_codes(read_conn, st)
        code_list = await order_codes_or_sorted_async(read_conn, codes)
        logger.info(f"  [{st}]   {len(code_list):,} active codes")
        if not code_list:
            logger.info(f"  [{st}]   no active codes; skipping.")
            return 0

    # ---- Fetch source data ----------------------------------------------
    logger.info(f"  [{st}] Fetching PE + close from index_valuation + index_basic_stats...")
    # SRC read — rides the lag-gated read conn
    close_df = await fetch_index_pe_and_close(read_conn, code_list)
    logger.info(f"  [{st}]   {len(close_df):,} (code, date) rows with close")

    if code is not None and close_df.empty:
        logger.info(f"  [{st}]   no source data for {code} in {st}; skipping.")
        return 0

    # ---- Dividend-side fetches + compute (dividends stage only) ----------
    # The index yield needs the LATEST composition, ALL stock dividend
    # events and every constituent's close history — the pe stage skips
    # this whole block.
    if "dividends" in metrics:
        logger.info(f"  [{st}] Fetching latest composition from sec_composition...")
        # SRC read — rides the lag-gated read conn
        comp_df = await fetch_latest_index_composition(read_conn, code_list)
        logger.info(f"  [{st}]   {len(comp_df):,} (index_code, stock_code) composition rows")

        # Get unique constituent stock codes (original format, before normalization)
        if not comp_df.empty:
            constituent_codes = host_unique(comp_df["stock_code"])
        else:
            constituent_codes = []
        logger.info(f"  [{st}]   {len(constituent_codes):,} unique constituent stocks")

        # Fetch ALL stock dividends (small table ~12K rows) — avoids code-format
        # mismatch issues between sec_composition.stock_code and
        # stock_dividends.code (mixed suffix conventions).
        logger.info(f"  [{st}] Fetching ALL stock dividends...")
        # SRC read — rides the lag-gated read conn
        div_df = await fetch_stock_dividends(read_conn, stock_codes=None)
        logger.info(f"  [{st}]   {len(div_df):,} dividend events total")

        # Normalize stock codes for cross-table join: strip exchange suffixes
        # from both composition.stock_code and dividends.code so they match
        # regardless of suffix convention.
        _normalize_stock_codes(comp_df, "stock_code")
        _normalize_stock_codes(div_df, "code")

        logger.info(f"  [{st}] Fetching trading dates...")
        # SRC read — rides the lag-gated read conn
        trading_dates = await fetch_trading_dates(read_conn, st)
        logger.info(f"  [{st}]   {len(trading_dates):,} trading dates")

        # Constituent closes (per-share denominators for the cap-weighted
        # constituent-yield aggregation — see compute_index_dividend_yield).
        logger.info(f"  [{st}] Fetching constituent closes from stock_basic_stats...")
        # SRC read — rides the lag-gated read conn
        stock_close_df = await fetch_constituent_closes(read_conn, constituent_codes)
        logger.info(f"  [{st}]   {len(stock_close_df):,} (code, date) constituent close rows")

        logger.info(f"  [{st}] Computing trailing-12m DPS per constituent stock...")
        stock_dps = compute_trailing_12m_dps(div_df, trading_dates)
        logger.info(f"  [{st}]   {len(stock_dps):,} (stock, date) DPS rows")

        logger.info(f"  [{st}] Computing index dividend_yield (cap-weighted constituent "
              f"trailing yields)...")
        dy_df = compute_index_dividend_yield(comp_df, stock_dps, stock_close_df)
        logger.info(f"  [{st}]   {dy_df['dividend_yield'].notna().sum():,} non-null dividend_yield values")
    else:
        logger.info(f"  [{st}] dividends stage not selected (--metrics); "
              f"skipping dividend-side fetches + compute")
        dy_df = pd.DataFrame()

    # ---- Compute pe (pe stage only) ---------------------------------------
    if "pe" in metrics:
        logger.info(f"  [{st}] Cleaning pe (masking invalid <= 0 / NULL values)...")
        pe = clean_pe(close_df)
        logger.info(f"  [{st}]   {pe.notna().sum():,} non-null pe values")
    else:
        pe = None

    # ---- Build + insert detail rows --------------------------------------
    logger.info(f"  [{st}] Building detail rows...")
    detail_df = build_detail_rows(close_df, pe, dy_df, st)
    logger.info(f"  [{st}]   {len(detail_df):,} detail rows")

    n_detail = await _write_detail(
        conn, st, detail_df, force=force, metrics=metrics,
        target_dates_pe=target_dates_pe,
        target_dates_dy=target_dates_dy,
    )

    # ---- Percentile bands + band-break excursion streaks + PE ratio
    # vs benchmark (internal PE-only steps). Bands are incremental
    # (trailing windows are immutable per completed month); streaks shift
    # with new data, so their scope is rebuilt wholesale on every run that
    # processes the pe stage; the ratio is PK-incremental with its own
    # date-grain detection (benchmark-intersected — pe/ratio.py).
    if "pe" in metrics:
        await run_pe_pct_bands(
            conn, detail_df, sec_type=st, force=force, code_filter=code,
        )
        await run_pe_pct_streaks(conn, detail_df, sec_type=st, code_filter=code)
        await run_pe_ratio(conn, detail_df, sec_type=st, force=force, code_filter=code)

    return n_detail


async def _process_etf(
    conn, read_conn, pool, *, force: bool, metrics: frozenset[str],
    target_dates_pe: set | None,
    target_dates_dy: set | None,
    target_dates_tech: set | None,
    code: str | None = None,
    codes: set | None = None,
) -> int:
    """Process sec_type='etf' for the selected metric stages.

    ``read_conn`` (the caller's lag-gated read route) carries the SRC
    fetches; ``conn`` keeps the writes and the same-run RAW steps.

    ``code`` (single-code mode, --code): bypasses the active-universe
    pre-filter and recomputes ALL rows for that one code (upsert).
    ``codes`` (--archive mode): the comparison plan's code set — the
    fetch runs past the active-universe recency window.
    """
    st = "etf"
    if code is not None:
        code_list = [code]
        logger.info(f"\n  [{st}] SINGLE-CODE mode: processing {code}")
    elif codes is not None:
        # --archive: the plan's codes (recency pre-filter bypassed).
        code_list = sorted(codes)
        logger.info(f"\n  [{st}]   {len(code_list):,} archive plan codes")
        if not code_list:
            logger.info(f"  [{st}]   empty archive plan; skipping.")
            return 0
    else:
        logger.info(f"\n  [{st}] Fetching active codes...")
        # SRC reads (stats identity + importance ranks) — read conn
        codes = await fetch_active_codes(read_conn, st)
        code_list = await order_codes_or_sorted_async(read_conn, codes)
        logger.info(f"  [{st}]   {len(code_list):,} active codes")
        if not code_list:
            logger.info(f"  [{st}]   no active codes; skipping.")
            return 0

    logger.info(f"  [{st}] Fetching close + pe + implied_dividend_per_share...")
    # SRC read — rides the lag-gated read conn
    etf_df = await fetch_etf_close_and_dividends(read_conn, code_list)
    logger.info(f"  [{st}]   {len(etf_df):,} (code, date) rows")

    if code is not None and etf_df.empty:
        logger.info(f"  [{st}]   no source data for {code} in {st}; skipping.")
        return 0

    close_df = etf_df[["code", "date", "close", "pe"]].copy()

    # ---- Dividend price estimation curve (tech stage only) ----------------
    # Needs only the already-fetched close + implied_dividend columns.
    if "tech" in metrics:
        n_tech = await run_dividend_tech(
            conn, st, etf_df, force=force, code=code,
            target_dates=target_dates_tech,
        )
    else:
        logger.info(f"  [{st}] tech stage not selected (--metrics); "
              f"skipping estimation curve")
        n_tech = 0

    # ---- Rolling 5y delivery audit (deliveries stage only) ----------------
    if "deliveries" in metrics:
        div_events = etf_df[etf_df["implied_dividend_per_share"] > 0].copy()
        div_events = div_events.rename(columns={
            "date": "ex_dividend_date",
            "implied_dividend_per_share": "dividend_per_share_pre_tax",
        })[["code", "ex_dividend_date", "dividend_per_share_pre_tax"]]
        n_dl = await run_dividend_deliveries(
            conn, st,
            etf_df[["code", "date", "close", "eps"]],
            div_events,
            force=force, code=code,
        )
    else:
        logger.info(f"  [{st}] deliveries stage not selected (--metrics); "
              f"skipping delivery audit")
        n_dl = 0

    # ---- Remaining stages need the detail frame — a tech/deliveries-only
    # run stops here.
    if "pe" not in metrics and "dividends" not in metrics:
        return n_tech + n_dl

    # ---- Dividend-side fetches + compute (dividends stage only) ----------
    if "dividends" in metrics:
        logger.info(f"  [{st}] Fetching trading dates...")
        # SRC read — rides the lag-gated read conn
        trading_dates = await fetch_trading_dates(read_conn, st)
        logger.info(f"  [{st}]   {len(trading_dates):,} trading dates")

        # Convert ETF adjustment data to dividend events
        div_events = etf_df[etf_df["implied_dividend_per_share"] > 0].copy()
        div_events = div_events.rename(columns={
            "date": "ex_dividend_date",
            "implied_dividend_per_share": "dividend_per_share_pre_tax",
        })[["code", "ex_dividend_date", "dividend_per_share_pre_tax"]]
        logger.info(f"  [{st}]   {len(div_events):,} ETF dividend events")

        # Compute dividend_yield
        dy_df = compute_simple_dividend_yield(close_df, div_events)
    else:
        logger.info(f"  [{st}] dividends stage not selected (--metrics); "
              f"skipping dividend-side compute")
        dy_df = pd.DataFrame()

    # ---- Compute pe (pe stage only) ---------------------------------------
    # (ETF PE is pre-computed by builds.etf via harmonic weighting)
    if "pe" in metrics:
        pe_df = close_df[["code", "date", "pe"]].copy()
        pe = clean_pe(close_df)
        logger.info(f"  [{st}]   {pe.notna().sum():,} non-null pe values")
    else:
        pe = None

    # Build + insert detail rows
    detail_df = build_detail_rows(close_df, pe, dy_df, st)
    logger.info(f"  [{st}]   {len(detail_df):,} detail rows")

    n_detail = await _write_detail(
        conn, st, detail_df, force=force, metrics=metrics,
        target_dates_pe=target_dates_pe,
        target_dates_dy=target_dates_dy,
    )

    # ---- Percentile bands + band-break excursion streaks + PE ratio
    # vs benchmark (PE-only internal steps — see the index processor's
    # comment).
    if "pe" in metrics:
        await run_pe_pct_bands(
            conn, detail_df, sec_type=st, force=force, code_filter=code,
        )
        await run_pe_pct_streaks(conn, detail_df, sec_type=st, code_filter=code)
        await run_pe_ratio(conn, detail_df, sec_type=st, force=force, code_filter=code)

    return n_detail + n_tech + n_dl


async def _process_stock(
    conn, read_conn, pool, *, force: bool, metrics: frozenset[str],
    target_dates_pe: set | None,
    target_dates_dy: set | None,
    target_dates_tech: set | None,
    code: str | None = None,
    codes: set | None = None,
) -> int:
    """Process sec_type='stock' for the selected metric stages.

    ``read_conn`` (the caller's lag-gated read route) carries the SRC
    fetches; ``conn`` keeps the writes and the same-run RAW steps.

    ``code`` (single-code mode, --code): bypasses the active-universe
    pre-filter and recomputes ALL rows for that one code (upsert).
    ``codes`` (--archive mode): the comparison plan's code set — the
    fetch runs past the active-universe recency window.
    """
    st = "stock"
    if "tech" in metrics:
        logger.info(f"\n  [{st}] tech stage: etf-only for now; skipping.")
    if "deliveries" in metrics:
        logger.info(f"\n  [{st}] deliveries stage: processing (rolling 5y "
              f"delivery audit).")
    if code is not None:
        code_list = [code]
        logger.info(f"\n  [{st}] SINGLE-CODE mode: processing {code}")
    elif codes is not None:
        # --archive: the plan's codes (recency pre-filter bypassed).
        code_list = sorted(codes)
        logger.info(f"\n  [{st}]   {len(code_list):,} archive plan codes")
        if not code_list:
            logger.info(f"  [{st}]   empty archive plan; skipping.")
            return 0
    else:
        logger.info(f"\n  [{st}] Fetching active codes...")
        # SRC reads (stats identity + importance ranks) — read conn
        codes = await fetch_active_codes(read_conn, st)
        code_list = await order_codes_or_sorted_async(read_conn, codes)
        logger.info(f"  [{st}]   {len(code_list):,} active codes")
        if not code_list:
            logger.info(f"  [{st}]   no active codes; skipping.")
            return 0

    logger.info(f"  [{st}] Fetching close + pe...")
    # SRC read — rides the lag-gated read conn
    close_df = await fetch_stock_close(read_conn, code_list)
    logger.info(f"  [{st}]   {len(close_df):,} (code, date) rows")

    if code is not None and close_df.empty:
        logger.info(f"  [{st}]   no source data for {code} in {st}; skipping.")
        return 0

    # ---- Dividend-side fetches + compute (dividends / deliveries stages) --
    div_df = None
    if "dividends" in metrics or "deliveries" in metrics:
        logger.info(f"  [{st}] Fetching dividends (all stock_dividends)...")
        # SRC read — rides the lag-gated read conn
        div_df = await fetch_stock_dividends(read_conn, stock_codes=None)
        logger.info(f"  [{st}]   {len(div_df):,} dividend events total")
        # NOTE: Do NOT strip exchange suffixes for stocks.
        # stats.stock_basic_stats.code and stats.stock_dividends.code are BOTH
        # suffixed (e.g. "600000.SS") and already match each other directly.
        # Stripping would make analysis.pe / analysis.dividends code (stock) BARE,
        # breaking JOINs with stats.stock_basic_stats (chart SQL),
        # stats.stock_identity (codes SQL latest_name), and
        # stats.sec_classification (META_SQL) — all of which are suffixed.

    # ---- Rolling 5y delivery audit (deliveries stage only) ----------------
    if "deliveries" in metrics:
        n_dl = await run_dividend_deliveries(
            conn, st, close_df, div_df, force=force, code=code,
        )
    else:
        logger.info(f"  [{st}] deliveries stage not selected (--metrics); "
              f"skipping delivery audit")
        n_dl = 0

    # ---- Dividends stage: trailing-12m yield ------------------------------
    if "dividends" in metrics:
        logger.info(f"  [{st}] Fetching trading dates...")
        # SRC read — rides the lag-gated read conn
        trading_dates = await fetch_trading_dates(read_conn, st)
        logger.info(f"  [{st}]   {len(trading_dates):,} trading dates")

        # Compute dividend_yield
        dy_df = compute_simple_dividend_yield(close_df, div_df)
    else:
        logger.info(f"  [{st}] dividends stage not selected (--metrics); "
              f"skipping dividend-side compute")
        dy_df = pd.DataFrame()

    # ---- A deliveries-only run stops here (no detail frame needed) --------
    if "pe" not in metrics and "dividends" not in metrics:
        return n_dl

    # ---- Compute pe (pe stage only) ---------------------------------------
    # (stock PE from stock_basic_stats.pe)
    if "pe" in metrics:
        pe_df = close_df[["code", "date", "pe"]].copy()
        pe = clean_pe(close_df)
        logger.info(f"  [{st}]   {pe.notna().sum():,} non-null pe values")
    else:
        pe = None

    # Build + insert detail rows
    detail_df = build_detail_rows(close_df, pe, dy_df, st)
    logger.info(f"  [{st}]   {len(detail_df):,} detail rows")

    n_detail = await _write_detail(
        conn, st, detail_df, force=force, metrics=metrics,
        target_dates_pe=target_dates_pe,
        target_dates_dy=target_dates_dy,
    )

    # ---- Percentile bands + band-break excursion streaks + PE ratio
    # vs benchmark (PE-only internal steps — see the index processor's
    # comment).
    if "pe" in metrics:
        await run_pe_pct_bands(
            conn, detail_df, sec_type=st, force=force, code_filter=code,
        )
        await run_pe_pct_streaks(conn, detail_df, sec_type=st, code_filter=code)
        await run_pe_ratio(conn, detail_df, sec_type=st, force=force, code_filter=code)

    return n_detail + n_dl


async def _process_industry(
    conn, read_conn, pool, *, force: bool, metrics: frozenset[str],
    target_dates_pe: set | None,
    target_dates_dy: set | None,
    target_dates_tech: set | None,
    code: str | None = None,
    codes: set | None = None,
) -> int:
    """Process sec_type='industry' for the selected metric stages.

    ``read_conn`` (the caller's lag-gated read route) carries the SRC
    fetches; ``conn`` keeps the writes and the same-run RAW steps
    (the member-yield read sees THIS run's analysis.dividends).

    Sources (all pre-computed or member-derived — nothing re-aggregated
    from constituents here):
      - close: stats.industry_basic_stats.mean_close (pool 'all' — the
        rebased-to-100 composite close; code = industry_id).
      - pe:    stats.industry_basic_stats.mean_pe — the build's
        cross-sectional AVG of member-index raw PE (a ratio, so raw).
      - dividend_yield: cross-sectional MEAN of the member indices' own
        analysis.dividends rows (the mean_pe convention — see
        compute_industry_dividend_yield). Depends on the index processor
        having run first ('industry' is last in SEC_TYPES); a date whose
        index rows are still missing yields NO industry row this run and
        stays missing for the next run to fill (self-healing).

    ``code`` (single-code mode, --code): bypasses the active-universe
    pre-filter and recomputes ALL rows for that one industry (upsert).
    ``codes`` (--archive mode): the comparison plan's code set — the
    fetch runs past the active-universe recency window.
    """
    st = "industry"
    if "tech" in metrics:
        logger.info(f"\n  [{st}] tech stage: etf-only for now; skipping.")
    if "deliveries" in metrics:
        logger.info(f"\n  [{st}] deliveries stage: etf/stock only (a composite "
              f"industry has no per-share deliveries); skipping.")
    if code is not None:
        code_list = [code]
        logger.info(f"\n  [{st}] SINGLE-CODE mode: processing {code}")
    elif codes is not None:
        # --archive: the plan's codes (recency pre-filter bypassed).
        code_list = sorted(codes)
        logger.info(f"\n  [{st}]   {len(code_list):,} archive plan codes")
        if not code_list:
            logger.info(f"  [{st}]   empty archive plan; skipping.")
            return 0
    else:
        logger.info(f"\n  [{st}] Fetching active codes...")
        # SRC reads (stats identity + importance ranks) — read conn
        codes = await fetch_active_codes(read_conn, st)
        code_list = await order_codes_or_sorted_async(read_conn, codes)
        logger.info(f"  [{st}]   {len(code_list):,} active codes")
        if not code_list:
            logger.info(f"  [{st}]   no active codes; skipping.")
            return 0

    logger.info(f"  [{st}] Fetching composite close + mean_pe from "
          f"industry_basic_stats (pool 'all')...")
    # SRC read — rides the lag-gated read conn
    close_df = await fetch_industry_pe_and_close(read_conn, code_list)
    logger.info(f"  [{st}]   {len(close_df):,} (code, date) rows with close")

    if code is not None and close_df.empty:
        logger.info(f"  [{st}]   no source data for {code} in {st}; skipping.")
        return 0

    # ---- Dividend-side fetch + compute (dividends stage only) ----------
    if "dividends" in metrics:
        logger.info(f"  [{st}] Fetching member-index yields from "
              f"analysis.dividends (sec_type=index)...")
        # RAW read — sees THIS run's analysis.dividends (index processor
        # wrote them earlier): stays on the run conn
        member_yields = await fetch_industry_member_yields(conn)
        n_member_inds = (
            member_yields["code"].nunique()
            if not member_yields.empty else 0
        )
        logger.info(f"  [{st}]   {len(member_yields):,} (member index, date) "
              f"yield rows across {n_member_inds} industries")

        logger.info(f"  [{st}] Computing industry dividend_yield "
              f"(cross-sectional mean of member yields)...")
        dy_df = compute_industry_dividend_yield(member_yields)
        if not dy_df.empty:
            dy_df = dy_df[dy_df["code"].isin(code_list)]
        logger.info(f"  [{st}]   {dy_df['dividend_yield'].notna().sum():,} "
              f"non-null dividend_yield values")
    else:
        logger.info(f"  [{st}] dividends stage not selected (--metrics); "
              f"skipping dividend-side fetch + compute")
        dy_df = pd.DataFrame()

    # ---- Compute pe (pe stage only) ---------------------------------------
    if "pe" in metrics:
        logger.info(f"  [{st}] Cleaning pe (masking invalid <= 0 / NULL values)...")
        pe = clean_pe(close_df)
        logger.info(f"  [{st}]   {pe.notna().sum():,} non-null pe values")
    else:
        pe = None

    # ---- Build + insert detail rows --------------------------------------
    logger.info(f"  [{st}] Building detail rows...")
    detail_df = build_detail_rows(close_df, pe, dy_df, st)
    logger.info(f"  [{st}]   {len(detail_df):,} detail rows")

    n_detail = await _write_detail(
        conn, st, detail_df, force=force, metrics=metrics,
        target_dates_pe=target_dates_pe,
        target_dates_dy=target_dates_dy,
    )

    # ---- Percentile bands + band-break excursion streaks + PE ratio
    # vs benchmark (internal PE-only steps — see the index processor's
    # comment).
    if "pe" in metrics:
        await run_pe_pct_bands(
            conn, detail_df, sec_type=st, force=force, code_filter=code,
        )
        await run_pe_pct_streaks(conn, detail_df, sec_type=st, code_filter=code)
        await run_pe_ratio(conn, detail_df, sec_type=st, force=force, code_filter=code)

    return n_detail


_PROCESSORS = {
    "index": _process_index,
    "etf": _process_etf,
    "stock": _process_stock,
    "industry": _process_industry,
}


# ---------------------------------------------------------------------------
#  Shared write helpers (force = DELETE + COPY; incremental = filter + upsert)
# ---------------------------------------------------------------------------

async def _write_metric_table(
    conn, sec_type: str, value_col: str, table: str,
    detail_df: pd.DataFrame, *,
    force: bool, target_dates: set | None,
) -> int:
    """Write one metric's column of the combined detail frame to ``table``
    (rows projected to [sec_type, code, date, value_col]).

    The date + non-null-value filtering happens VECTORIZED on the frame
    BEFORE any sanitize — the former flow sanitized the FULL detail frame
    to dicts first and then python-loop-filtered the dicts, materializing
    ~3 generations of 6.6M row dicts (~5 GB host RSS + tens of seconds of
    client CPU) on daily incremental runs that write only ~1 day of rows.

    - force: DELETE sec_type rows + chunked COPY-insert (the sanitized
      dict list is bounded to one chunk via copy_frame_chunked_async).
    - incremental: filter the frame to target_dates rows, then upsert on
      (sec_type, code, date). Skipped entirely when target_dates is empty.

    The datetime64 ``detail_df`` stays untouched (slices only) so the
    monthly-stats / pct-bands compute can reuse it; ``date_cols`` keeps
    the datetime64 column out of object dtype until sanitize extracts
    python dates host-side.
    """
    if not force and target_dates is not None:
        if len(target_dates) == 0:
            logger.info(f"  [{sec_type}]   {table} up to date; skipping insert.")
            return 0
        # fetch.py incremental-filter convention: isin with a datetime64
        # ndarray (a python-date SET never matches a datetime64 column).
        td64 = to_dt64(sorted(target_dates))
        sub = detail_df[detail_df["date"].isin(td64)]
        logger.info(f"  [{sec_type}] Incremental filter: {len(sub):,} of "
              f"{len(detail_df):,} detail rows are in target_dates")
    else:
        sub = detail_df

    sub = sub.loc[
        sub[value_col].notna(), ["sec_type", "code", "date", value_col],
    ]
    if sub.empty:
        logger.info(f"  [{sec_type}]   no rows to write to {table}")
        return 0

    if force:
        logger.info(f"  [{sec_type}] Deleting existing {sec_type} rows from "
              f"{table}...")
        await chunked_purge_async(
            conn, table, where_sql="sec_type = $1", params=(SEC_TYPE_CODE[sec_type],)
        )
        n = await copy_frame_chunked_async(
            conn, table, sub,
            columns=["sec_type", "code", "date", value_col],
            numeric_cols=[value_col], round_to=6,
            date_cols=["date"],
            label=table.split(".")[-1],
        )
        logger.info(f"  [{sec_type}]   inserted {n:,} rows")
        return n

    # Incremental: the frame is already date-filtered — materialize the
    # (small) row dicts and upsert on the PK.
    rows = sanitize_for_db_insert(
        sub, numeric_cols=[value_col], round_to=6, date_cols=["date"],
    )
    logger.info(f"  [{sec_type}] Upserting {len(rows):,} rows into {table}...")
    n_copied, n_upserted = await copy_or_upsert_split_async(
        conn, table, rows,
        key_columns=["sec_type", "code", "date"],
    )
    n = n_copied + n_upserted
    via = "COPY" if n_copied > 0 and n_upserted == 0 else \
          f"COPY+upsert ({n_copied}+{n_upserted})" if n_copied > 0 else \
          "upsert"
    logger.info(f"  [{sec_type}]   inserted {n:,} rows via {via}")
    return n


async def _write_detail(
    conn, sec_type: str, detail_df: pd.DataFrame, *,
    force: bool, metrics: frozenset[str],
    target_dates_pe: set | None,
    target_dates_dy: set | None,
) -> int:
    """Split the combined detail FRAME per metric and write the TWO tables
    (2026-09 split of analysis.pe_and_dividends; 2026-10-03 run split —
    each side only when its stage is selected):

      analysis.pe         — rows with a defined pe;
      analysis.dividends  — rows with a defined dividend_yield.

    Each side carries its own missing-date set (a date can be missing for
    one metric and present for the other — e.g. a newly-listed payer
    with no PE source yet); both share the force / incremental contract
    of _write_metric_table. Returns the TOTAL rows written.
    """
    n = 0
    if "pe" in metrics:
        n += await _write_metric_table(
            conn, sec_type, "pe", PE_TABLE, detail_df,
            force=force, target_dates=target_dates_pe,
        )
    if "dividends" in metrics:
        n += await _write_metric_table(
            conn, sec_type, "dividend_yield", DIVIDENDS_TABLE, detail_df,
            force=force, target_dates=target_dates_dy,
        )
    return n


# ---------------------------------------------------------------------------
#  Missing-date detection (incremental mode)
# ---------------------------------------------------------------------------

async def _detect_missing_dates(
    conn, sec_types: list[str], force: bool,
    metrics_by_sec_type: dict[str, frozenset[str]],
) -> tuple[dict[str, set], dict[str, set], dict[str, set], dict[str, bool]]:
    """Detect missing dates per sec_type for the SELECTED metric tables
    (the per-sec_type EFFECTIVE metric map — weekly-gated pe stages read
    as unselected; unselected stages likewise resolve to EMPTY
    sets: their tables are not this run's target and never block the
    up-to-date skips).

    Returns (target_dates_pe, target_dates_dy, target_dates_tech,
    ratio_pending):
      - target_dates_pe[st]: dates carrying (code, date) keys the pe
        stage's fetch WOULD write (active code, close non-null, source
        pe strictly positive) that analysis.pe does NOT hold — the
        PER-KEY probe (fetch.fetch_pe_missing_dates), 2026-12-07 caution
        19708: date-grain detection ("dates in the identity table but
        not in analysis.pe") never revisits a date that already holds
        SOME rows, so rows written while the source basic-stats date was
        still partial stayed partial forever.
      - target_dates_dy[st]: dates present in the identity table but NOT
        in analysis.dividends for that sec_type.
      - target_dates_tech[st]: same vs analysis.dividend_est —
        ETF ONLY for now (the curve's only scope); other sec_types
        resolve to empty sets.
      - ratio_pending[st]: whether analysis.pe_ratio (the pe stage's
        ratio-vs-benchmark internal step) is missing keys inside the
        recent trading window — the pe_ratio step's own pending probe
        (pe/ratio.py pe_ratio_pending). Unlike the date dicts it is a
        boolean: the ratio step does its own precise per-key detection
        when it runs; the probe only decides whether the sec_type stays
        processed when every other stage is up to date (the ratio
        backfill / crash-recovery cases). Always False when the pe stage
        is not selected.

    The 'deliveries' stage is NOT date-gated (its annual windows are a
    tiny wholesale rebuild — see the process run()); it participates in
    this function only through the doc note that unselected stages
    resolve to empty sets.

    In force mode the date dicts map to None (meaning "all dates") and
    ratio_pending maps to False (the step recomputes everything anyway).
    """
    if force:
        return (
            {st: None for st in sec_types},
            {st: None for st in sec_types},
            {st: None for st in sec_types},
            {st: False for st in sec_types},
        )

    target_dates_pe: dict[str, set] = {}
    target_dates_dy: dict[str, set] = {}
    target_dates_tech: dict[str, set] = {}
    ratio_pending: dict[str, bool] = {}
    for st in sec_types:
        identity_table = SEC_TYPE_IDENTITY_TABLE[st]
        metrics = metrics_by_sec_type[st]

        # ---- PE table: per-key missing dates ----
        if "pe" in metrics:
            missing_pe = await fetch_pe_missing_dates(conn, st)
            n_missing_keys = sum(missing_pe.values())
            target_dates_pe[st] = set(missing_pe)
            logger.info(
                f"    -> pe[{st}]: {len(missing_pe)} dates carry missing "
                f"keys ({n_missing_keys:,} keys)")
        else:
            target_dates_pe[st] = set()

        # ---- Dividends table: missing dates ----
        if "dividends" in metrics:
            missing_dy = await find_missing_analysis_dates(
                conn, DIVIDENDS_TABLE, [identity_table], sec_type=SEC_TYPE_CODE[st],
            )

            # ---- Self-heal: exact-zero dividend_yield rows are invalid ----
            # The current formula yields strictly positive values (dps > 0
            # gate) — a stored 0.0 means the row was written by an OLDER
            # compute (which emitted 0 instead of skipping when the
            # trailing-12m dividend sum was empty) and incremental upserts
            # never refreshed it. Those fake 0% stretches make the first real
            # dividend look like an infinite spike. Flag their dates as
            # missing so the upsert overwrites them with the recomputed
            # values.
            zero_dates = await conn.fetch(
                f"SELECT DISTINCT date FROM {DIVIDENDS_TABLE} "
                f"WHERE sec_type = $1 AND dividend_yield = 0",
                SEC_TYPE_CODE[st],
            )
            n_zero = len(zero_dates)
            if n_zero:
                missing_dy = set(missing_dy) | {r["date"] for r in zero_dates}
                logger.info(f"    -> dividends[{st}]: {n_zero} dates carry invalid "
                      f"dividend_yield = 0 rows (stale legacy values); "
                      f"re-upserting them")

            target_dates_dy[st] = set(missing_dy)
            logger.info(f"    -> dividends[{st}]: {len(missing_dy)} missing dates")
        else:
            target_dates_dy[st] = set()

        # ---- Tech table: missing dates (ETF only for now) ----
        if "tech" in metrics:
            if st == "etf":
                missing_tech = await find_missing_analysis_dates(
                    conn, TECH_TABLE, [identity_table], sec_type=SEC_TYPE_CODE[st],
                )
                target_dates_tech[st] = set(missing_tech)
                logger.info(f"    -> tech[{st}]: {len(missing_tech)} missing dates")
            else:
                # Non-etf sec_types have no tech rows by design — an empty
                # set (NOT the missing set) so they never block the
                # up-to-date early exit.
                target_dates_tech[st] = set()
                logger.info(f"    -> tech[{st}]: etf-only stage; no target dates")
        else:
            target_dates_tech[st] = set()

        # ---- PE ratio table: recent-window pending probe ----
        if "pe" in metrics:
            ratio_pending[st] = await pe_ratio_pending(conn, st)
            logger.info(f"    -> pe_ratio[{st}]: "
                  f"{'PENDING' if ratio_pending[st] else 'up to date'}")
        else:
            ratio_pending[st] = False

    return target_dates_pe, target_dates_dy, target_dates_tech, ratio_pending


# ---------------------------------------------------------------------------
#  --archive (pe stage): the FULL-history source-vs-DB key compare
# ---------------------------------------------------------------------------
# The pe stage's archive source records per sec_type — the pe_missing_dates
# views' source pair (basic-stats close non-null AND source pe strictly
# positive — the compute's own invalid-value rule), expressed as aliased
# subquery FROM fragments (the archive engine's target views have no
# extra-predicate slot; the same fragment shape scopes the TARGET by
# sec_type, whose PK is (sec_type, code, date)).
_PE_ARCHIVE_SOURCES = {
    "index": (
        "(SELECT b.code AS code, b.date AS date "
        "FROM stats.index_basic_stats b "
        "JOIN stats.index_valuation v "
        "ON v.date = b.date AND v.code = b.code "
        "WHERE b.close IS NOT NULL AND v.pe > 0) src",
        "stats.index_basic_stats + stats.index_valuation",
    ),
    "etf": (
        "(SELECT b.code AS code, b.date AS date "
        "FROM stats.etf_basic_stats b "
        "WHERE b.close IS NOT NULL AND b.pe > 0) src",
        "stats.etf_basic_stats",
    ),
    "stock": (
        "(SELECT s.code AS code, s.date AS date "
        "FROM stats.stock_basic_stats s "
        "WHERE s.close IS NOT NULL AND s.pe > 0) src",
        "stats.stock_basic_stats",
    ),
    "industry": (
        "(SELECT b.industry_id AS code, b.date AS date "
        "FROM stats.industry_basic_stats b "
        "WHERE b.pool_size = 3 AND b.aggregation_src = 3 "
        "AND b.mean_close IS NOT NULL "
        "AND b.mean_pe > 0) src",
        "stats.industry_basic_stats (pool 'all', aggregation_src 'all')",
    ),
}


async def _detect_archive_pe_plans(
    conn, read_conn, sec_types: list[str],
    metrics_by_sec_type: dict[str, frozenset[str]],
    target_dates_pe: dict[str, set],
) -> dict[str, set]:
    """--archive (user-directed 2026-12-16): the FULL-history per-code
    key compare of the pe stage per sec_type — source = the stage's own
    pe records over EVERY code (the pe_missing_dates views' admission,
    not just the active-universe recency window) vs analysis.pe at key
    (code, date). The plan's dates merge into the pe stage's target
    dates (the upsert is PK-idempotent); the plan's codes are returned
    for the processors' fetches (recency pre-filter bypassed). Db-only
    rows are reported by the plan, never deleted."""
    from _common.archive_compare import (
        ArchiveComparison,
        DbSourceAdapter,
    )

    archive_codes: dict[str, set] = {}
    for st in sec_types:
        if "pe" not in metrics_by_sec_type.get(st, frozenset()):
            continue
        source_sql, source_label = _PE_ARCHIVE_SOURCES[st]
        comparison = ArchiveComparison(
            source=DbSourceAdapter(
                source_sql, ("code", "date"), read_conn=read_conn,
                label=source_label,
            ),
            # analysis.pe's PK is (sec_type, code, date) and codes
            # collide across sec_types (000001 is both an index and a
            # stock) — the sec_type scope rides as an aliased subquery
            # FROM fragment (plan correctness: an unscoped target would
            # mask this sec_type's holes behind another sec_type's rows).
            target_table=(
                f"(SELECT code, date FROM {PE_TABLE} "
                f"WHERE sec_type = {SEC_TYPE_CODE[st]}) tgt"),
            conn=conn, logger=logger,
        )
        plan = await comparison.run()
        by_code = comparison.missing_dates_by_scope()
        if plan.is_noop or not by_code:
            logger.info(f"    -> archive pe[{st}]: plan is a no-op")
            continue
        plan_dates: set = set()
        for dates in by_code.values():
            plan_dates.update(dates)
        archive_codes[st] = set(by_code)
        merged = target_dates_pe.get(st) or set()
        merged |= plan_dates
        target_dates_pe[st] = merged
        logger.info(
            f"    -> archive pe[{st}]: plan {len(by_code):,} code(s) / "
            f"{len(plan_dates):,} date(s) merged into the pe targets")
    return archive_codes


class PeDividendsProcess(DataAnalysis):
    """Base runner for the TWO pe_and_dividends processes.

    Subclass contract: set ``title`` and ``stages`` (the frozenset of
    STAGE_NAMES this process owns) and call ``execute()``.

      - ``analysis.pe_and_dividends.pe``        — stages={'pe'} — the
        WEEKLY PE process (analysis_weekly tier);
      - ``analysis.pe_and_dividends.dividends`` — stages={'dividends',
        'tech', 'deliveries'} — the MONTHLY dividends process
        (analysis_monthly tier).

    The connection AND the fixed-size (4) parallel-write pool are owned
    by the DataAnalysis amain() template (self.conn / self.pool).
    """

    sec_types = tuple(SEC_TYPES)
    pool_size = 4
    component = "pe_and_dividends"
    # The stages THIS process owns (subclass attribute) and the selected
    # metric stages of the run (resolved in apply_args from --metrics
    # where the process carries more than one stage; default: all of the
    # process's stages).
    stages: frozenset[str] = frozenset()
    metrics: frozenset[str] = frozenset()

    def add_arguments(self, parser) -> None:
        self.add_force_arg(parser)
        self.add_archive_arg(parser)
        self.add_sec_type_arg(parser)
        self.add_code_arg(parser)
        if len(self.stages) > 1:
            parser.add_argument(
                "--metrics", type=str, default=None, metavar="STAGES",
                help="Comma-separated metric stages to run (choices: "
                     f"{', '.join(sorted(self.stages))}; default: all — "
                     "one process computes every stage's tables). The "
                     "stages are independent end to end: 'dividends' "
                     "computes the yields without the pe clean; 'tech' "
                     "writes the dividend price estimation curve "
                     "analysis.dividend_est (ETF stage only for now); "
                     "'deliveries' writes the rolling 5y dividend "
                     "delivery audit analysis.dividend_deliveries "
                     "(etf + stock; wholesale rebuild).",
            )

    def apply_args(self) -> None:
        if not self.stages:
            logger.error("ERROR: process subclass names no stages.")
            sys.exit(2)
        if self.args.code and self.args.force:
            logger.error("ERROR: --code and --force are mutually exclusive.")
            sys.exit(2)
        if self.args.code and self.args.archive:
            # --archive vs --code is not centrally validated (only
            # --force / --date are): --code mode already recomputes the
            # security's WHOLE history, so the archive plan would decide
            # nothing extra.
            logger.error("ERROR: --code and --archive are mutually "
                         "exclusive (--code already rebuilds the "
                         "security's whole history).")
            sys.exit(2)
        metrics_arg = getattr(self.args, "metrics", None)
        if metrics_arg:
            requested = {
                s.strip() for s in metrics_arg.split(",") if s.strip()
            }
            unknown = requested - set(self.stages)
            if unknown:
                self.parser.error(
                    f"--metrics: unknown stage(s) {sorted(unknown)} "
                    f"(this process runs: {', '.join(sorted(self.stages))})"
                )
            self.metrics = frozenset(requested)
        else:
            self.metrics = frozenset(self.stages)

    def header_fields(self) -> dict:
        return {
            "pe_table": PE_TABLE,
            "pe_ratio_table": PE_RATIO_TABLE,
            "div_table": DIVIDENDS_TABLE,
            "tech_table": TECH_TABLE,
            "deliveries_table": DELIVERIES_TABLE,
            "sec_types": ", ".join(self.resolve_sec_types()),
            "metrics": " + ".join(
                m for m in STAGE_NAMES if m in self.metrics
            ),
            "mode": (
                f"SINGLE-CODE {self.args.code} (full recompute for this security)"
                if self.args.code else
                "FORCE (full recompute per sec_type)" if self.args.force
                else "ARCHIVE (full-history source-vs-DB key compare)"
                if self.args.archive
                else "incremental (missing dates only)"
            ),
        }

    async def run(self) -> None:
        conn = self.conn
        pool = self.pool
        args = self.args
        force = args.force
        metrics = self.metrics
        sec_types = self.resolve_sec_types()

        # ---- Single-code mode (--code): rebuild ONE security -------------
        # Bypasses the per-sec_type missing-date detection entirely — the
        # UI fires this when a security has NO rows while the rest of the
        # sec_type is up to date (date-level detection would see nothing
        # missing and skip it).
        if args.code:
            total = 0
            for st in sec_types:
                processor = _PROCESSORS[st]
                # read_conn rides ALONGSIDE conn for the processors' SRC
                # fetches (conn keeps the writes + same-run RAW reads)
                total += await processor(
                    conn, self.read_conn, pool,
                    force=False,
                    metrics=metrics,
                    target_dates_pe=None,
                    target_dates_dy=None,
                    target_dates_tech=None,
                    code=args.code,
                )

            logger.info(f"\n  -> Upserting analysis.analysis_identity registry...")
            if "pe" in metrics:
                await self.upsert_identity(
                    ANALYSIS_NAME_PE, "pe", DESCRIPTION_PE,
                )
            if "dividends" in metrics:
                await self.upsert_identity(
                    ANALYSIS_NAME_DIVIDENDS, "dividends", DESCRIPTION_DIVIDENDS,
                )
            if "tech" in metrics:
                await self.upsert_identity(
                    ANALYSIS_NAME_TECH, "dividend_est", DESCRIPTION_TECH,
                )
            if "deliveries" in metrics:
                await self.upsert_identity(
                    ANALYSIS_NAME_DELIVERIES, "dividend_deliveries",
                    DESCRIPTION_DELIVERIES,
                )

            # Refresh the per-code summary the /codes endpoint reads
            # (scoped to the one rebuilt code; it reads BOTH detail tables
            # from the DB, so a one-stage run still refreshes the whole
            # summary row correctly).
            await refresh_pe_codes_summary(conn, sec_types, code=args.code)

            logger.info(f"\n  TOTAL: {total:,} detail rows inserted")
            return

        # ---- Weekly-gate the pe stage (index + industry) ----------------
        # Their ONLY pe source is the weekly CSIndex peg merge (see
        # fetch.pe_stage_due): between merges the missing-date detection
        # finds dates whose source pe is still NULL and the stage would
        # fetch + compute the full history to write nothing. The PE
        # process IS weekly now, but the gate still protects a weekly run
        # fired before/after a failed merge — data-driven instead of
        # day-count-driven (the downloads_weekly self-gate pattern).
        # The gate drops the stage per sec_type until NEW source pe exists
        # beyond analysis.pe's own frontier; --force / --code / --archive
        # bypass (explicit runs). EXCEPTION: the stage stays due when its
        # pe_ratio step has missing keys to fill (the ratio rides the
        # stage's detail frame, and its source — analysis.pe rows already
        # written — needs no new source data), so a ratio backfill /
        # crash-recovery never waits out the benchmark's weekly cadence.
        effective_metrics: dict[str, frozenset[str]] = {
            st: metrics for st in sec_types}
        if not force and not args.archive and "pe" in metrics:
            for st in sec_types:
                if await pe_stage_due(conn, st):
                    continue
                if await pe_ratio_pending(conn, st):
                    logger.info(
                        f"\n  [{st}] pe stage gate closed (no new source pe) "
                        f"but pe_ratio is pending — keeping the stage due "
                        f"for the ratio backfill")
                    continue
                logger.info(
                    f"\n  [{st}] pe stage: no source pe beyond analysis.pe's "
                    f"frontier (weekly CSIndex cadence) — skipping the pe "
                    f"stage this run")
                effective_metrics[st] = metrics - {"pe"}

        # ---- Detect missing dates (incremental mode) --------------------
        if not force:
            logger.info("\n  Detecting missing dates per sec_type (incremental mode)...")
        # The EFFECTIVE per-sec_type metric map drives the detection:
        # weekly-gated pe stages read as unselected (their dates never
        # block the up-to-date skips — the unselected-stage contract of
        # _detect_missing_dates) and the heavy per-key pe probe is not
        # paid for a stage this run would skip anyway.
        target_dates_pe, target_dates_dy, target_dates_tech, ratio_pending = (
            await _detect_missing_dates(
                conn, list(sec_types), force, effective_metrics)
        )

        # ---- --archive: the FULL-history pe-stage key compare -----------
        # The pe stage's own per-key probe is bounded to the ACTIVE codes
        # (the recency-window universe); the archive plan compares the
        # source records of EVERY code against analysis.pe, so interior
        # holes and inactive (delisted / suspended) codes' gaps join the
        # plan. The plan's dates merge into the pe target dates (the
        # upsert is PK-idempotent); its codes drive the fetches below
        # past the recency pre-filter. The dividends process's stages
        # take one-line no-op reasons (no single upstream table matches
        # their target key grain / a wholesale rebuild compares to
        # nothing).
        archive_codes: dict[str, set] = {}
        if args.archive:
            archive_codes = await _detect_archive_pe_plans(
                conn, self.read_conn, list(sec_types), effective_metrics,
                target_dates_pe)
            if "dividends" in metrics:
                logger.info("[archive] dividends stage: no plan — the "
                            "dividend_yield admission is the pipeline's "
                            "own trailing-12m DPS window over multiple "
                            "sources (no single source table matches the "
                            "target's key grain)")
            if "tech" in metrics:
                logger.info("[archive] tech stage: no plan — the "
                            "estimation curve is event-anchored with a "
                            "mutable stored tail (no stable source key "
                            "grain)")
            if "deliveries" in metrics:
                logger.info("[archive] deliveries stage: no plan — a "
                            "tiny wholesale rebuild with no missing-date "
                            "gating (nothing to compare)")

        # Early exit if everything is up to date (incremental mode only).
        # The 'deliveries' stage is NOT date-gated (tiny wholesale
        # rebuild) — it must keep the run alive when selected.
        if not force:
            total_missing = (
                sum(len(s) for s in target_dates_pe.values())
                + sum(len(s) for s in target_dates_dy.values())
                + sum(len(s) for s in target_dates_tech.values())
                + sum(1 for p in ratio_pending.values() if p)
            )
            if total_missing == 0 and "deliveries" not in metrics:
                logger.info("    -> DB is up to date; nothing to do.")
                return

        total = 0
        processed_sec_types: list[str] = []
        for st in sec_types:
            td_pe = target_dates_pe.get(st)
            td_dy = target_dates_dy.get(st)
            td_tech = target_dates_tech.get(st)
            m_st = effective_metrics[st]
            # Skip sec_type entirely if every SELECTED stage's target set
            # is empty (unselected stages resolve to empty sets above —
            # including the weekly-gated pe stage). 'deliveries' (when
            # selected) always counts as pending — its wholesale rebuild
            # has no missing-date set to consult.
            pending = 0
            if "pe" in m_st and td_pe is not None:
                pending += len(td_pe)
            if "dividends" in m_st and td_dy is not None:
                pending += len(td_dy)
            if "tech" in m_st and td_tech is not None:
                pending += len(td_tech)
            if "pe" in m_st and ratio_pending.get(st):
                pending += 1
            if "deliveries" in m_st:
                pending += 1
            if not force and pending == 0:
                logger.info(f"\n  [{st}] up to date; skipping.")
                continue
            processor = _PROCESSORS[st]
            # read_conn rides ALONGSIDE conn for the processors' SRC
            # fetches (conn keeps the writes + same-run RAW reads)
            n = await processor(
                conn, self.read_conn, pool,
                force=force,
                metrics=m_st,
                target_dates_pe=td_pe,
                target_dates_dy=td_dy,
                target_dates_tech=td_tech,
                codes=archive_codes.get(st),
            )
            total += n
            processed_sec_types.append(st)

        # Upsert analysis_identity (stages that actually ran for at least
        # one sec_type — the weekly-gated pe stage only registers on the
        # runs that processed it)
        logger.info(f"\n  -> Upserting analysis.analysis_identity registry...")
        if any("pe" in effective_metrics[st] for st in sec_types):
            await self.upsert_identity(
                ANALYSIS_NAME_PE, "pe", DESCRIPTION_PE,
            )
        if "dividends" in metrics:
            await self.upsert_identity(
                ANALYSIS_NAME_DIVIDENDS, "dividends", DESCRIPTION_DIVIDENDS,
            )
        if "tech" in metrics:
            await self.upsert_identity(
                ANALYSIS_NAME_TECH, "dividend_est", DESCRIPTION_TECH,
            )
        if "deliveries" in metrics:
            await self.upsert_identity(
                ANALYSIS_NAME_DELIVERIES, "dividend_deliveries",
                DESCRIPTION_DELIVERIES,
            )

        # Refresh the per-code summary the /codes endpoint reads — only for
        # the sec_types this run actually wrote (a skipped sec_type's rows
        # are unchanged, so its summary rows stay valid). The summary reads
        # BOTH detail tables from the DB, so a one-stage run still
        # recomputes the other metric's latest snapshot from its existing
        # rows.
        if processed_sec_types:
            await refresh_pe_codes_summary(conn, processed_sec_types)

        logger.info(f"\n  TOTAL: {total:,} detail rows inserted")
