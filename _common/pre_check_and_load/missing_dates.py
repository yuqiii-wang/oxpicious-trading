"""Missing-data detection for build and analysis scripts.

Two tiers of missing-data detection:

1. **Build scripts** compare source CSV filenames (or date lists) against a
   single identity table to learn which (date, code) pairs are already in
   the DB:

     - find_missing_dates()     -- date-only PK tables (e.g. debt_calendar)
     - find_missing_keys()       -- multi-column PK tables (e.g. (date, code))

2. **Analyze scripts** compare dates already materialized in their result
   table against the UNION of dates across one or more source identity
   tables:

     - find_missing_analysis_dates()           -- pre-computation check
     - filter_rows_to_missing_dates_async()    -- post-computation filter

3. **Active-universe filter** -- a security whose latest data point is older
   than the cutoff is excluded from analysis entirely:

     - fetch_codes_with_recent_data_async()

Migrated from _common/build_commons.py and _common/db_commons.py.
"""
from __future__ import annotations

import datetime
from operator import itemgetter
from typing import Iterable, Optional, Sequence, Set

from _common._holidays_and_weekdays import recent_trading_day_cutoff
from _common.db_commons import (
    _parse_table_name,
    get_existing_keys_async,
)


# ============================================================================
# Build-script missing-data detection
# ============================================================================
async def find_missing_dates(
    conn,
    table: str,
    source_dates: Iterable[datetime.date],
    *,
    exchange: Optional[str] = None,
    code_scope: Optional[str] = None,
) -> Set[datetime.date]:
    """Return the subset of ``source_dates`` not already present in ``table``.

    ``table`` must have a ``date`` column (the typical debt_calendar /
    stock_identity / etf_identity / index_identity pattern).

    Returns an empty set if ``source_dates`` is empty or all dates are
    already in the DB. This is the date-only variant; for (date, code)
    tables use find_missing_keys().

    Args:
        conn: asyncpg connection.
        table: schema-qualified table name (e.g. "stats.stock_identity").
        source_dates: iterable of datetime.date values to check.
        exchange: optional exchange filter (e.g. "SZ", "SS", "BJ").
            When provided, only checks rows whose ``exchange`` column
            equals that value. This prevents a date populated for one
            exchange from masking the same date being missing for another
            (e.g. SSE loading masking SZSE dates in stock_identity).
        code_scope: optional code REGEX (POSIX, for ``code ~ $1``).
            Same masking guard as ``exchange`` for tables whose rows are
            families distinguished by code prefix instead of an exchange
            column: on a SHARED table (stats.futures_identity carries the
            CFFEX IC/IF/IH/IM + T/TF/TL/TS contracts alongside the offshore
            CN = SGX / MCA = HKEX A50 families), the date-only check sees a
            date already populated by ONE family and skips it, so the other
            family's rows for that date are never loaded. Scope the check
            to the family this build writes.
    """
    source_set = set(source_dates)
    if not source_set:
        return set()
    schema, tbl = _parse_table_name(table)
    from_clause = f'"{schema}"."{tbl}"' if schema else f'"{tbl}"'

    if exchange is not None:
        existing_rows = await conn.fetch(
            f'SELECT DISTINCT date FROM {from_clause} WHERE exchange = $1',
            exchange,
        )
    elif code_scope is not None:
        existing_rows = await conn.fetch(
            f'SELECT DISTINCT date FROM {from_clause} WHERE code ~ $1',
            code_scope,
        )
    else:
        existing_rows = await conn.fetch(
            f'SELECT DISTINCT date FROM {from_clause}'
        )
    existing_dates = {
        r["date"] for r in existing_rows if r["date"] is not None
    }
    return source_set - existing_dates


async def find_missing_keys(
    conn,
    table: str,
    key_cols: Sequence[str],
    source_keys: Iterable[tuple],
) -> Set[tuple]:
    """Return the subset of ``source_keys`` not already present in ``table``.

    ``key_cols`` is e.g. ``["date", "code"]`` or ``["date", "contract_code"]``
    or ``["date", "code", "time"]``. ``source_keys`` is an iterable of tuples
    matching the column order.

    This is the multi-column variant; for date-only tables use
    find_missing_dates().
    """
    source_set = set(source_keys)
    if not source_set:
        return set()
    existing = await get_existing_keys_async(conn, table, list(key_cols))
    return source_set - existing


# ============================================================================
# Analysis missing-dates detection -- used by analyze_* scripts
# ============================================================================

# ---------------------------------------------------------------------------
# The bounded existing-date probe shared by the three checks below: which
# CANDIDATE dates the target already holds at one sec_type.
#
# Existence per date needs ONE row. The 2026-12-08 form (DISTINCT date
# WHERE sec_type = $1 AND date = ANY($2)) still read EVERY index entry of the
# sec_type -- the candidates are nearly the whole history and almost all of
# them exist, and every entry on a not-all-visible heap page costs a fetch:
# monitor.sql_audit + pg_stat_statements (2026-12-13) put the 12-table family
# at 241 calls / 1,166s / 23.5M disk block reads (~180 GB) in one server life,
# 28s a call over analysis.mov_ave_spreads_roof_floor_estimates and past the
# statement timeout for stocks.
#
# SEEK: one index descent per candidate, stopped at its first row. The
# LATERAL subquery's LIMIT 1 keeps the plan a seek -- the semi-join an EXISTS
# would leave to the planner turns into a whole-table hash join on part of the
# family (analysis.mov_ave_money_flow 11s vs 2s). SCAN: the former range, for
# a table with no index a (sec_type, date) probe descends -- there a seek per
# candidate rescans the table instead (analysis.margin_tech_stats carries
# only its (code, sec_type, date) PK). The catalog fact choosing the form is
# asked per call (a sub-millisecond pg_index lookup). Measured on the 18
# tables the callers pass (2026-12-13, replica): the seek form answers 1,813
# candidates in 3-315ms warm where the range took 2s-180s+, identical result
# sets on all of them.
# ---------------------------------------------------------------------------
_SEEK_SQL = """
SELECT c."{date_column}" AS "{date_column}"
FROM unnest($2::date[]) AS c("{date_column}")
CROSS JOIN LATERAL (
    SELECT 1 FROM {table} t
    WHERE t.sec_type = $1 AND t."{date_column}" = c."{date_column}"
    LIMIT 1
) AS ex
"""

_SCAN_SQL = """
SELECT DISTINCT "{date_column}" FROM {table}
WHERE sec_type = $1 AND "{date_column}" = ANY($2)
"""

# A valid, non-partial index (the table's own, or the partitioned index of a
# partitioned table) whose leading key is the date column, or (sec_type, date).
_CAN_SEEK_SQL = """
SELECT EXISTS (
    SELECT 1
    FROM pg_index i
    WHERE i.indrelid = $1::regclass
      AND i.indisvalid
      AND i.indpred IS NULL
      AND (i.indkey[0] = (SELECT a.attnum FROM pg_attribute a
                          WHERE a.attrelid = i.indrelid AND a.attname = $2)
           OR (i.indkey[0] = (SELECT a.attnum FROM pg_attribute a
                              WHERE a.attrelid = i.indrelid AND a.attname = 'sec_type')
               AND i.indkey[1] = (SELECT a.attnum FROM pg_attribute a
                                  WHERE a.attrelid = i.indrelid AND a.attname = $2)))
)
"""


async def _existing_dates_async(
    conn,
    table: str,
    date_column: str,
    sec_type: str | int,
    candidates: Sequence[datetime.date],
) -> Set[datetime.date]:
    """The subset of ``candidates`` that ``table`` already holds at
    ``sec_type`` -- the SEEK or the SCAN form, by the catalog fact (see the
    probe note above). An empty candidate list is answered without a query."""
    if not candidates:
        return set()
    can_seek = await conn.fetchval(_CAN_SEEK_SQL, table, date_column)
    rows = await conn.fetch(
        (_SEEK_SQL if can_seek else _SCAN_SQL).format(
            table=table, date_column=date_column),
        sec_type, sorted(candidates),
    )
    return {r[date_column] for r in rows if r[date_column] is not None}


async def find_missing_analysis_dates(
    conn,
    analysis_table: str,
    source_identity_tables: Sequence[str],
    *,
    date_column: str = "date",
    sec_type: Optional[str | int] = None,
) -> Set[datetime.date]:
    """Return the set of dates present in source identity tables but NOT
    yet in the analysis result table.

    This is the analysis-script counterpart of :func:`find_missing_dates`.
    Build scripts compare source CSV filenames against a single identity
    table; analysis scripts compare the dates already materialized in their
    result table against the UNION of dates across one or more source
    identity tables (e.g. stats.etf_identity + stats.index_identity for
    analysis.mov_ave_spread).

    Args:
        conn: asyncpg connection.
        analysis_table: analysis result table, optionally schema-qualified
            (e.g. "analysis.mov_ave_spreads_detail").
        source_identity_tables: list of stats schema identity tables whose
            UNION of ``date_column`` values forms the "expected" set.
        date_column: date column name (default "date").
        sec_type: optional stored value of the target table's ``sec_type``
            column to scope the existing-date query (analysis table only) —
            the label string for TEXT tables, the static.label_dim SMALLINT
            code for SMALLINT-coded tables (the analysis.mov_ave* family).
            Source identity tables are NOT filtered (each table already
            represents one sec_type). When omitted, all sec_types in the
            analysis table are combined (legacy global behavior). Use this
            for multi-sec_type analysis tables whose PK is
            (sec_type, code, date) -- without it, a date populated for one
            sec_type would mask the same date being missing for another
            sec_type.

    Returns:
        Set of ``datetime.date`` present in any source table but missing
        from the analysis table. Empty set if the analysis table already
        has every source date (DB is up to date) or if all sources are
        empty.
    """
    # Source dates = UNION across all source identity tables. Source
    # tables are NOT filtered by sec_type -- each identity table already
    # represents exactly one sec_type (stats.etf_identity / index_identity /
    # stock_identity), so scoping would be redundant. Gathered FIRST so
    # the existing-dates probe below can be bounded to them.
    source_dates: Set[datetime.date] = set()
    for tbl in source_identity_tables:
        rows = await conn.fetch(f'SELECT DISTINCT "{date_column}" FROM {tbl}')
        for r in rows:
            if r[date_column] is not None:
                source_dates.add(r[date_column])

    # Existing dates in the analysis table (optionally scoped to one
    # sec_type). When sec_type is None the query spans all sec_types --
    # which is a bug for multi-sec_type PK tables: a date populated for
    # one sec_type would mask the same date being missing for another
    # sec_type. The per-sec_type scope fixes this.
    #
    # The per-sec_type probe is bounded to the SOURCE dates (the
    # subtraction can only miss a date among the candidates, so existing
    # dates outside the source set are dead weight): the per-candidate
    # seek of _existing_dates_async (2026-12-13) -- the DISTINCT-over-the-
    # table probe re-read the whole table per call (monitor.sql_audit:
    # 164s avg over the 61 GB estimates table).
    if sec_type is not None:
        existing_dates = await _existing_dates_async(
            conn, analysis_table, date_column, sec_type, sorted(source_dates),
        )
    else:
        existing_rows = await conn.fetch(
            f'SELECT DISTINCT "{date_column}" FROM {analysis_table}'
        )
        existing_dates = {
            r[date_column] for r in existing_rows if r[date_column] is not None
        }

    return source_dates - existing_dates


async def filter_rows_to_missing_dates_async(
    conn,
    table: str,
    rows: Sequence[dict],
    date_key: str = "date",
    *,
    sec_type: Optional[str] = None,
) -> list:
    """Filter ``rows`` to only those whose ``date_key`` value is NOT already
    present in ``table``.

    Post-computation safety filter: after computing a list of row dicts,
    query the target table for existing dates and return only the rows
    whose date is missing. Complements the pre-computation
    :func:`find_missing_analysis_dates` -- the pre-check determines which
    dates to *fetch/compute*; this filter determines which computed rows
    to *upsert*.

    In --force mode (table was just truncated), all dates are missing, so
    this is effectively a no-op (returns all rows). The overhead is one
    existing-date probe per call.

    Used by analysis.mov_ave_spread (detail) and
    analysis.market_beta (main table) to skip
    already-populated dates before bulk upsert (formerly also
    analysis.sec_alloc_perf_attribution, migrated to builds.cross_stats).

    Args:
        conn: asyncpg connection.
        table: target analysis table (schema-qualified, e.g.
            ``"analysis.mov_ave_spreads_detail"``).
        rows: list of row dicts to filter.
        date_key: dict key holding the date value (default ``"date"``).
        sec_type: optional value for the ``sec_type`` column to scope the
            existing-date query. Pass the same ``sec_type`` value that the
            rows carry so the missing-date check is per-sec_type (required
            for multi-sec_type PK tables -- see
            :func:`find_missing_analysis_dates`).

    Returns:
        New list containing only rows whose date is missing from the table.
        Returns an empty list if ``rows`` is empty.
    """
    if not rows:
        return []
    # Whole-column extraction (C-level map, no per-element dict access)
    source_dates = set(map(itemgetter(date_key), rows))
    # Local scope to avoid pulling in the existing-key tuples when we
    # only care about date-level missingness. Scoping by sec_type ensures
    # that a date populated for one sec_type does not mask the same date
    # being missing for another sec_type (the global check bug). The
    # probe is bounded to the rows' own candidate dates (the subtraction
    # can only miss among them) and seeks them one by one
    # (_existing_dates_async) — this runs per written chunk per sec_type,
    # and each call used to re-read the whole target table
    # (monitor.sql_audit: the 164s DISTINCT-date family).
    if sec_type is not None:
        existing_dates = await _existing_dates_async(
            conn, table, date_key, sec_type,
            [d for d in source_dates if d is not None],
        )
        missing = source_dates - existing_dates
    else:
        missing = await find_missing_dates(conn, table, source_dates)
    return [r for r in rows if r[date_key] in missing]


async def filter_frame_to_missing_dates_async(
    conn,
    table: str,
    df,
    date_key: str = "date",
    *,
    sec_type: Optional[str] = None,
):
    """DataFrame-flavored :func:`filter_rows_to_missing_dates_async`.

    Same contract (per-sec_type skip-filter of dates already present in
    ``table``) but operates on a DataFrame and returns the filtered
    DataFrame — no per-row dicts. The ``date`` column must be
    datetime64[ns] (the pipeline's native dtype); the ``isin`` on a
    datetime64[ns] host array hits the GPU hash join under cudf.pandas.

    Args:
        conn: asyncpg connection.
        table: target analysis table (schema-qualified).
        df: DataFrame to filter (must carry ``date_key`` and, when the
            per-sec_type scoping is used, only rows of one ``sec_type``).
        date_key: column holding the date value (default ``"date"``).
        sec_type: scope the existing-date query to this sec_type value.

    Returns:
        New DataFrame containing only rows whose date is missing from
        the table (empty frame when ``df`` is empty or everything is
        already present).
    """
    if df is None or len(df) == 0:
        return df
    import numpy as np
    import pandas as pd

    from _common.df_utils import host_array

    if sec_type is not None:
        # Probe bounded to the frame's own candidate dates (the anti-join
        # below can only keep a date among them), seeked one by one
        # (_existing_dates_async) — this runs per written chunk.
        # numpy datetime64 -> python datetime.date (asyncpg binds a
        # date[]; a timestamp[] compare would defeat the (sec_type, date)
        # index and cast the column).
        candidates = sorted({
            d.date() if isinstance(d, datetime.datetime) else d
            for d in df[date_key].dropna().to_numpy().tolist()
        })
        existing_dates = await _existing_dates_async(
            conn, table, date_key, sec_type, candidates,
        )
    else:
        existing_rows = await conn.fetch(
            f'SELECT DISTINCT "{date_key}" FROM {table}'
        )
        existing_dates = {
            d for d in map(itemgetter(date_key), existing_rows)
            if d is not None
        }
    if not existing_dates:
        return df
    # Host datetime64[ns] anti-join — vectorized, no per-row Python.
    missing_arr = np.array(sorted(existing_dates), dtype="datetime64[ns]")
    dates_host = host_array(df[date_key].to_numpy()).astype("datetime64[ns]")
    mask = ~np.isin(dates_host, missing_arr)
    return df[pd.Series(mask, index=df.index)]


# ============================================================================
# Recent-data pre-filter -- used by analyze_* scripts to skip stale securities
# ============================================================================
# A security (ETF / index / stock) whose latest data point is older than the
# cutoff date has had no market activity in the recent trading window and is
# excluded from the analysis universe entirely (all its historical rows are
# skipped). This drops delisted / suspended / never-traded codes so the
# analysis only recomputes for the active universe.
RECENT_TRADING_DAYS = 22


async def fetch_codes_with_recent_data_async(
    conn,
    table_name: str,
    *,
    n_trading_days: int = RECENT_TRADING_DAYS,
    ref_date: Optional[datetime.date] = None,
    date_column: str = "date",
    code_column: str = "code",
) -> "Set[str]":
    """Return the set of codes in ``table_name`` that have at least one row
    whose ``date_column`` value falls within the last ``n_trading_days``
    trading days (the window ends at the most recent trading day on or
    before ``ref_date``, default today).

    Used by analyze_* scripts as a pre-filter: a code whose MAX(date) is
    older than the cutoff (i.e. NO row in the recent window) is treated as
    stale (delisted / suspended / never-traded) and excluded from the
    analysis universe. The returned set is intersected with whatever
    subject/benchmark candidate list the caller already has.

    Args:
        conn: asyncpg connection.
        table_name: identity-style table, optionally schema-qualified
            (e.g. "stats.etf_identity", "stats.index_identity"). Must have
            a ``date_column`` (default "date") and a ``code_column``
            (default "code").
        n_trading_days: window width in trading days (default 22 ~ one
            trading month).
        ref_date: reference "today" for the cutoff (default: real today).
        date_column / code_column: column name overrides.

    Returns:
        Set of code strings (e.g. {"510050.SS", "159915.SZ"}) with at
        least one row in the recent window. Empty set if the table is empty
        or has no recent rows.
    """
    cutoff = recent_trading_day_cutoff(n_trading_days, ref_date)
    schema, table = _parse_table_name(table_name)
    from_clause = f'"{schema}"."{table}"' if schema else f'"{table}"'
    query = (
        f'SELECT "{code_column}" FROM {from_clause} '
        f'WHERE "{date_column}" >= $1 '
        f'GROUP BY "{code_column}"'
    )
    rows = await conn.fetch(query, cutoff)
    return {c for c in map(itemgetter(code_column), rows) if c is not None}
