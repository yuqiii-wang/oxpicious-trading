"""crowdedness's no-action rules (engines/no_action/crowd_rules.py —
2026-11-27, the per-family noise study).

`crowd_squeeze_buy` (NO BUY — SHIPPED 2026-11-27): a crowd drain /
floor / washout BUY stamped on an index whose own 20-row close range
is COMPRESSED. The crowdedness state is the ASSISTANT metric — the
trade is the INDEX — so a pool-level crowd signal on an index that is
sitting still says nothing about that index: no displacement, no
rebound. Measured in the close-range form: marked +0.41% vs kept
+1.40% at the 2.5% bar (2.3% of fired buys), within-cell +44bp, 7/7
years, and the separation holds under date-equal weighting (the
family fires on hundreds of indices the same day).

`crowd_lone_sell` (NO SELL — SHIPPED 2026-11-27, fourth batch;
participation.py): a pile-in / euphoria SELL that at most 3 distinct
indices fire that day — the crowd reading on one name while the market
is not there. The separation is MONOTONE in the same-day firing count:
<= 3 indices −0.50% / 48% hit, 4–8 +0.18% / 56%, 9–16 +0.64% / 61%,
17–30 +1.06% / 68%, 31+ +2.02% / 78% (the true blow-offs are
market-wide). Measured at <= 3: −0.50% / 48% vs kept +1.26% / 69% (1.7%
of fired sells; within-cell +178bp [+96,+262], pooled [+100,+246], 6/7
years, halves +136/+244, date-equal −0.67% vs +0.70%); every main
pile-in / euphoria sell sub type separates. <= 4 would sit at 2.9% of
the sells — the bar is kept at 3 for budget margin.

`crowd_lone_washout_buy` (NO BUY — SHIPPED 2026-11-28, the
tech_washout rule-type study; participation.py): a tech-washout BUY
that at most 5 distinct indices fire that day — ONE pool's
idiosyncratic hot-set collapse, not a market washout (the profile is
monotone in the fire count: 0.38 → 4.93). The budget-fitting form of
the family's lone-buy axis: 0.4% own share, union with
`crowd_squeeze_buy` 2.68%. Measured: −0.40% / 44.4% hit vs kept
+1.99% / 71.0% (within-cell +195bp [+98,+286], pooled [+95,+363], 6/7
years, halves +175/+324, date-equal +118 [+28,+214]). The vol-lull
scope question closes as pooled-only on the washout subs (within and
date-equal both straddle — "real in rows, not date-robust"); the two
washout arms (fresh / climax) are equivalent — every
capitulation-confirmation conditioning INVERTS (depth, climax,
oversold hot set, plunge days, vol expansion, market-wide fires).

`crowd_quiet_sell` (NO SELL — SHIPPED 2026-11-28, the tech_euphoria
rule-type study; quiet_market.py): a tech-EUPHORIA sell while the
index's realized volatility is CONTRACTED against its trailing-year
level (rv20 / yearly mean − 1 < −0.35) — a euphoria reading born of a
drift, not a blow-off: nothing is stretched, so there is no top to
exit. Measured in the exact production form, scoped to the
crowd_tech_euphoria sub type: marked −0.01% / 52% (FAILS the family's
sell gate on its own) vs kept +1.18% / 68%, within-cell +127
[+46,+200], pooled [+41,+192], 5/7 years, halves +114/+165, hit gap
16pp, DATE gap +101 [+48,+148] (5/7 years), same-date +45; monotone in
the bar (+104 → +143bp over −0.30 → −0.45); hold-out with an
early-chosen bar: early +108 [+40,+197] / late +190 [+34,+286]; the
loss builds with the horizon (3d +0.29 vs +0.71 … 20d −0.76 vs
+2.10). 418 marks = 1.32% of the fired sells, 1.70% in union with
`crowd_lone_sell`. SCOPE: the four PILE-IN sell sub types do NOT
separate in the same contraction (within-cell CIs straddle 0, date
gaps +13…+43bp with CIs through 0) — the rule is deliberately
tech_euphoria-only (`_crowd_quiet_prodform.py`). The literature's
"topping" evidence is INVERTED here (a long run-up, a wide gap, the
252-row high, hot-set RSI ≥ 70 all mark the BEST sells).

The family had no no-action rule before. The K=0 strict episodes
re-arm on every lapse by design (one signal per state episode) —
re-fire churn is not what these rules read.
"""
from __future__ import annotations

from typing import ClassVar

from analysis.analysis_signals import config as cfg
from analysis.analysis_signals.engines.no_action.participation import (
    LoneTrigger,
)
from analysis.analysis_signals.engines.no_action.quiet_market import (
    QuietRangeBuy,
    QuietVolSell,
)


class CrowdSqueezeBuy(QuietRangeBuy):
    """NO BUY at a crowd trigger on a compressed index."""

    REASON: ClassVar[str] = "crowd_squeeze_buy"
    FAMILY: ClassVar[str] = "crowdedness"


class CrowdLoneSell(LoneTrigger):
    """NO SELL at a pile-in / euphoria trigger that (almost) no other
    index fires that day — a one-name crowd reading, not a blow-off."""

    REASON: ClassVar[str] = "crowd_lone_sell"
    FAMILY: ClassVar[str] = "crowdedness"
    ACTIONS: ClassVar[tuple[str, ...]] = ("sell",)


class CrowdLoneWashoutBuy(LoneTrigger):
    """NO BUY at a tech-washout trigger that at most 5 distinct indices
    fire that day — one pool's idiosyncratic hot-set collapse, not a
    market washout."""

    REASON: ClassVar[str] = "crowd_lone_washout_buy"
    FAMILY: ClassVar[str] = "crowdedness"
    ACTIONS: ClassVar[tuple[str, ...]] = ("buy",)
    SUB_TYPES: ClassVar[tuple[str, ...]] = ("crowd_tech_washout",)

    def max_codes(self) -> int:
        return int(cfg.NO_ACTION_WASHOUT_LONE_CODES[self.FAMILY])


class CrowdQuietSell(QuietVolSell):
    """NO SELL at a tech-euphoria trigger in a volatility contraction
    (rv20 below its own trailing-year mean by the family's bar). Scoped
    to crowd_tech_euphoria: the pile-in sells do not separate in the
    same contraction (the module docstring)."""

    REASON: ClassVar[str] = "crowd_quiet_sell"
    FAMILY: ClassVar[str] = "crowdedness"
    SUB_TYPES: ClassVar[tuple[str, ...]] = ("crowd_tech_euphoria",)


__all__ = ["CrowdLoneSell", "CrowdLoneWashoutBuy", "CrowdQuietSell",
           "CrowdSqueezeBuy"]
