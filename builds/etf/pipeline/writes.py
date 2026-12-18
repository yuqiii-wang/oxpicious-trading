"""Step 6 — filter to write-candidate rows and upsert the 5 split tables."""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.build_commons import copy_or_upsert_split_async
from _common.df_utils import host_array, safe_columns
from builds._commons.eps import compute_eps_vec
from builds._commons.row_emission import dates_as_date_list, records_from_frame

import logging
logger = logging.getLogger(__name__)


def filter_missing_rows(
    merged: pd.DataFrame,
    *,
    exists: np.ndarray,
    split_mask: np.ndarray,
    in_range: np.ndarray,
    pe_null_hit: np.ndarray,
    forced_mask: np.ndarray | None = None,
    margin_stale_mask: np.ndarray | None = None,
    archive_mask: np.ndarray | None = None,
) -> tuple[pd.DataFrame, int]:
    """Keep = missing ∪ corp-resync ∪ PE-backfill ∪ margin-stale rows (∩ date range).

    With ``forced_mask`` (--date mode) every masked row is kept as well —
    existing rows for the forced date are refreshed through the upsert write
    path (no deletes, no truncation).

    ``margin_stale_mask`` marks dates whose stored margin is all-NULL/zero
    while the day's margin CSV carries data — those rows are re-upserted so
    late-arriving margin files repair the stored values (they used to stay
    baked as zeros forever because OHLCV-existence gated the write).

    ``archive_mask`` (--archive mode, user-directed 2026-12-16) marks the
    source-vs-DB comparison's restated rows — every planned code from its
    earliest affected date onward — as write candidates (upsert only, no
    deletes; db-only rows stay untouched).

    PE-null rows are kept only when the incremental PE computation actually
    produced a value.  Dates stay datetime64 here — Python dates are
    produced at the emission boundary in write_split_tables (an
    object-date column poisons every upstream GPU op).

    Returns: (merged_missing, n_resync_codes).
    """
    logger.info("\n[6/7] Filtering to missing (date, code) pairs and inserting …")

    # raw ndarray boolean mask — a real-pandas bool Series aligned against
    # the proxy index is a cudf fallback (Unsupported type ndarray)
    n_resync_codes = int(merged["code"][split_mask].nunique()) \
        if split_mask.any() else 0
    if n_resync_codes:
        logger.info(f"    [CORP-RESYNC] {n_resync_codes} codes with NEW corp-action "
              f"events — re-upserting their rows from the earliest new event "
              f"onward (adjustment values after a corp action change)")
    if pe_null_hit.any():
        logger.info(f"    [PE-BACKFILL] {int(pe_null_hit.sum()):,} existing rows with NULL PE "
              f"— re-upserting those that got a value")
    n_margin_stale = int(margin_stale_mask.sum()) \
        if margin_stale_mask is not None else 0
    if n_margin_stale:
        logger.info(f"    [MARGIN-STALE] {n_margin_stale:,} rows on dates with "
              f"all-NULL/zero stored margin but data in the CSV — re-upserting")

    keep = (~exists | split_mask) & in_range
    if forced_mask is not None:
        # --date mode: forced-date rows are always write candidates —
        # existing rows are refreshed via the upsert write path.
        keep |= forced_mask & in_range
    if margin_stale_mask is not None:
        keep |= margin_stale_mask & in_range
    if archive_mask is not None:
        # --archive mode: the comparison's restated rows are always write
        # candidates (upsert only — the plan never purges).
        keep |= archive_mask & in_range
    # host unwrap once (proxy-subclass .to_numpy() dispatches every numpy op)
    keep |= pe_null_hit & host_array(merged["pe"].notna()) & in_range

    n_total = len(merged)
    # boolean-mask filtering already yields a fresh frame — no reset_index
    # (downstream emits rows via records_from_frame, which is index-blind)
    # and no defensive .copy() (write_split_tables copies at its own boundary).
    out = merged[keep]
    # NOTE: date stays datetime64 here — object-date columns poison every
    # subsequent GPU op (each access = one MixedTypeError CPU fallback).
    # Python dates are produced at the emission boundary in
    # write_split_tables via a single numpy transfer.
    logger.info(f"    [DB] {len(out):,} rows to upsert "
          f"(out of {n_total:,} total, missing + corp-action resync)")
    return out, n_resync_codes


async def write_split_tables(conn, merged_missing: pd.DataFrame, force: bool) -> None:
    """Build per-table row lists and COPY/upsert into the 5 split tables."""
    if len(merged_missing) == 0 and not force:
        logger.info("    [INFO] etf_identity is up to date — no new OHLCV/margin rows to insert")
        return

    src = merged_missing.drop_duplicates(subset=["date", "code"], keep="last").copy()
    src["code"] = src["code"].astype(str)

    # The frame keeps datetime64 dates throughout — an object-date column
    # poisons every subsequent cudf op (one MixedTypeError CPU fallback
    # per access). Python dates are emitted as a parallel list and zipped
    # into the row dicts by _emit_rows below.
    date_l = dates_as_date_list(src["date"])

    def _emit_rows(cols: list[str]) -> list[dict]:
        recs = records_from_frame(src, [c for c in cols if c != "date"])
        return [{"date": d, **r} for d, r in zip(date_l, recs)]

    # exchange comes straight from the canonical CSV column carried through
    # the whole pipeline (never re-derived from code suffixes). Downloads
    # data is assumed correct — no runtime whitelist; a genuinely invalid
    # exchange surfaces as a DB-level failure and stops the run.

    # identity + basic + tech + adjustment + liquidity row batches.
    # Columns stay float/str/datetime64 on the frame — the former
    # NaN→None pre-transforms created object columns that poisoned every
    # subsequent cudf op; records_from_frame already sweeps NaN→None at
    # emission (pure host-side).
    src["name"] = src["name"].fillna("").astype(str)
    identity_rows = _emit_rows(["date", "code", "exchange", "name"])

    cols = safe_columns(src)
    basic_cols = ["prev_close", "open", "high", "low", "close", "pct_change"]
    src["eps"] = compute_eps_vec(src["close"], src["pe"].astype(float))
    basic_rows = _emit_rows(
        ["date", "code"] + [c for c in basic_cols if c in cols]
        + ["pe", "eps"])

    tech_cols = ["ma5", "ma5_ratio", "ma20", "ma60", "ma120", "ma252",
                 "ema6", "ema9", "ema12", "ema20", "ema26", "ema60", "ema120", "ema252",
                 "macd_line", "macd_signal", "macd_hist",
                 "trading_amt_per_pct_change"]
    tech_rows = _emit_rows(
        ["date", "code"] + [c for c in tech_cols if c in cols])

    adj_cols = ["cum_split_factor", "is_split_event_day", "action_type",
                "implied_dividend_per_share", "cum_dividend_per_share",
                "adj_prev_close", "adj_open", "adj_high", "adj_low", "adj_close"]
    adj_rows = _emit_rows(
        ["date", "code"] + [c for c in adj_cols if c in cols])

    liq_cols = ["trading_shares", "trading_amount", "rz_buy", "rz_balance",
                "rq_sell_qty", "rq_balance_qty", "rq_balance_amt", "total_balance"]
    for c in ("trading_shares", "trading_amount"):
        if c in cols:
            src[c] = src[c].fillna(0.0)  # OHLCV volume cols are NOT NULL
    # margin cols ride as NaN → NULL at emission (records_from_frame):
    # NULL = no margin data for this (date, code); 0 is a real exchange
    # zero. Never bake missing margin as 0 — the margin analysis filters
    # on rz_* > 0 and a baked 0 poisoned it (2026-09/10 margin gap).
    liq_rows = _emit_rows(
        ["date", "code"] + [c for c in liq_cols if c in cols])

    pk_cols = ["date", "code"]
    split_tables = [
        ("stats.etf_identity",         identity_rows),
        ("stats.etf_basic_stats",       basic_rows),
        ("stats.etf_tech_stats",       tech_rows),
        ("stats.etf_adjustment",        adj_rows),
        ("stats.etf_liquidity_margin",  liq_rows),
    ]
    for tbl, rows in split_tables:
        if rows:
            n_copied, n_upserted = await copy_or_upsert_split_async(
                conn, tbl, rows, pk_cols)
            total = n_copied + n_upserted
            via = "COPY" if n_copied > 0 and n_upserted == 0 else \
                  f"COPY+upsert ({n_copied}+{n_upserted})" if n_copied > 0 else "upsert"
            logger.info(f"    [DB] Inserted {total:,} rows into {tbl} via {via}")
        else:
            logger.info(f"    [DB] No new rows to insert into {tbl}")
