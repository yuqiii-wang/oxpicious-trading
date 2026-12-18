"""builds.bond.pipeline — Build debt-market daily and insert to database.

Aggregates daily-frequency data sources into the 10 debt/pboc tables:

  1. PBoC OMO (Open Market Operations) daily reverse-repo announcements
     → debt_omo table (incl. the overnight variety 隔夜逆回购 as
     omo_rate_1d / omo_quantity_1d, parsed from the same bulletins)
  2. PBoC outright-repo tender announcements as date markers
     → debt_outright_repo table
  3. PBoC MLF (Medium-term Lending Facility) tender → debt_mlf table
  4. Repo lifecycle tracking (running cumulative)      → debt_repo table
  5. SHIBOR daily fixing rates                         → debt_shibor table
  6. China bond (中债国债) daily yield-curve data       → debt_treasury table
  7. PBoC LPR (Loan Prime Rate) monthly announcements   → debt_lpr table
  8. PBoC Open Market Announcements policy notices      → pboc_oma table
  9. ChinaBond credit-bond yield curves (12 curves × tenors, long format
     + same-tenor treasury spreads)                     → debt_credit_curve
     (step 2c — OWN-KEY incremental against its own PK, immune to the
     calendar early exit; the other 7 date-keyed debt_* tables key
     their missing-data detection on the shared session calendar)
  10. ChinaMoney repo fixing rates 回购定盘利率 (FR/FDR × O/N·1W·2W)
     → debt_repo_fixing table

Missing-data detection flow (DB-first, PER LEAF TABLE — see
builds/bond/incremental.py for why the unit is the leaf's own dates and
not the shared stats.debt_calendar date set):
  1. Glob source files; read every source frame whole (the family is
     ~1.7k rows per source — the OMO frame over the FULL history, the repo
     cumulative needs it; the other builders honor --start-date/--end-date)
  2. identity: the sessions no stats.debt_calendar row holds yet (every
     source's dates — instruments, LPR, the credit curves, each leaf
     frame; the repo lifecycle's DERIVED maturity-leg dates excepted: a
     leg lands on a calendar date, holidays and weekends included, and is
     not a session) — plus, since 2026-11-29, the yield-curve identity
     stats.debt_identity: the (curve, session) pairs the two curve frames
     carry that the table lacks, each named off the debt-type
     classification (builds/bond/curve_identity.py)
  3. Each leaf table: missing_dates = its own frame dates − the dates the
     table already holds — interior holes AND the frontier alike. A date
     that rode into the calendar through another source is no longer a
     reason to skip it (that gate left stats.debt_shibor without
     2026-11-27 while the calendar held it)
  4. Path-dependent leaves (stats.debt_repo, stats.debt_omo): an INTERIOR
     backfill restates forward to the end of the frame
  5. If the calendar, the curve identity, the credit curves and every leaf
     have nothing missing: exit early (DB is up to date)
  6. Insert order: stats.debt_calendar FIRST (the FK parent of every
     debt_* leaf), then the credit curves, each leaf's scoped rows, and
     LAST the yield-curve identity stats.debt_identity (it FKs the
     calendar and only records the curves' coverage — no leaf depends on
     it)

With --force: truncate all debt tables first, so every source date is
missing (all rows go through the conflict-free COPY path).

With --date YYYY-MM-DD: build ONLY that single date and bypass the DB
missing-date skip — the date is (re)built even if already present (existing
rows are refreshed through the normal upsert path; no truncation, no
deletes). The PBoC OMA table keeps its full truncate+reload (scoping it to
one date would wipe the other announcements). Mutually exclusive with
--force.

With --archive: the archive repair mode (_common.archive_compare) — every
leaf's OWN source-vs-table comparison over the FULL history decides its
scope instead of the missing-date diff: every row missing from the table
anywhere in history plus every shared row whose source value columns
diverged from the stored row (beyond the 6-dp tolerance) is recomputed and
upserted — never purged; db-only rows are reported. Value columns are the
staged sources' own numerics (the OMO amounts, shibor/frr/treasury rates,
LPR, CDS quotes) — never a derived column (the composite means, the term
spreads, repo_net_injection/repo_cumulative, omo_rate_1d — a recompute
regenerates those). Each comparison reads the leaf's BUILT frame (the
builders' parse/aggregation semantics ride along). stats.debt_cds compares
at DATE grain — its PK keys on SMALLINT label codes the engine's
int-keyed comparisons cannot merge (reported 2026-12-16); for the same
reason the credit curves keep their own full-history (date, credit_curve,
tenor) key diff and the calendar + curve identity keep theirs (value-less
key tables — the missing-key diff IS their archive plan). The OMA reload
becomes missing-rows-only (the truncate is an archive-mode violation).
Mutually exclusive with --force / --date.

Usage:
  python -m builds.bond
  python -m builds.bond --start-date 2024-01-01 --end-date 2026-07-14
  python -m builds.bond --date 2026-07-14
  python -m builds.bond --force
  python -m builds.bond --archive

Prerequisite (the downloads tier of the nightly chain):
  python -m downloads.macro.pboc.repo_news  → instruments_combined.csv
  python -m downloads.macro.pboc.lpr_news   → lpr_combined.csv
  python -m downloads.macro.pboc.oma        → oma_combined.csv
  python -m downloads.bond.{shibor,chinabond,chinamoney} → the temps/ files
"""
from __future__ import annotations

import argparse
import asyncio
import os
import time
from datetime import date

import numpy as np
import pandas as pd

from builds._commons.row_emission import records_from_frame


def _host(df):
    """Unwrap a cudf-backed frame to host pandas ONCE before numpy
    extraction (_frame_dates / records_from_frame). Frames stay
    cudf-dispatched through all processing — host conversion happens
    only at this final boundary."""
    return df.to_pandas() if hasattr(df, "to_pandas") else df

from _common.build_commons import (
    add_common_build_args,
    enforce_date_force_exclusion,
    parse_date_arg,
    forced_date_scope,
    copy_or_upsert_split_async,
    get_db_or_exit,
    glob_source_files,
    print_build_header,
    print_wall_time,
    truncate_table_async,
    TODAY_STR,
)

from _common.df_utils import safe_columns

from builds.bond.chinabond import (
    TREASURY_ALL_COLS,
    assert_chinabond_converted,
    build_chinabond_df,
)
from builds.bond.cds import (
    assert_cds_converted,
    build_cds_df,
)
from builds.bond.credit_curve import CreditCurveBuilder, assert_credit_curve_converted
from builds.bond.curve_identity import CALENDAR_TABLE, IDENTITY_TABLE, CurveIdentityBuilder
from builds.bond.data_definitions import DebtCalendarRow, DebtCurveIdentityRow
from builds.bond.frr import (
    FRR_RATE_MAP,
    assert_frr_converted,
    build_frr_df,
)
from builds.bond.incremental import LeafScope
from builds.bond.instruments import load_pboc_instruments_df
from builds.bond.pboc_lpr import build_lpr_df
from builds.bond.pboc_oma import build_oma_df
from builds.bond.pboc_omo import (
    build_pboc_mlf_df,
    build_pboc_omo_df,
    build_pboc_outright_repo_df,
)
from builds.bond.paths import (
    CHINABOND_DIR,
    CHINAMONEY_DIR,
    CDS_DIR,
    PBOC_INSTRUMENTS_CSV,
    PBOC_LPR_CSV,
    PBOC_OMA_CSV,
    SHIBOR_DIR,
)
from builds.bond.repo_lifecycle import build_repo_lifecycle_df
from builds.bond.shibor import (
    SHIBOR_TENOR_MAP,
    assert_shibor_converted,
    build_shibor_df,
)

import logging
logger = logging.getLogger(__name__)


# ============================================================================
# The frame-fed leaf tables, in insert order. The flag marks a leaf whose
# later stored rows depend on earlier source rows (builds/bond/incremental
# .LeafScope): the repo cumulative is a running sum over the whole OMO
# history, and the overnight rate on a zero-7d-op day reads the running
# 7-day policy rate — an interior backfill there restates forward.
# stats.debt_credit_curve rides its own (date, credit_curve, tenor) key
# diff in CreditCurveBuilder; stats.pboc_oma is a truncate+reload.
# ============================================================================
LEAF_SPECS: tuple[tuple[str, bool], ...] = (
    ("stats.debt_omo",            True),
    ("stats.debt_repo",           True),
    ("stats.debt_outright_repo",  False),
    ("stats.debt_mlf",            False),
    ("stats.debt_lpr",            False),
    ("stats.debt_shibor",         False),
    ("stats.debt_repo_fixing",    False),
    ("stats.debt_treasury",       False),
    ("stats.debt_cds",            False),
)

# The PK columns each leaf upserts on — the wide leaves key on date alone;
# the LONG-grain CDS family keys on (date, cds_index, tenor).
LEAF_PK_COLUMNS: dict[str, list[str]] = {
    "stats.debt_cds": ["date", "cds_index", "tenor"],
}

# --archive (user-directed 2026-12-16): the value columns each leaf's
# staged sources THEMSELVES provide — never a derived column (the composite
# means, the term spreads, repo_net_injection/repo_cumulative and
# omo_rate_1d are regenerated by any recompute). stats.debt_cds compares
# at DATE grain: its PK keys on SMALLINT label codes and the engine's
# target fetch leaves those native-typed while the source keys are
# stringified, so an int-keyed comparison cannot merge (reported
# 2026-12-16) — date-only grains are the supported shape.
ARCHIVE_VALUE_COLS: dict[str, tuple[str, ...]] = {
    "stats.debt_omo": ("omo_rate", "omo_quantity", "omo_tenor_days",
                       "omo_quantity_1d"),
    "stats.debt_repo": ("repo_start_quantity", "repo_end_quantity"),
    "stats.debt_outright_repo": ("outright_repo_quantity",
                                 "outright_repo_tenor_days"),
    "stats.debt_mlf": ("mlf_quantity", "mlf_rate", "mlf_tenor_days"),
    "stats.debt_lpr": ("lpr_1y", "lpr_5y"),
    "stats.debt_shibor": tuple(t for _, t in SHIBOR_TENOR_MAP),
    "stats.debt_repo_fixing": tuple(t for _, t in FRR_RATE_MAP),
    "stats.debt_treasury": TREASURY_ALL_COLS,
    "stats.debt_cds": (),
}

# The staged tree each leaf's archive comparison stands for (plan-log
# labels — the comparison itself reads the leaf's BUILT frame, so the
# builders' parse/aggregation semantics ride along).
ARCHIVE_SOURCE_LABELS: dict[str, str] = {
    "stats.debt_omo": "temp_data/analysis_output/pboc_repo_news/instruments_combined.csv",
    "stats.debt_repo": "temp_data/analysis_output/pboc_repo_news/instruments_combined.csv",
    "stats.debt_outright_repo": "temp_data/analysis_output/pboc_repo_news/instruments_combined.csv",
    "stats.debt_mlf": "temp_data/analysis_output/pboc_repo_news/instruments_combined.csv",
    "stats.debt_lpr": "temps/pboc_lpr_news/lpr_combined.csv",
    "stats.debt_shibor": "temps/shibor/shibor_his_*.csv",
    "stats.debt_repo_fixing": "temps/chinamoney/frr_his_*.csv",
    "stats.debt_treasury": "temps/chinabond/chinabond_bzqx_treasury_bond_*.csv",
    "stats.debt_cds": "temps/chinamoney/cds/cds_his_*.csv",
}


def _frame_dates(df, start: str | None, end: str | None,
                 date_col: str = "date") -> set[date]:
    """A frame's ``date`` values as Python dates (ONE host unwrap + ONE
    numpy pass — Series .dt.date on a cudf-backed frame is a slow path per
    element), clipped to the CLI window. The path-dependent frames span the
    full history by design (the repo cumulative needs it); the window clip
    keeps a ranged run's SCOPE inside the requested dates."""
    if df is None or len(df) == 0:
        return set()
    days = np.asarray(_host(df)[date_col]).astype("datetime64[D]")
    if start:
        days = days[days >= np.datetime64(start, "D")]
    if end:
        days = days[days <= np.datetime64(end, "D")]
    return set(days.astype(object).tolist())


# ============================================================================
# Main pipeline
# ============================================================================
class BondPipeline:
    """Argv-scoped debt-market build (the former module-level ``main()``).

    ``__init__`` parses sys.argv exactly as the former ``main()`` did (the
    BondBuild delegate passes no namespace — ``allow_unknown_args`` keeps
    the pipeline the sys.argv owner); ``run`` holds the flow (``args`` →
    ``self.args``). The per-table scope it resolves is
    :class:`builds.bond.incremental.LeafScope`; ``scoped_rows`` is the
    frame → row-dicts boundary. ``insert_rows`` keeps its ``conn``
    parameter — the pipeline's connection is a ``run()`` local
    (get_db_or_exit), not an ``__init__`` input.
    """

    def __init__(self, args: argparse.Namespace | None = None) -> None:
        if args is None:
            ap = argparse.ArgumentParser()
            add_common_build_args(ap)
            # --archive (the repair run mode) lives on the INNER parser —
            # the BondBuild delegate parses leniently (allow_unknown_args);
            # its usage contract is validated here, right after the parse.
            from _common.archive_compare import add_archive_arg

            add_archive_arg(ap)
            args = ap.parse_args()
            from _common.archive_compare import validate_archive_mode

            validate_archive_mode(args)
        self.args: argparse.Namespace = args

    async def insert_rows(self, conn, table: str, rows, pk_cols: list, suffix: str = "") -> None:
        """COPY/upsert rows into table and print the outcome line."""
        n_copied, n_upserted = await copy_or_upsert_split_async(conn, table, rows, pk_cols)
        total = n_copied + n_upserted
        via = "COPY" if n_copied > 0 and n_upserted == 0 else \
              f"COPY+upsert ({n_copied}+{n_upserted})" if n_copied > 0 else \
              "upsert"
        logger.info(f"    [DB] Inserted {total:,} rows into {table} via {via}{suffix}")

    @staticmethod
    def scoped_rows(df, scope: LeafScope, upper: date | None = None) -> list[dict]:
        """The frame rows one leaf's scope writes — the frame stays
        cudf-dispatched through processing; the host unwrap happens ONCE
        here, the scope's mask is host numpy over the date column, and
        records_from_frame emits datetime.date + NaN→None at the DB
        boundary (no .dt.date object-date column, no to_dict("records")
        per-row extraction). ``upper`` caps a forward restatement at a CLI
        ``--end-date``."""
        if df is None or len(df) == 0 or scope.is_empty:
            return []
        host = _host(df)
        days = np.asarray(host["date"]).astype("datetime64[D]")
        host = host.loc[scope.mask(days, upper)]
        if len(host) == 0:
            return []
        return records_from_frame(host, np.asarray(host.columns).tolist())

    # ------------------------------------------------------------------
    # --archive scope resolution (user-directed 2026-12-16)
    # ------------------------------------------------------------------
    @staticmethod
    def _archive_scope_from_plan(tbl: str, plan, frame_dates: set,
                                 path_dependent: bool) -> LeafScope:
        """One leaf's LeafScope from its archive comparison's plan — the
        recompute set (missing ∪ divergent) becomes the scope's dates,
        and for a path-dependent leaf an affected date INSIDE the frame's
        history anchors a forward restatement (a repaired interior row
        stales every later stored repo cumulative / overnight rate), so
        the scope rewrites from the earliest affected date on — riding
        the normal upsert path, never a purge.

        The recompute set is intersected with the leaf's SESSION-CLIPPED
        frame dates (the repo lifecycle's maturity legs land on
        date + tenor_days — weekends/holidays that the calendar gate
        deliberately keeps out of debt_calendar AND stats.debt_repo):
        those legs are absent from the target by design, so a raw
        comparison flags them missing forever, the FK would reject them
        at the write, and the restate anchor would never converge."""
        missing = set(plan.recompute_dates) & set(frame_dates)
        restate_from = None
        if path_dependent and missing:
            earliest = min(missing)
            if any(d > earliest for d in frame_dates - missing):
                restate_from = earliest
        return LeafScope(table=tbl, path_dependent=path_dependent,
                         missing_dates=missing, restate_from=restate_from,
                         allowed_dates=frozenset(frame_dates))

    async def _archive_leaf_scopes(self, conn, frames,
                                   frame_dates: dict, start, end) -> dict:
        """--archive: every leaf's scope from its OWN source-vs-table
        comparison (the _common.archive_compare contract) instead of the
        missing-date diff — see the module docstring. The comparison's
        source is the leaf's BUILT frame, window-clipped the way
        _frame_dates clips the incremental scope (the CLI --start/--end
        window narrows the comparison the same way it narrows any
        scope)."""
        from _common.archive_compare import ArchiveComparison, CallableSourceAdapter

        scopes: dict[str, LeafScope] = {}
        for tbl, path_dependent in LEAF_SPECS:
            df = frames[tbl]
            frame = None
            value_cols: list[str] = []
            if df is not None and len(df) > 0:
                host = _host(df)
                if start or end:
                    days = np.asarray(host["date"]).astype("datetime64[D]")
                    keep = np.ones(days.shape, dtype=bool)
                    if start:
                        keep &= days >= np.datetime64(start, "D")
                    if end:
                        keep &= days <= np.datetime64(end, "D")
                    host = host.loc[keep]
                frame = host
                present = set(safe_columns(host))
                value_cols = [c for c in ARCHIVE_VALUE_COLS[tbl]
                              if c in present]
            plan = await ArchiveComparison(
                source=CallableSourceAdapter(
                    loader=lambda f=frame: f,
                    key_cols=("date",),
                    value_cols=value_cols,
                    label=ARCHIVE_SOURCE_LABELS[tbl],
                ),
                target_table=tbl,
                conn=conn,
                logger=logger,
            ).run()
            scopes[tbl] = self._archive_scope_from_plan(
                tbl, plan, frame_dates[tbl], path_dependent)
        return scopes

    async def run(self) -> None:
        # --date / --force are mutually exclusive; parse the forced date early.
        enforce_date_force_exclusion(self.args)
        forced = parse_date_arg(self.args.date)
        # Single-date scope: every date-driven reader below is restricted to the
        # forced date. PBoC OMA (step 2b) is exempt — it always truncates+
        # reloads the whole table, so scoping it to one date would wipe all
        # other OMA rows.
        oma_start, oma_end = self.args.start_date, self.args.end_date
        if forced is not None:
            # Single-date scope overrides any explicit --start-date/--end-date.
            self.args.start_date = self.args.end_date = forced.isoformat()

        t0 = time.time()
        credit_builder = CreditCurveBuilder()
        print_build_header(
            "BUILD DEBT MARKET BASELINE  ·  missing-dates-only → DATABASE",
            **{
                "PBoC instr CSV": PBOC_INSTRUMENTS_CSV,
                "PBoC LPR CSV":   PBOC_LPR_CSV,
                "PBoC OMA CSV":   PBOC_OMA_CSV,
                "SHIBOR dir":     SHIBOR_DIR,
                "China bond dir": CHINABOND_DIR,
                "ChinaMoney dir": CHINAMONEY_DIR,
                "Date range":     f"{self.args.start_date or '(all)'} → {self.args.end_date or '(all)'}",
                "Today":          TODAY_STR,
            }
        )
        if forced is not None:
            logger.info(f"[DATE MODE] Forced single-date build: {forced}")

        if not os.path.exists(PBOC_INSTRUMENTS_CSV):
            # Non-fatal: OMA reload can still proceed. The debt_* tables just
            # won't get new dates from the instruments CSV.
            logger.warning(f"\n  [WARN] {PBOC_INSTRUMENTS_CSV} not found — debt_* tables will "
                  f"not be updated. Run `python -m downloads.macro.pboc.repo_news` "
                  f"to enable debt loading. Continuing with OMA-only reload.")

        # ------------------------------------------------------------------
        # (1) Discover source files (fast — filenames only, no reading)
        # ------------------------------------------------------------------
        logger.info("\n[1/5] Discovering source files …")
        shibor_files_all = glob_source_files(SHIBOR_DIR, "shibor_his_*.csv")
        chinabond_files_all = glob_source_files(CHINABOND_DIR, "chinabond_bzqx_treasury_bond_*.csv")
        frr_files_all = glob_source_files(CHINAMONEY_DIR, "frr_his_*.csv")
        cds_files_all = glob_source_files(CDS_DIR, "cds_his_*.csv")
        credit_files_all = credit_builder.credit_files_all()
        # CSV ONLY — an xlsx whose canonical CSV was never converted is a
        # downloads bug: fail loudly here instead of silently skipping dates.
        assert_shibor_converted()
        assert_chinabond_converted()
        assert_credit_curve_converted()
        assert_frr_converted()
        assert_cds_converted()
        logger.info(f"    → SHIBOR: {len(shibor_files_all)} yearly files")
        logger.info(f"    → China bond: {len(chinabond_files_all)} yearly files")
        logger.info(f"    → Repo fixings: {len(frr_files_all)} yearly files")
        logger.info(f"    → CDS indexes: {len(cds_files_all)} month files")
        logger.info(f"    → Credit curves: {len(credit_files_all)} yearly files "
              f"({len(credit_builder.credit_files_by_curve())} curves)")

        # ------------------------------------------------------------------
        # (2) Connect to DB and find missing dates
        # ------------------------------------------------------------------
        logger.info("\n[2/5] Connecting to database and detecting missing dates …")
        conn = await get_db_or_exit()

        try:
            if self.args.force:
                logger.info("    [DB] Force mode: truncating existing tables")
                for tbl in ("stats.pboc_oma",
                            "stats.debt_lpr", "stats.debt_treasury", "stats.debt_shibor",
                            "stats.debt_repo_fixing", "stats.debt_cds",
                            "stats.debt_mlf", "stats.debt_outright_repo", "stats.debt_repo",
                            "stats.debt_omo", "stats.debt_credit_curve",
                            IDENTITY_TABLE, CALENDAR_TABLE):
                    await truncate_table_async(conn, tbl)

            # ------------------------------------------------------------------
            # (2b) Always reload PBoC OMA (small dataset, no FK to debt_calendar)
            # ------------------------------------------------------------------
            logger.info("\n[2b/5] Reloading PBoC OMA announcements (always truncate+insert) …")
            # --date mode keeps the CLI range here (full reload by default) so
            # the truncate below never shrinks the table to a single date.
            oma_df = build_oma_df(oma_start, oma_end, verbose=True)
            if self.args.archive:
                # --archive never purges: the (date, title) comparison
                # decides the MISSING announcements — upsert only; db-only
                # rows are reported by the plan, never deleted. The table
                # is all-text — no numeric value columns to value-compare
                # (the engine compares floats only), so the plan is the
                # missing-key comparison.
                from _common.archive_compare import (
                    ArchiveComparison,
                    CallableSourceAdapter,
                )

                if oma_df is None or len(oma_df) == 0:
                    logger.info(f"    [DB] No OMA rows to insert into stats.pboc_oma")
                else:
                    oma_host = _host(oma_df)
                    comparison = ArchiveComparison(
                        source=CallableSourceAdapter(
                            loader=lambda f=oma_host: f,
                            key_cols=("date", "title"),
                            value_cols=(),
                            label="temps/pboc_oma_news/oma_combined.csv",
                        ),
                        target_table="stats.pboc_oma",
                        conn=conn,
                        logger=logger,
                    )
                    await comparison.run()
                    kept = comparison.filter_recompute(oma_host)
                    if len(kept) > 0:
                        # Host unwrap + records_from_frame: datetime64 dates
                        # emit as datetime.date (M-branch), NaN→None swept
                        oma_cols = np.asarray(kept.columns).tolist()
                        await self.insert_rows(conn, "stats.pboc_oma",
                                          records_from_frame(kept, oma_cols),
                                          ["date", "title"])
                    else:
                        logger.info(f"    [DB] No new rows to insert into stats.pboc_oma")
            else:
                # Always truncate so the table matches the latest CSV exactly. The
                # dataset is small (~15 rows) and announcements may occur on non-
                # trading days, so the missing-dates-only logic does not apply.
                await truncate_table_async(conn, "stats.pboc_oma")
                if oma_df is not None and len(oma_df) > 0:
                    # Host unwrap + records_from_frame: datetime64 dates emit as
                    # datetime.date (M-branch), NaN→None swept — no object-date
                    # column, no to_dict("records") per-row proxy extraction
                    oma_rows = _host(oma_df)
                    oma_cols = np.asarray(oma_rows.columns).tolist()
                    await self.insert_rows(conn, "stats.pboc_oma",
                                      records_from_frame(oma_rows, oma_cols),
                                      ["date", "title"])
                else:
                    logger.info(f"    [DB] No OMA rows to insert into stats.pboc_oma")

            # ------------------------------------------------------------------
            # (2c) ChinaBond credit curves — OWN-KEY incremental. The credit
            # table's keys are (date, credit_curve, tenor): a date-grain
            # scope would stay empty after the first load and the curves
            # would never backfill. Every run reads the (small) source
            # files whole and diffs against the table's own key set.
            # --date scopes to the forced date; --force starts from the
            # truncate above (empty table = all keys missing). The INSERT
            # is deferred to step 5 in EVERY mode: fk_debt_credit_curve_date
            # needs the stats.debt_calendar row of a brand-new session first,
            # and a session's curves reach this step BEFORE step 5 has ever
            # inserted that row — the incremental twin of the --force FK
            # crash of 2026-11-28 (inserting here crashed the build on
            # every run that carried a new session, and a crashed step 5
            # never wrote the row that would let the next run past it).
            # ------------------------------------------------------------------
            logger.info("\n[2c/5] Loading ChinaBond credit curves (own-key incremental) …")
            credit_df = credit_builder.build(
                start_date=self.args.start_date, end_date=self.args.end_date, verbose=True)
            credit_rows = credit_builder.to_rows(credit_df)
            if forced is not None:
                credit_rows = [r for r in credit_rows if r["date"] == forced]
            else:
                existing_credit_keys = await CreditCurveBuilder.missing_keys(conn)
                credit_rows = [
                    r for r in credit_rows
                    if (r["date"], r["credit_curve"], r["tenor"]) not in existing_credit_keys
                ]
            credit_summary = {
                "rows": len(credit_rows),
                "max_date": max((r["date"] for r in credit_rows), default=None),
            }

            # ------------------------------------------------------------------
            # (3) Read OMO (full history for repo cumulative) + build outright/MLF/LPR
            # ------------------------------------------------------------------
            logger.info("\n[3/5] Building PBoC OMO + outright + MLF + LPR (full history for repo cumulative) …")
            # NOTE: OMO is read WITHOUT date filtering so the repo lifecycle
            # cumulative balance is computed over the full history. The
            # per-table scope below (never the read) decides what is written.
            omo_df = build_pboc_omo_df(verbose=True)
            outright_df = build_pboc_outright_repo_df(self.args.start_date, self.args.end_date, verbose=True)
            mlf_df = build_pboc_mlf_df(self.args.start_date, self.args.end_date, verbose=True)
            lpr_df = build_lpr_df(self.args.start_date, self.args.end_date, verbose=True)

            # ------------------------------------------------------------------
            # (4) Read SHIBOR + China bond + repo fixings + repo lifecycle —
            # EVERY source file. The per-table scope needs each leaf's whole
            # date set: an interior hole can sit in any year, and the old
            # "read only the years with a missing identity date" filter was
            # blind to exactly those (the family is ~1.7k rows per source —
            # reading it whole costs well under a second).
            # ------------------------------------------------------------------
            logger.info("\n[4/5] Building SHIBOR + repo lifecycle + China bond (every source file) …")
            shibor_df = build_shibor_df(self.args.start_date, self.args.end_date, verbose=True,
                                             files=shibor_files_all)
            frr_df = build_frr_df(self.args.start_date, self.args.end_date, verbose=True,
                                  files=frr_files_all)
            cds_df = build_cds_df(self.args.start_date, self.args.end_date, verbose=True,
                                  files=cds_files_all)
            repo_lifecycle_df = build_repo_lifecycle_df(omo_df)
            if len(repo_lifecycle_df):
                logger.info(f"    [REPO-LIFECYCLE] {len(repo_lifecycle_df)} daily records, "
                      f"peak cumulative (yuan): "
                      f"{repo_lifecycle_df['repo_cumulative'].max():,.0f}")
            chinabond_df = build_chinabond_df(self.args.start_date, self.args.end_date, verbose=True,
                                               files=chinabond_files_all)

            # ------------------------------------------------------------------
            # Per-table missing-date scope (builds/bond/incremental.py): each
            # leaf diffs its OWN frame dates against its OWN table, so a
            # session that another source already rode into the calendar
            # is still written where it is missing. The calendar takes every
            # source's dates — an instruments-only date (a bulletin with no
            # reverse-repo / overnight leg) stays a debt_calendar row.
            # ------------------------------------------------------------------
            start, end = self.args.start_date, self.args.end_date
            frames = {
                "stats.debt_omo":            omo_df,
                "stats.debt_repo":           repo_lifecycle_df,
                "stats.debt_outright_repo":  outright_df,
                "stats.debt_mlf":            mlf_df,
                "stats.debt_lpr":            lpr_df,
                "stats.debt_shibor":         shibor_df,
                "stats.debt_repo_fixing":    frr_df,
                "stats.debt_treasury":       chinabond_df,
                "stats.debt_cds":            cds_df,
            }
            frame_dates = {tbl: _frame_dates(df, start, end)
                           for tbl, df in frames.items()}
            # The repo-lifecycle frame is DERIVED: its maturity legs fall on
            # calendar dates (date + tenor), holidays and weekends included
            # — 126 of them over 2020-2026. They are not sessions: kept out
            # of stats.debt_calendar (one row per trading day, the x-axis of
            # every Debt panel) and out of the stored repo table, exactly as
            # the calendar gate always left them. The stored
            # repo_cumulative is still computed over the FULL leg set (the
            # frame is), so a dropped holiday leg shows as a step in the
            # stored series — where the leg belongs is a semantics call
            # (calendar date vs rolled to the next session) that also binds
            # the UI's JS port; it is not made here.
            session_dates: set[date] = set()
            for tbl, dates in frame_dates.items():
                if tbl != "stats.debt_repo":
                    session_dates |= dates
            session_dates |= _frame_dates(credit_df, start, end)
            session_dates |= _frame_dates(cds_df, start, end)
            session_dates |= _frame_dates(load_pboc_instruments_df(verbose=False),
                                           start, end, "pub_date")
            frame_dates["stats.debt_repo"] &= session_dates

            if forced is not None:
                # --date mode bypasses the DB missing-date skip below: the
                # forced date is ALWAYS written (existing rows refresh
                # through the upsert path; no truncation, no deletes). A
                # forced date no source holds is fatal.
                forced_date_scope(session_dates, forced)

            # The two identity tables each diff their OWN keys
            # (builds/bond/curve_identity.py): the session calendar its
            # dates, the yield-curve identity the (curve, session) pairs
            # of the two curve frames — every curve named off the
            # debt-type classification.
            curves = await CurveIdentityBuilder.load_curves(conn)
            identity_scope = await CurveIdentityBuilder(start, end).resolve(
                conn, session_dates=session_dates,
                treasury_df=chinabond_df, credit_df=credit_df,
                curves=curves, forced=forced)
            scopes: dict[str, LeafScope] = {}
            if self.args.archive:
                # --archive: every leaf's plan comes from its OWN
                # source-vs-table comparison (the scope is built from the
                # plan, not find_missing_dates — see the module docstring).
                # The credit curves above keep their own (date,
                # credit_curve, tenor) key diff — the full-history
                # missing-key comparison their int-code grain needs (the
                # engine's int-keyed comparisons cannot merge — see
                # ARCHIVE_VALUE_COLS); the calendar + curve identity below
                # keep theirs (value-less key tables — the missing-key
                # diff IS their archive plan).
                scopes = await self._archive_leaf_scopes(
                    conn, frames, frame_dates, start, end)
            else:
                for tbl, path_dependent in LEAF_SPECS:
                    scopes[tbl] = await LeafScope.resolve(
                        conn, tbl, frame_dates[tbl],
                        path_dependent=path_dependent, forced=forced)

            logger.info(f"    [DB] {len(identity_scope.calendar_dates)} sessions missing from "
                        f"{CALENDAR_TABLE}; {len(identity_scope.curve_rows)} (curve, session) rows "
                        f"missing from {IDENTITY_TABLE}")
            for tbl, _ in LEAF_SPECS:
                scope = scopes[tbl]
                n_source = len(frame_dates[tbl])
                if scope.is_empty:
                    logger.info(f"    [DB] {tbl}: up to date ({n_source:,} source dates)")
                    continue
                line = (f"    [DB] {tbl}: {len(scope.missing_dates)} missing of "
                        f"{n_source:,} source dates "
                        f"({min(scope.missing_dates)} → {max(scope.missing_dates)})")
                if scope.restate_from is not None:
                    line += (f"; INTERIOR backfill — restating every row from "
                             f"{scope.restate_from} on")
                logger.info(line)

            if (identity_scope.is_empty and not credit_rows
                    and all(scope.is_empty for scope in scopes.values())):
                logger.info("    [INFO] Database is up to date — no missing debt rows to insert "
                      "(OMA already reloaded above)")
                print_wall_time(t0)
                return

            # ------------------------------------------------------------------
            # (5) Insert — the session calendar FIRST (the FK parent of
            # every leaf and of the yield-curve identity), then the credit
            # curves, each leaf's scoped rows, and LAST the yield-curve
            # identity (no leaf depends on it)
            # ------------------------------------------------------------------
            logger.info("\n[5/5] Inserting data to database (missing rows only) …")

            calendar_rows = CurveIdentityBuilder.calendar_rows(identity_scope)
            if calendar_rows:
                await self.insert_rows(conn, CALENDAR_TABLE, calendar_rows,
                                       DebtCalendarRow.KEY_COLUMNS)

            if credit_rows:
                n_credit_copied, n_credit_upserted = await CreditCurveBuilder.insert_missing(
                    conn, credit_rows)
                logger.info(
                    f"    [DB] Inserted {n_credit_copied + n_credit_upserted:,} rows into "
                    f"stats.debt_credit_curve via "
                    f"{'COPY' if n_credit_copied and not n_credit_upserted else 'COPY+upsert' if n_credit_copied else 'upsert'}"
                    f" (missing keys only, post-calendar)")

            upper = date.fromisoformat(end) if end else None
            for tbl, _ in LEAF_SPECS:
                scope = scopes[tbl]
                rows = self.scoped_rows(frames[tbl], scope, upper)
                if rows:
                    suffix = f" ({len(scope.missing_dates)} missing dates"
                    if scope.restate_from is not None:
                        suffix += f" + forward restatement from {scope.restate_from}"
                    await self.insert_rows(conn, tbl, rows,
                                       LEAF_PK_COLUMNS.get(tbl, ["date"]),
                                       suffix=suffix + ")")
                else:
                    logger.info(f"    [DB] No new rows to insert into {tbl}")

            # LAST the yield-curve identity: every session it names is a
            # calendar row by now, and no leaf depends on it.
            curve_identity_rows = CurveIdentityBuilder.identity_rows(identity_scope)
            if curve_identity_rows:
                await self.insert_rows(conn, IDENTITY_TABLE, curve_identity_rows,
                                       DebtCurveIdentityRow.KEY_COLUMNS)
            else:
                logger.info(f"    [DB] No new rows to insert into {IDENTITY_TABLE}")

        finally:
            await conn.close()

        # Coverage summary (over full source range, not just missing)
        logger.info(f"\n  Coverage by source (full range):")
        if oma_df is not None and len(oma_df) > 0:
            logger.info(f"    · PBoC OMA            : {len(oma_df):>5d} announcements")
        if omo_df is not None and len(omo_df) > 0:
            n = int(omo_df["omo_rate"].notna().sum())
            logger.info(f"    · PBoC OMO rate       : {n:>5d} days")
        if outright_df is not None and len(outright_df) > 0:
            n = int((outright_df["outright_repo_marker"] == 1).sum())
            logger.info(f"    · PBoC outright-repo  : {n:>5d} announcements")
        if mlf_df is not None and len(mlf_df) > 0:
            n = int((mlf_df["mlf_marker"] == 1).sum())
            logger.info(f"    · PBoC MLF            : {n:>5d} announcements")
        if lpr_df is not None and len(lpr_df) > 0:
            n = int(lpr_df["lpr_1y"].notna().sum())
            logger.info(f"    · PBoC LPR (1Y)       : {n:>5d} announcements")
        if shibor_df is not None and len(shibor_df) > 0:
            n = int(shibor_df["shibor_o_n"].notna().sum())
            logger.info(f"    · SHIBOR O/N          : {n:>5d} days")
        if frr_df is not None and len(frr_df) > 0:
            n = int(frr_df["fr_007"].notna().sum())
            logger.info(f"    · Repo fixing FR007   : {n:>5d} days")
        if cds_df is not None and len(cds_df) > 0:
            n = int(cds_df["date"].nunique())
            logger.info(f"    · CDS indexes          : {n:>5d} sessions "
                  f"({len(cds_df):,} quotes)")
        if chinabond_df is not None and len(chinabond_df) > 0:
            n = int(chinabond_df["cb_1y"].notna().sum())
            logger.info(f"    · China bond 1Y yield  : {n:>5d} days")
        if credit_summary["rows"]:
            logger.info(f"    · Credit curves        : {credit_summary['rows']:>5d} new rows "
                  f"(latest {credit_summary['max_date']})")

        print_wall_time(t0)
