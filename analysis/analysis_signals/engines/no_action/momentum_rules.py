"""momentum's no-action rules (engines/no_action/momentum_rules.py —
2026-11-27, the per-family noise study).

`mom_squeeze_buy` (NO BUY — SHIPPED 2026-11-27): a bottom-tail
log-return breach out of a COMPRESSED 20-row close range is a small
move wearing a capitulation costume — the tail percentile fired on a
drift, not a flush. Measured on the fired population in the
close-range form: marked +0.85% vs kept +2.68% at the 4% bar (1.4%
of fired buys), monotone across the cut, within-cell +98bp, 6/6
years.

`mom_lone_buy` / `mom_lone_sell` (NO BUY / NO SELL — SHIPPED
2026-11-27, fourth batch; participation.py): the tail breach is the
market's ONLY one that day (<= 1 distinct index firing the action) —
an idiosyncratic move, not a flush. The family's edge is the
market-wide washout: by same-day firing count (buys) 41+ indices
+3.56% / 86% hit (64% of the rows), 13–40 +1.35% / 69%, <= 2 +0.57% /
62%. Measured at <= 1 — buys +0.51% / 62% hit vs kept +2.67% / 79%
(0.9% of fired buys; within-cell +216bp [+135,+282], pooled
[+120,+302], 6/6 years, halves +204/+210, date-equal +0.49% vs
+1.02%); sells +0.46% / 64% vs +1.91% / 78% (1.8% of fired sells;
within-cell +169bp [+93,+251], 6/6 years). Every horizon group
separates (mom5 / mom20 / short / mid / long, 6/6 years each). The
bar is budget-bound: <= 2 would push the buys' union with
`mom_squeeze_buy` to 3.3%; the two are near-disjoint (the lone-only
cohort measures +0.60% / 61%, within-cell +218bp).

The family had no no-action rule before (v1 recorded "none family-
specific — FATIGUE carries it"; the fatigue filter is retired). The
frequent-flip hypothesis was measured here too and is flat: chop is
not what dilutes a momentum tail.
"""
from __future__ import annotations

from typing import ClassVar

from analysis.analysis_signals.engines.no_action.participation import (
    LoneTrigger,
)
from analysis.analysis_signals.engines.no_action.quiet_market import (
    QuietRangeBuy,
)


class MomentumSqueezeBuy(QuietRangeBuy):
    """NO BUY at a bottom-tail breach out of a compressed close range."""

    REASON: ClassVar[str] = "mom_squeeze_buy"
    FAMILY: ClassVar[str] = "momentum"


class MomentumLoneBuy(LoneTrigger):
    """NO BUY at a bottom-tail breach that is the market's only one
    that day — an idiosyncratic dip, not a flush."""

    REASON: ClassVar[str] = "mom_lone_buy"
    FAMILY: ClassVar[str] = "momentum"
    ACTIONS: ClassVar[tuple[str, ...]] = ("buy",)


class MomentumLoneSell(LoneTrigger):
    """NO SELL at a top-tail breach that is the market's only one that
    day — an idiosyncratic pop, not a blow-off."""

    REASON: ClassVar[str] = "mom_lone_sell"
    FAMILY: ClassVar[str] = "momentum"
    ACTIONS: ClassVar[tuple[str, ...]] = ("sell",)


__all__ = ["MomentumLoneBuy", "MomentumLoneSell", "MomentumSqueezeBuy"]
