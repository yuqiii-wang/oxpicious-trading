"""Entry point for analysis.analysis_composites.

Run via ``python -m analysis.analysis_composites``.

Composite analyses in the ``analysis_composites`` schema (see
database/sql/analysis/analysis_composites/):

  - industry_corr_benchmark_offsets: OPPOSITE industry correlations by
    benchmark offset. Each industry's MA trend (mean_close from
    stats.industry_basic_stats) is offset by a broad-market benchmark —
    the benchmark MA is rebased to the industry's MA level at each window
    start (k = MA_X[s] / MA_B[s]) and SUBTRACTED (common market factor
    removed); prices are recomputed from the offset trends (rebased to
    100 at the window start) and pairwise Pearson correlations are
    audited over 20/60/252 trading-day windows next to the RAW
    (overall) correlation, plus the derived opposite score
    (1 - offset_sub_corr) / 2 in [0, 1].

Modes (mirroring analysis.market_beta.corr):

  incremental (default):
    Per benchmark, detects the windows that need (re)computation —
    MISSING complete stride-grid windows plus the TRAILING windows that
    end at the latest calendar date (find_missing_offset_window_ends)
    — and (re)upserts only those. The daily increment therefore only
    ever touches the span between the last frozen stride point and the
    latest date. Source industries with NO row at all for the benchmark
    (newly classified, e.g. invisible to the table-grain stride
    coverage) additionally trigger a full-history HEAL of all their
    pairs' windows. Superseded trailing rows are deleted. No truncate.

  --force:
    Truncates the table, then recomputes and inserts ALL rows (full
    history, every configured benchmark). Cannot be combined with
    --industry / --code.

  --industry ID[,ID...] and/or --code CODE[,CODE...] (filtered mode):
    Recomputes ALL windows for the pairs among the given industries and
    UPSERTS them (no truncate). ``--industry`` takes industry_ids directly
    (e.g. BANKS,AI); ``--code`` takes member index codes (e.g. 000004,
    000005) which are resolved to industry_ids via stats.sec_classification
    (type='index') and unioned with --industry. Driven by the UI refresh
    button, so a small selection recomputes in seconds.

  --benchmark CODE[,CODE...] (default 000300):
    Offset benchmark(s) to materialize. benchmark_code is part of the PK,
    so several benchmarks can coexist. Incremental mode runs the missing-
    window detection PER benchmark.

Rise/Fall Asymmetry (2026-12-18, analysis_composites.rise_fall — see
that module for the full semantics):

  default (no mode flags): the combined nightly build — the opposite-corr
    incremental pass above PLUS the rise/fall build (legs + reliefs +
    daily gauges) on the index universe (sec_type index, full scope).
    --force extends to the rise/fall tables (per-scope purge + rebuild);
    --archive extends to the rise/fall per-(code, date) key anti-join.

  --rf-only: run ONLY the rise/fall build. ``--sec-type`` (index/etf/
    stock, default index) and ``--codes`` (CodeScope: all / test /
    important / watch / explicit codes) scope it — this is the shape the
    UI run button and the ad-hoc AnalysisRunButton post. --force /
    --archive compose (a narrowed --codes scope purges and compares only
    its codes).

The :class:`CompositesAnalysis` entry class (a :class:`DataAnalysis`
subclass) owns the runtime lifecycle + DB connection lifecycle (opened
by amain() before run(), timed-closed after). Bootstrap-first layout:
the runtime setup runs before this module's imports.

--archive mode (user-directed 2026-12-16, _common.archive_compare):
  COMPOSE with the stride-grid planner (per benchmark, incremental mode
  only — not with --force (central validation) or the --industry/--code
  filtered mode (a filtered run already recomputes every window of its
  selection)). The comparison's SOURCE is the pipeline's own stride
  grid over stats.industry_basic_stats — every INTERVAL_DAYS-th row of
  each pool's calendar (anchored at index 0, the planner's grid
  contract) crossed with that pool's MATURED industries (>= MIN_OVERLAP
  dates, the planner's own admission); the TARGET is
  analysis_composites.industry_corr_benchmark_offsets' (start_date,
  industry_id) columns for the benchmark — the stride grid IS coarser
  than the table's (pair, start_date, pool, interval) key grain, so
  per the wiring contract the plan's missing keys are GROUPED into the
  stride windows they fall in: each missing (start_date) key maps to
  its W-day window END dates (W in WINDOWS) and those ends join the
  planner's target dates (a superset — every valid pair's rows at that
  end are recomputed + upserted, never purged). A grouped run forces
  the full-history load (load_from None — the grouped windows span
  history, the heal semantics). Plan keys whose pair can never reach
  MIN_OVERLAP legitimately have no row and re-flag on every archive
  run (reported, nothing computed for them). db-only rows are reported
  by the plan, never deleted.
"""
from __future__ import annotations

import re
from typing import Optional, Set

from _common.code_scope import CodeScope
from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

import pandas as pd

from _common.log_setup import setup_logging

from _common.data_analysis import DataAnalysis
from _common.sql_views import render_sql_view

from analysis.analysis_composites.config import (
    BASELINE_TABLE,
    DEFAULT_BENCHMARKS,
    INTERVAL_DAYS,
    MIN_OVERLAP,
    RF_SEC_TYPES,
    TABLE_OFFSETS,
    WINDOWS,
)
from analysis.analysis_composites.opposite_correlations import (
    find_missing_offset_window_ends,
    run_opposite_correlations,
)
from analysis.analysis_composites.rise_fall import RiseFallEngine

logger = setup_logging("analysis_composites")


def _parse_csv(raw: str) -> list[str]:
    return [s.strip() for s in raw.split(",") if s.strip()]


class CompositesAnalysis(DataAnalysis):
    """``python -m analysis.analysis_composites`` — the composite analyses.

    Default (no mode flags): the nightly combined build — the opposite-
    industry offset correlations (incremental) PLUS the Rise/Fall
    Asymmetry legs + daily gauges (sec_type index, full universe).
    ``--rf-only`` runs the rise/fall build alone (``--sec-type`` /
    ``--codes`` scope it — the UI run button's shape); ``--industry`` /
    ``--code`` run the opposite-corr filtered mode alone."""

    title = ("ANALYZE COMPOSITES — opposite industry correlations + "
             "rise/fall asymmetry")
    component = "analysis_composites"
    sec_types = RF_SEC_TYPES

    def add_arguments(self, parser) -> None:
        self.add_force_arg(parser)
        self.add_archive_arg(parser)
        self.add_sec_type_arg(parser)
        CodeScope.add_arg(parser)
        parser.add_argument(
            "--rf-only", action="store_true",
            help="Run ONLY the Rise/Fall Asymmetry build (legs + reliefs "
                 "+ daily gauges; --sec-type/--codes scope it). Default "
                 "without this flag: the combined nightly build "
                 "(opposite-corr + rise/fall on the index universe).",
        )
        parser.add_argument(
            "--industry", default="", metavar="ID[,ID...]",
            help="Opposite-corr filtered mode: recompute + upsert ALL "
                 "windows for the pairs among these industry_ids (e.g. "
                 "BANKS,AI). No truncate.",
        )
        parser.add_argument(
            "--code", default="", metavar="CODE[,CODE...]",
            help="Opposite-corr filtered mode: member index codes (e.g. "
                 "000004,000005) resolved to industry_ids via "
                 "stats.sec_classification and unioned with --industry.",
        )
        parser.add_argument(
            "--benchmark", default=",".join(DEFAULT_BENCHMARKS),
            metavar="CODE[,CODE...]",
            help="Offset benchmark index code(s) to materialize (default "
                 f"{','.join(DEFAULT_BENCHMARKS)}). Part of the table PK, so "
                 "several benchmarks can coexist.",
        )

    def apply_args(self) -> None:
        self.industry_args = _parse_csv(self.args.industry)
        self.code_args = _parse_csv(self.args.code)
        self.benchmarks = _parse_csv(self.args.benchmark) or list(DEFAULT_BENCHMARKS)
        self.rf_only = bool(self.args.rf_only)
        self.rf_scope = CodeScope.parse(self.args.codes)
        self.rf_sec_type = self.args.sec_type or "index"
        if self.rf_only and (self.industry_args or self.code_args):
            self.parser.error("--rf-only cannot be combined with "
                              "--industry/--code (those select the "
                              "opposite-corr filtered mode)")
        if not self.rf_only and self.args.sec_type:
            self.parser.error("--sec-type applies to --rf-only runs (the "
                              "combined build is the index universe)")
        if self.args.force and (self.industry_args or self.code_args):
            self.parser.error("--force cannot be combined with --industry/--code "
                              "(filtered runs never truncate the table)")
        if self.args.archive and (self.industry_args or self.code_args):
            # --archive vs the filtered mode is not centrally validated:
            # a filtered run already recomputes + upserts EVERY window of
            # its selection, so the archive plan would decide nothing.
            self.parser.error("--archive cannot be combined with "
                              "--industry/--code (a filtered run already "
                              "recomputes every window of its selection)")

    def header_fields(self) -> dict:
        mode = "FORCE (full recompute)" if self.args.force \
            else "FILTERED (chosen industries, recompute + upsert)" \
            if (self.industry_args or self.code_args) \
            else "ARCHIVE (key compare + planner)" \
            if self.args.archive \
            else "incremental"
        return {
            "tables": (f"{TABLE_OFFSETS} + rise_fall_legs/reliefs/daily"
                       if not (self.industry_args or self.code_args)
                       else TABLE_OFFSETS),
            "benchmarks": ", ".join(self.benchmarks),
            "rise_fall": (f"{self.rf_sec_type}, {self.rf_scope.describe()}"
                          if not (self.industry_args or self.code_args)
                          else "skipped (filtered opposite-corr run)"),
            "mode": mode,
        }

    async def _run_rise_fall(self) -> None:
        codes = await self.rf_scope.resolve(self.read_conn,
                                            self.rf_sec_type)
        logger.info(f"\n[R] Rise/Fall Asymmetry: sec_type="
                    f"{self.rf_sec_type}, scope {self.rf_scope.describe()} "
                    f"({len(codes)} code(s))")
        engine = RiseFallEngine(
            self.conn, self.read_conn, sec_type=self.rf_sec_type,
            scope=self.rf_scope, codes=codes,
            force=self.args.force, archive=self.args.archive,
        )
        await engine.run()

    async def run(self) -> None:
        conn = self.conn

        if self.rf_only:
            await self._run_rise_fall()
            return

        if self.industry_args or self.code_args:
            # ---- Filtered mode: recompute + upsert chosen industries ----
            industry_ids: Optional[Set[str]] = set(self.industry_args)
            if self.code_args:
                resolved = await self.resolve_codes_to_industries(
                    self.code_args,
                )
                classification_view = render_sql_view(
                    "analysis/analysis_composites/__main__/"
                    "classification_codes",
                    codes=self.code_args,
                )
                # SRC read — replica via the lag gate
                unmapped = sorted(
                    set(self.code_args)
                    - {
                        r["code"] for r in await self.read_conn.fetch(
                            classification_view.sql,
                            *classification_view.params,
                        )
                    }
                )
                if unmapped:
                    logger.warning(f"    -> WARNING: codes with no index "
                          f"classification (ignored): "
                          f"{', '.join(unmapped)}")
                industry_ids |= resolved
            logger.info(f"\n[0/1] Filtered mode: {len(industry_ids)} industries "
                  f"({', '.join(sorted(industry_ids))})")
            if len(industry_ids) < 2:
                logger.info("    -> fewer than 2 industries — no pairs to "
                      "compute; nothing to do.")
                return
            await run_opposite_correlations(
                conn, self.read_conn,
                industry_ids=industry_ids, benchmarks=self.benchmarks,
            )
            return
        elif self.args.force:
            await run_opposite_correlations(
                conn, self.read_conn,
                force=True, benchmarks=self.benchmarks,
            )
        else:
            for bench in self.benchmarks:
                logger.info(f"\n[0/1] Detecting missing offset-corr windows for "
                      f"benchmark {bench}...")
                target_dates, load_from, missing_inds = (
                    await find_missing_offset_window_ends(conn, bench)
                )
                if missing_inds:
                    logger.info(f"    -> {len(missing_inds)} source industries "
                          f"absent from the table "
                          f"({', '.join(sorted(missing_inds))}) — healing "
                          f"with a full-history load")
                    # Heal pairs' windows span the whole history — a
                    # bounded load would blank their early windows.
                    load_from = None
                if self.args.archive:
                    # --archive: the FULL-history (start_date, industry_id)
                    # key compare grouped into the stride windows it falls
                    # in — the plan's window-end dates UNION into the
                    # planner's targets (a superset; the upsert is
                    # PK-idempotent). The grouped windows span history, so
                    # the load bound is dropped like the heal's.
                    grouped = await self._archive_plan_windows(bench)
                    if grouped:
                        logger.info(f"    -> archive plan: {len(grouped)} "
                              f"window end(s) grouped from the missing "
                              f"(start_date, industry_id) keys")
                    target_dates = set(target_dates or ()) | grouped
                    if grouped:
                        load_from = None
                logger.info(f"    -> {len(target_dates)} window ends to "
                      f"(re)compute for {TABLE_OFFSETS} (benchmark={bench})"
                      + (f"; bounded load from {load_from.isoformat()}"
                         if load_from else ""))
                if not target_dates and not missing_inds:
                    logger.info(f"    -> benchmark {bench} is up to date; "
                          f"nothing to do.")
                    continue
                await run_opposite_correlations(
                    conn, self.read_conn,
                    target_dates=target_dates or None,
                    load_from=load_from,
                    benchmarks=(bench,),
                    heal_industries=missing_inds or None,
                )

        # ---- Rise/Fall Asymmetry (the combined build's second analysis;
        # the nightly default and --force/--archive both cover it) --------
        await self._run_rise_fall()

    async def _archive_plan_windows(self, bench: str) -> set:
        """--archive (user-directed 2026-12-16): the FULL-history
        (start_date, industry_id) key compare for one benchmark, grouped
        into the stride windows the missing keys fall in.

        SOURCE = the pipeline's own stride grid over
        ``stats.industry_basic_stats`` — every INTERVAL_DAYS-th row of
        each pool's calendar (anchored at calendar index 0, the
        planner's grid contract) crossed with that pool's MATURED
        industries (COUNT(DISTINCT date) >= MIN_OVERLAP — the planner's
        own admission). TARGET = the offsets table's (start_date,
        industry_id) columns for this benchmark, scoped by an aliased
        subquery (the engine's target views have no extra-predicate
        slot). The stride grid is COARSER than the table's
        (pair, start_date, pool, interval) key grain, so per the wiring
        contract each missing start_date key is GROUPED into the
        W-day windows it starts and their END dates are returned — the
        caller unions them into the planner's target dates and the
        normal incremental path computes every valid pair's rows at
        those ends (a superset of the plan's keys; upsert only, nothing
        purged). Plan keys whose pair can never reach MIN_OVERLAP
        legitimately have no target row — they re-flag on every archive
        run (report-only). db-only rows are reported by the plan,
        never deleted."""
        from _common.archive_compare import (
            ArchiveComparison,
            CallableSourceAdapter,
        )

        cal_rows = await self.read_conn.fetch(
            f"SELECT DISTINCT pool_size, date FROM {BASELINE_TABLE} "
            f"ORDER BY pool_size, date")
        ind_rows = await self.read_conn.fetch(
            f"SELECT pool_size, industry_id FROM {BASELINE_TABLE} "
            f"GROUP BY pool_size, industry_id "
            f"HAVING COUNT(DISTINCT date) >= {MIN_OVERLAP}")
        pool_cal: dict[int, list] = {}
        for r in cal_rows:
            pool_cal.setdefault(r["pool_size"], []).append(r["date"])
        pool_inds: dict[int, list[str]] = {}
        for r in ind_rows:
            pool_inds.setdefault(r["pool_size"], []).append(r["industry_id"])
        # The stride grid + the (pool, start) -> calendar index map the
        # grouping step walks.
        start_idx: dict[tuple[int, object], int] = {}
        keys: list[tuple] = []
        for pool, cal in pool_cal.items():
            inds = pool_inds.get(pool, [])
            for s_idx in range(0, len(cal), INTERVAL_DAYS):
                d = cal[s_idx]
                start_idx[(pool, d)] = s_idx
                for ind in inds:
                    keys.append((d, ind))
        frame = pd.DataFrame(keys, columns=["date", "industry_id"])
        # The --benchmark token rides a rendered SQL fragment (the
        # subquery's WHERE) — validate it (a benchmark code is a
        # 6-digit index code, the PK's text domain) before interpolating.
        if not re.fullmatch(r"\d{6}", str(bench)):
            raise SystemExit(
                f"error: --archive's benchmark compare needs a 6-digit "
                f"benchmark code, got {bench!r}")
        comparison = ArchiveComparison(
            source=CallableSourceAdapter(
                (lambda: frame), ("date", "industry_id"),
                label=f"stride-grid starts x matured industries of "
                      f"{BASELINE_TABLE}"),
            target_table=(
                f"(SELECT start_date AS date, industry_id "
                f"FROM {TABLE_OFFSETS} "
                f"WHERE benchmark_code = '{bench}') tgt"),
            conn=self.conn, logger=logger,
        )
        plan = await comparison.run()
        by_ind = comparison.missing_dates_by_scope()
        if plan.is_noop or not by_ind:
            return set()
        missing_starts = set()
        for dates in by_ind.values():
            missing_starts.update(dates)
        grouped: set = set()
        for pool, cal in pool_cal.items():
            for d in missing_starts:
                s_idx = start_idx.get((pool, d))
                if s_idx is None:
                    continue
                for w in WINDOWS:
                    end_idx = s_idx + w - 1
                    if end_idx < len(cal):
                        grouped.add(cal[end_idx])
        return grouped


if __name__ == "__main__":
    CompositesAnalysis().execute()
