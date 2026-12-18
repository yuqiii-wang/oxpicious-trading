"""Entry point for analysis.analysis_signals.risks.

Run via ``python -m analysis.analysis_signals.risks``.

Structural twin of analysis.analysis_signals.valuation (2026-12-08):
default incremental — write exactly the (code, date, risk_type) keys
the target lacks; ``--force``: risk-type-scoped purge + full rebuild.
``--archive`` (2026-12-16) is a declared no-op: the default plan's
per-rule NOT-EXISTS read already diffs the rule's own source against
analysis_signals.risk over the FULL history, per-key exact, and
writes exactly the missing keys through the upsert path — the
archive comparison would decide nothing further (logged when set).

Per sec_type (index / etf / stock / industry / exchange, in this order;
the risk TYPES each scope carries live in rules.RisksRules'
_TYPES_BY_SEC_TYPE — the equity scopes carry the roof_floor_gap family,
industry carries BOTH it and margin and — 2026-12-12, user-directed
"for analysis signals risk margin, only industry and exchange are
included, remove other scopes" — the EXCHANGE scope carries margin
alone, riding its official market-wide rz_balance total):
  1. Resolve the PASSED code scope (_common.code_scope.CodeScope —
     no --codes = full universe; --codes important = curated
     importance_rank <= 1 codes for index/etf/stock; industry and
     exchange have no base-stats table or importance ranks so their
     universes are data-defined — industry the UNION of its two
     carriers' universes (analysis.margin_industry_stats'
     positive-normalized-balance codes for margin and the ma-spread
     roof/floor lines' sec_type-3 codes for roof_floor_gap), exchange
     the venues' own usable-rz_balance codes (each type's own fetch +
     missing-key probe narrows to its own carriers).
  2. Fetch each RULE's source at its OWN period (margin: no window;
     the roof/floor rules: the ma-spread roof/floor lines' closes —
     analysis.mov_ave_spreads_roof_and_floor_lines, each range-position
     rule at its config.POSITION_RULES day range, each slope rule at
     its config.SLOPE_RULES day range) — full history per code for the
     range window + the trailing rank kernels:
     - type 0 margin: the margin financing balance 融资余额 per scope
       — industry the per-member-NORMALIZED STOCK balance of
       analysis.margin_industry_stats (the stock *_norm side alone —
       user-directed "for industry, let use stock margin, not etf" —
       the stock margin members only), exchange the venue's OFFICIAL
       market-wide rz_balance total of analysis.exchange_margin_summary
       — each as its EMA6 (2026-12-12 user-directed "use ema6 margin
       rather than pure margin": the Margin Trends ema6 construction —
       stable rows only; the industry scope also excludes stock
       member-change dates, the venue totals carry no membership).
       The exchange scope's margin type also writes the MARKET-MEAN
       curve (2026-12-17, user-directed "add mean value of two
       exchanges' margin curve in every industry 2nd plot"):
       sub_type 1 exchange_mean at the storage code 'MEAN' — the
       arithmetic mean of the two venues' rz_balance totals on the
       dates BOTH publish, as its EMA6 + rank. A SUBSTRATE curve, no
       rule row, never plotted (the industry margin view's SECOND
       CHART reads the two venues' own curves instead) — its consumer
       is the continuous kernel's market-wide risk dim
       risk.margin.exchange_mean; it computes only when the run's
       exchange scope covers both venues.
  3. Compute per RULE — the curve grain IS the rule grain
     (2026-12-12, user-directed "under the Roof/Floor Gaps implement
     another sub type for slope, keep the current range position",
     then "the since extreme should have multiple days, e.g., 60d,
     120d, 252d, 2y, etc, should build as in diff sub type rules per
     day range"; 2026-12-13, "for Roof/Floor Gaps · range position,
     also split to 60d, 120d, 252d and 504d to map Roof/Floor Gaps ·
     slope"):
     the per-window RANGE-POSITION rules (RANGE_POSITION_STEPS — one
     RoofFloorGapStep subclass per config.POSITION_RULES day range:
     range_position_60d / range_position_120d / range_position_252d /
     range_position_504d) = the close's position inside the trailing
     roof/floor range of ITS OWN window in percent; the per-window
     SIGNED SLOPE gauges (SLOPE_STEPS — one RoofFloorSlopeStep
     subclass per config.SLOPE_RULES day range: slope_60d /
     slope_120d / slope_252d / slope_504d) = the pace off the ACTIVE
     extreme of ITS OWN window in percent per session (climbing off
     the floor in the upper half of the range, the negated fall off
     the roof below it) — the two families' windows mapping 1:1. Each
     sub type: the risk level + its own-history trailing percentile
     rank (756 / min 252, imported from valuation), NULL inside the
     warm-up head.
  4. Write:
     - ``--force``: DELETE the sec_type's rows of the risk rule (+ only
       the run's codes when narrowed), then chunked COPY.
     - default: missing (code, date) keys via NOT-EXISTS (skipped on
       first fill), then upsert on PK (code, sec_type, date, risk_type,
       risk_sub_type).
  5. EVALUATE the scope (RisksEvaluation): dated forecast runs ->
     analysis_signals.risk_performance at a month-end stride across
     1y / 2y / 3y / 5y on BOTH targets (0 curve = the rule's risk
     curve; 1 underlying = security's price movement curve, reused from
     ValuationSources), recording the side in force (high / low).
  6. Write the RULE layer (RisksRulesStep): GENERAL rule rows of
     analysis_signals.risk_rules (skipped on --code) + the reconcile
     purge of uncarried (sec_type, risk_type) general rows.
  7. Upsert analysis.analysis_identity (name='risks', skipped on
     --code).

SCOPE: nightly runs pass ``--codes important`` (the Valuation
precedent); a code outside the nightly scope is computed ON DEMAND by
the Signals Risks page's ad-hoc run button (POST /api/analysis/
run-analysis, module ``analysis_signals.risks``).

Sources: analysis.margin_industry_stats (analysis.margins' normalized
industry aggregates) and analysis.mov_ave_spreads_roof_and_floor_lines
(the ma-spread OHLC step — runs earlier in the analysis_daily chain).
Runs AFTER both in the analysis_daily chain."""
from __future__ import annotations

import time

# Runtime bootstrap — pre-check -> silence warnings -> cudf.pandas hook ->
# UTF-8 stdout. MUST run before the pandas-importing modules below.
from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

from _common.code_scope import CodeScope
from _common.data_analysis import DataAnalysis
from _common.db_commons import (
    analyze_tables_async,
    copy_frame_chunked_async,
    copy_or_upsert_split_async,
)
from _common.labels import RISK_SUB_TYPE_CODE, RISK_TYPE_CODE, SEC_TYPE_CODE
from _common.log_setup import setup_logging

from analysis._common.sanitize import sanitize_for_db_insert
from analysis.analysis_signals.risks import config
from analysis.analysis_signals.risks import incremental as incr
from analysis.analysis_signals.risks.evaluation import RisksEvaluation
from analysis.analysis_signals.risks.fetch import RiskSources
from analysis.analysis_signals.risks.rules import (
    RisksRules,
    RisksRulesStep,
    rules_of,
)
from analysis.analysis_signals.risks.steps.margin_risk import (
    MarginExchangeMeanStep,
    MarginRiskStep,
)
from analysis.analysis_signals.risks.steps.roof_floor_gap import (
    RANGE_POSITION_STEPS,
)
from analysis.analysis_signals.risks.steps.roof_floor_slope import (
    SLOPE_STEPS,
)
from analysis.analysis_signals.risks.steps.trend_monotone import (
    TrendMonotoneStep,
)

logger = setup_logging("risks")

_ANALYZE_ROWS = 100_000


class RisksAnalysis(DataAnalysis):
    """``python -m analysis.analysis_signals.risks`` — the Signals
    Risks page's substrate, rule rows and dated forecast runs."""

    title = ("ANALYZE RISKS — the risk curves substrate + rules "
             "+ evaluation (INDEX + ETF + STOCK + INDUSTRY + EXCHANGE)")
    component = "risks"
    sec_types = tuple(config.SEC_TYPES)

    #: the RULE registry — (risk_type label, risk_sub_type label) ->
    #: the substrate step. One entry per RULE the rules registry
    #: carries (the curve grain IS the rule grain, 2026-12-12: each
    #: sub type its own curve + own rows); a scope's computed rules
    #: are rules_of per type (the page's surfaced scope IS the
    #: computed scope). Every roof_floor_gap sub type reads the SAME
    #: fetch — the type's source is fetched once per sec_type; the
    #: per-window position / slope steps spread from the same
    #: config.POSITION_RULES / config.SLOPE_RULES tuples the rules
    #: registry builds their documents from, so the two registries
    #: cannot drift.
    STEP_BY_RULE: dict[tuple[str, str], type] = {
        ("margin", "balance"): MarginRiskStep,
        **{("roof_floor_gap", label): step
           for label, step in RANGE_POSITION_STEPS.items()},
        **{("roof_floor_gap", label): step
           for label, step in SLOPE_STEPS.items()},
        # the trend type's leg_monotone curve (2026-12-16) — the
        # trend_days ⋈ closes source, one rule
        ("trend", "leg_monotone"): TrendMonotoneStep,
    }

    def add_arguments(self, parser) -> None:
        self.add_force_arg(parser)
        self.add_sec_type_arg(parser, choices=tuple(config.SEC_TYPES))
        self.add_code_arg(parser)
        CodeScope.add_arg(parser)
        parser.add_argument(
            "--types", default=None,
            help="Narrow the run to specific risk TYPES — one "
                 "comma-separated label token of static.label_dim "
                 "'risk_type' (margin). Default = every type the "
                 "sec_type carries.",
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
        """--code as its STORED key: a bare 6-digit stock pick gets its
        exchange suffix inferred from the leading digit (000001 ->
        000001.SZ, 600000 -> 600000.SS); index / etf / industry stay
        verbatim."""
        code = self.args.code
        if (code and code.isdigit()
                and self.resolve_sec_types() == ("stock",)):
            from builds._commons.code_filter import normalize_code
            stored = normalize_code(code)
            if stored != code:
                logger.info("[risks] --code %s is the stored stock key %s.",
                            code, stored)
            return stored
        return code

    def _parsed_types(self) -> tuple[str, ...] | None:
        raw = self.args.types
        if raw is None:
            return None
        labels = tuple(dict.fromkeys(
            part.strip() for part in raw.split(",") if part.strip()))
        if not labels:
            self.parser.error("--types: empty type list")
        unknown = [t for t in labels if t not in RISK_TYPE_CODE]
        if unknown:
            self.parser.error(
                "--types: unknown risk type label(s) "
                f"{', '.join(unknown)} — expected any of "
                f"{', '.join(RISK_TYPE_CODE)}")
        return labels

    def header_fields(self) -> dict:
        scope = (f"single-code recompute {self.code}"
                 if self.code else self.scope.describe())
        return {
            "table": config.TABLE,
            "scope": scope,
            "types": (",".join(self.types) if self.types
                      else "all (every type the sec_type carries)"),
            "windows": f"risk {config.RISK_WINDOW}/{config.RISK_MIN_OBS}",
            "mode": ("FORCE (risk-type-scoped delete + full rebuild)"
                     if self.args.force
                     else "archive (no-op — the default plan already "
                          "diffs the source per key over FULL history)"
                     if self.args.archive
                     else "incremental (missing (code, date, risk_type) "
                          "keys only)"),
        }

    # -- the run -------------------------------------------------------------

    async def run(self) -> None:
        t0 = time.time()
        force = bool(self.args.force)
        sec_types = self.resolve_sec_types()
        # the RUN's narrowed flag (--code / --codes) — decides the force
        # purge's reach in BOTH stages (the substrate's _run_scope and
        # the evaluation's run_scope)
        narrowed = bool(self.code) or self.scope.is_narrowed
        sources = RiskSources(self.read_conn)
        evaluation = RisksEvaluation(self.conn, sources)
        wanted = (None if self.types is None else
                  frozenset(RISK_TYPE_CODE[t] for t in self.types))

        logger.info("=" * 78)
        logger.info("  RISKS  (%s mode)  sec_types=%s  types=%s",
                    "FORCE" if force else
                    "archive" if self.args.archive else "incremental",
                    ",".join(sec_types),
                    ",".join(self.types) if self.types else "all")
        logger.info("=" * 78)
        # --archive no-op reason (user-directed 2026-12-16, rule: tasks
        # where the comparison cannot decide anything): the DEFAULT
        # incremental plan already IS the archive comparison — per
        # (risk_type, risk_sub_type) rule, risk_missing_keys.sql
        # anti-joins the rule's OWN source (margin_industry_stats with
        # its stable-date admission, exchange_margin_summary, the
        # roof/floor lines at the rule's period) against
        # analysis_signals.risk over the FULL history, per-key exact
        # ("a never-built code lands its whole history ... an interior
        # hole is found like any other missing key"), then writes
        # exactly those keys via the upsert path; db-only rows are
        # never touched. The _common.archive_compare engine would
        # re-derive the same keys minus the admission predicates (its
        # DbSourceAdapter cannot express the premium join / the
        # member-change LAG) — same writes, more reads. The run
        # therefore proceeds as the plain incremental, which computes
        # exactly the missing keys the archive asks for.
        if self.args.archive:
            logger.info("[risks] --archive: no-op decision — the default "
                        "per-rule NOT-EXISTS plan already compares the "
                        "source vs the target over FULL history and "
                        "upserts exactly the missing keys; running the "
                        "same plan.")

        n_total = 0
        n_eval = 0
        for st in sec_types:
            codes = await self._codes(sources, st)
            n_total += await self._run_scope(sources, st, force, codes,
                                             wanted, narrowed)
            n_eval += await evaluation.run_scope(
                st, codes, force=force, types=self.types, narrowed=narrowed)

        n_rules = 0
        if not self.code:
            n_rules = await RisksRulesStep(self.conn).write()
            await self.upsert_identity(
                config.ANALYSIS_NAME, config.ANALYSIS_NAME,
                config.ANALYSIS_DESCRIPTION)
        logger.info("[done] %s row(s) written across %d sec_type(s) "
                    "+ %s dated forecast run row(s) + %d rule "
                    "row(s) (%.1fs).", f"{n_total:,}", len(sec_types),
                    f"{n_eval:,}", n_rules, time.time() - t0)

    async def _codes(self, sources: RiskSources, st: str) -> list[str]:
        if self.code:
            return [self.code]
        if st == "industry":
            # industry has no base-stats table and no importance ranks,
            # so every scope word but explicit codes reads as its own
            # data-defined (small) universe. The scope carries BOTH
            # types since 2026-12-12 (user-directed "update for industry
            # as well") — margin rides the normalized margin universe,
            # roof_floor_gap the ma-spread roof/floor one — so the run's
            # industry code list is the UNION; each type's own fetch +
            # missing-key probe narrows to its own carriers naturally
            # (a margin-only industry yields no gap keys, a
            # gap-only industry no margin rows).
            if self.scope.kind == "codes":
                return sorted(self.scope.codes)
            margin = await sources.fetch_industry_universe()
            gap = await sources.fetch_roof_floor_gap_industry_universe()
            return sorted(set(margin) | set(gap))
        if st == "exchange":
            # exchange has no base-stats universe either (2026-12-12,
            # user-directed "for analysis signals risk margin, only
            # industry and exchange are included, remove other
            # scopes") — the scope word reads as the margin table's
            # own data-defined venue universe; explicit codes pass
            # verbatim.
            if self.scope.kind == "codes":
                return sorted(self.scope.codes)
            return await sources.fetch_exchange_universe()
        return await self.scope.resolve(self.read_conn, st)

    async def _fetch_source(self, sources: RiskSources, label: str,
                            st: str, codes: list[str], window: int):
        """The RULE's SOURCE frame — per rule its own fetcher at its
        own period (margin: the margins analytics per sec_type, the
        window unused; each roof_floor_gap rule: the ma-spread
        roof/floor lines' closes at its OWN period — each
        range-position rule its config.POSITION_RULES day range, each
        slope rule its config.SLOPE_RULES day range)."""
        if label == "margin":
            return await sources.fetch_margin(st, codes)
        if label == "trend":
            return await sources.fetch_trend_monotone(st, codes)
        return await sources.fetch_roof_floor_gap(st, codes, window=window)

    async def _run_scope(self, sources: RiskSources, st: str,
                         force: bool, codes: list[str],
                         wanted: frozenset[int] | None,
                         narrowed: bool) -> int:
        sec_code = SEC_TYPE_CODE[st]
        tag = f"risks:{st}"
        if not codes:
            logger.info("[%s] empty scope — skipping.", tag)
            return 0

        n_total = 0
        for label in RisksRules.types_of(st):
            type_code = RISK_TYPE_CODE[label]
            type_tag = f"{tag}:{label}"
            if wanted is not None and type_code not in wanted:
                logger.info("[%s] not in --types — skipping.", type_tag)
                continue

            # the type's rules, each with its own step + source window +
            # write scope — the curve grain IS the rule grain
            # (2026-12-12); the position / slope day ranges each read
            # their own ma-spread period
            for rule in rules_of(label):
                sub_code = RISK_SUB_TYPE_CODE[rule.risk_sub_type]
                rule_tag = f"{type_tag}:{rule.risk_sub_type}"
                step = self.STEP_BY_RULE[(label, rule.risk_sub_type)]
                window = getattr(step, "source_window",
                                 config.GAP_WINDOW)

                if force:
                    n_del = await incr.purge(
                        self.conn, sec_code, type_code, sub_code, codes,
                        narrowed=narrowed)
                    logger.info("[%s] force: deleted %s row(s).", rule_tag,
                                f"{n_del:,}")
                else:
                    plan = await incr.missing_keys(
                        self.conn, sec_code, type_code, sub_code, codes,
                        source_window=window or config.GAP_WINDOW)
                    if plan.is_noop:
                        logger.info("[%s] every key present — nothing "
                                    "to do.", rule_tag)
                        continue
                    logger.info("[%s] %s.", rule_tag, plan.summary())

                source = await self._fetch_source(sources, label, st,
                                                  codes, window)
                logger.info("[%s] %s source row(s).", rule_tag,
                            f"{len(source):,}")
                if source.empty:
                    logger.info("[%s] no source rows — nothing to "
                                "compute.", rule_tag)
                    continue
                computed = step(config.RiskConfig(), source,
                                sec_code).build()
                logger.info("[%s] %s risk row(s).", rule_tag,
                            f"{len(computed):,}")
                if force:
                    n_total += await self._copy_rows(computed,
                                                     f"{rule_tag}:force")
                    continue
                rows = incr.mask(computed, plan)
                if rows.empty:
                    logger.info("[%s] the computed frame has none of the "
                                "missing keys — nothing to write.",
                                rule_tag)
                    continue
                n_total += await self._upsert_rows(rows, rule_tag)

            # the EXCHANGE scope's MARKET-MEAN margin curve (2026-12-17,
            # user-directed "add mean value of two exchanges' margin
            # curve in every industry 2nd plot"): a SUBSTRATE curve, no
            # rule row — the mean of the two venues' rz_balance totals
            # (sub_type 1 exchange_mean) at its own storage code 'MEAN'
            # (sec_type 6). It is the industry margin charts' reference
            # overlay — REVERTED the same day, the view's second chart reads
            # the two venues' own curves instead — its consumer is the
            # continuous kernel's market-wide risk dim
            # (risk.margin.exchange_mean). It derives from the SAME
            # venues' frame the balance rule fetches, so it rides the
            # margin type's iteration here, gated on the run's scope
            # covering both venues.
            if label == "margin" and st == "exchange":
                n_total += await self._run_margin_mean(
                    sources, type_code, force, codes, narrowed)
        return n_total

    async def _run_margin_mean(self, sources: RiskSources, type_code: int,
                               force: bool, codes: list[str],
                               narrowed: bool) -> int:
        """The market-mean margin curve's write — the mean of the two
        venues' balances at the storage code MEAN (sub_type 1
        exchange_mean); computes only when the run's scope covers BOTH
        venues (a mean is a two-venue reading — a ``--code SS`` recompute
        derives nothing, and never purges what it cannot rebuild)."""
        step = MarginExchangeMeanStep
        rule_tag = f"risks:exchange:margin:{step.sub_label}"
        if not set(step.storage_from_codes) <= set(codes):
            logger.info("[%s] the run's scope does not cover both venues "
                        "%s — skipping.", rule_tag,
                        "/".join(step.storage_from_codes))
            return 0
        mean_codes = [step.storage_code]
        sub_code = step.sub_type_code
        sec_code = SEC_TYPE_CODE["exchange"]
        if force:
            n_del = await incr.purge(self.conn, sec_code, type_code,
                                     sub_code, mean_codes, narrowed=narrowed)
            logger.info("[%s] force: deleted %s row(s).", rule_tag,
                        f"{n_del:,}")
        else:
            plan = await incr.missing_keys(
                self.conn, sec_code, type_code, sub_code, mean_codes,
                source_window=config.GAP_WINDOW)
            if plan.is_noop:
                logger.info("[%s] every key present — nothing to do.",
                            rule_tag)
                return 0
            logger.info("[%s] %s.", rule_tag, plan.summary())
        source = await sources.fetch_margin("exchange", codes)
        logger.info("[%s] %s venue source row(s).", rule_tag,
                    f"{len(source):,}")
        if source.empty:
            logger.info("[%s] no venue source rows — nothing to compute.",
                        rule_tag)
            return 0
        computed = step(config.RiskConfig(), source, sec_code).build()
        logger.info("[%s] %s risk row(s).", rule_tag, f"{len(computed):,}")
        if computed.empty:
            return 0
        if force:
            return await self._copy_rows(computed, f"{rule_tag}:force")
        rows = incr.mask(computed, plan)
        if rows.empty:
            logger.info("[%s] the computed frame has none of the missing "
                        "keys — nothing to write.", rule_tag)
            return 0
        return await self._upsert_rows(rows, rule_tag)

    # -- the writers ---------------------------------------------------------

    async def _copy_rows(self, computed, label: str) -> int:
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
        payload = sanitize_for_db_insert(
            rows, numeric_cols=["value", "pct_rank"], round_to=6,
            date_cols=["date"])
        n_copied, n_upserted = await copy_or_upsert_split_async(
            self.conn, config.TABLE, payload,
            key_columns=["code", "sec_type", "date", "risk_type",
                         "risk_sub_type"])
        n = n_copied + n_upserted
        via = ("COPY" if n_copied > 0 and n_upserted == 0 else
               f"COPY+upsert ({n_copied}+{n_upserted})"
               if n_copied > 0 else "upsert")
        logger.info("[%s] inserted %s row(s) via %s.", label, f"{n:,}", via)
        if n >= _ANALYZE_ROWS:
            await analyze_tables_async(self.conn, [config.TABLE])
        return n


if __name__ == "__main__":
    RisksAnalysis().execute()
