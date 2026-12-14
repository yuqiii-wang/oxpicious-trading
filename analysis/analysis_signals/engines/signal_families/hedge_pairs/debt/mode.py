"""The DEBT mode's chunk — the second pair universe's ONE frame
(2026-11-29; restructured 2026-11-30 with the yield-level refactor):
every debt pair (each broad-market flagship x each yield leg of config
HP_DEBT_YIELD_LEGS) built on the family's pair machinery (build_pair_chunk
— the yield leg's price image is leg B, its gauges joined from the debt
component frame = the family's comp + every yield leg's own), then the
pair's own gauges attached in order:

  the forward blends        the pair value + the spread (the family's
                            declared response axes), then the two LEG
                            responses the debt rules measure — px_a (the
                            index leg: hp_debt_wash) and px_b (the bond
                            leg: hp_debt_yield_high)
  the premium context       the event-day equity-bond premium of the
                            index (analysis.debt_equity_premium)
  the yield leg's LEVEL     yld (the curve the page plots) + the
                            trailing-year distances / the point-in-time
                            band / the HIGH-streak turn, keyed by leg B
  the yield leg's TREND     the level's z against its trailing-20-row
                            mean + the rally / selloff breach bools
  the SEE-SAW               the pair's rolling corr of the index's
                            return with the yield's change

then the three rules (the wash, the high-yield turn, and — since the
2026-12-02 both-directions rule — the blow-off MIRROR), the mode's
measured asymmetry checks (run + logged, rows discarded), and the
chunk's fragment collection (grids, benefit, lenses, the event member
records).
The flagship x leg count is small — one chunk, no partition.

The method is MERGED INTO the signal base class: DebtModeMixin is
composed into HedgePairTrioEntry (via debt.DebtSub)."""
from __future__ import annotations

import logging

import pandas as pd

from analysis.analysis_signals.engines.rule_base import RuleEntry
from analysis.analysis_signals.fetch.inputs._hedge_pairs import (
    build_pair_chunk,
)
from analysis.analysis_signals.fetch.inputs._hedge_pairs_debt import (
    attach_pair_seesaw,
    level_columns,
    rsi_level_columns,
    yield_trend_columns,
)

logger = logging.getLogger(__name__)

# the two LEG response axes the debt rules measure (px_a the index leg,
# px_b the bond leg — neither is one of the family's FORWARD_PRICE_COLS,
# so the mode attaches their blend sets itself)
DEBT_INDEX_RESPONSE = "px_a"
DEBT_BOND_RESPONSE = "px_b"


class DebtModeMixin(RuleEntry):
    """The DEBT mode's chunk build and run. A partial
    HedgePairTrioEntry — never instantiated alone."""

    def _attach_debt_context(self, frame: pd.DataFrame,
                             premium: pd.DataFrame) -> pd.DataFrame:
        """The event-day equity-bond premium context onto the debt pair
        frame: the index's premium reading (erp, its rolling 3-year z,
        the expanding percentile) by (leg_a, date) — NaN where the
        index has no premium row that day (context only; no cell reads
        it as a trigger — the study measured the premium as a
        stand-alone trigger at this horizon and found no edge)."""
        ctx = premium.rename(columns={"code": "leg_a"})
        return frame.merge(ctx, on=["leg_a", "date"], how="left")

    def _run_debt_mode(self) -> tuple[list[dict], list[dict]]:
        """The DEBT mode's one chunk (see the module docstring)."""
        debt = self._debt
        if debt is None or self._comp is None or self._comp.empty:
            return [], []
        comp = pd.concat([self._comp, debt.yield_comp], ignore_index=True)
        comp = comp.sort_values(["code", "date"]).reset_index(drop=True)
        frame = build_pair_chunk(debt.legs_df, debt.pairs, comp)
        if frame.empty:
            logger.warning("[hedge_pairs] debt mode: empty pair frame — "
                           "skipped")
            return [], []
        logger.info(f"[hedge_pairs] debt mode chunk: {len(debt.pairs)} "
                    f"pairs, {len(frame)} rows")
        frame = self._attach_forward(frame)
        # left merges keep the (code, date) order the episode detector
        # and the grids require
        frame = self._attach_debt_context(frame, debt.premium)
        # the pair's OWN yield level, keyed by its leg B (one level
        # series per yield leg — a 1Y treasury pair carries the 1Y level)
        frame = frame.merge(
            debt.curve.rename(columns={"code": "leg_b"}),
            on=["leg_b", "date"], how="left")
        # the yield leg's TREND gauges (the level's z against its own
        # trailing mean + the rally / selloff breach bools), keyed by the
        # pair's leg B — suffixed _b like every leg-B gauge
        frame = frame.merge(
            debt.yield_trend.rename(columns={"code": "leg_b"}),
            on=["leg_b", "date"], how="left")
        frame = frame.rename(
            columns={c: f"{c}_b" for c in yield_trend_columns()})
        # the yield leg's LEVEL gauges (the trailing-year low / high
        # distances, the point-in-time band, the HIGH-streak turn)
        frame = frame.merge(
            debt.yield_level.rename(columns={"code": "leg_b"}),
            on=["leg_b", "date"], how="left")
        frame = frame.rename(
            columns={c: f"{c}_b" for c in level_columns()})
        # the yield leg's RSI gauges on the LEVEL — the logic-anchor's
        # "recently high / low" determination (the wash's recent-high
        # anchor class and the bond's stance read them)
        frame = frame.merge(
            debt.yield_rsi.rename(columns={"code": "leg_b"}),
            on=["leg_b", "date"], how="left")
        frame = frame.rename(
            columns={c: f"{c}_b" for c in rsi_level_columns()})
        # the pair's SEE-SAW reading (both legs meet on this frame)
        frame = attach_pair_seesaw(frame)
        # the two LEG response axes' forward blends
        self._attach_forward_for(frame, DEBT_INDEX_RESPONSE)
        self._attach_forward_for(frame, DEBT_BOND_RESPONSE)
        rules: list[dict] = []
        history: list[dict] = []
        wash_rules, wash_history = self._run_debt_wash(frame)
        rules += wash_rules
        history += wash_history
        turn_rules, turn_history = self._run_debt_yield_high(frame)
        rules += turn_rules
        history += turn_history
        # the blow-off MIRROR (2026-12-02, user-directed "try both
        # direction — for now only anchor debt curve sell only, also
        # add buy as well, also do opposite for index curve"): the
        # pair's other direction — SELL the index at its blow-off under
        # the yield-spike anchor, BUY the bond
        blowoff_rules, blowoff_history = self._run_debt_blowoff(frame)
        rules += blowoff_rules
        history += blowoff_history
        # the mode's measured asymmetry checks (run + logged, rows
        # discarded) read the same chunk frame
        self._check_debt_asymmetry(frame)
        self._collect_chunk_fragments(frame, rules, history)
        return rules, history
