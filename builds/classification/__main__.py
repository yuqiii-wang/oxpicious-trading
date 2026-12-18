"""
build_classification — Build two-level (sector → industry) security
classification for ETF + Index + Stock, persist INDEX classification to
the sec_classification/ shard cache, and upsert all to stats.sec_classification +
stats.sec_index_tags.

Classification model (hierarchy reflected by the package layout under
builds/classification/sector_industry/):

  1. INDICES (sector_industry/index/) — classification (sector, industry) is
     loaded directly from the sec_classification/ shard cache (the
     authoritative, hand-editable cache).  New indices not yet in the cache
     are classified by keyword rules and added on the next save.
     parent_index_code = '' (empty string, root of hierarchy).
  2. ETFs (sector_industry/index/etf/) — always recomputed from CSV + index
     inheritance (one-to-one ETF → tracking index).  When the parent index is
     unclassified (OTHER) or missing, a name-based fallback applies the same
     keyword rules to the ETF name.  'IB names' (foreign-branded ETFs lacking
     the standard Chinese suffix) are classified by their underlying
     index_name instead.  parent_index_code = tracking index code.
  3. STOCKS (sector_industry/index/stock/) — always recomputed from DB
     sec_composition.  ONE ROW PER qualifying index (weight > 2%, excluding
     BROAD-sector indices).  A stock may therefore have multiple rows.
     parent_index_code = each qualifying index code, parent_index_weight.
     Stocks without any qualifying index → single row with
     parent_index_code = '' and (OTHER, OTHER).

The JSON contains ONLY the catalog + index classifications (no ETF/stock
data).  ETF and stock mappings are rebuilt every run and upserted to the
DB directly — they are never persisted to the JSON.

Usage:
  python -m builds.classification                 # load JSON indices + recompute ETFs/stocks + save JSON + upsert DB
  python -m builds.classification --no-db         # same but skip DB upsert
  python -m builds.classification --force         # truncate sec_classification before upsert (removes stale rows)
  python -m builds.classification --reclassify    # reclassify ALL indices from keyword rules (ignores JSON cache)
  python -m builds.classification --archive       # repair mode (see below)

With --archive (user-directed 2026-12-16, _common.archive_compare): this
build is an IDEMPOTENT FULL REWRITE every run — the ETF/stock mappings
are recomputed from the staged etf_index_map csv + the JSON cache + the
live sec_composition and upserted WHOLESALE (index tags, ETFs, stocks,
feeder links, macro classification, plus the derived
is_primary_exchange / is_active recomputes). No dated plan exists for a
key compare to narrow, so --archive cannot decide anything meaningful
(rule-7 no-op): the flag is declared for contract completeness and the
run logs its one-line reason — the normal rewrite itself is the repair.
Mutually exclusive with --force (validated centrally).

The :class:`ClassificationBuild` entry class (a :class:`DataBuild`
subclass) owns the runtime lifecycle; this package's modules are
JSON/DB-only (pandas-free) so they stay importable at module level.
"""
from __future__ import annotations

import os
import sys

from _common.data_build import DataBuild
from _common.log_setup import setup_logging
from _common.non_daily_progress import ChunkPlan, ChunkProgress

logger = setup_logging("classification")

from builds.classification.sector_industry.paths import CSV_DIR, JSON_DIR  # noqa: E402
from builds.classification.sector_industry.csv_loader import (  # noqa: E402
    find_latest_csv, load_etf_index_csv)
from builds.classification.sector_industry.json_io import load_json, save_json  # noqa: E402
from builds.classification.sector_industry.issuers import load_issuers  # noqa: E402
from builds.classification.sector_industry.build import SectorIndustryBuilder  # noqa: E402
from builds.classification.sector_industry.upsert import SectorIndustryUpsert  # noqa: E402
from builds.classification.sector_industry.macro import MacroClassificationBuilder  # noqa: E402
from builds.classification.sector_industry.feeder_links import rebuild_etf_links  # noqa: E402


class ClassificationBuild(DataBuild):
    """``python -m builds.classification`` — JSON + DB classification."""

    title = "BUILD CLASSIFICATION  ·  sector → industry  ·  ETF + Index + Stock"
    component = "classification"

    def add_arguments(self, parser) -> None:
        parser.add_argument("--no-db", action="store_true",
                            help="Skip DB upsert (load JSON + recompute ETFs/stocks + save JSON only)")
        parser.add_argument("--reclassify", action="store_true",
                            help="Force reclassification of ALL indices from keyword rules "
                                 "(ignores stale JSON-cached sector_id/industry_id/tags). "
                                 "Use this after changing the JSON rules "
                                 "(database/sec_statics/classification_rules/*.json) to propagate new rules.")
        self.add_force_arg(parser)
        # --archive (user-directed 2026-12-16): declared for contract
        # completeness — see the module docstring: this build is an
        # idempotent full rewrite (rule-7 no-op for the comparison), so
        # run() logs the reason and runs the normal rewrite as the repair.
        self.add_archive_arg(parser)

    def header_fields(self) -> dict:
        from _common.build_commons import TODAY_STR

        mode_parts = []
        if self.args.no_db:
            mode_parts.append("no-db")
        if self.args.archive:
            mode_parts.append("archive (rule-7 no-op — full idempotent "
                              "rewrite serves as the repair)")
        mode_parts.append("FORCE (truncate + recompute)" if self.args.force
                          else "incremental (upsert)")
        if self.args.reclassify:
            mode_parts.append("reclassify")
        return {
            "JSON dir": JSON_DIR,
            "Today": TODAY_STR,
            "Mode": " + ".join(mode_parts),
        }

    async def run(self) -> None:
        if self.args.archive:
            # --archive no-op reason (user-directed 2026-12-16, rule 7):
            # every run already recomputes the whole classification from
            # the staged csv + JSON cache + live sec_composition and
            # upserts it wholesale — there is no dated work set a
            # source-vs-DB key compare could narrow, so the comparison
            # stage is skipped and the rewrite below IS the repair.
            logger.info("[ARCHIVE] comparison no-op: this build is a full "
                        "idempotent rewrite every run (staged csv + JSON + "
                        "live composition → wholesale upsert) — running "
                        "that rewrite as the repair")

        # --- Load JSON (index classifications — the authoritative source) ---
        prev_state = load_json()
        if prev_state:
            logger.info(f"    [JSON] Loaded index classifications: "
                  f"{len(prev_state.get('indices', {}))} indices")
        else:
            logger.info(f"    [JSON] No existing JSON — all indices will be classified by keyword rules")

        # --- Load issuers (sec_issuers.json — curated ETF manager / company registry) ---
        issuers = load_issuers()

        # --- Load CSV (ETF → index mapping) ---
        csv_path = find_latest_csv()
        if csv_path is None:
            logger.error(f"    [FATAL] No etf_index_map_*.csv found in {CSV_DIR}")
            sys.exit(1)
        logger.info(f"    [CSV] Loading ETF → index mapping: {os.path.basename(csv_path)}")
        etf_rows = load_etf_index_csv(csv_path)
        logger.info(f"    [CSV] {len(etf_rows)} ETF → index mappings loaded")

        # --- Connect to DB (for index meta, stock mapping, and upsert) ---
        conn = None
        if not self.args.no_db:
            logger.info("\n[1/2] Connecting to database …")
            conn = await self.connect_db()

        # --- Chunk ledger (monitor.non_daily_progress) — the run is one
        #     bulk op, so the whole build is the single "run" chunk: a
        #     killed / preempted repair shows interrupted in the monitor
        #     and the next attempt re-runs it from its header (the
        #     upserts are idempotent). --no-db has no ledger (nothing
        #     to write it to). ---
        progress: ChunkProgress | None = None
        if conn is not None:
            progress = ChunkProgress(conn, "builds.classification", "run")
            await progress.begin(ChunkPlan(chunk_kind="run", chunks=["run"]))
        success = False

        try:
            logger.info("\n[2/2] Building classification …")
            state = await SectorIndustryBuilder(conn).run(
                etf_rows, prev_state=prev_state, issuers=issuers, verbose=True,
                reclassify_indices=self.args.reclassify)

            # --- Save JSON (indices only) ---
            save_json(state)

            # --- Summary ---
            logger.info(f"\n    Summary:")
            logger.info(f"      Catalog           : {len(state['catalog'])} sectors "
                  f"(industry + strategy unified)")
            logger.info(f"      Indices           : {len(state.get('indices', {}))}")
            logger.info(f"      ETFs              : {len(state.get('etfs', {}))}")
            logger.info(f"      Stocks            : {len(state.get('stocks', []))} rows "
                  f"({len(set(s['code'] for s in state.get('stocks', [])))} codes)")
            logger.info(f"      Issuers            : {len(state.get('issuers', []))}")

            # --- Upsert to DB ---
            if conn is not None:
                logger.info("\n[DB] Upserting to database …")
                await SectorIndustryUpsert(conn).upsert_to_db(state, verbose=True, force=self.args.force)

                # --- ETF feeder links (联接基金 → target ETF, snapshot rebuild) ---
                await rebuild_etf_links(conn, verbose=True)

                # --- Macro classification (US + Global + CN macro series —
                #     static JSON + live coverage, independent of the
                #     equity state above) ---
                await MacroClassificationBuilder(conn).run(verbose=True, force=self.args.force)

            if progress is not None:
                await progress.chunk_done("run")
            success = True
        except Exception as exc:
            if progress is not None:
                await progress.chunk_failed(
                    "run", f"{type(exc).__name__}: {exc}")
            raise
        finally:
            if progress is not None:
                await progress.finish(success=success)
            if conn is not None:
                await conn.close()


if __name__ == "__main__":
    ClassificationBuild().execute()
