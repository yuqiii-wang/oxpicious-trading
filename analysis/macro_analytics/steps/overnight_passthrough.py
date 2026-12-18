"""Overnight pass-through step (隔夜外盘传导) — each index's open gap,
day and open→close log return against the US / global overnight window
(the sessions labelled in [prev bar date, date), the information known
at the CN open): the rolling corr / beta per window, the expanding and
the calendar-year corr -> analysis.macro_overnight_passthrough, plus the
2s10s curve lead record.

Layout per cudf-dtypes: whole-frame pandas (GPU) through the shared
grouped_shift / grouped_rolling_agg helpers and grouped cumsums — no
host core. The overnight window comes from steps.session_calendar (two
row-order-preserving left merges onto a calendar-day grid); every
correlation restates the Pearson formula from running SUMS
(steps.pair_stats — cuDF does not implement ``rolling().corr()``).

Besides the table columns the built frame keeps two helper columns for
the market regime step: ``_curve_x`` / ``_curve_y``, the 2s10s curve lead
pair (the spread change 20 rows earlier, the 20-row return that
followed). The names stay clear of the ``_<tag>_x`` pair-product prefix
(steps.pair_stats), which would overwrite them.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.df_utils import grouped_shift

from analysis.macro_analytics import config
from analysis.macro_analytics.data_definitions import OVERNIGHT_PASSTHROUGH_OUT_COLUMNS
from analysis.macro_analytics.steps import pair_stats
from analysis.macro_analytics.steps.session_calendar import SessionCalendar


class OvernightPassthroughStep:
    """Builds the analysis.macro_overnight_passthrough frame from the
    scoped indices' bars and the US / global overnight calendar."""

    def __init__(self, cfg: config.MacroAnalyticsConfig, bars: pd.DataFrame,
                 calendar: SessionCalendar) -> None:
        self.cfg = cfg
        self.bars = bars
        self.calendar = calendar
        # every bar with a return (the policy events' equity leg)
        self.return_bars: pd.DataFrame = pd.DataFrame()
        self.frame: pd.DataFrame = pd.DataFrame(
            columns=OVERNIGHT_PASSTHROUGH_OUT_COLUMNS)

    # -- public -------------------------------------------------------------

    def build(self) -> pd.DataFrame:
        """The per-index frame: the table columns (in OUT_COLUMNS order,
        then the calendar / lead helper columns) over the REAL-open rows.
        ``self.return_bars`` is set along the way."""
        cfg = self.cfg
        if self.bars.empty or self.calendar.empty:
            return self.frame
        bars = self.bars.sort_values(["code", "date"]).reset_index(drop=True)
        grouped_shift(bars, "code", ["close", "date"],
                      out_names=["prev_close", "prev_date"], sort=False)
        bars = bars[bars["close"].notna() & bars["prev_close"].notna()]
        bars = bars.reset_index(drop=True)
        bars["ret_pct"] = 100.0 * np.log(bars["close"] / bars["prev_close"])
        self.return_bars = bars

        out = bars.loc[self._real_open(bars)].reset_index(drop=True)
        if out.empty:
            return self.frame
        out["_year"] = out["date"].dt.year
        out["open_gap_pct"] = 100.0 * np.log(out["open"] / out["prev_close"])
        out["intraday_pct"] = 100.0 * np.log(out["close"] / out["open"])

        series = [*cfg.passthrough_drivers, *cfg.passthrough_yield_drivers,
                  cfg.curve_lead_series]
        out = self.calendar.attach(out, "date", "prev_date", series=series)
        out = out.rename(columns={
            **{f"o_{d}": f"{d}_overnight_pct" for d in cfg.passthrough_drivers},
            **{f"o_{d}": f"{d}_overnight_bp" for d in cfg.passthrough_yield_drivers},
        })

        self._attach_spx_pairs(out)
        self._attach_driver_cap(out)
        self._attach_curve_lead(out)
        out = out.drop(columns=["prev_close", "_year"])
        self.frame = out
        return out

    # -- the real-open filter --------------------------------------------------

    @staticmethod
    def _real_open(bars: pd.DataFrame) -> pd.Series:
        """True where the bar's open is REAL: not source-estimated
        (is_ohl_estimated) and not the synthetic flat bar (open = prev
        close, high = low = close) the build emits for close-only rows."""
        o, h, l, c, pc = (bars[k] for k in
                          ("open", "high", "low", "close", "prev_close"))
        synth = (o == pc) & (h == l) & (l == c) & (o == c)
        return ((~bars["is_ohl_estimated"]) & (~synth)
                & o.notna() & (o > 0.0) & (pc > 0.0))

    # -- the S&P 500 pairs ------------------------------------------------------

    def _attach_spx_pairs(self, out: pd.DataFrame) -> None:
        """Rolling (per window, incl. the 5y cap window) / calendar-year
        corr of the open gap, the day return and the open→close move
        with the overnight S&P 500; the gap also carries its OLS beta.
        (The one-time EXPANDING corr at the cap's slot — 2026-12-15
        lookback cap — is the cap window itself.)"""
        cfg = self.cfg
        x_col = f"{cfg.passthrough_headline}_overnight_pct"
        keys = [out["code"]]
        for tag, y_col, stem in (("gap", "open_gap_pct", "gap"),
                                 ("close", "ret_pct", "close"),
                                 ("intraday", "intraday_pct", "intraday")):
            pair_stats.attach_pair(out, tag, x_col, y_col)
            for window in [*cfg.passthrough_windows, cfg.passthrough_cap_window]:
                corr, beta = pair_stats.grouped_rolling_pair(
                    out, "code", tag, window, min_pairs=window // 2)
                out[f"corr_{stem}_{window}"] = corr
                if tag == "gap":
                    out[f"beta_{stem}_{window}"] = beta
            if tag in ("gap", "close"):
                corr, _ = pair_stats.grouped_expanding_pair(
                    out, [*keys, out["_year"]], tag,
                    min_pairs=cfg.passthrough_min_ytd)
                out[f"ytd_corr_{stem}"] = corr
            pair_stats.drop_pair(out, tag)

    # -- the other overnight drivers --------------------------------------------

    def _attach_driver_cap(self, out: pd.DataFrame) -> None:
        """The corr of the day return with each other overnight driver
        over the 5y cap window (was EXPANDING since the index's first
        row)."""
        cfg = self.cfg
        window = cfg.passthrough_cap_window
        for driver in cfg.passthrough_expanding_drivers:
            x_col = (f"{driver}_overnight_pct" if driver in cfg.passthrough_drivers
                     else f"{driver}_overnight_bp")
            pair_stats.attach_pair(out, driver, x_col, "ret_pct")
            corr, _ = pair_stats.grouped_rolling_pair(
                out, "code", driver, window, min_pairs=window // 2)
            out[f"corr_close_{driver}_1260"] = corr
            pair_stats.drop_pair(out, driver)

    # -- the 2s10s curve lead ---------------------------------------------------

    def _attach_curve_lead(self, out: pd.DataFrame) -> None:
        """The trailing ``curve_lead_change_rows`` change of the US 2s10s
        spread known at the CN open, and its record against the
        ``curve_lead_horizon``-row return that follows it once the change
        is that many rows old (closed windows only): rolling corrs — the
        step window and the 5y cap window (the one-time EXPANDING corr
        at the cap's slot, 2026-12-15 lookback cap). The pair stays on
        the frame as ``_curve_x`` / ``_curve_y`` for the market regime
        step."""
        cfg = self.cfg
        rows, horizon = cfg.curve_lead_change_rows, cfg.curve_lead_horizon
        level = f"lvl_{cfg.curve_lead_series}"
        change_col = f"{cfg.curve_lead_series}_{rows}d_bp"
        grouped_shift(out, "code", [level], out_names=["_level_lag"],
                      periods=rows, sort=False)
        out[change_col] = out[level] - out["_level_lag"]
        grouped_shift(out, "code", [change_col], out_names=["_curve_x"],
                      periods=rows, sort=False)
        grouped_shift(out, "code", ["close"], out_names=["_close_lag"],
                      periods=horizon, sort=False)
        out["_curve_y"] = 100.0 * np.log(out["close"] / out["_close_lag"])
        pair_stats.attach_pair(out, "lead", "_curve_x", "_curve_y")
        corr, _ = pair_stats.grouped_rolling_pair(
            out, "code", "lead", cfg.curve_lead_window,
            min_pairs=cfg.curve_lead_window // 2)
        out[f"lead_corr_{cfg.curve_lead_window}"] = corr
        window = cfg.curve_lead_cap_window
        corr, _ = pair_stats.grouped_rolling_pair(
            out, "code", "lead", window, min_pairs=window // 2)
        out["lead_corr_1260"] = corr
        pair_stats.drop_pair(out, "lead")
        out.drop(
            columns=[f"o_{cfg.curve_lead_series}", level, "_level_lag",
                      "_close_lag"],
            inplace=True)
