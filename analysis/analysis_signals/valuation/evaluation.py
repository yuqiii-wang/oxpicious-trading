"""The valuation FORECAST HISTORY (analysis.analysis_signals.valuation.evaluation) — the
pipeline's last data stage: the DATED FORECAST RUNS of the rules in
analysis_signals.valuation_performance.

User-directed 2026-12-07 ("the run history per date should have forecast
to future 1,2,3,5y"; "remove legacy lookback implementation, the history
run is for on a history date to do forecast"; "ok to set empty if less
than one month"), on 2026-12-06 ("for evaluation, let do 1y, 2y, 3y, 5y
forecast the highs and lows"; "just evaluate the curve highs/lows even if
it is based on benchmark offset, rather than src underlying movement
curves"; "for performance history, by default show the latest date run,
do evaluation with a stride of month end") and 2026-12-07 ("add another
dim for underlying curve not pe no benchmark the curve 1,2,3,5 year highs
and lows"): THE RUN HISTORY IS A FORECAST MADE ON A HISTORY DATE — a run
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

Class-first: the driver owns the scope -> frame -> step -> write loop;
the rule document (analysis.analysis_signals.valuation.rules) is the single source of
each forecast's definition."""
from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import date, datetime, timezone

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


class ValuationEvaluation:
    """Evaluates the run's PASSED scope and writes the dated forecast
    runs.

    ``conn`` is the run's write connection; ``sources`` holds the
    lag-gated read connection the evaluation frames ride.
    """

    def __init__(self, conn, sources: ValuationSources) -> None:
        self._conn = conn
        self._sources = sources

    async def run_scope(self, sec_type: str, codes: Sequence[str] | None,
                        *, force: bool = False,
                        types: Sequence[str] | None = None,
                        narrowed: bool = False) -> int:
        """One sec_type's scope — every valuation type it carries a rule
        for, narrowed to ``types`` when passed (the --types filter: a
        skipped type is not purged, fetched or re-measured). ``codes``
        None or empty = the sec_type's whole universe (the 'all' scope);
        ``force`` purges the scope's run rows of each type before the
        rewrite. ``narrowed`` — whether the RUN's scope was narrowed
        (--code / --codes): it decides the force purge's reach, and it
        is NOT ``codes is not None`` — the pipeline always passes the
        resolved universe list, so a code the universe DROPPED must
        lose its stale run rows through the whole-scope delete (the
        substrate purge's shape; the 2026-12-12 risks twin fix).
        Returns the run rows written."""
        if codes is not None and len(codes) == 0:
            return 0
        sec_code = SEC_TYPE_CODE[sec_type]
        # the UNDERLYING movement frames of the whole scope, fetched
        # once (target 1 'underlying', 2026-12-07): equity per sec_type
        # (the raw level / the source daily-change chain), debt the
        # registry's raw yields — never per valuation type (both debt
        # types share the same yield curve)
        if sec_type == "debt":
            underlying = await self._sources.fetch_debt_underlying(codes)
        else:
            underlying = await self._sources.fetch_underlying_levels(
                sec_type, codes)
        n_under = 0 if underlying is None else len(underlying)
        logger.info("[valuation:eval:%s] %s underlying movement row(s) "
                    "for the second target.", sec_type, f"{n_under:,}")
        n_total = 0
        for valuation_type in ValuationRules.types_of(sec_type):
            if types is not None and valuation_type not in types:
                logger.info("[valuation:eval:%s] %s not in --types — "
                            "skipping.", sec_type, valuation_type)
                continue
            type_code = VALUATION_TYPE_CODE[valuation_type]
            rule = rule_of(valuation_type)
            tag = f"valuation:eval:{sec_type}:{valuation_type}"
            if force:
                n_del = await self._purge(sec_code, type_code, codes,
                                          narrowed)
                logger.info("[%s] force: deleted %s run row(s).",
                            tag, f"{n_del:,}")
            # READ-AFTER-WRITE: the curve frame is the table this run's
            # substrate stage just wrote — read the WRITE connection,
            # never the lag-gated replica (the replica missed the rows
            # seconds after a force COPY once: the 2026-12-08 monthly
            # force's first eval scope wrote no runs for its own purge).
            frame = await self._sources.fetch_evaluation_levels(
                sec_code, type_code, codes, conn=self._conn)
            rows = ForwardExtremesStep(
                rule, frame, sec_type_code=sec_code,
                valuation_type_code=type_code,
                underlying=underlying).build()
            n_total += await self._write(rule, rows, tag)
            if not force:
                await self._drop_stale_dates(
                    sec_code, type_code,
                    [] if not narrowed else list(codes or []), rows, tag)
        return n_total

    # -- the stale-date cleanup ---------------------------------------------

    async def _drop_stale_dates(
            self, sec_type_code: int, type_code: int,
            codes: Sequence[str] | None, rows, tag: str) -> int:
        """A curve's run set is a pure function of its curve: a
        stored date that is no longer one of its month ends loses the
        run rows written for it (a late source row backfilled a
        month-end hole and moved the month end). The scope's stored
        (code, date) keys are read on the write connection (own-target
        bookkeeping) and diffed against the month ends just measured.
        Returns the rows dropped."""
        rendered = render_sql_view(
            _EVAL_VIEW_ROOT + "stored_dates", codes=list(codes or []),
            sec_type=sec_type_code, valuation_type=type_code)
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
                where_sql="sec_type = $1 AND valuation_type = $2 "
                          "AND code = $3 AND date = ANY($4::date[])",
                params=(sec_type_code, type_code, code, days))
        if n:
            logger.info("[%s] %d run row(s) at %d date(s) that are no "
                        "longer month ends of their curve were dropped.",
                        tag, n, sum(len(v) for v in stale.values()))
        return n

    # -- the writer ------------------------------------------------------------

    async def _purge(self, sec_type_code: int, type_code: int,
                     codes: Sequence[str] | None, narrowed: bool) -> int:
        """--force: delete the rows the run rebuilds — the sec_type's
        run rows of THIS valuation type, only the scoped codes' when
        the run is narrowed (the substrate purge's shape)."""
        if narrowed:
            return await chunked_purge_async(
                self._conn, PERFORMANCE_TABLE,
                where_sql="sec_type = $1 AND valuation_type = $2 "
                          "AND code = ANY($3::text[])",
                params=(sec_type_code, type_code, list(codes)))
        return await chunked_purge_async(
            self._conn, PERFORMANCE_TABLE,
            where_sql="sec_type = $1 AND valuation_type = $2",
            params=(sec_type_code, type_code))

    async def _write(self, rule: ValuationRule, rows, tag: str) -> int:
        """The run rows -> analysis.valuation_performance: the row
        dicts materialized at the boundary (the JSON provenance rides
        each row, per TARGET), then the copy-or-upsert split on the
        PK."""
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
            int(code): rule_params_of(rule, label)
            for label, code in VALUATION_TARGET_CODE.items()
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
                    "+".join(VALUATION_TARGET_CODE),
                    "/".join(rule.evaluation.horizons_rows),
                    rule.evaluation.min_rows)
        return n
