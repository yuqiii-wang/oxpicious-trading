---
name: db-sql-write
description: How to write data to the PostgreSQL DB in the oxpicious-trading repo — match the `_common/db_commons` helper to the job's size, study by reading fewer than 10 sampled code examples instead of sweeping the codebase, and never pull bulk-write machinery (COPY / chunked writers) into a simple study script. Use for ANY DB write, insert, upsert, purge, bulk load, DDL apply, or temp_scripts study script that touches the database — even when the user just says "save the results" or "write it to the DB".
---

# DB SQL writes (`_common/db_commons`)

## Run scope — all indices for development, the 10 named indices for TEST only (MANDATORY)

Short form of the "Run scope" section in `oxpicious-dev-conventions`
(that skill is authoritative; user-directed 2026-11-29). Development /
nightly = ALL indices (and industries; etf and stocks only when
explicitly said): every pipeline builds the sec_type's full universe by
default. The 10 named indices (000001, 931743, 931160, 931071, 000015,
930708, 931994, 931594, 000683, 000991) are the TEST scope only —
`--codes test`, test runs only, never a nightly / orchestrated scope.
The scope is ALWAYS a passed argument (`_common.code_scope.CodeScope`:
no `--codes` = all, `--codes test`, or explicit codes) — never hardcoded
to UI, py or sql (no code list in a pipeline / config / SQL view /
check / tier file / page).

## Study by sampling — the <10-file budget

Before writing any DB write code, do NOT read all of `_common/db_commons/`
and do NOT grep the repo for "how others write". Budget the whole study
phase at fewer than 10 sampled code reads:

1. `_common/db_commons/__init__.py` — one read; it lists every public
   helper with a comment naming the submodule behind each export.
2. 2–3 usage examples from the curated list below, matched to the job's
   shape.
3. Only if the signature is still unclear, the target helper's docstring
   (open that line range, not the whole module).

Curated examples — one per job shape, verified live in the repo:

| Job shape | Read |
| --- | --- |
| One-off study / DDL-apply script | `temp_scripts/apply_caution_log_ddl.py` |
| Incremental pipeline upsert + force-mode purge | `analysis/mov_ave_spread/steps/rsi.py` |
| Build-pipeline copy-or-upsert split | `builds/stock/pipeline/writer.py` |
| Force rebuild via chunked CSV COPY | `builds/index/daily/db_insert.py` |

## Match the helper to the job size — do not rush to bulk writes

The helpers ladder up from plain SQL to chunked COPY. Pick by row count
and conflict exposure, and stop at the first rung that fits:

| Rung | When | Helper |
| --- | --- | --- |
| Plain SQL | a handful of rows; one-off study patch | `get_db_connection()` + cursor `INSERT`/`UPDATE` |
| Upsert | idempotent pipeline write, any size | `bulk_upsert(_async)(conn, table, rows, key_columns)` |
| Daily incremental | rows past MAX(date) are new | `copy_or_upsert_split_async` (COPY fast path + upsert fallback) |
| Force rebuild | scope truncated/purged, conflict-free | `copy_frame_chunked_async` / `csv_copy_frame_chunked_async` |
| Big deletes | purging a scope | `chunked_purge_async` (`chunked_dml_by_key_async` for grouped statements) |

A simple study — a throwaway script answering a question, a small table
patch, a backfill of a few thousand rows — does NOT need the COPY or
chunked machinery. That machinery exists to keep the replication slot's
WAL bounded on multi-100K-row loads; a study script writing 100 rows
gains nothing from it and pays in complexity and failure modes. Rule of
thumb: under ~100K rows (one commit chunk) any correct helper is fine —
pick the simplest (its single commit chunk pays only one 0.5s
`DEFAULT_CHUNK_PAUSE_S` cool-down — leave it on). Bulk COPY earns its
keep at millions of rows or daily-repeated loads.

```py
# Study-script rung: sync psycopg, a few rows — nothing fancier.
from _common.db_commons import get_db_connection, bulk_upsert

conn = get_db_connection()
with conn.cursor() as cur:
    cur.execute("UPDATE stats.my_table SET note = %s WHERE code = %s", (note, code))
# or, for row dicts:
bulk_upsert(conn, "stats.my_table", rows, key_columns=["date", "code"])
```

## Non-negotiables at every size

- Connections only from `_common.db_commons` — `get_db_connection()`,
  `get_db_connection_async()`, the pools, and the `get_read_db_connection*`
  replica variants all read `database/.env`. Never hand-build conn params.
  Writes go to the primary; heavy reads to the replica — a read connection
  is `SET default_transaction_read_only = on`, so never aim a write at it.
- COPY has no ON CONFLICT. Use it only into a truncated or purged
  (guaranteed conflict-free) scope; when conflicts are possible, upsert.
- Do not reimplement or opt out of the bulk-write rule (chunk by partition
  key → one COMMIT per chunk → between-chunk throttle). The throttle is
  the helpers' `_throttle_between_chunks(_async)`: a fixed cool-down
  `DEFAULT_CHUNK_PAUSE_S = 0.5s` before every chunk (breaks up sustained
  fsync-bound write bursts — the reactive lag cap alone only engages once
  the standby is 4 GB behind; large writes of 20+ chunks auto-escalate it
  to `LARGE_BULK_PAUSE_S = 10s` via `resolve_chunk_pause_s`; an explicit
  `chunk_pause_s` argument always wins), then the replica-lag wait. Defaults
  (`partition_key="auto"`, `chunk_pause_s=0.5`, `max_replica_lag_mb=4096`)
  are the right call; passing `None` re-creates the max-duty-cycle disk
  saturation and the ~29 GB retained-WAL freeze the rule exists to
  prevent. The pause is cheap by design: a 70-chunk force rebuild pays
  ~35s extra (7 minutes at the large-write 10s escalation), a
  single-chunk daily write pays 0.5s — never "optimize" it
  away.
- After a multi-100K-row write, run `analyze_tables_async(conn, [table])` —
  stale planner statistics turn value-blind prepared-statement readers
  into seq scans (the 2026-09-27 30s+ API-read regression).
- Schema/DDL changes are SQL first under `database/sql/`, applied from a
  `temp_scripts/` script. ONE-TIME SQL — migration ALTERs, backfills,
  renames, legacy-row DELETEs, temp-table rewrites — runs ONCE from
  `temp_scripts/` and is never parked in `database/sql/`: those files are
  re-applied wholesale (fresh installs, re-syncs), so a parked one-time
  statement is dead weight at best and a fresh-apply breaker at worst.
  Fold its effect into the original DDL definition instead (new columns →
  the CREATE TABLE column list, constraint/index changes → their CREATE
  statements) — the 2026-11-02 cleanup removed exactly such parked
  migrations. Seed INSERT files are the exception: they ARE the initial
  population / source of record, so they stay under `database/sql/` in
  their re-appliable shape (per-scope DELETE + INSERT, or upsert). Run
  Python through WSL — see the `oxpicious-dev-conventions` skill, which
  this skill specializes for writes.
- Query SQL is file-first, never inline in logic: reads render from
  `database/sql_views/` via `_common.sql_views.render_sql_view` (the
  returned `(sql, params)` pair feeds the db_commons read path; the
  template dir mirrors the service file's dir — see that tree's
  README), and custom parameterized writes live as `database/sql_writes/`
  action files (layout in that tree's README; Python renders via
  `_common.sql_writes.render_sql_write` — one-statement calls,
  arity-checked — or `load_sql_write` for `executemany`; the data_viz
  API loads via `loadSqlWrite`). Inline SQL is allowed only at the
  plain-SQL study rung
  above (a handful of rows from a `temp_scripts/` script) and inside the
  `_common` helpers themselves. Those SELECTs never map or decode values
  with `CASE` / `CASE WHEN` — the mapping always comes from the index
  (`static.label_dim` scalar subquery / join on `(domain, code)`); a
  missing label is fixed in SQL, by adding the row to its domain's
  INSERT file under `database/sql/static/label_dim/` (plus the other
  mirrors — `db-smallint-type-codes`), never by inlining a CASE map.
  CASE WHEN is avoided ALTOGETHER in every query (user-directed
  2026-12-06 — bad for performance; the conventions skill's Database
  section is authoritative): a needed conditional distinction is a
  DESIGN-time fix, never a query-time one — the DDL gains a
  distinguishing / partitioning column (smallint type code per
  `db-smallint-type-codes`) and the owning Python pipeline computes
  and stores the segregated data, so queries filter on the plain
  column.
- Row contracts are class-first pydantic (`oxpicious-dev-conventions`):
  what a pipeline writes crosses module boundaries as typed `BaseModel`
  carriers and converts at the write boundary via `model_dump()` into
  the row dicts the helpers take — never reimplement the write
  machinery as a class hierarchy wrapped around it.

Sync vs async: pipelines use async (asyncpg). A simple study script can
use the sync psycopg API — simpler, no event loop.
