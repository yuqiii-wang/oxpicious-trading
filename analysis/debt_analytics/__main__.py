"""Entry point for analysis.debt_analytics.

Run via ``python -m analysis.debt_analytics``.

Debt Analytics — the derived tables behind the Analysis app's "Debt"
tab (/analysis/debt: a landing page of cards, one dedicated page per
table), one pipeline run over the debt family's full history (see
database/sql/analysis/debt_*.sql):

  analysis.debt_equity_premium     each index's earnings yield
                                   over the 10Y CGB yield (股债性价比) +
                                   rolling channel + expanding percentile
  analysis.debt_stock_bond_seesaw  each index's return against the
                                   CGB yield change (股债跷跷板): rolling
                                   corr / beta per tenor per window,
                                   expanding + calendar-year corr
  analysis.debt_curve_pca          the level / slope / curvature PCA
                                   factors of the treasury curve (point-
                                   in-time, cumulative scores + the
                                   slope factor's variance share and
                                   the three-factor share)
  analysis.debt_carry              each CGB tenor's carry over the DR007
                                   fixing + one-year roll-down + sum
  analysis.debt_ncd_policy_spread  the 1Y NCD yields vs the MLF / 7D OMO
                                   policy rates and their spreads
  analysis.debt_cn_us_spread       the matched CGB / US Treasury yields
                                   (2Y / 5Y / 10Y / 30Y) and the CGB−UST
                                   spreads (中美利差)
  analysis.debt_yield_streaks      band-break excursion streaks of the
                                   ChinaBond yield series (treasury +
                                   credit): episodes above/below the
                                   series' own trailing percentile band
                                   — yields historically HIGH or LOW
  analysis.debt_roof_floor_lines   each series' roof/floor ANCHOR LINES
                                   per window (the window's top + 2nd
                                   yield highs/lows, slopes, the move
                                   from the last anchor) + the
                                   SHORT-TERM SIGNAL RULE columns
                                   (range_pos_252 / the bp distances /
                                   the RSI 30+25 levels, bars and
                                   recent-high states) — the 短期高低位
                                   page's Roof/Floor Trendlines card
  analysis.debt_roof_floor_        the quantitative roof/floor LEVEL
    estimates                      ESTIMATES per method (the shared
                                   'roof_floor_method' registry —
                                   trendline/donchian/quantile/channel/
                                   boll/median) at each session
  analysis.debt_policy_bound       the POLICY-BOUND signal (政策利率边
                                   界): each series' yield spread to the
                                   policy LABEL rate (the 7D OMO step,
                                   then the overnight 1.25% from
                                   2026-11-02), its trailing-504 band +
                                   percentile rank, and the Touch-type
                                   stance machine on the rank — the
                                   Short-Term Movs panel's Policy Bound
                                   type (the served rows; the client
                                   evaluator retired 2026-12-06)
  analysis.debt_seesaw_signal      the STOCK-BOND SEE-SAW signal (股债
                                   跷跷板, 2026-12-07): each series' own
                                   see-saw rules — BUY on the yield-high
                                   turn (back inside its trailing-year
                                   band after >= 5 rows above), SELL on
                                   the equity driver's blow-off (000300
                                   RSI past its top-tail bar) while the
                                   yield sits in its bottom-third zone —
                                   + the driver state and the see-saw
                                   corr gauges per row; the Short-Term
                                   Tech debt panel's Stock-Bond See-Saw
                                   type (the equity side is the
                                   analysis_signals `seesaw` family)

Serves GET /api/analysis/debt/* (the Analysis "Debt" page).

Every metric is point-in-time (a row only uses data up to its own
date), so the frames are always built over the FULL history and only
the rows whose key is missing are written — incremental by missing
keys; --force truncates and COPY-rebuilds. Market-level grain — no
--sec-type scoping of its own.

RUN SCOPE — the two per-index tables' code scope is a PASSED argument,
never a constant here (_common.code_scope.CodeScope):
  Default (the nightly orchestration step, no --codes): EVERY index
  code — the sec_type's universe resolved at run time (since 2026-11-29,
  user-directed "the 10 indices are for test only, to do development,
  should include index of all"; before, the 10 study indices) — plus the
  market-level tables. An index with no positive PE yields no premium
  row; the see-saw needs only a close.
  --codes test: the named test scope (the 10 study indices — test runs
  only). --codes A B: explicit codes. Mutually exclusive with --force
  and --code.
  --code CODE (the Equity-Bond Premium / Stock-Bond See-Saw pages'
  on-demand build button): ONE index's two per-index tables alone — any
  index — with every row of the code upserted; the market-level tables
  are left to the nightly run.
  --sec-type is accepted solely because the UI's shared run route
  addresses every analysis main as ``--sec-type <st> --code <code>``
  (both tables are index-grain).

--archive mode (user-directed 2026-12-16, _common.archive_compare):
  The per-table primary source-vs-DB key compare over the FULL history,
  run as a REPORT before the compute: each analysis.debt_* target is
  compared at its own key grain against the primary source records the
  pipeline already fetches for it (key-grain only — the targets are
  derived metrics). The comparisons do NOT narrow the compute and a
  no-op plan does NOT skip the run: this pipeline's incremental mode
  already converges every missing key ANYWHERE in history (the frames
  are always built over the full history and the writer diffs them
  against the target keys, restating forward from an interior
  backfill), and the always-rewritten parts (the REPLACE_TABLES
  wholesale rebuilds, the NCD table's lookback horizon) respond to
  VALUE changes a key-grain compare cannot see. What the archive plans
  add is the missing/db-only report per table (db-only rows are
  reported, never deleted). debt_yield_streaks and debt_rsi_ranks are
  REPLACE_TABLES — deleted + COPY-rebuilt on every run — so no
  comparison can decide anything for them and none is run. Mutually
  exclusive with --force / --date (central validation) and --code (the
  single-index run already upserts the code's every row); --codes
  narrows the code-grain comparisons' scope.
"""
from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

import sys
import time

import pandas as pd

from _common.code_scope import CodeScope
from _common.log_setup import setup_logging

from _common.data_analysis import DataAnalysis
from analysis.debt_analytics import config
from analysis.debt_analytics.data_definitions import (
    KEY_COLUMNS,
    OUT_COLUMNS,
    OUT_NUMERIC_COLUMNS,
)
from analysis.debt_analytics.fetch import DebtSources
from analysis.debt_analytics.steps.carry import CarryStep
from analysis.debt_analytics.steps.cn_us_spread import CnUsSpreadStep
from analysis.debt_analytics.steps.curve_pca import CurvePcaStep
from analysis.debt_analytics.steps.equity_premium import EquityPremiumStep
from analysis.debt_analytics.steps.ncd_policy_spread import NcdPolicySpreadStep
from analysis.debt_analytics.steps.policy_bound import PolicyBoundStep
from analysis.debt_analytics.steps.roof_floor import RoofFloorStep
from analysis.debt_analytics.steps.seesaw_signal import SeesawSignalStep
from analysis.debt_analytics.steps.stock_bond_seesaw import StockBondSeesawStep
from analysis.debt_analytics.steps.yield_streaks import YieldStreaksStep
from analysis.debt_analytics.steps.roof_floor import (
    build_yield_observation_frame,
)
from analysis.debt_analytics.writer import DebtTableWriter

logger = setup_logging("debt_analytics")


def _yield_registry_long_frame(cfg: "config.DebtAnalyticsConfig",
                               curve: pd.DataFrame,
                               credit_all: pd.DataFrame) -> pd.DataFrame:
    """The (curve, tenor, date) long key frame of the yield series
    registry — exactly the series build_yield_observation_frame
    assembles (the treasury legs as curve 'cgb' + every credit curve),
    keyed back from the int16 series stand-in to the (curve, tenor)
    pair. The source-of-record of the (curve, tenor, date)-grain debt
    targets (roof/floor lines + estimates, policy bound, see-saw
    signal) for the --archive comparison."""
    obs, keys = build_yield_observation_frame(cfg, curve, credit_all)
    empty = pd.DataFrame(columns=["curve", "tenor", "date"])
    if obs.empty or not keys:
        return empty
    keys_df = pd.DataFrame(
        [(idx, str(c), int(t)) for idx, (c, t) in enumerate(keys)],
        columns=["series_code", "curve", "tenor"],
    )
    long_df = obs.merge(keys_df, on="series_code", how="inner")
    if long_df.empty:
        return empty
    return long_df[["curve", "tenor", "date"]]


ANALYSIS_NAME = "debt_analytics"
ANALYSIS_DESCRIPTION = (
    "The debt / rates analytics behind the Analysis app's Debt tab: the "
    "equity-bond risk premium per index (earnings yield over the "
    "10Y CGB yield, rolling channel + percentile), the stock-bond "
    "see-saw per index (the index return against the CGB yield "
    "change — rolling correlation / beta, expanding and calendar-year "
    "correlation), the level / slope / curvature PCA factors of the "
    "treasury curve, each CGB tenor's carry over the DR007 fixing with "
    "one-year roll-down, the 1Y NCD yields against the MLF / 7D OMO "
    "policy rates, the matched CGB / US Treasury yields with the "
    "CN-US spreads (中美利差), the yield streaks — band-break "
    "episodes of the ChinaBond yield series above/below their own "
    "trailing percentile band (yields historically high or low) — and "
    "the roof/floor trendlines stack: each series' structural "
    "roof/floor anchor lines per window and the quantitative "
    "roof/floor level estimates per method (the shared "
    "'roof_floor_method' registry), with the short-term signal rule "
    "columns riding the lines rows — the trailing-year range position "
    "(fresh year-high / year-low distances in bp) and the recent-high "
    "determination per RSI window (30 primary / 25 secondary)."
)

# --force truncate order: all independent tables (the PCA loadings
# FK child was removed with its table, 2026-12-06).
TABLES_FORCE_ORDER: tuple[str, ...] = (
    config.CURVE_PCA_TABLE,
    config.EQUITY_PREMIUM_TABLE,
    config.STOCK_BOND_SEESAW_TABLE,
    config.CARRY_TABLE,
    config.NCD_POLICY_SPREAD_TABLE,
    config.CN_US_SPREAD_TABLE,
    config.YIELD_STREAKS_TABLE,
    config.DEBT_ROOF_FLOOR_LINES_TABLE,
    config.DEBT_ROOF_FLOOR_ESTIMATES_TABLE,
    config.DEBT_RSI_RANKS_TABLE,
    config.POLICY_BOUND_TABLE,
    config.SEESAW_SIGNAL_TABLE,
)

# Tables whose frame carries DATE columns other than `date` — the
# write boundary's date_cols (the yield-streaks episodes key on
# start_date / end_date).
TABLE_DATE_COLS: dict[str, list[str]] = {
    config.YIELD_STREAKS_TABLE: ["start_date", "end_date"],
    # The roof/floor lines table carries the four anchor DATE columns
    # beside `date` (the write boundary emits python dates for each).
    config.DEBT_ROOF_FLOOR_LINES_TABLE: [
        "date", "high_date_over_period", "low_date_over_period",
        "high_2nd_date_over_period", "low_2nd_date_over_period"],
}

# The [da4/4] per-table MIN/MAX summary column (the table's date grain).
SUMMARY_DATE_COLUMN: dict[str, str] = {
    config.YIELD_STREAKS_TABLE: "end_date",
}

# The per-index tables a --code run builds (the on-demand build).
SINGLE_INDEX_TABLES: tuple[str, ...] = (
    config.EQUITY_PREMIUM_TABLE,
    config.STOCK_BOND_SEESAW_TABLE,
)


class DebtAnalytics(DataAnalysis):
    """``python -m analysis.debt_analytics`` — the debt analytics
    tables, built over the full history, written by missing key (the
    yield streaks wholesale-replace — episodes shift). The default run
    builds the two per-index tables (the equity-bond premium, the
    stock-bond see-saw) for the PASSED code scope — every index code
    unless --codes narrows it; ``--code`` narrows a run to ONE index's
    two per-index tables (the UI's on-demand build)."""

    title = ("ANALYZE DEBT ANALYTICS — equity-bond premium, stock-bond "
             "see-saw, treasury-curve PCA, carry & roll-down, NCD vs "
             "policy rates, yield streaks, roof/floor trendlines")
    component = "debt_analytics"

    def add_arguments(self, parser) -> None:
        self.add_force_arg(parser)
        self.add_archive_arg(parser)
        # --sec-type is accepted only so the UI's shared run route can
        # address the module (see the module docstring) — no scoping.
        self.add_sec_type_arg(parser, choices=["index"])
        self.add_code_arg(
            parser,
            help_text="Build ONE index's two per-index tables — the "
                      "equity-bond premium and the stock-bond see-saw — "
                      "for this index only, any index (the pages' "
                      "on-demand build buttons): every row of the code is "
                      "upserted; the market-level tables are left to the "
                      "nightly run. Mutually exclusive with --force and "
                      "--codes.")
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
                "SINGLE-INDEX (equity premium + stock-bond "
                "see-saw, all rows upserted)"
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
        logger.info("  DEBT ANALYTICS  (%s mode)",
                    "FORCE" if force else "incremental")
        logger.info("=" * 78)

        # ---- [da1/4] the run's code scope (the PASSED --codes value —
        # every index code unless narrowed), then the sources (full
        # history) ----------------------------------------------
        # SRC read — replica via the lag gate
        codes = await self.scope.resolve(self.read_conn, "index")
        logger.info("[da1/4] per-index scope: %s — %d code(s)",
                    self.scope.describe(), len(codes))
        if not codes:
            logger.warning("[da1/4] empty code scope — the two per-index "
                           "tables build no rows; the market-level tables "
                           "still run")
        # SRC fetches — replica via the lag gate
        sources = DebtSources(self.read_conn, cfg)
        calendar = await sources.fetch_calendar()
        pe = await sources.fetch_index_pe(codes)
        bars = await sources.fetch_index_close(codes)
        curve = await sources.fetch_treasury_curve()
        # The credit curves TWICE (2026-12-01): the yield-streaks step at
        # its config's standard tenors, and the roof/floor registry
        # UNFILTERED — every (curve, tenor) pair the source publishes
        # (the UI's tenor filter reads the registry, never a pinned
        # list).
        credit = await sources.fetch_credit_curves(
            tenors=cfg.yield_streaks_credit_tenor_codes)
        credit_all = await sources.fetch_credit_curves()
        fixing = await sources.fetch_repo_fixing()
        ncd = await sources.fetch_ncd_1y()
        mlf_tenders = await sources.fetch_mlf_tenders()
        omo_7d = await sources.fetch_omo_7d_rate()
        us = await sources.fetch_us_treasury()
        logger.info("[da1/4] sources: %s calendar, %s PE, %s close, %s curve, "
                    "%s credit (streaks), %s credit (all tenors), %s fixing, "
                    "%s NCD, %s MLF tender, %s OMO 7D, %s UST row(s).",
                    f"{len(calendar):,}", f"{len(pe):,}", f"{len(bars):,}",
                    f"{len(curve):,}", f"{len(credit):,}",
                    f"{len(credit_all):,}", f"{len(fixing):,}",
                    f"{len(ncd):,}", f"{len(mlf_tenders):,}",
                    f"{len(omo_7d):,}", f"{len(us):,}")

        # ---- [archive] the per-table primary source-vs-DB comparisons ---
        # A REPORT before the compute (the module docstring's --archive
        # section): the compute below is NOT narrowed by the plans — this
        # pipeline's writer diff already computes exactly the missing keys
        # over the full history, and the REPLACE_TABLES rebuilds + the NCD
        # lookback horizon respond to value changes a key-grain compare
        # cannot see. The plans add the missing / db-only report.
        if self.args.archive:
            await self._run_archive_plans(
                cfg, codes, pe=pe, bars=bars, curve=curve,
                credit_all=credit_all, fixing=fixing, ncd=ncd, us=us)

        # ---- [da2/4] compute (point-in-time over the full history) -----
        pca_scores = CurvePcaStep(cfg, curve).build()
        rf_lines, rf_estimates, rf_rsi_ranks = RoofFloorStep(
            cfg, curve, credit_all).build()
        outputs = (
            (config.EQUITY_PREMIUM_TABLE,
             EquityPremiumStep(cfg, pe, curve).build()),
            (config.STOCK_BOND_SEESAW_TABLE,
             StockBondSeesawStep(cfg, bars, curve).build()),
            (config.CURVE_PCA_TABLE, pca_scores),
            (config.CARRY_TABLE, CarryStep(cfg, curve, fixing).build()),
            (config.NCD_POLICY_SPREAD_TABLE,
             NcdPolicySpreadStep(cfg, ncd, calendar, mlf_tenders, omo_7d).build()),
            (config.CN_US_SPREAD_TABLE, CnUsSpreadStep(cfg, curve, us).build()),
            (config.YIELD_STREAKS_TABLE,
             YieldStreaksStep(cfg, curve, credit).build()),
            (config.DEBT_ROOF_FLOOR_LINES_TABLE, rf_lines),
            (config.DEBT_ROOF_FLOOR_ESTIMATES_TABLE, rf_estimates),
            (config.DEBT_RSI_RANKS_TABLE, rf_rsi_ranks),
            (config.POLICY_BOUND_TABLE,
             PolicyBoundStep(cfg, curve, credit_all, omo_7d).build()),
            (config.SEESAW_SIGNAL_TABLE,
             SeesawSignalStep(cfg, curve, credit_all,
                              await sources.fetch_index_close(
                                  (cfg.seesaw_signal_driver_code,))).build()),
        )
        for table, frame in outputs:
            logger.info("[da2/4] %-36s %s row(s).", table, f"{len(frame):,}")
        logger.info("        -> computed in %.1fs", time.time() - t0)

        # ---- [da3/4] write ---------------------------------------------
        if force:
            await self.truncate_tables(TABLES_FORCE_ORDER)
        writer = DebtTableWriter(self.conn, force)
        for index, (table, frame) in enumerate(outputs, start=1):
            n = await writer.write(
                table, frame,
                key_columns=KEY_COLUMNS[table],
                columns=OUT_COLUMNS[table],
                numeric_cols=OUT_NUMERIC_COLUMNS[table],
                date_cols=TABLE_DATE_COLS.get(table),
                label=f"[da3/4 {index}/{len(outputs)}]")
            logger.info("[da3/4] %-36s wrote %s row(s).", table, f"{n:,}")

        # ---- [da4/4] identity + summary ---------------------------------
        await self.upsert_identity(
            ANALYSIS_NAME, ANALYSIS_NAME, ANALYSIS_DESCRIPTION)
        for table, _ in outputs:
            date_col = SUMMARY_DATE_COLUMN.get(table, "date")
            summary = await self.conn.fetchrow(
                f"SELECT COUNT(*) AS n_rows, MIN({date_col}) AS first_date, "
                f"MAX({date_col}) AS last_date FROM {table}")
            if summary:
                logger.info("[da4/4] %-36s %s row(s), %s .. %s.", table,
                            f"{summary['n_rows']:,}", summary["first_date"],
                            summary["last_date"])

    async def _run_single_index(self, cfg: config.DebtAnalyticsConfig,
                                code: str) -> None:
        """``--code`` — the on-demand build of ONE index's two per-index
        tables (the Equity-Bond Premium / Stock-Bond See-Saw pages' build
        button): the equity-bond premium and the stock-bond see-saw, with
        EVERY row of the code upserted — a code with no rows at all, or one
        lagging its source, lands complete. Each step builds off its OWN
        source (the premium the index PE, the see-saw the index close), so
        an index with bars but no PE still lands its see-saw. The four
        market-level tables and the analysis_identity registry stay with
        the nightly run: this is a partial build."""
        t0 = time.time()

        logger.info("=" * 78)
        logger.info("  DEBT ANALYTICS  (SINGLE-INDEX %s)", code)
        logger.info("=" * 78)

        # ---- [da1/4] the sources of the two per-index tables -------------
        # SRC fetches — replica via the lag gate
        sources = DebtSources(self.read_conn, cfg)
        pe = await sources.fetch_index_pe((code,))
        bars = await sources.fetch_index_close((code,))
        curve = await sources.fetch_treasury_curve()
        logger.info("[da1/4] sources: %s PE, %s close, %s curve row(s).",
                    f"{len(pe):,}", f"{len(bars):,}", f"{len(curve):,}")
        if pe.empty:
            logger.info("[da1/4] no positive index PE on record for %s — "
                        "no equity premium to build.", code)
        if bars.empty:
            logger.info("[da1/4] no index close on record for %s — no "
                        "stock-bond see-saw to build.", code)
        if curve.empty:
            logger.warning("[da1/4] no treasury curve rows — nothing to "
                           "build for %s.", code)
            return

        # ---- [da2/4] compute ---------------------------------------------
        outputs = (
            (config.EQUITY_PREMIUM_TABLE,
             EquityPremiumStep(cfg, pe, curve).build()),
            (config.STOCK_BOND_SEESAW_TABLE,
             StockBondSeesawStep(cfg, bars, curve).build()),
        )
        for table, frame in outputs:
            logger.info("[da2/4] %-36s %s row(s).", table, f"{len(frame):,}")

        # ---- [da3/4] write (every row of the code) -----------------------
        writer = DebtTableWriter(self.conn, force=False)
        for table, frame in outputs:
            if frame.empty:
                continue
            n = await writer.write(
                table, frame,
                key_columns=KEY_COLUMNS[table],
                columns=OUT_COLUMNS[table],
                numeric_cols=OUT_NUMERIC_COLUMNS[table],
                label="[da3/4]", only_missing=False)
            logger.info("[da3/4] %-36s upserted %s row(s).", table, f"{n:,}")

        # ---- [da4/4] summary ----------------------------------------------
        for table, _ in outputs:
            summary = await self.conn.fetchrow(
                f"SELECT COUNT(*) AS n_rows, MIN(date) AS first_date, "
                f"MAX(date) AS last_date FROM {table} WHERE code = $1", code)
            if summary:
                logger.info("[da4/4] %-36s %s row(s), %s .. %s.", table,
                            f"{summary['n_rows']:,}", summary["first_date"],
                            summary["last_date"])
        logger.info("        -> done in %.1fs", time.time() - t0)

    async def _run_archive_plans(
        self, cfg: "config.DebtAnalyticsConfig", codes: set, *, pe, bars,
        curve, credit_all, fixing, ncd, us,
    ) -> None:
        """--archive (user-directed 2026-12-16): the per-table PRIMARY
        source-vs-DB key compare at each target's own grain, over the
        FULL history. Key-grain only (the targets are derived metrics —
        no value compare); the source per table is the primary source
        records the pipeline already fetched for it ([da1/4]), narrowed
        to the join admission each step applies (a source key the step
        cannot compute a row from — e.g. a curve date with no DR007
        fixing — is not a missing target row). db-only rows are
        reported by each plan, never deleted."""
        from _common.archive_compare import (
            ArchiveComparison,
            CallableSourceAdapter,
        )

        def _source(frame, key_cols: tuple[str, ...], label: str):
            return CallableSourceAdapter(
                (lambda f=frame: f), key_cols, label=label)

        # The registry's (curve, tenor, date) source records — shared by
        # the four (curve, tenor, date)-grain targets; those targets'
        # wider PK dimensions (period / method) make the compare the
        # COARSER side: a (curve, tenor, date) missing from a target
        # means all its period / method rows are missing (stated grain).
        registry = _yield_registry_long_frame(cfg, curve, credit_all)
        registry_label = ("debt yield registry (stats.debt_treasury "
                          "'cgb' legs + stats.debt_credit_curve)")
        # cb_10y join admission for the two per-index tables (the steps
        # need a same-date treasury yield to compute a row).
        curve_10y = curve[["date", "cb_10y"]].dropna(subset=["cb_10y"])

        comparisons = (
            (config.EQUITY_PREMIUM_TABLE,
             _source(pe[["code", "date"]].merge(
                 curve_10y[["date"]], on="date"),
                 ("code", "date"), "analysis.pe + stats.debt_treasury cb_10y")),
            (config.STOCK_BOND_SEESAW_TABLE,
             _source(bars[["code", "date"]].merge(
                 curve_10y[["date"]], on="date"),
                 ("code", "date"),
                 "stats.index_basic_stats + stats.debt_treasury cb_10y")),
            (config.CURVE_PCA_TABLE,
             # The PCA step's own admission: a date with ANY curve tenor
             # missing has no curve and drops out.
             _source(curve.dropna(subset=list(cfg.curve_columns))[["date"]],
                     ("date",), "stats.debt_treasury (all tenors)")),
            (config.CARRY_TABLE,
             _source(curve[["date"]].merge(fixing[["date"]], on="date"),
                     ("date",),
                     "stats.debt_treasury + stats.debt_repo_fixing")),
            (config.NCD_POLICY_SPREAD_TABLE,
             _source(ncd.dropna(subset=["ncd_aaa_1y"])[["date"]],
                     ("date",), "stats.debt_credit_curve (1Y NCD curves)")),
            (config.CN_US_SPREAD_TABLE,
             _source(curve[["date"]].merge(us[["date"]], on="date"),
                     ("date",),
                     "stats.debt_treasury + stats.us_treasury (matched)")),
            (config.DEBT_ROOF_FLOOR_LINES_TABLE,
             _source(registry, ("curve", "tenor", "date"), registry_label)),
            (config.DEBT_ROOF_FLOOR_ESTIMATES_TABLE,
             _source(registry, ("curve", "tenor", "date"), registry_label)),
            (config.POLICY_BOUND_TABLE,
             _source(registry, ("curve", "tenor", "date"), registry_label)),
            (config.SEESAW_SIGNAL_TABLE,
             _source(registry, ("curve", "tenor", "date"), registry_label)),
        )
        for target_table, source in comparisons:
            comparison = ArchiveComparison(
                source=source, target_table=target_table, conn=self.conn,
                scope_values=codes if source.key_cols[0] == "code" else None,
                logger=logger,
            )
            await comparison.run()
        # debt_yield_streaks + debt_rsi_ranks: REPLACE_TABLES — deleted +
        # COPY-rebuilt on EVERY run (incremental included), so no source
        # comparison can decide anything for them; no plan is run.
        logger.info("[archive] per-table plans done (streaks + rsi ranks "
                    "are REPLACE_TABLES — wholesale every run, no plan)")


def main() -> None:
    DebtAnalytics().execute()


if __name__ == "__main__":
    main()
