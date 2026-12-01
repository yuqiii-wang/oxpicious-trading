"""service_metrics — per-process CPU / RAM / VRAM self-sampler for EVERY
registered service (the Service Monitor's resource columns).

Every process that registers a heartbeat (_common/service_heartbeat.py)
gets a sampler for free: the daemon ``HeartbeatThread`` calls
``ResourceSampler.sample()`` on every beat (~60s) and writes the result
onto the process's ``monitor.service_heartbeat`` row (``cpu_pct`` /
``rss_bytes`` / ``vram_bytes``) and into the append-only
``monitor.service_resource_audit`` (the trend + the per-run peaks). No
service wires anything itself — registration IS the hook.

WHAT IS MEASURED — and why only from INSIDE (WSL2, RTX 5090, probes of
2026-11-27):

- ``cpu_pct``: the process's CPU-time delta over the beat window / wall
  / logical cores x 100 — a percent of the WHOLE machine (0-100), the
  process itself only (children are their own registered services; the
  area servers are thin control planes whose pipelines register their
  own rows). A life's first sample is its since-start average.
- ``rss_bytes``: the process's resident set (psutil ``memory_info().rss``
  — pinned / CPU-offloaded model memory included), read AT the beat AND
  on every ~5s thread tick (in memory): the beat carries the window's
  HIGH-WATER MARKs too (rss_peak_bytes / vram_peak_bytes), because a
  once-a-minute snapshot alone missed an 874K-row GPU frame held ~12s
  (2026-11-27) — exactly the burst a VRAM monitor exists to catch.
- ``vram_bytes``: allocator-REPORTED device memory — the only per-process
  VRAM source under WSL: the host-side nvidia-smi (WDDM) does not list
  WSL processes at all, the WSL-side shim lists them by GUEST pid but
  with memory ``N/A``, pynvml is not installed, and the in-context
  ``memGetInfo`` is VM-wide. So the sampler sums what the process's own
  allocators know — torch reserved (``torch.cuda.memory_reserved``), RMM
  tracked bytes (cudf / cudf.pandas) and the CuPy device pool, three
  disjoint allocators. NULL = the process loaded no GPU allocator
  module.

  RMM tracking: the stock device resource exposes no byte counter
  (``CudaMemoryResource`` -> allocate / deallocate only), so the
  cudf.pandas activation (_common/df_utils/_cudf_pandas.py) wraps the
  resource it just set in ``rmm.mr.TrackingResourceAdaptor`` — on the
  activating thread, right after the allocator policy (pool or plain),
  a pass-through with atomic counters. This module only READS it: the
  monitor never wraps, swaps or initializes a resource. Verified
  2026-11-27: the adaptor counts cudf + cudf.pandas allocations exactly
  (10M int64 -> 80,000,000 bytes; 0 after the free).

- ``host_sample`` — ONLY the host reporter's row (``service ==
  HOST_REPORTER_SERVICE``, the monitor area server): the host-level
  snapshot — WSL VM memory, the machine-wide CPU over the beat window,
  the load averages, and the device-wide GPU memory / utilization plus
  the pids holding GPU memory at that moment (ONE nvidia-smi pair per
  minute for the whole fleet; every other process stays
  subprocess-free). The reporter also trims the audit table's retention
  (at most once an hour).

CONTRACTS:

- Never raises, never blocks the service: every probe is guarded and a
  failed probe yields NULL for that field; the history write's failure
  scope is the caller's (see HeartbeatThread — a lost history row must
  never cost the beat).
- Import-safe before the cudf.pandas hook: torch / rmm / cupy are looked
  up at SAMPLE time (sys.modules — never imported here); the module's
  own imports are psutil (optional — without it the sampler is simply
  off) and pydantic.
- SQL: module constants for the heartbeat thread's SYNC psycopg
  connection (``%s`` placeholders — database/sql_writes/ action files
  carry the asyncpg ``$n`` form, which psycopg rejects), the same inline
  style as service_heartbeat.py and database/db_health.py. The canonical
  DDL: database/sql/monitoring/service_heartbeat.sql +
  service_resource_audit.sql.

Usage (HeartbeatThread owns it; nothing else needs to)::

    sampler = ResourceSampler.for_service(os.getpid(), service)
    sampler.tick()                             # every ~5s thread tick
    sample = sampler.sample()                  # on the beat (peaks reset)
    cur.execute(_BEAT_SQL, (..., *sample.beat_params()))
    if sample.has_values():
        cur.execute(RESOURCE_AUDIT_INSERT_SQL,
                    (service, pid, *sample.history_params()))
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from types import ModuleType
from typing import Callable, Protocol

from pydantic import BaseModel, ConfigDict, Field

try:
    import psutil
except ImportError:  # the sampler stays off where psutil is absent
    psutil = None  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# Roles + cadence
# ---------------------------------------------------------------------------
# The ONE process that reports host-level numbers (WSL RAM, machine CPU,
# device-wide GPU): the monitor area server — the fleet's ops area, a
# resident the stream watchdog revives, registered under this exact name
# by server_cluster/monitor/__main__.py.
HOST_REPORTER_SERVICE = "server_cluster.monitor"

# History retention, trimmed by the host reporter (the default is the
# db_health sampler's window; 0 disables).
DEFAULT_RETAIN_DAYS = 30
_PURGE_EVERY_S = 3600.0

# nvidia-smi under WSL is a Windows exe over interop: fast when idle,
# seconds when the driver is busy — bounded so the beat is only delayed,
# never hung.
_SMI_TIMEOUT_S = 15.0

_SMI_GPU_CMD = (
    "nvidia-smi",
    "--query-gpu=memory.used,memory.total,utilization.gpu",
    "--format=csv,noheader,nounits",
)
_SMI_APPS_CMD = (
    "nvidia-smi",
    "--query-compute-apps=pid",
    "--format=csv,noheader,nounits",
)
_MIB = 1024 ** 2


# ---------------------------------------------------------------------------
# SQL (sync psycopg, `%s` placeholders) — see the module docstring
# ---------------------------------------------------------------------------
AUDIT_TABLE = "monitor.service_resource_audit"

# Params: service, pid, cpu_pct, rss_bytes, vram_bytes, rss_peak_bytes,
# vram_peak_bytes, host_sample (JSON text; the cast lands NULL as NULL).
RESOURCE_AUDIT_INSERT_SQL = f"""
INSERT INTO {AUDIT_TABLE}
    (service, pid, cpu_pct, rss_bytes, vram_bytes,
     rss_peak_bytes, vram_peak_bytes, host_sample)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb)
"""

# Params: $1 retain_days.
RESOURCE_AUDIT_PURGE_SQL = f"""
DELETE FROM {AUDIT_TABLE}
WHERE sampled_at < now() - make_interval(days => %s)
"""


# ---------------------------------------------------------------------------
# Typed payloads
# ---------------------------------------------------------------------------
class HostResourceSample(BaseModel):
    """Host-level snapshot — carried ONLY by the host reporter's rows
    (heartbeat ``host_sample`` jsonb; audit ``host_sample``)."""

    model_config = ConfigDict(frozen=True)

    mem_total_bytes: int | None = None
    mem_avail_bytes: int | None = None
    cpu_pct: float | None = None
    load_avg: list[float] = Field(default_factory=list)
    gpu_used_bytes: int | None = None
    gpu_total_bytes: int | None = None
    gpu_util_pct: float | None = None
    """Guest pids holding GPU memory at the sample (WSL lists them by
    the in-VM pid, so a row's own ``os.getpid()`` matches directly)."""
    gpu_pids: list[int] = Field(default_factory=list)


class ResourceSample(BaseModel):
    """One process's self-sampled footprint at one beat: the AT-the-beat
    reading plus the beat window's memory HIGH-WATER MARKS."""

    model_config = ConfigDict(frozen=True)

    cpu_pct: float | None = None
    rss_bytes: int | None = None
    vram_bytes: int | None = None
    """The beat window's max of rss_bytes / vram_bytes over the ~5s
    ticks (the beat's own reading included) — a burst that comes and
    goes between two beats still lands here."""
    rss_peak_bytes: int | None = None
    vram_peak_bytes: int | None = None
    host: HostResourceSample | None = None

    def beat_params(self) -> tuple[float | None, int | None, int | None, str | None]:
        """``(cpu_pct, rss_bytes, vram_bytes, host_json)`` — the four
        trailing params of the heartbeat beat upsert (the current-state
        row carries the at-the-beat reading only)."""
        return (
            self.cpu_pct,
            self.rss_bytes,
            self.vram_bytes,
            json.dumps(self.host.model_dump()) if self.host is not None else None,
        )

    def history_params(self) -> tuple[
        float | None, int | None, int | None, int | None, int | None, str | None,
    ]:
        """The audit insert's six trailing params (after service, pid):
        the at-the-beat reading, the window peaks, the host JSON."""
        return (
            self.cpu_pct,
            self.rss_bytes,
            self.vram_bytes,
            self.rss_peak_bytes,
            self.vram_peak_bytes,
            json.dumps(self.host.model_dump()) if self.host is not None else None,
        )

    def has_values(self) -> bool:
        """False = nothing was measured: no history row (an all-NULL
        sample carries no information). The window peaks count too —
        they may be the only survivors of a beat whose at-the-beat
        probes failed."""
        return (
            self.cpu_pct is not None
            or self.rss_bytes is not None
            or self.vram_bytes is not None
            or self.rss_peak_bytes is not None
            or self.vram_peak_bytes is not None
            or self.host is not None
        )


# ---------------------------------------------------------------------------
# VRAM — the allocator accountants
# ---------------------------------------------------------------------------
class _TrackedResource(Protocol):
    """The one method the sampler needs off rmm.mr.TrackingResourceAdaptor
    (rmm is never imported here — the Protocol keeps the type concrete)."""

    def get_allocated_bytes(self) -> int: ...


def _safe_int(read: Callable[[], int]) -> int:
    """One guarded allocator read: a probe failure reads as 0 bytes (the
    other allocators still report) — never as a failed sample."""
    try:
        return max(0, int(read()))
    except Exception:  # noqa: BLE001 — a monitor probe must not raise
        return 0


class VramAccountant:
    """The process's allocator-reported device memory: the sum over the
    GPU allocators loaded in THIS process (torch / rmm / cupy — disjoint
    pools, so the sum is the process's tracked footprint).

    READ-ONLY by contract: it never wraps, swaps or initializes a
    resource. The cudf.pandas activation
    (_common/df_utils/_cudf_pandas.py) installs RMM's counting adaptor
    itself, on the activating thread right after it sets the allocator
    policy — so the wrap always covers the final resource and never
    races the policy (rmm's ``is_initialized()`` is already True on a
    bare import, and the current resource is process-wide: a wrap from
    the heartbeat thread would be a cross-thread allocator mutation)."""

    def bytes(self) -> int | None:
        """Tracked device memory in bytes, or None when the process
        loaded no GPU allocator module. Never raises."""
        total = 0
        seen = False
        torch = sys.modules.get("torch")
        if torch is not None:
            seen = True
            total += _safe_int(lambda: self._torch_bytes(torch))
        rmm = sys.modules.get("rmm")
        if rmm is not None:
            seen = True
            tracker = self._tracked_resource(rmm)
            if tracker is not None:
                total += _safe_int(tracker.get_allocated_bytes)
        cupy = sys.modules.get("cupy")
        if cupy is not None:
            seen = True
            total += _safe_int(
                lambda: int(cupy.get_default_memory_pool().total_bytes())
            )
        return total if seen else None

    @staticmethod
    def _torch_bytes(torch: ModuleType) -> int:
        """Bytes reserved by torch's caching allocator on every device —
        0 while CUDA is uninitialized (``memory_reserved`` does not
        initialize it; verified 2026-11-27)."""
        cuda = torch.cuda
        if not cuda.is_initialized():
            return 0
        return int(sum(
            cuda.memory_reserved(index) for index in range(cuda.device_count())
        ))

    @staticmethod
    def _tracked_resource(rmm: ModuleType) -> _TrackedResource | None:
        """RMM's current device resource when it is the counting adaptor
        the activation installed — None when rmm carries no such
        adaptor (older RMM, no activation, or post_check's release pass
        having swapped in a plain resource at exit). A pure read:
        ``get_current_device_resource()`` creates no CUDA context
        (verified 2026-11-27)."""
        try:
            mr = rmm.mr
            current = mr.get_current_device_resource()
        except Exception:  # noqa: BLE001 — VRAM accounting is optional
            return None
        if isinstance(current, mr.TrackingResourceAdaptor):
            return current
        return None


# ---------------------------------------------------------------------------
# Host-level snapshot — the reporter's job
# ---------------------------------------------------------------------------
class _CpuMark(BaseModel):
    """One machine-wide CPU-time reading: the busy / total clock ticks
    since boot (seconds) at a monotonic instant."""

    model_config = ConfigDict(frozen=True)

    monotonic_s: float
    busy_s: float
    total_s: float


class GpuSnapshot(BaseModel):
    """One nvidia-smi reading: the device-wide GPU numbers (summed over
    the listed devices) + the guest pids holding GPU memory."""

    model_config = ConfigDict(frozen=True)

    used_bytes: int | None = None
    total_bytes: int | None = None
    util_pct: float | None = None
    pids: list[int] = Field(default_factory=list)


class HostReporter:
    """Machine-level sampling, run by the host reporter only: WSL VM
    memory, the machine-wide CPU over the beat window (busy / total
    clock deltas — a psutil.cpu_times() snapshot per beat, no
    blocking interval read), the load averages, and the device-wide GPU
    numbers from nvidia-smi (two bounded subprocess calls; any failure —
    no CLI, CPU-only host, driver hang — leaves the GPU fields NULL)."""

    def __init__(self) -> None:
        self._prev_cpu: _CpuMark | None = None

    def sample(self) -> HostResourceSample:
        try:
            vm = psutil.virtual_memory()
            mem_total: int | None = int(vm.total)
            mem_avail: int | None = int(vm.available)
        except Exception:  # noqa: BLE001
            mem_total = mem_avail = None
        try:
            load_avg: list[float] = [float(x) for x in psutil.getloadavg()]
        except Exception:  # noqa: BLE001
            load_avg = []
        gpu = self._gpu()
        return HostResourceSample(
            mem_total_bytes=mem_total,
            mem_avail_bytes=mem_avail,
            cpu_pct=self._machine_cpu_pct(),
            load_avg=load_avg,
            gpu_used_bytes=gpu.used_bytes,
            gpu_total_bytes=gpu.total_bytes,
            gpu_util_pct=gpu.util_pct,
            gpu_pids=gpu.pids,
        )

    def _machine_cpu_pct(self) -> float | None:
        """Busy share of ALL cores over the window since the previous
        sample (None on the first — there is no window yet)."""
        try:
            t = psutil.cpu_times()
            busy = t.user + t.nice + t.system + t.irq + t.softirq + t.steal
            total = busy + t.idle + t.iowait
            mark = _CpuMark(monotonic_s=time.monotonic(), busy_s=busy, total_s=total)
        except Exception:  # noqa: BLE001
            return None
        prev, self._prev_cpu = self._prev_cpu, mark
        if prev is None:
            return None
        d_total = mark.total_s - prev.total_s
        if d_total <= 0.0:
            return None
        return round(min(100.0, max(0.0,
                                    (mark.busy_s - prev.busy_s) / d_total * 100.0)), 2)

    @staticmethod
    def _gpu() -> GpuSnapshot:
        """The device-wide GPU numbers across the listed devices (used /
        total summed, utilization averaged) + the pids holding GPU
        memory. A failed GPU query leaves every number NULL; the pid
        list is a bonus (empty on its own failure)."""
        used_mib = total_mib = 0
        utils: list[float] = []
        try:
            out = _smi(_SMI_GPU_CMD)
            for line in out:
                parts = [p.strip() for p in line.split(",")]
                if len(parts) != 3:
                    continue
                used, total, util = (float(p) for p in parts)
                used_mib += int(used)
                total_mib += int(total)
                utils.append(util)
        except Exception:  # noqa: BLE001
            return GpuSnapshot()
        pids: list[int] = []
        try:
            for token in " ".join(_smi(_SMI_APPS_CMD)).split():
                if token.isdigit():
                    pids.append(int(token))
        except Exception:  # noqa: BLE001 — the pid list is a bonus
            pass
        return GpuSnapshot(
            used_bytes=used_mib * _MIB,
            total_bytes=total_mib * _MIB,
            util_pct=round(sum(utils) / len(utils), 1) if utils else None,
            pids=pids,
        )


def _smi(cmd: tuple[str, ...]) -> list[str]:
    """nvidia-smi's non-empty output lines (raises on any failure)."""
    exe = shutil.which(cmd[0])
    if exe is None:
        raise FileNotFoundError(cmd[0])
    proc = subprocess.run(
        (exe, *cmd[1:]), capture_output=True, text=True, timeout=_SMI_TIMEOUT_S,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"{cmd[0]} exited {proc.returncode}: {proc.stderr[:200]}")
    return [line for line in proc.stdout.splitlines() if line.strip()]


# ---------------------------------------------------------------------------
# The sampler
# ---------------------------------------------------------------------------
class ResourceSampler:
    """One process's sampler, owned by its HeartbeatThread: the CPU /
    RSS reading (psutil) + the VRAM accountant, plus — for the host
    reporter only — the host snapshot and the retention clock.

    Two cadences on the one heartbeat thread: ``tick()`` on EVERY ~5s
    thread tick folds the current RSS / VRAM into the beat window's
    high-water marks (in memory — no DB write; a once-a-minute snapshot
    alone missed an 874K-row GPU frame held ~12s, 2026-11-27), and
    ``sample()`` on the beat returns the reading WITH those peaks and
    resets the window."""

    def __init__(self, pid: int, service: str) -> None:
        self._ncpu = psutil.cpu_count() or 1
        self._proc = psutil.Process(pid)
        self._vram = VramAccountant()
        self._host = (
            HostReporter() if service == HOST_REPORTER_SERVICE else None
        )
        self._prev: tuple[float, float] | None = None  # (monotonic_s, cpu_s)
        # The beat window's high-water marks (None = nothing read yet).
        self._win_rss_peak: int | None = None
        self._win_vram_peak: int | None = None
        self._last_purge = time.monotonic()

    @classmethod
    def for_service(cls, pid: int, service: str) -> ResourceSampler | None:
        """The registration-time constructor: None (the beat writes
        NULLs) when psutil is missing or the pid is not readable —
        monitoring is optional, the heartbeat is not."""
        if psutil is None:
            return None
        try:
            return cls(pid, service)
        except Exception:  # noqa: BLE001 — never fail a registration
            return None

    def tick(self) -> tuple[int | None, int | None]:
        """One in-memory reading: ``(rss_bytes, vram_bytes)`` folded into
        the beat window's peaks. Cheap by design (one /proc read + the
        allocators' own counters — no CUDA call) and never raises; a
        failed probe reads as None and folds nothing."""
        rss_bytes: int | None = None
        try:
            rss_bytes = int(self._proc.memory_info().rss)
        except Exception:  # noqa: BLE001 — psutil.Error / a racing exit
            pass
        vram_bytes = self._vram.bytes()
        if rss_bytes is not None and (
            self._win_rss_peak is None or rss_bytes > self._win_rss_peak
        ):
            self._win_rss_peak = rss_bytes
        if vram_bytes is not None and (
            self._win_vram_peak is None or vram_bytes > self._win_vram_peak
        ):
            self._win_vram_peak = vram_bytes
        return rss_bytes, vram_bytes

    def _cpu_pct(self, now: float) -> float | None:
        """Process CPU over the window since the previous beat as a
        percent of the whole machine; a life's first sample is its
        since-start average (wall clock both ends — create_time is a
        wall-clock stamp)."""
        try:
            times = self._proc.cpu_times()
            cpu_s = times.user + times.system
            if self._prev is None:
                wall_s = time.time() - self._proc.create_time()
                cpu_delta = cpu_s
            else:
                wall_s = now - self._prev[0]
                cpu_delta = cpu_s - self._prev[1]
            self._prev = (now, cpu_s)
        except Exception:  # noqa: BLE001 — psutil.Error / a racing exit
            return None
        if wall_s <= 0.0:
            return None
        return round(min(100.0, max(
            0.0, cpu_delta / wall_s / self._ncpu * 100.0)), 2)

    def sample(self) -> ResourceSample:
        """The beat's reading with the window's peaks (the window resets
        here). Never raises; a failed probe is NULL."""
        cpu_pct = self._cpu_pct(time.monotonic())
        rss_bytes, vram_bytes = self.tick()
        rss_peak, vram_peak = self._win_rss_peak, self._win_vram_peak
        self._win_rss_peak = None
        self._win_vram_peak = None
        return ResourceSample(
            cpu_pct=cpu_pct,
            rss_bytes=rss_bytes,
            vram_bytes=vram_bytes,
            rss_peak_bytes=rss_peak,
            vram_peak_bytes=vram_peak,
            host=self._host.sample() if self._host is not None else None,
        )

    def purge_due(self) -> bool:
        """True at most once per ``_PURGE_EVERY_S`` on the host reporter
        (the single retention owner); False on every other process and
        while retention is disabled (``DEFAULT_RETAIN_DAYS`` <= 0 — the
        purge must never run as ``< now()`` and wipe the table)."""
        if self._host is None or DEFAULT_RETAIN_DAYS <= 0:
            return False
        now = time.monotonic()
        if now - self._last_purge < _PURGE_EVERY_S:
            return False
        self._last_purge = now
        return True


__all__ = [
    "AUDIT_TABLE",
    "DEFAULT_RETAIN_DAYS",
    "HOST_REPORTER_SERVICE",
    "GpuSnapshot",
    "HostResourceSample",
    "RESOURCE_AUDIT_INSERT_SQL",
    "RESOURCE_AUDIT_PURGE_SQL",
    "ResourceSample",
    "ResourceSampler",
    "VramAccountant",
]
