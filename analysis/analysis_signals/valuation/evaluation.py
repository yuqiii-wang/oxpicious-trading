"""The valuation FORECAST HISTORY (analysis.analysis_signals.valuation.evaluation) — the
pipeline's last data stage: the DATED FORECAST RUNS of the rules in
analysis_signals.valuation_performance.

User-directed 2026-12-07 ("the run history per date should have forecast
to future 1,2,3,5y"; "remove legacy lookback implementation, the history
run is for on a history date to do forecast"; "ok to set empty if less
than one month"), on 2026-12-06 ("for evaluation, let do 1y, 2y, 3y, 5y
forecast the highs and lows"; "just evaluate the curve highs/lows even if it
is based on benchmark offset, rather than src underlying movement curves";
"for performance history, by default show the latest date run, do
evaluation with a stride of month end") and 2026-12-07 ("add another
dim for underlying curve not pe no benchmark the curve 1,2,3,5 year highs
and lows", then "the run history per date should have forecast to future
1,2,3,5y", "remove legacy lookback implementation, the history run is for
on a history date to do forecast" and "ok to set empty if less than one
month"): THE RUN HISTORY IS A FORECAST MADE ON A HISTORY DATE — a run
stands on each MONTH END of the rule's own curve and states, per TARGET
(the rule's OWN CURVE; the security's UNDERLYING movement curve with no
benchmark — the raw close level or the source daily-change chain on
equity, the series' raw yield on debt) and horizon, the HIGH / LOW the
target curve reaches over the next horizon rows after that date — plus
each extreme's FIRST-ARRIVAL OFFSET (fwd_high_rows / fwd_low_rows,
2026-12-07 user-directed "split the window to show since monthly end,
how many days to pass to reach max/min over the window time": the
grid-row offset after the date at which the target first reached it).
Valuation does not trigger buy/sell: a run records which side (cheap /
expensive) was in force on its date. A forecast is realized once its
horizon has elapsed, live (the extremes so far) before that, and EMPTY
while fewer than one month (21 rows) follow the date. The zone-entry
statistics the stage measured before (each side's matured entries — a
look back at the curve's past) were removed 2026-12-07; the step module
states the definitions.

Every run re-measures the PASSED scope: the frame is the scope's whole
valuation history, so every month end is re-measured and upserted in
place (the history_signal_performance convention — a re-run of an
unchanged curve writes the same rows; past runs are never purged). A
curve's run set is a PURE FUNCTION OF ITS CURVE: a stored date that is
no longer a month end of the curve (a late source row backfilled a
month-end hole and moved it) loses its rows — on both targets, which
share the curve's date grid. ``--force`` purges the scope's rows first,
like the substrate's own force purge. The stage reads the substrate back
(the rows the substrate stage just wrote or found in place), so it also
runs when that stage had nothing to add.

THE SHARED DRIVER (2026-12-14, user-directed "refactor and simplify
analysis signals risks to reference valuation rules"): the scope ->
frame -> step -> write loop below is the SINGLE implementation for
every forecast family — the Signals Risks twin
(analysis.analysis_signals.risks.evaluation) subclasses
:class:`ForecastEvaluationBase` and overrides only the family hooks
(the rule-target iterator, the fetches, the step class, the provenance
key, the stored-dates view args), so the orchestration stays
single-sourced like the ForwardExtremesStep compute core it drives.
``ValuationEvaluation`` is the base's valuation configuration.

Class-first: the driver owns the scope -> frame -> step -> write loop;
the rule document (analysis.analysis_signals.valuation.rules) is the single source of
each forecast's definition."""
from __future__ import annotations

import json
from collections.abc import Iterator, Sequence
from datetime import date, datetime, timezone
from typing import NamedTuple, Protocol

import pandas as pd

from _common.db_commons import chunked_purge_async, copy_or_upsert_split_async
from _common.df_utils import sanitize_for_db_insert, to_py_dates
from _common.labels import (
    SEC_TYPE_CODE,
    VALUATION_TARGET_CODE,
    VALUATION_TYPE_CODE,
)
from _common.log_setup import setup_logging
from _common.sql_views import render_sql_view

from analysis.analysis_signals.valuation.fetch import ValuationSources
from analysis.analysis_signals.valuation.rules import (
    PERFORMANCE_TABLE,
    EvaluationSpec,
    ValuationRules,
    ValuationRule,
    rule_of,
)
from analysis.analysis_signals.valuation.steps.forward_extremes import (
    COUNT_MEASURE_COLUMNS,
    MEASURE_COLUMNS,
    ForwardExtremesStep,
)

logger = setup_logging("valuation")

#: The run table's primary key — the upsert's conflict target (a forecast
#: is one value per date x target x horizon; the side in force rides as a
#: column).
PERFORMANCE_PK = [
    "code", "sec_type", "valuation_type", "valuation_sub_type",
    "target", "horizon", "date",
]

#: The evaluation views' loader root (the stored-dates bookkeeping read).
_EVAL_VIEW_ROOT = "analysis/analysis_signals/valuation/evaluation/"


def _epoch_day(epoch: object) -> date:
    """A DATE's epoch seconds (Postgres extracts at 00:00 UTC — the
    session zone) back to the calendar date."""
    return datetime.fromtimestamp(float(epoch), tz=timezone.utc).date()


class ForecastRuleDocument(Protocol):
    """The duck-typed rule document the shared driver reads across rule
    families (valuation's ValuationRule, the risks twin RiskRule) —
    the same contract the ForwardExtremesStep compute core reads."""

    @property
    def evaluation(self) -> EvaluationSpec:
        """The forecast definition (horizons, zones, change units)."""

    @property
    def sub_type_label(self) -> str:
        """The rule's sub-type label (the step's stamp contract)."""

    def side_zone(self, side: str) -> tuple[float, float]:
        """The [lo, hi] own-history rank band a side is in force in."""


class RuleTarget(NamedTuple):
    """One rule the driver measures — the :meth:`ForecastEvaluationBase.
    _rule_targets` hook's yield (a NamedTuple, not a pydantic model: an
    immutable per-target carrier on the driver's hot loop, never a DB /
    API payload). ``sub_label`` / ``sub_code`` are None on a family
    whose curve grain is the TYPE (valuation — one rule per type, the
    sub type constant) and set on a family whose curve grain is the
    SUB TYPE (risks — one rule per (type, sub) pair)."""

    tag: str
    type_label: str
    type_code: int
    rule: ForecastRuleDocument
    sub_label: str | None = None
    sub_code: int | None = None


class ForecastEvaluationBase:
    """The SHARED forecast driver: one scope -> frame -> step -> write
    loop behind the dated forecast runs of every forecast family
    (2026-12-14 — the orchestration the risks twin used to fork).

    Subclasses configure the family through the class attributes (the
    run table + its PK, the run table's type / sub-type column names,
    the evaluation views' loader root, the closed-vocabulary maps and
    the log family word) and the hook methods (which rules a scope
    measures, which frames feed them, which step stamps them, how a
    run row's provenance JSON is keyed, how the stored-dates view is
    rendered). The loop itself — the read-after-write frame fetch, the
    force purge, the stale-month-end drop, the copy-or-upsert split —
    lives here ONCE."""

    #: the run table the dated forecast rows land in (family override).
    PERFORMANCE_TABLE: str
    #: the upsert's conflict target — the run table's PK (family).
    PERFORMANCE_PK: Sequence[str]
    #: the run table's TYPE column name, in the purge where-clauses
    #: (family).
    TYPE_COLUMN: str
    #: the run table's SUB TYPE column name — None on a family whose
    #: purge where-clauses carry no sub clause (valuation: the type IS
    #: the curve grain). The risks twin sets it.
    SUB_TYPE_COLUMN: str | None = None
    #: the evaluation views' loader root — the stored-dates read (family).
    EVAL_VIEW_ROOT: str
    #: the family's static.label_dim type map (label -> smallint code).
    TYPE_CODE_MAP: dict[str, int]
    #: the family's static.label_dim target map (the provenance keys).
    TARGET_CODE_MAP: dict[str, int]
    #: the log word of the family ("valuation" / "risks").
    FAMILY: str

    def __init__(self, conn, sources) -> None:
        """``conn`` is the run's write connection; ``sources`` holds the
        lag-gated read connection the evaluation frames ride."""
        self._conn = conn
        self._sources = sources

    # -- the family hooks ----------------------------------------------------

    def _rule_targets(self, sec_type: str,
                      types: Sequence[str] | None) -> Iterator[RuleTarget]:
        """The rules the scope measures, in family order — honoring the
        ``--types`` filter (a skipped type is not purged, fetched or
        re-measured)."""
        raise NotImplementedError

    async def _fetch_underlying(self, sec_type: str,
                                codes: Sequence[str] | None,
                                ) -> pd.DataFrame | None:
        """The UNDERLYING movement frames of the whole scope, fetched
        once (target 1); None on a scope whose security has no price
        curve (the risks exchange venues) — the shared step then
        forecasts the CURVE target only."""
        raise NotImplementedError

    def _fetch_curve_frame(self, sec_type_code: int, type_code: int,
                           sub_code: int | None, codes: Sequence[str] | None,
                           conn) -> pd.DataFrame:
        """The rule's own curve history — the substrate rows this run's
        substrate stage just wrote or found in place. READ-AFTER-WRITE:
        called with the WRITE connection, never the lag-gated replica
        (the replica missed rows seconds after a force COPY once: the
        2026-12-08 monthly force's first eval scope wrote no runs for
        its own purge)."""
        raise NotImplementedError

    def _step(self, rule: ForecastRuleDocument, frame: pd.DataFrame, *,
              sec_type_code: int, type_code: int, sub_code: int | None,
              underlying: pd.DataFrame | None) -> ForwardExtremesStep:
        """The family's re-stamp of the shared compute core."""
        raise NotImplementedError

    def _rule_params(self, rule: ForecastRuleDocument,
                     target_label: str) -> str:
        """The forecast definition in force, as the JSON text every run
        row of the rule carries (provenance of the measure) — per
        TARGET (the reading-anchor key is the family's: valuation's
        cheap_end, the risks twin's leveraged_end)."""
        raise NotImplementedError

    def _render_stored_dates(self, sec_type_code: int, type_code: int,
                             sub_code: int | None,
                             codes: Sequence[str] | None):
        """The stored-dates bookkeeping read of the family's own view
        (the arg names are the view's)."""
        raise NotImplementedError

    # -- the shared loop -----------------------------------------------------

    async def run_scope(self, sec_type: str, codes: Sequence[str] | None,
                        *, force: bool = False,
                        types: Sequence[str] | None = None,
                        narrowed: bool = False) -> int:
        """One sec_type's scope — every rule the family's
        :meth:`_rule_targets` hook yields, narrowed to ``types`` when
        passed (the --types filter). ``codes`` None or empty = the
        sec_type's whole universe (the 'all' scope); ``force`` purges
        each rule's run rows before the rewrite. ``narrowed`` — whether
        the RUN's scope was narrowed (--code / --codes): it decides the
        force purge's reach, and it is NOT ``codes is not None`` — the
        pipeline always passes the resolved universe list, so a code the
        universe DROPPED must lose its stale run rows through the
        whole-scope delete (the substrate purge's shape; the 2026-12-12
        risks twin fix). Returns the run rows written."""
        if codes is not None and len(codes) == 0:
            return 0
        sec_code = SEC_TYPE_CODE[sec_type]
        underlying = await self._fetch_underlying(sec_type, codes)
        n_under = 0 if underlying is None else len(underlying)
        logger.info("[%s:eval:%s] %s underlying movement row(s) "
                    "for the second target.", self.FAMILY, sec_type,
                    f"{n_under:,}")
        n_total = 0
        for target in self._rule_targets(sec_type, types):
            if force:
                n_del = await self._purge(sec_code, target.type_code,
                                          target.sub_code, codes, narrowed)
                logger.info("[%s] force: deleted %s run row(s).",
                            target.tag, f"{n_del:,}")
            rows = self._step(
                target.rule,
                await self._fetch_curve_frame(sec_code, target.type_code,
                                              target.sub_code, codes,
                                              conn=self._conn),
                sec_type_code=sec_code, type_code=target.type_code,
                sub_code=target.sub_code,
                underlying=underlying).build()
            n_total += await self._write(target.rule, rows, target.tag)
            if not force:
                await self._drop_stale_dates(
                    sec_code, target.type_code, target.sub_code,
                    [] if not narrowed else list(codes or []), rows,
                    target.tag)
        return n_total

    # -- the stale-date cleanup ---------------------------------------------

    async def _drop_stale_dates(
            self, sec_type_code: int, type_code: int, sub_code: int | None,
            codes: Sequence[str] | None, rows: pd.DataFrame, tag: str) -> int:
        """A curve's run set is a pure function of its curve: a
        stored date that is no longer one of its month ends loses the
        run rows written for it (a late source row backfilled a
        month-end hole and moved the month end). The scope's stored
        (code, date) keys are read on the write connection (own-target
        bookkeeping) and diffed against the month ends just measured.
        ``codes`` — [] (or None) reads the WHOLE (sec_type, rule)
        scope's stored dates (the view's empty-array contract): the
        un-narrowed run re-measures every series, so a code the source
        universe dropped loses its stale run dates here too. Returns
        the rows dropped."""
        rendered = self._render_stored_dates(sec_type_code, type_code,
                                             sub_code, codes)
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
            where = (f"sec_type = $1 AND {self.TYPE_COLUMN} = $2"
                     + (f" AND {self.SUB_TYPE_COLUMN} = $3"
                        if self.SUB_TYPE_COLUMN is not None else ""))
            params: list = [sec_type_code, type_code]
            if self.SUB_TYPE_COLUMN is not None:
                params.append(sub_code)
            params.append(code)
            params.append(days)
            where += (f" AND code = ${len(params) - 1} "
                      f"AND date = ANY(${len(params)}::date[])")
            n += await chunked_purge_async(
                self._conn, self.PERFORMANCE_TABLE,
                where_sql=where, params=tuple(params))
        if n:
            logger.info("[%s] %d run row(s) at %d date(s) that are no "
                        "longer month ends of their curve were dropped.",
                        tag, n, sum(len(v) for v in stale.values()))
        return n

    # -- the writer ----------------------------------------------------------

    async def _purge(self, sec_type_code: int, type_code: int,
                     sub_code: int | None, codes: Sequence[str] | None,
                     narrowed: bool) -> int:
        """--force: delete the rows the run rebuilds — the sec_type's
        run rows of THIS rule, only the scoped codes' when the run is
        narrowed (the substrate purge's shape)."""
        where = (f"sec_type = $1 AND {self.TYPE_COLUMN} = $2"
                 + (f" AND {self.SUB_TYPE_COLUMN} = $3"
                    if self.SUB_TYPE_COLUMN is not None else ""))
        params: list = [sec_type_code, type_code]
        if self.SUB_TYPE_COLUMN is not None:
            params.append(sub_code)
        if narrowed:
            params.append(list(codes or []))
            where += f" AND code = ANY(${len(params)}::text[])"
        return await chunked_purge_async(
            self._conn, self.PERFORMANCE_TABLE,
            where_sql=where, params=tuple(params))

    async def _write(self, rule: ForecastRuleDocument, rows: pd.DataFrame,
                     tag: str) -> int:
        """The run rows -> the family's run table: the row dicts
        materialized at the boundary (the JSON provenance rides
        each row, per TARGET), then the copy-or-upsert split on
        the PK."""
        if rows.empty:
            logger.info("[%s] no completed month on any code — no run.",
                        tag)
            return 0
        payload = sanitize_for_db_insert(
            rows, numeric_cols=list(MEASURE_COLUMNS), round_to=6,
            date_cols=["date"])
        # the provenance JSON differs by target (the curve target rides
        # the rule's benchmark mode; the underlying is benchmark-free)
        params_by_target = {
            int(code): self._rule_params(rule, label)
            for label, code in self.TARGET_CODE_MAP.items()
        }
        for row in payload:
            row["rule_params"] = params_by_target[int(row["target"])]
            # the first-arrival offsets are INTEGER columns — the frame
            # carries them as float with NaN (= NULL); cast the finite
            # ones to a Python int so asyncpg encodes them as int
            for c in COUNT_MEASURE_COLUMNS:
                v = row[c]
                row[c] = None if v is None else int(v)
        n_copied, n_upserted = await copy_or_upsert_split_async(
            self._conn, self.PERFORMANCE_TABLE, payload,
            key_columns=list(self.PERFORMANCE_PK), date_column="date")
        n = n_copied + n_upserted
        via = ("COPY" if n_copied > 0 and n_upserted == 0 else
               f"COPY+upsert ({n_copied}+{n_upserted})"
               if n_copied > 0 else "upsert")
        logger.info("[%s] %s dated forecast run row(s) across %d code(s) "
                    "-> %s via %s (targets %s; horizons %s; a forecast "
                    "starts at %d rows after its date).",
                    tag, f"{n:,}", int(rows["code"].nunique()),
                    self.PERFORMANCE_TABLE, via,
                    "+".join(self.TARGET_CODE_MAP),
                    "/".join(rule.evaluation.horizons_rows),
                    rule.evaluation.min_rows)
        return n


class ValuationEvaluation(ForecastEvaluationBase):
    """Evaluates the run's PASSED scope and writes the dated forecast
    runs — the base driver's valuation configuration: type-grain rules
    (one rule per valuation type, the sub type constant ``level``), the
    debt scope's raw-yield underlying, and the cheap_end provenance
    key.

    ``conn`` is the run's write connection; ``sources`` holds the
    lag-gated read connection the evaluation frames ride.
    """

    PERFORMANCE_TABLE = PERFORMANCE_TABLE
    PERFORMANCE_PK = PERFORMANCE_PK
    TYPE_COLUMN = "valuation_type"
    SUB_TYPE_COLUMN = None  # the type IS the curve grain — no sub clause
    EVAL_VIEW_ROOT = _EVAL_VIEW_ROOT
    TYPE_CODE_MAP = VALUATION_TYPE_CODE
    TARGET_CODE_MAP = VALUATION_TARGET_CODE
    FAMILY = "valuation"

    def __init__(self, conn, sources: ValuationSources) -> None:
        super().__init__(conn, sources)

    # -- the hooks -----------------------------------------------------------

    def _rule_targets(self, sec_type: str,
                      types: Sequence[str] | None) -> Iterator[RuleTarget]:
        for valuation_type in ValuationRules.types_of(sec_type):
            if types is not None and valuation_type not in types:
                logger.info("[valuation:eval:%s] %s not in --types — "
                            "skipping.", sec_type, valuation_type)
                continue
            yield RuleTarget(
                tag=f"valuation:eval:{sec_type}:{valuation_type}",
                type_label=valuation_type,
                type_code=VALUATION_TYPE_CODE[valuation_type],
                rule=rule_of(valuation_type),
            )

    async def _fetch_underlying(self, sec_type: str,
                                codes: Sequence[str] | None,
                                ) -> pd.DataFrame | None:
        # the UNDERLYING movement frames of the whole scope, fetched
        # once (target 1 'underlying', 2026-12-07): equity per sec_type
        # (the raw level / the source daily-change chain), debt the
        # registry's raw yields — never per valuation type (both debt
        # types share the same yield curve)
        if sec_type == "debt":
            return await self._sources.fetch_debt_underlying(codes)
        return await self._sources.fetch_underlying_levels(sec_type, codes)

    def _fetch_curve_frame(self, sec_type_code: int, type_code: int,
                           sub_code: int | None, codes: Sequence[str] | None,
                           conn) -> pd.DataFrame:
        return self._sources.fetch_evaluation_levels(
            sec_type_code, type_code, codes, conn=conn)

    def _step(self, rule: ForecastRuleDocument, frame: pd.DataFrame, *,
              sec_type_code: int, type_code: int, sub_code: int | None,
              underlying: pd.DataFrame | None) -> ForwardExtremesStep:
        return ForwardExtremesStep(
            rule, frame,  # type: ignore[arg-type]
            sec_type_code=sec_type_code, valuation_type_code=type_code,
            underlying=underlying)

    def _rule_params(self, rule: ForecastRuleDocument,
                     target_label: str) -> str:
        return rule_params_of(rule, target_label)  # type: ignore[arg-type]

    def _render_stored_dates(self, sec_type_code: int, type_code: int,
                             sub_code: int | None,
                             codes: Sequence[str] | None):
        return render_sql_view(
            _EVAL_VIEW_ROOT + "stored_dates", codes=list(codes or []),
            sec_type=sec_type_code, valuation_type=type_code)


def rule_params_of(rule: ValuationRule, target_label: str) -> str:
    """The forecast definition in force, as the JSON text every run row
    of the rule carries (provenance of the measure) — per TARGET: the
    curve target rides the rule's benchmark mode and change unit, the
    underlying target is benchmark-free and carries its own change unit
    (equal on every rule until the 2026-12-07 premium rules, whose bp
    curves ride a pct-moving underlying on the equity arm)."""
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
         "cheap_end": rule.reading.cheap_end},
        ensure_ascii=False)
