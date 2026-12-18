"""Entry point for analysis.analysis_signals.custom.

Run via ``python -m analysis.analysis_signals.custom``.

The CUSTOM rules tier (2026-12-10, user-directed; CELL MIGRATION
2026-12-11 — user-directed "migrate to Sub signal Action Valid trend
regime Bar Evidence Entry aligned to short term movs", then "in
simple, no trend, just all"): a lightweight signal family with its OWN
table pair (analysis_signals.custom_rules + custom_signals, modelled
on the signal tier's signal_rules + history_signals) and its own page
(/analysis/signals/custom). FIRED AS DEFINED — no measured gate or
pooled verdict suppresses a fire or a row; the rules rows carry the
Short-Term Movs rules panel's grammar with BOTH context axes stamped
the CONSTANT POOLED 4 'all' (trend + regime — the sparse-population
convention; one row per code x sub type x action; the fires' own trend
rides the events only) and is_valid restates the signal tier's side
bar informationally. The evidence is informational. NOT a
SIGNAL_FAMILY_ENTRIES entry: the shared signal_rules / history_signals
write path is untouched.

THE CONFIDENCE TIERS + THE TRIGGER ADJUSTMENTS (2026-12-12, user-
directed "design confidence adjustment in regard to the rules ... the
strength of curvature changes can boost/decrease signal confidence, ...
should populate quite some num of signals not less than 20% of the
current rules"; RE-BASED 2026-12-13, user-directed "the signal
confidence scores are too low, if there is a trigger, should be at
least be greater than 1.0%" -> the MFE20 basis on every tier): every
fire's ``confidence`` is the MEASURED MFE20 (bp — the tier's mean max
favorable excursion within 20 traded rows, the move the setup
typically offers) of its strength TIER (config.CONF_BP; engine's
module docstring carries the study + the ladders — every tier reads
192..1,158bp so every trigger sits above the 1.0% bar by
measurement): the ema6_slope_deacceleration BUY = the 5-day EMA6 drop
band x the turn's strength (the FRACTIONAL TURN), its SELL = ordered
established < partial turn < young full < steep-spike full ladder,
the two gap rules = the stretch length. The SIGNED forward-blend edge
(the measured record — re-measured on the rule study's populations
2026-12-13; negative on the measured-out fade tiers) rides each
tier's ``edge_bp`` on the rule rows (config.CONF_EDGE_BP). Two
TRIGGER ADJUSTMENTS on the deacceleration rule only (the BUY needs a
5-day EMA6 move <= -2%; the SELL skips the rollover of a >= 4%
extended rally unless the climb is a vertical spike) — they kept
37..50% of the BUY and 65..79% of the SELL fires (the gap rules kept
100% until the rule study below): all far above the 20% floor.

THE 2026-12-13 RULE STUDY (user-directed "in analysis signals custom,
there are many signals not evidently good ... study improvements such as
for curvature, ok to add 1 skip day as tolerance, or there is observed
large close to close drop/rise ... keep roughly the same num of signals
within 20% signal count changes"): the three rules' triggers were
re-measured on the current σ definition (2.42M rows over the nightly
scopes) and each side now carries the conditions that measured better
beyond its sec_type's drift — the ema6_slope_deacceleration SELL's
1-skip tolerant stretch + close-to-close bar, its BUY's day-before turn
(over an unbroken stretch) + 10-day drop floor + close-position bar,
and the two gap rules' trigger-day conditions (the first quiet/narrow
day decides). Every rule side and every scope stays inside the +/-20%
count band (the engine's module docstring + config carry the measured
table).

Pipeline (default: incremental — the computation is deterministic from
each code's full history, so every run computes the whole scope and
writes only what changed; ``--force``: scope purge + full rebuild;
``--archive`` 2026-12-16, user-directed — the archive repair mode
(_common.archive_compare): the tier's source-of-record
(stats.{sec_type}_basic_stats, the OHLCV grid's keys) is compared
against analysis_signals.custom_signals over the FULL history, the
fired events are filtered to the plan's (code, date) keys and written
through the normal split write's upsert leg — never a purge
(the --force/--code wipe+COPY branch is bypassed), a no-op plan skips
the scope, db-only rows are reported by the plan only):

Per sec_type (index / etf / stock, in this order):
  1. Resolve the PASSED code scope (_common.code_scope.CodeScope — no
     --codes = the sec_type's full base-stats universe; ``--codes
     important`` = the curated importance_rank <= 1 codes, the NIGHTLY
     stock scope; ``--codes test`` = the 10 named test indices).
  2. Fetch the input frame (open / high / low / close / trading_amount
     per (code, date), FULL
     history, the mov_ave_spread price convention — ETF reads the
     ADJUSTED pair so the gap never mixes price spaces; the
     OHLC-estimated rows excluded) and attach the trend
     classification (engine, whole-frame — the rule cells' axis).
  3. Compute the rules (engine — open_close_gap's stretch walk-back
     and the ema6 rules' positional gathers are the sanctioned
     host-numpy boundaries): the fired events (each with its fire-day
     trend as context) + the per-(code, action) pooled informational
     evidence, per rule. THE NO-ACTION RULES (no_jump 2026-12-13,
     user-directed "no action of sell nor buy if close to close has a
     large gap"; the one-sided rules the same day, user-directed "study
     and add history 5d or more day ema ... and ohlc and close to close
     gap as prior knowledge to make no action decision ... increase
     more actions ... implement as sub signal rules"): every jump day
     (the close-to-close gap beyond NO_JUMP_BAR in σ units of the
     tier's trailing 2Y std — the bar the 2-year audit set) is a
     NO-ACTION day; the PRIOR KNOWLEDGE on it (the earlier days' EMA6
     move, the day's turnover vs its own normal, the ETF breadth)
     decides the side — no_climax_buy / no_breakout_sell /
     no_capitulation_sell / no_lone_jump_buy fire their ONE declined
     side where it measured a loss, no_jump fires BOTH sides on the
     direction-neutral remainder, no_panic_sell is the usual rule
     beyond the jump day (an ETF non-jump day far below its EMA6); all
     at a fixed NEGATIVE confidence (NO BUY / NO SELL). A NARROWED etf
     run fetches the universe frame beside its own for the breadth
     reading (``_breadth_frame``), so a code recomputed on demand is
     exact.
  4. Write:
     - custom_rules: the run's scope wiped + re-inserted (current-state
       rule rows, one per in-scope code x action, BOTH context axes
       stamped the constant pooled 4; rule_params carrying the
       constant definition + the evidence + the informational gate
       digest).
     - custom_signals: ``--force`` purges the scope then COPY; the
       single-security recompute (``--code``) does the same for its own
       code's rows; the default incremental run copy-or-upsert-splits
       past the table's max(date) (idempotent re-emission — past events
       never change). A DEFINITION change (a trigger adjustment, a tier
       ladder) therefore needs ONE ``--force`` per nightly scope: the
       split write never revisits pre-change rows (old fires / old
       confidences would linger); a code recomputed on demand is exact
       by construction.
  5. ANALYZE the written tables (past the write threshold); upsert
     analysis.analysis_identity (name='custom'), skipped on a --code
     recompute.

SCOPE: the nightly runs index (all) + stock (important) + etf (all) —
the analysis_daily steps 25/26/27 (the signals module's 10/19/23
scopes). A code outside the nightly scope is computed ON DEMAND by the
Custom page's ad-hoc run button (POST /api/analysis/run-analysis,
module analysis_signals.custom, ``--sec-type <st> --code <code>``). The
page's nav picks a stock by its BARE 6-digit code; the run reads
``--code`` as its STORED key (the exchange suffix inferred from the
leading digit — 000001 -> 000001.SZ), every other key verbatim.

Sources: stats.{index,etf,stock}_basic_stats (+ stats.etf_adjustment on
etf — the adjusted open/close pair). Runs AFTER the daily builds in the
analysis_daily chain (the bars are its only input).
"""
from __future__ import annotations

import time

# Runtime bootstrap — pre-check → silence warnings → cudf.pandas hook →
# UTF-8 stdout. MUST run before the pandas-importing modules below.
from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

import numpy as np
import pandas as pd

from _common.code_scope import CodeScope
from _common.data_analysis import DataAnalysis
from _common.df_utils import host_unique
from _common.db_commons import (
    analyze_tables_async,
    chunked_purge_async,
    copy_frame_chunked_async,
    copy_or_upsert_split_async,
)
from _common.labels import SEC_TYPE_CODE
from _common.log_setup import setup_logging

from analysis._common.sanitize import sanitize_for_db_insert
from analysis.analysis_signals.custom import config
from analysis.analysis_signals.custom.engine import (
    ConflictState,
    Ema6SlopeDeaccelerationRule,
    Ema6SlopeGapRule,
    OpenCloseGapRule,
    no_action_rules,
)
from analysis.analysis_signals.custom.fetch import (
    fetch_custom_inputs,
    fetch_regular_fires,
)
from analysis.analysis_signals.custom.rules import CustomRulesStep

logger = setup_logging("custom")

_ANALYZE_ROWS = 100_000  # re-ANALYZE a table after a write this big

# --archive (user-directed 2026-12-16): the tier's source-of-record per
# sec_type — the base stats table the fetch reads its (code, date)
# OHLCV grid from (the ETF ADJUSTED pair rides stats.etf_adjustment
# JOINed on the same keys; at the comparison's key grain the base
# table IS the grid).
_ARCHIVE_SOURCE_TABLE = {
    "index": "stats.index_basic_stats",
    "etf": "stats.etf_basic_stats",
    "stock": "stats.stock_basic_stats",
}

_SIGNALS_PK = ["code", "sec_type", "signal_type", "signal_sub_type",
               "date", "action"]
_SIGNALS_NUMERIC = ["signal", "signal_reference", "side_share"]
_SIGNALS_DATE_COLS = ["date", "cutoff_date"]


class CustomAnalysis(DataAnalysis):
    """``python -m analysis.analysis_signals.custom`` — the CUSTOM rules
    tier: the rules' fired events + rule rows over its OWN table pair.

    The connection is owned by the DataAnalysis amain() template
    (self.conn writes + plan reads; self.read_conn the fetches).
    """

    title = ("ANALYZE CUSTOM — the custom rules tier "
             "(open close gap + ema6 slope gap + ema6 slope "
             "deacceleration + no jump; INDEX + ETF + STOCK)")
    component = "custom"
    sec_types = tuple(config.SEC_TYPES)

    def add_arguments(self, parser) -> None:
        self.add_force_arg(parser)
        self.add_sec_type_arg(parser, choices=tuple(config.SEC_TYPES))
        self.add_code_arg(parser)
        CodeScope.add_arg(parser)
        # --archive validated centrally (DataPipeline.parse_argv) —
        # exclusive with --force (user-directed 2026-12-16)
        self.add_archive_arg(parser)

    def apply_args(self) -> None:
        self.scope = CodeScope.parse(self.args.codes)
        if self.args.code and self.scope.is_narrowed:
            self.parser.error("--code and --codes are mutually exclusive: "
                              "--code is the single-security recompute, "
                              "--codes the run scope")
        if getattr(self.args, "archive", False) and self.args.code:
            # The single-code mode is the exact rebuild (wipe + COPY);
            # archive's plan-key upsert would silently downgrade it —
            # the same contract the other --code tasks enforce (exit 2).
            self.parser.error("--code and --archive are mutually "
                              "exclusive: --code is the exact "
                              "single-security rebuild")
        self.code = self._stored_code()

    def _stored_code(self) -> str | None:
        """--code as its STORED key (the page's ad-hoc run passes the
        nav's pick verbatim): a stock is picked by its BARE 6-digit code
        while the tables key it WITH its exchange suffix — the suffix is
        inferred from the leading digit (builds' normalize_code: 000001
        → 000001.SZ, 600000 → 600000.SS). Every other --code is
        verbatim (index / etf codes are bare)."""
        code = self.args.code
        if (code and code.isdigit()
                and self.resolve_sec_types() == ("stock",)):
            from builds._commons.code_filter import normalize_code
            stored = normalize_code(code)
            if stored != code:
                logger.info("[custom] --code %s is the stored stock key "
                            "%s.", code, stored)
            return stored
        return code

    def header_fields(self) -> dict:
        scope = (f"single-code recompute {self.code}"
                 if self.code else self.scope.describe())
        return {
            "tables": f"{config.TABLE_RULES} + {config.TABLE_SIGNALS}",
            "scope": scope,
            "rule": (
                f"open_close_gap bar {config.GAP_BAR}σ "
                f"(window {config.GAP_STD_WINDOW}/"
                f"{config.GAP_STD_MIN_PERIODS}), stretch "
                f">={config.STRETCH_MIN_DAYS}d "
                f">={config.STRETCH_MAJORITY:.0%} "
                f"(cap {config.STRETCH_MAX_DAYS}d); ema6_slope_gap bar "
                f"{config.EMA6_GAP_BAR}σ, EMA{config.EMA6_SPAN}-slope "
                f"stretch >={config.EMA6_SLOPE_STRETCH_DAYS}d (EMA6 "
                "READ from stats.*_tech_stats); both gap rules' first "
                "quiet/narrow day decides the trigger-day condition "
                f"(buys: close below {config.TRIG_CLOSE_POS_MAX:.0%} "
                "of the range; sells: turnover under "
                f"{config.TRIG_TURNOVER_MAX:g}x its "
                f"{config.TURNOVER_MEAN_WINDOW}-row mean); "
                "ema6_slope_deacceleration the big-gap day "
                f"(gap > {config.EMA6_DEACC_GAP_BAR}σ) after the "
                f">={config.EMA6_DEACC_AVG_STRETCH_DAYS}d above/below-"
                f"average-EMA6-slope stretch (slope vs its trailing "
                f"{config.EMA6_DEACC_AVG_WINDOW}-row average, shifted "
                f"1; {config.EMA6_DEACC_SKIP_DAYS} skip day tolerated) "
                "on a real deacceleration (the day's curvature — "
                "the slope's one-row change — turned against the "
                "stretch beyond a "
                f"{config.EMA6_DEACC_MIN_CURV_PCT}% of close noise "
                "floor: SELL the above-average climb's rollover, BUY "
                "the below-average decline's deacceleration; "
                "accelerating / almost-unchanged never fires; BUY when "
                "the turn is on the trigger day, or on the day before "
                "over an unbroken stretch, only after a 5-day EMA6 "
                f"move <= -{config.DEACC_BUY_DROP_MIN_PCT:g}% and a "
                f"10-day move <= -{config.DEACC_BUY_DROP10_MIN_PCT:g}% "
                f"with the close under "
                f"{config.DEACC_BUY_CLOSE_POS_MAX:.0%} of the range; "
                "SELL only when the day also moves > "
                f"{config.EMA6_DEACC_SELL_CC_BAR:g}σ close-to-close, "
                "not on a "
                f">= {config.DEACC_SELL_EXT_BAR_PCT:g}% extended rally "
                f"unless the climb is a {config.DEACC_SPIKE_SLOPE_Z:g}σ "
                "spike); confidence = the fire's strength tier's "
                "measured MFE20 (bp, config.CONF_BP — every tier "
                "> 1.0%; the signed blend edge rides CONF_EDGE_BP); "
                "no jump: the day's close-to-close gap > "
                f"{config.NO_JUMP_BAR}σ (the CLOSE gauge alone, fires "
                "BEYOND it) = the NO-ACTION jump day; the prior "
                "knowledge on it decides the side — the earlier days' "
                f"EMA6 move over {config.NA_PRIOR_DAYS} rows, the day's "
                f"turnover vs its prior {config.NA_TURNOVER_WINDOW}-row "
                "mean, the ETF breadth — no_climax_buy (index up jump "
                f">= {config.NA_CLIMAX_TURNOVER_X:g}x), no_breakout_sell "
                "(the up jump that continues), no_capitulation_sell (the "
                f"down jump that reverts: < {config.NA_LIGHT_TURNOVER_X:g}x "
                f"or EMA6 <= {config.NA_PRIOR_FALL_PCT:g}%/5d), "
                "no_lone_jump_buy (an ETF jump under "
                f"{config.NA_LONE_SHARE_MAX:.0%} of the universe), "
                "no_panic_sell (an ETF non-jump day "
                f"{-config.NA_PANIC_BELOW_EMA_PCT:g}% below EMA6), each "
                f"at the fixed {config.NO_JUMP_CONF_BP}bp on its one "
                "side; no_jump = the direction-neutral remainder, both "
                "sides; "
                "trend + regime pooled 4"),
            "mode": ("FORCE (scope purge + full rebuild)"
                     if self.args.force
                     else "archive (source-vs-DB comparison, upsert only)"
                     if self.args.archive
                     else "incremental (full compute, split write past "
                          "max(date))"),
    }

    # -- the run -------------------------------------------------------------

    async def run(self) -> None:
        t0 = time.time()
        force = bool(self.args.force)
        sec_types = self.resolve_sec_types()

        logger.info("=" * 78)
        logger.info("  CUSTOM  (%s mode)  sec_types=%s",
                    "FORCE" if force else
                    "archive" if self.args.archive else "incremental",
                    ",".join(sec_types))
        logger.info("=" * 78)

        n_signals = 0
        n_rules = 0
        for st in sec_types:
            sec_code = SEC_TYPE_CODE[st]
            codes = ([self.code] if self.code
                     else await self.scope.resolve(self.read_conn, st))
            n_s, n_r = await self._run_scope(st, sec_code, codes, force)
            n_signals += n_s
            n_rules += n_r

        if not self.code:
            await self.upsert_identity(
                config.ANALYSIS_NAME, config.ANALYSIS_NAME,
                config.ANALYSIS_DESCRIPTION)
        logger.info("[done] %s signal row(s) + %s rule row(s) across "
                    "%d sec_type(s) (%.1fs).", f"{n_signals:,}",
                    f"{n_rules:,}", len(sec_types), time.time() - t0)

    async def _run_scope(self, st: str, sec_code: int, codes: list[str],
                         force: bool) -> tuple[int, int]:
        tag = f"custom:{st}"
        if not codes:
            logger.info("[%s] empty scope — skipping.", tag)
            return 0, 0
        narrowed = bool(self.code) or self.scope.is_narrowed

        # ---- the --archive plan (user-directed 2026-12-16) -------------
        # The tier's source-of-record (the base stats table the fetch
        # reads its OHLCV grid from) vs analysis_signals.custom_signals
        # over the FULL history, scoped to the run's codes. A no-op
        # plan skips the scope; otherwise the fired events are filtered
        # to the plan's (code, date) keys and written through the
        # NORMAL split write — the upsert leg carries the old missing
        # keys, and the --force / --code wipe+COPY branch is BYPASSED
        # (an archive run never purges; db-only rows are reported by
        # the plan, never deleted). Key-grain caveat, stated:
        # custom_signals holds the FIRED events, not every processed
        # bar, so at (date, code) grain the plan over-repairs toward
        # every code with source rows — the recompute is the tier's
        # whole-scope deterministic replay either way (idempotent
        # upserts; the current-state custom_rules rewrite below stays
        # the tier's standing every-run write contract).
        comparison = None
        if self.args.archive:
            from _common.archive_compare import (
                ArchiveComparison,
                DbSourceAdapter,
            )
            logger.info("[%s] [archive] comparing %s vs %s over the "
                        "FULL history...", tag, _ARCHIVE_SOURCE_TABLE[st],
                        config.TABLE_SIGNALS)
            comparison = ArchiveComparison(
                source=DbSourceAdapter(
                    _ARCHIVE_SOURCE_TABLE[st], ("date", "code"),
                    read_conn=self.read_conn),
                target_table=config.TABLE_SIGNALS,
                conn=self.conn,
                scope_values=codes,
                logger=logger,
            )
            plan = await comparison.run()
            if plan.is_noop:
                logger.info("[%s] -> archive plan is a no-op; scope "
                            "skipped.", tag)
                return 0, 0

        # ---- fetch + compute the whole frame ---------------------------
        frame = await fetch_custom_inputs(self.read_conn, st, codes)
        if frame.empty:
            logger.info("[%s] no source rows — nothing to compute.", tag)
            return 0, 0
        logger.info("[%s] %s source row(s) over %s code(s).", tag,
                    f"{len(frame):,}",
                    f"{frame['code'].nunique():,}")
        # THE CONFLICT RULES' ORDER (2026-12-16): the three POSITIVE
        # rules compute first — their event frames are the conflict
        # state's first input (the marks ride the run's OWN fires);
        # the second input is the scope's regular-family fires
        # (analysis_signals.history_signals, fetched here — the tier's
        # daily step runs after analysis_signals, so same-day current).
        conflict_state = ConflictState(sec_code)
        positive_rules = (OpenCloseGapRule(sec_code),
                          Ema6SlopeGapRule(sec_code),
                          Ema6SlopeDeaccelerationRule(sec_code))
        rules = positive_rules + no_action_rules(
            sec_code,
            breadth_frame=await self._breadth_frame(st, narrowed),
            conflict_state=conflict_state)
        events_by_rule: list[pd.DataFrame] = []
        evidence_by_rule: dict[int, dict] = {}
        for rule in rules:
            rule_events, rule_evidence = rule.compute(frame)
            evidence_by_rule[rule.sub_type_code] = rule_evidence
            events_by_rule.append(rule_events)
            logger.info("[%s] %s: %s fired signal row(s).", tag,
                        rule.rule_entry, f"{len(rule_events):,}")
            if rule is positive_rules[-1]:
                # the positive fires are complete — ALL THREE frames are
                # in events_by_rule now (the append above) — feed the
                # conflict state before its rules compute (REAL concat:
                # the events frames are real-pandas ctor exits)
                real_pd = getattr(pd, "_fsproxy_slow", pd)
                fired_frames = [e for e in events_by_rule if len(e)]
                positive_events = (real_pd.concat(fired_frames,
                                                  ignore_index=True)
                                   if fired_frames else None)
                conflict_state.set_inputs(
                    positive_events,
                    await fetch_regular_fires(self.read_conn, st, codes))
        real_pd = getattr(pd, "_fsproxy_slow", pd)
        events = (real_pd.concat(events_by_rule, ignore_index=True)
                  if len(events_by_rule) > 1 else events_by_rule[0])
        logger.info("[%s] %s fired signal row(s) total.", tag,
                    f"{len(events):,}")
        if comparison is not None:
            # --archive: keep only the fired rows on the plan's
            # recompute keys (missing ∪ divergent; mixed datetime64
            # units across the merge are the re-validated-correct
            # cudf path)
            events = comparison.filter_recompute(events)
            logger.info("[%s] archive filter: %s fired row(s) on the "
                        "plan's keys.", tag, f"{len(events):,}")
            if events.empty:
                logger.info("[%s] no fired row on the plan's keys — "
                            "nothing to write.", tag)
                return 0, 0

        # ---- custom_rules: the run's scope wiped + re-inserted ---------
        rules_frame = CustomRulesStep(list(rules)).build(
            self._frame_codes(frame), sec_code, evidence_by_rule)
        await self._wipe_scope(config.TABLE_RULES, sec_code, codes,
                               narrowed, tag)
        n_rules = await copy_frame_chunked_async(
            self.conn, config.TABLE_RULES, rules_frame,
            columns=list(config.RULES_OUT_COLUMNS),
            numeric_cols=[], date_cols=[],
            partition_key="code",
            label=f"{tag}:rules")
        logger.info("[%s] inserted %s rule row(s) via COPY.", tag,
                    f"{n_rules:,}")

        # ---- custom_signals: force purge + COPY / split write ----------
        # A DEFINITION change makes past events mutable (a fire can
        # drop, its tier / confidence change) while the split write only
        # adds/updates rows past the table's max(date) — so a scope
        # rebuild (--force) AND the single-security recompute (--code:
        # its own code's rows, the narrowed wipe) write the EXACT
        # result: wipe, then COPY.
        # archive mode never takes the wipe+COPY branch (an archive run
        # never purges — the split write's upsert leg carries the
        # plan's old missing keys; user-directed 2026-12-16)
        if (force or self.code) and comparison is None:
            await self._wipe_scope(config.TABLE_SIGNALS, sec_code, codes,
                                   narrowed, tag)
            n_signals = await copy_frame_chunked_async(
                self.conn, config.TABLE_SIGNALS, events,
                columns=list(config.SIGNALS_OUT_COLUMNS),
                numeric_cols=_SIGNALS_NUMERIC, round_to=6,
                date_cols=_SIGNALS_DATE_COLS,
                partition_key="code",
                label=f"{tag}:{'force' if force else 'recompute'}")
            logger.info("[%s] inserted %s signal row(s) via COPY.", tag,
                        f"{n_signals:,}")
        else:
            payload = sanitize_for_db_insert(
                events, numeric_cols=_SIGNALS_NUMERIC, round_to=6,
                date_cols=_SIGNALS_DATE_COLS)
            n_signals = await self._split_write(payload, tag)
        for table, n in ((config.TABLE_RULES, n_rules),
                         (config.TABLE_SIGNALS, n_signals)):
            if n >= _ANALYZE_ROWS:
                await analyze_tables_async(self.conn, [table])
        return n_signals, n_rules

    def _frame_codes(self, frame) -> list[str]:
        """The codes the fetched frame actually carries (a scope code
        with no source rows gets no rule row — 'no source data' is the
        page's story)."""
        return sorted(host_unique(frame["code"]))

    async def _breadth_frame(self, st: str, narrowed: bool):
        """The etf UNIVERSE frame a NARROWED etf run needs for the
        no-action rules' BREADTH reading (the share of the universe's
        ETFs jumping the same way that date — a lone / joined jump): the
        run's own frame carries too few codes there, so the universe is
        fetched beside it and the recomputed code's rows stay EXACT by
        construction (the single-security recompute's contract). None
        everywhere else: a full-universe run reads the breadth off its
        own frame, index / stock have no breadth rule."""
        if st != "etf" or not narrowed:
            return None
        universe = await CodeScope.parse(None).resolve(self.read_conn, st)
        frame = await fetch_custom_inputs(self.read_conn, st, universe)
        logger.info("[custom:%s] breadth frame: %s universe row(s) over "
                    "%s code(s).", st, f"{len(frame):,}",
                    f"{frame['code'].nunique():,}")
        return frame

    async def _wipe_scope(self, table: str, sec_code: int,
                          codes: list[str], narrowed: bool,
                          tag: str) -> None:
        """Delete the run's write scope: a FULL-universe run wipes the
        whole (sec_type, signal_type 20) slice — a code that left the
        universe must not linger (the orphan-row lesson); a narrowed
        run wipes only its codes."""
        if narrowed:
            where = ("sec_type = $1 AND signal_type = $2 "
                     "AND code = ANY($3)")
            params: tuple = (sec_code, config.SIGNAL_TYPE_CUSTOM, codes)
        else:
            where = "sec_type = $1 AND signal_type = $2"
            params = (sec_code, config.SIGNAL_TYPE_CUSTOM)
        n_del = await chunked_purge_async(
            self.conn, table, where_sql=where, params=params,
            key_column="code")
        logger.info("[%s] wiped %s row(s) from %s.", tag, f"{n_del:,}",
                    table)

    async def _split_write(self, payload: list[dict], tag: str) -> int:
        """Incremental signal write: copy-or-upsert split past the
        table's max(date) (idempotent re-emission — past events never
        change; only the new tail COPYs)."""
        n_copied, n_upserted = await copy_or_upsert_split_async(
            self.conn, config.TABLE_SIGNALS, payload,
            key_columns=_SIGNALS_PK, date_column="date")
        n = n_copied + n_upserted
        via = "COPY" if n_copied > 0 and n_upserted == 0 else \
            f"COPY+upsert ({n_copied}+{n_upserted})" if n_copied > 0 else \
            "upsert"
        logger.info("[%s] inserted %s signal row(s) via %s.", tag,
                    f"{n:,}", via)
        return n


if __name__ == "__main__":
    CustomAnalysis().execute()
