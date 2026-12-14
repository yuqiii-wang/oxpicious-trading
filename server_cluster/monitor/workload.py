"""server_cluster.monitor.workload — the continuous high-workload
watch (2026-12-08, user-directed).

The DETECTOR half of the recycle rule (the maintainer's
``maintainer/recycle.py`` is the action half): a daemon thread on this
server — the fleet's ops area, already the host reporter — recomputes
every ``workload_scan_s`` (default 120s) which processes have been high
on CPU or GPU for ONE CONTINUOUS hour, and for each one files a warning
caution (the Cautions tab's alert) and POSTs the maintainer's
``/processes/{service}/recycle`` — kill, rest two minutes, restart.

THE CLOCK (the user's rule, verbatim): a process's continuous-high
streak is computed from its own ``monitor.service_resource_audit`` rows
(one per ~60s heartbeat beat, the self-sampled cpu_pct / vram account).
Walking the window newest→oldest, the streak grows while EVERY sample
is high and dies the moment one sample is below a threshold — one
disappeared high usage resets the continuous time clock. A gap of
MISSING samples up to ``streak_gap_s`` (three beats) keeps the streak
(a lost beat is a DB hiccup, not a rest); a LOW sample never does. The
recycle fires only at streak ≥ ``high_sustain_s`` (3600s) while the
newest sample is still high — an oscillating process (bursts with rest
phases) never accumulates, exactly as the rule says.

WHAT COUNTS AS HIGH:

* CPU — the beat's ``cpu_pct`` (percent of the WHOLE machine) as busy
  CORES (the ps/top convention): ``cpu_pct / 100 × core_count ≥
  high_cpu_cores`` (default 0.75). A single-core spin on the 24-core
  host reads ~4% machine-wide and trips; the model host's ~0.7-core
  baseline stays under.
* GPU — per-process GPU utilization is not observable under WSL (the
  service_metrics constraint): the only per-beat GPU signal is the HOST
  reporter's device-wide snapshot (``host_sample``: ``gpu_util_pct`` +
  the guest pids holding GPU memory). A sample is GPU-high when the
  device was at ``high_gpu_util_pct``+ at that minute AND the process's
  pid held GPU memory (±90s attribution). The attribution is
  device-coarse — every memory holder reads as a user while any one of
  them computes — so a GPU recycle may catch an idle model host beside
  the real offender; the two-minute restart and the cooldown bound the
  collateral, and the caution trail names exactly what fired.

WHO IS RECYCLED: every service with an owning area
(``catalog.resolve_area`` — residents exact-match, then module
prefixes), EXCEPT the forbidden lives (``RECYCLE_FORBIDDEN`` — this
server and the maintainer; they are ALERT-ONLY: the stream watchdog
owns the one, the other cannot be killed by the responder itself).
Pipeline job children ARE recyclable: their original invocation is
replayed from the owning area's spawn ledger. A nightly chain pass in
flight (``pipeline_pass_in_flight``) defers the recycle leg
(alert-only for the pass) — the maintainer refuses under the same
guard, this is the detector-side net. A per-service cooldown
(``recycle_cooldown_s``, default 2h) bounds a kill-restart flap.

Surfaces: ``GET /workload`` (the last scan's streak table — the clock
state) and ``POST /workload/scan`` (one pass NOW, firing included) —
the Express monitor routes proxy both. The pass itself never raises out
of the thread loop; a DB outage degrades to a logged pass skip.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Request

from .data_definitions import (
    WorkloadRow, WorkloadStatus, WorkloadThresholds,
)

logger = logging.getLogger(__name__)

# The GPU attribution tolerance: how far a process sample may sit from
# a host snapshot (one beat + slop) for the device numbers to count as
# ITS minute.
_HOST_MATCH_S = 90.0

# The scan window's slack over the sustain threshold — enough headroom
# for the full streak plus a beat or two of rounding.
_WINDOW_SLACK_S = 900.0

# SQL (sync psycopg `%s` placeholders — the monitoring-internals inline
# style of service_metrics.py / resident_supervisor.py; the canonical
# DDL banner is database/sql/monitoring/service_resource_audit.sql).

# The window's per-process samples (age in seconds — the pass converts
# to a comparable epoch once).
_AUDIT_WINDOW_SQL = """
SELECT service, pid,
       EXTRACT(EPOCH FROM (now() - sampled_at))::bigint AS age_s,
       cpu_pct
FROM monitor.service_resource_audit
WHERE sampled_at > now() - make_interval(secs => %s)
ORDER BY service, pid, sampled_at
"""

# The host reporter's device-wide GPU snapshots in the same window
# (only its rows carry host_sample — one nvidia-smi pair per minute for
# the whole fleet).
_HOST_GPU_SQL = """
SELECT EXTRACT(EPOCH FROM (now() - sampled_at))::bigint AS age_s,
       host_sample
FROM monitor.service_resource_audit
WHERE service = %s
  AND sampled_at > now() - make_interval(secs => %s)
  AND host_sample IS NOT NULL
ORDER BY sampled_at
"""


class _Sample:
    """One audit row, reduced to what the streak needs (ts as epoch
    seconds for gap math; the report keeps the derived views)."""

    __slots__ = ("ts", "cpu_pct", "gpu_util", "gpu_high")

    def __init__(self, ts: float, cpu_pct: float | None) -> None:
        self.ts = ts
        self.cpu_pct = cpu_pct
        self.gpu_util: float | None = None
        self.gpu_high = False


class WorkloadWatch:
    """The detector: one daemon thread, one pass = query + streaks +
    (fire). The routers and the loop share ONE instance (the
    app.state.workload shape)."""

    def __init__(self, config) -> None:  # AreaConfig — untyped import-light
        self._config = config
        self._cpu_cores = float(config.high_cpu_cores)
        self._gpu_util = float(config.high_gpu_util_pct)
        self._sustain_s = float(config.high_sustain_s)
        self._scan_s = float(config.workload_scan_s)
        self._gap_s = float(config.streak_gap_s)
        self._cooldown_s = float(config.recycle_cooldown_s)
        self._ncpu = self._core_count()
        # service → monotonic fire stamp (the per-service cooldown)
        self._fired_at: dict[str, float] = {}
        # service → the last pass's action note (surfaced on its row)
        self._recycle_state: dict[str, str] = {}
        self._last_status: WorkloadStatus | None = None
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    @staticmethod
    def _core_count() -> int:
        """Logical cores of the host the fleet runs in (the audit's
        cpu_pct is a percent of THIS machine)."""
        try:
            import psutil

            n = psutil.cpu_count(logical=True)
            if n:
                return int(n)
        except Exception:  # noqa: BLE001 — psutil is optional here too
            pass
        return os.cpu_count() or 1

    # ------------------------------------------------------------------
    # lifecycle
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Start the pass loop (the first pass waits one full cadence —
        the audit is already accumulating; no boot stampede)."""
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._loop, name="monitor-workload-watch", daemon=True)
        self._thread.start()
        logger.info(
            "workload watch started: cpu≥%.2f cores (%d logical), "
            "gpu≥%.0f%%, sustain %.0fs, scan %.0fs, cooldown %.0fs",
            self._cpu_cores, self._ncpu, self._gpu_util, self._sustain_s,
            self._scan_s, self._cooldown_s)

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=self._scan_s + 1.0)

    def _loop(self) -> None:
        while not self._stop_event.wait(self._scan_s):
            try:
                self.run_pass(fire=True)
            except Exception:  # noqa: BLE001 — a watch pass never takes
                logger.exception(  # noqa: BLE001 — the server down
                    "workload watch pass failed — retrying next scan")

    # ------------------------------------------------------------------
    # one pass
    # ------------------------------------------------------------------

    def run_pass(self, fire: bool = True) -> WorkloadStatus:
        """Query the window, compute every life's streak, fire the
        alert + recycle for the ripe ones. Returns the whole status
        (also cached for GET /workload)."""
        rows_by_life, host_marks = self._fetch()
        del host_marks  # the device numbers were folded onto the samples
        rows: list[WorkloadRow] = []
        for (service, pid), samples in sorted(rows_by_life.items()):
            row = self._evaluate(service, pid, samples)
            if fire and row is not None and row.streak_s >= self._sustain_s \
                    and row.high_now:
                row.recycle_state = self._fire(row, samples)
            if row is not None:
                rows.append(row)
        now_mono = time.monotonic()
        status = WorkloadStatus(
            scanned_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            thresholds=WorkloadThresholds(
                cpu_cores=self._cpu_cores, gpu_util_pct=self._gpu_util,
                sustain_s=self._sustain_s, scan_s=self._scan_s,
                cooldown_s=self._cooldown_s),
            rows=rows,
            fired_recent=[svc for svc, at in self._fired_at.items()
                          if now_mono - at < self._cooldown_s],
        )
        self._last_status = status
        return status

    # -- the data ---------------------------------------------------------

    def _fetch(self) -> tuple[dict[tuple[str, int], list[_Sample]],
                              list[tuple[float, float, set[int]]]]:
        """The window's samples grouped per (service, pid) + the host
        GPU marks as (ts, util, pids). Best-effort read on the
        lag-gated routed connection; an empty window (fresh DB, a read
        outage raising) propagates to the caller's guard."""
        from _common.db_commons import get_routed_connection

        window = self._sustain_s + _WINDOW_SLACK_S
        now_epoch = time.time()
        rows_by_life: dict[tuple[str, int], list[_Sample]] = {}
        with get_routed_connection(_AUDIT_WINDOW_SQL) as conn:
            with conn.cursor() as cur:
                cur.execute(_AUDIT_WINDOW_SQL, (window,))
                for service, pid, age_s, cpu_pct in cur.fetchall():
                    if not service or pid is None:
                        continue
                    sample = _Sample(now_epoch - age_s, cpu_pct)
                    rows_by_life.setdefault(
                        (service, pid), []).append(sample)
        host_marks: list[tuple[float, float, set[int]]] = []
        with get_routed_connection(_HOST_GPU_SQL) as conn:
            with conn.cursor() as cur:
                cur.execute(_HOST_GPU_SQL, (self._config.service, window))
                for age_s, host_sample in cur.fetchall():
                    if not isinstance(host_sample, dict):
                        continue
                    util = host_sample.get("gpu_util_pct")
                    pids = host_sample.get("gpu_pids")
                    host_marks.append((
                        now_epoch - age_s,
                        float(util) if isinstance(util, (int, float)) else -1.0,
                        {int(p) for p in pids or [] if isinstance(p, int)},
                    ))
        # Fold the device numbers onto the per-process samples (±90s):
        # a sample is GPU-high when the device was at/over the threshold
        # at ITS minute and this pid held GPU memory then.
        for (service, pid), samples in rows_by_life.items():
            del service
            for sample in samples:
                mark = self._nearest_mark(sample.ts, host_marks)
                if mark is None:
                    continue
                _ts, util, pids = mark
                sample.gpu_util = util if util >= 0 else None
                sample.gpu_high = util >= self._gpu_util and pid in pids
        return rows_by_life, host_marks

    @staticmethod
    def _nearest_mark(ts: float,
                      marks: list[tuple[float, float, set[int]]],
                      ) -> tuple[float, float, set[int]] | None:
        best = None
        best_dt = _HOST_MATCH_S + 1.0
        for mark_ts, util, pids in marks:
            dt = abs(mark_ts - ts)
            if dt < best_dt:
                best, best_dt = (mark_ts, util, pids), dt
        return best if best_dt <= _HOST_MATCH_S else None

    # -- the clock ---------------------------------------------------------

    def _evaluate(self, service: str, pid: int,
                  samples: list[_Sample]) -> WorkloadRow | None:
        """One life's row. The streak walks newest→oldest: it dies at the
        first low sample (THE reset) or at a missing-sample gap wider
        than ``streak_gap_s``; its length is newest.ts − oldest-high.ts
        of the surviving suffix."""
        newest = samples[-1]
        high, kind = self._sample_high(newest)
        streak_s = 0.0
        if high:
            streak_s = self._streak_s(samples)
        now_mono = time.monotonic()
        fired_at = self._fired_at.get(service)
        cooldown_left = (None if fired_at is None
                         else max(0.0, self._cooldown_s
                                  - (now_mono - fired_at)))
        last_fired_iso = None
        if fired_at is not None:
            wall = datetime.now(timezone.utc).timestamp() \
                - (now_mono - fired_at)
            last_fired_iso = datetime.fromtimestamp(
                wall, tz=timezone.utc).isoformat(timespec="seconds")
        return WorkloadRow(
            service=service, pid=pid, high_now=high, kind=kind,
            streak_s=round(streak_s, 1),
            cores_now=(None if newest.cpu_pct is None else round(
                newest.cpu_pct / 100.0 * self._ncpu, 2)),
            gpu_util_now=newest.gpu_util,
            samples=len(samples),
            last_fired_at=last_fired_iso,
            cooldown_left_s=(round(cooldown_left, 1)
                             if cooldown_left is not None else None),
            recycle_state=self._recycle_state.get(service),
        )

    def _streak_s(self, samples: list[_Sample]) -> float:
        newest_ts = samples[-1].ts
        streak_s = 0.0
        prev_ts: float | None = None
        for sample in reversed(samples):  # newest → oldest
            if prev_ts is not None and prev_ts - sample.ts > self._gap_s:
                break  # the samples went missing — the streak cannot
            high, _kind = self._sample_high(sample)
            if not high:
                break  # one low sample resets the continuous clock
            streak_s = newest_ts - sample.ts
            prev_ts = sample.ts
        return streak_s

    def _sample_high(self, sample: _Sample) -> tuple[bool, str | None]:
        """(high, kind) for one sample: CPU-high = the beat's machine
        share is ≥ ``high_cpu_cores`` busy cores; GPU-high = the device
        was ≥ ``high_gpu_util_pct`` and this pid held GPU memory at
        that minute (folded in _fetch)."""
        cpu_high = (sample.cpu_pct is not None
                    and sample.cpu_pct / 100.0 * self._ncpu
                    >= self._cpu_cores)
        kinds: list[str] = []
        if cpu_high:
            kinds.append("cpu")
        if sample.gpu_high:
            kinds.append("gpu")
        return bool(kinds), "+".join(kinds) or None

    # -- the fire ---------------------------------------------------------

    def _fire(self, row: WorkloadRow,
              samples: list[_Sample]) -> str:
        """One ripe life: the caution alert + the maintainer recycle
        request (subject to eligibility / cooldown / the chain-pass
        deferral). Returns the action note for the row. Never raises."""
        service, pid = row.service, row.pid
        now_mono = time.monotonic()
        fired_at = self._fired_at.get(service)
        if fired_at is not None and \
                now_mono - fired_at < self._cooldown_s:
            return (f"cooldown ({row.cooldown_left_s:.0f}s left) — "
                    "alert suppressed")
        if service in self._forbidden():
            note = "alert only: this life is not recyclable through " \
                   "the recycle face (watchdog/maintainer pair)"
            self._alert(row, samples, note)
            self._fired_at[service] = now_mono
            return note
        from .._common.catalog import resolve_area

        if resolve_area(service) is None:
            note = "alert only: no area owns this service"
            self._alert(row, samples, note)
            self._fired_at[service] = now_mono
            return note
        from .._common.maintainer_client import (
            pipeline_pass_in_flight, recycle_via_maintainer,
        )

        if pipeline_pass_in_flight():
            note = ("recycle DEFERRED: a nightly chain pass is in "
                    "flight — alert only for the pass")
            self._alert(row, samples, note)
            self._fired_at[service] = now_mono
            return note
        payload = {
            "pid": pid,
            "reason": f"continuous high {row.kind} workload for "
                      f"{row.streak_s / 60.0:.0f} min",
            "source": "monitor.workload",
            "kind": row.kind,
            "duration_s": row.streak_s,
            "evidence": {
                "thresholds": {
                    "cpu_cores": self._cpu_cores,
                    "gpu_util_pct": self._gpu_util,
                    "sustain_s": self._sustain_s,
                },
                "cores_now": row.cores_now,
                "gpu_util_now": row.gpu_util_now,
                "tail": [{"age_s": round(time.time() - s.ts, 1),
                          "cpu_pct": s.cpu_pct, "gpu_util": s.gpu_util}
                         for s in samples[-5:]],
            },
        }
        resp = recycle_via_maintainer(service, payload)
        if resp is None:
            note = "recycle request FAILED (maintainer unreachable / " \
                   "bad answer) — alert stands"
        elif not resp.get("ok"):
            note = f"recycle REFUSED: {resp.get('detail') or resp.get('action')}"
        else:
            note = (f"recycle REQUESTED: {resp.get('action')} "
                    f"(killed pid {resp.get('killed_pid')}, restart "
                    f"at {resp.get('restart_at')})")
        self._alert(row, samples, note)
        self._fired_at[service] = now_mono
        self._recycle_state[service] = note
        logger.warning(
            "[ALERT] %s (pid %s): continuous %s workload %.0f min — %s",
            service, pid, row.kind, row.streak_s / 60.0, note)
        return note

    def _forbidden(self) -> frozenset[str]:
        from .._common.catalog import RECYCLE_FORBIDDEN

        return RECYCLE_FORBIDDEN

    def _alert(self, row: WorkloadRow, samples: list[_Sample],
               note: str) -> None:
        """The warning caution (ONE per fire — the dedupe key carries the
        service, so a recurrence bumps its open row instead of flooding
        the tab)."""
        from _common.caution_log import record as record_caution

        minutes = row.streak_s / 60.0
        title = (f"continuous high {row.kind} workload {minutes:.0f} min "
                 f"on {row.service} (pid {row.pid}) — {note}")
        try:
            record_caution(
                source="service", severity="warning", title=title,
                dedupe_key=f"high-workload:{row.service}",
                service=row.service,
                detail={
                    "kind": row.kind, "duration_s": row.streak_s,
                    "pid": row.pid, "cores_now": row.cores_now,
                    "gpu_util_now": row.gpu_util_now,
                    "thresholds": {
                        "cpu_cores": self._cpu_cores,
                        "gpu_util_pct": self._gpu_util,
                        "sustain_s": self._sustain_s,
                    },
                    "tail": [{"age_s": round(time.time() - s.ts, 1),
                              "cpu_pct": s.cpu_pct,
                              "gpu_util": s.gpu_util}
                             for s in samples[-5:]],
                },
            )
        except Exception:  # noqa: BLE001 — the alert never fails a pass
            logger.warning("workload alert caution failed", exc_info=True)

    # ------------------------------------------------------------------
    # reads
    # ------------------------------------------------------------------

    def status_snapshot(self) -> WorkloadStatus:
        """The last pass's view (a compute-only pass when the watch has
        not scanned yet — never fires)."""
        if self._last_status is None:
            return self.run_pass(fire=False)
        return self._last_status


# ---------------------------------------------------------------------------
# router
# ---------------------------------------------------------------------------

router = APIRouter(tags=["workload"])


def _watch(request: Request) -> WorkloadWatch:
    return request.app.state.workload


@router.get("/workload", response_model=WorkloadStatus)
async def workload_status(request: Request) -> WorkloadStatus:
    """The last scan's streak table — every monitored life's
    continuous-high clock (0 when not high), the thresholds and the
    cooldown state."""
    import asyncio

    return await asyncio.to_thread(_watch(request).status_snapshot)


@router.post("/workload/scan", response_model=WorkloadStatus)
async def workload_scan(request: Request) -> WorkloadStatus:
    """One detector pass NOW (firing included): recompute the streaks
    from the audit, alert + recycle the ripe ones."""
    import asyncio

    return await asyncio.to_thread(_watch(request).run_pass, True)
