"""The Roof/Floor SLOPE steps (analysis.analysis_signals.risks.steps.
roof_floor_slope) — each scope security's SIGNED SLOPE gauge, the pace
off the active extreme of a trailing roof/floor close range ->
analysis_signals.risk rows (risk_type 1 = roof_floor_gap; ONE sub-type
RULE PER DAY RANGE, 2026-12-12 user-directed "the since extreme should
have multiple days, e.g., 60d, 120d, 252d, 2y, etc, should build as in
diff sub type rules per day range").

THE GAUGE (identical for every window; the RANGE differs): how FAST
the security moves off the extreme its range-half faces, in PERCENT PER
SESSION — the same ma-spread source as the range-position rules
(analysis.mov_ave_spreads_roof_and_floor_lines at the RULE'S OWN period
``source_window``; the rolling min/max valid close recomputed exactly
like the type-1 steps and the Gaps read's SQL — a ROWS frame of the last
``source_window`` rows including today, clamped at the series head):

  in the UPPER half of the range (position >= config.SLOPE_SIGN_POS)
      the reading is the climb off the floor —
      +(close − min) / min × 100 / the sessions since the window min
      last held;
  in the LOWER half it is the fall off the roof, negated —
      −(max − close) / max × 100 / the sessions since the window max
      last held.

Positive = climbing, negative = falling, magnitude = steepness, 0 =
sitting at the extreme (the gauge stays CONTINUOUS — no verdict
thresholds — so the own-history rank is meaningful and the generic
rank-zone sides carry the reading unchanged: the HIGH decile is the
steepest-climb (stretched, reversal-prone) population, the LOW decile
the steepest-fall (broken, continuation-prone) one). Shorter windows
read the fast swing off the recent swing extreme; longer windows the
leg off the year / two-year anchor.

A row exists wherever the gauge is DEFINED — a flat window (max = min)
has none, the type-1 convention; every sub type drops it independently.
The trailing rank is undefined inside its warm-up head and stays NaN
there (the write boundary turns it into NULL).

THE REGISTRY: ``SLOPE_STEPS`` maps each config.SLOPE_RULES label to its
own step CLASS (built by ``slope_step_class`` — one subclass per day
range, carrying ``source_window`` / ``sub_label`` / ``sub_type_code``);
the pipeline's STEP_BY_RULE and the rules registry both derive from the
same config tuple, so adding a range is a label row + one config entry.

Layout per cudf-dtypes: WHOLE-FRAME passes only — the parent's two
``grouped_rolling_agg`` min/max passes, one ``groupby cumcount`` + two
``where``/``cummax`` pairs for the sessions-since-extreme ordinals (the
ma_cross engine's positional-ordinal idiom), elementwise gap/pace
arithmetic through ``np.where`` assigned into the frame, one
``grouped_rolling_rank_pct`` (756 / min 252, imported from valuation so
the pages' percentile reads stay comparable). No host core, no
per-group loop, no mid-flow hybrid; the frame stays proxied end to end
and materializes at the write boundary."""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.df_utils import grouped_rolling_agg, grouped_rolling_rank_pct
from _common.labels import RISK_SUB_TYPE_CODE

from analysis.analysis_signals.risks import config
from analysis.analysis_signals.risks.steps.roof_floor_gap import (
    RoofFloorGapStep,
)

_EMPTY_OUT = pd.DataFrame(columns=list(config.OUT_COLUMNS))


class RoofFloorSlopeStep(RoofFloorGapStep):
    """Computes ONE slope rule's risk rows (risk_type 1 =
    roof_floor_gap, the rule's own slope sub type) for one sec_type's
    scope.

    Subclasses the range-position step: the same fetch frame
    [code, date, close] — fetched at the RULE'S OWN period
    (``source_window``, the ma-spread roof/floor lines table's rows for
    that window). ``sub_label`` / ``sub_type_code`` / ``source_window``
    are class attributes on each per-window subclass (``slope_step_class``
    builds them); ``build()`` folds the fetched closes into the signed
    pace off the active extreme."""

    #: the rule's source period (the ma-spread roof/floor lines rows to
    #: fetch — the subclass's day range)
    source_window = config.GAP_WINDOW

    def build(self) -> pd.DataFrame:
        """The OUT_COLUMNS-ordered frame [sec_type, code, date,
        risk_type, risk_sub_type, value, pct_rank] — one row per
        (code, date) with a defined slope gauge (pct_rank NaN inside
        the warm-up head)."""
        if self.source.empty:
            return _EMPTY_OUT.copy()
        w = self.source_window
        df = self.source.sort_values(["code", "date"]).reset_index(drop=True)
        # the window's rolling min / max valid close — the same
        # whole-window extremes the type-1 step and the Gaps read anchor
        df["_min"] = grouped_rolling_agg(
            df, "code", self.source_col, w, min_periods=1, agg="min")
        df["_max"] = grouped_rolling_agg(
            df, "code", self.source_col, w, min_periods=1, agg="max")
        # the range position in percent (the type-1 curve's value over
        # THIS window) — drives the SIGN: upper half = the
        # climb-off-floor reading, lower half = the (negated)
        # fall-off-roof reading; a flat window (max = min) has none —
        # NaN, and the row is dropped
        rng = df["_max"] - df["_min"]
        df["_pos"] = np.where(
            rng > 0.0, (df[self.source_col] - df["_min"]) / rng * 100.0,
            np.nan).astype("float64")

        # sessions since the window extreme last held — the per-code
        # positional ordinal + the cummax of (ordinal where the close
        # equals the extreme, else -1): the ma_cross engine's idiom.
        # 0 when the close IS the extreme today.
        df["_ord"] = df.groupby("code", sort=False).cumcount()
        df["_cand_min"] = np.where(
            df[self.source_col] == df["_min"], df["_ord"], -1)
        df["_last_min"] = df.groupby("code", sort=False)["_cand_min"].cummax()
        df["_since_min"] = (df["_ord"] - df["_last_min"]).astype("float64")
        df["_cand_max"] = np.where(
            df[self.source_col] == df["_max"], df["_ord"], -1)
        df["_last_max"] = df.groupby("code", sort=False)["_cand_max"].cummax()
        df["_since_max"] = (df["_ord"] - df["_last_max"]).astype("float64")

        # the % gap since each extreme and its PACE (the average climb /
        # fall per session off it — the SLOPE reading)
        df["_gap_low"] = np.where(
            df["_min"] > 0.0,
            (df[self.source_col] - df["_min"]) / df["_min"] * 100.0,
            np.nan).astype("float64")
        df["_gap_high"] = np.where(
            df["_max"] > 0.0,
            (df["_max"] - df[self.source_col]) / df["_max"] * 100.0,
            np.nan).astype("float64")
        df["_pace_low"] = (
            df["_gap_low"] / np.maximum(df["_since_min"], 1.0))
        df["_pace_high"] = -(
            df["_gap_high"] / np.maximum(df["_since_max"], 1.0))

        # the signed gauge: the active range-half's pace — a pure-
        # boolean mask from sentinel-filled floats (NaN never compares
        # True: a flat window's position stays OFF the upper branch).
        # A FLAT window (max = min) has no gauge — the type-1
        # convention the position step enforces: its NaN position would
        # otherwise fall to the lower branch whose pace is a DEFINED
        # -0.0 (close == max == min -> gap 0), leaking a degenerate
        # row (the 2026-12-13 verification found exactly that at the
        # series head: 2 slope rows per code where the position rule
        # correctly has none)
        df["value"] = np.where(
            df["_pos"].isna(), np.nan,
            np.where(df["_pos"].fillna(-1.0) >= config.SLOPE_SIGN_POS,
                     df["_pace_low"], df["_pace_high"])).astype("float64")

        df["pct_rank"] = grouped_rolling_rank_pct(
            df, "code", "value", self.cfg.window, self.cfg.min_obs)
        # a row exists wherever the GAUGE is defined (a flat window has
        # none); the rank above ran on the full frame, its NaN rows
        # never contributing
        defined = df.loc[df["value"].notna(),
                         ["code", "date", "value", "pct_rank"]].copy()
        defined["sec_type"] = np.int16(self.sec_type_code)
        defined["risk_type"] = np.int16(self.type_code)
        defined["risk_sub_type"] = np.int16(self.sub_type_code)
        return defined[list(config.OUT_COLUMNS)]


def slope_step_class(sub_label: str, window_period: int,
                     sub_type_code: int) -> type[RoofFloorSlopeStep]:
    """One step CLASS per slope day range — the subclass carries the
    rule's stamps and its source period (a class, never a branch: the
    pipeline's registry maps (risk type, sub type) -> class exactly
    like the position and margin rules)."""
    cls = type(
        f"RoofFloorSlope{window_period}dStep",
        (RoofFloorSlopeStep,),
        {
            "source_window": window_period,
            "sub_label": sub_label,
            "sub_type_code": sub_type_code,
            "__module__": __name__,
            "__doc__": (f"The {window_period}-day slope rule's step "
                        f"(sub type {sub_label})."),
        },
    )
    return cls


#: The per-window slope step classes, derived from config.SLOPE_RULES —
#: the same tuple the rules registry builds its slope rule documents
#: from, so the two registries cannot drift.
SLOPE_STEPS: dict[str, type[RoofFloorSlopeStep]] = {
    label: slope_step_class(label, window,
                            RISK_SUB_TYPE_CODE[label])
    for label, window in config.SLOPE_RULES
}
