"""Orchestration + DB writes for builds.market_regimes.

Two run modes over the same compute (compute.py):

  - INCREMENTAL (the default, ``MarketRegimesIncremental`` in
    incremental.py): scope each code against the registry's own
    footprint, recompute from a warm-start window, audit the stored rows
    against the recompute and write only what is new — a code is rebuilt
    whole only when its stored rows no longer reproduce (source rewrite,
    calibration change).
  - WHOLESALE (``--force`` / ``--code``, :class:`MarketRegimesRunner.run`
    here): the retired builds.market_hypes runner's DELETE-scope /
    chunked-COPY write path — both tables are purged for the scope and
    re-materialized from the FULL per-code history.

Both write stats.market_regimes PLUS the derived stats.market_regime_spans
shading table (the gaps-and-islands collapse of the daily states — the
former per-query VIEW, now a materialized table the
/api/analysis/market-regimes endpoint reads).
"""
from __future__ import annotations

import asyncio
import time

import pandas as pd

from _common.build_commons import truncate_table_async
from _common.db_commons import (
    csv_copy_from_frame_async,
    _partition_key_frame_order,
    _wait_for_replica_lag_async,
    DEFAULT_COMMIT_CHUNK_ROWS,
    DEFAULT_MAX_REPLICA_LAG_MB,
    chunked_purge_async,
)
from _common.df_utils import host_unique
from _common.labels import REGIME_CODE, SEC_TYPE_CODE, SEC_TYPE_LABEL
from builds.market_regimes.config import (
    AMT_BAR,
    AMT_Z_MIN_PERIODS,
    AMT_Z_WINDOW,
    MARKET_REGIME_SPANS_COLUMNS,
    MARKET_REGIMES_COLUMNS,
    SEC_TYPES,
    SPANS_TABLE,
    TABLE,
    VOL_BAR,
    VOL_SPAN,
    VOL_Z_MIN_PERIODS,
    VOL_Z_WINDOW,
)
from builds.market_regimes.compute import (
    attach_build_parameters,
    compute_market_regimes,
    compute_regime_spans,
    spans_write_frame,
    states_write_frame,
)
from builds.market_regimes.fetch import fetch_regime_source
from builds.market_regimes.incremental import MarketRegimesIncremental

import logging
logger = logging.getLogger(__name__)

# Rows per CSV-COPY chunk — the bulk-write rule's commit-chunk target
# (DEFAULT_COMMIT_CHUNK_ROWS): bounds the frame slice + rendered CSV
# bytes held between the DataFrame and the COPY stream (the CSV path
# renders whole columns host-side, so no per-row dict list is ever
# materialized), and keeps each chunk a single COMMIT the replication
# slot can advance between. Chunks are PARTITION-KEY-ALIGNED (whole
# codes per chunk — both targets are HASH(code)-partitioned), so a
# chunk never splits one code's day history across commit boundaries.
_CHUNK_ROWS = DEFAULT_COMMIT_CHUNK_ROWS
_PARTITION_KEY = "code"


def _rows_affected(status: str | None) -> int:
    """Row count parsed from an asyncpg status tag ("DELETE 1234")."""
    try:
        return int(status.rsplit(" ", 1)[-1]) if status else 0
    except ValueError:
        return 0


class MarketRegimesRunner:
    """Conn-scoped orchestrator + DB writes for the market-regime build
    (one asyncpg connection).

    Code motion of the former module-level conn-first functions: each keeps
    its name, SQL, sequencing, and log lines — the ``conn`` parameter
    became ``self.conn`` (``run_market_regimes`` was renamed ``run``).
    fetch.py / compute.py stay module-level functions and keep receiving
    ``self.conn`` explicitly.
    """

    def __init__(self, conn) -> None:
        self.conn = conn

    async def _copy_rows_chunked(
        self, pool, rows_df: pd.DataFrame, *, table: str,
        columns: tuple[str, ...], label: str, max_concurrent: int,
    ) -> int:
        """COPY-insert a frame in partition-key-aligned chunks (the
        bulk-write rule: whole codes per chunk → one COMMIT per chunk →
        replica-lag throttle between chunks; the caller DELETEd the whole
        scope first, so the inserted rows are guaranteed conflict-free)."""
        n_total = len(rows_df)
        if n_total == 0:
            return 0

        bounds, order = _partition_key_frame_order(
            rows_df, _PARTITION_KEY, _CHUNK_ROWS,
        )
        n_chunks = len(bounds)
        columns = list(columns)

        use_parallel = (
            pool is not None and max_concurrent > 1 and n_chunks > 1
        )
        if not use_parallel:
            total = 0
            for i, (lo, hi) in enumerate(bounds, start=1):
                await _wait_for_replica_lag_async(self.conn, DEFAULT_MAX_REPLICA_LAG_MB)
                chunk = (
                    rows_df.take(order[lo:hi]) if order is not None
                    else rows_df.iloc[lo:hi]
                )
                n = await csv_copy_from_frame_async(
                    self.conn, table, chunk, columns=columns,
                )
                total += n
                logger.info(f"      {label} chunk {i}/{n_chunks}: "
                      f"COPY {n:,} rows (cumulative {total:,})")
            return total

        pool_max = getattr(pool, "_maxsize", max_concurrent)
        concurrency = max(1, min(max_concurrent, n_chunks, pool_max))
        sem = asyncio.Semaphore(concurrency)
        lock = asyncio.Lock()
        counter = [0]
        logger.info(f"      parallel COPY: {n_chunks} chunks, {concurrency} "
              f"concurrent (pool max_size={pool_max})")

        async def _task(i: int, lo: int, hi: int) -> int:
            async with sem:
                async with pool.acquire() as c:
                    await _wait_for_replica_lag_async(
                        c, DEFAULT_MAX_REPLICA_LAG_MB)
                    chunk = (
                        rows_df.take(order[lo:hi]) if order is not None
                        else rows_df.iloc[lo:hi]
                    )
                    n = await csv_copy_from_frame_async(
                        c, table, chunk, columns=columns,
                    )
            async with lock:
                counter[0] += n
                so_far = counter[0]
            logger.info(f"      {label} chunk {i}/{n_chunks} done: "
                  f"COPY {n:,} rows (cumulative {so_far:,})")
            return n

        results = await asyncio.gather(*[
            _task(i, lo, hi) for i, (lo, hi) in enumerate(bounds, start=1)
        ])
        return sum(results)

    async def run(
        self,
        df: pd.DataFrame,
        *,
        force: bool = False,
        pool=None,
        max_concurrent: int = 20,
        sec_type: str | None = None,
        code_filter: str | None = None,
    ) -> None:
        """Run the market-REGIME state pipeline against the caller's source
        data (the FULL per-code history — fetch_regime_source's shape).

        Pipeline
          1. compute_market_regimes: ret_1d -> EWMA vol -> vol_z / amt_z
             (trailing moments, shift 1) -> the 4-state label per row.
          2. Attach the recorded build-parameter columns.
          3. compute_regime_spans: collapse the daily states into their
             contiguous same-regime runs (stats.market_regime_spans).
          4. DELETE the scope's rows from BOTH tables (the given sec_type —
             or the single --code), then COPY-insert the recomputed rows.
        """
        t0 = time.time()
        logger.info("\n" + "=" * 78)
        logger.info("  MARKET_REGIMES (builds.market_regimes)")
        logger.info("=" * 78)

        if code_filter is not None:
            logger.info(f"    mode: SINGLE-CODE (wholesale registry rebuild "
                  f"for {code_filter})")
        else:
            logger.info("    mode: WHOLESALE PER-SEC_TYPE (registry rows are "
                  "rebuilt on every run — adj_close back-adjustments "
                  "rewrite price history)")

        if df.empty:
            logger.info("    -> no source data; skipping market-regimes step.")
            return

        if sec_type is not None:
            sec_types = (sec_type,)
        else:
            sec_types = tuple(SEC_TYPE_LABEL[c]
                              for c in host_unique(df["sec_type_id"]))

        # ---- Step 1: compute the regime states over full history ----------
        logger.info("\n[mr1/4] Computing regime states (EWMA vol span "
              f"{VOL_SPAN}, z windows {VOL_Z_WINDOW}/{AMT_Z_WINDOW} "
              f"(min {VOL_Z_MIN_PERIODS}/{AMT_Z_MIN_PERIODS}), bars "
              f"vol_z > {VOL_BAR} / amt_z > {AMT_BAR})...")
        out = compute_market_regimes(
            df.sort_values(["sec_type_id", "code", "date"])
              .reset_index(drop=True)
        )

        # ---- Step 2: recorded build parameters -----------------------------
        out = attach_build_parameters(out)

        n_codes = out[["sec_type_id", "code"]].drop_duplicates().shape[0]
        cov = out["regime"].value_counts(normalize=True) * 100
        # host-pure .get: Series.get on a proxied value_counts result
        # logs a "Fast implementation not available" fallback per label.
        cov = {k: float(v) for k, v in cov.items()}
        logger.info(f"[mr2/4] {len(out):,} state rows across {n_codes:,} "
              f"(sec_type, code) groups — coverage: "
              + " ".join(f"{r}={cov.get(REGIME_CODE[r], 0.0):.1f}%" for r in
                         ("calm", "hot", "panic", "quiet")))

        # ---- Step 3: collapse the daily states into contiguous spans -----
        # BEFORE the states frame's reindex — the collapse selects the
        # sec_type_id frame-code column; spans_write_frame re-materializes
        # the stored SMALLINT sec_type code at the write boundary.
        spans = spans_write_frame(compute_regime_spans(out))
        spans_per_code = len(spans) / n_codes if n_codes else 0.0
        logger.info(f"[mr3/4] {len(spans):,} regime spans "
              f"({spans_per_code:.0f}/code avg) for stats.market_regime_spans")

        # ---- Write boundary (states frame): SMALLINT sec_type + table order --
        out = states_write_frame(out)

        # ---- Step 4: replace the scope's rows wholesale (both tables) -----
        # SQL binds the sec_type column's SMALLINT code (the label-code
        # contract); st stays the loop/log vocabulary label.
        for st in sec_types:
            if code_filter is not None:
                status = await self.conn.execute(
                    f"DELETE FROM {TABLE} "
                    f"WHERE sec_type = $1 AND code = $2",
                    SEC_TYPE_CODE[st], code_filter,
                )
                spans_status = await self.conn.execute(
                    f"DELETE FROM {SPANS_TABLE} "
                    f"WHERE sec_type = $1 AND code = $2",
                    SEC_TYPE_CODE[st], code_filter,
                )
                # The log line below reads both counters on EVERY branch:
                # unassigned here, it raised UnboundLocalError AFTER the
                # two autocommitted deletes — --code mode emptied the
                # code and never re-inserted it (found 2026-11-26).
                n_del = _rows_affected(status)
                n_spans_del = _rows_affected(spans_status)
            else:
                n_del = await chunked_purge_async(
                    self.conn, TABLE, where_sql="sec_type = $1",
                    params=(SEC_TYPE_CODE[st],),
                )
                n_spans_del = await chunked_purge_async(
                    self.conn, SPANS_TABLE, where_sql="sec_type = $1",
                    params=(SEC_TYPE_CODE[st],),
                )
            logger.info(f"[mr4/4] deleted {n_del:,} existing state rows + "
                  f"{n_spans_del:,} span rows ({st})")

        n = await self._copy_rows_chunked(
            pool, out, table=TABLE, columns=MARKET_REGIMES_COLUMNS,
            label="market_regimes", max_concurrent=max_concurrent,
        )
        del out
        logger.info(f"    -> inserted {n:,} state rows")

        n_spans = await self._copy_rows_chunked(
            pool, spans, table=SPANS_TABLE,
            columns=MARKET_REGIME_SPANS_COLUMNS,
            label="market_regime_spans", max_concurrent=max_concurrent,
        )
        del spans
        logger.info(f"    -> inserted {n_spans:,} span rows")
        logger.info(f"\n  {TABLE} + {SPANS_TABLE} wall time: "
              f"{time.time() - t0:.1f}s")

    async def run_build(
        self,
        *,
        force: bool = False,
        sec_types: tuple[str, ...] = SEC_TYPES,
        code_filter: str | None = None,
        max_concurrent: int = 20,
        pool=None,
        archive: bool = False,
    ) -> None:
        """Run the market-regimes build over the requested sec_types.

        Default (no ``--force``, no ``--code``): the INCREMENTAL build per
        sec_type (:class:`MarketRegimesIncremental`) — the registry is
        advanced, never purged. ``--force`` / ``--code`` take the
        WHOLESALE path below: per-sec_type loop bounds peak memory (the
        stock universe's full history is the big one); full-universe
        --force truncates BOTH tables (registry + derived spans) upfront;
        a scoped run relies on the per-scope DELETE so the other
        sec_types' rows are untouched. ``archive`` (user-directed
        2026-12-16): per sec_type the source view's keys are compared
        against stats.market_regimes over the FULL history and the plan's
        affected codes are rebuilt whole (see :meth:`_archive_rebuild`).
        """
        t0 = time.time()
        incremental = not force and code_filter is None
        scope = f"sec_type={','.join(sec_types)}" + (
            f", code={code_filter}" if code_filter else ""
        )
        logger.info("\n" + "=" * 78)
        logger.info("  BUILD MARKET REGIMES (stats.market_regimes)")
        logger.info("=" * 78)
        logger.info(f"    scope: {scope}; mode: " + (
            "FORCE (truncate + full recompute)" if force
            else f"wholesale rebuild of {code_filter}" if code_filter
            else "ARCHIVE (full source-vs-DB comparison)" if archive
            else "INCREMENTAL (warm-start; per-code drift audit — only "
                 "what drifted is rebuilt)"))

        if force and not code_filter and set(sec_types) == set(SEC_TYPES):
            await truncate_table_async(self.conn, TABLE)
            await truncate_table_async(self.conn, SPANS_TABLE)
            logger.info("    -> truncated target tables (registry + spans)")

        builder = MarketRegimesIncremental(self.conn)
        for i, st in enumerate(sec_types, start=1):
            logger.info(f"\n[{i}/{len(sec_types)}] sec_type={st}")
            if archive:
                await self._archive_rebuild(
                    st, pool=pool, max_concurrent=max_concurrent)
                continue
            if incremental:
                await builder.run(st)
                continue
            df = await fetch_regime_source(self.conn, st, code_filter=code_filter)
            logger.info(f"    -> {len(df):,} (code, date) source rows")
            if df.empty:
                logger.info("    -> no source data; skipping.")
                continue
            await self.run(
                df,
                force=force, pool=pool, max_concurrent=max_concurrent,
                sec_type=st, code_filter=code_filter,
            )
            del df

        logger.info(f"\n  builds.market_regimes wall time: "
              f"{time.time() - t0:.1f}s")

    async def _archive_rebuild(
        self, sec_type: str, *, pool, max_concurrent: int,
    ) -> None:
        """--archive per sec_type (user-directed 2026-12-16).

        The sec_type's regime source view (fetch_regime_source — the
        identity×basic_stats admission: close non-NULL, amount > 0, active
        universe) is key-compared against stats.market_regimes over the
        FULL history (key grain — the regime label is computed, its value
        never staged); the plan's recompute set REPLACES the incremental
        drift audit's mismatch set. The affected codes are rebuilt WHOLE
        from their full history (the same whole-code-rebuild semantics a
        drifted code takes — the recompute subsumes the earliest affected
        date) and written to BOTH tables; every other code's rows — and
        the db-only rows the plan reports (target keys with no source
        key) — are untouched, NEVER purged (the incremental mode's stale
        purge is a non-archive semantic).
        """
        from _common.archive_compare import (
            ArchiveComparison,
            CallableSourceAdapter,
        )

        logger.info(f"  [archive] comparing the {sec_type} regime source "
                    f"view vs {TABLE} over the FULL history (key grain)...")
        src_df = await fetch_regime_source(self.conn, sec_type)
        logger.info(f"  [archive] {len(src_df):,} source (code, date) keys")
        comparison = ArchiveComparison(
            source=CallableSourceAdapter(
                loader=lambda: src_df,
                key_cols=("date", "code"),
                value_cols=(),
                label=f"{sec_type} regime source view",
            ),
            target_table=TABLE,
            conn=self.conn,
            logger=logger,
        )
        plan = await comparison.run()
        if plan.is_noop:
            logger.info(f"  [archive] {sec_type}: nothing missing/divergent "
                        "— no rebuild")
            return
        recompute = comparison.recompute_frame
        affected = sorted(host_unique(recompute["code"]))
        logger.info(f"  [archive] {sec_type} plan → {len(recompute):,} "
                    f"missing (date, code) key(s) over {len(affected)} "
                    "code(s) — whole-code rebuild from full history")
        if plan.n_db_only:
            logger.info(f"  [archive] {sec_type}: {plan.n_db_only:,} db-only "
                        "row(s) reported (target keys with no source key — "
                        "outside the active universe / no close+amount "
                        "admission); never purged in archive mode")

        df = await fetch_regime_source(self.conn, sec_type, codes=affected)
        if df.empty:
            logger.info(f"  [archive] {sec_type}: no source data for the "
                        "affected codes; skipping.")
            return
        out = attach_build_parameters(compute_market_regimes(
            df.sort_values(["sec_type_id", "code", "date"])
              .reset_index(drop=True)))
        spans = spans_write_frame(compute_regime_spans(out))
        out = states_write_frame(out)

        # Replace EXACTLY the affected codes' rows in both tables (the
        # --code delete's code-set generalization) — the wholesale runner's
        # whole-sec_type purge would take un-affected codes with it.
        sec_code = SEC_TYPE_CODE[sec_type]
        n_del = await chunked_purge_async(
            self.conn, TABLE,
            where_sql="sec_type = $1 AND code = ANY($2::text[])",
            params=(sec_code, affected),
        )
        n_spans_del = await chunked_purge_async(
            self.conn, SPANS_TABLE,
            where_sql="sec_type = $1 AND code = ANY($2::text[])",
            params=(sec_code, affected),
        )
        logger.info(f"  [archive] deleted {n_del:,} state rows + "
                    f"{n_spans_del:,} span rows of the affected codes "
                    f"({sec_type})")

        n = await self._copy_rows_chunked(
            pool, out, table=TABLE, columns=MARKET_REGIMES_COLUMNS,
            label="market_regimes", max_concurrent=max_concurrent,
        )
        del out
        logger.info(f"  [archive] inserted {n:,} state rows")
        n_spans = await self._copy_rows_chunked(
            pool, spans, table=SPANS_TABLE,
            columns=MARKET_REGIME_SPANS_COLUMNS,
            label="market_regime_spans", max_concurrent=max_concurrent,
        )
        del spans
        logger.info(f"  [archive] inserted {n_spans:,} span rows")
