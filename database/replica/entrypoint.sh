#!/bin/bash
# Self-seeding read-only streaming replica entrypoint.
set -e

PGDATA=/var/lib/postgresql/data
PRIMARY_HOST=${PRIMARY_HOST:-db}
PRIMARY_PORT=${PRIMARY_PORT:-5432}
REPL_USER=${REPL_USER:-postgres}
REPL_PASSWORD=${REPL_PASSWORD:-postgres}

if [ ! -f "$PGDATA/PG_VERSION" ]; then
  echo "Empty data dir, running pg_basebackup from $PRIMARY_HOST..."
  rm -rf "$PGDATA"/*
  # A physical slot pins WAL on the primary so it is never recycled while
  # this standby still needs it (wal_keep_size=0 otherwise loses segments
  # and the standby can never catch up). An inactive leftover slot from a
  # previous re-seed is dropped first so -C cannot fail on it.
  PGPASSWORD="$REPL_PASSWORD" psql -h "$PRIMARY_HOST" -p "$PRIMARY_PORT" \
    -U "$REPL_USER" -d postgres -q \
    -c "SELECT pg_drop_replication_slot('replica_slot')
        FROM pg_replication_slots
        WHERE slot_name = 'replica_slot' AND NOT active"
  PGPASSWORD="$REPL_PASSWORD" pg_basebackup \
    -h "$PRIMARY_HOST" -p "$PRIMARY_PORT" -U "$REPL_USER" \
    -D "$PGDATA" -Fp -Xs -P -R -C -S replica_slot \
    -c fast
  chmod 700 "$PGDATA"
fi

# Ensure hot standby
echo "hot_standby = on" >> "$PGDATA/postgresql.conf"

# Feedback to the primary: the standby reports its oldest running xact so
# the primary's vacuum keeps row versions replica queries still need —
# removes most replay-conflict cancellations (SQLSTATE 40001) during WAL
# replay. Cost: the primary may keep dead tuples a while longer (mild
# bloat). Re-applied on every start because pg_basebackup overwrites
# postgresql.conf on a re-seed.
echo "hot_standby_feedback = on" >> "$PGDATA/postgresql.conf"

# Lock-conflict grace window (2026-12-09): hot_standby_feedback prevents
# snapshot conflicts (confl_snapshot) but not AccessExclusiveLock replay
# conflicts (confl_lock — autovacuum page truncation / DDL). The 30s
# default cancelled multi-10s analytical fetches; 120s gives legitimate
# reads headroom while the 64MB WAL lag-gate still routes reads to the
# primary if replay backs up behind a paused conflict.
echo "max_standby_streaming_delay = 120s" >> "$PGDATA/postgresql.conf"

# pg_stat_statements on the standby: the extension's catalog row replicates
# from the primary, but the MODULE is preloaded per-server — without this
# the view errors "must be loaded via shared_preload_libraries" here and
# database/sql_audit.py skips this instance (losing the API's read half of
# the SQL audit: the data_viz API reads THIS replica, not the primary).
# Same unconditional-append pattern as above (survives a pg_basebackup
# re-seed, which overwrites postgresql.conf).
echo "shared_preload_libraries = 'pg_stat_statements'" >> "$PGDATA/postgresql.conf"

# listen_addresses: the primary gets '*' from its container CMD flag, which
# is NOT part of the basebackup-copied config (initdb default is localhost).
# Without this, host port-forward connections are reset (ECONNRESET).
exec docker-entrypoint.sh postgres -c listen_addresses='*'
