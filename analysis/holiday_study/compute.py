"""Compute layer for analysis.holiday_study — the per-session rows of one
(sec_type, scope) from the cross-section + turnover frames (class-first:
the ScopeSessionFrame owns the merge and every gauge). Layout per
cudf-dtypes: plain un-grouped rolling over the date-ordered turnover
column and elementwise arithmetic on frame columns — all cuDF-native,
no host core, no length / emptiness probe on a frame (the row counts
ride the SourceFrames); frames in, a frame in STUDY_COLUMNS order out."""
from __future__ import annotations

from datetime import date
from typing import Sequence

import numpy as np
import pandas as pd

from analysis.holiday_study import config
from analysis.holiday_study.data_definitions import STUDY_COLUMNS
from analysis.holiday_study.fetch import CROSS_COLUMNS, SourceFrame


class ScopeSessionFrame:
    """Builds the analysis.holiday_study_days frame of one (sec_type,
    scope). ``sessions`` is the calendar's session list from the
    turnover look-back start on: turnover is laid on that session grid
    so the prior-window mean counts SESSIONS (a session the scope did
    not trade in is a missing observation, not a skipped row)."""

    def __init__(
        self,
        cross: SourceFrame,
        turnover: SourceFrame,
        sessions: Sequence[date],
        sec_code: int,
        scope_code: int,
    ) -> None:
        self.cross = cross
        self.turnover = turnover
        self.sessions = list(sessions)
        self.sec_code = sec_code
        self.scope_code = scope_code

    # -- public ----------------------------------------------------------

    def build(self) -> pd.DataFrame:
        if self.cross.is_empty or not self.sessions:
            return pd.DataFrame(columns=STUDY_COLUMNS)
        out = self._attach_turnover_gauges()
        n = out["n_codes"].astype("float64")
        counted = n.where(n > 0.0)
        out["up_ratio"] = out["up"] / counted
        out["down_ratio"] = out["down"] / counted
        out["sec_type"] = np.int16(self.sec_code)
        out["scope"] = np.int16(self.scope_code)
        return (out.sort_values("date").reset_index(drop=True)
                [STUDY_COLUMNS])

    # -- pieces ----------------------------------------------------------

    def _attach_turnover_gauges(self) -> pd.DataFrame:
        """Cross-section rows + their turnover and its gap to the
        prior-window mean (mean of the PRIOR AMT_MA_WINDOW sessions,
        at least AMT_MA_MIN_OBS of them observed)."""
        axis = pd.DataFrame({
            "date": np.asarray(self.sessions,
                               dtype="datetime64[ns]").astype("datetime64[us]"),
        })
        turnover = self.turnover.frame
        if self.turnover.is_empty:
            turnover = turnover.assign(turnover=np.nan)
        grid = axis.merge(turnover, on="date", how="left")
        prior_mean = (
            grid["turnover"]
            .rolling(config.AMT_MA_WINDOW, min_periods=config.AMT_MA_MIN_OBS)
            .mean()
            .shift(1)
        )
        grid["amt_vs_ma20"] = grid["turnover"] / prior_mean - 1.0
        return self.cross.frame[CROSS_COLUMNS].merge(
            grid[["date", "turnover", "amt_vs_ma20"]],
            on="date", how="inner")
