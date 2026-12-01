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

CONVENTION (enforced mechanically by :func:`cached_njit`, not by review):

- every ``@njit`` kernel in this repo is declared ``@cached_njit`` (or
  ``@cached_njit(parallel=True, ...)``) — ``cache=True`` is mandatory;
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
from pathlib import Path
from typing import Callable, ClassVar

from pydantic import BaseModel

__all__ = ["NumbaCache", "PrewarmEntry", "cached_njit"]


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
        """
        cls._REGISTRY.append(PrewarmEntry(desc=desc, warm=warm))

    @classmethod
    def prewarm(cls, logger: logging.Logger | None = None) -> None:
        """Compile the registered kernels once, before compute.

        Empty registry → debug no-op (the steady state until the first
        kernel lands; costs one log line). Otherwise lazily imports
        numba (first JIT context — under cudf.pandas it is already
        loaded by cudf itself), runs each warm callable, and logs a
        per-entry + summary timing to stdout and the daily service log
        (via :mod:`_common.log_setup`). Best-effort by contract: a
        failing entry is logged, never raised.
        """
        log = logger or logging.getLogger(__name__)
        if not cls._REGISTRY:
            log.debug("numba prewarm: no kernels registered (no-op)")
            return
        try:
            import numba
        except Exception as exc:
            log.warning(
                "numba prewarm: skipped (numba import failed: %s: %s)",
                type(exc).__name__,
                exc,
            )
            return

        log.info(
            "numba prewarm: warming %d kernels (NUMBA_CACHE_DIR=%s)",
            len(cls._REGISTRY),
            os.environ.get("NUMBA_CACHE_DIR", "<unset>"),
        )
        ok = failed = 0
        started = time.perf_counter()
        for entry in cls._REGISTRY:
            t0 = time.perf_counter()
            try:
                entry.warm()
            except Exception as exc:
                failed += 1
                log.warning(
                    "numba prewarm: FAILED %s (%s: %s)",
                    entry.desc,
                    type(exc).__name__,
                    exc,
                )
            else:
                ok += 1
                log.info(
                    "numba prewarm: %s in %.1f ms",
                    entry.desc,
                    (time.perf_counter() - t0) * 1000.0,
                )
        log.info(
            "numba prewarm: done — %d ok, %d failed in %.1f s (numba %s)",
            ok,
            failed,
            time.perf_counter() - started,
            numba.__version__,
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
