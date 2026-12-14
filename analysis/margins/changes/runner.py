"""Pipeline entry point for margin_changes.

Orchestrates the margin trend detection pipeline:

  1. For each sec_type present in ``tech_stats_by_sec_type``, run
     ``detect_trend_episodes`` on the in-memory rz_balance + slope data
     (no DB round-trip for source data — reuses what the caller already
     fetched for the tech_stats step). Daily trading_amount (fetched
     once up front) is equality-joined onto the daily rows inside
     detection, and Σ trading_amount per episode yields the
     rz_buy_vs_trading_amt_ratio (no merge_asof — cudf lacks it).
     Detection is SECTIONED (see detection.py): episodes never span a
     null-balance gap or a contributing-membership change on aggregate
     curves (industry / index).
  2. Truncate ``analysis.margin_changes`` and COPY-insert the final
     episodes DataFrame.
  3. Upsert the ``margin_changes`` row in ``analysis.analysis_identity``.

Always truncates + recomputes when called — new dates shift trend
boundaries, so a partial upsert would leave stale trends in the table.
"""
from __future__ import annotations

import pandas as pd

from _common.labels import SEC_TYPE_CODE

from analysis._common import upsert_analysis_identity

from analysis.margins.changes.constants import DESCRIPTION, INSERT_COLUMNS
from analysis.margins.changes.db_io import truncate_and_insert
from analysis.margins.changes.detection import detect_trend_episodes
from analysis.margins.changes.trading_amt import fetch_trading_amt

import logging
logger = logging.getLogger(__name__)


async def run_margin_changes(
    conn,
    read_conn,
    *,
    histories: dict[str, pd.DataFrame],
    tech_stats_by_sec_type: dict[str, pd.DataFrame],
    force: bool = True,
) -> None:
    """Detect margin balance trend episodes and populate margin_changes.

    Reuses the in-memory ``histories`` + ``tech_stats_by_sec_type``
    collected by the pipeline (no DB round-trip for source data). Always
    truncates + recomputes — new dates shift trend boundaries.
    ``conn`` carries the writes; ``read_conn`` — the caller's lag-gated
    read route — carries the SRC trading_amount fetch.

    Pipeline steps:
      1. Fetch trading_amount once for all sec_types.
      2. Detect trend episodes per sec_type (slope_ma5 sign + bridging);
         Σ trading_amount per episode yields the ratio.
      3. Truncate + COPY-insert episodes into margin_changes.
      4. Upsert analysis_identity row.

    Upserts its OWN analysis_identity row (margin_changes) internally.

    Args:
        conn: asyncpg connection (writes).
        read_conn: lag-gated read connection (SRC fetch).
        histories: {sec_type: DataFrame[code, date, rz_balance, rz_buy]}.
        tech_stats_by_sec_type: {sec_type: DataFrame with
            margin_balance_slope_ma5 per (code, date)}.
        force: ignored — always truncates + recomputes (trend boundaries
            shift when new dates arrive). Kept for API compatibility
            with the pipeline.
    """
    logger.info("\n  Detecting margin balance trend episodes...")

    # ---- Fetch trading_amount once for all sec_types -----------------
    # The ratio Σ rz_buy / Σ trading_amount is computed inside
    # detection.py via an equality join on the daily rows (episodes are
    # contiguous daily-row segments — no asof join required).
    sec_types_present = list(tech_stats_by_sec_type.keys())
    # SRC read — replica via the lag gate
    trading_amt = await fetch_trading_amt(read_conn, sec_types_present)
    logger.info(f"    -> fetched {len(trading_amt):,} trading_amount rows "
          f"({', '.join(sec_types_present)})")

    all_episodes: list[pd.DataFrame] = []
    for sec_type, tech_stats in tech_stats_by_sec_type.items():
        history = histories.get(sec_type)
        if history is None or history.empty or tech_stats.empty:
            logger.info(f"    [{sec_type}] no data; skipping.")
            continue

        amt_sec = trading_amt[
            trading_amt["sec_type_id"] == SEC_TYPE_CODE[sec_type]
        ] if not trading_amt.empty else trading_amt
        episodes = detect_trend_episodes(
            history, tech_stats, sec_type, trading_amt=amt_sec,
        )
        n_up = int((episodes["is_trend_up_not_down"] == True).sum()) if not episodes.empty else 0  # noqa: E712
        n_down = int((episodes["is_trend_up_not_down"] == False).sum()) if not episodes.empty else 0  # noqa: E712
        logger.info(f"    [{sec_type}] {len(episodes):,} trend episodes "
              f"({n_up:,} UP, {n_down:,} DOWN)")
        if not episodes.empty:
            all_episodes.append(episodes)

    if not all_episodes:
        logger.info("    -> no trend episodes detected; writing empty table.")
        await truncate_and_insert(conn, pd.DataFrame(columns=INSERT_COLUMNS))
    else:
        episodes_df = pd.concat(all_episodes, ignore_index=True)
        n = await truncate_and_insert(conn, episodes_df)
        logger.info(f"    -> COPY-inserted {n:,} rows into margin_changes")

    # Upsert the analysis_identity row.
    await upsert_analysis_identity(
        conn,
        name="margin_changes",
        detail_name="margin_changes",
        description=DESCRIPTION,
    )
    logger.info("    -> upserted margin_changes identity row")
