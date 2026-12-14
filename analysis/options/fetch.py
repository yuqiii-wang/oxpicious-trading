"""Async DB fetch primitives for analysis.options.

Loads per-(date, contract_code) option rows with the fields needed for
the rolling skewness computation and the OI stats computation,
plus incremental missing-row detection for both target tables.

Open expiry handling: for each (option_type, underlying_code), the mean
of all expiry dates is computed. Contract rows where expiry_date >
dataset_max_date (still open/not matured) get their expiry_date replaced
with this mean. This collapses all open expiry groups into a single
representative group. EXCEPTION: options_oi_stats is the dedicated
per-REAL-expiry table (fetch_missing_oi_groups / compute_options_oi_stats
work on raw expiry dates, no collapse) — see 16_options.sql for why.

B-A4 / B-A2 conventions:
  - dates stay ``datetime64`` from fetch through compute (cuDF-native
    groupby/sort/compare); python ``date`` objects are materialized ONCE
    per column via :func:`_common.df_utils.to_py_dates` only at the
    tuple-return boundary (PK detection) — never ``.dt.date``.
  - the open-expiry collapse is the shared vectorized
    :func:`analysis.options.compute._shared._apply_open_expiry_collapse`
    (merge + ``where``), not a per-row ``apply``.
  - missing-PK detection is a vectorized anti-join
    (``merge(..., indicator=True)``), not ``iterrows``.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.build_commons import rec_cols
from _common.df_utils import epoch_col_to_dt64, host_array
from _common.sql_views import frag, render_sql_view
from analysis.options.compute._shared import _apply_open_expiry_collapse
from analysis.options.config import (
    SKEWNESS_TABLE_NAME,
    EXPIRY_IDENTITY_TABLE,
    WALLS_TABLE_NAME,
    IV_SKEW_TABLE_NAME,
    OI_TABLE_NAME,
    VOL_INDEX_STATS_TABLE_NAME,
    STRIKE_OI_GEX_TABLE_NAME,
    WALL_GEX_STATS_TABLE_NAME,
)

# PK columns shared by the expiry-group tables.
_PK_COLUMNS = ["date", "option_type", "underlying_code", "expiry_date"]

# Map sec_type filter to underlying_target_type column values.
# sec_type='index' -> underlying_target_type IN ('INDEX')
_SEC_TYPE_MAP = {
    "index": "INDEX",
    "etf": "ETF",
}

def _sec_type_where(sec_type: str | None) -> str:
    """Return SQL WHERE clause fragment for sec_type filtering."""
    if sec_type is None:
        return ""
    target = _SEC_TYPE_MAP.get(sec_type.lower())
    if target is None:
        return ""
    return f"AND t.underlying_target_type = '{target}'"


def _records_frame(rows, columns: list[str]) -> pd.DataFrame:
    """Build a DataFrame from asyncpg records via ``rec_cols``.

    One positional-unpack pass over the rows (repo convention from
    ``_common.build_commons``) instead of a per-row ``dict(r)`` for
    multi-million-row fetches. ``columns`` re-orders/selects by name
    (keys follow the SELECT order).
    """
    return pd.DataFrame(rec_cols(rows), columns=columns)


# ---- Settled sessions (the write gate) -------------------------------------

async def fetch_settled_sessions(conn) -> set:
    """Every (underlying_code, date) session holding a settled contract.

    Returns a set of (underlying_code, datetime.date) tuples — the key
    shape ``_pk_mask_host`` probes against a frame's (underlying_code,
    date) columns. The module's write gate drops result rows of sessions
    absent here (a pre-close "skeleton" session: terms / strike / OI
    before the EOD data lands). Rides the WRITE connection — stats may
    have been refreshed earlier in the same run.

    Args:
        conn: async DB connection.
    """
    view = render_sql_view("analysis/options/fetch/settled_sessions")
    rows = await conn.fetch(view.sql, *view.params)
    return {tuple(r) for r in rows}


# ---- Skewness stats fetchers -----------------------------------------------

SKEWNESS_FETCH_COLUMNS = [
    "date", "contract_code", "option_type", "underlying_code",
    "expiry_date", "strike_price", "underlying_close", "open_interest",
]

# For skewness stats, we need ALL contracts (including expired) for
# full rolling history. Filter: strike > 0, underlying_close > 0 only.
_SKEWNESS_VALID_WHERE = """
    k.strike_price > 0
    AND s.underlying_close > 0
"""


async def fetch_options_skewness_rows(conn, sec_type: str | None = None) -> pd.DataFrame:
    """Fetch all valid option contract rows for the skewness computation.

    Returns a DataFrame with columns:
        date, contract_code, option_type, underlying_code, expiry_date,
        strike_price, underlying_close, open_interest

    Returns raw contract-level data; compute.py aggregates to expiry-group
    level (OI-weighted mean moneyness) before rolling calculations.
    Dates stay datetime64 (compute boundary); conversion to python dates
    happens only at the DB-write boundary.

    Args:
        conn: async DB connection.
        sec_type: Optional filter ('index' or 'etf') on underlying_target_type.
    """
    sec_filter = _sec_type_where(sec_type)
    # skewness_rows view (sec_filter = the optional venue fragment).
    view = render_sql_view(
        "analysis/options/fetch/skewness_rows", sec_filter=frag(sec_filter),
    )
    rows = await conn.fetch(view.sql, *view.params)
    if not rows:
        return pd.DataFrame(columns=SKEWNESS_FETCH_COLUMNS)

    df = _records_frame(rows, SKEWNESS_FETCH_COLUMNS)
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    df["expiry_date"] = epoch_col_to_dt64(
        df["expiry_date"], index=df.index)
    # Numeric columns: the rec_cols object arrays hold python floats +
    # None (open_interest is nullable) — an object-dtype column trips
    # cudf's "Cannot convert a floating of object type" on every later
    # groupby/getitem/notna. One native to_numeric per column.
    for c in ("strike_price", "underlying_close", "open_interest"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def _missing_pk_tuples(
    collapsed: pd.DataFrame,
    existing_rows,
    pk_columns: list[str],
) -> list[tuple]:
    """Vectorized missing-PK detection via anti-join.

    Args:
        collapsed: DataFrame with the candidate PK rows (datetime64
            date columns).
        existing_rows: asyncpg records of the existing PK rows (or []).
        pk_columns: PK column names.

    Returns:
        List of PK tuples (python ``date`` objects in the date columns)
        present in ``collapsed`` but not among ``existing_rows``.
    """
    date_cols = [
        c for c in pk_columns if c in ("date", "expiry_date", "expiry_month")
    ]
    if existing_rows:
        existing = _records_frame(existing_rows, pk_columns)
        for c in date_cols:
            # Existing PK rows come from tables whose date columns are
            # still DATE — select them with extract(epoch)::float8 (see
            # the fetchers) so both anti-join sides share the same
            # datetime64[us] unit.
            existing[c] = epoch_col_to_dt64(existing[c],
                                            index=existing.index)
        merged = collapsed.merge(
            # marker-column anti-join (not indicator=True — cuDF lacks
            # the indicator kwarg and logs a NotImplementedError per
            # call): a 1-marker on the right side; left rows with no
            # match carry NaN.
            existing[pk_columns].drop_duplicates().assign(_hit=np.int8(1)),
            on=pk_columns, how="left",
        )
        missing = merged.loc[merged["_hit"].isna(), pk_columns].copy()
    else:
        missing = collapsed[pk_columns].copy()

    # Host-pure tuple materialization: ONE numpy transfer per column,
    # date columns -> python date objects (the to_py_dates convention
    # without the object-column __setitem__ fallback on the frame).
    cols = []
    for c in pk_columns:
        arr = host_array(missing[c].to_numpy())
        if c in date_cols and arr.dtype.kind == "M":
            arr = arr.astype("datetime64[D]").astype(object)
        cols.append(arr.tolist())
    return list(zip(*cols))


async def fetch_missing_skewness_groups(
    conn,
    sec_type: str | None = None,
    table_name: str = SKEWNESS_TABLE_NAME,
    skew_type: str | None = None,
    read_conn=None,
) -> list:
    """Fetch (date, option_type, underlying_code, expiry_date) tuples
    missing from the target stats table (skewness or OI).

    Applies open expiry collapse before detection so that open expiry
    groups are correctly identified by their mean expiry_date.

    Returns list of (date, option_type, underlying_code, expiry_date) tuples
    that need computation.

    Args:
        conn: async DB connection (the write conn — carries the own-target
            existing-PK probe below).
        sec_type: Optional filter ('index' or 'etf') on underlying_target_type.
        table_name: Target table checked for missing PKs (defaults to the
            skewness table; the OI pipeline passes its own table).
        skew_type: Optional skew_type filter on the target table's existing
            rows (options_skewness_stats separates data sources by
            skew_type: 'oi_moneyness' / 'iv_smile'). Only used when the
            target table has that column.
        read_conn: the caller's lag-gated read conn — the SOURCE probe
            (stats.options_*) rides it when passed; None = conn.
    """
    sec_filter = _sec_type_where(sec_type)
    sql = f"""
        SELECT DISTINCT extract(epoch from t.date)::float8 AS date,
               t.option_type, t.underlying_code,
               extract(epoch from t.expiry_date)::float8 AS expiry_date
        FROM stats.options_terms t
        JOIN stats.options_strike k
          ON k.date = t.date AND k.contract_code = t.contract_code
        JOIN stats.options_settlement s
          ON s.date = t.date AND s.contract_code = t.contract_code
        JOIN stats.options_volume_oi v
          ON v.date = t.date AND v.contract_code = t.contract_code
        WHERE {_SKEWNESS_VALID_WHERE}
          {sec_filter}
        ORDER BY date, option_type, underlying_code, expiry_date
    """
    # SOURCE probe — lag-gated read conn when passed (the module
    # convention: read_conn carries the SRC reads).
    rows = await (read_conn or conn).fetch(sql)
    if not rows:
        return []

    df = _records_frame(rows, _PK_COLUMNS)
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    df["expiry_date"] = epoch_col_to_dt64(
        df["expiry_date"], index=df.index)

    # Vectorized open expiry collapse + unique PK rows
    collapsed = _apply_open_expiry_collapse(df)[_PK_COLUMNS].drop_duplicates()

    existing_pks: list = []
    try:
        type_filter = ""
        if skew_type is not None:
            type_filter = " WHERE skew_type = $1"
        existing_pks = await conn.fetch(
            f"SELECT extract(epoch from date)::float8 AS date, "
            f"option_type, underlying_code, "
            f"extract(epoch from expiry_date)::float8 AS expiry_date "
            f"FROM {table_name}{type_filter}",
            *( [skew_type] if skew_type is not None else [] ),
        )
    except Exception:
        pass

    return _missing_pk_tuples(collapsed, existing_pks, _PK_COLUMNS)


async def fetch_expiry_identity_rows(conn, sec_type: str | None = None) -> list:
    """Fetch distinct (date, option_type, underlying_code, expiry_date) tuples
    for populating analysis.options_expiry_identity.

    Applies open expiry collapse: for each (option_type, underlying_code),
    computes the mean of all expiry dates. Rows with expiry_date >
    dataset_max_date get their expiry_date replaced with this mean.

    Args:
        conn: async DB connection.
        sec_type: Optional filter ('index' or 'etf') on underlying_target_type.
    """
    sec_filter = _sec_type_where(sec_type)
    # expiry_identity_rows view — pipeline 0's source pull.
    view = render_sql_view(
        "analysis/options/fetch/expiry_identity_rows",
        sec_filter=frag(sec_filter),
    )
    rows = await conn.fetch(view.sql, *view.params)
    if not rows:
        return []

    df = _records_frame(rows, _PK_COLUMNS)
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    df["expiry_date"] = epoch_col_to_dt64(
        df["expiry_date"], index=df.index)

    # Vectorized open expiry collapse + unique PK rows
    collapsed = _apply_open_expiry_collapse(df)[_PK_COLUMNS].drop_duplicates()

    # Host-pure tuple materialization (ONE numpy transfer per column;
    # date columns -> python date objects — the to_py_dates convention
    # without the object-column __setitem__ fallback on the frame).
    vals = {}
    for c in _PK_COLUMNS:
        arr = host_array(collapsed[c].to_numpy())
        if c in ("date", "expiry_date"):
            arr = arr.astype("datetime64[D]").astype(object)
        vals[c] = arr.tolist()
    return list(zip(
        vals["date"], vals["option_type"], vals["underlying_code"],
        vals["expiry_date"],
    ))


# ---- OI stats fetchers ---------------------------------------------------

OI_FETCH_COLUMNS = [
    "date", "contract_code", "option_type", "underlying_code",
    "expiry_date", "open_interest", "underlying_close",
]


async def fetch_oi_rows(conn, sec_type: str | None = None) -> pd.DataFrame:
    """Fetch all valid option contract rows for the OI stats computation.

    Returns a DataFrame with columns:
        date, contract_code, option_type, underlying_code,
        expiry_date, open_interest, underlying_close

    Dates stay datetime64 (compute boundary).

    Args:
        conn: async DB connection.
        sec_type: Optional filter ('index' or 'etf') on underlying_target_type.
    """
    sec_filter = _sec_type_where(sec_type)
    # oi_rows view — per-expiry OI stats compute input.
    view = render_sql_view(
        "analysis/options/fetch/oi_rows", sec_filter=frag(sec_filter),
    )
    rows = await conn.fetch(view.sql, *view.params)
    if not rows:
        return pd.DataFrame(columns=OI_FETCH_COLUMNS)

    df = _records_frame(rows, OI_FETCH_COLUMNS)
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    df["expiry_date"] = epoch_col_to_dt64(
        df["expiry_date"], index=df.index)
    return df


async def fetch_missing_oi_groups(
    conn,
    sec_type: str | None = None,
    read_conn=None,
) -> list:
    """Fetch (date, option_type, underlying_code, expiry_date) tuples
    missing from analysis.options_oi_stats.

    NO open expiry collapse — options_oi_stats is the dedicated
    per-REAL-expiry table (its rows are keyed by the real contract expiry
    date, not the collapsed open-group convention), so candidates are the
    raw distinct source tuples and existing rows are matched as-is.

    Args:
        conn: async DB connection (the write conn — carries the own-target
            existing-PK probe below).
        sec_type: Optional filter ('index' or 'etf') on underlying_target_type.
        read_conn: the caller's lag-gated read conn — the SOURCE probe
            (stats.options_*) rides it when passed; None = conn.
    """
    sec_filter = _sec_type_where(sec_type)
    sql = f"""
        SELECT DISTINCT extract(epoch from t.date)::float8 AS date,
               t.option_type, t.underlying_code,
               extract(epoch from t.expiry_date)::float8 AS expiry_date
        FROM stats.options_terms t
        JOIN stats.options_strike k
          ON k.date = t.date AND k.contract_code = t.contract_code
        JOIN stats.options_settlement s
          ON s.date = t.date AND s.contract_code = t.contract_code
        JOIN stats.options_volume_oi v
          ON v.date = t.date AND v.contract_code = t.contract_code
        WHERE {_SKEWNESS_VALID_WHERE}
          {sec_filter}
        ORDER BY date, option_type, underlying_code, expiry_date
    """
    # SOURCE probe — lag-gated read conn when passed (the module
    # convention: read_conn carries the SRC reads).
    rows = await (read_conn or conn).fetch(sql)
    if not rows:
        return []

    df = _records_frame(rows, _PK_COLUMNS)
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    df["expiry_date"] = epoch_col_to_dt64(
        df["expiry_date"], index=df.index)

    candidates = df[_PK_COLUMNS].drop_duplicates()

    existing_pks: list = []
    try:
        existing_pks = await conn.fetch(
            f"SELECT extract(epoch from date)::float8 AS date, "
            f"option_type, underlying_code, "
            f"extract(epoch from expiry_date)::float8 AS expiry_date "
            f"FROM {OI_TABLE_NAME}"
        )
    except Exception:
        pass

    return _missing_pk_tuples(candidates, existing_pks, _PK_COLUMNS)


# ---- Options IV skew fetchers ---------------------------------------------

IV_SKEW_FETCH_COLUMNS = [
    "date", "contract_code", "option_type", "underlying_code",
    "expiry_date", "strike_price", "underlying_close", "open_interest",
    "implied_vol", "delta", "theta", "gamma", "vega", "rho",
]

# Valid IV range for premium-calibrated implied vol (frontend convention:
# 0 < IV < 5 as a fraction, i.e. 0-500 vol points).
_IV_SKEW_VALID_WHERE = """
    k.strike_price > 0
    AND s.underlying_close > 0
    AND g.implied_vol > 0
    AND g.implied_vol < 5
    AND g.delta IS NOT NULL
"""


async def fetch_iv_skew_rows(conn, sec_type: str | None = None) -> pd.DataFrame:
    """Fetch contract rows with valid IV + delta for the IV skew
    computation, carrying ALL greeks (delta/theta/gamma/vega/rho) for the
    greek skew pipeline.

    Returns a DataFrame with columns:
        date, contract_code, option_type, underlying_code, expiry_date,
        strike_price, underlying_close, open_interest, implied_vol,
        delta, theta, gamma, vega, rho

    Dates stay datetime64 (compute boundary).

    Args:
        conn: async DB connection.
        sec_type: Optional filter ('index' or 'etf') on underlying_target_type.
    """
    sec_filter = _sec_type_where(sec_type)
    # iv_skew_rows view — IV/greek skew + bands-IV compute input.
    view = render_sql_view(
        "analysis/options/fetch/iv_skew_rows", sec_filter=frag(sec_filter),
    )
    rows = await conn.fetch(view.sql, *view.params)
    if not rows:
        return pd.DataFrame(columns=IV_SKEW_FETCH_COLUMNS)

    df = _records_frame(rows, IV_SKEW_FETCH_COLUMNS)
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    df["expiry_date"] = epoch_col_to_dt64(
        df["expiry_date"], index=df.index)
    return df


async def fetch_missing_iv_skew_groups(
    conn,
    sec_type: str | None = None,
    table_name: str = IV_SKEW_TABLE_NAME,
    skew_type: str | None = None,
    read_conn=None,
) -> list:
    """Fetch (date, option_type, underlying_code, expiry_date) tuples
    missing from the IV skew stats table.

    Applies open expiry collapse before detection so that open expiry
    groups are correctly identified by their mean expiry_date.

    Returns list of (date, option_type, underlying_code, expiry_date) tuples
    that need computation.

    Args:
        conn: async DB connection.
        sec_type: Optional filter ('index' or 'etf') on underlying_target_type.
        table_name: Target table checked for missing PKs (defaults to the
            IV skew table; the iv_smile corr pipeline passes the skewness
            stats table).
        skew_type: Optional skew_type filter on the target table's existing
            rows (used when table_name is options_skewness_stats, which
            separates data sources by skew_type).
        read_conn: the caller's lag-gated read conn — the SOURCE probe
            (stats.options_*) rides it when passed; None = conn.
    """
    sec_filter = _sec_type_where(sec_type)
    sql = f"""
        SELECT DISTINCT extract(epoch from t.date)::float8 AS date,
               t.option_type, t.underlying_code,
               extract(epoch from t.expiry_date)::float8 AS expiry_date
        FROM stats.options_terms t
        JOIN stats.options_strike k
          ON k.date = t.date AND k.contract_code = t.contract_code
        JOIN stats.options_settlement s
          ON s.date = t.date AND s.contract_code = t.contract_code
        JOIN stats.options_volume_oi v
          ON v.date = t.date AND v.contract_code = t.contract_code
        JOIN stats.options_greeks g
          ON g.date = t.date AND g.contract_code = t.contract_code
        WHERE {_IV_SKEW_VALID_WHERE}
          {sec_filter}
        ORDER BY date, option_type, underlying_code, expiry_date
    """
    # SOURCE probe — lag-gated read conn when passed (the module
    # convention: read_conn carries the SRC reads).
    rows = await (read_conn or conn).fetch(sql)
    if not rows:
        return []

    df = _records_frame(rows, _PK_COLUMNS)
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    df["expiry_date"] = epoch_col_to_dt64(
        df["expiry_date"], index=df.index)

    collapsed = _apply_open_expiry_collapse(df)[_PK_COLUMNS].drop_duplicates()

    existing_pks: list = []
    try:
        type_filter = ""
        if skew_type is not None:
            type_filter = " WHERE skew_type = $1"
        existing_pks = await conn.fetch(
            f"SELECT extract(epoch from date)::float8 AS date, "
            f"option_type, underlying_code, "
            f"extract(epoch from expiry_date)::float8 AS expiry_date "
            f"FROM {table_name}{type_filter}",
            *( [skew_type] if skew_type is not None else [] ),
        )
    except Exception:
        pass

    return _missing_pk_tuples(collapsed, existing_pks, _PK_COLUMNS)


# ---- Volatility index fetchers ----------------------------------------------

VOL_INDEX_FETCH_COLUMNS = [
    "date", "option_type", "underlying_code", "underlying_target_type",
    "expiry_date", "days_to_expiry",
    "strike_price", "underlying_close", "settle",
]

# Model-free variance replication prices the OTM strip off raw settlement
# quotes only — no IV/delta calibration involved (K, S, Q > 0 suffice).
_VOL_INDEX_VALID_WHERE = """
    k.strike_price > 0
    AND s.underlying_close > 0
    AND s.settle > 0
    AND t.days_to_expiry > 0
"""


async def fetch_vol_index_rows(conn, sec_type: str | None = None) -> pd.DataFrame:
    """Fetch valid option contract rows for the vol-index computation.

    Returns a DataFrame with columns:
        date, option_type, underlying_code, underlying_target_type,
        expiry_date, days_to_expiry, strike_price, underlying_close, settle

    ``underlying_target_type`` resolves the venue unit convention (CFFEX
    index quotes are native points; SZSE ETF quotes are x1000 strike /
    underlying with settle already yuan per share — scaled in
    compute/vix.py).

    Args:
        conn: async DB connection.
        sec_type: Optional filter ('index' or 'etf') on underlying_target_type.
    """
    sec_filter = _sec_type_where(sec_type)
    # vol_index_rows view — raw-settlement basis for the CBOE-style
    # model-free vol index.
    view = render_sql_view(
        "analysis/options/fetch/vol_index_rows",
        sec_filter=frag(sec_filter),
    )
    rows = await conn.fetch(view.sql, *view.params)
    if not rows:
        return pd.DataFrame(columns=VOL_INDEX_FETCH_COLUMNS)

    df = _records_frame(
        rows,
        ["date", "contract_code", "option_type", "underlying_code",
         "underlying_target_type", "expiry_date", "days_to_expiry",
         "strike_price", "underlying_close", "settle"],
    )
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    df["expiry_date"] = epoch_col_to_dt64(
        df["expiry_date"], index=df.index)
    return df


async def fetch_missing_vol_index_dates(
    conn,
    sec_type: str | None = None,
    read_conn=None,
) -> list:
    """Fetch (underlying_code, date) pairs missing from options_vol_index.

    Date-granular (no expiry dimension, no open-expiry collapse): a date is
    computable whenever any valid contract row exists for the underlying.

    Args:
        conn: async DB connection (the write conn — carries the own-target
            existing-PK probe below).
        sec_type: Optional filter ('index' or 'etf') on underlying_target_type.
        read_conn: the caller's lag-gated read conn — the SOURCE probe
            (stats.options_*) rides it when passed; None = conn.
    """
    from analysis.options.config import (
        VOL_INDEX_PK_COLUMNS,
        VOL_INDEX_TABLE_NAME,
    )

    sec_filter = _sec_type_where(sec_type)
    sql = f"""
        SELECT DISTINCT t.underlying_code,
               extract(epoch from t.date)::float8 AS date
        FROM stats.options_terms t
        JOIN stats.options_strike k
          ON k.date = t.date AND k.contract_code = t.contract_code
        JOIN stats.options_settlement s
          ON s.date = t.date AND s.contract_code = t.contract_code
        WHERE {_VOL_INDEX_VALID_WHERE}
          {sec_filter}
        ORDER BY t.underlying_code, date
    """
    # SOURCE probe — lag-gated read conn when passed (the module
    # convention: read_conn carries the SRC reads).
    rows = await (read_conn or conn).fetch(sql)
    if not rows:
        return []

    df = _records_frame(rows, VOL_INDEX_PK_COLUMNS)
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    candidates = df[VOL_INDEX_PK_COLUMNS].drop_duplicates()

    existing_pks: list = []
    try:
        existing_pks = await conn.fetch(
            f"SELECT underlying_code, "
            f"extract(epoch from date)::float8 AS date "
            f"FROM {VOL_INDEX_TABLE_NAME}"
        )
    except Exception:
        pass

    return _missing_pk_tuples(candidates, existing_pks, VOL_INDEX_PK_COLUMNS)


# ---- Options bands fetchers -----------------------------------------------

async def fetch_missing_bands_dates(
    conn,
    sec_type: str | None = None,
    read_conn=None,
) -> list:
    """Fetch (underlying_code, date) pairs missing from options_bands.

    Date-granular (no expiry dimension, no open-expiry collapse): a date
    is computable whenever any valid contract row (strike + settlement
    close) exists for the underlying — the same candidate basis as the
    walls pipeline.

    Args:
        conn: async DB connection (the write conn — carries the own-target
            existing-PK probe below).
        sec_type: Optional filter ('index' or 'etf') on underlying_target_type.
        read_conn: the caller's lag-gated read conn — the SOURCE probe
            (stats.options_*) rides it when passed; None = conn.
    """
    from analysis.options.config import (
        BANDS_PK_COLUMNS,
        BANDS_TABLE_NAME,
    )

    sec_filter = _sec_type_where(sec_type)
    sql = f"""
        SELECT DISTINCT t.underlying_code,
               extract(epoch from t.date)::float8 AS date
        FROM stats.options_terms t
        JOIN stats.options_strike k
          ON k.date = t.date AND k.contract_code = t.contract_code
        JOIN stats.options_settlement s
          ON s.date = t.date AND s.contract_code = t.contract_code
        WHERE {_SKEWNESS_VALID_WHERE}
          {sec_filter}
        ORDER BY t.underlying_code, date
    """
    # SOURCE probe — lag-gated read conn when passed (the module
    # convention: read_conn carries the SRC reads).
    rows = await (read_conn or conn).fetch(sql)
    if not rows:
        return []

    df = _records_frame(rows, BANDS_PK_COLUMNS)
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    candidates = df[BANDS_PK_COLUMNS].drop_duplicates()

    existing_pks: list = []
    try:
        existing_pks = await conn.fetch(
            f"SELECT underlying_code, "
            f"extract(epoch from date)::float8 AS date "
            f"FROM {BANDS_TABLE_NAME}"
        )
    except Exception:
        pass

    return _missing_pk_tuples(candidates, existing_pks, BANDS_PK_COLUMNS)


# ---- Options walls fetchers -----------------------------------------------

WALLS_FETCH_COLUMNS = [
    "date", "contract_code", "option_type", "underlying_code",
    "expiry_date", "strike_price", "open_interest", "underlying_close",
]


async def fetch_options_walls_rows(conn, sec_type: str | None = None) -> pd.DataFrame:
    """Fetch all valid option contract rows for the walls computation.

    Returns a DataFrame with columns:
        date, contract_code, option_type, underlying_code,
        expiry_date, strike_price, open_interest, underlying_close

    ``underlying_close`` (LEFT JOIN — NULL when settlement is missing)
    is required by the zone wall pipeline (gap / BREACHED state).

    Dates stay datetime64 (compute boundary).

    Args:
        conn: async DB connection.
        sec_type: Optional filter ('index' or 'etf') on underlying_target_type.
    """
    sec_filter = _sec_type_where(sec_type)
    # walls_rows view — strike/OI/underlying_close basis for the zone
    # wall compute.
    view = render_sql_view(
        "analysis/options/fetch/walls_rows", sec_filter=frag(sec_filter),
    )
    rows = await conn.fetch(view.sql, *view.params)
    if not rows:
        return pd.DataFrame(columns=WALLS_FETCH_COLUMNS)

    df = _records_frame(rows, WALLS_FETCH_COLUMNS)
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    df["expiry_date"] = epoch_col_to_dt64(
        df["expiry_date"], index=df.index)
    return df


# ---- Computed zone walls (bands exit-quality context) -----------------------

ZONE_ROWS_FETCH_COLUMNS = [
    "date", "underlying_code", "option_type", "wall_low", "wall_high",
    "wall_oi", "mass_share", "state", "strength_score",
]


async def fetch_computed_zone_rows(
    conn, sec_type: str | None = None,
) -> pd.DataFrame:
    """Fetch the computed wall_type='zone' rows from
    analysis.options_walls for the bands exit-quality context.

    The bands step ranks these into the chain-dominant wall per (date,
    side) — the strength pick the Options Trend OI Bands chart overlays
    per cohort — and uses the PRIOR session's edges/state as the
    insurance floor/cap behind wall_side_broken / wall_state_prior.
    Reads the table the walls pipeline step wrote earlier in the same
    run (--force) or a previous run (incremental), so both modes see
    fresh zone rows.

    Dates stay datetime64 (compute boundary).

    Args:
        conn: async DB connection.
        sec_type: Optional filter ('index' or 'etf') on underlying_target_type.
    """
    sec_filter = _sec_type_where(sec_type)
    # computed_zone_rows view — the walls step's zone rows scoped to
    # codes with live option terms (bands exit-quality context).
    view = render_sql_view(
        "analysis/options/fetch/computed_zone_rows",
        sec_filter=frag(sec_filter),
    )
    rows = await conn.fetch(view.sql, *view.params)
    if not rows:
        return pd.DataFrame(columns=ZONE_ROWS_FETCH_COLUMNS)

    df = _records_frame(rows, ZONE_ROWS_FETCH_COLUMNS)
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    return df


async def fetch_missing_walls_groups(
    conn,
    sec_type: str | None = None,
    read_conn=None,
) -> list:
    """Fetch (date, option_type, underlying_code, expiry_date, wall_type)
    tuples missing from analysis.options_walls.

    Returns list of tuples that need computation. Each expiry group needs
    the zone wall for both option types (CALL/PUT).

    Args:
        conn: async DB connection (the write conn — carries the own-target
            existing-PK probe below).
        sec_type: Optional filter ('index' or 'etf') on underlying_target_type.
        read_conn: the caller's lag-gated read conn — the SOURCE probe
            (stats.options_*) rides it when passed; None = conn.
    """
    sec_filter = _sec_type_where(sec_type)
    sql = f"""
        SELECT DISTINCT extract(epoch from t.date)::float8 AS date,
               t.option_type, t.underlying_code,
               extract(epoch from t.expiry_date)::float8 AS expiry_date
        FROM stats.options_terms t
        JOIN stats.options_strike k
          ON k.date = t.date AND k.contract_code = t.contract_code
        JOIN stats.options_volume_oi v
          ON v.date = t.date AND v.contract_code = t.contract_code
        WHERE k.strike_price > 0
          {sec_filter}
        ORDER BY date, option_type, underlying_code, expiry_date
    """
    # SOURCE probe — lag-gated read conn when passed (the module
    # convention: read_conn carries the SRC reads).
    rows = await (read_conn or conn).fetch(sql)
    if not rows:
        return []

    df = _records_frame(rows, _PK_COLUMNS)
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    df["expiry_date"] = epoch_col_to_dt64(
        df["expiry_date"], index=df.index)

    collapsed = _apply_open_expiry_collapse(df)[_PK_COLUMNS].drop_duplicates()

    existing_pks: list = []
    try:
        existing_pks = await conn.fetch(
            f"SELECT extract(epoch from date)::float8 AS date, "
            f"option_type, underlying_code, "
            f"extract(epoch from expiry_date)::float8 AS expiry_date, "
            f"wall_type "
            f"FROM {WALLS_TABLE_NAME}"
        )
    except Exception:
        pass

    # Each expiry group needs the zone wall per option type: duplicate the
    # candidate PK frame per wall type (vectorized), THEN anti-join on
    # the full 5-column PK so a group missing only one wall type is
    # detected per type.
    from analysis.options.config import WALL_TYPES
    candidates = pd.concat(
        [collapsed.assign(wall_type=wt) for wt in WALL_TYPES],
        ignore_index=True,
    )
    return _missing_pk_tuples(
        candidates, existing_pks, _PK_COLUMNS + ["wall_type"],
    )


# ---- Moneyness series fetchers ----------------------------------------------
# Source basis replicates the former LIVE api SQL exactly: ALL terms rows
# LEFT-joined to strike/settlement/greeks/volume_oi (NULL-tolerant — the
# valid/active filters are applied in compute, not in the fetch).

MONEYNESS_FETCH_COLUMNS = [
    "date", "contract_code", "option_type", "underlying_code",
    "expiry_date", "strike_price", "underlying_close", "open_interest",
    "implied_vol",
]


async def fetch_moneyness_rows(conn, sec_type: str | None = None) -> pd.DataFrame:
    """Fetch ALL in-scope option contract rows for the materialized
    moneyness series (LEFT-join basis — rows missing strike/settlement/
    greeks/volume_oi keep NULL columns and still count toward day-spot
    coverage and n_valid, exactly like the former live SQL's ``scoped`` CTE).

    Returns a DataFrame with columns:
        date, contract_code, option_type, underlying_code, expiry_date,
        strike_price, underlying_close, open_interest, implied_vol

    Dates stay datetime64 (compute boundary).
    """
    sec_filter = _sec_type_where(sec_type)
    # moneyness_rows view — LEFT-join basis (NULL-tolerant), exactly the
    # former live SQL's scoped CTE.
    view = render_sql_view(
        "analysis/options/fetch/moneyness_rows",
        sec_filter=frag(sec_filter),
    )
    rows = await conn.fetch(view.sql, *view.params)
    if not rows:
        return pd.DataFrame(columns=MONEYNESS_FETCH_COLUMNS)

    df = _records_frame(rows, MONEYNESS_FETCH_COLUMNS)
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    df["expiry_date"] = epoch_col_to_dt64(
        df["expiry_date"], index=df.index)
    return df


async def fetch_missing_moneyness_groups(
    conn,
    sec_type: str | None = None,
    read_conn=None,
) -> list:
    """Fetch (underlying_code, date, expiry_month) triples missing from
    analysis.options_moneyness_series.

    NO open expiry collapse — the table is keyed by the month group the
    frontend consumes. Candidates: distinct (underlying, date,
    month-truncated expiry) over VALID rows (expiry_date >= date AND
    0 < implied_vol < 5 — exactly the live SQL's per_group basis).

    Args:
        conn: async DB connection (the write conn — carries the own-target
            existing-PK probe below).
        sec_type: Optional filter ('index' or 'etf') on underlying_target_type.
        read_conn: the caller's lag-gated read conn — the SOURCE probe
            (stats.options_*) rides it when passed; None = conn.
    """
    from analysis.options.config import MONEYNESS_TABLE_NAME

    pk_columns = ["underlying_code", "date", "expiry_month"]
    sec_filter = _sec_type_where(sec_type)
    sql = f"""
        SELECT DISTINCT t.underlying_code,
               extract(epoch from t.date)::float8 AS date,
               extract(epoch from DATE_TRUNC('month', t.expiry_date))::float8 AS expiry_month
        FROM stats.options_terms t
        JOIN stats.options_greeks g
          ON g.date = t.date AND g.contract_code = t.contract_code
        WHERE t.expiry_date >= t.date
          AND g.implied_vol > 0 AND g.implied_vol < 5
          {sec_filter}
        ORDER BY t.underlying_code, date, expiry_month
    """
    # SOURCE probe — lag-gated read conn when passed (the module
    # convention: read_conn carries the SRC reads).
    rows = await (read_conn or conn).fetch(sql)
    if not rows:
        return []

    df = _records_frame(rows, pk_columns)
    for c in ("date", "expiry_month"):
        df[c] = epoch_col_to_dt64(df[c], index=df.index)
    candidates = df[pk_columns].drop_duplicates()

    existing_pks: list = []
    try:
        existing_pks = await conn.fetch(
            f"SELECT underlying_code, "
            f"extract(epoch from date)::float8 AS date, "
            f"extract(epoch from expiry_month)::float8 AS expiry_month "
            f"FROM {MONEYNESS_TABLE_NAME}"
        )
    except Exception:
        pass

    return _missing_pk_tuples(candidates, existing_pks, pk_columns)


async def fetch_missing_spot_dates(
    conn,
    sec_type: str | None = None,
    read_conn=None,
) -> list:
    """Fetch (underlying_code, date) pairs missing from
    analysis.options_spot_daily.

    INNER settlement basis — a date qualifies when any settlement row
    exists for the underlying (the former live spot query's JOIN; dates
    with only settlement-less terms rows are absent from the axis).

    Args:
        conn: async DB connection (the write conn — carries the own-target
            existing-PK probe below).
        sec_type: Optional filter ('index' or 'etf') on underlying_target_type.
        read_conn: the caller's lag-gated read conn — the SOURCE probe
            (stats.options_*) rides it when passed; None = conn.
    """
    from analysis.options.config import SPOT_TABLE_NAME

    pk_columns = ["underlying_code", "date"]
    sec_filter = _sec_type_where(sec_type)
    sql = f"""
        SELECT DISTINCT t.underlying_code,
               extract(epoch from t.date)::float8 AS date
        FROM stats.options_terms t
        JOIN stats.options_settlement s
          ON s.date = t.date AND s.contract_code = t.contract_code
        WHERE 1=1
          {sec_filter}
        ORDER BY t.underlying_code, date
    """
    # SOURCE probe — lag-gated read conn when passed (the module
    # convention: read_conn carries the SRC reads).
    rows = await (read_conn or conn).fetch(sql)
    if not rows:
        return []

    df = _records_frame(rows, pk_columns)
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    candidates = df[pk_columns].drop_duplicates()

    existing_pks: list = []
    try:
        existing_pks = await conn.fetch(
            f"SELECT underlying_code, "
            f"extract(epoch from date)::float8 AS date "
            f"FROM {SPOT_TABLE_NAME}"
        )
    except Exception:
        pass

    return _missing_pk_tuples(candidates, existing_pks, pk_columns)


# ---- Vol-index vs spot correlation fetchers ----------------------------------

VOL_SPOT_CORR_FETCH_COLUMNS = [
    "date", "underlying_code", "vol_index_30d", "spot_close",
]


async def fetch_vol_spot_corr_rows(
    conn,
    sec_type: str | None = None,
) -> pd.DataFrame:
    """Fetch the correlation inputs: every options_vol_index row LEFT-joined
    to options_spot_daily's close (NaN where the spot day is missing).

    Basis = the vol index's (underlying_code, date) rows — the corr table
    stride-samples the same ordinals, and dates where the vol index exists
    but spot does not simply contribute no joint-valid pair. Reads the read
    models written by pipelines 6 (vol index) and 8 (spot daily).

    Returns a DataFrame with columns:
        date, underlying_code, vol_index_30d, spot_close

    Dates stay datetime64 (compute boundary).

    Args:
        conn: async DB connection.
        sec_type: Optional filter ('index' or 'etf') on underlying_target_type.
    """
    sec_filter = _sec_type_where(sec_type)
    # vol_spot_corr_rows view — vol-index rows LEFT-joined to spot closes.
    view = render_sql_view(
        "analysis/options/fetch/vol_spot_corr_rows",
        sec_filter=frag(sec_filter),
    )
    rows = await conn.fetch(view.sql, *view.params)
    if not rows:
        return pd.DataFrame(columns=VOL_SPOT_CORR_FETCH_COLUMNS)

    df = _records_frame(rows, VOL_SPOT_CORR_FETCH_COLUMNS)
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    return df


async def fetch_vol_spot_corr_candidates(
    conn,
    sec_type: str | None = None,
) -> list:
    """Candidate (underlying_code, date) rows the corr table should hold,
    as python-date tuples.

    Append-only contract ("existing data is old"): per underlying over its
    options_vol_index history —
      • the stride grid: every VOL_SPOT_CORR_STRIDE-th session
        (row_number() % stride == 0) — the seed for fresh underlyings,
        immutable once written;
      • every session STRICTLY AFTER the underlying's latest stored corr
        date (the daily tail growth — each new trading day adds exactly
        one row; a multi-day pipeline gap backfills each day);
      • for fresh underlyings (no stored rows yet): also the latest
        session (the seed tail).

    Args:
        conn: async DB connection.
        sec_type: Optional filter ('index' or 'etf') on underlying_target_type.
    """
    from analysis.options.config import (
        VOL_SPOT_CORR_PK_COLUMNS,
        VOL_SPOT_CORR_STRIDE,
        VOL_SPOT_CORR_TABLE_NAME,
    )

    sec_filter = _sec_type_where(sec_type)
    exists_sql = f"""
        EXISTS (
            SELECT 1
            FROM stats.options_terms t
            WHERE t.underlying_code = v.underlying_code
              {sec_filter}
        )
    """
    sql = f"""
        SELECT underlying_code, extract(epoch from date)::float8 AS date FROM (
            SELECT v.underlying_code, v.date,
                   row_number() OVER (
                       PARTITION BY v.underlying_code ORDER BY v.date
                   ) AS rn
            FROM analysis.options_vol_index v
            WHERE {exists_sql}
        ) x
        WHERE MOD(x.rn, {VOL_SPOT_CORR_STRIDE}) = 0
        UNION
        SELECT v.underlying_code, extract(epoch from v.date)::float8 AS date
        FROM analysis.options_vol_index v
        LEFT JOIN (
            SELECT c.underlying_code, MAX(c.date) AS max_date
            FROM {VOL_SPOT_CORR_TABLE_NAME} c
            GROUP BY c.underlying_code
        ) m ON m.underlying_code = v.underlying_code
        WHERE m.max_date IS NOT NULL
          AND v.date > m.max_date
          AND {exists_sql}
        UNION
        SELECT u.underlying_code, extract(epoch from u.date)::float8 AS date
        FROM (
            SELECT DISTINCT ON (v.underlying_code) v.underlying_code, v.date
            FROM analysis.options_vol_index v
            WHERE {exists_sql}
            ORDER BY v.underlying_code, v.date DESC
        ) u
        ORDER BY underlying_code, date
    """
    rows = await conn.fetch(sql)
    if not rows:
        return []

    df = _records_frame(rows, VOL_SPOT_CORR_PK_COLUMNS)
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    # _missing_pk_tuples with an empty existing set = plain tuple
    # materialization (python dates — set-comparable with the stored keys).
    return _missing_pk_tuples(
        df[VOL_SPOT_CORR_PK_COLUMNS].drop_duplicates(),
        [],
        VOL_SPOT_CORR_PK_COLUMNS,
    )


async def fetch_stored_max_corr_dates(
    conn,
) -> pd.DataFrame:
    """Per-underlying latest stored corr date (the append-only growth
    frontier — the compute emits every session strictly after it).

    Returns a DataFrame [underlying_code, max_date] (dates datetime64).

    Args:
        conn: async DB connection.
    """
    from analysis.options.config import VOL_SPOT_CORR_TABLE_NAME

    rows = await conn.fetch(
        f"SELECT underlying_code, "
        f"extract(epoch from MAX(date))::float8 AS max_date "
        f"FROM {VOL_SPOT_CORR_TABLE_NAME} GROUP BY underlying_code"
    )
    columns = ["underlying_code", "max_date"]
    if not rows:
        return pd.DataFrame(columns=columns)

    df = _records_frame(rows, columns)
    df["max_date"] = epoch_col_to_dt64(df["max_date"], index=df.index)
    return df


async def fetch_missing_vol_spot_corr_dates(
    conn,
    sec_type: str | None = None,
) -> list:
    """Fetch (underlying_code, date) pairs missing from
    options_vol_index_vs_spot_price_corr.

    Candidates = fetch_vol_spot_corr_candidates' append-only sample set:
    the stride grid seed PLUS every session strictly after each
    underlying's latest stored corr date — so a new trading day produces
    exactly one new row per underlying (a multi-day gap backfills each
    day), while the stored history is never touched.

    Args:
        conn: async DB connection.
        sec_type: Optional filter ('index' or 'etf') on underlying_target_type.
    """
    from analysis.options.config import (
        VOL_SPOT_CORR_PK_COLUMNS,
        VOL_SPOT_CORR_TABLE_NAME,
    )

    candidate_set = set(
        await fetch_vol_spot_corr_candidates(conn, sec_type)
    )
    if not candidate_set:
        return []

    rows = await conn.fetch(
        f"SELECT underlying_code, "
        f"extract(epoch from date)::float8 AS date "
        f"FROM {VOL_SPOT_CORR_TABLE_NAME}"
    )
    if not rows:
        return sorted(candidate_set)

    df = _records_frame(rows, VOL_SPOT_CORR_PK_COLUMNS)
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    # _missing_pk_tuples with an empty existing set = plain tuple
    # materialization (python dates — same shape as the candidate tuples).
    stored = set(_missing_pk_tuples(
        df[VOL_SPOT_CORR_PK_COLUMNS].drop_duplicates(),
        [],
        VOL_SPOT_CORR_PK_COLUMNS,
    ))
    return sorted(candidate_set - stored)


# ---- Vol-index stats fetchers (2026-12-09, the VIX guide) -------------------

# (underlying_code, date) — the grain of the three date-granular targets.
_CODE_DATE_PK = ["underlying_code", "date"]

VOL_INDEX_STATS_INPUT_COLUMNS = [
    "date", "underlying_code", "vol_index_30d", "close",
]


async def fetch_vol_index_stats_inputs(
    conn,
    sec_type: str | None = None,
) -> pd.DataFrame:
    """Fetch every stored options_vol_index row with the spot close.

    Returns a DataFrame with columns:
        date, underlying_code, vol_index_30d, close

    The rolling legs (z-score / percentile / VRP) need each underlying's
    WHOLE stored series, so this is the full table — the caller filters the
    computed rows to its missing pairs. Rides the WRITE connection: pipeline
    6 may have written the newest vol-index rows in this very run.

    Args:
        conn: async DB connection.
        sec_type: Optional filter ('index' or 'etf') on underlying_target_type.
    """
    view = render_sql_view(
        "analysis/options/fetch/vol_index_stats_inputs",
        sec_filter=frag(_sec_type_where(sec_type)),
    )
    rows = await conn.fetch(view.sql, *view.params)
    columns = VOL_INDEX_STATS_INPUT_COLUMNS
    if not rows:
        return pd.DataFrame(columns=columns)
    df = _records_frame(rows, columns)
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    return df


async def _missing_code_date_pairs(
    conn,
    candidates_view: str,
    existing_sql: str,
    sec_type: str | None = None,
    read_conn=None,
) -> set[tuple]:
    """(underlying_code, date) candidate pairs absent from an own table.

    The candidates render from a ``sql_views`` template (a SOURCE read —
    stats.* or a sibling analysis table); ``existing_sql`` is the own-target
    bookkeeping read (underlying_code + epoch date) and stays on the write
    connection — never the lag-gated replica. A target table that does not
    exist yet (first run before its DDL landed) reads as empty: every
    candidate is missing.

    Args:
        conn: async DB connection.
        candidates_view: sql_views name carrying a ``sec_filter`` slot.
        existing_sql: SELECT of the target's existing (underlying_code, date).
        sec_type: Optional filter ('index' or 'etf') on underlying_target_type.
        read_conn: the caller's lag-gated read conn — the candidates SOURCE
            leg rides it when passed; None = conn. Pass it only when the
            view reads pure stats.* source (never when it reads a sibling
            output table this run may have written earlier — e.g.
            vol_index_stats_candidates reads options_vol_index from
            pipeline 6 of the same run).

    Returns:
        Set of (underlying_code, python date) tuples to build.
    """
    view = render_sql_view(
        candidates_view, sec_filter=frag(_sec_type_where(sec_type)),
    )
    rows = await (read_conn or conn).fetch(view.sql, *view.params)
    if not rows:
        return set()
    df = _records_frame(rows, _CODE_DATE_PK)
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    candidates = df[_CODE_DATE_PK].drop_duplicates()

    existing_pks: list = []
    try:
        existing_pks = await conn.fetch(existing_sql)
    except Exception:
        pass
    return set(_missing_pk_tuples(candidates, existing_pks, _CODE_DATE_PK))


async def fetch_missing_vol_index_stats_dates(
    conn,
    sec_type: str | None = None,
) -> set[tuple]:
    """(underlying_code, date) pairs missing from options_vol_index_stats.

    Candidates = every options_vol_index row (the stats table is one row per
    vol-index row); existing = the stats table's own PKs.

    Args:
        conn: async DB connection.
        sec_type: Optional filter ('index' or 'etf') on underlying_target_type.
    """
    return await _missing_code_date_pairs(
        conn,
        "analysis/options/fetch/vol_index_stats_candidates",
        "SELECT underlying_code, extract(epoch from date)::float8 AS date "
        f"FROM {VOL_INDEX_STATS_TABLE_NAME}",
        sec_type,
    )


async def fetch_missing_wall_gex_stats_dates(
    conn,
    sec_type: str | None = None,
    read_conn=None,
) -> set[tuple]:
    """(underlying_code, date) pairs missing from options_wall_gex_stats.

    Candidates = every session with a contract of standing open interest;
    existing = the headline table's own PKs.

    Args:
        conn: async DB connection.
        sec_type: Optional filter ('index' or 'etf') on underlying_target_type.
        read_conn: the caller's lag-gated read conn for the candidates
            SOURCE leg; None = conn.
    """
    return await _missing_code_date_pairs(
        conn,
        "analysis/options/fetch/strike_walls_candidates",
        "SELECT underlying_code, extract(epoch from date)::float8 AS date "
        f"FROM {WALL_GEX_STATS_TABLE_NAME}",
        sec_type,
        read_conn=read_conn,
    )


async def fetch_missing_strike_oi_gex_dates(
    conn,
    sec_type: str | None = None,
    read_conn=None,
) -> set[tuple]:
    """(underlying_code, date) pairs missing from options_strike_oi_gex.

    Same candidates as the headline table; existing = the DISTINCT
    (underlying, date) grain of the per-strike table. Detected separately
    from the headline so a run that died between the two writes still
    repairs the per-strike rows on its next pass.

    Args:
        conn: async DB connection.
        sec_type: Optional filter ('index' or 'etf') on underlying_target_type.
        read_conn: the caller's lag-gated read conn for the candidates
            SOURCE leg; None = conn.
    """
    return await _missing_code_date_pairs(
        conn,
        "analysis/options/fetch/strike_walls_candidates",
        "SELECT DISTINCT underlying_code, "
        "extract(epoch from date)::float8 AS date "
        f"FROM {STRIKE_OI_GEX_TABLE_NAME}",
        sec_type,
        read_conn=read_conn,
    )


# ---- Options strike walls / GEX fetchers (2026-12-09) ----------------------

STRIKE_WALLS_FETCH_COLUMNS = [
    "date", "option_type", "underlying_code", "underlying_target_type",
    "days_to_expiry", "strike_price", "open_interest", "underlying_close",
    "gamma",
]


async def fetch_strike_walls_rows(
    conn,
    sec_type: str | None = None,
) -> pd.DataFrame:
    """Fetch the contract chain for the OI-wall / GEX computes.

    Returns a DataFrame with columns:
        date, option_type, underlying_code, underlying_target_type,
        days_to_expiry, strike_price, open_interest, underlying_close,
        gamma
    (open_interest > 0 rows; gamma NaN where the IV never solved).

    Args:
        conn: async DB connection.
        sec_type: Optional filter ('index' or 'etf') on underlying_target_type.
    """
    view = render_sql_view(
        "analysis/options/fetch/strike_walls_rows",
        sec_filter=frag(_sec_type_where(sec_type)),
    )
    rows = await conn.fetch(view.sql, *view.params)
    columns = STRIKE_WALLS_FETCH_COLUMNS
    if not rows:
        return pd.DataFrame(columns=columns)
    df = _records_frame(rows, columns)
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    # gamma: an object array of python floats + None (NULL where unsolved)
    # — one native to_numeric, the nullable-numeric-column convention.
    df["gamma"] = pd.to_numeric(df["gamma"], errors="coerce")
    return df
