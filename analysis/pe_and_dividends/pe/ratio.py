"""Internal PE-ratio-vs-benchmark step for analysis.pe_and_dividends.

Per-(sec_type, code, date) ratio of the code's RAW pe to the SSE
Composite's (000001) RAW pe on the same date — one row per key in
analysis.pe_ratio (see pe/config.py for the table constants and
database/sql/analysis/pe_ratio.sql for the DDL).

=======================================================================
  FINANCIAL SEMANTICS
=======================================================================

    pe_ratio[code, date]  =  pe(code, date) / pe(benchmark, date)

Both legs are the RAW analysis.pe values (strictly positive by the
clean_pe construction — invalid source PE has no row), so the ratio is
defined exactly where BOTH legs exist on the date. > 1 reads the
security as valued RICHER than the SSE Composite; < 1 as cheaper. The
ratio is scale-free (a 30x-vs-15x market and a 15x-vs-7.5x market both
read 2.0), so it compares relative valuation LEVELS across securities
whose raw PE magnitudes differ (an ETF vs a stock vs an industry
composite) — the level question "how expensive is this vs the market",
not "how expensive is this vs itself" (that is the pe_pct band half).

Rows are immutable once written (PE is a historical fact — the parent
pipeline's incremental rationale), so the step is incremental by the
(sec_type, code, date) PK with the plan collapsed to DISTINCT dates: a
date is planned when any scope code lacks its ratio key on a date the
BENCHMARK also has a pe row. The benchmark intersection is what keeps
the plan convergent — a pe day with no benchmark row (the benchmark
index's own weekly CSIndex cadence trails the daily bars by up to ~8
days) yields no ratio row for any security by definition and would
re-flag forever otherwise; those dates fill automatically when the
benchmark's row lands and the pe stage next processes the sec_type.

Rebuild semantics mirror the sibling steps: --force wipes the sec_type's
rows; single-code (--code) wipes that code's rows; both recompute the
full history from the in-memory detail frame. The parent's pending
probe (pe_ratio_pending) is scoped to the recent trading window so a
delisted code's historical keys never keep the sec_type pending.

Cadence: the step rides the pe stage (it reuses the in-memory detail
frame — no second DB round-trip for source values), so the
weekly-gated index/industry sec_types trail the daily frontier by the
same cadence as analysis.pe itself, and every sec_type's ratio catches
up the WHOLE missing span (not just the newest dates) whenever the pe
stage next processes it.

This module is an INTERNAL step of analysis.pe_and_dividends — invoked
from __main__.py after the daily detail rows and the pct_bands /
pct_streaks steps, per sec_type.

GPU note: the compute is ONE whole-frame merge (detail frame against
the ~1.7k-row benchmark frame on the datetime64[us] date column) plus
one elementwise divide — cuDF-native end to end, no host core needed.
The write boundary (sanitize_for_db_insert / copy_frame_chunked) stays
host-side as everywhere.
"""
from __future__ import annotations

import datetime
import time

import pandas as pd

from _common.build_commons import (
    RECENT_TRADING_DAYS,
    recent_trading_day_cutoff,
    rec_cols,
)
from _common.db_commons import (
    copy_or_upsert_split_async,
    copy_frame_chunked_async,
    chunked_purge_async,
)
from _common.df_utils import epoch_col_to_dt64, host_array, to_dt64
from _common.labels import SEC_TYPE_CODE
from _common.sql_views import render_sql_view
from analysis._common import upsert_analysis_identity
from analysis._common.sanitize import sanitize_for_db_insert
from analysis.pe_and_dividends.pe.config import (
    PE_RATIO_BENCHMARK_CODE,
    PE_RATIO_BENCHMARK_SEC_TYPE,
    PE_RATIO_COLUMNS,
    PE_RATIO_DESCRIPTION,
    PE_RATIO_NAME,
    PE_RATIO_TABLE,
)

import logging
logger = logging.getLogger(__name__)


def _bench_args() -> dict:
    """The benchmark render args shared by every ratio sql view (the
    table's business definition — pe/config.py constants, never inline
    literals in the templates)."""
    return {
        "bench_sec_type": SEC_TYPE_CODE[PE_RATIO_BENCHMARK_SEC_TYPE],
        "bench_code": PE_RATIO_BENCHMARK_CODE,
    }


# ---------------------------------------------------------------------------
#  DB reads (sql views — analysis/pe_and_dividends/pe/ratio/)
# ---------------------------------------------------------------------------

async def fetch_benchmark_pe(conn) -> pd.DataFrame:
    """Fetch the benchmark's own RAW pe series from analysis.pe.

    Returns a [date (datetime64[us]), bench_pe (float64)] frame — the
    merge partner of the run's detail frame (same date unit, so the
    whole-frame merge rides the GPU hash join).
    """
    view = render_sql_view(
        "analysis/pe_and_dividends/pe/ratio/benchmark_pe",
        sec_type=SEC_TYPE_CODE[PE_RATIO_BENCHMARK_SEC_TYPE],
        code=PE_RATIO_BENCHMARK_CODE,
    )
    rows = await conn.fetch(view.sql, *view.params)
    if not rows:
        return pd.DataFrame(columns=["date", "bench_pe"])
    # Whole-column positional unpack (rec_cols) + epoch->datetime64[us]
    # at the frame boundary (the fetch convention — never an
    # object-date column).
    cols = rec_cols(rows)
    cols["date"] = epoch_col_to_dt64(cols["date"])
    return pd.DataFrame(cols, columns=["date", "bench_pe"])


async def find_missing_ratio_dates(
    conn, sec_type: str, codes: list[str],
) -> set[datetime.date]:
    """Return the DISTINCT dates of ``sec_type`` where a scope code lacks
    its analysis.pe_ratio key on a date the benchmark also has a pe row.

    Date-grain on purpose: the full-history backfill of an empty table
    would otherwise stream millions of (code, date) tuples; a date-grain
    plan stays tiny (~one row per benchmark date) and recomputing an
    already-written key on a flagged date is an idempotent upsert.
    Delisted codes are outside the run's frame universe and never count
    as missing (the pe_pct detection contract).
    """
    if not codes:
        return set()
    view = render_sql_view(
        "analysis/pe_and_dividends/pe/ratio/missing_dates",
        sec_type=SEC_TYPE_CODE[sec_type],
        codes=sorted(codes),
        **_bench_args(),
    )
    rows = await conn.fetch(view.sql, *view.params)
    return {r["date"] for r in rows}


async def pe_ratio_pending(conn, sec_type: str) -> bool:
    """Whether the sec_type has any ratio key missing inside the recent
    trading window (the parent run's pending probe — see the pending.sql
    view for the scoping rationale). Below the cutoff never re-flags: a
    delisted code's historical keys would otherwise keep the sec_type
    pending — and the full processor re-running — forever."""
    view = render_sql_view(
        "analysis/pe_and_dividends/pe/ratio/pending",
        sec_type=SEC_TYPE_CODE[sec_type],
        cutoff=recent_trading_day_cutoff(RECENT_TRADING_DAYS),
        **_bench_args(),
    )
    row = await conn.fetchrow(view.sql, *view.params)
    return bool(row["pending"])


# ---------------------------------------------------------------------------
#  Compute (whole-frame pandas/cuDF — one merge + one divide)
# ---------------------------------------------------------------------------

def compute_pe_ratio(
    detail_df: pd.DataFrame, bench_df: pd.DataFrame,
) -> pd.DataFrame:
    """Compute the ratio frame for one sec_type's detail frame.

    Args:
      detail_df: the daily detail frame (build_detail_rows output) with
          columns [sec_type, code, date, pe, dividend_yield] — the FULL
          per-code history of ONE sec_type (int16 sec_type codes).
      bench_df: fetch_benchmark_pe output — [date, bench_pe].

    Returns:
      Long frame with PE_RATIO_COLUMNS — one row per (sec_type, code,
      date) where BOTH legs exist; the benchmark_* columns are
      deliberately absent (the DB DEFAULTs fill them — see config).
    """
    out_cols = list(PE_RATIO_COLUMNS)
    if detail_df.empty or bench_df.empty:
        return pd.DataFrame(columns=out_cols)
    mdf = detail_df[["sec_type", "code", "date", "pe"]].dropna(subset=["pe"])
    if mdf.empty:
        return pd.DataFrame(columns=out_cols)
    # One whole-frame inner merge on the datetime64[us] date column
    # (same unit both sides — cuDF-native hash join) + one elementwise
    # divide. Both legs are strictly positive by clean_pe construction.
    merged = mdf.merge(bench_df, on="date", how="inner")
    if merged.empty:
        return pd.DataFrame(columns=out_cols)
    merged["pe_ratio"] = merged["pe"] / merged["bench_pe"]
    return merged[out_cols]


# ---------------------------------------------------------------------------
#  Pipeline (internal step — invoked from pe_and_dividends.__main__)
# ---------------------------------------------------------------------------

async def run_pe_ratio(
    conn,
    detail_df: pd.DataFrame,
    *,
    sec_type: str,
    force: bool = False,
    code_filter: str | None = None,
) -> None:
    """Run the PE-ratio-vs-benchmark pipeline against the detail frame
    already computed by the parent pe_and_dividends run.

    Reuses the caller's DB connection and the in-memory detail DataFrame
    (the pe column — no second DB round-trip for source values). The
    frame must carry the FULL per-code history: the ratio is a per-date
    pointwise value (no windows), but the incremental plan is date-grain
    and any flagged date's codes are recomputed from the frame.

    Pipeline
      0. Scope wipe / missing-date detection. --force: DELETE the
         sec_type's rows upfront (the parent's --force only truncates
         the detail tables, so this step wipes its own scope);
         single-code: DELETE that code's rows; incremental: detect the
         DISTINCT missing dates (benchmark-intersected — see
         find_missing_ratio_dates); when nothing is missing, return
         before any compute.
      1. Fetch the benchmark's pe series and compute the ratio over the
         full history (one merge + one divide).
      2. Incremental: filter to the missing dates; write — force:
         chunked COPY (scope pre-wiped); incremental: upsert on the PK
         (a flagged date may carry already-written keys for other
         codes). The benchmark_code / benchmark_sec_type columns are
         never inserted — the DB DEFAULTs fill them.
      3. Upsert analysis.analysis_identity.

    Args:
      conn: asyncpg connection (reused from parent).
      detail_df: the daily detail frame (build_detail_rows output) with
          at least [sec_type, code, date, pe] — the FULL per-code
          history of ONE sec_type.
      sec_type: the frame's sec_type (parent loop passes one at a time
          to bound memory).
      force: full rebuild of the sec_type's ratios (scope deleted
          upfront, detection bypassed).
      code_filter: single-code mode (--code): recompute ALL of this
          code's dates (its rows are deleted upfront).
    """
    t0 = time.time()
    logger.info("\n" + "=" * 78)
    logger.info("  PE_RATIO vs benchmark %s (internal step of pe_and_dividends)",
                PE_RATIO_BENCHMARK_CODE)
    logger.info("=" * 78)

    if detail_df.empty:
        logger.info("    -> no detail data; skipping pe_ratio step.")
        return

    if code_filter is not None:
        logger.info(f"    mode: SINGLE-CODE (full ratio rebuild for "
              f"{code_filter})")
    elif force:
        logger.info(f"    mode: FORCE (full ratio rebuild for {sec_type})")
    else:
        logger.info(f"    mode: incremental (missing dates only)")

    codes = sorted(set(host_array(
        detail_df["code"].to_numpy()
    )))

    # ---- Step 0: scope wipe / missing-date detection -------------------
    missing_dates: set[datetime.date] | None = None
    if code_filter is not None:
        await conn.execute(
            f"DELETE FROM {PE_RATIO_TABLE} "
            f"WHERE sec_type = $1 AND code = $2",
            SEC_TYPE_CODE[sec_type], code_filter,
        )
    elif force:
        await conn.execute(
            f"DELETE FROM {PE_RATIO_TABLE} WHERE sec_type = $1",
            SEC_TYPE_CODE[sec_type],
        )
    else:
        missing_dates = await find_missing_ratio_dates(conn, sec_type, codes)
        logger.info(f"    -> {sec_type}: {len(missing_dates):,} missing ratio "
              f"dates across {len(codes):,} codes")
        if not missing_dates:
            logger.info("    -> DB is up to date; nothing to do.")
            return

    # ---- Step 1: fetch the benchmark + compute over the full history ---
    bench_df = await fetch_benchmark_pe(conn)
    if bench_df.empty:
        # Incremental detection already intersects the benchmark's dates,
        # so this is only reachable in --force / single-code mode (the
        # scope was wiped; nothing is fillable until the benchmark's pe
        # rows exist — the pe stage writes them before this step on the
        # normal path).
        logger.warning(f"    WARNING: benchmark {PE_RATIO_BENCHMARK_CODE} has "
              f"no pe rows in analysis.pe — {sec_type} scope left empty; "
              f"re-run once the benchmark's pe stage has written")
        return
    ratio_df = compute_pe_ratio(detail_df, bench_df)
    del bench_df

    # ---- Step 2: filter to the missing dates + write --------------------
    if missing_dates is not None:
        n_before = len(ratio_df)
        # fetch.py incremental-filter convention: isin with a datetime64
        # ndarray (a python-date SET never matches a datetime64 column).
        td64 = to_dt64(sorted(missing_dates))
        ratio_df = ratio_df[ratio_df["date"].isin(td64)]
        logger.info(f"    -> missing-date filter: {len(ratio_df):,} of "
              f"{n_before:,} ratio rows kept")

    if ratio_df.empty:
        logger.info("    -> no ratio rows to write.")
        return

    if force:
        logger.info(f"    COPY-inserting {len(ratio_df):,} ratio rows into "
              f"{PE_RATIO_TABLE} (scope pre-wiped)...")
        n = await copy_frame_chunked_async(
            conn, PE_RATIO_TABLE, ratio_df,
            columns=list(PE_RATIO_COLUMNS),
            numeric_cols=["pe_ratio"], round_to=6,
            date_cols=["date"],
            label=PE_RATIO_NAME,
        )
    else:
        # The frame may carry already-written keys (a flagged date can be
        # missing for one code only) — the upsert path handles them
        # idempotently. The dicts carry PE_RATIO_COLUMNS only, so the
        # benchmark_* columns stay DEFAULT-filled.
        rows = sanitize_for_db_insert(
            ratio_df, numeric_cols=["pe_ratio"], round_to=6,
            date_cols=["date"],
        )
        logger.info(f"    Upserting {len(rows):,} ratio rows into "
              f"{PE_RATIO_TABLE}...")
        n_copied, n_upserted = await copy_or_upsert_split_async(
            conn, PE_RATIO_TABLE, rows,
            key_columns=["sec_type", "code", "date"],
        )
        n = n_copied + n_upserted
        via = "COPY" if n_copied > 0 and n_upserted == 0 else \
              f"COPY+upsert ({n_copied}+{n_upserted})" if n_copied > 0 else \
              "upsert"
        logger.info(f"    -> inserted {n:,} ratio rows via {via}")
        if n_copied == 0 and n_upserted == 0:
            n = 0
    del ratio_df
    logger.info(f"    -> {sec_type}: {n:,} ratio rows written")

    # ---- Step 3: register in analysis_identity --------------------------
    logger.info(f"    Upserting analysis.analysis_identity registry...")
    await upsert_analysis_identity(
        conn,
        name=PE_RATIO_NAME,
        detail_name=PE_RATIO_NAME,
        description=PE_RATIO_DESCRIPTION,
    )

    logger.info(f"\n  pe_ratio wall time: {time.time() - t0:.1f}s")
