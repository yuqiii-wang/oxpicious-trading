"""The overnight-window lookup of the timing rule — shared by the four
macro analytics steps.

THE TIMING RULE (the 2026-12-05 macro regions study's core finding): every
US / global bar carries its US / UTC TRADE DATE as ``date`` and closes in
the Beijing early morning of the NEXT calendar day. For a CN date d the
information known at the CN open is therefore the sessions labelled u with
prev_date <= u < d, where prev_date is the looking-up series' OWN previous
row date. A same-date join reads 7–11 hours of look-ahead.

Layout per cudf-dtypes: whole-frame pandas, no host core. Each series'
change is the FIRST DIFFERENCE OVER ITS OWN ROWS (never over a union
calendar, where a hole would swallow the session after it); the changes
are carried onto a calendar-day grid by left merges + cumsum / ffill and
shifted ``lag_days`` so a lookup at date d reads exactly the sessions
labelled before d (``lag_days=1``, the overnight rule for US / global
series) or through d itself (``lag_days=0``, CN-calendar series known
intraday). The looking-up frame's two left merges (its date and its
previous date) keep its row order and are cuDF-native hash joins.
"""
from __future__ import annotations

from typing import Mapping

import numpy as np
import pandas as pd

from _common.df_utils import host_array


class SessionCalendar:
    """Answers, for every row of a dated frame, "what did each session
    series do over the sessions labelled in [prev row date, date)" and
    "what level of it was known at the open of the row date".

    ``series`` maps a series name to a ``[date, value]`` frame (one row
    per session, the session's closing level) ALREADY IN THE UNIT ITS
    CHANGE IS READ IN — 100 * log(close) for a market series (the change
    is log %), 100 * yield for a rate (the change is bp). ``start`` /
    ``end`` bound the calendar-day grid (``np.datetime64`` days); lookups
    before the first session read a zero change and a zero count."""

    def __init__(self, series: Mapping[str, pd.DataFrame], start, end,
                 lag_days: int = 1) -> None:
        self.lag_days = lag_days
        self.series = list(series)
        days = np.arange(np.datetime64(start, "D"),
                         np.datetime64(end, "D") + np.timedelta64(2, "D"),
                         np.timedelta64(1, "D")).astype("datetime64[us]")
        daily = pd.DataFrame({"_day": days})
        changes = None
        for name, part in series.items():
            own = part[["date", "value"]].dropna().sort_values("date")
            own[f"c_{name}"] = own["value"].diff()
            own = own.rename(columns={"value": f"l_{name}"})
            daily = daily.merge(
                own[["date", f"c_{name}", f"l_{name}"]],
                left_on="_day", right_on="date",
                how="left").drop(columns=["date"])
            change = own[["date", f"c_{name}"]]
            changes = (change if changes is None
                       else changes.merge(change, on="date", how="outer"))
        # The raw per-session changes on the union session calendar (one
        # row per date any series traded; NaN where a series did not) —
        # the market regime step's co-movement input.
        self.changes = changes.sort_values("date").reset_index(drop=True)

        # Carried over the calendar days: the running change and session
        # count (cumsum) and the carried level (ffill), then shifted so
        # the grid value at day x reads the sessions labelled <= x − lag.
        for name in self.series:
            change = daily[f"c_{name}"]
            daily[f"n_{name}"] = change.notna().astype("float64").cumsum()
            daily[f"c_{name}"] = change.fillna(0.0).cumsum()
            daily[f"l_{name}"] = daily[f"l_{name}"].ffill()
            if lag_days:
                daily[f"n_{name}"] = daily[f"n_{name}"].shift(lag_days).fillna(0.0)
                daily[f"c_{name}"] = daily[f"c_{name}"].shift(lag_days).fillna(0.0)
                daily[f"l_{name}"] = daily[f"l_{name}"].shift(lag_days)
        self.daily = daily

    @property
    def empty(self) -> bool:
        return not self.series

    # -- public ----------------------------------------------------------

    def attach(self, frame: pd.DataFrame, date_col: str = "date",
               prev_col: str | None = None, series=None, *,
               levels: bool = True) -> pd.DataFrame:
        """``frame`` (sorted, RangeIndex — the row order is kept) with, per
        requested series, the change over its sessions labelled in
        [prev_col, date_col) as ``o_<series>`` (NaN when the window holds
        no session — no information) and, with ``levels``, the carried
        level at ``date_col`` as ``lvl_<series>``. ``prev_col`` None reads
        the carried level through ``date_col`` alone."""
        names = list(self.series if series is None else series)
        at = ([f"c_{s}" for s in names] + [f"n_{s}" for s in names]
              if prev_col is not None else [])
        if levels:
            at += [f"l_{s}" for s in names]
        out = frame.merge(
            self.daily[["_day", *at]].rename(columns={c: f"_at{c}" for c in at}),
            left_on=date_col, right_on="_day",
            how="left").drop(columns=["_day"])
        if prev_col is None:
            for s in names:
                if levels:
                    out[f"lvl_{s}"] = out.pop(f"_atl_{s}")
            return out
        pv = [f"c_{s}" for s in names] + [f"n_{s}" for s in names]
        out = out.merge(
            self.daily[["_day", *pv]].rename(columns={c: f"_pv{c}" for c in pv}),
            left_on=prev_col, right_on="_day",
            how="left").drop(columns=["_day"])
        for s in names:
            change = out.pop(f"_atc_{s}") - out.pop(f"_pvc_{s}")
            count = out.pop(f"_atn_{s}") - out.pop(f"_pvn_{s}")
            out[f"o_{s}"] = change.where(count > 0)
            if levels:
                out[f"lvl_{s}"] = out.pop(f"_atl_{s}")
        return out


def day_bounds(*frames: pd.DataFrame) -> tuple[np.datetime64, np.datetime64]:
    """The calendar-day grid bounds of the dated ``frames`` — the earliest
    date less one day through the latest plus one day (ONE host unwrap of
    each frame's date column)."""
    lows, highs = [], []
    for frame in frames:
        if frame.empty:
            continue
        days = host_array(frame["date"].to_numpy()).astype("datetime64[D]")
        lows.append(days.min())
        highs.append(days.max())
    return min(lows) - np.timedelta64(1, "D"), max(highs) + np.timedelta64(1, "D")
