"""The hp_debt_blowoff run — the DEBT mode's SELL-the-index mirror
(2026-12-02, user-directed "try both direction that for now only anchor
debt curve sell only, also add buy as well, also do opposite for index
curve"): the exact structural mirror of hp_debt_wash, both legs'
actions flipped.

THE TRIGGER — the index BLOW-OFF under two regime conditions and the
LOGIC ANCHOR (the yield curve ANCHORS exactly as in the wash — its
signal date D opens [D, D+5 trading rows] and the index triggers on D
or within the window; the event — and the measured forecast — stamps
on the index trigger day T):

  the INDEX leg   in its own RSI blow-off TOP tail (window 10/14 x
                  tail 1/2/3/5% — the family's bars, mirrored: the
                  wash's bottom-tail breach columns are ``bb``/``bar_b``,
                  the blow-off's ``bs``/``bar_s``)
  the YIELD leg   one ANCHOR SIGNAL CLASS within the window — a SELLOFF
                  rung (its yield at or ABOVE z σ over its trailing
                  20-row mean — the ``ys`` breach columns the selloff
                  asymmetry check already reads) or the recently-LOW
                  RSI ENTRY (the yield-level RSI at debt windows 30/25
                  in its own bottom 2/5% tail — the ``yloe`` entry
                  columns; the mirror of the wash's recently-high
                  ``yhie`` class) — the loosest AT-LEAST rung NONE
  the LEVEL VETO  the yield MORE than x bp BELOW its trailing-year
                  (252-row) HIGH (config HP_DEBT_LEVEL_HIGH_BPS, the
                  wash's veto mirrored): the rule must not fire while
                  the yield PRESSES its year high — that state is the
                  HIGH-yield turn rule's territory (hp_debt_yield_high
                  already buys the bond there)
  the SEE-SAW ON  the SAME condition as the wash — the 120-row corr of
                  the index's return with the yield's change > 0 (the
                  two legs actually hedge, in either direction)

THE ACTIONS — the mirror image of the wash's:

  the INDEX leg   SOLD (the orchestrating ``sell`` — measured on the
                  INDEX leg's own forward blend, the sell is right when
                  the index falls after its blow-off)
  the BOND leg    by the SAME RECENT-HIGH determination the wash uses
                  (2026-11-30, user-directed "if debt yield is recently
                  high should buy, otherwise sell"): BUY the bond iff
                  the yield-level RSI (primary window x tail) reads its
                  recently-high state within the anchor window ending
                  at the event. At the mirror's SELLOFF-anchored events
                  the yield has been RISING, so the determination reads
                  true — the bond is BOUGHT (the axiom's cheap-bond
                  side: "add buy as well"); the none / recently-low
                  rungs keep the axiom honest where the yield's state
                  does not support a buy (the bond rich → SOLD). THE
                  MARKER AUDIT: BUY at the yield HIGH, SELL the index
                  at its top — both directions of the debt axiom
                  (2026-12-02, user-directed twice), no inversion.

The bond side also carries its own honest digest (the bond's forward
blend at the mirror events — what a bond buyer makes), the asymmetry
checks' discipline.

cudf layout: the candidates read whole-frame bool columns (the fetch's
trend / level gauges and the pair's see-saw joined onto the debt chunk)
— elementwise ANDs, no per-row work here."""
from __future__ import annotations

import logging

import pandas as pd

from analysis.analysis_signals import config as cfg
from analysis.analysis_signals.engines.rule_base import Candidate, RuleEntry
from analysis.analysis_signals.fetch.inputs._hedge_pairs import (
    bar_suffix,
)
from analysis.analysis_signals.fetch.inputs._hedge_pairs_debt import (
    yield_z_token,
)

from analysis.analysis_signals.engines.signal_families.hedge_pairs._commons.anchor import (
    anchor_window_mask,
)
from analysis.analysis_signals.engines.signal_families.hedge_pairs._commons.bar_defs import (
    debt_bar_def,
)
from analysis.analysis_signals.engines.signal_families.hedge_pairs._commons.constants import (
    DEBT_BLOWOFF_KIND,
    DEPTH_SCALE,
    PAIR_K,
    WEIGHTING,
)

from analysis.analysis_signals.engines.signal_families.hedge_pairs.debt.mode import (
    DEBT_BOND_RESPONSE,
    DEBT_INDEX_RESPONSE,
)

logger = logging.getLogger(__name__)


class DebtBlowoffMixin(RuleEntry):
    """The DEBT-mode blow-off mirror's method. A partial
    HedgePairTrioEntry — never instantiated alone."""

    # -- the mirrored regime condition ---------------------------------
    @staticmethod
    def _level_high_ok(frame: pd.DataFrame, high_bp: int) -> pd.Series:
        """The LEVEL VETO (mirrored) cleared: the yield MORE than
        ``high_bp`` bp BELOW its trailing-year high (pure bool)."""
        return (frame["dhi_b"] > float(high_bp)).fillna(False)

    # -- the candidates -------------------------------------------------
    def _debt_blowoff_candidates(self, frame: pd.DataFrame,
                                 ) -> list[Candidate]:
        """The mirror's candidates over the HIGH-VETO x ANCHOR SIGNAL
        CLASS x RSI WINDOW x TAIL — the wash's candidate grid mirrored:
        veto-major widest first (10bp before 5bp), within a veto the
        anchor classes strongest first (the selloff rungs 2/1.5/1σ —
        the yield's z at or above +x against its trailing mean — then
        the recently-low RSI entries, each WINDOWED by the logic
        anchor; NONE the loosest at-least rung). The depth / reference
        / recorded value are the INDEX leg's own, top side (RSI above
        its top-tail bar)."""
        candidates: list[Candidate] = []
        tails = [pct for pct in sorted(cfg.HP_LEG_TAIL_PCTS)
                 if pct <= cfg.HP_DEBT_INDEX_TAIL_MAX]
        on = self._seesaw_on(frame)
        # the ANCHOR SIGNAL CLASSES, strongest first: (name, anchor
        # column, the selloff rung z, the determination's rsi window /
        # tail) — the recently-low ENTRY state runs of the yield-level
        # RSI (the mirror of the wash's ``yhie`` entries)
        signals: list[tuple[str, str | None, float | None, int | None,
                            int | None]] = []
        for z in cfg.HP_DEBT_YIELD_RALLY_ZS:
            if z is None:
                continue
            signals.append((f"selloff{z:g}", f"ys_{yield_z_token(z)}_b",
                            z, None, None))
        for w in cfg.HP_DEBT_RSI_WINDOWS:
            for p in cfg.HP_DEBT_RSI_TAILS:
                signals.append((f"rsi_low{w}t{p}", f"yloe{p}_w{w}_b",
                                None, w, p))
        anchor_w = cfg.HP_DEBT_ANCHOR_WINDOW
        for high_bp in cfg.HP_DEBT_LEVEL_HIGH_BPS:
            regime = self._level_high_ok(frame, high_bp) & on
            for w in cfg.HP_LEG_RSI_WINDOWS:
                suf = bar_suffix(w)
                rsi = frame[f"rsi{suf}_a"]
                for pct in tails:
                    bar = frame[f"bar_s{pct}{suf}_a"]
                    base = (frame[f"bs{pct}{suf}_a"] & regime).fillna(False)
                    rows = list(signals) + [("none", None, None,
                                             None, None)]
                    for cls, col, z, rw, rp in rows:
                        mask = base if col is None else \
                            anchor_window_mask(frame, col, base, anchor_w)
                        candidates.append(Candidate(
                            key=f"veto{high_bp}_{cls}_w{w}_tail{pct}",
                            mask=mask,
                            reference=bar,
                            depth=(rsi - bar) / DEPTH_SCALE,
                            value_col=f"rsi{suf}_a",
                            params={"bar_def": _blowoff_bar_def(
                                pct, w, z, high_bp, cls, rw, rp)},
                        ))
        return candidates

    def _run_debt_blowoff(self, frame: pd.DataFrame,
                          ) -> tuple[list[dict], list[dict]]:
        """The DEBT-mode blow-off mirror cell run on the built debt
        chunk frame: the index blow-off within the ANCHOR WINDOW of a
        yield-leg SPIKE signal class (a selloff rung or the
        recently-low entry — the yield curve anchors, the index is the
        next curve; the event stamps on the index trigger day where
        BOTH signals have triggered, so the forecast measures from
        there), under the mirrored level veto (below the year high)
        and the see-saw — episode-first (the family's K-absorb),
        measured on the INDEX LEG's forward blend under the family's
        loose gate + per-year frequency floor + pooled tier. TWO
        witnesses — the index leg and the yield leg (the pair's own
        two legs; no market curve). Plus the BOND side's honest digest
        at the mirror events."""
        rules, history = self.run_cells(
            frame, "hp_debt_blowoff", "sell",
            self._debt_blowoff_candidates(frame),
            k=PAIR_K,
            value_col="rsi_a", depth_factor=0.5,
            response_col=DEBT_INDEX_RESPONSE,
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
                    [f"selloff{z:g}" for z in cfg.HP_DEBT_YIELD_RALLY_ZS
                     if z is not None]
                    + [f"rsi_low{w}t{p}" for w in cfg.HP_DEBT_RSI_WINDOWS
                       for p in cfg.HP_DEBT_RSI_TAILS]
                    + ["none"]),
                "rsi_windows": list(cfg.HP_DEBT_RSI_WINDOWS),
                "rsi_tails": list(cfg.HP_DEBT_RSI_TAILS),
                "rsi_rank_window": cfg.HP_DEBT_RSI_RANK_WINDOW,
                "level_high_bps": list(cfg.HP_DEBT_LEVEL_HIGH_BPS),
                "level_window": cfg.HP_DEBT_LEVEL_WINDOW,
                "selloff_ladder": [z if z is not None else "none"
                                   for z in cfg.HP_DEBT_YIELD_RALLY_ZS],
                "seesaw": {"window": cfg.HP_DEBT_SEESAW_WINDOW,
                           "min_corr": cfg.HP_DEBT_SEESAW_MIN_CORR},
                # the BOND leg's stance by the SAME RECENT-HIGH
                # determination the wash uses — at the mirror's
                # selloff-anchored events the yield has been rising, so
                # the determination reads true and the bond is BOUGHT
                # (the axiom's cheap-bond side); SOLD where it does not
                "bond_stance": {
                    "buy_when": "yield_recent_high",
                    "rsi_window": cfg.HP_DEBT_RSI_WINDOWS[0],
                    "rsi_tail": cfg.HP_DEBT_RSI_TAILS[0],
                    "within": cfg.HP_DEBT_ANCHOR_WINDOW,
                    "index_action": "sell"},
            },
        )
        logger.info(f"[hedge_pairs] hp_debt_blowoff/sell: {len(rules)} "
                    f"orchestrating cells, {len(history)} events")
        self._digest_bond_side(frame)
        return rules, history

    def _digest_bond_side(self, frame: pd.DataFrame) -> None:
        """The BOND side's honest digest at the mirror events (the
        asymmetry checks' discipline — run + logged, no rows): the
        bond's own forward blend at the loosest spike-anchored blow-off
        population under the widest high veto + the see-saw — what a
        bond buyer makes at the events the rule's stance buys."""
        widest = max(cfg.HP_DEBT_LEVEL_HIGH_BPS)
        regime = self._level_high_ok(frame, widest) & self._seesaw_on(frame)
        loosest_z = min(cfg.HP_DEBT_YIELD_RALLY_ZS)
        suf = bar_suffix(cfg.HP_LEG_RSI_WINDOWS[0])
        spike = frame[f"ys_{yield_z_token(loosest_z)}_b"]
        pop = (frame[f"bs{cfg.HP_DEBT_INDEX_TAIL_MAX}{suf}_a"]
               & spike & regime).fillna(False)
        self._population_digest(
            frame, pop, DEBT_BOND_RESPONSE,
            f"the bond's forward blend at the blow-off mirror events "
            f"(blow-off RSI({cfg.HP_LEG_RSI_WINDOWS[0]}) tail "
            f"{cfg.HP_DEBT_INDEX_TAIL_MAX}% x selloff "
            f"{loosest_z:g}σ, > {widest}bp below the year high, "
            f"see-saw on) — what a bond buyer makes")


def _blowoff_bar_def(pct: int, w: int | None, z: float | None,
                     high_bp: int, cls: str, rw: int | None,
                     rp: int | None) -> dict:
    """The mirror candidate's bar_def — the wash's ``debt_bar_def``
    shape with the veto rung recorded under its MIRROR key
    (``level_high_bp`` — the bp BELOW the year high the cell fired
    under; the shared builder's ``level_low_bp`` key would misread it,
    and the fragments' low-veto extraction would pick the value up as
    the wash's veto)."""
    bd = debt_bar_def(DEBT_BLOWOFF_KIND, pct, w, z, high_bp,
                      signal_class=cls, rsi_window=rw, rsi_tail=rp)
    bd.pop("level_low_bp", None)
    bd["level_high_bp"] = high_bp
    return bd
