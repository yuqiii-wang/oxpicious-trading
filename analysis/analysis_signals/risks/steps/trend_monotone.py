"""The TREND monotone step (analysis.analysis_signals.risks.steps.
trend_monotone) — the current rise/fall trend leg's MONOTONICITY ->
analysis_signals.risk rows (risk_type 2 = trend, sub type 10 =
leg_monotone; 2026-12-16, user-directed "study and implement the
trending in continuous kernel for the top 20% percentile, that getting
strong monotone as approaching to max").

THE GAUGE: on every day a security sits in a RISE / FALL trend leg
(`analysis.trend_days`, a run of consecutive same-state directional
days), the leg's Kaufman-efficiency monotonicity so far —

    eff_t = |c_t − c_leg_open| / Σ_{k<=t} |c_k − c_{k−1}|   in (0, 1]

— 1.0 = a perfectly monotonic leg (every day extends), low = choppy.
A leg carries its FIRST reading on its 3rd day (LEG_MIN_AGE): a 1-2-day
leg is trivially "perfect" and would flood the curve's top zone without
meaning persistence. Rows exist ONLY on leg days (off-leg days — top /
bottom / unknown / unclassified — are row-less, the margin precedent's
admission; the missing-keys probe mirrors it exactly). The curve's
own-history trailing percentile rank (the house 756 / min-252 windows)
puts the TOP-20% zone (rank >= 0.8) on legs both long-running and
strongly monotone — "getting strong monotone as approaching to max".

WHAT IT IS FOR: the continuous kernel's trending dim's curve
(strategy.factors_and_algos._kernel.sources risk.trend.leg_monotone).
THE MEASURED RECORD (temp_scripts/trend_monotone_dim_study_2026-12-16
.py, 522 index codes, trailing-5y, the user's 80/20 protocol): the
curve's top-20% zone marks an ERA-STABLE underlying trend continuation
(rise-HIGH beats rise-rest in both eras; fall-HIGH falls harder in
both), but the fired-event scaler direction FLIPS between eras (buy
spread +0.89pp train -> −0.38pp test, its shifted placebo ~0 on train —
the skill's Part 34 noise signature). The curve is the substrate and
the dim a trainer coordinate at weight 0 — never a shipped default.

Layout per cudf-dtypes: WHOLE-FRAME passes only — one grouped shift for
the day move, boolean where-chains for the leg mask and its breaks, one
grouped cumsum per break-run id, grouped cumcount + transform-first for
the age and the leg's open, one grouped cumsum for the leg's path, one
``grouped_rolling_rank_pct`` (756 / min 252, the pages' comparable
windows). No host core, no per-group loop; the frame stays proxied end
to end and materializes at the write boundary."""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.df_utils import grouped_rolling_rank_pct, grouped_shift
from _common.labels import RISK_SUB_TYPE_CODE, RISK_TYPE_CODE

from analysis.analysis_signals.risks import config
from analysis.analysis_signals.risks.steps.roof_floor_gap import (
    RoofFloorGapStep,
)

_EMPTY_OUT = pd.DataFrame(columns=list(config.OUT_COLUMNS))

#: static.label_dim 'trend' codes the gauge reads — 2 rise / 3 fall.
TREND_RISE = 2
TREND_FALL = 3

#: A leg carries its first reading on this 1-based day of its run.
LEG_MIN_AGE = 3


class TrendMonotoneStep(RoofFloorGapStep):
    """Computes the leg_monotone rule's risk rows (risk_type 2 = trend,
    sub type 10) for one sec_type's scope.

    ``source`` — the fetch frame [code, date, close, trend] (the
    sec_type's basic-stats closes joined to analysis.trend_days; full
    history per code). Subclasses the range-position step's shape
    (``build()`` -> OUT_COLUMNS); the type / sub stamps are class
    attributes."""

    #: the static.label_dim 'risk_type' stamp
    type_code = RISK_TYPE_CODE["trend"]
    #: the static.label_dim 'risk_sub_type' stamp
    sub_type_code = RISK_SUB_TYPE_CODE["leg_monotone"]
    #: the rules registry's sub label
    sub_label = "leg_monotone"
    #: the rule names no source window (the curve is leg-based, not a
    #: rolling range) — the missing-keys probe's window arg reads it as
    #: unused
    source_window = 0

    def build(self) -> pd.DataFrame:
        """The OUT_COLUMNS-ordered frame [sec_type, code, date,
        risk_type, risk_sub_type, value, pct_rank] — one row per leg
        day at age >= LEG_MIN_AGE (pct_rank NaN inside the warm-up
        head)."""
        if self.source.empty:
            return _EMPTY_OUT.copy()
        df = self.source.sort_values(["code", "date"]).reset_index(drop=True)
        df = df[df["close"].notna()].reset_index(drop=True)
        if df.empty:
            return _EMPTY_OUT.copy()

        # the leg mask — a directional state day
        df["_in_leg"] = df["trend"].isin([TREND_RISE, TREND_FALL])
        # a run break: the state changed vs the code's previous day (the
        # first day of a code is always a break — its shifted state is
        # NaN and never equals a code)
        df = grouped_shift(df, "code", ["trend"],
                           out_names=["_prev_state"], sort=False)
        df["_break"] = (
            ~df["_in_leg"]
            | df["_prev_state"].isna()
            | (df["trend"] != df["_prev_state"])
        )
        # the run id — every stretch (legs AND off-leg gaps) its own id
        df["_run"] = (
            df["_break"].astype("int64").groupby(df["code"], sort=False)
            .cumsum()
        )
        # the day's 1-based age within its run, the run's open close and
        # the leg's cumulative |move| path — the leg-scoped aggregates
        # (frame-level groupbys — a Series grouped by sibling column
        # NAMES cannot see them)
        df["_age"] = df.groupby(["code", "_run"], sort=False).cumcount() + 1
        df["_leg_close"] = df["close"].where(df["_in_leg"])
        df["_leg_open"] = df.groupby(
            ["code", "_run"], sort=False)["_leg_close"].transform("first")
        df = grouped_shift(df, "code", ["close"],
                           out_names=["_prev_close"], sort=False)
        # the leg's path sums the moves BETWEEN its own days only — the
        # leg's first day's incoming move (whatever preceded the leg)
        # stays out (the age >= 2 mask; the study's Σ_{k<=t} |c_k −
        # c_{k−1}| over the leg's own day axis)
        df["_dclose"] = (
            (df["close"] - df["_prev_close"]).abs()
            .where(df["_in_leg"] & (df["_age"] > 1))
        )
        # cumsum() propagates the leg's first-day NaN (no prior close in
        # the leg) and sums the rest — exactly the age-gate the value's
        # path > 0 test then enforces
        df["_path"] = df.groupby(
            ["code", "_run"], sort=False)["_dclose"].cumsum()
        # the gauge: |move from the leg's open| / path; the leg's first
        # day has no path (its eff is trivially 1.0) and stays below the
        # age floor anyway
        df["value"] = np.where(
            (df["_in_leg"])
            & (df["_age"] >= LEG_MIN_AGE)
            & (df["_path"] > 0.0),
            ((df["close"] - df["_leg_open"]).abs() / df["_path"])
            .astype("float64"),
            np.nan,
        )
        df["pct_rank"] = grouped_rolling_rank_pct(
            df, "code", "value", self.cfg.window, self.cfg.min_obs)
        defined = df.loc[
            df["value"].notna(),
            ["code", "date", "value", "pct_rank"],
        ].copy()
        defined["sec_type"] = np.int16(self.sec_type_code)
        defined["risk_type"] = np.int16(self.type_code)
        defined["risk_sub_type"] = np.int16(self.sub_type_code)
        return defined[list(config.OUT_COLUMNS)]
