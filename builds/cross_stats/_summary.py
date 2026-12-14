"""Code-summary rollup maintenance for builds.cross_stats.

``stats.cross_stats_code_summary`` is a tiny per-(sec_type, code) rollup of
the main table (first/last date, n_dates, DISTINCT benchmarks array). The
API reads it instead of re-running a GROUP BY over the 70M+ row
hash-partitioned main table per request (~30s live vs milliseconds).

``stats.cross_stats_benchmark_weight_summary`` is the companion
per-(sec_type, benchmark_code, code) rollup of the LATEST
code_sec_shared_weight — the sec-alloc-live attribution cs_weight read,
which was a ~28s DISTINCT ON scan of the main table per request (no index
leads with benchmark_code; code is the HASH key, so every request
seq-scanned all 8 partitions). See
database/sql/stats/21_cross_stats_benchmark_weight_summary.sql.

Refresh policy (see the two DDL files):
  - ALWAYS after a data-writing run (pair/industry grain INSERT) — the
    write already changed membership/dates, and the ~30s one-scan refresh
    is amortized inside a multi-minute build.
  - On the incremental "up to date; nothing to do" early-return ONLY when
    STALE (summary MAX(last_date) < dates-map MAX(date), or the summary is
    empty while pair rows exist) — the staleness probe touches the tiny
    map + PK, so no-op runs stay cheap. The weight rollup adds one more
    stale state: the pair grain gone (force truncate without a rewrite).
  - ``--corr`` never changes code membership, dates, or weights → no
    refresh.

Full DELETE + recompute inside one transaction so removed subjects/
benchmarks/pairs (force-mode recompute, composition edits) never linger.
The re-INSERT is ON CONFLICT DO UPDATE-armored: the aggregate scans the
70M+ row main table for minutes while the table sits DELETEd-but-
uncommitted — a concurrent summary writer committing a key in that window
would otherwise kill the whole run with UniqueViolationError (observed
2026-09-12); the upsert absorbs it while the DELETE still purges stale
keys.

INCREMENTAL refresh (2026-12-08, monitor.sql_audit: the nightly full
recompute was 438s avg per rollup — a 102M-row scan + external-merge sort
for ~65K output rows). The runner passes the run's WRITTEN dates PER
GRAIN (pair grain: the registered target dates; industry grain: the
dates its step actually inserted — target dates plus catch-up dates) and
the aggregate reads ONLY those dates' rows through the (sec_type, date)
index (~28K rows/date vs 102M). Per-grain scoping is what keeps the
merge exact: every date in either set is strictly-unsummarized BY
CONSTRUCTION (a pair-grain target date is map-unregistered; an industry
target date likewise; an industry catch-up date carried no industry rows
before its rewrite — the step purges + rewrites stale ones), so:

  code summary  — per-pair MIN/MAX/COUNT over the new dates upserts with
                  LEAST/GREATEST merges and n_dates += (the counted-date
                  sets are disjoint from the new ones, so the sum is
                  exact); benchmarks arrays merge via unnest. Feeding a
                  map-registered date's fresh industry rows through the
                  PAIR set would double-count pair codes — hence the two
                  sets.
  weight rollup — code_sec_shared_weight is composition-snapshot-constant
                  across a pair's dates, so new rows of an existing pair
                  carry its stored weight; the upsert GREATESTs last_date
                  (and absorbs the recomputed weight harmlessly — a
                  composition edit mid-history converges it).

Pair/subject REMOVAL converges only through the FULL path (kept for
--force and the degenerate no-op states — an empty rollup or a pair grain
gone under a live weight rollup; the ordinary staleness repair routes
through the incremental DELTA instead — CrossStatsSummary.repair_*,
2026-12-09: the full recompute cost 434s per rollup and re-ran twice on
the 12-09 morning no-op after the 12-08 nightly empty-list bind crash).
"""
from __future__ import annotations

from typing import Optional

from _common.build_commons import truncate_table_async

from builds.cross_stats._perf import timed
from builds.cross_stats.config import (
    DATES_MAP_TABLE,
    SET_WORK_MEM_SQL,
    SUMMARY_TABLE,
    TABLE,
    WEIGHT_SUMMARY_TABLE,
)

import logging
logger = logging.getLogger(__name__)

# Grains hosted in cross_stats — the summary mirrors ALL of them ('etf' is
# reserved/empty today; DELETE+aggregate simply yields no rows for it).
_SUMMARY_SEC_TYPES = ("index", "industry", "etf")

_REFRESH_SQL = f"""
    INSERT INTO {SUMMARY_TABLE}
        (sec_type, code, first_date, last_date, n_dates, benchmarks)
    SELECT
        sec_type,
        code,
        MIN(date)                                            AS first_date,
        MAX(date)                                            AS last_date,
        COUNT(DISTINCT date)::int                            AS n_dates,
        ARRAY_AGG(DISTINCT benchmark_code ORDER BY benchmark_code)
                                                             AS benchmarks
    FROM {TABLE}
    WHERE sec_type = ANY($1::text[])
    GROUP BY sec_type, code
    ON CONFLICT (sec_type, code) DO UPDATE SET
        first_date = EXCLUDED.first_date,
        last_date  = EXCLUDED.last_date,
        n_dates    = EXCLUDED.n_dates,
        benchmarks = EXCLUDED.benchmarks
"""

# Latest row per pair — code_sec_shared_weight is composition-snapshot-
# constant across a pair's dates, so this reproduces the API's former
# DISTINCT ON (code) ... ORDER BY code, date DESC exactly.
_WEIGHT_REFRESH_SQL = f"""
    INSERT INTO {WEIGHT_SUMMARY_TABLE}
        (sec_type, benchmark_code, code, last_date, code_sec_shared_weight)
    SELECT DISTINCT ON (sec_type, benchmark_code, code)
        sec_type, benchmark_code, code, date, code_sec_shared_weight
    FROM {TABLE}
    WHERE sec_type = ANY($1::text[])
    ORDER BY sec_type, benchmark_code, code, date DESC
    ON CONFLICT (sec_type, benchmark_code, code) DO UPDATE SET
        last_date = EXCLUDED.last_date,
        code_sec_shared_weight = EXCLUDED.code_sec_shared_weight
"""

# Incremental arms: aggregate ONLY the run's newly-written dates per grain
# ($1 = the hosted grains — the same ANY($1::text[]) scoping the full
# paths bind; $2 = pair-grain dates, $3 = industry-grain dates) through
# the (sec_type, date) index and MERGE into the existing rollup rows. The
# per-grain date sets are strictly-unsummarized BY CONSTRUCTION (pair:
# target dates are unmapped; industry: target dates are unmapped and
# catch-up dates carry no prior industry rows), so n_dates += is exact
# and per-grain scoping keeps a map-registered date's fresh industry
# rows from double-counting pair codes. Benchmarks merge through unnest.
# An EMPTY per-grain date set binds as None — asyncpg cannot infer the
# element type of = ANY($n) from an empty list (the 2026-12-08 22:26
# nightly crash, service_audit #20105); date = ANY(NULL::date[]) matches
# nothing, the exact empty-set semantics.
_CODE_REFRESH_INCR_SQL = f"""
    WITH agg AS (
        SELECT sec_type, code,
               MIN(date)                 AS first_date,
               MAX(date)                 AS last_date,
               COUNT(DISTINCT date)::int AS n_dates,
               ARRAY_AGG(DISTINCT benchmark_code ORDER BY benchmark_code)
                                         AS benchmarks
        FROM {TABLE}
        WHERE sec_type = ANY($1::text[])
          AND ((sec_type = 'index' AND date = ANY($2::date[]))
            OR (sec_type = 'industry' AND date = ANY($3::date[])))
        GROUP BY sec_type, code
    )
    INSERT INTO {SUMMARY_TABLE}
        (sec_type, code, first_date, last_date, n_dates, benchmarks)
    SELECT a.sec_type, a.code, a.first_date, a.last_date, a.n_dates, a.benchmarks
    FROM agg a
    ON CONFLICT (sec_type, code) DO UPDATE SET
        first_date = LEAST({SUMMARY_TABLE}.first_date, EXCLUDED.first_date),
        last_date  = GREATEST({SUMMARY_TABLE}.last_date, EXCLUDED.last_date),
        n_dates    = {SUMMARY_TABLE}.n_dates + EXCLUDED.n_dates,
        benchmarks = (
            SELECT array_agg(DISTINCT b ORDER BY b)
            FROM unnest({SUMMARY_TABLE}.benchmarks || EXCLUDED.benchmarks) AS b
        )
"""

_WEIGHT_REFRESH_INCR_SQL = f"""
    WITH agg AS (
        SELECT DISTINCT ON (sec_type, benchmark_code, code)
            sec_type, benchmark_code, code, date AS last_date,
            code_sec_shared_weight
        FROM {TABLE}
        WHERE sec_type = ANY($1::text[])
          AND ((sec_type = 'index' AND date = ANY($2::date[]))
            OR (sec_type = 'industry' AND date = ANY($3::date[])))
        ORDER BY sec_type, benchmark_code, code, date DESC
    )
    INSERT INTO {WEIGHT_SUMMARY_TABLE}
        (sec_type, benchmark_code, code, last_date, code_sec_shared_weight)
    SELECT a.sec_type, a.benchmark_code, a.code, a.last_date,
           a.code_sec_shared_weight
    FROM agg a
    ON CONFLICT (sec_type, benchmark_code, code) DO UPDATE SET
        last_date = GREATEST({WEIGHT_SUMMARY_TABLE}.last_date, EXCLUDED.last_date),
        code_sec_shared_weight = EXCLUDED.code_sec_shared_weight
"""

# The no-op staleness repairs' delta: dates-map rows later than the
# rollup's own MAX(last_date) — exactly the unsummarized dates (see
# CrossStatsSummary.repair_code_summary for why they are safe to feed to
# BOTH per-grain sets). The ~1.8K-row map's PK and the rollup's
# (sec_type, code) PK serve both probes.
_CODE_STALE_DELTA_SQL = f"""
    SELECT d.date
    FROM {DATES_MAP_TABLE} d
    WHERE d.date > (
        SELECT MAX(last_date) FROM {SUMMARY_TABLE} WHERE sec_type = 'index')
    ORDER BY d.date
"""

_WEIGHT_STALE_DELTA_SQL = f"""
    SELECT d.date
    FROM {DATES_MAP_TABLE} d
    WHERE d.date > (
        SELECT MAX(last_date) FROM {WEIGHT_SUMMARY_TABLE} WHERE sec_type = 'index')
    ORDER BY d.date
"""


class CrossStatsSummary:
    """Conn-scoped summary-rollup maintenance (one asyncpg connection).

    Code motion of the former module-level conn-first functions: each keeps
    its name, SQL, sequencing, and log lines — the ``conn`` parameter
    became ``self.conn``. The SQL constants and the hosted-grain tuple stay
    module-level above.
    """

    def __init__(self, conn) -> None:
        self.conn = conn

    async def summary_is_stale(self) -> bool:
        """True when the summary needs a refresh on the no-op path.

        Stale = no summary rows for the pair grain while the main table has
        pair rows, or the summary's latest covered date lags the dates map
        (a newly written date is never registered before its pair rows land,
        so map MAX(date) == latest pair-grain date — see runner step 5).

        All probes are cheap: the summary check is a PK-grain count, the
        main-table existence probe short-circuits via the (sec_type, date)
        index, and the map max touches the ~1.7K-row map. A count(*) over
        the 70M+ row main table would defeat the no-op fast path.
        """
        n_summary = await self.conn.fetchval(
            f"SELECT count(*) FROM {SUMMARY_TABLE} WHERE sec_type = 'index'"
        )
        if n_summary:
            summary_max = await self.conn.fetchval(
                f"SELECT MAX(last_date) FROM {SUMMARY_TABLE} "
                f"WHERE sec_type = 'index'"
            )
            map_max = await self.conn.fetchval(f"SELECT MAX(date) FROM {DATES_MAP_TABLE}")
            return bool(
                summary_max is None
                or (map_max is not None and summary_max < map_max)
            )
        # Summary empty: stale only when the pair grain actually has rows.
        has_pair_rows = await self.conn.fetchval(
            f"SELECT 1 FROM {TABLE} WHERE sec_type = 'index' LIMIT 1"
        )
        return bool(has_pair_rows)

    async def refresh_code_summary(
        self,
        new_pair_dates: Optional[list] = None,
        new_industry_dates: Optional[list] = None,
    ) -> None:
        """Refresh the summary rows for all hosted grains.

        ``new_pair_dates=None`` (force rebuilds, no-op staleness repairs):
        the full DELETE + whole-table recompute — the only path that drops
        removed subjects/pairs. Otherwise the incremental merge — the
        aggregate reads only the run's newly-written dates per grain
        (``new_pair_dates`` = the pair grain's, ``new_industry_dates`` =
        the industry grain's — see the module docstring for why they are
        per-grain) and LEAST/GREATEST-merges into the existing rows.
        """
        with timed("code-summary"):
            if new_pair_dates is not None or new_industry_dates is not None:
                await self.conn.execute(
                    _CODE_REFRESH_INCR_SQL,
                    list(_SUMMARY_SEC_TYPES),
                    # Empty per-grain sets bind as None (not []) — see the
                    # incremental-arms comment above.
                    new_pair_dates or None,
                    new_industry_dates or None,
                )
            else:
                # The aggregate scans the full pair grain (70M+ rows) — the
                # same session tuning as the industry INSERT...SELECT.
                await self.conn.execute(SET_WORK_MEM_SQL)
                async with self.conn.transaction():
                    await self.conn.execute(
                        f"DELETE FROM {SUMMARY_TABLE} WHERE sec_type = ANY($1::text[])",
                        list(_SUMMARY_SEC_TYPES),
                    )
                    await self.conn.execute(_REFRESH_SQL, list(_SUMMARY_SEC_TYPES))
        n = await self.conn.fetchval(f"SELECT count(*) FROM {SUMMARY_TABLE}")
        mode = (f"incremental merge (pair {len(new_pair_dates or [])}, "
                f"industry {len(new_industry_dates or [])} new date(s))"
                if new_pair_dates is not None or new_industry_dates is not None
                else "full rebuild")
        logger.info(f"    -> code summary refreshed ({mode}): {n:,} rows in "
                    f"{SUMMARY_TABLE}")

    async def benchmark_weight_summary_is_stale(self) -> bool:
        """True when the benchmark-weight rollup needs a refresh on the no-op
        path.

        Same cheap probes as summary_is_stale (tiny rollup PK + dates map,
        plus one indexed pair-grain existence probe):
          - rollup empty + pair grain has rows → stale (first deployment).
          - pair grain EMPTY while the rollup holds rows → stale (a force
            truncate without a rewrite — the refresh re-empties it).
          - rollup MAX(last_date) < map MAX(date) → a new date was written
            (never registered before its pair rows land).
        """
        n_rollup = await self.conn.fetchval(
            f"SELECT count(*) FROM {WEIGHT_SUMMARY_TABLE} "
            f"WHERE sec_type = 'index'"
        )
        has_pair_rows = await self.conn.fetchval(
            f"SELECT 1 FROM {TABLE} WHERE sec_type = 'index' LIMIT 1"
        )
        if n_rollup:
            if not has_pair_rows:
                return True
            rollup_max = await self.conn.fetchval(
                f"SELECT MAX(last_date) FROM {WEIGHT_SUMMARY_TABLE} "
                f"WHERE sec_type = 'index'"
            )
            map_max = await self.conn.fetchval(f"SELECT MAX(date) FROM {DATES_MAP_TABLE}")
            return bool(
                rollup_max is None
                or (map_max is not None and rollup_max < map_max)
            )
        return bool(has_pair_rows)

    async def refresh_benchmark_weight_summary(
        self,
        new_pair_dates: Optional[list] = None,
        new_industry_dates: Optional[list] = None,
    ) -> None:
        """Refresh the latest-weight rollup for all hosted grains.

        Same mode split as refresh_code_summary: the per-grain date sets
        ride the incremental merge (weights are snapshot-constant, so
        only last_date moves for existing pairs); ``None`` keeps the full
        DELETE + recompute.
        """
        with timed("benchmark-weight-summary"):
            if new_pair_dates is not None or new_industry_dates is not None:
                await self.conn.execute(
                    _WEIGHT_REFRESH_INCR_SQL,
                    list(_SUMMARY_SEC_TYPES),
                    # Empty per-grain sets bind as None (not []) — see the
                    # incremental-arms comment above.
                    new_pair_dates or None,
                    new_industry_dates or None,
                )
            else:
                await self.conn.execute(SET_WORK_MEM_SQL)
                async with self.conn.transaction():
                    await self.conn.execute(
                        f"DELETE FROM {WEIGHT_SUMMARY_TABLE} "
                        f"WHERE sec_type = ANY($1::text[])",
                        list(_SUMMARY_SEC_TYPES),
                    )
                    await self.conn.execute(_WEIGHT_REFRESH_SQL, list(_SUMMARY_SEC_TYPES))
        n = await self.conn.fetchval(f"SELECT count(*) FROM {WEIGHT_SUMMARY_TABLE}")
        mode = (f"incremental merge (pair {len(new_pair_dates or [])}, "
                f"industry {len(new_industry_dates or [])} new date(s))"
                if new_pair_dates is not None or new_industry_dates is not None
                else "full rebuild")
        logger.info(f"    -> benchmark weight summary refreshed ({mode}): "
                    f"{n:,} rows in {WEIGHT_SUMMARY_TABLE}")

    async def repair_code_summary(self) -> None:
        """Repair a stale code summary on the no-op path — incrementally.

        Stale here means the summary lags the dates map (the staleness
        probe): the delta — map rows later than the summary's own
        MAX(last_date) — is exactly the unsummarized dates. A summary
        merge covers a date's pair AND industry rows in the same statement
        (the per-grain arms), so a date past the summary's max has NEITHER
        grain summarized: the run that wrote it died before its refresh,
        and feeding the delta to BOTH per-grain date sets merges each
        grain exactly once (n_dates += stays exact). The delta probe rides
        the ~1.8K-row map + the rollup PKs; the merge then reads only
        those dates through the (sec_type, date) index (~1s vs the 434s
        full rebuild).

        The full DELETE + recompute stays for --force (the only
        pair-removal-converging path) and for the empty-summary first
        deployment (the delta would be the whole map — the one full pass
        is cheaper).
        """
        summary_max = await self.conn.fetchval(
            f"SELECT MAX(last_date) FROM {SUMMARY_TABLE} WHERE sec_type = 'index'"
        )
        if summary_max is None:
            await self.refresh_code_summary()
            return
        delta = [r["date"] for r in await self.conn.fetch(_CODE_STALE_DELTA_SQL)]
        logger.info(f"    -> code summary stale; incremental delta repair "
                    f"({len(delta)} map date(s) past {summary_max})...")
        await self.refresh_code_summary(
            new_pair_dates=delta, new_industry_dates=delta)

    async def repair_benchmark_weight_summary(self) -> None:
        """Repair a stale benchmark-weight rollup on the no-op path.

        Same delta repair as repair_code_summary when the staleness is the
        rollup lagging the map (weights are snapshot-constant, so only
        last_date moves for existing pairs). The rollup's OTHER stale
        states keep the full path — the incremental merge adds rows, it
        never removes them: the rollup itself empty (first deployment), or
        the pair grain gone under a live rollup (a force truncate without
        a rewrite — the refresh re-empties it).
        """
        rollup_max = await self.conn.fetchval(
            f"SELECT MAX(last_date) FROM {WEIGHT_SUMMARY_TABLE} "
            f"WHERE sec_type = 'index'"
        )
        has_pair_rows = await self.conn.fetchval(
            f"SELECT 1 FROM {TABLE} WHERE sec_type = 'index' LIMIT 1"
        )
        if rollup_max is None or not has_pair_rows:
            await self.refresh_benchmark_weight_summary()
            return
        delta = [r["date"] for r in await self.conn.fetch(_WEIGHT_STALE_DELTA_SQL)]
        logger.info(f"    -> benchmark weight summary stale; incremental "
                    f"delta repair ({len(delta)} map date(s) past "
                    f"{rollup_max})...")
        await self.refresh_benchmark_weight_summary(
            new_pair_dates=delta, new_industry_dates=delta)
