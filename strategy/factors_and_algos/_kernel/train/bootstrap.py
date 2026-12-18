"""Block-bootstrap uncertainty estimates for the kernel trainer's gate.

The train gate (``__main__``) ships a trained kernel set only on a
STRICT out-of-sample win over the gate-only baseline. A point estimate
alone cannot say whether that win is persistent or luck, so this module
adds the statistical uncertainty layer (user-directed 2026-12-12):

- **Paired block bootstrap on dates** — the resampling unit is the
  DATE, not the security-day: whole cross-code daily rows move
  together (cross-sectional market shocks preserved) and candidate and
  baseline share every resampled index (paired Δ). Two flavors: the
  STATIONARY bootstrap (Politis–Romano, geometric block lengths,
  circular wrap-around) as the primary, and the MOVING-BLOCK bootstrap
  (fixed-length blocks) as the robustness check, plus a block-length
  sensitivity for the binding metric (Δ annualized return).
- **Per-replicate differential statistics** — Δ cumulative return,
  Δ annualized return, Δ drawdown and Δ Calmar, each summarized as the
  point estimate + a percentile CI + ``p_better`` = P(candidate
  better). Δ Calmar carries the ±``CalmarLoss.CALMAR_CAP`` clamp of the
  grading loss on zero-drawdown replicates (``valid_frac`` reports how
  often both DDs were genuinely defined). Trade counts are a point
  statistic — resampling dates does not re-decide trades (documented
  simplification, as in the 2026-12-09 ``temp_scripts/sig_boot_study``
  prior art whose phase-3/4 machinery this module ports).
- **The ALPHA series' own CIs** (2026-12-16, the alpha/beta grading) —
  when the caller passes the winner's ALPHA path (its test book less the
  market chords), every flavor's table also carries ``alpha_cum_return``
  / ``alpha_annualized`` / ``alpha_calmar`` CI'd against ZERO: the
  buy-and-hold baseline test (does the trading beat holding). The Δ
  tables' rng draws run first — recorded Δ CIs are bit-identical to a
  run without the alpha channel.
- **Report-only diagnostics** — CSCV Probability of Backtest
  Overfitting (Bailey et al.) across the sweep's trials, and the
  Deflated Sharpe Ratio of the winner given the family of trial
  Sharpes (DSR is itself the multiple-testing-adjusted statistic).

HOST-NUMPY BOUNDARY: everything here is plain host numpy over
python-date keys and float64 arrays built from the engine's daily-row
dicts — no pandas objects flow through the bootstrap math and no array
is wrapped back into a frame (cudf-safe: the trainer runs under
cudf.pandas). Dates are normalized to sortable int day-keys by
:func:`date_key` (python date/datetime, pandas Timestamp and numpy
datetime64 all accepted — the engine's ``trade_date`` values and the
frames' ``date`` columns may be any of them).

Conventions (all named constants, nothing tuned): annualization is the
compounding form ``(1+R)^(252/T) − 1`` over the resampled horizon
(``strategy._trading.formula.annualized_return`` answers a different
question — the per-position return rate a daily row records);
drawdowns are pooled-path max peak-to-trough with the running peak
starting at 0 — the ``equity_max_drawdown`` semantics the loss grades
with. Δ drawdown is INVERTED in the summaries: ``p_better`` is
P(candidate shallower), a negative Δ means the candidate drew down less.
"""
from __future__ import annotations

import itertools
import math
import time
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
from pydantic import BaseModel, Field

from _common.df_utils import host_array
from strategy._trading.formula import TRADING_DAYS_PER_YEAR
from strategy.factors_and_algos._kernel.numba_kernels import (
    bootstrap_delta_stats_njit,
    cscv_pbo_under_count,
    stationary_indices_njit,
)
from strategy.factors_and_algos._kernel.train.loss import CalmarLoss

#: Replicates processed per numpy chunk — keeps the (chunk, T)
#: temporaries a few dozen MB even on decade-long test spans.
REPLICATE_CHUNK = 2048

#: Block-length sensitivity for the binding metric (Δ annualized
#: return): one half-month / two-month check around the L=21 default.
SENSITIVITY_BLOCKS: Tuple[int, ...] = (10, 42)

#: CSCV sub-sample count (Bailey et al.'s standard; C(16, 8) = 12,870
#: combinatorial splits).
CSCV_S_BLOCKS = 16

#: CSCV scale guards: skip (report-only anyway) when the trial family
#: is too small to rank or the training axis too short to carve S blocks.
CSCV_MAX_TRIALS = 512
CSCV_MIN_ROWS = 128

#: Euler–Mascheroni constant (the DSR expected-max benchmark).
EULER_GAMMA = 0.5772156649015329

#: The four Δ metrics of the gate table, in report order.
DELTA_METRICS: Tuple[str, ...] = (
    "delta_cum_return",
    "delta_annualized",
    "delta_drawdown",
    "delta_calmar",
)

#: The ALPHA series' own metrics (2026-12-16, the alpha/beta grading) —
#: the winner's test book less the market chords, CI'd against ZERO: does
#: the trading beat buy-and-hold, the baseline the grading measures
#: skill against. (Δ drawdown of a series vs zero has no better-side
#: reading — the three "more is better" faces only.)
ALPHA_METRICS: Tuple[str, ...] = (
    "alpha_cum_return",
    "alpha_annualized",
    "alpha_calmar",
)

# Positive Δ means "candidate better" for these; Δ drawdown is INVERTED
# (candidate shallower = better), handled by the per-metric better-sign.
_BETTER_SIGN: Dict[str, float] = {
    "delta_cum_return": 1.0,
    "delta_annualized": 1.0,
    "delta_drawdown": -1.0,
    "delta_calmar": 1.0,
}


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def date_key(d) -> int:
    """A sortable int day-key for any date-ish scalar the engine emits.

    python ``date``/``datetime``/pandas ``Timestamp`` (all datetime
    subclasses) use ``toordinal``; numpy ``datetime64`` (what
    ``host_array`` unwraps frame date columns to) reads as epoch days.
    Only mutual comparability within ONE call matters — an axis and the
    series mapped onto it go through the same function.
    """
    if isinstance(d, np.datetime64):
        return int(d.astype("datetime64[D]").astype(np.int64))
    return int(d.toordinal())


def pooled_levels(
    per_code_daily: Iterable[List[dict]],
) -> Tuple[List, np.ndarray]:
    """Pooled cumulative-PnL LEVEL path from per-code daily rows.

    Equity per date = Σ ``total_pnl`` across the codes WITH a row that
    day — exactly the aggregation ``equity_max_drawdown`` grades with
    (level semantics; the step-carry onto a common axis is
    :func:`levels_on_axis`). Returns ``(sorted dates, float64 levels)``.
    """
    by_date: Dict[object, float] = {}
    for rows in per_code_daily:
        for row in rows:
            d = row.get("trade_date")
            if d is None:
                continue
            by_date[d] = by_date.get(d, 0.0) + float(
                row.get("total_pnl") or 0.0)
    if not by_date:
        return [], np.zeros(0, dtype=np.float64)
    dates = sorted(by_date)
    return dates, np.array([by_date[d] for d in dates], dtype=np.float64)


def levels_on_axis(
    dates: Sequence, levels: np.ndarray, axis_keys: np.ndarray,
) -> np.ndarray:
    """Step-carry a pooled level series onto a common day-key axis.

    Between its own rows a strategy's position persists — its level is
    FROZEN (pnl only changes when a mark lands); before the first row
    it is 0 (nothing deployed). This is how a candidate, a baseline and
    every PBO trial land on ONE shared date axis so the paired
    resampling can move their rows together.
    """
    T = len(axis_keys)
    if T == 0 or len(dates) == 0:
        return np.zeros(T, dtype=np.float64)
    keys = np.fromiter((date_key(d) for d in dates), dtype=np.int64,
                       count=len(dates))
    pos = np.clip(np.searchsorted(axis_keys, keys), 0, max(T - 1, 0))
    placed = np.zeros(T, dtype=np.float64)
    placed[pos] = levels
    # Last placed value at-or-before each axis position (step carry);
    # positions before the first row read 0.
    fill = np.searchsorted(pos, np.arange(T), side="right") - 1
    return np.where(fill >= 0, placed[pos[np.maximum(fill, 0)]], 0.0)


def union_axis_keys(*date_lists: Sequence) -> np.ndarray:
    """Sorted unique int day-keys of the union of date lists."""
    keys: set = set()
    for dates in date_lists:
        for d in dates:
            keys.add(date_key(d))
    return np.array(sorted(keys), dtype=np.int64)


def is_union_axis_keys(dfs: dict) -> np.ndarray:
    """The study frames' union date axis as sorted int day-keys.

    The common axis every PBO/DSR trial series aligns to (a trial's
    daily rows are a subset of its codes' frame dates by construction).
    Per-code ``np.unique`` first keeps the python-side loop over unique
    dates, not raw rows. Host-numpy boundary: ``host_array`` unwraps
    the (possibly proxy) date column once per frame.
    """
    keys: set = set()
    for df in dfs.values():
        arr = host_array(df["date"])
        for d in np.unique(arr):
            keys.add(date_key(d))
    return np.array(sorted(keys), dtype=np.int64)


# ---------------------------------------------------------------------------
# Bootstrap resampling index generators — (reps, T) int64 index matrices
# ---------------------------------------------------------------------------
def stationary_indices(
    rng: np.random.Generator, T: int, mean_block: int, reps: int,
) -> np.ndarray:
    """Circular STATIONARY bootstrap indices (Politis–Romano).

    Block lengths are geometric with mean ``mean_block`` (p = 1/L),
    start positions uniform, both wrap around circularly. Built by the
    construction's own row recurrence — at each step the block continues
    (+1 day) with probability 1−p and restarts at a fresh uniform
    position with probability p — which vectorizes ACROSS replicates
    (one (reps,) op per date) instead of across the ragged blocks.
    """
    p_new = 1.0 / float(mean_block)
    fresh = rng.integers(0, T, size=(reps, T))
    restart = rng.random((reps, T)) < p_new
    return stationary_indices_njit(fresh, restart, int(T))


def moving_block_indices(
    rng: np.random.Generator, T: int, block: int, reps: int,
) -> np.ndarray:
    """Circular MOVING-BLOCK bootstrap indices (fixed block length)."""
    n_blocks = int(math.ceil(T / block))
    starts = rng.integers(0, T, size=(reps, n_blocks))
    rows = np.arange(T)
    return (starts[:, rows // block] + (rows % block)) % T


# ---------------------------------------------------------------------------
# The gate table
# ---------------------------------------------------------------------------
class BootstrapCfg(BaseModel):
    """The uncertainty layer's inputs (all named constants at the call
    site; ``--boot-reps`` / ``--boot-block`` are the only CLI knobs and
    the seed reuses ``--seed``)."""

    reps: int = Field(default=10_000, ge=200, le=200_000)
    block: int = Field(default=21, ge=2)
    level: float = Field(default=0.95, gt=0.5, lt=1.0)
    seed: int = Field(default=0, ge=0)


class GateBootstrap:
    """Paired block-bootstrap CIs for the candidate-vs-baseline Δ.

    ``run`` receives the two strategies' pooled level paths (as
    :func:`pooled_levels` returned them) + their peak capitals, and
    returns the report bundle: per bootstrap flavor, one summary per Δ
    metric — ``point`` (the actual sample's Δ), ``ci_low`` / ``ci_high``
    (percentile CI at ``cfg.level``), ``p_better`` = P(candidate
    better) and ``valid_frac`` (how many replicates had a genuinely
    defined Δ Calmar / Δ annualized value). Skips itself with a
    ``skipped_reason`` when either path is empty or a capital is
    non-positive (the caller's no-trades guard covers the rest).
    """

    def __init__(self, cfg: BootstrapCfg):
        self.cfg = cfg

    # ------------------------------------------------------------------
    def run(
        self,
        candidate: Tuple[List, np.ndarray],
        baseline: Tuple[List, np.ndarray],
        capital_c: float,
        capital_b: float,
        alpha: Optional[Tuple[List, np.ndarray]] = None,
        alpha_capital: Optional[float] = None,
    ) -> dict:
        """The Δ tables (candidate vs baseline) plus — when ``alpha``
        carries the winner's ALPHA path (its test book less the market
        chords, scaled by its own peak capital ``alpha_capital``) — the
        alpha rows merged into every flavor's table: the series' own
        cum / ann / calmar CI'd against zero (``_alpha_table``). The Δ
        draws run FIRST, so the delta tables' rng stream (and therefore
        every recorded Δ CI) is bit-identical to a run without the
        alpha channel."""
        t0 = time.perf_counter()
        dates_c, levels_c = candidate
        dates_b, levels_b = baseline
        if len(dates_c) == 0 or len(dates_b) == 0:
            return {"skipped_reason": "no daily path on the gate span"}
        if capital_c <= 0.0 or capital_b <= 0.0:
            return {"skipped_reason": "non-positive peak capital"}

        axis = union_axis_keys(dates_c, dates_b)
        T = len(axis)
        if T < 2:
            return {"skipped_reason": "gate span shorter than 2 days"}

        # Daily RETURNS: level increments scaled by the (constant) peak
        # capital of each strategy — every Δ statistic lives in
        # comparable return units across the pair.
        inc_c = np.diff(np.concatenate(
            [[0.0], levels_on_axis(dates_c, levels_c, axis)])) / capital_c
        inc_b = np.diff(np.concatenate(
            [[0.0], levels_on_axis(dates_b, levels_b, axis)])) / capital_b

        rng = np.random.default_rng(self.cfg.seed)
        out: dict = {
            "reps": int(self.cfg.reps),
            "block": int(self.cfg.block),
            "level": float(self.cfg.level),
            "seed": int(self.cfg.seed),
            "days": int(T),
            "stationary": self._table(inc_c, inc_b, T, rng,
                                      "stationary", self.cfg.block),
            "moving_block": self._table(inc_c, inc_b, T, rng,
                                        "moving", self.cfg.block),
            "sensitivity": {
                f"stationary_L{l}": self._table(inc_c, inc_b, T, rng,
                                                "stationary", l)
                for l in SENSITIVITY_BLOCKS
            },
            "seconds": round(time.perf_counter() - t0, 2),
        }
        if (alpha is not None and alpha_capital is not None
                and alpha_capital > 0.0 and len(alpha[0])):
            dates_a, levels_a = alpha
            inc_a = np.diff(np.concatenate(
                [[0.0], levels_on_axis(dates_a, levels_a, axis)])) \
                / float(alpha_capital)
            for key, table in (
                    ("stationary", self._alpha_table(inc_a, T, rng,
                                                     "stationary",
                                                     self.cfg.block)),
                    ("moving_block", self._alpha_table(inc_a, T, rng,
                                                       "moving",
                                                       self.cfg.block))):
                out[key].update(table)
            for l in SENSITIVITY_BLOCKS:
                out["sensitivity"][f"stationary_L{l}"].update(
                    self._alpha_table(inc_a, T, rng, "stationary", l))
        return out

    # ------------------------------------------------------------------
    def _table(
        self, inc_c: np.ndarray, inc_b: np.ndarray, T: int,
        rng: np.random.Generator, method: str, block: int,
    ) -> dict:
        """One flavor's full Δ table: the point row (the identity
        replicate) + the bootstrap summaries, chunked over replicates."""
        # Point estimates from the ACTUAL sample (the identity index).
        point = self._stats(inc_c[None, :], inc_b[None, :], T)
        alpha = (1.0 - self.cfg.level) / 2.0

        acc: Dict[str, List[np.ndarray]] = {m: [] for m in DELTA_METRICS}
        dd_valid: List[np.ndarray] = []
        ann_valid: List[np.ndarray] = []
        remaining = int(self.cfg.reps)
        cap = float(CalmarLoss.CALMAR_CAP)
        inc_c_h = np.ascontiguousarray(inc_c, dtype=np.float64)
        inc_b_h = np.ascontiguousarray(inc_b, dtype=np.float64)
        while remaining > 0:
            n = min(REPLICATE_CHUNK, remaining)
            idx = (stationary_indices(rng, T, block, n)
                   if method == "stationary"
                   else moving_block_indices(rng, T, block, n))
            d_cum, d_ann, d_dd, d_cal, ddv, annv = bootstrap_delta_stats_njit(
                inc_c_h, inc_b_h, np.ascontiguousarray(idx, dtype=np.int64), cap,
            )
            acc["delta_cum_return"].append(d_cum)
            acc["delta_annualized"].append(d_ann)
            acc["delta_drawdown"].append(d_dd)
            acc["delta_calmar"].append(d_cal)
            dd_valid.append(ddv)
            ann_valid.append(annv)
            remaining -= n

        table: dict = {}
        for m in DELTA_METRICS:
            delta = np.concatenate(acc[m])
            sign = _BETTER_SIGN[m]
            lo, hi = np.nanpercentile(
                delta, [100.0 * alpha, 100.0 * (1.0 - alpha)])
            p_better = float(np.nanmean((delta * sign) > 0.0))
            if m == "delta_calmar":
                valid = float(np.concatenate(dd_valid).mean())
            elif m == "delta_annualized":
                valid = float(np.concatenate(ann_valid).mean())
            else:
                valid = 1.0
            point_delta = float(point[m][0][0] - point[m][1][0])
            table[m] = {
                "point": _round(point_delta),
                "ci_low": _round(float(lo)),
                "ci_high": _round(float(hi)),
                "p_better": _round(p_better, 4),
                "valid_frac": _round(valid, 4),
            }
        return table

    # ------------------------------------------------------------------
    def _alpha_table(
        self, inc_a: np.ndarray, T: int,
        rng: np.random.Generator, method: str, block: int,
    ) -> dict:
        """One flavor's ALPHA table: the market-chord-adjusted series'
        own cum / annualized / Calmar statistics CI'd against ZERO —
        ``p_better`` = P(alpha > 0), the buy-and-hold baseline the
        grading measures skill against. The Δ kernel runs against a
        zero series (the deltas are then the alpha's own statistics);
        its rng draws follow the Δ tables'."""
        zeros = np.zeros_like(inc_a)
        point = self._stats(inc_a[None, :], zeros[None, :], T)
        alpha_ci = (1.0 - self.cfg.level) / 2.0

        acc: Dict[str, List[np.ndarray]] = {m: [] for m in ALPHA_METRICS}
        dd_valid: List[np.ndarray] = []
        ann_valid: List[np.ndarray] = []
        remaining = int(self.cfg.reps)
        cap = float(CalmarLoss.CALMAR_CAP)
        inc_a_h = np.ascontiguousarray(inc_a, dtype=np.float64)
        zeros_h = np.ascontiguousarray(zeros, dtype=np.float64)
        while remaining > 0:
            n = min(REPLICATE_CHUNK, remaining)
            idx = (stationary_indices(rng, T, block, n)
                   if method == "stationary"
                   else moving_block_indices(rng, T, block, n))
            d_cum, d_ann, _d_dd, d_cal, ddv, annv = \
                bootstrap_delta_stats_njit(
                    inc_a_h, zeros_h,
                    np.ascontiguousarray(idx, dtype=np.int64), cap,
                )
            acc["alpha_cum_return"].append(d_cum)
            acc["alpha_annualized"].append(d_ann)
            acc["alpha_calmar"].append(d_cal)
            dd_valid.append(ddv)
            ann_valid.append(annv)
            remaining -= n

        table: dict = {}
        for m in ALPHA_METRICS:
            delta = np.concatenate(acc[m])
            lo, hi = np.nanpercentile(
                delta, [100.0 * alpha_ci, 100.0 * (1.0 - alpha_ci)])
            p_better = float(np.nanmean(delta > 0.0))
            if m == "alpha_calmar":
                valid = float(np.concatenate(dd_valid).mean())
            elif m == "alpha_annualized":
                valid = float(np.concatenate(ann_valid).mean())
            else:
                valid = 1.0
            # _stats' point stats carry the DELTA metric names
            # (delta_cum_return / delta_annualized / delta_calmar) — the
            # alpha table reads the same stats under its own alpha_* keys
            point_stats = point[m.replace("alpha_", "delta_", 1)]
            point_value = float(
                point_stats[0][0] - point_stats[1][0])
            table[m] = {
                "point": _round(point_value),
                "ci_low": _round(float(lo)),
                "ci_high": _round(float(hi)),
                "p_better": _round(p_better, 4),
                "valid_frac": _round(valid, 4),
            }
        return table

    # ------------------------------------------------------------------
    @staticmethod
    def _stats(paths_c: np.ndarray, paths_b: np.ndarray, T: int) -> dict:
        """Per-replicate path statistics for the (chunk, T) increment
        matrices of the two strategies.

        Returns ``{metric: [stats_c, stats_b], "dd": [...], "ann":
        [...]}`` — one (chunk,) array per strategy per metric. Drawdown:
        pooled-path max peak-to-trough, running peak FROM 0 (the
        ``equity_max_drawdown`` semantics), in return units.
        Annualized: ``(1+R)^(252/T) − 1`` with NaN where the replicate
        lost more than everything. Calmar: the grading loss's metric
        incl. the ±``CALMAR_CAP`` zero-DD clamp.
        """
        out: dict = {m: [] for m in DELTA_METRICS}
        out["dd"] = []
        out["ann"] = []
        for paths in (paths_c, paths_b):
            cum = np.cumsum(paths, axis=1)
            total = cum[:, -1]
            peak = np.maximum.accumulate(cum, axis=1)
            np.maximum(peak, 0.0, out=peak)
            dd = (peak - cum).max(axis=1)
            with np.errstate(invalid="ignore", divide="ignore"):
                ann = np.where(
                    total > -1.0,
                    np.power(np.maximum(1.0 + total, 1e-12),
                             TRADING_DAYS_PER_YEAR / float(T)) - 1.0,
                    np.nan,
                )
            calmar = np.zeros_like(total)
            pos = dd > 0.0
            np.divide(total, dd, out=calmar, where=pos)
            cap = CalmarLoss.CALMAR_CAP
            calmar[(~pos) & (total > 0.0)] = cap
            calmar[(~pos) & (total < 0.0)] = -cap
            out["delta_cum_return"].append(total)
            out["delta_annualized"].append(ann)
            out["delta_drawdown"].append(dd)
            out["delta_calmar"].append(calmar)
            out["dd"].append(dd)
            out["ann"].append(ann)
        return out


# ---------------------------------------------------------------------------
# The report-only trial-family diagnostics (PBO + DSR)
# ---------------------------------------------------------------------------
class TrialDiagnostics:
    """CSCV Probability of Backtest Overfitting + Deflated Sharpe Ratio.

    Both read the sweep's retained per-trial pooled training return paths
    (``CoordinateSweepSearch.trial_returns`` aligned onto the study's
    training union axis by :meth:`trial_matrix`) — the family of configs the
    search actually considered. Report-only: neither value changes a
    ship decision; DSR doubles as the multiple-testing-adjusted Sharpe.
    """

    # ------------------------------------------------------------------
    def trial_matrix(
        self,
        trial_paths: Dict[int, dict],
        capitals: Dict[int, float],
        axis_keys: np.ndarray,
    ) -> Tuple[np.ndarray, List[int]]:
        """(T, N) daily-return matrix — trials aligned on the axis.

        Each trial's pooled level path is step-carried onto the axis
        (:func:`levels_on_axis`), differenced into daily increments and
        scaled by ITS peak capital (comparable return units). Trials
        with a non-positive capital (never traded) are excluded;
        returns the matrix and the retained trial numbers (column
        order = sorted trial numbers).
        """
        trial_nos = sorted(n for n in trial_paths
                           if capitals.get(n, 0.0) > 0.0)
        cols = []
        for n in trial_nos:
            dates, levels = trial_paths[n]["dates"], trial_paths[n]["levels"]
            levels_axis = levels_on_axis(dates, levels, axis_keys)
            inc = np.diff(np.concatenate(
                [[0.0], levels_axis])) / float(capitals[n])
            cols.append(inc)
        if not cols:
            return np.zeros((len(axis_keys), 0), dtype=np.float64), []
        return np.column_stack(cols), trial_nos

    # ------------------------------------------------------------------
    @staticmethod
    def _cscv_skip(matrix: np.ndarray) -> Optional[dict]:
        """Why the CSCV cannot run on ``matrix``, or ``None`` when it can."""
        T, N = matrix.shape
        if N < 2:
            return {"skipped": "fewer than 2 tradeable trials"}
        if N > CSCV_MAX_TRIALS:
            return {"skipped": f"more than {CSCV_MAX_TRIALS} trials"}
        if T < CSCV_MIN_ROWS:
            return {"skipped": f"training span shorter than {CSCV_MIN_ROWS} days"}
        if len(np.unique(np.linspace(0, T, CSCV_S_BLOCKS + 1).astype(int))) \
                < CSCV_S_BLOCKS + 1:
            return {"skipped": "axis too short to carve the CSCV blocks"}
        return None

    @staticmethod
    def _cscv_blocks(
        matrix: np.ndarray, s_blocks: int,
    ) -> Tuple[List[np.ndarray], np.ndarray, np.ndarray]:
        """The per-block cumulative sums the CSCV reads: the list of
        ``np.cumsum(matrix[lo:hi], axis=0)`` blocks (the reference loop's
        own objects), the same blocks ZERO-padded to one ``(S, L_max, N)``
        array and each block's own length (what the kernels read)."""
        T, _N = matrix.shape
        edges = np.linspace(0, T, s_blocks + 1).astype(int)
        blocks: List[np.ndarray] = []
        lens: List[int] = []
        for b in range(s_blocks):
            lo, hi = int(edges[b]), int(edges[b + 1])
            blocks.append(np.cumsum(matrix[lo:hi], axis=0))
            lens.append(hi - lo)
        padded = np.zeros((s_blocks, max(lens), matrix.shape[1]),
                          dtype=np.float64)
        for b in range(s_blocks):
            padded[b, :lens[b]] = blocks[b]
        return blocks, padded, np.asarray(lens, dtype=np.int64)

    # ------------------------------------------------------------------
    def cscv_pbo(self, matrix: np.ndarray) -> dict:
        """Combinatorially-symmetric cross-validation PBO.

        The training axis is carved into ``CSCV_S_BLOCKS`` contiguous blocks;
        for EVERY C(S, S/2) train/test split the trials are ranked by
        their Calmar ON THE TRAIN SPAN (Σ return / max DD of the
        stitched path, the grading loss's metric incl. the zero-DD
        clamp), the in-train best is located ON THE TEST SPAN among all
        trials, and PBO = the fraction of splits where it lands in the
        worse half — the probability that picking the in-sample star
        picks a below-median out-of-sample performer.

        The splits run through the disk-cached numba kernels
        (:mod:`strategy.factors_and_algos._kernel.numba_kernels` —
        ``cscv_pbo_under_count``: one thread per (split, trial) on the
        GPU, a ``prange`` CPU twin), which REPLAY :meth:`_span_calmar`'s
        operations in its order: every Calmar value and the count are
        bit-identical to :meth:`cscv_pbo_reference` (the NumPy loop this
        path replaced — ~32 s at 400 trials, now milliseconds).
        """
        skip = self._cscv_skip(matrix)
        if skip is not None:
            return skip
        S = CSCV_S_BLOCKS
        _blocks, block_cum, block_len = self._cscv_blocks(matrix, S)
        under, n_combos = cscv_pbo_under_count(
            block_cum, block_len, S, CalmarLoss.CALMAR_CAP)
        return {
            "value": _round(under / float(n_combos), 4),
            "n_trials": int(matrix.shape[1]),
            "n_combos": int(n_combos),
            "s_blocks": S,
        }

    # ------------------------------------------------------------------
    def cscv_pbo_reference(self, matrix: np.ndarray) -> dict:
        """The REFERENCE twin of :meth:`cscv_pbo` — the plain NumPy loop
        the kernel path replaced (the A/B oracle: the kernels must match
        it bit for bit). Not on the production path; ~32 s at 400 trials."""
        skip = self._cscv_skip(matrix)
        if skip is not None:
            return skip
        S = CSCV_S_BLOCKS
        N = matrix.shape[1]
        block_cum, _padded, _lens = self._cscv_blocks(matrix, S)

        combos = list(itertools.combinations(range(S), S // 2))
        under = 0
        for train_blocks in combos:
            test_blocks = [b for b in range(S) if b not in train_blocks]
            train_c = self._span_calmar(block_cum, train_blocks, N)
            test_c = self._span_calmar(block_cum, test_blocks, N)
            best = int(np.argmax(train_c))
            # Rank of the train-best on the test span (1 = best of N);
            # strictly below the median rank = the overfit event.
            rank = 1 + int(np.sum(test_c > test_c[best]))
            if rank > N // 2:
                under += 1
        return {
            "value": _round(under / float(len(combos)), 4),
            "n_trials": int(N),
            "n_combos": len(combos),
            "s_blocks": S,
        }

    # ------------------------------------------------------------------
    @staticmethod
    def _span_calmar(
        block_cum: List[np.ndarray], blocks: Sequence[int], N: int,
    ) -> np.ndarray:
        """Per-trial Calmar over the stitched block span, from the
        precomputed per-block cumsums: carry the entering cash + peak
        state across blocks, track the max peak-to-trough of the whole
        stitched path, clamp zero-DD Calmar like the grading loss.

        The operation ORDER here is the contract the numba kernels replay
        (``cscv_span_calmar_cpu`` / ``cscv_span_calmar_cuda``) — change
        it and the kernels must change with it (the carried state admits
        no bit-exact per-block shortcut)."""
        cash = np.zeros(N, dtype=np.float64)
        peak_last = np.zeros(N, dtype=np.float64)
        dd_max = np.zeros(N, dtype=np.float64)
        total = np.zeros(N, dtype=np.float64)
        for b in blocks:
            cum = block_cum[b] + cash[None, :]
            running_peak = np.maximum.accumulate(cum, axis=0)
            np.maximum(running_peak, peak_last[None, :], out=running_peak)
            dd_max = np.maximum(dd_max, (running_peak - cum).max(axis=0))
            peak_last = running_peak[-1]
            cash = cum[-1]
            total += block_cum[b][-1]
        calmar = np.zeros(N, dtype=np.float64)
        pos = dd_max > 0.0
        np.divide(total, dd_max, out=calmar, where=pos)
        cap = CalmarLoss.CALMAR_CAP
        calmar[(~pos) & (total > 0.0)] = cap
        calmar[(~pos) & (total < 0.0)] = -cap
        return calmar

    # ------------------------------------------------------------------
    def deflated_sharpe(
        self, winner_returns: np.ndarray, matrix: np.ndarray,
    ) -> dict:
        """DSR of the winner given the family of trial Sharpes.

        Everything Sharpe-side runs in DAILY units (the PSR
        sqrt(T−1) scaling demands it); the report also carries the
        winner's annualized Sharpe for readability. SR benchmark:
        ``SR0 = σ(SR trials) × [(1−γ)·Φ⁻¹(1−1/N) + γ·Φ⁻¹(1−1/(N·e))]``
        — the expected MAXIMUM Sharpe of N unit-variance zero-edge
        strategies (Bailey & López de Prado). DSR = the probabilistic
        Sharpe ratio P(true SR > SR0) under the winner's own
        skew/kurtosis.
        """
        T, N = matrix.shape
        if winner_returns.size < 2 or N < 2:
            return {"skipped": "fewer than 2 trials or 2 return days"}

        def _daily_sr(x: np.ndarray) -> float:
            sd = float(np.std(x, ddof=1))
            return float(np.mean(x)) / sd if sd > 0 else 0.0

        sr_w = _daily_sr(winner_returns)
        trial_srs = np.array(
            [_daily_sr(matrix[:, j]) for j in range(N)], dtype=np.float64)
        sigma_sr = float(np.std(trial_srs, ddof=1))
        if not np.isfinite(sigma_sr) or sigma_sr <= 0.0:
            return {"skipped": "trial Sharpe family has no dispersion"}
        from scipy.stats import kurtosis, norm, skew

        sr0 = sigma_sr * (
            (1.0 - EULER_GAMMA) * float(norm.ppf(1.0 - 1.0 / N))
            + EULER_GAMMA * float(norm.ppf(1.0 - 1.0 / (N * math.e)))
        )

        gamma3 = float(skew(winner_returns, bias=False))
        gamma4 = float(kurtosis(winner_returns, fisher=False, bias=False))
        denom = 1.0 - gamma3 * sr_w + ((gamma4 - 1.0) / 4.0) * sr_w * sr_w
        if denom <= 0.0:
            return {"skipped": "PSR denominator non-positive"}
        psr = float(norm.cdf(
            (sr_w - sr0) * math.sqrt(T - 1) / math.sqrt(denom)))
        return {
            "dsr": _round(psr, 4),
            "sr_winner_daily": _round(sr_w, 4),
            "sr_winner_annualized": _round(sr_w * math.sqrt(
                TRADING_DAYS_PER_YEAR), 4),
            "sr_benchmark_daily": _round(sr0, 4),
            "n_trials": int(N),
            "skew": _round(gamma3, 4),
            "kurtosis": _round(gamma4, 4),
            "days": int(T),
        }


def _round(x: Optional[float], n: int = 6) -> Optional[float]:
    """JSON-safe rounding (None passes through)."""
    if x is None:
        return None
    v = float(x)
    if not np.isfinite(v):
        return None
    return round(v, n)


__all__ = [
    "BootstrapCfg",
    "CSCV_MAX_TRIALS",
    "CSCV_MIN_ROWS",
    "CSCV_S_BLOCKS",
    "DELTA_METRICS",
    "GateBootstrap",
    "SENSITIVITY_BLOCKS",
    "TrialDiagnostics",
    "date_key",
    "is_union_axis_keys",
    "levels_on_axis",
    "moving_block_indices",
    "pooled_levels",
    "stationary_indices",
    "union_axis_keys",
]
