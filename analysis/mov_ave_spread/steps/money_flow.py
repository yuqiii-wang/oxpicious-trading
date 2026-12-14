"""Internal money_flow step for analysis.mov_ave_spread.

The four volume-weighted money-flow indicators behind the Short-Term Movs
signals page's money-flow families (vwap / mfi / cmf / ad), one row per
source (sec_type, code, date) in analysis.mov_ave_money_flow:

  VWAP     rolling 20 / 60-row + month-anchored volume-weighted average
           price, with the 20-row volume-weighted sigma band and the
           close's extension in sigma
  MFI      the Money Flow Index (6 / 10 / 14 / 20 rows)
  CMF      the Chaikin Money Flow (10 / 20 / 50 rows)
  A/D      the day's money flow volume (the Accumulation/Distribution
           line's increment) + the Chaikin oscillator (EMA3 - EMA10 of
           the line)

Source: the SAME source DataFrame already loaded by the parent
mov_ave_spread.fetch_source_data — the close, the published high / low
and the house volume = trading_amount (成交额, yuan); no second DB
round-trip. Formulas and the OHLCV-input mode are documented on the
table's DDL (database/sql/analysis/mov_ave_spreads/
mov_ave_money_flow.sql) and in config/money_flow.py.

WINDOWS ARE COUNTED IN VALID ROWS. Each indicator is computed on the
sub-frame of rows that carry ITS inputs — the "flow rows" (turnover +
close: VWAP / MFI) and the "range rows" (turnover + published high/low:
CMF / A-D) — and scattered back to the full frame by index label: a row
without the inputs is NULL in that indicator and simply does not take
part in any window (a strict last-N-calendar-rows rule would NULL the N
rows after every suspended day / unrecorded turnover — 10.3% of all ETF
rows for the 20-row windows).

COMPUTE LAYOUT (cudf-dtypes): whole-frame GPU ops end to end —
elementwise where-chains for the per-row building blocks, the shared
``grouped_rolling_agg`` / ``grouped_diff`` helpers and grouped cumsums
for the windows, ``compute_emas`` (NaN-free by construction on the range
sub-frame, so it takes the kernel path) for the oscillator. The only
host transfers are the log counts (``host_array`` of the int16 input
mode), the chunk boundaries (the code column, once) and the write
boundary (``null_if_overflow_counted`` + ``sanitize_for_db_insert``).

VRAM-FIT CHUNKING (the vram-chunking skill): the working set is LINEAR
in the row count (the block's columns + the two valid-row sub-frames
live together), so the block is sized from FREE VRAM at run time and cut
at CODE boundaries — a chunk never splits a (sec_type, code) group and
every op is per-group, so the chunked pass is output-identical to the
unchunked one; a MemoryError halves the chunk and retries from the same
offset; the parts concat once.

Incremental mode (``force=False``): only identity dates the table lacks
are (re)computed and inserted (the TableStep template — default bound
the newest INCREMENTAL_RECENT_DATES dates; ``--backfill`` converges the
whole history, which is also how the table's first fill runs). Force
mode purges the scope first. The A/D LINE itself is not stored (its
level depends on the history anchor) — only its daily increment and the
anchor-free oscillator.
"""
from __future__ import annotations

import gc

import numpy as np
import pandas as pd
from pydantic import BaseModel

from _common.df_utils import (
    compute_emas,
    grouped_diff,
    grouped_rolling_agg,
    host_array,
    host_dtypes,
    safe_columns,
)
from _common.df_utils._thresholds import (
    VRAM_USAGE_CAP,
    estimate_df_memory_bytes,
)
from analysis._common import sanitize_for_db_insert
from analysis.mov_ave_spread._common import (
    TableStep,
    null_if_overflow_counted,
)
from analysis.mov_ave_spread.config import (
    MONEY_FLOW_AD_OSC_FAST,
    MONEY_FLOW_AD_OSC_SLOW,
    MONEY_FLOW_AMOUNT_MAX_ABS,
    MONEY_FLOW_ANALYSIS_NAME,
    MONEY_FLOW_CMF_WINDOWS,
    MONEY_FLOW_COLUMNS,
    MONEY_FLOW_DESCRIPTION,
    MONEY_FLOW_INPUT_MODE,
    MONEY_FLOW_MFI_WINDOWS,
    MONEY_FLOW_PRICE_MAX_ABS,
    MONEY_FLOW_TABLE,
    MONEY_FLOW_VWAP_COLUMNS,
    MONEY_FLOW_VWAP_SD_WINDOW,
    MONEY_FLOW_VWAP_ROLLING_WINDOWS,
    NUMERIC_MAX_ABS,
)

import logging
logger = logging.getLogger(__name__)

# The frame columns the computation reads off the parent's source frame.
_MONEY_FLOW_SOURCE_COLS = ("sec_type", "code", "date", "price", "low",
                           "high", "trading_amount", "is_ohl_estimated")

# The float input columns (a fully-NULL source column arrives as OBJECT
# dtype — the fetch's macro-scope note — and is coerced once here).
_FLOAT_INPUT_COLS = ("price", "low", "high", "trading_amount")

# Output columns by block — VWAP + MFI ride the flow rows, CMF + the A/D
# oscillator the range rows (ad_mfv is stamped on every row).
_VWAP_OUT_COLS = (tuple(f"vwap_{w}" for w in MONEY_FLOW_VWAP_ROLLING_WINDOWS)
                  + MONEY_FLOW_VWAP_COLUMNS[2:])
_MFI_OUT_COLS = tuple(f"mfi_{w}" for w in MONEY_FLOW_MFI_WINDOWS)
_CMF_OUT_COLS = tuple(f"cmf_{w}" for w in MONEY_FLOW_CMF_WINDOWS)

# Every indicator column (the float payload of the table, block order).
_MONEY_FLOW_INDICATOR_COLS = (
    _VWAP_OUT_COLS + _MFI_OUT_COLS + ("ad_mfv",) + _CMF_OUT_COLS + ("ad_osc",)
)

# Per-column overflow-guard bound (the CREATE TABLE precisions); every
# indicator column not listed is NUMERIC(10,6) — the shared default.
_MONEY_FLOW_WIDE_BOUNDS = {
    "vwap_20": MONEY_FLOW_PRICE_MAX_ABS,
    "vwap_60": MONEY_FLOW_PRICE_MAX_ABS,
    "vwap_month": MONEY_FLOW_PRICE_MAX_ABS,
    "vwap_20_sd": MONEY_FLOW_PRICE_MAX_ABS,
    "ad_mfv": MONEY_FLOW_AMOUNT_MAX_ABS,
    "ad_osc": MONEY_FLOW_AMOUNT_MAX_ABS,
}

# The frame the step hands downstream: the keys, the input mode and the
# indicators (the parent's other source columns are dropped — the write
# boundary reads nothing else).
_MONEY_FLOW_OUT_COLS = (("sec_type", "code", "date", "input_mode")
                        + _MONEY_FLOW_INDICATOR_COLS)

# The chunk's LIVE float64 columns at peak — the block (inputs + stamped
# blocks + scattered outputs) plus the flow and range sub-frames' own
# intermediates — for the VRAM-fit sizing (the vram-chunking skill's
# sizing model: every full-size column alive at the same time).
_LIVE_COLS = 70


# ---------------------------------------------------------------------------
#  Compute (whole-frame pandas / cuDF)
# ---------------------------------------------------------------------------

class MoneyFlowSpec(BaseModel):
    """Typed windows of the money-flow computation (config defaults)."""

    vwap_windows: tuple[int, ...] = MONEY_FLOW_VWAP_ROLLING_WINDOWS
    vwap_sd_window: int = MONEY_FLOW_VWAP_SD_WINDOW
    mfi_windows: tuple[int, ...] = MONEY_FLOW_MFI_WINDOWS
    cmf_windows: tuple[int, ...] = MONEY_FLOW_CMF_WINDOWS
    ad_osc_fast: int = MONEY_FLOW_AD_OSC_FAST
    ad_osc_slow: int = MONEY_FLOW_AD_OSC_SLOW
    group_keys: tuple[str, ...] = ("sec_type", "code")


class MoneyFlowCalculator:
    """The money-flow computation over the parent's FULL per-code frame.

    ``compute`` sorts the frame by (sec_type, code, date), stamps each
    row's OHLCV input mode and the per-row building blocks, then runs the
    window blocks on their valid-row sub-frames and scatters the results
    back by index label. The frame must carry the FULL per-code history
    so the windows are correct for the first target date of each code.
    """

    def __init__(self, spec: MoneyFlowSpec | None = None) -> None:
        self.spec = spec or MoneyFlowSpec()

    # -- per-row building blocks -----------------------------------------
    def _stamp_rows(self, df: pd.DataFrame) -> None:
        """input_mode, the typical price / VWAP weight and the A/D
        increment — elementwise, in place on the sorted frame."""
        price, low, high, vol = self._float_inputs(df)
        # A PURE-bool "range published" mask: not synthesized, both
        # bounds present, not inverted (a NaN comparison is False).
        range_known = (
            ~df["is_ohl_estimated"].fillna(False).astype(bool)
            & low.notna() & high.notna() & (high >= low)
        )
        has_vol = vol > 0
        mode = MONEY_FLOW_INPUT_MODE
        df["input_mode"] = np.where(
            range_known & has_vol, mode["ohlcv"],
            np.where(has_vol, mode["close_volume"],
                     np.where(range_known, mode["ohlc_only"],
                              mode["close_only"])),
        ).astype("int16")

        # Typical price: (high + low + close) / 3 where the range is
        # published, the close otherwise (on a synthesized bar
        # high = low = close, so this is the formula's own value).
        df["_tp"] = np.where(range_known, (high + low + price) / 3.0, price)
        # Share-equivalent VWAP weight w = V / TP (turnover deflated by
        # the price level): NULL unless the row is a flow row.
        df["_w"] = (vol / df["_tp"]).where(has_vol & (df["_tp"] > 0))

        # Money-flow multiplier / volume: the A/D line's daily increment.
        # 0 on a PUBLISHED zero-range bar (the close's location is
        # undefined — the TA-Lib convention), NULL where the range is not
        # published or there is no turnover.
        rng = high - low
        mfm = ((2.0 * price - high - low) / rng).where(rng > 0, 0.0)
        df["ad_mfv"] = (mfm.clip(-1.0, 1.0) * vol).where(range_known & has_vol)

    @staticmethod
    def _float_inputs(df: pd.DataFrame) -> list[pd.Series]:
        """The four float input columns as float64 (an OBJECT-dtype
        column — a fully-NULL source column — coerced once; the dtype
        kinds come from ONE ``host_dtypes`` pass)."""
        kinds = dict(zip(
            _FLOAT_INPUT_COLS,
            (dt.kind for dt in host_dtypes(df[list(_FLOAT_INPUT_COLS)])),
        ))
        out = []
        for c in _FLOAT_INPUT_COLS:
            s = df[c]
            if kinds[c] != "f":
                s = pd.to_numeric(s, errors="coerce").astype("float64")
            out.append(s)
        return out

    # -- window helpers -----------------------------------------------------
    @staticmethod
    def _rolling_sum(frame: pd.DataFrame, keys: list[str], col: str,
                     window: int) -> pd.Series:
        """sum(col) over the last ``window`` valid rows, inclusive; NULL
        until the code holds ``window`` rows (strict warm-up)."""
        return grouped_rolling_agg(
            frame, keys, col, window=window, min_periods=window,
            agg="sum", sort=False,
        )

    def _vwap_at(self, flow: pd.DataFrame, keys: list[str],
                 window: int) -> tuple[pd.Series, pd.Series]:
        """(VWAP over the last ``window`` flow rows, the window's weight
        sum) — VWAP = sum(w * TP) / sum(w), NULL on a zero weight."""
        s_wt = self._rolling_sum(flow, keys, "_wt", window)
        s_w = self._rolling_sum(flow, keys, "_w", window)
        return s_wt / s_w.where(s_w > 0), s_w

    def _vwap_windows(self, flow: pd.DataFrame, keys: list[str]) -> None:
        """Rolling VWAPs + the sigma band + the month-anchored VWAP, in
        place on the flow sub-frame."""
        sp = self.spec
        flow["_wt"] = flow["_w"] * flow["_tp"]
        sd_w = sp.vwap_sd_window
        sd_wsum: pd.Series | None = None
        for w in sp.vwap_windows:
            vwap, s_w = self._vwap_at(flow, keys, w)
            flow[f"vwap_{w}"] = vwap
            if w == sd_w:
                sd_wsum = s_w
        if sd_wsum is None:
            # The band's window is not one of the stored rolling VWAPs.
            flow[f"vwap_{sd_w}"], sd_wsum = self._vwap_at(flow, keys, sd_w)

        # Volume-weighted sigma of the typical price around the VWAP:
        # sqrt(sum(w TP^2) / sum(w) - VWAP^2), then the close's extension.
        flow["_wtt"] = flow["_wt"] * flow["_tp"]
        flow["_var"] = np.maximum(
            self._rolling_sum(flow, keys, "_wtt", sd_w)
            / sd_wsum.where(sd_wsum > 0) - flow[f"vwap_{sd_w}"] ** 2,
            0.0,
        )
        flow[f"vwap_{sd_w}_sd"] = np.sqrt(flow["_var"]).where(sd_wsum > 0)
        flow[f"vwap_{sd_w}_dev"] = (
            (flow["price"] - flow[f"vwap_{sd_w}"]) / flow[f"vwap_{sd_w}_sd"]
        ).where(flow[f"vwap_{sd_w}_sd"] > 0)

        # Month-anchored: the same weighted sums since the calendar
        # month's first valid row (month key = year * 12 + month — never
        # .dt.to_period, the per-element fallback class).
        flow["_ym"] = flow["date"].dt.year * 12 + flow["date"].dt.month
        mkeys = keys + ["_ym"]
        c_wt = flow.groupby(mkeys, sort=False)["_wt"].cumsum()
        c_w = flow.groupby(mkeys, sort=False)["_w"].cumsum()
        flow["vwap_month"] = c_wt / c_w.where(c_w > 0)

    def _mfi_windows(self, flow: pd.DataFrame, keys: list[str]) -> None:
        """MFI(N) = 100 P / (P + Ng): P / Ng the window's turnover on days
        the typical price rose / fell (ties to neither; simple sums)."""
        grouped_diff(flow, keys, "_tp", "_dtp", sort=False)
        known = flow["_dtp"].notna()
        flow["_pf"] = np.where(flow["_dtp"] > 0, flow["trading_amount"], 0.0)
        flow["_nf"] = np.where(flow["_dtp"] < 0, flow["trading_amount"], 0.0)
        flow["_pf"] = flow["_pf"].where(known)
        flow["_nf"] = flow["_nf"].where(known)
        for w in self.spec.mfi_windows:
            pos = self._rolling_sum(flow, keys, "_pf", w)
            neg = self._rolling_sum(flow, keys, "_nf", w)
            flow[f"mfi_{w}"] = (100.0 * pos / (pos + neg)).where(pos + neg > 0)

    def _cmf_windows(self, rows: pd.DataFrame, keys: list[str]) -> None:
        """CMF(N) = sum(ad_mfv) / sum(turnover) over the last N range
        rows, in [-1, +1]."""
        for w in self.spec.cmf_windows:
            num = self._rolling_sum(rows, keys, "ad_mfv", w)
            den = self._rolling_sum(rows, keys, "trading_amount", w)
            rows[f"cmf_{w}"] = (num / den.where(den > 0)).clip(-1.0, 1.0)

    def _ad_oscillator(self, rows: pd.DataFrame, keys: list[str]) -> None:
        """The Chaikin oscillator EMA3 - EMA10 of the A/D line (the
        running total of ad_mfv). ``compute_emas`` groups by ONE key, so
        the (sec_type, code) pair is folded into an int group id first
        (a mixed-sec_type frame stays correct); the line is NaN-free on
        the range sub-frame, so the EMA takes its kernel path."""
        sp = self.spec
        rows["_gid"] = rows.groupby(keys, sort=False).ngroup()
        rows["_ad_line"] = rows.groupby(keys, sort=False)["ad_mfv"].cumsum()
        compute_emas(
            rows, group_key="_gid", value_col="_ad_line",
            spans=[sp.ad_osc_fast, sp.ad_osc_slow], out_prefix="_ad_ema",
        )
        rows["ad_osc"] = (
            rows[f"_ad_ema{sp.ad_osc_fast}"] - rows[f"_ad_ema{sp.ad_osc_slow}"]
        )
        # NULL before the slow span's warm-up (the EMAs seed at the
        # code's first valid row).
        warm = rows.groupby(keys, sort=False).cumcount() >= sp.ad_osc_slow - 1
        rows["ad_osc"] = rows["ad_osc"].where(warm)

    # -- the computation ----------------------------------------------------
    def compute(self, df: pd.DataFrame) -> pd.DataFrame:
        """The money-flow columns for the FULL-history frame, VRAM-fit
        chunked at code boundaries (the module docstring)."""
        if df.empty:
            df["input_mode"] = pd.Series(dtype="int16")
            for c in _MONEY_FLOW_INDICATOR_COLS:
                df[c] = pd.Series(dtype="float64")
            return df

        df = df.sort_values(["sec_type", "code", "date"]).reset_index(drop=True)
        n = len(df)
        chunk = _vram_fit_rows()
        if chunk is None or n <= chunk:
            return self._compute_block(df, 0, n)
        logger.info(f"    -> VRAM-fit sizing: {chunk:,} rows per chunk — the "
              f"{n:,}-row block exceeds free VRAM; cutting at code "
              f"boundaries keeps every op on GPU")
        bnd = _group_bounds(df)
        parts: list[pd.DataFrame] = []
        c0 = 0
        # while (not for-range): a MemoryError halves ``chunk`` and the
        # retry restarts at the SAME c0 with the new size; c0 advances
        # only once the chunk's output is scattered into ``parts``
        while c0 < n:
            c1 = _cut_at_group(bnd, c0, chunk)
            while True:
                try:
                    part = self._compute_block(df.iloc[c0:c1], c0, c1)
                    break
                except MemoryError:
                    if _cut_at_group(bnd, c0, 1) == c1:
                        raise  # one code's history alone does not fit
                    chunk = max(chunk // 2, 1)
                    c1 = _cut_at_group(bnd, c0, chunk)
                    logger.info(f"    -> VRAM-fit retry: chunk halved to "
                          f"{chunk:,} rows at row {c0:,}")
            parts.append(part)
            gc.collect()
            c0 = c1
        return parts[0] if len(parts) == 1 else pd.concat(
            parts, ignore_index=True)

    def _compute_block(self, block: pd.DataFrame, c0: int, c1: int,
                       ) -> pd.DataFrame:
        """One code-aligned block (rows c0:c1 of the sorted frame): stamp
        the per-row blocks, compute both window blocks on their
        valid-row sub-frames, scatter back and return the output
        columns."""
        self._stamp_rows(block)
        self._log_input_modes(block, c0, c1)
        keys = list(self.spec.group_keys)

        # ---- flow rows: turnover + close (VWAP, MFI) ----------------------
        flow = block.loc[block["_w"].notna(), keys + ["date", "price",
                                                       "trading_amount",
                                                       "_tp", "_w"]]
        if len(flow):
            self._vwap_windows(flow, keys)
            self._mfi_windows(flow, keys)
            for c in _VWAP_OUT_COLS + _MFI_OUT_COLS:
                block[c] = flow[c].reindex(block.index)
        del flow

        # ---- range rows: turnover + published high/low (CMF, A/D) ---------
        rows = block.loc[block["ad_mfv"].notna(), keys + ["date",
                                                           "trading_amount",
                                                           "ad_mfv"]]
        if len(rows):
            self._cmf_windows(rows, keys)
            self._ad_oscillator(rows, keys)
            for c in _CMF_OUT_COLS + ("ad_osc",):
                block[c] = rows[c].reindex(block.index)
        del rows

        # Columns no row could compute stay missing from the block — add
        # them as all-NaN so the write boundary always sees the full set.
        present = set(safe_columns(block))
        for c in _MONEY_FLOW_INDICATOR_COLS:
            if c not in present:
                block[c] = np.nan
        return block[list(_MONEY_FLOW_OUT_COLS)]

    @staticmethod
    def _log_input_modes(block: pd.DataFrame, c0: int, c1: int) -> None:
        """One log line: the block's row count per OHLCV input mode (one
        host transfer of the int16 column)."""
        modes = host_array(block["input_mode"].to_numpy()).astype(np.int64)
        counts = np.bincount(modes, minlength=4)
        logger.info(
            "    -> rows %s:%s input modes: ohlcv=%s close_volume=%s "
            "ohlc_only=%s close_only=%s" % (
                f"{c0:,}", f"{c1:,}",
                *(f"{int(n):,}" for n in counts)))


# ---------------------------------------------------------------------------
#  VRAM-fit chunking (the vram-chunking skill)
# ---------------------------------------------------------------------------

def _group_bounds(df: pd.DataFrame) -> np.ndarray:
    """Row offsets where a (sec_type, code) group starts on the sorted
    frame, closed by the row count — the code-aligned chunk cuts (one
    host transfer of the two key columns)."""
    st = host_array(df["sec_type"]).astype(np.int64)
    codes = host_array(df["code"])
    starts = np.flatnonzero(
        np.r_[True, (codes[1:] != codes[:-1]) | (st[1:] != st[:-1])])
    return np.r_[starts, len(codes)].astype(np.int64)


def _cut_at_group(bnd: np.ndarray, c0: int, chunk: int) -> int:
    """The end of the chunk starting at ``c0``: the first group boundary
    at or after ``c0 + chunk`` — a chunk never splits a group (a single
    group larger than the chunk is one chunk of its own)."""
    i = int(np.searchsorted(bnd, c0 + chunk, side="left"))
    return int(bnd[min(i, len(bnd) - 1)])


def _vram_fit_rows() -> int | None:
    """The rows one chunk may hold within VRAM_USAGE_CAP of the FREE
    VRAM at run time (the in-pipeline cupy probe). None without a GPU —
    no VRAM cap (host RAM is a different constraint, not chunked here)."""
    try:
        import cupy as cp

        free_bytes, _total = cp.cuda.runtime.memGetInfo()
    except Exception:  # noqa: BLE001 — no GPU / no cupy: one block
        return None
    per_row = estimate_df_memory_bytes(1, _LIVE_COLS)
    return max(int(VRAM_USAGE_CAP * free_bytes // per_row), 1)


# ---------------------------------------------------------------------------
#  Write boundary
# ---------------------------------------------------------------------------

def sanitize_money_flow_rows(df: pd.DataFrame) -> list[dict]:
    """Select the mov_ave_money_flow columns, apply the overflow guards
    and sanitize for asyncpg bulk upsert (NaN/inf -> None).

    Price columns (NUMERIC(18,6)) and the A/D yuan columns (NUMERIC(24,6))
    carry their own bounds; input_mode and the bounded indicators pass
    through the default NUMERIC(10,6) guard.
    """
    if df.empty:
        return []
    out_cols = list(MONEY_FLOW_COLUMNS)
    out = df[out_cols].copy()
    numeric_cols = out_cols[3:]   # input_mode + the indicators

    nulled = {}
    for c in numeric_cols[1:]:
        bound = _MONEY_FLOW_WIDE_BOUNDS.get(c, NUMERIC_MAX_ABS)
        clean, n = null_if_overflow_counted(out[c], max_abs=bound, scale=6)
        out[c] = clean
        if n > 0:
            nulled[c] = n
    if nulled:
        total = sum(nulled.values())
        per = ", ".join(f"{c}={n}" for c, n in nulled.items())
        logger.info(f"    -> overflow-guard nulled {total:,} value(s) across "
              f"{len(nulled)} column(s): {per}")

    return sanitize_for_db_insert(out, numeric_cols=numeric_cols)


# ---------------------------------------------------------------------------
#  Pipeline (internal step — invoked from mov_ave_spread.__main__ via the
#  TableStep template in _common.steps)
# ---------------------------------------------------------------------------

class MoneyFlowStep(TableStep):
    """Money-flow internal step (analysis.mov_ave_money_flow).

    Reuses the caller's DB connection and source DataFrame (close /
    high / low / trading_amount / is_ohl_estimated — no second DB
    fetch). The DataFrame must contain the FULL per-code history so the
    rolling windows (up to 60 rows) and the A/D oscillator's EMAs are
    correct for the first target date of each code.

    Pipeline (see _common.steps.TableStep.execute)
      0. Determine target dates (per-sec_type) by checking missing dates
         in analysis.mov_ave_money_flow against source identity tables.
         In force mode, purge the table scope instead.
      1. Stamp input_mode + compute the indicators over the FULL per-code
         history, then filter to target_dates.
      2. Upsert into analysis.mov_ave_money_flow (chunked by date).
      3. Upsert analysis.analysis_identity registry.
    """

    title = "MOV_AVE_MONEY_FLOW (internal step of mov_ave_spread)"
    tag = "mf"
    table = MONEY_FLOW_TABLE
    analysis_name = MONEY_FLOW_ANALYSIS_NAME
    detail_name = "mov_ave_money_flow"
    description = MONEY_FLOW_DESCRIPTION
    needed_cols = _MONEY_FLOW_SOURCE_COLS
    in_skip_gate = True

    def compute(self, df: pd.DataFrame) -> pd.DataFrame:
        return MoneyFlowCalculator().compute(df)

    def sanitize_rows(self, df: pd.DataFrame) -> list[dict]:
        return sanitize_money_flow_rows(df)
