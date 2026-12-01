"""Runner for the industry-attributions step (run_attributions).

Orchestrates the write phase: guard/preview probes, mode resolution
(force rebuild / incremental missing dates / in-place date repair), the
once-per-run warm-up staging, force-mode truncate/index DDL, the
date-batched INSERTs with replica-lag throttling between batches,
analysis-identity upserts, and the sanity summary.

WHY THIS SHAPE (2026-11-26). Two properties of the former runner turned
every interruption into a multi-hour catch-up:

  * each date batch re-derived the whole warm-up chain (see
    sql_broad_market), so a rebuild cost 11-17 h and a killed run resumed
    at the same per-batch price;
  * a rebuild TRUNCATED first, so a run killed during those hours left
    the table gutted (2026-11-20 and 2026-11-24) and the incremental path
    then had to re-create 900-1,600 dates.

Now the chain is staged ONCE per run and the batches are cheap; the
warm-up runs BEFORE a force truncate, so the empty-table window is only
the write loop; and a NULL-rolling repair no longer force-rebuilds — it
re-derives exactly the affected dates, each batch swapped atomically.
"""
from __future__ import annotations

import datetime
import time
from typing import List, Optional, Set, Tuple

from _common.build_commons import (
    truncate_table_async,
)
from _common.db_commons import (
    DEFAULT_MAX_REPLICA_LAG_MB,
    _wait_for_replica_lag_async,
)
from _common.sql_views import render_sql_view
from _common.sql_writes import render_sql_write
from analysis._common import upsert_analysis_identity
from analysis.market_beta.attributions.config import (
    ANALYSIS_DESCRIPTION,
    ANALYSIS_NAME,
    ANALYZE_TABLE_SQL,
    MAP_TABLE,
    SET_MAINTENANCE_WORK_MEM_SQL,
    SET_WORK_MEM_SQL,
    TABLE,
    _CREATE_SECONDARY_INDEX_DDL,
    _SECONDARY_INDEXES,
)
from analysis.market_beta.attributions.queries import (
    fetch_incremental_lookback_date,
    find_missing_attribution_dates,
)
from analysis.market_beta.attributions.sql_broad_market import (
    MERGED_BROAD_MARKET_INSERT_SQL,
)
from analysis.market_beta.attributions.sql_equal import (
    EQUAL_INSERT_SQL_INCREMENTAL,
)
from analysis.market_beta.attributions.sql_member_index import (
    MEMBER_INDEX_INSERT_SQL_INCREMENTAL,
    MEMBER_INDEX_MAP_POPULATE_SQL,
)
from analysis.market_beta.attributions.warmup import (
    AttributionWarmup,
)

import logging
logger = logging.getLogger(__name__)

# Date-batch sizes (rows per COMMIT — the bulk-write rule's ~100K-row
# target; ~3.5K broad-market + ~0.3K member-index + ~3.8K equal rows per
# date at the current 71 industries x 50 benchmarks grid).
#   plain path: each INSERT is its own statement / commit, so 20 dates
#   keeps the largest (equal-variant) commit at ~76K rows.
#   replace path: ONE transaction purges AND re-inserts the batch's
#   dates, so 12 dates is ~91K rows each way.
_INSERT_DATE_BATCH = 20
_REPLACE_DATE_BATCH = 12

# Incremental writes above this row count refresh the planner stats
# (db_commons bulk-write rule — stale statistics turn value-blind
# prepared-statement readers into seq scans). A backfill-scale
# incremental (e.g. the recompute after a killed force run) must not
# leave the table un-analyzed; the daily 1-2-date inserts stay under it
# and skip the pass.
_ANALYZE_INCREMENTAL_MIN_ROWS = 100_000

# The date-batched write loop logs a progress line every N batches (the
# loop is otherwise silent — the old runner logged once per phase).
_PROGRESS_EVERY = 10


async def run_attributions(
    conn,
    *,
    target_dates: Optional[Set[datetime.date]] = None,
    force: bool = False,
    repair_dates: Optional[Set[datetime.date]] = None,
    max_replica_lag_mb: float | None = DEFAULT_MAX_REPLICA_LAG_MB,
) -> Set[datetime.date]:
    """Run the industry-attribution aggregation pipeline.

    Reuses the caller's DB connection (does not open/close its own) so the
    sentiments + correlations + attributions steps form a single
    atomic-ish batch.

    ALL-AT-ONCE (no per-industry loop): the broad-market weights AND the
    non_this_industry_* columns come from one warm-up staging pass plus
    date-batched INSERT...SELECTs, the member-index rows come from one
    map populate + one expansion INSERT per batch, and the equal variant
    is one INSERT...SELECT per batch. A ``work_mem`` bump keeps the hash
    aggregates in memory.

    STAGED WARM-UP, ONE PASS PER RUN: the expensive half (stock returns,
    the shared-portfolio GROUP BY, the rolling windows) is staged into
    session temp tables over [lookback, last target date] by
    AttributionWarmup — see sql_broad_market for why the former
    per-batch re-derivation made a rebuild an 11-17 h job.

    PHASED, not one mega-transaction: each date batch commits on its own
    (one statement per INSERT; one transaction per batch in the replace
    path) with a replica-lag throttle pause between batches. The old
    single transaction kept one snapshot alive for minutes and gave the
    standby no catch-up point — in the bulk-load regime the primary
    out-generated the replica's replay and the slot retained tens of GB
    of WAL.

    THREE MODES
      force            — TRUNCATE both tables + drop the secondary index,
                         then write every source date. The warm-up is
                         staged FIRST, so the table is empty only for the
                         cheap write loop (it used to be truncated and
                         then stay empty for the whole 11-17 h rebuild).
      incremental      — ``target_dates`` are pruned to dates with
                         missing primary-key rows (find_missing_attribution_dates:
                         per (date, industry) unit — a half-written date is
                         not "covered") and inserted; ON CONFLICT DO
                         NOTHING makes a racing writer's identical row a
                         no-op instead of a crash (2026-11-20
                         UniqueViolation incident).
      repair           — ``repair_dates`` are dates whose STORED rows are
                         re-derived in place: each batch is ONE transaction
                         (purge the batch's dates, then the three INSERTs),
                         so readers never see a date without rows and a run
                         killed mid-repair leaves the not-yet-repaired dates
                         detectable again — no truncate, nothing to catch up.
      A run may be incremental AND repairing: the date axis is the union
      and only batches holding a repair date take the transactional path.
      With neither target nor repair dates (and force off) the step falls
      back to the full rebuild.

    Pipeline
      1. Guard: if BOTH the stats.cross_stats industry grain is empty AND
         there are no member indices with composition data, exit gracefully.
      2. Preview: report distinct industries x benchmarks + member indices.
      3. Resolve the date axis (mode).
      4. Stage the warm-up (once per run — before any truncate).
      5. Force: TRUNCATE both tables + DROP secondary index (otherwise:
         crash-safe index guard); authoritative member-index map rebuild.
      6. Date-batched writes (broad-market, member-index, equal-variant).
      7. ANALYZE (backfill-scale in-place write) / index rebuild + ANALYZE
         (force).
      8. Upsert analysis.analysis_identity; sanity summary.

    Args:
        target_dates: when non-empty (and force=False), only rows whose
            date is in this set are inserted (incremental mode); dates
            already present in the table are pruned.
        force: when True, truncate the tables first and recompute all rows.
        repair_dates: dates whose stored rows are re-derived in place
            (repair mode) — e.g. find_rolling_backfill_dates.
        max_replica_lag_mb: pause between batches while the standby's
            replay lag exceeds this (None disables).

    Returns:
        The dates this run wrote — every date of the resolved axis. The
        caller hands them to the hypes_and_drains step so rankings are
        refreshed for dates whose attributions rows CHANGED, not only for
        dates that had no ranking yet.
    """
    t0 = time.time()
    logger.info("\n" + "=" * 78)
    logger.info("  INDUSTRY ATTRIBUTIONS (internal step of market_beta)")
    logger.info("=" * 78)

    replace_dates: Set[datetime.date] = set(repair_dates or ())
    rebuild = force or not (target_dates or replace_dates)
    if force:
        logger.info("    mode: FORCE (full recompute)")
    elif rebuild:
        logger.info("    mode: FULL recompute (no target dates supplied)")
    elif replace_dates:
        logger.info(f"    mode: in-place repair ({len(replace_dates)} "
              f"date(s) re-derived — no truncate)")
    else:
        logger.info(f"    mode: incremental ({len(target_dates)} target dates)")

    # ---- Step 1: guard — check upstream + member-index availability --
    # The broad-market INSERT needs the stats.cross_stats INDUSTRY grain
    # (built by builds.cross_stats from the pair rows); the
    # member-index INSERT only needs sec_composition. Only exit if BOTH
    # are empty (nothing to materialize at all).
    # Views: analysis/market_beta/attributions/queries/count_source and
    # .../count_member_indices.
    view_src = render_sql_view(
        "analysis/market_beta/attributions/queries/count_source",
    )
    view_members = render_sql_view(
        "analysis/market_beta/attributions/queries/count_member_indices",
    )
    n_src = await conn.fetchval(view_src.sql)
    n_members = await conn.fetchval(view_members.sql)
    if not n_src and not n_members:
        logger.info("\n[a1/6] stats.cross_stats has no industry rows AND "
              "no member indices with composition data — nothing to "
              "materialize. Skipping attributions step.")
        return set()
    logger.info(f"\n[a1/6] Source stats.cross_stats (sec_type='industry'): "
          f"{n_src:,} industry-grain rows | {n_members} non-broad member "
          f"indices with composition data.")

    # ---- Step 2: preview dimensions ----------------------------------
    # Views: analysis/market_beta/attributions/queries/preview_dimensions
    # and .../preview_member_dimensions.
    logger.info("\n[a2/6] Previewing output dimensions...")
    view_dims = render_sql_view(
        "analysis/market_beta/attributions/queries/preview_dimensions",
    )
    dims = await conn.fetchrow(view_dims.sql)
    n_industries = dims["n_industries"] if dims else 0
    n_benchmarks = dims["n_benchmarks"] if dims else 0
    logger.info(f"      broad-market: {n_industries} industries x {n_benchmarks} "
          f"benchmarks (max {n_industries * n_benchmarks:,} pairs, "
          f"materialized per date where member indices have data)")
    view_mdims = render_sql_view(
        "analysis/market_beta/attributions/queries/preview_member_dimensions",
    )
    mdims = await conn.fetchrow(view_mdims.sql)
    n_md_ind = mdims["n_industries"] if mdims else 0
    n_md_mem = mdims["n_member_indices"] if mdims else 0
    logger.info(f"      member-index: {n_md_ind} industries x {n_md_mem} "
          f"non-broad member indices")

    # ---- Step 3: resolve the date axis --------------------------------
    if rebuild:
        # The SELECT lives in the sql view
        # analysis/market_beta/attributions/runner/force_mode_date_axis
        # (the source grain's own dates).
        view_axis = render_sql_view(
            "analysis/market_beta/attributions/runner/force_mode_date_axis",
        )
        phase_dates: List[datetime.date] = [
            r["date"] for r in await conn.fetch(view_axis.sql)]
        replace_dates = set()  # the truncate rewrites every date anyway
        logger.info(f"\n[a3/6] Full-rebuild date axis: {len(phase_dates)} "
              f"source dates")
        if not phase_dates:
            logger.info("    -> no source dates — nothing to materialize.")
            logger.info(f"\n  attributions wall time: {time.time() - t0:.1f}s")
            return set()
    else:
        keep: Set[datetime.date] = set()
        if target_dates:
            # Plain INSERT (ON CONFLICT DO NOTHING) only ever adds rows:
            # drop the target dates the table already covers (--with-corr
            # window-end dates the table already has, ...). Their stored
            # values are deterministic functions of the same source data,
            # so skipping is a no-op refresh for free.
            missing = await find_missing_attribution_dates(conn)
            keep = set(target_dates) & missing
            dropped = len(target_dates) - len(keep)
            if dropped:
                logger.info(f"    -> pruned {dropped} target date(s) already "
                      f"covered by {TABLE}")
        phase_dates = sorted(keep | replace_dates)
        if not phase_dates:
            logger.info("    -> all target dates already present — nothing to do.")
            logger.info(f"\n  attributions wall time: "
                  f"{time.time() - t0:.1f}s")
            return set()
        logger.info(f"\n[a3/6] {len(phase_dates)} date(s) to materialize "
              f"({phase_dates[0]} .. {phase_dates[-1]})"
              + (f", {len(replace_dates)} of them replacing stored rows"
                 if replace_dates else ""))

    # Session-level work_mem bump applies to the staging and every batch
    # (a plain SET inside a transaction would revert at its commit).
    await conn.execute(SET_WORK_MEM_SQL)

    async def _throttle() -> None:
        # Batch boundary: pause while the streaming standby's replay lag
        # exceeds ``max_replica_lag_mb`` — the slot's WAL bound advances
        # between batches instead of a minutes-long transaction pinning it.
        if max_replica_lag_mb is not None:
            await _wait_for_replica_lag_async(conn, max_replica_lag_mb)

    # The warm-up is staged before ANY truncate: a failure or a kill
    # during the expensive pass leaves the stored table untouched.
    warmup = AttributionWarmup(
        conn,
        target_dates=phase_dates,
        lookback_date=await fetch_incremental_lookback_date(
            conn, phase_dates[0]),
    )
    n_broad = n_member = n_eq = n_purged = 0
    try:
        await warmup.stage()

        # ---- Step 5a: truncate (force) / in-place index guard ---------
        if rebuild:
            logger.info(f"\n[a5/6] Truncating {TABLE} + {MAP_TABLE} "
                  f"(full recompute)...")
            async with conn.transaction():
                await truncate_table_async(conn, TABLE)
                await truncate_table_async(conn, MAP_TABLE)
                logger.info(f"      Dropping {len(_SECONDARY_INDEXES)} secondary "
                      f"index(es) (force-mode optimization, PK kept)...")
                for idx_name in _SECONDARY_INDEXES:
                    await conn.execute(
                        f"DROP INDEX IF EXISTS analysis.{idx_name}")
            await conn.execute(SET_MAINTENANCE_WORK_MEM_SQL)
        else:
            logger.info("\n[a5/6] In-place — no truncate (new dates are "
                  "pruned to absent ones; repaired dates are swapped per "
                  "batch).")
            # Crash-safe secondary-index guard: a force run killed before
            # its end-of-run index rebuild leaves the table without the
            # secondary index, and this path historically never repaired
            # it (2026-11-24 SIGKILL incident: every later incremental run
            # silently kept the PK-only layout). Verify + repair BEFORE the
            # writes; the steady state (index present) pays one catalog
            # probe and skips the DDL entirely.
            view_idx = render_sql_view(
                "analysis/market_beta/attributions/queries/secondary_indexes",
            )
            present = {r["indexname"] for r in await conn.fetch(view_idx.sql)}
            missing_idx = [n for n in _SECONDARY_INDEXES if n not in present]
            if missing_idx:
                logger.info(f"      Repairing {len(missing_idx)} secondary "
                            f"index(es) missing from {TABLE} (left by an "
                            f"interrupted force run): "
                            f"{', '.join(missing_idx)}...")
                for idx_ddl in _CREATE_SECONDARY_INDEX_DDL:
                    await conn.execute(idx_ddl)

        # ---- Step 5b: member-index map (authoritative rebuild) --------
        # TRUNCATE + repopulate in one transaction (both modes — the map
        # is ~260 rows, so the rebuild is cheap). A stale pair (an index
        # that left the industry, or a code that became a broad-market
        # benchmark) would otherwise keep re-inserting member-grain rows
        # the broad-market INSERT now owns.
        async with conn.transaction():
            await truncate_table_async(conn, MAP_TABLE)
            n_map = _parse_insert_count(
                await conn.execute(MEMBER_INDEX_MAP_POPULATE_SQL))
        logger.info(f"      member-index map rebuilt: {n_map:,} rows")

        # ---- Step 6: date-batched writes ------------------------------
        # Each batch writes all three row classes for its dates (a date
        # is complete — broad-market + member-index + equal-variant — as
        # soon as its batch commits). ON CONFLICT DO NOTHING on the PK
        # everywhere: a racing writer (a stopped-but-still-committing
        # previous run — its pending SIGTERM does not fire while asyncpg
        # awaits a long statement — or a killed run's partially-committed
        # batches) can already hold a target-date row, and the stored
        # values are deterministic functions of the same source data.
        date_batch = (_REPLACE_DATE_BATCH if replace_dates
                      else _INSERT_DATE_BATCH)
        n_batches = (len(phase_dates) + date_batch - 1) // date_batch
        logger.info(f"\n[a6/6] Date-batched writes ({len(phase_dates)} dates "
              f"in {n_batches} batch(es) of {date_batch}; broad-market + "
              f"member-index + equal-variant per batch"
              + ("; batches holding a repair date swap atomically"
                 if replace_dates else "") + ")...")
        t_writes = time.time()
        for i, batch in enumerate(_date_batches(phase_dates, date_batch), 1):
            await _throttle()
            if replace_dates.isdisjoint(batch):
                b, m, e = await _insert_date_batch(conn, batch, broad=n_src > 0)
            else:
                # Replace path: purge + the three INSERTs in ONE
                # transaction (sql write action
                # .../runner/industry_attributions/purge_dates).
                purge = render_sql_write(
                    "analysis/market_beta/attributions/runner/"
                    "industry_attributions/purge_dates",
                    batch,
                )
                async with conn.transaction():
                    n_purged += _parse_row_count(await conn.execute(
                        purge.sql, *purge.params))
                    b, m, e = await _insert_date_batch(
                        conn, batch, broad=n_src > 0)
            n_broad += b
            n_member += m
            n_eq += e
            if i % _PROGRESS_EVERY == 0 or i == n_batches:
                logger.info(f"      batch {i}/{n_batches}: dates "
                      f"{batch[0]} .. {batch[-1]} | broad-market "
                      f"{n_broad:,} . member {n_member:,} . equal "
                      f"{n_eq:,} rows"
                      + (f" . purged {n_purged:,}" if n_purged else "")
                      + f" ({time.time() - t_writes:.1f}s)")
        if not n_src:
            logger.info("      -> broad-market INSERT SKIPPED (no "
                  "broad-market source data).")
    finally:
        await warmup.drop()

    # ---- Step 7: planner stats / index rebuild ------------------------
    # A backfill-scale incremental (post-crash recompute, whole-history
    # repair) can insert millions of rows and historically left stale
    # statistics behind.
    n_written = n_broad + n_member + n_eq
    if not rebuild:
        if n_written >= _ANALYZE_INCREMENTAL_MIN_ROWS:
            await conn.execute(ANALYZE_TABLE_SQL)
            logger.info(f"\n      ANALYZE {TABLE} done (wrote {n_written:,} rows)")
    else:
        # The index was DROPPED above so the INSERTs paid zero index
        # maintenance; rebuild it in one bulk build + refresh planner
        # stats.
        await _throttle()
        t_idx = time.time()
        logger.info(f"\n      Recreating {len(_SECONDARY_INDEXES)} secondary "
              f"index(es) (bulk build, maintenance_work_mem=512MB)...")
        for idx_ddl in _CREATE_SECONDARY_INDEX_DDL:
            await conn.execute(idx_ddl)
        logger.info(f"      indexes rebuilt in {time.time() - t_idx:.1f}s")
        await conn.execute(ANALYZE_TABLE_SQL)
        logger.info(f"      ANALYZE {TABLE} done")

    # Upsert analysis_identity for the mapping table.
    await upsert_analysis_identity(
        conn,
        name="industry_member_index_map",
        detail_name="industry_member_index_map",
        description=(
            "Pre-computed mapping of each industry to its NON-BROAD "
            "member indices, with composition-derived shared weights "
            "frozen at the latest sec_composition snapshot. Used to "
            "fast-track analysis.industry_attributions population."
        ),
    )

    # ---- Step 8: upsert analysis_identity + sanity summary ------------
    await upsert_analysis_identity(
        conn,
        name=ANALYSIS_NAME,
        detail_name=ANALYSIS_NAME,
        description=ANALYSIS_DESCRIPTION,
    )
    # The SELECT lives in the sql view
    # analysis/market_beta/attributions/runner/summary_by_benchmark.
    view = render_sql_view(
        "analysis/market_beta/attributions/runner/summary_by_benchmark",
    )
    summary = await conn.fetch(view.sql)
    logger.info("\n      Summary by (benchmark_code, attribution_type) "
          "[top 40, broad-market first]:")
    for r in summary:
        tag = "BROAD" if r["is_broad"] else "MEMBER"
        logger.info(f"        {r['benchmark_code']:8s} [{tag}] "
              f"{r['attribution_type']:11s}: "
              f"{r['n_rows']:>9,} rows . {r['n_industries']:>3d} ind . "
              f"{r['first_date']} -> {r['last_date']} . "
              f"avg_isw={r['avg_isw']} avg_bsw={r['avg_bsw']} . "
              f"zero_overlap={r['n_zero_overlap']:,}")

    logger.info(f"\n  attributions wall time: {time.time() - t0:.1f}s")
    return set(phase_dates)


async def _insert_date_batch(
    conn, batch: List[datetime.date], *, broad: bool,
) -> Tuple[int, int, int]:
    """Write one date batch's three row classes; returns their row counts.

    (broad-market, member-index, equal-variant). The equal-variant copies
    the batch's trading_amt rows, so it must run after the first two.
    """
    n_broad = 0
    if broad:
        # Reads the staged warm-up rows (AttributionWarmup); $1 = dates.
        n_broad = _parse_insert_count(await conn.execute(
            MERGED_BROAD_MARKET_INSERT_SQL, batch))
    n_member = _parse_insert_count(await conn.execute(
        MEMBER_INDEX_INSERT_SQL_INCREMENTAL, batch))
    n_eq = _parse_insert_count(await conn.execute(
        EQUAL_INSERT_SQL_INCREMENTAL, batch))
    return n_broad, n_member, n_eq


def _date_batches(dates: List[datetime.date], size: int):
    """Split the date axis into ~size-date batches — each batch is a
    small set of INSERT..SELECT statements (ONE commit each; ONE
    transaction altogether in the replace path), so a full-history
    rebuild commits ~100K-row chunks instead of retaining the whole
    table's WAL behind one statement (the bulk-write rule)."""
    for i in range(0, len(dates), size):
        yield dates[i:i + size]


def _parse_row_count(status: str) -> int:
    """Parse the affected-row count from an asyncpg status string.

    ``Connection.execute`` returns e.g. ``"INSERT 0 18128883"`` /
    ``"DELETE 14150"`` / ``"SELECT 18128883"`` (CREATE TABLE AS). The
    last token is the count; 0 when the status can't be parsed.
    """
    if not status:
        return 0
    try:
        return int(status.rsplit(" ", 1)[-1])
    except ValueError:
        return 0


_parse_insert_count = _parse_row_count
