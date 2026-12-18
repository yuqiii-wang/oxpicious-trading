"""builds.cross_stats runner — orchestrates the pair + industry grains.

``CrossStatsRunner.run(*, force)`` (the former run_cross_stats):
  0. Composition preflight gate: stats.sec_composition (source_type=
     'index') must hold holdings — the whole cross primitive is derived
     from compositions. Missing → exit(1) with the exact remediation
     command (run `python -m builds.index` phase 1 first).
  1. Force: TRUNCATE stats.cross_stats (+ dates map; drop the secondary
     (sec_type, date) index — post-created after the bulk COPY).
     Incremental: detect missing dates (stats.index_identity vs the tiny
     dates map) and early-return when up to date. A missing date is
     written only once its closes are complete — held while the CSIndex
     EOD (which lands the day after the SSE one) is still missing, since
     the dates map registers a date on its FIRST write and it is never
     revisited (the completeness gate, config.DATE_CLOSE_QUORUM_PCT).
  2. PAIR grain: fetch weights/closes → build_and_insert
     (chunked COPY; corr OFF — see run_corr_update).
  3. INDUSTRY grain: one INSERT...SELECT (FULL after truncate /
     INCREMENTAL for target dates + catch-up dates where pair rows
     exist but industry rows do not). A target date that still holds
     industry rows (it is missing from the dates map, so they are
     leftovers — a date unregistered for a rebuild) has them purged
     first, so an unregistered date is rewritten in BOTH grains.
  4. Register written dates in the map + post-create the secondary index,
     then refresh the API-facing rollups (stats.cross_stats_code_summary
     + stats.cross_stats_benchmark_weight_summary).

``CrossStatsRunner.run_corr_update()`` (the ``--corr`` sub-command)
recomputes corr_20d/60d/252d for grid dates and upserts them onto
existing rows (payload = 4 PK cols + 3 corr cols; base columns never
touched).

``run_offset_backfill(conn)`` stays a module-level function (one-off /
backfill convention), as does the ``run_cross_stats`` delegating wrapper
(external import contract — analysis.market_beta.__main__).

Self-manages target_dates (like the migrated sec_alloc producer): the
downstream attributions step requires cross_stats to be fully current
for its target dates regardless of the caller's state.
"""
from __future__ import annotations

import datetime
import sys
import time
from typing import Dict, List, Optional, Set, Tuple

import pandas as pd

from _common.build_commons import (
    truncate_table_async,
    fetch_codes_with_recent_data_async,
    RECENT_TRADING_DAYS,
    recent_trading_day_cutoff,
)
from _common.db_commons import (
    DEFAULT_MAX_REPLICA_LAG_MB,
    _wait_for_replica_lag_async,
    chunked_purge_async,
    get_routed_connection_async,
)
from _common.sql_views import render_sql_view

from builds.cross_stats._perf import timed, print_declared_blockers
from builds.cross_stats.config import (
    CORR_WINDOWS,
    DATES_MAP_TABLE,
    DATE_CLOSE_QUORUM_PCT,
    DATE_CLOSE_REF_DAYS,
    DATE_HOLD_PATIENCE_BD,
    SEC_TYPE_DATE_INDEX,
    SEC_TYPE_DATE_INDEX_SQL,
    SET_WORK_MEM_SQL,
    SUMMARY_TABLE,
    TABLE,
    WEIGHT_SUMMARY_TABLE,
)
from builds.cross_stats.fetch import CrossStatsFetcher
from builds.cross_stats.compute import build_and_insert
from builds.cross_stats.compute._gpu_corr import fetch_corr_grid_dates
from builds.cross_stats._industry import (
    INDUSTRY_INSERT_SQL_FULL,
    INDUSTRY_INSERT_SQL_INCREMENTAL,
)
from builds.cross_stats._pair_offsets import (
    PAIR_OFFSET_BACKFILL_SQL,
    PAIR_WEIGHTED_UPDATE_SQL_FULL,
    PAIR_WEIGHTED_UPDATE_SQL_INCREMENTAL,
)
from builds.cross_stats._summary import CrossStatsSummary

import logging
logger = logging.getLogger(__name__)

# Date-batch sizes for the FULL-mode date-scoped writes (rows/commit
# bounding — the pair grain runs ~28K rows/date; the industry grain
# fewer; each batch commits ~100K rows, the commit-chunk target).
_UPDATE_DATE_BATCH = 4
_INDUSTRY_DATE_BATCH = 10


def classify_target_dates(
    dates: Set[datetime.date],
    n_by_date: Dict[datetime.date, int],
    n_broad_by_date: Dict[datetime.date, int], *,
    since: datetime.date, impatient: datetime.date, reference: int,
) -> Tuple[Set[datetime.date], List[Tuple[datetime.date, int, int]],
           List[Tuple[datetime.date, int, int]]]:
    """The completeness gate's decision, pure — see
    :meth:`CrossStatsRunner._gate_target_dates`, which fetches the counts
    and owns the ``since`` / ``impatient`` / ``reference`` definitions.

    ``n_by_date`` = index codes with a close per date, ``n_broad_by_date``
    = the broad-market benchmarks among them. Returns (writable,
    held_back, best_effort) with the held / forced entries as (date,
    n_close, reference). ``reference`` 0 (no closes in the window at all)
    judges nothing: a date with a broad close is then writable.
    """
    # Integer ceil of reference * PCT / 100 — exact (0.95 * n in float
    # rounds 19.000000000000004 up to 20).
    floor = (reference * DATE_CLOSE_QUORUM_PCT + 99) // 100
    writable: Set[datetime.date] = set()
    held: List[Tuple[datetime.date, int, int]] = []
    forced: List[Tuple[datetime.date, int, int]] = []
    for d in sorted(dates):
        n = n_by_date.get(d, 0)
        # Without a broad benchmark close the pair grain cannot emit a
        # single row for the date (every subject is crossed with the
        # broad benchmarks) — a holiday placeholder, whatever else traded.
        if not n or not n_broad_by_date.get(d, 0):
            continue
        if d < since or not reference:
            writable.add(d)
        elif n >= floor:
            writable.add(d)
        elif d <= impatient:
            forced.append((d, n, reference))
            writable.add(d)
        else:
            held.append((d, n, reference))
    return writable, held, forced


class CrossStatsRunner:
    """Conn-scoped orchestrator for the cross_stats pair + industry grains
    (one asyncpg connection).

    Code motion of the former module-level conn-first functions: each keeps
    its name, SQL, sequencing, and log lines — the ``conn`` parameter
    became ``self.conn``, and internal fetch/summary calls route through
    the composed :class:`CrossStatsFetcher` / :class:`CrossStatsSummary`
    instances. ``run_offset_backfill`` stays module-level below (one-off /
    backfill convention).
    """

    def __init__(self, conn) -> None:
        self.conn = conn
        # The fetcher carries no write conn — its reads are all SOURCE
        # reads and self-route through the lag-gated read path.
        self.fetcher = CrossStatsFetcher()
        self.summary = CrossStatsSummary(conn)

    # ---------------------------------------------------------------------------
    #  Preflight gates + dates map
    # ---------------------------------------------------------------------------
    async def check_composition_present(self) -> int:
        """Composition preflight gate (Phase-0 of the refactor plan).

        Returns the number of index holdings rows. Exits(1) when zero —
        every shared weight here derives from stats.sec_composition.

        SOURCE read (another pipeline's table) — rides the lag-gated routed
        read path, not the build's write connection.
        """
        gate_sql = """
        SELECT count(*) FROM stats.sec_composition
        WHERE source_type = 'index' AND stock_code IS NOT NULL
    """
        async with get_routed_connection_async(gate_sql) as rc:
            n = await rc.fetchval(gate_sql)
        n = int(n or 0)
        if n == 0:
            logger.info(
                "\n[COMPOSITION GATE] stats.sec_composition has NO index "
                "holdings (source_type='index', stock_code IS NOT NULL).\n"
                "  cross_stats is entirely composition-derived — run the "
                "composition build FIRST:\n"
                "    wsl -d Ubuntu-22.04 -- bash -lc \"source "
                "~/miniconda3/etc/profile.d/conda.sh && conda activate base "
                "&& cd /mnt/e/oxpicious-trading && python -m builds.index\"\n",
            )
            sys.exit(1)
        return n

    async def _backfill_dates_map_if_stale(self) -> None:
        """One-time guard: map empty but main table has PAIR rows (pre-map
        schema migration) → populate from the pair grain's DISTINCT dates.

        The map tracks PAIR-grain (sec_type='index') dates ONLY — it drives
        the pair missing-date detection and the corr grid selection. Industry
        rows never feed it (industry grain self-heals via its own probe in
        step 4), so a date with industry rows but no closes yet can never be
        masked from pair detection.
        """
        n_map = await self.conn.fetchval(f"SELECT count(*) FROM {DATES_MAP_TABLE}")
        if n_map:
            return
        n_main = await self.conn.fetchval(
            f"SELECT count(*) FROM {TABLE} WHERE sec_type = 'index'"
        )
        if not n_main:
            return
        logger.info(f"    -> dates map empty but {TABLE} has {n_main:,} PAIR rows; "
              f"backfilling map (one-time)...")
        await self.conn.execute(
            f"INSERT INTO {DATES_MAP_TABLE} (date) "
            f"SELECT DISTINCT date FROM {TABLE} WHERE sec_type = 'index' "
            f"ON CONFLICT (date) DO NOTHING"
        )

    async def _fetch_map_dates(self) -> Set[datetime.date]:
        rows = await self.conn.fetch(f"SELECT date FROM {DATES_MAP_TABLE}")
        return {r["date"] for r in rows}

    async def _gate_target_dates(
        self, dates: Set[datetime.date],
    ) -> Tuple[Set[datetime.date], List[Tuple[datetime.date, int, int]],
               List[Tuple[datetime.date, int, int]]]:
        """Split the candidate dates into (writable, held_back, best_effort).

        The completeness gate. A date is registered on its FIRST write and
        never revisited, so it must not be written from a half-landed EOD.
        A date inside the reference window (the last DATE_CLOSE_REF_DAYS)
        is judged on its coverage — the index codes holding a non-NULL
        close on it, against the window's maximum count:

          * at >= DATE_CLOSE_QUORUM_PCT of the reference -> writable;
          * below it -> HELD until it is DATE_HOLD_PATIENCE_BD trading days
            old, then written best-effort (it sits in both writable and
            best_effort — the caller warns), so a date whose source never
            completes does not stay missing forever;
          * no closes, or none of them a broad benchmark's -> never
            written (the pair grain cannot emit a row without a broad
            close: holiday placeholder / EOD not downloaded); it stays
            unregistered and is re-targeted.

        A date OLDER than the window is not judged on coverage: the index
        universe then was a different one, so today's reference would read
        every historical date as incomplete. A broad close makes it
        writable, as before the gate existed.

        held_back / best_effort entries are (date, n_close, reference).
        """
        today = datetime.date.today()
        since = today - datetime.timedelta(days=DATE_CLOSE_REF_DAYS)
        view = render_sql_view(
            "builds/cross_stats/runner/close_coverage_per_date",
            since=since, dates=sorted(dates))
        rows = await self.conn.fetch(view.sql, *view.params)
        n_by_date: Dict[datetime.date, int] = {
            r["date"]: int(r["n_close"]) for r in rows}
        n_broad_by_date: Dict[datetime.date, int] = {
            r["date"]: int(r["n_broad_close"]) for r in rows}
        reference = max((n for d, n in n_by_date.items() if d >= since),
                        default=0)
        return classify_target_dates(
            dates, n_by_date, n_broad_by_date, since=since,
            impatient=recent_trading_day_cutoff(DATE_HOLD_PATIENCE_BD, today),
            reference=reference)

    @staticmethod
    def _warn_incomplete_date(
        date: datetime.date, n_close: int, reference: int,
    ) -> None:
        """A target date past the patience window is written with the closes
        it has — said out loud and recorded: those rows are knowingly
        incomplete until the date is rebuilt."""
        share = n_close / reference
        logger.warning(
            f"    -> target date {date} is past the {DATE_HOLD_PATIENCE_BD}-"
            f"trading-day patience window with only {n_close}/{reference} "
            f"index closes ({share:.0%}) — written BEST-EFFORT; rebuild it "
            f"once its source completes (delete its row from "
            f"{DATES_MAP_TABLE} — the next run rewrites it whole)")
        from _common.caution_log import record
        record(
            "service", "warning",
            f"cross_stats date {date} written with incomplete closes "
            f"({n_close}/{reference} index codes)",
            dedupe_key=f"cross_stats-incomplete-date-{date}",
            detail={"date": date.isoformat(), "n_close": n_close,
                    "reference": reference, "share": round(share, 4)},
            service="builds.cross_stats",
        )

    async def _register_dates(self, dates: Set[datetime.date]) -> None:
        """Record written dates in the map (idempotent)."""
        if not dates:
            return
        rows = [(d,) for d in sorted(dates)]
        await self.conn.executemany(
            f"INSERT INTO {DATES_MAP_TABLE} (date) VALUES ($1) "
            f"ON CONFLICT (date) DO NOTHING",
            rows,
        )

    async def _industry_catchup_dates(self) -> Set[datetime.date]:
        """Map dates where PAIR rows exist but INDUSTRY rows do not.

        Probes the dates map (~1.6K rows) against the (sec_type, date)
        secondary index — cheap. Keeps the industry grain self-healing after
        first-run migrations without rescanning the main table.
        """
        rows = await self.conn.fetch(f"""
        SELECT d.date
        FROM {DATES_MAP_TABLE} d
        WHERE NOT EXISTS (
            SELECT 1 FROM {TABLE} cs
            WHERE cs.sec_type = 'industry' AND cs.date = d.date
        )
    """)
        return {r["date"] for r in rows}

    async def _dates_with_industry_rows(
        self, dates: Set[datetime.date]
    ) -> Set[datetime.date]:
        """Which of ``dates`` already have INDUSTRY rows (indexed probe).

        The industry INSERT is a plain INSERT (no ON CONFLICT) — pruning its
        date list to dates genuinely missing industry rows keeps it
        conflict-free AND self-healing (a date that failed before its pair
        rows landed gets retried once its data exists).
        """
        if not dates:
            return set()
        rows = await self.conn.fetch(
            f"SELECT DISTINCT date FROM {TABLE} "
            f"WHERE sec_type = 'industry' AND date = ANY($1::date[])",
            sorted(dates),
        )
        return {r["date"] for r in rows}

    # ---------------------------------------------------------------------------
    #  Main pipeline
    # ---------------------------------------------------------------------------
    async def run(self, *, force: bool = False,
                  archive: bool = False) -> None:
        """Run the cross_stats pipeline on a caller-supplied connection.

        Args:
          force: truncate + full recompute when True; missing dates only
            otherwise (early-return when up to date).
          archive: --archive repair mode (user-directed 2026-12-16) — the
            stats.index_identity dates are compared against the
            stats.cross_stats_dates ledger over the FULL history
            (_common.archive_compare, date grain — the ledger's only key)
            and the plan's missing dates drive the SAME gated path below
            (a plan date must still pass the completeness gate or be held
            back / skipped exactly as an incremental target would).
        """
        t0 = time.time()
        logger.info("\n" + "=" * 78)
        logger.info("  CROSS STATS (pair + industry grain) — builds.cross_stats")
        logger.info("=" * 78)
        print_declared_blockers()
        if force:
            logger.info("    mode: FORCE (full recompute)")
        elif archive:
            logger.info("    mode: ARCHIVE (full source-vs-ledger comparison)")

        # ---- Step 0: composition preflight gate ---------------------------
        logger.info("\n[0/5] Composition preflight gate...")
        n_holdings = await self.check_composition_present()
        logger.info(f"    -> stats.sec_composition holds {n_holdings:,} index "
              f"holding rows — OK")

        # ---- Step 1: determine target dates -------------------------------
        if force:
            logger.info(f"\n[1/5] Force mode: truncating {TABLE}...")
            await truncate_table_async(self.conn, TABLE)
            await truncate_table_async(self.conn, DATES_MAP_TABLE)
            await self.conn.execute(
                f"DROP INDEX IF EXISTS stats.{SEC_TYPE_DATE_INDEX}"
            )
            target_dates: Optional[Set[datetime.date]] = None
            logger.info("    -> truncated (+ dates map); dropped secondary index; "
                  "will recompute all rows")
        else:
            if archive:
                # --archive (user-directed 2026-12-16): the FULL comparison
                # decides the plan — stats.index_identity's dates vs the
                # stats.cross_stats_dates ledger (DATE grain: the ledger's
                # only key column). Ledger dates with no source date are
                # reported db-only by the plan, never deleted. The stale-map
                # backfill is SKIPPED here: it would mask exactly the map
                # holes the comparison exists to find.
                from _common.archive_compare import (
                    ArchiveComparison,
                    DbSourceAdapter,
                )

                logger.info("\n[1/5] ARCHIVE: comparing stats.index_identity "
                        f"vs {DATES_MAP_TABLE} over the FULL history...")
                comparison = ArchiveComparison(
                    source=DbSourceAdapter(
                        "stats.index_identity", ("date",),
                        read_conn=self.conn,
                        label="stats.index_identity dates",
                    ),
                    target_table=DATES_MAP_TABLE,
                    conn=self.conn,
                    logger=logger,
                )
                plan = await comparison.run()
                target_dates = set(plan.recompute_dates)
                logger.info(f"    -> archive plan: {len(target_dates)} dates "
                            f"missing from the ledger")
            else:
                logger.info("\n[1/5] Detecting missing dates "
                      "(source: index_identity vs dates map)...")
                await self._backfill_dates_map_if_stale()
                source_rows = await self.conn.fetch(
                    "SELECT DISTINCT date FROM stats.index_identity ORDER BY date"
                )
                source_dates = {r["date"] for r in source_rows}
                existing = await self._fetch_map_dates()
                target_dates = source_dates - existing
                logger.info(f"    -> {len(target_dates)} dates missing from {TABLE} "
                            f"(map has {len(existing)} of {len(source_dates)} source "
                            f"dates)")
            # Drop dates that cannot yield pair rows yet, and hold back the
            # ones whose closes are still incomplete (the gate), so the run
            # does not pay the full close fetch + per-subject loop for them.
            # Neither stays registered in the map (step 5 registers only
            # dates with actual pair rows), so a later run picks them up —
            # complete.
            held: List[Tuple[datetime.date, int, int]] = []
            if target_dates:
                actionable, held, forced = await self._gate_target_dates(
                    target_dates
                )
                n_phantom = len(target_dates) - len(actionable) - len(held)
                if n_phantom:
                    logger.info(
                        f"    -> {n_phantom} of {len(target_dates)} target dates "
                        f"have no broad-market close yet (holiday placeholder / "
                        f"EOD not downloaded) — unwritable, skipped"
                    )
                if held:
                    logger.info(
                        f"    -> {len(held)} of {len(target_dates)} target "
                        f"dates HELD BACK — closes incomplete (a date is "
                        f"written once {DATE_CLOSE_QUORUM_PCT}% of the index "
                        f"codes hold a close; the CSIndex EOD lands the day "
                        f"after the SSE one): "
                        + ", ".join(f"{d} {n}/{ref}" for d, n, ref in held)
                        + " — a later run writes them"
                    )
                for d, n, ref in forced:
                    self._warn_incomplete_date(d, n, ref)
                target_dates = actionable
            if not target_dates:
                # No-op run: the summary rollups still need a refresh when the
                # last data-writing run predates them (or a rollup table is
                # new/empty). The staleness probes touch only the tiny dates
                # map + rollup PKs, so steady-state no-op runs stay cheap,
                # and the repair routes through the incremental DELTA (the
                # map dates past the rollup's own max) — the 434s full
                # rebuild stays --force-only (2026-12-09, monitor.sql_audit).
                if await self.summary.summary_is_stale():
                    logger.info("    -> code summary stale; repairing it "
                          "incrementally (full rebuild stays --force-only)...")
                    await self.summary.repair_code_summary()
                if await self.summary.benchmark_weight_summary_is_stale():
                    logger.info("    -> benchmark weight summary stale; "
                          "repairing it incrementally (full rebuild stays "
                          "--force-only)...")
                    await self.summary.repair_benchmark_weight_summary()
                if held:
                    logger.info(f"    -> no writable date this run "
                                f"({len(held)} held back); nothing to write.")
                else:
                    logger.info("    -> cross_stats up to date; nothing to do.")
                logger.info(f"\n  cross_stats wall time: {time.time() - t0:.1f}s")
                return

        # ---- Compute lookback start for incremental mode -----------------
        # Max corr window — the pair grain's heaviest rolling need. (The
        # former +5 MA5 buffer went away with the ETF ratio MA5; industry-
        # grain trading amounts have NO rolling window.)
        _LOOKBACK: int = max(CORR_WINDOWS)  # 252 trading days
        start_date: Optional[datetime.date] = None
        if target_dates:
            min_target: datetime.date = min(target_dates)
            start_date = recent_trading_day_cutoff(_LOOKBACK, ref=min_target)
            logger.info(f"    -> lookback window: {start_date} to {min_target} "
                  f"({_LOOKBACK} trading days)")

        # ---- Step 2: PAIR grain -------------------------------------------
        logger.info("\n[2/5] PAIR grain: fetching index closes (benchmarks)...")
        with timed("fetch"):
            index_closes = await self.fetcher.fetch_index_closes(start_date=start_date)
            n_indices = (index_closes["benchmark_code"].nunique()
                         if not index_closes.empty else 0)
            logger.info(f"    -> {len(index_closes):,} index rows across "
                  f"{n_indices} indices")
            if index_closes.empty:
                logger.info("    -> no index data; exiting.")
                return

            # Recent-data pre-filter: drop delisted/suspended indices (no
            # identity rows in the last RECENT_TRADING_DAYS) — covers BOTH
            # the benchmark universe and subjects.
            cutoff = recent_trading_day_cutoff(RECENT_TRADING_DAYS)
            active_index_codes = await fetch_codes_with_recent_data_async(
                self.conn, "stats.index_identity", n_trading_days=RECENT_TRADING_DAYS,
            )
            before = int(index_closes["benchmark_code"].nunique())
            index_closes = index_closes[
                index_closes["benchmark_code"].isin(active_index_codes)
            ]
            after = int(index_closes["benchmark_code"].nunique())
            logger.info(f"    -> recent-data pre-filter (cutoff={cutoff.isoformat()}, "
                  f"{RECENT_TRADING_DAYS} trading days): kept {after} of "
                  f"{before} indices")
            if index_closes.empty:
                logger.info("    -> no indices with recent data; exiting.")
                return

            logger.info("    -> fetching composition shared weights (ALL pairs) "
                  "+ codes-with-composition filter set...")
            shared_weights = await self.fetcher.fetch_shared_weights()
            logger.info(f"    -> {len(shared_weights):,} (subject, benchmark) "
                  f"pairs with shared weights")
            codes_with_comp = await self.fetcher.fetch_codes_with_composition()
            logger.info(f"    -> {len(codes_with_comp):,} codes have composition "
                  f"data (used to filter subjects)")

            index_subject_closes = await self.fetcher.fetch_index_subject_closes(
                start_date=start_date
            )
            # Broad-market indices join the subject pool (they appear as
            # subjects in the Attribution view alongside all others).
            broad_subjects = index_closes[
                ~index_closes["benchmark_code"].isin(index_subject_closes["code"])
            ].rename(columns={
                "benchmark_code": "code",
                "benchmark_close": "subject_close",
                "benchmark_price_change": "code_price_change",
            })
            if not broad_subjects.empty:
                index_subject_closes = pd.concat(
                    [index_subject_closes, broad_subjects], ignore_index=True
                )
            before_idx = int(index_subject_closes["code"].nunique())
            index_subject_closes = index_subject_closes[
                index_subject_closes["code"].isin(active_index_codes)
            ]
            after_idx = int(index_subject_closes["code"].nunique())
            logger.info(f"    -> {after_idx} of {before_idx} subjects "
                  f"(recent-data filter + broad-include)")

        if index_subject_closes.empty:
            logger.info("    -> no subjects; skipping pair grain.")
        else:
            logger.info("\n[3/5] PAIR grain: building + COPY "
                        f"({TABLE}, sec_type='index')...")
            n = await build_and_insert(
                self.conn, index_subject_closes, index_closes, shared_weights,
                sec_type="index",
                target_dates=target_dates,
            )
            logger.info(f"    -> pair grain total: {n:,} rows")

            # ---- 3b: weighted-offset pass ---------------------------------
            # The COPY writes code_price_with_benchmark_offset; the amount
            # weighting needs the stock-turnover fan-out, so it lands via one
            # date-scoped UPDATE right after the COPY (FULL when force — the
            # truncated table then re-derives everything).
            t_w = time.time()
            if target_dates is None:
                # Force: the date axis is the just-built pair grain's own
                # dates; batch them so each UPDATE commits ~100K-row chunks
                # (the FULL all-at-once UPDATE rewrote tens of millions of
                # rows in ONE transaction — the slot's WAL bound).
                update_dates = [
                    r["date"] for r in await self.conn.fetch(
                        f"SELECT DISTINCT date FROM {TABLE} "
                        f"WHERE sec_type = 'index' ORDER BY date")
                ]
                n_total = 0
                for i in range(0, len(update_dates), _UPDATE_DATE_BATCH):
                    await _wait_for_replica_lag_async(
                        self.conn, DEFAULT_MAX_REPLICA_LAG_MB)
                    status = await self.conn.execute(
                        PAIR_WEIGHTED_UPDATE_SQL_INCREMENTAL,
                        update_dates[i:i + _UPDATE_DATE_BATCH],
                    )
                    n_total += int(status.split()[-1])
                status = f"UPDATE {n_total} (batched x{(len(update_dates) + _UPDATE_DATE_BATCH - 1) // _UPDATE_DATE_BATCH})"
            else:
                status = await self.conn.execute(
                    PAIR_WEIGHTED_UPDATE_SQL_INCREMENTAL, sorted(target_dates)
                )
            logger.info(f"    -> weighted-offset pass: {status} "
                        f"({time.time() - t_w:.1f}s)")

        # ---- Step 4: INDUSTRY grain ---------------------------------------
        logger.info(f"\n[4/5] INDUSTRY grain: INSERT...SELECT "
              f"(sec_type='industry')...")
        await self.conn.execute(SET_WORK_MEM_SQL)
        if target_dates is None:
            # Force: batch the source dates (the just-built pair grain's) —
            # the FULL all-at-once INSERT retained the whole industry grain
            # (tens of millions of rows) behind one commit.
            industry_dates = {
                r["date"] for r in await self.conn.fetch(
                    f"SELECT DISTINCT date FROM {TABLE} "
                    f"WHERE sec_type = 'index'")
            }
            sql, params = INDUSTRY_INSERT_SQL_INCREMENTAL, [sorted(industry_dates)]
            scope = (f"FULL via {len(industry_dates)} date-batched "
                     f"INCREMENTAL inserts")
        else:
            candidates = set(target_dates) | await self._industry_catchup_dates()
            have = await self._dates_with_industry_rows(candidates)
            # A target date is MISSING from the dates map, so industry rows
            # already on it are leftovers — an uncommitted run, or a date
            # unregistered for a rebuild. Purge them so the INSERT...SELECT
            # below rewrites the date whole from its fresh pair rows (the
            # pair grain's own repair is compute._filters.filter_target_dates).
            stale = sorted(have & set(target_dates))
            if stale:
                n_del = await chunked_purge_async(
                    self.conn, TABLE,
                    where_sql="sec_type = 'industry' AND date = ANY($1::date[])",
                    params=(stale,), key_column="code")
                logger.info(f"    -> stale industry rows on {len(stale)} target "
                      f"date(s) {stale} (not in the dates map) — deleted "
                      f"{n_del:,}; the date(s) are rewritten below")
            industry_dates = (candidates - have) | set(stale)
            if industry_dates:
                sql = INDUSTRY_INSERT_SQL_INCREMENTAL
                params = [sorted(industry_dates)]
                scope = (f"INCREMENTAL ({len(industry_dates)} of "
                         f"{len(candidates)} candidate dates have no industry "
                         f"rows yet)")
            else:
                sql, params = None, []
                scope = (f"SKIP (all {len(candidates)} candidate dates already "
                         f"have industry rows)")
        logger.info(f"    -> {scope}")
        industry_dates_written: Set[datetime.date] = set()
        if sql is not None:
            with timed("industry-grain"):
                n_total = 0
                dates = params[0] if params else []
                industry_dates_written = set(dates)
                for i in range(0, len(dates), _INDUSTRY_DATE_BATCH):
                    await _wait_for_replica_lag_async(
                        self.conn, DEFAULT_MAX_REPLICA_LAG_MB)
                    status = await self.conn.execute(sql, dates[i:i + _INDUSTRY_DATE_BATCH])
                    n_total += int(status.split()[-1])
            logger.info(f"    -> industry grain: INSERT {n_total:,} rows "
                        f"({len(dates)} dates)")

        # ---- Step 5: register dates + post-create index -------------------
        # Post-create the secondary index FIRST so the written-dates probe
        # below is index-driven (in force mode the index was dropped for the
        # bulk load; incremental runs keep it live).
        logger.info(f"\n[5/5] Registering written dates in {DATES_MAP_TABLE} + "
              f"post-creating secondary index...")
        t_idx = time.time()
        await self.conn.execute(SEC_TYPE_DATE_INDEX_SQL)
        logger.info(f"    -> index {SEC_TYPE_DATE_INDEX} ready "
              f"({time.time() - t_idx:.1f}s)")
        # The map tracks PAIR-grain dates ONLY: register the dates that
        # ACTUALLY have pair rows (exact probe via the just-created index).
        # Registering planned target dates instead would mask dates whose
        # close data has not landed yet (index_identity races the EOD CSV
        # publish) — they would never be retried. Incremental runs scope the
        # probe to the target dates — the map already holds every earlier
        # written date, and the unscoped DISTINCT here seq-scans the full
        # heap (~19s on the 100M-row table) on every single run. Force mode
        # re-probes the whole rebuilt table once, as before.
        if target_dates is not None:
            rows_w = await self.conn.fetch(
                f"SELECT DISTINCT date FROM {TABLE} "
                f"WHERE sec_type = 'index' AND date = ANY($1::date[])",
                sorted(target_dates),
            )
        else:
            rows_w = await self.conn.fetch(
                f"SELECT DISTINCT date FROM {TABLE} WHERE sec_type = 'index'"
            )
        written: Set[datetime.date] = {r["date"] for r in rows_w}
        await self._register_dates(written)
        n_map = await self.conn.fetchval(f"SELECT count(*) FROM {DATES_MAP_TABLE}")
        msg = (f"    -> registered {len(written)} pair-grain dates with rows; "
               f"map now covers {int(n_map):,}")
        if target_dates is not None:
            masked = target_dates - written
            if masked:
                msg += (f"; {len(masked)} target dates have NO pair rows "
                        f"(closes not downloaded yet) — left unregistered: "
                        f"{sorted(masked)}")
        logger.info(msg)

        # ---- Step 5b: refresh the API-facing rollups -----------------------
        # Data was written → membership/dates changed → always refresh. The
        # API reads stats.cross_stats_code_summary (perf-attr codes/themes,
        # intraday benchmark dropdown) and
        # stats.cross_stats_benchmark_weight_summary (sec-alloc-live
        # attribution cs_weight) instead of re-aggregating the 100M+ row main
        # table per request. A run can also reach here having written nothing
        # (actionable dates existed but every subject skipped) — then the
        # refresh only runs when the cheap staleness probe says the rollup
        # lags; re-aggregating an unchanged 100M-row table costs minutes for
        # nothing.
        #
        # Incremental runs merge the run's WRITTEN dates per grain — both
        # sets are strictly-unsummarized by construction (pair: target
        # dates are map-unregistered; industry: target dates are unmapped
        # and catch-up dates carried no industry rows), so the merge's
        # n_dates += is exact without extra bookkeeping. The 100M-row full
        # recompute (438s avg, monitor.sql_audit) serves force rebuilds
        # only — a no-write staleness repair routes through the same
        # incremental delta (2026-12-09; the full path fired twice at 434s
        # on the 12-09 morning no-op after the 12-08 nightly crash).
        logger.info(f"\n[5/5b] Refreshing {SUMMARY_TABLE} + "
                    f"{WEIGHT_SUMMARY_TABLE}...")
        if target_dates is not None and (written or industry_dates_written):
            pair_new = sorted(written)
            industry_new = sorted(industry_dates_written)
            logger.info(f"    -> incremental rollup merge (pair {len(pair_new)} "
                        f"date(s) {pair_new}; industry {len(industry_new)} "
                        f"date(s) {industry_new})")
            await self.summary.refresh_code_summary(
                new_pair_dates=pair_new, new_industry_dates=industry_new)
            await self.summary.refresh_benchmark_weight_summary(
                new_pair_dates=pair_new, new_industry_dates=industry_new)
        elif written or await self.summary.summary_is_stale():
            # written non-empty here means force (target_dates None) — an
            # incremental run's written dates took the branch above: the
            # full DELETE + recompute is the only path that drops removed
            # subjects/pairs. An incremental run's no-write staleness
            # repairs through the delta instead.
            if target_dates is None:
                await self.summary.refresh_code_summary()
            else:
                await self.summary.repair_code_summary()
        else:
            logger.info("    -> no rows written and code summary fresh; skipped")
        if (written and target_dates is None) or (
                not written and await self.summary.benchmark_weight_summary_is_stale()):
            if target_dates is None:
                await self.summary.refresh_benchmark_weight_summary()
            else:
                await self.summary.repair_benchmark_weight_summary()
        elif not written and target_dates is None:
            logger.info("    -> no rows written and benchmark weight summary "
                        "fresh; skipped")

        logger.info(f"\n  cross_stats wall time: {time.time() - t0:.1f}s")

    # ---------------------------------------------------------------------------
    #  Corr-only build (--corr sub-command)
    # ---------------------------------------------------------------------------
    async def run_corr_update(self) -> None:
        """Recompute corr_20d/60d/252d for grid dates and upsert onto
        EXISTING rows (base columns untouched — see compute/_orchestrator).

        The main pipeline runs with corr OFF (the GPU tensor pass is the
        most expensive step and corr only changes on the stride-20 grid);
        this refreshes it independently. The earliest grid date reaches far
        back, so the lookback effectively keeps the full history — corr
        windows need it.
        """
        t0 = time.time()
        logger.info("\n" + "=" * 78)
        logger.info("  CROSS STATS — CORR BUILD (stride grid only)")
        logger.info("=" * 78)

        await self.check_composition_present()
        await self._backfill_dates_map_if_stale()

        grid_dates = await fetch_corr_grid_dates(self.conn)
        grid_set: Set[datetime.date] = set(pd.to_datetime(grid_dates).date)
        present = await self._fetch_map_dates()
        target_dates = grid_set & present
        logger.info(f"    -> {len(target_dates)} grid dates present in {TABLE}")
        if not target_dates:
            logger.info("    -> no grid dates to update; run the main pipeline "
                  "first.")
            return

        index_closes = await self.fetcher.fetch_index_closes()
        if index_closes.empty:
            logger.info("    -> no index data; exiting.")
            return
        shared_weights = await self.fetcher.fetch_shared_weights()
        index_subject_closes = await self.fetcher.fetch_index_subject_closes()

        # Same recent-data pre-filter as the main run — identical universes
        # so corr mode never INSERTs rows the main pipeline skipped.
        active_index_codes = await fetch_codes_with_recent_data_async(
            self.conn, "stats.index_identity", n_trading_days=RECENT_TRADING_DAYS,
        )
        index_closes = index_closes[
            index_closes["benchmark_code"].isin(active_index_codes)
        ]
        if index_closes.empty:
            logger.info("    -> no indices with recent data; exiting.")
            return
        broad_subjects = index_closes[
            ~index_closes["benchmark_code"].isin(index_subject_closes["code"])
        ].rename(columns={
            "benchmark_code": "code",
            "benchmark_close": "subject_close",
            "benchmark_price_change": "code_price_change",
        })
        if not broad_subjects.empty:
            index_subject_closes = pd.concat(
                [index_subject_closes, broad_subjects], ignore_index=True
            )
        index_subject_closes = index_subject_closes[
            index_subject_closes["code"].isin(active_index_codes)
        ]
        if index_subject_closes.empty:
            logger.info("    -> no subjects; exiting.")
            return

        n = await build_and_insert(
            self.conn, index_subject_closes, index_closes, shared_weights,
            sec_type="index",
            target_dates=target_dates, with_corr=True,
        )
        logger.info(f"    -> corr build total: {n:,} rows")
        logger.info(f"\n  corr build wall time: {time.time() - t0:.1f}s")


# ---------------------------------------------------------------------------
#  Offset backfill (--backfill-offsets sub-command)
# ---------------------------------------------------------------------------
async def run_offset_backfill(conn) -> None:
    """Backfill the consolidated offset columns onto EXISTING pair rows.

    One-off for deployments created before the columns existed: the plain
    offset via per-series LAG closes (rows already carrying a value are
    untouched — idempotent), then the amount-weighted variant via the
    shared-turnover fan-out (unbounded). New dates are covered by the
    regular pipeline (pandas offset + the 3b weighted pass), so this
    never needs to run twice.
    """
    t0 = time.time()
    logger.info("\n" + "=" * 78)
    logger.info("  CROSS STATS — OFFSET BACKFILL (pair grain)")
    logger.info("=" * 78)
    t1 = time.time()
    status = await conn.execute(PAIR_OFFSET_BACKFILL_SQL)
    logger.info(f"    -> plain offset backfill: {status} "
                f"({time.time() - t1:.0f}s)")
    t1 = time.time()
    status = await conn.execute(PAIR_WEIGHTED_UPDATE_SQL_FULL)
    logger.info(f"    -> weighted-offset backfill: {status} "
                f"({time.time() - t1:.0f}s)")
    logger.info(f"\n  offset backfill wall time: {time.time() - t0:.0f}s")


async def run_cross_stats(conn, *, force: bool = False) -> None:
    """Delegating wrapper kept for the external import contract —
    analysis.market_beta.__main__ imports and calls this name directly.

    Constructs the runner on the caller-supplied connection and runs the
    main pipeline (the former module-level run_cross_stats semantics).
    """
    await CrossStatsRunner(conn).run(force=force)
