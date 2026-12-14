"""interpolate.py — member-level interpolation of the margin history frames.

The SRC margin tables (stats.{stock,etf}_liquidity_margin) carry holes:
the exchange margin CSVs land T+1 and repair late, so every analysis
build sees NULL / 0 rz_* rows for dates the source only fills later —
and the incremental missing-date detector never revisits a date whose
rows already exist. This module is the ANALYSIS-layer smoothing pass
(the SRC tables are never touched): each code's rz_balance / rz_buy
series is interpolated across its invalid (<= 0 / NULL) runs BEFORE any
aggregation or slope computation, so the industry SUM / index
weighted-average curves, the *_norm member averages and the
margin_changes episodes no longer dip to 0 or break at build-time holes.

Rules per (code, value column):
  - invalid = rz_* is NULL or <= 0 (the pipeline-wide convention — a
    0 balance is treated as missing data, never a genuine zero-margin day);
  - INTERIOR run (valid rows on both sides): linear interpolation
    between the bracketing valid values when the anchor distance is
    <= MAX_INTERP_SPAN rows — the study (2026-12-12,
    temp_scripts/margin_interp_study*.py) shows universe members'
    interior gaps are median 3 rows / p90 5;
  - TRAILING run (from the last valid row to the frame end — the
    not-yet-published newest dates): hold the last valid value forward
    for up to MAX_TRAILING_FILL_ROWS rows (the balance is a level that
    persists; a pending CSV does not zero it). Beyond the bound the
    rows stay invalid (a real exit stays a real exit);
  - LEADING run (before a code's first valid row): never filled —
    no invented history.

Layout (cudf-dtypes): the frame stays GPU-side through the sort +
factorize; the per-code positional interpolation is ONE sanctioned
host-numpy core (segmented maximum.accumulate anchors + positional
gathers — no cuDF-native grouped ffill/bfill exists), unwrapped once
via ``host_array`` and written back through the NORMAL DataFrame ctor
with the untouched proxied identity columns riding along (the
run_industry_tech_stats history-construction pattern; numeric host
arrays convert through the ctor fast path).
"""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from _common.df_utils import host_array, safe_columns

logger = logging.getLogger(__name__)

# Max anchor DISTANCE (in rows within a code) an interior invalid run may
# span to be bridged by linear interpolation (anchor distance 10 fills
# up to 9 rows between the brackets). See the module docstring study.
MAX_INTERP_SPAN = 10

# Max rows a TRAILING invalid run is held forward from the last valid
# value (covers the T+1/T+2 CSV publication lag; beyond it the run stays
# invalid — a real exit, not a pending publication).
MAX_TRAILING_FILL_ROWS = 5


class MarginHistoryInterpolator:
    """Interpolate a margin history frame's rz_balance / rz_buy across
    their invalid (<= 0 / NULL) runs, per code.

    Args:
        max_span: max anchor distance (rows) an interior run may span
            (see MAX_INTERP_SPAN).
        max_trailing: max rows a trailing run is held forward (see
            MAX_TRAILING_FILL_ROWS).
    """

    def __init__(
        self,
        max_span: int = MAX_INTERP_SPAN,
        max_trailing: int = MAX_TRAILING_FILL_ROWS,
    ) -> None:
        self.max_span = max_span
        self.max_trailing = max_trailing

    def run(self, history: pd.DataFrame) -> pd.DataFrame:
        """Return ``history`` with the two rz_* columns interpolated.

        Input: DataFrame[code, date, rz_balance, rz_buy] (fetch shape;
        sorted or not — the sort happens here). Output: same columns,
        same row count, rz_balance / rz_buy replaced; everything else
        rides through untouched. Empty frames pass through as-is.
        """
        if history.empty:
            return history

        work = history.sort_values(["code", "date"]).reset_index(drop=True)
        # Contiguous segment ids (first-appearance order on a
        # code-sorted frame == code order) + per-segment start offsets —
        # both cuDF-native (2026-12-12 probe, temp_scripts/
        # probe_interp_layout.py), then ONE host unwrap.
        seg_np = np.asarray(
            host_array(pd.factorize(work["code"])[0]), dtype="int64"
        )
        n_rows = len(work)
        boundaries = np.flatnonzero(np.diff(seg_np) != 0) + 1
        starts = np.concatenate(([0], boundaries))
        sizes = np.diff(np.append(starts, n_rows))
        seg_start = np.repeat(starts, sizes)

        # ---- ONE host core: per-column positional interpolation --------
        # Documented boundary (module docstring): segmented accumulations
        # + positional gathers, plain numpy over the unwrapped value
        # arrays.
        cols = set(safe_columns(work))
        out_cols: dict[str, np.ndarray] = {}
        n_healed: dict[str, int] = {}
        for col in ("rz_balance", "rz_buy"):
            if col not in cols:
                continue
            x = np.asarray(host_array(work[col]), dtype="float64").copy()
            healed = self._interpolate_column(x, seg_np, seg_start)
            out_cols[col] = x
            n_healed[col] = healed

        # ---- Write back: ctor with the untouched proxied identity
        # columns + the numeric host arrays (numeric host arrays convert
        # through the ctor fast path — the run_industry_tech_stats
        # history-construction pattern). ---------------------------------
        data: dict[str, pd.Series | np.ndarray] = {}
        for name in safe_columns(work):
            data[name] = out_cols.get(name, work[name])
        out = pd.DataFrame(data)
        n_invalid_bal = int(
            (~(np.asarray(out_cols["rz_balance"]) > 0)).sum()
        )
        logger.info(
            f"        -> interpolated: bridged {n_healed.get('rz_balance', 0):,} "
            f"rz_balance + {n_healed.get('rz_buy', 0):,} rz_buy rows "
            f"(still invalid: {n_invalid_bal:,})"
        )
        return out

    def _interpolate_column(
        self,
        x: np.ndarray,
        seg: np.ndarray,
        seg_start: np.ndarray,
    ) -> int:
        """Interpolate ``x`` in place (one value column, one core).

        Args:
            x: raw host float64 array (sorted frame order) — MODIFIED
                in place with the bridged values.
            seg: int64 contiguous segment id per row (0..S-1).
            seg_start: int64 per-row first-row index of the row's segment.

        Returns:
            Number of invalid rows filled.
        """
        n_rows = len(x)
        if n_rows == 0:
            return 0
        valid = x > 0  # NaN > 0 is False — NULL/0/negative all invalid
        if not valid.any():
            return 0

        # prev/next valid anchor per row via segmented maximum.accumulate:
        # valid rows key their global index offset by seg * K (K > n_rows
        # keeps every segment's keys strictly above the previous
        # segment's); invalid rows key -1. The running max then carries
        # the closest valid key within the SAME segment (earlier segments
        # can never win), and subtracting seg * K recovers the anchor
        # index — negative iff no same-segment anchor exists yet.
        step = np.arange(n_rows, dtype="int64")
        k = np.int64(n_rows + 1)
        keyed_prev = np.where(valid, step + seg * k, -1)
        prev_g = np.maximum.accumulate(keyed_prev) - seg * k
        has_prev = prev_g >= 0

        # Next anchor: accumulate from the right over reversed segments
        # (rev_seg keeps ids contiguous), keying the mirrored index.
        rev_seg = (seg.max() if seg.size else 0) - seg
        keyed_next = np.where(valid, (n_rows - 1 - step) + rev_seg * k, -1)
        next_key = np.maximum.accumulate(keyed_next[::-1])[::-1]
        next_rev = next_key - rev_seg * k
        has_next = next_key >= rev_seg * k
        next_g = (n_rows - 1) - next_rev

        pos = step - seg_start
        prev_pos = prev_g - seg_start
        next_pos = next_g - seg_start

        # Gather the anchor values (both gathers are masked by the
        # has-anchor flags; the clips only keep the gather indices in
        # bounds for the masked-out rows — a no-anchor row's recovered
        # index can be negative OR past the frame end).
        prev_val = np.where(
            has_prev, x[np.clip(prev_g, 0, n_rows - 1)], np.nan
        )
        next_val = np.where(
            has_next, x[np.clip(next_g, 0, n_rows - 1)], np.nan
        )

        interior = (
            (~valid) & has_prev & has_next
            & ((next_pos - prev_pos) <= self.max_span)
        )
        frac = (pos - prev_pos) / np.maximum(next_pos - prev_pos, 1)
        lin = prev_val + (next_val - prev_val) * frac
        x[:] = np.where(interior, lin, x)

        # Trailing hold: invalid, anchored left, no right anchor, within
        # the hold bound.
        trailing = (
            (~valid) & has_prev & (~has_next)
            & ((pos - prev_pos) <= self.max_trailing)
        )
        x[:] = np.where(trailing, prev_val, x)

        return int((interior | trailing).sum())
