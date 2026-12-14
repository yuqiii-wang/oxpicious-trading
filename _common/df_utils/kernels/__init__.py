"""CUDA kernel bridges for _common.df_utils (the shared compute layer).

One ``<formula>.cpp`` NVRTC kernel + ``<formula>.py`` cupy bridge per
formula family, mirroring the ``builds/_algo_kernels`` layout. Import
the bridges LAZILY from inside a try/except GPU branch — module import
triggers NVRTC compilation and requires an active GPU.

This package's ``__init__`` deliberately imports NOTHING: every
``_common.df_utils`` consumer (CPU hosts included) executes it, so the
cupy import must stay behind the callers' lazy bridges.

- ``ewm``: grouped EWM mean (adjust=False, ignore_na=True, per-group
  ``min_periods``) — the Wilder-smoothing kernel shared by
  ``analysis.mov_ave_spread.steps.rsi`` (the mov_ave_rsi build) and
  ``analysis.trends.trend_state`` (the RSI re-entry trend classifier);
  replaces the pandas ``groupby.ewm`` CPU fallback (32 fallback
  lines/run on 6.6M stock rows). MOVED 2026-10-15 from
  ``analysis.mov_ave_spread._kernels`` (verbatim kernel + bridge; the
  second consumer made it a shared-library primitive).

The ``numba_*.py`` modules are the numba side of the shelf (2026-12-02)
— ``@cached_cuda_jit`` GPU kernels + ``@cached_njit(parallel=True)``
CPU twins, both DISK-CACHED under ``NUMBA_CACHE_DIR`` (see
``_common.numba_cache``), registered for the bootstrap prewarm via the
kernel-shelf imports in ``bootstrap_runtime`` (unlike the cupy bridges
they must be imported at startup, after ``NUMBA_CACHE_DIR`` is pinned
and the cudf hook is installed, so their registrations precede
``NumbaCache.prewarm``):

- ``numba_rolling_quantile``: grouped rolling quantile + rank(pct) —
  the sorted-window kernel behind ``rolling.py``'s
  ``grouped_rolling_quantile`` / ``grouped_rolling_rank_pct``
  (replacing ~7,300 ``Rolling.quantile``/``Rolling.rank`` cudf
  fallbacks per run). CUDA kernels emit RAW quantities only (counts,
  selections) — the pandas float formulas are assembled host-side in
  numpy, because NVVM's fmad contraction shifts float chains by 1 ulp.
- ``numba_expanding``: grouped expanding mean/std (pandas'
  ``add_mean``/``add_var`` replicated exactly, Kahan-compensated
  Welford included). CPU-NJIT ONLY by design: the recursive float
  chains cannot dodge the fmad contraction on GPU.
"""
