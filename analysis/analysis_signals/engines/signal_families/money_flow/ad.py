"""ad — the Accumulation/Distribution family (analysis.analysis_signals.
engines.signal_families.money_flow.ad, 2026-12-07).

The ma-spread money_flow step's A/D increments (analysis.
mov_ave_money_flow — ad_mfv = the day's money flow volume, the
multiplier ((close - low) - (high - close)) / (high - low) times
turnover: Chaikin's Accumulation/Distribution line is their running
total) as rule cells. The line's LEVEL depends on where the history
starts, so the table stores the increments and the oscillator only; the
line is rebuilt here as the per-code running total, and every rule reads
it in its own unit-free scale:

  ad_div         the price / A-D-line divergence — BUY a price LOWER
                 low whose line holds HIGHER (accumulation under the new
                 low), SELL a price HIGHER high whose line is LOWER
                 (distribution under the new high)
  ad_osc_cross   the Chaikin oscillator (EMA3 - EMA10 of the line — the
                 value table's ad_osc) crossing up / down through a
                 buffer, in units of its own trailing mean |ad_osc|
                 (candidates: 0 — the money-flow momentum turn / 0.5 —
                 the confirmed turn); BUY the cross up, SELL the cross
                 down (exit timing)
  ad_mismatch    the line's 20-row change against the price's own
                 20-row change — BUY the line RISING at least z units
                 (its trailing mean |ad_mfv| x 20) while the price did
                 not rise (stealth accumulation under a flat-to-falling
                 price; candidates z over {0.25, 0.5}); SELL the line
                 FALLING while the price did not fall (distribution)

OHLCV needs: turnover + the published high/low — the same as cmf.
"""
from __future__ import annotations

import pandas as pd

from _common.df_utils import grouped_rolling_agg, grouped_shift

from analysis.analysis_signals import config as cfg
from analysis.analysis_signals.engines.rule_base import Candidate
from analysis.analysis_signals.engines.signal_families.money_flow._base import (
    MoneyFlowEntry,
    cross_masks,
    lag,
)
from analysis.trends import REENTRY_EXIT_DAYS

# the trailing-scale normalizers need at least this many rows (the
# window's first third) before a reading is in units of anything
_NORM_MIN_PERIODS = 20


class AdEntry(MoneyFlowEntry):
    """ad — one entry: the divergence + the oscillator cross + the
    trend mismatch. Universe: the requested codes with published-range,
    turnover-bearing money-flow rows."""

    FAMILY = "ad"
    PACKAGE = "money_flow"
    SUB_TYPES = ("ad_div", "ad_osc_cross", "ad_mismatch")

    def run(self, frame: pd.DataFrame) -> tuple[list[dict], list[dict]]:
        rules: list[dict] = []
        history: list[dict] = []
        if frame.empty:
            return rules, history
        keys = ["code"]
        price = frame["price"].astype("float64")
        n_win = cfg.AD_SLOPE_WINDOW

        # ---- the unit-free readings ---------------------------------------
        # the A/D line: the per-code running total of the increments (a
        # row without a published range or turnover adds nothing — its
        # value is missing, the windows simply skip it)
        frame["_ad_line"] = frame.groupby(keys, sort=False)["ad_mfv"].cumsum()
        # the oscillator in units of its own trailing mean |ad_osc|
        # (shifted one row — the scale is trigger-time observable)
        frame["_abs_osc"] = frame["ad_osc"].abs()
        osc_norm = grouped_shift(
            frame.assign(_raw=grouped_rolling_agg(
                frame, keys, "_abs_osc", cfg.AD_OSC_NORM_WINDOW,
                min_periods=_NORM_MIN_PERIODS, agg="mean",
            )), keys, ["_raw"], out_names=["_s"], periods=1,
        )["_s"]
        frame["_osc_z"] = frame["ad_osc"] / osc_norm.where(osc_norm > 0)
        # the line's N-row change in units of the trailing mean |ad_mfv|
        # x N (one typical window of flow); the same unit scales the
        # divergence's depth
        frame["_abs_mfv"] = frame["ad_mfv"].abs()
        mfv_norm = grouped_shift(
            frame.assign(_raw=grouped_rolling_agg(
                frame, keys, "_abs_mfv", cfg.AD_SLOPE_NORM_WINDOW,
                min_periods=_NORM_MIN_PERIODS, agg="mean",
            )), keys, ["_raw"], out_names=["_s"], periods=1,
        )["_s"]
        frame["_ad_unit"] = (mfv_norm * n_win).where(mfv_norm > 0)
        lag(frame, ["_ad_line", "price"], ["_line_lag", "_px_lag"], n_win)
        frame["_ad_slope_z"] = (frame["_ad_line"] - frame["_line_lag"]) \
            / frame["_ad_unit"]
        frame["_px_chg"] = price / frame["_px_lag"] - 1.0

        # ---- the divergence (recorded in flow units — the line's own
        # level is anchor-dependent and unreadable as a number) ---------
        cols = self.attach_divergence(frame, "_ad_line", "_ad_unit", "ad",
                                      normalize=True)
        r, h = self.run_divergence(
            frame, "ad_div", "_ad_line", cols,
            depth_unit="mean |ad_mfv| x slope_window",
            bar_def={"kind": "divergence", "reading": "ad_line",
                     "pivot_half_width": cfg.DIV_PIVOT_HALF_WIDTH,
                     "max_pivot_gap": cfg.DIV_MAX_PIVOT_GAP},
            extra_params={"value_unit": "the line's change from the first "
                         "pivot / (mean |ad_mfv| x slope_window)",
                          "slope_window": n_win},
            normalize=True,
        )
        rules.extend(r)
        history.extend(h)

        # ---- the oscillator cross ----------------------------------------
        z = frame["_osc_z"]
        lag(frame, ["_osc_z"], ["_osc_z1"], 1)
        buys: list[Candidate] = []
        sells: list[Candidate] = []
        for b in cfg.AD_OSC_CROSS_BUFFERS:
            up, _ = cross_masks(z, frame["_osc_z1"], b)
            _, dn = cross_masks(z, frame["_osc_z1"], -b)
            buys.append(Candidate(
                key=f"cross_above_{b:+g}", mask=up, reference=b,
                depth=(z - b) / cfg.AD_DEPTH_UNIT, params={"buffer": b},
            ))
            sells.append(Candidate(
                key=f"cross_below_{-b:+g}", mask=dn, reference=-b,
                depth=(-b - z) / cfg.AD_DEPTH_UNIT, params={"buffer": -b},
            ))
        common = {
            "k": REENTRY_EXIT_DAYS,
            "value_col": "_osc_z",
            "depth_factor": 0.5,
            "extra_params": {
                "fast": 3, "slow": 10,
                "value_unit": "chaikin oscillator / trailing mean |osc|",
                "depth_unit": f"{cfg.AD_DEPTH_UNIT:g} normalized unit",
                "norm_window": cfg.AD_OSC_NORM_WINDOW,
                "candidates_buffers": list(cfg.AD_OSC_CROSS_BUFFERS),
                "bar_def": {"kind": "ad_osc_cross", "fast": 3, "slow": 10,
                            "norm_window": cfg.AD_OSC_NORM_WINDOW},
            },
        }
        r_buy, h_buy = self.run_cells(frame, "ad_osc_cross", "buy", buys,
                                      **common)
        r_sell, h_sell = self.run_cells(frame, "ad_osc_cross", "sell",
                                        sells, **common)
        rules.extend(r_buy + r_sell)
        history.extend(h_buy + h_sell)

        # ---- the trend mismatch -------------------------------------------
        slope = frame["_ad_slope_z"]
        buys = []
        sells = []
        for z0 in cfg.AD_MISMATCH_ZS:
            buys.append(Candidate(
                key=f"rising_{z0:g}",
                mask=((frame["_px_chg"] <= 0) & (slope >= z0)).fillna(False),
                reference=z0, depth=(slope - z0) / cfg.AD_DEPTH_UNIT,
                params={"z": z0},
            ))
            sells.append(Candidate(
                key=f"falling_-{z0:g}",
                mask=((frame["_px_chg"] >= 0) & (slope <= -z0)).fillna(False),
                reference=-z0, depth=(-z0 - slope) / cfg.AD_DEPTH_UNIT,
                params={"z": -z0},
            ))
        common = {
            "k": REENTRY_EXIT_DAYS,
            "value_col": "_ad_slope_z",
            "depth_factor": 0.5,
            "extra_params": {
                "slope_window": n_win,
                "norm_window": cfg.AD_SLOPE_NORM_WINDOW,
                "value_unit": "the line's N-row change / (mean |ad_mfv| x N)",
                "depth_unit": f"{cfg.AD_DEPTH_UNIT:g} normalized unit",
                "candidates_z": list(cfg.AD_MISMATCH_ZS),
                "bar_def": {"kind": "trend_mismatch",
                            "slope_window": n_win,
                            "norm_window": cfg.AD_SLOPE_NORM_WINDOW},
            },
        }
        r_buy, h_buy = self.run_cells(frame, "ad_mismatch", "buy", buys,
                                      **common)
        r_sell, h_sell = self.run_cells(frame, "ad_mismatch", "sell",
                                        sells, **common)
        rules.extend(r_buy + r_sell)
        history.extend(h_buy + h_sell)
        return rules, history
