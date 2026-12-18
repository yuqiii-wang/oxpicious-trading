"""builds.sec_info — Build SZSE ETF quarterly report registry + issuer registry.

Loads three DB targets from the SZSE ETF quarterly report CSVs
(temps/szse_etf_reports/<code>/<code>_<YYYYQn>_*.csv) plus the curated
sec_issuers.json:

  1. stats.sec_issuers  — truncate + rebuild from database/sec_statics/sec_issuers.json
                         (migrated here from builds.classification).
  2. stats.sec_info    — one row per fund code, static attributes from the
                         LATEST identify.csv (latest-value snapshot).
  3. stats.sec_reports — one row per (code, report quarter): report header +
                         asset-allocation MIX (equity / fixed income / cash /
                         derivatives / ...) + section content flags.
  4. stats.sec_composition — top10_holdings.csv injection (source_type='etf',
                         snapshot_date = report quarter-end). Skips snapshots
                         already loaded by builds.etf so full-composition data
                         is never overwritten by the smaller top-10 source.

Missing-data pattern (DB-first):
  · sec_info    — query existing {code: last_report_date}; only write codes
                  whose latest report_date is newer (or new codes).
  · sec_reports — query existing (code, report_date) pairs; skip present.
  · sec_composition — query existing (code, snapshot_date) pairs; skip present.
  · sec_issuers  — always truncate + rebuild (keeps JSON in sync).

With --force: truncate sec_info + sec_reports + sec_issuers first, then load
all.  sec_composition is NEVER force-cleared here (only missing snapshots are
added — builds.etf owns the ETF composition truncation).

With --date YYYY-MM-DD: single-report-quarter rebuild — every parsed
collection is restricted to that quarter-end report date, and the sec_info /
sec_reports missing-data skips are bypassed (rows are refreshed through the
normal upsert paths; no truncation, no deletes).  The sec_issuers
truncate+rebuild is skipped (date-independent registry — run without --date
to refresh it).  sec_composition keeps its missing-snapshot guard in every
mode: the top-10 source never overwrites snapshots already loaded by
builds.etf.  Mutually exclusive with --force.

Usage:
  python -m builds.sec_info              # incremental (missing data only)
  python -m builds.sec_info --force      # truncate sec_info + sec_reports + sec_issuers, reload all
  python -m builds.sec_info --date 2025-12-31  # force one report quarter-end (upsert refresh, no truncate)
  python -m builds.sec_info --no-issuers  # skip sec_issuers rebuild
  python -m builds.sec_info --no-composition  # skip top10 → sec_composition injection
  python -m builds.sec_info --archive    # full staged-vs-DB repair

With --archive (user-directed 2026-12-16, _common.archive_compare): the
staged report csvs' row assembly is key-compared against the DB over
the FULL history — (code, report_date) pairs vs stats.sec_reports, the
top10 (code, snapshot_date) pairs vs stats.sec_composition — and the
plans' missing pairs are re-upserted through the normal write paths;
DB-only rows are reported, never deleted. stats.sec_issuers is an
ALWAYS truncate+rebuild registry (its source is the curated JSON, not
a dated dataset) — archive is a natural no-op for it and the rebuild is
skipped (archive never purges). stats.sec_info is a per-code
latest-value snapshot (PK (code)) — its own staged-latest-vs-stored
skip IS the code-grain comparison, so it keeps its existing guard.
Mutually exclusive with --force / --date (validated centrally).

The :class:`SecInfoBuild` entry class (a :class:`DataBuild` subclass)
owns the runtime lifecycle + common argparse; the CSV-scanning pipeline
stays in the module-level helpers below (pandas-free — no cudf
activation needed by this build).
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List

from _common.data_build import DataBuild
from _common.log_setup import setup_logging

logger = setup_logging("sec_info")

from builds.sec_info.paths import SZSE_REPORTS_DIR  # noqa: E402
from builds.sec_info.loaders import (  # noqa: E402
    iter_report_files, load_identify, load_asset_portfolio, load_top10_holdings,
)
from builds.sec_info.upsert import (  # noqa: E402
    SecInfoUpsert, build_sec_info_rows, build_sec_reports_rows, build_composition_rows,
)
from builds.classification.sector_industry.issuers import load_issuers  # noqa: E402


# Default MIX columns (NULL when asset_portfolio.csv is empty / absent).
_MIX_COLS = [
    "equity_amt", "equity_pct", "fixed_income_amt", "fixed_income_pct",
    "precious_metal_amt", "precious_metal_pct", "derivatives_amt", "derivatives_pct",
    "reverse_repo_amt", "reverse_repo_pct", "bank_deposit_amt", "bank_deposit_pct",
    "other_assets_amt", "other_assets_pct", "total_assets_amt", "total_assets_pct",
]
# Full sec_reports column list (order matches the table DDL).
_REPORT_COLS = [
    "code", "report_period", "report_year", "report_quarter", "report_date",
    "total_shares", "total_shares_text",
] + _MIX_COLS + [
    "has_asset_portfolio", "has_industry_portfolio", "has_top10_holdings",
    "has_bond_type_portfolio", "has_top10_bonds", "has_remaining_maturity",
    "n_asset_portfolio_rows", "n_industry_portfolio_rows", "n_top10_holdings_rows",
    "n_bond_type_portfolio_rows", "n_top10_bonds_rows", "n_remaining_maturity_rows",
]


def _parse_issuers_from_json() -> List[Dict[str, Any]]:
    """Load sec_issuers.json → list of issuer dicts (empty on failure)."""
    # load_issuers prints its own [ISSUERS] line; reuse it for consistency.
    return load_issuers()


def _gather_reports(reports_dir: str) -> tuple:
    """Scan + parse all report CSVs.

    Returns (latest_per_code, report_rows, top10_snapshots):
      latest_per_code   — {code: identify_dict} keeping the NEWEST report per code
                          (for sec_info statics).
      report_rows       — list of full sec_reports row dicts (header + MIX +
                          content flags), one per (code, quarter).
      top10_snapshots   — list of {etf_code, snapshot_date, holdings} for
                          sec_composition injection (only reports with
                          has_top10_holdings + a non-empty top10_holdings.csv).
    """
    files = iter_report_files(reports_dir)
    # Group file paths by (code, year, quarter) → {type: path}.
    by_key: Dict[tuple, Dict[str, str]] = {}
    for code, year, quarter, ftype, path in files:
        by_key.setdefault((code, year, quarter), {})[ftype] = path

    latest_per_code: Dict[str, Dict[str, Any]] = {}
    report_rows: List[Dict[str, Any]] = []
    top10_snapshots: List[Dict[str, Any]] = []

    for (code, year, quarter), ftypes in sorted(by_key.items()):
        id_path = ftypes.get("identify")
        if id_path is None:
            continue
        info = load_identify(id_path)
        if info is None:
            continue
        report_date = info["report_date"]

        # Track the latest identify per code for sec_info statics.
        prev = latest_per_code.get(code)
        if prev is None or report_date > prev["report_date"]:
            latest_per_code[code] = info

        # Build the sec_reports row: header + content flags from identify, then
        # overlay the asset-allocation MIX from asset_portfolio.csv.
        row: Dict[str, Any] = {c: info.get(c) for c in _REPORT_COLS}
        ap_path = ftypes.get("asset_portfolio")
        if ap_path:
            mix = load_asset_portfolio(ap_path)
            for c in _MIX_COLS:
                row[c] = mix.get(c)
        report_rows.append(row)

        # top10_holdings → sec_composition snapshot (only when has_top10_holdings
        # AND the CSV has content). etf_code is BARE (2026-09-30) — joins
        # sec_composition.code / sec_classification.code directly.
        if info.get("has_top10_holdings"):
            t10_path = ftypes.get("top10_holdings")
            if t10_path:
                holdings = load_top10_holdings(t10_path)
                if holdings:
                    top10_snapshots.append({
                        "etf_code": code,
                        "snapshot_date": report_date,
                        "holdings": holdings,
                    })

    return latest_per_code, report_rows, top10_snapshots


class SecInfoBuild(DataBuild):
    """``python -m builds.sec_info`` — SZSE ETF reports + issuer registry."""

    title = "BUILD SEC INFO  ·  SZSE ETF reports + issuer registry"
    component = "sec_info"

    def add_arguments(self, parser) -> None:
        parser.add_argument("--no-issuers", action="store_true",
                            help="Skip sec_issuers rebuild (keep existing table)")
        parser.add_argument("--no-composition", action="store_true",
                            help="Skip top10_holdings → sec_composition injection")
        self.add_force_arg(parser)
        self.add_date_arg(parser)
        # --archive (user-directed 2026-12-16): the repair run mode — its
        # --force/--date conflicts are validated centrally in
        # DataPipeline.parse_argv.
        self.add_archive_arg(parser)

    def apply_args(self) -> None:
        # --date mode: mutual exclusion + parse (SystemExit 2 on bad input).
        # The forced quarter-end is validated against the parsed report dates
        # after the CSV scan, before any DB work (forced_date_scope exits(1)).
        self.forced_date = self.apply_date_force_args()
        if self.forced_date is not None:
            logger.info(f"[DATE MODE] Forced single-date build: {self.forced_date}")

    def header_fields(self) -> dict:
        from _common.build_commons import TODAY_STR

        mode = ("FORCE (truncate + reload)" if self.args.force else
                "ARCHIVE (full staged-vs-DB comparison)" if self.args.archive
                else f"DATE MODE (single-date refresh: {self.forced_date})"
                if self.forced_date is not None else
                "incremental (missing data)")
        return {
            "Reports dir": SZSE_REPORTS_DIR,
            "Today": TODAY_STR,
            "Mode": mode,
        }

    async def run(self) -> None:
        from _common.build_commons import forced_date_scope

        if not os.path.isdir(SZSE_REPORTS_DIR):
            logger.error(f"    [FATAL] Reports dir not found: {SZSE_REPORTS_DIR}")
            sys.exit(1)

        # --- 1. Scan + parse all report CSVs ---
        logger.info("\n[1/4] Scanning + parsing report CSVs …")
        latest_per_code, report_rows, top10_snapshots = _gather_reports(SZSE_REPORTS_DIR)
        n_codes = len(latest_per_code)
        n_reports = len(report_rows)
        n_top10 = len(top10_snapshots)
        n_top10_rows = sum(len(s["holdings"]) for s in top10_snapshots)
        logger.info(f"    [CSV] {n_codes} funds, {n_reports} report quarters, "
              f"{n_top10} top10 snapshots ({n_top10_rows} holdings rows)")

        # --- 1b. --date scope: restrict every parsed collection to the forced
        #     quarter-end report date (validated before any DB work) ---
        if self.forced_date is not None:
            available_dates = {r["report_date"] for r in report_rows}
            target_dates = forced_date_scope(
                available_dates, self.forced_date,
                source_label="SZSE ETF report CSVs (quarter-end report dates)")
            latest_per_code = {c: i for c, i in latest_per_code.items()
                               if i["report_date"] in target_dates}
            report_rows = [r for r in report_rows
                           if r["report_date"] in target_dates]
            top10_snapshots = [s for s in top10_snapshots
                               if s["snapshot_date"] in target_dates]
            n_codes = len(latest_per_code)
            n_reports = len(report_rows)
            n_top10 = len(top10_snapshots)
            n_top10_rows = sum(len(s["holdings"]) for s in top10_snapshots)
            logger.info(f"    [DATE MODE] Restricted to {self.forced_date}: "
                  f"{n_codes} funds, {n_reports} report quarters, "
                  f"{n_top10} top10 snapshots ({n_top10_rows} holdings rows)")

        # --- 2. Connect to DB ---
        logger.info("\n[2/4] Connecting to database …")
        conn = await self.connect_db()
        upsert = SecInfoUpsert(conn)

        try:
            # --- 2b. --archive planning (user-directed 2026-12-16) ---
            # The staged row assembly is key-compared against the two dated
            # targets over the FULL history; the plans' missing pairs are
            # what step 4 writes (existing-pair skips bypassed — the plan
            # already decided). DB-only rows are reported, never deleted.
            archive_reports: set = set()
            archive_comp: set = set()
            if self.args.archive:
                import pandas as pd
                from _common.archive_compare import (
                    ArchiveComparison,
                    CallableSourceAdapter,
                )

                for label, frame, target, out_set in (
                    ("staged ETF report csvs",
                     pd.DataFrame({
                         "report_date": [r["report_date"] for r in report_rows],
                         "code": [r["code"] for r in report_rows],
                     }),
                     "stats.sec_reports", None),
                    ("staged top10_holdings csvs",
                     pd.DataFrame({
                         "snapshot_date": [s["snapshot_date"]
                                           for s in top10_snapshots],
                         "code": [s["etf_code"] for s in top10_snapshots],
                     }),
                     "stats.sec_composition", None),
                ):
                    logger.info(f"\n[2b] Archive comparison: {label} vs "
                                f"{target} over the FULL history …")
                    comparison = ArchiveComparison(
                        source=CallableSourceAdapter(
                            loader=lambda f=frame: f,
                            key_cols=(frame.columns[0], "code"),
                            value_cols=(),
                            label=label,
                        ),
                        target_table=target,
                        conn=conn,
                        logger=logger,
                    )
                    await comparison.run()
                    pairs = {
                        (code, d)
                        for code, dates
                        in comparison.missing_dates_by_scope().items()
                        for d in dates
                    }
                    if target == "stats.sec_reports":
                        archive_reports = pairs
                    else:
                        archive_comp = pairs
                # The plans narrow the parsed collections — step 4 writes
                # exactly the missing pairs (upsert only, no purge).
                report_rows = [r for r in report_rows
                               if (r["code"], r["report_date"])
                               in archive_reports]
                top10_snapshots = [s for s in top10_snapshots
                                   if (s["etf_code"], s["snapshot_date"])
                                   in archive_comp]
                logger.info(f"[archive] plan → {len(report_rows)} report "
                      f"row(s) + {len(top10_snapshots)} top10 snapshot(s) "
                      "to restate")

            # --- 3. sec_issuers (truncate + rebuild) ---
            if self.args.no_issuers:
                logger.info("\n[3/4] sec_issuers: --no-issuers, skipping")
            elif self.args.archive:
                # sec_issuers is an ALWAYS truncate+rebuild registry rebuilt
                # from the curated sec_issuers.json — no dated source the
                # comparison could judge, and archive never purges. No-op.
                logger.info("\n[3/4] sec_issuers: ARCHIVE mode, skipping "
                      "(always-rebuilt registry — run without --archive "
                      "to refresh it)")
            elif self.forced_date is not None:
                logger.info(f"\n[3/4] sec_issuers: DATE MODE {self.forced_date}, "
                      f"skipping (date-independent registry rebuild — run "
                      f"without --date to refresh)")
            else:
                logger.info("\n[3/4] Rebuilding stats.sec_issuers …")
                issuers = _parse_issuers_from_json()
                await upsert.upsert_issuers(issuers, verbose=True)

            # --- 4. sec_info (latest snapshot per code, missing-data) ---
            logger.info("\n[4/4] Upserting stats.sec_info + sec_reports + sec_composition …")
            # --date mode bypasses the missing-data skips: the skip filters see
            # "nothing existing", so every parsed row of the forced date is
            # re-written through the normal upsert path (force stays False →
            # no truncation, no deletes).
            bypass = self.forced_date is not None
            if bypass:
                logger.info("    [DB] DATE MODE: sec_info/sec_reports missing-data "
                      "skips bypassed — forced-date rows re-upserted")
            if self.args.archive:
                logger.info("    [DB] ARCHIVE mode: sec_info keeps its "
                      "latest-value skip (a per-code snapshot — its "
                      "staged-latest-vs-stored check IS the code-grain "
                      "compare); sec_reports rides the plan above")
            # ARCHIVE mode note: sec_info is a per-code LATEST-VALUE
            # snapshot (PK (code)) — no dated history the pair-grain plan
            # could narrow; its own staged-latest-vs-stored skip is the
            # code-grain comparison and stays authoritative here.
            existing_info = {} if bypass else await upsert.fetch_existing_sec_info()
            info_rows = build_sec_info_rows(latest_per_code, existing_info, self.args.force)
            await upsert.upsert_sec_info(info_rows, self.args.force)

            # --- sec_reports (missing-data unless --force / --date; the
            #     --archive plan already pair-filtered report_rows) ---
            existing_reports = set() if (bypass or self.args.archive) \
                else await upsert.fetch_existing_sec_reports()
            report_rows_to_write = build_sec_reports_rows(report_rows, existing_reports, self.args.force)
            await upsert.upsert_sec_reports(report_rows_to_write, self.args.force)

            # --- sec_composition top10 injection (always missing-data) ---
            if self.args.no_composition:
                logger.info("    [DB] --no-composition: skipping top10 → sec_composition")
            else:
                existing_comp = await upsert.fetch_existing_composition_keys()
                if self.forced_date is not None:
                    logger.info("    [DB] DATE MODE: sec_composition keeps its "
                          "missing-snapshot guard (builds.etf full snapshots are "
                          "never overwritten by the top-10 source)")
                comp_rows = build_composition_rows(top10_snapshots, existing_comp)
                await upsert.inject_top10_composition(comp_rows)

            # --- Summary ---
            logger.info(f"\n    Summary:")
            logger.info(f"      Funds (sec_info)     : {len(info_rows):,} upserted "
                  f"({n_codes} parsed)")
            logger.info(f"      Reports (sec_reports): {len(report_rows_to_write):,} upserted "
                  f"({n_reports} parsed)")
            if not self.args.no_composition:
                logger.info(f"      top10 → sec_composition: {len(comp_rows):,} rows from "
                      f"{n_top10} snapshots")
        finally:
            await conn.close()


if __name__ == "__main__":
    SecInfoBuild().execute()
