"""The PyMuPDF layout engine's RUNTIME policy — how many threads its
ONNX models may use and which device runs them.

Why it exists (user-directed 2026-12-13: "do not use large num of
threads, it crashes the system sometimes"): pymupdf4llm 2.2 routes
every ``to_markdown`` through its layout engine — three ONNX models —
and every ``onnxruntime.InferenceSession`` the engine builds opens
thread pools sized to the MACHINE (93-94 threads on the 24-core host);
numpy's BLAS pool adds its own (about 24 more). One whole-document
report conversion then ran 22 cores for up to an hour at the end of a
code's walk (2026-12-13 study: about 1,500 CPU-seconds per report). The
models' output does not depend on the thread count — byte-identical at
1, 4 and default threads; 48/48 reports extract the same holder and
dividend rows — so the policy caps BOTH pools at one thread by default
(about 55 CPU-seconds per 200-page report, a peak of 2-4 threads).

The device: ``cuda`` runs the same models on ONNX Runtime's CUDA
Execution Provider (about half the CPU-seconds again, a peak of 6-8
threads). That needs the ``onnxruntime-gpu`` wheel, which cannot
coexist with the CPU wheel in one environment — the converter runs it
from its own runtime interpreter (:mod:`.gpu_runtime`). In a process
whose onnxruntime build has no CUDA provider the request falls back to
the CPU, capped.

Install ONCE per process, before the first ``pymupdf4llm`` import: the
engine builds its sessions lazily at its first use, and every session
built after :meth:`LayoutRuntimePolicy.install` inherits the policy.
"""
from __future__ import annotations

import ctypes
import logging
import os
import sys
from typing import ClassVar, Literal, Optional

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

#: The ONNX threads one layout session may use (intra-op; inter-op is
#: always one). 1 = the calling thread does the work and no pool at all
#: is created.
DEFAULT_LAYOUT_THREADS = 1

#: cpu = the CPU provider, capped | cuda = the CUDA provider when the
#: process's onnxruntime build has it, else the CPU, capped | auto =
#: cuda when the GPU runtime is available, else cpu — resolved by the
#: converter (:mod:`.gpu_runtime`), never by this module.
LayoutDevice = Literal["cpu", "cuda", "auto"]

#: What a converter started without an explicit device asks for.
DEFAULT_LAYOUT_DEVICE: LayoutDevice = "auto"

# Session config keys that stop a pool thread from spin-waiting for work
# (a key this onnxruntime build lacks is skipped).
_NO_SPIN_KEYS = ("session.intra_op.allow_spinning",
                 "session.inter_op.allow_spinning")

# Where PyMuPDF's layout package keeps its ONNX models (``pymupdf/layout/
# resources/onnx/``) — a session built from a file under the package is
# the layout engine's own.
_LAYOUT_MODEL_DIR = "pymupdf/layout/"

#: The CUDA memory ONE layout session's arena may hold when no lane
#: admission sized it (a process that runs the models on CUDA by hand):
#: the most the GPU lane grants a session (:mod:`.vram_lane`). ONNX
#: Runtime's CUDA arena has no upper bound by default and never shrinks;
#: a session converts the widest reports within 512 MiB (2026-12-14
#: measurement, output byte-identical to the uncapped run).
CUDA_GPU_MEM_LIMIT_BYTES = 1 << 30

#: The session's device options for a given arena limit.
_CUDA_PROVIDER_OPTIONS = {"gpu_mem_limit": CUDA_GPU_MEM_LIMIT_BYTES}

# The BLAS pool numpy loads is sized by these at library load.
BLAS_THREAD_ENV = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")

# OpenBLAS's runtime setter — the wheel builds suffix their symbols, the
# conda build does not.
_OPENBLAS_SETTERS = ("openblas_set_num_threads64_",
                     "openblas_set_num_threads")


class LayoutRuntimePolicy(BaseModel):
    """One process's layout-engine runtime: the ONNX thread cap and the
    device. Built from :class:`models.PdfToMdConfig` by the exact-lane
    backend and installed before that backend's first conversion."""

    threads: int = Field(default=DEFAULT_LAYOUT_THREADS, ge=1, le=8)
    device: Literal["cpu", "cuda"] = Field(default="cpu")
    #: The CUDA memory one layout session's arena may hold — the GPU
    #: lane's child passes the budget it was admitted with
    #: (:mod:`.vram_lane`); the lane can then never hold more of the card
    #: than it was admitted for.
    gpu_mem_limit: int = Field(default=CUDA_GPU_MEM_LIMIT_BYTES, gt=0)

    #: the device the models of THIS process run on — None until the
    #: first :meth:`install` (a class attribute: the policy is a
    #: per-process fact, shared by every backend of the process)
    _INSTALLED: ClassVar[Optional[str]] = None

    def install(self) -> str:
        """Cap every ONNX session and the BLAS pool this process builds
        from now on; returns the device the models run on — ``cuda``
        only when asked for AND the process's onnxruntime build has the
        provider. A later call in the same process is a no-op returning
        the first call's device.

        Every session of the process is capped, whichever library builds
        it. The device is chosen for the layout ENGINE's own models —
        the ones shipping inside PyMuPDF's layout package: the engine
        builds their sessions when its package is first imported, asking
        for the CPU (its GPU switch is a constructor argument that
        pymupdf4llm 2.2 never passes), so the session is given the CUDA
        provider here. Any other session (markitdown's file-type
        detector, on the hybrid lane) runs where its library asked."""
        if LayoutRuntimePolicy._INSTALLED is not None:
            return LayoutRuntimePolicy._INSTALLED
        self.limit_blas(self.threads)
        import onnxruntime as ort

        use_cuda = (self.device == "cuda"
                    and "CUDAExecutionProvider" in ort.get_available_providers())
        real = ort.InferenceSession

        def session(model, sess_options=None, *args, **kwargs):
            so = (sess_options if sess_options is not None
                  else ort.SessionOptions())
            so.intra_op_num_threads = self.threads
            so.inter_op_num_threads = 1
            for key in _NO_SPIN_KEYS:
                try:
                    so.add_session_config_entry(key, "0")
                except Exception:  # noqa: BLE001 — a key this build lacks
                    pass
            if use_cuda and _LAYOUT_MODEL_DIR in str(model).replace(
                    "\\", "/").lower():
                kwargs["providers"] = [
                    ("CUDAExecutionProvider",
                     {**_CUDA_PROVIDER_OPTIONS,
                      "gpu_mem_limit": self.gpu_mem_limit}),
                    "CPUExecutionProvider"]
            return real(model, so, *args, **kwargs)

        ort.InferenceSession = session  # type: ignore[assignment,misc]
        device = "cuda" if use_cuda else "cpu"
        LayoutRuntimePolicy._INSTALLED = device
        logger.info("[pdf2md] layout engine runtime: %s — %d ONNX "
                    "thread(s) per session, BLAS pools at %d%s", device,
                    self.threads, self.threads,
                    "" if not use_cuda else ", each session's CUDA arena "
                    f"capped at {self.gpu_mem_limit / (1 << 30):.2f} GiB")
        return device

    @classmethod
    def limit_blas(cls, threads: int) -> None:
        """numpy's BLAS pool. The environment variables size it when the
        library loads, so they bind a process that has not imported
        numpy yet (the GPU runtime's child process); one that has — a
        downloader mid-run — needs the runtime setter instead."""
        for name in BLAS_THREAD_ENV:
            os.environ[name] = str(threads)
        if "numpy" not in sys.modules:
            return
        try:
            from threadpoolctl import threadpool_limits

            threadpool_limits(limits=threads, user_api="blas")
            return
        except Exception:  # noqa: BLE001 — not installed, or a BLAS it cannot see
            pass
        for symbol in _OPENBLAS_SETTERS:
            try:
                setter = getattr(ctypes.CDLL(None), symbol)
            except AttributeError:
                continue
            setter.argtypes = [ctypes.c_int]
            setter.restype = None
            setter(threads)
            return
