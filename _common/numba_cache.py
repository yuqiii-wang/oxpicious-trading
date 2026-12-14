"""Numba JIT disk-cache infrastructure — stable ``NUMBA_CACHE_DIR`` + prewarm seam.

numba compiles each ``@njit`` function lazily, per type signature, on
first call: bytecode → numba IR → LLVM IR → machine code, loaded into
the process through LLVM's JIT memory manager. Nothing is written to
disk by default — the compiled code dies with the process, so every new
process pays the compile burst again (the multi-core CPU spikes seen
during long pipeline runs, 2026-11-30 hedge_pairs study). This module
wires the supported persistence path:

  1. ``NUMBA_CACHE_DIR`` is pinned to ``<repo>/.cache/numba`` by
     :meth:`NumbaCache.ensure_cache_dir`, called from
     :func:`_common.data_pipeline.bootstrap_runtime` (every analysis /
     builds entry point) and from ``maybe_enable_cudf_pandas`` (the
     direct ``activate()`` callers). With ``cache=True`` numba writes
     the compiled object (``.nbc``) + index (``.nbi``) there, and a
     fresh process loads them instead of recompiling — the "static lib
     without the AOT tax" (``numba.pycc`` was removed in 0.59; the AOT
     redesign is still experimental upstream).
  2. Kernels register a zero-arg warm callable with
     :meth:`NumbaCache.register`; :meth:`NumbaCache.prewarm` runs them
     once at bootstrap (after ``activate()``), so the compile burst
     happens before compute instead of mid-pipeline. Empty registry
     (the state until the first kernel lands) = logged no-op.

CONVENTION (enforced mechanically by :func:`cached_njit` /
:func:`cached_cuda_jit`, not by review):

- every ``@njit`` kernel in this repo is declared ``@cached_njit`` (or
  ``@cached_njit(parallel=True, ...)``) — ``cache=True`` is mandatory;
- every ``@cuda.jit`` kernel is declared ``@cached_cuda_jit`` the same
  way — CUDA supports the disk cache since numba 0.57 (verified on
  numba 0.61.2 / RTX 5090 sm_120, 2026-12-02 probe:
  ``temp_scripts/probe_numba_cuda_cache.py``); its cache entries are
  ADDITIONALLY keyed by the GPU's compute capability, so they load only
  on the same GPU generation that built them (the CPU cache's
  CPU-feature key, mirrored);
- after defining kernels, register one warm entry per kernel so
  ``bootstrap_runtime`` compiles it at startup;
- never ``import numba`` before ``bootstrap_runtime()`` / ``activate()``
  has pinned ``NUMBA_CACHE_DIR`` — numba reads the env var when a cached
  function first compiles, so an earlier import risks building a stray
  ``__pycache__`` cache that the pinned directory never sees.

The cache is keyed by source hash + signature + numba/LLVM version +
CPU features: a conda-env upgrade invalidates it cleanly, and a cache
built here never loads into a different toolchain.

stdlib + pydantic only at module level — no pandas/cudf/numba import,
preserving the import-order contract of ``bootstrap_runtime`` (the
``pre_check.py`` pattern).
"""
from __future__ import annotations

import logging
import os
import time
from functools import lru_cache
from pathlib import Path
from typing import Callable, ClassVar

from pydantic import BaseModel

__all__ = [
    "NumbaCache",
    "PrewarmEntry",
    "cached_njit",
    "cached_cuda_jit",
    "cuda_is_available",
]


class PrewarmEntry(BaseModel):
    """One registered warm-up: description + zero-arg callable.

    The callable must exercise the kernel end-to-end on tiny dummy data
    (compile + first execution), e.g.
    ``NumbaCache.register("mov_ave._kernels.roll_cor",
    lambda: _roll_cor(np.zeros(8), np.zeros(8)))``.
    """

    desc: str
    warm: Callable[[], None]


class NumbaCache:
    """Class-level registry + env pinning for the numba disk cache.

    All state is class-level: this configures the process, it is never
    instantiated.
    """

    _REGISTRY: ClassVar[list[PrewarmEntry]] = []
    _REGISTERED: ClassVar[set[str]] = set()
    _WARMED: ClassVar[set[str]] = set()

    @classmethod
    def cache_dir(cls) -> Path:
        """The pinned cache directory (``<repo>/.cache/numba``)."""
        return Path(__file__).resolve().parents[1] / ".cache" / "numba"

    @classmethod
    def ensure_cache_dir(cls) -> Path:
        """Pin ``NUMBA_CACHE_DIR`` (setdefault — an explicit env value
        wins) and create the directory.

        Idempotent; safe before any numba import. Returns the directory.
        """
        path = cls.cache_dir()
        os.environ.setdefault("NUMBA_CACHE_DIR", str(path))
        path.mkdir(parents=True, exist_ok=True)
        return path

    @classmethod
    def register(cls, desc: str, warm: Callable[[], None]) -> None:
        """Register one zero-arg warm callable under a short description.

        Call at module level right after the kernel definitions; the
        callable runs in ``prewarm`` (best-effort, never fatal).
        Deduplicated by ``desc`` so re-imports are idempotent.
        """
        if desc in cls._REGISTERED:
            return
        cls._REGISTERED.add(desc)
        cls._REGISTRY.append(PrewarmEntry(desc=desc, warm=warm))

    @classmethod
    def prewarm(cls, logger: logging.Logger | None = None) -> None:
        """Compile the registered (not-yet-warmed) kernels once, before
        compute.

        Incremental & idempotent: tracks warmed entry descriptions in
        ``_WARMED``, so domain entry points (e.g. strategy training) can
        import domain kernel modules after ``bootstrap_runtime()`` and
        call ``NumbaCache.prewarm()`` again to warm ONLY the newly
        registered kernels without re-running already-warmed entries.
        Empty / all-warmed registry → silent no-op. Best-effort by
        contract: a failing entry is reported, never raised. The
        ``logger`` parameter is retained for API compatibility.
        """
        del logger  # retained param; see docstring — stdout prints only
        pending = [e for e in cls._REGISTRY if e.desc not in cls._WARMED]
        if not pending:
            return
        try:
            import numba
        except Exception as exc:
            print(
                f"[numba prewarm] skipped (numba import failed: "
                f"{type(exc).__name__}: {exc})", flush=True,
            )
            return

        print(
            f"[numba prewarm] warming {len(pending)} kernels "
            f"(NUMBA_CACHE_DIR={os.environ.get('NUMBA_CACHE_DIR', '<unset>')})",
            flush=True,
        )
        ok = failed = 0
        started = time.perf_counter()
        for entry in pending:
            t0 = time.perf_counter()
            try:
                entry.warm()
            except Exception as exc:
                failed += 1
                print(
                    f"[numba prewarm] FAILED {entry.desc} "
                    f"({type(exc).__name__}: {exc})", flush=True,
                )
            else:
                ok += 1
                cls._WARMED.add(entry.desc)
                print(
                    f"[numba prewarm] {entry.desc} in "
                    f"{(time.perf_counter() - t0) * 1000.0:.1f} ms",
                    flush=True,
                )
        print(
            f"[numba prewarm] done — {ok} ok, {failed} failed in "
            f"{time.perf_counter() - started:.1f} s (numba {numba.__version__})",
            flush=True,
        )


def cached_njit(*dargs, **dkwargs):
    """``numba.njit`` pass-through that always enables the disk cache.

    Both forms work::

        @cached_njit
        def _kernel(x): ...

        @cached_njit(parallel=True, nogil=True)
        def _kernel(x): ...

    ``cache=True`` is forced (setdefault) — the repo convention; pass a
    signature string positionally exactly as with plain ``njit``. The
    compiled objects land under ``NUMBA_CACHE_DIR`` (pinned by
    :meth:`NumbaCache.ensure_cache_dir`), so a fresh process loads them
    instead of recompiling. The forwarding args are deliberately
    untyped — they are numba's own dynamic ``njit`` signature surface.
    """
    from numba import njit

    if len(dargs) == 1 and callable(dargs[0]) and not dkwargs:
        # bare form: @cached_njit
        return njit(cache=True)(dargs[0])

    def wrap(fn):
        dkwargs.setdefault("cache", True)
        return njit(*dargs, **dkwargs)(fn)

    return wrap


@lru_cache(maxsize=1)
def cuda_is_available() -> bool:
    """Cached, never-raising probe of numba CUDA availability.

    Guards every CUDA warm callable and dispatcher branch (the repo's
    GPU stack exists only under Linux/WSL — see
    ``_common.df_utils._detector``; native Windows short-circuits to
    CPU). Cached: the CUDA context is process-stable.
    """
    try:
        from numba import cuda

        return bool(cuda.is_available())
    except Exception:
        return False


def cached_cuda_jit(*dargs, **dkwargs):
    """``numba.cuda.jit`` pass-through that always enables the disk cache.

    Both forms work::

        @cached_cuda_jit
        def _kernel(x, out): ...          # launched as _kernel[grid, block](...)

        @cached_cuda_jit(device=True, inline="always")
        def _helper(a, n, k): ...         # inlined device helper

    ``cache=True`` is forced (setdefault) — the same convention as
    :func:`cached_njit`, so CUDA kernels persist their compiled cubins
    under ``NUMBA_CACHE_DIR`` and a fresh process loads them instead of
    re-running NVVM (the GPU twin of the per-process JIT burst). Cache
    entries are keyed by compute capability as well — same-GPU-generation
    reuse, mirroring the CPU cache's feature key. Device helpers that
    are inlined into a cached kernel need no ``cache`` of their own (the
    kernel's cubin already contains them); standalone device dispatchers
    MAY pass ``cache=True`` explicitly. The forwarding args are
    deliberately untyped — numba's own dynamic ``cuda.jit`` surface.
    """
    from numba import cuda

    if len(dargs) == 1 and callable(dargs[0]) and not dkwargs:
        # bare form: @cached_cuda_jit
        return cuda.jit(cache=True)(dargs[0])

    def wrap(fn):
        dkwargs.setdefault("cache", True)
        return cuda.jit(*dargs, **dkwargs)(fn)

    return wrap
