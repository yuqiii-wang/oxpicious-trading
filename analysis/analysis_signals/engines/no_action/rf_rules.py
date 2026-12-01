"""rf_break's no-action rules (engines/no_action/rf_rules.py —
2026-11-27, the per-family noise study).

`rf_squeeze_break` (NO BUY — SHIPPED 2026-11-27; RE-SCOPED to the
FLOOR side the same day): a confirmed floor-side break out of a
COMPRESSED 20-row close range is a false breakout — a range wearing a
breakout costume. The family's own recorded negative stood here first
("120d narrowness measured BACKWARDS on the floor: wide-band floor
breaks +2.44% vs narrow -0.26%; the bollinger squeeze-breakdown
negative reproduced from the roof/floor machinery") and the study
measured it on the shipped population in the close-range form: marked
+0.32% vs kept +2.75% at the 5.5% bar, monotone across the cut,
within-cell +163bp, 6/7 years. The re-measurement BY SIDE (the family
report triaged through the strict gate) found the separation is
entirely the floor's: floor +0.04% / 56% hit vs kept +3.12% / 76%
(within-cell +202bp, 7/7 years); on the ROOF side the same compression
marks a healthy cohort (+1.33% / 73%, within-cell +17bp
[-111,+148]) — an upside breakout out of a compressed base is the
squeeze that WORKS (the standing asymmetry: quiet rises continue), so
the rule now scopes to the floor sub types.

`rf_floor_quiet_buy` (NO BUY — SHIPPED 2026-11-27, the family report's
floor-side candidate re-measured with the fair scale lens): a
floor-side break while the 20-row realized volatility is CONTRACTED
against its trailing-year level — a drift through the floor, not a
washout. Measured on the floor-side buys at the -0.38 bar: +0.34% / 49%
hit, median -0.03% vs kept +3.10% / 76% (1.2% of fired buys; pooled
[+109,+419], 7/7 years, halves +265/+298; the within-cell CI +94bp
[-2,+200] touches 0 with 4,000 resamples). Risk-adjusted the marked
cohort earns a fifth of the kept's (mean/std 19 vs 71) and its median
is at zero — not a vol-scale effect. On the ROOF side the same
contraction is the family's BEST cohort (+5.6% / 93%) — never a rule
there. Overlaps `rf_squeeze_break`; the bar is budget-bound — at
-0.36 the union with the squeeze rule came to 3.05% of fired buys in
production (the pipeline flags OVER BUDGET), at -0.38 it is ~2.7%.

The engine's own invalidations (the reference implementation of
encoded invalidation — never re-suppress what the mask excludes): the
3-day persistence, the direction trend gate, the ROOF-only 7% one-day
gap guard (floor big-drop days are the washout's measured edge), the
depth bars. These rules read the range and the volatility level,
never the day's move.
"""
from __future__ import annotations

from typing import ClassVar

from _common.labels import SIGNAL_SUB_TYPE_CODE

from analysis.analysis_signals.engines.no_action.quiet_market import (
    QuietRangeBuy,
    QuietVolBuy,
)

#: the FLOOR-side sub types (the washout legs: the donchian / median
#: floor-deep breaks + the floor bounce, per window) — both rules'
#: scope; the roof legs are the family's breakouts and never mark
_FLOOR_SUBS: tuple[str, ...] = tuple(
    s for s in SIGNAL_SUB_TYPE_CODE if s.startswith("rf") and "floor" in s)


class RfSqueezeBreak(QuietRangeBuy):
    """NO BUY at a confirmed floor-side break out of a compressed close
    range (FLOOR sub types only — on the roof side the same
    compression is a healthy breakout)."""

    REASON: ClassVar[str] = "rf_squeeze_break"
    FAMILY: ClassVar[str] = "rf_break"
    SUB_TYPES: ClassVar[tuple[str, ...]] = _FLOOR_SUBS


class RfFloorQuietBuy(QuietVolBuy):
    """NO BUY at a floor-side break in a volatility contraction — a
    drift through the floor, not a washout (FLOOR sub types only)."""

    REASON: ClassVar[str] = "rf_floor_quiet_buy"
    FAMILY: ClassVar[str] = "rf_break"
    SUB_TYPES: ClassVar[tuple[str, ...]] = _FLOOR_SUBS


__all__ = ["RfFloorQuietBuy", "RfSqueezeBreak"]
