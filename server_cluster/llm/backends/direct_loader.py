"""server_cluster.llm.backends.direct_loader — the transformers
backends' cold load: page the weight files in, then ``from_pretrained``
STRAIGHT onto the GPU.

Why (profiled 2026-11-27): with the serving dtype matching the weights,
a weight ``from_pretrained`` lands on CPU as a lazy view of the mapped
safetensors file — nothing is read until the copy to the device. Two
facts about that copy over the 9p mount that serves the Windows drives
to this VM (at most 64 KiB per round trip), measured on the 8.46 GiB
OneJev file from a cold cache:

* a host→GPU copy STRAIGHT out of the mapping pages the file in at
  ~250 MiB/s no matter how many threads copy — 4 and 16 threads
  measured no faster than 1 — so ``model.to(device)`` (the old bf16
  route: 34 s of pure reading) and a ``device_map`` load whose loader
  thread pool copies from the mapping (62 s in this host) both pay it;
* a CPU memcpy from the same mapping DOES scale with threads: ~690
  MiB/s with 4, ~800 MiB/s with 16. (The old float32 route read fast
  for exactly that reason — its dtype cast is a CPU memcpy — at the
  price of a 16.9 GiB RAM copy.)

So :class:`DirectWeightLoader` first pages the files in with a
multi-thread walk of their mappings (8 threads: 12.7 s for OneJev, page
cache only — no copy), then loads through ``device_map`` (the weights
materialize straight onto the device; the copies then run from RAM,
2.7 s). The files are held open for the whole load: on this mount the
mapped pages are dropped when the last handle closes — which also
means the page cache is handed back the moment the load ends. The
former route — disk → CPU RAM → GPU — stays as the fallback on ANY
failure of the ``device_map`` attempt (it reads from the warmed pages
too).
"""
from __future__ import annotations

import ctypes
import logging
import mmap
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)


class DirectWeightLoader:
    """Page the weight files in, then ``from_pretrained`` straight onto
    the GPU — the disk → CPU RAM → GPU route as the fallback (see the
    module docstring). One instance per transformers backend;
    :attr:`last_path` records which route the last cold load took (it
    rides the model's status as ``load_path``)."""

    #: The fast route — the weights materialize onto the device.
    DEVICE_MAP = "device_map"
    #: The fallback route — disk → CPU RAM → GPU.
    CPU = "cpu"
    #: Threads walking the weight files' mappings ahead of the loader.
    WARM_WORKERS = 8
    #: Bytes per memcpy of the walk.
    WARM_CHUNK = 4 << 20

    def __init__(self, model_id: str) -> None:
        self.model_id = model_id
        # How the last cold load reached the device — None before any.
        self.last_path: Optional[str] = None

    def load(self, model_dir: Path, device: str, dtype: Any,
             loader: Callable[..., Any]) -> Any:
        """Cold-load the weights onto ``device``: the weight files are
        paged in first, then ``loader(model_dir, dtype=dtype,
        device_map=<target>)`` — and only when that raised, or
        ``device`` is not a GPU, ``loader(model_dir, dtype=dtype)``
        (the caller's ``.to(device)`` finishes that route). The
        ``device_map`` attempt is made on EVERY cold load, so a
        transient failure costs one load on the fallback route, never a
        permanent downgrade. The serving ``dtype`` goes into the loader
        both ways (the no-conversion load); the caller's ``.to(dtype)``
        is unchanged."""
        target = self._device_map_target(device)
        files = sorted(model_dir.glob("*.safetensors"))
        with ExitStack() as held:
            # Open handles keep the warmed pages in the cache until the
            # load is over (this mount drops them at the last close).
            for path in files:
                held.enter_context(open(path, "rb", buffering=0))
            self._warm(files)
            if target is not None:
                try:
                    model = loader(model_dir, dtype=dtype,
                                   device_map=target)
                    self.last_path = self.DEVICE_MAP
                    return model
                except Exception as exc:  # noqa: BLE001 — any failure falls back
                    # The repr, NOT the exception object: its traceback
                    # pins the half-loaded model's frames, GPU tensors
                    # included.
                    failure = repr(exc)
                logger.warning(
                    "local model host: %s — device_map load onto %s "
                    "failed (%s); falling back to the disk -> CPU RAM -> "
                    "GPU route", self.model_id, target, failure)
                self._release_failed_attempt()
            self.last_path = self.CPU
            return loader(model_dir, dtype=dtype)

    # ------------------------------------------------------------- warm-up
    def _warm(self, files: list[Path]) -> None:
        """Page ``files`` in through their mappings: ``WARM_WORKERS``
        threads walk disjoint byte ranges of each file (a memcpy per
        chunk). An optimization — any problem is logged and the load
        simply runs cold."""
        if not files:
            return

        t0 = time.perf_counter()
        try:
            total = self._walk_all(files)
        except Exception as exc:  # noqa: BLE001 — cold load still works
            logger.warning(
                "local model host: %s — page-in walk failed (%r); "
                "loading cold", self.model_id, exc)
            return
        logger.info(
            "local model host: %s — %d weight file(s), %.2f GiB, paged in "
            "by %d threads in %.1fs", self.model_id, len(files),
            total / 2**30, self.WARM_WORKERS, time.perf_counter() - t0)

    @classmethod
    def _walk_all(cls, files: list[Path]) -> int:
        """Walk every file's mapping; the bytes walked."""
        memcpy = cls._memcpy()
        walked = 0
        with ExitStack() as stack, ThreadPoolExecutor(
                max_workers=cls.WARM_WORKERS) as pool:
            futures = []
            for path in files:
                size = path.stat().st_size
                walked += size
                if not size:
                    continue
                fh = stack.enter_context(open(path, "rb"))
                mm = stack.enter_context(
                    mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_COPY))
                addr = ctypes.addressof((ctypes.c_char * 1).from_buffer(mm))
                step = max(1, -(-size // cls.WARM_WORKERS))
                for start in range(0, size, step):
                    futures.append(pool.submit(
                        cls._walk, mm, addr, start, min(start + step, size),
                        memcpy))
            for future in futures:
                future.result()
        return walked

    @staticmethod
    def _memcpy() -> Optional[Callable[[int, int, int], Any]]:
        """The process's own ``memcpy`` (the memory_release precedent) —
        a ctypes call releases the GIL, so the walk's threads overlap;
        None where it is unavailable (the walk then slices in Python,
        serialized, but still correct)."""
        try:
            fn = ctypes.CDLL(None).memcpy
        except (OSError, AttributeError):
            return None
        fn.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
        fn.restype = ctypes.c_void_p
        return fn

    @classmethod
    def _walk(cls, mm: mmap.mmap, addr: int, start: int, end: int,
              memcpy: Optional[Callable[[int, int, int], Any]]) -> None:
        """Read bytes ``start:end`` of one mapping — nothing is kept."""
        chunk = cls.WARM_CHUNK
        if memcpy is None:
            for off in range(start, end, chunk):
                mm[off:min(off + chunk, end)]
            return
        dst = ctypes.create_string_buffer(chunk)
        for off in range(start, end, chunk):
            memcpy(dst, ctypes.c_void_p(addr + off),
                   min(chunk, end - off))

    # -------------------------------------------------------------- routes
    @staticmethod
    def _device_map_target(device: str) -> Optional[Any]:
        """The single-device ``device_map`` value for ``device`` — a
        ``torch.device`` with its index spelled out (transformers turns
        one into ``{"": device}``). None where the route does not apply:
        a CPU target IS the fallback route's first stop, nothing to
        bypass."""
        if not device.startswith("cuda"):
            return None

        import torch

        resolved = torch.device(device)
        if resolved.index is None:
            resolved = torch.device("cuda", torch.cuda.current_device())
        return resolved

    @staticmethod
    def _release_failed_attempt() -> None:
        """Hand back whatever the failed attempt left on the GPU before
        the fallback route claims the same bytes again (the attempt's
        own references died with its exception)."""
        import gc

        import torch

        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()


__all__ = ["DirectWeightLoader"]
