"""Market regime step (外盘传导机制 — 半年度) — per calendar half-year,
whether the US → CN overnight pass-through worked and what else changed
with it: the cross-index MEDIANS of the within-period pass-through
correlations (the study's finding: the pass-through is regime-dependent —
it broke in 2024 when CN policy took the wheel), the rates pass-through
of the period, the CN realized-vol regime, the US / global
co-movements and the curve lead record ->
analysis.macro_market_regime.

Layout per cudf-dtypes: whole-frame pandas, no host core. The per-index
period statistics are ONE grouped SUM pass of every pair's products over
(code, half-year) restated from the sums (steps.pair_stats), the
cross-index medians a grouped median of the small (code, period) frame;
the market statistics are grouped sums / means of the ~2k-row market
frames. A period's dates are the ChinaBond curve dates.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.df_utils import safe_columns

from analysis.macro_analytics import config
from analysis.macro_analytics.data_definitions import MARKET_REGIME_OUT_COLUMNS
from analysis.macro_analytics.steps import pair_stats

# The US / global co-movements of a period — the period mean of the
# rolling corr of the two session changes: (tag, x series, y series).
CO_MOVEMENTS: tuple[tuple[str, str, str], ...] = (
    ("spx_us10", "spx", "us10"),   # the US stock-bond co-movement
    ("gc_us10", "gc", "us10"),     # gold vs US rates
    ("gc_dxy", "gc", "dxy"),       # gold vs the dollar
    ("btc_ixic", "btc", "ixic"),   # crypto vs NASDAQ
)
_CO_OUTPUT: dict[str, str] = {
    "spx_us10": "us_spx_us10y_corr",
    "gc_us10": "gc_us10y_corr",
    "gc_dxy": "gc_dxy_corr",
    "btc_ixic": "btc_ixic_corr",
}


def half_year(dates: pd.Series) -> pd.Series:
    """The calendar half-year key of a datetime column — year * 2 + (month
    > 6) — as int64 (cudf-safe: no ``.dt.to_period``)."""
    return dates.dt.year * 2 + (dates.dt.month > 6).astype("int64")


class MarketRegimeStep:
    """Builds the analysis.macro_market_regime frame from the per-index
    pass-through frame, the market daily frame and the US / global
    session changes."""

    def __init__(self, cfg: config.MacroAnalyticsConfig,
                 passthrough_frame: pd.DataFrame, daily_frame: pd.DataFrame,
                 changes: pd.DataFrame) -> None:
        self.cfg = cfg
        self.passthrough = passthrough_frame
        self.daily = daily_frame
        self.changes = changes
        self.frame: pd.DataFrame = pd.DataFrame(columns=MARKET_REGIME_OUT_COLUMNS)

    # -- public -------------------------------------------------------------

    def build(self) -> pd.DataFrame:
        cfg = self.cfg
        if self.passthrough.empty or self.daily.empty:
            return self.frame
        periods = self._periods(self.daily)
        index_medians, counts = self._index_period_medians()
        rates, spreads = self._market_period_stats(self.daily)
        co_movements = self._co_movements(self.changes)
        out = (periods
               .merge(counts, on="_period", how="left")
               .merge(index_medians, on="_period", how="left")
               .merge(rates, on="_period", how="left")
               .merge(spreads, on="_period", how="left")
               .merge(co_movements, on="_period", how="left"))
        out = out.drop(columns=["_period"]).rename(columns={
            "gap_corr": f"{cfg.passthrough_headline}_corr_gap_median",
            "close_corr": f"{cfg.passthrough_headline}_corr_close_median",
            "intraday_corr": f"{cfg.passthrough_headline}_corr_intraday_median",
            "gap_beta": f"{cfg.passthrough_headline}_beta_gap_median",
            **{f"{d}_corr": f"{d}_corr_close_median"
               for d in cfg.passthrough_expanding_drivers},
            "cn10_corr": "cn_seesaw_corr_median",
            "vol": "cn_vol_median_pct",
            "lead_corr": "curve20_lead_corr_median",
            "_close_pos": f"{cfg.passthrough_headline}_corr_close_share_pos",
            "_lead_pos": "curve20_lead_share_pos",
        })
        present = set(safe_columns(out))
        for col in MARKET_REGIME_OUT_COLUMNS:
            if col not in present:
                out[col] = np.nan
        self.frame = out
        return out

    # -- the periods -------------------------------------------------------

    def _periods(self, daily: pd.DataFrame) -> pd.DataFrame:
        """One row per half-year on the ChinaBond curve dates: the period
        key, its first / last curve date and its session count."""
        dates = daily["date"]
        period = half_year(dates).rename("_period")
        periods = pd.DataFrame({
            "_period": period,
            "date": dates.groupby(period, sort=False).transform("first"),
            "end_date": dates.groupby(period, sort=False).transform("last"),
            "n_sessions": period.groupby(period, sort=False).transform("size"),
        })
        return periods.drop_duplicates().reset_index(drop=True)

    # -- the per-index period medians ----------------------------------------

    def _index_period_medians(self) -> tuple[pd.DataFrame, pd.DataFrame]:
        """(the cross-index medians per period, the per-period index
        count) of the within-period pass-through statistics — every index
        with >= regime_min_rows real-open rows in the period."""
        cfg = self.cfg
        headline = f"{cfg.passthrough_headline}_overnight_pct"
        keep = ["code", "date", "ret_pct", "open_gap_pct", "intraday_pct",
                headline, "_curve_x", "_curve_y"]
        keep += [f"{d}_overnight_pct" for d in cfg.passthrough_expanding_drivers
                 if d in cfg.passthrough_drivers]
        keep += [f"{d}_overnight_bp" for d in cfg.passthrough_expanding_drivers
                 if d in cfg.passthrough_yield_drivers]
        frame = self.passthrough[keep].merge(
            self.daily[["date", "cn10_day_bp"]], on="date", how="left")
        frame["_period"] = half_year(frame["date"])

        pairs = [("gap", headline, "open_gap_pct"),
                 ("close", headline, "ret_pct"),
                 ("intraday", headline, "intraday_pct")]
        pairs += [(d, col, "ret_pct") for d, col in (
            (d, f"{d}_overnight_pct" if d in cfg.passthrough_drivers
             else f"{d}_overnight_bp")
            for d in cfg.passthrough_expanding_drivers)]
        pairs += [("cn10", "cn10_day_bp", "ret_pct"),
                  ("lead", "_curve_x", "_curve_y")]
        for tag, x_col, y_col in pairs:
            pair_stats.attach_pair(frame, tag, x_col, y_col)
        frame["_ret_sq"] = frame["ret_pct"] ** 2
        frame["_ret_n"] = frame["ret_pct"].notna().astype("float64")

        stats = pair_stats.group_sums(
            frame, ["code", "_period"], [tag for tag, _x, _y in pairs],
            extra=["ret_pct", "_ret_sq", "_ret_n"]).reset_index()
        for tag, _x, _y in pairs:
            corr, beta = pair_stats.restate_rows(stats, tag, min_n=cfg.regime_min_pairs)
            stats[f"{tag}_corr"], stats[f"{tag}_beta"] = corr, beta
        mean = stats["ret_pct"] / stats["_ret_n"]
        var = stats["_ret_sq"] / stats["_ret_n"] - mean ** 2
        stats["vol"] = (np.sqrt(np.maximum(var, 0.0))
                        * np.sqrt(float(cfg.trading_days_per_year)))

        pop = stats.loc[stats["_ret_n"] >= cfg.regime_min_rows].reset_index(drop=True)
        for pos_col, corr_col in (("_close_pos", "close_corr"),
                                  ("_lead_pos", "lead_corr")):
            pop[pos_col] = (pop[corr_col] > 0).astype("float64").where(
                pop[corr_col].notna())
        metric_cols = ["gap_corr", "close_corr", "intraday_corr", "gap_beta",
                       "cn10_corr", "vol", "lead_corr", "_close_pos", "_lead_pos"]
        metric_cols += [f"{d}_corr" for d in cfg.passthrough_expanding_drivers]
        medians = pop.groupby("_period", sort=False)[metric_cols].median()
        shares = pop.groupby("_period", sort=False)[["_close_pos", "_lead_pos"]].mean()
        medians = (medians.drop(columns=["_close_pos", "_lead_pos"])
                   .reset_index()
                   .merge(shares.reset_index(), on="_period", how="left"))
        counts = (pop.groupby("_period", sort=False)["_ret_n"].size()
                  .rename("n_codes").reset_index())
        return medians, counts

    # -- the market period statistics ----------------------------------------

    def _market_period_stats(self, daily: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
        """(the period rates pass-through, the period mean term spread and
        CN-US spread) off the market daily frame."""
        cfg = self.cfg
        frame = daily.copy()
        frame["_period"] = half_year(frame["date"])
        us10 = f"{cfg.market_daily_yield_drivers[0]}_overnight_bp"
        pair_stats.attach_pair(frame, "pt", us10, "cn10_day_bp")
        frame["_spread_n"] = frame["cn_us_spread_10y"].notna().astype("float64")
        frame["_spread_x"] = frame["cn_us_spread_10y"].fillna(0.0)
        frame["_term_n"] = frame[f"lvl_{cfg.curve_lead_series}"].notna().astype("float64")
        frame["_term_x"] = frame[f"lvl_{cfg.curve_lead_series}"].fillna(0.0)
        sums = pair_stats.group_sums(
            frame, ["_period"], ["pt"],
            extra=["_spread_n", "_spread_x", "_term_n", "_term_x"]).reset_index()
        corr, beta = pair_stats.restate_rows(sums, "pt", min_n=cfg.regime_min_pairs)
        rates = pd.DataFrame({
            "_period": sums["_period"],
            "us10_to_cn10_corr": corr,
            "us10_to_cn10_beta": beta,
        })
        spreads = pd.DataFrame({
            "_period": sums["_period"],
            "term_spread_2s10s_mean_bp": sums["_term_x"] / sums["_term_n"],
            "cn_us_spread_10y_mean_pp": sums["_spread_x"] / sums["_spread_n"],
        })
        return rates, spreads

    # -- the US / global co-movements ----------------------------------------

    def _co_movements(self, changes: pd.DataFrame) -> pd.DataFrame:
        """The period mean of each co-movement's rolling corr, off the
        union session calendar's per-session changes."""
        cfg = self.cfg
        if changes.empty:
            return pd.DataFrame(columns=["_period", *_CO_OUTPUT.values()])
        frame = changes.copy()
        frame["_period"] = half_year(frame["date"])
        window = cfg.regime_smooth_window
        for tag, x, y in CO_MOVEMENTS:
            pair_stats.attach_pair(frame, tag, f"c_{x}", f"c_{y}")
            corr, _ = pair_stats.rolling_pair(frame, tag, window, min_pairs=window // 2)
            frame[tag] = corr
            pair_stats.drop_pair(frame, tag)
        means = frame.groupby("_period", sort=False)[
            [tag for tag, _x, _y in CO_MOVEMENTS]].mean()
        return means.rename(columns=_CO_OUTPUT).reset_index()
