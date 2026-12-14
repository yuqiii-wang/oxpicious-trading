"""Numba njit kernel — grouped expanding mean + std (CPU-only).

Replaces the pandas ``expanding`` slow path behind the Sharpe tiers
(strategy/_trading engine: ~4,040 ``NDFrame.expanding`` / ``Expanding
.std`` / ``Expanding.mean`` ``[cudf fallback]`` lines — cuDF has NO
expanding fast path at all). Disk-cached under ``NUMBA_CACHE_DIR``
(``@cached_njit(parallel=True)`` — one thread per contiguous group),
so a fresh process loads it instead of recompiling.

WHY NO CUDA PATH (2026-12-02 study): the mean/std recursions are
serial float chains — Kahan's ``comp = (t - s) - y`` and Welford's
``m2 += (v - m) * (v - m_old)`` — and numba's CUDA target compiles
NVVM with fmad=true, silently fusing ``a + b*c`` into single-rounding
FMA. That shifted 81 rows by 1 ulp vs the CPU twin on the quantile
probe (see ``numba_rolling_quantile``'s docstring) and cannot be
blocked from numba (no fmad toggle in numba.cuda 0.61). So the
bit-exact expanding path is njit CPU — numba's CPU LLVM with
fastmath off does not contract (verified bit-identical on every A/B
case). GPU expanding would need a cupy ``RawModule(options=('-fmad
=false',))`` rewrite — a deliberate follow-up, not an oversight; the
O(n) serial recursion leaves the GPU little to win anyway (the
parallelism is n_groups, same as the njit prange).

Formulas replicated exactly (read from pandas 3.0.3
``_libs/window/aggregations.pyx`` — archived at
temp_scripts/ref/aggregations.pyx — and pinned bit-exact in
temp_scripts/probe_pandas_formulas.py + debug_rank_center.py):

- mean (``add_mean`` + ``calc_mean``): Kahan summation ``y = v - comp;
  t = s + y; comp = t - s - y; s = t`` — the compensation is maintained
  but NOT part of the output; plus ``neg_ct`` (libc ``signbit``-counted
  negatives) and the uniform-value tracker (``consec`` reset to 1 on a
  new value). Output: NaN while ``nobs < minp``; ``prev`` when
  ``consec >= nobs`` (whole window one repeated value); else
  ``s / nobs`` clamped to ``0.0`` on the all-positive/negative
  rounding artifacts (``neg_ct == 0 and r < 0`` or
  ``neg_ct == nobs and r > 0``).
- std (``add_var`` + ``calc_var``): Welford with a KAHAN-COMPENSATED
  mean state — ``prev_mean = mean_x - comp;
  y = val - comp; t = y - mean_x; comp = t + mean_x - y;
  mean_x += t / nobs; ssqdm += (val - prev_mean) * (val - mean_x)`` —
  the plain-Welford form differs by 1 ulp on real data (122 rows of
  the smoke frame). Output: NaN while ``nobs < minp`` or
  ``nobs <= ddof``; else ``sqrt(ssqdm / (nobs - ddof))`` — no negative
  clamp (that exists only in the weighted path), and roll_var's
  instability-recompute is a no-op for expanding (same adds, same
  order).
- NaN inputs update nothing (state carries across NaN rows; pandas
  emits the running aggregates on those rows).

Import-order contract: see ``numba_rolling_quantile`` — imported only
after ``NUMBA_CACHE_DIR`` is pinned, prewarm runs AFTER ``activate()``.
"""
from __future__ import annotations

import math

import numpy as np
from numba import prange

from _common.numba_cache import NumbaCache, cached_njit

# ---------------------------------------------------------------------------


@cached_njit(parallel=True, nogil=True)
def _njit_expanding_stats(values, starts, ends, out_mean, out_std,
                          min_periods, ddof, n_groups):
    for g in prange(n_groups):
        start = starts[g]
        end = ends[g]
        ksum = 0.0  # Kahan high part (calc_mean's sum_x)
        comp = 0.0
        neg_ct = 0  # signbit-counted negatives (calc_mean clamp)
        consec = 0  # uniform-value tracker (calc_mean special case)
        prev = 0.0
        wmean = 0.0  # pandas add_var state: mean_x + compensation
        wcomp = 0.0
        ssqdm = 0.0
        nobs = 0
        mp = min_periods if min_periods > 1 else 1  # roll_* minp floor
        for t in range(start, end):
            v = values[t]
            if v == v:
                # add_mean (Kahan + artifact trackers)
                nobs += 1
                if math.copysign(1.0, v) < 0.0:  # libc signbit
                    neg_ct += 1
                if v == prev:
                    consec += 1
                else:
                    consec = 1  # reset to 1 (include current value)
                prev = v
                y = v - comp
                tsum = ksum + y
                comp = (tsum - ksum) - y
                ksum = tsum
                # add_var (Welford with a Kahan-compensated mean: the
                # effective mean is wmean - wcomp, and ssqdm uses the
                # COMPENSATED previous mean)
                prev_mean = wmean - wcomp
                yv = v - wcomp
                tv = yv - wmean
                wcomp = tv + wmean - yv
                wmean = wmean + tv / nobs
                ssqdm = ssqdm + (v - prev_mean) * (v - wmean)
            # calc_mean
            if nobs < mp:
                out_mean[t] = math.nan
            elif consec >= nobs:
                out_mean[t] = prev
            else:
                r = ksum / nobs
                if (neg_ct == 0 and r < 0.0) or (neg_ct == nobs and r > 0.0):
                    out_mean[t] = 0.0
                else:
                    out_mean[t] = r
            # calc_var (no negative clamp — that is the weighted path)
            if nobs >= mp and nobs > ddof:
                out_std[t] = math.sqrt(ssqdm / (nobs - ddof))
            else:
                out_std[t] = math.nan


# ---------------------------------------------------------------------------
#  Bridge — host ndarray in, host ndarrays out (ONE boundary unwrap)
# ---------------------------------------------------------------------------

def expanding_stats_kernel(
    values: np.ndarray,
    codes: np.ndarray | None,
    *,
    min_periods: int = 2,
    ddof: int = 1,
    backend: str = "auto",
) -> tuple[np.ndarray, np.ndarray]:
    """Grouped expanding (mean, std) over host arrays (bit-identical to
    pandas ``expanding(min_periods).mean()/.std(ddof)``).

    Args:
        values: float64 host ndarray, NaNs kept.
        codes: int64 group code per row, or None for one whole-series
            group (the ungrouped ``series.expanding(...)`` form); when
            given, any labeling works — equal codes group together and
            the result is scattered back to the input row order.
        min_periods / ddof: pandas semantics.
        backend: only the njit CPU path exists (see module docstring) —
            "auto" resolves to "cpu"; an explicit "cuda" raises (use the
            pandas fallback at the caller instead).

    Returns:
        (mean, std) float64 ndarrays aligned to ``values`` row order.
    """
    if backend == "cuda":
        raise RuntimeError(
            "expanding_stats_kernel has no CUDA path (NVVM fmad "
            "contraction breaks bit-parity on the recursive float "
            "chains; see the module docstring) — use backend='auto'/"
            "'cpu'")
    n = values.size
    if n == 0:
        empty = np.empty(0, dtype=np.float64)
        return empty, empty.copy()
    if codes is None:
        starts = np.zeros(1, dtype=np.int64)
        ends = np.full(1, n, dtype=np.int64)
        work_vals = values
        order = None
    else:
        from _common.df_utils.kernels.numba_rolling_quantile import (
            contiguous_bounds,
        )

        order = np.argsort(codes, kind="stable")
        starts, ends = contiguous_bounds(codes[order])
        work_vals = np.ascontiguousarray(values[order])
    n_groups = starts.size
    mean_w = np.empty(n, dtype=np.float64)
    std_w = np.empty(n, dtype=np.float64)
    _njit_expanding_stats(work_vals, starts, ends, mean_w, std_w,
                          min_periods, ddof, n_groups)
    if order is None:
        return mean_w, std_w
    mean = np.empty(n, dtype=np.float64)
    std = np.empty(n, dtype=np.float64)
    mean[order] = mean_w
    std[order] = std_w
    return mean, std


# ---------------------------------------------------------------------------
#  Prewarm registration (CPU only — no CUDA warm entry by design)
# ---------------------------------------------------------------------------

_WARM_VALS = np.arange(8, dtype=np.float64)
_WARM_VALS[3] = np.nan


def _warm_expanding_cpu() -> None:
    expanding_stats_kernel(_WARM_VALS, None, min_periods=2, backend="cpu")


NumbaCache.register(
    "kernels.numba_expanding.stats.cpu", _warm_expanding_cpu)
