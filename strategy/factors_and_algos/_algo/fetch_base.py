"""Shared helpers for per-algo DB fetch.

Each algo's ``fetch_signal_data`` owns its SQL (which analysis tables to
JOIN + which columns to select). This module factors out the parts that are
identical across all algos: the per-sec_type basic_stats / tech_stats table
names and the DataFrame post-processing (date normalization + Decimal->float
coercion).

Moved from the former ``strategy.factors_and_algos._fetch_util`` (collapsed
into the ``_algo`` package so the shared infra lives in one place).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.df_utils import host_isna
from strategy._common.constants import (  # noqa: F401
    SEC_TYPE_BASIC_STATS_TABLE,
    SEC_TYPE_TECH_STATS_TABLE,
)


def basic_stats_table(sec_type: str) -> str:
    """Return the stats.<sec_type>_basic_stats table for OHLC fill prices."""
    return SEC_TYPE_BASIC_STATS_TABLE[sec_type]


def tech_stats_table(sec_type: str) -> str:
    """Return the stats.<sec_type>_tech_stats table for precomputed MAs/EMAs."""
    return SEC_TYPE_TECH_STATS_TABLE[sec_type]


def rows_to_df(rows, numeric_cols) -> pd.DataFrame:
    """Build a sorted-by-(code,date) DataFrame from asyncpg rows.

    - ``date`` materializes datetime64[us] HOST-side (never an object
      py-date column): positional whole-column unpack from the Records +
      the REAL DataFrame ctor give one host pass and zero proxy
      dispatches, and a datetime64[us] date column keeps every
      downstream groupby/merge/sort on the GPU fast path (an object-date
      column pays a MixedTypeError fallback per op — 19M logged in the
      2026-11-23 singleton run at stock scale). python dates
      re-materialize at the engine's per-code host cache
      (``_BarColumns`` consumers) and at the write boundary; scalars
      canonicalize via ``py_date_scalar``.
    - every column in ``numeric_cols`` materializes float64 host-side
      (Decimal/NUMERIC/int → float; None/NaN → NaN) — no per-column
      GPU to_numeric. Missing columns are skipped.
    """
    if not rows:
        return pd.DataFrame()
    # Positional whole-column unpack (never per-row dict access — the
    # repo's rec_cols convention) + the REAL DataFrame ctor (a proxied
    # list-of-dicts ctor logs one MixedTypeError per call and hands the
    # frame to CPU pandas).
    columns = list(zip(*rows))
    data = dict(zip(rows[0].keys(), columns))
    data["date"] = np.asarray(
        data["date"], dtype="datetime64[s]",
    ).astype("datetime64[us]")
    # Numeric columns materialize float64 HOST-side (None/NaN -> NaN,
    # Decimal/int -> float64). The former per-column
    # pd.to_numeric(errors="coerce") on the GPU frame falls back per
    # column on the float+None object columns ("Cannot create column
    # with mixed types" / "Unrecognized datatype") and converts on CPU.
    want_num = set(numeric_cols or ())
    for c in data:
        if c not in want_num or c == "date":
            continue
        arr = np.asarray(data[c], dtype=object)
        if arr.dtype.kind == "f":
            continue
        bad = host_isna(arr)
        f = np.empty(len(arr), dtype="float64")
        f[bad] = np.nan
        ok = ~bad
        f[ok] = arr[ok].astype("float64")
        data[c] = f
    # The REAL DataFrame ctor — under cudf.pandas that is the proxy's
    # unwrapped class (``_fsproxy_slow``); under plain (unpatched) pandas
    # there is no such attribute and pd.DataFrame itself is already the
    # real one (the getattr fallback — the oracle trainer's pandas-free
    # import path, see strategy/factors_and_algos/_oracle/__init__.py).
    real_dataframe = getattr(pd.DataFrame, "_fsproxy_slow", pd.DataFrame)
    return real_dataframe(data)


__all__ = ["basic_stats_table", "tech_stats_table", "rows_to_df"]
