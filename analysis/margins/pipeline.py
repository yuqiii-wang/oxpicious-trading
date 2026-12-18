"""
pipeline.py — Pipeline helper functions for analysis.margins.

Moved from __main__.py to keep the entry point focused on orchestration.
"""
from __future__ import annotations

import datetime
from typing import Optional

import numpy as np
import pandas as pd

from _common.build_commons import (
    truncate_table_async,
    find_missing_analysis_dates,
)
from _common.db_commons import (
    copy_or_upsert_split_async,
    copy_frame_chunked_async,
    chunked_purge_async,
)
from analysis._common import sanitize_for_db_insert
from _common.sql_views import frag, render_sql_view
from analysis.margins.config import (
    TABLE_TECH_STATS,
    TABLE_INDUSTRY_STATS,
    TABLE_INDEX_SERIES,
    SRC_TABLE_ETF,
    SRC_TABLE_STOCK,
    UNIVERSE_RECENT_DAYS,
    SEC_TYPE_SOURCE_TABLES,
    TECH_STATS_NUMERIC_COLS,
    TECH_STATS_INSERT_COLUMNS,
    INDUSTRY_STATS_INSERT_COLUMNS,
    INDUSTRY_STATS_NUMERIC_COLS,
    INDEX_SERIES_INSERT_COLUMNS,
    INDEX_SERIES_NUMERIC_COLS,
    TRAILING_REWRITE_DATES,
    INTERP_FETCH_EXPAND_DAYS,
)
from analysis.margins.fetch import (
    fetch_active_rongzi_codes,
    fetch_margin_history,
    fetch_industry_mapping,
    fetch_index_margin_series,
    fetch_index_series_raw,
)
from analysis.margins.compute import (
    compute_tech_stats,
    compute_index_margin_series,
)
from analysis.margins.interpolate import (
    MarginHistoryInterpolator,
    MAX_INTERP_SPAN,
    MAX_TRAILING_FILL_ROWS,
)

import logging
from _common.labels import SEC_TYPE_CODE
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
#  Helpers
# ---------------------------------------------------------------------------

async def fetch_latest_source_date(conn, sec_types: list[str]) -> datetime.date:
    """Return MAX(date) across the source tables for the given sec_types.

    Used as the ``ref_date`` for the universe filter so the filter tracks
    the latest available data instead of the wall-clock today (which may
    be ahead of the source by 1-2 days on weekends / holidays).
    """
    tables: list[str] = []
    if "etf" in sec_types:
        tables.append(SRC_TABLE_ETF)
    if "stock" in sec_types:
        tables.append(SRC_TABLE_STOCK)
    if not tables:
        return datetime.date.today()

    union = " UNION ALL ".join(
        f"SELECT MAX(date) AS d FROM {t}" for t in tables
    )
    # latest_source_date view (source_union = the composed UNION ALL
    # fragment).
    view = render_sql_view(
        "analysis/margins/pipeline/latest_source_date",
        source_union=frag(union),
    )
    row = await conn.fetchrow(view.sql, *view.params)
    latest = row["latest"] if row else None
    return latest if latest is not None else datetime.date.today()


async def delete_tech_stats_for_sec_type(conn, sec_type: str) -> None:
    """Delete rows for a single sec_type from margin_tech_stats.

    Used when only one sec_type is selected (preserves the other sec_type's
    rows). When both sec_types are selected, the whole table is truncated
    instead (faster).
    """
    await chunked_purge_async(
        conn, TABLE_TECH_STATS,
        where_sql="sec_type = $1", params=(SEC_TYPE_CODE[sec_type],),
    )


async def fetch_recent_source_dates(
    conn,
    tables: list[str],
    k: int = TRAILING_REWRITE_DATES,
) -> set:
    """Return the ``k`` most recent DISTINCT dates across ``tables``.

    The trailing-rewrite window (see detect_missing_dates): the margin
    CSVs land T+1 and repair late, so the newest source dates are built
    from incomplete data and the source rows are filled in later. The
    incremental detector compares only "date present vs absent" — a
    build-time hole whose rows exist is never revisited. Unioning these
    recent dates into every incremental target set makes each nightly
    run re-derive + upsert them from the now-repaired source (and
    re-interpolate the series with the healed neighborhoods).
    """
    if not tables:
        return set()
    union = " UNION ALL ".join(
        f"SELECT DISTINCT date FROM {t}" for t in tables
    )
    view = render_sql_view(
        "analysis/margins/pipeline/recent_source_dates",
        source_union=frag(union), k=k,
    )
    rows = await conn.fetch(view.sql, *view.params)
    return {r["date"] for r in rows}


# ---------------------------------------------------------------------------
#  Missing-date detection
# ---------------------------------------------------------------------------

async def detect_missing_dates(
    conn,
    sec_types: list[str],
    run_index: bool,
    is_index_only: bool,
    force: bool,
    run_industry: bool = False,
    archive: bool = False,
) -> tuple[dict, set, set, set, set]:
    """Detect missing dates per table for incremental mode.

    Returns (target_dates_tech, target_dates_index_series,
    target_dates_index_tech, target_dates_industry,
    target_dates_industry_tech). Each value is None in force mode
    (meaning "all dates"), or a set of missing dates in incremental
    mode. target_dates_industry_tech is an empty set unless
    ``run_industry`` (industry needs BOTH stock+etf histories — a
    partial sec_type run must not populate it).

    ``archive`` (--archive, user-directed 2026-12-16): the same
    FULL-HISTORY source-vs-target date diffs — the plan's own
    source→target mappings — but WITHOUT the trailing-rewrite window:
    the newest-N re-derivation is the incremental staleness hedge for
    the T+1 CSV repair lag, not a missing key, so an archive run
    computes exactly the missing dates.
    """
    if force:
        return (
            {st: None for st in sec_types},
            None if run_index else set(),
            None if run_index else set(),
            None,
            None if run_industry else set(),
        )

    # ---- tech_stats per sec_type ----
    target_dates_tech: dict[str, set] = {}
    for st in sec_types:
        src_tables = SEC_TYPE_SOURCE_TABLES[st]
        missing = await find_missing_analysis_dates(
            conn, TABLE_TECH_STATS, src_tables, sec_type=SEC_TYPE_CODE[st],
        )
        target_dates_tech[st] = missing
        logger.info(f"    -> tech_stats[{st}]: {len(missing)} missing dates")

    # ---- margin_index_series (built from the RAW source tables) ----
    target_dates_index_series: set = set()
    target_dates_index_tech: set = set()
    if run_index:
        target_dates_index_series = await find_missing_analysis_dates(
            conn, TABLE_INDEX_SERIES,
            [SRC_TABLE_ETF, SRC_TABLE_STOCK],
        )
        logger.info(f"    -> index_series: {len(target_dates_index_series)} "
              f"missing dates")

        # tech_stats[index] is keyed off the margin_index_series TABLE.
        # Dates missing from the TABLE itself (to be built this run)
        # will also be missing from tech_stats after the build, so the
        # union covers both.
        target_dates_index_tech = await find_missing_analysis_dates(
            conn, TABLE_TECH_STATS,
            SEC_TYPE_SOURCE_TABLES["index"],
            sec_type=SEC_TYPE_CODE["index"],
        ) | target_dates_index_series
        logger.info(f"    -> tech_stats[index]: {len(target_dates_index_tech)} "
              f"missing dates")

    # ---- industry_stats ----
    target_dates_industry: set = set()
    if not is_index_only:
        industry_source = [
            SEC_TYPE_SOURCE_TABLES[st][0]
            for st in sec_types
        ] or [SRC_TABLE_ETF, SRC_TABLE_STOCK]
        target_dates_industry = await find_missing_analysis_dates(
            conn, TABLE_INDUSTRY_STATS, industry_source,
        )
        logger.info(f"    -> industry_stats: {len(target_dates_industry)} "
              f"missing dates")

    # ---- tech_stats[industry] (keyed off margin_industry_stats) -------
    # Same pattern as index: dates missing from the industry_stats TABLE
    # (to be built this run) will also be missing from tech_stats after
    # the build, so the union covers both. Gated on run_industry — the
    # industry SUM curve is only meaningful with BOTH stock + etf
    # histories in memory.
    target_dates_industry_tech: set = set()
    if run_industry and not is_index_only:
        target_dates_industry_tech = await find_missing_analysis_dates(
            conn, TABLE_TECH_STATS,
            SEC_TYPE_SOURCE_TABLES["industry"],
            sec_type=SEC_TYPE_CODE["industry"],
        ) | target_dates_industry
        logger.info(f"    -> tech_stats[industry]: "
              f"{len(target_dates_industry_tech)} missing dates")

    # ---- Trailing-rewrite window (incremental runs only) ----------------
    # The margin CSVs land T+1 and repair late: the newest dates were
    # built from incomplete data and their rows EXIST (often all-NULL),
    # so the missing-date probe above never revisits them. Always
    # re-derive the TRAILING_REWRITE_DATES most recent source dates —
    # late-landing source rows replace the interpolated/ffilled
    # estimates within a night or two, and the newest dates re-interpolate
    # with their healed neighborhoods. --archive skips it (user-directed
    # 2026-12-16): exactly the missing keys, no staleness hedge.
    rewrite: set = set()
    if not archive:
        for st in sec_types:
            rewrite |= await fetch_recent_source_dates(
                conn, SEC_TYPE_SOURCE_TABLES[st],
            )
        if run_index:
            rewrite |= await fetch_recent_source_dates(
                conn, [SRC_TABLE_ETF, SRC_TABLE_STOCK],
            )
        if rewrite:
            logger.info(f"    -> trailing rewrite window: "
                  f"{len(rewrite)} recent source dates")
        for st in target_dates_tech:
            target_dates_tech[st] = target_dates_tech[st] | rewrite
        target_dates_index_series = target_dates_index_series | rewrite
        target_dates_index_tech = target_dates_index_tech | rewrite
        target_dates_industry = target_dates_industry | rewrite
        target_dates_industry_tech = target_dates_industry_tech | rewrite

    return (
        target_dates_tech, target_dates_index_series,
        target_dates_index_tech, target_dates_industry,
        target_dates_industry_tech,
    )


# ---------------------------------------------------------------------------
#  Per-sec-type tech stats pipeline
# ---------------------------------------------------------------------------

async def run_sec_type(
    conn,
    read_conn,
    sec_type: str,
    ref_date: datetime.date,
    *,
    force: bool = True,
    target_dates: Optional[set] = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Run the per-sec_type pipeline (universe filter -> history ->
    industry map -> tech_stats -> insert).

    ``conn`` carries the writes; ``read_conn`` — the caller's lag-gated
    read route — carries the SRC fetches (universe, history, industry
    map).

    Returns (raw_history, industry_map, tech_stats) for use by the
    industry_stats aggregation step + the margin_changes detection step.
    The FULL tech_stats (all dates) is returned regardless of mode —
    trend episode detection needs the full curve. Only the DB WRITE
    is affected by ``force`` / ``target_dates``.

    Args:
        conn: asyncpg connection (writes).
        read_conn: lag-gated read connection (SRC fetches).
        sec_type: 'etf' or 'stock'.
        ref_date: reference date for the universe filter.
        force: when True, DELETE all sec_type rows then COPY-insert
            (full recompute). When False, upsert only rows whose date
            is in ``target_dates`` (incremental).
        target_dates: set of missing dates to write (incremental mode).
            Ignored when ``force`` is True. None means write all rows.
    """
    logger.info(f"\n  --- sec_type = {sec_type} ---")

    # ---- Universe filter ---------------------------------------------
    logger.info(f"    [a] Universe filter: codes with rz_balance > 0 in the "
          f"last {UNIVERSE_RECENT_DAYS} calendar days on or before "
          f"{ref_date}...")
    # SRC read — replica via the lag gate
    active_codes = await fetch_active_rongzi_codes(
        read_conn, sec_type, ref_date=ref_date
    )
    logger.info(f"        -> {len(active_codes):,} active {sec_type} codes")

    # ---- Margin history ----------------------------------------------
    # Always fetch FULL history (MA60 needs 60 prior days). The
    # incremental filter is applied AFTER computation, not here.
    logger.info(f"    [b] Fetching full rz_balance + rz_buy history for "
          f"{len(active_codes):,} codes...")
    # SRC read — replica via the lag gate
    history = await fetch_margin_history(read_conn, sec_type, active_codes)
    logger.info(f"        -> {len(history):,} rows")

    # ---- Interpolate the member series (analysis-layer smoothing) ----
    # The SRC rows keep their holes; this frame — the input to the
    # per-code tech stats AND the industry SUM aggregation AND the
    # margin_changes lookups — carries the interpolated series (linear
    # bridges across short invalid runs, trailing hold over the
    # not-yet-published newest dates). See interpolate.py.
    logger.info(f"    [b2] Interpolating member series (bridges <= "
          f"{MAX_INTERP_SPAN}-row gaps, trailing hold <= "
          f"{MAX_TRAILING_FILL_ROWS} rows)...")
    history = MarginHistoryInterpolator().run(history)

    # ---- Industry mapping --------------------------------------------
    logger.info(f"    [c] Fetching industry mapping for {sec_type}...")
    # SRC read — replica via the lag gate
    industry_map = await fetch_industry_mapping(read_conn, sec_type)
    n_mapped = history["code"].isin(industry_map["code"]).nunique() \
        if not history.empty else 0
    logger.info(f"        -> {len(industry_map):,} mapped codes "
          f"({n_mapped} of {history['code'].nunique() if not history.empty else 0} "
          f"history codes have an industry)")

    # ---- Tech stats --------------------------------------------------
    # Always compute on FULL history (MA windows + hypes need it).
    logger.info(f"    [d] Computing ma5/ma20/ma60 + slope per code...")
    tech_stats = compute_tech_stats(history, sec_type)
    logger.info(f"        -> {len(tech_stats):,} tech-stats rows")

    # ---- Insert ------------------------------------------------------
    # Force: DELETE sec_type rows + COPY-insert (no conflicts).
    # Incremental: upsert only target_dates rows (ON CONFLICT DO UPDATE).
    if force:
        logger.info(f"    [e] Deleting old {sec_type} rows from "
              f"{TABLE_TECH_STATS}...")
        await delete_tech_stats_for_sec_type(conn, sec_type)
        rows_to_write = tech_stats
    else:
        if target_dates is not None:
            n_before = len(tech_stats)
            rows_to_write = tech_stats[
                tech_stats["date"].isin(target_dates)
            ].reset_index(drop=True)
            logger.info(f"    [e] Incremental filter: {len(rows_to_write):,} of "
                  f"{n_before:,} rows are in target_dates")
        else:
            rows_to_write = tech_stats

    if rows_to_write.empty:
        logger.info("        -> no rows to insert" if force else
              "        -> no new rows to upsert")
    elif force:
        # Chunked sanitize+COPY — bounds the dict list to one chunk (the
        # whole-frame sanitize of a 7M-row force rebuild peaked at ~6 GB).
        n = await copy_frame_chunked_async(
            conn, TABLE_TECH_STATS, rows_to_write,
            columns=TECH_STATS_INSERT_COLUMNS,
            numeric_cols=TECH_STATS_NUMERIC_COLS, round_to=6,
            label=f"tech_stats[{sec_type}]",
        )
        logger.info(f"        -> COPY-inserted {n:,} rows")
    else:
        rows = sanitize_for_db_insert(
            rows_to_write[TECH_STATS_INSERT_COLUMNS],
            numeric_cols=TECH_STATS_NUMERIC_COLS, round_to=6,
        )
        n_copied, n_upserted = await copy_or_upsert_split_async(
            conn, TABLE_TECH_STATS, rows,
            key_columns=["sec_type", "code", "date"],
        )
        n = n_copied + n_upserted
        via = "COPY" if n_copied > 0 and n_upserted == 0 else \
              f"COPY+upsert ({n_copied}+{n_upserted})" if n_copied > 0 else \
              "upsert"
        logger.info(f"        -> inserted {n:,} rows via {via}")

    return history, industry_map, tech_stats


# ---------------------------------------------------------------------------
#  margin_index_series TABLE build (Python vectorization)
# ---------------------------------------------------------------------------

async def build_margin_index_series(
    conn,
    read_conn,
    *,
    force: bool = True,
    target_dates: Optional[set] = None,
) -> None:
    """Build analysis.margin_index_series — the Python-vectorized
    replacement for the former VIEW aggregation.

    Fetches RAW margin rows + classification (no in-SQL computation) on
    ``read_conn`` — the caller's lag-gated read route; ``conn`` carries
    the write — computes the per-(index_code, date) weighted-average
    series with pandas (compute_index_margin_series), and inserts.

    Args:
        conn: asyncpg connection (writes).
        read_conn: lag-gated read connection (SRC fetch).
        force: when True, truncate + COPY-insert (full recompute). When
            False, upsert only target_dates rows (incremental).
        target_dates: set of missing dates to build (incremental mode).
            Ignored when ``force`` is True.
    """
    if not force and target_dates is not None and len(target_dates) == 0:
        logger.info("\n  [index-series] up to date; skipping.")
        return

    logger.info("\n  --- margin_index_series TABLE (vectorized build) ---")

    # ---- Fetch RAW inputs ---------------------------------------------
    # Incremental mode fetches a WIDENED window (target dates expanded
    # by INTERP_FETCH_EXPAND_DAYS calendar days on both sides): the
    # member-level interpolation is positional — a date's interpolated
    # values need the neighboring dates' real rows as anchors. The
    # computed output is filtered back to target_dates below, so only
    # the target rows are written.
    logger.info("    [a] Fetching raw stock/etf margin rows + classification...")
    dates: Optional[set] = None
    if not force and target_dates is not None:
        expand = datetime.timedelta(days=INTERP_FETCH_EXPAND_DAYS)
        dates = {d + expand for d in target_dates} | \
                {d - expand for d in target_dates} | set(target_dates)
        logger.info(f"        -> fetch window widened to {len(dates)} dates "
              f"(±{INTERP_FETCH_EXPAND_DAYS}d around targets)")
    # SRC read — replica via the lag gate
    stock_margin, etf_margin, classification = await fetch_index_series_raw(
        read_conn, dates,
    )
    logger.info(f"        -> {len(stock_margin):,} stock rows, "
          f"{len(etf_margin):,} etf rows, "
          f"{len(classification):,} classification rows")

    # ---- Interpolate the member series (analysis-layer smoothing; same
    # pass as run_sec_type — the weighted averages must aggregate the
    # as-if-reported series, not the hole-y one) ------------------------
    logger.info(f"    [a2] Interpolating member series (bridges <= "
          f"{MAX_INTERP_SPAN}-row gaps, trailing hold <= "
          f"{MAX_TRAILING_FILL_ROWS} rows)...")
    stock_margin = MarginHistoryInterpolator().run(stock_margin)
    etf_margin = MarginHistoryInterpolator().run(etf_margin)

    # ---- Compute weighted-average series (pandas) ----------------------
    logger.info("    [b] Computing weighted-average index series (pandas)...")
    index_series = compute_index_margin_series(
        stock_margin, etf_margin, classification,
    )
    if not force and target_dates is not None and not index_series.empty:
        n_before = len(index_series)
        index_series = index_series[
            index_series["date"].isin(list(target_dates))
        ].reset_index(drop=True)
        logger.info(f"    -> incremental filter: {len(index_series):,} of "
              f"{n_before:,} rows are in target_dates")
    n_codes = (
        index_series["index_code"].nunique()
        if not index_series.empty else 0
    )
    logger.info(f"        -> {len(index_series):,} rows across {n_codes:,} "
          f"index codes")

    # ---- Insert --------------------------------------------------------
    if force:
        logger.info(f"    [c] Truncating {TABLE_INDEX_SERIES} and inserting...")
        await truncate_table_async(conn, TABLE_INDEX_SERIES)
        rows_to_write = index_series
    else:
        rows_to_write = index_series

    if rows_to_write.empty:
        logger.info("    -> no rows to insert")
    elif force:
        n = await copy_frame_chunked_async(
            conn, TABLE_INDEX_SERIES, rows_to_write,
            columns=INDEX_SERIES_INSERT_COLUMNS,
            numeric_cols=INDEX_SERIES_NUMERIC_COLS, round_to=4,
            label="index_series",
        )
        logger.info(f"    -> COPY-inserted {n:,} rows")
    else:
        rows = sanitize_for_db_insert(
            rows_to_write[INDEX_SERIES_INSERT_COLUMNS],
            numeric_cols=INDEX_SERIES_NUMERIC_COLS, round_to=4,
        )
        n_copied, n_upserted = await copy_or_upsert_split_async(
            conn, TABLE_INDEX_SERIES, rows,
            key_columns=["index_code", "date"],
        )
        n = n_copied + n_upserted
        via = "COPY" if n_copied > 0 and n_upserted == 0 else \
              f"COPY+upsert ({n_copied}+{n_upserted})" if n_copied > 0 else \
              "upsert"
        logger.info(f"    -> inserted {n:,} rows via {via}")


# ---------------------------------------------------------------------------
#  Index-level tech stats (computed from the margin_index_series TABLE)
# ---------------------------------------------------------------------------

async def run_index_tech_stats(
    conn,
    *,
    force: bool = True,
    target_dates: Optional[set] = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compute + insert sec_type='index' tech_stats from the
    analysis.margin_index_series TABLE (built by build_margin_index_series).

    The TABLE holds the per-(index_code, date) weighted-average of
    constituent stocks' rz_balance / rz_buy (by parent_index_weight).
    compute_tech_stats then derives the regime-detection cols (slope_ma5 /
    zscore_20d) on this AGGREGATED series — the mathematically correct
    order (aggregate-then-compute; per-stock slopes are non-additive).

    Returns (history, tech_stats):
      history     — DataFrame[code, date, rz_balance, rz_buy] (the raw
                   aggregated index-level series read from the TABLE;
                   needed by the margin_changes step for rz_balance /
                   rz_buy lookup).
      tech_stats  — DataFrame with the full margin_tech_stats column set
                   (sec_type='index'); also stored in
                   tech_stats_by_sec_type['index'] by the caller. FULL
                   set (all dates) is returned regardless of mode.

    Args:
        conn: asyncpg connection.
        force: when True, DELETE + COPY-insert (full recompute). When
            False, upsert only target_dates rows (incremental).
        target_dates: set of missing dates to write (incremental mode).
    """
    logger.info("\n  --- sec_type = index (read from the margin_index_series "
          "TABLE) ---")

    logger.info("    [a] Fetching weighted-avg index margin series from "
          "margin_index_series TABLE...")
    history = await fetch_index_margin_series(conn)
    n_codes = history["code"].nunique() if not history.empty else 0
    logger.info(f"        -> {len(history):,} rows, {n_codes:,} index codes")

    logger.info("    [b] Computing ma5/ma20/ma60 + slope + regime cols "
          "(on the aggregated series)...")
    tech_stats = compute_tech_stats(history, "index")
    logger.info(f"        -> {len(tech_stats):,} tech-stats rows")

    # ---- Insert ------------------------------------------------------
    if force:
        logger.info(f"    [c] Deleting old index rows from "
              f"{TABLE_TECH_STATS}...")
        await delete_tech_stats_for_sec_type(conn, "index")
        rows_to_write = tech_stats
    else:
        if target_dates is not None:
            n_before = len(tech_stats)
            rows_to_write = tech_stats[
                tech_stats["date"].isin(target_dates)
            ].reset_index(drop=True)
            logger.info(f"    [c] Incremental filter: {len(rows_to_write):,} of "
                  f"{n_before:,} rows are in target_dates")
        else:
            rows_to_write = tech_stats

    if rows_to_write.empty:
        logger.info("        -> no rows to insert" if force else
              "        -> no new rows to upsert")
    elif force:
        # Chunked sanitize+COPY: the dict list never exceeds one chunk
        # (the whole-frame sanitize of a 7M-row force rebuild peaked at
        # ~6 GB host RSS — copy_frame_chunked_async bounds it).
        n = await copy_frame_chunked_async(
            conn, TABLE_TECH_STATS, rows_to_write,
            columns=TECH_STATS_INSERT_COLUMNS,
            numeric_cols=TECH_STATS_NUMERIC_COLS, round_to=6,
            label="tech_stats[index]",
        )
        logger.info(f"        -> COPY-inserted {n:,} rows")
    else:
        rows = sanitize_for_db_insert(
            rows_to_write[TECH_STATS_INSERT_COLUMNS],
            numeric_cols=TECH_STATS_NUMERIC_COLS, round_to=6,
        )
        n_copied, n_upserted = await copy_or_upsert_split_async(
            conn, TABLE_TECH_STATS, rows,
            key_columns=["sec_type", "code", "date"],
        )
        n = n_copied + n_upserted
        via = "COPY" if n_copied > 0 and n_upserted == 0 else \
              f"COPY+upsert ({n_copied}+{n_upserted})" if n_copied > 0 else \
              "upsert"
        logger.info(f"        -> inserted {n:,} rows via {via}")

    return history, tech_stats


# ---------------------------------------------------------------------------
#  Industry stats insert
# ---------------------------------------------------------------------------

async def insert_industry_stats(
    conn,
    industry_stats: pd.DataFrame,
    *,
    force: bool = True,
    target_dates: Optional[set] = None,
) -> None:
    """Insert pre-computed industry stats into margin_industry_stats.

    Args:
        conn: asyncpg connection.
        industry_stats: DataFrame from compute_industry_stats.
        force: when True, truncate + COPY-insert (full recompute).
            When False, upsert only target_dates rows (incremental).
        target_dates: set of missing dates to write (incremental mode).
    """

    # ---- Insert ------------------------------------------------------
    if force:
        logger.info(f"    Truncating {TABLE_INDUSTRY_STATS} and inserting...")
        await truncate_table_async(conn, TABLE_INDUSTRY_STATS)
        rows_to_write = industry_stats
    else:
        # target_dates is None only in force mode; an EMPTY set means the
        # industry table is current — write nothing (the compute still
        # ran because the changes step needed the frames).
        if target_dates is not None:
            n_before = len(industry_stats)
            rows_to_write = industry_stats[
                industry_stats["date"].isin(target_dates)
            ].reset_index(drop=True)
            logger.info(f"    Incremental filter: {len(rows_to_write):,} of "
                  f"{n_before:,} industry_stats rows are in target_dates")
        else:
            rows_to_write = industry_stats

    if rows_to_write.empty:
        logger.info("    -> no rows to insert" if force else
              "    -> no new rows to upsert")
    elif force:
        n = await copy_frame_chunked_async(
            conn, TABLE_INDUSTRY_STATS, rows_to_write,
            columns=INDUSTRY_STATS_INSERT_COLUMNS,
            numeric_cols=INDUSTRY_STATS_NUMERIC_COLS, round_to=4,
            label="industry_stats",
        )
        logger.info(f"    -> COPY-inserted {n:,} rows")
    else:
        rows = sanitize_for_db_insert(
            rows_to_write[INDUSTRY_STATS_INSERT_COLUMNS],
            numeric_cols=INDUSTRY_STATS_NUMERIC_COLS, round_to=4,
        )
        n_copied, n_upserted = await copy_or_upsert_split_async(
            conn, TABLE_INDUSTRY_STATS, rows,
            key_columns=["date", "industry_id"],
        )
        n = n_copied + n_upserted
        via = "COPY" if n_copied > 0 and n_upserted == 0 else \
              f"COPY+upsert ({n_copied}+{n_upserted})" if n_copied > 0 else \
              "upsert"
        logger.info(f"    -> inserted {n:,} rows via {via}")


# ---------------------------------------------------------------------------
#  Industry-level tech stats (SUM(stock+etf) curve per industry_id)
# ---------------------------------------------------------------------------

async def run_industry_tech_stats(
    conn,
    industry_stats: pd.DataFrame,
    *,
    force: bool = True,
    target_dates: Optional[set] = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compute + insert sec_type='industry' tech_stats from the
    industry SUM aggregate (compute_industry_stats output).

    The industry's own margin curve is the SUM of its member flows:
      rz_balance = stock_margin_balance + etf_margin_balance
      rz_buy     = stock_margin_buy     + etf_margin_buy
    keyed as code = industry_id (the static.label_dim sec_type=3
    contract). compute_tech_stats then derives the regime-detection cols
    (slope_ma5 / zscore_20d) on this SUMMED curve — the same
    aggregate-then-compute order as the index path (slopes are
    non-additive).

    Returns (history, tech_stats):
      history     — DataFrame[code, date, rz_balance, rz_buy, n_members]
                   (the SUM curve + the contributing-member count
                   passenger; needed by the margin_changes step).
      tech_stats  — DataFrame with the full margin_tech_stats column set
                   (sec_type='industry'). FULL set (all dates) is
                   returned regardless of mode.

    Args:
        conn: asyncpg connection.
        industry_stats: DataFrame from compute_industry_stats (FULL set
            — the caller computes it on every run past the early exit).
        force: when True, DELETE + COPY-insert (full recompute). When
            False, upsert only target_dates rows (incremental).
        target_dates: set of missing dates to write (incremental mode).
    """
    logger.info("\n  --- sec_type = industry (SUM aggregate per "
          "industry_id) ---")

    if industry_stats.empty:
        history = pd.DataFrame(
            columns=["code", "date", "rz_balance", "rz_buy", "n_members"])
        tech_stats = compute_tech_stats(history, "industry")
        logger.info("        -> no industry_stats rows; empty output")
        return history, tech_stats

    # ---- Derive the SUM curve (vectorized; label-code contract keeps
    # industry_id as a plain string groupby key — hash ops are
    # cuDF-native) -------------------------------------------------------
    # Per-side NULL = no contribution on that date — fillna(0) so a
    # one-sided day still sums to the contributing side; an all-NULL day
    # sums to 0, which compute_tech_stats / detection clean to NaN (a
    # break, never a zero-margin dip).
    #
    # n_members — contributing members behind the SUM (Σ per-side
    # ROUND(SUM/norm), the SAME derivation as the UI's member-change
    # dots; both cover the identical non-null non-zero member set). A
    # day-to-day change marks a SECTION boundary in compute_tech_stats /
    # detection: a new member jolts the SUM for population reasons, and
    # that jump must not be attributed as a margin rise/drop.
    logger.info("    [a] Deriving the SUM(stock+etf) curve per "
          "industry_id...")

    def _side_member_count(balance: pd.Series, norm: pd.Series):
        norm_ok = norm.fillna(0.0) > 0.0
        return np.where(
            norm_ok & balance.notna(),
            np.round(balance.fillna(0.0) / norm.fillna(1.0)),
            0.0,
        )

    n_members = (
        _side_member_count(
            industry_stats["stock_margin_balance"],
            industry_stats["stock_margin_balance_norm"],
        )
        + _side_member_count(
            industry_stats["etf_margin_balance"],
            industry_stats["etf_margin_balance_norm"],
        )
    ).astype("int64")

    history = pd.DataFrame({
        "code": industry_stats["industry_id"],
        "date": industry_stats["date"],
        "rz_balance": (
            industry_stats["stock_margin_balance"].fillna(0)
            + industry_stats["etf_margin_balance"].fillna(0)
        ),
        "rz_buy": (
            industry_stats["stock_margin_buy"].fillna(0)
            + industry_stats["etf_margin_buy"].fillna(0)
        ),
        "n_members": n_members,
    })
    n_codes = history["code"].nunique()
    logger.info(f"        -> {len(history):,} rows, {n_codes:,} industries")

    logger.info("    [b] Computing ma5/ma20/ma60 + slope + regime cols "
          "(on the SUM curve)...")
    tech_stats = compute_tech_stats(history, "industry")
    logger.info(f"        -> {len(tech_stats):,} tech-stats rows")

    # ---- Insert ------------------------------------------------------
    if force:
        logger.info(f"    [c] Deleting old industry rows from "
              f"{TABLE_TECH_STATS}...")
        await delete_tech_stats_for_sec_type(conn, "industry")
        rows_to_write = tech_stats
    else:
        if target_dates is not None:
            n_before = len(tech_stats)
            rows_to_write = tech_stats[
                tech_stats["date"].isin(target_dates)
            ].reset_index(drop=True)
            logger.info(f"    [c] Incremental filter: {len(rows_to_write):,} of "
                  f"{n_before:,} rows are in target_dates")
        else:
            rows_to_write = tech_stats

    if rows_to_write.empty:
        logger.info("        -> no rows to insert" if force else
              "        -> no new rows to upsert")
    elif force:
        n = await copy_frame_chunked_async(
            conn, TABLE_TECH_STATS, rows_to_write,
            columns=TECH_STATS_INSERT_COLUMNS,
            numeric_cols=TECH_STATS_NUMERIC_COLS, round_to=6,
            label="tech_stats[industry]",
        )
        logger.info(f"        -> COPY-inserted {n:,} rows")
    else:
        rows = sanitize_for_db_insert(
            rows_to_write[TECH_STATS_INSERT_COLUMNS],
            numeric_cols=TECH_STATS_NUMERIC_COLS, round_to=6,
        )
        n_copied, n_upserted = await copy_or_upsert_split_async(
            conn, TABLE_TECH_STATS, rows,
            key_columns=["sec_type", "code", "date"],
        )
        n = n_copied + n_upserted
        via = "COPY" if n_copied > 0 and n_upserted == 0 else \
              f"COPY+upsert ({n_copied}+{n_upserted})" if n_copied > 0 else \
              "upsert"
        logger.info(f"        -> inserted {n:,} rows via {via}")

    return history, tech_stats
