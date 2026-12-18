"""builds.pboc_stats.pipeline — Build the PBoC monthly statistics family
(社会融资规模 flow + stock, the depository corporations survey, the
official reserve assets, the overseas RMB asset holdings) and upsert to
the database.

Reads the CSVs written by ``downloads.macro.pboc.stats`` into
temps/pboc_stats/ and upserts the six tables:

  1. stats.pboc_monthly_identity       — one identity row per calendar
                                         month-end (the UNION of the five
                                         tables' month-ends)
  2. stats.pboc_afre_flow              — AFRE monthly increment (元) + its
                                         ten components
  3. stats.pboc_afre_stock             — AFRE outstanding (元) + the
                                         published YoY growth (%), total +
                                         ten components
  4. stats.pboc_depository_corp_survey — money & credit (元): M0 / M1 /
                                         M2, deposits, domestic credit,
                                         net foreign assets; the derived
                                         money growth; the comparable-
                                         caliber M1 appendix
  5. stats.pboc_official_reserve       — reserve assets (亿美元 / 亿SDR)
                                         + the gold weight (万盎司) —
                                         foreign-denominated, stored as
                                         published (never rescaled)
  6. stats.pboc_overseas_rmb_assets    — overseas holdings (元) + the
                                         four-way total

Unit consolidation (2026-12-09): every CNY amount is scaled to yuan at
load (table_specs' yuan_scale_by_col); the reserve family alone stays in
its published foreign units.

Computed HERE (the sources carry none — the UI stays a pure data
surface): the M0 / M1 / M2 year-on-year growth (the M1 base on the
PBoC's comparable caliber — csv_converter's docstring) and the overseas
four-way total.

Missing-data detection flow (DB-first, MONTH-END grain — the identity is
date-keyed like us_macro_identity, so the whole family shares one date
diff, computed per table):
  1. Read every source CSV of the five tables (full history — the
     downloader overwrites the current-year files each monthly release)
  2. Compute the derived columns over the full history
  3. Query the identity / five tables for existing dates
  4. missing dates = available − existing, PER TABLE (the overseas table
     lags the others by about a month — an identity date must never
     stand in for a leaf's own dates)
  5. refresh dates = each table's newest REFRESH_MONTHS existing dates
     still present in the fresh sources — re-upserted every run: the PBoC
     revises the latest months in later releases, and the newest month
     can land partially filled, so the missing-key skip alone would never
     revisit them
  6. If neither: exit early (DB is up to date)
  7. Emit rows (ONE host unwrap at the boundary) filtered to the missing
     + refresh dates; identity first, then the five satellites

With --force: truncate the five satellites first (children before the
identity parent — FK), so all source rows are treated as missing.

With --date YYYY-MM-DD: build ONLY that month — the date is normalized to
its calendar month-END and bypasses the DB missing-date skip (the month
is (re)built even if already present; existing rows refresh through the
normal upsert path). Mutually exclusive with --force.

With --archive: the archive repair mode (_common.archive_compare) — every
satellite's FULL source-vs-DB comparison decides its month-ends instead of
the missing-key diff + REFRESH_MONTHS refresh: every month-end missing
anywhere in history plus every shared month-end whose source indicator
columns diverged from the stored row (beyond the 6-dp tolerance) is
recomputed and upserted; db-only rows are reported, never deleted. Value
columns are the sources' own indicator columns (table_specs' source_cols)
— never the derived growth/total columns. The REFRESH_MONTHS revision
window is SUBSUMED: a later release's revised months show up as divergence
and are recomputed with the plan. The identity is a value-less month
table — its archive plan IS the missing-month diff. Mutually exclusive
with --force / --date.

Usage:
  python -m builds.pboc_stats
  python -m builds.pboc_stats --date 2026-10-31     # any day of the month
  python -m builds.pboc_stats --force
  python -m builds.pboc_stats --archive

Prerequisites:
  the stats DDL applied (database/sql/stats/pboc_*.sql) and
  ``python -m downloads.macro.pboc.stats`` run so the
  temps/pboc_stats/*.csv source files exist.

Dataframe note: tiny frames (<= ~90 rows per table) on the sanctioned
small-CSV host route — the grids are parsed with the csv module, the
derived columns are one whole-frame merge + elementwise arithmetic, and
the ONE host unwrap happens at the row-emission boundary.
"""
from __future__ import annotations

import argparse
import calendar
import datetime
import logging
import time
from typing import Dict, Optional, Set

from builds._commons.row_emission import records_from_frame


def _host(df):
    """Unwrap a cudf-backed frame to host pandas ONCE before row emission
    (records_from_frame). Frames stay cudf-dispatched through all
    processing — host conversion happens only at this final boundary."""
    return df.to_pandas() if hasattr(df, "to_pandas") else df


from _common.build_commons import (
    add_common_build_args,
    copy_or_upsert_split_async,
    enforce_date_force_exclusion,
    forced_date_scope,
    get_db_or_exit,
    parse_date_arg,
    print_build_header,
    print_wall_time,
    truncate_table_async,
)
from _common.sql_views import render_sql_view

from builds.pboc_stats.csv_converter import PbocTableParser
from builds.pboc_stats.paths import PBOC_STATS_DIR, discover_source_files
from builds.pboc_stats.table_specs import (
    IDENTITY_TABLE,
    TABLE_SPECS,
    frame_cols,
)

logger = logging.getLogger(__name__)

IDENTITY_COLS = ["date"]
EXISTING_DATES_VIEW = "builds/pboc_stats/existing_dates"

#: slug → the stats table it builds (the identity rides the slug
#: "identity" in the same shape so every table is handled alike)
TABLE_OF: Dict[str, str] = {"identity": IDENTITY_TABLE,
                            **{spec.slug: spec.table for spec in TABLE_SPECS}}


def _table_key(table: str) -> str:
    return table.split(".", 1)[1]


class PbocStatsPipeline:
    """Argv-scoped PBoC statistics build (the UsMacroPipeline shape:
    ``__init__`` parses sys.argv — the PbocStatsBuild delegate passes no
    namespace — and ``run()`` holds the flow)."""

    #: The newest existing month-ends of each table re-upserted from the
    #: fresh sources on every incremental run (the revision window).
    REFRESH_MONTHS = 3

    def __init__(self, args: argparse.Namespace | None = None) -> None:
        if args is None:
            ap = argparse.ArgumentParser()
            add_common_build_args(ap)
            # --archive (the repair run mode) lives on the INNER parser —
            # the PbocStatsBuild delegate parses leniently
            # (allow_unknown_args); its usage contract is validated here,
            # right after the parse.
            from _common.archive_compare import add_archive_arg

            add_archive_arg(ap)
            args = ap.parse_args()
            from _common.archive_compare import validate_archive_mode

            validate_archive_mode(args)
        self.args: argparse.Namespace = args

    async def insert_rows(self, conn, table: str, rows: list) -> None:
        """COPY/upsert rows into table (PK date) and print the outcome line."""
        n_copied, n_upserted = await copy_or_upsert_split_async(conn, table, rows, ["date"])
        total = n_copied + n_upserted
        via = "COPY" if n_copied > 0 and n_upserted == 0 else \
              f"COPY+upsert ({n_copied}+{n_upserted})" if n_copied > 0 else \
              "upsert"
        logger.info(f"    [DB] Inserted {total:,} rows into {table} via {via}")

    # ------------------------------------------------------------------
    # Frame building
    # ------------------------------------------------------------------
    def load_frames(self) -> Dict[str, tuple]:
        """(spec, frame) per table over the full history (ONE parse of
        every source — the --archive comparisons compare these frames
        against the tables); a table with no parsable source is absent."""
        sources = discover_source_files()
        frames: Dict[str, tuple] = {}
        for spec in TABLE_SPECS:
            mine = [source for (slug, _), source in sources.items() if slug == spec.slug]
            if not mine:
                logger.warning("    [%s] no source file under %s — table skipped this run",
                               spec.slug, PBOC_STATS_DIR)
                continue
            frame = PbocTableParser(spec).load_frame(mine)
            if frame is None:
                continue
            frames[spec.slug] = (spec, frame)
        return frames

    @staticmethod
    def _rows_of(frames: Dict[str, tuple]) -> Dict[str, list]:
        """DB rows per (spec, frame) — ONE host unwrap at the emission
        boundary (records_from_frame: datetime.date dates, NaN→None)."""
        return {slug: records_from_frame(_host(frame), frame_cols(spec))
                for slug, (spec, frame) in frames.items()}

    @staticmethod
    async def _existing_dates(conn) -> Dict[str, Set[datetime.date]]:
        """Per table (slug → dates) off the sql_views template."""
        view = render_sql_view(EXISTING_DATES_VIEW)
        db_rows = await conn.fetch(view.sql, *view.params)
        existing: Dict[str, Set[datetime.date]] = {}
        key_to_slug = {_table_key(table): slug for slug, table in TABLE_OF.items()}
        for row in db_rows:
            slug = key_to_slug.get(row["table_key"])
            if slug is None:
                raise RuntimeError(
                    f"{EXISTING_DATES_VIEW} lists table {row['table_key']!r} — "
                    "no such table in builds.pboc_stats")
            existing.setdefault(slug, set()).add(row["date"])
        return existing

    @staticmethod
    def _forced_month_end(forced: Optional[datetime.date]) -> Optional[datetime.date]:
        """--date names a month; the family's grain is its calendar
        month-end."""
        if forced is None:
            return None
        return forced.replace(day=calendar.monthrange(forced.year, forced.month)[1])

    # ------------------------------------------------------------------
    # Main flow
    # ------------------------------------------------------------------
    async def run(self) -> None:
        # --date / --force are mutually exclusive; parse the forced date early.
        enforce_date_force_exclusion(self.args)
        forced = self._forced_month_end(parse_date_arg(self.args.date))

        t0 = time.time()
        print_build_header(
            "BUILD PBOC MONTHLY STATISTICS (AFRE + MONEY & CREDIT + RESERVES + OVERSEAS HOLDINGS)  ·  missing month-ends + newest-row-refresh → DATABASE",
            **{
                "Source dir": PBOC_STATS_DIR,
                "Tables": " · ".join(spec.title for spec in TABLE_SPECS),
            },
        )

        # ------------------------------------------------------------------
        # (1) Read the source CSVs + compute the derived columns
        # ------------------------------------------------------------------
        logger.info("\n[1/4] Reading source CSVs (full history per table) …")
        frames = self.load_frames()
        rows = self._rows_of(frames)
        if not rows:
            logger.error("    [FATAL] no parsable PBoC statistics source under %s", PBOC_STATS_DIR)
            raise SystemExit(1)

        # ------------------------------------------------------------------
        # (2) Missing-key discovery (per-table PK: the month-end date)
        # ------------------------------------------------------------------
        logger.info("\n[2/4] Discovering missing month-ends …")
        available: Dict[str, Set[datetime.date]] = {
            slug: {r["date"] for r in table_rows} for slug, table_rows in rows.items()}
        available_identity: Set[datetime.date] = set().union(*available.values())
        logger.info(
            "    %d month-ends available (%s)",
            len(available_identity),
            ", ".join(f"{len(dates)} {slug}" for slug, dates in available.items()))

        conn = await get_db_or_exit()
        refresh: Dict[str, Set[datetime.date]] = {slug: set() for slug in rows}
        if forced is not None:
            # --date mode: bypass the DB missing-key skip — the forced month
            # is ALWAYS processed (existing rows refresh via the upsert path).
            scoped = forced_date_scope(available_identity, forced, "temps/pboc_stats CSVs")
            missing_identity = scoped
            missing = {slug: dates & scoped for slug, dates in available.items()}
        elif self.args.force:
            # --force: purge the scope first (children before the identity
            # parent — FK), so all source rows are treated as missing.
            logger.info("    [FORCE] truncating the five satellites + stats.pboc_monthly_identity")
            for spec in TABLE_SPECS:
                await truncate_table_async(conn, spec.table)
            await truncate_table_async(conn, IDENTITY_TABLE)
            missing_identity = available_identity
            missing = {slug: set(dates) for slug, dates in available.items()}
        elif self.args.archive:
            # --archive: every satellite's FULL source-vs-DB comparison
            # decides its month-ends (the _common.archive_compare
            # contract) — every month-end missing anywhere in history
            # plus every shared month-end whose source indicator columns
            # diverged from the stored row; db-only rows are reported by
            # each plan, never deleted. Value columns are the source's
            # own indicator columns (table_specs' source_cols — never the
            # derived growth/total columns). The REFRESH_MONTHS revision
            # window is SUBSUMED: a later release's revised months show
            # up as divergence and are recomputed with the plan (the
            # wiring contract's stated choice for this task). The
            # identity is a value-less month table — its archive plan is
            # the plain missing-month diff.
            from _common.archive_compare import (
                ArchiveComparison,
                CallableSourceAdapter,
            )

            existing = await self._existing_dates(conn)
            missing_identity = available_identity - existing.get("identity", set())
            missing = {}
            for slug, (spec, frame) in frames.items():
                comparison = ArchiveComparison(
                    source=CallableSourceAdapter(
                        loader=lambda f=_host(frame): f,
                        key_cols=("date",),
                        value_cols=list(spec.source_cols),
                        label=f"temps/pboc_stats/{spec.slug}_*.csv",
                    ),
                    target_table=spec.table,
                    conn=conn,
                    logger=logger,
                )
                plan = await comparison.run()
                missing[slug] = set(plan.recompute_dates)
        else:
            existing = await self._existing_dates(conn)
            missing = {slug: dates - existing.get(slug, set())
                       for slug, dates in available.items()}
            missing_identity = available_identity - existing.get("identity", set())
            # Newest-row refresh: the PBoC revises the latest months in
            # later releases (and the newest month can land partially
            # filled) — re-upsert each table's newest existing month-ends
            # still present in the fresh sources.
            for slug, dates in existing.items():
                if slug == "identity":
                    continue
                newest = sorted(dates)[-self.REFRESH_MONTHS:]
                refresh[slug] = set(newest) & available.get(slug, set())
        n_missing = sum(len(d) for d in missing.values())
        n_refresh = sum(len(d) for d in refresh.values())
        logger.info(
            "    [DB] missing: %d identity month-ends, %d satellite rows%s",
            len(missing_identity), n_missing,
            f" + {n_refresh} newest-row refresh(es)" if n_refresh else "")
        if not missing_identity and not n_missing and not n_refresh:
            logger.info("    [INFO] Database is up to date — no new PBoC statistics rows to insert")
            print_wall_time(t0)
            return

        # ------------------------------------------------------------------
        # (3) Emit rows filtered to the missing + refresh month-ends
        # ------------------------------------------------------------------
        logger.info("\n[3/4] Emitting rows (missing month-ends + newest-row refreshes) …")
        identity_rows = [{"date": d} for d in sorted(missing_identity)]
        table_rows = {
            slug: [r for r in rows[slug] if r["date"] in missing[slug] | refresh[slug]]
            for slug in rows
        }
        logger.info(
            f"    {len(identity_rows):,} identity rows, "
            + ", ".join(f"{len(table_rows[slug])} {slug}" for slug in table_rows))

        # ------------------------------------------------------------------
        # (4) Insert (identity first — the satellites FK it)
        # ------------------------------------------------------------------
        logger.info("\n[4/4] Inserting to database (identity → the five satellites) …")
        if identity_rows:
            await self.insert_rows(conn, IDENTITY_TABLE, identity_rows)
        for spec in TABLE_SPECS:
            if table_rows.get(spec.slug):
                await self.insert_rows(conn, spec.table, table_rows[spec.slug])

        print_wall_time(t0)
