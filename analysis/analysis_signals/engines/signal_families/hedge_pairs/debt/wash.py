"""The hp_debt_wash run — the DEBT mode's BUY-the-index rule under the
yield-LEVEL refactor (2026-11-30, user-directed "study Hedge Pairs debt,
2026-10-16 should have no signal, and study Stock-Bond See-Saw (股债跷跷板)
for more info, and study Yield Streaks (band-break) (if approach to all
year low, should consider sell), totally refactor that for bond yield
curve, on low yield consider sell, high yield consider buy, totally
refactor portfolio rules disregarding the current set up") and its LEVEL
RE-THINK the same day (user-directed "when local bond yield is low,
should consider sell not buy, totally re-thinking the logic").

THE AXIOM IS THE STRUCTURE: the BOND leg's stance follows the yield's
LEVEL, the INDEX leg follows its own wash.

THE TRIGGER — the index wash under two regime conditions and the
LOGIC ANCHOR (2026-11-30, user-directed "add a logic anchor that set
one curve as anchor, then another curve as next that should be anchor
signal date or in any next 5d to trigger"; the yield curve ANCHORS —
its signal date D opens [D, D+5 trading rows] and the index is the NEXT
curve, triggering on D or within the window; the event — and the
measured forecast — stamps on the index trigger day T, the first day
BOTH signals have triggered, per "performance evaluation that should do
forecast once both signals are trigger"; the study measured the
window-added events at +0.80% from T vs −1.27% from the anchor day):

  the INDEX leg   in its own RSI capitulation tail (window 10/14 x tail
                  1/2/3/5% — the family's bars; a stock oscillator is
                  right for a stock leg)
  the YIELD leg   one ANCHOR SIGNAL CLASS within the window — a RALLY
                  rung (its yield at or below z σ under its trailing
                  20-row mean, z the rungs 2 / 1.5 / 1 σ) or the
                  recently-high RSI ENTRY (the determination: the
                  yield-level RSI at debt windows 30/25 in its own top
                  2/5% tail — the bond at its all-year LOW price; the
                  study picked RSI over position/z/ROC/MACD/band
                  families, hp_debt_recent_state_study_2026-11-30.py);
                  the loosest AT-LEAST rung NONE (no yield condition)
  the LEVEL VETO  the yield MORE than x bp above its trailing-year
                  (252-row) LOW — at the all-year low itself the index
                  is not bought either. x the ladder 10 → 5 bp, widest
                  first
  the SEE-SAW ON  the rolling 120-row corr of the index's daily return
                  with the yield's change > 0 — the two legs actually
                  hedge (stocks down → yields down → bonds up)

THE ACTIONS — what the event does with each leg (members.py sets the
records; the cells measure the INDEX LEG's own forward blend):

  the INDEX leg   BOUGHT
  the BOND leg    by the RECENT-HIGH determination (2026-11-30, user-
                  directed "if debt yield is recently high should buy,
                  otherwise sell"): BUY the bond iff the yield-level
                  RSI (primary window x tail) reads its recently-high
                  state within the anchor window ending at the event —
                  the bond at its all-year LOW price (the both-cheap
                  corner: the study's windowed recent-high population
                  bond +0.246% / hit 100%, n=66); otherwise SELL (the
                  stock-over-bond rotation — BUY index / SELL bond)

WHY THE BOND'S STANCE FOLLOWS THE LEVEL (temp_scripts/
hp_debt_level_matrix_study_2026-11-30.py + hp_debt_rethink_study_
2026-11-30.py — the 10Y x the 4 flagships; bond figures = what a HOLDER
makes): the wash as first shipped bought the bond as its hedge with the
yield in the BOTTOM THIRD of its range on 66% of its events (median
position 25%) — and there the bond leg is worth least:

  the wash events by the yield's zone    n     INDEX leg    the BOND leg
  LOW  (bottom third)                  168   +2.78% / 76%   +0.05% / 60%
  MID  (middle third)                   54   +1.00% / 65%   +0.16% / 91%
  HIGH (top third)                      31   +0.80% / 68%   +0.21% / 100%

Across all days the bond's forward return ranks with the level at every
horizon (60d: +1.04% / 79% at the low end, +1.33% / 95% mid, +1.59% / 98%
at the high end; risk-adjusted 0.74 vs 1.77) — the axiom holds as a
RANKING. It does not hold as a SHORT: the bond still rises in the low
zone in 5 of 6 years (2025 the exception: −0.03% at these events), and a
seller wins 11–40% of the time at every horizon to 120d, in every
direction, floor regime and CN-US spread regime — so the sell is the
pair's STANCE (the bond is not held there), never a stand-alone short
rule. Selling the bond to buy stocks loses outright in 4 of 6 years at
low yields (60d stock-minus-bond −5.7 / −3.7 / −6.3 / −11.9% in
2021 / 22 / 23 / 26) — the rotation's edge here is the index LEG, not
the short.

WHY THE TWO TRIGGER CONDITIONS (the study, temp_scripts/
hp_debt_level_seesaw_study_2026-11-30.py + hp_debt_rules_replay2_
2026-11-30.py — the rally-qualified wash's unselected population, the
index leg's forward blend):

  the whole rally-qualified wash            n=712   +0.86%  hit 54%
  … the events the LEVEL VETO removes       n=414   +0.29%  hit 44%
  … the events the SEE-SAW removes          n=252   −0.23%  hit 45%
  … the kept population (both clear)        n=218   +2.25%  hit 68%

Two independent conditions, each rescuing its own year — the veto 2026
(+1.61 vs −0.05 on the plain wash; the autumn-2026 cluster was 57 events
on the 56 pairs, the bench's four all AT the year low and all losers),
the see-saw 2022 (its OFF events −0.79).

THE MEASURED ASYMMETRY CHECKS (run + logged, rows discarded — the
family's trio/mirror.py pattern): the SELLOFF wash (the bond selling
off with the equity), the index blow-off x rich premium, and the
refactor's own SELL side — a SELL of the bond as the yield approaches
its year low, a SELL of the index at its blow-off there. Both measure
NEGATIVE unselected (the bond still drifts up at the year low: a naked
short loses on 56/56 pairs) — the honest negative behind the stance.

cudf layout: the candidates read whole-frame bool columns (the fetch's
trend / level gauges and the pair's see-saw joined onto the debt chunk)
— elementwise ANDs, no per-row work here."""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from _common.df_utils import host_array

from analysis.analysis_signals import config as cfg
from analysis.analysis_signals.engines.rule_base import Candidate, RuleEntry
from analysis.analysis_signals.fetch.inputs._hedge_pairs import (
    bar_suffix,
)
from analysis.analysis_signals.fetch.inputs._hedge_pairs_debt import (
    seesaw_columns,
    yield_z_token,
)

from analysis.analysis_signals.engines.signal_families.hedge_pairs._commons.anchor import (
    anchor_window_mask,
)
from analysis.analysis_signals.engines.signal_families.hedge_pairs._commons.bar_defs import (
    debt_bar_def,
    trio_bar_def,
)
from analysis.analysis_signals.engines.signal_families.hedge_pairs._commons.constants import (
    DEBT_WASH_KIND,
    DEPTH_SCALE,
    PAIR_K,
    WEIGHTING,
)

from analysis.analysis_signals.engines.signal_families.hedge_pairs.debt.mode import (
    DEBT_BOND_RESPONSE,
    DEBT_INDEX_RESPONSE,
)

logger = logging.getLogger(__name__)

# the response axis: the index leg's own close (the forward-blend set is
# attached per debt chunk — not one of the family's FORWARD_PRICE_COLS)
DEBT_RESPONSE_COL = DEBT_INDEX_RESPONSE


class DebtWashMixin(RuleEntry):
    """The DEBT-mode wash's method. A partial HedgePairTrioEntry —
    never instantiated alone."""

    # -- the two regime conditions ------------------------------------
    @staticmethod
    def _level_ok(frame: pd.DataFrame, low_bp: int) -> pd.Series:
        """The LEVEL VETO cleared: the yield MORE than ``low_bp`` bp
        above its trailing-year low (pure bool — no level reading yet
        reads False)."""
        return (frame["dlo_b"] > float(low_bp)).fillna(False)

    @staticmethod
    def _seesaw_on(frame: pd.DataFrame) -> pd.Series:
        """The SEE-SAW ON: the pair's rolling corr above the bar (pure
        bool — a NaN gauge reads False)."""
        return (frame[seesaw_columns()[0]]
                > cfg.HP_DEBT_SEESAW_MIN_CORR).fillna(False)

    # -- the candidates ------------------------------------------------
    def _debt_candidates(self, frame: pd.DataFrame,
                         selloff: bool = False) -> list[Candidate]:
        """The candidates over LEVEL VETO x ANCHOR SIGNAL CLASS x RSI
        WINDOW x TAIL. VETO-MAJOR, WIDEST FIRST (10bp before 5bp): the
        frequency floor takes the first floor-meeting candidate, so a
        pair keeps the widest low-yield zone that still fires every
        year. Within a veto the ANCHOR SIGNAL CLASSES strongest first —
        the rally rungs 2/1.5/1σ (the yield's z at or below −x against
        its trailing mean) then the recently-high RSI entries (the
        logic-anchor determination: the yield-level RSI in its own top
        tail — primary window first, tight tail first) — each WINDOWED:
        the yield curve ANCHORS at its signal date D and the index
        trigger is kept on D..HP_DEBT_ANCHOR_WINDOW (diff 0 = the same
        day, so the shipped same-day AND is the window's diff-0 case);
        the EVENT — and the measured forecast — stamps on the index
        trigger day T, the first day BOTH signals have triggered. NONE
        the loosest at-least rung (no yield condition). With ``selloff``
        the yield side flips to its SELLOFF rungs (the asymmetry check's
        population — the rsi entries and the none rung are skipped
        there). The depth / reference / recorded value are the INDEX
        leg's own (bar − RSI)."""
        candidates: list[Candidate] = []
        side = "ys" if selloff else "yr"
        tails = [pct for pct in sorted(cfg.HP_LEG_TAIL_PCTS)
                 if pct <= cfg.HP_DEBT_INDEX_TAIL_MAX]
        on = self._seesaw_on(frame)
        # the ANCHOR SIGNAL CLASSES, strongest first: (name, anchor
        # column, the rally rung z, the determination's rsi window/tail)
        signals: list[tuple[str, str | None, float | None, int | None,
                            int | None]] = []
        for z in cfg.HP_DEBT_RALLY_LADDER:
            if z is None:
                continue
            signals.append((f"rally{z:g}", f"{side}_{yield_z_token(z)}_b",
                            z, None, None))
        if not selloff:
            for w in cfg.HP_DEBT_RSI_WINDOWS:
                for p in cfg.HP_DEBT_RSI_TAILS:
                    signals.append((f"rsi{w}t{p}", f"yhie{p}_w{w}_b",
                                    None, w, p))
        anchor_w = cfg.HP_DEBT_ANCHOR_WINDOW
        for low_bp in cfg.HP_DEBT_LEVEL_LOW_BPS:
            regime = self._level_ok(frame, low_bp) & on
            for w in cfg.HP_LEG_RSI_WINDOWS:
                suf = bar_suffix(w)
                rsi = frame[f"rsi{suf}_a"]
                for pct in tails:
                    bar = frame[f"bar_b{pct}{suf}_a"]
                    base = (frame[f"bb{pct}{suf}_a"] & regime).fillna(False)
                    rows = list(signals)
                    if not selloff:
                        rows.append(("none", None, None, None, None))
                    for cls, col, z, rw, rp in rows:
                        mask = base if col is None else \
                            anchor_window_mask(frame, col, base, anchor_w)
                        candidates.append(Candidate(
                            key=f"veto{low_bp}_{cls}_w{w}_tail{pct}",
                            mask=mask,
                            reference=bar,
                            depth=(bar - rsi) / DEPTH_SCALE,
                            value_col=f"rsi{suf}_a",
                            params={"bar_def": debt_bar_def(
                                DEBT_WASH_KIND, pct, w, z, low_bp,
                                signal_class=cls, rsi_window=rw,
                                rsi_tail=rp)},
                        ))
        return candidates

    def _run_debt_wash(self, frame: pd.DataFrame,
                       ) -> tuple[list[dict], list[dict]]:
        """The DEBT-mode wash cell run on the built debt chunk frame:
        the index washed within the ANCHOR WINDOW of a yield-leg signal
        class (a rally rung or the recently-high entry — the yield
        curve anchors, the index is the next curve; the event stamps on
        the index trigger day where BOTH signals have triggered, so the
        forecast measures from there), under the level veto and the
        see-saw — episode-first (the family's K-absorb), measured on
        the INDEX LEG's forward blend under the family's loose gate +
        per-year frequency floor + pooled tier. TWO witnesses — the
        index leg and the yield leg (the pair's own two legs; no market
        curve)."""
        rules, history = self.run_cells(
            frame, "hp_debt_wash", "buy", self._debt_candidates(frame),
            k=PAIR_K,
            value_col="rsi_a", depth_factor=0.5,
            response_col=DEBT_RESPONSE_COL,
            freq_floor_per_year=cfg.HP_MIN_EVENTS_PER_YEAR,
            gate_min=cfg.HP_GATE_DIR_AVE_MIN,
            pooled_dir_ave_min=cfg.HP_POOLED_DIR_AVE_MIN,
            # the yield leg rides the cell's pair code
            # ('<index>~<leg>') — the chunk spans every leg of config
            # HP_DEBT_YIELD_LEGS
            extra_params={
                "witnesses": ["leg_a", "yield"],
                "pair_weighting": WEIGHTING,
                "response": "index_leg",
                # THE LOGIC ANCHOR: the yield curve's signal date opens
                # [D, D+window]; the index triggers within it; the
                # forecast starts once BOTH signals have triggered
                "anchor": {"window": cfg.HP_DEBT_ANCHOR_WINDOW,
                           "anchor_curve": "yield_leg",
                           "next_curve": "index_leg"},
                "signal_classes": (
                    [f"rally{z:g}" for z in cfg.HP_DEBT_RALLY_LADDER
                     if z is not None]
                    + [f"rsi{w}t{p}" for w in cfg.HP_DEBT_RSI_WINDOWS
                       for p in cfg.HP_DEBT_RSI_TAILS]
                    + ["none"]),
                "rsi_windows": list(cfg.HP_DEBT_RSI_WINDOWS),
                "rsi_tails": list(cfg.HP_DEBT_RSI_TAILS),
                "rsi_rank_window": cfg.HP_DEBT_RSI_RANK_WINDOW,
                "level_low_bps": list(cfg.HP_DEBT_LEVEL_LOW_BPS),
                "level_window": cfg.HP_DEBT_LEVEL_WINDOW,
                "rally_ladder": [z if z is not None else "none"
                                 for z in cfg.HP_DEBT_RALLY_LADDER],
                "seesaw": {"window": cfg.HP_DEBT_SEESAW_WINDOW,
                           "min_corr": cfg.HP_DEBT_SEESAW_MIN_CORR},
                # the BOND leg's stance by the RECENT-HIGH determination
                # (the yield-level RSI in its own top tail, within the
                # anchor window at the event)
                "bond_stance": {
                    "buy_when": "yield_recent_high",
                    "rsi_window": cfg.HP_DEBT_RSI_WINDOWS[0],
                    "rsi_tail": cfg.HP_DEBT_RSI_TAILS[0],
                    "within": cfg.HP_DEBT_ANCHOR_WINDOW,
                    "index_action": "buy"},
            },
        )
        logger.info(f"[hedge_pairs] hp_debt_wash/buy: {len(rules)} "
                    f"orchestrating cells, {len(history)} events")
        return rules, history

    # -- evidence digests + the measured asymmetry checks ----------------
    def _population_digest(self, frame: pd.DataFrame, mask: pd.Series,
                           response_col: str, label: str) -> None:
        """The UNSIGNED forward-blend digest of a population — run-log
        evidence only (what a seller gives up / what a veto removes):
        n / mean / hit over the measurable rows (the sanctioned host
        boundary — ONE unwrap of the masked blend column)."""
        blend_col, ok_col, _ = self._blend_col_names(response_col)
        ok = mask.fillna(False) & frame[ok_col]
        vals = host_array(frame[blend_col].where(ok).to_numpy(
            dtype="float64", na_value=np.nan))
        vals = vals[np.isfinite(vals)]
        if len(vals) == 0:
            logger.info(f"[hedge_pairs] {label}: no measurable rows")
            return
        logger.info(f"[hedge_pairs] {label}: n={len(vals)} "
                    f"forward {vals.mean() * 100:+.3f}% "
                    f"hit {(vals > 0).mean() * 100:.0f}%")

    def _check_debt_asymmetry(self, frame: pd.DataFrame) -> None:
        """The mode's MEASURED checks (run + logged, rows discarded —
        the trio/mirror.py pattern):
        (1) the SELLOFF wash — the index washed while the yield leg is
        SELLING OFF (its yield >= z σ ABOVE its trailing mean: the hedge
        failing together with the equity), under the same level veto +
        see-saw;
        (2) the index blow-off (its own RSI top tail) while the premium
        is RICH (z <= −1) — the sell side's exit-timing claim;
        (3) the LOW-YIELD SELL — the user's "low yield → sell", measured
        both ways: a SELL of the BOND as the yield approaches its year
        low (the bond leg's own blend) and a SELL of the INDEX at its
        RSI blow-off there (the index leg's). The study measured both
        NEGATIVE unselected; the digest lines record what a seller gives
        up. No sell rule ships from the low-yield state — it is the
        pair's NO-BUY veto.
        (4) the veto's own evidence: the rally-qualified wash AT the
        year low and under the see-saw OFF — the populations the two
        regime conditions remove."""
        # (1) the selloff wash
        r, h = self.run_cells(
            frame, "hp_debt_wash", "buy", self._debt_candidates(
                frame, selloff=True), k=PAIR_K,
            value_col="rsi_a", depth_factor=0.5,
            response_col=DEBT_RESPONSE_COL,
            extra_params={"witnesses": ["leg_a", "yield"]},
        )
        logger.info(f"[hedge_pairs] hp_debt_wash/buy SELLOFF wash "
                    f"(ASYMMETRY CHECK, not shipped): measured {len(r)} "
                    f"cells / {len(h)} events — rows discarded")
        # (2) the blow-off x rich premium
        blowoff: list[Candidate] = []
        rich = frame["erp_z"] <= -1.0
        for w in cfg.HP_LEG_RSI_WINDOWS:
            suf = bar_suffix(w)
            rsi = frame[f"rsi{suf}_a"]
            for pct in sorted(cfg.HP_LEG_TAIL_PCTS):
                bar = frame[f"bar_s{pct}{suf}_a"]
                blowoff.append(Candidate(
                    key=f"w{w}_tail{pct}",
                    mask=(frame[f"bs{pct}{suf}_a"] & rich).fillna(False),
                    reference=bar, depth=(rsi - bar) / DEPTH_SCALE,
                    value_col=f"rsi{suf}_a",
                    params={"bar_def": trio_bar_def(
                        "debt_blowoff_rich", pct, w)}))
        r, h = self.run_cells(
            frame, "hp_debt_wash", "sell", blowoff, k=PAIR_K,
            value_col="rsi_a", depth_factor=0.5,
            response_col=DEBT_RESPONSE_COL,
            extra_params={"witnesses": ["leg_a"]},
        )
        logger.info(f"[hedge_pairs] hp_debt_wash/sell BLOW-OFF x RICH "
                    f"premium (ASYMMETRY CHECK, not shipped): measured "
                    f"{len(r)} cells / {len(h)} events — rows discarded")
        # (3) the low-yield SELL — the bond, then the index
        widest = max(cfg.HP_DEBT_LEVEL_LOW_BPS)
        at_low = frame["dlo_b"] <= float(widest)
        r, h = self.run_cells(
            frame, "hp_debt_wash", "sell",
            [Candidate(key=f"year_low_{x}",
                       mask=(frame["dlo_b"] <= float(x)).fillna(False),
                       reference=frame["bhi_b"],
                       depth=pd.Series(0.0, index=frame.index, dtype="float64"),
                       value_col="yld",
                       params={"bar_def": {
                           "kind": "debt_year_low_sell",
                           "level_low_bp": x,
                           "level_window": cfg.HP_DEBT_LEVEL_WINDOW}})
             for x in cfg.HP_DEBT_LEVEL_LOW_BPS],
            k=PAIR_K, value_col="yld", depth_factor=0.5,
            response_col=DEBT_BOND_RESPONSE,
            extra_params={"witnesses": ["yield"]},
        )
        logger.info(f"[hedge_pairs] hp_debt_wash/sell BOND at the "
                    f"year-low approach (ASYMMETRY CHECK, not shipped): "
                    f"measured {len(r)} cells / {len(h)} events — rows "
                    f"discarded")
        self._population_digest(frame, at_low, DEBT_BOND_RESPONSE,
                                f"the bond's forward blend AT the year "
                                f"low (<= {widest}bp above it) — what a "
                                f"seller gives up")
        top: list[Candidate] = []
        for w in cfg.HP_LEG_RSI_WINDOWS:
            suf = bar_suffix(w)
            rsi = frame[f"rsi{suf}_a"]
            for pct in sorted(cfg.HP_LEG_TAIL_PCTS):
                bar = frame[f"bar_s{pct}{suf}_a"]
                top.append(Candidate(
                    key=f"w{w}_tail{pct}",
                    mask=(frame[f"bs{pct}{suf}_a"] & at_low).fillna(False),
                    reference=bar, depth=(rsi - bar) / DEPTH_SCALE,
                    value_col=f"rsi{suf}_a",
                    params={"bar_def": trio_bar_def(
                        "debt_blowoff_year_low", pct, w)}))
        r, h = self.run_cells(
            frame, "hp_debt_wash", "sell", top, k=PAIR_K,
            value_col="rsi_a", depth_factor=0.5,
            response_col=DEBT_RESPONSE_COL,
            extra_params={"witnesses": ["leg_a"]},
        )
        logger.info(f"[hedge_pairs] hp_debt_wash/sell INDEX blow-off at "
                    f"the year-low approach (ASYMMETRY CHECK, not "
                    f"shipped): measured {len(r)} cells / {len(h)} "
                    f"events — rows discarded")
        # (4) what the two regime conditions remove
        suf = bar_suffix(cfg.HP_LEG_RSI_WINDOWS[0])
        z_ref = (1.5 if 1.5 in cfg.HP_DEBT_YIELD_RALLY_ZS
                 else min(cfg.HP_DEBT_YIELD_RALLY_ZS))
        rally = frame[f"yr_{yield_z_token(z_ref)}_b"]
        for pct in (cfg.HP_DEBT_INDEX_TAIL_MAX,):
            wash = frame[f"bb{pct}{suf}_a"] & rally
            self._population_digest(
                frame, wash & at_low, DEBT_RESPONSE_COL,
                f"the rally-qualified wash AT the year low (what the "
                f"LEVEL VETO removes; RSI({cfg.HP_LEG_RSI_WINDOWS[0]}) "
                f"tail {pct}% · rally {z_ref:g}σ)")
            self._population_digest(
                frame, wash & ~self._seesaw_on(frame), DEBT_RESPONSE_COL,
                f"the rally-qualified wash under the SEE-SAW OFF (what "
                f"the see-saw removes)")
            self._population_digest(
                frame, wash & self._level_ok(frame, widest)
                & self._seesaw_on(frame), DEBT_RESPONSE_COL,
                f"the rally-qualified wash KEPT by both conditions")
