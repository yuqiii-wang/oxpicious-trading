"""Entry point for analysis.macro_analytics.

Run via ``python -m analysis.macro_analytics``.

Macro Analytics — the US / global → CN macro transmission analytics
behind the Analysis app's Composites "Macro" card
(/analysis/composites/macro), one pipeline run over the full history (see
database/sql/analysis/macro_*.sql; the study behind them is the
2026-12-05 macro regions knowledge guide):

  analysis.macro_overnight_passthrough  each index's open gap / day /
                                   open→close return against the US /
                                   global overnight window (the sessions
                                   labelled in [prev bar date, date) —
                                   the information known at the CN open):
                                   rolling / expanding / calendar-year
                                   pass-through corr and beta, the 2s10s
                                   curve lead record (隔夜外盘传导)
  analysis.macro_market_regime      per calendar half-year, whether the
                                   pass-through worked: the cross-index
                                   medians of the within-period corr, the
                                   rates pass-through, the CN vol regime,
                                   the US / global co-movements
  analysis.macro_market_daily       per ChinaBond curve date, the
                                   overnight moves into the CN day, the
                                   CGB changes, the rolling US → CN 10Y
                                   and COMEX → SGE pass-through, the
                                   CN-US spread, the liquidity gauges
  analysis.macro_policy_events      each 7D OMO rate step with the CGB
                                   10Y and the CN equity universe's
                                   answer over the event day and the
                                   next 20 / 60 sessions

Serves GET /api/analysis/macro/* (the Commons "Macro" page).

Every per-index metric is point-in-time (a row only uses data up to its
own date), so the frames are always built over the FULL history and only
the rows whose key is missing are written — incremental by missing keys;
--force truncates and COPY-rebuilds. The three market-level tables shift
with every new observation and are rebuilt wholesale on every full-scope
run.

RUN SCOPE — the per-index table's code scope is a PASSED argument, never
a constant here (_common.code_scope.CodeScope):
  Default (the nightly orchestration step, no --codes): EVERY index
  code — the sec_type's universe resolved at run time (since 2026-11-29,
  user-directed "the 10 indices are for test only, to do development,
  should include index of all") — plus the three market-level tables.
  An index with no real-open bar yields no row.
  --codes test: the named test scope (the 10 study indices — test runs
  only). --codes A B: explicit codes. Mutually exclusive with --force
  and --code.
  --code CODE (the Macro page's on-demand build button): ONE index's
  per-index table alone — any index — with every row of the code
  upserted; the market-level tables are left to the nightly run.
  --sec-type is accepted solely because the UI's shared run route
  addresses every analysis main as ``--sec-type <st> --code <code>``.

--archive mode (user-directed 2026-12-16, _common.archive_compare):
  The primary source-vs-DB key compare over the FULL history, run as a
  REPORT before the compute: analysis.macro_overnight_passthrough
  (key (code, date), the ONE key-diff'd table) against the fetched
  index bars' real-open records (stats.index_basic_stats of the run's
  --codes scope, is_ohl_estimated excluded — the step's admission);
  db-only rows are reported, never deleted. The three market-level
  tables (macro_market_regime / macro_market_daily /
  macro_policy_events) are the writer's REPLACE_TABLES — deleted +
  COPY-rebuilt on EVERY run (incremental included) — so no comparison
  can decide anything for them and none is run. The comparisons do NOT
  narrow the compute and a no-op plan does NOT skip the run: the
  writer's own diff already computes exactly the missing keys over the
  full history (restating an interior backfill forward), and the
  REPLACE tables respond to value changes a key-grain compare cannot
  see. Mutually exclusive with --force / --date (central validation)
  and --code (the single-index run already upserts the code's every
  row); --codes narrows the comparison's scope.
"""
from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

import sys
import time

from _common.code_scope import CodeScope
from _common.log_setup import setup_logging

from _common.data_analysis import DataAnalysis
from analysis.macro_analytics import config
from analysis.macro_analytics.calendars import MacroCalendars
from analysis.macro_analytics.data_definitions import (
    KEY_COLUMNS,
    OUT_COLUMNS,
    OUT_NUMERIC_COLUMNS,
)
from analysis.macro_analytics.fetch import MacroSources
from analysis.macro_analytics.steps.market_daily import MarketDailyStep
from analysis.macro_analytics.steps.market_regime import MarketRegimeStep
from analysis.macro_analytics.steps.overnight_passthrough import OvernightPassthroughStep
from analysis.macro_analytics.steps.policy_events import PolicyEventsStep
from analysis.macro_analytics.steps.session_calendar import day_bounds
from analysis.macro_analytics.writer import MacroTableWriter

logger = setup_logging("macro_analytics")


ANALYSIS_NAME = "macro_analytics"
ANALYSIS_DESCRIPTION = (
    "The US / global → CN macro transmission analytics behind the "
    "Analysis app's Commons Macro card: each index's overnight "
    "pass-through (the open gap / day / open→close return against the "
    "US / global sessions labelled before the CN open — rolling / "
    "expanding / calendar-year correlation and beta, the 2s10s curve "
    "lead record), the half-year market regime (cross-index medians of "
    "the within-period pass-through, the US → CN 10Y rates "
    "pass-through, the CN vol regime, the US / global co-movements), "
    "the market daily (overnight moves into each CN day, the rolling "
    "rates and COMEX → SGE gold / silver pass-through, the CN-US "
    "spread, the liquidity gauges) and the 7D OMO policy-rate events "
    "with the CGB 10Y and CN equity answers."
)

# --force truncate order: the independent tables (no FKs).
TABLES_FORCE_ORDER: tuple[str, ...] = (
    config.OVERNIGHT_PASSTHROUGH_TABLE,
    config.MARKET_REGIME_TABLE,
    config.MARKET_DAILY_TABLE,
    config.POLICY_EVENTS_TABLE,
)

# Tables whose frame carries DATE columns other than `date` — the write
# boundary's date_cols (the regime rows key on date / end_date).
TABLE_DATE_COLS: dict[str, list[str]] = {
    config.MARKET_REGIME_TABLE: ["date", "end_date"],
}

# The per-index table a --code run builds (the on-demand build).
SINGLE_INDEX_TABLES: tuple[str, ...] = (config.OVERNIGHT_PASSTHROUGH_TABLE,)


class MacroAnalytics(DataAnalysis):
    """``python -m analysis.macro_analytics`` — the macro analytics
    tables, built over the full history, written by missing key (the
    per-index table) or rebuilt wholesale (the market-level tables). The
    default run builds every table for the PASSED code scope — every
    index code unless --codes narrows it; ``--code`` narrows a run to
    ONE index's per-index table (the UI's on-demand build)."""

    title = ("ANALYZE MACRO ANALYTICS — overnight pass-through, market "
             "regime, market daily, policy events")
    component = "macro_analytics"

    def add_arguments(self, parser) -> None:
        self.add_force_arg(parser)
        self.add_archive_arg(parser)
        # --sec-type is accepted only so the UI's shared run route can
        # address the module (see the module docstring) — no scoping.
        self.add_sec_type_arg(parser, choices=["index"])
        self.add_code_arg(
            parser,
            help_text="Build ONE index's per-index table — the overnight "
                      "pass-through — for this index only, any index (the "
                      "Macro page's on-demand build button): every row of "
                      "the code is upserted; the market-level tables are "
                      "left to the nightly run. Mutually exclusive with "
                      "--force and --codes.")
        CodeScope.add_arg(parser)

    def apply_args(self) -> None:
        self.scope = CodeScope.parse(self.args.codes)
        if self.args.code and self.args.force:
            logger.error("ERROR: --code and --force are mutually exclusive.")
            sys.exit(2)
        if self.args.code and self.args.archive:
            # --archive vs --code is not centrally validated (only
            # --force / --date are): the single-index run already upserts
            # the code's EVERY row, so the archive plan would decide
            # nothing extra.
            logger.error("ERROR: --code and --archive are mutually "
                         "exclusive (--code already upserts the index's "
                         "every row).")
            sys.exit(2)
        if self.args.code and self.scope.is_narrowed:
            logger.error("ERROR: --code and --codes are mutually exclusive "
                         "(--code = the one-index on-demand build, --codes "
                         "= the run scope).")
            sys.exit(2)
        if self.scope.is_narrowed and self.args.force:
            logger.error("ERROR: --codes and --force are mutually exclusive "
                         "(--force is the whole-table rebuild of the full "
                         "scope).")
            sys.exit(2)

    def header_fields(self) -> dict:
        code = self.args.code
        return {
            "tables": (", ".join(SINGLE_INDEX_TABLES) if code
                       else ", ".join(TABLES_FORCE_ORDER)),
            "scope": (f"SINGLE-INDEX {code}" if code
                      else self.scope.describe()),
            "mode": (
                "SINGLE-INDEX (overnight pass-through, all rows upserted)"
                if code
                else "FORCE (truncate + full recompute)"
                if self.args.force
                else "ARCHIVE (per-table source-vs-DB key compare)"
                if self.args.archive
                else "incremental (missing keys only)"),
        }

    async def run(self) -> None:
        t0 = time.time()
        force = bool(self.args.force)
        cfg = config.CONFIG

        if self.args.code:
            await self._run_single_index(cfg, self.args.code)
            return

        logger.info("=" * 78)
        logger.info("  MACRO ANALYTICS  (%s mode)",
                    "FORCE" if force else "incremental")
        logger.info("=" * 78)

        # ---- [ma1/4] the run's code scope (the PASSED --codes value —
        # every index code unless narrowed), then the sources (full
        # history) ----------------------------------------------
        # SRC read — replica via the lag gate
        codes = await self.scope.resolve(self.read_conn, "index")
        logger.info("[ma1/4] per-index scope: %s — %d code(s)",
                    self.scope.describe(), len(codes))
        if not codes:
            logger.warning("[ma1/4] empty code scope — the per-index table "
                           "builds no rows; the market-level tables still run")
        # SRC fetches — replica via the lag gate
        sources = MacroSources(self.read_conn, cfg)
        bars = await sources.fetch_index_bars(codes)
        us_index = await sources.fetch_us_index()
        us_treasury = await sources.fetch_us_treasury()
        macro_daily = await sources.fetch_macro_daily()
        curve = await sources.fetch_cgb_curve()
        omo_7d = await sources.fetch_omo_7d_rate()
        repo_fixing = await sources.fetch_repo_fixing()
        repo_outstanding = await sources.fetch_repo_outstanding()
        logger.info("[ma1/4] sources: %s bar, %s US index, %s UST, %s macro, "
                    "%s CGB curve, %s OMO 7D, %s fixing, %s repo row(s).",
                    f"{len(bars):,}", f"{len(us_index):,}",
                    f"{len(us_treasury):,}", f"{len(macro_daily):,}",
                    f"{len(curve):,}", f"{len(omo_7d):,}",
                    f"{len(repo_fixing):,}", f"{len(repo_outstanding):,}")
        if curve.empty:
            logger.warning("[ma1/4] no ChinaBond curve rows — nothing to "
                           "build the market tables from.")
            return

        # ---- [archive] the per-table primary source-vs-DB comparison ---
        # A REPORT before the compute (the module docstring's --archive
        # section): the compute below is NOT narrowed by the plan — the
        # writer's own diff already computes exactly the missing keys
        # over the full history, and the three market-level REPLACE
        # tables rebuild wholesale on every run regardless.
        if self.args.archive:
            from _common.archive_compare import (
                ArchiveComparison,
                CallableSourceAdapter,
            )

            comparison = ArchiveComparison(
                source=CallableSourceAdapter(
                    (lambda: bars[~bars["is_ohl_estimated"]]
                     [["code", "date"]]),
                    ("code", "date"),
                    label="stats.index_basic_stats real-open bars "
                          "(is_ohl_estimated excluded)"),
                target_table=config.OVERNIGHT_PASSTHROUGH_TABLE,
                conn=self.conn, scope_values=codes, logger=logger,
            )
            await comparison.run()
            # macro_market_regime / macro_market_daily /
            # macro_policy_events: the writer's REPLACE_TABLES — deleted
            # + COPY-rebuilt on EVERY run (incremental included), so no
            # source comparison can decide anything for them; no plan.
            logger.info("[archive] passthrough plan done (the three "
                        "market-level tables are REPLACE_TABLES — "
                        "wholesale every run, no plan)")

        # ---- [ma2/4] compute (point-in-time over the full history) -----
        calendars = MacroCalendars(
            cfg, *day_bounds(bars, curve, us_index, us_treasury, macro_daily),
            us_index=us_index, us_treasury=us_treasury,
            macro_daily=macro_daily, omo_7d=omo_7d,
            repo_fixing=repo_fixing, repo_outstanding=repo_outstanding)
        passthrough = OvernightPassthroughStep(cfg, bars, calendars.overnight)
        passthrough_frame = passthrough.build()
        market = MarketDailyStep(cfg, curve, calendars.overnight,
                                 calendars.intraday)
        daily_frame = market.build()
        regime_frame = MarketRegimeStep(
            cfg, passthrough_frame, daily_frame,
            calendars.overnight.changes).build()
        events_frame = PolicyEventsStep(
            cfg, omo_7d, daily_frame, passthrough.return_bars).build()
        outputs = (
            (config.OVERNIGHT_PASSTHROUGH_TABLE,
             passthrough_frame[OUT_COLUMNS[config.OVERNIGHT_PASSTHROUGH_TABLE]]),
            (config.MARKET_REGIME_TABLE,
             regime_frame[OUT_COLUMNS[config.MARKET_REGIME_TABLE]]),
            (config.MARKET_DAILY_TABLE,
             daily_frame[OUT_COLUMNS[config.MARKET_DAILY_TABLE]]),
            (config.POLICY_EVENTS_TABLE,
             events_frame[OUT_COLUMNS[config.POLICY_EVENTS_TABLE]]),
        )
        for table, frame in outputs:
            logger.info("[ma2/4] %-40s %s row(s).", table, f"{len(frame):,}")
        logger.info("        -> computed in %.1fs", time.time() - t0)

        # ---- [ma3/4] write ---------------------------------------------
        if force:
            await self.truncate_tables(TABLES_FORCE_ORDER)
        writer = MacroTableWriter(self.conn, force)
        for index, (table, frame) in enumerate(outputs, start=1):
            n = await writer.write(
                table, frame,
                key_columns=KEY_COLUMNS[table],
                columns=OUT_COLUMNS[table],
                numeric_cols=OUT_NUMERIC_COLUMNS[table],
                date_cols=TABLE_DATE_COLS.get(table),
                label=f"[ma3/4 {index}/{len(outputs)}]")
            logger.info("[ma3/4] %-40s wrote %s row(s).", table, f"{n:,}")

        # ---- [ma4/4] identity + summary ---------------------------------
        await self.upsert_identity(
            ANALYSIS_NAME, ANALYSIS_NAME, ANALYSIS_DESCRIPTION)
        for table, _ in outputs:
            date_col = TABLE_DATE_COLS.get(table, ["date"])[0]
            summary = await self.conn.fetchrow(
                f"SELECT COUNT(*) AS n_rows, MIN({date_col}) AS first_date, "
                f"MAX({date_col}) AS last_date FROM {table}")
            if summary:
                logger.info("[ma4/4] %-40s %s row(s), %s .. %s.", table,
                            f"{summary['n_rows']:,}", summary["first_date"],
                            summary["last_date"])

    async def _run_single_index(self, cfg: config.MacroAnalyticsConfig,
                                code: str) -> None:
        """``--code`` — the on-demand build of ONE index's per-index table
        (the Macro page's build button): the overnight pass-through, with
        EVERY row of the code upserted — a code with no rows at all, or one
        lagging its source, lands complete. The three market-level tables
        and the analysis_identity registry stay with the nightly run: this
        is a partial build."""
        t0 = time.time()

        logger.info("=" * 78)
        logger.info("  MACRO ANALYTICS  (SINGLE-INDEX %s)", code)
        logger.info("=" * 78)

        # ---- [ma1/4] the sources -------------------------------------------
        # SRC fetches — replica via the lag gate
        sources = MacroSources(self.read_conn, cfg)
        bars = await sources.fetch_index_bars((code,))
        us_index = await sources.fetch_us_index()
        us_treasury = await sources.fetch_us_treasury()
        macro_daily = await sources.fetch_macro_daily()
        curve = await sources.fetch_cgb_curve()
        logger.info("[ma1/4] sources: %s bar, %s US index, %s UST, %s macro, "
                    "%s CGB curve row(s).",
                    f"{len(bars):,}", f"{len(us_index):,}",
                    f"{len(us_treasury):,}", f"{len(macro_daily):,}",
                    f"{len(curve):,}")
        if bars.empty:
            logger.info("[ma1/4] no index bars on record for %s — no "
                        "overnight pass-through to build.", code)
            return

        # ---- [ma2/4] compute ---------------------------------------------
        calendars = MacroCalendars(
            cfg, *day_bounds(bars, curve, us_index, us_treasury, macro_daily),
            us_index=us_index, us_treasury=us_treasury,
            macro_daily=macro_daily)
        frame = OvernightPassthroughStep(
            cfg, bars, calendars.overnight).build()
        frame = frame[OUT_COLUMNS[config.OVERNIGHT_PASSTHROUGH_TABLE]]
        logger.info("[ma2/4] %-40s %s row(s).",
                    config.OVERNIGHT_PASSTHROUGH_TABLE, f"{len(frame):,}")
        if frame.empty:
            logger.info("[ma2/4] %s has no bar with a REAL open — no "
                        "overnight pass-through row to build.", code)
            return

        # ---- [ma3/4] write (every row of the code) -----------------------
        writer = MacroTableWriter(self.conn, force=False)
        n = await writer.write(
            config.OVERNIGHT_PASSTHROUGH_TABLE, frame,
            key_columns=KEY_COLUMNS[config.OVERNIGHT_PASSTHROUGH_TABLE],
            columns=OUT_COLUMNS[config.OVERNIGHT_PASSTHROUGH_TABLE],
            numeric_cols=OUT_NUMERIC_COLUMNS[config.OVERNIGHT_PASSTHROUGH_TABLE],
            label="[ma3/4]", only_missing=False)
        logger.info("[ma3/4] %-40s upserted %s row(s).",
                    config.OVERNIGHT_PASSTHROUGH_TABLE, f"{n:,}")

        # ---- [ma4/4] summary ----------------------------------------------
        summary = await self.conn.fetchrow(
            f"SELECT COUNT(*) AS n_rows, MIN(date) AS first_date, "
            f"MAX(date) AS last_date FROM {config.OVERNIGHT_PASSTHROUGH_TABLE} "
            f"WHERE code = $1", code)
        if summary:
            logger.info("[ma4/4] %-40s %s row(s), %s .. %s.",
                        config.OVERNIGHT_PASSTHROUGH_TABLE,
                        f"{summary['n_rows']:,}", summary["first_date"],
                        summary["last_date"])
        logger.info("        -> done in %.1fs", time.time() - t0)


def main() -> None:
    MacroAnalytics().execute()


if __name__ == "__main__":
    main()
