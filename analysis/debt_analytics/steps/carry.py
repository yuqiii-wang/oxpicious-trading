"""Carry & roll-down step — each ChinaBond treasury tenor's carry over
the DR007 fixing, its one-year roll-down on the day's curve and their
sum -> analysis.debt_carry.

Layout per cudf-dtypes: whole-frame pandas (GPU) — the join, then
elementwise arithmetic on frame columns. The roll-down's one-year-
shorter yield is read linearly between the neighbouring published
tenors (a chord approximation of ChinaBond's Hermite curve through the
same nodes); the duration is the closed form of a par bond's modified
duration (annual coupons)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from analysis.debt_analytics import config
from analysis.debt_analytics.data_definitions import CARRY_OUT_COLUMNS


class CarryStep:
    """Builds the analysis.debt_carry frame from the treasury curve
    frame (the config's tenor columns) and the repo-fixing frame."""

    def __init__(self, cfg: config.DebtAnalyticsConfig, curve: pd.DataFrame,
                 fixing: pd.DataFrame) -> None:
        self.cfg = cfg
        self.curve = curve
        self.fixing = fixing

    def build(self) -> pd.DataFrame:
        columns = list(self.cfg.curve_columns)
        if self.curve.empty or self.fixing.empty:
            return pd.DataFrame(columns=CARRY_OUT_COLUMNS)
        out = self.curve[["date", *columns]].merge(
            self.fixing[["date", "funding_rate"]], on="date", how="inner")
        out = out.dropna(subset=[*columns, "funding_rate"])
        if out.empty:
            return pd.DataFrame(columns=CARRY_OUT_COLUMNS)
        out = out.sort_values("date").reset_index(drop=True)

        tenors = self.cfg.curve_tenors
        for col, _ in tenors:
            out[f"carry_{col[3:]}"] = out[col] - out["funding_rate"]
        # the first tenor has no one-year-shorter curve point to roll to
        for index in range(1, len(tenors)):
            col, years = tenors[index]
            prev_col, prev_years = tenors[index - 1]
            weight = ((years - 1.0) - prev_years) / (years - prev_years)
            shorter_yield = out[prev_col] + weight * (out[col] - out[prev_col])
            out[f"rolldown_{col[3:]}"] = (
                out[col] - shorter_yield) * self._modified_duration(out[col], years)
        for index, (col, _) in enumerate(tenors):
            suffix = col[3:]
            out[f"excess_return_{suffix}"] = out[f"carry_{suffix}"]
            if index > 0:
                out[f"excess_return_{suffix}"] = (
                    out[f"excess_return_{suffix}"] + out[f"rolldown_{suffix}"])
        return out[CARRY_OUT_COLUMNS]

    # -- pieces ----------------------------------------------------------

    @staticmethod
    def _modified_duration(yield_pct: pd.Series, years: float) -> pd.Series:
        """Modified duration of a par bond at ``yield_pct`` (in %) with
        annual coupons over ``years``: Macaulay (1 − (1+y)^(−T)) / y,
        divided by (1 + y). A zero coupon rate degenerates to T."""
        rate = yield_pct / 100.0
        growth = 1.0 + rate
        macaulay = (1.0 - growth ** (-years)) / rate
        return pd.Series(
            np.where(rate == 0.0, years, macaulay / growth), name=yield_pct.name)
