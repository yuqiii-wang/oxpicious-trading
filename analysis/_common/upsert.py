"""Date-bounded chunked upsert for multi-million-row inserts.

Originally in analysis.mov_ave_spread.__main__._batched_upsert_by_date.
Moved here so all analysis scripts can reuse it.

Groups rows by their ``date`` key, then accumulates dates into chunks
of ~``chunk_target_rows`` rows each. Each chunk is upserted via a
separate ``bulk_upsert_async`` call (own transaction), so memory is
released between chunks. This avoids materializing the full
multi-million-row tuple list inside a single transaction.

PARALLEL MODE
=============

When ``pool`` (an asyncpg connection pool) is supplied, chunks run in
parallel with concurrency bounded by ``max_concurrent``. This is safe
because chunks are grouped by ``date`` and the detail table's PK is
``(sec_type, code, date)`` — two chunks NEVER share a date, so they can
never conflict on a PK. Each parallel task acquires its own connection
from the pool, runs ``bulk_upsert_async`` in its own transaction, and
releases the connection on completion.

A single asyncpg.Connection processes one query at a time — it cannot
run two ``executemany`` calls concurrently even via ``asyncio.gather``.
The pool is therefore REQUIRED for real parallelism.

Memory: the caller's ``rows`` list is already materialized, and parallel
chunks merely slice it. The only extra memory is the per-chunk tuple
list inside ``bulk_upsert_async`` (≈100K tuples × max_concurrent). With
``max_concurrent=4`` and ``chunk_target_rows=100_000`` that's ~400K
tuples in flight — bounded and small relative to the 8M-row input.
"""
from __future__ import annotations

import asyncio
import time

import pandas as pd

from _common.build_commons import copy_insert_async, copy_or_upsert_split_async
from _common.db_commons import (
    csv_copy_from_frame_async,
    DEFAULT_CHUNK_PAUSE_S,
    DEFAULT_COMMIT_CHUNK_ROWS,
    DEFAULT_MAX_REPLICA_LAG_MB,
    _build_chunks,
    _group_rows_by_key,
    _throttle_between_chunks_async,
    resolve_chunk_pause_s,
)
from _common.df_utils import host_array
from _common.pre_check_and_load.missing_dates import (
    filter_frame_to_missing_dates_async,
    filter_rows_to_missing_dates_async,
)

import logging
logger = logging.getLogger(__name__)


# Default target rows per upsert chunk (and per diff-write commit chunk).
# ~8.2M detail rows / ~1700 dates ≈ 5000 rows/date; grouping ~20 dates per
# chunk gives ~100K rows/chunk — small enough to keep memory bounded,
# large enough to amortize transaction overhead.
DEFAULT_CHUNK_TARGET_ROWS = 100_000

# Default parallelism when a pool is supplied. Each connection is a
# Postgres backend process, so keep this ≤ ~8 to avoid starving other
# clients. 4 is a good default: it saturates CPU-bound WAL flushing
# without overloading the connection pool.
DEFAULT_MAX_CONCURRENT = 4


# ============================================================================
#  diff_write_scope_async — set-based diff write (upsert changed + delete
#  vanished) shared by the wholesale-rebuild analysis steps
# ============================================================================
#
#  A wholesale-rebuild step recomputes the FULL history every run (its
#  values shift retroactively — episode spans, event outcomes, adj_close
#  restatements), but the nightly WRITE only needs the rows the new day
#  actually touched. The write is two-phase so the bulk-write rule holds
#  whatever the diff turns out to be:
#
#    phase 1 (no WAL)  the computed frame is CSV-COPY'd into a TEMP table
#                      (not WAL-logged) cast to the target's column types,
#                      and the diff runs set-based in the database: the
#                      CHANGED keys (new, or IS DISTINCT FROM the stored
#                      row) and the VANISHED keys (scope rows with no frame
#                      counterpart) land in two more temp tables, numbered
#                      into commit chunks.
#    phase 2 (WAL)     only those rows are written — each chunk one
#                      statement (upsert its changed rows + delete its
#                      vanished keys), one COMMIT, the standard between-
#                      chunk throttle before it.
#
#  History rows whose values did not move are never rewritten, so the WAL
#  volume and the number of throttled commits are proportional to the
#  diff, not the table — and a diff that turns out to be the whole table
#  degrades to exactly the chunked COPY-all cost, never worse.
#
#  Originated in analysis.mov_ave_spread._common.steps (the momentum
#  step proved the single-statement insert-only form, 2026-11);
#  generalized here so any analysis package can diff-write its wholesale
#  tables. mov_ave_spread keeps a thin sec_type-label wrapper of the same
#  name around this shared form.


async def diff_write_scope_async(
    conn,
    *,
    table: str,
    frame: pd.DataFrame,
    columns: list[str],
    key_cols: tuple[str, ...],
    scope_where_sql: str,
    scope_params: list,
    label: str,
    insert_only: bool = False,
    delete_vanished: bool = True,
    tmp_name: str = "_analysis_diff_tmp",
    chunk_target_rows: int = DEFAULT_CHUNK_TARGET_ROWS,
    max_replica_lag_mb: float | None = DEFAULT_MAX_REPLICA_LAG_MB,
    chunk_pause_s: float | None = DEFAULT_CHUNK_PAUSE_S,
) -> tuple[int, int]:
    """Set-based diff write: make ``table``'s scope rows exactly match
    ``frame`` — upsert new/changed rows, optionally delete vanished PKs —
    instead of the nightly purge-all + COPY-all.

    Two-phase (see the section header): the frame is CSV-COPY'd into a
    TEMP table cast to the target's column types (precision-safe:
    NUMERIC/float rounding is identical on both sides of the comparison)
    and the diff — CHANGED keys (new, or IS DISTINCT FROM the stored row)
    and VANISHED keys (scope rows with no frame counterpart) — is computed
    WAL-less and set-based; only those rows are then written, in
    ``chunk_target_rows`` commit chunks with the standard between-chunk
    throttle. An empty diff writes nothing and pauses nothing.

    Args:
      table: target table (schema-qualified). Must carry a PK/unique
          constraint on ``key_cols`` (the ON CONFLICT target).
      frame: the FULL computed emit frame for the scope (its ``columns``
          are compared and written). An EMPTY frame is a no-op — a scope
          that should now be empty is the caller's explicit purge.
      columns: the frame's target-table column list (the comparison set;
          every column the table's non-key values live in).
      key_cols: the target's PK columns (subset of ``columns``).
      scope_where_sql: the stored-side row scope this write owns, as a
          condition on the alias ``s`` (e.g. ``s.sec_type = ANY($1)``);
          ``$n`` placeholders bind ``scope_params``. Rows outside the
          scope are never touched — a frame row whose stored twin lies
          outside it is skipped, not rewritten. Unused (may be empty) in
          ``insert_only`` mode.
      scope_params: asyncpg parameters for ``scope_where_sql``.
      label: log-line noun.
      insert_only: frozen-lookback semantics — existing rows are NEVER
          rewritten; only PK rows not yet in the table are inserted
          (ON CONFLICT DO NOTHING, one statement) and nothing is deleted.
          Historical rows keep their as-of-first-computation values;
          restatements converge only via --force.
      delete_vanished: when False, scope rows with no frame counterpart
          are left in place (overwrite-only semantics — the caller
          handles coverage separately).
      tmp_name: base name of the session temp tables (unique per
          concurrent use on one connection).
      chunk_target_rows / max_replica_lag_mb / chunk_pause_s: the
          bulk-write rule's knobs for phase 2 — defaults are the right
          call (see the db-sql-write skill; never pass None).

    Returns (inserted/upserted, deleted) row counts.
    """
    t0 = time.time()
    if len(frame) == 0:
        logger.info(f"    -> diff write ({label}): empty computed frame "
              f"— nothing written")
        return 0, 0
    col_sql = ", ".join(f'"{c}"' for c in columns)
    tmp_cols = ", ".join(f't."{c}"' for c in columns)
    pk_join = " AND ".join(f's."{k}" = t."{k}"' for k in key_cols)
    pk_not_exists = " AND ".join(
        f't."{k}" = s."{k}"' for k in key_cols)
    chg_join = " AND ".join(f't."{k}" = c."{k}"' for k in key_cols)
    van_join = " AND ".join(f's."{k}" = v."{k}"' for k in key_cols)
    stored_keys = ", ".join(f's."{k}"' for k in key_cols)
    stored_cmp = ", ".join(f's."{c}"' for c in columns)
    frame_cmp = ", ".join(f't."{c}"' for c in columns)
    set_clause = ", ".join(
        f'"{c}" = EXCLUDED."{c}"' for c in columns if c not in key_cols
    )
    chg, van = f"{tmp_name}_chg", f"{tmp_name}_van"
    for tmp in (tmp_name, chg, van):
        await conn.execute(f"DROP TABLE IF EXISTS {tmp}")
    await conn.execute(
        f"CREATE TEMP TABLE {tmp_name} AS TABLE {table} WITH NO DATA"
    )
    try:
        # ---- Phase 0: the computed frame -> temp table (not WAL-logged),
        # in commit-chunk-sized slices so the COPY guard stays quiet.
        for lo in range(0, len(frame), DEFAULT_COMMIT_CHUNK_ROWS):
            await csv_copy_from_frame_async(
                conn, tmp_name,
                frame.iloc[lo:lo + DEFAULT_COMMIT_CHUNK_ROWS],
                columns=columns)
        if insert_only:
            n_ins = await conn.fetchval(f"""
                WITH ins AS (
                    INSERT INTO {table} ({col_sql})
                    SELECT {tmp_cols}
                    FROM {tmp_name} t
                    ON CONFLICT ({", ".join(key_cols)}) DO NOTHING
                    RETURNING 1
                )
                SELECT COUNT(*) FROM ins
            """)
            logger.info(
                f"    -> insert-only write ({label}): {int(n_ins):,} new "
                f"rows inserted, existing rows frozen "
                f"[{len(frame):,} computed rows, {time.time() - t0:.1f}s]")
            return int(n_ins), 0

        # ---- Phase 1: the diff, set-based and WAL-less -------------------
        # The twin lookup is on the PK alone (NOT scope-restricted): a
        # frame row whose twin sits outside the scope must be skipped
        # rather than mistaken for new and rewritten.
        params = list(scope_params or [])
        size_ph = f"${len(params) + 1}"

        def _chunk_expr(alias: str) -> str:
            """The key-ordered commit-chunk number of one diff temp
            table (the window runs on the already-filtered diff rows,
            never on the whole frame)."""
            order = ", ".join(f'{alias}."{k}"' for k in key_cols)
            return (f"((row_number() OVER (ORDER BY {order}) - 1) "
                    f"/ {size_ph}::bigint)::int AS _chunk")

        frame_keys = ", ".join(f't."{k}"' for k in key_cols)
        await conn.execute(f"""
            CREATE TEMP TABLE {chg} AS
            SELECT {frame_keys}, {_chunk_expr('t')}
            FROM {tmp_name} t
            LEFT JOIN {table} s ON {pk_join}
            WHERE (s."{key_cols[0]}" IS NULL
                   OR ({stored_cmp}) IS DISTINCT FROM ({frame_cmp}))
              AND (s."{key_cols[0]}" IS NULL OR ({scope_where_sql}))
        """, *params, chunk_target_rows)
        n_chg = int(await conn.fetchval(f"SELECT COUNT(*) FROM {chg}"))
        n_van = 0
        if delete_vanished:
            await conn.execute(f"""
                CREATE TEMP TABLE {van} AS
                SELECT {stored_keys}, {_chunk_expr('s')}
                FROM {table} s
                WHERE ({scope_where_sql})
                  AND NOT EXISTS (
                    SELECT 1 FROM {tmp_name} t WHERE {pk_not_exists})
            """, *params, chunk_target_rows)
            n_van = int(await conn.fetchval(f"SELECT COUNT(*) FROM {van}"))
        logger.info(
            f"    -> diff ({label}): {n_chg:,} new/changed + {n_van:,} "
            f"vanished of {len(frame):,} computed rows "
            f"[{time.time() - t0:.1f}s]")

        # ---- Phase 2: write only the diff, one statement + COMMIT per
        # chunk, the bulk-write throttle before each.
        n_chunks = 0
        if n_chg:
            n_chunks = max(n_chunks, int(await conn.fetchval(
                f"SELECT MAX(_chunk) FROM {chg}")) + 1)
        if n_van:
            n_chunks = max(n_chunks, int(await conn.fetchval(
                f"SELECT MAX(_chunk) FROM {van}")) + 1)
        pause_s = resolve_chunk_pause_s(n_chunks, chunk_pause_s)
        n_up = n_del = 0
        for i in range(n_chunks):
            await _throttle_between_chunks_async(
                conn, max_replica_lag_mb, pause_s)
            ctes: list[str] = []
            if n_chg:
                ctes.append(f"""
                    ins AS (
                        INSERT INTO {table} ({col_sql})
                        SELECT {tmp_cols}
                        FROM {tmp_name} t JOIN {chg} c ON {chg_join}
                        WHERE c._chunk = $1
                        ON CONFLICT ({", ".join(key_cols)})
                        DO UPDATE SET {set_clause}
                        RETURNING 1
                    )""")
            if n_van:
                ctes.append(f"""
                    del AS (
                        DELETE FROM {table} s USING {van} v
                        WHERE v._chunk = $1 AND {van_join}
                        RETURNING 1
                    )""")
            counts = ", ".join(
                f"(SELECT COUNT(*) FROM {name})"
                for name in (("ins",) if n_chg else ())
                + (("del",) if n_van else ()))
            row = await conn.fetchrow(
                f"WITH {','.join(ctes)} SELECT {counts}", i)
            up = int(row[0]) if n_chg else 0
            dl = int(row[-1]) if n_van else 0
            n_up += up
            n_del += dl
            if n_chunks > 1:
                logger.info(f"      {label} diff chunk {i + 1}/{n_chunks}: "
                      f"upsert {up:,}, delete {dl:,} (cumulative "
                      f"{n_up:,}/{n_del:,})")
        logger.info(
            f"    -> diff write ({label}): {n_up:,} upserted "
            f"(new+changed), {n_del:,} vanished deleted "
            f"[{len(frame):,} computed rows, {n_chunks} chunk(s), "
            f"{time.time() - t0:.1f}s]")
        return n_up, n_del
    finally:
        for tmp in (chg, van, tmp_name):
            await conn.execute(f"DROP TABLE IF EXISTS {tmp}")


def _group_rows_by_date(rows: list[dict]) -> list[tuple]:
    """Group a list of row dicts by their ``date`` key.

    Delegates to the db_commons key grouping (the shared bulk-write
    chunking rule): returns (date, rows_for_date) pairs sorted by date.
    """
    return _group_rows_by_key(rows, "date")


async def _upsert_chunk_sequential(
    conn, table_name, chunk, key_columns, batch_size,
    chunk_idx, n_chunks, label, total_counter,
    *, max_replica_lag_mb: float | None = None,
    chunk_pause_s: float | None = None,
) -> int:
    """Upsert one chunk using the shared connection (sequential).

    Uses copy_or_upsert_split_async: splits at MAX(date) boundary so
    new-date rows use COPY (fast path) and gap/history rows use upsert.
    The between-chunk throttle (cool-down pause + replica-lag wait) is
    applied INSIDE the split, before each of its commit chunks.
    """
    n_copied, n_upserted = await copy_or_upsert_split_async(
        conn, table_name, chunk, key_columns,
        max_replica_lag_mb=max_replica_lag_mb,
        chunk_pause_s=chunk_pause_s,
    )
    n = n_copied + n_upserted
    total_counter[0] += n
    prefix = f"      {label} " if label else "      "
    via = "COPY" if n_copied > 0 and n_upserted == 0 else \
          f"COPY+upsert ({n_copied}+{n_upserted})" if n_copied > 0 else \
          "upsert"
    logger.info(f"{prefix}chunk {chunk_idx}/{n_chunks}: inserted {n:,} rows "
          f"via {via} (cumulative {total_counter[0]:,})")
    return n


async def _upsert_chunk_parallel(
    pool, table_name, chunk, key_columns, batch_size,
    chunk_idx, n_chunks, label, total_counter, lock,
    *, max_replica_lag_mb: float | None = None,
    chunk_pause_s: float | None = None,
) -> int:
    """Upsert one chunk using a connection borrowed from the pool.

    Uses copy_or_upsert_split_async for the COPY-fast-path optimization;
    the between-chunk throttle runs inside the split.
    """
    async with pool.acquire() as conn:
        n_copied, n_upserted = await copy_or_upsert_split_async(
            conn, table_name, chunk, key_columns,
            max_replica_lag_mb=max_replica_lag_mb,
            chunk_pause_s=chunk_pause_s,
        )
        n = n_copied + n_upserted
    async with lock:
        total_counter[0] += n
        so_far = total_counter[0]
    prefix = f"      {label} " if label else "      "
    via = "COPY" if n_copied > 0 and n_upserted == 0 else \
          f"COPY+upsert ({n_copied}+{n_upserted})" if n_copied > 0 else \
          "upsert"
    logger.info(f"{prefix}chunk {chunk_idx}/{n_chunks} done: inserted {n:,} rows "
          f"via {via} (cumulative {so_far:,})")
    return n


async def batched_upsert_by_date(
    conn,
    table_name: str,
    rows: list[dict],
    key_columns: list[str],
    *,
    chunk_target_rows: int = DEFAULT_CHUNK_TARGET_ROWS,
    batch_size: int = 1000,
    label: str = "",
    pool=None,
    max_concurrent: int = DEFAULT_MAX_CONCURRENT,
    max_replica_lag_mb: float | None = DEFAULT_MAX_REPLICA_LAG_MB,
    chunk_pause_s: float | None = DEFAULT_CHUNK_PAUSE_S,
) -> int:
    """Upsert rows in date-bounded chunks to bound memory.

    Args:
        conn: asyncpg connection. Used when ``pool`` is None (sequential
            mode). When ``pool`` is provided, ``conn`` is only used for
            the (rare) case where the pool is exhausted — but in
            practice parallel mode does not touch ``conn``.
        table_name: target table (schema-qualified, e.g.
            "analysis.mov_ave_spreads_detail").
        rows: list of row dicts.
        key_columns: PK columns for ON CONFLICT.
        chunk_target_rows: flush a chunk when it reaches this many rows.
        batch_size: asyncpg executemany batch size (passed to
            ``bulk_upsert_async``).
        label: optional label for progress messages (e.g. "detail" or
            "peaks_and_floors").
        pool: optional asyncpg connection pool. When supplied, chunks
            run in parallel (bounded by ``max_concurrent``). When None,
            chunks run sequentially on ``conn``.
        max_concurrent: maximum parallel chunk tasks (only used when
            ``pool`` is provided). Each task acquires a connection from
            the pool, so this MUST be ≤ the pool's ``max_size``.
        max_replica_lag_mb: pause before each chunk while a streaming
            standby's replay lag exceeds this (default 4096 MB; None
            disables the lag wait). Each chunk is its own COMMIT, so the
            replica (and the slot's retained-WAL bound) advances between
            chunks while the primary keeps receiving data.
        chunk_pause_s: fixed cool-down seconds before every chunk
            (default DEFAULT_CHUNK_PAUSE_S, 0.5s — a light gap between
            sustained write bursts; None disables).

    Returns:
        Total rows upserted.

    PK cardinality safety: chunks are grouped by date and the detail
    table's PK includes date, so two chunks can never conflict on a PK.
    Parallel upsert is therefore equivalent to sequential upsert for
    the final table state.
    """
    if not rows:
        return 0
    date_groups = _group_rows_by_date(rows)
    n_dates = len(date_groups)

    chunks = _build_chunks(date_groups, chunk_target_rows)
    n_chunks = len(chunks)

    # Shared mutable counter for cumulative progress logging.
    total_counter = [0]
    prefix = f"      {label} " if label else "      "

    if pool is None or max_concurrent <= 1 or n_chunks <= 1:
        # ---- Sequential mode (backward-compatible) ----
        for i, chunk in enumerate(chunks, start=1):
            await _upsert_chunk_sequential(
                conn, table_name, chunk, key_columns, batch_size,
                i, n_chunks, label, total_counter,
                max_replica_lag_mb=max_replica_lag_mb,
                chunk_pause_s=chunk_pause_s,
            )
        return total_counter[0]

    # ---- Parallel mode (pool required) ----
    # Cap concurrency by the number of chunks (no point scheduling more
    # tasks than chunks) and by the pool's max_size (can't acquire more
    # connections than the pool holds).
    pool_max = getattr(pool, "_maxsize", max_concurrent)
    concurrency = max(1, min(max_concurrent, n_chunks, pool_max))
    sem = asyncio.Semaphore(concurrency)
    lock = asyncio.Lock()

    logger.info(f"{prefix}parallel mode: {n_chunks} chunks, "
          f"{concurrency} concurrent (pool max_size={pool_max})")

    async def _task(chunk_idx, chunk):
        async with sem:
            return await _upsert_chunk_parallel(
                pool, table_name, chunk, key_columns, batch_size,
                chunk_idx, n_chunks, label, total_counter, lock,
                max_replica_lag_mb=max_replica_lag_mb,
                chunk_pause_s=chunk_pause_s,
            )

    tasks = [
        _task(i, chunk) for i, chunk in enumerate(chunks, start=1)
    ]
    results = await asyncio.gather(*tasks)
    return sum(results)


# ============================================================================
#  batched_copy_by_date — parallel COPY for force-mode (truncated-table) loads
# ============================================================================

async def _copy_chunk_sequential(
    conn, table_name, chunk, chunk_idx, n_chunks, label, total_counter,
    *, max_replica_lag_mb: float | None = None,
    chunk_pause_s: float | None = None,
) -> int:
    """COPY one chunk using the shared connection (sequential)."""
    await _throttle_between_chunks_async(conn, max_replica_lag_mb, chunk_pause_s)
    n = await copy_insert_async(conn, table_name, chunk)
    total_counter[0] += n
    prefix = f"      {label} " if label else "      "
    logger.info(f"{prefix}chunk {chunk_idx}/{n_chunks}: COPY {n:,} rows "
          f"(cumulative {total_counter[0]:,})")
    return n


async def _copy_chunk_parallel(
    pool, table_name, chunk, chunk_idx, n_chunks, label, total_counter, lock,
    *, max_replica_lag_mb: float | None = None,
    chunk_pause_s: float | None = None,
) -> int:
    """COPY one chunk using a connection borrowed from the pool.

    Each parallel task runs in its own transaction (inside
    ``copy_insert_async``). The pool guarantees connection isolation.
    """
    async with pool.acquire() as conn:
        await _throttle_between_chunks_async(
            conn, max_replica_lag_mb, chunk_pause_s)
        n = await copy_insert_async(conn, table_name, chunk)
    async with lock:
        total_counter[0] += n
        so_far = total_counter[0]
    prefix = f"      {label} " if label else "      "
    logger.info(f"{prefix}chunk {chunk_idx}/{n_chunks} done: COPY {n:,} rows "
          f"(cumulative {so_far:,})")
    return n


async def batched_copy_by_date(
    conn,
    table_name: str,
    rows: list[dict],
    *,
    chunk_target_rows: int = DEFAULT_CHUNK_TARGET_ROWS,
    label: str = "",
    pool=None,
    max_concurrent: int = DEFAULT_MAX_CONCURRENT,
    max_replica_lag_mb: float | None = DEFAULT_MAX_REPLICA_LAG_MB,
    chunk_pause_s: float | None = DEFAULT_CHUNK_PAUSE_S,
) -> int:
    """Bulk-insert rows via PostgreSQL COPY, chunked by date.

    Sibling of :func:`batched_upsert_by_date` for the **force-mode /
    truncated-table** path. Uses :func:`copy_insert_async` (asyncpg
    ``copy_records_to_table``) per chunk instead of
    ``INSERT ... ON CONFLICT``. On multi-million-row loads COPY is
    typically 5-10× faster than ``executemany`` upsert because it
    bypasses per-row conflict arbitration, extended-query parsing, and
    writes WAL in bulk.

    SAFE ONLY when the target table has been TRUNCATEd (or is otherwise
    guaranteed conflict-free) before this call. COPY has no
    ``ON CONFLICT`` handling — a PK violation on ANY row aborts the whole
    chunk's transaction. The caller is responsible for truncating first
    (force mode does this). For incremental upsert into a non-empty
    table, use :func:`batched_upsert_by_date` instead.

    Parallel safety: identical to ``batched_upsert_by_date``. Chunks are
    grouped by ``date`` and the detail table's PK includes date, so two
    chunks never share a date → no PK conflict even when chunks run
    concurrently on separate connections into the same (truncated) table.

    Args:
        conn: asyncpg connection. Used when ``pool`` is None (sequential).
            When ``pool`` is provided, ``conn`` is not used.
        table_name: target table (schema-qualified, e.g.
            "analysis.mov_ave_spreads_detail").
        rows: list of row dicts (same shape as ``batched_upsert_by_date``).
        chunk_target_rows: flush a chunk when it reaches this many rows.
        label: optional label for progress messages (e.g. "detail" or
            "mov_ave_rsi").
        pool: optional asyncpg connection pool. When supplied, chunks run
            in parallel (bounded by ``max_concurrent``).
        max_concurrent: maximum parallel chunk tasks (only used when
            ``pool`` is provided). MUST be ≤ the pool's ``max_size``.
        max_replica_lag_mb: pause before each chunk while a streaming
            standby's replay lag exceeds this (default 4096 MB; None
            disables the lag wait).
        chunk_pause_s: fixed cool-down seconds before every chunk
            (default DEFAULT_CHUNK_PAUSE_S, 0.5s; None disables).

    Returns:
        Total rows COPY-inserted.
    """
    if not rows:
        return 0
    date_groups = _group_rows_by_date(rows)
    chunks = _build_chunks(date_groups, chunk_target_rows)
    n_chunks = len(chunks)

    total_counter = [0]
    prefix = f"      {label} " if label else "      "

    if pool is None or max_concurrent <= 1 or n_chunks <= 1:
        # ---- Sequential mode ----
        for i, chunk in enumerate(chunks, start=1):
            await _copy_chunk_sequential(
                conn, table_name, chunk, i, n_chunks, label, total_counter,
                max_replica_lag_mb=max_replica_lag_mb,
                chunk_pause_s=chunk_pause_s,
            )
        return total_counter[0]

    # ---- Parallel mode (pool required) ----
    pool_max = getattr(pool, "_maxsize", max_concurrent)
    concurrency = max(1, min(max_concurrent, n_chunks, pool_max))
    sem = asyncio.Semaphore(concurrency)
    lock = asyncio.Lock()

    logger.info(f"{prefix}parallel COPY: {n_chunks} chunks, "
          f"{concurrency} concurrent (pool max_size={pool_max})")

    async def _task(chunk_idx, chunk):
        async with sem:
            return await _copy_chunk_parallel(
                pool, table_name, chunk, chunk_idx, n_chunks,
                label, total_counter, lock,
                max_replica_lag_mb=max_replica_lag_mb,
                chunk_pause_s=chunk_pause_s,
            )

    tasks = [_task(i, chunk) for i, chunk in enumerate(chunks, start=1)]
    results = await asyncio.gather(*tasks)
    return sum(results)


# ============================================================================
#  build_and_insert_chunked — memory-bounded build + insert for huge universes
# ============================================================================
#
#  batched_upsert_by_date / batched_copy_by_date expect the FULL list of row
#  dicts to be materialized upfront. That list is the dominant memory cost:
#  sanitize_for_db_insert converts each numeric column to object dtype
#  (~4x float64 footprint) and to_dict(orient="records") creates one Python
#  dict per row (a 45-key dict is ~1.6 KB; 6.7M stock rows ≈ 10+ GB of
#  dicts alone). On large universes (stock: 6.7M rows) this OOMs even with
#  22 GB RAM.
#
#  build_and_insert_chunked splits the source DataFrame into date-bounded
#  sub-frames (~chunk_target_rows each), calls the caller-supplied build_fn
#  (which assembles + sanitizes into row dicts) PER sub-frame, and inserts
#  each chunk immediately. Peak memory is bounded to one chunk's dicts
#  (~100K rows ≈ 160 MB) instead of the full universe.
#
#  Date boundaries are respected (a single date is never split across
#  chunks) so the (sec_type, code, date) PK invariant is preserved — two
#  chunks never share a date.
#
#  The build_fn receives the full peaks_and_floors context (via closure)
#  so the nearest-preceding-extreme asof mapping picks up ALL extremes,
#  not just the chunk's dates.
# ============================================================================


def group_df_by_date_chunks(
    df, chunk_target_rows: int = DEFAULT_CHUNK_TARGET_ROWS
) -> list:
    """Split a DataFrame into date-bounded sub-frames of ~chunk_target_rows.

    Date boundaries are always respected — a single date's rows are never
    split across sub-frames. Returns a list of sub-DataFrames (views /
    boolean-indexed slices of ``df``), sorted by date ascending.

    Used by build_and_insert_chunked to bound peak memory: each sub-frame
    is built + sanitized + inserted independently, so the full dict list
    is never materialized at once.
    """
    if df.empty:
        return []
    # Per-date row counts, sorted by date ascending. The sizes Series and
    # its index are unwrapped to RAW host arrays ONCE (B-A1): iterating
    # ``.items()`` on the proxy Series and per-chunk ``isin()`` calls with
    # proxy Timestamps each fall back under cudf.pandas (~1 fallback per
    # chunk; ~70 chunks per stock-scale insert). Slices of the host
    # datetime64 array are cast to ns — cudf isin() does not support the
    # ``us`` unit and falls back with "Unsupported dtype datetime64[us]".
    date_sizes = df.groupby("date", sort=True).size()
    dates_host = host_array(date_sizes.index.to_numpy())
    sizes_host = host_array(date_sizes.to_numpy())
    # Chunk bounds as (lo, hi) index ranges into the sorted dates array —
    # a single date is never split across chunks.
    bounds: list = []
    start = 0
    current_rows = 0
    for i in range(dates_host.size):
        if start < i and current_rows + sizes_host[i] > chunk_target_rows:
            bounds.append((start, i))
            start = i
            current_rows = sizes_host[i]
        else:
            current_rows += sizes_host[i]
    if start < dates_host.size:
        bounds.append((start, dates_host.size))
    # Materialize sub-frames via isin() on a datetime64[ns] slice —
    # hits the GPU hash join (no fallback).
    return [
        df[df["date"].isin(dates_host[lo:hi].astype("datetime64[ns]"))]
        for lo, hi in bounds
    ]


async def _filter_per_sec_type_chunk(conn, table_name, rows, sec_types):
    """Per-sec_type skip-filter for a single chunk's rows.

    Splits ``rows`` by sec_type and drops dates already present in the
    target table, scoped per-sec_type so a date populated for one
    sec_type doesn't mask the same date being missing for another.
    In force mode the table is truncated so this is a no-op (returns
    all rows); kept as a safety net for incremental edge cases.
    """
    if not rows:
        return []
    by_st: dict = {}
    for r in rows:
        by_st.setdefault(r.get("sec_type"), []).append(r)
    out: list = []
    for st, group in by_st.items():
        if st not in sec_types:
            out.extend(group)
            continue
        filtered = await filter_rows_to_missing_dates_async(
            conn, table_name, group, sec_type=st,
        )
        out.extend(filtered)
    return out


async def build_and_insert_chunked(
    conn,
    pool,
    df,
    build_fn,
    *,
    table_name: str,
    key_columns: list[str],
    force: bool,
    sec_types,
    chunk_target_rows: int = DEFAULT_CHUNK_TARGET_ROWS,
    max_concurrent: int = DEFAULT_MAX_CONCURRENT,
    label: str = "",
    max_replica_lag_mb: float | None = DEFAULT_MAX_REPLICA_LAG_MB,
    chunk_pause_s: float | None = DEFAULT_CHUNK_PAUSE_S,
):
    """Build row dicts per date-chunk and insert each chunk immediately.

    Bounds peak memory by never materializing the full dict list — each
    date-chunk is built (via ``build_fn``), skip-filtered, and inserted
    before the next chunk is built.

    Insert strategy: COPY is used in BOTH force and incremental modes.
    In incremental mode the per-sec_type skip-filter (called below)
    removes every date that already has rows in the target table, so the
    remaining rows are guaranteed conflict-free — COPY bypasses the
    per-row ON CONFLICT arbiter check and is typically 5-10× faster than
    ``INSERT ... ON CONFLICT`` on multi-million-row loads.

    Parallelism (producer-consumer):
      - The build loop (build_fn) is CPU/GPU-bound (pandas merge, sanitize)
        and runs sequentially — it cannot be parallelized.
      - COPY is I/O-bound (network + WAL flush) and CAN run in parallel
        across pool connections.
      - This function overlaps the two: while chunk N's COPY runs on a
        pool connection, the build loop builds chunk N+1 on the CPU. A
        semaphore bounds how many chunks can be in-flight, bounding peak
        memory to ``max_concurrent`` chunks' dicts (~160 MB each).
      - Chunks are date-bounded and the target table PK includes date, so
        two chunks never share a date → no PK conflict even when COPYs
        run concurrently into the same table.

    Args:
        conn: asyncpg connection (used for skip-filter; used for COPY
            when ``pool`` is None or ``max_concurrent <= 1``).
        pool: connection pool for parallel COPY. When None or when
            ``max_concurrent <= 1``, COPY runs sequentially on ``conn``.
        df: source DataFrame (already filtered to target dates by the
            caller). Must have a ``date`` column and a ``sec_type`` column.
        build_fn: callable(sub_df) -> list[dict]. Assembles + sanitizes
            one chunk's rows. For mov_ave_rsi it is ``sanitize_rsi_rows``.
        table_name: target table (schema-qualified).
        key_columns: PK columns (used by the skip-filter; COPY itself
            doesn't need them).
        force: when True, table is pre-truncated (skip-filter is a no-op).
        sec_types: iterable of sec_type values for the per-sec_type
            skip-filter.
        chunk_target_rows: target rows per date-chunk (date boundaries
            respected).
        max_concurrent: maximum parallel COPY tasks. Each acquires one
            pool connection. MUST be ≤ the pool's ``max_size``.
        label: progress-message prefix.
        max_replica_lag_mb: pause before each chunk COPY while a streaming
            standby's replay lag exceeds this (default 4096 MB; None
            disables the lag wait).
        chunk_pause_s: fixed cool-down seconds before every chunk COPY
            (default DEFAULT_CHUNK_PAUSE_S, 0.5s; None disables).

    Returns:
        Total rows inserted.
    """
    if df.empty:
        return 0
    sub_frames = group_df_by_date_chunks(df, chunk_target_rows)
    n_chunks = len(sub_frames)
    prefix = f"      {label} " if label else "      "

    sec_types_set = set(sec_types)

    # Decide parallel vs sequential. Parallel requires a pool, >1 chunk,
    # and >1 max_concurrent. Otherwise sequential on conn is simpler and
    # avoids pool-acquire overhead for tiny loads.
    use_parallel = (
        pool is not None
        and max_concurrent > 1
        and n_chunks > 1
    )

    if use_parallel:
        pool_max = getattr(pool, "_maxsize", max_concurrent)
        concurrency = max(1, min(max_concurrent, n_chunks, pool_max))
        logger.info(f"{prefix}build+insert: {n_chunks} date-chunks "
              f"(~{chunk_target_rows:,} rows/chunk), parallel COPY "
              f"({concurrency} concurrent, pool max_size={pool_max})")
        return await _build_and_insert_parallel(
            conn, pool, sub_frames, build_fn, table_name,
            sec_types_set, concurrency, n_chunks, prefix, force,
            max_replica_lag_mb=max_replica_lag_mb,
            chunk_pause_s=chunk_pause_s,
        )
    else:
        logger.info(f"{prefix}build+insert: {n_chunks} date-chunks "
              f"(~{chunk_target_rows:,} rows/chunk), sequential (COPY)")
        return await _build_and_insert_sequential(
            conn, sub_frames, build_fn, table_name,
            sec_types_set, n_chunks, prefix, force,
            max_replica_lag_mb=max_replica_lag_mb,
            chunk_pause_s=chunk_pause_s,
        )


async def _build_and_insert_sequential(
    conn, sub_frames, build_fn, table_name,
    sec_types_set, n_chunks, prefix, force,
    *, max_replica_lag_mb: float | None = None,
    chunk_pause_s: float | None = None,
):
    """Sequential build + COPY on a single connection."""
    total = 0
    for i, sub in enumerate(sub_frames, start=1):
        rows = build_fn(sub)
        if not rows:
            continue
        # In force mode the table was just truncated — the per-sec_type
        # missing-date filter is a guaranteed no-op AND its
        # ``SELECT DISTINCT date`` scan would re-read every row inserted
        # so far (O(chunks²) serial DB work). Skip it entirely.
        if not force:
            rows = await _filter_per_sec_type_chunk(
                conn, table_name, rows, sec_types_set,
            )
        if not rows:
            continue
        await _throttle_between_chunks_async(conn, max_replica_lag_mb, chunk_pause_s)
        n = await copy_insert_async(conn, table_name, rows)
        total += n
        logger.info(f"{prefix}chunk {i}/{n_chunks}: COPY {n:,} rows "
              f"(cumulative {total:,})")
    return total


async def _build_and_insert_parallel(
    conn, pool, sub_frames, build_fn, table_name,
    sec_types_set, concurrency, n_chunks, prefix, force,
    *, max_replica_lag_mb: float | None = None,
    chunk_pause_s: float | None = None,
):
    """Parallel build + COPY: build sequentially, COPY in parallel.

    The build loop (CPU/GPU-bound) runs sequentially — each chunk's dicts
    are built via ``build_fn`` and skip-filtered on ``conn`` before being
    submitted to a parallel COPY worker. The COPY (I/O-bound) runs on a
    pool connection, overlapping with the next chunk's build.

    A semaphore bounds how many chunks can be in-flight (built but not
    yet COPY'd), bounding peak memory to ``concurrency`` chunks' dicts.
    """
    sem = asyncio.Semaphore(concurrency)
    lock = asyncio.Lock()
    total_counter = [0]
    copy_tasks: list = []

    async def _copy_worker(chunk_idx, rows):
        async with sem:
            async with pool.acquire() as pool_conn:
                await _throttle_between_chunks_async(
                    pool_conn, max_replica_lag_mb, chunk_pause_s)
                n = await copy_insert_async(pool_conn, table_name, rows)
            async with lock:
                total_counter[0] += n
                so_far = total_counter[0]
            logger.info(f"{prefix}chunk {chunk_idx}/{n_chunks}: COPY {n:,} rows "
                  f"(cumulative {so_far:,})")
            return n

    for i, sub in enumerate(sub_frames, start=1):
        # Build sequentially (CPU/GPU-bound — cannot parallelize).
        rows = build_fn(sub)
        if not rows:
            continue
        # Skip-filter on main conn (fast single SQL per sec_type). In
        # force mode the table was just truncated — skip it (its
        # ``SELECT DISTINCT date`` scan re-reads every row inserted so
        # far, O(chunks²) serial DB work while COPY workers idle).
        if not force:
            rows = await _filter_per_sec_type_chunk(
                conn, table_name, rows, sec_types_set,
            )
        if not rows:
            continue
        # Submit to a parallel COPY worker. The semaphore blocks if too
        # many chunks are already in-flight, bounding peak memory.
        task = asyncio.create_task(_copy_worker(i, rows))
        copy_tasks.append(task)

    results = await asyncio.gather(*copy_tasks)
    return sum(results)


# ============================================================================
#  build_and_insert_chunked_df — DataFrame build + CSV COPY insert
# ============================================================================
#
#  DataFrame-flavored sibling of build_and_insert_chunked: ``build_fn``
#  returns a (long-format) DataFrame instead of row dicts and the insert
#  goes through ``csv_copy_from_frame_async`` (COPY ... FORMAT csv) instead
#  of per-value binary record encoding. This removes the two dominant
#  client-side costs of the dict path:
#    - per-row dict construction (to_dict / dict-of-None sweeps)
#    - asyncpg's per-value Python binary encoding (~6s per 100k x 81-col
#      chunk; the same rows COPY from CSV text in ~0.5s)
#
#  The wide→long melt multiplies rows (e.g. x7 periods for the OHLC
#  table), so the default chunk is smaller (wide rows) and the in-flight
#  concurrency is capped lower — each in-flight chunk holds its long
#  frame PLUS its rendered CSV bytes (~100 MB+ at stock scale).
# ============================================================================

# Wide rows per date-chunk for the df path (before any melt). With a x7
# melt (OHLC) that is ~175k long rows ≈ ~110 MB of CSV bytes per chunk.
DEFAULT_DF_CHUNK_TARGET_ROWS = 25_000

# Cap on parallel CSV-copy chunks: each holds frame + CSV bytes in
# memory while streaming.
DEFAULT_DF_MAX_CONCURRENT = 4


async def _filter_frame_per_sec_type_chunk(conn, table_name, long_df, sec_types_set):
    """Per-sec_type skip-filter for a single chunk's long DataFrame.

    Splits ``long_df`` by sec_type and drops dates already present in the
    target table (scoped per-sec_type). In force mode the table was just
    truncated, so this is a no-op (kept as a safety net). An empty
    ``sec_types_set`` (single-code mode) keeps every row.
    """
    if long_df is None or len(long_df) == 0 or not sec_types_set:
        return long_df
    parts = []
    for st, group in long_df.groupby("sec_type", sort=False):
        if st not in sec_types_set:
            parts.append(group)
            continue
        filtered = await filter_frame_to_missing_dates_async(
            conn, table_name, group, sec_type=st,
        )
        if filtered is not None and len(filtered):
            parts.append(filtered)
    if not parts:
        return long_df.iloc[0:0]
    import pandas as pd

    return pd.concat(parts, ignore_index=True)


async def build_and_insert_chunked_df(
    conn,
    pool,
    df,
    build_fn,
    *,
    table_name: str,
    force: bool,
    sec_types,
    chunk_target_rows: int = DEFAULT_DF_CHUNK_TARGET_ROWS,
    max_concurrent: int = DEFAULT_DF_MAX_CONCURRENT,
    label: str = "",
    max_replica_lag_mb: float | None = DEFAULT_MAX_REPLICA_LAG_MB,
    chunk_pause_s: float | None = DEFAULT_CHUNK_PAUSE_S,
) -> int:
    """Build a long-format DataFrame per date-chunk and CSV-COPY it.

    Same memory-bounding producer-consumer shape as
    :func:`build_and_insert_chunked` (date-bounded chunks, build
    sequentially on the caller's loop, COPY in parallel across pool
    connections) but:
      - ``build_fn(sub_df)`` returns a DataFrame (e.g. the wide→long
        melt) — no per-row dicts;
      - chunks are inserted via ``csv_copy_from_frame_async`` — vectorized
        client encoding, 10x+ less CPU than binary record assembly;
      - a smaller default chunk (25k wide rows) and a lower concurrency
        cap (4) bound the per-chunk frame + CSV-bytes memory after the
        wide→long melt multiplies the rows.

    Args:
        conn: asyncpg connection (skip-filter; COPY when sequential).
        pool: asyncpg pool for parallel COPY (None → sequential).
        df: wide source DataFrame (``date`` + ``sec_type`` columns).
        build_fn: callable(sub_df) -> DataFrame.
        table_name: target table (schema-qualified).
        force: when True the table is pre-truncated (skip-filter no-op).
        sec_types: sec_type values for the per-sec_type skip-filter;
            empty → keep every row (single-code mode).
        chunk_target_rows: wide rows per date-chunk.
        max_concurrent: parallel COPY tasks (capped by pool max_size).
        label: progress-message prefix.
        max_replica_lag_mb: pause before each chunk COPY while a streaming
            standby's replay lag exceeds this (default 4096 MB; None
            disables the lag wait).
        chunk_pause_s: fixed cool-down seconds before every chunk COPY
            (default DEFAULT_CHUNK_PAUSE_S, 0.5s; None disables).

    Returns:
        Total rows inserted (long rows).
    """
    if df is None or len(df) == 0:
        return 0
    sub_frames = group_df_by_date_chunks(df, chunk_target_rows)
    n_chunks = len(sub_frames)
    prefix = f"      {label} " if label else "      "

    sec_types_set = set(sec_types)
    use_parallel = pool is not None and max_concurrent > 1 and n_chunks > 1

    total = 0
    if use_parallel:
        pool_max = getattr(pool, "_maxsize", max_concurrent)
        concurrency = max(1, min(max_concurrent, n_chunks, pool_max))
        logger.info(f"{prefix}build+insert (df): {n_chunks} date-chunks "
              f"(~{chunk_target_rows:,} wide rows/chunk), parallel CSV COPY "
              f"({concurrency} concurrent, pool max_size={pool_max})")
        sem = asyncio.Semaphore(concurrency)
        lock = asyncio.Lock()
        total_counter = [0]
        copy_tasks: list = []

        async def _copy_worker(chunk_idx, long_df):
            async with sem:
                async with pool.acquire() as pool_conn:
                    await _throttle_between_chunks_async(
                        pool_conn, max_replica_lag_mb, chunk_pause_s)
                    n = await csv_copy_from_frame_async(
                        pool_conn, table_name, long_df,
                    )
                async with lock:
                    total_counter[0] += n
                    so_far = total_counter[0]
                logger.info(f"{prefix}chunk {chunk_idx}/{n_chunks}: COPY "
                      f"{n:,} rows (cumulative {so_far:,})")
                return n

        for i, sub in enumerate(sub_frames, start=1):
            long_df = build_fn(sub)
            if long_df is None or len(long_df) == 0:
                continue
            # Force mode: table pre-truncated — the per-sec_type missing-
            # date filter is a guaranteed no-op and its ``SELECT DISTINCT
            # date`` scan re-reads every row inserted so far (O(chunks²)
            # serial DB work while COPY workers idle). Skip it entirely.
            if not force:
                long_df = await _filter_frame_per_sec_type_chunk(
                    conn, table_name, long_df, sec_types_set,
                )
            if long_df is None or len(long_df) == 0:
                continue
            task = asyncio.create_task(_copy_worker(i, long_df))
            copy_tasks.append(task)

        results = await asyncio.gather(*copy_tasks)
        total = sum(results)
    else:
        logger.info(f"{prefix}build+insert (df): {n_chunks} date-chunks "
              f"(~{chunk_target_rows:,} wide rows/chunk), sequential "
              f"(CSV COPY)")
        for i, sub in enumerate(sub_frames, start=1):
            long_df = build_fn(sub)
            if long_df is None or len(long_df) == 0:
                continue
            # Force mode: table pre-truncated — skip the no-op filter
            # (same O(chunks²) scan reasoning as the parallel branch).
            if not force:
                long_df = await _filter_frame_per_sec_type_chunk(
                    conn, table_name, long_df, sec_types_set,
                )
            if long_df is None or len(long_df) == 0:
                continue
            await _throttle_between_chunks_async(
                conn, max_replica_lag_mb, chunk_pause_s)
            n = await csv_copy_from_frame_async(conn, table_name, long_df)
            total += n
            logger.info(f"{prefix}chunk {i}/{n_chunks}: COPY {n:,} rows "
                  f"(cumulative {total:,})")
    return total
