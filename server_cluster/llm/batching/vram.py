"""server_cluster.llm.batching.vram — what a batch may claim of the
device memory, and the two torch touchpoints of the batching package.

The GPU is SHARED: on this host the cudf pipelines take and release
tens of GiB while the models sit resident (free memory swung from
15.6 to 30.2 GiB within minutes, 2026-11-29), so a batch size fixed in
config is wrong half the day. :class:`VramBudget.available_bytes` is
sampled at every dispatch instead:

    free (as the DRIVER sees it — other processes' allocations included)
      + this process's cached-but-unused allocator blocks (reserved -
        allocated: reusable by the next batch without a cudaMalloc)
      - the safety margin for the other tenants
      - what other in-flight batches of this host have reserved

which is what the next batch can actually claim. The driver-level read
(``torch.cuda.mem_get_info``) is the right probe here, not the
allocator's own counters: ``memory_reserved`` sees only this process,
and WSL's nvidia-smi reports no per-process memory at all.

:class:`is_out_of_memory` / :func:`release_device_cache` are the
package's only torch callers besides the probe — torch is imported
lazily inside them, so the scheduling core loads on a torch-free host.
"""
from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from contextlib import contextmanager
from typing import Optional

from pydantic import BaseModel, Field

_GIB: float = 1024.0 ** 3


class VramReading(BaseModel):
    """One sample of the device's memory (bytes)."""

    free_bytes: int = Field(description="Free device memory as the "
                         "driver sees it (every process' allocations "
                         "already deducted).")
    total_bytes: int
    reserved_bytes: int = Field(description="This process's allocator "
                                "pool (cached blocks included).")
    allocated_bytes: int = Field(description="The pool's live tensors.")

    @property
    def reclaimable_bytes(self) -> int:
        """Cached-but-unused allocator blocks — the next batch's without
        a cudaMalloc."""
        return max(0, self.reserved_bytes - self.allocated_bytes)


class VramProbe(ABC):
    """Reads the device's memory; ``None`` where there is none to read
    (a CPU model, no CUDA) — the budget then caps nothing."""

    @abstractmethod
    def read(self) -> Optional[VramReading]:
        """One sample — never raises (a probe failure must not stop
        dispatch; it reads as ``None``)."""


class TorchVramProbe(VramProbe):
    """``torch.cuda.mem_get_info`` over the current device."""

    def read(self) -> Optional[VramReading]:
        try:
            import torch

            if not torch.cuda.is_available():
                return None
            free, total = torch.cuda.mem_get_info()
            return VramReading(
                free_bytes=int(free), total_bytes=int(total),
                reserved_bytes=int(torch.cuda.memory_reserved()),
                allocated_bytes=int(torch.cuda.memory_allocated()))
        except Exception:  # noqa: BLE001 — a probe failure reads as unknown
            return None


class NullVramProbe(VramProbe):
    """No device memory to budget (CPU models)."""

    def read(self) -> Optional[VramReading]:
        return None


class VramBudget:
    """The host-WIDE device-memory ledger every lane's dispatch consults
    (ONE per host: the GPU is one, whatever model runs on it — only a
    shared ledger keeps two models' dispatches from counting the same
    free memory twice). The probe is passed per read: a CPU model's
    scheduler hands in the null probe and is capped by nothing."""

    def __init__(self, margin_bytes: int = 0) -> None:
        self._margin = max(0, int(margin_bytes))
        self._inflight = 0
        self._lock = threading.Lock()

    @property
    def inflight_bytes(self) -> int:
        """What running batches of this host hold reserved."""
        with self._lock:
            return self._inflight

    def available_bytes(self, probe: VramProbe) -> Optional[int]:
        """What the next batch may claim (see the module docstring);
        ``None`` when the device cannot be read."""
        reading = probe.read()
        if reading is None:
            return None
        return max(0, reading.free_bytes + reading.reclaimable_bytes
                   - self._margin - self.inflight_bytes)

    @contextmanager
    def reserve(self, nbytes: int):
        """Hold ``nbytes`` for a running batch's span, so a dispatch on
        ANOTHER model — free to form while this one runs — does not
        count the same memory twice."""
        held = max(0, int(nbytes))
        with self._lock:
            self._inflight += held
        try:
            yield
        finally:
            with self._lock:
                self._inflight -= held


def is_out_of_memory(exc: BaseException) -> bool:
    """A device out-of-memory failure: torch's own class when it has
    one, else the message (older builds raise a plain RuntimeError
    'CUDA out of memory')."""
    try:
        import torch
    except Exception:  # noqa: BLE001 — no torch: not a device failure
        return False
    oom_class = getattr(torch, "OutOfMemoryError", None)
    if isinstance(oom_class, type) and isinstance(exc, oom_class):
        return True
    text = str(exc).lower()
    return "out of memory" in text and "cuda" in text


def release_device_cache() -> None:
    """After a failed batch: collect, then hand the allocator's cached
    blocks back — the split retry claims the same memory again. Best
    effort."""
    try:
        import gc

        import torch

        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:  # noqa: BLE001 — nothing rides on the release
        pass


def gib(value: Optional[int]) -> str:
    """A byte count for a log line ('?' when unknown)."""
    return "?" if value is None else f"{value / _GIB:.2f}GiB"
