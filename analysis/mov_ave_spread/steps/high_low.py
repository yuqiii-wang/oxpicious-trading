"""Rolling N-day HIGH / LOW — internal step of analysis.mov_ave_spread.

analysis.mov_ave_high_low (config.high_low): for each window W ∈
{20, 60, 120, 252} trading days the window's high / low, where the close
sits inside that range, and the trading days back to the latest bar that
set each extreme — one WIDE row per (sec_type, code, date), the detail
table's grain.  Why its own table (the donchian estimate rows carry the
60/120/252 extremes but the roof/floor family has no 20d window, and the
lines table's high/low_over_period are trendline anchors, not the
extremes): config.high_low.

FULL WINDOWS ONLY (unlike the roof/floor family's partial windows at a
code's history start): every value of window W is NULL until the code has
W VALID bars — ``min_periods = W`` on the rolling extremes, the same
full-window test on the days-since side.  The rows still exist from the
code's first bar (one row per source row).  A bar is NOT valid when its
high or low is NULL, nor when it is BROKEN (:func:`_null_broken_bars` — a
zero-stub or an inverted high < low bar): no window holding one is full.

Compute layout (cudf-dtypes):

  * the window extremes — whole-frame grouped rolling max / min
    (``grouped_rolling_agg``, GPU under cudf.pandas), ONE pass per
    column and window;
  * the range position — elementwise column arithmetic;
  * the days-since extremes — ONE sanctioned host-numpy block
    (:func:`days_since_extremes`): a positional gather / index algorithm
    (the LATEST-occurrence range argmax of every full window) with no
    cuDF-native formulation.  The three source columns are unwrapped ONCE
    at entry (``host_array``), the (sec_type, code) groups are walked as
    contiguous row slices (the frame is sorted by (code, date)), and the
    eight result columns go back through plain column assignment of host
    arrays — no mid-flow hybrid.
"""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from _common.df_utils import grouped_rolling_agg, host_array
from analysis.mov_ave_spread._common import (
    TableStep,
    null_if_overflow_counted,
)
from analysis.mov_ave_spread.config import NUMERIC_WIDE_MAX_ABS
from analysis.mov_ave_spread.config.high_low import (
    HIGH_LOW_COLUMNS,
    HIGH_LOW_DAYS_COLUMNS,
    HIGH_LOW_DESCRIPTION,
    HIGH_LOW_ANALYSIS_NAME,
    HIGH_LOW_PRICE_COLUMNS,
    HIGH_LOW_RANGE_POSITION_COLUMNS,
    HIGH_LOW_TABLE,
    HIGH_LOW_WINDOWS,
)

logger = logging.getLogger(__name__)

# range_pos_Wd is NUMERIC(8,6): a ratio that rounds to 100 or beyond
# cannot be stored (and could only come from a broken bar).
RANGE_POS_MAX_ABS = 100.0

# range_pos is a position inside [low, high]: a value outside [0, 1] means
# the close sat outside its own window's extremes (a bar whose close is
# not between its high and low) — counted and logged, never clipped.
_RANGE_POS_TOLERANCE = 1e-9


# ---------------------------------------------------------------------------
#  Latest-occurrence range argmax — host core
# ---------------------------------------------------------------------------
def _build_argmax_table_latest(vals: np.ndarray) -> np.ndarray:
    """Sparse table for LATEST-occurrence range argmax over ``vals``.

    ``table[k][j]`` is the argmax (latest occurrence on ties) of
    ``vals[j : j + 2**k]`` clipped to the array end.  ``vals`` must be
    NaN-free; the callers compact to the valid positions first.  The
    sibling of ``ohlc_vector._build_argmax_table`` with the tie flipped
    to the right block (that one resolves ties to the earliest bar for
    the roof/floor anchors; an N-day high's age counts to the latest bar
    that printed it).
    """
    n: int = len(vals)
    levels: int = int(np.floor(np.log2(n))) + 1
    table: np.ndarray = np.empty((levels, n), dtype=np.int64)
    table[0] = np.arange(n, dtype=np.int64)
    for k in range(1, levels):
        half: int = 1 << (k - 1)
        prev: np.ndarray = table[k - 1]
        right: np.ndarray = np.empty(n, dtype=np.int64)
        if half < n:
            right[: n - half] = prev[half:]
            right[n - half:] = prev[n - half:]
        else:
            right[:] = prev
        # >= sends a tie to the RIGHT block — the later position.
        table[k] = np.where(vals[right] >= vals[prev], right, prev)
    return table


def _range_argmax_latest(
    table: np.ndarray,
    vals: np.ndarray,
    lo: np.ndarray,
    hi: np.ndarray,
    valid: np.ndarray,
) -> np.ndarray:
    """Per-row latest-occurrence argmax of ``vals[lo .. hi]`` (inclusive).

    Rows outside ``valid`` get -1.  Two overlapping blocks of 2**k <=
    length cover the range; both lie inside ``[lo, hi]``, and the right
    block wins a tie.
    """
    out: np.ndarray = np.full(len(lo), -1, dtype=np.int64)
    if table.shape[1] == 0:
        return out
    q: np.ndarray = valid & (lo <= hi)
    if not q.any():
        return out
    l: np.ndarray = np.where(q, lo, 0)
    h: np.ndarray = np.where(q, hi, 0)
    k: np.ndarray = np.floor(np.log2(h - l + 1)).astype(np.int64)
    p1: np.ndarray = table[k, l]
    p2: np.ndarray = table[k, h - np.left_shift(1, k) + 1]
    res: np.ndarray = np.where(vals[p2] >= vals[p1], p2, p1)
    out[q] = res[q]
    return out


def _group_days_since(high: np.ndarray, low: np.ndarray) -> np.ndarray:
    """One (sec_type, code) group, sorted by date: an ``(n, 8)`` float64
    block — per window (in HIGH_LOW_WINDOWS order) the trading days back
    to the latest bar that set the window high, then the window low; NaN
    wherever the window is not full.  NaN bars are skipped like the
    rolling aggregates skip them, and a row-window of W rows must hold W
    valid bars (the FULL-window rule)."""
    n: int = len(high)
    out: np.ndarray = np.full((n, 2 * len(HIGH_LOW_WINDOWS)), np.nan)
    idx: np.ndarray = np.arange(n, dtype=np.int64)
    for side, (vals, sign) in enumerate(((high, 1.0), (low, -1.0))):
        valid: np.ndarray = ~np.isnan(vals)
        V: np.ndarray = np.flatnonzero(valid)
        if len(V) == 0:
            continue
        # The low side is the argmax of the negated values.
        x: np.ndarray = sign * vals[V]
        table: np.ndarray = _build_argmax_table_latest(x)
        # pref[p] = valid positions before row p — the row-window
        # [i-W+1, i] maps to the valid-position range [pref[a], pref[i+1]-1].
        pref: np.ndarray = np.concatenate(([0], np.cumsum(valid, dtype=np.int64)))
        for k, w in enumerate(HIGH_LOW_WINDOWS):
            a: np.ndarray = np.maximum(0, idx - w + 1)
            full: np.ndarray = (pref[idx + 1] - pref[a]) == w
            lo: np.ndarray = pref[a]
            hi: np.ndarray = pref[idx + 1] - 1
            pos: np.ndarray = _range_argmax_latest(
                table, x,
                np.where(full, lo, 0), np.where(full, hi, 0), full,
            )
            rows: np.ndarray = np.where(pos >= 0, V[np.maximum(pos, 0)], -1)
            out[:, 2 * k + side] = np.where(
                rows >= 0, (idx - rows).astype("float64"), np.nan,
            )
    return out


def days_since_extremes(df: pd.DataFrame) -> dict[str, np.ndarray]:
    """The eight days-since columns as host float64 ndarrays (NaN where
    the window is not full), aligned to ``df``'s rows.  The ONE
    pandas→numpy boundary of this step: ``high`` / ``low`` and the
    (sec_type, code) group ids are unwrapped once, each group is solved
    as a contiguous row slice, and the blocks are concatenated back in
    frame order.

    ``df`` must carry [sec_type, code, high, low] sorted by
    (sec_type, code, date) — the parent's source-frame contract (the
    same one the rolling extremes rely on with ``sort=False``); every
    group must be ONE contiguous block, which the run count asserts.
    """
    cols: list[str] = list(HIGH_LOW_DAYS_COLUMNS)
    n: int = len(df)
    if n == 0:
        return {c: np.empty(0, dtype="float64") for c in cols}

    high: np.ndarray = host_array(df["high"].to_numpy()).astype("float64")
    low: np.ndarray = host_array(df["low"].to_numpy()).astype("float64")
    st: np.ndarray = host_array(
        np.asarray(pd.factorize(df["sec_type"])[0])).astype(np.int64, copy=False)
    cd: np.ndarray = host_array(
        np.asarray(pd.factorize(df["code"])[0])).astype(np.int64, copy=False)
    # The composite key, re-densified: st * n_codes + cd is unique but
    # not dense unless every (sec_type, code) pairing exists.
    group: np.ndarray = np.unique(
        st * (int(cd.max()) + 1) + cd, return_inverse=True)[1]

    starts: np.ndarray = np.concatenate(
        ([0], np.flatnonzero(group[1:] != group[:-1]) + 1))
    ends: np.ndarray = np.concatenate((starts[1:], [n]))
    n_groups: int = int(group.max()) + 1
    if len(starts) != n_groups:
        raise ValueError(
            f"days_since_extremes: the frame is not sorted by its "
            f"(sec_type, code) groups — {n_groups} groups in {len(starts)} "
            f"row blocks (every group must be one contiguous block)")

    blocks: list[np.ndarray] = [
        _group_days_since(high[s:e], low[s:e]) for s, e in zip(starts, ends)
    ]
    out: np.ndarray = (
        np.concatenate(blocks) if blocks else np.empty((0, len(cols)))
    )
    return {
        c: np.ascontiguousarray(out[:, j]) for j, c in enumerate(cols)
    }


# ---------------------------------------------------------------------------
#  Compute (full history) and the DB-emit boundary
# ---------------------------------------------------------------------------
def _null_broken_bars(df: pd.DataFrame) -> None:
    """Blank the high / low of a BROKEN source bar, in place, so it carries
    no extremes and a window holding one is simply not full — the same as
    a NULL bar.  Two kinds, both seen in the stats sources (2026-12-14):

      * a ZERO-STUB bar — high = low = 0 with a close (the stock / ETF
        basic stats emit it around listings and suspensions).  Left in
        place a single zero low drags every rolling low that contains it
        to 0 — for 252 days on the annual window;
      * an INVERTED bar — high below low (every DXY row of stats.us_index
        carries its high and low swapped).

    high / low must already be numeric: a NaN side is neither.
    """
    high: pd.Series = df["high"]
    low: pd.Series = df["low"]
    stub: pd.Series = (high == 0.0) & (low == 0.0)
    bad: pd.Series = stub | (high < low)
    n_bad: int = int(bad.sum())
    if n_bad:
        logger.warning(f"    -> {n_bad:,} broken source bar(s) carry no window extremes "
                       f"({int(stub.sum()):,} zero-stub, {n_bad - int(stub.sum()):,} inverted high < low)")
        df["high"] = high.where(~bad)
        df["low"] = low.where(~bad)


def _log_out_of_range(df: pd.DataFrame) -> None:
    """Name the rows whose close sits outside its own window's
    [low, high] (range_pos outside [0, 1]) — a broken bar, not a
    position; the value is stored as computed."""
    for c in HIGH_LOW_RANGE_POSITION_COLUMNS:
        s = df[c]
        n_bad = int(((s < -_RANGE_POS_TOLERANCE) | (s > 1.0 + _RANGE_POS_TOLERANCE)).sum())
        if n_bad:
            logger.warning(f"    -> {c}: {n_bad:,} row(s) with the close outside "
                  f"the window's [low, high] (range position outside [0, 1])")


def compute_high_low_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Add the high/low, range-position and days-since columns of every
    window to the (full-history) source frame, in place.

    Args:
        df: source DataFrame sorted by [sec_type, code, date] with
            columns [sec_type, code, date, price, high, low] — the FULL
            per-code history (rolling windows need up to 252 prior bars).

    Returns:
        The same df with the HIGH_LOW_COLUMNS added.
    """
    if df.empty:
        for col in HIGH_LOW_COLUMNS:
            df[col] = pd.Series(dtype="float64")
        return df

    group_keys: list[str] = ["sec_type", "code"]
    for col in ("price", "high", "low"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    _null_broken_bars(df)

    for w in HIGH_LOW_WINDOWS:
        # FULL windows only: NULL until the code has W valid bars.
        hi: pd.Series = grouped_rolling_agg(
            df, group_keys, "high", w, min_periods=w, agg="max", sort=False,
        )
        lo: pd.Series = grouped_rolling_agg(
            df, group_keys, "low", w, min_periods=w, agg="min", sort=False,
        )
        df[f"high_{w}d"] = hi
        df[f"low_{w}d"] = lo
        # 0 at the low, 1 at the high; a flat window divides 0 by 0 -> NaN.
        df[f"range_pos_{w}d"] = (df["price"] - lo) / (hi - lo)

    for col, arr in days_since_extremes(df).items():
        df[col] = arr

    _log_out_of_range(df)
    return df


def build_high_low_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Project a computed (date-chunk) frame to the DB schema, ready for
    ``csv_copy_from_frame_async``: [sec_type, code, date] +
    HIGH_LOW_COLUMNS, the price columns overflow-guarded and the INTEGER
    days-since columns rendered to integer strings at this boundary —
    under cudf.pandas both Int64 and object-int columns come back from
    ``to_numpy()`` as float64 ("3.0"), which PostgreSQL's INTEGER COPY
    input rejects, while the string column renders "3" / "" (NULL) (the
    ohlc lines step's boundary rule).
    """
    columns: list[str] = ["sec_type", "code", "date"] + list(HIGH_LOW_COLUMNS)
    if df.empty:
        return pd.DataFrame(columns=columns)
    out: pd.DataFrame = df[columns]

    nulled: dict[str, int] = {}
    for c, bound in (
        *((c, NUMERIC_WIDE_MAX_ABS) for c in HIGH_LOW_PRICE_COLUMNS),
        *((c, RANGE_POS_MAX_ABS) for c in HIGH_LOW_RANGE_POSITION_COLUMNS),
    ):
        clean, n = null_if_overflow_counted(out[c], max_abs=bound, scale=6)
        out[c] = clean
        if n > 0:
            nulled[c] = n
    if nulled:
        total: int = sum(nulled.values())
        per: str = ", ".join(f"{c}={n}" for c, n in nulled.items())
        logger.info(f"    -> overflow-guard nulled {total:,} value(s) across "
              f"{len(nulled)} column(s): {per}")

    for c in HIGH_LOW_DAYS_COLUMNS:
        vals: np.ndarray = host_array(out[c].to_numpy())
        ok: np.ndarray = ~np.isnan(vals)
        if not ok.any():
            # An all-NULL column (a date-chunk before any code has W
            # bars): stay float NaN — the writer renders NaN empty, while
            # an all-None object column is a cudf MixedTypeError fallback.
            out[c] = np.full(len(vals), np.nan)
            continue
        as_str: np.ndarray = np.full(len(vals), None, dtype=object)
        as_str[ok] = vals[ok].astype("int64").astype(str)
        out[c] = as_str

    return out


# ---------------------------------------------------------------------------
#  Pipeline (internal step — invoked from mov_ave_spread.__main__ via the
#  TableStep template in _common.steps)
# ---------------------------------------------------------------------------
class HighLowStep(TableStep):
    """Run the rolling N-day high/low step on the parent's source data.

    Reuses the caller's DB connection; the source DataFrame must carry
    [sec_type, code, date, price, high, low] — the FULL per-code history
    (the 252-day window needs up to 252 prior bars).

    Write flavor "frame": :meth:`build_frame` projects the computed
    chunk to the table's columns (chunked CSV COPY).

    Args:
      run.conn: asyncpg connection (reused from the parent pipeline).
      df: source DataFrame with [sec_type, code, date, price, high,
          low] — the FULL per-code history.
      run.force: purge the scope and recompute all dates.
      run.pool / run.max_concurrent: the chunked insert's pool +
          concurrency.
      sec_type: scope to one sec_type (the parent's per-sec_type loop).
      run.code_filter: single-code mode (--code) — compute all dates
          for this code (rows were pre-deleted by the caller).
    """

    title = "ROLLING N-DAY HIGH / LOW (internal step of mov_ave_spread)"
    tag = "hl"
    table = HIGH_LOW_TABLE
    analysis_name = HIGH_LOW_ANALYSIS_NAME
    detail_name = "mov_ave_high_low"
    description = HIGH_LOW_DESCRIPTION
    needed_cols = ("sec_type", "code", "date", "price", "high", "low")
    write_flavor = "frame"
    key_cols = ("sec_type", "code", "date")
    in_skip_gate = True

    def compute(self, df: pd.DataFrame) -> pd.DataFrame:
        return compute_high_low_columns(df)

    def build_frame(self, df: pd.DataFrame) -> pd.DataFrame:
        return build_high_low_frame(df)
