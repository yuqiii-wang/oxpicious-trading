"""computer_monitor — always-on computer-hardware sampler AND the
cache-watermark CONDITION TRIGGER for the WSL/Linux host.

The Computer tab's data source. Every ``--interval`` (default 60s) it
samples the computer the fleet runs in — memory (total / free /
available / page cache / anon / shmem / reclaimable slab / swap), the
machine-wide CPU + load, disk usage for /, /mnt/e and /mnt/c plus the
block-layer read/write throughput — and appends ONE row per pass to
``monitor.host_health`` (the DDL's banner is the column contract).

It is ALSO the cache-watermark monitor's condition side (the 2026-12
migration — the action left the root boot-loop): when a pass observes
non-free memory at or above the high watermark (75%, resting at 65%,
env CACHE_HIGH_PCT / CACHE_LOW_PCT) this resident POSTs
``/cache-drop`` to the MAINTAINER — the fleet's action executor — which
runs the root helper (/usr/local/bin/oxpicious-cache-drop.sh, the
sudoers-NOPASSWD copy of scripts/cache_drop_helper.sh) to reclaim clean
page cache back to Windows. This resident NEVER reclaims itself: a
failed or unanswered request records ``degraded`` / ``stale`` on the
row (one deduplicated caution row per transition) and retries on a
cooldown; the trigger state machine + lifetime totals ride every row's
``watchdog`` jsonb.

All sampling is unprivileged /proc + statvfs reads, the pre_check.py /
post_check.py precedent (psutil is optional in this env — nothing here
needs it). It is a service like db_health: registered under
_common.service_heartbeat (scope database/monitoring) as
``database.computer_monitor``, a monitor-area resident the supervisor
revives when its beat goes stale.

Run:

  python -u -m database.computer_monitor              # foreground loop
  python -m database.computer_monitor --once          # single sample pass
  python -m database.computer_monitor --interval 30 --retain-days 90
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psycopg
from pydantic import BaseModel

from _common.labels import CACHE_WATCHDOG_STATE_CODE
from _common.caution_log import record as record_caution
from _common.db_commons import get_db_connection
from _common.internal_request import InternalRequestError, post_json
from _common.log_setup import setup_logging
from _common.service_heartbeat import register_service

logger = setup_logging("computer_monitor")

SERVICE = "database.computer_monitor"
DEFAULT_HOST = "wsl"

# The INTRADAY samples' TTL, enforced each pass (one row/min — the
# delete is an index-tail trim, not a purge job). 7 days: the maintainer's
# 03:30 pass (database/host_health_archive.py) rolls every day into its
# archive row long before the detail can age out, so the archive mode is
# the long-term history and intraday detail only needs the recent week
# (the db_table_audit precedent: detail is bounded, the archive IS the
# retention). Archive rows are NEVER purged here — one row/day/host.
_DEFAULT_RETAIN_DAYS = 7

# The cache-watermark trigger's thresholds (the memory-pressure axis, %
# of MemTotal): fire the maintainer's cache-drop at >= high, episode
# closes when a pass observes <= low. Env-tunable for tests.
_TRIGGER_HIGH_PCT = float(os.environ.get("CACHE_HIGH_PCT", "75"))
_TRIGGER_LOW_PCT = float(os.environ.get("CACHE_LOW_PCT", "65"))

# The maintainer's action face (server_cluster/maintainer/cache_drop.py).
# One fire = the helper's full stepped run — seconds to minutes; the
# timeout bounds the sample pass, not correctness (a killed request may
# still have dropped — the next pass's pct tells the truth).
_ACTION_TIMEOUT_S = 200.0

# After a FAILED fire, wait this long before retrying (one attempt per
# pass would hammer a broken sudo/maintainer every 60s).
_RETRY_COOLDOWN_S = 300.0

# Consecutive failed fires before degraded (path failing) escalates to
# stale (the action PATH is down: maintainer unreachable / sudo broken).
_STALE_AFTER_FAILURES = 3

# /proc/meminfo fields the row carries, in kB.
_MEMINFO_FIELDS = (
    "MemTotal", "MemFree", "MemAvailable", "Cached", "AnonPages",
    "Shmem", "SReclaimable", "SwapTotal", "SwapFree",
)

# Physical block devices only (loop/zram/ram devices excluded) for the
# whole-VM throughput rate.
_DISKSTATS_DEVICE_RE = re.compile(
    r"^(sd[a-z]+|vd[a-z]+|hd[a-z]+|xvd[a-z]+|nvme\d+n\d+|dm-\d+)$")
_SECTOR_BYTES = 512

_INSERT_SQL = """
INSERT INTO monitor.host_health
    (host, mem_total_bytes, mem_free_bytes, mem_available_bytes,
     mem_cached_bytes, mem_anon_bytes, mem_shmem_bytes,
     mem_slab_reclaimable_bytes, swap_total_bytes, swap_free_bytes,
     non_free_pct, cpu_count, cpu_pct, cpu_iowait_pct,
     load1, load5, load15,
     disk_root_used_bytes, disk_root_total_bytes, disk_root_avail_bytes,
     disk_e_used_bytes, disk_e_total_bytes, disk_e_avail_bytes,
     disk_c_used_bytes, disk_c_total_bytes, disk_c_avail_bytes,
     disk_read_bps, disk_write_bps, watchdog_state, watchdog)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
        %s, %s, %s, %s, %s, %s, %s,
        %s, %s, %s, %s, %s, %s,
        %s, %s, %s, %s, %s, %s, %s::jsonb)
"""

_RETENTION_SQL = """
DELETE FROM monitor.host_health
WHERE sampled_at < now() - make_interval(days => %s)
  AND is_archive = false
"""


class HostHealthSample(BaseModel):
    """One monitor.host_health row crossing the module boundary — the
    pydantic row contract; `to_row()` maps it onto _INSERT_SQL's column
    order at the write boundary. Rate axes (cpu_pct, disk_*_bps) are
    None on the sampler's FIRST pass (no previous delta yet)."""

    host: str = DEFAULT_HOST
    mem_total_bytes: int
    mem_free_bytes: int | None = None
    mem_available_bytes: int | None = None
    mem_cached_bytes: int | None = None
    mem_anon_bytes: int | None = None
    mem_shmem_bytes: int | None = None
    mem_slab_reclaimable_bytes: int | None = None
    swap_total_bytes: int | None = None
    swap_free_bytes: int | None = None
    non_free_pct: float | None = None
    cpu_count: int | None = None
    cpu_pct: float | None = None
    cpu_iowait_pct: float | None = None
    load1: float | None = None
    load5: float | None = None
    load15: float | None = None
    disk_root_used_bytes: int | None = None
    disk_root_total_bytes: int | None = None
    disk_root_avail_bytes: int | None = None
    disk_e_used_bytes: int | None = None
    disk_e_total_bytes: int | None = None
    disk_e_avail_bytes: int | None = None
    disk_c_used_bytes: int | None = None
    disk_c_total_bytes: int | None = None
    disk_c_avail_bytes: int | None = None
    disk_read_bps: int | None = None
    disk_write_bps: int | None = None
    watchdog_state: int | None = None
    watchdog: dict[str, Any] | None = None

    def to_row(self) -> tuple:
        return (
            self.host,
            self.mem_total_bytes,
            self.mem_free_bytes, self.mem_available_bytes,
            self.mem_cached_bytes, self.mem_anon_bytes,
            self.mem_shmem_bytes, self.mem_slab_reclaimable_bytes,
            self.swap_total_bytes, self.swap_free_bytes,
            self.non_free_pct,
            self.cpu_count, self.cpu_pct, self.cpu_iowait_pct,
            self.load1, self.load5, self.load15,
            self.disk_root_used_bytes, self.disk_root_total_bytes,
            self.disk_root_avail_bytes,
            self.disk_e_used_bytes, self.disk_e_total_bytes,
            self.disk_e_avail_bytes,
            self.disk_c_used_bytes, self.disk_c_total_bytes,
            self.disk_c_avail_bytes,
            self.disk_read_bps, self.disk_write_bps,
            self.watchdog_state,
            json.dumps(self.watchdog) if self.watchdog is not None else None,
        )


class _CpuTick:
    """One /proc/stat CPU snapshot (user .. steal), plus the busy/idle
    split WSL's own autoMemoryReclaim gate uses (idle = idle + iowait;
    busy = everything else)."""

    __slots__ = ("busy", "idle", "iowait", "total")

    def __init__(self, fields: list[int]) -> None:
        user, nice, system, idle, iowait, irq, softirq, steal = fields[:8]
        self.iowait = iowait
        self.idle = idle + iowait
        self.busy = user + nice + system + irq + softirq + steal
        self.total = self.idle + self.busy

    @classmethod
    def read(cls) -> "_CpuTick | None":
        try:
            with open("/proc/stat", encoding="ascii") as f:
                first = f.readline()
            fields = [int(v) for v in first.split()[1:9]]
        except (OSError, ValueError):
            return None
        return cls(fields)

    def delta_pct(self, prev: "_CpuTick") -> tuple[float | None, float | None]:
        """(busy_pct, iowait_pct) over prev -> self; None on a zero total
        (a counter reset mid-pair — resample next pass)."""
        d_total = self.total - prev.total
        d_busy = self.busy - prev.busy
        d_iowait = self.iowait - prev.iowait
        if d_total <= 0:
            return None, None
        return (
            round(max(0.0, d_busy * 100.0 / d_total), 2),
            round(max(0.0, d_iowait * 100.0 / d_total), 2),
        )


class _DiskTick:
    """One whole-VM /proc/diskstats read/write sector total over the
    physical devices only."""

    __slots__ = ("read_sectors", "write_sectors", "at")

    def __init__(self, read_sectors: int, write_sectors: int,
                 at: float) -> None:
        self.read_sectors = read_sectors
        self.write_sectors = write_sectors
        self.at = at

    @classmethod
    def read(cls) -> "_DiskTick | None":
        total_r = total_w = 0
        try:
            with open("/proc/diskstats", encoding="ascii") as f:
                for line in f:
                    parts = line.split()
                    if len(parts) < 10 or not _DISKSTATS_DEVICE_RE.match(
                            parts[2]):
                        continue
                    total_r += int(parts[5])   # sectors read
                    total_w += int(parts[9])   # sectors written
        except OSError:
            return None
        return cls(total_r, total_w, time.monotonic())

    def delta_bps(self, prev: "_DiskTick") -> tuple[int | None, int | None]:
        """(read_bps, write_bps) over prev -> self; None on a non-positive
        window (clock or counter reset)."""
        dt = self.at - prev.at
        if dt <= 0:
            return None, None
        dr = self.read_sectors - prev.read_sectors
        dw = self.write_sectors - prev.write_sectors
        return (
            max(0, dr) * _SECTOR_BYTES // dt if dr >= 0 else None,
            max(0, dw) * _SECTOR_BYTES // dt if dw >= 0 else None,
        )


class CacheDropTrigger:
    """The cache-watermark monitor's CONDITION side: watch each pass's
    non-free pct; at/above the high watermark POST ``/cache-drop`` to
    the maintainer (the fleet's action executor — it runs the root
    helper under its scoped sudo -n entry). This class NEVER reclaims:
    it fires, records, and files the cautions.

    Episode + retry semantics: a fire opens an EPISODE that closes when
    a later pass observes pct < low (the normal case — the helper rests
    there) or pct < high (floor hit early). While an episode is open no
    second fire is made. A FAILED fire (maintainer unreachable, sudo
    refused, helper error) does NOT open one — it records degraded
    (1-2 consecutive failures) / stale (>= 3: the action PATH is down)
    on the row and retries after a cooldown, one deduplicated caution
    per transition. A pass above high inside the cooldown after a
    SUCCESSFUL fire (the hammer guard) reports ok — the executor did
    its job; refilling pressure is not a fault."""

    def __init__(self) -> None:
        self._high_pct = _TRIGGER_HIGH_PCT
        self._low_pct = _TRIGGER_LOW_PCT
        self._episode_active = False
        self._fail_streak = 0
        self._next_fire_ok_at = 0.0  # monotonic — the retry cooldown
        # Whether the ACTIVE cooldown follows a SUCCESSFUL fire (the
        # hammer guard) rather than a failed one — a pass above high
        # inside a success cooldown is pressure refilling, NOT an
        # executor fault (2026-12-07: a healthy 82%→65% drop was
        # reported as "executor failed: None" when the cache refilled
        # past high inside the 300s guard).
        self._cooldown_from_success = False
        self._requests_total = 0
        self._bytes_reclaimed_total = 0
        self._last_result: dict | None = None
        self._last_error: str | None = None
        self._last_request_at: str | None = None
        self._last_cautioned: str | None = None

    # -- the action leg ----------------------------------------------------

    @staticmethod
    def _maintainer_base_url() -> str:
        """The maintainer's base url from the cluster config (the
        maintainer_client resolver's shape; 127.0.0.1:8775 fallback so
        a config hiccup degrades to the standard port, never to a
        silent no-op)."""
        try:
            from server_cluster._common.config import ClusterConfig
            area = ClusterConfig.load().areas["maintainer"]
            return f"http://{area.host}:{area.port}"
        except Exception:  # noqa: BLE001 — config trouble = standard port
            return "http://127.0.0.1:8775"

    def _fire(self) -> None:
        """One POST to the maintainer's /cache-drop. Updates the
        counters / last_result / last_error; never raises."""
        self._requests_total += 1
        self._last_request_at = datetime.now(timezone.utc).isoformat(
            timespec="seconds")
        try:
            resp = post_json(
                f"{self._maintainer_base_url()}/cache-drop",
                json_body={
                    "until_pct": int(self._low_pct),
                },
                timeout_s=_ACTION_TIMEOUT_S,
            )
        except InternalRequestError as exc:
            self._last_error = f"maintainer request failed: {exc}"
            self._last_result = None
            return
        if not isinstance(resp, dict) or "ok" not in resp:
            self._last_error = f"bad /cache-drop answer: {str(resp)[:200]}"
            self._last_result = None
            return
        self._last_result = resp
        if resp.get("ok") is True:
            self._last_error = None
            reclaimed = resp.get("bytes_reclaimed")
            if isinstance(reclaimed, (int, float)):
                self._bytes_reclaimed_total += int(reclaimed)
        else:
            self._last_error = str(resp.get("error") or "cache drop failed")

    # -- one pass -----------------------------------------------------------

    def observe(self, non_free_pct: float | None) -> tuple[int, dict]:
        """Feed one pass's non-free pct; returns (watchdog_state_code,
        payload) for the row. Fires the maintainer when armed, at/above
        the high watermark, and outside the cooldown."""
        state = "ok"
        if non_free_pct is not None and non_free_pct >= self._high_pct:
            if self._episode_active or time.monotonic() < self._next_fire_ok_at:
                if self._episode_active:
                    state = "reclaiming"
                elif self._cooldown_from_success:
                    # Inside the hammer guard after a SUCCESSFUL drop —
                    # the executor is healthy; pressure refilling past
                    # high is not its fault. No fire (the guard), no
                    # caution.
                    state = "ok"
                else:
                    state = "degraded"
                    if self._fail_streak:
                        state = ("stale" if self._fail_streak >= _STALE_AFTER_FAILURES
                                 else "degraded")
            else:
                state = "reclaiming"
                self._fire()
                if self._last_error is None:
                    self._fail_streak = 0
                    self._last_cautioned = None
                    self._next_fire_ok_at = time.monotonic() + _RETRY_COOLDOWN_S
                    self._cooldown_from_success = True
                    # The episode stays open until a pass OBSERVES the
                    # rest point (final_pct lies when the floor broke
                    # early); the cooldown above is the hammer guard.
                else:
                    self._fail_streak += 1
                    self._next_fire_ok_at = time.monotonic() + _RETRY_COOLDOWN_S
                    self._cooldown_from_success = False
                    state = ("stale" if self._fail_streak >= _STALE_AFTER_FAILURES
                             else "degraded")
        elif non_free_pct is not None and non_free_pct < self._low_pct:
            self._episode_active = False
            if self._fail_streak:
                self._fail_streak = 0
                self._last_cautioned = None
        if non_free_pct is not None and self._low_pct <= non_free_pct < self._high_pct:
            self._episode_active = False

        self._caution_if_needed(state)
        return CACHE_WATCHDOG_STATE_CODE[state], self._payload(state)

    def _payload(self, state: str) -> dict:
        return {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "high_pct": self._high_pct,
            "low_pct": self._low_pct,
            "state": state,
            "executor": "maintainer POST /cache-drop",
            "helper": "/usr/local/bin/oxpicious-cache-drop.sh",
            "requests_total": self._requests_total,
            "bytes_reclaimed_total": self._bytes_reclaimed_total,
            "last_request_at": self._last_request_at,
            "last_result": self._last_result,
            "last_error": self._last_error,
        }

    def _caution_if_needed(self, state: str) -> None:
        """One deduplicated caution at each transition INTO degraded /
        stale; recovery (a successful fire or an in-band pass) re-arms."""
        if state not in ("degraded", "stale"):
            self._last_cautioned = None
            return
        if state == self._last_cautioned:
            return
        # Degraded = the executor answered badly — its log has the
        # detail; stale = the path is down — this resident's log.
        if state == "degraded":
            log_context = {
                "file": f"logs/{datetime.now():%Y-%m-%d}/"
                        f"server_cluster.maintainer.log",
            }
            title = f"cache-drop executor failed: {str(self._last_error)[:160]}"
        else:
            log_context = {
                "file": f"logs/{datetime.now():%Y-%m-%d}/"
                        f"database.computer_monitor.log",
                "keyword": "cache-drop",
            }
            title = ("cache-drop action path down — maintainer/helper "
                     "failed 3+ consecutive fires")
        try:
            record_caution(
                source="service", severity="warning", title=title,
                dedupe_key=f"computer_monitor.cache_drop_{state}",
                detail={"state": state,
                        "requests_total": self._requests_total,
                        "last_result": self._last_result,
                        "last_error": self._last_error,
                        "log_context": log_context},
                service=SERVICE,
            )
        except Exception:  # noqa: BLE001 — cautioning must never lose a pass
            logger.warning("cache-drop caution record failed", exc_info=True)
        self._last_cautioned = state


class ComputerSampler:
    """Reads /proc + statvfs into a HostHealthSample; stateful across
    passes for the two rate axes (CPU, disk throughput). Every probe is
    fail-soft — a missing field degrades to None, never to a lost pass."""

    def __init__(self, host: str = DEFAULT_HOST) -> None:
        self._host = host
        self._prev_cpu: _CpuTick | None = None
        self._prev_disk: _DiskTick | None = None
        # The cache-watermark CONDITION TRIGGER (fires the maintainer's
        # /cache-drop; carries the row's watchdog state + payload).
        self._trigger = CacheDropTrigger()

    # -- /proc readers ----------------------------------------------------

    @staticmethod
    def _read_meminfo() -> dict[str, int]:
        """kB fields -> bytes; missing fields drop out."""
        out: dict[str, int] = {}
        try:
            with open("/proc/meminfo", encoding="ascii") as f:
                for line in f:
                    key, _, rest = line.partition(":")
                    if key in _MEMINFO_FIELDS:
                        out[key] = int(rest.split()[0]) * 1024
        except (OSError, ValueError, IndexError):
            pass
        return out

    @staticmethod
    def _read_loadavg() -> tuple[float, float, float] | None:
        try:
            parts = Path("/proc/loadavg").read_text(
                encoding="ascii").split()[:3]
            return tuple(float(v) for v in parts)  # type: ignore[return-value]
        except (OSError, ValueError, IndexError):
            return None

    @staticmethod
    def _read_statvfs(path: str) -> tuple[int, int, int] | None:
        """(used, total, avail-to-non-root) bytes; None when the mount is
        absent (a drvfs drive not mounted yet)."""
        try:
            st = os.statvfs(path)
        except OSError:
            return None
        if st.f_blocks <= 0 or st.f_frsize <= 0:
            return None
        total = st.f_blocks * st.f_frsize
        used = (st.f_blocks - st.f_bfree) * st.f_frsize
        avail = st.f_bavail * st.f_frsize
        return used, total, max(0, avail)

    # -- one pass ----------------------------------------------------------

    def sample(self) -> HostHealthSample:
        mem = self._read_meminfo()
        total = mem.get("MemTotal")
        free = mem.get("MemFree")
        non_free_pct = (
            round((total - free) * 100.0 / total, 2)
            if total and free is not None and total > 0 else None)

        cpu = _CpuTick.read()
        cpu_pct = cpu_iowait_pct = None
        if cpu is not None and self._prev_cpu is not None:
            cpu_pct, cpu_iowait_pct = cpu.delta_pct(self._prev_cpu)
        if cpu is not None:
            self._prev_cpu = cpu

        disk = _DiskTick.read()
        read_bps = write_bps = None
        if disk is not None and self._prev_disk is not None:
            read_bps, write_bps = disk.delta_bps(self._prev_disk)
        if disk is not None:
            self._prev_disk = disk

        load = self._read_loadavg()
        root = self._read_statvfs("/")
        e_drive = self._read_statvfs("/mnt/e")
        c_drive = self._read_statvfs("/mnt/c")
        # The cache-watermark CONDITION TRIGGER: fires the maintainer's
        # /cache-drop when armed + at/above the high watermark; returns
        # the row's watchdog state code + payload (its own state machine,
        # lifetime totals, the action's last result).
        wd_state, wd_payload = self._trigger.observe(non_free_pct)

        return HostHealthSample(
            host=self._host,
            mem_total_bytes=total or 0,
            mem_free_bytes=free,
            mem_available_bytes=mem.get("MemAvailable"),
            mem_cached_bytes=mem.get("Cached"),
            mem_anon_bytes=mem.get("AnonPages"),
            mem_shmem_bytes=mem.get("Shmem"),
            mem_slab_reclaimable_bytes=mem.get("SReclaimable"),
            swap_total_bytes=mem.get("SwapTotal"),
            swap_free_bytes=mem.get("SwapFree"),
            non_free_pct=non_free_pct,
            cpu_count=os.cpu_count(),
            cpu_pct=cpu_pct,
            cpu_iowait_pct=cpu_iowait_pct,
            load1=load[0] if load else None,
            load5=load[1] if load else None,
            load15=load[2] if load else None,
            disk_root_used_bytes=root[0] if root else None,
            disk_root_total_bytes=root[1] if root else None,
            disk_root_avail_bytes=root[2] if root else None,
            disk_e_used_bytes=e_drive[0] if e_drive else None,
            disk_e_total_bytes=e_drive[1] if e_drive else None,
            disk_e_avail_bytes=e_drive[2] if e_drive else None,
            disk_c_used_bytes=c_drive[0] if c_drive else None,
            disk_c_total_bytes=c_drive[1] if c_drive else None,
            disk_c_avail_bytes=c_drive[2] if c_drive else None,
            disk_read_bps=read_bps,
            disk_write_bps=write_bps,
            watchdog_state=wd_state,
            watchdog=wd_payload,
        )


class ComputerMonitor:
    """The resident loop: sample -> append one row (+ retention trim)
    per pass; never raises past a logged [ALERT] — the sampler must
    outlive everything it reads (the db_health run_pass contract)."""

    def __init__(self, retain_days: int = _DEFAULT_RETAIN_DAYS,
                 host: str = DEFAULT_HOST) -> None:
        self._retain_days = retain_days
        self._sampler = ComputerSampler(host=host)

    def run_pass(self) -> None:
        try:
            sample = self._sampler.sample()
            conn = get_db_connection()
            try:
                with conn.cursor() as cur:
                    if self._retain_days > 0:
                        cur.execute(_RETENTION_SQL, (self._retain_days,))
                    cur.execute(_INSERT_SQL, sample.to_row())
            finally:
                conn.close()
            logger.info(
                "[ok] mem used=%.1f%% cache=%.1fGiB anon=%.1fGiB shmem=%.1fGiB "
                "cpu=%s%% watchdog=%s",
                sample.non_free_pct if sample.non_free_pct is not None else -1,
                (sample.mem_cached_bytes or 0) / 2**30,
                (sample.mem_anon_bytes or 0) / 2**30,
                (sample.mem_shmem_bytes or 0) / 2**30,
                f"{sample.cpu_pct:.1f}" if sample.cpu_pct is not None else "?",
                {v: k for k, v in CACHE_WATCHDOG_STATE_CODE.items()}.get(
                    sample.watchdog_state, "never-reported"),
            )
        except Exception as e:  # noqa: BLE001 — the sampler must outlive its target
            logger.error(
                "[ALERT] sample pass failed (%s: %s) — row for this pass "
                "lost; will retry next interval", type(e).__name__, e)

    def run_forever(self, interval_s: float) -> None:
        logger.info("computer_monitor started (interval %.0fs, retain %dd)",
                    interval_s, self._retain_days)
        while True:
            started = time.monotonic()
            self.run_pass()
            # Sleep the REMAINDER of the interval so pass time does not
            # stretch the cadence (the db_health contract).
            time.sleep(max(0.0, interval_s - (time.monotonic() - started)))


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="python -m database.computer_monitor",
        description="Always-on computer-hardware sampler for the WSL/Linux "
                    "host, appending to monitor.host_health.",
    )
    parser.add_argument(
        "--interval", type=float, default=60.0,
        help="seconds between sample passes (default 60)",
    )
    parser.add_argument(
        "--once", action="store_true",
        help="one sample pass and exit (no heartbeat registration)",
    )
    parser.add_argument(
        "--retain-days", type=int, default=_DEFAULT_RETAIN_DAYS,
        help="purge INTRADAY samples older than this many days; "
             "0 disables (default 7)",
    )
    parser.add_argument(
        "--host", default=DEFAULT_HOST,
        help="the host value rows carry (default 'wsl')",
    )
    args = parser.parse_args()

    monitor = ComputerMonitor(retain_days=args.retain_days, host=args.host)
    if args.once:
        monitor.run_pass()
        return 0

    register_service(SERVICE, scope="database", sub_scope="monitoring")
    monitor.run_forever(args.interval)
    return 0


if __name__ == "__main__":
    sys.exit(main())
