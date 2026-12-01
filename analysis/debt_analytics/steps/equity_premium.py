"""Equity-bond premium step (股债性价比) — each index's earnings
yield over the 10Y CGB yield with its rolling channel and expanding
percentile rank -> analysis.debt_equity_premium.

Layout per cudf-dtypes: the join and the rolling mean / std are
whole-frame pandas (GPU, through the shared grouped_rolling_agg
helper). The EXPANDING percentile rank compares every observation with
every earlier one of its index — a row x observation 2-D grid with no
cuDF-native form: the ONE sanctioned host core in this step (the two
columns unwrapped once via host_array at entry, the rank written back
once at exit)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.df_utils import grouped_rolling_agg, host_array

from analysis.debt_analytics import config
from analysis.debt_analytics.data_definitions import EQUITY_PREMIUM_OUT_COLUMNS


class EquityPremiumStep:
    """Builds the analysis.debt_equity_premium frame from the scoped
    indices' PE frame and the treasury curve frame."""

    def __init__(self, cfg: config.DebtAnalyticsConfig, pe: pd.DataFrame,
                 curve: pd.DataFrame) -> None:
        self.cfg = cfg
        self.pe = pe
        self.curve = curve

    def build(self) -> pd.DataFrame:
        if self.pe.empty or self.curve.empty:
            return pd.DataFrame(columns=EQUITY_PREMIUM_OUT_COLUMNS)
        window, min_obs = self.cfg.erp_window, self.cfg.erp_min_obs
        mean_col = f"erp_mean_{window}"
        std_col = f"erp_std_{window}"
        benchmark = self.cfg.erp_benchmark

        out = self.pe[["code", "date", "pe"]].merge(
            self.curve[["date", benchmark]], on="date", how="inner")
        out["earnings_yield"] = 100.0 / out["pe"]
        out["erp"] = out["earnings_yield"] - out[benchmark]
        out = out.sort_values(["code", "date"]).reset_index(drop=True)

        out[mean_col] = grouped_rolling_agg(
            out, ["code"], "erp", window, min_periods=min_obs, agg="mean")
        out[std_col] = grouped_rolling_agg(
            out, ["code"], "erp", window, min_periods=min_obs,
            agg="std", ddof=1)
        out[f"erp_z_{window}"] = (out["erp"] - out[mean_col]) / out[std_col]
        out["erp_pct_rank"] = self._expanding_pct_rank(out, min_obs)
        return out[EQUITY_PREMIUM_OUT_COLUMNS]

    # -- host core ---------------------------------------------------------

    @staticmethod
    def _expanding_pct_rank(frame: pd.DataFrame, min_obs: int) -> pd.Series:
        """Expanding percentile rank of ``erp`` per index: the share of
        the index's observations so far (today's included) that are
        <= today's (0..1), NULL until ``min_obs`` observations. The frame
        is sorted (code, date), so each index is one consecutive block —
        one row x observation comparison grid per block."""
        values = host_array(
            frame["erp"].to_numpy(dtype=np.float64, na_value=np.nan))
        n = len(values)
        rank = np.full(n, np.nan)
        if n == 0:
            return pd.Series(rank, name="erp_pct_rank")
        codes = host_array(frame["code"].to_numpy())
        starts = np.flatnonzero(
            np.concatenate(([True], codes[1:] != codes[:-1])))
        bounds = [*starts.tolist(), n]
        for lo, hi in zip(bounds[:-1], bounds[1:]):
            block = values[lo:hi]
            m = hi - lo
            position = np.arange(m)
            valid = ~np.isnan(block)
            seen = np.cumsum(valid)                       # non-NULL obs through t
            on_or_before = position[None, :] <= position[:, None]
            less_equal = (block[None, :] <= block[:, None]) & valid[None, :]
            count = np.count_nonzero(less_equal & on_or_before, axis=1)
            rank[lo:hi] = np.where(
                (seen >= min_obs) & valid,
                count / np.where(seen > 0, seen, 1),
                np.nan)
        return pd.Series(rank, name="erp_pct_rank")
