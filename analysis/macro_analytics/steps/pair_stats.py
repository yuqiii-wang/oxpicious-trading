"""Pair statistics restated from running sums — the shared arithmetic of
the macro analytics steps (the analysis.debt_analytics see-saw step's
layout, factored for the four macro tables).

Every correlation / OLS slope of the macro tables is the Pearson formula
and cov / var(x) restated from the running SUMS (n, Sx, Sy, Sxx, Syy,
Sxy) of a pairwise-complete pair — both legs masked to NaN wherever
either is missing BEFORE the products, so every sum counts the same rows
and the sums are exact — because cuDF does not implement
``rolling().corr()``. Whole-frame pandas throughout: the per-index tables
sum through the shared grouped helpers (``grouped_rolling_agg``, grouped
cumsums), the single-series market tables through plain rolling sums.
"""
from __future__ import annotations

import pandas as pd

from _common.df_utils import corr_from_running_sums, grouped_rolling_agg

# The five running sums (in this order) a window's Pearson corr / OLS
# slope restate from: Sx, Sy, Sxx, Syy, Sxy — plus the pair count n.
SUM_KINDS = ("x", "y", "xx", "yy", "xy")


def pair_columns(tag: str) -> list[str]:
    """The frame columns holding one pair's products (``SUM_KINDS`` order)
    — set up by :func:`attach_pair`."""
    return [f"_{tag}_{kind}" for kind in SUM_KINDS]


def count_column(tag: str) -> str:
    """The frame column holding one pair's per-row valid-pair indicator
    (1.0 / 0.0) that the grouped period sums total into the pair count."""
    return f"_{tag}_n"


def attach_pair(frame: pd.DataFrame, tag: str, x_col: str,
                y_col: str) -> list[str]:
    """One pair: ``x_col`` (the driver) / ``y_col`` (the response), both
    masked to NaN wherever either leg is missing, their squares and
    product (the columns every window statistic sums) and the per-row
    valid-pair indicator. Returns the product column names."""
    x, y = frame[x_col], frame[y_col]
    both = x.notna() & y.notna()
    frame[f"_{tag}_x"] = x.where(both)
    frame[f"_{tag}_y"] = y.where(both)
    frame[f"_{tag}_xx"] = frame[f"_{tag}_x"] ** 2
    frame[f"_{tag}_yy"] = frame[f"_{tag}_y"] ** 2
    frame[f"_{tag}_xy"] = frame[f"_{tag}_x"] * frame[f"_{tag}_y"]
    frame[count_column(tag)] = frame[f"_{tag}_x"].notna().astype("float64")
    return pair_columns(tag)


def drop_pair(frame: pd.DataFrame, tag: str) -> None:
    """Drop one pair's helper columns (the products + the indicator)."""
    frame.drop(columns=[*pair_columns(tag), count_column(tag)], inplace=True)


def restate(n: pd.Series, sx: pd.Series, sy: pd.Series, sxx: pd.Series,
            syy: pd.Series, sxy: pd.Series,
            min_n: int) -> tuple[pd.Series, pd.Series]:
    """(corr, beta) of a window from its running sums — the Pearson
    formula and the OLS slope cov / var(x) in one pass. NULL below
    ``min_n`` pairs, and for corr where a leg has no variance in the
    window (a flat leg has no correlation)."""
    corr = corr_from_running_sums(n, sx, sy, sxx, syy, sxy, min_n)
    mx, my = sx / n, sy / n
    cov = sxy / n - mx * my
    vx = sxx / n - mx ** 2
    beta = (cov / vx).where((n >= min_n) & (vx > 0))
    return corr, beta


# -- per-index frames (grouped by the index code) ----------------------------

def grouped_window_sums(frame: pd.DataFrame, keys, tag: str, window: int,
                        min_pairs: int) -> list[pd.Series]:
    """[n, Sx, Sy, Sxx, Syy, Sxy] of one pair over each group's trailing
    ``window`` rows (``>= min_pairs`` pairs in the window); the frame is
    sorted by the keys ONCE, every aggregation runs ``sort=False``."""
    n = grouped_rolling_agg(frame, keys, f"_{tag}_x", window,
                            min_periods=min_pairs, agg="count", sort=False)
    sums = [grouped_rolling_agg(frame, keys, c, window,
                                min_periods=min_pairs, agg="sum", sort=False)
            for c in pair_columns(tag)]
    return [n, *sums]


def grouped_running_sums(frame: pd.DataFrame, keys, tag: str) -> list[pd.Series]:
    """[n, Sx, Sy, Sxx, Syy, Sxy] of one pair, each a cumsum over
    ``keys`` (an index's whole history, or its calendar year). A missing
    pair adds 0 — the sums keep running."""
    x = frame[f"_{tag}_x"]
    n = x.notna().astype("float64").groupby(keys, sort=False).cumsum()
    sums = [frame[c].fillna(0.0).groupby(keys, sort=False).cumsum()
            for c in pair_columns(tag)]
    return [n, *sums]


def grouped_rolling_pair(frame: pd.DataFrame, keys, tag: str, window: int,
                         min_pairs: int) -> tuple[pd.Series, pd.Series]:
    """(corr, beta) of one pair over each group's trailing ``window``
    rows, aligned to ``frame``."""
    return restate(*grouped_window_sums(frame, keys, tag, window, min_pairs),
                   min_n=min_pairs)


def grouped_expanding_pair(frame: pd.DataFrame, keys, tag: str,
                           min_pairs: int) -> tuple[pd.Series, pd.Series]:
    """(corr, beta) of one pair expanding over ``keys``, aligned to
    ``frame``."""
    return restate(*grouped_running_sums(frame, keys, tag), min_n=min_pairs)


# -- single-series frames (the market tables) --------------------------------

def window_sums(frame: pd.DataFrame, tag: str, window: int,
                min_pairs: int) -> list[pd.Series]:
    """[n, Sx, Sy, Sxx, Syy, Sxy] of one pair over the trailing
    ``window`` rows of a single-series frame."""
    n = frame[f"_{tag}_x"].rolling(window, min_periods=min_pairs).count()
    sums = [frame[c].rolling(window, min_periods=min_pairs).sum()
            for c in pair_columns(tag)]
    return [n, *sums]


def running_sums(frame: pd.DataFrame, tag: str) -> list[pd.Series]:
    """[n, Sx, Sy, Sxx, Syy, Sxy] of one pair, expanding over the frame."""
    x = frame[f"_{tag}_x"]
    n = x.notna().astype("float64").cumsum()
    sums = [frame[c].fillna(0.0).cumsum() for c in pair_columns(tag)]
    return [n, *sums]


def rolling_pair(frame: pd.DataFrame, tag: str, window: int,
                 min_pairs: int) -> tuple[pd.Series, pd.Series]:
    """(corr, beta) of one pair over the trailing ``window`` rows of a
    single-series frame."""
    return restate(*window_sums(frame, tag, window, min_pairs), min_n=min_pairs)


def expanding_pair(frame: pd.DataFrame, tag: str,
                   min_pairs: int) -> tuple[pd.Series, pd.Series]:
    """(corr, beta) of one pair expanding over a single-series frame."""
    return restate(*running_sums(frame, tag), min_n=min_pairs)


# -- period sums (the market regime table) -----------------------------------

def group_sums(frame: pd.DataFrame, keys, tags: list[str],
               extra: list[str] | None = None) -> pd.DataFrame:
    """One grouped SUM pass of every pair's products + valid-pair
    indicator (and any ``extra`` frame columns) over ``keys`` — the small
    (group) frame the regime medians restate from. The pair count of
    ``tag`` lands in its ``count_column``."""
    cols: list[str] = []
    for tag in tags:
        cols += pair_columns(tag) + [count_column(tag)]
    cols += list(extra or [])
    return frame.groupby(keys, sort=False)[cols].sum()


def restate_rows(sums: pd.DataFrame, tag: str,
                 min_n: int) -> tuple[pd.Series, pd.Series]:
    """(corr, beta) per row of a :func:`group_sums` frame."""
    n = sums[count_column(tag)]
    return restate(n, *(sums[c] for c in pair_columns(tag)), min_n=min_n)
