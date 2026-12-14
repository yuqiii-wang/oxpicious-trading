"""cmf — the Chaikin Money Flow family (analysis.analysis_signals.engines.
signal_families.money_flow.cmf, 2026-12-07).

The ma-spread money_flow step's CMF (analysis.mov_ave_money_flow —
sum(ad_mfv) / sum(turnover) over the last N valid rows, ad_mfv = the
money-flow multiplier ((close - low) - (high - close)) / (high - low)
times turnover: Marc Chaikin's accumulation / distribution pressure) as
rule cells. CMF > 0 = the window's money flowed in at the closes (the
close sat in the upper part of the range on the heavy days), < 0 = out;
it typically stays within +/- 0.50 and reads strong beyond +/- 0.25.

  cmf20_cross  BUY the 20-row CMF crossing UP through a buffer
               (candidates: the zero line — money turning net-positive
               — / the +0.10 strength line, the cleaner turn); SELL the
               cross DOWN through the mirrored buffer — exit timing
  cmf20_div    the price / CMF divergence — BUY a price LOWER low whose
               CMF holds HIGHER (accumulation under the new low), SELL a
               price HIGHER high whose CMF is LOWER (distribution under
               the new high)

OHLCV needs: turnover + the published high/low — the multiplier IS the
close's position inside the day's range, so a close + turnover source
cannot compute the family (its pick-strip button is disabled).
"""
from __future__ import annotations

import pandas as pd

from analysis.analysis_signals import config as cfg
from analysis.analysis_signals.engines.rule_base import Candidate
from analysis.analysis_signals.engines.signal_families.money_flow._base import (
    MoneyFlowEntry,
    cross_masks,
    lag,
)
from analysis.trends import REENTRY_EXIT_DAYS


class CmfEntry(MoneyFlowEntry):
    """cmf — one entry: the buffered cross + the divergence. Universe:
    the requested codes with published-range, turnover-bearing money-flow
    rows."""

    FAMILY = "cmf"
    PACKAGE = "money_flow"
    SUB_TYPES = ("cmf20_cross", "cmf20_div")

    def run(self, frame: pd.DataFrame) -> tuple[list[dict], list[dict]]:
        rules: list[dict] = []
        history: list[dict] = []
        if frame.empty:
            return rules, history
        col = f"cmf_{cfg.CMF_ENTRY_WINDOW}"
        cmf = frame[col].astype("float64")

        # ---- the buffered crosses ----------------------------------------
        lag(frame, [col], ["_cmf1"], 1)
        buys: list[Candidate] = []
        sells: list[Candidate] = []
        for b in cfg.CMF_CROSS_BUFFERS:
            up, _ = cross_masks(cmf, frame["_cmf1"], b)
            _, dn = cross_masks(cmf, frame["_cmf1"], -b)
            buys.append(Candidate(
                key=f"cross_above_{b:+g}", mask=up, reference=b,
                depth=(cmf - b) / cfg.CMF_DEPTH_UNIT, params={"buffer": b},
            ))
            sells.append(Candidate(
                key=f"cross_below_{-b:+g}", mask=dn, reference=-b,
                depth=(-b - cmf) / cfg.CMF_DEPTH_UNIT,
                params={"buffer": -b},
            ))
        common = {
            "k": REENTRY_EXIT_DAYS,
            "value_col": col,
            "depth_factor": 0.5,
            "extra_params": {
                "window": cfg.CMF_ENTRY_WINDOW,
                "value_unit": "cmf (money flow / turnover)",
                "depth_unit": f"{cfg.CMF_DEPTH_UNIT:g} cmf",
                "candidates_buffers": [
                    b for b in cfg.CMF_CROSS_BUFFERS],
                "bar_def": {"kind": "cmf_cross",
                            "window": cfg.CMF_ENTRY_WINDOW},
            },
        }
        r_buy, h_buy = self.run_cells(frame, f"cmf{cfg.CMF_ENTRY_WINDOW}_cross",
                                      "buy", buys, **common)
        r_sell, h_sell = self.run_cells(
            frame, f"cmf{cfg.CMF_ENTRY_WINDOW}_cross", "sell", sells,
            **common)
        rules.extend(r_buy + r_sell)
        history.extend(h_buy + h_sell)

        # ---- the divergence ------------------------------------------------
        cols = self.attach_divergence(frame, col, cfg.CMF_DEPTH_UNIT, "cmf")
        r, h = self.run_divergence(
            frame, f"cmf{cfg.CMF_ENTRY_WINDOW}_div", col, cols,
            depth_unit=f"{cfg.CMF_DEPTH_UNIT:g} cmf",
            bar_def={"kind": "divergence", "reading": col,
                     "pivot_half_width": cfg.DIV_PIVOT_HALF_WIDTH,
                     "max_pivot_gap": cfg.DIV_MAX_PIVOT_GAP},
            extra_params={"window": cfg.CMF_ENTRY_WINDOW,
                          "value_unit": "cmf (money flow / turnover)"},
        )
        rules.extend(r)
        history.extend(h)
        return rules, history
