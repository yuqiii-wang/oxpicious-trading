"""Pair-grain filters: DB-side partial-date repair + incremental row
filter."""
from __future__ import annotations

import datetime
from typing import Optional, Set

import pandas as pd

from _common.db_commons import chunked_purge_async
from builds.cross_stats.config import TABLE

import logging
logger = logging.getLogger(__name__)


async def filter_target_dates(conn, target_dates):
    """Return ``target_dates`` as-is, PURGING the pair rows of any target
    date that already holds some (sec_type='index').

    A target date — the dates-map detection in runner.py hands only
    dates MISSING from stats.cross_stats_dates — that already has pair
    rows is by construction a PARTIAL write: the map registers a date
    only once the whole per-subject loop has committed, so a run killed
    mid-loop leaves some subjects' pairs for that date and none for the
    rest. Skipping such a date (the former safety net) dropped it
    forever: the detection re-targeted it every run, this filter removed
    it again, and the missing subjects' pairs converged only via
        --force. Its partial rows are deleted here instead so the pure COPY
        below rewrites the whole date conflict-free; a crash between the
        purge and the rewrite leaves the date EMPTY and still unregistered,
        so the next run simply targets it again.

        The same path rebuilds a WRITTEN date on purpose: deleting its row
        from the dates map makes it a target again (the runner's step 4
        purges that date's industry rows the same way), so an unregistered
        date is rewritten in both grains.

    sec_type-aware ON PURPOSE: the table hosts BOTH grains — industry
    rows at a date must NOT count as (nor be purged with) that date's
    pair rows.
    """
    if target_dates is None or len(target_dates) == 0:
        return target_dates

    rows = await conn.fetch(
        f"SELECT DISTINCT date FROM {TABLE} "
        f"WHERE sec_type = 'index' AND date = ANY($1::date[])",
        sorted(target_dates),
    )
    present = sorted({r["date"] for r in rows})
    if present:
        n_del = await chunked_purge_async(
            conn, TABLE,
            where_sql="sec_type = 'index' AND date = ANY($1::date[])",
            params=(present,), key_column="code",
        )
        logger.info(f"    -> partial-write repair: {len(present):,} target "
              f"date(s) already held pair rows (a run interrupted "
              f"mid-loop, or a date unregistered for a rebuild) — deleted "
              f"{n_del:,} rows; the whole date(s) will be rewritten")
    return set(target_dates)


def filter_to_target_rows(
    merged: pd.DataFrame,
    target_dates: Optional[Set[datetime.date]],
    subject_code: str,
    subject_idx: int,
    n_subjects: int,
) -> pd.DataFrame:
    """Filter merged to target_dates rows (incremental mode).

    Rolling windows and the MA5 ratio were computed over the full
    (lookback) history — this only selects surviving rows. Handles both
    datetime64 and object-dtype date columns.
    """
    if target_dates is None or len(target_dates) == 0:
        return merged

    n_before = len(merged)
    if pd.api.types.is_datetime64_any_dtype(merged["date"]):
        ts_targets = pd.to_datetime(list(target_dates))
        merged = merged[merged["date"].isin(ts_targets)].copy()
    else:
        merged = merged[merged["date"].isin(target_dates)].copy()

    if (subject_idx + 1) % 10 == 0 or (subject_idx + 1) == n_subjects:
        logger.info(f"      {subject_code}: incremental filter "
              f"{len(merged):,} of {n_before:,} rows in target_dates")
    return merged
