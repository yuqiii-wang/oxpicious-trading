"""
_router.py - Read/write routing between primary and replica with connection pooling.

Primary (SUPABASE_HOST:SUPABASE_PORT) handles all writes; the replica
(SUPABASE_REPLICA_HOST:SUPABASE_REPLICA_PORT) handles read-only SELECTs.
Each database instance has its own lazily-initialized connection pool
so connections are reused across queries instead of created/destroyed.

Read routing is LAG-GATED (the Python twin of the data_viz API's
routeRead, data_viz/api/services/infra/db.service.ts): every replica
decision consults a TTL-cached probe of the replica's WAL byte backlog
(received-but-not-replayed). At or under REPLICA_MAX_LAG_BYTES the
replica serves; above it, on probe error/timeout, or with no replica
configured, reads ride the primary for the probe window. A replica
error whose SQLSTATE means "can't serve right now" (recovery conflict,
cancel, shutdown, connection loss) retries ONCE on the primary. The
byte backlog is the only idle-safe lag measure — the wall-clock age of
pg_last_xact_replay_timestamp() is banned (database/REPLICA_SYNC.md).

Provides:
  - is_read_query()   - classify a SQL statement as read or write
  - route_query()     - return "replica" or "primary" for a SQL statement
  - read_target()     - sync lag-gated read decision (ReadRoute)
  - read_target_async() - async lag-gated read decision (ReadRoute)
  - read_pool_async() - the routed read pool (replica or primary by gate)
  - execute()         - sync: run SQL on the routed pool (lag-gated reads)
  - execute_async()   - async: run SQL on the routed pool (lag-gated reads)
  - get_routed_connection()      - sync context manager for multi-query use
  - get_routed_connection_async() - async context manager for multi-query use
  - get_routed_connection_scoped_async() - one short-lived routed connection,
                        for sync faces that run each call on a temporary loop
  - close_pools()     - graceful shutdown of all pools
  - get_pool_stats()  - return current pool state

Thread-safety: the module-level pool singletons use lazy initialization
protected by a threading.Lock so concurrent callers from multiple threads
do not race on pool creation. The lag-probe cache is a single holder —
a rare concurrent double-probe is benign (both write the same answer).
"""
from __future__ import annotations

import asyncio
import os
import re
import threading
import time
from contextlib import asynccontextmanager, contextmanager
from typing import Any, AsyncIterator, Iterator, NamedTuple

import psycopg
import psycopg_pool

from ._connections import (
    get_db_connection,
    get_db_connection_async,
    get_db_pool_async,
    get_read_db_connection,
    get_read_db_connection_async,
    get_read_db_pool_async,
)
from ._helpers import _get_conn_params, _get_replica_conn_params

import logging
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
#  Module-level pool singletons (lazily initialized)
# ---------------------------------------------------------------------------

_sync_primary_pool: psycopg_pool.ConnectionPool | None = None
_sync_replica_pool: psycopg_pool.ConnectionPool | None = None
_async_primary_pool: Any = None  # asyncpg.pool.Pool
_async_replica_pool: Any = None  # asyncpg.pool.Pool
_pool_lock = threading.Lock()


def _build_conninfo(params: dict) -> str:
    """Build a libpq connection string from a params dict."""
    return (
        f"host={params['host']} "
        f"port={params['port']} "
        f"dbname={params['database']} "
        f"user={params['user']} "
        f"password={params['password']} "
        f"connect_timeout=10"
    )


def _configure_replica(conn: psycopg.Connection) -> None:
    """Set a replica pool connection to read-only (psycopg_pool callback).

    psycopg_pool creates connections with autocommit=False by default,
    so we force autocommit before running the SET command.  The SET
    itself must not leave the connection in a transaction state or the
    pool will discard it as broken.
    """
    conn.autocommit = True
    conn.execute("SET default_transaction_read_only = on")


def _configure_primary(conn: psycopg.Connection) -> None:
    """Set up a primary pool connection (psycopg_pool callback).

    Ensures autocommit mode matches the existing get_db_connection()
    behaviour so callers that rely on implicit autocommit (single
    statements auto-committing) continue to work.
    """
    conn.autocommit = True


def _get_sync_pool(primary: bool = False) -> psycopg_pool.ConnectionPool:
    """Return the sync connection pool for the given database instance.

    Creates the pool lazily on first call.  Thread-safe via ``_pool_lock``.

    Args:
        primary: if True, return the primary (write) pool; otherwise
                 the replica (read) pool.

    Returns:
        psycopg_pool.ConnectionPool
    """
    global _sync_primary_pool, _sync_replica_pool
    pool = _sync_primary_pool if primary else _sync_replica_pool
    if pool is not None:
        return pool

    with _pool_lock:
        # Double-checked locking
        pool = _sync_primary_pool if primary else _sync_replica_pool
        if pool is not None:
            return pool

        params = _get_conn_params() if primary else _get_replica_conn_params()
        conninfo = _build_conninfo(params)
        min_size = int(os.environ.get("DB_POOL_MIN_SIZE", "2"))
        max_size = int(os.environ.get("DB_POOL_MAX_SIZE", "8"))

        kwargs: dict[str, Any] = {
            "min_size": min_size,
            "max_size": max_size,
            "configure": _configure_primary if primary else _configure_replica,
        }

        pool = psycopg_pool.ConnectionPool(conninfo, **kwargs)
        if primary:
            _sync_primary_pool = pool
        else:
            _sync_replica_pool = pool

    return pool


async def _get_async_pool(primary: bool = False) -> Any:
    """Return the async connection pool for the given database instance.

    Creates the pool lazily on first call.  Thread-safe via ``_pool_lock``.

    Args:
        primary: if True, return the primary (write) pool; otherwise
                 the replica (read) pool.

    Returns:
        asyncpg.pool.Pool
    """
    global _async_primary_pool, _async_replica_pool
    pool = _async_primary_pool if primary else _async_replica_pool
    if pool is not None:
        return pool

    with _pool_lock:
        pool = _async_primary_pool if primary else _async_replica_pool
        if pool is not None:
            return pool

        min_size = int(os.environ.get("DB_POOL_MIN_SIZE", "2"))
        max_size = int(os.environ.get("DB_POOL_MAX_SIZE", "8"))

        if primary:
            pool = await get_db_pool_async(min_size=min_size, max_size=max_size)
            _async_primary_pool = pool
        else:
            pool = await get_read_db_pool_async(min_size=min_size, max_size=max_size)
            _async_replica_pool = pool

    return pool


# ---------------------------------------------------------------------------
#  SQL classification
# ---------------------------------------------------------------------------

# Statements that mutate state - always routed to primary.
_WRITE_STMTS = re.compile(
    r"^\s*(INSERT|UPDATE|DELETE|MERGE|UPSERT|TRUNCATE|CREATE|DROP|ALTER|"
    r"GRANT|REVOKE|COPY|VACUUM|ANALYZE|REINDEX|CLUSTER|COMMENT|LOCK|SET|"
    r"RESET|CALL|DO|LISTEN|NOTIFY|REFRESH)\b",
    re.IGNORECASE,
)

# Explicitly read-only statements - routed to replica.
_READ_STMTS = re.compile(r"^\s*(SELECT|WITH|TABLE|SHOW|EXPLAIN|VALUES)\b", re.IGNORECASE)


def is_read_query(query: str) -> bool:
    """Return True if the SQL statement is read-only (safe for replica).

    A CTE (WITH) containing INSERT/UPDATE/DELETE is a write, so WITH
    statements are conservatively scanned for write keywords.
    """
    stripped = query.strip()
    # Strip leading comments (-- and /* */) that may precede the statement.
    stripped = re.sub(r"^(--[^\n]*\n|/\*.*?\*/|\s)+", "", stripped, flags=re.DOTALL)
    if not stripped:
        return False
    if _WRITE_STMTS.match(stripped):
        return False
    if _READ_STMTS.match(stripped):
        # WITH x AS (INSERT ...) SELECT ... is a write - check the body.
        body = re.sub(r"^\s*WITH\b", "", stripped, flags=re.IGNORECASE)
        return not re.search(
            r"\b(INSERT|UPDATE|DELETE|MERGE|TRUNCATE|FOR\s+UPDATE|FOR\s+SHARE)\b",
            body,
            re.IGNORECASE,
        )
    # Unknown statement type - be safe, treat as write (primary).
    return False


def route_query(query: str) -> str:
    """Return "replica" for read-only queries, "primary" otherwise."""
    return "replica" if is_read_query(query) else "primary"


# ---------------------------------------------------------------------------
#  Lag-gated read routing (mirror of the API's routeRead gate)
# ---------------------------------------------------------------------------

# WAL byte backlog (received but not yet replayed) above which the replica
# is "busy" — reads skip it for the next probe window. Grows ONLY while the
# primary writes faster than the replica replays; an idle primary leaves it
# at 0 forever. Same threshold as data_viz/api/services/infra/db.service.ts.
REPLICA_MAX_LAG_BYTES = 64 * 1024 * 1024

# How long a replica-lag probe result (including a failure) is cached, and
# the probe's own budget (connection + query).
_REPLICA_PROBE_TTL_S = 10.0
_REPLICA_PROBE_TIMEOUT_S = 3.0

# The no-replica-configured case must stay healthy: when SUPABASE_REPLICA_*
# is unset the "replica" params ARE the primary, which is not in recovery —
# pg_last_wal_replay_lsn() is NULL there and the CASE turns that into 0
# ("healthy") instead of NULL ("busy"). A probe ERROR still maps to None.
_REPLICA_LAG_PROBE_SQL = (
    "SELECT CASE WHEN pg_is_in_recovery() THEN "
    "pg_wal_lsn_diff(pg_last_wal_receive_lsn(), pg_last_wal_replay_lsn())::float8 "
    "ELSE 0 END::float8 AS lag_bytes"
)


class ReadRoute(NamedTuple):
    """One lag-gate decision.

    target: "replica" when the gate passed, "primary" otherwise.
    backlog_bytes: the probed WAL byte backlog, or None when the probe
        failed (unreachable/stuck replica) — the failure case always
        routes to primary.
    """

    target: str
    backlog_bytes: "int | None"


# Cached probe result: lag bytes (None = probe failed = unhealthy) and the
# monotonic time it was taken. Shared by the sync and async probes.
_lag_cache: "dict[str, Any] | None" = None


def _bust_lag_cache() -> None:
    """Drop the cached probe so the next decision re-probes (called when a
    replica query fails with a replica-unavailable SQLSTATE)."""
    global _lag_cache
    _lag_cache = None


def _is_replica_unavailable_error(exc: BaseException) -> bool:
    """True for SQLSTATEs meaning "the replica can't serve this right now":
    recovery conflict (40001 — cancelled during WAL replay), query
    canceled / cancel request (57014), shutdown states (57P0x), and
    connection-class failures (08xxx). Mirrors the API's
    isReplicaUnavailableError."""
    code = getattr(exc, "sqlstate", None) or getattr(exc, "pgcode", None)
    if not isinstance(code, str):
        return False
    return code == "40001" or code == "57014" or code.startswith("57") \
        or code.startswith("08")


def _cache_lag(value: "int | None") -> None:
    global _lag_cache
    _lag_cache = {"value": value, "checked_at": time.monotonic()}


def _cached_lag() -> "tuple[bool, int | None]":
    """(found, lag): the TTL-valid cached probe result, or (False, None)
    when the cache is empty or stale."""
    if _lag_cache is not None and \
            time.monotonic() - _lag_cache["checked_at"] < _REPLICA_PROBE_TTL_S:
        return True, _lag_cache["value"]
    return False, None


async def _replica_lag_bytes_async() -> "int | None":
    """Probe the replica's replay backlog once per TTL, in WAL BYTES.
    Never raises; probe failure (or the 3s budget) caches as None.

    Runs on a short-lived standalone replica connection so the probe
    never forces the replica pool to exist when the replica is down.
    """
    found, cached = _cached_lag()
    if found:
        return cached
    value: "int | None" = None
    conn: Any = None
    try:
        conn = await asyncio.wait_for(
            get_read_db_connection_async(), _REPLICA_PROBE_TIMEOUT_S)
        row = await asyncio.wait_for(
            conn.fetchrow(_REPLICA_LAG_PROBE_SQL), _REPLICA_PROBE_TIMEOUT_S)
        if row is not None and row["lag_bytes"] is not None:
            value = int(row["lag_bytes"])
    except Exception as exc:  # noqa: BLE001 — the probe must never raise
        logger.warning(f"[DB] replica lag probe failed: {exc}")
        value = None
    finally:
        if conn is not None:
            try:
                await conn.close()
            except Exception:  # noqa: BLE001 — close is best-effort
                pass
    _cache_lag(value)
    return value


def _replica_lag_bytes() -> "int | None":
    """Sync twin of :func:`_replica_lag_bytes_async`. The probe rides
    get_read_db_connection()'s own connect_timeout=10; the statement
    itself is trivial."""
    found, cached = _cached_lag()
    if found:
        return cached
    value: "int | None" = None
    conn: "psycopg.Connection | None" = None
    try:
        conn = get_read_db_connection()
        row = conn.execute(_REPLICA_LAG_PROBE_SQL).fetchone()
        if row is not None and row[0] is not None:
            value = int(row[0])
    except Exception as exc:  # noqa: BLE001 — the probe must never raise
        logger.warning(f"[DB] replica lag probe failed: {exc}")
        value = None
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001 — close is best-effort
                pass
    _cache_lag(value)
    return value


async def read_target_async() -> ReadRoute:
    """Lag-gated read decision (async): "replica" when the probed WAL
    backlog is at or under REPLICA_MAX_LAG_BYTES, "primary" when it
    exceeds the cap or the probe failed. Pipelines log the returned
    route at read-connection open so runs record which instance served
    their source reads."""
    backlog = await _replica_lag_bytes_async()
    if backlog is not None and backlog <= REPLICA_MAX_LAG_BYTES:
        return ReadRoute(target="replica", backlog_bytes=backlog)
    return ReadRoute(target="primary", backlog_bytes=backlog)


def read_target() -> ReadRoute:
    """Sync twin of :func:`read_target_async`."""
    backlog = _replica_lag_bytes()
    if backlog is not None and backlog <= REPLICA_MAX_LAG_BYTES:
        return ReadRoute(target="replica", backlog_bytes=backlog)
    return ReadRoute(target="primary", backlog_bytes=backlog)


async def read_pool_async() -> Any:
    """The routed read pool: the replica pool when the lag gate passes,
    else the primary pool (pool-backed read fan-outs; the caller logs
    read_target_async() itself if it wants the decision recorded)."""
    route = await read_target_async()
    return await _get_async_pool(primary=(route.target != "replica"))


# ---------------------------------------------------------------------------
#  Public API: execute (uses pooled connections)
# ---------------------------------------------------------------------------

def execute(query: str, params: tuple | None = None, fetch: bool = True):
    """Run a SQL statement on the routed connection pool (sync).

    Read-only queries go to the lag-gated read pool (replica when the
    WAL backlog probe passes, else primary); everything else goes to
    the primary pool.  A replica failure with a replica-unavailable
    SQLSTATE retries ONCE on the primary.  Connections are borrowed
    from the pool and returned automatically — the caller does NOT
    need to manage connection lifecycle.

    Args:
        query: SQL statement.
        params: query parameters (tuple or None).
        fetch: if True, return fetched rows; if False, return None.

    Returns:
        List of rows (tuples) when fetch=True and the query produces
        rows; None otherwise.
    """
    read = is_read_query(query)
    route = read_target() if read else None
    use_replica = read and route is not None and route.target == "replica"
    pool = _get_sync_pool(primary=not use_replica)
    try:
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(query, params)
                if fetch and cur.description is not None:
                    return cur.fetchall()
                return None
    except Exception as exc:  # noqa: BLE001 — narrowed by the retry check
        if not (use_replica and _is_replica_unavailable_error(exc)):
            raise
        _bust_lag_cache()
        logger.warning(f"[DB] replica read failed ({exc}); retrying once on primary")
        with _get_sync_pool(primary=True).connection() as conn:
            with conn.cursor() as cur:
                cur.execute(query, params)
                if fetch and cur.description is not None:
                    return cur.fetchall()
                return None


async def execute_async(query: str, *args, fetch: bool = True):
    """Run a SQL statement on the routed connection pool (async).

    Read-only queries go to the lag-gated read pool (replica when the
    WAL backlog probe passes, else primary); everything else goes to
    the primary pool.  A replica failure with a replica-unavailable
    SQLSTATE retries ONCE on the primary.  Connections are borrowed
    from the pool and returned automatically.

    Args:
        query: SQL statement.
        *args: query parameters (passed positionally).
        fetch: if True, return fetched rows; if False, return None.

    Returns:
        List of rows (asyncpg Records) when fetch=True; None otherwise.
    """
    async def _run(pool: Any) -> Any:
        if fetch:
            return await pool.fetch(query, *args)
        await pool.execute(query, *args)
        return None

    read = is_read_query(query)
    route = await read_target_async() if read else None
    use_replica = read and route is not None and route.target == "replica"
    pool = await _get_async_pool(primary=not use_replica)
    try:
        return await _run(pool)
    except Exception as exc:  # noqa: BLE001 — narrowed by the retry check
        if not (use_replica and _is_replica_unavailable_error(exc)):
            raise
        _bust_lag_cache()
        logger.warning(f"[DB] replica read failed ({exc}); retrying once on primary")
        return await _run(await _get_async_pool(primary=True))


# ---------------------------------------------------------------------------
#  Multi-query context managers
# ---------------------------------------------------------------------------

@contextmanager
def get_routed_connection(query: str | None = None, *, primary: bool | None = None) -> Iterator[psycopg.Connection]:
    """Context manager: borrow a single connection from the routed sync pool.

    Use this when you need to run multiple queries on the same connection
    (e.g. a transaction with several steps).  The connection is
    automatically returned to the pool when the context exits.

    Args:
        query: if provided, the pool is chosen by classifying this SQL
               statement as read or write; a READ is then LAG-GATED —
               the replica serves it when the WAL backlog probe passes,
               else the primary.  Mutually exclusive with ``primary``.
        primary: if True, force the primary pool; if False, FORCE the
                 replica pool (explicit override — no lag gate).  If
                 both ``query`` and ``primary`` are None, the primary
                 pool is used.

    Yields:
        A psycopg.Connection borrowed from the appropriate pool.

    Usage::

        with get_routed_connection("SELECT 1") as conn:
            conn.execute("SELECT ...")
            conn.execute("SELECT ...")
    """
    if query is not None:
        use_primary = not is_read_query(query)
        if not use_primary:
            use_primary = read_target().target != "replica"
    elif primary is not None:
        use_primary = primary
    else:
        use_primary = True

    pool = _get_sync_pool(primary=use_primary)
    with pool.connection() as conn:
        yield conn


@asynccontextmanager
async def get_routed_connection_async(
    query: str | None = None, *, primary: bool | None = None
) -> AsyncIterator[Any]:
    """Async context manager: borrow a single connection from the routed async pool.

    Use this when you need to run multiple queries on the same async
    connection (e.g. an async transaction with several steps).  The
    connection is automatically returned to the pool when the context
    exits.

    Args:
        query: if provided, the pool is chosen by classifying this SQL
               statement as read or write; a READ is then LAG-GATED —
               the replica serves it when the WAL backlog probe passes,
               else the primary.  Mutually exclusive with ``primary``.
        primary: if True, force the primary pool; if False, FORCE the
                 replica pool (explicit override — no lag gate).  If
                 both ``query`` and ``primary`` are None, the primary
                 pool is used.

    Yields:
        An asyncpg Connection borrowed from the appropriate pool.

    Usage::

        async with get_routed_connection_async("SELECT 1") as conn:
            await conn.fetch("SELECT ...")
    """
    if query is not None:
        use_primary = not is_read_query(query)
        if not use_primary:
            route = await read_target_async()
            use_primary = route.target != "replica"
    elif primary is not None:
        use_primary = primary
    else:
        use_primary = True

    pool = await _get_async_pool(primary=use_primary)
    async with pool.acquire() as conn:
        yield conn


@asynccontextmanager
async def get_routed_connection_scoped_async(
    query: str | None = None, *, primary: bool | None = None
) -> AsyncIterator[Any]:
    """Async context manager: ONE short-lived connection on the routed
    target — for sync faces that run each call on a TEMPORARY event loop.

    ``asyncio.run`` in a sync request handler or a maintainer job gives
    every call its own loop, and a pool is bound to the loop that opened
    it: a cached async pool created by one call's loop is dead on the
    next call's loop — ``RuntimeError: Event loop is closed`` at
    ``pool.acquire()`` (the downloader's ``GET /processes?detail=1``
    answered 500 on every call from 2026-12-03 to 12-05 that way). A
    fresh connection opened and closed inside the same loop has nothing
    to outlive it. Code on a long-lived loop keeps using the pools.

    Same routing decision as ``get_routed_connection_async`` (``query``:
    a READ is lag-gated to the replica while its WAL backlog is small,
    else the primary; a write or no ``query`` is the primary; an explicit
    ``primary`` overrides), plus a one-time primary retry when the
    replica connection cannot be opened.
    """
    if query is not None:
        use_primary = not is_read_query(query)
        if not use_primary:
            route = await read_target_async()
            use_primary = route.target != "replica"
    elif primary is not None:
        use_primary = primary
    else:
        use_primary = True
    if use_primary:
        conn = await get_db_connection_async()
    else:
        try:
            conn = await get_read_db_connection_async()
        except Exception as exc:  # noqa: BLE001 — the one-time primary retry
            logger.warning(f"[DB] replica connection failed — retrying on the "
                           f"primary: {type(exc).__name__}: {exc}")
            conn = await get_db_connection_async()
    try:
        yield conn
    finally:
        await conn.close()


# ---------------------------------------------------------------------------
#  Pool lifecycle management
# ---------------------------------------------------------------------------

def close_pools(timeout: float = 5.0) -> None:
    """Gracefully close all connection pools.

    Waits up to ``timeout`` seconds for active connections to be
    returned before forcing closure.  Safe to call during process
    shutdown — subsequent queries will recreate pools lazily.

    Args:
        timeout: seconds to wait for active connections before
                 forcibly closing the pool.
    """
    global _sync_primary_pool, _sync_replica_pool

    with _pool_lock:
        for pool, name in [
            (_sync_primary_pool, "primary"),
            (_sync_replica_pool, "replica"),
        ]:
            if pool is not None:
                try:
                    pool.close(timeout=timeout)
                    logger.info(f"    [DB] Closed sync {name} pool")
                except Exception as e:
                    logger.error(f"    [DB] Error closing sync {name} pool: {e}")
        _sync_primary_pool = None
        _sync_replica_pool = None


async def close_pools_async(timeout: float = 5.0) -> None:
    """Gracefully close all async connection pools.

    Args:
        timeout: seconds to wait for active connections before
                 forcibly closing the pool.
    """
    global _async_primary_pool, _async_replica_pool

    with _pool_lock:
        for pool, name in [
            (_async_primary_pool, "primary"),
            (_async_replica_pool, "replica"),
        ]:
            if pool is not None:
                try:
                    await pool.close()
                    logger.info(f"    [DB] Closed async {name} pool")
                except Exception as e:
                    logger.error(f"    [DB] Error closing async {name} pool: {e}")
        _async_primary_pool = None
        _async_replica_pool = None


def get_pool_stats() -> dict[str, Any]:
    """Return current pool state for monitoring / diagnostics.

    Returns a dict with keys for each pool (sync_primary, sync_replica,
    async_primary, async_replica) and their live/idle/total connection
    counts, or ``None`` if the pool has not been created yet.
    """
    stats: dict[str, Any] = {}

    for name, pool in [
        ("sync_primary", _sync_primary_pool),
        ("sync_replica", _sync_replica_pool),
    ]:
        if pool is not None:
            s = pool.get_stats()
            stats[name] = {
                "pool_size": s["pool_size"],
                "pool_available": s["pool_available"],
                "pool_min": s["pool_min"],
                "pool_max": s["pool_max"],
                "requests_waiting": s["requests_waiting"],
                "closed": pool.closed,
            }
        else:
            stats[name] = None

    for name, pool in [
        ("async_primary", _async_primary_pool),
        ("async_replica", _async_replica_pool),
    ]:
        if pool is not None:
            stats[name] = {
                "size": pool.get_size(),
                "idle_size": pool.get_idle_size(),
                "min_size": pool.get_min_size(),
                "max_size": pool.get_max_size(),
            }
        else:
            stats[name] = None

    return stats


def is_pool_initialized(primary: bool = False) -> bool:
    """Return True if the sync pool for the given instance has been created."""
    return (_sync_primary_pool if primary else _sync_replica_pool) is not None