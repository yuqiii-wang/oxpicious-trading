"""server_cluster.llm.backends.base — the managed-model ABC.

Every backend wraps ONE local model behind the same lifecycle (lazy
load, idle offload, warm-up) — the machinery migrated out of
``_common.tokenization.chinese_word_segmenter`` and generalized. ONE
idle tier, and NO RAM tier (the GPU → RAM parking tier and its second
idle age were removed 2026-11-27 — the transformers backends' cold load
is seconds now, see ``.direct_loader``, so the RAM copy bought little
and sat on up to ~10 GiB of resident weights per idle model):

* after ``idle_offload_s`` idle seconds the weights leave memory
  entirely — neither VRAM nor RAM keeps them, only the disk copy —
  state ``unloaded``; the next ``ensure_loaded()`` cold-loads from
  disk (:meth:`ModelBackend.offload_if_idle`: the idle watchdog's one
  step, its decision re-checked under the lock;
  :meth:`ModelBackend.offload_to_disk` is the admin offload-to-disk's
  unconditional step),
* each big free is followed by a release pass
  (:mod:`~server_cluster.llm.memory_release`): freeing the references
  alone leaves the pages inside glibc's malloc arenas — the host sat at
  7.6 GiB anon RSS an hour after logging "weights dropped"
  (2026-11-26) — so the load's temporaries and the offloaded weights
  are handed back to the OS with ``malloc_trim(0)``,
* one ``threading.Lock`` per model serializes load / inference /
  offload (a single GPU; inference methods acquire it themselves via
  :meth:`run_locked`),
* the state machine ``not_loaded → loading → loaded|error`` plus
  ``unloaded`` (no weights in memory) drives
  :class:`~.data_definitions.admin.ModelStatus`,
* the admin API's engine is the manager over :meth:`load` and
  :meth:`offload_to_disk`, both idempotent; :meth:`ensure_loaded` is
  the inference path's internal (lock-held) loader,
* ``last_use`` stamping (:meth:`touch`) feeds the manager's idle
  watchdog.

Subclasses implement :meth:`_load` (weights onto the device from disk)
and :meth:`_unload` (every reference to the weights dropped — the
device tensors with them), and optionally :meth:`_warmup` (a tiny
inference so the first real request is fast). :meth:`_offload_to_disk`
(default: ``_unload`` followed by the CUDA cache emptying) composes the
offload. Backends without weights (the dummy simulation) override
``_load`` / ``_unload`` / ``offload_to_disk`` as no-ops and are always
``loaded``.
"""
from __future__ import annotations

import logging
import threading
import time
from abc import ABC, abstractmethod

from ..config import ModelBackendSpec
from ..data_definitions.admin import ModelStatus
from ..memory_release import RELEASE_LOG_MIN_BYTES, HostMemoryReleaser

logger = logging.getLogger(__name__)

# The spec.dtype string → torch dtype names the transformers-based
# backends (jev, ocr) resolve at load time; unknown names fall back to
# bfloat16 (the repo's studied default).
DTYPE_MAP = {
    "bfloat16": "torch.bfloat16",
    "float16": "torch.float16",
    "fp16": "torch.float16",
    "float32": "torch.float32",
    "fp32": "torch.float32",
}


class ModelBackend(ABC):
    """One managed local model (see module docstring)."""

    def __init__(self, spec: ModelBackendSpec,
                 default_idle_offload_s: float) -> None:
        self.spec = spec
        self.model_id = spec.model_id
        self.idle_offload_s = (default_idle_offload_s
                               if spec.idle_offload_s is None
                               else float(spec.idle_offload_s))
        self.lock = threading.Lock()

        self._state = "not_loaded"
        self._error: str | None = None
        self._last_use = 0.0
        self._loaded_once = False
        self._warmed = False
        # Process-wide, but per backend so the base class needs no
        # shared state (the release is serialized on this model's lock).
        self._memory = HostMemoryReleaser()

    # ------------------------------------------------------------ abstract
    @abstractmethod
    def _load(self) -> None:
        """Load the weights onto the device. Lock held by caller."""

    @abstractmethod
    def _unload(self) -> None:
        """Drop every reference to the weights — the device tensors go
        with them. Lock held by caller."""

    def _offload_to_disk(self) -> None:
        """The weights out of memory entirely. Default: ``_unload`` (the
        references go) followed by the CUDA cache emptying, which hands
        the freed blocks back to the driver. Lock held by caller."""
        import torch

        self._unload()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    def _resolve_device(self) -> str:
        """``spec.device``, or ``cpu`` when it names a cuda device that
        is not available — the transformers-based backends' fallback at
        load."""
        device = self.spec.device
        if device.startswith("cuda"):
            import torch

            if not torch.cuda.is_available():
                logger.warning(
                    "local model host: %s — cuda unavailable, falling "
                    "back to cpu", self.model_id)
                device = "cpu"
        return device

    def _warmup(self) -> None:
        """One tiny inference after load (default: nothing to warm)."""

    # ------------------------------------------------------------ lifecycle
    @property
    def state(self) -> str:
        return self._state

    @property
    def idle_for_s(self) -> float | None:
        """Seconds since the last use — None before the first use."""
        if self._last_use <= 0.0:
            return None
        return max(0.0, time.monotonic() - self._last_use)

    def touch(self) -> None:
        """Stamp `last use = now` — every inference call booksends this
        so the idle watchdog's countdown restarts."""
        self._last_use = time.monotonic()

    def ensure_loaded(self) -> None:
        """Load lazily (first use, or after an offload). Caller holds
        :attr:`lock`."""
        if self._state == "loaded":
            return
        if self._state == "loading":
            raise RuntimeError(
                f"{self.model_id}: a load is already in progress")
        self._state = "loading"
        t0 = time.perf_counter()
        try:
            self._load()
        except Exception as exc:
            self._state = "error"
            self._error = repr(exc)
            logger.exception("local model host: %s load failed", self.model_id)
            raise
        self._state = "loaded"
        self._error = None
        self._loaded_once = True
        self.touch()
        logger.info("local model host: %s ready in %.1fs", self.model_id,
                    time.perf_counter() - t0)
        # The load's temporaries are gone (the pre-cast masters, the CPU
        # copies once the weights reached the device).
        self._release_freed_memory("loading")

    def load(self) -> None:
        """Admin/warm-up load: ensure the weights sit on the device."""
        with self.lock:
            self.ensure_loaded()
            if not self._warmed:
                try:
                    self._warmup()
                except Exception as exc:  # noqa: BLE001 — warm-up is best effort
                    logger.warning("local model host: %s warm-up failed "
                                   "(%r) — serving anyway", self.model_id, exc)
                self._warmed = True

    def offload_to_disk(self) -> None:
        """The weights out of VRAM and RAM alike — only the disk copy
        remains — so the next ensure_loaded() cold-loads. The admin
        offload-to-disk's UNCONDITIONAL step (the operator asked for
        it, usage notwithstanding). Idempotent. (The idle watchdog
        uses :meth:`offload_if_idle` instead — its decision re-checks
        the model's usage under the lock.)"""
        with self.lock:
            if self._state != "loaded":
                return
            self._offload_locked()

    def offload_if_idle(self) -> bool:
        """The idle watchdog's per-model step: offload ONLY if the model
        is STILL idle past its ``idle_offload_s``, re-checked under the
        lock. The watchdog's outside-lock state/idle reads are a cheap
        filter; a request, admin load or warm-up that acquired the lock
        in between has served (``touch()`` re-stamped last use) or
        reloaded the weights — the fresh reading below sees it and the
        model stays loaded. Without this re-check the sweep offloaded a
        model the instant after it had served a request (decided on the
        stale reading, applied after it), wasting the cold load that
        request had just paid. True = offloaded here."""
        with self.lock:
            if self._state != "loaded":
                return False
            idle = self.idle_for_s
            if idle is None or idle < self.idle_offload_s:
                return False
            self._offload_locked()
            return True

    def _offload_locked(self) -> None:
        """The offload work: weights out, state ``unloaded``, the
        release pass, the log line. Lock held by caller; call only on
        a ``loaded`` model."""
        t0 = time.perf_counter()
        self._offload_to_disk()
        self._state = "unloaded"
        release = self._memory.release()
        logger.info(
            "local model host: %s offloaded to disk after %.0fs idle "
            "(%.1fs, neither RAM nor VRAM keeps the weights; next use "
            "cold-loads from disk; %s)", self.model_id,
            self.idle_for_s or 0.0, time.perf_counter() - t0,
            release.summary)

    # ---------------------------------------------------------- memory
    def _release_freed_memory(self, step: str) -> None:
        """Hand back the memory a lifecycle step just freed (the module
        docstring's release pass) and log the resident set before ->
        after — INFO only when the pass had something to give back (see
        ``RELEASE_LOG_MIN_BYTES``)."""
        release = self._memory.release()
        log = (logger.info if release.released_bytes >= RELEASE_LOG_MIN_BYTES
               else logger.debug)
        log("local model host: after %s %s: %s", step, self.model_id,
            release.summary)

    # -------------------------------------------------------------- inference
    def run_locked(self, fn):
        """Run ``fn()`` under the model lock with the weights ensured on
        the device — the inference path's serialization point."""
        with self.lock:
            self.ensure_loaded()
            try:
                return fn()
            finally:
                self.touch()

    def note_error(self, exc: BaseException) -> None:
        """Record an inference failure on the status (the load state
        itself stays untouched — a generate() error is not a load
        error)."""
        self._error = repr(exc)

    # --------------------------------------------------------------- status
    def status(self) -> ModelStatus:
        return ModelStatus(
            model_id=self.model_id,
            kind=self.spec.kind,
            state=self._state,
            device=self.spec.device if self._loaded_once else None,
            dtype=self.spec.dtype if self._loaded_once else None,
            idle_for_s=self.idle_for_s,
            last_use_epoch=(time.time() - self.idle_for_s
                            if self.idle_for_s is not None else None),
            error=self._error,
            detail=self._status_detail(),
        )

    def _status_detail(self) -> dict:
        """Backend-specific status extras (the effective idle policy,
        path, VRAM, ...)."""
        detail: dict = {"idle_offload_s": self.idle_offload_s}
        if self.spec.path is not None:
            detail["path"] = self.spec.path
        return detail
