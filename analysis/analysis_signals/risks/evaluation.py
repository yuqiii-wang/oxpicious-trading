"""The risks FORECAST HISTORY (analysis.analysis_signals.risks.evaluation)
— the pipeline's last data stage: the DATED FORECAST RUNS of the rules
in analysis_signals.risk_performance.

Structural twin of analysis.analysis_signals.valuation.evaluation:
every run re-measures every month end of the PASSED scope on BOTH
targets (0 curve = the balance curve; 1 underlying = the security's
price movement curve, no benchmark — reused from ValuationSources) and
upserts in place; stored dates that are no longer month ends of their
curve are dropped. ``--force`` purges the scope's rows first."""
from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import date, datetime, timezone

from _common.db_commons import chunked_purge_async, copy_or_upsert_split_async
from _common.df_utils import sanitize_for_db_insert, to_py_dates
from _common.labels import (
    RISK_SUB_TYPE_CODE,
    RISK_TARGET_CODE,
    RISK_TYPE_CODE,
    SEC_TYPE_CODE,
)
from _common.log_setup import setup_logging
from _common.sql_views import render_sql_view

from analysis.analysis_signals.risks.fetch import RiskSources
from analysis.analysis_signals.risks.rules import (
    PERFORMANCE_TABLE,
    RiskRule,
    RisksRules,
    rule_of,
    rules_of,
)
from analysis.analysis_signals.risks.steps.forward_extremes import (
    COUNT_MEASURE_COLUMNS,
    MEASURE_COLUMNS,
    RisksForwardExtremesStep,
)

logger = setup_logging("risks")

#: The run table's primary key — the upsert's conflict target.
PERFORMANCE_PK = [
    "code", "sec_type", "risk_type", "risk_sub_type",
    "target", "horizon", "date",
]

#: The evaluation views' loader root (the stored-dates bookkeeping read).
_EVAL_VIEW_ROOT = "analysis/analysis_signals/risks/evaluation/"


def _epoch_day(epoch: object) -> date:
    return datetime.fromtimestamp(float(epoch), tz=timezone.utc).date()


def rule_params_of(rule: RiskRule, target_label: str) -> str:
    """The forecast definition in force, as the JSON text every run row
    of the rule carries (provenance of the measure) — per TARGET."""
    spec = rule.evaluation
    is_curve = target_label == "curve"
    return json.dumps(
        {"kind": spec.kind, "target": target_label,
         "benchmark": spec.benchmark if is_curve else None,
         "change_unit": (spec.change_unit if is_curve
                         else spec.underlying.change_unit),
         "stride": spec.stride,
         "horizons_rows": spec.horizons_rows, "zone_frac": spec.zone_frac,
         "min_rows": spec.min_rows,
         "leveraged_end": rule.reading.leveraged_end},
        ensure_ascii=False)


class RisksEvaluation:
    """Evaluates the run's PASSED scope and writes the dated forecast
    runs to analysis_signals.risk_performance."""

    def __init__(self, conn, sources: RiskSources) -> None:
        self._conn = conn
        self._sources = sources

    async def run_scope(self, sec_type: str, codes: Sequence[str] | None,
                        *, force: bool = False,
                        types: Sequence[str] | None = None,
                        narrowed: bool = False) -> int:
        """``narrowed`` — whether the RUN's scope was narrowed (--code /
        --codes): it decides the force purge's reach. It is NOT
        ``codes is not None`` — the pipeline always passes the resolved
        universe list, and a code the source universe DROPPED (e.g.
        CARBON, whose margin rows left margin_industry_stats with the
        2026-12-12 interpolation rebuild) must still lose its stale run
        rows on an un-narrowed force (the whole-scope delete), not
        survive behind a code-list-scoped one (2026-12-12 check-view
        finding)."""
        if codes is not None and len(codes) == 0:
            return 0
        sec_code = SEC_TYPE_CODE[sec_type]
        # The EXCHANGE scope has no UNDERLYING movement curve — a venue
        # has no price (2026-12-12, the margin type back on exchange):
        # pass None so the shared step forecasts the CURVE target only
        # (its documented None contract), never a phantom venue price.
        underlying = (
            None if sec_type == "exchange"
            else await self._sources.fetch_underlying_levels(
                sec_type, codes))
        n_under = 0 if underlying is None else len(underlying)
        logger.info("[risks:eval:%s] %s underlying movement row(s) "
                    "for the second target.", sec_type, f"{n_under:,}")
        n_total = 0
        for risk_type in RisksRules.types_of(sec_type):
            if types is not None and risk_type not in types:
                logger.info("[risks:eval:%s] %s not in --types — "
                            "skipping.", sec_type, risk_type)
                continue
            type_code = RISK_TYPE_CODE[risk_type]
            # the curve grain IS the rule grain (2026-12-12): every sub
            # type of the type evaluates on its own curve + own runs
            for sub_rule in rules_of(risk_type):
                sub_code = RISK_SUB_TYPE_CODE[sub_rule.risk_sub_type]
                rule = rule_of(risk_type, sub_rule.risk_sub_type)
                tag = (f"risks:eval:{sec_type}:{risk_type}:"
                       f"{rule.risk_sub_type}")
                if force:
                    n_del = await self._purge(sec_code, type_code,
                                              sub_code, codes, narrowed)
                    logger.info("[%s] force: deleted %s run row(s).",
                                tag, f"{n_del:,}")
                # READ-AFTER-WRITE: pass the WRITE connection, never
                # replica.
                frame = await self._sources.fetch_evaluation_levels(
                    sec_code, type_code, sub_code, codes, conn=self._conn)
                rows = RisksForwardExtremesStep(
                    rule, frame, sec_type_code=sec_code,
                    risk_type_code=type_code,
                    underlying=underlying).build()
                n_total += await self._write(rule, rows, tag)
                if not force:
                    await self._drop_stale_dates(
                        sec_code, type_code, sub_code,
                        [] if not narrowed else list(codes or []),
                        rows, tag)
        return n_total

    async def _drop_stale_dates(
            self, sec_type_code: int, type_code: int, sub_type_code: int,
            codes: Sequence[str] | None, rows, tag: str) -> int:
        """``codes`` — [] (or None) reads the WHOLE (sec_type, rule)
        scope's stored dates (the view's empty-array contract): the
        un-narrowed run re-measures every series, so a code the source
        universe dropped loses its stale run dates here too. ``rows`` —
        the run's measured month ends, the current (code, date) set the
        stored dates are pruned against."""
        rendered = render_sql_view(
            _EVAL_VIEW_ROOT + "stored_dates",
            codes=list(codes or []),
            sec_type=sec_type_code, risk_type=type_code,
            risk_sub_type=sub_type_code)
        stored = await self._conn.fetch(rendered.sql, *rendered.params)
        if not stored:
            return 0
        current: set[tuple[str, date]] = set()
        if not rows.empty:
            measured = to_py_dates(rows[["code", "date"]], ["date"])
            current = set(zip(measured["code"].tolist(),
                              measured["date"].tolist(), strict=True))
        stale: dict[str, list[date]] = {}
        for r in stored:
            key = (r["code"], _epoch_day(r["date_epoch"]))
            if key not in current:
                stale.setdefault(key[0], []).append(key[1])
        n = 0
        for code, days in stale.items():
            n += await chunked_purge_async(
                self._conn, PERFORMANCE_TABLE,
                where_sql="sec_type = $1 AND risk_type = $2 "
                          "AND risk_sub_type = $3 "
                          "AND code = $4 AND date = ANY($5::date[])",
                params=(sec_type_code, type_code, sub_type_code,
                        code, days))
        if n:
            logger.info("[%s] %d run row(s) at %d date(s) that are no "
                        "longer month ends of their curve were dropped.",
                        tag, n, sum(len(v) for v in stale.values()))
        return n

    async def _purge(self, sec_type_code: int, type_code: int,
                     sub_type_code: int,
                     codes: Sequence[str] | None, narrowed: bool) -> int:
        if narrowed:
            return await chunked_purge_async(
                self._conn, PERFORMANCE_TABLE,
                where_sql="sec_type = $1 AND risk_type = $2 "
                          "AND risk_sub_type = $3 "
                          "AND code = ANY($4::text[])",
                params=(sec_type_code, type_code, sub_type_code,
                        list(codes or [])))
        return await chunked_purge_async(
            self._conn, PERFORMANCE_TABLE,
            where_sql="sec_type = $1 AND risk_type = $2 "
                      "AND risk_sub_type = $3",
            params=(sec_type_code, type_code, sub_type_code))

    async def _write(self, rule: RiskRule, rows, tag: str) -> int:
        if rows.empty:
            logger.info("[%s] no completed month on any code — no run.",
                        tag)
            return 0
        payload = sanitize_for_db_insert(
            rows, numeric_cols=list(MEASURE_COLUMNS), round_to=6,
            date_cols=["date"])
        params_by_target = {
            int(code): rule_params_of(rule, label)
            for label, code in RISK_TARGET_CODE.items()
        }
        for row in payload:
            row["rule_params"] = params_by_target[int(row["target"])]
            for c in COUNT_MEASURE_COLUMNS:
                v = row[c]
                row[c] = None if v is None else int(v)
        n_copied, n_upserted = await copy_or_upsert_split_async(
            self._conn, PERFORMANCE_TABLE, payload,
            key_columns=PERFORMANCE_PK, date_column="date")
        n = n_copied + n_upserted
        via = ("COPY" if n_copied > 0 and n_upserted == 0 else
               f"COPY+upsert ({n_copied}+{n_upserted})"
               if n_copied > 0 else "upsert")
        logger.info("[%s] %s dated forecast run row(s) across %d code(s) "
                    "-> %s via %s (targets %s; horizons %s; a forecast "
                    "starts at %d rows after its date).",
                    tag, f"{n:,}", int(rows["code"].nunique()),
                    PERFORMANCE_TABLE, via,
                    "+".join(RISK_TARGET_CODE),
                    "/".join(rule.evaluation.horizons_rows),
                    rule.evaluation.min_rows)
        return n
