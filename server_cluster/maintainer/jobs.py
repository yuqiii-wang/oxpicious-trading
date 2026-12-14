"""server_cluster.maintainer.jobs — the maintenance job catalogue.

One class per job (the repo's class-first preference — a new job is a
:class:`MaintenanceJob` subclass, never a branch). The base carries the
typed contract: an identity, a human description, and a ``run()``
returning the pydantic :class:`JobResult` the API surfaces. The log
cleanup walks ``logs/`` — date-named directories (``YYYY-MM-DD/``, the
``process_manager._log_path_for`` contract) older than the retention
window go away whole; loose files at the root go by mtime.
"""
from __future__ import annotations

import asyncio
import logging
import os
import shutil
from abc import ABC, abstractmethod
from datetime import date, datetime, timedelta, timezone
from pathlib import Path, PureWindowsPath
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from _common.caution_log import record_service_error
from _common.db_commons import get_db_connection, get_db_connection_async
from _common.labels import (BACKUP_MODE_LABEL, BACKUP_STATUS_CODE,
                            BACKUP_STATUS_LABEL)
from _common.sql_views import render_sql_view
from _common.sql_writes import render_sql_write
from database import db_table_audit_archive, host_health_archive
from server_cluster.maintainer.backup import (BackupAudit,
                                              BackupBatchRecord,
                                              DEFAULT_MT_THREADS,
                                              RobocopyMirror)

logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parents[2]
LOG_ROOT = _REPO_ROOT / "logs"
TEMPS_ROOT = _REPO_ROOT / "temps"

CHINA_TZ = ZoneInfo("Asia/Shanghai")

DEFAULT_RETENTION_DAYS = 30
# Caution-log retention: resolved rows (monitor.caution_log) older than
# this are purged by the shared log-cleanup pass; open rows are never
# purged (they ARE the working set).
DEFAULT_CAUTION_RETENTION_DAYS = 180
DEFAULT_BACKUP_DEST = Path(r"D:\oxpicious-stats-db-backup")


class BackupFailedError(RuntimeError):
    """The mirror batch failed — raised AFTER its audit row is written,
    so the job result carries ``ok=False`` with the batch's own detail
    line and the audit trail still records what the pass managed."""


class PassAuditRecord(BaseModel):
    """One maintainer pass appended to ``monitor.service_audit`` — the
    trail the Service Monitor UI expands (same table the watchdog
    restarts write)."""

    service: str
    pid: int
    started_at: datetime
    ended_at: datetime
    ok: bool
    exit_reason: str


class PassAudit:
    """The ``monitor.service_audit`` face for a maintainer pass (the
    bring-up and nightly-pipeline jobs share it). Sync face (the job's
    thread), asyncpg under a short-lived ``asyncio.run`` loop — the
    action file's ``$n`` placeholders speak the asyncpg wire form; an
    audit loss is logged, never fatal."""

    _INSERT_WRITE = "server_cluster/maintainer/audit/insert_pass"

    def insert(self, record: PassAuditRecord) -> None:
        asyncio.run(self._insert(record))

    def record(self, service: str, started_at: datetime, ok: bool,
               exit_reason: str) -> None:
        """One best-effort pass row (the bring-up and nightly-pipeline
        jobs share this) — an audit loss is logged, never fatal."""
        try:
            self.insert(PassAuditRecord(
                service=service, pid=os.getpid(),
                started_at=started_at,
                ended_at=datetime.now(timezone.utc), ok=ok,
                exit_reason=exit_reason))
        except Exception as exc:  # noqa: BLE001
            logger.warning("%s audit row failed: %s", service, exc)

    @staticmethod
    async def _insert(record: PassAuditRecord) -> None:
        write = render_sql_write(
            PassAudit._INSERT_WRITE, record.service, record.pid,
            record.started_at, record.ended_at, record.ok,
            record.exit_reason)
        conn = await get_db_connection_async()
        try:
            await conn.execute(write.sql, *write.params)
        finally:
            await conn.close()


class MissedFireGuard:
    """The missed-fire tripwire a scheduled job runs at pass start.

    A fire that found no live server (the 2026-11-22 Sunday 07:00 pass:
    the fleet was down around the fire, nothing ran, nothing caught it
    up) leaves NO trace — the scheduler never catches up a missed fire.
    This guard closes that gap the next time the job DOES run: it reads
    the previous pass row for the job's audit service from
    ``monitor.service_audit`` and cautions when that pass predates the
    job's PREVIOUS scheduled fire — the most recent fire is the pass now
    running, so the one before it having no pass after it means it was
    missed. Every fire writes an audit row (a trading-day skip
    included), so gated jobs stay honest; a manual on-demand run also
    writes one, so a manual run between fires reads as service — this
    is a tripwire, not a heartbeat.
    """

    def __init__(self, service: str, fire_at: str, job: str) -> None:
        self._service = service
        self._fire_at = fire_at
        self._job = job

    def check(self) -> None:
        """One best-effort check — a failed read or caution write is
        logged, never fatal to the pass it guards."""
        try:
            asyncio.run(self._check_async())
        except Exception:  # noqa: BLE001 — the guard must never take
            logger.warning(  # the pass down
                "missed-fire guard failed for %s", self._service,
                exc_info=True)

    async def _check_async(self) -> None:
        last = await self._last_pass_started_at()
        if last is None:
            return  # first pass ever — nothing to compare against
        previous_fire, most_recent_fire = self._previous_fires()
        if last >= previous_fire:
            return
        prev_local = previous_fire.astimezone(CHINA_TZ).isoformat(
            timespec="minutes")
        last_local = last.astimezone(CHINA_TZ).isoformat(timespec="minutes")
        record_service_error(
            f"maintainer missed fire(s): {self._job} — last pass "
            f"{last_local} predates the previous {self._fire_at} fire "
            f"({prev_local}); that fire found no live server",
            dedupe_key=f"missed-fire:{self._service}",
            detail={
                "job": self._job,
                "service": self._service,
                "fire_at": self._fire_at,
                "last_pass_started_at": last.isoformat(),
                "previous_fire": previous_fire.isoformat(),
                "most_recent_fire": most_recent_fire.isoformat(),
            },
            service="server_cluster.maintainer", severity="warning")

    async def _last_pass_started_at(self) -> datetime | None:
        view = render_sql_view(
            "server_cluster/maintainer/jobs/last_pass_started_at",
            service=self._service)
        conn = await get_db_connection_async()
        try:
            rows = await conn.fetch(view.sql, *view.params)
        finally:
            await conn.close()
        return rows[0][0] if rows else None

    def _previous_fires(self) -> tuple[datetime, datetime]:
        """(previous, most-recent) scheduled fire, China local — the
        comparison base and the detail's reference point. The most
        recent fire is the one this (now running) pass services."""
        hh, mm = (int(part) for part in self._fire_at.split(":"))
        now = datetime.now(CHINA_TZ)
        today_fire = now.replace(hour=hh, minute=mm, second=0,
                                 microsecond=0)
        if now >= today_fire:
            return today_fire - timedelta(days=1), today_fire
        return today_fire - timedelta(days=2), today_fire - timedelta(days=1)


class JobResult(BaseModel):
    """One job pass, as the API returns it."""

    job: str
    started_at: datetime
    duration_s: float
    ok: bool
    detail: str = Field(default="", description="One human line — what "
                        "the pass deleted / why it failed.")
    deleted: list[str] = Field(default_factory=list,
                               description="Paths removed this pass.")


class MaintenanceJob(ABC):
    """One maintenance routine the scheduler fires on schedule (and the
    API on demand). Subclasses set ``name`` and implement ``_run``."""

    name: str = "job"
    description: str = ""
    scheduled: bool = True
    """Whether the shared ``MaintenanceScheduler`` fires this job on
    schedule; jobs the scheduler never fires set False — they stay
    listed on ``GET /jobs`` and run on demand only."""
    fire_at: str | None = None
    """The job's own fire time (``HH:MM`` China time). ``None`` joins the
    shared ``MAINTAINER_FIRE_AT`` daily pass (03:30); a set time forms
    its own fire group (the 07:00 fleet bring-up, the 21:00 nightly
    pipeline chain). An ``interval_min`` job ignores this field — its
    cadence is the interval grid, not a daily clock time."""
    interval_min: int | None = None
    """An INTERVAL cadence (minutes) instead of a daily ``fire_at``
    boundary (2026-12-10, the proactive queue driver — the first
    interval job): the scheduler enqueues the job at every elapsed
    interval grid instant (``due_fire_for_interval``), serviced when a
    pass started inside the trailing interval window, so the job runs
    at most once per interval. ``None`` (default) = the daily fire
    model."""
    audit_service: str | None = None
    """The job's ``monitor.service_audit`` service — the progress trail
    the startup catch-up reads (its latest pass row vs the job's most
    recent passed fire). Jobs that record their own rows with a custom
    exit reason set ``audits_self``; the guarded ``run()`` records for
    the rest."""
    audits_self: bool = False
    """The job writes its own ``monitor.service_audit`` row in ``_run``
    (with its custom exit reason) — the guarded ``run()`` must not add
    a second one."""
    catch_up_priority: int = 0
    """The queue / catch-up rank — higher runs earlier (bring-up 90 …
    the 03:30 housekeeping 10); equal ranks keep registration order, so
    the Saturday handover trio stays sequenced."""
    lane: str = "lightweight"
    """Execution lane in the unified MaintenanceScheduler: ``lightweight``
    (seconds-to-minutes housekeeping / bring-up / daily check — never
    starved behind an overnight chain) or ``orchestration`` (serial heavy
    tier-driving jobs)."""
    after_job: str | None = None
    """A same-fire handover ACROSS lanes (2026-12-11): while the named
    job holds a queued or running entry, this job's entry stays HELD.
    The non-daily tiers job waits for the nightly chain job this way —
    the daily tiers always run first, yet the two ride different lanes
    so the non-daily pass never holds the daily lane. None = no
    dependency."""
    freq: str = "daily"
    """The job's cadence for the UI's frequency filter (the
    service_config ``freq`` vocabulary): ``daily`` for jobs that drive at
    every fire of their ``fire_at`` group, ``weekly`` for the Saturday
    gates (the 05:00 non-daily backfill + the 20:00 weekend trio — they
    fire daily but their drive is the once-a-week Saturday pass).
    ``Monthly`` and below have no maintainer job today; the field carries
    the same vocabulary so the merged schedule panel filters uniformly."""

    def catch_up_hold(self) -> str | None:
        """Why a queued/catch-up run must wait (None = clear to run).
        Default: never held. A job whose run would race another active
        pass (the pipeline's resume / chain lock) overrides this."""
        return None

    def queue_hold(self) -> str | None:
        """Runtime queue hold check (defaults to :meth:`catch_up_hold`).
        A non-None reason keeps the job queued in ``held`` state instead
        of dropping it — the worker re-checks as soon as running jobs
        finish."""
        return self.catch_up_hold()

    def __init__(self) -> None:
        self.last_result: JobResult | None = None
        self.running_since: datetime | None = None
        self._for_fire_at: datetime | None = None

    def set_fire_context(self, for_fire_at: datetime | None) -> None:
        """Attach the scheduled fire instant (China local) this run is
        servicing so delayed / past-due runs evaluate day gates against
        their fire date rather than wall-clock now."""
        self._for_fire_at = for_fire_at

    def current_fire_at(self) -> datetime | None:
        return self._for_fire_at

    def run(self) -> JobResult:
        """One timed, guarded pass — a failed job is logged and returns
        ``ok=False``, never takes the server down."""
        started = datetime.now(timezone.utc)
        self.running_since = started
        try:
            try:
                deleted, detail = self._run()
                result = JobResult(
                    job=self.name, started_at=started,
                    duration_s=(datetime.now(timezone.utc) - started)
                    .total_seconds(),
                    ok=True, detail=detail, deleted=deleted)
            except Exception as exc:  # noqa: BLE001 — a job must never
                logger.exception("maintenance job %s failed", self.name)
                result = JobResult(
                    job=self.name, started_at=started,
                    duration_s=(datetime.now(timezone.utc) - started)
                    .total_seconds(),
                    ok=False, detail=f"{type(exc).__name__}: {exc}")
                # The failure is a caution too (monitor.caution_log) — the
                # in-memory JobResult is wiped on restart; the caution row
                # keeps it queryable in the Cautions tab.
                record_service_error(
                    f"maintenance job {self.name} failed: "
                    f"{type(exc).__name__}: {exc}",
                    dedupe_key=f"job:{self.name}",
                    detail={"job": self.name, "error": f"{type(exc).__name__}: {exc}"},
                    service="server_cluster.maintainer",
                )
            self.last_result = result
            self._record_pass(started, result)
            return result
        finally:
            self.running_since = None
            self._for_fire_at = None

    def _record_pass(self, started: datetime, result: JobResult) -> None:
        """The pass row for jobs without their own audit (``audits_self``
        False, an ``audit_service`` set) — best-effort like every audit
        write. EVERY pass writes a row (a cadence skip included — the
        skip is the pass's ``detail``), which is what makes the job's
        progress judgeable as "no row at/after the fire" — the startup
        catch-up's test (:mod:`.catch_up`)."""
        if self.audit_service is None or self.audits_self:
            return
        PassAudit().record(self.audit_service, started, result.ok,
                           f"{self.name} pass")

    @abstractmethod
    def _run(self) -> tuple[list[str], str]:
        """The job body: the removed paths + one summary line."""


class LogCleanupJob(MaintenanceJob):
    """Delete ``logs/`` entries older than the retention window.

    Date-named directories (``YYYY-MM-DD``) are removed whole when the
    directory date is before the cutoff; any other file at the log root
    goes by mtime. The active day's directory and anything younger
    always survive. The same pass also purges the caution trail's
    RESOLVED rows past the caution retention window (open rows — the
    working set — are never purged)."""

    name = "log_cleanup"
    audit_service = "server_cluster.maintainer.log_cleanup"
    catch_up_priority = 10
    description = ("Delete logs/ files and date dirs older than one "
                   "month; purge monitor.caution_log rows resolved "
                   "older than the caution retention window.")

    def __init__(self, retention_days: int = DEFAULT_RETENTION_DAYS,
                 log_root: Path | None = None,
                 caution_retention_days: int = DEFAULT_CAUTION_RETENTION_DAYS) -> None:
        super().__init__()
        self.retention_days = retention_days
        self._log_root = log_root or LOG_ROOT
        self._caution_retention_days = caution_retention_days

    def _run(self) -> tuple[list[str], str]:
        cutoff_date = date.today() - timedelta(days=self.retention_days)
        cutoff_ts = cutoff_date.strftime("%Y-%m-%d")
        deleted: list[str] = []
        if not self._log_root.is_dir():
            return deleted, f"no logs dir at {self._log_root}"
        for entry in sorted(self._log_root.iterdir()):
            if self._is_stale(entry, cutoff_date):
                self._remove(entry)
                deleted.append(str(entry))
        purged = self._purge_resolved_cautions()
        freed = f"{len(deleted)} entr({'y' if len(deleted) == 1 else 'ies'})"
        return deleted, (f"purged {freed} older than {cutoff_ts} "
                         f"(retention {self.retention_days}d); "
                         f"caution_log resolved rows purged: {purged}")

    def _purge_resolved_cautions(self) -> int:
        """monitor.caution_log rows resolved older than the caution
        retention (asyncpg + the action file, the PassAudit shape — a
        DELETE best-effort like every other pass detail: a DB outage
        fails the pass via the guarded run(), never data). Returns the
        purged-row count parsed out of asyncpg's 'DELETE n' status."""
        return asyncio.run(self._purge_resolved_cautions_async())

    async def _purge_resolved_cautions_async(self) -> int:
        write = render_sql_write(
            "server_cluster/maintainer/caution_log/purge_resolved",
            self._caution_retention_days)
        conn = await get_db_connection_async()
        try:
            status = await conn.execute(write.sql, *write.params)
            try:
                return int(status.rsplit(" ", 1)[1])
            except (IndexError, ValueError):
                return 0
        finally:
            await conn.close()

    def _is_stale(self, entry: Path, cutoff: date) -> bool:
        try:
            date_dir = date.fromisoformat(entry.name)
        except ValueError:
            date_dir = None
        if date_dir is not None:
            return date_dir < cutoff
        # Non-date entry (loose file) — decide by its own mtime.
        try:
            mtime = date.fromtimestamp(entry.stat().st_mtime)
        except OSError:
            return False
        return mtime < cutoff

    def _remove(self, entry: Path) -> None:
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry, ignore_errors=True)
        else:
            try:
                entry.unlink()
            except OSError as exc:
                logger.warning("could not remove %s: %r", entry, exc)


class StatsDbBackupJob(MaintenanceJob):
    """Mirror ``temps/`` to the stats-db backup drive — one robocopy
    batch, one audit row.

    The copier is :class:`~server_cluster.maintainer.backup.
    RobocopyMirror` (``robocopy.exe`` via the WSL interop): a disk-speed
    ``/MT`` parallel pass — NO per-file pause — that preserves
    timestamps, so the destination comparison and the incremental
    cutoff both work. Before copying, the latest OK batch's local date
    is read from ``maintenance.src_data_backup`` and handed to robocopy
    as ``/MAXAGE``: only files newer than the last backup are
    candidates (robocopy still compares each against the mirror, so
    only genuinely missing/changed files copy). No OK batch yet — a
    failed batch, or the DB unreachable — falls back to the FULL mirror
    (self-healing). One audit row per batch records the copied/skipped
    counts, byte volume and outcome; the audit row write is best-effort
    (a DB outage degrades to a detail note, the backup still runs).

    The configured dest is the drive's Windows path, but the cluster
    residents run under WSL where ``D:\\...`` parses as a RELATIVE path —
    a pass would silently build the mirror inside the process cwd (the
    repo). :meth:`_resolve_dest` maps the drive anchor to
    ``/mnt/<drive>`` for the job's own checks; the mirror's copier gets
    the Windows form back. When the drive mount itself is missing the
    pass fails with that detail instead of recreating files somewhere
    unintended."""

    name = "stats_db_backup"
    audit_service = "server_cluster.maintainer.stats_db_backup"
    catch_up_priority = 10
    description = ("Robocopy-mirror temps/ to D:\\oxpicious-stats-db-"
                   "backup at disk speed (/MT, no per-file pause); one "
                   "audit row per batch in maintenance.src_data_backup; "
                   "incremental from the latest OK batch (/MAXAGE).")

    def __init__(self, source_root: Path | None = None,
                 dest_root: Path | None = None,
                 mt_threads: int = DEFAULT_MT_THREADS) -> None:
        super().__init__()
        self._source_root = source_root or TEMPS_ROOT
        self._dest_root = self._resolve_dest(
            dest_root or DEFAULT_BACKUP_DEST)
        self._mirror = RobocopyMirror(self._source_root, self._dest_root,
                                      mt_threads=mt_threads)
        self._audit = BackupAudit()

    def _run(self) -> tuple[list[str], str]:
        if not self._source_root.is_dir():
            return [], f"no temps dir at {self._source_root}"
        mount = self._mount_root(self._dest_root)
        if mount is not None and not mount.is_dir():
            return [], (f"backup dest drive not mounted: {mount} is "
                        "missing — skipped the mirror pass")
        cutoff, notes = self._cutoff()
        record = self._mirror.run(max_age=cutoff)
        self._insert_audit(record, notes)
        detail = self._detail_line(record, notes)
        if record.status == BACKUP_STATUS_CODE["failed"]:
            raise BackupFailedError(detail)
        return [], detail

    def _cutoff(self) -> tuple[date | None, list[str]]:
        """The robocopy /MAXAGE cutoff from the audit's latest OK batch,
        with a note line explaining any fallback to the full mirror."""
        try:
            cutoff = self._audit.next_cutoff()
        except Exception as exc:  # noqa: BLE001 — DB down must not
            # stop the backup; the full mirror is the safe fallback.
            logger.warning("backup cutoff read failed: %r", exc)
            return None, [f"cutoff read failed ({type(exc).__name__}) "
                          "— full mirror"]
        if cutoff is None:
            return None, ["no audited OK batch yet — full mirror"]
        return cutoff, []

    def _insert_audit(self, record: BackupBatchRecord,
                      notes: list[str]) -> None:
        try:
            self._audit.insert(record)
        except Exception as exc:  # noqa: BLE001 — the mirror ran; the
            # audit outage is a surfaced note, not a lost backup.
            logger.exception("backup audit insert failed")
            notes.append(f"AUDIT ROW NOT WRITTEN ({type(exc).__name__})")

    def _detail_line(self, record: BackupBatchRecord,
                     notes: list[str]) -> str:
        status = BACKUP_STATUS_LABEL[record.status]
        mode = BACKUP_MODE_LABEL[record.mode]
        line = (f"{mode} mirror {status} — copied {record.num_files} "
                f"file(s), skipped {record.num_skipped} up-to-date "
                f"({record.num_bytes} bytes, "
                f"{record.duration_ms / 1000:.1f}s) -> {record.dest_root}")
        # The mirror's own failure detail (robocopy exit code / spawn
        # error) — without it a failed batch's caution said only
        # "copied 0 file(s)" and the actual cause was buried in the
        # audit table (2026-11-19 stats_db_backup).
        if record.detail:
            line = f"{line}; {record.detail}"
        return "; ".join([*notes, line])

    @staticmethod
    def _resolve_dest(dest: Path) -> Path:
        """Resolve the backup dest for the runtime platform.

        A Windows ``D:\\...`` dest is what the config means, but on the
        WSL residents ``Path("D:\\...")`` is relative (no ``/`` anchor),
        so map a drive-letter anchor to ``/mnt/<drive>``. Native Windows
        keeps the path verbatim; a plain (non-drive) path passes through
        untouched on either platform."""
        if os.name != "posix":
            return dest
        parts = PureWindowsPath(dest).parts
        if parts and parts[0][:1].isalpha() and parts[0][1:2] == ":":
            return Path("/mnt", parts[0][0].lower(), *parts[1:])
        return dest

    @staticmethod
    def _mount_root(dest: Path) -> Path | None:
        """The drive mount a resolved dest lives under — ``/mnt/<drive>``
        on posix, the drive anchor on Windows, ``None`` for a plain path
        (nothing to guard there)."""
        parts = dest.parts
        if os.name == "posix":
            return Path(*parts[:3]) if (len(parts) >= 3
                                        and parts[1] == "mnt") else None
        if dest.anchor and dest.anchor[1:2] == ":":
            return Path(dest.anchor)
        return None


class DbTableAuditArchiveJob(MaintenanceJob):
    """Roll the per-table workload audit into its daily archive.

    Thin scheduler face over database/db_table_audit_archive.refresh():
    one record per (GMT day, table, instance) in
    ``monitor.db_table_audit_archive``, rebuilt idempotently per stale
    date (the current partial day refreshes every run; closed days are
    no-ops). The audit is the source of truth — the archive is COMPUTED
    and is the long-term retention (the audit keeps ~30d of per-pass
    detail). A DB outage raises into the guarded ``run()`` → ``ok=False``
    detail line, never a dead server; the next day's pass self-heals.
    """

    name = "db_table_audit_archive"
    audit_service = "server_cluster.maintainer.db_table_audit_archive"
    catch_up_priority = 10
    description = ("Aggregate monitor.db_table_audit into "
                   "monitor.db_table_audit_archive — one record per (GMT "
                   "day, table, instance): day sums of row/scan deltas, "
                   "peak write/read rates, worst write_flag, end-of-day "
                   "size snapshots. Stale-date rebuild, idempotent "
                   "(database/db_table_audit_archive.py).")

    def _run(self) -> tuple[list[str], str]:
        conn = get_db_connection()
        try:
            dates, rows = db_table_audit_archive.refresh(conn)
        finally:
            conn.close()
        return [], (f"rebuilt {dates} date(s), {rows} archive row(s) "
                    "(monitor.db_table_audit_archive)")


class HostHealthArchiveJob(MaintenanceJob):
    """Roll the computer-health samples into their archive mode.

    Thin scheduler face over database/host_health_archive.refresh():
    one row per (UTC day, host) back into ``monitor.host_health`` itself
    (mode=1 / is_archive=true — the Computer tab's "archive" window
    slice), rebuilt idempotently per stale date (the current partial day
    refreshes every run; closed days are no-ops). The intraday samples
    are the source of truth — the archive is COMPUTED and extends the
    window past the intraday 90d retention. A DB outage raises into the
    guarded ``run()`` → ``ok=False`` detail line, never a dead server;
    the next day's pass self-heals.
    """

    name = "host_health_archive"
    audit_service = "server_cluster.maintainer.host_health_archive"
    catch_up_priority = 10
    description = ("Aggregate monitor.host_health intraday samples into "
                   "their archive mode — one row per (UTC day, host): "
                   "daily averages (mem_total/cpu_count: max), the day's "
                   "last trigger state/payload carried forward. Stale-date "
                   "rebuild, idempotent (database/host_health_archive.py).")

    def _run(self) -> tuple[list[str], str]:
        conn = get_db_connection()
        try:
            dates, rows = host_health_archive.refresh(conn)
        finally:
            conn.close()
        return [], (f"rebuilt {dates} date(s), {rows} archive row(s) "
                    "(monitor.host_health archive mode)")

