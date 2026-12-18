"""macd's no-action rules (engines/no_action/macd_rules.py).

`macd_tiny_cross` (NO BUY — SHIPPED 2026-11-27, the per-family noise
study) — the NOISE-SCALE CROSS-UP: the crossover day's |histogram|
below NO_ACTION_MACD_TINY_HIST_REL of the price. The lines barely
separated — the cross is numerically meaningless, an early turn at
best. Measured on the fired population: marked +0.11% vs kept +0.94%
(2.3% of fired buys), within-cell +74bp, 5/7 years; monotone in the
cut. The SELL side does not separate on this axis (flat at every
cut) — buys only.

`macd_quiet_sell` (NO SELL — SHIPPED 2026-11-27) — a cross-down while
realized volatility is CONTRACTED against its trailing-year level
(quiet_market.py): a bearish crossover born of a drift, exit timing
with nothing to exit. Marked -0.75% vs kept +0.57% (1.9% of fired
sells), within-cell +143bp, 4/6 years.

`macd_chop` (NO BUY / NO SELL — RETIRED 2026-11-19, INVERTED) — the
textbook "frequent up-and-down" whipsaw: >= NO_ACTION_MACD_CHOP_
EPISODES distinct histogram sign flips in the trailing NO_ACTION_
MACD_CHOP_WINDOW rows AND a below-p25 |histogram|. The study re-
measured the frequency axis on its own at every cut: MORE flips =
BETTER crosses (>= 4 flips in 10 rows: buys +2.72% vs kept +0.90%,
sells +1.18% vs +0.54%) — alternation is not what makes a cross
noisy; amplitude is. The rule stays implemented for the vocabulary.

`macd_panic_sell` (NO SELL — SHIPPED 2026-11-28, the macd_cross_dn
rule-type study; quiet_market.py VolPanicSell) — a cross-down inside
the Daniel-Moskowitz PANIC window: realized vol EXPANDED to/above the
high bar against its own 60-row level (rv20/rv60-1 >= the bar) AND
the 60-row net move <= 0 (a declining market in vol expansion —
crashes cluster there and the following move is the rebound, so the
exit-timing sell fires latest and harvests the bounce; the decline
leg is load-bearing). Measured: marked -1.18% / 31% hit vs kept
+0.56% / 60% (0.9% of fired sells; within-cell +208bp [+10,+364],
pooled [+71,+266], 7/7 years, halves +159/+171, date-equal -0.75% /
+0.44%); 0 overlap with `macd_quiet_sell` (disjoint vol states). The
p90 form also passes every leg (2.9%, +133bp [+47,+214], 7/7) but
its union with the quiet sell would sit at ~4.7% — the p95 bar
(0.40; measured p95 0.3969) fits the budget. Measured at the shipped
bar: marked -1.31% / 30% hit vs kept +0.56% / 60% (1.0% of fired
sells; within-cell +222bp [+37,+393], pooled [+74,+286], 7/7 years,
halves +185/+174). Bearish divergence (the textbook "better sell")
REFUTED; late crosses INVERTED (+1.88%/74.4% — blow-offs persist).
"""
from __future__ import annotations

from typing import ClassVar

import numpy as np
import pandas as pd

from _common.df_utils import (
    grouped_rolling_agg,
    grouped_rolling_quantile,
    grouped_shift,
)

from _common.lookback import MAX_LOOKBACK

from analysis.analysis_signals import config as cfg
from analysis.analysis_signals.engines.no_action.base import NoActionRule
from analysis.analysis_signals.engines.no_action.quiet_market import (
    QuietVolSell,
    VolPanicSell,
)

_HIST_SIGMA_WINDOW = MAX_LOOKBACK.rows   # the family's own trailing depth window (5y cap, was 2520)
_HIST_MIN_PERIODS = 252


class MacdChop(NoActionRule):
    """NO BUY / NO SELL at a noise-scale cross inside a chop."""

    REASON: ClassVar[str] = "macd_chop"
    FAMILY: ClassVar[str | None] = "macd"
    ACTIONS: ClassVar[tuple[str, ...]] = ("buy", "sell")
    SUB_TYPES: ClassVar[tuple[str, ...]] = ("macd_cross_up",
                                            "macd_cross_dn")
    CONTEXT_COLS: ClassVar[tuple[str, ...]] = ("_na_macd_chop",)

    def attach(self, frame: pd.DataFrame, ctx) -> None:
        sgn = np.sign(frame["macd_hist"].fillna(0.0))
        frame["_na_msgn"] = sgn
        grouped_shift(frame, ["code"], "_na_msgn",
                      out_names="_na_msgn_p", periods=1)
        flip = frame["_na_msgn"] != frame["_na_msgn_p"].fillna(0)
        frame["_na_mflipf"] = flip.astype("float64")
        cnt = grouped_rolling_agg(
            frame, ["code"], "_na_mflipf", cfg.NO_ACTION_MACD_CHOP_WINDOW,
            min_periods=1, agg="sum",
        )
        frame["_na_mabsh"] = np.abs(frame["macd_hist"])
        p25 = grouped_rolling_quantile(
            frame, ["code"], "_na_mabsh", _HIST_SIGMA_WINDOW,
            _HIST_MIN_PERIODS, cfg.NO_ACTION_MACD_HIST_PCTL,
        )
        frame["_na_mp25"] = p25
        grouped_shift(frame, ["code"], "_na_mp25", periods=1)
        frame["_na_macd_chop"] = (
            (cnt >= cfg.NO_ACTION_MACD_CHOP_EPISODES)
            & (frame["_na_mabsh"] < frame["_na_mp25"])
        )

    def condition_params(self) -> dict:
        return {
            "episodes": f">= {cfg.NO_ACTION_MACD_CHOP_EPISODES} cross "
                        f"flips in the trailing "
                        f"{cfg.NO_ACTION_MACD_CHOP_WINDOW} rows",
            "noise": f"|histogram| below its own trailing "
                     f"p{int(cfg.NO_ACTION_MACD_HIST_PCTL * 100)} "
                     f"(shifted)",
        }


class MacdTinyCross(NoActionRule):
    """NO BUY at a noise-scale cross-up (the lines barely separated)."""

    REASON: ClassVar[str] = "macd_tiny_cross"
    FAMILY: ClassVar[str | None] = "macd"
    ACTIONS: ClassVar[tuple[str, ...]] = ("buy",)
    SUB_TYPES: ClassVar[tuple[str, ...] | None] = ("macd_cross_up",)
    CONTEXT_COLS: ClassVar[tuple[str, ...]] = ("_na_macd_tiny",)

    def attach(self, frame: pd.DataFrame, ctx) -> None:
        rel = frame["macd_hist"].abs() / frame["price"]
        # NaN comparisons read False — a missing histogram never marks
        frame["_na_macd_tiny"] = rel.notna() & (
            rel < cfg.NO_ACTION_MACD_TINY_HIST_REL)

    def condition_params(self) -> dict:
        return {
            "amplitude": "|histogram| / price at the cross",
            "cut": f"< {cfg.NO_ACTION_MACD_TINY_HIST_REL:g}",
            "evidence": "measured 2026-11-27 (the per-family noise "
                        "study): monotone in the cut, within-cell "
                        "separation; the frequency axis (macd_chop) "
                        "measured inverted at every cut",
        }


class MacdQuietSell(QuietVolSell):
    """NO SELL at a cross-down in a volatility contraction."""

    REASON: ClassVar[str] = "macd_quiet_sell"
    FAMILY: ClassVar[str] = "macd"


class MacdPanicSell(VolPanicSell):
    """NO SELL at a cross-down inside the panic window — a declining
    market in vol expansion (the Daniel-Moskowitz state); MACD lag
    confirms an exhausted decline latest and the blend harvests the
    rebound."""

    REASON: ClassVar[str] = "macd_panic_sell"
    FAMILY: ClassVar[str] = "macd"


__all__ = ["MacdChop", "MacdPanicSell", "MacdQuietSell", "MacdTinyCross"]
