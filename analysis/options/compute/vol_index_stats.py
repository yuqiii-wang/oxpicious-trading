"""Normalized statistics of the 30d model-free vol index (analysis.options_vol_index_stats).

A raw vol-index level (18 or 25) has no context because volatility regimes
shift; this layer places today's level (the 2026-12-09 VIX statistical
guide), all on the underlying's OWN vol-index session calendar:

  Term structure
    vol_index_90d     the VIX3M twin — vix.py's model-free methodology
                      interpolated to a constant 90 calendar days (near =
                      largest DTE <= 90, far = smallest DTE > 90; the same
                      _constant_maturity the 30d index rides). ADAPTATION:
                      these venues list monthlies to ~2-3 months and then
                      only quarterlies, so the bracket can span a quarter
                      (dte_near_90d / dte_far_90d record its width).
    term_ratio_30_90  vol_index_30d / vol_index_90d — < 1 contango (the
                      normal upward term structure), > 1 backwardation.
  Volatility risk premium
    rv_20             20-session close-to-close realized vol: std (ddof=1)
                      of the daily log returns of options_spot_daily.close
                      over the trailing 20 rows x sqrt(252) x 100 —
                      analysis.volatility.hv_20's definition.
    vrp_20            vol_index_30d - rv_20 (vol points).
  Relative position
    vol_z_20 / 60     (level - rolling mean) / rolling std (ddof=1) over
                      the trailing sessions INCLUDING today.
    vol_pct_rank_252  share of the PRIOR 252 sessions strictly below
                      today's level (0..1); NULL until the window is full.

cudf layout (cudf-dtypes): the rolling legs are whole-frame grouped
``grouped_rolling_agg`` passes. ONE sanctioned host-numpy boundary:
``_prior_share_below`` — the trailing-year rank is a row x window
comparison grid (no cuDF-native "count of the window below today"), run
per underlying on ``host_array``-unwrapped values and assigned back as one
column.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from pydantic import BaseModel

from _common.df_utils import grouped_rolling_agg, host_array
from analysis.options.compute.vix import (
    _constant_maturity,
    _expiry_variances,
    _strike_level_frame,
)
from analysis.options.config import (
    VOL_INDEX_STATS_PCT_WINDOW,
    VOL_INDEX_STATS_RESULT_COLUMNS,
    VOL_INDEX_STATS_RV_WINDOW,
    VOL_INDEX_STATS_TARGET_DAYS_90,
    VOL_INDEX_STATS_TRADING_DAYS,
    VOL_INDEX_STATS_Z_WINDOWS,
)

_PAIR_KEY = ["underlying_code", "date"]


class VolIndexStatsParams(BaseModel):
    """Constants of the vol-index statistics (config defaults)."""

    target_days_90: int = VOL_INDEX_STATS_TARGET_DAYS_90
    z_windows: tuple[int, ...] = tuple(VOL_INDEX_STATS_Z_WINDOWS)
    pct_window: int = VOL_INDEX_STATS_PCT_WINDOW
    rv_window: int = VOL_INDEX_STATS_RV_WINDOW
    trading_days: int = VOL_INDEX_STATS_TRADING_DAYS


def _prior_share_below_group(
    values: np.ndarray,
    window: int,
) -> np.ndarray:
    """Share of the PRIOR ``window`` values strictly below each value.

    ``values`` is one underlying's vol-index history (host float64). NaN
    until ``window`` prior values exist and all of them — and the value
    itself — are valid (an honest gap, never a partial-window rank).

    Host core: ``sliding_window_view`` builds the row x window lag grid
    (lags[i, k] = values[i - window + k], k < window) in one shot.
    """
    n = len(values)
    out = np.full(n, np.nan)
    if n <= window:
        return out
    padded = np.concatenate([np.full(window, np.nan), values[:-1]])
    lags = np.lib.stride_tricks.sliding_window_view(padded, window)
    valid = ~np.isnan(lags).any(axis=1) & ~np.isnan(values)
    below = (lags < values[:, None]).sum(axis=1)
    out[valid] = below[valid] / window
    return out


def _prior_share_below(frame: pd.DataFrame, window: int) -> np.ndarray:
    """``_prior_share_below_group`` per underlying of a code+date-sorted frame.

    Group boundaries come from the sorted code column on the host (run
    starts), so the per-group core never touches a proxied array.
    """
    codes = host_array(frame["underlying_code"].to_numpy())
    values = host_array(frame["vol_index_30d"].to_numpy()).astype(np.float64)
    out = np.full(len(values), np.nan)
    starts = np.flatnonzero(np.concatenate(([True], codes[1:] != codes[:-1])))
    bounds = np.append(starts, len(values))
    for s, e in zip(bounds[:-1], bounds[1:]):
        out[s:e] = _prior_share_below_group(values[s:e], window)
    return out


def compute_vol_index_90d(chain: pd.DataFrame, target_days: int) -> pd.DataFrame:
    """Constant-``target_days`` model-free vol index off the raw chain frame.

    Args:
        chain: fetch_vol_index_rows frame (the vol-index pipeline's input).
        target_days: the constant maturity in calendar days (90 = VIX3M).

    Returns:
        [date, underlying_code, dte_near_90d, dte_far_90d, vol_index_90d]
        — vol points; dte_far_90d NULL on the single-expiry fallback.
    """
    cols = ["date", "underlying_code", "dte_near_90d", "dte_far_90d",
            "vol_index_90d"]
    if chain.empty:
        return pd.DataFrame(columns=cols)
    exp_var = _expiry_variances(_strike_level_frame(chain))
    if exp_var.empty:
        return pd.DataFrame(columns=cols)
    term = _constant_maturity(exp_var, target_days).rename(
        columns={"dte_near": "dte_near_90d", "dte_far": "dte_far_90d"},
    )
    term["vol_index_90d"] = 100.0 * np.sqrt(term["variance"].clip(lower=0.0))
    # A non-positive interpolated variance prices no index (the 30d pipeline
    # drops the same rows); an absent term row leaves NULLs after the merge.
    term = term.loc[
        term["variance"].notna() & (term["variance"] > 0.0)
    ]
    return term[cols].reset_index(drop=True)


class VolIndexStatsComputer:
    """Builds the vol-index statistics rows.

    ``run`` takes the stored 30d vol index joined to the spot close and the
    raw chain (for the 90d leg), and returns one
    ``VOL_INDEX_STATS_RESULT_COLUMNS`` row per (underlying_code, date) of
    the vol index — full history in, the caller filters to its missing
    pairs (every column at date t depends only on rows <= t, so a stored
    row never needs re-writing).
    """

    def __init__(self, params: VolIndexStatsParams | None = None) -> None:
        self.params = params or VolIndexStatsParams()

    def run(self, vol_index: pd.DataFrame, chain: pd.DataFrame) -> pd.DataFrame:
        """Compute the vol-index statistics.

        Args:
            vol_index: [underlying_code, date, vol_index_30d, close] — every
                stored options_vol_index row LEFT-joined to
                options_spot_daily.close (dates datetime64).
            chain: fetch_vol_index_rows frame — the 90d leg's source.

        Returns:
            DataFrame with VOL_INDEX_STATS_RESULT_COLUMNS (dates
            datetime64; dte_* nullable Int64 at this emit boundary).
        """
        p = self.params
        if vol_index.empty:
            return pd.DataFrame(columns=VOL_INDEX_STATS_RESULT_COLUMNS)

        term90 = compute_vol_index_90d(chain, p.target_days_90)
        frame = vol_index.merge(term90, on=_PAIR_KEY, how="left")
        frame = frame.sort_values(
            ["underlying_code", "date"], ignore_index=True,
        )
        level = frame["vol_index_30d"]

        # ---- volatility risk premium --------------------------------------
        # Log levels — spot <= 0 / NaN propagates NaN, killing that
        # session's return (groupby diff: never a cross-gap return).
        spot_ok = frame["close"].notna() & frame["close"].gt(0.0)
        frame["_log_close"] = np.log(frame["close"].where(spot_ok))
        frame["_ret"] = frame.groupby("underlying_code", sort=False)[
            "_log_close"
        ].diff()
        rv = grouped_rolling_agg(
            frame, ["underlying_code"], "_ret",
            window=p.rv_window, agg="std", ddof=1,
        )
        frame["rv_20"] = rv * np.sqrt(p.trading_days) * 100.0
        frame["vrp_20"] = level - frame["rv_20"]

        # ---- relative position: rolling z-scores ---------------------------
        for w in p.z_windows:
            mean = grouped_rolling_agg(
                frame, ["underlying_code"], "vol_index_30d",
                window=w, agg="mean",
            )
            std = grouped_rolling_agg(
                frame, ["underlying_code"], "vol_index_30d",
                window=w, agg="std", ddof=1,
            )
            frame[f"vol_z_{w}"] = (level - mean) / std
        frame[f"vol_pct_rank_{p.pct_window}"] = _prior_share_below(
            frame, p.pct_window,
        )

        # ---- term structure -------------------------------------------------
        with np.errstate(invalid="ignore", divide="ignore"):
            frame["term_ratio_30_90"] = level / frame["vol_index_90d"]

        result = frame[VOL_INDEX_STATS_RESULT_COLUMNS].copy()
        # nullable Int64 at the emit boundary only (cudf-dtypes rule)
        result["dte_near_90d"] = result["dte_near_90d"].astype("Int64")
        result["dte_far_90d"] = result["dte_far_90d"].astype("Int64")
        return result.sort_values(
            ["date", "underlying_code"], ignore_index=True,
        )
