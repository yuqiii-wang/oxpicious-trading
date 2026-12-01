"""host_health_archive — per-day rollup of the computer-health samples.

Rebuilds the ARCHIVE mode of ``monitor.host_health`` (database/sql/
monitoring/host_health.sql) from its own intraday mode: ONE row per
(UTC day, host) — the day's ~1440 per-pass samples collapsed into daily
averages (mem_total/cpu_count: max — limits, not levels), the day's
last watchdog payload + trigger state carried forward, and
``sampled_at`` = that last sample's timestamp. The intraday rows are
the source of truth; archive rows are COMPUTED — never hand-written,
never read as fresh data. ``mode`` = 1 / ``is_archive`` = true marks
them (the Computer tab's "archive" window reads exactly that slice; no
separate retention purge — the sampler's 7d intraday trim never reaches
them (a day's aggregate is built days before its detail could age out,
and the archive row always postdates the intraday rows it was built
from).

Commands:

  python -m database.host_health_archive
      Incremental refresh (the default): a DATE is stale — and is
      recomputed (its archive rows purged + re-aggregated, two
      statements, one transaction) — when the intraday rows gained
      samples after the date's last archive sample. The current partial
      day refreshes on every run and converges once the day closes (the
      UTC rollover, Beijing 08:00); missed days self-heal. This is the
      idempotent form of "aggregate the intraday day" — the daily
      maintainer pass (server_cluster/maintainer/jobs.py
      HostHealthArchiveJob, 03:30 Asia/Shanghai) runs exactly this.

  python -m database.host_health_archive --force
      Re-aggregate EVERY date that still has intraday rows (their
      archive rows purged + rebuilt). Dates whose intraday detail has
      already aged out of the 7d trim are NOT touched — their archive
      rows are the only copy and a force never destroys them.

Pure SQL aggregation — no dataframes, so no cudf activation; the
per-date DELETE+INSERT is one chunk per partition-key date with the
0.1s between-chunk pause (the bulk-write rule, at the size where it
costs nothing — database/db_table_audit_archive.py, whose shape this
module mirrors, staleness included: an archive row's sampled_at IS the
day's last intraday sample, so "intraday max newer than archive max"
means the date is stale without a computed_at column).

Connection from _common.db_commons (database/.env).
"""
from __future__ import annotations

import argparse
import sys
import time

from psycopg import Connection

from _common.db_commons import get_db_connection
from _common.labels import HOST_HEALTH_MODE_CODE

# The bulk-write rule's between-chunk cool-down — one chunk per date.
_CHUNK_PAUSE_S = 0.1

# The house "operational day": UTC calendar day of sampled_at (Beijing
# 08:00 boundary) — the same convention as db_table_audit_archive.
_DAY_EXPR = "(sampled_at AT TIME ZONE 'utc')::date"

# Dates whose INTRADAY rows are newer than the date's last archive
# sample (or that have no archive rows at all), oldest first. An archive
# row's sampled_at is the day's last intraday sample, so max-vs-max is
# the whole staleness test.
_STALE_DATES_SQL = f"""
SELECT d.date, d.last_row_at, s.archived_at
FROM (
    SELECT {_DAY_EXPR} AS date, max(sampled_at) AS last_row_at
    FROM monitor.host_health
    WHERE is_archive = false
    GROUP BY 1
) d
LEFT JOIN (
    SELECT {_DAY_EXPR} AS date, max(sampled_at) AS archived_at
    FROM monitor.host_health
    WHERE is_archive = true
    GROUP BY 1
) s USING (date)
WHERE s.archived_at IS NULL OR d.last_row_at > s.archived_at
ORDER BY d.date
"""

# One chunk = one date. Two statements inside one explicit transaction
# (a data-modifying CTE would NOT work here — DELETE and INSERT in one
# statement share a snapshot, so the re-inserted rows collide with the
# rows the same statement's DELETE has not yet made visible — the
# db_table_audit_archive finding).
_PURGE_DATE_SQL = f"""
DELETE FROM monitor.host_health
WHERE {_DAY_EXPR} = %s AND is_archive = true
"""

# The day collapsed per host: averages for the level/rate columns
# (the day's typical level — the chart's honest daily grain), max for
# the two LIMITS (mem_total, cpu_count), and the day's LAST sample's
# trigger state + payload via array_agg ordered DESC (the first element
# of the descending array). sampled_at = that last sample's timestamp —
# the staleness key AND the daily point's x position.
_AGGREGATE_DATE_SQL = f"""
INSERT INTO monitor.host_health
    (host, sampled_at,
     mem_total_bytes, mem_free_bytes, mem_available_bytes,
     mem_cached_bytes, mem_anon_bytes, mem_shmem_bytes,
     mem_slab_reclaimable_bytes, swap_total_bytes, swap_free_bytes,
     non_free_pct, cpu_count, cpu_pct, cpu_iowait_pct,
     load1, load5, load15,
     disk_root_used_bytes, disk_root_total_bytes, disk_root_avail_bytes,
     disk_e_used_bytes, disk_e_total_bytes, disk_e_avail_bytes,
     disk_c_used_bytes, disk_c_total_bytes, disk_c_avail_bytes,
     disk_read_bps, disk_write_bps,
     watchdog_state, watchdog, mode, is_archive)
SELECT host,
       max(sampled_at),
       max(mem_total_bytes),
       avg(mem_free_bytes)::bigint,
       avg(mem_available_bytes)::bigint,
       avg(mem_cached_bytes)::bigint,
       avg(mem_anon_bytes)::bigint,
       avg(mem_shmem_bytes)::bigint,
       avg(mem_slab_reclaimable_bytes)::bigint,
       avg(swap_total_bytes)::bigint,
       avg(swap_free_bytes)::bigint,
       round(avg(non_free_pct), 2),
       max(cpu_count),
       round(avg(cpu_pct), 2),
       round(avg(cpu_iowait_pct), 2),
       round(avg(load1), 2),
       round(avg(load5), 2),
       round(avg(load15), 2),
       avg(disk_root_used_bytes)::bigint,
       avg(disk_root_total_bytes)::bigint,
       avg(disk_root_avail_bytes)::bigint,
       avg(disk_e_used_bytes)::bigint,
       avg(disk_e_total_bytes)::bigint,
       avg(disk_e_avail_bytes)::bigint,
       avg(disk_c_used_bytes)::bigint,
       avg(disk_c_total_bytes)::bigint,
       avg(disk_c_avail_bytes)::bigint,
       avg(disk_read_bps)::bigint,
       avg(disk_write_bps)::bigint,
       (array_agg(watchdog_state ORDER BY sampled_at DESC))[1],
       (array_agg(watchdog ORDER BY sampled_at DESC))[1],
       {HOST_HEALTH_MODE_CODE["archive"]},
       true
  FROM monitor.host_health
 WHERE {_DAY_EXPR} = %s AND is_archive = false
 GROUP BY host
"""


def refresh(conn: Connection, *, force: bool = False) -> tuple[int, int]:
    """Rebuild the stale dates' archive rows (or every date on force).

    Returns (dates rebuilt, archive rows written). Never raises past
    the caller's guard — the maintainer job's guarded run() turns a DB
    outage into ok=False, never a dead server.
    """
    with conn.cursor() as cur:
        if force:
            # Recompute every date that still has intraday rows — and
            # ONLY those: with the intraday trim at 7d, older archive
            # days are no longer derivable, so a force must preserve
            # them (purging the whole archive would destroy the only
            # copy of the history beyond the detail's horizon).
            cur.execute(f"""
                DELETE FROM monitor.host_health
                WHERE is_archive = true
                  AND {_DAY_EXPR} IN (
                      SELECT DISTINCT {_DAY_EXPR}
                      FROM monitor.host_health WHERE is_archive = false)
            """)
            cur.execute(
                f"SELECT DISTINCT {_DAY_EXPR} FROM monitor.host_health "
                "WHERE is_archive = false ORDER BY 1")
            stale = [(r[0], None, None) for r in cur.fetchall()]
        else:
            cur.execute(_STALE_DATES_SQL)
            stale = cur.fetchall()
    if not stale:
        print("[host_health_archive] no stale dates — archive is current")
        return 0, 0

    rebuilt = 0
    written = 0
    for date, _last_row_at, _archived_at in stale:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(_PURGE_DATE_SQL, (date,))
                cur.execute(_AGGREGATE_DATE_SQL, (date,))
                written += cur.rowcount
        rebuilt += 1
        time.sleep(_CHUNK_PAUSE_S)
    print(f"[host_health_archive] rebuilt {rebuilt} date(s), "
          f"{written} archive row(s)")
    return rebuilt, written


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="python -m database.host_health_archive",
        description="Aggregate monitor.host_health intraday samples into "
                    "the archive mode (one row per UTC day x host).",
    )
    parser.add_argument(
        "--force", action="store_true",
        help="purge every archive row and re-aggregate all intraday dates",
    )
    args = parser.parse_args()
    conn = get_db_connection()
    try:
        refresh(conn, force=args.force)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
