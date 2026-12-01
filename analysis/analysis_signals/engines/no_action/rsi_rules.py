"""mov_rsi's no-action rules (engines/no_action/rsi_rules.py).

`rsi_squeeze_buy` (NO BUY — SHIPPED 2026-11-27, the per-family noise
study), `rsi_quiet_sell` (NO SELL — same study) and `rsi_chop_sell`
(NO SELL — same study, second batch): the QUIET-MARKET rules
(quiet_market.py). A bottom-tail breach out of a COMPRESSED 60-row
close range is not a capitulation — no displacement behind it
(measured: marked +0.43% vs kept +2.09%, 1.3% of fired buys,
within-cell +89bp, 6/6 years); a top-tail breach while realized
volatility is CONTRACTED against its trailing-year level is a drift,
not a blow-off (marked +0.18% vs kept +1.42%, 1.3% of fired sells,
within-cell +102bp); a top-tail breach while the price path is
RANGE-BOUND (a low Kaufman efficiency ratio — the curve oscillates
without net travel) is the measured form of the "frequent
fluctuation" intuition: direction-change counts do not separate
anywhere, oscillation without displacement does, on the sell side
(marked -0.18% vs kept +1.44%, 1.8% of fired sells, within-cell
+166bp, 5/6 years, zero overlap with the quiet sell).

`rsi_bandwalk_sell` (NO SELL — RETIRED, vacuous: it marks ~100% of
fired sells) — the BAND WALK: a fired sell-side RSI trigger while the
code sits in a live RISE trend with a positively-agreeing Kaufman
guard. Overbought-persistence IS the measured warning — the sell side
pooled NEGATIVE for every window in the record ("tops continue";
George-Hwang near-high underreaction), and the 2026-10-21 trend
regressions measured the rise(travel) continuation populations
forward-coherent (+0.6% hit 52%). A top-tail breach mid-rise is the
trend doing its job, not exhaustion.

The guard is re-derived independently here (the trends component
DROPS its helper columns at attach_trend): the Kaufman net change
over TREND_GUARD_WINDOW rows — the same construction
analysis.trends.trend_state uses, from the shared constant. No BUY
rule may ever be a PLUNGE rule (drop depth or velocity): plunging
days are the measured BUY edge everywhere it was tested (see the
invalidation study's Method section — the standing asymmetry); the
squeeze rule is the structural opposite — a breach with no move
behind it.
"""
from __future__ import annotations

from typing import ClassVar

import pandas as pd

from _common.df_utils import grouped_rolling_agg

from analysis.analysis_signals import config as cfg
from analysis.analysis_signals.engines.no_action.base import NoActionRule
from analysis.analysis_signals.engines.no_action.participation import (
    LoneTrigger,
)
from analysis.analysis_signals.engines.no_action.quiet_market import (
    QuietChopSell,
    QuietRangeBuy,
    QuietVolSell,
)
from analysis.trends.trend_state import TREND_GUARD_WINDOW

_TREND_RISE = 2


class RsiBandwalkSell(NoActionRule):
    """NO SELL at a top-tail trigger inside an agreeing rise."""

    REASON: ClassVar[str] = "rsi_bandwalk_sell"
    FAMILY: ClassVar[str | None] = "mov_rsi"
    ACTIONS: ClassVar[tuple[str, ...]] = ("sell",)
    SUB_TYPES: ClassVar[tuple[str, ...] | None] = None
    CONTEXT_COLS: ClassVar[tuple[str, ...]] = ("_na_rsi_bw",)

    def attach(self, frame: pd.DataFrame, ctx) -> None:
        # the Kaufman guard, re-derived (the trends component drops
        # its helper columns): grouped price diff -> rolling net sum
        frame["_na_guard_d"] = frame.groupby("code")["price"].diff()
        guard = grouped_rolling_agg(
            frame, ["code"], "_na_guard_d", TREND_GUARD_WINDOW,
            min_periods=TREND_GUARD_WINDOW, agg="sum",
        )
        frame["_na_rsi_guard"] = guard
        g = frame["_na_rsi_guard"].fillna(0.0)
        frame["_na_rsi_bw"] = (frame["trend"] == _TREND_RISE) & (g > 0)

    def condition_params(self) -> dict:
        return {
            "trend": "rise",
            "guard": f"kaufman net change > 0 over "
                     f"{TREND_GUARD_WINDOW} rows",
        }


class RsiSqueezeBuy(QuietRangeBuy):
    """NO BUY at a bottom-tail breach out of a compressed close range."""

    REASON: ClassVar[str] = "rsi_squeeze_buy"
    FAMILY: ClassVar[str] = "mov_rsi"


class RsiQuietSell(QuietVolSell):
    """NO SELL at a top-tail breach in a volatility contraction."""

    REASON: ClassVar[str] = "rsi_quiet_sell"
    FAMILY: ClassVar[str] = "mov_rsi"


class RsiChopSell(QuietChopSell):
    """NO SELL at a top-tail breach in a range-bound (low-efficiency)
    market — measured 2026-11-27 (the mov_rsi family study), bar at
    0.09 since 2026-11-28 (the per-action share check): er20 < 0.09 ->
    marked -0.22% / 44% vs kept +1.44% / 74%, within-cell +179bp
    [+74,+305], 5/6 years, 165 marks (2.9% of fired sells combined
    with the quiet sell); zero overlap with `rsi_quiet_sell`; no
    separation on buys."""

    REASON: ClassVar[str] = "rsi_chop_sell"
    FAMILY: ClassVar[str] = "mov_rsi"


class RsiLoneBuy(LoneTrigger):
    """NO BUY at a bottom-tail breach that is the market's only one
    that day — measured 2026-11-27 (fourth batch, participation.py):
    +0.64% / 62% hit vs kept +2.08% / 73% (0.9% of fired buys;
    within-cell +99bp [+33,+165], pooled [+51,+235], 6/6 years,
    halves +112/+197); each RSI length separates 6/6 years. The
    union with `rsi_squeeze_buy` is 2.1% of the buys."""

    REASON: ClassVar[str] = "rsi_lone_buy"
    FAMILY: ClassVar[str] = "mov_rsi"
    ACTIONS: ClassVar[tuple[str, ...]] = ("buy",)


__all__ = ["RsiBandwalkSell", "RsiChopSell", "RsiLoneBuy", "RsiQuietSell",
           "RsiSqueezeBuy"]
