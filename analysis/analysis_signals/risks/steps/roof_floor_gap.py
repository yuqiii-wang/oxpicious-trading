"""The Roof/Floor Gaps range-POSITION steps (analysis.analysis_signals.
risks.steps.roof_floor_gap) — each scope security's close-in-range
position over a trailing roof/floor close range -> analysis_signals.risk
rows (risk_type 1 = roof_floor_gap; ONE sub-type RULE PER DAY RANGE,
2026-12-13 user-directed "for Roof/Floor Gaps · range position, also
split to 60d, 120d, 252d and 504d to map Roof/Floor Gaps · slope" — the
single-window `range_position` sub type retired with the split, mapping
the slope family's day ranges 1:1).

THE GAUGE (identical for every window; the RANGE differs; IMPORTED FROM
THE MA-SPREAD PAGE'S ROOF/FLOOR GAPS READ, 2026-12-12): that section
draws, per chosen window, the two gap lines — Gap Low(Wd) = close − the
window's rolling MINIMUM valid close (>= 0, the distance off the floor)
and Gap High(Wd) = close − the window's rolling MAXIMUM valid close
(<= 0, the distance off the roof) — over the code's own rows INCLUDING
today. The risk curve folds the pair into ONE bounded monotone gauge:
the floor gap as a share of the whole range, in PERCENT —

    value = (close − window_min) / (window_max − window_min) × 100
          = gap_low / (gap_low − gap_high) × 100

0 = the close sits on the window floor, 100 = it presses the roof.
The source is analysis.mov_ave_spreads_roof_and_floor_lines (the table
the Gaps read derives its gaps from) at the RULE'S OWN period — the
table stores no whole-window extremes, so this step computes the
rolling min/max off the fetched closes exactly like the read-time gap
CTE does: a ROWS frame of the last ``source_window`` rows including
today, CLAMPED at the series head (min_periods=1). A row exists
wherever the position is DEFINED — a flat window (max = min) has none.
The trailing rank is undefined inside its warm-up head and stays NaN
there (the write boundary turns it into NULL). Shorter windows read
the position inside the recent swing range; longer windows inside the
year / two-year range — mapping the same-window slope gauge's pace
reading onto its range.

THE REGISTRY: ``RANGE_POSITION_STEPS`` maps each config.POSITION_RULES
label to its own step CLASS (built by ``position_step_class`` — one
subclass per day range, carrying ``source_window`` / ``sub_label`` /
``sub_type_code``); the pipeline's STEP_BY_RULE and the rules registry
both derive from the same config tuple, so adding a range is a label
row + one config entry.

Layout per cudf-dtypes: WHOLE-FRAME passes only — one sort_values + two
``grouped_rolling_agg`` min/max passes + the elementwise position
arithmetic + one ``grouped_rolling_rank_pct`` (756 / min 252, imported
from valuation so the pages' percentile reads stay comparable). No host
core, no per-group loop; frame stays proxied end to end and
materializes at the write boundary."""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.df_utils import grouped_rolling_agg, grouped_rolling_rank_pct
from _common.labels import RISK_SUB_TYPE_CODE

from analysis.analysis_signals.risks import config

_EMPTY_OUT = pd.DataFrame(columns=list(config.OUT_COLUMNS))


class RoofFloorGapStep:
    """Computes ONE range-position rule's risk rows (risk_type 1 =
    roof_floor_gap, the rule's own range_position sub type) for one
    sec_type's scope.

    ``source`` — the fetch frame [code, date, close] (full history per
    code; the ma-spread roof/floor lines table's period-window rows,
    fetched at the RULE'S OWN period ``source_window``).
    ``sec_type_code`` — the static.label_dim 'sec_type' code riding
    every output row. Subclasses MarginRiskStep's shape (``source_col``
    / ``type_code`` class attributes; ``build()`` -> OUT_COLUMNS).
    ``sub_label`` / ``sub_type_code`` / ``source_window`` are class
    attributes on each per-window subclass (``position_step_class``
    builds them)."""

    #: the fetch frame's close column the range folds
    source_col = "close"
    #: the static.label_dim 'risk_type' stamp
    type_code = config.TYPE_ROOF_FLOOR_GAP
    #: the family's base period (the class default; each per-window
    #: subclass overrides with its own day range)
    source_window = config.GAP_WINDOW

    def __init__(self, cfg: config.RiskConfig, source: pd.DataFrame,
                 sec_type_code: int) -> None:
        self.cfg = cfg
        self.source = source
        self.sec_type_code = sec_type_code

    def build(self) -> pd.DataFrame:
        """The OUT_COLUMNS-ordered frame [sec_type, code, date,
        risk_type, risk_sub_type, value, pct_rank] — one row per
        (code, date) with a defined range position (pct_rank NaN
        inside the warm-up head)."""
        if self.source.empty:
            return _EMPTY_OUT.copy()
        w = self.source_window
        df = self.source.sort_values(["code", "date"]).reset_index(drop=True)
        # the window's rolling min / max valid close — the same
        # whole-window extremes the ma-spread Gaps read anchors (its
        # ROWS frame clamps at the head: min_periods=1)
        df["_min"] = grouped_rolling_agg(
            df, "code", self.source_col, w, min_periods=1, agg="min")
        df["_max"] = grouped_rolling_agg(
            df, "code", self.source_col, w, min_periods=1, agg="max")
        rng = df["_max"] - df["_min"]
        # the folded position in percent; a flat window (max = min) has
        # no defined position — NaN, and the row is dropped below
        df["value"] = np.where(
            rng > 0.0, (df[self.source_col] - df["_min"]) / rng * 100.0,
            np.nan).astype("float64")
        df["pct_rank"] = grouped_rolling_rank_pct(
            df, "code", "value", self.cfg.window, self.cfg.min_obs)
        # a row exists wherever the LEVEL is defined (a flat window has
        # none); the rank above ran on the full frame, its NaN rows
        # never contributing
        defined = df.loc[df["value"].notna(),
                         ["code", "date", "value", "pct_rank"]].copy()
        defined["sec_type"] = np.int16(self.sec_type_code)
        defined["risk_type"] = np.int16(self.type_code)
        defined["risk_sub_type"] = np.int16(self.sub_type_code)
        return defined[list(config.OUT_COLUMNS)]


def position_step_class(sub_label: str, window_period: int,
                        sub_type_code: int) -> type[RoofFloorGapStep]:
    """One step CLASS per range-position day range — the subclass
    carries the rule's stamps and its source period (a class, never a
    branch: the pipeline's registry maps (risk type, sub type) -> class
    exactly like the slope and margin rules)."""
    cls = type(
        f"RoofFloorGap{window_period}dStep",
        (RoofFloorGapStep,),
        {
            "source_window": window_period,
            "sub_label": sub_label,
            "sub_type_code": sub_type_code,
            "__module__": __name__,
            "__doc__": (f"The {window_period}-day range-position rule's "
                        f"step (sub type {sub_label})."),
        },
    )
    return cls


#: The per-window range-position step classes, derived from
#: config.POSITION_RULES — the same tuple the rules registry builds its
#: position rule documents from, so the two registries cannot drift.
RANGE_POSITION_STEPS: dict[str, type[RoofFloorGapStep]] = {
    label: position_step_class(label, window, RISK_SUB_TYPE_CODE[label])
    for label, window in config.POSITION_RULES
}
