"""Resource pre-check guard for entry points.

Every ``__main__.py`` imports and runs :func:`pre_check` at the very top
(before any heavy import) so a doomed run exits immediately instead of
OOMing mid-pipeline:

- System RAM must be >= 12 GiB TOTAL and >= 12 GiB AVAILABLE right now
  (WSL VM limit / host RAM when native). The available comparison
  (``MemAvailable`` — free plus reclaimable) is the contention half: a
  host whose memory is held by other processes refuses the run up front
  instead of letting it swap or be OOM-killed mid-pipeline.
- NVIDIA GPU free VRAM (best device) must be >= 8 GiB. A pipeline whose
  working set would exceed that does not get a bigger card — it chunks
  the source data to fit (see the ``vram-chunking`` skill).

Usage::

    from _common.pre_check import pre_check
    pre_check()

Override (for running a module concurrently with a GPU-resident
module): set the environment variable ``ANALYZE_MIN_GPU_GB`` (and/or
``ANALYZE_MIN_SYS_GB``) to lower the VRAM/RAM thresholds for that
process, e.g. ``ANALYZE_MIN_GPU_GB=2 python -m analysis.futures``.
``ANALYZE_MIN_SYS_GB`` moves BOTH RAM comparisons (total and
available).

Exit codes for a resource-starved run (NOT 1) — the orchestration tier
runner (server_cluster/monitor/orchestration.py) tells them apart to
pace its retry queue: VRAM frees in seconds once the model host
offloads, RAM only as other processes exit.

Standalone module: stdlib-only, pandas/cudf-free, safe to call before
``_activate.activate()`` and before the first pandas import.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from typing import Optional

MIN_SYS_GB: float = 12.0   # GiB of system memory required: TOTAL and AVAILABLE
MIN_GPU_FREE_GB: float = 8.0  # GiB of free VRAM on best GPU required

# Exit code for a VRAM-starved run: the orchestration tier runner
# retries the step at once after asking the model host to offload — the
# missing resource (typically GPU VRAM held by the tier's previous
# GPU-heavy step, e.g. builds.text's LLM digestions right before
# analysis_daily, 2026-11-20) frees asynchronously and the retry usually
# passes. Plain exit 1 made all 12 analysis_daily steps fail in ~6s each.
EXIT_RESOURCE = 11
# Exit code for a RAM-starved run (total or available below the floor;
# also used when BOTH failed — RAM is the slower-freeing resource).
# The orchestration tier runner QUEUES the step and retries it after its
# retry delay (10 minutes) instead of failing it.
EXIT_RESOURCE_RAM = 12

# Cooldown before the single retry when the first check fails — a
# concurrent finishing job may be about to release VRAM/RAM.
_COOLDOWN_SECS: float = 3.0

_GIB: float = 1024.0 ** 3


@dataclass(frozen=True)
class SystemMemory:
    """Total + available system memory in bytes (``None`` = undetectable)."""
    total_bytes: float | None
    available_bytes: float | None


def _read_system_memory() -> SystemMemory:
    """Total + available system memory, or a :class:`SystemMemory` of
    ``None`` fields if undetectable.

    Linux/WSL: MemTotal / MemAvailable from /proc/meminfo (they reflect
    the WSL VM limit). MemAvailable is the kernel's own estimate of what
    a process can get without swapping — free memory plus the reclaimable
    page cache, already net of the unreclaimable part (shmem).
    Windows-native fallback: GlobalMemoryStatusEx via ctypes.
    """
    try:
        total_kb: Optional[float] = None
        avail_kb: Optional[float] = None
        with open("/proc/meminfo", "r") as fh:
            for line in fh:
                # "MemTotal:       24703284 kB"
                if line.startswith("MemTotal:"):
                    total_kb = float(line.split()[1])
                elif line.startswith("MemAvailable:"):
                    avail_kb = float(line.split()[1])
        if total_kb is not None:
            return SystemMemory(
                total_bytes=total_kb * 1024.0,
                available_bytes=(None if avail_kb is None
                                 else avail_kb * 1024.0),
            )
    except OSError:
        pass
    if sys.platform == "win32":  # pragma: no cover - native Windows only
        try:
            import ctypes

            class _MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = _MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                return SystemMemory(
                    total_bytes=float(stat.ullTotalPhys),
                    available_bytes=float(stat.ullAvailPhys),
                )
        except Exception:
            return SystemMemory(total_bytes=None, available_bytes=None)
    return SystemMemory(total_bytes=None, available_bytes=None)


def _query_best_gpu_free_bytes() -> tuple[Optional[float], str]:
    """Free VRAM of the GPU with most free memory, plus its name.

    Returns (free_bytes_or_None, description). None means no usable
    nvidia-smi / no GPU detected — treated as a failure by pre_check().
    """
    nvidia_smi = shutil.which("nvidia-smi")
    if nvidia_smi is None:
        return None, "nvidia-smi not found"
    try:
        result = subprocess.run(
            [
                nvidia_smi,
                "--query-gpu=name,memory.free",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (subprocess.TimeoutExpired, OSError):
        return None, "nvidia-smi failed to run"
    if result.returncode != 0 or not result.stdout.strip():
        return None, "nvidia-smi returned no GPU data"

    best_free_mib = -1
    best_name = ""
    for line in result.stdout.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 2:
            continue
        try:
            free_mib = int(parts[-1])
        except ValueError:
            continue
        if free_mib > best_free_mib:
            best_free_mib = free_mib
            best_name = ", ".join(parts[:-1])
    if best_free_mib < 0:
        return None, "nvidia-smi output unparsable"
    return best_free_mib * 1024.0 * 1024.0, best_name


def _fmt_gib(n_bytes: Optional[float]) -> str:
    if n_bytes is None:
        return "unknown"
    return f"{n_bytes / _GIB:.1f} GiB"


def _env_override(name: str, default: float) -> float:
    """Read a float threshold override from the environment.

    ``ANALYZE_MIN_GPU_GB`` / ``ANALYZE_MIN_SYS_GB`` lower the
    corresponding pre-check threshold (concurrency with a GPU-resident
    module). Invalid values are ignored (default applies).
    """
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        val = float(raw)
    except ValueError:
        return default
    return val if val >= 0 else default


@dataclass(frozen=True)
class PreCheckResult:
    """Outcome of ONE resource check pass.

    ``failures`` holds the human-readable FAIL lines (empty = passed);
    ``ram_short`` / ``vram_short`` say WHICH resource failed so the
    caller can pick the exit code (``EXIT_RESOURCE_RAM`` vs
    ``EXIT_RESOURCE``) — the orchestration paces its retry by it.
    """
    failures: list[str] = field(default_factory=list)
    ram_short: bool = False
    vram_short: bool = False

    def passed(self) -> bool:
        return not self.failures


def evaluate(
    min_sys_gb: float | None = None,
    min_gpu_free_gb: float | None = None,
    require_gpu: bool = True,
) -> PreCheckResult:
    """Run both checks and return the typed result.

    Does not exit; ``check_only`` / ``pre_check`` wrap it. Thresholds
    default to the module constants, overridable via the
    ``ANALYZE_MIN_SYS_GB`` / ``ANALYZE_MIN_GPU_GB`` env vars.

    ``require_gpu=False`` skips the GPU check entirely — for entry
    points that never touch the GPU (pure DB/CSV I/O pipelines); even
    ``min_gpu_free_gb=0`` would fail on hosts where nvidia-smi is
    unavailable, which is wrong for GPU-less workloads.
    """
    if min_sys_gb is None:
        min_sys_gb = _env_override("ANALYZE_MIN_SYS_GB", MIN_SYS_GB)
    if min_gpu_free_gb is None:
        min_gpu_free_gb = _env_override("ANALYZE_MIN_GPU_GB",
                                        MIN_GPU_FREE_GB)
    failures: list[str] = []

    # System RAM, two comparisons against the SAME floor: the host must
    # be big enough (total) AND have the room free right now (available).
    mem = _read_system_memory()
    total_ok = (mem.total_bytes is not None
                and mem.total_bytes >= min_sys_gb * _GIB)
    avail_ok = (mem.available_bytes is not None
                and mem.available_bytes >= min_sys_gb * _GIB)
    ram_short = not (total_ok and avail_ok)
    print(f"[PRE-CHECK] system RAM : total {_fmt_gib(mem.total_bytes)}, "
          f"available {_fmt_gib(mem.available_bytes)} "
          f"(required >= {min_sys_gb:g} GiB each) → "
          f"{'OK' if not ram_short else 'FAIL'}", flush=True)
    if not total_ok:
        failures.append(
            f"system RAM total {_fmt_gib(mem.total_bytes)} < "
            f"{min_sys_gb:g} GiB required"
        )
    if not avail_ok:
        failures.append(
            f"system RAM available {_fmt_gib(mem.available_bytes)} < "
            f"{min_sys_gb:g} GiB required (held by other processes)"
        )

    if not require_gpu:
        print("[PRE-CHECK] GPU free VRAM: SKIPPED "
              "(require_gpu=False — pipeline does not use the GPU)",
              flush=True)
        return PreCheckResult(failures, ram_short=ram_short, vram_short=False)

    # If cudf.pandas is already active in THIS process, the in-process
    # RMM pool (~25 GiB on a 32 GB card) shows up as used VRAM against
    # any re-check — but it is our own reservation, not contention. Fresh
    # processes still perform the full check below (pre_check always runs
    # before activate()), so cross-process concurrency stays protected.
    if "cudf" in sys.modules:
        print("[PRE-CHECK] GPU free VRAM: SKIPPED "
              "(cudf.pandas already active in this process — in-process "
              "RMM pool reserved)", flush=True)
        return PreCheckResult(failures, ram_short=ram_short, vram_short=False)

    gpu_free, gpu_name = _query_best_gpu_free_bytes()
    ok = gpu_free is not None and gpu_free >= min_gpu_free_gb * _GIB
    detail = f" ({gpu_name})" if gpu_name else ""
    print(f"[PRE-CHECK] GPU free VRAM: {_fmt_gib(gpu_free)}{detail} "
          f"(required >= {min_gpu_free_gb:g} GiB) → "
          f"{'OK' if ok else 'FAIL'}", flush=True)
    if not ok:
        failures.append(
            f"GPU free VRAM {_fmt_gib(gpu_free)} < {min_gpu_free_gb:g} GiB "
            f"required ({gpu_name})"
        )

    return PreCheckResult(failures, ram_short=ram_short, vram_short=not ok)


def check_only(
    min_sys_gb: float | None = None,
    min_gpu_free_gb: float | None = None,
    require_gpu: bool = True,
) -> list[str]:
    """:func:`evaluate`'s FAIL lines (empty list = all checks passed).

    The untyped face kept for callers that only want the messages.
    """
    return evaluate(min_sys_gb=min_sys_gb, min_gpu_free_gb=min_gpu_free_gb,
                    require_gpu=require_gpu).failures


def pre_check(
    min_sys_gb: float | None = None,
    min_gpu_free_gb: float | None = None,
    require_gpu: bool = True,
) -> None:
    """Entry-point guard: print the report and SystemExit on failure.

    On first failure, wait ``_COOLDOWN_SECS`` and re-check once — a
    concurrent finishing job may be about to release VRAM/RAM. The
    re-check is the SAME check (``require_gpu`` and the explicit
    thresholds carry through): a GPU-less pipeline that failed on RAM
    must not be GPU-checked on its retry.

    If the re-check also fails, the exit code names the resource so the
    orchestration tier runner can pace its retry queue:
    ``EXIT_RESOURCE_RAM`` (12) when system RAM is short, else
    ``EXIT_RESOURCE`` (11) for VRAM.
    """
    result = evaluate(min_sys_gb=min_sys_gb, min_gpu_free_gb=min_gpu_free_gb,
                      require_gpu=require_gpu)
    if result.passed():
        return
    print(f"[PRE-CHECK] first check failed; retrying after "
          f"{_COOLDOWN_SECS:g}s cooldown...", flush=True)
    time.sleep(_COOLDOWN_SECS)
    result = evaluate(min_sys_gb=min_sys_gb, min_gpu_free_gb=min_gpu_free_gb,
                      require_gpu=require_gpu)
    if result.passed():
        return
    for msg in result.failures:
        print(f"[PRE-CHECK] ERROR: {msg}", file=sys.stderr, flush=True)
    raise SystemExit(EXIT_RESOURCE_RAM if result.ram_short else EXIT_RESOURCE)


__all__ = ["pre_check", "check_only", "evaluate", "PreCheckResult",
           "SystemMemory", "EXIT_RESOURCE", "EXIT_RESOURCE_RAM"]
