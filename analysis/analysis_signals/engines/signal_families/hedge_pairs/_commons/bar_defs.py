"""hedge_pairs bar_def builders — the WINNING tail + RSI window each
emitted cell records on rule_params.bar_def (readable by the UI bar
decoders; the grids themselves ride the portfolio fragment's
coordination.tail_pcts / .rsi_windows)."""
from __future__ import annotations

from analysis.analysis_signals import config as cfg

from analysis.analysis_signals.engines.signal_families.hedge_pairs._commons.constants import (
    DEBT_HIGH_TURN_KIND,
    DEBT_WASH_KIND,
)


def trio_bar_def(kind: str, pct: int,
                 window: int | None = None) -> dict:
    """The trio candidate's own bar_def — the WINNING tail + RSI window
    ride the emitted cell's rule_params (the self-picked bar, readable
    by the UI's bar decoder; the grids themselves ride the portfolio
    fragment's coordination.tail_pcts / .rsi_windows)."""
    return {
        "kind": kind,
        "tail_pct": pct,
        "window": window if window is not None else cfg.HP_LEG_RSI_WINDOW,
        "bar_window_days": cfg.HP_LEG_BAR_WINDOW_DAYS,
        "shift": 1,
    }


def spread_bar_def(kind: str, pct: int,
                   window: int | None = None) -> dict:
    """The spread candidate's own bar_def — the same shape as the
    trio's (the WINNING tail + RSI window are the cell's recorded bar);
    the axis is the pair's own long-short SPREAD curve."""
    return trio_bar_def(kind, pct, window)


def debt_bar_def(kind: str, pct: int, window: int | None,
                 yield_z: float | None, level_low_bp: int,
                 signal_class: str = "none",
                 rsi_window: int | None = None,
                 rsi_tail: int | None = None) -> dict:
    """The DEBT-mode pair's bar_def — the INDEX leg's winning tail + RSI
    window (the trio shape: the UI's bar decoder reads it) PLUS the
    yield leg's own bars under THE LOGIC ANCHOR (2026-11-30):

    ``signal_class``  the ANCHOR-WINDOWED yield-side signal class the
                      candidate gates the index trigger with —
                      ``rally{z}`` (the yield's trend rung: its z at or
                      below −z against its trailing
                      ``yield_trend_window``-row mean), ``rsi_ent`` (the
                      recently-high determination's state ENTRY — the
                      yield-level RSI ``rsi_window`` in its top
                      ``rsi_tail``% of its own shifted
                      ``rsi_rank_window``-row history) or ``none`` (the
                      loosest at-least rung — no yield condition);
    ``anchor_window`` the ANCHOR WINDOW in trading rows: the yield
                      curve is the ANCHOR — its signal at D opens
                      [D, D + anchor_window]; the event — and the
                      measured forecast — stamps on the INDEX leg's
                      trigger day T, the first day BOTH signals have
                      triggered (diff 0 = the same day, so the shipped
                      same-day AND is the window's diff-0 case);
    ``level_low_bp``  the LEVEL VETO rung — the yield must sit MORE than
                      this many bp above its trailing ``level_window``
                      -row low (the bond not at its all-year high: the
                      low-yield SELL stance — never a hedge to buy);
    ``seesaw_window`` / ``seesaw_min_corr`` — the rolling corr of the
                      index's return with the yield's change must clear
                      the bar.

    The yield leg's gauges are the level's own (the yield-level RSI for
    the determination — no equity RSI window rides a yield)."""
    return {**trio_bar_def(kind, pct, window),
            "signal_class": signal_class,
            "anchor_window": cfg.HP_DEBT_ANCHOR_WINDOW,
            "yield_z": yield_z,
            "yield_trend_window": cfg.HP_DEBT_YIELD_TREND_WINDOW,
            "rsi_window": rsi_window,
            "rsi_tail": rsi_tail,
            "rsi_rank_window": cfg.HP_DEBT_RSI_RANK_WINDOW,
            "level_low_bp": level_low_bp,
            "level_window": cfg.HP_DEBT_LEVEL_WINDOW,
            "seesaw_window": cfg.HP_DEBT_SEESAW_WINDOW,
            "seesaw_min_corr": cfg.HP_DEBT_SEESAW_MIN_CORR}


def debt_turn_bar_def(kind: str) -> dict:
    """The HIGH-YIELD TURN rule's bar_def — the yield leg's own level
    bars: the POINT-IN-TIME band (the trailing ``level_window`` rows'
    band_pct / (100 − band_pct) percentiles, prior day — no look-ahead)
    and the HIGH streak the turn closes (>= ``high_streak_min_run``
    rows above the band high, then the first row back inside)."""
    return {
        "kind": kind,
        "level_window": cfg.HP_DEBT_LEVEL_WINDOW,
        "band_pct": cfg.HP_DEBT_LEVEL_BAND_PCT,
        "high_streak_min_run": cfg.HP_DEBT_HIGH_STREAK_MIN_RUN,
        "shift": 1,
    }
