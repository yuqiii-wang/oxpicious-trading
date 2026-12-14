"""The DEBT-mode events' member records — the cell-level records the
triggered debt portfolio signals set themselves (one per LEG; payload-
only vocabulary, no rule rows behind the witnesses — the pair's TWO legs
since the 2026-11-29 two-leg refactor, user-directed "refactor the rule
that there should be two legs"; restructured 2026-11-30 with the
yield-level refactor):

  hp_debt_wash        the INDEX witness (leg A at its own day — the start
        (buy the      of its deepest-alive RSI-tail breach run at the
        index; the    event, the hp_rsi_witness_leg_a label, carrying the
        bond's        event-day equity-bond premium as context) + the
        stance by     YIELD leg's witness (hp_debt_witness_yield — the
        the yield's   leg's trend reading, its rally bar on a rally rung
        recent high)  or the loosest bar as a plain reference on the
                      none rung, PLUS the regime readings the rule fired
                      under: the yield's bp above its trailing-year low,
                      its position in that range (context), the pair's
                      see-saw correlation, and the BOND LEG'S STANCE the
                      RECENT-HIGH determination sets (2026-11-30,
                      user-directed "if debt yield is recently high
                      should buy, otherwise sell"): ``buy`` iff the
                      yield-level RSI (primary window x tail) reads its
                      recently-high state within the ANCHOR WINDOW
                      ending at the event (the bond at its all-year LOW
                      price — the both-cheap corner), ``sell`` otherwise
                      (the stock-over-bond rotation — BUY index / SELL
                      bond). Supersedes the same-day range-position sell
                      zone (HP_DEBT_BOND_SELL_POS; the position stays on
                      the record as the ``yield_range_pos`` context).
  hp_debt_yield_high the YIELD leg's witness (hp_debt_witness_level —
        (buy the      the turn: the yield back below its year-high band
        bond)         after its HIGH streak) + the INDEX witness (the
                      pair's other leg at the event day — its own RSI vs
                      its bottom bar, ``index_washed`` recording whether
                      it joins from its own tail; ``recent_high`` the
                      RSI determination's state at the turn day).
  hp_debt_blowoff    the wash's records MIRRORED (2026-12-02, the
        (sell the    both-directions rule): the INDEX witness at its
        index, buy   blow-off TOP-tail run start (the leg SOLD) + the
        the bond)    YIELD leg's witness with its SPIKE margin (the
                      selloff rung), the mirrored regime reading (the
                      bp below the trailing-year high) and the SAME
                      RECENT-HIGH determination's stance (buy at the
                      selloff events — the axiom's cheap-bond side).

The yield leg is any of config HP_DEBT_YIELD_LEGS and rides the record
as its code. No market curve witnesses a debt event (it stays in the
INDUSTRY trio's events). The method is MERGED INTO the signal base
class: DebtMembersMixin is composed into HedgePairTrioEntry (via
debt.DebtSub)."""
from __future__ import annotations

import numpy as np

from analysis.analysis_signals import config as cfg
from analysis.analysis_signals.engines.rule_base import RuleEntry
from analysis.analysis_signals.fetch.inputs._hedge_pairs import bar_suffix
from analysis.analysis_signals.fetch.inputs._hedge_pairs_debt import (
    seesaw_columns,
    yield_z_token,
)

from analysis.analysis_signals.engines.signal_families.hedge_pairs._commons.constants import (
    DEPTH_SCALE,
    WITNESS_SUBS,
    WITNESS_TYPE,
)
from analysis.analysis_signals.engines.signal_families.hedge_pairs._commons.members import (
    link_confidence,
    locate_date,
)
from _common.labels import ACTION_CODE, SIGNAL_SUB_TYPE_CODE


def _rounded(value: float) -> float | None:
    return round(float(value), 6) if np.isfinite(value) else None


class DebtMembersMixin(RuleEntry):
    """The debt event members' method. A partial HedgePairTrioEntry —
    never instantiated alone."""

    @staticmethod
    def _erp_context(grid: dict, pos: int) -> dict | None:
        """The event-day equity-bond premium reading off the grid (the
        context columns ride the debt chunk frame); None where the
        index has no premium row that day."""
        if "erp" not in grid:
            return None
        erp = float(grid["erp"][pos])
        if not np.isfinite(erp):
            return None
        return {"erp": _rounded(erp),
                "z_756": _rounded(float(grid["erp_z"][pos])),
                "pct_rank": _rounded(float(grid["erp_pct"][pos]))}

    @staticmethod
    def _level_context(grid: dict, pos: int) -> dict:
        """The yield leg's LEVEL + the pair's SEE-SAW readings at a grid
        row — the regime context every debt witness carries (None where
        a gauge has no reading: the level inside its year warm-up, the
        see-saw inside its window)."""
        return {
            "yield_pct": _rounded(float(grid["yld"][pos])),
            "yield_dlo_bp": _rounded(float(grid["dlo_b"][pos])),
            "yield_dhi_bp": _rounded(float(grid["dhi_b"][pos])),
            "yield_range_pos": _rounded(float(grid["pos_b"][pos])),
            "seesaw_corr": _rounded(float(grid[seesaw_columns()[0]][pos])),
            "seesaw_window": cfg.HP_DEBT_SEESAW_WINDOW,
        }

    @staticmethod
    def _recent_high(grid: dict, pos: int) -> bool:
        """The RECENT-HIGH determination at a grid row (2026-11-30,
        user-directed "if debt yield is recently high should buy,
        otherwise sell"): the yield-level RSI (primary window x tail,
        config HP_DEBT_RSI_WINDOWS[0] x HP_DEBT_RSI_TAILS[0]) in its own
        top tail WITHIN the anchor window ending at ``pos`` — the index
        capitulation can lag the yield's signal by up to the window, so
        the state counts across it (the turn-from-high case: the yield
        was recently high when the wash fires). A missing gauge reads
        False."""
        col = f"yhi{cfg.HP_DEBT_RSI_TAILS[0]}_w{cfg.HP_DEBT_RSI_WINDOWS[0]}_b"
        if col not in grid:
            return False
        lo = max(0, pos - cfg.HP_DEBT_ANCHOR_WINDOW)
        return any(bool(grid[col][i]) for i in range(lo, pos + 1))

    @staticmethod
    def _bond_stance(grid: dict, pos: int) -> str:
        """The BOND leg's stance at a wash event — the RECENT-HIGH
        determination (2026-11-30, user-directed "if debt yield is
        recently high should buy, otherwise sell", replacing the range-
        position sell zone): ``buy`` iff the yield is RECENTLY HIGH
        (the yield-level RSI in its own top tail within the anchor
        window — the bond at its all-year LOW price, the both-cheap
        corner), ``sell`` otherwise (the stock-over-bond rotation)."""
        return "buy" if DebtMembersMixin._recent_high(grid, pos) \
            else "sell"

    def _debt_event_members(self, row: dict, grid: dict | None,
                            window: int | None = None,
                            yield_z: float | None = None,
                            level_low_bp: int | None = None,
                            ) -> list[dict]:
        """The hp_debt_wash event's member records — SET BY THE PORTFOLIO
        SIGNAL ITSELF, one per leg: the INDEX witness at the start of its
        deepest-alive bottom-tail breach run (the trio witnesses' logic
        — the index is the pair's ONE equity witness, so it carries the
        event's full confidence), and the YIELD leg's witness at the
        event day itself. ``yield_z`` — the event's OWN RALLY RUNG (the
        emitted bar_def's; a float on the 2 / 1.5 / 1σ rungs, None on the
        loosest at-least rung): on a rally rung the z sits at or below
        the bar and the witness records its rally margin; on the none
        rung the z is CONTEXT against the loosest configured bar
        (``rally_required`` False). ``level_low_bp`` — the cell's LEVEL
        VETO rung (the yield sat more than this many bp above its
        trailing-year low). The yield witness carries the event's full
        confidence and the two regime readings (its bp above the year
        low, the pair's see-saw correlation); the index witness the
        event-day premium context. No rule rows sit behind these records
        (cell_signals stays empty)."""
        if grid is None:
            return []
        pair = row["code"].split("~")
        pos = locate_date(grid, row["date"])
        if pos is None:
            return []
        # the event's OWN RSI window (the emitted bar_def's) — else the
        # first window whose index wash holds at the event day
        w = window
        if w is None:
            for cand_w in cfg.HP_LEG_RSI_WINDOWS:
                cand_suf = bar_suffix(cand_w)
                if any(bool(grid[f"bb{pct}{cand_suf}_a"][pos])
                       for pct in sorted(cfg.HP_LEG_TAIL_PCTS)):
                    w = cand_w
                    break
        if w is None:
            return []   # the index not in breach cannot witness
        suf = bar_suffix(w)
        deepest = None
        for pct in sorted(cfg.HP_LEG_TAIL_PCTS):   # 1 the deepest
            if bool(grid[f"bb{pct}{suf}_a"][pos]):
                deepest = pct
                break
        if deepest is None:
            return []   # the index not in breach cannot witness
        breach = grid[f"bb{deepest}{suf}_a"]
        start = pos
        while start > 0 and bool(breach[start - 1]):
            start -= 1
        val = float(grid[f"rsi{suf}_a"][start])
        bar = float(grid[f"bar_b{deepest}{suf}_a"][start])
        index_record: dict = {
            "code": pair[0],
            "signal_type": WITNESS_TYPE,
            "signal_sub_type": WITNESS_SUBS["a"],
            "action": row["action"],
            "window": w,
            "date": str(grid["date_d"][start]),
            "signal": round(val, 6),
            "signal_reference": round(bar, 6),
            "confidence": None,   # stamped below — the strength link
            "tail_pct": deepest,
            "erp_context": self._erp_context(grid, start),
        }
        # the trio's relative-strength link over the pair's one equity
        # witness — the full event confidence
        link_confidence([index_record], [(bar - val) / DEPTH_SCALE], row)
        # the yield leg's witness: its trend gauge at the event day vs
        # the event's OWN RALLY RUNG. A rally rung: the z sits at or
        # below the bar, the rally HOLDS with a margin — the witness
        # carries the event's FULL confidence. The none rung: no rally
        # bar was required — the z rides as context against the loosest
        # configured bar (the number stays a numeric reference)
        rally_required = yield_z is not None
        z_ref = float(yield_z) if rally_required \
            else min(cfg.HP_DEBT_YIELD_RALLY_ZS)
        z_bar = -z_ref          # a bond rally = a NEGATIVE yield z
        yz = float(grid["yz_b"][pos])
        if not np.isfinite(yz):
            return []   # no gauge reading at the event day — cannot witness
        # THE BOND LEG'S STANCE (the recent-high determination,
        # 2026-11-30): the user's axiom "if debt yield is recently high
        # should buy, otherwise sell" — the bond is BOUGHT iff its
        # yield-level RSI reads the recently-high state within the
        # anchor window at the event (the bond at its all-year LOW
        # price), SOLD otherwise (the stock-over-bond rotation)
        stance = self._bond_stance(grid, pos)
        rsi_w = cfg.HP_DEBT_RSI_WINDOWS[0]
        rsi_p = cfg.HP_DEBT_RSI_TAILS[0]
        rsi = float(grid[f"yrsi_w{rsi_w}_b"][pos]) \
            if f"yrsi_w{rsi_w}_b" in grid else None
        rsi_bar = float(grid[f"ybar_h{rsi_p}_w{rsi_w}_b"][pos]) \
            if f"ybar_h{rsi_p}_w{rsi_w}_b" in grid else None
        yield_record: dict = {
            "code": pair[1],
            "signal_type": WITNESS_TYPE,
            "signal_sub_type": SIGNAL_SUB_TYPE_CODE["hp_debt_witness_yield"],
            "action": ACTION_CODE[stance],
            "window": cfg.HP_DEBT_YIELD_TREND_WINDOW,
            "date": str(grid["date_d"][pos]),
            "signal": round(yz, 6),
            "signal_reference": round(z_bar, 6),
            "confidence": max(1, int(round(float(row["confidence"])))),
            # the trend reading by name (the API's member-context
            # passthrough reads these keys)
            "yield_z": round(yz, 6),
            "yield_z_bar": round(z_bar, 6),
            "rally_margin_z": round(z_bar - yz, 4),
            "rally_required": rally_required,
            "trend": "yield_leg_rally" if rally_required
            else "yield_leg_context",
            "yield_trend_window": cfg.HP_DEBT_YIELD_TREND_WINDOW,
            # the two regime readings the rule fired under
            "level_low_bp": level_low_bp,
            "level_window": cfg.HP_DEBT_LEVEL_WINDOW,
            # the bond leg's stance + the recent-high determination
            # (the anchor window counts the state across the index's
            # trigger lag) + its readings
            "bond_stance": stance,
            "recent_high": self._recent_high(grid, pos),
            "rsi_window": rsi_w,
            "rsi_tail": rsi_p,
            "yield_rsi": round(rsi, 6) if rsi is not None
            and np.isfinite(rsi) else None,
            "yield_rsi_bar": round(rsi_bar, 6) if rsi_bar is not None
            and np.isfinite(rsi_bar) else None,
            "recent_window": cfg.HP_DEBT_ANCHOR_WINDOW,
            **self._level_context(grid, pos),
        }
        return [index_record, yield_record]

    def _debt_turn_event_members(self, row: dict,
                                 grid: dict | None) -> list[dict]:
        """The hp_debt_yield_high event's member records — SET BY THE
        PORTFOLIO SIGNAL ITSELF, one per leg: the YIELD leg's witness at
        the event day (the turn — its yield back below the year-high band
        after the HIGH streak; the leg BOUGHT, carrying the event's full
        confidence) and the INDEX leg's witness at the same day (the
        pair's other leg, bought with the pair: its own RSI vs its
        bottom-tail bar, ``index_washed`` recording whether it joins from
        its own tail). No rule rows sit behind these records."""
        if grid is None:
            return []
        pair = row["code"].split("~")
        pos = locate_date(grid, row["date"])
        if pos is None:
            return []
        conf = max(1, int(round(float(row["confidence"]))))
        yld = float(grid["yld"][pos])
        bhi = float(grid["bhi_b"][pos])
        if not (np.isfinite(yld) and np.isfinite(bhi)):
            return []   # no band reading at the event day — cannot witness
        run = float(grid["hi_run_b"][pos])
        yield_record: dict = {
            "code": pair[1],
            "signal_type": WITNESS_TYPE,
            "signal_sub_type": SIGNAL_SUB_TYPE_CODE["hp_debt_witness_level"],
            "action": row["action"],
            "window": cfg.HP_DEBT_LEVEL_WINDOW,
            "date": str(grid["date_d"][pos]),
            "signal": round(yld, 6),
            "signal_reference": round(bhi, 6),
            "confidence": conf,
            "trend": "yield_leaves_year_high",
            "level_window": cfg.HP_DEBT_LEVEL_WINDOW,
            "band_pct": cfg.HP_DEBT_LEVEL_BAND_PCT,
            "high_streak_run": int(run) if np.isfinite(run) else None,
            # the RSI determination's state at the turn day (context —
            # the turn rule's own band trigger is unchanged)
            "recent_high": self._recent_high(grid, pos),
            "recent_window": cfg.HP_DEBT_ANCHOR_WINDOW,
            **self._level_context(grid, pos),
        }
        # the index leg — the pair's other leg at the event day
        w = cfg.HP_LEG_RSI_WINDOWS[0]
        suf = bar_suffix(w)
        tail = cfg.HP_DEBT_INDEX_TAIL_MAX
        rsi = float(grid[f"rsi{suf}_a"][pos])
        bar = float(grid[f"bar_b{tail}{suf}_a"][pos])
        if not (np.isfinite(rsi) and np.isfinite(bar)):
            return []   # no RSI / bar reading at the event day — cannot witness
        index_record: dict = {
            "code": pair[0],
            "signal_type": WITNESS_TYPE,
            "signal_sub_type": WITNESS_SUBS["a"],
            "action": row["action"],
            "window": w,
            "date": str(grid["date_d"][pos]),
            "signal": round(rsi, 6),
            "signal_reference": round(bar, 6),
            "confidence": conf,
            "tail_pct": tail,
            "index_washed": rsi < bar,
            "erp_context": self._erp_context(grid, pos),
        }
        return [yield_record, index_record]

    def _debt_blowoff_event_members(self, row: dict, grid: dict | None,
                                    window: int | None = None,
                                    yield_z: float | None = None,
                                    level_high_bp: int | None = None,
                                    ) -> list[dict]:
        """The hp_debt_blowoff event's member records (2026-12-02, the
        both-directions mirror) — the wash's ``_debt_event_members``
        mirrored, one per leg: the INDEX witness at the start of its
        deepest-alive TOP-tail breach run (the blow-off; the leg SOLD —
        the record carries the event's full confidence and the
        event-day premium as context) and the YIELD leg's witness at
        the event day (its SPIKE margin against the event's own
        SELLOFF rung — a float on the 2 / 1.5 / 1σ rungs, None on the
        loosest at-least rung where the z rides as context — plus the
        regime readings: the yield's bp BELOW its trailing-year high
        (the mirrored veto rung), the pair's see-saw correlation, and
        the BOND LEG'S STANCE the SAME RECENT-HIGH determination sets —
        at the selloff-anchored events it reads true and the bond is
        BOUGHT, the axiom's cheap-bond side). No rule rows sit behind
        these records (cell_signals stays empty)."""
        if grid is None:
            return []
        pair = row["code"].split("~")
        pos = locate_date(grid, row["date"])
        if pos is None:
            return []
        # the event's OWN RSI window (the emitted bar_def's) — else the
        # first window whose index blow-off holds at the event day
        w = window
        if w is None:
            for cand_w in cfg.HP_LEG_RSI_WINDOWS:
                cand_suf = bar_suffix(cand_w)
                if any(bool(grid[f"bs{pct}{cand_suf}_a"][pos])
                       for pct in sorted(cfg.HP_LEG_TAIL_PCTS)):
                    w = cand_w
                    break
        if w is None:
            return []   # the index not in breach cannot witness
        suf = bar_suffix(w)
        deepest = None
        for pct in sorted(cfg.HP_LEG_TAIL_PCTS):   # 1 the deepest
            if bool(grid[f"bs{pct}{suf}_a"][pos]):
                deepest = pct
                break
        if deepest is None:
            return []   # the index not in breach cannot witness
        breach = grid[f"bs{deepest}{suf}_a"]
        start = pos
        while start > 0 and bool(breach[start - 1]):
            start -= 1
        val = float(grid[f"rsi{suf}_a"][start])
        bar = float(grid[f"bar_s{deepest}{suf}_a"][start])
        index_record: dict = {
            "code": pair[0],
            "signal_type": WITNESS_TYPE,
            "signal_sub_type": WITNESS_SUBS["a"],
            "action": row["action"],
            "window": w,
            "date": str(grid["date_d"][start]),
            "signal": round(val, 6),
            "signal_reference": round(bar, 6),
            "confidence": None,   # stamped below — the strength link
            "tail_pct": deepest,
            "erp_context": self._erp_context(grid, start),
        }
        # the trio's relative-strength link over the pair's one equity
        # witness — the full event confidence (the TOP-side margin: the
        # RSI above its blow-off bar)
        link_confidence([index_record], [(val - bar) / DEPTH_SCALE], row)
        # the yield leg's witness: its trend gauge at the event day vs
        # the event's OWN SELLOFF RUNG — a spike = a POSITIVE yield z.
        # A selloff rung: the z sits at or above the bar, the spike
        # HOLDS with a margin; the none rung: the z rides as context
        # against the loosest configured bar
        spike_required = yield_z is not None
        z_ref = float(yield_z) if spike_required \
            else min(cfg.HP_DEBT_YIELD_RALLY_ZS)
        z_bar = +z_ref          # a bond selloff = a POSITIVE yield z
        yz = float(grid["yz_b"][pos])
        if not np.isfinite(yz):
            return []   # no gauge reading at the event day — cannot witness
        # THE BOND LEG'S STANCE (the SAME RECENT-HIGH determination the
        # wash uses): at the selloff-anchored events the yield has been
        # RISING — the determination reads true and the bond is BOUGHT
        # (the axiom's cheap-bond side); SOLD where it does not
        stance = self._bond_stance(grid, pos)
        rsi_w = cfg.HP_DEBT_RSI_WINDOWS[0]
        rsi_p = cfg.HP_DEBT_RSI_TAILS[0]
        rsi = float(grid[f"yrsi_w{rsi_w}_b"][pos]) \
            if f"yrsi_w{rsi_w}_b" in grid else None
        rsi_bar = float(grid[f"ybar_h{rsi_p}_w{rsi_w}_b"][pos]) \
            if f"ybar_h{rsi_p}_w{rsi_w}_b" in grid else None
        yield_record: dict = {
            "code": pair[1],
            "signal_type": WITNESS_TYPE,
            "signal_sub_type": SIGNAL_SUB_TYPE_CODE["hp_debt_witness_yield"],
            "action": ACTION_CODE[stance],
            "window": cfg.HP_DEBT_YIELD_TREND_WINDOW,
            "date": str(grid["date_d"][pos]),
            "signal": round(yz, 6),
            "signal_reference": round(z_bar, 6),
            "confidence": max(1, int(round(float(row["confidence"])))),
            # the trend reading by name (the API's member-context
            # passthrough reads these keys)
            "yield_z": round(yz, 6),
            "yield_z_bar": round(z_bar, 6),
            "spike_margin_z": round(yz - z_bar, 4),
            "selloff_required": spike_required,
            "trend": "yield_leg_selloff" if spike_required
            else "yield_leg_context",
            "yield_trend_window": cfg.HP_DEBT_YIELD_TREND_WINDOW,
            # the two regime readings the rule fired under (the
            # mirrored veto: the bp BELOW the trailing-year high)
            "level_high_bp": level_high_bp,
            "level_window": cfg.HP_DEBT_LEVEL_WINDOW,
            # the bond leg's stance + the recent-high determination
            # (the anchor window counts the state across the index's
            # trigger lag) + its readings
            "bond_stance": stance,
            "recent_high": self._recent_high(grid, pos),
            "rsi_window": rsi_w,
            "rsi_tail": rsi_p,
            "yield_rsi": round(rsi, 6) if rsi is not None
            and np.isfinite(rsi) else None,
            "yield_rsi_bar": round(rsi_bar, 6) if rsi_bar is not None
            and np.isfinite(rsi_bar) else None,
            "recent_window": cfg.HP_DEBT_ANCHOR_WINDOW,
            **self._level_context(grid, pos),
        }
        return [index_record, yield_record]
