"""server_cluster._common.resident_supervisor — the area's always-on
children, converging to their desired state.

Two-level supervision: ``database.stream_watchdog`` heartbeat-scans the
monitor server; each server supervises its own area's residents (for
the monitor: the seven other cluster servers, the six infra daemons and
the watchdog itself — the completed 2026-11 resident migration; for the
downloader: the five stream pollers that moved out of
``MONITORED_SERVICES``). The loop every ``poll_interval_s``:

1. A resident with a dead/unknown pid is ADOPTED when it is actually
   running (``/proc`` scan — an operator may have started it by hand);
   an adopted resident is left running,
   whatever its desired state says (desired ``stopped`` only means
   "don't START it", never "kill what the operator started").
2. A resident that is NOT running and DESIRES ``running`` is started —
   unless the crash-loop guard holds it back: more than
   ``crash_burst_limit`` starts within ``crash_burst_window_s`` back
   the resident off for ``crash_backoff_s`` (the stream watchdog's
   burst-guard values by default).
3. The SLOW sub-passes ride every ~12th loop (the watchdog's 60s
   cadence): the stale-code restart (``_check_staleness``) and the
   HUNG restart (``_check_hung``) — a live pid whose heartbeat beat is
   older than ``hung_after_s`` is a wedged runtime (stuck I/O, dead
   work loop): terminated + restarted, the watchdog's HUNG_AFTER_S
   rule.

A manual stop (``POST /processes/{service}/stop``) flips the desired
state to ``stopped`` and PERSISTS it under the gitignored
``server_cluster/_state/`` — the whole point of the takeover: unlike
under the central watchdog, a deliberately stopped resident stays
stopped across restarts. ``start``/``restart`` flip it back and act
immediately (explicit operator intent bypasses the backoff).

2026-11-13 — DETECTION / EXECUTION SPLIT, then 2026-11-21 — EXECUTOR
DEMOTION (control unification plan Phase 2): the split made this class
the DETECTOR only, delegating every start/restart to the maintainer
server (the then-ONE executor). The demotion returned execution HERE:
whoever configures a child also spawns it, so the supervisor spawns
in process again (``ProcessManager.spawn`` — the bootstrap path, now
the only routine path) and the maintainer keeps ONE direct-control
path — the EMERGENCY spawn of a resident whose scope server is
unreachable (``server_cluster/maintainer/processes.py``). The
``restart_delegate`` parameter stays wired to the deprecated
``restart_via_maintainer`` config flag (false everywhere; removed
after the observation window). A STALE resident — its heartbeat
``code_fingerprint`` no longer matches the on-disk sources — is
detected here too (slow sub-pass, the stream watchdog's debounced
rule) and restarted through the same path.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path
from typing import Callable

from pydantic import BaseModel, Field

from .config import STATE_DIR, AreaConfig, ResidentSpec
from .maintainer_client import pipeline_pass_in_flight
from .process_manager import ProcessManager, find_running_module

logger = logging.getLogger(__name__)

# The slow sub-pass cadence: every Nth converge pass (5s poll →
# ~60s), the same interval database/stream_watchdog.py scans at — a
# content hash over the resident's source roots is milliseconds-cheap
# but pointless per-5s; the same cadence carries the hung pass (a beat
# age read per resident is one query for the whole table).
_STALE_CHECK_EVERY_PASSES = 12

_FINGERPRINT_SQL = """
SELECT code_fingerprint
FROM monitor.service_heartbeat
WHERE service = %s
"""

_BEAT_AGE_SQL = """
SELECT service, EXTRACT(EPOCH FROM (now() - beat_at))::bigint
FROM monitor.service_heartbeat
WHERE service = ANY(%s)
"""

# The child-REPORTED progress states (Phase 4, 2026-11-21 control
# unification): a FRESH beat with a paused report is a DELIBERATE
# pause, not a wedged runtime — the hung pass reads it (gap 8) and the
# fleet views show it distinctly. The query carries the report's AGE
# too (a stale report of ``paused`` proves nothing about NOW) and NO
# beat filter — the hung pass reads it precisely in the STALE-beat
# band. Best effort end to end: a pre-Phase-4 schema (no columns yet)
# or a DB outage yields {} and the pass runs exactly as before.
_PROGRESS_STATES_SQL = """
SELECT service, progress_state,
       EXTRACT(EPOCH FROM (now() - progress_at))::bigint
FROM monitor.service_heartbeat
WHERE service = ANY(%s)
  AND progress_state IS NOT NULL
"""

# The progress-staleness caution (the plan's gap 5): a resident whose
# BEAT is fresh but whose last progress report is older than this has
# a live heartbeat thread over a WORK LOOP that stopped posting — the
# wedged-but-beating class — ALERT only (the hung kill stays the
# beat-age rule's). A resident that never reported progress is absent
# from the query and can never trip it.
_PROGRESS_STALENESS_ALERT_S = 1800.0

# THE CHAIN DEFERRAL (2026-11-28): the residents a nightly chain pass
# lives in. Restarting one on drifted sources while a pass is in flight
# kills the pass — the maintainer runs the chain thread (its restart
# drops the pass to the startup resume; 17 maintainer boots between
# 18:00 and midnight on 2026-11-27). Their stale restart is DEFERRED
# while the maintainer reports a pass running (_check_staleness); a
# dead or WEDGED one is still restarted — liveness outranks the chain.
# The monitor is the stream watchdog's own charge, never this
# supervisor's resident: its deferral lives in
# database/stream_watchdog.py.
CHAIN_HOLDING_RESIDENTS = frozenset({"server_cluster.maintainer"})


class ResidentStatus(BaseModel):
    """One resident's row — the /processes and /stats payload."""

    service: str
    desired: str
    state: str = Field(description="running | paused (the child reports "
                       "a deliberate pause — Phase 4) | down (the "
                       "supervisor will start it) | backoff (crash-"
                       "looped, waiting) | stopped (desired stopped, "
                       "not running)")
    pid: int | None = None
    adopted: bool = Field(default=False, description="Running under an "
                          "externally-started pid this server adopted.")
    restarts_recent: int = Field(default=0, description="Starts within "
                                 "the burst window.")
    backoff_until: float | None = None


class ResidentSupervisor:
    """Desired-state manager for ONE area's residents (a daemon thread;
    an area with no residents simply converges over an empty table)."""

    def __init__(
        self, config: AreaConfig, processes: ProcessManager,
        restart_delegate: Callable[[str], int | None] | None = None,
    ) -> None:
        self._config = config
        self._processes = processes
        # The execution delegate (2026-11-13 split): None = spawn
        # in-process; wired = POST the restart to the maintainer (the
        # cluster's ONE executor) and fall back in-process on None.
        self._restart_delegate = restart_delegate
        self._specs: dict[str, ResidentSpec] = {
            r.service: r for r in config.residents}
        # runtime state
        self._pids: dict[str, int] = {}
        self._adopted: set[str] = set()
        self._restarts: dict[str, list[float]] = {}
        self._backoff_until: dict[str, float] = {}
        self._desired: dict[str, str] = {
            s: r.desired for s, r in self._specs.items()}
        self._load_desired_drift()
        # the stale-process sub-pass's debounce (service → drifted disk
        # hash; the restart fires when the SAME hash is seen again)
        self._stale_seen: dict[str, str] = {}
        # the chain deferral's log-once set (residents currently held
        # back because a nightly chain pass is in flight)
        self._chain_deferred: set[str] = set()
        self._pass_count = 0
        # thread lifecycle
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------------
    # lifecycle (lifespan wires start/stop)
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Start the convergence loop + do the FIRST pass synchronously
        (the boot-time auto-start of desired-running residents)."""
        self._converge()
        self._thread = threading.Thread(
            target=self._loop, name=f"cluster-{self._config.area}-residents",
            daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Signal the loop to end (children are session-detached and
        intentionally survive the server)."""
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=self._config.poll_interval_s + 1.0)

    def _loop(self) -> None:
        while not self._stop_event.wait(self._config.poll_interval_s):
            try:
                self._converge()
            except Exception:  # noqa: BLE001 — a supervision pass must
                logger.exception(  # noqa: BLE001 — never take the server down
                    "%s: resident supervision pass failed",
                    self._config.service)

    # ------------------------------------------------------------------
    # convergence
    # ------------------------------------------------------------------

    def _converge(self) -> None:
        now = time.time()
        for service, spec in self._specs.items():
            pid = self._pids.get(service)
            if pid is not None and not self._processes.alive(pid, service):
                logger.info("%s: resident pid %d is gone", service, pid)
                # Reap OUR spawn handle for the dead child (poll pops +
                # waits it out; an adopted child has no handle and this
                # is a harmless None) — without it the handle sits
                # forever and the dead resident piles up as a zombie in
                # this server's process table (2026-12-08).
                self._processes.poll(pid)
                pid = None
            if pid is None:
                # adopt an externally-started instance before spawning
                external = find_running_module(service)
                if external is not None:
                    logger.info("%s: adopted externally-started pid %d",
                                service, external)
                    self._pids[service] = external
                    self._adopted.add(service)
                    continue
            if pid is not None:
                continue  # running (ours or adopted) — nothing to do
            if self._desired.get(service, spec.desired) != "running":
                continue  # desired stopped — stays down
            until = self._backoff_until.get(service)
            if until is not None and now < until:
                continue  # crash-looped — wait it out
            self._start_resident(service)
        # The slow sub-passes ride the same loop on their slower cadence
        # (a dead resident is the fast pass's concern; a resident running
        # OLD code, or one whose runtime WEDGED under a live pid, are
        # these two's).
        self._pass_count += 1
        if self._pass_count % _STALE_CHECK_EVERY_PASSES == 0:
            try:
                self._check_staleness()
            except Exception:  # noqa: BLE001 — same never-take-the-
                logger.exception(  # noqa: BLE001 — server-down contract
                    "%s: staleness pass failed", self._config.service)
            try:
                self._check_hung()
            except Exception:  # noqa: BLE001 — same never-take-the-
                logger.exception(  # noqa: BLE001 — server-down contract
                    "%s: hung pass failed", self._config.service)

    def _start_resident(self, service: str) -> bool:
        """Start one resident (burst-guarded): through the MAINTAINER
        when a delegate is wired (the cluster's ONE executor — the call
        returns the fresh pid; termination of a stale instance happened
        there), else in-process. True when started."""
        now = time.time()
        window = now - self._config.crash_burst_window_s
        recent = [t for t in self._restarts.get(service, []) if t > window]
        if len(recent) >= self._config.crash_burst_limit:
            self._backoff_until[service] = now + self._config.crash_backoff_s
            self._restarts[service] = recent
            logger.warning(
                "%s: crash-loop guard — %d restarts within %.0fs, backing "
                "off %.0fs", service, len(recent),
                self._config.crash_burst_window_s,
                self._config.crash_backoff_s)
            return False
        pid: int | None = None
        if self._restart_delegate is not None:
            delegated = self._restart_delegate(service)
            if delegated is not None:
                pid = delegated
                logger.info("%s: started by the MAINTAINER as pid %d "
                            "(delegated restart)", service, pid)
        if pid is None:
            pid, _log_path = self._processes.spawn(service, [])
        self._pids[service] = pid
        self._adopted.discard(service)
        self._restarts.setdefault(service, []).append(now)
        self._backoff_until.pop(service, None)
        return True

    # ------------------------------------------------------------------
    # stale residents — running code that predates the sources
    # ------------------------------------------------------------------

    def _check_staleness(self) -> None:
        """One staleness pass over the RUNNING residents (the stream
        watchdog's debounced rule, resident-tier): a heartbeat
        ``code_fingerprint`` that no longer matches a fresh disk hash
        means the process executes startup-time code while the sources
        moved on. First mismatch ALERTS; when the same drifted hash is
        still there on the next pass, the resident restarts — through
        the delegate (the maintainer) when wired, else in-process.
        Fail-soft end to end: a DB outage, an unregistered resident or
        a fingerprinting error only skips the check."""
        from _common.service_heartbeat import (
            fingerprint_roots_for, source_fingerprint, stale_check_for,
        )
        for service, pid in list(self._pids.items()):
            if service not in self._specs or pid is None:
                continue
            if not self._processes.alive(pid, service):
                continue  # dead — the liveness pass owns that case
            if self._desired.get(service, "running") != "running":
                continue  # desired stopped — its life is Ending anyway
            if not stale_check_for(service):
                continue
            row_fp = self._heartbeat_fingerprint(service)
            if not row_fp or row_fp == "unknown":
                continue
            disk_fp = source_fingerprint(fingerprint_roots_for(service))
            if disk_fp == "unknown":
                continue
            if disk_fp == row_fp:
                self._stale_seen.pop(service, None)
                self._chain_deferred.discard(service)
                continue
            if self._stale_seen.get(service) != disk_fp:
                self._stale_seen[service] = disk_fp
                logger.warning(
                    "[ALERT] %s: code changed under the resident process "
                    "(pid %d) — restarting next staleness pass if the "
                    "sources stay unchanged", service, pid)
                continue
            if (service in CHAIN_HOLDING_RESIDENTS
                    and pipeline_pass_in_flight()):
                # The chain deferral (CHAIN_HOLDING_RESIDENTS): this
                # restart would kill an in-flight pass. _stale_seen
                # keeps the drifted hash, so the first pass after the
                # pass ends restarts without the first-sighting ALERT;
                # logged once per deferral episode.
                if service not in self._chain_deferred:
                    self._chain_deferred.add(service)
                    logger.warning(
                        "%s: stale resident (pid %d) — restart DEFERRED: "
                        "a nightly chain pass is in flight and this "
                        "process carries it; restarting once the pass "
                        "ends", service, pid)
                continue
            self._chain_deferred.discard(service)
            self._stale_seen.pop(service, None)
            logger.warning(
                "[ALERT] %s: stale resident (pid %d) — code changed since "
                "start and stayed changed; restarting through the "
                "maintainer", service, pid)
            # NOT self.restart(): that is the explicit-operator-intent
            # path and clears the crash-loop state — a flapping source
            # file must stay bounded by the burst guard. The staleness
            # restart keeps the guard: terminate the known pid (instant,
            # the child records its own exit) and let _start_resident
            # run the delegated/burst-guarded start.
            if self._processes.alive(pid, service):
                self._processes.terminate(pid, service)
            self._processes.poll(pid)  # reap our handle (no zombies)
            self._pids.pop(service, None)
            self._adopted.discard(service)
            self._start_resident(service)

    def _heartbeat_fingerprint(self, service: str) -> str | None:
        """The resident's own per-life code fingerprint from its
        heartbeat row (NULL = pre-column life — uncheckable)."""
        from _common.db_commons import get_db_connection

        conn = get_db_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(_FINGERPRINT_SQL, (service,))
                row = cur.fetchone()
            return row[0] if row else None
        finally:
            conn.close()

    def _heartbeat_beat_ages(self) -> dict[str, float]:
        """Beat ages (seconds) for this area's residents' heartbeat rows
        (ONE query; a service with no row yet is absent — a process
        before its first beat is the liveness pass's concern)."""
        from _common.db_commons import get_db_connection

        conn = get_db_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(_BEAT_AGE_SQL, (list(self._specs),))
                return {r[0]: float(r[1]) for r in cur.fetchall()
                        if r[1] is not None}
        finally:
            conn.close()

    def _heartbeat_progress_states(self) -> dict[str, tuple[str, float]]:
        """The residents' child-reported progress states → (label, age
        in seconds) — smallint label codes decoded host-side via the
        label index; the planned ``paused`` legal state. The LAST
        reported state per service, whatever its age (the consumers
        apply the freshness rule that fits them). Best effort: a
        pre-Phase-4 schema or a DB outage yields {} — the hung pass and
        the snapshot then run exactly as before."""
        try:
            from _common.db_commons import get_db_connection
            from _common.labels import CODE_MAPS

            state_labels = CODE_MAPS["progress_state"]
            conn = get_db_connection()
            try:
                with conn.cursor() as cur:
                    cur.execute(_PROGRESS_STATES_SQL, (list(self._specs),))
                    return {r[0]: (state_labels.get(r[1], "unknown"),
                                   float(r[2]) if r[2] is not None
                                   else float("inf"))
                            for r in cur.fetchall()}
            finally:
                conn.close()
        except Exception as exc:  # noqa: BLE001 — teaching, never fatal
            logger.debug("%s: progress-state read failed (%r)",
                         self._config.service, exc)
            return {}

    def _check_hung(self) -> None:
        """One hung pass over the RUNNING residents (the stream
        watchdog's wedged-runtime rule, resident-tier): the heartbeat
        thread is independent of the work loop, so a FRESH beat proves
        the process runs — and a beat older than ``hung_after_s`` with a
        STILL-LIVE pid means the runtime itself is wedged (stuck I/O,
        D-state, a dead work loop) — not trustworthy: terminated +
        restarted through the delegate. A beat between ``STALE_AFTER_S``
        and ``hung_after_s`` alerts only (a slow startup or a brief DB
        outage gets time to recover). Phase 4 teaching: a resident
        REPORTING ``paused``/``pausing`` at a fresh-ish beat is a
        DELIBERATE pause — the alert names it as the legal state it is
        (the kill at ``hung_after_s`` still applies: a pause whose
        heartbeat THREAD died is a wedged runtime like any other). Fail-
        soft end to end: a DB outage raises out of the beat-age read
        and the caller's guard skips the pass."""
        from _common.service_heartbeat import STALE_AFTER_S

        ages = self._heartbeat_beat_ages()
        states = self._heartbeat_progress_states()
        for service, pid in list(self._pids.items()):
            if service not in self._specs or pid is None:
                continue
            if not self._processes.alive(pid, service):
                continue  # dead — the liveness pass owns that case
            if self._desired.get(service, "running") != "running":
                continue  # desired stopped — its life is Ending anyway
            beat_age_s = ages.get(service)
            if beat_age_s is None or beat_age_s <= STALE_AFTER_S:
                # Fresh beat (or no row yet) — the runtime is alive.
                # The progress-staleness caution rides here (gap 5): a
                # live heartbeat thread over a work loop that STOPPED
                # posting progress is the wedged-but-beating class —
                # alert only, the kill stays the beat-age rule's.
                reported_state, reported_age = states.get(
                    service, (None, float("inf")))
                if reported_state is not None \
                        and reported_age > _PROGRESS_STALENESS_ALERT_S:
                    logger.warning(
                        "[ALERT] %s (pid %d): beat fresh but no progress "
                        "report for %.0fs (last state %r) — the work "
                        "loop looks wedged while the runtime beats",
                        service, pid, reported_age, reported_state)
                continue
            reported_state, reported_age = states.get(service, (None, 0.0))
            if beat_age_s <= self._config.hung_after_s:
                if reported_state in ("paused", "pausing") \
                        and reported_age <= self._config.hung_after_s:
                    logger.warning(
                        "[ALERT] %s (pid %d): beat stale %.0fs but the "
                        "child reports a DELIBERATE PAUSE (%.0fs old — "
                        "legal state, auto-resume bound caps it)",
                        service, pid, beat_age_s, reported_age)
                else:
                    logger.warning(
                        "[ALERT] %s (pid %d): beat stale %.0fs with a "
                        "live pid — wedged unless it recovers by %.0fs",
                        service, pid, beat_age_s,
                        self._config.hung_after_s)
                continue
            logger.warning(
                "[ALERT] %s (pid %d): WEDGED — beat stale %.0fs with a "
                "live pid; restarting through the maintainer",
                service, pid, beat_age_s)
            # Same shape as the staleness restart: terminate the known
            # pid (instant, the child records its own exit) and let
            # _start_resident run the delegated/burst-guarded start.
            if self._processes.alive(pid, service):
                self._processes.terminate(pid, service)
            self._processes.poll(pid)  # reap our handle (no zombies)
            self._pids.pop(service, None)
            self._adopted.discard(service)
            self._start_resident(service)

    # ------------------------------------------------------------------
    # operator control (the /processes router)
    # ------------------------------------------------------------------

    def snapshot(self) -> list[ResidentStatus]:
        """The residents' current rows (a liveness probe per resident;
        a resident whose child REPORTS ``paused`` at a live pid shows
        the distinct ``paused`` state — the fleet views' Phase 4
        teaching, gap 8; the progress-state read is best effort and a
        failure just leaves ``running``)."""
        now = time.time()
        from _common.service_heartbeat import STALE_AFTER_S

        reported = self._heartbeat_progress_states()
        rows: list[ResidentStatus] = []
        for service, spec in self._specs.items():
            pid = self._pids.get(service)
            alive = pid is not None and self._processes.alive(pid, service)
            desired = self._desired.get(service, spec.desired)
            if alive:
                # The distinct paused view (Phase 4): a RECENT reported
                # pause over a live pid (an ancient report proves
                # nothing about now — the STALE_AFTER_S bound matches
                # the beat the view sits beside).
                reported_state, reported_age = reported.get(
                    service, (None, 0.0))
                paused_now = (reported_state == "paused"
                              and reported_age <= STALE_AFTER_S)
                state = "paused" if paused_now else "running"
            elif desired == "stopped":
                state = "stopped"
            elif now < self._backoff_until.get(service, 0.0):
                state = "backoff"
            else:
                state = "down"
            rows.append(ResidentStatus(
                service=service, desired=desired, state=state,
                pid=pid if alive else None,
                adopted=service in self._adopted and alive,
                restarts_recent=len([
                    t for t in self._restarts.get(service, [])
                    if t > now - self._config.crash_burst_window_s]),
                backoff_until=self._backoff_until.get(service),
            ))
        return rows

    def set_desired(self, service: str, desired: str) -> bool:
        """Flip a resident's desired state, act NOW (start/stop
        immediately), and persist the drift. Unknown service → False."""
        if service not in self._specs:
            return False
        self._desired[service] = desired
        self._save_desired_drift()
        pid = self._pids.get(service)
        alive = pid is not None and self._processes.alive(pid, service)
        if desired == "stopped":
            if alive:
                self._processes.terminate(pid, service)
                self._processes.poll(pid)  # reap our handle (no zombies)
            self._pids.pop(service, None)
            self._adopted.discard(service)
        else:  # running — explicit intent bypasses the crash backoff
            # BOTH halves of the guard: popping _backoff_until alone was
            # not enough — _start_resident re-trips the burst guard from
            # the recent-restart timestamps and silently no-ops (the
            # /start endpoint answered ok=true while nothing started).
            # An explicit operator start clears the whole crash-loop
            # state: the human said START.
            self._backoff_until.pop(service, None)
            self._restarts.pop(service, None)
            if not alive:
                self._start_resident(service)
        return True

    def restart(self, service: str) -> bool:
        """Stop (if running) then start one resident, clearing its
        crash-loop state (explicit operator intent — see set_desired).
        Unknown service → False."""
        if service not in self._specs:
            return False
        pid = self._pids.get(service)
        if pid is not None and self._processes.alive(pid, service):
            self._processes.terminate(pid, service)
        if pid is not None:
            self._processes.poll(pid)  # reap our handle (no zombies)
        self._pids.pop(service, None)
        self._adopted.discard(service)
        self._desired[service] = "running"
        self._backoff_until.pop(service, None)
        self._restarts.pop(service, None)
        self._save_desired_drift()
        self._start_resident(service)
        return True

    # ------------------------------------------------------------------
    # desired-state drift (the gitignored _state file)
    # ------------------------------------------------------------------

    def _state_path(self) -> Path:
        return STATE_DIR / f"{self._config.area}_residents.json"

    def _load_desired_drift(self) -> None:
        """Config defaults ← the persisted drift (a missing/corrupt file
        simply keeps the config defaults)."""
        try:
            doc = json.loads(self._state_path().read_text(
                encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError) as exc:
            logger.warning("%s: residents state file unreadable (%r) — "
                           "config defaults hold", self._config.area, exc)
            return
        desired = doc.get("desired", {}) if isinstance(doc, dict) else {}
        for service, state in desired.items():
            if service in self._specs and state in ("running", "stopped"):
                self._desired[service] = state

    def _save_desired_drift(self) -> None:
        """Persist only the entries that DIVERGE from the config default
        (the file stays small and reviewable)."""
        diverging = {
            service: state
            for service, state in self._desired.items()
            if state != self._specs[service].desired
        }
        path = self._state_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if diverging:
                path.write_text(
                    json.dumps({"desired": diverging}, indent=2),
                    encoding="utf-8")
            elif path.exists():
                path.unlink()  # back to all-defaults — no drift to keep
        except OSError as exc:
            logger.warning("%s: could not persist residents state (%r)",
                           self._config.area, exc)
