"""server_cluster.llm.memory_release — hand freed memory back to the OS.

Dropping a model's weights (``backends.base.ModelBackend.offload_to_disk``)
only drops the Python references.  The CPU tensors were carved out of glibc
malloc arenas.  The main arena trims itself on free; a thread's NON-main
arena — the idle watchdog thread that runs the offload-to-disk allocates
from one — does not give its freed heaps back reliably, and once the
dynamic mmap threshold has been lifted to its 32 MiB cap (the first time
a large block is freed) every sub-32 MiB tensor is allocated from one.
The freed weights therefore stay resident until something asks for the
pages.  That is how the host sat at 7.6 GiB anon RSS an hour after
logging "weights dropped" (2026-11-26), 7.1 GiB of it in arena heaps;
the same allocation pattern in isolation leaves ~63 MiB resident per
freed heap, and ``malloc_trim(0)`` returns it (2026-11-27 probe, glibc
2.35).

:class:`HostMemoryReleaser` is that ask: ``gc.collect()`` then
``malloc_trim(0)`` — glibc walks every arena, releases the free pages in
the middle of free chunks and trims the tops.  It only ever touches pages
no allocation owns, so it is safe to call while requests run, and the
walk is milliseconds.  Best effort by design: a platform without
``malloc_trim`` (non-glibc, non-Linux) or an unreadable /proc degrades to
a report-only pass and never fails the lifecycle step it follows.
"""
from __future__ import annotations

import ctypes
import gc
import logging
from collections.abc import Callable

from pydantic import BaseModel

logger = logging.getLogger(__name__)

_GIB: float = 1024.0 ** 3

# A pass that handed back less than this gets no INFO line of its own —
# a few MiB is a request racing the sweep, not retention (the lifecycle
# step's own line still carries the resident set).
RELEASE_LOG_MIN_BYTES: int = 64 * 1024 * 1024


class MemoryRelease(BaseModel):
    """One release pass' outcome: this process's resident set before and
    after, and whether the allocator trim ran (False where the platform
    has no ``malloc_trim``)."""

    before_bytes: int | None = None
    after_bytes: int | None = None
    trimmed: bool = False

    @property
    def released_bytes(self) -> int:
        """Bytes the pass handed back — 0 when the resident set is
        unknown, never negative (a concurrent request may have allocated
        more than the pass released)."""
        if self.before_bytes is None or self.after_bytes is None:
            return 0
        return max(0, self.before_bytes - self.after_bytes)

    @property
    def summary(self) -> str:
        """One log fragment: the resident set before -> after."""
        if self.before_bytes is None or self.after_bytes is None:
            return "host RSS unknown"
        text = (f"host RSS {self.before_bytes / _GIB:.1f} -> "
                f"{self.after_bytes / _GIB:.1f} GiB")
        if self.trimmed:
            return f"{text} (released {self.released_bytes / _GIB:.1f} GiB)"
        return f"{text} (allocator trim unavailable on this platform)"


class HostMemoryReleaser:
    """Returns this process's freed-but-retained pages to the OS (see the
    module docstring); holds the ``malloc_trim`` entry point, resolved
    once."""

    def __init__(self) -> None:
        self._malloc_trim: Callable[[int], int] | None = (
            self._resolve_malloc_trim())

    @staticmethod
    def _resolve_malloc_trim() -> Callable[[int], int] | None:
        """glibc's ``malloc_trim`` through the process's own libc, or
        None where the platform has none."""
        try:
            trim: Callable[[int], int] = ctypes.CDLL(None).malloc_trim
        except (OSError, AttributeError):
            return None
        trim.argtypes = [ctypes.c_size_t]
        trim.restype = ctypes.c_int
        return trim

    @staticmethod
    def rss_bytes() -> int | None:
        """This process's resident set in bytes (VmRSS), or None where
        /proc is absent."""
        try:
            with open("/proc/self/status", "r") as fh:
                for line in fh:
                    if line.startswith("VmRSS:"):
                        return int(line.split()[1]) * 1024
        except OSError:
            pass
        return None

    def release(self) -> MemoryRelease:
        """``gc.collect()`` (so unreachable weights go first), then
        ``malloc_trim(0)``.  Never raises."""
        gc.collect()
        before = self.rss_bytes()
        trimmed = False
        if self._malloc_trim is not None:
            try:
                self._malloc_trim(0)
                trimmed = True
            except Exception as exc:  # noqa: BLE001 — best effort, report-only
                logger.warning("local model host: allocator trim failed "
                               "(%r) — freed pages stay cached in the "
                               "arenas", exc)
        return MemoryRelease(before_bytes=before,
                             after_bytes=self.rss_bytes(),
                             trimmed=trimmed)


__all__ = ["MemoryRelease", "HostMemoryReleaser", "RELEASE_LOG_MIN_BYTES"]
