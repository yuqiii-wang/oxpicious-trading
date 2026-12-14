"""server_cluster._common.run_registry — the cluster's tag→run table.

The durable-shape successor of the Express API's in-memory
``runningByTag`` map (``data_viz/api/services/py-runner.service.ts``):
process-id-tags stay the cross-boundary contract the frontend
reconstructs (``analysis-run:<module>:<sec_type>:<code>``,
``singleton-run:...``, ...) — the owning cluster server now holds the
truth, so dedupe and status polling survive Express AND cluster
restarts.

* ACTIVE runs — this process's (or adopted) children, keyed by tag.
* FINISHED runs — a bounded LRU store (the Express API fetches the
  result right after completion; a run's captured output IS its
  service-log tail, see ``ProcessManager.tail``).
* ADOPTION — at STARTUP the server re-attaches orphaned children, and
  on a periodic sweep too (Phase 1b of the 2026-11-21 control
  unification): open ``monitor.service_audit`` rows under the area's
  prefixes whose pid still runs the module (``pid_alive_for_service``).
  The startup pass covers this server's own restart; the PERIODIC pass
  covers children this server never saw — residue of a restart of a
  DIFFERENT server (pre-Phase-1 cross-area parenting), an operator-
  started run, or a re-parented chain child — without waiting for this
  server's own restart. ADOPTED runs have no ``Popen`` handle (the
  child was spawned by a dead process), so their exit is liveness-
  detected, the CODE read off the child's own audit row (see below).
  A pid already tracked among the active runs is never double-adopted
  under the ``adopted:`` tag.
* UNDER THE ORIGINAL TAG (2026-11-28): every spawn is written to a
  pid → run ledger under ``server_cluster/_state/`` (best effort —
  :class:`RunTagLedger`), so a child that outlives its server is
  re-attached under the tag it was SPAWNED with, and the poller of that
  tag (the orchestration runner, the Express py-runner) never loses
  it. Before, the child came back as ``adopted:{service}:{pid}``: the
  original tag stayed unknown, and the orchestration runner abandoned
  the step after its 120 s tolerance while the child ran on to
  completion — four false step failures in two days, each with the
  chain starting the next step beside the survivor. An adopted run's
  exit code is its OWN: the child's startup hook
  (``child_exit_hook/sitecustomize.py``) records the interpreter's true
  status in an exit-code marker as it leaves
  (:mod:`.exit_code_marker`) — the only place a ``sys.exit(1)`` or a
  resource deferral's ``raise SystemExit(11)`` can be told from a 0,
  since the audit trail notes just "normal" for all three. Without a
  marker the audit row decides (stopped / crashed → 1; a normal exit
  stays UNKNOWN rather than being assumed a success). A child that
  ended while the server was down is settled the same way — recorded
  as finished under its original tag at the next adoption pass. A
  child with no ledger entry (started by hand, a ledger loss) keeps
  the ``adopted:`` tag exactly as before.

The adoption SELECT is a module constant beside its logic, following
the monitoring-internals precedent (``database/stream_watchdog.py``);
the DB access is best-effort — a monitoring outage must never stop the
server from serving.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections import OrderedDict
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field

from .config import STATE_DIR, AreaConfig
from .exit_code_marker import ExitCodeMarker
from .process_manager import UNKNOWN_EXIT_CODE, ProcessManager

logger = logging.getLogger(__name__)

# The periodic re-adopt cadence: every Nth registry sweep (5s poll →
# ~60s). The query is one bounded SELECT + one pid-liveness probe per
# candidate — cheap at this cadence.
_READOPT_EVERY_PASSES = 12

# Bound on one adoption pass's rows (more than this many open area
# audits is pathological; the pass skips to keep the sweep cheap).
_OPEN_AUDITS_LIMIT = 200

_OPEN_AREA_AUDITS_SQL = """
SELECT a.id, a.service, a.pid, a.started_at
FROM monitor.service_audit a
WHERE a.ended_at IS NULL
  AND ({prefix_clauses})
LIMIT {limit}
"""

# An adopted run's exit — its own audit row is the durable record (the
# child's heartbeat closes it on exit): the latest row of that service
# + pid. The trail carries no code, only the normal / abnormal fact.
_RUN_AUDIT_EXIT_SQL = """
SELECT a.is_normal_exit
FROM monitor.service_audit a
WHERE a.service = %s AND a.pid = %s
ORDER BY a.started_at DESC
LIMIT 1
"""

# An adopted run whose audit row says the exit was NOT normal (a stop,
# a crash): the orchestration runner's plain-failure code.
_ABNORMAL_EXIT_CODE = 1

# A ledger entry is the SAME run as an audit row only when the row
# started this soon after the spawn (the child registers itself after
# its imports) — a recycled pid's row never coincides with a dead
# run's spawn time.
_LEDGER_START_TOLERANCE_S = 120.0

# Ledger entries older than this are dropped on every adoption pass —
# no job runs that long, so a leftover (a child that died unobserved)
# cannot outlive its pid's reuse for long.
_LEDGER_MAX_AGE_S = 7 * 24 * 3600.0


class LedgerEntry(BaseModel):
    """One spawned run as the pid → run ledger remembers it."""

    tag: str
    module: str
    args: list[str] = Field(default_factory=list)
    at: float = Field(description="Spawn time, epoch seconds — what "
                        "tells the run's own audit row from a recycled "
                        "pid's.")
    log_path: str = Field(default="", description="The child's service "
                         "log at spawn time — an adoption a day later "
                         "must not guess a different day's file.")


class RunTagLedger:
    """The pid → run ledger that outlives the area server: every spawn
    is recorded here (best effort — a failed write costs only the
    original-tag re-attachment), a finished run is dropped, and an
    adoption pass reads it to re-attach a surviving child under the
    tag it was spawned with. One JSON file per area under
    ``server_cluster/_state/``."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._entries: dict[int, LedgerEntry] = self._load()

    def record(self, pid: int, tag: str, module: str, args: list[str],
               log_path: str = "") -> None:
        """A run was spawned under ``tag`` as pid ``pid``. Best effort:
        nothing the ledger does may fail a submit."""
        try:
            with self._lock:
                self._entries[pid] = LedgerEntry(
                    tag=tag, module=module, args=list(args),
                    at=time.time(), log_path=log_path)
                self._save()
        except Exception as exc:  # noqa: BLE001 — best effort by contract
            logger.warning("run tag ledger: could not record pid %d (%r) "
                           "— adoption falls back to adopted: tags",
                           pid, exc)

    def forget(self, pid: int | None) -> None:
        """The run finished — its pid may be reused by anything now.
        Best effort, like :meth:`record`."""
        if pid is None:
            return
        try:
            with self._lock:
                if self._entries.pop(pid, None) is not None:
                    self._save()
        except Exception as exc:  # noqa: BLE001 — best effort by contract
            logger.warning("run tag ledger: could not forget pid %d (%r)",
                           pid, exc)

    def entry_for(self, pid: int) -> LedgerEntry | None:
        """What was spawned as pid ``pid``, or None."""
        with self._lock:
            entry = self._entries.get(pid)
            return entry.model_copy() if entry else None

    def entries(self) -> list[tuple[int, LedgerEntry]]:
        """Every recorded run as (pid, entry) copies — what an adoption
        pass walks to settle the ones that ended unobserved."""
        with self._lock:
            return [(pid, entry.model_copy())
                    for pid, entry in self._entries.items()]

    def prune(self) -> int:
        """Drop entries past the max age; returns how many went. Best
        effort, like :meth:`record`."""
        cutoff = time.time() - _LEDGER_MAX_AGE_S
        try:
            with self._lock:
                stale = [pid for pid, entry in self._entries.items()
                         if entry.at < cutoff]
                for pid in stale:
                    del self._entries[pid]
                if stale:
                    self._save()
                return len(stale)
        except Exception as exc:  # noqa: BLE001 — best effort by contract
            logger.warning("run tag ledger: prune failed (%r)", exc)
            return 0

    def _load(self) -> dict[int, LedgerEntry]:
        try:
            doc = json.loads(self._path.read_text(encoding="utf-8"))
            return {int(pid): LedgerEntry.model_validate(raw)
                    for pid, raw in doc.items()}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, TypeError) as exc:
            logger.warning("run tag ledger %s unreadable (%r) — starting "
                           "empty", self._path, exc)
            return {}

    def _save(self) -> None:
        """Rewrite the file (called under the lock; atomic replace)."""
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps(
                {str(pid): entry.model_dump()
                 for pid, entry in self._entries.items()}),
                encoding="utf-8")
            os.replace(tmp, self._path)
        except OSError as exc:  # noqa: BLE001 — best effort by contract
            logger.warning("run tag ledger %s write failed (%r) — "
                           "adoption falls back to adopted: tags",
                           self._path, exc)


class RunEntry(BaseModel):
    """One run of one area cmd — the registry's record and the API's
    status/result payload base."""

    tag: str = Field(description="The process-id-tag (the dedupe/status "
                     "identity the Express API and the frontend share).")
    module: str
    args: list[str] = Field(default_factory=list)
    pid: int | None = Field(default=None, description="The child's pid "
                            "once spawned (None only while the spawn "
                            "itself failed).")
    started_at: float
    ended_at: float | None = None
    exit_code: int | None = Field(default=None, description="None = not "
                                  "finished (or an adopted run's "
                                  "unknowable code).")
    log_path: str = Field(default="", description="The child's service "
                          "log — the result endpoint's output source.")
    adopted: bool = Field(default=False, description="True when re-"
                          "attached from an open service_audit row at "
                          "startup (no Popen handle).")
    stopped_by_api: bool = Field(default=False, description="True when a "
                                 "POST /jobs stop addressed this run.")

    def running(self) -> bool:
        return self.ended_at is None


class RunRegistry:
    """Thread-safe tag→run registry for ONE area server."""

    def __init__(self, config: AreaConfig, processes: ProcessManager) -> None:
        self._config = config
        self._processes = processes
        self._lock = threading.Lock()
        self._active: dict[str, RunEntry] = {}
        self._finished: OrderedDict[str, RunEntry] = OrderedDict()
        self._sweep_passes = 0
        # What this area spawned, by pid — what lets a restarted server
        # re-attach a surviving child under its original tag.
        self._ledger = RunTagLedger(STATE_DIR / f"run_tags_{config.area}.json")

    # ------------------------------------------------------------------
    # submit / stop
    # ------------------------------------------------------------------

    def submit(self, module: str, args: list[str],
               tag: str) -> tuple[RunEntry, bool]:
        """Spawn (or dedupe) one run. Returns (entry, already_running) —
        ``already_running`` mirrors the Express contract: the same tag
        in flight means NOTHING was spawned."""
        with self._lock:
            existing = self._active.get(tag)
            if existing is not None:
                return existing.model_copy(), True
        pid, log_path = self._processes.spawn(module, args,
                                               exit_marker=True)
        # Recorded BEFORE the entry is visible: a server that dies in
        # between still finds the child in its ledger.
        if pid is not None:
            self._ledger.record(pid, tag, module, args, str(log_path))
        entry = RunEntry(tag=tag, module=module, args=list(args), pid=pid,
                         started_at=time.time(), log_path=str(log_path))
        with self._lock:
            # A raced submit could have taken the tag while we spawned
            # (two concurrent POSTs, both past the first check) — keep
            # the FIRST entry, and leave the duplicate child running:
            # the child's own max_parallel heartbeat claim is the
            # backstop that refuses it.
            first = self._active.get(tag)
            if first is not None:
                self._ledger.forget(pid)
                return first.model_copy(), True
            self._active[tag] = entry
        return entry.model_copy(), False

    def stop(self, tag: str) -> bool:
        """SIGTERM → grace → SIGKILL an active run (best effort). True
        when a run was addressed."""
        entry = self._active_by_tag(tag)
        if entry is None or entry.pid is None:
            return False
        self._processes.terminate(entry.pid, entry.module)
        with self._lock:
            entry.stopped_by_api = True
        return True

    def spawn_record(self, pid: int) -> LedgerEntry | None:
        """How pid ``pid`` was spawned (the ledger's tag / module / args /
        log path) — the high-workload recycle's re-run leg asks this for
        the invocation it replays (2026-12-08). None = no entry (an
        adopted run, a swept ledger, or a foreign pid)."""
        return self._ledger.entry_for(pid)

    # ------------------------------------------------------------------
    # sweep — reap exits, bound the finished store
    # ------------------------------------------------------------------

    def sweep(self) -> int:
        """One reaping pass over the active runs: own spawns exit through
        their Popen handle, adopted runs through /proc liveness (unknown
        code). Returns how many runs finished. Called from the lifespan
        sweep thread every ``poll_interval_s``; every
        ``_READOPT_EVERY_PASSES``-th pass also carries the continuous
        adoption sweep (Phase 1b)."""
        with self._lock:
            entries = list(self._active.values())
        finished = 0
        for entry in entries:
            if entry.pid is None:
                continue
            if entry.adopted:
                if not self._processes.alive(entry.pid, entry.module):
                    self._finish(entry.tag, self._adopted_exit_code(entry))
                    finished += 1
            else:
                code = self._processes.poll(entry.pid)
                if code is not None:
                    self._finish(entry.tag, code)
                    finished += 1
        self._sweep_passes += 1
        if self._sweep_passes % _READOPT_EVERY_PASSES == 0:
            self.readopt()
        return finished

    def _finish(self, tag: str, exit_code: int) -> None:
        with self._lock:
            entry = self._active.pop(tag, None)
            if entry is None:
                return
            entry.ended_at = time.time()
            entry.exit_code = exit_code
            self._finished[tag] = entry
            while len(self._finished) > self._config.finished_history_size:
                self._finished.popitem(last=False)
        self._ledger.forget(entry.pid)
        if entry.pid is not None and not entry.adopted:
            # An own spawn's code came off its Popen handle — the marker
            # the child left for a re-attachment that never needed it
            # is dropped here (read = consume).
            ExitCodeMarker(entry.pid).read()
        logger.info("run finished: %s (%s) exit %s",
                    tag, entry.module, exit_code)

    def _adopted_exit_code(self, entry: RunEntry) -> int:
        """An adopted run's exit code once its pid is gone. The child's
        own marker first — its startup hook recorded the interpreter's
        true status (``exit_code_marker``), the code no atexit handler
        and no audit row can give. Without a marker the audit row's
        normal / abnormal fact decides: abnormal is a failure; a NORMAL
        exit stays UNKNOWN, because the trail cannot tell a 0 from a
        ``sys.exit(1)`` or a resource deferral — an unproven success is
        worse than an unproven failure."""
        if entry.pid is not None:
            code = ExitCodeMarker(entry.pid).read()
            if code is not None:
                return code
        return self._audit_exit_code(entry.module, entry.pid)

    @staticmethod
    def _audit_exit_code(module: str, pid: int | None) -> int:
        """The audit row's verdict for a run that is gone
        (``_RUN_AUDIT_EXIT_SQL`` — the child's heartbeat closes the row
        as it exits, before the pid is gone): the abnormal code for a
        stop or a crash, UNKNOWN for a normal exit (the trail keeps no
        code), an open row, a missing row or an unreadable one."""
        try:
            from _common.db_commons import get_db_connection

            conn = get_db_connection()
            try:
                with conn.cursor() as cur:
                    cur.execute(_RUN_AUDIT_EXIT_SQL, (module, pid))
                    row = cur.fetchone()
            finally:
                conn.close()
        except Exception as exc:  # noqa: BLE001 — best effort: unknown
            logger.warning("adopted run %s (pid %s): audit read failed "
                           "(%r) — exit code unknown", module, pid, exc)
            return UNKNOWN_EXIT_CODE
        if row is None or row[0] is None:
            return UNKNOWN_EXIT_CODE
        return UNKNOWN_EXIT_CODE if row[0] else _ABNORMAL_EXIT_CODE

    # ------------------------------------------------------------------
    # reads — status / result / stats
    # ------------------------------------------------------------------

    def _active_by_tag(self, tag: str) -> RunEntry | None:
        with self._lock:
            entry = self._active.get(tag)
            return entry.model_copy() if entry else None

    def _finished_by_tag(self, tag: str) -> RunEntry | None:
        with self._lock:
            entry = self._finished.get(tag)
            return entry.model_copy() if entry else None

    def status_many(self, tags: list[str]) -> dict[str, dict]:
        """The Express ``getPythonProcessStatus`` shape, enriched: one
        entry per requested tag; unknown tags answer ``running: false``."""
        out: dict[str, dict] = {}
        for tag in tags:
            entry = self._active_by_tag(tag) or self._finished_by_tag(tag)
            if entry is None:
                out[tag] = {"running": False, "known": False}
            else:
                out[tag] = {
                    "running": entry.running(),
                    "known": True,
                    "module": entry.module,
                    "pid": entry.pid,
                    "started_at": entry.started_at,
                    "ended_at": entry.ended_at,
                    "exit_code": entry.exit_code,
                    "adopted": entry.adopted,
                }
        return out

    def result(self, tag: str) -> dict | None:
        """A run's outcome: status fields + the service-log tail as the
        captured stdout/stderr (one file, both streams — the Express
        ``RunScriptResult`` contract maps ``stdout``/``stderr`` onto the
        same tail). None for an unknown tag."""
        entry = self._active_by_tag(tag) or self._finished_by_tag(tag)
        if entry is None:
            return None
        tail = self._processes.tail(Path(entry.log_path))
        return {
            "tag": entry.tag,
            "module": entry.module,
            "pid": entry.pid,
            "running": entry.running(),
            "exit_code": entry.exit_code,
            "started_at": entry.started_at,
            "ended_at": entry.ended_at,
            "adopted": entry.adopted,
            "log_path": entry.log_path,
            "stdout": tail,
            "stderr": tail,
        }

    def counts(self) -> dict[str, int]:
        """The /stats snapshot numbers."""
        with self._lock:
            return {
                "running": len(self._active),
                "finished_stored": len(self._finished),
                "adopted": sum(1 for e in self._active.values() if e.adopted),
            }

    # ------------------------------------------------------------------
    # startup adoption — re-attach orphaned children
    # ------------------------------------------------------------------

    def adopt(self) -> int:
        """Re-attach running children left by a previous life of this
        server (the STARTUP pass — the lifespan calls it before the
        sweep thread starts). Returns how many runs were adopted. Best
        effort — a DB outage degrades to zero adoptions (dedupe then
        rides the children's own heartbeat parallel claims)."""
        return self._adopt_rows(self._open_area_audit_rows())

    def readopt(self) -> int:
        """The CONTINUOUS adoption sweep (Phase 1b — every Nth registry
        sweep): re-attach running children this registry never tracked.
        Same query and liveness rule as :meth:`adopt`, but a pid already
        tracked among the active runs is never double-adopted (our own
        spawns and the already-adopted ones stay under their tags).
        Best effort by the same contract."""
        return self._adopt_rows(self._open_area_audit_rows())

    def _adopt_rows(self, rows: list[tuple]) -> int:
        """The shared adoption body: one RunEntry per live candidate. A
        candidate the ledger knows (this area spawned it) is re-attached
        under its ORIGINAL tag, so the poller of that tag keeps working;
        any other (started by hand, a ledger loss) takes the
        ``adopted:{service}:{pid}`` tag. A pid already tracked among the
        active runs is skipped (the periodic pass would otherwise
        re-adopt our own spawns under a second tag), and so is this
        area's own RESIDENT population — the supervisor tracks those
        lives (a resident in the registry would double-book its every
        restart as a finished run and inflate /stats)."""
        resident_services = {r.service for r in self._config.residents}
        self._ledger.prune()
        with self._lock:
            tracked_pids = {e.pid for e in self._active.values()
                            if e.pid is not None}
        adopted = 0
        for _audit_id, service, pid, started_at in rows:
            if pid is None or pid in tracked_pids:
                continue
            if service in resident_services:
                continue  # the supervisor owns that life, not the registry
            from _common.service_heartbeat import pid_alive_for_service

            if not pid_alive_for_service(pid, service):
                continue
            spawned = self._ledger.entry_for(pid)
            original = (spawned is not None and spawned.module == service
                        and self._same_run(spawned, started_at))
            if original:
                tag, args = spawned.tag, list(spawned.args)
            else:
                tag, args = f"adopted:{service}:{pid}", []
            entry = RunEntry(
                tag=tag, module=service, args=args, pid=pid,
                started_at=self._epoch(started_at) or time.time(),
                log_path=(spawned.log_path
                          if original and spawned.log_path
                          else str(_guess_log_path(service))),
                adopted=True)
            with self._lock:
                if tag in self._active or any(
                        e.pid == pid for e in self._active.values()):
                    continue
                self._active[tag] = entry
                tracked_pids.add(pid)
            adopted += 1
            logger.info("adopted %s (pid %d) %s", service, pid,
                        f"under its original tag {tag}" if original
                        else "from an open audit row")
        if adopted:
            logger.info("adoption: %d orphaned run(s) re-attached", adopted)
        self._settle_dead_ledger()
        return adopted

    def _settle_dead_ledger(self) -> int:
        """Ledgered children that are no longer alive ended while this
        server could not see them — it was down for its own restart, or
        the child finished after a re-attachment was lost. Each is
        recorded under its ORIGINAL tag as a finished run (the code off
        its exit marker, else its audit row, else unknown), so the
        poller of that tag reads a finished run instead of abandoning
        the step as a lost one. Returns how many were settled."""
        settled = 0
        for pid, spawned in self._ledger.entries():
            if self._processes.alive(pid, spawned.module):
                continue
            code = ExitCodeMarker(pid).read()
            if code is None:
                code = self._audit_exit_code(spawned.module, pid)
            entry = RunEntry(
                tag=spawned.tag, module=spawned.module,
                args=list(spawned.args), pid=pid, started_at=spawned.at,
                ended_at=time.time(), exit_code=code,
                log_path=spawned.log_path, adopted=True)
            with self._lock:
                self._finished[spawned.tag] = entry
                while len(self._finished) > self._config.finished_history_size:
                    self._finished.popitem(last=False)
            self._ledger.forget(pid)
            settled += 1
            logger.info("settled %s (pid %d) under its original tag %s "
                        "— exit %s (it ended while unobserved)",
                        spawned.module, pid, spawned.tag, code)
        return settled

    @staticmethod
    def _epoch(value: object) -> float | None:
        """A timestamptz (aware datetime) or an epoch number as epoch
        seconds; None for anything else."""
        if isinstance(value, datetime):
            return value.timestamp()
        if isinstance(value, (int, float)):
            return float(value)
        return None

    @classmethod
    def _same_run(cls, spawned: LedgerEntry, started_at: object) -> bool:
        """Whether an audit row and a ledger entry describe the same
        run: the row started within the tolerance after the spawn (a
        recycled pid's row never coincides with a dead run's spawn
        time; an unreadable start is never the same run)."""
        row_ts = cls._epoch(started_at)
        if row_ts is None:
            return False
        return -5.0 <= row_ts - spawned.at <= _LEDGER_START_TOLERANCE_S

    def _open_area_audit_rows(self) -> list[tuple]:
        """Open audit rows under this area's prefixes (one bounded round
        trip; the prefix LIKE list is built from the config's own
        prefixes)."""
        prefixes = self._config.module_prefixes
        clauses = " OR ".join(["a.service LIKE %s"] * len(prefixes))
        sql = _OPEN_AREA_AUDITS_SQL.format(prefix_clauses=clauses,
                                           limit=_OPEN_AUDITS_LIMIT)
        try:
            from _common.db_commons import get_db_connection

            conn = get_db_connection()
            try:
                with conn.cursor() as cur:
                    cur.execute(sql, [f"{p}%" for p in prefixes])
                    return list(cur.fetchall())
            finally:
                conn.close()
        except Exception as exc:  # noqa: BLE001 — best effort by contract
            logger.warning("adoption query failed (%r) — starting with "
                           "no adopted runs", exc)
            return []


def _guess_log_path(module: str) -> Path:
    """The adopted child's TODAY log (its start may predate today — the
    tail then comes back empty, which is honest: the durable record is
    the child's audit row)."""
    from .process_manager import _log_path_for

    return _log_path_for(module)
