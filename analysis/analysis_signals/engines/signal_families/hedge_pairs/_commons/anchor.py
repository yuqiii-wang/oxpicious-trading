"""The hedge_pairs family's LOGIC ANCHOR (2026-11-30, user-directed "add
a logic anchor that set one curve as anchor, then another curve as next
that should be anchor signal date or in any next 5d to trigger").

A PAIR's sequencing rule: one curve is the ANCHOR — its signal date D
opens a window [D, D + ``window`` trading rows]; the OTHER curve (the
NEXT) must trigger on D or within the window for the pair event to fire.
The combined mask's TRUE days are the NEXT curve's trigger days T — the
first day BOTH signals have triggered — so the episode detection, the
measurement and the forward-blend forecast behind the performance
snapshots all start there (causal; the anchor day alone would need the
future confirmation and front-runs the forecast — the study measured
the window-added events at +0.80% from T vs −1.27% from D,
temp_scripts/hp_debt_recent_state_study_2026-11-30.py).

General mechanism, wired into the DEBT mode's wash first (the yield leg
anchors, the index leg is the next); other pairs can adopt it by
passing their own anchor column.

cudf layout: whole-frame grouped ops only — the ma_cross MaRetestEntry
vocabulary (per-code positional ordinal + cummax of ``pos * anchor``),
no per-row Python. Unlike the retest (which needs the PRIOR episode's
end, hence one grouped_shift), the anchor reads the most recent
anchor AT-OR-BEFORE the row — the cummax already includes it, diff 0 =
the same day."""
from __future__ import annotations

import pandas as pd


def anchor_window_mask(frame: pd.DataFrame, anchor_col: str,
                       next_mask: pd.Series, window: int) -> pd.Series:
    """The NEXT curve's triggers that sit inside an ANCHOR signal's
    window: ``next_mask`` kept only where an ``frame[anchor_col]`` signal
    fired on the row itself or within the prior ``window`` rows of the
    row's own pair code (per-code traded-row ordinals — holiday gaps
    inside the window are the same window, the family's episode
    convention). Pure bool out (a NaN anchor cell reads False).

    Mechanic: ``prev`` = the per-code running max of ``pos * anchor`` —
    the ordinal of the most recent anchor day at or before the row
    (0 = no anchor yet). ``pos - prev <= window`` with ``prev > 0`` is
    then exactly "an anchor fired in [row - window, row]"; diff 0 is the
    anchor's own day."""
    keys = ["code"]
    pos = frame.groupby(keys, sort=False).cumcount()
    work = frame[["code", anchor_col]].assign(
        _pos=(pos + 1).astype("int64"),
        _a=(frame[anchor_col].fillna(False).astype("int64"))
        * (pos + 1).astype("int64"),
    )
    work["_prev"] = work.groupby(keys, sort=False)["_a"].cummax()
    ok = (work["_prev"] > 0) & (
        (work["_pos"] - work["_prev"]) <= int(window))
    return (next_mask.fillna(False) & ok).fillna(False)


def anchor_lag(frame: pd.DataFrame, anchor_col: str,
               mask: pd.Series) -> pd.Series:
    """The per-row ANCHOR LAG (rows since the most recent anchor signal,
    0 = the anchor's own day; NaN where no anchor) — the member records'
    ``anchor_lag`` context."""
    keys = ["code"]
    pos = frame.groupby(keys, sort=False).cumcount()
    work = frame[["code", anchor_col]].assign(
        _pos=(pos + 1).astype("int64"),
        _a=(frame[anchor_col].fillna(False).astype("int64"))
        * (pos + 1).astype("int64"),
    )
    work["_prev"] = work.groupby(keys, sort=False)["_a"].cummax()
    return (work["_pos"] - work["_prev"]).where(work["_prev"] > 0)


__all__ = ["anchor_window_mask", "anchor_lag"]
