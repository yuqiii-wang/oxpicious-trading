"""The hp_debt_yield_high run — the DEBT mode's BUY-the-bond rule
(2026-11-30, the yield-level refactor; user-directed "on low yield
consider sell, high yield consider buy"): the HIGH-yield TURN.

THE TRIGGER — the yield leg turns back BELOW its trailing-year band high
after >= HP_DEBT_HIGH_STREAK_MIN_RUN consecutive rows above it: the bond
has been at its all-year LOW price (yields stretched to their year high)
and the yield just turned down — the bond rally starts. BUY the bond
leg. The band is POINT-IN-TIME (the pct / (100 − pct) percentiles of the
trailing HP_DEBT_LEVEL_WINDOW rows, shifted one row — the Yield Streaks
card's period-252 band without its within-month look-ahead); the state
is the card's HIGH yield streak, the trigger its END.

WHY THE TURN AND NOT THE BREAK (the study, temp_scripts/
hp_debt_rules_replay2_2026-11-30.py section 4 — UNSELECTED populations,
the bond leg's own forward blend): the break day itself measures
NEGATIVE at the 20d blend (−0.08%, hit 57%: the yield keeps rising
first — yield-curve momentum), the turn +0.204% (t 6.45, hit 88%; 2022
and 2023 at 100%) against the bond's +0.10% unconditional, and 60d
+1.21…1.49% against +1.06%. The level orders the bond's own forward
return the same way on every leg (14/14: the year-low side +0.58% at
60d, the year-high side +1.21…1.49%). The run is min-run-stable (3 / 5 /
10 rows: +0.197 / +0.204 / +0.176%).

FREQUENCY — by nature: a HIGH streak needs a selloff to the year's
highs; in this sample those sat in 2022–2023 and early 2026, so no pair
meets the family's >= 1/yr floor and every cell ships its measured
evidence as the floor policy's best-candidate fallback (the 56 cells,
n=108, +0.226%, hit 89% under the engine's selection). The index leg
rides the event as the pair's OTHER leg (bought with the pair; washed at
the event or not — its witness records which).

cudf layout: one whole-frame bool column (the fetch's turn gauge joined
onto the debt chunk by leg B) — no per-row work here."""
from __future__ import annotations

import logging

from analysis.analysis_signals import config as cfg
from analysis.analysis_signals.engines.rule_base import Candidate, RuleEntry
from analysis.analysis_signals.fetch.inputs._hedge_pairs import bar_suffix

from analysis.analysis_signals.engines.signal_families.hedge_pairs._commons.bar_defs import (
    debt_turn_bar_def,
)
from analysis.analysis_signals.engines.signal_families.hedge_pairs._commons.constants import (
    DEBT_HIGH_TURN_KIND,
    DEPTH_SCALE,
    PAIR_K,
    WEIGHTING,
)

from analysis.analysis_signals.engines.signal_families.hedge_pairs.debt.mode import (
    DEBT_BOND_RESPONSE,
)

logger = logging.getLogger(__name__)


class DebtYieldHighMixin(RuleEntry):
    """The DEBT-mode high-yield turn's method. A partial
    HedgePairTrioEntry — never instantiated alone."""

    @staticmethod
    def _turn_candidates(frame) -> list[Candidate]:
        """The ONE candidate — the yield leg's turn back inside its
        year-high band. The recorded signal is the yield level, its
        reference the band high (the yield fell back below it); the
        depth the turn-day distance below the band high in bp / the
        depth scale (a sharper turn, up to the 2x cap)."""
        bar = frame["bhi_b"]
        yld = frame["yld"]
        # Both legs must carry their witness gauges (matches
        # _debt_turn_event_members' finite-check on the index leg's RSI and
        # trailing bar — prevents warm-up events on late-starting indices
        # like 000688 before its 252-row bar exists).
        suf = bar_suffix(cfg.HP_LEG_RSI_WINDOWS[0])
        tail = cfg.HP_DEBT_INDEX_TAIL_MAX
        leg_a_ready = (
            frame[f"rsi{suf}_a"].notna()
            & frame[f"bar_b{tail}{suf}_a"].notna()
        )
        return [Candidate(
            key="high_turn",
            mask=frame["hi_turn_b"].fillna(False) & leg_a_ready,
            reference=bar,
            depth=((bar - yld) * 100.0) / DEPTH_SCALE,
            value_col="yld",
            params={"bar_def": debt_turn_bar_def(DEBT_HIGH_TURN_KIND)},
        )]

    def _run_debt_yield_high(self, frame) -> tuple[list[dict], list[dict]]:
        """The high-yield turn cell run on the built debt chunk frame —
        episode-first (the family's K-absorb), measured on the BOND
        LEG's own forward blend under the family's loose gate + pooled
        tier. TWO witnesses — the yield leg (the turn) and the index leg
        (the pair's other leg)."""
        rules, history = self.run_cells(
            frame, "hp_debt_yield_high", "buy",
            self._turn_candidates(frame), k=PAIR_K,
            value_col="yld", depth_factor=0.5,
            response_col=DEBT_BOND_RESPONSE,
            freq_floor_per_year=cfg.HP_MIN_EVENTS_PER_YEAR,
            gate_min=cfg.HP_GATE_DIR_AVE_MIN,
            pooled_dir_ave_min=cfg.HP_POOLED_DIR_AVE_MIN,
            extra_params={
                "witnesses": ["yield", "leg_a"],
                "pair_weighting": WEIGHTING,
                "response": "bond_leg",
                "level_window": cfg.HP_DEBT_LEVEL_WINDOW,
                "band_pct": cfg.HP_DEBT_LEVEL_BAND_PCT,
                "high_streak_min_run": cfg.HP_DEBT_HIGH_STREAK_MIN_RUN,
            },
        )
        logger.info(f"[hedge_pairs] hp_debt_yield_high/buy: {len(rules)} "
                    f"orchestrating cells, {len(history)} events")
        return rules, history
