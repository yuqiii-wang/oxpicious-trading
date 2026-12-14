"""
db_commons — Database connection and bulk insert utilities for build scripts.

This package re-exports all public symbols from the submodules so that
existing imports like ``from _common.db_commons import get_db_connection``
continue to work unchanged.

Submodules:
  - _helpers        — internal helpers (env loading, table name parsing)
  - _connections   — sync + async connection creation
  - _router        — read/write query routing with connection pooling
  - _sync_ops       — synchronous bulk operations and table management
  - _async_ops      — asynchronous bulk operations and table management
  - _copy_or_upsert — copy-or-upsert split for fast-path bulk inserts
  - _batched_copy   — key-bounded chunked COPY (partition-key chunks)

Uses psycopg for sync connections and asyncpg for async connections.
"""

__all__ = [
    # Connection utilities
    "HAS_ASYNCPG",
    "get_db_connection",
    "get_db_connection_async",
    "get_db_pool_async",
    "get_read_db_connection",
    "get_read_db_connection_async",
    "get_read_db_pool_async",
    # Query router (read/write splitting with connection pooling)
    "is_read_query",
    "route_query",
    # Lag-gated read routing (the Python twin of the API's routeRead)
    "REPLICA_MAX_LAG_BYTES",
    "ReadRoute",
    "read_target",
    "read_target_async",
    "read_pool_async",
    "execute",
    "execute_async",
    "get_routed_connection",
    "get_routed_connection_async",
    "get_routed_connection_scoped_async",
    "close_pools",
    "close_pools_async",
    "get_pool_stats",
    "is_pool_initialized",
    # Synchronous API
    "check_stock_intraday_exists",
    "get_existing_keys",
    "bulk_upsert",
    "ensure_table_exists",
    "truncate_table",
    # Async API
    "get_existing_keys_async",
    "get_latest_dates_async",
    "bulk_upsert_async",
    "copy_insert_async",
    "csv_copy_from_frame_async",
    "ensure_table_exists_async",
    "truncate_table_async",
    # Copy-or-upsert split
    "copy_or_upsert_split_async",
    "copy_or_upsert_split_pool_async",
    "get_max_table_date_async",
    # Key-bounded chunked COPY
    "batched_copy_by_key_async",
    "copy_frame_chunked_async",
    "csv_copy_frame_chunked_async",
    # Partition-key chunked DML (the bulk-write rule for DELETEs)
    "chunked_dml_by_key_async",
    "chunked_purge_async",
    # Post-bulk-write planner-statistics refresh
    "analyze_tables_async",
    # Replica replay-lag throttle (pause bulk writers while the standby
    # falls behind — shared by the chunked writers in analysis/_common)
    "DEFAULT_MAX_REPLICA_LAG_MB",
    "_wait_for_replica_lag_async",
    # Fixed between-chunk cool-down (disk duty-cycle relief + replica
    # replay headroom) — the always-on half of the bulk-write throttle.
    # Large writes (>= LARGE_BULK_CHUNKS chunks) auto-escalate the
    # default pause to LARGE_BULK_PAUSE_S (10s) via resolve_chunk_pause_s.
    "DEFAULT_CHUNK_PAUSE_S",
    "_throttle_between_chunks_async",
    "LARGE_BULK_CHUNKS",
    "LARGE_BULK_PAUSE_S",
    "resolve_chunk_pause_s",
]

# -- Internal helpers (exported for sibling modules) --
from ._helpers import (
    _load_env_vars,
    _get_conn_params,
    _parse_table_name,
    _group_rows_by_key,
    _build_chunks,
    _resolve_partition_key,
    _build_commit_chunks,
    _chunk_keys_by_weight,
    DEFAULT_COMMIT_CHUNK_ROWS,
    PARTITION_KEY_AUTO,
)

# -- Connection utilities --
from ._connections import (
    HAS_ASYNCPG,
    get_db_connection,
    get_db_connection_async,
    get_db_pool_async,
    get_read_db_connection,
    get_read_db_connection_async,
    get_read_db_pool_async,
)

# -- Query router (read/write splitting with connection pooling) --
from ._router import (
    is_read_query,
    route_query,
    REPLICA_MAX_LAG_BYTES,
    ReadRoute,
    read_target,
    read_target_async,
    read_pool_async,
    execute,
    execute_async,
    get_routed_connection,
    get_routed_connection_async,
    get_routed_connection_scoped_async,
    close_pools,
    close_pools_async,
    get_pool_stats,
    is_pool_initialized,
)

# -- Synchronous API (backward compatible) --
from ._sync_ops import (
    check_stock_intraday_exists,
    get_existing_keys,
    bulk_upsert,
    ensure_table_exists,
    truncate_table,
)

# -- Async API --
from ._async_ops import (
    get_existing_keys_async,
    get_latest_dates_async,
    bulk_upsert_async,
    copy_insert_async,
    csv_copy_from_frame_async,
    ensure_table_exists_async,
    truncate_table_async,
    chunked_dml_by_key_async,
    chunked_purge_async,
    analyze_tables_async,
    DEFAULT_MAX_REPLICA_LAG_MB,
    _wait_for_replica_lag_async,
    DEFAULT_CHUNK_PAUSE_S,
    _throttle_between_chunks_async,
    LARGE_BULK_CHUNKS,
    LARGE_BULK_PAUSE_S,
    resolve_chunk_pause_s,
)

# -- Copy-or-upsert split --
from ._copy_or_upsert import (
    copy_or_upsert_split_async,
    copy_or_upsert_split_pool_async,
    get_max_table_date_async,
)

# -- Key-bounded chunked COPY --
from ._batched_copy import (
    batched_copy_by_key_async,
    copy_frame_chunked_async,
    csv_copy_frame_chunked_async,
    _partition_key_frame_order,
)