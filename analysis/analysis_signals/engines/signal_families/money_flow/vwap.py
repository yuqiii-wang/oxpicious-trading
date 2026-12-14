"""vwap — the volume-weighted average price family (analysis.
analysis_signals.engines.signal_families.money_flow.vwap, 2026-12-07).

The ma-spread money_flow step's rolling / month-anchored VWAP (analysis.
mov_ave_money_flow — sum(w*TP)/sum(w) over the last N valid rows with the
share-equivalent weight w = turnover / typical price) as rule cells. VWAP
is the day's volume-weighted average cost: price above it = the average
holder of the window is in profit (the buyers in control), below it = in
loss (the sellers). On daily bars the session VWAP degenerates, so the
family trades the rolling 20-row VWAP (the ~monthly average cost — the
intraday trader's "VWAP held as support" read scaled up), the
month-anchored VWAP (the same sums since the month's first row — the
reference the execution desks benchmark against) and the 20-row
volume-weighted sigma band around it.

  vwap20_cross   BUY the close crossing UP through the rolling VWAP
                 (candidates: any cross / a cross of a RISING VWAP —
                 the average cost itself turning up); SELL the cross
                 DOWN (any / a FALLING VWAP) — exit timing
  vwapmo_cross   the same two crosses of the MONTH-anchored VWAP
  vwap20_stretch BUY the close at least k sigma BELOW the rolling VWAP
                 (vwap_20_dev <= -k, k a per-cell candidate over
                 {1.5, 2.0, 2.5} — the stretched-low reversion); SELL at
                 least k sigma ABOVE (the stretched high, exit timing)
  vwap20_bounce  BUY the trend pullback that HOLDS: the prior 3 closes
                 all above a RISING VWAP, the day's low dips to or
                 through it and the close holds above (support held) —
                 needs the published range (input_mode ohlcv)
  vwap20_reject  SELL the mirror: the prior 3 closes below a FALLING
                 VWAP, the high pops to or through it, the close holds
                 below (resistance held) — needs the published range

The recorded value is the close's gap to the VWAP (price / vwap - 1);
the reference the line crossed (0 in gap units, or the +/-k sigma
level); the confidence depth the gap in band sigma (factor 0.5). The
bounce / reject record the same gap with the depth of the wick's
penetration in band sigma.
"""
from __future__ import annotations

import pandas as pd

from _common.labels import OHLCV_INPUT_CODE

from analysis.analysis_signals import config as cfg
from analysis.analysis_signals.engines.rule_base import Candidate
from analysis.analysis_signals.engines.signal_families.money_flow._base import (
    MoneyFlowEntry,
    cross_masks,
    lag,
)
from analysis.trends import REENTRY_EXIT_DAYS


class VwapEntry(MoneyFlowEntry):
    """vwap — one entry, the five sub types over the rolling / the
    month-anchored VWAP. Universe: the requested codes with turnover-
    bearing money-flow rows (a close + turnover source computes the
    family — the typical price is the close where the range is not
    published)."""

    FAMILY = "vwap"
    PACKAGE = "money_flow"
    SUB_TYPES = ("vwap20_cross", "vwapmo_cross", "vwap20_stretch",
                 "vwap20_bounce", "vwap20_reject")

    def run(self, frame: pd.DataFrame) -> tuple[list[dict], list[dict]]:
        rules: list[dict] = []
        history: list[dict] = []
        if frame.empty:
            return rules, history
        price = frame["price"].astype("float64")
        # the close's relative gap to each VWAP + the band's RELATIVE
        # sigma (gap / relative sigma = the gap in band sigma; NaN on a
        # zero-width band — the depths fill 0 there, never NaN/inf: the
        # confidence formula reads them raw on every trigger row)
        frame["_gap_20"] = price / frame["vwap_20"] - 1.0
        frame["_gap_mo"] = price / frame["vwap_month"] - 1.0
        sig = (frame["vwap_20_sd"] / frame["vwap_20"]).where(
            frame["vwap_20_sd"] > 0)
        sw = cfg.VWAP_SLOPE_WINDOW
        lag(frame, ["price", "vwap_20", "vwap_month"],
            ["_px1", "_vw1", "_vm1"], 1)
        lag(frame, ["vwap_20", "vwap_month"], ["_vw_sw", "_vm_sw"], sw)
        up20, dn20 = cross_masks(price, frame["_px1"],
                                 frame["vwap_20"], frame["_vw1"])
        upmo, dnmo = cross_masks(price, frame["_px1"],
                                 frame["vwap_month"], frame["_vm1"])
        rising20 = (frame["vwap_20"] > frame["_vw_sw"]).fillna(False)
        falling20 = (frame["vwap_20"] < frame["_vw_sw"]).fillna(False)
        rising_mo = (frame["vwap_month"] > frame["_vm_sw"]).fillna(False)
        falling_mo = (frame["vwap_month"] < frame["_vm_sw"]).fillna(False)

        # ---- the crosses --------------------------------------------------
        for sub, up, dn, rising, falling, gap_col, line_col in (
            ("vwap20_cross", up20, dn20, rising20, falling20,
             "_gap_20", "vwap_20"),
            ("vwapmo_cross", upmo, dnmo, rising_mo, falling_mo,
             "_gap_mo", "vwap_month"),
        ):
            r, h = self._cross_sub(frame, sub, up, dn, rising, falling,
                                   gap_col, sig, line_col, sw)
            rules.extend(r)
            history.extend(h)

        # ---- the band stretch --------------------------------------------
        dev = frame["vwap_20_dev"]
        buys: list[Candidate] = []
        sells: list[Candidate] = []
        for k in cfg.VWAP_STRETCH_KS:
            buys.append(Candidate(
                key=f"k{k}", mask=(dev <= -k).fillna(False),
                reference=-k, depth=(-k - dev), params={"k": k},
            ))
            sells.append(Candidate(
                key=f"k{k}", mask=(dev >= k).fillna(False),
                reference=k, depth=(dev - k), params={"k": k},
            ))
        common = {
            "k": REENTRY_EXIT_DAYS,
            "value_col": "vwap_20_dev",
            "depth_factor": 0.5,
            "extra_params": {
                "window": 20,
                "value_unit": "sigma (vwap_20_dev)",
                "depth_unit": "band sigma",
                "candidates_k": list(cfg.VWAP_STRETCH_KS),
                "bar_def": {"kind": "vwap_stretch", "window": 20,
                            "band": "vwap_20_sd"},
            },
        }
        r_buy, h_buy = self.run_cells(frame, "vwap20_stretch", "buy",
                                      buys, **common)
        r_sell, h_sell = self.run_cells(frame, "vwap20_stretch", "sell",
                                        sells, **common)
        rules.extend(r_buy + r_sell)
        history.extend(h_buy + h_sell)

        # ---- the bounce / reject (need the published range) --------------
        r, h = self._slope_subs(frame, price, rising20, falling20, sig, sw)
        rules.extend(r)
        history.extend(h)
        return rules, history

    def _cross_sub(self, frame: pd.DataFrame, sub: str,
                   up: pd.Series, dn: pd.Series, rising: pd.Series,
                   falling: pd.Series, gap_col: str, sig: pd.Series,
                   line_col: str, slope_window: int,
                   ) -> tuple[list[dict], list[dict]]:
        """One cross sub type: BUY the cross up / SELL the cross down of
        ``line_col``, each with the plain cross and the slope-confirmed
        cross (the VWAP itself rising / falling over ``slope_window``
        rows) as the per-cell candidates."""
        depth = (frame[gap_col] / sig).fillna(0.0)
        common = {
            "k": REENTRY_EXIT_DAYS,
            "value_col": gap_col,
            "depth_factor": 0.5,
            "extra_params": {
                "line": line_col,
                "value_unit": "price / vwap - 1",
                "depth_unit": "vwap_20_sd / vwap_20",
                "slope_window": slope_window,
                "bar_def": {"kind": "vwap_cross", "line": line_col},
            },
        }
        r_buy, h_buy = self.run_cells(
            frame, sub, "buy",
            [Candidate(key="cross_up", mask=up, reference=0.0,
                       depth=depth, params={"cross": "any"}),
             Candidate(key="cross_up_slope", mask=up & rising,
                       reference=0.0, depth=depth,
                       params={"cross": f"{line_col}_rising"})],
            **common,
        )
        r_sell, h_sell = self.run_cells(
            frame, sub, "sell",
            [Candidate(key="cross_down", mask=dn, reference=0.0,
                       depth=-depth, params={"cross": "any"}),
             Candidate(key="cross_down_slope", mask=dn & falling,
                       reference=0.0, depth=-depth,
                       params={"cross": f"{line_col}_falling"})],
            **common,
        )
        return r_buy + r_sell, h_buy + h_sell

    def _slope_subs(self, frame: pd.DataFrame, price: pd.Series,
                    rising: pd.Series, falling: pd.Series,
                    sig: pd.Series, slope_window: int,
                    ) -> tuple[list[dict], list[dict]]:
        """vwap20_bounce (BUY: the prior closes above a rising VWAP, the
        low's dip held) and vwap20_reject (SELL: the mirror at a falling
        VWAP) — both on rows whose source carries the published range."""
        lookback = cfg.VWAP_BOUNCE_LOOKBACK
        above = frame["_gap_20"] > 0
        below = frame["_gap_20"] < 0
        for i in range(1, lookback + 1):
            lag(frame, ["_gap_20"], [f"_glb{i}"], i)
            above = above & (frame[f"_glb{i}"] > 0)
            below = below & (frame[f"_glb{i}"] < 0)
        published = frame["input_mode"] == OHLCV_INPUT_CODE["ohlcv"]
        vwap, sd = frame["vwap_20"], frame["vwap_20_sd"]
        # the wick's penetration in band sigma (NaN on a zero-width band
        # — filled 0; see the crosses' depth note)
        dip = ((vwap - frame["low"]) / sd).fillna(0.0)
        pop = ((frame["high"] - vwap) / sd).fillna(0.0)
        common = {
            "k": REENTRY_EXIT_DAYS,
            "value_col": "_gap_20",
            "depth_factor": 0.5,
        }
        extra = {
            "window": 20,
            "value_unit": "price / vwap - 1",
            "depth_unit": "vwap_20_sd",
            "slope_window": slope_window,
            "lookback": lookback,
            "requires": "published high/low (input_mode ohlcv)",
        }
        r_buy, h_buy = self.run_cells(
            frame, "vwap20_bounce", "buy",
            [Candidate(
                key="low_dip_held",
                mask=(rising & above & (frame["low"] <= vwap)
                      & (price > vwap) & published).fillna(False),
                reference=0.0,
                depth=dip,
                params={"leg": "low_dip"},
            )],
            extra_params={**extra, "bar_def": {
                "kind": "vwap_slope", "line": "vwap_20", "leg": "low_dip"}},
            **common,
        )
        r_sell, h_sell = self.run_cells(
            frame, "vwap20_reject", "sell",
            [Candidate(
                key="high_pop_held",
                mask=(falling & below & (frame["high"] >= vwap)
                      & (price < vwap) & published).fillna(False),
                reference=0.0,
                depth=pop,
                params={"leg": "high_pop"},
            )],
            extra_params={**extra, "bar_def": {
                "kind": "vwap_slope", "line": "vwap_20",
                "leg": "high_pop"}},
            **common,
        )
        return r_buy + r_sell, h_buy + h_sell
