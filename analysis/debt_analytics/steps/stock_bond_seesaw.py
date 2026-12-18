"""Stock-bond see-saw step (股债跷跷板) — each index's daily return
against the ChinaBond treasury yield's change: the rolling correlation
and regression beta per tenor per window, the expanding correlation since
the index's first row and the calendar-year (YTD) correlation ->
analysis.debt_stock_bond_seesaw.

Layout per cudf-dtypes: the join, the per-index first differences and
every rolling / expanding / YTD statistic are whole-frame pandas (GPU,
through the shared grouped_shift / grouped_rolling_agg helpers and
grouped cumsums) — no host core. The correlations restate the Pearson
formula from running SUMS (n, Sx, Sy, Sxx, Syy, Sxy) rather than pandas'
``rolling().corr()``, which cuDF does not implement: over a
pairwise-complete window (both legs masked to NaN wherever either is
missing, so every sum counts the same rows) the sums are exact.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.df_utils import grouped_rolling_agg, grouped_shift

from analysis.debt_analytics import config
from analysis.debt_analytics.data_definitions import STOCK_BOND_SEESAW_OUT_COLUMNS

# The five running sums (in this order) a window's Pearson corr / OLS
# slope restate from: Sx, Sy, Sxx, Syy, Sxy.
_SUM_KINDS = ("x", "y", "xx", "yy", "xy")


def _pair_columns(suffix: str) -> list[str]:
    """The frame columns holding one tenor's pair products (``_SUM_KINDS``
    order) — set up by ``_attach_pair_products``."""
    return [f"_{suffix}_{kind}" for kind in _SUM_KINDS]


class StockBondSeesawStep:
    """Builds the analysis.debt_stock_bond_seesaw frame from the scoped
    indices' close frame and the treasury curve frame."""

    def __init__(self, cfg: config.DebtAnalyticsConfig, bars: pd.DataFrame,
                 curve: pd.DataFrame) -> None:
        self.cfg = cfg
        self.bars = bars
        self.curve = curve

    # -- public -------------------------------------------------------------

    def build(self) -> pd.DataFrame:
        cfg = self.cfg
        tenors = list(cfg.seesaw_tenors)
        if self.bars.empty or self.curve.empty:
            return pd.DataFrame(columns=STOCK_BOND_SEESAW_OUT_COLUMNS)

        out = self.bars[["code", "date", "close"]].merge(
            self.curve[["date", *tenors]], on="date", how="inner")
        out = out.dropna(subset=["close", cfg.seesaw_headline])
        if out.empty:
            return pd.DataFrame(columns=STOCK_BOND_SEESAW_OUT_COLUMNS)
        # Sorted (code, date) ONCE — every helper below runs sort=False
        # over this order (the groupby keeps it).
        out = out.sort_values(["code", "date"]).reset_index(drop=True)
        out["_year"] = out["date"].dt.year

        # ---- the two legs: first differences over the index's own rows ----
        grouped_shift(out, "code", ["close", *tenors], periods=1, sort=False)
        out["ret_pct"] = 100.0 * (out["close"] / out["close_shift"] - 1.0)
        for col in tenors:
            out[f"dy_{col[3:]}_bp"] = (out[col] - out[f"{col}_shift"]) * 100.0

        # ---- per tenor: the pairwise-complete pairs, then the stats -------
        for col in tenors:
            suffix = col[3:]
            self._attach_pair_products(out, suffix)
            for window in cfg.seesaw_windows:
                self._attach_rolling(out, suffix, window)
            self._attach_cap_window(out, suffix)
            self._attach_ytd(out, suffix)

        return out[list(STOCK_BOND_SEESAW_OUT_COLUMNS)]

    # -- pairwise-complete running sums ---------------------------------------

    @staticmethod
    def _attach_pair_products(out: pd.DataFrame, suffix: str) -> None:
        """One tenor's x (return) / y (Δyield) pair, both masked to NaN
        wherever either leg is missing, and their squares and product —
        the columns every window statistic sums."""
        x, y = out["ret_pct"], out[f"dy_{suffix}_bp"]
        both = x.notna() & y.notna()
        out[f"_{suffix}_x"] = x.where(both)
        out[f"_{suffix}_y"] = y.where(both)
        out[f"_{suffix}_xx"] = out[f"_{suffix}_x"] ** 2
        out[f"_{suffix}_yy"] = out[f"_{suffix}_y"] ** 2
        out[f"_{suffix}_xy"] = out[f"_{suffix}_x"] * out[f"_{suffix}_y"]

    @staticmethod
    def _restate(n: pd.Series, sx: pd.Series, sy: pd.Series,
                 sxx: pd.Series, syy: pd.Series, sxy: pd.Series,
                 min_n: int) -> tuple[pd.Series, pd.Series]:
        """(corr, beta) of the window from its running sums — the Pearson
        formula and the OLS slope cov / var(x) in one pass. NULL below
        ``min_n`` pairs, and for corr where a leg has no variance in the
        window (a flat leg has no correlation)."""
        enough = n >= min_n
        mx, my = sx / n, sy / n
        cov = sxy / n - mx * my
        vx = sxx / n - mx ** 2
        vy = syy / n - my ** 2
        positive = enough & (vx > 0) & (vy > 0)
        corr = (cov / np.sqrt(np.maximum(vx * vy, 0.0))).where(positive)
        beta = (cov / vx).where(enough & (vx > 0))
        return corr, beta

    @staticmethod
    def _cumulative(out: pd.DataFrame, suffix: str, keys: list) -> list[pd.Series]:
        """The pair count and the five running sums of one tenor, each a
        cumsum over ``keys`` (an index's whole history, or its calendar
        year). A missing pair adds 0 — the sums keep running."""
        x = out[f"_{suffix}_x"]
        n = x.notna().astype("float64").groupby(keys, sort=False).cumsum()
        sums = [out[c].fillna(0.0).groupby(keys, sort=False).cumsum()
                for c in _pair_columns(suffix)]
        return [n, *sums]

    # -- rolling (trailing W rows, >= W/2 pairs) ------------------------------

    def _attach_rolling(self, out: pd.DataFrame, suffix: str,
                        window: int) -> None:
        min_pairs = window // 2
        x_col = f"_{suffix}_x"
        n = grouped_rolling_agg(out, "code", x_col, window,
                                min_periods=min_pairs, agg="count", sort=False)
        sums = [grouped_rolling_agg(out, "code", c, window,
                                    min_periods=min_pairs, agg="sum", sort=False)
                for c in _pair_columns(suffix)]
        corr, beta = self._restate(n, *sums, min_n=min_pairs)
        out[f"corr_{suffix}_{window}"] = corr
        out[f"beta_{suffix}_{window}"] = beta

    # -- the 5y cap window (trailing 1260 rows, >= half the pairs) -----------

    def _attach_cap_window(self, out: pd.DataFrame, suffix: str) -> None:
        """The trailing-window corr at the lookback cap (2026-12-15; was
        EXPANDING since the index's first row, >= 120 pairs) — the same
        construction as ``_attach_rolling`` at the cap window."""
        window = self.cfg.seesaw_cap_window
        min_pairs = window // 2
        x_col = f"_{suffix}_x"
        n = grouped_rolling_agg(out, "code", x_col, window,
                                min_periods=min_pairs, agg="count", sort=False)
        sums = [grouped_rolling_agg(out, "code", c, window,
                                    min_periods=min_pairs, agg="sum", sort=False)
                for c in _pair_columns(suffix)]
        corr, _ = self._restate(n, *sums, min_n=min_pairs)
        out[f"corr_{suffix}_1260"] = corr

    # -- calendar year (YTD through the row, >= min_ytd pairs) ---------------

    def _attach_ytd(self, out: pd.DataFrame, suffix: str) -> None:
        corr, _ = self._restate(
            *self._cumulative(out, suffix, [out["code"], out["_year"]]),
            min_n=self.cfg.seesaw_min_ytd)
        out[f"ytd_corr_{suffix}"] = corr
