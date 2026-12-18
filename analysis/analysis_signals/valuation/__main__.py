"""Entry point for analysis.analysis_signals.valuation.

Run via ``python -m analysis.analysis_signals.valuation``.

Pipeline (default: incremental — write exactly the (code, date,
valuation_type) keys the target lacks; ``--force``: valuation-type-scoped
purge + full rebuild; ``--archive`` 2026-12-16 — a declared no-op: the
default per-type missing-key plan already diffs the type's own source
against the target over the FULL history, per-key exact, and upserts
exactly those keys, so the archive comparison would decide nothing
further — logged when set, then the same plan runs).

Per sec_type (index / etf / stock / industry / debt, in this order):
  1. Resolve the PASSED code scope (_common.code_scope.CodeScope —
     no --codes = the sec_type's full universe; debt's universe is the
     step's source-derived curve registry; industry has no base-stats
     table, so its universe is analysis.pe's own code set).
  2. Fetch the source (equity: analysis.pe / analysis.pe_ratio / the
     premium's pe ⋈ treasury join, full history per VALUATION TYPE — the
     rank kernel needs each code's whole trailing context; debt: the
     ChinaBond curve frames + the OMO observations + the credit-spread
     column + the reverse premium's benchmark PE (the SSE Composite
     000001), all full history — the debt family is ~1.7k dates).
  3. Compute the whole frame (PeValuationStep / PeRatioValuationStep /
     EquityBondPremiumValuationStep / DebtSpreadValuationStep): the
     valuation LEVEL of every published
     source row — each level rule's valuation curve — plus the level's
     own-history trailing rank (equity 756/252; debt 504/404, the
     policy-bound calibration), NULL inside the warm-up head.
  4. Write:
     - ``--force``: DELETE the sec_type's rows of the valuation type (+
       only the run's codes when --codes / --code narrowed the scope),
       then chunked COPY.
     - default: the missing (code, date) keys (equity: one NOT-EXISTS
       read off the type's own source — analysis.pe for pe,
       analysis.pe_ratio for pe_ratio — per-key exact, hole-proof; debt:
       the stored keys fetched, the frames diffed in memory), then
       upsert on the PK (code, sec_type, date, valuation_type).
  5. EVALUATE the scope (ValuationEvaluation): the DATED FORECAST RUNS
     -> analysis_signals.valuation_performance — a run stands on each MONTH END
     of the rule's own curve and states, per (rule, TARGET, horizon 1y /
     2y / 3y / 5y), the HIGH / LOW the TARGET curve reaches over the
     next horizon rows AFTER that date (vs the level at it), recording
     the side in force there (user-directed 2026-12-06 "for evaluation,
     let do 1y, 2y, 3y, 5y forecast the highs and lows", "just evaluate
     the curve highs/lows even if it is based on benchmark offset,
     rather than src underlying movement curves", "do evaluation with a
     stride of month end"; 2026-12-07 "add another dim for underlying
     curve not pe no benchmark the curve 1,2,3,5 year highs and lows",
     "the run history per date should have forecast to future 1,2,3,5y",
     "remove legacy lookback implementation, the history run is for on a
     history date to do forecast", "ok to set empty if less than one
     month"). TWO TARGETS: the rule's OWN CURVE (the PE level, the PE
     ratio, a spread level) and the security's UNDERLYING movement
     curve, no benchmark
     (the raw close / the industry composite, the source daily-change
     chain on etf / stock, the raw yield on debt — the run dates stay
     the rule's own curve's). A forecast is realized once its horizon
     has elapsed, live before that, EMPTY while fewer than 21 rows (one
     month) follow the date; the zone-entry lookback statistics are
     gone. Runs whether or not the substrate stage had a key to add;
     every month end is re-measured and upserted in place, past runs are
     never purged — but a curve's run set stays a pure function of its
     curve: a stored date that is no longer a month end of it (a
     backfilled month-end hole moved the month end) loses its rows on
     both targets. ``--force`` purges the scope's run rows first, like
     the substrate's.
  6. Write the RULE layer (ValuationRulesStep): the GENERAL rule rows of
     analysis_signals.valuation_rules — one rule per (sec_type, valuation_type,
     valuation_sub_type), a JSON document naming the rule's valuation
     curve, its two sides and the forward-extremes evaluation, with NO
     params as a start.
  7. Upsert analysis.analysis_identity (name='valuation').

Incremental-mode rationale: a valuation row is a pure function of its
source row (level straight from the source; the trailing rank immutable
for past rows), so existing rows never need recompute — only missing
keys are written. A forecast run is re-measured every run (its live
windows grow as rows arrive) and upserted at its month-end date.

SCOPE (user-directed 2026-12-06 "only compute important codes for
valuation"): the NIGHTLY run passes ``--codes important`` — the curated
importance_rank <= 1 codes of stats.sec_importance_ranks for index / etf
/ stock; industry and the debt curves carry no importance ranks, so the
scope word reads as their whole (small) universe. The scope is always
the PASSED argument (never a constant here): no --codes = every code.
A code outside the nightly scope is computed ON DEMAND by the Signals
Valuation page's ad-hoc run button — the single-security recompute
``--sec-type <st> --code <code>`` through POST /api/analysis/
run-analysis — when its data is not found or is missing its latest
date. The page's nav picks a stock by its BARE 6-digit code; the run
reads ``--code`` as its STORED key (a bare stock code gets its exchange
suffix inferred from the leading digit — 000001 -> 000001.SZ), every
other key verbatim.

TYPES: the run can be NARROWED to specific valuation types with
``--types label[,label...]`` (labels of static.label_dim
'valuation_type' — pe / pe_ratio / spread_treasury / spread_policy /
equity_bond_premium / bond_equity_premium; default = every type the
sec_type carries). The filter gates the equity / debt substrate loops
(a skipped type is not fetched, computed, purged or written — the debt
step's one shared build() still computes all three frames, the loop
only skips the assemble/write) and the evaluation loop (a skipped
type's scope is not re-measured). THE MONTHLY PREMIUM REVIEW PASS
(analysis.analysis_signals.valuation_monthly) narrows its child run to the two premium
types with it (2026-12-08, user-directed "two tasks, nightly is for
new one daily value incremental by constant static rules, while
monthly is for review rules and history performance").

Sources: analysis.pe / analysis.pe_ratio (analysis.pe_and_dividends),
stats.debt_treasury /
stats.debt_credit_curve (builds.bond), stats.debt_omo (the premium's
risk-free leg rides stats.debt_treasury's cb_10y; the reverse premium's
equity leg rides analysis.pe's SSE Composite 000001 row); the evaluation
frames read analysis_signals.valuation back (the curve target) plus the
UNDERLYING movement curves (stats.*_basic_stats close / pct_change /
mean_close, the debt registry's raw yields). Runs AFTER
analysis.pe_and_dividends in the analysis_daily chain."""
from __future__ import annotations

import time

# Runtime bootstrap — pre-check → silence warnings → cudf.pandas hook →
# UTF-8 stdout. MUST run before the pandas-importing modules below.
from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

import numpy as np

from _common.code_scope import CodeScope
from _common.data_analysis import DataAnalysis
from _common.db_commons import (
    analyze_tables_async,
    copy_frame_chunked_async,
    copy_or_upsert_split_async,
)
from _common.labels import SEC_TYPE_CODE, VALUATION_TYPE_CODE
from _common.log_setup import setup_logging

from analysis._common.sanitize import sanitize_for_db_insert
from analysis.analysis_signals.valuation import config
from analysis.analysis_signals.valuation import incremental as incr
from analysis.analysis_signals.valuation.evaluation import ValuationEvaluation
from analysis.analysis_signals.valuation.fetch import ValuationSources
from analysis.analysis_signals.valuation.rules import ValuationRulesStep
from analysis.analysis_signals.valuation.steps.debt_spread_valuation import (
    DebtSpreadValuationStep,
)
from analysis.analysis_signals.valuation.steps.pe_valuation import (
    EquityBondPremiumValuationStep,
    PeRatioValuationStep,
    PeValuationStep,
)

logger = setup_logging("valuation")

_ANALYZE_ROWS = 100_000  # re-ANALYZE the table after a write this big


def _assemble_rows(computed, sec_code: int, type_code: int):
    """Attach the row contract's two label codes to a step's [code, date,
    value, pct_rank] frame and project it onto OUT_COLUMNS (the debt step
    is type-agnostic; the entry point names the valuation type)."""
    out = computed.copy()
    out["sec_type"] = np.int16(sec_code)
    out["valuation_type"] = np.int16(type_code)
    return out[list(config.OUT_COLUMNS)]


class ValuationAnalysis(DataAnalysis):
    """``python -m analysis.analysis_signals.valuation`` — the Signals Valuation page's
    substrate (the valuation level of every published source row + its
    own-history trailing rank), its rule rows and its evaluation
    snapshots.

    The connection is owned by the DataAnalysis amain() template
    (self.conn writes + plan reads; self.read_conn the SRC fetches).
    """

    title = ("ANALYZE VALUATION — the valuation curves substrate + rules "
             "+ evaluation (ETF + INDEX + STOCK + INDUSTRY + DEBT)")
    component = "valuation"
    sec_types = tuple(config.SEC_TYPES)

    def add_arguments(self, parser) -> None:
        self.add_force_arg(parser)
        self.add_sec_type_arg(parser, choices=tuple(config.SEC_TYPES))
        self.add_code_arg(parser)
        CodeScope.add_arg(parser)
        parser.add_argument(
            "--types", default=None,
            help="Narrow the run to specific valuation TYPES — one "
                 "comma-separated label token of static.label_dim "
                 "'valuation_type' (pe,pe_ratio,spread_treasury,"
                 "spread_policy,equity_bond_premium,bond_equity_premium)."
                 " Default = every type the sec_type carries. The "
                 "monthly premium review pass (analysis.analysis_signals."
                 "valuation_monthly) narrows its child to the two premium types "
                 "with this.",
        )
        # --archive (user-directed 2026-12-16): declared for the task
        # contract, validated centrally (DataPipeline.parse_argv);
        # cannot decide anything beyond the default plan (see run).
        self.add_archive_arg(parser)

    def apply_args(self) -> None:
        self.scope = CodeScope.parse(self.args.codes)
        if self.args.code and self.scope.is_narrowed:
            self.parser.error("--code and --codes are mutually exclusive: "
                              "--code is the single-security recompute, "
                              "--codes the run scope")
        self.code = self._stored_code()
        self.types = self._parsed_types()

    def _stored_code(self) -> str | None:
        """--code as its STORED key (the page's ad-hoc run passes the
        nav's pick verbatim): a stock is picked by its BARE 6-digit code
        while the tables key it WITH its exchange suffix — the suffix is
        inferred from the leading digit (builds' normalize_code: 000001 →
        000001.SZ, 600000 → 600000.SS). Every other --code is verbatim
        (index / etf / industry codes are bare; the debt key is the
        '<curve>_<tenor>' series)."""
        code = self.args.code
        if (code and code.isdigit()
                and self.resolve_sec_types() == ("stock",)):
            from builds._commons.code_filter import normalize_code
            stored = normalize_code(code)
            if stored != code:
                logger.info("[valuation] --code %s is the stored stock key"
                            " %s.", code, stored)
            return stored
        return code

    def _parsed_types(self) -> tuple[str, ...] | None:
        """--types as its validated labels (None = every type the
        sec_type carries). One comma token; an unknown label is a hard
        parse error — a typo must not silently run the WHOLE pipeline."""
        raw = self.args.types
        if raw is None:
            return None
        labels = tuple(dict.fromkeys(
            part.strip() for part in raw.split(",") if part.strip()))
        if not labels:
            self.parser.error("--types: empty type list")
        unknown = [t for t in labels if t not in VALUATION_TYPE_CODE]
        if unknown:
            self.parser.error(
                "--types: unknown valuation type label(s) "
                f"{', '.join(unknown)} — expected any of "
                f"{', '.join(VALUATION_TYPE_CODE)}")
        return labels

    def header_fields(self) -> dict:
        scope = (f"single-code recompute {self.code}"
                 if self.code else self.scope.describe())
        return {
            "table": config.TABLE,
            "scope": scope,
            "types": (",".join(self.types) if self.types
                      else "all (every type the sec_type carries)"),
            "windows": (f"pe {config.PE_WINDOW}/{config.PE_MIN_OBS}, "
                        f"debt {config.DEBT_WINDOW}/{config.DEBT_MIN_OBS}"),
            "mode": ("FORCE (valuation-type-scoped delete + full rebuild)"
                     if self.args.force
                     else "archive (no-op — the default plan already "
                          "diffs the source per key over FULL history)"
                     if self.args.archive
                     else "incremental (missing (code, date, "
                          "valuation_type) keys only)"),
        }

    # -- the run -------------------------------------------------------------

    async def run(self) -> None:
        t0 = time.time()
        force = bool(self.args.force)
        sec_types = self.resolve_sec_types()
        # the RUN's narrowed flag (--code / --codes) — decides the force
        # purge's reach in BOTH stages (the substrate's _run_* and the
        # evaluation's run_scope)
        narrowed = bool(self.code) or self.scope.is_narrowed
        sources = ValuationSources(self.read_conn)
        evaluation = ValuationEvaluation(self.conn, sources)
        # The --types filter as the loop entries' type CODES (None =
        # every type the sec_type carries; the evaluation stage takes
        # the labels directly).
        wanted = (None if self.types is None else
                  frozenset(VALUATION_TYPE_CODE[t] for t in self.types))

        logger.info("=" * 78)
        logger.info("  VALUATION  (%s mode)  sec_types=%s  types=%s",
                    "FORCE" if force else
                    "archive" if self.args.archive else "incremental",
                    ",".join(sec_types),
                    ",".join(self.types) if self.types else "all")
        logger.info("=" * 78)
        # --archive no-op reason (user-directed 2026-12-16, rule: tasks
        # where the comparison cannot decide anything): the DEFAULT
        # incremental plan already IS the archive comparison, per
        # valuation type — equity: equity_missing_keys.sql anti-joins
        # the type's OWN source (analysis.pe / analysis.pe_ratio / the
        # premium's pe ⋈ treasury JOIN) against analysis_signals.
        # valuation over the FULL history, per-key exact ("a
        # never-built code lands its whole history ... an interior hole
        # is found like any other missing key"); debt:
        # debt_missing_keys diffs the computed frames against the
        # stored keys in memory, whole registry. Both write exactly the
        # missing keys via the upsert path; db-only rows are never
        # touched. The _common.archive_compare engine would re-derive
        # the same keys minus the type admission predicates (its
        # DbSourceAdapter takes ONE table and cannot express the
        # premium's two-table JOIN) — same writes, more reads. The
        # important-codes stock scope and --types keep narrowing the
        # run as in a plain pass. The run therefore proceeds as the
        # plain incremental, which computes exactly the missing keys
        # the archive asks for.
        if self.args.archive:
            logger.info("[valuation] --archive: no-op decision — the "
                        "default per-type missing-key plan already "
                        "compares the source vs the target over FULL "
                        "history and upserts exactly the missing keys; "
                        "running the same plan.")

        n_total = 0
        n_eval = 0
        for st in sec_types:
            if st == "debt":
                codes = await self._debt_codes()
                n_total += await self._run_debt(sources, force, codes,
                                                wanted)
                n_eval += await evaluation.run_scope(
                    st, codes, force=force, types=self.types,
                    narrowed=narrowed)
            else:
                codes = await self._equity_codes(sources, st)
                n_total += await self._run_equity(sources, st, force,
                                                  codes, wanted)
                n_eval += await evaluation.run_scope(
                    st, codes, force=force, types=self.types,
                    narrowed=narrowed)

        # ---- the RULE layer: the general rule rows (one rule per
        # valuation type x valuation sub type, each naming its curve and
        # its evaluation; no params as a start). Skipped on a --code
        # recompute, like the identity upsert.
        n_rules = 0
        if not self.code:
            n_rules = await ValuationRulesStep(self.conn).write()
            await self.upsert_identity(
                config.ANALYSIS_NAME, config.ANALYSIS_NAME,
                config.ANALYSIS_DESCRIPTION)
        logger.info("[done] %s row(s) written across %d sec_type(s) "
                    "+ %s dated forecast run row(s) + %d rule "
                    "row(s) (%.1fs).", f"{n_total:,}", len(sec_types),
                    f"{n_eval:,}", n_rules, time.time() - t0)

    # -- the equity scopes ---------------------------------------------------

    async def _equity_codes(self, sources: ValuationSources,
                            st: str) -> list[str]:
        """The PASSED scope's codes for one equity sec_type: index/etf/
        stock resolve through CodeScope (the base-stats universe —
        ``--codes important`` = the curated importance_rank <= 1 codes,
        the NIGHTLY scope: only the important codes are computed, a code
        outside it is computed on demand by the page's ad-hoc run
        button); industry has no base-stats table and no importance
        ranks, so every scope word but explicit codes reads as
        analysis.pe's own code set (fetch_pe_universe — data-defined,
        never a list)."""
        if self.code:
            return [self.code]
        if st == "industry":
            if self.scope.kind == "codes":
                return sorted(self.scope.codes)
            return await sources.fetch_pe_universe(SEC_TYPE_CODE[st])
        return await self.scope.resolve(self.read_conn, st)

    async def _run_equity(self, sources: ValuationSources, st: str,
                          force: bool, codes: list[str],
                          wanted: frozenset[int] | None) -> int:
        sec_code = SEC_TYPE_CODE[st]
        tag = f"valuation:{st}"
        if not codes:
            logger.info("[%s] empty scope — skipping.", tag)
            return 0
        narrowed = bool(self.code) or self.scope.is_narrowed

        # One pass per equity VALUATION TYPE (the debt loop's pattern):
        # its own source fetch, its own write scope, its own step. The
        # pe_ratio stage adds nothing to a scope whose pe stage already
        # ran incremental — every type is missing-key-exact on its own
        # source. The premium's fetch is the pe ⋈ treasury INNER JOIN
        # (its own frontier — the treasury leg gates the curve).
        # --types narrows the passes: a skipped type is not fetched,
        # computed, purged or written.
        n_total = 0
        for type_code, fetch, step in (
            (config.TYPE_PE, sources.fetch_pe, PeValuationStep),
            (config.TYPE_PE_RATIO, sources.fetch_pe_ratio,
             PeRatioValuationStep),
            (config.TYPE_EQUITY_BOND_PREMIUM, sources.fetch_equity_premium,
             EquityBondPremiumValuationStep),
        ):
            type_tag = f"{tag}:type{type_code}"
            if wanted is not None and type_code not in wanted:
                logger.info("[%s] not in --types — skipping.", type_tag)
                continue

            # ---- the write scope ---------------------------------------
            plan = None
            if force:
                n_del = await incr.purge(
                    self.conn, sec_code, type_code, codes,
                    narrowed=narrowed)
                logger.info("[%s] force: deleted %s row(s).", type_tag,
                            f"{n_del:,}")
            else:
                plan = await incr.equity_missing_keys(
                    self.conn, sec_code, type_code, codes)
                if plan.is_noop:
                    logger.info("[%s] every key present — nothing to do.",
                                type_tag)
                    continue
                logger.info("[%s] %s.", type_tag, plan.summary())

            # ---- fetch + compute the whole frame -----------------------
            source = await fetch(sec_code, codes)
            logger.info("[%s] %s source %s row(s).", type_tag,
                        f"{len(source):,}", step.source_col)
            if source.empty:
                logger.info("[%s] no source rows — nothing to compute.",
                            type_tag)
                continue
            computed = step(config.ValuationConfig(), source,
                            sec_code).build()
            logger.info("[%s] %s valuation row(s).", type_tag,
                        f"{len(computed):,}")

            # ---- write ---------------------------------------------------
            if force:
                n_total += await self._copy_rows(computed,
                                                 f"{type_tag}:force")
                continue
            rows = incr.mask(computed, plan)
            if rows.empty:
                logger.info("[%s] the computed frame has none of the "
                            "missing keys — nothing to write.", type_tag)
                continue
            n_total += await self._upsert_rows(rows, type_tag)
        return n_total

    # -- the debt scope --------------------------------------------------------

    async def _debt_codes(self) -> list[str] | None:
        """The debt scope's series filter — None = the step's full
        source-derived registry (the 'all' universe; the registry covers
        every published (curve, tenor) pair, the same set the roof/floor
        + policy-bound panels serve). The 'important' scope word has no
        definition here (debt curves carry no importance ranks —
        CodeScope.resolve raises for them), so it reads as the whole,
        small registry like 'all'."""
        if self.code:
            return [self.code]
        if self.scope.is_narrowed and not self.scope.is_important:
            return await self.scope.resolve(self.read_conn, "debt")
        return None

    async def _run_debt(self, sources: ValuationSources, force: bool,
                        codes: list[str] | None,
                        wanted: frozenset[int] | None) -> int:
        sec_code = SEC_TYPE_CODE["debt"]
        tag = "valuation:debt"
        narrowed = codes is not None

        curve, credit, spreads, omo_7d = await sources.fetch_debt_frames()
        if curve.empty and credit.empty:
            logger.info("[%s] no curve source — skipping.", tag)
            return 0
        # the reverse premium's equity leg — the SSE Composite's PE by
        # date (an empty benchmark empties the premium rows, never the
        # spreads')
        benchmark_pe = await sources.fetch_equity_benchmark_pe()
        step = DebtSpreadValuationStep(
            config.ValuationConfig(), curve, credit, spreads, omo_7d,
            benchmark_pe)
        treasury_rows, policy_rows, premium_rows = step.build()

        n_total = 0
        for type_code, computed in (
            (config.TYPE_SPREAD_TREASURY, treasury_rows),
            (config.TYPE_SPREAD_POLICY, policy_rows),
            (config.TYPE_BOND_EQUITY_PREMIUM, premium_rows),
        ):
            type_tag = f"{tag}:type{type_code}"
            # --types narrows the WRITES only: the step's one shared
            # build() computes all three frames (they read the same
            # sources), a skipped type just assembles/writes nothing.
            if wanted is not None and type_code not in wanted:
                logger.info("[%s] not in --types — skipping.", type_tag)
                continue
            if narrowed and codes:
                computed = computed[computed["code"].isin(codes)]
            if computed.empty:
                logger.info("[%s] no computed rows — skipping.", type_tag)
                continue
            # The step emits [code, date, value, pct_rank]; the row
            # contract's two label codes attach here (one assembly per
            # valuation type — the step is type-agnostic by design).
            computed = _assemble_rows(computed, sec_code, type_code)
            logger.info("[%s] %s valuation row(s).", type_tag,
                        f"{len(computed):,}")
            if force:
                n_del = await incr.purge(
                    self.conn, sec_code, type_code, codes or [],
                    narrowed=narrowed)
                logger.info("[%s] force: deleted %s row(s).", type_tag,
                            f"{n_del:,}")
                n_total += await self._copy_rows(computed,
                                                 f"{type_tag}:force")
                continue
            plan = await incr.debt_missing_keys(
                self.conn, sec_code, type_code, computed)
            if plan.is_noop:
                logger.info("[%s] every key present — nothing to do.",
                            type_tag)
                continue
            logger.info("[%s] %s.", type_tag, plan.summary())
            rows = incr.mask(computed, plan)
            if rows.empty:
                continue
            n_total += await self._upsert_rows(rows, type_tag)
        return n_total

    # -- the writers ------------------------------------------------------------

    async def _copy_rows(self, computed, label: str) -> int:
        """--force rebuild write: the scope is purged (conflict-free) —
        chunked COPY of the computed frame."""
        n = await copy_frame_chunked_async(
            self.conn, config.TABLE, computed,
            columns=list(config.OUT_COLUMNS),
            numeric_cols=["value", "pct_rank"], round_to=6,
            date_cols=["date"], label=label)
        logger.info("[%s] inserted %s row(s) via COPY.", label, f"{n:,}")
        if n >= _ANALYZE_ROWS:
            await analyze_tables_async(self.conn, [config.TABLE])
        return n

    async def _upsert_rows(self, rows, label: str) -> int:
        """Incremental write: materialize the (small) row dicts at the
        boundary and upsert on the PK (a NaN trailing rank — the warm-up
        head — lands as NULL)."""
        payload = sanitize_for_db_insert(
            rows, numeric_cols=["value", "pct_rank"], round_to=6,
            date_cols=["date"])
        n_copied, n_upserted = await copy_or_upsert_split_async(
            self.conn, config.TABLE, payload,
            key_columns=["code", "sec_type", "date", "valuation_type"])
        n = n_copied + n_upserted
        via = "COPY" if n_copied > 0 and n_upserted == 0 else \
              f"COPY+upsert ({n_copied}+{n_upserted})" if n_copied > 0 else \
              "upsert"
        logger.info("[%s] inserted %s row(s) via %s.", label, f"{n:,}", via)
        if n >= _ANALYZE_ROWS:
            await analyze_tables_async(self.conn, [config.TABLE])
        return n


if __name__ == "__main__":
    ValuationAnalysis().execute()
