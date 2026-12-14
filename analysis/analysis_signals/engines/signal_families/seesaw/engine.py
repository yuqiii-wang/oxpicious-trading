"""seesaw — the Stock-Bond See-Saw (股债跷跷板) family
(analysis.analysis_signals.engines.signal_families.seesaw.engine,
2026-12-07).

The see-saw as STANDALONE rule cells (user-directed "study Stock-Bond
See-Saw (股债跷跷板) and implement it to analysis signal short term
tech to debt and reversely non-debt as new signal rules"; the study
temp_scripts/seesaw_signal_rules_study{,2}_2026-12-07.py). The DEBT
mode of hedge_pairs trades the same gauge as a PORTFOLIO
(hp_debt_wash); this family is its standalone equity side — the
flight-to-quality wash:

  ss{w}_{p}pct  BUY  the index in its own RSI(w) bottom-p% capitulation
                tail (the mov_rsi bar machinery verbatim — per-code
                adaptive trailing quantiles, shifted one row) WHILE the
                code's OWN see-saw gauge is ON — the rolling Pearson
                corr of (daily return, 10Y CGB yield change bp) above
                the gauge bar (POSITIVE = the see-saw: stocks up →
                yields up → bonds down; the two assets actually hedge,
                so an equity wash under it is a market-wide
                de-risking).

MEASURED (the study, 10 test indices + the 4 flagships, strict T+1
blends, K=5): the see-saw ON gate improves every wash cell (pooled t
2.2-3.3 at > 0); the STRONGER gauge c120 > 0.05 sharpens to t 3.2-3.8
(+1.4..+2.3%); 4/6 years positive — 2022 and 2026 negative (the 2026
leg is the year-low-yield cluster the hedge_pairs LEVEL VETO exists
for; recorded honestly). The TIME-SHIFTED placebo reads similar or
better — the same control result the hedge_pairs wash shipped with
(its value: the avoidance + the year count, not a per-day causal
lift) — so the gate ships as the rule's identity with the evidence
stated, never dressed. The reverse direction (equity → bond) lives in
the DEBT side of Short-Term Movs (analysis.debt_seesaw_signal — the
SeesawSignalStep; the flight-to-quality bond BUY measured an honest
negative, the blow-off-at-the-floor bond SELL measured −0.25..−0.36%).

ALL-BUY (the rf_break precedent — the equity asymmetry: the blow-off
sell side measured negative twice in the repo's record; never
symmetrized). The tail grid is AT-LEAST (no nested carve — the
hedge-trio precedent for monotone per-tail conditions: a deeper wash
is a stronger instance of the same tail condition and fires inside a
shallower tail's cell with more depth confidence; the study's
populations are the same at-least masks, so the emitted evidence
describes exactly what was measured). The GAUGE candidates per cell
(the strongest-first ladder — the hedge_pairs candidate precedent):
the winner self-picked by the measured gate + the pooled tier.

REGIME-FREE with a trend split (the volatility/macd precedent — the
see-saw gauge already carries the cross-asset state); plain K=5
absorb; OHLCV boost off. NOT live-wired (the family's value source
needs the yield-series corr — the breach check has no such machinery;
the macd/volatility precedent). Universe INDEX-ONLY (the study's
scope; etf/stock resolve empty and skip).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from analysis.analysis_signals import config as cfg
from analysis.analysis_signals.engines.rule_base import Candidate, RuleEntry
from analysis.trends import REENTRY_EXIT_DAYS
from analysis.analysis_signals.fetch.inputs import fetch_seesaw_inputs


def _gauge_token(window: int, min_corr: float) -> str:
    """A gauge candidate's key token — (120, 0.05) → 'c120m0p05'."""
    return f"c{window}m{str(min_corr).replace('.', 'p').replace('-', 'n')}"


class SeeSawWashEntry(RuleEntry):
    """seesaw — one entry, the (window, tail) wash grid gated by the
    code's own see-saw gauge; the candidates are the gauge ladder
    (strongest first). ALL-BUY; the universe is index-only (the fetch
    resolves etf/stock empty and the family skips)."""

    FAMILY = "seesaw"
    PACKAGE = "seesaw"
    SUB_TYPES = tuple(
        f"ss{w}_{p}pct"
        for w in cfg.SS_RSI_WINDOWS for p in cfg.SS_TAIL_PCTS
    )
    REGIME_FREE = True
    USES_TREND_SPLIT = True
    TREND_AWARE_REENTRY = False
    OHLCV_BOOST = False

    async def fetch_frame(self) -> pd.DataFrame:
        return await fetch_seesaw_inputs(self.read_conn, self.sec_type,
                                         self.codes)

    def run(self, frame: pd.DataFrame) -> tuple[list[dict], list[dict]]:
        rules: list[dict] = []
        history: list[dict] = []
        if frame.empty:
            return rules, history
        gauge_cols = {w: f"ss_c{w}" for w, _ in cfg.SS_GAUGE_LADDER}
        for w in cfg.SS_RSI_WINDOWS:
            suf = "" if w == 14 else f"_w{w}"
            col = f"rsi_{w}days"
            sigma = frame[f"_sd{suf}"].astype("float64")
            sigma = np.maximum(sigma, 1e-6)
            for p in cfg.SS_TAIL_PCTS:
                bar = frame[f"_bar_b{p}{suf}"].astype("float64")
                rsi = frame[col].astype("float64")
                wash = (rsi < bar).fillna(False)
                candidates = []
                for gw, mc in cfg.SS_GAUGE_LADDER:
                    on = (frame[gauge_cols[gw]].astype("float64")
                          > mc).fillna(False)
                    candidates.append(Candidate(
                        key=_gauge_token(gw, mc),
                        mask=wash & on,
                        reference=bar,
                        depth=(bar - rsi) / sigma,
                        params={
                            "bar_def": {
                                "kind": "rsi_tail_seesaw",
                                "window": w,
                                "tail_pct": p,
                                "gauge_window": gw,
                                "gauge_min_corr": mc,
                                "yield_leg": cfg.SS_YIELD_LEG,
                                "shift": 1,
                            },
                        },
                    ))
                common = {
                    "k": REENTRY_EXIT_DAYS,
                    "value_col": col,
                    "extra_params": {
                        "axis": "see_saw",
                        "depth_unit": "rsi_sigma",
                        "value_unit": "rsi",
                        "yield_leg": cfg.SS_YIELD_LEG,
                        "gauge_ladder": [
                            {"window": gw, "min_corr": mc}
                            for gw, mc in cfg.SS_GAUGE_LADDER
                        ],
                        "at_least_tails": True,
                    },
                }
                r_buy, h_buy = self.run_cells(
                    frame, f"ss{w}_{p}pct", "buy", candidates,
                    depth_factor=0.5, **common,
                )
                rules.extend(r_buy)
                history.extend(h_buy)
        return rules, history
