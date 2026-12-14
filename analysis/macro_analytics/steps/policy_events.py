"""Policy events step (逆回购降息事件) — each 7-day reverse-repo RATE STEP
through the end of the single 7D series (2026-10-30): the CGB 10Y yield's
answer over the event day and the next 20 / 60 curve rows, and the CN
equity universe's median answer over the same windows, both measured from
the close BEFORE the event -> analysis.macro_policy_events.

Layout per cudf-dtypes: whole-frame pandas for the event series and the
equity leg (grouped forward shifts on the bars frame, one date filter per
event, native medians). ONE sanctioned host-numpy boundary carries the
bond leg — a positional gather (the k-th curve row after each event's
pre-event row) off the ~2k-row market frame, unwrapped once via
``host_array``.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.df_utils import grouped_shift, host_array

from analysis.macro_analytics import config
from analysis.macro_analytics.data_definitions import POLICY_EVENTS_OUT_COLUMNS

_FWD_CLOSE = "_fwd_close"


class PolicyEventsStep:
    """Builds the analysis.macro_policy_events frame from the 7D OMO rate
    series, the market daily frame (the bond leg) and the bars with a
    return (the equity leg)."""

    def __init__(self, cfg: config.MacroAnalyticsConfig, omo_7d: pd.DataFrame,
                 daily_frame: pd.DataFrame, return_bars: pd.DataFrame) -> None:
        self.cfg = cfg
        self.omo_7d = omo_7d
        self.daily = daily_frame
        self.bars = return_bars
        self.frame: pd.DataFrame = pd.DataFrame(columns=POLICY_EVENTS_OUT_COLUMNS)

    # -- public -------------------------------------------------------------

    def build(self) -> pd.DataFrame:
        events = self._events()
        if events.empty:
            return self.frame
        self._attach_bond_leg(events)
        self._attach_equity_leg(events)
        self.frame = events
        return events

    # -- the event series --------------------------------------------------

    def _events(self) -> pd.DataFrame:
        """The 7D OMO rate steps — [date, prev_rate, new_rate, change_bp]:
        the operation days (through the series end) whose rate differs
        from the previous 7D observation."""
        if self.omo_7d.empty:
            return pd.DataFrame(columns=POLICY_EVENTS_OUT_COLUMNS)
        series = self.omo_7d.sort_values("date").reset_index(drop=True)
        series = series.loc[
            series["date"] <= np.datetime64(self.cfg.omo_7d_series_end, "D")]
        series = series.reset_index(drop=True)
        series["_change"] = series["omo_rate_7d"].diff()
        series["_prev"] = series["omo_rate_7d"].shift(1)
        step = series["_change"].notna() & (series["_change"] != 0.0)
        events = series.loc[step, ["date", "_prev", "omo_rate_7d", "_change"]]
        events = events.rename(columns={
            "_prev": "prev_rate", "omo_rate_7d": "new_rate",
            "_change": "change_bp"}).reset_index(drop=True)
        events["change_bp"] = 100.0 * events["change_bp"]
        return events

    # -- the bond leg (the ONE host core of the module) ---------------------

    def _attach_bond_leg(self, events: pd.DataFrame) -> None:
        """cn10_day_bp (the event date's own change) and the change from
        the pre-event curve row through 20 / 60 curve rows after — a
        positional gather off the host-unwrapped market frame."""
        cfg = self.cfg
        dates = host_array(self.daily["date"].to_numpy())
        level = host_array(self.daily["cb_10y"].to_numpy()).astype(np.float64)
        day_bp = host_array(self.daily["cn10_day_bp"].to_numpy()).astype(np.float64)
        event_days = host_array(events["date"].to_numpy())
        n = dates.size
        horizons = list(cfg.event_horizons)
        day: list[float] = []
        forward: dict[int, list[float]] = {h: [] for h in horizons}
        for event_day in event_days:
            pos = int(np.searchsorted(dates, event_day, side="left"))
            pre = pos - 1                       # the last curve row BEFORE the event
            day.append(float(day_bp[pos]) if pos < n and dates[pos] == event_day
                       else np.nan)
            for h in horizons:
                k = pre + h                    # the h-th row after the pre-event row
                forward[h].append(
                    100.0 * (level[k] - level[pre]) if pre >= 0 and k < n
                    else np.nan)
        events["cn10_day_bp"] = np.asarray(day, dtype=np.float64)
        for h in horizons:
            events[f"cn10_fwd{h}_bp"] = np.asarray(forward[h], dtype=np.float64)

    # -- the equity leg -------------------------------------------------------

    def _attach_equity_leg(self, events: pd.DataFrame) -> None:
        """The universe-median index return of the EVENT SESSION — each
        index's first bar on or after the event date (a step may land on a
        day it did not trade; at most event_max_gap_days after) against
        its previous close — and its return from that pre-event close
        through 20 / 60 index rows after (the session row carries them)."""
        cfg = self.cfg
        if self.bars.empty:
            return
        bars = self.bars
        for h in cfg.event_horizons:
            # close h-1 rows after the event date = h rows after the
            # pre-event row
            grouped_shift(bars, "code", ["close"], out_names=[_FWD_CLOSE],
                          periods=-(h - 1), sort=False)
            bars[f"_eq_fwd{h}"] = 100.0 * np.log(bars[_FWD_CLOSE] / bars["prev_close"])
        event_days = host_array(events["date"].to_numpy())
        max_gap = np.timedelta64(cfg.event_max_gap_days, "D")
        counts: list[int] = []
        day: list[float] = []
        forward: dict[int, list[float]] = {h: [] for h in cfg.event_horizons}
        for event_day in event_days:
            # the first bar after the event: its previous bar lies before
            rows = bars.loc[(bars["prev_date"] < event_day)
                            & (bars["date"] >= event_day)
                            & (bars["date"] <= event_day + max_gap)]
            counts.append(int(rows.shape[0]))
            day.append(_median(rows["ret_pct"]))
            for h in cfg.event_horizons:
                forward[h].append(_median(rows[f"_eq_fwd{h}"]))
        events["n_codes"] = np.asarray(counts, dtype="int64")
        events["eq_day0_pct"] = np.asarray(day, dtype=np.float64)
        for h in cfg.event_horizons:
            events[f"eq_fwd{h}_pct"] = np.asarray(forward[h], dtype=np.float64)


def _median(column: pd.Series) -> float:
    """The median of a (possibly empty / all-NaN) frame column as a python
    float — NaN when undefined."""
    return float(column.median()) if column.shape[0] else np.nan
