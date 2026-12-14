"""The pipeline's two session calendars off the fetched source frames —
the US / global OVERNIGHT calendar (the sessions labelled before a CN
date; the timing rule of steps.session_calendar) and the CN INTRADAY
calendar (known through the date). Levels enter in the unit their change
is read in: 100 * log(close) for a market series (the change is log %),
100 * yield for a US rate (the change is bp); the CN policy / funding
levels stay in % (their gap is scaled at use)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from analysis.macro_analytics import config
from analysis.macro_analytics.steps.market_daily import (
    OMO_RATE,
    REPO_FIXING,
    REPO_OUTSTANDING,
)
from analysis.macro_analytics.steps.session_calendar import SessionCalendar


class MacroCalendars:
    """Builds ``overnight`` (lag 1) and ``intraday`` (lag 0) off the
    pipeline's source frames and the calendar-day grid bounds."""

    def __init__(self, cfg: config.MacroAnalyticsConfig, start, end, *,
                 us_index: pd.DataFrame, us_treasury: pd.DataFrame,
                 macro_daily: pd.DataFrame,
                 omo_7d: pd.DataFrame | None = None,
                 repo_fixing: pd.DataFrame | None = None,
                 repo_outstanding: pd.DataFrame | None = None) -> None:
        global_keys = [k for k in cfg.macro_daily_series
                       if k not in cfg.sge_pass_through]
        overnight: dict[str, pd.DataFrame] = {
            name: _market(us_index, name) for name in cfg.us_index_series}
        overnight.update({name: _market(macro_daily, name)
                          for name in global_keys})
        # the fetched frame carries the series NAMES as its columns
        overnight.update({name: _rate(us_treasury, name, 100.0)
                          for name in cfg.us_treasury_series})
        self.overnight = SessionCalendar(overnight, start, end, lag_days=1)

        intraday: dict[str, pd.DataFrame] = {
            sge: _market(macro_daily, sge) for sge in cfg.sge_pass_through}
        intraday[OMO_RATE] = _rate(omo_7d, "omo_rate_7d")
        intraday[REPO_FIXING] = _rate(repo_fixing, "fdr_007")
        intraday[REPO_OUTSTANDING] = _rate(repo_outstanding, "repo_cumulative")
        self.intraday = SessionCalendar(intraday, start, end, lag_days=0)


def _market(frame: pd.DataFrame, column: str) -> pd.DataFrame:
    """A market series' close as ``[date, value]`` with value =
    100 * log(close) — the calendar reads its change in log %."""
    if frame is None or frame.empty:
        return _empty()
    return pd.DataFrame({"date": frame["date"],
                         "value": 100.0 * np.log(frame[column])})


def _rate(frame: pd.DataFrame, column: str, scale: float = 1.0) -> pd.DataFrame:
    """A rate level as ``[date, value]`` (times ``scale`` — 100 for a US
    rate, whose change is then read in bp)."""
    if frame is None or frame.empty:
        return _empty()
    return pd.DataFrame({"date": frame["date"],
                         "value": frame[column] * scale})


def _empty() -> pd.DataFrame:
    return pd.DataFrame({"date": pd.Series(dtype="datetime64[us]"),
                         "value": pd.Series(dtype="float64")})
