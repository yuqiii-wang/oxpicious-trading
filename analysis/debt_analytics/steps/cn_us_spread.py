"""CN-US treasury spread step (中美利差) — the matched CGB / US Treasury
yields at 2Y / 5Y / 10Y / 30Y and the CGB−UST spreads ->
analysis.debt_cn_us_spread.

The US leg rides stats.us_treasury (the US banking-day calendar), so the
output exists only on common dates: an inner join on date, then
elementwise arithmetic on frame columns (whole-frame pandas per
cudf-dtypes — no host core needed)."""
from __future__ import annotations

import pandas as pd

from analysis.debt_analytics import config
from analysis.debt_analytics.data_definitions import CN_US_SPREAD_OUT_COLUMNS


class CnUsSpreadStep:
    """Builds the analysis.debt_cn_us_spread frame from the CGB curve
    frame and the US Treasury frame."""

    def __init__(self, cfg: config.DebtAnalyticsConfig, curve: pd.DataFrame,
                 us: pd.DataFrame) -> None:
        self.cfg = cfg
        self.curve = curve
        self.us = us

    def build(self) -> pd.DataFrame:
        pairs = self.cfg.cn_us_tenors
        cb_cols = [cb for cb, _, _ in pairs]
        us_cols = [us for _, us, _ in pairs]
        if self.curve.empty or self.us.empty:
            return pd.DataFrame(columns=CN_US_SPREAD_OUT_COLUMNS)
        out = self.curve[["date", *cb_cols]].merge(
            self.us[["date", *us_cols]], on="date", how="inner")
        out = out.dropna(subset=[*cb_cols, *us_cols])
        if out.empty:
            return pd.DataFrame(columns=CN_US_SPREAD_OUT_COLUMNS)
        for cb_col, us_col, suffix in pairs:
            out[f"spread_{suffix}"] = out[cb_col] - out[us_col]
        return (out.sort_values("date").reset_index(drop=True)
                [CN_US_SPREAD_OUT_COLUMNS])
