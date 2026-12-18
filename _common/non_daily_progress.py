"""Chunk-level durable progress for non-daily populate/fix runs
(``_common.non_daily_progress``).

A non-daily task (a first population, a backfill, a repair after a data
bug — the runs the maintainer's Saturday backfill and the manual Run
buttons trigger) processes its work as CHUNKS: the finest unit its loop
already iterates (one code, one month dir, one source report, one
snapshot file — or the single ``run`` chunk when the work is one bulk
op). This engine is the chunk ledger's ONLY writer:

- the run header lives on ``monitor.non_daily_task_state``
  (``run_state`` / ``run_started_at`` / ``run_updated_at`` /
  ``chunk_kind`` — the sibling DDL comment carries the state machine);
- the chunk rows live on ``monitor.non_daily_progress``
  (``(service, chunk_key)`` → pending/running/done/failed).

``ChunkProgress.begin`` is the resume contract: a fresh run resets the
ledger to the plan; a RE-RUN whose predecessor left ``run_state``
running | interrupted | failed (a kill, a priority give-way stop, a
run that ended with failed chunks) RECONCILES instead — done chunks
stay done (skipped), running/failed chunks fall back to pending, new
plan items land pending, items no longer planned are dropped — and
returns the ``todo`` list the service's loop iterates. Only idle |
done start fresh.
Every chunk boundary is one autocommit upsert plus a throttled
``service_heartbeat.report_progress`` payload (chunks_done /
chunks_total), so the Monitor's progress bar stays live and an
interrupted run shows exactly what remains.

A run with an EMPTY plan (the incremental no-op — nothing missing)
never touches the ledger: the previous completed run's 100% set stays
visible until real work runs again.

TWO LEVELS — DATA UNITS (2026-12-06, the SYNC twin; "is it all finished
download?"): a top-level chunk is the loop's RESUME unit (one code); a
data UNIT is one data file completed inside that chunk's walk (the
report crawls record one report period per code — row key
``<parent>/<unit>``, column ``parent_key``). Units are DISCOVERED while
the parent is walked, so the plan grows during the run:
``units_found`` writes them pending the moment a listing names them,
``unit_done`` / ``unit_failed`` flip them at their own boundaries, and
:class:`UnitWalk` (per parent) keeps a code from closing ``done`` while
any of its units failed, its walk was cut, or one is still open — so
"every row done" IS "everything the source listed is on disk". On
resume the known-open units are the walk's RETRY set: the incremental
early-stop stays suspended until they are re-seen, and units an
exhausted walk no longer lists are dropped (the listing is the plan).
A MULTI-CORPUS run (the once archives: stocks then funds in one child)
opens ONE ledger with scoped top-level keys (``stock:000001`` /
``etf:159915`` — :class:`ChunkPlan.corpora`) so a resume across chain
passes keeps both corpora; each corpus loops against its own
:class:`CorpusLedger` slice. The async twin keeps the flat contract
until an async pipeline needs units.

The monitor area's NonDailyOps reads the ledger (the reaper flips a
dead run's ``run_state`` to interrupted; the backfill's due scan skips
a still-running repair) — it never writes chunk rows.

SQL lives inline in this ``_common`` helper (the db-sql-write rule's
``_common`` exception, like ``service_heartbeat``), written in asyncpg
``$n`` form and rendered to psycopg ``%s`` form for the sync twin —
downloaders are sync ``DownloadJob`` s (no event loop to await in, so
the twin's methods are plain sync and the engine owns its own
short-lived connection), builds/analysis async ``DataPipeline`` s that
hand in their open write connection.
"""
from __future__ import annotations

import re
import sys
from typing import Iterable, Literal

from pydantic import BaseModel, Field

from _common.labels import (
    NON_DAILY_CHUNK_STATE_CODE,
    NON_DAILY_RUN_STATE_CODE,
)

# chunk-state codes (hot-path comparisons read better as plain ints)
_PENDING = NON_DAILY_CHUNK_STATE_CODE["pending"]
_RUNNING = NON_DAILY_CHUNK_STATE_CODE["running"]
_DONE = NON_DAILY_CHUNK_STATE_CODE["done"]
_FAILED = NON_DAILY_CHUNK_STATE_CODE["failed"]

# task_state run_state codes the engine transitions
_RUN_RUNNING = NON_DAILY_RUN_STATE_CODE["running"]
_RUN_INTERRUPTED = NON_DAILY_RUN_STATE_CODE["interrupted"]
_RUN_DONE = NON_DAILY_RUN_STATE_CODE["done"]
_RUN_FAILED = NON_DAILY_RUN_STATE_CODE["failed"]

# what a chunk_key means (the task_state.chunk_kind vocabulary — open
# TEXT like check_kind, so new units are additive, no label domain)
ChunkKind = Literal[
    "code", "month", "file", "source", "run",
    # the 2026-12-15 trend/archive split's once archives: one calendar
    # year of the archive window, one business day of it, one market
    # instrument series
    "year", "date", "instrument",
]

_ERROR_CAP = 500  # error text cap (a chunk row is a ledger, not a log)


class ChunkPlan(BaseModel):
    """One run's chunked work: what a key means and the work items.

    ``chunks`` is the single (unscoped) corpus's keys. ``corpora`` is
    the MULTI-CORPUS form (the once archives: several sequential
    corpora in one child) — scope label -> keys; a scoped corpus's
    top-level rows are stored as ``<scope>:<key>`` so the corpora never
    collide in one ledger."""

    chunk_kind: ChunkKind
    chunks: list[str] = []
    corpora: dict[str, list[str]] = Field(default_factory=dict)

    def keys(self) -> list[tuple[str, str]]:
        """Every (scope, key) pair of the plan — the unscoped corpus as
        scope ``''``, each dict corpus in its own scope."""
        pairs: list[tuple[str, str]] = [("", key) for key in self.chunks]
        for scope, keys in self.corpora.items():
            pairs += [(scope, key) for key in keys]
        return pairs

    def __bool__(self) -> bool:
        return bool(self.chunks) or any(self.corpora.values())


class CorpusResume(BaseModel):
    """What ``begin`` decided for ONE corpus of a run: the ledger's done
    set (skip) and the work list (todo = every not-done plan item,
    failed INCLUDED — a failed chunk is retried by the next attempt)."""

    scope: str
    done: list[str]
    failed: list[str]
    todo: list[str]
    open_units: dict[str, list[str]] = Field(
        default_factory=dict,
        description="parent key -> the units the ledger knows are NOT "
                    "done (the walk's retry set: a killed attempt's "
                    "running units, the last attempt's failed ones).")

    @property
    def total(self) -> int:
        return len(self.done) + len(self.todo)


class ChunkResume(BaseModel):
    """What ``begin`` decided: the ledger's done set (skip) and the
    work list (todo = every not-done plan item, failed INCLUDED — a
    failed chunk is retried by the next attempt). The top-level lists
    carry the UNSCOPED plan (the flat contract every single-corpus
    service reads); a multi-corpus run's per-corpus verdicts are in
    ``corpora``."""

    resumed: bool  # True = picked up a predecessor's open/interrupted run
    done: list[str]
    failed: list[str]
    todo: list[str]
    open_units: dict[str, list[str]] = Field(
        default_factory=dict,
        description="The unscoped corpus's parent -> not-done units "
                    "(CorpusResume.open_units).")
    corpora: dict[str, CorpusResume] = Field(
        default_factory=dict,
        description="scope -> that corpus's verdict (a multi-corpus run "
                    "only; empty for the unscoped plan).")

    @property
    def total(self) -> int:
        if self.corpora:
            return sum(corpus.total for corpus in self.corpora.values())
        return len(self.done) + len(self.todo)

    @property
    def n_done(self) -> int:
        """Done top-level chunks — a scoped plan keeps them per corpus
        (its top-level lists are empty by contract)."""
        if self.corpora:
            return sum(len(corpus.done) for corpus in self.corpora.values())
        return len(self.done)

    @property
    def n_failed(self) -> int:
        """Failed top-level chunks across every corpus."""
        if self.corpora:
            return sum(len(corpus.failed) for corpus in self.corpora.values())
        return len(self.failed)

    def summary(self) -> str:
        kind = (
            f"resumed ({self.n_done} done skipped, "
            f"{self.n_failed} failed retrying)"
            if self.resumed
            else f"fresh ({self.total} chunk(s))"
        )
        open_n = sum(len(units) for units in self.open_units.values()) + sum(
            len(units)
            for corpus in self.corpora.values()
            for units in corpus.open_units.values())
        if open_n:
            kind += f", {open_n} unit(s) open"
        return f"chunk progress: {kind}"


class _ProgressSql:
    """The ledger's statements, asyncpg ``$n`` form (the sync twin
    renders them to psycopg ``%s`` form — args always pass in order)."""

    # the run header's current state (no row = never chunked)
    READ_RUN_STATE = (
        "SELECT run_state FROM monitor.non_daily_task_state "
        "WHERE service = $1"
    )
    # the run header upsert — the CHECK verdict columns (state,
    # missing_count, next_check_at, attempts, tier) belong to the
    # checker and are never touched here (the DO UPDATE leaves them and
    # run_started_at alone); a manual run of a service the checker
    # never evaluated INSERTs its header row here (tier '' — NOT NULL
    # column; the checker's next evaluate pass fills the real tier)
    UPSERT_RUN_RUNNING = (
        "INSERT INTO monitor.non_daily_task_state "
        "    (service, tier, run_state, run_started_at, run_updated_at, "
        "     chunk_kind, updated_at) "
        "VALUES ($1, '', $2::smallint, now(), now(), $3, now()) "
        "ON CONFLICT (service) DO UPDATE SET "
        "    run_state = $2::smallint, run_updated_at = now(), "
        "    chunk_kind = EXCLUDED.chunk_kind, updated_at = now()"
    )
    UPSERT_RUN_FINISHED = (
        "UPDATE monitor.non_daily_task_state SET "
        "    run_state = $2::smallint, run_updated_at = now(), "
        "    updated_at = now() "
        "WHERE service = $1"
    )
    # resume reconcile: reshape the set to the fresh plan (gone items
    # drop, new items land at attempts=1), then re-open every not-done
    # chunk for this attempt (the dead predecessor's running chunk and
    # the last attempt's failed chunks included); done stays done.
    # Top-level rows only: a unit's key is never in the top-level plan
    # — units are reconciled through their parent (UNITS_DROP_PARENTS)
    # and re-opened by the same REOPEN_NOT_DONE below.
    RECONCILE_DROP = (
        "DELETE FROM monitor.non_daily_progress "
        "WHERE service = $1 AND parent_key IS NULL "
        "  AND NOT (chunk_key = ANY($2))"
    )
    # units whose parent left the plan (or never had a row) go with it
    UNITS_DROP_PARENTS = (
        "DELETE FROM monitor.non_daily_progress "
        "WHERE service = $1 AND parent_key IS NOT NULL "
        "  AND NOT (parent_key = ANY($2))"
    )
    INSERT_PENDING = (
        "INSERT INTO monitor.non_daily_progress "
        "    (service, chunk_key, state, attempts, updated_at) "
        "VALUES ($1, $2, 0, 1, now()) "
        "ON CONFLICT (service, chunk_key) DO NOTHING"
    )
    # every not-done row — top-level AND unit alike: a re-opened
    # parent's units are retried with it (done units skip: their files
    # are on disk)
    REOPEN_NOT_DONE = (
        "UPDATE monitor.non_daily_progress SET "
        "    state = 0, attempts = attempts + 1, "
        "    started_at = NULL, ended_at = NULL, "
        "    error = NULL, updated_at = now() "
        "WHERE service = $1 AND state <> 2"
    )
    FRESH_CLEAR = (
        "DELETE FROM monitor.non_daily_progress WHERE service = $1"
    )
    # chunk / unit boundary upsert (defensive INSERT: a key the
    # reconcile dropped must not crash the loop mid-run; a done
    # boundary clears a stale error via CLEAR_ERROR_ON_DONE). $5 is the
    # parent for a UNIT row, NULL for a top-level chunk.
    UPSERT_CHUNK = (
        "INSERT INTO monitor.non_daily_progress "
        "    (service, chunk_key, parent_key, state, attempts, "
        "     started_at, ended_at, error, updated_at) "
        "VALUES ($1, $2, $5::text, $3::smallint, 1, "
        "        CASE WHEN $3::smallint = 1 THEN now() END, "
        "        CASE WHEN $3::smallint IN (2, 3) THEN now() END, "
        "        $4, now()) "
        "ON CONFLICT (service, chunk_key) DO UPDATE SET "
        "    state = $3::smallint, "
        "    started_at = CASE WHEN $3::smallint = 1 THEN now() "
        "                      ELSE monitor.non_daily_progress.started_at "
        "                 END, "
        "    ended_at = CASE WHEN $3::smallint IN (2, 3) THEN now() "
        "                    ELSE NULL END, "
        "    error = $4, updated_at = now()"
    )
    CLEAR_ERROR_ON_DONE = (
        "UPDATE monitor.non_daily_progress SET error = NULL "
        "WHERE service = $1 AND chunk_key = $2"
    )
    # a listing page named these units of a parent: pending rows unless
    # the ledger already holds them (discovery — the plan grows)
    UNITS_FOUND = (
        "INSERT INTO monitor.non_daily_progress "
        "    (service, chunk_key, parent_key, state, attempts, updated_at) "
        "VALUES ($1, $2, $3, 0, 1, now()) "
        "ON CONFLICT (service, chunk_key) DO NOTHING"
    )
    # units an exhaustive walk no longer finds listed: not planned
    UNITS_DROP = (
        "DELETE FROM monitor.non_daily_progress "
        "WHERE service = $1 AND parent_key = $2 AND chunk_key = ANY($3)"
    )
    # the ledger reads (done set for the skip, failed set for the
    # report)
    READ_DONE = (
        "SELECT chunk_key FROM monitor.non_daily_progress "
        "WHERE service = $1 AND parent_key IS NULL AND state = 2 "
        "ORDER BY chunk_key"
    )
    READ_FAILED = (
        "SELECT chunk_key FROM monitor.non_daily_progress "
        "WHERE service = $1 AND parent_key IS NULL AND state = 3 "
        "ORDER BY chunk_key"
    )
    # the units the ledger knows are NOT done, parent -> unit (the
    # unit is the stored key minus its "<parent>/" prefix)
    READ_OPEN_UNITS = (
        "SELECT parent_key, "
        "       substr(chunk_key, length(parent_key) + 2) AS unit "
        "FROM monitor.non_daily_progress "
        "WHERE service = $1 AND parent_key IS NOT NULL AND state <> 2"
    )
    READ_UNIT_COUNTS = (
        "SELECT count(*) AS total, "
        "       count(*) FILTER (WHERE state = 2) AS done, "
        "       count(*) FILTER (WHERE state = 3) AS failed "
        "FROM monitor.non_daily_progress "
        "WHERE service = $1 AND parent_key IS NOT NULL"
    )


_PSYC_PARAM = re.compile(r"\$(\d+)")


def _psycopg_order(sql: str) -> list[int]:
    """The statement's ``$n`` sequence as 0-based arg positions — a
    repeated ``$k`` (the upserts re-reference the state code in their
    ON CONFLICT arms) repeats its position, which a naive ``$n → %s``
    substitution would break (psycopg counts each ``%s`` as a fresh
    positional)."""
    return [int(n) - 1 for n in _PSYC_PARAM.findall(sql)]


def _psycopg_render(sql: str, args: tuple) -> tuple[str, tuple]:
    """Render an asyncpg ``$n`` statement for psycopg: ``%s`` per slot
    plus the args expanded along the statement's own ``$n`` order."""
    order = _psycopg_order(sql)
    return _PSYC_PARAM.sub("%s", sql), tuple(args[i] for i in order)


def _cap_error(error: str) -> str:
    text = " ".join(error.split())
    return text if len(text) <= _ERROR_CAP else text[: _ERROR_CAP - 1] + "…"


class ChunkProgress:
    """Async (asyncpg) chunk ledger for ONE run of ONE service. Conn-
    scoped: the pipeline hands in its open write connection (asyncpg is
    per-statement autocommit; ``begin``'s reconcile rides one
    transaction so a killed reconcile cannot leave a half-reset
    ledger)."""

    def __init__(self, conn, service: str, chunk_kind: str) -> None:
        self._conn = conn
        self._service = service
        self._chunk_kind = chunk_kind
        self._total = 0
        self._done = 0
        self._failed = 0

    # -- the resume contract -------------------------------------------

    async def begin(self, plan: ChunkPlan) -> ChunkResume:
        """Open (or resume) the run against ``plan``. A predecessor
        left in running | interrupted | failed RESUMES (its done
        chunks skip); idle | done starts fresh. An EMPTY plan is the
        incremental no-op — nothing is written (the previous completed
        set stays visible) and the loop gets nothing to do."""
        if not plan.chunks:
            return ChunkResume(
                resumed=False, done=[], failed=[], todo=[],
            )
        self._total = len(plan.chunks)
        async with self._conn.transaction():
            row = await self._conn.fetchrow(
                _ProgressSql.READ_RUN_STATE, self._service
            )
            resumed = row is not None and row["run_state"] in (
                _RUN_RUNNING, _RUN_INTERRUPTED, _RUN_FAILED,
            )
            if resumed:
                await self._conn.execute(
                    _ProgressSql.RECONCILE_DROP, self._service, plan.chunks,
                )
                await self._executemany(
                    _ProgressSql.INSERT_PENDING, plan.chunks,
                )
                await self._conn.execute(
                    _ProgressSql.REOPEN_NOT_DONE, self._service,
                )
            else:
                await self._conn.execute(
                    _ProgressSql.FRESH_CLEAR, self._service,
                )
                await self._executemany(
                    _ProgressSql.INSERT_PENDING, plan.chunks,
                )
            await self._conn.execute(
                _ProgressSql.UPSERT_RUN_RUNNING, self._service,
                _RUN_RUNNING, plan.chunk_kind,
            )
            done = await self._read_keys(_ProgressSql.READ_DONE)
            failed = await self._read_keys(_ProgressSql.READ_FAILED)
        self._done = len(done)
        self._failed = len(failed)
        todo = [key for key in plan.chunks if key not in set(done)]
        return self._emit(resumed, done, failed, todo)

    # -- the loop boundaries --------------------------------------------

    async def chunk_started(self, key: str) -> None:
        await self._conn.execute(
            _ProgressSql.UPSERT_CHUNK, self._service, key, _RUNNING, None,
            None,
        )

    async def chunk_done(self, key: str) -> None:
        await self._conn.execute(
            _ProgressSql.UPSERT_CHUNK, self._service, key, _DONE, None,
            None,
        )
        await self._conn.execute(
            _ProgressSql.CLEAR_ERROR_ON_DONE, self._service, key,
        )
        self._done += 1
        self._report()

    async def chunk_failed(self, key: str, error: str) -> None:
        await self._conn.execute(
            _ProgressSql.UPSERT_CHUNK, self._service, key, _FAILED,
            _cap_error(error), None,
        )
        self._failed += 1
        self._report()

    async def finish(self, *, success: bool) -> None:
        """Close the run header (done | failed) — a failed run keeps
        its done chunks, so the next attempt (the Saturday drive or a
        manual re-run) resumes past them."""
        if success and self._failed:
            success = False  # a loop that kept going past failures
        await self._conn.execute(
            _ProgressSql.UPSERT_RUN_FINISHED, self._service,
            _RUN_DONE if success else _RUN_FAILED,
        )
        self._report(force=True)

    # -- the variant seams ----------------------------------------------

    async def _executemany(self, sql: str, keys: list[str]) -> None:
        await self._conn.executemany(
            sql, [(self._service, key) for key in keys],
        )

    async def _read_keys(self, sql: str) -> list[str]:
        return [
            r["chunk_key"]
            for r in await self._conn.fetch(sql, self._service)
        ]

    # -- the heartbeat payload ------------------------------------------

    def payload(self) -> dict:
        """The child-reported progress payload (the heartbeat's
        progress_payload — chunks_done/chunks_total is the shape the
        column's DDL comment already names)."""
        return {
            "chunk_kind": self._chunk_kind,
            "chunks_total": self._total,
            "chunks_done": self._done,
            "chunks_failed": self._failed,
        }

    def _emit(self, resumed: bool, done: list[str], failed: list[str],
              todo: list[str]) -> ChunkResume:
        resume = ChunkResume(
            resumed=resumed, done=done, failed=failed, todo=todo,
        )
        print(
            f"[non_daily_progress] {self._service}: {resume.summary()}",
            flush=True,
        )
        self._report(force=True)
        return resume

    def _report(self, *, force: bool = False) -> None:
        try:
            from _common.service_heartbeat import report_progress

            report_progress(
                phase="writing", payload=self.payload(), force=force,
            )
        except Exception as exc:  # noqa: BLE001 — progress is fail-soft
            print(
                f"[non_daily_progress] {self._service}: heartbeat "
                f"payload failed: {exc}",
                file=sys.stderr, flush=True,
            )


class ChunkProgressSync:
    """The psycopg twin for the sync ``DownloadJob`` services — the
    identical contract over plain sync methods (a downloader's
    ``run()`` has no event loop to await in). The engine OWNS its
    connection: one short-lived psycopg connection opened lazily on
    the first write and closed on :meth:`finish` (a downloader's own
    DB usage is unrelated — most downloaders write CSVs, not the
    DB)."""

    def __init__(self, service: str, chunk_kind: str) -> None:
        self._service = service
        self._chunk_kind = chunk_kind
        self._total = 0
        self._done = 0
        self._failed = 0
        self._units_total = 0
        self._units_done = 0
        self._units_failed = 0
        # the run's scopes ("" = the unscoped corpus) — set by begin()
        self._scopes: tuple[str, ...] = ()
        self._conn = None

    # -- scoped keys (a multi-corpus run) --------------------------------

    def _store(self, scope: str, key: str) -> str:
        """The DB key of a top-level chunk: bare for the unscoped
        corpus, ``<scope>:<key>`` inside a multi-corpus run."""
        return f"{scope}:{key}" if scope else key

    def _bare(self, stored: str) -> tuple[str, str]:
        """(scope, key) of a stored top-level key — the inverse of
        :meth:`_store` over the run's own scopes."""
        for scope in self._scopes:
            if scope and stored.startswith(f"{scope}:"):
                return scope, stored[len(scope) + 1:]
        return "", stored

    def _connection(self):
        if self._conn is None:
            from _common.db_commons import get_db_connection

            self._conn = get_db_connection()
        return self._conn

    def _executemany(self, sql: str, keys: list[str]) -> None:
        order = _psycopg_order(sql)
        rows = [tuple((self._service, key)[i] for i in order)
                for key in keys]
        with self._connection().cursor() as cur:
            cur.executemany(_PSYC_PARAM.sub("%s", sql), rows)

    def _execute(self, sql: str, args: tuple) -> None:
        stmt, rendered = _psycopg_render(sql, args)
        with self._connection().cursor() as cur:
            cur.execute(stmt, rendered)

    def _execute_count(self, sql: str, args: tuple) -> int:
        """:meth:`_execute` returning the rows it touched (an INSERT …
        ON CONFLICT DO NOTHING answers 0 for a row the ledger holds)."""
        stmt, rendered = _psycopg_render(sql, args)
        with self._connection().cursor() as cur:
            cur.execute(stmt, rendered)
            return max(0, cur.rowcount)

    def _fetchall(self, sql: str, args: tuple) -> list[tuple]:
        stmt, rendered = _psycopg_render(sql, args)
        with self._connection().cursor() as cur:
            cur.execute(stmt, rendered)
            return [tuple(row) for row in cur.fetchall()]

    def _fetchrow(self, sql: str, args: tuple) -> tuple | None:
        rows = self._fetchall(sql, args)
        return rows[0] if rows else None

    def _read_keys(self, sql: str) -> list[str]:
        stmt, rendered = _psycopg_render(sql, (self._service,))
        with self._connection().cursor() as cur:
            cur.execute(stmt, rendered)
            return [r[0] for r in cur.fetchall()]

    # -- the heartbeat payload (shared contract with the async twin) -----

    def payload(self) -> dict:
        return {
            "chunk_kind": self._chunk_kind,
            "chunks_total": self._total,
            "chunks_done": self._done,
            "chunks_failed": self._failed,
            "units_total": self._units_total,
            "units_done": self._units_done,
            "units_failed": self._units_failed,
        }

    def _emit(self, resumed: bool, done: list[str], failed: list[str],
              pairs: list[tuple[str, str]],
              open_rows: list[tuple]) -> ChunkResume:
        resume = self._resume_of(resumed, done, failed, pairs, open_rows)
        print(
            f"[non_daily_progress] {self._service}: {resume.summary()}",
            flush=True,
        )
        self._report(force=True)
        return resume

    def _report(self, *, force: bool = False) -> None:
        try:
            from _common.service_heartbeat import report_progress

            report_progress(
                phase="writing", payload=self.payload(), force=force,
            )
        except Exception as exc:  # noqa: BLE001 — progress is fail-soft
            print(
                f"[non_daily_progress] {self._service}: heartbeat "
                f"payload failed: {exc}",
                file=sys.stderr, flush=True,
            )

    # -- the resume contract -------------------------------------------

    def _resume_of(self, resumed: bool, done: list[str], failed: list[str],
                   pairs: list[tuple[str, str]],
                   open_rows: list[tuple]) -> ChunkResume:
        """The resume verdict off the ledger reads: the done / failed
        top-level keys and the plan's todo, per scope, plus each
        parent's known-open units (the walks' retry sets)."""
        open_units: dict[tuple[str, str], list[str]] = {}
        for parent_stored, unit in open_rows:
            scope, parent = self._bare(parent_stored)
            open_units.setdefault((scope, parent), []).append(unit)
        done_bare = [self._bare(key) for key in done]
        failed_bare = [self._bare(key) for key in failed]
        done_set = set(done_bare)
        corpora = {
            scope: CorpusResume(
                scope=scope,
                done=[key for s, key in done_bare if s == scope],
                failed=[key for s, key in failed_bare if s == scope],
                todo=[key for s, key in pairs
                      if s == scope and (s, key) not in done_set],
                open_units={parent: units
                            for (s, parent), units in open_units.items()
                            if s == scope},
            )
            for scope in self._scopes
        }
        if self._scopes == ("",):
            only = corpora[""]
            return ChunkResume(
                resumed=resumed, done=only.done, failed=only.failed,
                todo=only.todo, open_units=only.open_units)
        return ChunkResume(
            resumed=resumed, done=[], failed=[], todo=[],
            corpora=corpora)

    def begin(self, plan: ChunkPlan) -> ChunkResume:
        """Open (or resume) the run against ``plan`` — the async twin's
        reconcile, over a sync connection (running | interrupted |
        failed resumes; idle | done fresh), plus the unit level: a
        resume keeps a kept parent's units (the done ones skip), drops
        the units of parents that left the plan, and re-opens every
        not-done row — chunks and units alike — for this attempt. An
        EMPTY plan is the incremental no-op — nothing is written."""
        pairs = list(dict.fromkeys(plan.keys()))
        if not pairs:
            return ChunkResume(
                resumed=False, done=[], failed=[], todo=[],
            )
        self._total = len(pairs)
        self._scopes = tuple(sorted({scope for scope, _key in pairs}))
        stored = [self._store(scope, key) for scope, key in pairs]
        conn = self._connection()
        with conn.transaction():
            row = self._fetchrow(
                _ProgressSql.READ_RUN_STATE, (self._service,))
            resumed = row is not None and row[0] in (
                _RUN_RUNNING, _RUN_INTERRUPTED, _RUN_FAILED,
            )
            if resumed:
                self._execute(
                    _ProgressSql.UNITS_DROP_PARENTS,
                    (self._service, stored),
                )
                self._execute(
                    _ProgressSql.RECONCILE_DROP, (self._service, stored),
                )
                self._executemany(_ProgressSql.INSERT_PENDING, stored)
                self._execute(_ProgressSql.REOPEN_NOT_DONE, (self._service,))
            else:
                self._execute(_ProgressSql.FRESH_CLEAR, (self._service,))
                self._executemany(_ProgressSql.INSERT_PENDING, stored)
            self._execute(
                _ProgressSql.UPSERT_RUN_RUNNING,
                (self._service, _RUN_RUNNING, plan.chunk_kind),
            )
            done = self._read_keys(_ProgressSql.READ_DONE)
            failed = self._read_keys(_ProgressSql.READ_FAILED)
            open_rows = self._fetchall(
                _ProgressSql.READ_OPEN_UNITS, (self._service,))
            counts = self._fetchrow(
                _ProgressSql.READ_UNIT_COUNTS, (self._service,))
        self._done = len(done)
        self._failed = len(failed)
        self._units_total = int(counts[0] or 0)
        self._units_done = int(counts[1] or 0)
        self._units_failed = int(counts[2] or 0)
        return self._emit(resumed, done, failed, pairs, open_rows)

    # -- the loop boundaries --------------------------------------------

    def chunk_started(self, key: str, scope: str = "") -> None:
        self._execute(
            _ProgressSql.UPSERT_CHUNK,
            (self._service, self._store(scope, key), _RUNNING, None, None),
        )

    def chunk_done(self, key: str, scope: str = "") -> None:
        stored = self._store(scope, key)
        self._execute(
            _ProgressSql.UPSERT_CHUNK,
            (self._service, stored, _DONE, None, None),
        )
        self._execute(
            _ProgressSql.CLEAR_ERROR_ON_DONE, (self._service, stored),
        )
        self._done += 1
        self._report()

    def chunk_failed(self, key: str, error: str, scope: str = "") -> None:
        self._execute(
            _ProgressSql.UPSERT_CHUNK,
            (self._service, self._store(scope, key), _FAILED,
             _cap_error(error), None),
        )
        self._failed += 1
        self._report()

    def finish(self, *, success: bool) -> None:
        """Close the run header (done | failed) and release the
        engine's connection — a failed run keeps its done chunks, so
        the next attempt (the Saturday drive or a manual re-run)
        resumes past them."""
        if success and self._failed:
            success = False  # a loop that kept going past failures
        try:
            self._execute(
                _ProgressSql.UPSERT_RUN_FINISHED,
                (self._service, _RUN_DONE if success else _RUN_FAILED),
            )
        finally:
            try:
                self._conn.close()
            except Exception:  # noqa: BLE001 — close is best effort
                pass
            self._conn = None
        self._report(force=True)

    # -- data units (the SYNC twin — the module docstring) ---------------

    def units_found(self, parent: str, units: Iterable[str],
                    scope: str = "") -> int:
        """A listing named these units of ``parent``: each lands pending
        unless the ledger already holds it (the plan grows during the
        run). Returns how many were new."""
        parent_stored = self._store(scope, parent)
        new = 0
        for unit in units:
            new += self._execute_count(_ProgressSql.UNITS_FOUND, (
                self._service, f"{parent_stored}/{unit}", parent_stored))
        self._units_total += new
        if new:
            self._report()
        return new

    def unit_started(self, parent: str, unit: str, scope: str = "") -> None:
        self._unit_boundary(parent, unit, _RUNNING, None, scope)

    def unit_done(self, parent: str, unit: str, scope: str = "") -> None:
        self._unit_boundary(parent, unit, _DONE, None, scope)
        self._units_done += 1
        self._report()

    def unit_failed(self, parent: str, unit: str, error: str,
                    scope: str = "") -> None:
        self._unit_boundary(parent, unit, _FAILED, _cap_error(error), scope)
        self._units_failed += 1
        self._report()

    def units_drop(self, parent: str, units: Iterable[str],
                   scope: str = "") -> None:
        """Units of ``parent`` an ended walk no longer finds listed
        leave the ledger (the listing is the plan)."""
        parent_stored = self._store(scope, parent)
        stored = [f"{parent_stored}/{unit}" for unit in units]
        self._execute(_ProgressSql.UNITS_DROP,
                      (self._service, parent_stored, stored))
        self._units_total = max(0, self._units_total - len(stored))

    def _unit_boundary(self, parent: str, unit: str, state: int,
                       error: str | None, scope: str) -> None:
        parent_stored = self._store(scope, parent)
        self._execute(_ProgressSql.UPSERT_CHUNK, (
            self._service, f"{parent_stored}/{unit}", state, error,
            parent_stored))

    def corpus(self, scope: str, resume: ChunkResume) -> "CorpusLedger":
        """One corpus's slice of the run ``resume`` opened — the face
        that corpus's data loop iterates against. ``scope`` ``''`` is
        the unscoped plan; an unknown scope reads as nothing to do."""
        verdict: CorpusResume
        if resume.corpora:
            found = resume.corpora.get(scope)
            verdict = (found if found is not None
                       else CorpusResume(scope=scope, done=[], failed=[],
                                         todo=[]))
        elif scope == "":
            verdict = CorpusResume(
                scope=scope, done=resume.done, failed=resume.failed,
                todo=resume.todo, open_units=resume.open_units)
        else:
            verdict = CorpusResume(scope=scope, done=[], failed=[], todo=[])
        return CorpusLedger(self, scope, verdict)


class CorpusLedger:
    """One corpus's slice of an OPENED run ledger — the face a data
    loop iterates against. ``pending`` says whether this attempt still
    owes a key (a done one skips); the boundaries write the chunk;
    ``walk`` opens a parent whose work yields data units. Built by
    :meth:`ChunkProgressSync.corpus` after ``begin`` — a runner handed
    one (an archive driving several corpora through ONE ledger)
    neither begins nor finishes the run: its caller does."""

    def __init__(self, progress: "ChunkProgressSync", scope: str,
                 verdict: CorpusResume) -> None:
        self._progress = progress
        self.scope = scope
        self._verdict = verdict
        self._todo = frozenset(verdict.todo)

    @property
    def todo(self) -> list[str]:
        """The keys this attempt must work — every not-done plan item
        (the failed ones included: they are retried)."""
        return list(self._verdict.todo)

    def pending(self, key: str) -> bool:
        return key in self._todo

    def start(self, key: str) -> None:
        self._progress.chunk_started(key, self.scope)

    def done(self, key: str) -> None:
        self._progress.chunk_done(key, self.scope)

    def failed(self, key: str, error: str) -> None:
        self._progress.chunk_failed(key, error, self.scope)

    def units_found(self, parent: str, units: Iterable[str]) -> int:
        return self._progress.units_found(parent, units, self.scope)

    def unit_done(self, parent: str, unit: str) -> None:
        self._progress.unit_done(parent, unit, self.scope)

    def unit_failed(self, parent: str, unit: str, error: str) -> None:
        self._progress.unit_failed(parent, unit, error, self.scope)

    def units_drop(self, parent: str, units: list[str]) -> None:
        self._progress.units_drop(parent, units, self.scope)

    def walk(self, key: str) -> "UnitWalk":
        """Open ``key`` for a walk that yields data units, carrying the
        units the ledger knows it still owes (the retry set)."""
        self.start(key)
        return UnitWalk(self, key, list(self._verdict.open_units.get(key, [])))


class UnitWalk:
    """One parent chunk's WALK: the units its listing pages discover
    (:meth:`found`) and complete one by one (:meth:`done` /
    :meth:`failed`). The bookkeeping that keeps a parent HONEST lives
    here, once, instead of in every crawler's loop:

    - the unmet set — the units the ledger knew were not done before
      this walk (the RETRY set) plus the ones it lists — suspends the
      incremental early stop (:meth:`stop_early`) until each is
      settled, so a failed report is really retried and not paginated
      past;
    - :meth:`cut` records a walk stopped short (a host block),
      :meth:`end_of_history` one that reached the end of the listing;
    - :meth:`close` settles the parent: units an ENDED, uncut walk no
      longer listed are dropped (the listing is the plan), then the
      parent is ``done`` only when nothing failed, nothing was cut and
      nothing is left open — else ``failed``, naming what remains.
    """

    def __init__(self, ledger: CorpusLedger, parent: str,
                 open_units: list[str]) -> None:
        self._ledger = ledger
        self._parent = parent
        self._open: set[str] = set(open_units)
        self._failed: list[str] = []
        self._cut: str | None = None
        self._ended = False
        self._closed = False

    @property
    def parent(self) -> str:
        return self._parent

    @property
    def retrying(self) -> bool:
        """Units still unmet — the early stop stays suspended."""
        return bool(self._open)

    @property
    def is_cut(self) -> bool:
        """The walk was stopped short (a host block) — it did not get
        through the parent's listing, so nothing may conclude from it
        (the crawler's "nothing new" marker must not be written)."""
        return self._cut is not None

    def found(self, units: Iterable[str]) -> None:
        """A listing page named these units of the parent: each lands
        pending in the ledger and joins the unmet set until settled."""
        units = list(units)
        if not units:
            return
        self._open.update(units)
        self._ledger.units_found(self._parent, units)

    def done(self, unit: str) -> None:
        self._open.discard(unit)
        self._ledger.unit_done(self._parent, unit)

    def failed(self, unit: str, error: str) -> None:
        self._open.discard(unit)
        self._failed.append(f"{unit} ({error})")
        self._ledger.unit_failed(self._parent, unit, error)

    def cut(self, why: str) -> None:
        """The walk stopped before it was exhaustive (a host block)."""
        self._cut = why

    def end_of_history(self) -> None:
        """The walk reached the end of the parent's listing (no more
        pages, or nothing in range beyond) — it was exhaustive."""
        self._ended = True

    def stop_early(self, n_new: int) -> bool:
        """The incremental lazy stop (stop after the first page that
        downloaded something new), suspended while units are unmet."""
        return n_new > 0 and not self._open

    def close(self) -> None:
        """Settle the parent (idempotent) — see the class docstring."""
        if self._closed:
            return
        self._closed = True
        if self._open and self._ended and self._cut is None:
            # An exhaustive, uncut walk that no longer lists these:
            # the source dropped them — they are not planned any more.
            self._ledger.units_drop(self._parent, sorted(self._open))
            self._open = set()
        reasons: list[str] = []
        if self._failed:
            reasons.append(
                f"{len(self._failed)} report(s) failed: "
                + ", ".join(self._failed))
        if self._cut is not None:
            reasons.append(f"walk cut — {self._cut}")
        if self._open:
            reasons.append(
                f"{len(self._open)} report(s) still open: "
                + ", ".join(sorted(self._open)))
        if reasons:
            self._ledger.failed(self._parent, "; ".join(reasons))
        else:
            self._ledger.done(self._parent)


class RunLedger:
    """A single-corpus runner's ledger handle. SELF-OWNED (:meth:`open`)
    — the runner began the run under its own service identity and must
    :meth:`finish` it; INJECTED (:meth:`inject`) — an archive drives
    several corpora through ONE ledger it opened itself, so the runner
    only writes its boundaries and never begins or finishes the run."""

    def __init__(self, progress: "ChunkProgressSync | None",
                 corpus: CorpusLedger) -> None:
        self._progress = progress
        self.corpus = corpus

    @classmethod
    def open(cls, service: str, chunk_kind: str,
             chunks: list[str]) -> "RunLedger":
        """Begin a self-owned run of ``chunks`` under ``service``."""
        progress = ChunkProgressSync(service, chunk_kind)
        resume = progress.begin(
            ChunkPlan(chunk_kind=chunk_kind, chunks=chunks))  # type: ignore[arg-type]
        return cls(progress, progress.corpus("", resume))

    @classmethod
    def inject(cls, ledger: CorpusLedger) -> "RunLedger":
        """Wrap a ledger slice an archive opened (the caller's run)."""
        return cls(None, ledger)

    def finish(self, *, success: bool) -> None:
        """Close the run header — a no-op for an injected ledger (the
        archive that opened it closes it after its last corpus)."""
        if self._progress is not None:
            self._progress.finish(success=success)


class MultiCorpusRun:
    """A MULTI-CORPUS run's ledger (the once archives): ONE run opened
    over several sequential corpora whose top-level keys are namespaced
    by scope, closed once after the last corpus — so a resume across
    chain passes keeps every corpus's progress. :meth:`corpus` hands
    each corpus runner the slice it writes its boundaries into."""

    def __init__(self, progress: ChunkProgressSync,
                 resume: ChunkResume) -> None:
        self._progress = progress
        self._resume = resume

    @classmethod
    def open(cls, service: str, chunk_kind: str,
             corpora: dict[str, list[str]]) -> "MultiCorpusRun":
        """Begin the run over every corpus's keys (scope -> keys)."""
        progress = ChunkProgressSync(service, chunk_kind)
        resume = progress.begin(
            ChunkPlan(chunk_kind=chunk_kind, corpora=corpora))  # type: ignore[arg-type]
        return cls(progress, resume)

    def corpus(self, scope: str) -> CorpusLedger:
        return self._progress.corpus(scope, self._resume)

    def finish(self, *, success: bool) -> None:
        self._progress.finish(success=success)
