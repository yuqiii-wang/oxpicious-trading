"""Market daily step (外盘与利率日度传导) — per ChinaBond curve date: the
US / global overnight moves into the CN day, the CGB yield changes, the
rolling US → CN 10Y rates pass-through, the COMEX → SGE gold / silver
pass-through, the CN-US 10Y spread and the liquidity gauges ->
analysis.macro_market_daily.

Layout per cudf-dtypes: whole-frame pandas on a single-series frame (~2k
rows) — plain rolling sums / diffs, no grouped helpers, no host core.
The overnight windows come from steps.session_calendar: the US / global
calendar (sessions labelled before the date) and the CN calendar (known
intraday, through the date).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.df_utils import safe_columns

from analysis.macro_analytics import config
from analysis.macro_analytics.data_definitions import MARKET_DAILY_OUT_COLUMNS
from analysis.macro_analytics.steps import pair_stats
from analysis.macro_analytics.steps.session_calendar import SessionCalendar

# The CN-calendar series keys of the intraday calendar the step reads
# (besides the config's SGE series): the 7D OMO rate, the FDR007 fixing
# and the reverse-repo outstanding balance.
OMO_RATE, REPO_FIXING, REPO_OUTSTANDING = "omo7d", "fdr", "repo"


class MarketDailyStep:
    """Builds the analysis.macro_market_daily frame from the ChinaBond
    treasury curve and the two session calendars."""

    def __init__(self, cfg: config.MacroAnalyticsConfig, curve: pd.DataFrame,
                 calendar: SessionCalendar, cn_calendar: SessionCalendar) -> None:
        self.cfg = cfg
        self.curve = curve
        self.calendar = calendar
        self.cn_calendar = cn_calendar
        self.frame: pd.DataFrame = pd.DataFrame(columns=MARKET_DAILY_OUT_COLUMNS)

    # -- public -------------------------------------------------------------

    def build(self) -> pd.DataFrame:
        """The market frame: the table columns (OUT_COLUMNS order), then
        the helper columns (the carried 2s10s level, the US 10Y overnight
        change, the CGB 10Y change) the market regime step reads."""
        cfg = self.cfg
        if self.curve.empty or self.calendar.empty:
            return self.frame
        us10 = cfg.market_daily_yield_drivers[0]
        out = self.curve.sort_values("date").reset_index(drop=True)
        out["prev_date"] = out["date"].shift(1)
        out["cn10_day_bp"] = 100.0 * out["cb_10y"].diff()
        out["cn30_day_bp"] = 100.0 * out["cb_30y"].diff()

        # ---- the overnight drivers (sessions labelled in [prev, date)) ----
        series = [*cfg.market_daily_drivers, *cfg.market_daily_yield_drivers,
                  cfg.curve_lead_series]
        out = self.calendar.attach(out, "date", "prev_date", series=series)
        out = out.rename(columns={
            **{f"o_{d}": f"{d}_overnight_pct" for d in cfg.market_daily_drivers},
            **{f"o_{d}": f"{d}_overnight_bp" for d in cfg.market_daily_yield_drivers},
        })

        if not self.cn_calendar.empty:
            # ---- the SGE day returns (CN calendar — same date) -----------
            out = self.cn_calendar.attach(
                out, "date", "prev_date", series=list(cfg.sge_pass_through),
                levels=False)
            out = out.rename(columns={
                f"o_{sge}": ret_col
                for sge, (_comex, ret_col, _stem) in cfg.sge_pass_through.items()})
            # ---- the intraday-known policy / funding / liquidity levels --
            out = self.cn_calendar.attach(
                out, "date", series=[OMO_RATE, REPO_FIXING, REPO_OUTSTANDING])

        # ---- the rates pass-through: CGB 10Y on the US 10Y overnight ------
        pair_stats.attach_pair(out, "pt", f"{us10}_overnight_bp", "cn10_day_bp")
        widest = max(cfg.rates_windows)
        for window in cfg.rates_windows:
            corr, beta = pair_stats.rolling_pair(
                out, "pt", window, min_pairs=window // 2)
            out[f"pt_corr_{window}"] = corr
            if window == widest:
                out[f"pt_beta_{window}"] = beta
        pair_stats.drop_pair(out, "pt")
        out["cn_us_spread_10y"] = out["cb_10y"] - out[f"lvl_{us10}"] / 100.0

        # ---- the COMEX → SGE gold / silver pass-through -------------------
        window = cfg.commodity_window
        if not self.cn_calendar.empty:
            for _sge, (comex, ret_col, stem) in cfg.sge_pass_through.items():
                pair_stats.attach_pair(out, stem, f"{comex}_overnight_pct", ret_col)
                corr, beta = pair_stats.rolling_pair(
                    out, stem, window, min_pairs=window // 2)
                out[f"{stem}_corr_{window}"] = corr
                out[f"{stem}_beta_{window}"] = beta
                pair_stats.drop_pair(out, stem)

        # ---- the 2s10s change and the liquidity gauges --------------------
        rows = cfg.term_spread_change_rows
        level = f"lvl_{cfg.curve_lead_series}"
        out["_level_lag"] = out[level].shift(rows)
        out[f"{cfg.curve_lead_series}_{rows}d_bp"] = out[level] - out["_level_lag"]
        if not self.cn_calendar.empty:
            out["fdr007_omo7d_gap_bp"] = 100.0 * (
                out[f"lvl_{REPO_FIXING}"] - out[f"lvl_{OMO_RATE}"])
            # yuan passthrough (2026-12-09 unit consolidation) — the UI
            # converts to 亿 for display
            out["repo_outstanding"] = out[f"lvl_{REPO_OUTSTANDING}"]
        out.drop(columns=["_level_lag", f"o_{cfg.curve_lead_series}"], inplace=True)
        # A CN-calendar leg the source does not carry leaves its columns
        # absent — the write boundary selects the full OUT_COLUMNS list.
        present = set(safe_columns(out))
        for col in MARKET_DAILY_OUT_COLUMNS:
            if col not in present:
                out[col] = np.nan
        self.frame = out
        return out
