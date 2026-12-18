"""Rise/Fall Asymmetry compute engine (``analysis.analysis_composites``).

Segments each security's close path into alternating zigzag legs (a leg's
pivot is confirmed once the close reverses >= REVERSAL_PCT off the running
extreme), records per-leg SPEED + EXTENT measures
(:data:`~analysis.analysis_composites.config.TABLE_RF_LEGS` +
:data:`~analysis.analysis_composites.config.TABLE_RF_RELIEFS`), and
per-day trailing-window asymmetry gauges
(:data:`~analysis.analysis_composites.config.TABLE_RF_DAILY`). The gauge
set follows the 2026-12-18 speed/extent study — measurement only, no
trading signals:

  SPEED — leg speed (bp/day), direction-split path efficiency (the
  Kaufman-style |displacement|/path the published literature lacks),
  sigma-unit amplitude (|chg| / trailing-252d return std at the pivot),
  time-to-extreme of the adverse extreme (front-loading).
  EXTENT — amplitude ratio, sigma-extent ratio, the pivots' positions
  inside the trailing close range, dwell near the range extremes, the
  days-since-extreme freshness, recovery/retrace ratios of consecutive
  leg pairs, per-side MAE, and the fall's relief structure.

Constants live in :mod:`analysis.analysis_composites.config`.

COMPUTE LAYOUT (the cudf-dtypes contract)

  - WHOLE-FRAME (GPU): the rolling close-range max/min (pivot_pos's
    denominator), the rolling return std (sigma_ext's denominator), the
    dwell flags and their window shares, the sparse-column rolling
    medians (:func:`grouped_rolling_quantile`, NaN-skipping) and the
    own-history percentile ranks (:func:`grouped_rolling_rank_pct`).
  - HOST CORE (one per-group boundary, sanctioned — the zigzag and the
    relief walks are inherently SEQUENTIAL scans; the same shape as
    mov_ave_spread's ``_audit_one``): per code the close/date arrays are
    unwrapped ONCE via ``host_array``, the legs walked segment-by-segment
    (ER/TTE/MAE/reliefs come out of the same walk), and the results are
    written back as full-length host numpy sparse arrays attached to the
    frame per column, plus typed per-column buffers for the small
    legs/reliefs frames. The days-since-extreme walk is host numpy per
    code (rolling argmax has no cuDF form).

CAUSALITY / IMMUTABILITY

  Confirmed legs are immutable under later data (the zigzag is causal),
  so the per-day gauges — trailing windows anchored at each row's own
  date, legs placed at their CONFIRM date — are immutable too.
  Incremental runs APPEND daily rows (insert-only diff write) and
  diff-write the legs/reliefs wholesale per scope (only the provisional
  tail leg churns). ``--force`` purges the scope and rebuilds;
  ``--archive`` key-compares the stored daily keys against the source's
  full history per code and recomputes the missing dates.
"""
from __future__ import annotations

import logging
import math
import time
from typing import Optional

import numpy as np
import pandas as pd

from _common.df_utils import (
    epoch_col_to_dt64,
    grouped_rolling_agg,
    grouped_rolling_quantile,
    grouped_rolling_rank_pct,
    host_array,
)
from _common.labels import (
    RF_LEG_SIDE_CODE,
    RF_RELIEF_STATE_CODE,
    RF_SPEED_STATE_CODE,
    SEC_TYPE_CODE,
)
from _common.db_commons import (
    DEFAULT_COMMIT_CHUNK_ROWS,
    analyze_tables_async,
    chunked_purge_async,
    csv_copy_from_frame_async,
)
from _common.sql_views import render_sql_view

from analysis._common.identity import upsert_analysis_identity
from analysis._common.upsert import diff_write_scope_async

from analysis.analysis_composites.config import (
    ANALYSIS_DESCRIPTION_RF,
    DWELL_BOT_FRAC,
    DWELL_TOP_FRAC,
    DWELL_WINDOWS,
    GAUGE_MIN_ROWS,
    GAUGE_RANK_WINDOW_ROWS,
    GAUGE_WINDOW_ROWS,
    MIN_LEGS_PER_SIDE,
    PIVOT_POS_WINDOW,
    RELIEF_CHOPPY,
    RELIEF_ONE_WAY,
    RELIEF_PCT,
    REVERSAL_PCT,
    SIGMA_MIN_RETURNS,
    SIGMA_WINDOW,
    SPEED_FAST_BAND,
    TABLE_RF_DAILY,
    TABLE_RF_LEGS,
    TABLE_RF_RELIEFS,
)

logger = logging.getLogger("analysis_composites.rise_fall")

# The diff-write / COPY column orders (must match the frames the engine
# builds; the CSV COPY casts to the target's types).
LEGS_COLUMNS: list[str] = [
    "sec_type", "code", "start_date", "side", "end_date", "confirm_date",
    "chg_pct", "days", "speed_bp", "er", "sigma_ext", "tte", "pivot_pos",
    "relief_count", "relief_total_pct", "relief_max_pct", "relief_med_days",
    "relief_early_share", "retracement_frac", "mae_pct",
]
LEGS_DATE_COLS = ("start_date", "end_date", "confirm_date")
LEGS_INT_COLS = ("sec_type", "side", "days", "relief_count")
LEGS_FLOAT_COLS = (
    "chg_pct", "speed_bp", "er", "sigma_ext", "tte", "pivot_pos",
    "relief_total_pct", "relief_max_pct", "relief_med_days",
    "relief_early_share", "retracement_frac", "mae_pct",
)
RELIEFS_COLUMNS: list[str] = [
    "sec_type", "code", "leg_start_date", "side", "start_date", "end_date",
    "size_pct", "days", "first_half",
]
RELIEFS_DATE_COLS = ("leg_start_date", "start_date", "end_date")
RELIEFS_INT_COLS = ("sec_type", "side", "days")
RELIEFS_FLOAT_COLS = ("size_pct",)

DAILY_COLUMNS: list[str] = [
    "sec_type", "code", "date",
    "n_rows", "n_rise_legs", "n_fall_legs",
    "speed_ratio", "dur_ratio",
    "med_rise_speed_bp", "med_fall_speed_bp", "med_rise_days",
    "med_fall_days",
    "er_rise", "er_fall", "er_ratio",
    "sigma_speed_ratio", "tte_rise", "tte_fall",
    "amp_ratio", "sigma_extent_ratio",
    "pivot_pos_rise", "pivot_pos_fall",
    "recovery_ratio", "retrace_ratio",
    "med_mae_rise", "med_mae_fall",
    "dwell_high_60", "dwell_low_60", "dwell_high_252", "dwell_low_252",
    "days_since_high_60", "days_since_low_60",
    "relief_rate", "retracement_frac", "relief_early_share",
    "speed_ratio_pct_rank", "dur_ratio_pct_rank", "er_ratio_pct_rank",
    "sigma_speed_ratio_pct_rank", "amp_ratio_pct_rank",
    "sigma_extent_ratio_pct_rank", "pivot_pos_fall_pct_rank",
    "dwell_low_60_pct_rank", "recovery_ratio_pct_rank",
    "speed_state", "relief_state",
]
# The daily table's INTEGER columns (SMALLINT in the DDL) — float64 in
# the compute frame, rendered as python-int object arrays at the write
# boundary (cudf-dtypes: the CSV text must be integer).
DAILY_INT_COLS = ("sec_type", "n_rows", "n_rise_legs", "n_fall_legs",
                  "days_since_high_60", "days_since_low_60",
                  "speed_state", "relief_state")
# The gauge columns gated by the both-sides leg minimum (design-time).
LEG_GATED_COLS = (
    "speed_ratio", "dur_ratio", "med_rise_speed_bp", "med_fall_speed_bp",
    "med_rise_days", "med_fall_days",
    "er_rise", "er_fall", "er_ratio", "sigma_speed_ratio",
    "tte_rise", "tte_fall",
    "amp_ratio", "sigma_extent_ratio", "pivot_pos_rise", "pivot_pos_fall",
    "recovery_ratio", "retrace_ratio", "med_mae_rise", "med_mae_fall",
    "relief_rate", "retracement_frac", "relief_early_share",
)
# The columns gated by the window-row minimum only.
ROWS_GATED_COLS = ("dwell_high_60", "dwell_low_60", "dwell_high_252",
                   "dwell_low_252")


# --------------------------------------------------------------------------- #
#  Host-core walks (the sanctioned per-group sequential boundary)
# --------------------------------------------------------------------------- #
def _segment_legs(
    close: np.ndarray, theta: float,
) -> list[tuple[int, int, int, Optional[int]]]:
    """Zigzag legs on close. Returns ``(dir, i0, i1, confirm_i)`` per leg;
    ``confirm_i`` is the bar that crossed the +/-theta reversal band (it
    froze the pivot) — ``None`` for the trailing PROVISIONAL leg."""
    n = close.shape[0]
    legs: list[tuple[int, int, int, Optional[int]]] = []
    if n < 3:
        return legs
    direction = 0
    pivot_i = 0
    run_min_px, run_min_i = close[0], 0
    run_max_px, run_max_i = close[0], 0
    for i in range(1, n):
        px = close[i]
        if px < run_min_px:
            run_min_px, run_min_i = px, i
        if px > run_max_px:
            run_max_px, run_max_i = px, i
        flipped = False
        if direction >= 0 and px <= run_max_px * (1.0 - theta):
            legs.append((+1, pivot_i, run_max_i, i))
            pivot_i = run_max_i
            direction = -1
            run_min_px, run_min_i = px, i
            flipped = True
        if not flipped and direction <= 0 and px >= run_min_px * (1.0 + theta):
            legs.append((-1, pivot_i, run_min_i, i))
            pivot_i = run_min_i
            direction = +1
            run_max_px, run_max_i = px, i
    if direction >= 0:
        legs.append((+1, pivot_i, run_max_i, None))
    else:
        legs.append((-1, pivot_i, run_min_i, None))
    return legs


def _walk_reliefs(
    seg: np.ndarray, th: float,
) -> list[tuple[int, int, float, int]]:
    """Relief rallies >= th inside a FALL leg, each CLOSED by a later new
    low. Returns ``(origin_off, peak_off, size, days)`` offsets."""
    out: list[tuple[int, int, float, int]] = []
    if seg.shape[0] < 2:
        return out
    low_px, low_i = seg[0], 0
    peak_px, peak_i = seg[0], 0
    for i in range(1, seg.shape[0]):
        px = seg[i]
        if px > peak_px:
            peak_px, peak_i = px, i
        if px < low_px:
            size = peak_px / low_px - 1.0
            if size >= th:
                out.append((low_i, peak_i, size, peak_i - low_i))
            low_px, low_i = px, i
            peak_px, peak_i = px, i
    return out


def _walk_pullbacks(
    seg: np.ndarray, th: float,
) -> list[tuple[int, int, float, int]]:
    """Pullbacks >= th inside a RISE leg, each closed by a later new high.
    Returns ``(origin_off, trough_off, size, days)``."""
    out: list[tuple[int, int, float, int]] = []
    if seg.shape[0] < 2:
        return out
    hi_px, hi_i = seg[0], 0
    tr_px, tr_i = seg[0], 0
    for i in range(1, seg.shape[0]):
        px = seg[i]
        if px < tr_px:
            tr_px, tr_i = px, i
        if px > hi_px:
            size = hi_px / tr_px - 1.0
            if size >= th:
                out.append((hi_i, tr_i, size, tr_i - hi_i))
            hi_px, hi_i = px, i
            tr_px, tr_i = px, i
    return out


def _leg_measures(seg: np.ndarray, direction: int) -> dict:
    """The per-leg SPEED/EXTENT measures computed off one segment:
    er (path efficiency), tte (adverse-extreme position), mae (max
    adverse excursion magnitude)."""
    if seg.shape[0] < 2:
        return {"er": math.nan, "tte": math.nan, "mae": math.nan}
    disp = abs(float(seg[-1] - seg[0]))
    path = float(np.abs(np.diff(seg)).sum())
    er = disp / path if path > 0 else math.nan
    if direction > 0:
        # adverse ratio: the dip off the RUNNING high (deep end 0..1).
        pk = np.maximum.accumulate(seg)
        ratio = 1.0 - seg / pk
    else:
        # adverse ratio: the bounce off the RUNNING low.
        tr = np.minimum.accumulate(seg)
        ratio = seg / tr - 1.0
    adv_i = int(np.argmax(ratio))
    tte = adv_i / (seg.shape[0] - 1)
    mae = max(float(ratio[adv_i]), 0.0)
    return {"er": er, "tte": float(tte), "mae": mae}


def _days_since_extreme(close: np.ndarray, w: int,
                        side: str) -> np.ndarray:
    """Days since the trailing-w-row close extreme was last touched, per
    row (0 = this row sets a new w-row extreme; latest tie wins). Host
    numpy per code — rolling argmax has no cuDF form."""
    n = close.shape[0]
    out = np.full(n, np.nan)
    if n < w:
        return out
    for i in range(w - 1, n):
        win = close[i - w + 1:i + 1]
        ext = float(win.max()) if side == "high" else float(win.min())
        hits = (win == ext)
        idx = int(len(hits) - 1 - int(np.argmax(hits[::-1])))
        out[i] = idx
    return out


def _classify_speed_arr(ratio: np.ndarray) -> np.ndarray:
    """speed_ratio array -> rf_speed_state codes (NaN preserved). Host
    numpy select — never ``Series.map(callable)``."""
    lo = 1.0 - SPEED_FAST_BAND
    hi = 1.0 + SPEED_FAST_BAND
    return np.where(
        np.isnan(ratio), np.nan,
        np.where(ratio < lo, float(RF_SPEED_STATE_CODE["fall_fast"]),
                 np.where(ratio > hi,
                          float(RF_SPEED_STATE_CODE["rise_fast"]),
                          float(RF_SPEED_STATE_CODE["balanced"]))))


def _classify_relief_arr(retr: np.ndarray) -> np.ndarray:
    """retracement_frac array -> rf_relief_state codes (NaN preserved)."""
    return np.where(
        np.isnan(retr), np.nan,
        np.where(retr < RELIEF_ONE_WAY,
                 float(RF_RELIEF_STATE_CODE["one_way"]),
                 np.where(retr > RELIEF_CHOPPY,
                          float(RF_RELIEF_STATE_CODE["choppy"]),
                          float(RF_RELIEF_STATE_CODE["mild_relief"]))))


def _typed_frame(rows: list[dict], columns: list[str],
                 date_cols: tuple[str, ...], int_cols: tuple[str, ...],
                 float_cols: tuple[str, ...]) -> pd.DataFrame:
    """A small row-dict list -> a TYPED DataFrame (the cudf-dtypes
    object-date poison guard)."""
    n = len(rows)
    buffers: dict[str, np.ndarray] = {}
    for c in columns:
        if c in date_cols:
            buffers[c] = np.full(n, np.datetime64("NaT"), "datetime64[us]")
        elif c in int_cols:
            buffers[c] = np.zeros(n, dtype="int64")
        elif c in float_cols:
            buffers[c] = np.full(n, np.nan)
        else:
            buffers[c] = np.full(n, "", dtype=object)
    for i, r in enumerate(rows):
        for c in columns:
            v = r[c]
            if v is not None:
                buffers[c][i] = v
    return pd.DataFrame(buffers, columns=columns)


# --------------------------------------------------------------------------- #
#  The engine
# --------------------------------------------------------------------------- #
class RiseFallEngine:
    """One sec_type's rise/fall legs + reliefs + daily gauges build.

    Holds the run scope and the two connections; :meth:`run` fetches the
    source closes, walks the legs, rolls the gauges and writes the three
    tables (diff writes; ``force`` purges first)."""

    def __init__(self, conn, read_conn, *, sec_type: str, scope,
                 codes: list[str], force: bool = False,
                 archive: bool = False) -> None:
        self.conn = conn
        self.read_conn = read_conn
        self.sec_type = sec_type
        self.scope = scope
        self.codes = list(codes)
        self.force = force
        self.archive = archive
        self.sec_type_code = int(SEC_TYPE_CODE[sec_type])

    # ------------------------------------------------------------------ #
    async def run(self) -> None:
        t0 = time.time()
        if not self.codes:
            logger.info(f"    -> rise/fall [{self.sec_type}]: empty scope "
                        f"— nothing to do")
            return
        frame = await self._fetch_source()
        if frame.empty:
            logger.info(f"    -> rise/fall [{self.sec_type}]: no source rows "
                        f"for {len(self.codes)} code(s)")
            return
        legs_df, reliefs_df, daily_all = self._compute_frames(frame)
        logger.info(
            f"    -> rise/fall [{self.sec_type}]: {len(legs_df):,} legs, "
            f"{len(reliefs_df):,} reliefs, {len(daily_all):,} daily gauge "
            f"rows computed [{time.time() - t0:.1f}s]")

        if self.force:
            # ---- force: purge the scope, then the conflict-free COPY ----
            n_del = 0
            for table in (TABLE_RF_LEGS, TABLE_RF_RELIEFS, TABLE_RF_DAILY):
                n_del += await chunked_purge_async(
                    self.conn, table,
                    where_sql="sec_type = $1", params=(self.sec_type_code,),
                    key_column="code")
            logger.info(f"    -> force purge: {n_del:,} rows across the "
                        f"3 rise/fall tables (sec_type={self.sec_type})")
            await self._copy_scope(legs_df, LEGS_COLUMNS, TABLE_RF_LEGS,
                                   "rise_fall_legs")
            await self._copy_scope(reliefs_df, RELIEFS_COLUMNS,
                                   TABLE_RF_RELIEFS, "rise_fall_reliefs")
            await self._copy_scope(daily_all, DAILY_COLUMNS, TABLE_RF_DAILY,
                                   "rise_fall_daily")
            await analyze_tables_async(
                self.conn, [TABLE_RF_LEGS, TABLE_RF_RELIEFS, TABLE_RF_DAILY])
        else:
            # ---- incremental / archive: plan + diff writes --------------
            daily_emit = await self._plan_daily_emit(daily_all)
            scope_where = "s.sec_type = $1"
            scope_params: list = [self.sec_type_code]
            if self.scope.is_narrowed:
                # The diff write owns ONLY the run's codes — a narrowed
                # scope must not delete the other codes' rows.
                scope_where += " AND s.code = ANY($2)"
                scope_params.append(sorted(self.codes))
                legs_df = self._filter_codes(legs_df)
                reliefs_df = self._filter_codes(reliefs_df)
            await diff_write_scope_async(
                self.conn, table=TABLE_RF_LEGS, frame=legs_df,
                columns=LEGS_COLUMNS,
                key_cols=("sec_type", "code", "start_date"),
                scope_where_sql=scope_where, scope_params=scope_params,
                label="rise_fall_legs")
            await diff_write_scope_async(
                self.conn, table=TABLE_RF_RELIEFS, frame=reliefs_df,
                columns=RELIEFS_COLUMNS,
                key_cols=("sec_type", "code", "leg_start_date", "start_date"),
                scope_where_sql=scope_where, scope_params=scope_params,
                label="rise_fall_reliefs")
            # Daily rows are immutable (confirmed legs only) — insert-only.
            await diff_write_scope_async(
                self.conn, table=TABLE_RF_DAILY, frame=daily_emit,
                columns=DAILY_COLUMNS,
                key_cols=("sec_type", "code", "date"),
                scope_where_sql="s.sec_type = $1",
                scope_params=[self.sec_type_code],
                label="rise_fall_daily", insert_only=True)

        await upsert_analysis_identity(
            self.conn, name="rise_fall_asymmetry",
            detail_name="rise_fall_daily", summary_name="rise_fall_legs",
            description=ANALYSIS_DESCRIPTION_RF)
        logger.info(f"    -> rise/fall [{self.sec_type}] done "
                    f"[{time.time() - t0:.1f}s]")

    # ------------------------------------------------------------------ #
    async def _fetch_source(self) -> pd.DataFrame:
        """The (code, date, close) source frame for the run scope — full
        close history, sorted (code, date). Close-only: every gauge in
        the composite derives from closes (close-based ranges; the
        intraday variants live in mov_ave_high_low)."""
        view = render_sql_view(
            f"analysis/analysis_composites/rise_fall/{self.sec_type}_source",
            codes=self.codes,
        )
        rows = await self.read_conn.fetch(view.sql, *view.params)
        frame = pd.DataFrame(rows, columns=["code", "date", "close"])
        if frame.empty:
            return frame
        frame["date"] = epoch_col_to_dt64(frame["date"], index=frame.index)
        frame["close"] = frame["close"].astype("float64")
        frame = frame[frame["close"] > 0].reset_index(drop=True)
        return frame

    # ------------------------------------------------------------------ #
    def _compute_frames(self, frame: pd.DataFrame) -> tuple[
            pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        """The full compute: per-code host walks -> legs/reliefs frames;
        whole-frame rolling passes -> the daily gauge frame."""
        n_total = len(frame)

        # Sparse per-leg arrays placed at the CONFIRM position (the leg
        # enters the trailing windows only once confirmed — causal).
        sparse = {
            "rf_up_speed": np.full(n_total, np.nan),
            "rf_dn_speed": np.full(n_total, np.nan),
            "rf_up_days": np.full(n_total, np.nan),
            "rf_dn_days": np.full(n_total, np.nan),
            "rf_up_flag": np.zeros(n_total),
            "rf_dn_flag": np.zeros(n_total),
            "rf_up_chg": np.full(n_total, np.nan),
            "rf_dn_chg": np.full(n_total, np.nan),
            "rf_up_er": np.full(n_total, np.nan),
            "rf_dn_er": np.full(n_total, np.nan),
            "rf_up_sigma": np.full(n_total, np.nan),
            "rf_dn_sigma": np.full(n_total, np.nan),
            "rf_up_tte": np.full(n_total, np.nan),
            "rf_dn_tte": np.full(n_total, np.nan),
            "rf_up_pivot": np.full(n_total, np.nan),
            "rf_dn_pivot": np.full(n_total, np.nan),
            "rf_up_mae": np.full(n_total, np.nan),
            "rf_dn_mae": np.full(n_total, np.nan),
            "rf_dn_relief_cnt": np.full(n_total, np.nan),
            "rf_dn_retr": np.full(n_total, np.nan),
            "rf_dn_relief_early": np.full(n_total, np.nan),
            "rf_recovery": np.full(n_total, np.nan),   # rise-after-fall
            "rf_retrace": np.full(n_total, np.nan),    # fall-after-rise
        }

        leg_rows: list[dict] = []
        relief_rows: list[dict] = []
        offset = 0
        prev_leg = None   # (code, side, chg) of the previous leg walked
        for code, g in frame.groupby("code", sort=False):
            close = host_array(g["close"].to_numpy(dtype="float64"))
            dates = host_array(g["date"].to_numpy())
            n = close.shape[0]
            if n < 2:
                offset += n
                prev_leg = None
                continue
            for d, i0, i1, conf_i in _segment_legs(close, REVERSAL_PCT):
                days = i1 - i0
                if days < 1:
                    continue
                chg = float(close[i1] / close[i0] - 1.0)
                if not math.isfinite(chg) or chg == 0.0:
                    prev_leg = None
                    continue
                seg = close[i0:i1 + 1]
                side = (RF_LEG_SIDE_CODE["rise"] if d > 0
                        else RF_LEG_SIDE_CODE["fall"])
                lm = _leg_measures(seg, d)
                if d > 0:
                    rels = _walk_pullbacks(seg, RELIEF_PCT)
                else:
                    rels = _walk_reliefs(seg, RELIEF_PCT)
                sizes = [s for _, _, s, _ in rels]
                rel_days = [float(dd) for _, _, _, dd in rels]
                early = sum(1 for lo, _, _, _ in rels if lo / days < 0.5)
                leg_start = np.datetime64(dates[i0], "us")
                leg_end = np.datetime64(dates[i1], "us")
                conf = (np.datetime64(dates[conf_i], "us")
                        if conf_i is not None else None)

                # pivot_pos: the pivot close's position in the trailing
                # PIVOT_POS_WINDOW-row close range ENDING at the pivot
                # (causal — the window closes at i1).
                lo0 = max(0, i1 - PIVOT_POS_WINDOW + 1)
                win = close[lo0:i1 + 1]
                wmax, wmin = float(win.max()), float(win.min())
                pivot_pos = ((close[i1] - wmin) / (wmax - wmin)
                             if wmax > wmin else math.nan)

                # sigma_ext: the trailing SIGMA_WINDOW-row return std
                # ending at the pivot (local, time-varying).
                ret0 = max(1, i1 - SIGMA_WINDOW + 1)
                r = close[ret0:i1 + 1]
                rets = np.diff(r) / r[:-1]
                sigma = (float(np.std(rets, ddof=1)) * 100.0
                         if rets.size >= SIGMA_MIN_RETURNS else math.nan)
                sigma_ext = (abs(chg) * 100.0 / sigma
                             if sigma and sigma > 0 and
                             math.isfinite(sigma) else math.nan)

                leg_rows.append({
                    "sec_type": self.sec_type_code,
                    "code": str(code),
                    "start_date": leg_start,
                    "side": side,
                    "end_date": leg_end,
                    "confirm_date": conf,
                    "chg_pct": round(chg * 100.0, 4),
                    "days": int(days),
                    "speed_bp": round(chg * 1e4 / days, 4),
                    "er": (round(lm["er"], 4)
                           if math.isfinite(lm["er"]) else None),
                    "sigma_ext": (round(sigma_ext, 4)
                                  if math.isfinite(sigma_ext) else None),
                    "tte": (round(lm["tte"], 4)
                            if math.isfinite(lm["tte"]) else None),
                    "pivot_pos": (round(pivot_pos, 4)
                                  if math.isfinite(pivot_pos) else None),
                    "relief_count": len(rels),
                    "relief_total_pct": round(sum(sizes) * 100.0, 4),
                    "relief_max_pct": (round(max(sizes) * 100.0, 4)
                                       if sizes else None),
                    "relief_med_days": (round(float(np.median(rel_days)), 2)
                                        if rel_days else None),
                    "relief_early_share": (round(early / len(rels), 4)
                                           if rels else None),
                    "retracement_frac": round(sum(sizes) / abs(chg), 4),
                    "mae_pct": round(lm["mae"] * 100.0, 4),
                })

                # GAUGE PLACEMENT: at the CONFIRM position (causal).
                if conf_i is not None:
                    p = offset + conf_i
                    col_up = d > 0
                    if col_up:
                        sparse["rf_up_speed"][p] = chg * 1e4 / days
                        sparse["rf_up_days"][p] = float(days)
                        sparse["rf_up_flag"][p] = 1.0
                        sparse["rf_up_chg"][p] = chg * 100.0
                        sparse["rf_up_er"][p] = lm["er"]
                        sparse["rf_up_sigma"][p] = sigma_ext
                        sparse["rf_up_tte"][p] = lm["tte"]
                        sparse["rf_up_pivot"][p] = pivot_pos
                        sparse["rf_up_mae"][p] = lm["mae"] * 100.0
                        # recovery pair: this rise vs the PRIOR fall.
                        if prev_leg is not None and prev_leg[1] == 1 \
                                and prev_leg[2]:
                            sparse["rf_recovery"][p] = \
                                (chg * 100.0) / abs(prev_leg[2])
                    else:
                        sparse["rf_dn_speed"][p] = abs(chg * 1e4 / days)
                        sparse["rf_dn_days"][p] = float(days)
                        sparse["rf_dn_flag"][p] = 1.0
                        sparse["rf_dn_chg"][p] = chg * 100.0
                        sparse["rf_dn_er"][p] = lm["er"]
                        sparse["rf_dn_sigma"][p] = sigma_ext
                        sparse["rf_dn_tte"][p] = lm["tte"]
                        sparse["rf_dn_pivot"][p] = pivot_pos
                        sparse["rf_dn_mae"][p] = lm["mae"] * 100.0
                        sparse["rf_dn_relief_cnt"][p] = float(len(rels))
                        sparse["rf_dn_retr"][p] = sum(sizes) / abs(chg)
                        sparse["rf_dn_relief_early"][p] = float(early)
                        # retrace pair: this fall vs the PRIOR rise.
                        if prev_leg is not None and prev_leg[1] == 0 \
                                and prev_leg[2]:
                            sparse["rf_retrace"][p] = \
                                abs(chg * 100.0) / prev_leg[2]
                    prev_leg = (str(code), side, chg * 100.0)
                else:
                    prev_leg = (str(code), side, chg * 100.0)
                for lo, hi, size, dd in rels:
                    relief_rows.append({
                        "sec_type": self.sec_type_code,
                        "code": str(code),
                        "leg_start_date": leg_start,
                        "side": side,
                        "start_date": np.datetime64(dates[i0 + lo], "us"),
                        "end_date": np.datetime64(dates[i0 + hi], "us"),
                        "size_pct": round(size * 100.0, 4),
                        "days": int(dd),
                        "first_half": bool(lo / days < 0.5),
                    })
            prev_leg = None   # pairs never cross codes
            offset += n

        legs_df = _typed_frame(leg_rows, LEGS_COLUMNS, LEGS_DATE_COLS,
                               LEGS_INT_COLS, LEGS_FLOAT_COLS)
        reliefs_df = _typed_frame(relief_rows, RELIEFS_COLUMNS,
                                  RELIEFS_DATE_COLS, RELIEFS_INT_COLS,
                                  RELIEFS_FLOAT_COLS)

        # ---- whole-frame rolling passes ----------------------------------
        for name, arr in sparse.items():
            frame[name] = arr

        W = GAUGE_WINDOW_ROWS
        # Rolling close-range max/min behind pivot_pos / the dwell flags
        # (close-based; causal windows ending at each row). Validity flags
        # keep the dwell denominators null-free (the range is undefined on
        # flat windows / short histories — those days count in neither the
        # numerator nor the denominator).
        roll_max_60 = grouped_rolling_agg(frame, "code", "close",
                                          DWELL_WINDOWS[0], min_periods=1,
                                          agg="max", sort=False)
        roll_min_60 = grouped_rolling_agg(frame, "code", "close",
                                          DWELL_WINDOWS[0], min_periods=1,
                                          agg="min", sort=False)
        roll_max_252 = grouped_rolling_agg(frame, "code", "close",
                                           DWELL_WINDOWS[1], min_periods=1,
                                           agg="max", sort=False)
        roll_min_252 = grouped_rolling_agg(frame, "code", "close",
                                           DWELL_WINDOWS[1], min_periods=1,
                                           agg="min", sort=False)
        rp60 = (frame["close"] - roll_min_60) / (roll_max_60 - roll_min_60)
        rp252 = (frame["close"] - roll_min_252) / (roll_max_252 - roll_min_252)
        frame["_rp60"] = rp60
        frame["_rp252"] = rp252
        frame["_v60"] = rp60.notna().astype("float64")
        frame["_v252"] = rp252.notna().astype("float64")
        frame["_dh60"] = (rp60.fillna(-1.0) > DWELL_TOP_FRAC).astype("float64")
        frame["_dl60"] = ((rp60.fillna(2.0) > 0) &
                          (rp60.fillna(2.0) < DWELL_BOT_FRAC)).astype("float64")
        frame["_dh252"] = (rp252.fillna(-1.0) > DWELL_TOP_FRAC).astype(
            "float64")
        frame["_dl252"] = ((rp252.fillna(2.0) > 0) &
                           (rp252.fillna(2.0) < DWELL_BOT_FRAC)).astype(
            "float64")

        flag_cols = ["_dh60", "_dl60", "_dh252", "_dl252", "_v60", "_v252",
                     "rf_up_flag", "rf_dn_flag", "rf_dn_relief_cnt",
                     "rf_dn_retr", "rf_dn_relief_early"]
        sums = {
            c: grouped_rolling_agg(frame, "code", c, W, min_periods=1,
                                   agg="sum", sort=False)
            for c in flag_cols
        }
        med_cols = [
            "rf_up_speed", "rf_dn_speed", "rf_up_days", "rf_dn_days",
            "rf_up_er", "rf_dn_er", "rf_up_sigma", "rf_dn_sigma",
            "rf_up_tte", "rf_dn_tte", "rf_up_pivot", "rf_dn_pivot",
            "rf_up_mae", "rf_dn_mae", "rf_up_chg", "rf_dn_chg",
            "rf_recovery", "rf_retrace",
        ]
        med = {
            c: grouped_rolling_quantile(frame, "code", c, W, 1, 0.5)
            for c in med_cols
        }

        # ---- HOST ASSEMBLY (null-free by construction) -------------------
        # cudf division-by-zero and shift edges surface as NULLS, not NaN —
        # unwrapped here once (na_value=np.nan) and every ratio/gate runs
        # as host numpy, so the gauge frame the rank kernels and the CSV
        # writer see is plain float64 end to end.
        def _h(s) -> np.ndarray:
            return host_array(s.to_numpy(dtype="float64", na_value=np.nan))

        hs = {c: _h(sums[c]) for c in flag_cols}
        hm = {c: _h(med[c]) for c in med_cols}
        n_rows_arr = hs["rf_up_flag"].shape[0]

        def _div(a: np.ndarray, b: np.ndarray) -> np.ndarray:
            with np.errstate(divide="ignore", invalid="ignore"):
                r = a / b
            r[~np.isfinite(r)] = np.nan
            return r

        def _gate(arr: np.ndarray, ok: np.ndarray) -> np.ndarray:
            return np.where(ok, arr, np.nan)

        n_rise = hs["rf_up_flag"]
        n_fall = hs["rf_dn_flag"]
        relief_total = hs["rf_dn_relief_cnt"]
        leg_ok = (n_rise >= float(MIN_LEGS_PER_SIDE)) & \
                 (n_fall >= float(MIN_LEGS_PER_SIDE))
        # The window's day count = the 60d range's valid-day rolling sum
        # (both dwell windows are NULL-padded identically before the
        # window fills, so the 60d validity count is the evidence count).
        cnt = np.where(hs["_v60"] > 0, hs["_v60"], 0.0)
        rows_ok = cnt >= float(GAUGE_MIN_ROWS)
        leg_gates = leg_ok & rows_ok

        er_ratio = _div(hm["rf_up_er"], hm["rf_dn_er"])
        amp_ratio = _div(np.abs(hm["rf_up_chg"]), np.abs(hm["rf_dn_chg"]))
        sigma_speed = _div(hm["rf_up_sigma"], hm["rf_dn_sigma"])
        sigma_extent = sigma_speed   # same medians, the extent reading

        # days-since extremes: host per code (rolling argmax has no cuDF
        # form) — filled BEFORE the gauge frame is materialized (the ctor
        # holds the ndarray references).
        dsh_arr = np.full(n_rows_arr, np.nan)
        dsl_arr = np.full(n_rows_arr, np.nan)
        closes = host_array(frame["close"].to_numpy(dtype="float64"))
        codes_arr = host_array(frame["code"].to_numpy())
        w0 = DWELL_WINDOWS[0]
        change_idx = np.flatnonzero(codes_arr[1:] != codes_arr[:-1]) + 1
        starts = np.concatenate(([0], change_idx))
        ends = np.concatenate((change_idx, [codes_arr.shape[0]]))
        for s, e in zip(starts, ends):
            seg_c = closes[s:e]
            if seg_c.shape[0] < w0:
                continue
            dsh_arr[s:e] = _days_since_extreme(seg_c, w0, "high")
            dsl_arr[s:e] = _days_since_extreme(seg_c, w0, "low")

        dwells = {
            "dwell_high_60": _gate(_div(hs["_dh60"], cnt), rows_ok),
            "dwell_low_60": _gate(_div(hs["_dl60"], cnt), rows_ok),
            "dwell_high_252": _gate(_div(hs["_dh252"], cnt), rows_ok),
            "dwell_low_252": _gate(_div(hs["_dl252"], cnt), rows_ok),
        }

        data = {
            "sec_type": np.full(n_rows_arr, self.sec_type_code, "int64"),
            "code": host_array(frame["code"].to_numpy()),
            "date": host_array(frame["date"].to_numpy()),
            "n_rows": cnt,
            "n_rise_legs": n_rise,
            "n_fall_legs": n_fall,
            "speed_ratio": _gate(_div(hm["rf_up_speed"], hm["rf_dn_speed"]),
                                 leg_gates),
            "dur_ratio": _gate(_div(hm["rf_dn_days"], hm["rf_up_days"]),
                               leg_gates),
            "med_rise_speed_bp": _gate(hm["rf_up_speed"], leg_gates),
            "med_fall_speed_bp": _gate(hm["rf_dn_speed"], leg_gates),
            "med_rise_days": _gate(hm["rf_up_days"], leg_gates),
            "med_fall_days": _gate(hm["rf_dn_days"], leg_gates),
            "er_rise": _gate(hm["rf_up_er"], leg_gates),
            "er_fall": _gate(hm["rf_dn_er"], leg_gates),
            "er_ratio": _gate(er_ratio, leg_gates),
            "sigma_speed_ratio": _gate(sigma_speed, leg_gates),
            "tte_rise": _gate(hm["rf_up_tte"], leg_gates),
            "tte_fall": _gate(hm["rf_dn_tte"], leg_gates),
            "amp_ratio": _gate(amp_ratio, leg_gates),
            "sigma_extent_ratio": _gate(sigma_extent, leg_gates),
            "pivot_pos_rise": _gate(hm["rf_up_pivot"], leg_gates),
            "pivot_pos_fall": _gate(hm["rf_dn_pivot"], leg_gates),
            "recovery_ratio": _gate(hm["rf_recovery"], leg_gates),
            "retrace_ratio": _gate(hm["rf_retrace"], leg_gates),
            "med_mae_rise": _gate(hm["rf_up_mae"], leg_gates),
            "med_mae_fall": _gate(hm["rf_dn_mae"], leg_gates),
            **dwells,
            "days_since_high_60": dsh_arr,
            "days_since_low_60": dsl_arr,
            "relief_rate": _gate(_div(relief_total, n_fall), leg_gates),
            "retracement_frac": _gate(_div(hs["rf_dn_retr"], n_fall),
                                      leg_gates),
            "relief_early_share": _gate(
                _div(hs["rf_dn_relief_early"], relief_total), leg_gates),
        }
        real_pd = getattr(pd, "_fsproxy_slow", pd)
        out = real_pd.DataFrame(data)
        out.reset_index(drop=True, inplace=True)

        # ---- own-history percentile ranks (trailing 1260 rows; the
        # disk-cached kernel reads the null-free host frame) --------------
        for c in ("speed_ratio", "dur_ratio", "er_ratio", "sigma_speed_ratio",
                  "amp_ratio", "sigma_extent_ratio", "pivot_pos_fall",
                  "dwell_low_60", "recovery_ratio"):
            out[f"{c}_pct_rank"] = host_array(grouped_rolling_rank_pct(
                out, "code", c, GAUGE_RANK_WINDOW_ROWS,
                GAUGE_WINDOW_ROWS).to_numpy(dtype="float64",
                                            na_value=np.nan))

        # ---- write-time classifications (host numpy select) --------------
        out["speed_state"] = _classify_speed_arr(
            host_array(out["speed_ratio"].to_numpy(dtype="float64")))
        out["relief_state"] = _classify_relief_arr(
            host_array(out["retracement_frac"].to_numpy(dtype="float64")))
        out = out[DAILY_COLUMNS]
        self._render_int_columns(out, DAILY_INT_COLS)
        return legs_df, reliefs_df, out

    # ------------------------------------------------------------------ #
    async def _plan_daily_emit(self, daily_all: pd.DataFrame) -> pd.DataFrame:
        """Which computed daily rows this run WRITES.

        incremental: per code the rows strictly past the stored frontier
        (a code with no stored rows emits its whole gated history).
        archive: the FULL per-(code, date) key anti-join against the
        table — every missing row anywhere in history."""
        daily = daily_all[daily_all["n_rows"] >= GAUGE_MIN_ROWS]
        if daily.empty or self.force:
            return daily
        stored_rows = await self.conn.fetch(
            f"SELECT code, date FROM {TABLE_RF_DAILY} WHERE sec_type = $1",
            self.sec_type_code)
        if not stored_rows:
            return daily
        if self.archive:
            stored = pd.DataFrame(stored_rows, columns=["code", "date"])
            stored["code"] = stored["code"].astype(str)
            stored["date"] = epoch_col_to_dt64(stored["date"],
                                               index=stored.index)
            merged = daily.merge(stored.drop_duplicates(),
                                 on=["code", "date"], how="left",
                                 indicator=True)
            return merged[merged["_merge"] == "left_only"][
                DAILY_COLUMNS].reset_index(drop=True)
        frontier: dict[str, object] = {
            str(r["code"]): r["date"] for r in stored_rows}
        fmap = daily["code"].map(frontier)
        emit = fmap.isna() | (daily["date"] > fmap)
        return daily[emit].reset_index(drop=True)

    # ------------------------------------------------------------------ #
    def _filter_codes(self, df: pd.DataFrame) -> pd.DataFrame:
        return df[df["code"].isin(set(self.codes))].reset_index(drop=True)

    # ------------------------------------------------------------------ #
    @staticmethod
    def _render_int_columns(frame: pd.DataFrame,
                            cols: tuple[str, ...]) -> None:
        """Render the INTEGER-target columns as host object arrays of
        python ints / None (the CSV COPY's text must be integer)."""
        for c in cols:
            arr = host_array(frame[c].to_numpy(dtype="float64"))
            obj = np.full(arr.shape[0], None, dtype=object)
            mask = ~np.isnan(arr)
            obj[mask] = arr[mask].astype(np.int64)
            frame[c] = obj

    # ------------------------------------------------------------------ #
    async def _copy_scope(self, df: pd.DataFrame, columns: list[str],
                          table: str, label: str) -> None:
        """Force-mode conflict-free CSV COPY in commit-chunk slices."""
        if df.empty:
            logger.info(f"    -> {label}: nothing to COPY (empty)")
            return
        total = 0
        for lo in range(0, len(df), DEFAULT_COMMIT_CHUNK_ROWS):
            total += await csv_copy_from_frame_async(
                self.conn, table, df.iloc[lo:lo + DEFAULT_COMMIT_CHUNK_ROWS],
                columns=columns)
        logger.info(f"    -> {label}: COPY {total:,} rows")
