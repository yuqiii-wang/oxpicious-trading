"""Numba CUDA/njit kernels — grouped rolling quantile + rank(pct).

Replaces the pandas CPU fallbacks behind ``grouped_rolling_quantile`` /
``grouped_rolling_rank_pct`` (_common.df_utils.rolling): cuDF 26.08 has
no ``Rolling.quantile`` / ``Rolling.rank`` at all, so under cudf.pandas
those two ops paid a CPU-pandas pass PER CALL (6,948 + 342 ``[cudf
fallback]`` lines across the temp_scripts logs; 36 CPU passes per
high_low_pct frame alone). The kernels run on the GPU via
``@cached_cuda_jit`` and on CPU via a ``@cached_njit(parallel=True)``
twin — BOTH disk-cached under ``NUMBA_CACHE_DIR`` (see
``_common.numba_cache``), so a fresh process loads them instead of
recompiling.

BIT-PARITY DESIGN (the load-bearing rule of this module): the kernels
perform NO float arithmetic — only NaN comparisons, window collection,
integer counting and order-statistic selection — and emit raw
quantities (``vlow`` / ``vhigh`` / ``frac``; ``less`` / ``equal`` /
``cnt``). The pandas formulas are assembled HOST-side in numpy, whose
elementwise IEEE float ops carry no FMA contraction. That matters
because numba's CUDA target compiles NVVM with fmad=true and silently
fuses ``a + b * c`` into one-rounding FMA — an empirical 81-row 1-ulp
drift vs the CPU twin (2026-12-02 probe) on the naive in-kernel form.
With selection-only kernels, GPU and CPU emit IDENTICAL raw quantities
and the single float assembly point is bit-exact vs pandas by
construction (formulas pinned against pandas 3.0.3 in
temp_scripts/probe_pandas_formulas.py, all bit-exact):

- window per row t = ``[t - W + 1 + offset, t + offset]`` clipped to
  the group, where ``offset = (W - 1) // 2 if center else 0`` (pandas
  pads ``offset`` NaNs in front for center=True);
- NaN window values are skipped and count against ``min_periods``;
- ALGORITHM — incremental sorted sliding window (one per group
  thread): each slide binary-searches the outgoing value out and the
  incoming value in (O(W) sequential shifts of doubles, tiny constant)
  instead of rescanning the window per row (the naive quickselect form
  lost ~16x to pandas' incremental skiplist at w=1260 on the 848k-row
  full-universe probe and won 5x at w=20 — the sorted window wins
  across the board). Quantile = direct sorted index reads; rank = two
  bound searches + a contiguous tie scan. Order statistics are the
  same VALUES pandas' skiplist serves, so the float assembly sees
  identical operands;
- quantile: ``pos = q * (cnt - 1)``, ``k = int(pos)``, ``frac = pos -
  k``; ``frac > 0`` → ``vlow + (vhigh - vlow) * frac`` (NOT the
  ``(1-frac)*vlow + frac*vhigh`` form — that differs in the last bit),
  else exactly ``vlow`` (np.where's SELECT keeps ``-0.0`` exact, an
  always-evaluated expression would flip it to ``+0.0``);
- rank(pct=True, method="average"): ``(less + (equal + 1) / 2.0) / cnt``
  in numpy int→float semantics, NaN current value → NaN out.

Parity bar: bit-identical to the pandas path (verified per-case in
temp_scripts/ab_numba_kernels.py — the repo's A/B md5 rule). One
deliberate scope line: ``center=True`` on the RANK kernel stays on the
pandas fallback — pandas' grouped rolling rank centers by flat-shifting
the concatenated result across group boundaries (temp_scripts/
debug_rank_center.py tiny matrix shows pct ranks > 1.0 at group tails —
contaminated output), while the kernel computes group-isolated centered
windows. ``center=True`` has zero production call sites (2026-12-02
grep of analysis/), so the fallback there changes nothing downstream.
The QUANTILE kernel owns ``center=True`` — pandas' quantile centering
is group-safe and matched the kernel bit-exactly in every case.

Host/device boundary (the ONE sanctioned unwrap): host float64 values +
host int64 group codes in → stable argsort → contiguous ``starts`` /
``ends`` → kernel (GPU: ``cuda.to_device`` / ``copy_to_host``; CPU:
njit ``prange``) → host assembly → scatter back to the original row
order. Callers build frames from the returned host arrays via the REAL
pandas ctors (``pd.Series._fsproxy_slow``), never
``pd.Series(ndarray, index=...)`` (the banned mid-flow hybrid).

Import order: importing THIS module imports numba (the decorators do),
so it is imported by ``bootstrap_runtime`` right after
``NumbaCache.ensure_cache_dir()`` pinned ``NUMBA_CACHE_DIR`` — never
before, and never without it. Prewarm entries are registered at module
level; ``NumbaCache.prewarm`` compiles them AFTER ``activate()`` (the
numba-state-lottery rule). GPU code paths additionally gate on
:func:`_common.numba_cache.cuda_is_available` so CPU-only hosts skip
cleanly.
"""
from __future__ import annotations

import math

import numpy as np
from numba import cuda, prange

from _common.numba_cache import (
    NumbaCache,
    cached_cuda_jit,
    cached_njit,
    cuda_is_available,
)

_THREADS = 256


# ---------------------------------------------------------------------------
#  Sorted-window primitives — one source, compiled per target
#  (incremental sliding window: O(log W) query + O(W) sequential shift
#  per slide, vs the naive O(W)-compare quickselect rescan per row —
#  pandas' own skiplist is incremental too, which is why it beat the
#  rescan form ~16x at w=1260 on the 848k-row full-universe probe)
# ---------------------------------------------------------------------------

def _lower_bound_impl(buf, size, v):
    """First index in sorted buf[0:size] with buf[idx] >= v."""
    lo = 0
    hi = size
    while lo < hi:
        mid = (lo + hi) >> 1
        if buf[mid] < v:
            lo = mid + 1
        else:
            hi = mid
    return lo


def _insert_sorted_impl(buf, size, v):
    """Insert v into sorted buf[0:size]; returns the new size. (The
    lower-bound search is inlined — a numba-compiled impl cannot call
    the plain python helper.)"""
    lo = 0
    hi = size
    while lo < hi:
        mid = (lo + hi) >> 1
        if buf[mid] < v:
            lo = mid + 1
        else:
            hi = mid
    j = size
    while j > lo:
        buf[j] = buf[j - 1]
        j -= 1
    buf[lo] = v
    return size + 1


def _remove_sorted_impl(buf, size, v):
    """Remove ONE occurrence of v from sorted buf[0:size] (must exist);
    returns the new size."""
    lo = 0
    hi = size
    while lo < hi:
        mid = (lo + hi) >> 1
        if buf[mid] < v:
            lo = mid + 1
        else:
            hi = mid
    j = lo
    while j < size - 1:
        buf[j] = buf[j + 1]
        j += 1
    return size - 1


_lower_bound_cpu = cached_njit(inline="always")(_lower_bound_impl)
_lower_bound_dev = cuda.jit(device=True, inline="always")(_lower_bound_impl)
_insert_sorted_cpu = cached_njit(inline="always")(_insert_sorted_impl)
_insert_sorted_dev = cuda.jit(device=True, inline="always")(
    _insert_sorted_impl)
_remove_sorted_cpu = cached_njit(inline="always")(_remove_sorted_impl)
_remove_sorted_dev = cuda.jit(device=True, inline="always")(
    _remove_sorted_impl)


# ---------------------------------------------------------------------------
#  CUDA kernels — one thread per contiguous group; raw quantities only;
#  incremental sorted sliding window (NaN inputs are never inserted and
#  never removed — the [lo_prev, lo) / [hi_prev, hi) advance loops skip
#  them symmetrically)
# ---------------------------------------------------------------------------

@cached_cuda_jit
def _cuda_quantile(values, starts, ends, vlow, vhigh, frac, scratch,
                   window, min_periods, q, offset, n_groups):
    """Emit per-row (vlow, vhigh, frac); scratch = n_groups * window
    (each thread's row holds its group's sorted window, size <= window)."""
    g = cuda.grid(1)
    if g >= n_groups:
        return
    start = starts[g]
    end = ends[g]
    base = g * window
    buf = scratch[base:base + window]
    size = 0
    lo_prev = start
    hi_prev = start
    for t in range(start, end):
        lo = t - window + 1 + offset
        hi = t + offset + 1
        if lo < start:
            lo = start
        if hi > end:
            hi = end
        j = lo_prev
        while j < lo:  # values leaving the window
            v = values[j]
            if v == v:
                size = _remove_sorted_dev(buf, size, v)
            j += 1
        j = hi_prev
        while j < hi:  # values entering the window
            v = values[j]
            if v == v:
                size = _insert_sorted_dev(buf, size, v)
            j += 1
        lo_prev = lo
        hi_prev = hi
        if size >= min_periods:
            pos = q * (size - 1)
            k = int(pos)
            fr = pos - k
            sel = buf[k]
            vlow[t] = sel
            frac[t] = fr
            if fr > 0.0 and k + 1 < size:
                vhigh[t] = buf[k + 1]
            else:
                vhigh[t] = sel
        else:
            vlow[t] = math.nan
            vhigh[t] = math.nan
            frac[t] = 0.0


@cached_cuda_jit
def _cuda_rank_pct(values, starts, ends, less_arr, equal_arr, cnt_arr,
                   scratch, window, min_periods, offset, n_groups):
    """Emit per-row (less, equal, cnt) integer counts. The sorted window
    makes the counts two binary searches; the buffer itself is write
    state (kept sorted for the slides, read for the searches)."""
    g = cuda.grid(1)
    if g >= n_groups:
        return
    start = starts[g]
    end = ends[g]
    base = g * window
    buf = scratch[base:base + window]
    size = 0
    lo_prev = start
    hi_prev = start
    for t in range(start, end):
        lo = t - window + 1 + offset
        hi = t + offset + 1
        if lo < start:
            lo = start
        if hi > end:
            hi = end
        j = lo_prev
        while j < lo:
            v = values[j]
            if v == v:
                size = _remove_sorted_dev(buf, size, v)
            j += 1
        j = hi_prev
        while j < hi:
            v = values[j]
            if v == v:
                size = _insert_sorted_dev(buf, size, v)
            j += 1
        lo_prev = lo
        hi_prev = hi
        cur = values[t]
        if cur == cur:
            less = _lower_bound_dev(buf, size, cur)
            # equal values are contiguous in the sorted window starting
            # at the lower bound
            equal = 0
            while less + equal < size and buf[less + equal] == cur:
                equal += 1
            less_arr[t] = less
            equal_arr[t] = equal
            cnt_arr[t] = size
        else:
            less_arr[t] = 0
            equal_arr[t] = 0
            cnt_arr[t] = 0


# ---------------------------------------------------------------------------
#  CPU twins — prange over groups (the GPU-less host path); the SAME
#  raw-quantity emission, so both backends share one assembly formula
# ---------------------------------------------------------------------------

@cached_njit(parallel=True, nogil=True)
def _njit_quantile(values, starts, ends, vlow, vhigh, frac, window,
                   min_periods, q, offset, n_groups):
    for g in prange(n_groups):
        start = starts[g]
        end = ends[g]
        buf = np.empty(window)  # per-iteration allocation: thread-private
        size = 0
        lo_prev = start
        hi_prev = start
        for t in range(start, end):
            lo = t - window + 1 + offset
            hi = t + offset + 1
            if lo < start:
                lo = start
            if hi > end:
                hi = end
            j = lo_prev
            while j < lo:
                v = values[j]
                if v == v:
                    size = _remove_sorted_cpu(buf, size, v)
                j += 1
            j = hi_prev
            while j < hi:
                v = values[j]
                if v == v:
                    size = _insert_sorted_cpu(buf, size, v)
                j += 1
            lo_prev = lo
            hi_prev = hi
            if size >= min_periods:
                pos = q * (size - 1)
                k = int(pos)
                fr = pos - k
                sel = buf[k]
                vlow[t] = sel
                frac[t] = fr
                if fr > 0.0 and k + 1 < size:
                    vhigh[t] = buf[k + 1]
                else:
                    vhigh[t] = sel
            else:
                vlow[t] = math.nan
                vhigh[t] = math.nan
                frac[t] = 0.0


@cached_njit(parallel=True, nogil=True)
def _njit_rank_pct(values, starts, ends, less_arr, equal_arr, cnt_arr,
                   window, min_periods, offset, n_groups):
    for g in prange(n_groups):
        start = starts[g]
        end = ends[g]
        buf = np.empty(window)
        size = 0
        lo_prev = start
        hi_prev = start
        for t in range(start, end):
            lo = t - window + 1 + offset
            hi = t + offset + 1
            if lo < start:
                lo = start
            if hi > end:
                hi = end
            j = lo_prev
            while j < lo:
                v = values[j]
                if v == v:
                    size = _remove_sorted_cpu(buf, size, v)
                j += 1
            j = hi_prev
            while j < hi:
                v = values[j]
                if v == v:
                    size = _insert_sorted_cpu(buf, size, v)
                j += 1
            lo_prev = lo
            hi_prev = hi
            cur = values[t]
            if cur == cur:
                less = _lower_bound_cpu(buf, size, cur)
                equal = 0
                while less + equal < size and buf[less + equal] == cur:
                    equal += 1
                less_arr[t] = less
                equal_arr[t] = equal
                cnt_arr[t] = size
            else:
                less_arr[t] = 0
                equal_arr[t] = 0
                cnt_arr[t] = 0


# ---------------------------------------------------------------------------
#  Host assembly — the ONLY float arithmetic, in numpy (no contraction)
# ---------------------------------------------------------------------------

def _assemble_quantile(vlow, vhigh, frac) -> np.ndarray:
    """pandas roll_quantile linear interpolation, bit-exact. np.where
    SELECTS (never blends): frac<=0 rows return vlow bit-exactly, so a
    -0.0 window value stays -0.0."""
    return np.where(frac > 0.0, vlow + (vhigh - vlow) * frac, vlow)


def _assemble_rank_pct(less, equal, cnt, min_periods) -> np.ndarray:
    """pandas roll_rank(pct=True, method='average'): numpy int→float
    semantics elementwise — the probe-pinned exact expression."""
    out = np.full(less.shape, np.nan)
    valid = cnt >= min_periods
    out[valid] = (
        less[valid].astype(np.float64)
        + (equal[valid] + 1) / 2.0
    ) / cnt[valid].astype(np.float64)
    return out


# ---------------------------------------------------------------------------
#  Bridges — host ndarray in, host ndarray out (ONE boundary unwrap)
# ---------------------------------------------------------------------------

def contiguous_bounds(sorted_codes: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(starts, ends) exclusive row bounds of each equal-code block.

    ``sorted_codes``: int64 codes already grouped together (stable sort);
    the rsi.py ``_host_group_bounds`` idiom. Empty input → empty bounds.
    """
    n = sorted_codes.size
    if n == 0:
        empty = np.empty(0, dtype=np.int64)
        return empty, empty.copy()
    change = np.empty(n, dtype=np.bool_)
    change[0] = True
    np.not_equal(sorted_codes[1:], sorted_codes[:-1], out=change[1:])
    pos = np.flatnonzero(change).astype(np.int64)
    starts = pos
    ends = np.append(pos[1:], n).astype(np.int64)
    return starts, ends


def _row_order(codes: np.ndarray) -> np.ndarray:
    """Stable argsort grouping equal codes together (order within a group
    is appearance order — exactly the ``groupby(sort=False).rolling``
    contract; group ORDER itself is irrelevant, groups are independent)."""
    return np.argsort(codes, kind="stable")


def _run_quantile(values, codes, *, window, min_periods, q, center,
                  backend) -> np.ndarray:
    n = values.size
    order = _row_order(codes)
    starts, ends = contiguous_bounds(codes[order])
    n_groups = starts.size
    offset = (window - 1) // 2 if center else 0
    sorted_vals = np.ascontiguousarray(values[order])
    if backend == "cuda":
        from numba import cuda as _cuda

        blocks = max((n_groups + _THREADS - 1) // _THREADS, 1)
        dev_vlow = _cuda.device_array(n, dtype=np.float64)
        dev_vhigh = _cuda.device_array(n, dtype=np.float64)
        dev_frac = _cuda.device_array(n, dtype=np.float64)
        _cuda_quantile[blocks, _THREADS](
            _cuda.to_device(sorted_vals), _cuda.to_device(starts),
            _cuda.to_device(ends), dev_vlow, dev_vhigh, dev_frac,
            _cuda.device_array(max(n_groups, 1) * window, dtype=np.float64),
            window, min_periods, q, offset, n_groups,
        )
        vlow = dev_vlow.copy_to_host()
        vhigh = dev_vhigh.copy_to_host()
        frac = dev_frac.copy_to_host()
    else:
        vlow = np.empty(n, dtype=np.float64)
        vhigh = np.empty(n, dtype=np.float64)
        frac = np.empty(n, dtype=np.float64)
        _njit_quantile(sorted_vals, starts, ends, vlow, vhigh, frac,
                       window, min_periods, q, offset, n_groups)
    sorted_out = _assemble_quantile(vlow, vhigh, frac)
    out = np.empty(n, dtype=np.float64)
    out[order] = sorted_out
    return out


def _run_rank_pct(values, codes, *, window, min_periods, center,
                  backend) -> np.ndarray:
    n = values.size
    order = _row_order(codes)
    starts, ends = contiguous_bounds(codes[order])
    n_groups = starts.size
    offset = (window - 1) // 2 if center else 0
    sorted_vals = np.ascontiguousarray(values[order])
    if backend == "cuda":
        from numba import cuda as _cuda

        blocks = max((n_groups + _THREADS - 1) // _THREADS, 1)
        dev_less = _cuda.device_array(n, dtype=np.int64)
        dev_equal = _cuda.device_array(n, dtype=np.int64)
        dev_cnt = _cuda.device_array(n, dtype=np.int64)
        dev_scratch = _cuda.device_array(
            max(n_groups, 1) * window, dtype=np.float64)
        _cuda_rank_pct[blocks, _THREADS](
            _cuda.to_device(sorted_vals), _cuda.to_device(starts),
            _cuda.to_device(ends), dev_less, dev_equal, dev_cnt,
            dev_scratch, window, min_periods, offset, n_groups,
        )
        less = dev_less.copy_to_host()
        equal = dev_equal.copy_to_host()
        cnt = dev_cnt.copy_to_host()
    else:
        less = np.zeros(n, dtype=np.int64)
        equal = np.zeros(n, dtype=np.int64)
        cnt = np.zeros(n, dtype=np.int64)
        _njit_rank_pct(sorted_vals, starts, ends, less, equal, cnt,
                       window, min_periods, offset, n_groups)
    sorted_out = _assemble_rank_pct(less, equal, cnt, min_periods)
    out = np.empty(n, dtype=np.float64)
    out[order] = sorted_out
    return out


def grouped_rolling_quantile_kernel(
    values: np.ndarray,
    codes: np.ndarray,
    *,
    window: int,
    min_periods: int,
    q: float,
    center: bool = False,
    backend: str = "auto",
) -> np.ndarray:
    """Grouped rolling quantile over host arrays (bit-identical to pandas).

    Args:
        values: float64 host ndarray, NaNs kept (the one boundary unwrap
            the caller does via ``host_array``).
        codes: int64 group code per row (same length) — any labeling;
            equal codes group together.
        window / min_periods / q / center: pandas rolling semantics.
        backend: "auto" (CUDA when available), "cuda" or "cpu".

    Returns:
        float64 ndarray aligned to ``values`` row order.
    """
    if backend == "auto":
        backend = "cuda" if cuda_is_available() else "cpu"
    if values.size == 0:
        return values.astype(np.float64, copy=True)
    return _run_quantile(values, codes, window=window,
                         min_periods=min_periods, q=q, center=center,
                         backend=backend)


def grouped_rolling_rank_pct_kernel(
    values: np.ndarray,
    codes: np.ndarray,
    *,
    window: int,
    min_periods: int,
    center: bool = False,
    backend: str = "auto",
) -> np.ndarray:
    """Grouped rolling rank(pct=True) over host arrays (see the quantile
    bridge — same contract; integer counting only, no scratch).

    ``center=True`` is NOT supported here (raises): pandas' grouped
    rolling rank centers by flat-shifting results across group
    boundaries — contaminated output the kernel will not replicate
    (module docstring); callers route that case to the pandas path."""
    if center:
        raise ValueError(
            "grouped_rolling_rank_pct_kernel: center=True unsupported "
            "(pandas grouped-center rank is boundary-contaminated; use "
            "the pandas path)")
    if backend == "auto":
        backend = "cuda" if cuda_is_available() else "cpu"
    if values.size == 0:
        return values.astype(np.float64, copy=True)
    return _run_rank_pct(values, codes, window=window,
                         min_periods=min_periods, center=center,
                         backend=backend)


# ---------------------------------------------------------------------------
#  Prewarm registration — tiny end-to-end compiles at bootstrap
# ---------------------------------------------------------------------------

_WARM_VALS = np.arange(8, dtype=np.float64)
_WARM_VALS[3] = np.nan
_WARM_CODES = np.array([0, 0, 0, 0, 1, 1, 1, 1], dtype=np.int64)


def _warm_quantile_cpu() -> None:
    grouped_rolling_quantile_kernel(
        _WARM_VALS, _WARM_CODES, window=3, min_periods=1, q=0.5,
        backend="cpu")


def _warm_quantile_cuda() -> None:
    if not cuda_is_available():
        return
    grouped_rolling_quantile_kernel(
        _WARM_VALS, _WARM_CODES, window=3, min_periods=1, q=0.5,
        backend="cuda")


def _warm_rank_cpu() -> None:
    grouped_rolling_rank_pct_kernel(
        _WARM_VALS, _WARM_CODES, window=3, min_periods=1, backend="cpu")


def _warm_rank_cuda() -> None:
    if not cuda_is_available():
        return
    grouped_rolling_rank_pct_kernel(
        _WARM_VALS, _WARM_CODES, window=3, min_periods=1, backend="cuda")


NumbaCache.register(
    "kernels.numba_rolling_quantile.quantile.cpu", _warm_quantile_cpu)
NumbaCache.register(
    "kernels.numba_rolling_quantile.quantile.cuda", _warm_quantile_cuda)
NumbaCache.register(
    "kernels.numba_rolling_quantile.rank_pct.cpu", _warm_rank_cpu)
NumbaCache.register(
    "kernels.numba_rolling_quantile.rank_pct.cuda", _warm_rank_cuda)
