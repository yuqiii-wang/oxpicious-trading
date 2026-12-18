"""Equity-bond premium step (股债性价比) — each index's earnings
yield over the 10Y CGB yield with its rolling channel and its own-
history percentile rank -> analysis.debt_equity_premium.

The percentile rank is a TRAILING window since the 2026-12-15 lookback
cap (was EXPANDING over the index's whole history): today's erp ranked
among the trailing ``erp_pct_rank_window`` rows ending at it, today
included (the rolling-rank pandas convention; NULL below
``erp_min_obs`` observations in the window).

Layout per cudf-dtypes: the whole step is whole-frame pandas (GPU,
through the shared grouped_rolling_agg / grouped_rolling_rank_pct
helpers) — no host core left."""
from __future__ import annotations

import pandas as pd

from _common.df_utils import grouped_rolling_agg, grouped_rolling_rank_pct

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
        out["erp_pct_rank"] = grouped_rolling_rank_pct(
            out, ["code"], "erp", window=self.cfg.erp_pct_rank_window,
            min_periods=min_obs)
        return out[EQUITY_PREMIUM_OUT_COLUMNS]
