"""Entry point for analysis.volatility.

Run via ``python -m analysis.volatility``.

Volatility — per-(sec_type, code, date) realized-volatility panel from
daily bars (analysis.volatility; see
database/sql/analysis/volatility.sql): close-to-close historical vol
across 5/10/20/60/120/252-row windows, the RiskMetrics EWMA vol
(λ=0.94), the Parkinson / Garman-Klass / Rogers-Satchell / Yang-Zhang
20-row OHLC estimators, the overnight-vs-intraday vol split, Wilder
ATR(14)/NATR(14), Bollinger band width, vol-of-vol, the short/long vol
ratio, trailing-252 percentile ranks + z-scores, and the 5-minute
realized vol with bipower jump ratio where the sec_type's intraday
bars exist. Serves the Commons "Volatility" page
(/analysis/commons/volatility) through GET /api/analysis/volatility/*.

STRUCTURED for the security sec_types (etf / index / stock — per-sec_type
source mapping in config.SEC_TYPE_SOURCES), but the enabled sec_types are
index only for now (config.ENABLED_SEC_TYPES). The RUN SCOPE within a
sec_type is a PASSED argument, never a constant (``_common.code_scope.
CodeScope``): no ``--codes`` = every code of the sec_type with bars
(the nightly / dev scope — since 2026-11-29, user-directed "the 10
indices are for test only, to do development, should include index of
all"; until then the index run was the 10 study indices); ``--codes
test`` = the named test scope; ``--codes A B`` = explicit codes.
``--sec-type`` selects one enabled sec_type.

Incremental by missing rows PER CODE (incremental.IncrementalPlanner):
each code's newest bar vs its newest stored row — a never-built code
lands its whole history, a late-landing bar lands with the next pass.
(The source side is the sec_type's own basic-stats bars, never a whole
identity-table calendar.) --force deletes the rows the run rebuilds
(the sec_type for the universe scope, the scoped codes for a narrowed
run) and regenerates.

With --archive (user-directed 2026-12-16): the archive repair mode
(_common.archive_compare) — the sec_type's bars table (the
source-of-record this panel computes from) is compared against
analysis.volatility over the FULL history, key (date, code), and
exactly the missing keys are computed and upserted; rows present in
the target but absent from the bars table are reported (db-only),
never deleted. The trailing rolling windows make one missing bar
contaminate every later row's windows, so each affected code is
recomputed FROM its earliest affected date onward — derived as a
regular IncrementalPlan, the planner's purge path untouched.
Mutually exclusive with --force / --date.
"""
from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

import datetime
import time

from _common.code_scope import CodeScope
from _common.df_utils import to_py_dates
from _common.labels import SEC_TYPE_CODE
from _common.log_setup import setup_logging

from _common.data_analysis import DataAnalysis
from _common.db_commons import (
    analyze_tables_async,
    bulk_upsert_async,
    copy_frame_chunked_async,
)
from analysis._common import sanitize_for_db_insert
from analysis.volatility import config
from analysis.volatility.compute import VolatilityFrame
from analysis.volatility.data_definitions import (
    OUT_COLUMNS,
    OUT_NUMERIC_COLUMNS,
)
from analysis.volatility.fetch import VolatilitySources
from analysis.volatility.incremental import (
    IncrementalPlan,
    IncrementalPlanner,
)

logger = setup_logging("volatility")


def _archive_incremental_plan(recompute_frame) -> IncrementalPlan:
    """The archive comparison's (date, code) recompute keys, re-expressed
    as the planner's own per-code IncrementalPlan: each affected code's
    built-through = the day BEFORE its earliest affected date and its
    behind-date = its latest affected one, so IncrementalPlanner.mask
    writes every row of the code from the earliest affected date onward
    (the trailing rolling windows make later rows stale too) and nothing
    before it. One whole-frame grouped pass + a host walk over the small
    per-code result (cudf-dtypes)."""
    rng = (recompute_frame.groupby("code")["date"].agg(["min", "max"])
           .reset_index())
    rng = to_py_dates(rng, ["min", "max"])
    built_through: dict[str, datetime.date] = {}
    behind: dict[str, datetime.date] = {}
    for rec in rng.to_dict(orient="records"):
        built_through[rec["code"]] = rec["min"] - datetime.timedelta(days=1)
        behind[rec["code"]] = rec["max"]
    return IncrementalPlan(
        built_through=built_through, behind=behind, rewrite=frozenset())


TABLE = "analysis.volatility"
ANALYSIS_NAME = "volatility"
ANALYSIS_DESCRIPTION = (
    "Per-security daily realized-volatility panel (run scope: every code "
    "of the enabled sec_types with bars — the full index universe): "
    "close-to-close historical vol across six windows, "
    "the RiskMetrics EWMA vol (λ=0.94), the Parkinson / Garman-Klass / "
    "Rogers-Satchell / Yang-Zhang 20-day OHLC estimators, the "
    "overnight-vs-intraday split, ATR(14)/NATR(14), Bollinger band "
    "width, vol-of-vol, the short/long vol ratio, trailing-year "
    "percentile ranks + z-scores, and the 5-minute realized vol with "
    "bipower jump ratio where intraday bars exist."
)


class VolatilityAnalysis(DataAnalysis):
    """``python -m analysis.volatility`` — per-security realized-vol
    panel, one row per (sec_type, code, date)."""

    title = ("ANALYZE VOLATILITY — realized-volatility panel "
             "(index scope for now)")
    component = "volatility"
    sec_types = config.ENABLED_SEC_TYPES

    def add_arguments(self, parser) -> None:
        self.add_force_arg(parser)
        self.add_archive_arg(parser)
        self.add_sec_type_arg(parser, choices=tuple(config.SEC_TYPE_SOURCES))
        self.add_code_arg(parser)
        CodeScope.add_arg(parser)

    def apply_args(self) -> None:
        self.scope = CodeScope.parse(self.args.codes)
        if self.args.code and self.scope.is_narrowed:
            self.parser.error("--code and --codes are mutually exclusive: "
                              "--code is the single-security recompute, "
                              "--codes the run scope")

    def header_fields(self) -> dict:
        scope = (f"single-code recompute {self.args.code}"
                 if self.args.code else self.scope.describe())
        return {
            "tables": TABLE,
            "scope": scope,
            "mode": ("FORCE (scoped delete + full recompute)"
                     if self.args.force
                     else "archive (full source-vs-DB comparison)"
                     if self.args.archive
                     else "incremental (per-code missing rows only)"),
        }

    async def run(self) -> None:
        t0 = time.time()
        force = bool(self.args.force)
        sec_types = self.resolve_sec_types()

        logger.info("=" * 78)
        logger.info("  VOLATILITY  (%s mode)  sec_types=%s",
                    "FORCE" if force else "incremental",
                    ",".join(sec_types))
        logger.info("=" * 78)

        # A --code run recomputes ALL of that security's rows in ONE
        # sec_type.
        single_code = self.args.code
        n_total = 0
        for sec_type in sec_types:
            n_total += await self._run_sec_type(
                sec_type, force, single_code, t0)

        if not single_code:
            await self.upsert_identity(
                ANALYSIS_NAME, ANALYSIS_NAME, ANALYSIS_DESCRIPTION)
        logger.info("[done] %s row(s) written across %d sec_type(s) "
                    "(%.1fs).", f"{n_total:,}", len(sec_types),
                    time.time() - t0)

    async def _run_sec_type(
        self, sec_type: str, force: bool, single_code: str | None,
        t0: float,
    ) -> int:
        """One sec_type's slice of the run: the PASSED code scope → the
        write scope (--force purge / per-code incremental plan) → fetch +
        compute → write. Returns the rows written."""
        sec_code = SEC_TYPE_CODE[sec_type]
        # SOURCE reads (daily/intraday bars, universe + scope resolution)
        # — lag-gated read conn; the planner (mixed frontier read) and
        # the writes stay on self.conn.
        sources = VolatilitySources(self.read_conn, sec_type, codes=[])
        codes = ([single_code] if single_code
                 else await sources.resolve_codes(self.scope))
        sources.codes = codes
        if not codes:
            logger.info("[%s] no codes with bars — skipping.", sec_type)
            return 0
        tag = f"iv:{sec_type}"
        planner = IncrementalPlanner(
            self.conn, sources.spec.bars_table, codes)

        # ---- [1/4] the write scope -------------------------------------
        plan: IncrementalPlan | None = None
        if force:
            # Scoped force clear: the rows this run rebuilds — the whole
            # sec_type for the universe scope, only the run's codes when
            # --code / --codes narrowed it (a narrowed run must not wipe
            # codes it does not rebuild).
            n_del = await planner.purge(
                sec_code, narrowed=bool(single_code) or self.scope.is_narrowed)
            logger.info("[%s] force: deleted %s row(s) of the run's scope.",
                        tag, f"{n_del:,}")
        elif self.args.archive:
            # --archive (user-directed 2026-12-16): the FULL source-vs-DB
            # comparison replaces the planner's frontier diff — the
            # sec_type's bars table (the source-of-record this panel
            # computes from) vs analysis.volatility over the whole
            # history, key (date, code); db-only rows are REPORTED by the
            # plan summary, never deleted, and the planner's purge path
            # stays untouched. The plan's recompute pairs are re-expressed
            # as a regular IncrementalPlan (per-code earliest affected
            # date → onward — the trailing-window rule) so the rest of
            # the run flows unchanged. The scope narrows the comparison:
            # the bars fetch binds the run's resolved codes (the target
            # view has no sec_type arg — the sec_types' code namespaces
            # are disjoint, and only index is enabled for now).
            from _common.archive_compare import (
                ArchiveComparison,
                DbSourceAdapter,
            )

            logger.info(
                "[%s] [archive] comparing %s vs %s over the FULL "
                "history...", tag, sources.spec.bars_table, TABLE)
            comparison = ArchiveComparison(
                source=DbSourceAdapter(
                    sources.spec.bars_table, ("date", "code"),
                    read_conn=self.read_conn,
                ),
                target_table=TABLE,
                conn=self.conn,
                scope_values=codes,
                logger=logger,
            )
            archive_plan = await comparison.run()
            if archive_plan.is_noop:
                logger.info(
                    "[%s] archive plan is a no-op; nothing to do.", tag)
                return 0
            plan = _archive_incremental_plan(comparison.recompute_frame)
            logger.info("[%s] %s", tag, plan.summary())
        elif not single_code:
            plan = await planner.plan(sec_code)
            if plan.is_noop:
                logger.info("[%s] every code current — nothing to do.", tag)
                return 0
            logger.info("[%s] %s", tag, plan.summary())

        # ---- [2/4] fetch + compute -------------------------------------
        daily = await sources.fetch_daily_bars()
        intraday = await sources.fetch_intraday_closes()
        logger.info("[%s] %s daily bar(s), %s intraday close(s).",
                    tag, f"{len(daily):,}",
                    f"{len(intraday):,}" if intraday is not None else "0")
        if daily.empty:
            logger.info("[%s] no daily bars — nothing to compute.", tag)
            return 0
        frame = VolatilityFrame(daily, intraday, sec_code).build()
        frame = frame[OUT_COLUMNS]
        logger.info("[%s]        -> %s vol row(s) (%.1fs)",
                    tag, f"{len(frame):,}", time.time() - t0)
        if plan is not None:
            frame = frame[planner.mask(frame, plan)]
            logger.info("[%s]        -> %s row(s) in the incremental scope",
                        tag, f"{len(frame):,}")
        if frame.empty:
            return 0
        frame = frame.sort_values(["date", "code"]).reset_index(drop=True)

        # ---- [3/4] write ------------------------------------------------
        if force:
            n = await copy_frame_chunked_async(
                self.conn, TABLE, frame,
                columns=OUT_COLUMNS,
                numeric_cols=OUT_NUMERIC_COLUMNS,
                round_to=4,
                date_cols=["date"],
                label=f"[{tag}]",
            )
            await analyze_tables_async(self.conn, [TABLE])
        else:
            rows = sanitize_for_db_insert(
                frame, numeric_cols=OUT_NUMERIC_COLUMNS,
                round_to=4, date_cols=["date"])
            n = 0
            if rows:
                n = await bulk_upsert_async(
                    self.conn, TABLE, rows,
                    key_columns=["sec_type", "code", "date"])
        logger.info("[%s] wrote %s row(s).", tag, f"{n:,}")

        # ---- [4/4] sanity -----------------------------------------------
        summary = await self.conn.fetchrow(f"""
            SELECT COUNT(*) AS n_rows, MIN(date) AS first_date,
                   MAX(date) AS last_date
              FROM {TABLE}
             WHERE sec_type = $1
        """, sec_code)
        if summary:
            logger.info(
                "[%s] %s row(s) now, %s .. %s.",
                tag, f"{summary['n_rows']:,}", summary["first_date"],
                summary["last_date"])
        return n


def main() -> None:
    VolatilityAnalysis().execute()


if __name__ == "__main__":
    main()
