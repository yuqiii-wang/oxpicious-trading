"""The portfolio-fragment writer — the run_family-peeled payload the
orchestrating pair rows and events carry: the per-pair benefit/gate/dd
audit on the RULE rows (_portfolio_rule_params / _portfolio_
performance / _portfolio_sub_type) and each event's member records
(_portfolio_event_members), dispatched to the trio witnesses or the
spread leg members through SELF (the composed class). The subs-spec
grammar (condition / coordination / cell_signals with mapped_signals)
mirrors the 03_portfolio_signal_rules SQL header. The method is MERGED
INTO the signal base class: PortfolioFragmentsMixin is a direct base
of HedgePairTrioEntry."""
from __future__ import annotations

import pandas as pd

from _common.labels import (
    ACTION_CODE,
    ACTION_LABEL,
    PORTFOLIO_SUB_TYPE_LABEL,
    SIGNAL_SUB_TYPE_LABEL,
)

from analysis.analysis_signals import config as cfg
from analysis.analysis_signals.engines.rule_base import RuleEntry

from analysis.analysis_signals.engines.signal_families.hedge_pairs._commons.benefit import (
    benefit,
    gate_digest,
)
from analysis.analysis_signals.engines.signal_families.hedge_pairs._commons.constants import (
    DEBT_BLOWOFF_KIND,
    DEBT_HIGH_TURN_KIND,
    DEBT_WASH_KIND,
    HP_PORTFOLIO_SUBS,
    PAIR_K,
    TRIO_WASH_CODE,
    UNIVERSE,
    WEIGHTING,
)
from analysis.analysis_signals.engines.signal_families.hedge_pairs._commons.grids import (
    combine_lens,
    dd_lens,
    pair_grids,
)


def _tail_side_text(facts: list[tuple[int, int]], buy: bool) -> str:
    """The tail-condition sentence built FROM the actual signal rows'
    own (window, tail_pct) facts — never from the config grids (the
    HARD HOOK, 2026-10-26, user-directed "rule condition text is
    concat from cell signal names and actions"): the text can only
    state the vocabulary of the rows it was built from, so it cannot
    drift from the cell signals the rule maps. CONCISE (2026-10-27,
    user-directed "collapse to rsi(14/10/6) if all these rsi follow
    the same rule conditions, rather than every rsi duplicate the
    description"): the window list collapses over the groups, the
    skeleton is stated ONCE — windows whose surviving tail sets are
    identical share one "< own bottom T% tail" clause; divergent tail
    sets render as one parenthetical per-group mapping instead of
    repeating the skeleton per window."""
    wins: dict[int, set[int]] = {}
    for w, p in facts:
        wins.setdefault(w, set()).add(p)
    ordered = sorted(wins, reverse=True)
    groups: dict[tuple[int, ...], list[int]] = {}
    for w in ordered:
        groups.setdefault(tuple(sorted(wins[w])), []).append(w)
    cmp = "< own bottom" if buy else "> own top"
    all_txt = "/".join(str(w) for w in ordered)
    if len(groups) == 1:
        tails = next(iter(groups))
        return (f"RSI({all_txt}) {cmp} "
                f"{'/'.join(str(p) for p in tails)}% tail")
    parts = " · ".join(
        f"{'/'.join(str(w) for w in ws)}: "
        f"{'/'.join(str(p) for p in tails)}%"
        for tails, ws in groups.items())
    return f"RSI({all_txt}) {cmp} tail ({parts})"


def _bar_side_text(bar_def: dict) -> str:
    """The witness record's bar line, from an ACTUAL bar_def (a mapped
    cell's own, or the row winner's)."""
    days = bar_def.get("window_days", cfg.HP_LEG_BAR_WINDOW_DAYS)
    shift = bar_def.get("shift", 1)
    return (f"trailing {days}d bar · "
            + ("prior day" if shift else "same day"))


def _trio_sub_condition(wins: list[dict]) -> str:
    """The trio rule's own trigger sentence, from the row's WINNER
    picks (bar_def.windows) — the fired bar, not the candidate grid."""
    wins_txt = "/".join(str(w["window"]) for w in wins)
    tail_set = sorted({int(w["tail_pct"]) for w in wins})
    tails_part = (f"tails {tail_set[0]}%" if len(tail_set) == 1 else
                  " · ".join(f"RSI({w['window']}) tail "
                             f"{w['tail_pct']}%" for w in wins))
    return ("leg A + leg B + the broad market in their own "
            f"RSI({wins_txt}) capitulation tails the same day · "
            f"{tails_part}")


def _spread_sub_condition(win: int, tail: int, top: bool) -> str:
    """The spread rules' own trigger sentence, from the row's WINNER
    bar (bar_def.window / .tail_pct)."""
    if top:
        side = ("top tail — SELL leg A (the leader), "
                "BUY leg B (the laggard)")
    else:
        side = ("bottom tail — BUY leg A (the laggard), "
                "SELL leg B (the leader)")
    return ("the pair spread (long leg A / short leg B, inverse-vol "
            f"weights) in its own RSI({win}) {side} · tail {tail}%")


def _rally_text(yield_z: float | None) -> str:
    """The yield leg's RALLY clause of the rule text — the row's rally
    rung, or the loosest at-least rung's 'not required' wording."""
    if yield_z is None:
        return ("the yield leg's rally not required (the loosest "
                "at-least rung — its z rides as context)")
    return (f"the yield leg rallying — its yield at or below "
            f"{abs(yield_z):g}σ under its trailing "
            f"{cfg.HP_DEBT_YIELD_TREND_WINDOW}-row mean (the bond's own "
            f"trend gauge)")


def _selloff_text(yield_z: float | None) -> str:
    """The yield leg's SELLOFF clause of the blow-off mirror's rule
    text (2026-12-02) — the rally clause mirrored: the row's selloff
    rung, or the loosest at-least rung's 'not required' wording."""
    if yield_z is None:
        return ("the yield leg's selloff not required (the loosest "
                "at-least rung — its z rides as context)")
    return (f"the yield leg selling off — its yield at or above "
            f"{abs(yield_z):g}σ over its trailing "
            f"{cfg.HP_DEBT_YIELD_TREND_WINDOW}-row mean (the bond's own "
            f"trend gauge)")


def _level_text(low_bp: int) -> str:
    """The LEVEL VETO clause of the rule text — the row's veto rung."""
    return (f"the yield MORE than {low_bp}bp above its trailing "
            f"{cfg.HP_DEBT_LEVEL_WINDOW}-row low (not approaching its "
            f"all-year low — the bond there sits at its all-year HIGH, "
            f"a sell stance, never a hedge to buy)")


def _high_level_text(high_bp: int) -> str:
    """The LEVEL VETO's MIRRORED clause of the blow-off mirror's rule
    text (2026-12-02) — the row's high-veto rung: the rule must not
    fire while the yield presses its year high (the turn rule's
    territory)."""
    return (f"the yield MORE than {high_bp}bp below its trailing "
            f"{cfg.HP_DEBT_LEVEL_WINDOW}-row high (not pressing its "
            f"all-year high — that state is the HIGH-yield turn rule's "
            f"territory)")


def _seesaw_text() -> str:
    """The SEE-SAW clause of the rule text."""
    return (f"the see-saw on — the {cfg.HP_DEBT_SEESAW_WINDOW}-row "
            f"corr of the index's daily return with the yield's change "
            f"> {cfg.HP_DEBT_SEESAW_MIN_CORR:g} (the two legs actually "
            f"hedge)")


def _rsi_ent_text(rsi_window: int, rsi_tail: int) -> str:
    """The recently-high ENTRY clause of the rule text (the logic
    anchor's determination rung) — the yield-level RSI in its own top
    tail."""
    return (f"the yield recently HIGH — its level RSI({rsi_window}) in "
            f"the top {rsi_tail}% of its own trailing "
            f"{cfg.HP_DEBT_RSI_RANK_WINDOW}-row history (the bond at "
            f"its all-year low price)")


def _rsi_low_ent_text(rsi_window: int, rsi_tail: int) -> str:
    """The recently-LOW ENTRY clause of the blow-off mirror's rule text
    (2026-12-02) — the recently-high entry mirrored: the yield-level
    RSI in its own bottom tail."""
    return (f"the yield recently LOW — its level RSI({rsi_window}) in "
            f"the bottom {rsi_tail}% of its own trailing "
            f"{cfg.HP_DEBT_RSI_RANK_WINDOW}-row history (the bond at "
            f"its all-year high price)")


def _class_text(signal_class: str, yield_z: float | None,
                rsi_window: int, rsi_tail: int) -> str:
    """The ANCHOR SIGNAL CLASS clause: a rally rung, the recently-high
    RSI entry (either token shape — ``rsi_ent`` or the emitted
    ``rsi{w}t{p}``), the mirror's selloff rung / recently-low entry, or
    the loosest at-least none rung."""
    if signal_class == "none":
        return ("no yield-side condition (the loosest at-least rung — "
                "the level veto + the see-saw alone)")
    if signal_class.startswith("rsi_low"):
        return _rsi_low_ent_text(rsi_window, rsi_tail)
    if signal_class.startswith("selloff"):
        return _selloff_text(yield_z)
    if signal_class == "rsi_ent" or signal_class.startswith("rsi"):
        # the wash's emitted ``rsi{w}t{p}`` tokens are the recently-high
        # entry class's rungs (the bar_def carries the rung's own window
        # x tail) — the same clause
        return _rsi_ent_text(rsi_window, rsi_tail)
    return _rally_text(yield_z)


def _anchor_text() -> str:
    """THE LOGIC ANCHOR clause (2026-11-30, user-directed): the yield
    curve anchors, the index is the next curve, and the event — the
    measured forecast — stamps on the second trigger."""
    return (f"the yield curve ANCHORS: the index capitulation lands on "
            f"the yield's signal date or within "
            f"{cfg.HP_DEBT_ANCHOR_WINDOW} trading rows of it — the "
            f"event (and the measured forecast) stamps on the index "
            f"trigger day, the first day BOTH signals have triggered")


def _bond_stance_text() -> str:
    """The BOND LEG'S STANCE clause of the rule text (the recent-high
    determination, 2026-11-30, user-directed "if debt yield is recently
    high should buy, otherwise sell" — replaces the range-position sell
    zone)."""
    w = cfg.HP_DEBT_RSI_WINDOWS[0]
    p = cfg.HP_DEBT_RSI_TAILS[0]
    return (f"the bond leg by the RECENT-HIGH determination: the yield "
            f"level RSI({w}) in the top {p}% of its own trailing "
            f"{cfg.HP_DEBT_RSI_RANK_WINDOW}-row history within "
            f"{cfg.HP_DEBT_ANCHOR_WINDOW} rows of the event — the bond "
            f"at its all-year LOW price — the bond is BOUGHT; "
            f"otherwise SOLD (BUY index / SELL bond, the stock-over-"
            f"bond rotation)")


def _anchor_blowoff_text() -> str:
    """THE LOGIC ANCHOR clause for the blow-off mirror (2026-12-02) —
    the wash's anchor wording with the index side mirrored."""
    return (f"the yield curve ANCHORS: the index blow-off lands on "
            f"the yield's signal date or within "
            f"{cfg.HP_DEBT_ANCHOR_WINDOW} trading rows of it — the "
            f"event (and the measured forecast) stamps on the index "
            f"trigger day, the first day BOTH signals have triggered")


def _bond_stance_blowoff_text() -> str:
    """The BOND LEG'S STANCE clause of the blow-off mirror's rule text
    (2026-12-02) — the SAME recent-high determination; at the mirror's
    selloff-anchored events it reads true and the bond is BOUGHT (the
    axiom's cheap-bond side, "add buy as well")."""
    w = cfg.HP_DEBT_RSI_WINDOWS[0]
    p = cfg.HP_DEBT_RSI_TAILS[0]
    return (f"the bond leg by the SAME RECENT-HIGH determination: the "
            f"yield level RSI({w}) in the top {p}% of its own trailing "
            f"{cfg.HP_DEBT_RSI_RANK_WINDOW}-row history within "
            f"{cfg.HP_DEBT_ANCHOR_WINDOW} rows of the event — the bond "
            f"at its all-year LOW price — the bond is BOUGHT; "
            f"otherwise SOLD (SELL index / BUY bond, the stock-over-"
            f"bond rotation flipped)")


def _debt_blowoff_sub_condition(win: int, tail: int,
                                yield_z: float | None, high_bp: int,
                                signal_class: str = "none",
                                rsi_window: int | None = None,
                                rsi_tail: int | None = None) -> str:
    """The DEBT-mode blow-off mirror's own trigger sentence (2026-12-02,
    the both-directions rule), from the row's WINNER bars —
    bar_def.window / .tail_pct (the INDEX leg, top side), bar_def.
    yield_z (the YIELD leg's selloff rung; None on the loosest at-least
    rung), bar_def.level_high_bp (the MIRRORED LEVEL VETO rung) and
    bar_def.signal_class / .rsi_window / .rsi_tail (the ANCHOR signal
    class): the pair's two legs' own conditions + the two regime
    conditions (the mirrored level veto, the see-saw) + the bond leg's
    stance, no market curve."""
    rw = (int(rsi_window) if rsi_window is not None
          else cfg.HP_DEBT_RSI_WINDOWS[0])
    rp = (int(rsi_tail) if rsi_tail is not None
          else cfg.HP_DEBT_RSI_TAILS[0])
    return (f"the index curve in its own RSI({win}) blow-off top tail, "
            f"{_anchor_blowoff_text()[0].lower() + _anchor_blowoff_text()[1:]} "
            f"({_class_text(signal_class, yield_z, rw, rp)}) · "
            f"{_high_level_text(high_bp)} · {_seesaw_text()} · tail "
            f"{tail}% · {_bond_stance_blowoff_text()}")


def _yield_blowoff_condition(yield_z: float | None, high_bp: int,
                             signal_class: str = "none",
                             rsi_window: int | None = None,
                             rsi_tail: int | None = None) -> str:
    """The YIELD leg's cell-signal record condition (the blow-off
    mirror's bond leg): its anchor class, its mirrored level veto, the
    see-saw and the stance the recent-high determination sets."""
    rw = (int(rsi_window) if rsi_window is not None
          else cfg.HP_DEBT_RSI_WINDOWS[0])
    rp = (int(rsi_tail) if rsi_tail is not None
          else cfg.HP_DEBT_RSI_TAILS[0])
    return (f"anchors the pair — {_class_text(signal_class, yield_z, rw, rp)} · "
            f"{_high_level_text(high_bp)} · {_seesaw_text()} · "
            f"{_bond_stance_blowoff_text()}")


def _debt_sub_condition(win: int, tail: int, yield_z: float | None,
                        low_bp: int, signal_class: str = "none",
                        rsi_window: int | None = None,
                        rsi_tail: int | None = None) -> str:
    """The DEBT-mode wash's own trigger sentence, from the row's WINNER
    bars — bar_def.window / .tail_pct (the INDEX leg), bar_def.yield_z
    (the YIELD leg's rally rung; None on the loosest at-least rung),
    bar_def.level_low_bp (the LEVEL VETO rung) and bar_def.signal_class
    / .rsi_window / .rsi_tail (the ANCHOR signal class — the logic
    anchor): the pair's two legs' own conditions + the two regime
    conditions (the yield level, the see-saw) + the bond leg's stance,
    no market curve."""
    rw = (int(rsi_window) if rsi_window is not None
          else cfg.HP_DEBT_RSI_WINDOWS[0])
    rp = (int(rsi_tail) if rsi_tail is not None
          else cfg.HP_DEBT_RSI_TAILS[0])
    return (f"the index curve in its own RSI({win}) capitulation tail, "
            f"{_anchor_text()[0].lower() + _anchor_text()[1:]} "
            f"({_class_text(signal_class, yield_z, rw, rp)}) · "
            f"{_level_text(low_bp)} · {_seesaw_text()} · tail {tail}% · "
            f"{_bond_stance_text()}")


def _yield_leg_condition(yield_z: float | None, low_bp: int,
                         signal_class: str = "none",
                         rsi_window: int | None = None,
                         rsi_tail: int | None = None) -> str:
    """The YIELD leg's cell-signal record condition (the wash's bond
    leg): its anchor class, its level, the see-saw and the stance the
    recent-high determination sets."""
    rw = (int(rsi_window) if rsi_window is not None
          else cfg.HP_DEBT_RSI_WINDOWS[0])
    rp = (int(rsi_tail) if rsi_tail is not None
          else cfg.HP_DEBT_RSI_TAILS[0])
    return (f"anchors the pair — {_class_text(signal_class, yield_z, rw, rp)} · "
            f"{_level_text(low_bp)} · {_seesaw_text()} · "
            f"{_bond_stance_text()}")


def _debt_turn_sub_condition() -> str:
    """The DEBT-mode high-yield turn's trigger sentence (one candidate —
    the config bars are the fired bars)."""
    band = cfg.HP_DEBT_LEVEL_BAND_PCT
    return (f"the yield leg turns back below its trailing "
            f"{cfg.HP_DEBT_LEVEL_WINDOW}-row {band}% / {100 - band}% band "
            f"high after ≥ {cfg.HP_DEBT_HIGH_STREAK_MIN_RUN} rows above "
            f"it — the bond at its all-year LOW price turning up · BUY "
            f"the bond (the index rides as the pair's other leg)")


def _yield_level_condition() -> str:
    """The YIELD leg's cell-signal record condition (the turn rule's
    bought leg)."""
    band = cfg.HP_DEBT_LEVEL_BAND_PCT
    return (f"yield back below its trailing {cfg.HP_DEBT_LEVEL_WINDOW}-row "
            f"{band}% / {100 - band}% band high after ≥ "
            f"{cfg.HP_DEBT_HIGH_STREAK_MIN_RUN} rows above it (leaves its "
            f"year-high band)")


class PortfolioFragmentsMixin(RuleEntry):
    """The portfolio-fragment writer's methods — SPLIT for the chunked
    all-pairs run (2026-11-07): ``_collect_chunk_fragments`` runs
    INSIDE the engine's chunk loop (the chunk frame's host grids exist
    only there — the per-pair benefit audit, the per-(pair, sub) dd
    lenses and each event's member records compute per chunk and
    STASH/stamp), and ``_stamp_portfolio_fragments`` runs ONCE after
    the registered standalone cells exist (the stored rule conditions
    read their vocabulary). Everything per-pair — the chunk partition
    changes nothing per pair."""

    def _collect_chunk_fragments(
        self, frame: pd.DataFrame, rules: list[dict],
        history: list[dict],
    ) -> None:
        """One chunk's fragment collection (the engine's chunk loop
        calls this right after the chunk's subs ran): the chunk's
        per-pair host lookup grids (dates, trough, dd gauges, the
        per-curve rsi / bars / breach bools — the sanctioned boundary,
        one unwrap per column, python loops over the structural event
        list only), the full-history BENEFIT audit per pair (stashed —
        the final stamping reads it), the per-(pair, sub) dd lenses
        from the events (stashed) and each event's per-curve member
        records STAMPED on the history rows (_portfolio_event_members
        — the portfolio signal sets its own cell-level member records;
        cell_signals stays empty, every member a pair-frame facet).
        The PAIR-frame events only — the registered standalone
        component rows ride component codes outside the pair grids."""
        grids = pair_grids(frame)
        if not grids:
            return
        # each (pair, sub)'s winning cell's RSI window (the emitted
        # bar_def carries it — the spread members read THAT window;
        # the standalone component rows' rolling_quantile bar_def
        # carries no window key)
        win_window: dict[tuple[str, int], int] = {
            (row["code"], row["signal_sub_type"]):
                int(row["rule_params"]["bar_def"]["window"])
            for row in rules
            if row["code"] in grids
            and "window" in row["rule_params"].get("bar_def", {})
        }
        # the winning cell's YIELD RALLY BAR per (pair, sub) — the debt
        # yield witness measures its rally margin against ITS OWN cell's
        # bar (a 2σ cell's rally holds at or below −2σ while the leg may
        # sit far under the 1.5σ bar of another cell)
        # (a rally rung's bar is a float; the loosest at-least rung
        # carries None — the z is context there, no bar)
        win_z: dict[tuple[str, int], float] = {
            (row["code"], row["signal_sub_type"]):
                float(row["rule_params"]["bar_def"]["yield_z"])
            for row in rules
            if row["code"] in grids
            and isinstance(row["rule_params"].get("bar_def", {}).get("yield_z"),
                           (int, float))
        }
        # the winning cell's LEVEL VETO rung per (pair, sub) — the debt
        # yield witness records the low-yield zone its cell fired under
        win_low: dict[tuple[str, int], int] = {
            (row["code"], row["signal_sub_type"]):
                int(row["rule_params"]["bar_def"]["level_low_bp"])
            for row in rules
            if row["code"] in grids
            and "level_low_bp" in row["rule_params"].get("bar_def", {})
        }
        # the winning cell's MIRRORED LEVEL VETO rung per (pair, sub) —
        # the blow-off mirror's yield witness records the bp BELOW the
        # trailing-year high its cell fired under (2026-12-02)
        win_high: dict[tuple[str, int], int] = {
            (row["code"], row["signal_sub_type"]):
                int(row["rule_params"]["bar_def"]["level_high_bp"])
            for row in rules
            if row["code"] in grids
            and "level_high_bp" in row["rule_params"].get("bar_def", {})
        }
        # the benefit + gate per pair (full-history drawdown gauges) —
        # stashed for the final stamping
        for code, grid in grids.items():
            self._benefit_by_pair[code] = benefit(grid)
        # the per-(pair, sub) dd lenses from the events themselves —
        # the PAIR-frame events only (the registered standalone
        # component rows ride component codes outside the pair grids)
        events_by_cell: dict[tuple, list[dict]] = {}
        for row in history:
            if row["code"] not in grids:
                continue
            events_by_cell.setdefault((row["code"], row["signal_sub_type"]),
                                      []).append(row)
        for key, rows in events_by_cell.items():
            self._lens_by_cell[key] = dd_lens(
                grids[key[0]], [r["date"] for r in rows])
        spread_code = self.sub_type_code("hp_entry_spread")
        exit_code = self.sub_type_code("hp_exit_spread")
        debt_code = self.sub_type_code("hp_debt_wash")
        turn_code = self.sub_type_code("hp_debt_yield_high")
        blowoff_code = self.sub_type_code("hp_debt_blowoff")
        for row in history:
            if row["code"] not in grids:
                continue
            sub_code = row["signal_sub_type"]
            is_spread = sub_code in (spread_code, exit_code)
            is_debt = sub_code == debt_code
            is_turn = sub_code == turn_code
            is_blowoff = sub_code == blowoff_code
            # the event's PORTFOLIO RULE (the sub split) — the column
            # stamp on the portfolio event tier
            ps_code, _name = HP_PORTFOLIO_SUBS.get(
                sub_code, (TRIO_WASH_CODE, cfg.HP_PORTFOLIO_NAME))
            if is_debt:
                members = self._debt_event_members(
                    row, grids.get(row["code"]),
                    window=win_window.get((row["code"], sub_code)),
                    yield_z=win_z.get((row["code"], sub_code)),
                    level_low_bp=win_low.get((row["code"], sub_code)))
            elif is_blowoff:
                members = self._debt_blowoff_event_members(
                    row, grids.get(row["code"]),
                    window=win_window.get((row["code"], sub_code)),
                    yield_z=win_z.get((row["code"], sub_code)),
                    level_high_bp=win_high.get((row["code"], sub_code)))
            elif is_turn:
                members = self._debt_turn_event_members(
                    row, grids.get(row["code"]))
            elif is_spread:
                members = self._spread_event_members(
                    row, grids.get(row["code"]),
                    window=win_window.get((row["code"], sub_code)),
                    top_side=sub_code == exit_code)
            else:
                members = self._event_witnesses(
                    row, grids.get(row["code"]))
            row["_portfolio_event_members"] = {
                "portfolio_sub_type": ps_code,
                "member_signals": members,
                "cell_signals": [],
            }

    def _stamp_portfolio_fragments(
        self, rules: list[dict], history: list[dict],
        pair_info: dict[str, dict],
    ) -> None:
        """Attach the run_family-peeled fragments to the orchestrating
        RULE rows: the per-cell dd lens + the per-pair benefit/gate
        (_portfolio_rule_params / _portfolio_performance — the
        benefit/lens stashes the chunk collections filled) and each
        row's PORTFOLIO RULE stamp (_portfolio_sub_type — the
        2026-10-25 sub split: trio wash vs spread, config
        HP_PORTFOLIO_SUB_TYPES; run_family groups the portfolio tables
        by it). The event member records were stamped per chunk. The
        rule rows' subs spec also
        carries the STORED RULE CONDITIONS (2026-10-25, user-directed
        "all UI data must be sourced from DB"): the sub's
        plain-language condition line + the per-witness cell_signals
        records the UI parses verbatim. THE HARD HOOK (2026-10-26,
        user-directed "rule condition text is concat from cell signal
        names and actions" — the stored text had drifted from the
        registered cells: it recited the candidate grids while the
        mapped signals showed rsi6 and no 15/20% tails): every text is
        now BUILT FROM the actual emitted rows — a witness record's
        condition states its own mapped registered cells' (window,
        tail) vocabulary and their bar_def's bar line; the sub's
        trigger sentence states the row's own winner bar_def (the
        fired bar, not the scanned grid — the candidate grids stay in
        the coordination block, their documented home)."""
        # the benefit + gate per pair ride the chunk stashes. The sub's
        # STORED RULE CONDITIONS ride the params too (2026-10-25,
        # user-directed "add Rule condition in Rule params ... all UI data
        # must be sourced from DB"): the sub's plain-language condition
        # line + one CELL-SIGNAL condition record per witness curve —
        # the UI parses these verbatim instead of composing prose from
        # the spec fragments (payload conditions, no rule rows behind
        # the records). The cell-signal condition states the pair's
        # WINNER window (the witness masks read it). Each row's
        # fragment carries ITS OWN sub's spec — _write_portfolio_tables
        # merges the subs dicts of a pair's orchestrating rows (the
        # top-level construction is pair-level and identical).
        cell_bar = f"trailing {cfg.HP_LEG_BAR_WINDOW_DAYS}d bar · prior day"
        spread_code = self.sub_type_code("hp_entry_spread")
        exit_code = self.sub_type_code("hp_exit_spread")
        debt_code = self.sub_type_code("hp_debt_wash")
        turn_code = self.sub_type_code("hp_debt_yield_high")
        blowoff_code = self.sub_type_code("hp_debt_blowoff")
        # the per-(code, action) shipped registered sub-type LABELS — the
        # WITNESS records' MAPPED SIGNALS (user-directed 2026-10-25
        # "migrate rsi·witness ... from DB signals to rule params json
        # ... ensure mapping, ok to duplicate the mappings"): each stored
        # cell-signal witness carries the registered mov_rsi sub types
        # this portfolio maps at the witness's OWN curve, action-side
        # aligned (the trio's witnesses are all buy-side washes; the
        # spread's legs split buy/sell by role). Duplication is fine —
        # every witness carries its own list, the same cell may back
        # several witnesses across rules. The SAME rows' structured bar
        # facts (mapped_facts / mapped_bar) are the witness records'
        # CONDITION source — the HARD HOOK (2026-10-26, user-directed
        # "rule condition text is concat from cell signal names and
        # actions"): the text states only the vocabulary of the cells
        # actually registered at that curve+side, never the config
        # grids, so it cannot disagree with the cell signals shown
        # under the rule.
        mapped_txt: dict[tuple[str, int], list[str]] = {}
        mapped_facts: dict[tuple[str, int], list[tuple[int, int]]] = {}
        mapped_bar: dict[tuple[str, int], dict] = {}
        for row in rules:
            rp = row["rule_params"]
            if rp.get("portfolio_role") != "component":
                continue
            key = (row["code"], row["action"])
            mapped_txt.setdefault(key, []).append(
                SIGNAL_SUB_TYPE_LABEL[int(row["signal_sub_type"])])
            bd = rp.get("bar_def", {})
            win = rp.get("window")
            tail = bd.get("tail_pct")
            if isinstance(win, int) and isinstance(tail, (int, float)):
                mapped_facts.setdefault(key, []).append(
                    (int(win), int(tail)))
                mapped_bar.setdefault(key, bd)
        for v in mapped_txt.values():
            v.sort()
        buy_mkt = mapped_txt.get(
            (cfg.HP_MARKET_CODE, ACTION_CODE["buy"]), [])

        def _mapped(code: str, action: int) -> list[str]:
            return mapped_txt.get((code, action), [])

        def _witness_condition(curve: str, action: int,
                               row_win: int | None, row_tail: int | None,
                               buy: bool) -> str:
            """One witness record's condition: the MAPPED registered
            cells' own vocabulary when the curve maps any (the hard
            hook), else the row winner's own bar facts — the grid
            sentence only for a malformed row."""
            facts = mapped_facts.get((curve, action))
            if facts:
                return _tail_side_text(facts, buy=buy)
            if row_win is not None and row_tail is not None:
                return _tail_side_text([(int(row_win), int(row_tail))],
                                       buy=buy)
            return _tail_side_text(
                [(w, p) for w in cfg.HP_LEG_RSI_WINDOWS
                 for p in cfg.HP_LEG_TAIL_PCTS], buy=buy)

        def _witness_bar(curve: str, action: int) -> str:
            bd = mapped_bar.get((curve, action))
            return _bar_side_text(bd) if bd else cell_bar
        # each stored cell-signal record's OWN ACTION (user-directed
        # 2026-10-26 "since cell signal carry action, should also show
        # action on UI") — the LABEL WORD (the JSON is self-describing,
        # the portfolio_sub_type precedent): the trio's witnesses are
        # all buy-side washes, the spread subs' legs split buy/sell by
        # role (the exit flips both)
        buy_word = ACTION_LABEL[ACTION_CODE["buy"]]
        sell_word = ACTION_LABEL[ACTION_CODE["sell"]]
        for row in rules:
            pair = pair_info.get(row["code"])
            if pair is None:
                continue
            sub_code = row["signal_sub_type"]
            # the row's PORTFOLIO RULE (the 2026-10-25 sub split): which
            # portfolio_sub_type this orchestrating sub writes + its
            # rule_params name — the marker is run_family's grouping key
            ps_code, ps_name = HP_PORTFOLIO_SUBS.get(
                sub_code, (TRIO_WASH_CODE, cfg.HP_PORTFOLIO_NAME))
            row["_portfolio_sub_type"] = ps_code
            benefit_d = self._benefit_by_pair.get(row["code"])
            cell_lens = [v for (c, _s), v in self._lens_by_cell.items()
                         if c == row["code"]]
            is_entry = sub_code == spread_code
            is_exit = sub_code == exit_code
            is_debt = sub_code == debt_code
            is_turn = sub_code == turn_code
            is_blowoff = sub_code == blowoff_code
            # either DEBT-mode rule: the pair-level construction is the
            # same (the flagship x yield-leg universe, no market curve,
            # the yield_leg code)
            is_debt_pair = is_debt or is_turn or is_blowoff
            # the row's OWN winner bar — the sub-condition numbers'
            # source (the hard hook): the emitted sentence states the
            # winner window x tail the cell actually fires on, never
            # the candidate grid (the min() guard below is for a
            # malformed row only — every emitted row carries its
            # winner bar_def)
            row_bar = row["rule_params"].get("bar_def", {})
            row_win = row_bar.get("window")
            row_tail = row_bar.get("tail_pct")
            win_w = int(row_bar.get("window", cfg.HP_LEG_RSI_WINDOW))
            # the per-pair sub spec: the shared construction + the
            # pair's OWN cell-signal condition records (the witness
            # codes differ per pair)
            if is_debt:
                # the DEBT-mode wash's CELL-SIGNAL records (2026-11-29,
                # the two-leg refactor): the INDEX leg's witness (the
                # buy-side wash vocabulary, its mapped registered cells)
                # + the YIELD leg's witness (its rally rung, its level and
                # the see-saw since the 2026-11-30 yield-level refactor,
                # and the BOND LEG'S STANCE the level sets since the
                # same day's re-think — the record's action is the
                # hedge's default ``buy`` (it resolves no mapped cells);
                # each EVENT's member record carries the stance it fired
                # under: sell inside the low zone, buy above it; no rule
                # rows behind it, no mapped cells). No market record —
                # the rule is the pair's two legs
                tail_n = (int(row_tail) if row_tail is not None
                          else min(cfg.HP_LEG_TAIL_PCTS))
                win_n = (int(row_win) if row_win is not None else win_w)
                row_z = row_bar.get("yield_z")
                # the rally rung — None on the loosest at-least rung
                z_n = (float(row_z) if isinstance(row_z, (int, float))
                       else None)
                row_low = row_bar.get("level_low_bp")
                low_n = (int(row_low) if isinstance(row_low, (int, float))
                         else max(cfg.HP_DEBT_LEVEL_LOW_BPS))
                # the ANCHOR signal class + the determination rung the
                # winner fired under (the logic anchor, 2026-11-30)
                cls_n = str(row_bar.get("signal_class") or "none")
                rw_n = (int(row_bar["rsi_window"])
                        if isinstance(row_bar.get("rsi_window"), (int, float))
                        else cfg.HP_DEBT_RSI_WINDOWS[0])
                rp_n = (int(row_bar["rsi_tail"])
                        if isinstance(row_bar.get("rsi_tail"), (int, float))
                        else cfg.HP_DEBT_RSI_TAILS[0])
                debt_cells = [
                    {"sub_type": "hp_rsi_witness_leg_a",
                     "code": pair["leg_a"],
                     "role": "index leg (bought)",
                     "action": buy_word,
                     "condition": _witness_condition(
                         pair["leg_a"], ACTION_CODE["buy"],
                         row_win, row_tail, buy=True),
                     "bar": _witness_bar(pair["leg_a"],
                                         ACTION_CODE["buy"]),
                     "mapped_signals":
                         _mapped(pair["leg_a"], ACTION_CODE["buy"])},
                    {"sub_type": "hp_debt_witness_yield",
                     "code": pair["leg_b"],
                     "role": ("bond leg (bought when the yield is "
                              "recently high — the anchor class's "
                              "determination — sold otherwise)"),
                     "action": buy_word,
                     "condition": _yield_leg_condition(
                         z_n, low_n, cls_n, rw_n, rp_n),
                     "bar": (f"its own trailing "
                             f"{cfg.HP_DEBT_YIELD_TREND_WINDOW}-row mean "
                             f"/ std (σ units) · more than {low_n}bp above "
                             f"its trailing {cfg.HP_DEBT_LEVEL_WINDOW}-row "
                             f"low · the pair's "
                             f"{cfg.HP_DEBT_SEESAW_WINDOW}-row see-saw "
                             f"corr > {cfg.HP_DEBT_SEESAW_MIN_CORR:g} · "
                             f"the yield level RSI({rw_n}) vs its own "
                             f"trailing {cfg.HP_DEBT_RSI_RANK_WINDOW}-row "
                             f"top {rp_n}% bar"),
                     "mapped_signals": []},
                ]
                subs_spec = {
                    "hp_debt_wash": {
                        "axis": "neg_corr_hedge_pair:hp_debt_wash",
                        "response": "index_leg",
                        "condition": _debt_sub_condition(
                            win_n, tail_n, z_n, low_n, cls_n, rw_n, rp_n),
                        "coordination": {
                            "kind": DEBT_WASH_KIND,
                            "witnesses": ["leg_a", "yield"],
                            # the INDEX leg's tail grid as the debt rule
                            # spans it — capped at HP_DEBT_INDEX_TAIL_MAX
                            "tail_pcts": [
                                pct for pct in cfg.HP_LEG_TAIL_PCTS
                                if pct <= cfg.HP_DEBT_INDEX_TAIL_MAX],
                            "rsi_windows": list(cfg.HP_LEG_RSI_WINDOWS),
                            "yield_rally_zs": list(cfg.HP_DEBT_YIELD_RALLY_ZS),
                            # the loosest at-least rung: no yield condition
                            "yield_rally_none_rung": True,
                            # THE LOGIC ANCHOR: the yield curve anchors,
                            # the index is the next curve, the event (and
                            # the measured forecast) stamps on the second
                            # trigger
                            "anchor_window": cfg.HP_DEBT_ANCHOR_WINDOW,
                            "anchor_curve": "yield_leg",
                            "next_curve": "index_leg",
                            "signal_classes": (
                                [f"rally{z:g}"
                                 for z in cfg.HP_DEBT_YIELD_RALLY_ZS]
                                + [f"rsi{w}t{p}"
                                   for w in cfg.HP_DEBT_RSI_WINDOWS
                                   for p in cfg.HP_DEBT_RSI_TAILS]
                                + ["none"]),
                            "recent_rsi_windows":
                                list(cfg.HP_DEBT_RSI_WINDOWS),
                            "recent_rsi_tails": list(cfg.HP_DEBT_RSI_TAILS),
                            "recent_rsi_rank_window":
                                cfg.HP_DEBT_RSI_RANK_WINDOW,
                            "level_low_bps": list(cfg.HP_DEBT_LEVEL_LOW_BPS),
                            "level_window": cfg.HP_DEBT_LEVEL_WINDOW,
                            "seesaw_window": cfg.HP_DEBT_SEESAW_WINDOW,
                            "seesaw_min_corr": cfg.HP_DEBT_SEESAW_MIN_CORR,
                            # the BOND leg's stance by the recent-high
                            # determination (the range-position zone
                            # retired — yield_range_pos stays as context)
                            "bond_stance": {
                                "buy_when": "yield_recent_high",
                                "rsi_window": cfg.HP_DEBT_RSI_WINDOWS[0],
                                "rsi_tail": cfg.HP_DEBT_RSI_TAILS[0],
                                "within": cfg.HP_DEBT_ANCHOR_WINDOW,
                            },
                        },
                        "cell_signals": debt_cells,
                    },
                }
            elif is_turn:
                # the DEBT-mode HIGH-yield turn's CELL-SIGNAL records
                # (2026-11-30): the YIELD leg's witness — the bought leg,
                # its level turn (no rule rows behind it, no mapped cells)
                # + the INDEX leg's witness (the pair's other leg — it
                # joins the buy from its own tail; its mapped registered
                # cells). One candidate: the config bars are the fired
                # bars
                band = cfg.HP_DEBT_LEVEL_BAND_PCT
                turn_cells = [
                    {"sub_type": "hp_debt_witness_level",
                     "code": pair["leg_b"],
                     "role": "yield leg (leaves its year-high band)",
                     "action": buy_word,
                     "condition": _yield_level_condition(),
                     "bar": (f"its own trailing {cfg.HP_DEBT_LEVEL_WINDOW}"
                             f"-row {band}% / {100 - band}% band · prior "
                             f"day · ≥ {cfg.HP_DEBT_HIGH_STREAK_MIN_RUN} "
                             f"rows above before the turn"),
                     "mapped_signals": []},
                    {"sub_type": "hp_rsi_witness_leg_a",
                     "code": pair["leg_a"],
                     "role": "index leg (the pair's other leg — joins "
                             "from its own tail when washed)",
                     "action": buy_word,
                     "condition": (_witness_condition(
                         pair["leg_a"], ACTION_CODE["buy"],
                         None, None, buy=True)
                         + " · joins the buy when in its tail at the event"),
                     "bar": _witness_bar(pair["leg_a"],
                                         ACTION_CODE["buy"]),
                     "mapped_signals":
                         _mapped(pair["leg_a"], ACTION_CODE["buy"])},
                ]
                subs_spec = {
                    "hp_debt_yield_high": {
                        "axis": "neg_corr_hedge_pair:hp_debt_yield_high",
                        "response": "bond_leg",
                        "condition": _debt_turn_sub_condition(),
                        "coordination": {
                            "kind": DEBT_HIGH_TURN_KIND,
                            "witnesses": ["yield", "leg_a"],
                            "level_window": cfg.HP_DEBT_LEVEL_WINDOW,
                            "band_pct": band,
                            "high_streak_min_run":
                                cfg.HP_DEBT_HIGH_STREAK_MIN_RUN,
                        },
                        "cell_signals": turn_cells,
                    },
                }
            elif is_blowoff:
                # the DEBT-mode blow-off MIRROR's CELL-SIGNAL records
                # (2026-12-02, user-directed "try both direction that
                # for now only anchor debt curve sell only, also add
                # buy as well, also do opposite for index curve"): the
                # wash's records mirrored — the INDEX leg's witness
                # (the TOP-side blow-off vocabulary, the leg SOLD, its
                # mapped registered cells) + the YIELD leg's witness
                # (its selloff rung, its MIRRORED level veto and the
                # see-saw, and the BOND LEG'S STANCE the SAME
                # recent-high determination sets — BOUGHT at the
                # selloff events, the axiom's cheap-bond side). No
                # market record — the rule is the pair's two legs
                tail_n = (int(row_tail) if row_tail is not None
                          else min(cfg.HP_LEG_TAIL_PCTS))
                win_n = (int(row_win) if row_win is not None else win_w)
                row_z = row_bar.get("yield_z")
                # the selloff rung — None on the loosest at-least rung
                z_n = (float(row_z) if isinstance(row_z, (int, float))
                       else None)
                row_high = row_bar.get("level_high_bp")
                high_n = (int(row_high)
                          if isinstance(row_high, (int, float))
                          else max(cfg.HP_DEBT_LEVEL_HIGH_BPS))
                # the ANCHOR signal class + the determination rung the
                # winner fired under (the logic anchor)
                cls_n = str(row_bar.get("signal_class") or "none")
                rw_n = (int(row_bar["rsi_window"])
                        if isinstance(row_bar.get("rsi_window"), (int, float))
                        else cfg.HP_DEBT_RSI_WINDOWS[0])
                rp_n = (int(row_bar["rsi_tail"])
                        if isinstance(row_bar.get("rsi_tail"), (int, float))
                        else cfg.HP_DEBT_RSI_TAILS[0])
                blowoff_cells = [
                    {"sub_type": "hp_rsi_witness_leg_a",
                     "code": pair["leg_a"],
                     "role": "index leg (sold at its blow-off)",
                     "action": sell_word,
                     "condition": _witness_condition(
                         pair["leg_a"], ACTION_CODE["sell"],
                         row_win, row_tail, buy=False),
                     "bar": _witness_bar(pair["leg_a"],
                                         ACTION_CODE["sell"]),
                     "mapped_signals":
                         _mapped(pair["leg_a"], ACTION_CODE["sell"])},
                    {"sub_type": "hp_debt_witness_yield",
                     "code": pair["leg_b"],
                     "role": ("bond leg (bought when the yield is "
                              "recently high — the anchor class's "
                              "determination — sold otherwise)"),
                     "action": buy_word,
                     "condition": _yield_blowoff_condition(
                         z_n, high_n, cls_n, rw_n, rp_n),
                     "bar": (f"its own trailing "
                             f"{cfg.HP_DEBT_YIELD_TREND_WINDOW}-row mean "
                             f"/ std (σ units) · more than {high_n}bp "
                             f"below its trailing "
                             f"{cfg.HP_DEBT_LEVEL_WINDOW}-row high · "
                             f"the pair's "
                             f"{cfg.HP_DEBT_SEESAW_WINDOW}-row see-saw "
                             f"corr > {cfg.HP_DEBT_SEESAW_MIN_CORR:g} · "
                             f"the yield level RSI({rw_n}) vs its own "
                             f"trailing {cfg.HP_DEBT_RSI_RANK_WINDOW}-row "
                             f"top {rp_n}% bar"),
                     "mapped_signals": []},
                ]
                subs_spec = {
                    "hp_debt_blowoff": {
                        "axis": "neg_corr_hedge_pair:hp_debt_blowoff",
                        "response": "index_leg",
                        "condition": _debt_blowoff_sub_condition(
                            win_n, tail_n, z_n, high_n, cls_n, rw_n, rp_n),
                        "coordination": {
                            "kind": DEBT_BLOWOFF_KIND,
                            "witnesses": ["leg_a", "yield"],
                            # the INDEX leg's TOP-tail grid as the
                            # mirror spans it — capped at
                            # HP_DEBT_INDEX_TAIL_MAX
                            "tail_pcts": [
                                pct for pct in cfg.HP_LEG_TAIL_PCTS
                                if pct <= cfg.HP_DEBT_INDEX_TAIL_MAX],
                            "rsi_windows": list(cfg.HP_LEG_RSI_WINDOWS),
                            "yield_selloff_zs":
                                list(cfg.HP_DEBT_YIELD_RALLY_ZS),
                            # the loosest at-least rung: no yield condition
                            "yield_selloff_none_rung": True,
                            # THE LOGIC ANCHOR: the yield curve anchors,
                            # the index is the next curve, the event (and
                            # the measured forecast) stamps on the second
                            # trigger
                            "anchor_window": cfg.HP_DEBT_ANCHOR_WINDOW,
                            "anchor_curve": "yield_leg",
                            "next_curve": "index_leg",
                            "signal_classes": (
                                [f"selloff{z:g}"
                                 for z in cfg.HP_DEBT_YIELD_RALLY_ZS]
                                + [f"rsi_low{w}t{p}"
                                   for w in cfg.HP_DEBT_RSI_WINDOWS
                                   for p in cfg.HP_DEBT_RSI_TAILS]
                                + ["none"]),
                            "recent_rsi_windows":
                                list(cfg.HP_DEBT_RSI_WINDOWS),
                            "recent_rsi_tails": list(cfg.HP_DEBT_RSI_TAILS),
                            "recent_rsi_rank_window":
                                cfg.HP_DEBT_RSI_RANK_WINDOW,
                            "level_high_bps":
                                list(cfg.HP_DEBT_LEVEL_HIGH_BPS),
                            "level_window": cfg.HP_DEBT_LEVEL_WINDOW,
                            "seesaw_window": cfg.HP_DEBT_SEESAW_WINDOW,
                            "seesaw_min_corr": cfg.HP_DEBT_SEESAW_MIN_CORR,
                            # the BOND leg's stance by the SAME
                            # recent-high determination the wash uses
                            "bond_stance": {
                                "buy_when": "yield_recent_high",
                                "rsi_window": cfg.HP_DEBT_RSI_WINDOWS[0],
                                "rsi_tail": cfg.HP_DEBT_RSI_TAILS[0],
                                "within": cfg.HP_DEBT_ANCHOR_WINDOW,
                                "index_action": "sell",
                            },
                        },
                        "cell_signals": blowoff_cells,
                    },
                }
            elif is_entry or is_exit:
                # the per-ROLE conditions mirror with the sub's
                # direction: the ENTRY buys the laggard leg A (its own
                # bottom tail) and sells the leader leg B (its own top
                # tail); the EXIT flips both — sell the leader leg A
                # (top tail), buy the laggard leg B (bottom tail)
                sub_cond = _spread_sub_condition(
                    int(row_win) if row_win is not None else win_w,
                    int(row_tail) if row_tail is not None
                    else min(cfg.HP_LEG_TAIL_PCTS),
                    top=is_exit)
                if is_entry:
                    sub_name = "hp_entry_spread"
                    sub_kind = "spread_rsi_tail"
                    leg_a_sig = {"sub_type": "hp_spread_buy_leg",
                                 "code": pair["leg_a"],
                                 "role": "buy leg (the laggard)",
                                 "action": buy_word,
                                 "condition": _witness_condition(
                                     pair["leg_a"], ACTION_CODE["buy"],
                                     row_win, row_tail, buy=True),
                                 "bar": _witness_bar(
                                     pair["leg_a"], ACTION_CODE["buy"]),
                                 "mapped_signals":
                                     _mapped(pair["leg_a"],
                                             ACTION_CODE["buy"])}
                    leg_b_sig = {"sub_type": "hp_spread_sell_leg",
                                 "code": pair["leg_b"],
                                 "role": "sell leg (the leader)",
                                 "action": sell_word,
                                 "condition": _witness_condition(
                                     pair["leg_b"], ACTION_CODE["sell"],
                                     row_win, row_tail, buy=False),
                                 "bar": _witness_bar(
                                     pair["leg_b"], ACTION_CODE["sell"]),
                                 "mapped_signals":
                                     _mapped(pair["leg_b"],
                                             ACTION_CODE["sell"])}
                else:
                    sub_name = "hp_exit_spread"
                    sub_kind = "spread_rsi_tail_mirror"
                    leg_a_sig = {"sub_type": "hp_spread_sell_leg",
                                 "code": pair["leg_a"],
                                 "role": "sell leg (the leader)",
                                 "action": sell_word,
                                 "condition": _witness_condition(
                                     pair["leg_a"], ACTION_CODE["sell"],
                                     row_win, row_tail, buy=False),
                                 "bar": _witness_bar(
                                     pair["leg_a"], ACTION_CODE["sell"]),
                                 "mapped_signals":
                                     _mapped(pair["leg_a"],
                                             ACTION_CODE["sell"])}
                    leg_b_sig = {"sub_type": "hp_spread_buy_leg",
                                 "code": pair["leg_b"],
                                 "role": "buy leg (the laggard)",
                                 "action": buy_word,
                                 "condition": _witness_condition(
                                     pair["leg_b"], ACTION_CODE["buy"],
                                     row_win, row_tail, buy=True),
                                 "bar": _witness_bar(
                                     pair["leg_b"], ACTION_CODE["buy"]),
                                 "mapped_signals":
                                     _mapped(pair["leg_b"],
                                             ACTION_CODE["buy"])}
                subs_spec = {
                    sub_name: {
                        "axis": f"neg_corr_hedge_pair:{sub_name}",
                        "response": "spread_long_short",
                        "condition": sub_cond,
                        "coordination": {
                            "kind": sub_kind,
                            "witnesses": ["leg_a", "leg_b"],
                            "tail_pcts": list(cfg.HP_LEG_TAIL_PCTS),
                            "rsi_windows": list(cfg.HP_LEG_RSI_WINDOWS),
                        },
                        "cell_signals": [leg_a_sig, leg_b_sig],
                    },
                }
            else:
                # the trio's CELL-SIGNAL records: THREE witness curves —
                # market + both legs, ONE FLAT set (2026-10-26,
                # user-directed "there are RSI(10) · 3 witnesses vs
                # RSI(14) · 3 witnesses, remove them": the per-window
                # keyed duplication is gone — each curve ONE record,
                # its condition the MAPPED registered cells' own
                # vocabulary (the hard hook — ALL windows classify by
                # window in the UI instead); no rule rows behind them
                trio_cells = [
                    {"sub_type": "hp_rsi_witness_mkt",
                     "code": cfg.HP_MARKET_CODE,
                     "role": "market witness",
                     "action": buy_word,
                     "condition": _witness_condition(
                         cfg.HP_MARKET_CODE, ACTION_CODE["buy"],
                         row_win, row_tail, buy=True),
                     "bar": _witness_bar(cfg.HP_MARKET_CODE,
                                         ACTION_CODE["buy"]),
                     "mapped_signals": list(buy_mkt)},
                    {"sub_type": "hp_rsi_witness_leg_a",
                     "code": pair["leg_a"], "role": "leg A",
                     "action": buy_word,
                     "condition": _witness_condition(
                         pair["leg_a"], ACTION_CODE["buy"],
                         row_win, row_tail, buy=True),
                     "bar": _witness_bar(pair["leg_a"],
                                         ACTION_CODE["buy"]),
                     "mapped_signals":
                         _mapped(pair["leg_a"], ACTION_CODE["buy"])},
                    {"sub_type": "hp_rsi_witness_leg_b",
                     "code": pair["leg_b"], "role": "leg B",
                     "action": buy_word,
                     "condition": _witness_condition(
                         pair["leg_b"], ACTION_CODE["buy"],
                         row_win, row_tail, buy=True),
                     "bar": _witness_bar(pair["leg_b"],
                                         ACTION_CODE["buy"]),
                     "mapped_signals":
                         _mapped(pair["leg_b"], ACTION_CODE["buy"])},
                ]
                trio_wins = row_bar.get("windows") or []
                # the malformed-row guard (see above): every emitted
                # trio row carries its bar_def.windows winner picks
                sub_cond = _trio_sub_condition(
                    trio_wins if trio_wins else
                    [{"window": win_w,
                      "tail_pct": min(cfg.HP_LEG_TAIL_PCTS)}])
                subs_spec = {
                    "hp_entry_trio": {
                        "axis": "neg_corr_hedge_pair:hp_entry_trio",
                        "response": "inverse_vol_pair_portfolio",
                        "condition": sub_cond,
                        "coordination": {
                            "kind": "trio_rsi_tail",
                            "witnesses": ["leg_a", "leg_b", "market"],
                            "tail_pcts": list(cfg.HP_LEG_TAIL_PCTS),
                            "rsi_windows": list(cfg.HP_LEG_RSI_WINDOWS),
                        },
                        "cell_signals": trio_cells,
                    },
                }
            row["_portfolio_rule_params"] = {
                "name": ps_name,
                # the rule's portfolio_sub_type LABEL WORD (user-directed
                # "in rule params json should have all" — the JSON is
                # self-describing: name + sub identity + the per-witness
                # mapped_signals; the column holds the code)
                "portfolio_sub_type": PORTFOLIO_SUB_TYPE_LABEL[ps_code],
                "universe": cfg.HP_DEBT_UNIVERSE if is_debt_pair else UNIVERSE,
                "pair_weighting": WEIGHTING,
                "episode_merge_days": PAIR_K,
                "gate": {"metric": cfg.PF_GATE_METRIC,
                         "min_pp": cfg.PF_GATE_MIN_PP},
                "confidence": {"factor": cfg.PF_CONF_FACTOR,
                               "unit_pp": cfg.PF_CONF_UNIT_PP,
                               "cap": cfg.PF_CONF_CAP},
                "portfolio": {
                    "legs": [pair["leg_a"], pair["leg_b"]],
                    # the DEBT-mode rule witnesses no market curve (the
                    # pair's two legs only — 2026-11-29)
                    "market": None if is_debt_pair else cfg.HP_MARKET_CODE,
                    "aim": "max_drawdown_reduction",
                    # None on the pinned showcase pair when the offsets
                    # carry no opposite-score reading for it (and on
                    # every DEBT-mode pair — the yield leg has no
                    # offsets reading; its curve rides "yield_leg" — the
                    # pair's OWN leg, any of config HP_DEBT_YIELD_LEGS)
                    "opposite_score": round(pair["score"], 4)
                    if pair["score"] is not None else None,
                    "offset_rho": round(pair["rho"], 4)
                    if pair["rho"] is not None else None,
                    **({"yield_leg": pair["leg_b"]}
                       if is_debt_pair else {}),
                },
                "subs": subs_spec,
            }
            row["_portfolio_performance"] = {
                "benefit": benefit_d,
                "gate": gate_digest(benefit_d),
                "dd": combine_lens(cell_lens),
            }
        # the event member records were stamped per chunk
        # (_collect_chunk_fragments — the chunk frame's grids exist
        # only inside the engine's chunk loop)
