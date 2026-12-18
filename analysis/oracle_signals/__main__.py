"""Entry point for analysis.oracle_signals.

Run via ``python -m analysis.oracle_signals``.

Oracle Signals — the hindsight ORACLE tier (see
database/sql/analysis/oracle_signals.sql for the decision grammar):
per-(sec_type, code, date) perfect-foresight actions at the LOCAL
EXTREMES for every code of the enabled sec_types (index — every index
code since the 2026-11-28 widening, user-directed "for all index codes
... run for signals and oracle as well"; until then the 10 study
indices; debt — the ChinaBond yield curves, 2026-11-30, the series
inverted 1/y into the engine so the stored action is the BOND action) —
the v7 grammar (2026-11-20):
local extremes detected with a 1-DAY STRIDE over the 5-BAR WINDOW
[i-2, i+2] (v3.1 — v2's +-5 windows are gone), the 5D ONE-ACTION RULE
PER SIDE (consecutive same-side actions >= 5 traded rows apart; the
first candidate of a side's unit claims it, a more extreme same-side
candidate within the unit upgrades the placement), then THE
GENUINE-EXTREME RULE (v6 user-directed "2024-08 has small peaks that
could be noisy, while 2024-09 has a big drop, so should not trigger
buy action but sell some in advance to prepare more cash to buy in
deep in next month" + v7 "the buy in deep rule should also account
for recent rises unless the rises are small, refactor the buy in
deep sell in high logic to take care of recent and future min/max" +
v7.1 "it is still ok to buy if it is a local deep min despite even
in 20d there is a deeper local min ... the buy deep logic is more
about filter small fluctuation noises; 2024-10-16 should be a buy
day" — each side speaks only at a genuine extreme of its own
horizon: a BUY passes the GENUINE-DEEP-MIN TEST (the drawdown INTO
the pivot from the prior 20 rows' high >= 5% makes it a genuine deep
min — always a buy, even when a deeper local min follows within the
20d horizon; a shallower min is a small fluctuation and omits only
when a materially deeper level is imminent within those 20 rows);
a SELL must be a genuine HIGH (no more
than a small fall from the prior 20 rows' ceiling — a weak bounce is
not a high — and no close 5%+ above within the next 20 rows — a
higher exit is imminent), then THE FAVORABLE-MOVE GRADING
(v4 forward + v5 backward, user-directed "should look future 60d if
there are big rise/drop trend, should tune down action confidence
even take no action" + "should consider before and after local
min/max rises and falls" + "rises/drops before action date weighted
30%, future weighted 70%" — the 2020-01 small-gap and the
2020-11-09 / 2024-02-23 / 2025-05-14 top examples): each surviving
pivot is validated by its favorable excursion on EITHER side — a buy
by the biggest rise within the next 20 traded rows or the biggest
drop within the 20 rows before it (2026-11-21 user-directed "also
only look back 20d not 60d" — every window in the grammar is 20,
both directions), a sell by the biggest drop after /
biggest rise before — each leg graded 0-100 on the linear ramp from
CONF_NO_ACTION_MOVE (2%) to CONF_FULL_MOVE (10%) and combined as the
WEIGHTED SUM 0.3 * back + 0.7 * fwd, with a zero weighted grade
(both legs below the floor) OMITTING the row and a backward-dust
unrealized frontier window riding confidence NULL (re-graded by
later runs).
Each kept row's ext_* legs carry the next OPPOSITE placed action (the
hindsight swing target). Calibrated by temp_scripts/
oracle_forward60_study.py + temp_scripts/oracle_backward_leg_study.py
+ temp_scripts/oracle_prepare_deep_study.py +
temp_scripts/oracle_genuine_extreme_study.py
(docs/oracle_forward60_confidence_study_2026-11-19.md,
docs/oracle_backward_leg_study_2026-11-19.md,
docs/oracle_prepare_deep_study_2026-11-20.md,
docs/oracle_genuine_extreme_study_2026-11-20.md). DECOUPLED from
the analysis_signals rule tier — its own table, its own pipeline, no
rule cells / replay / live wiring.

Serves the Signals → Oracle page (/analysis/signals/oracle) through
GET /api/analysis/oracle/*.

STRUCTURED for the security sec_types (etf / index / stock —
per-sec_type source mapping in config.SEC_TYPE_SOURCES) and the DEBT
domain (sec_type 4, config.ENABLED_SEC_TYPES = (index, debt) since the
2026-11-30 widening, user-directed "in oracle ... compute for debt as
well"). Within a sec_type the universe is data-driven — every code with
close data in the sec_type's own basic-stats table (the index run was
the 10 study indices until the 2026-11-28 widening); the DEBT universe
is every ChinaBond curve x standard-tenor yield series with published
rows (config.DEBT_* — the yield-streaks universe), its code the
'cgb_10y'-shape curve x tenor key and its SERIES the yield itself: the
pipeline feeds the engine the INVERTED yield (1/y — the level-fraction
grammar is sign-asymmetric and 1/y flips the polarity while keeping
every bar a fraction of the yield level) so the v7 grammar's local-min
buy / local-max sell land in BOND terms per the house debt axiom (buy
at a yield local HIGH — the bond cheap; sell at a yield local LOW — the
bond rich), with ext_price inverted back to the positive yield at the
write boundary.
--sec-type selects one enabled sec_type; --codes narrows the run scope
(_common.code_scope.CodeScope: no --codes / 'all' = the sec_type's
full universe, 'test' = the 10 named test indices (index only — a
narrowed sec_type loop SKIPS every sec_type the test scope does not
define, it does not abort the run), or explicit codes; mutually
exclusive with --code).

Modes:
  incremental (default): the engine re-decides each code's FULL
    evaluable grid (every extreme whose 2 right-side bars exist) from
    the full close history and the run writes only the DIFF against
    the target — every decided row that is missing or CHANGED is
    upserted, every row the engine no longer decides is deleted. The
    daily bars keep the recent window alive: a pivot emitted with an
    unrealized forward window (confidence NULL) re-grades — or drops
    out entirely once its realized move misses the floor — as bars
    arrive (the future-reading horizons are ALL 20, user-directed
    "only 20d future look forward"), a frontier unit's placement can
    UPGRADE, and the previous frontier action's swing-target legs
    (ext_*, NULL until the opposite pivot is placed) close the moment
    that pivot forms — at ANY depth of history. The scheduled run
    updates DAILY (user-directed 2026-11-21 "the incremental daily
    run should be able to update last 20d signals to add/remove
    signals since local max/min are known" — the former
    WEEKLY_GATE_DAYS gate + the analysis_weekly tier are retired;
    with hindsight the local max/min are known once a bar has its 2
    right-side confirmation bars, so there is nothing to wait for).
  --force: purge the sec_type's rows + full recompute (a narrowed
    --code / --codes scope purges ONLY the scoped codes' rows).
  --code CODE: recompute ALL rows for one security (the UI
    per-security rebuild path).
  --archive (user-directed 2026-12-16, _common.archive_compare):
    DECLARED but a declared no-op here: the incremental mode already
    re-decides every code's FULL evaluable grid from the full close
    history (the hindsight-pivot source) each run and diffs the target
    at VALUES — every missing or changed row is upserted, every row the
    engine no longer decides is deleted (its own diff semantics; db-only
    rows are handled by that diff, not purged by an archive plan). A
    key-grain archive comparison would decide strictly LESS than the
    diff that runs anyway, so when --archive is set the run logs the
    reason and proceeds unchanged.
"""
from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

import datetime
import time

from _common.code_scope import CodeScope, TEST_INDEX_CODES
from _common.labels import SEC_TYPE_CODE
from _common.log_setup import setup_logging
from _common.non_daily_progress import ChunkPlan, ChunkProgress

from _common.data_analysis import DataAnalysis
from _common.db_commons import (
    analyze_tables_async,
    bulk_upsert_async,
    copy_frame_chunked_async,
)
from _common.sql_views import render_sql_view
from _common.sql_writes import render_sql_write
from analysis._common import sanitize_for_db_insert
from analysis.oracle_signals import config
from analysis.oracle_signals.data_definitions import (
    OUT_COLUMNS,
    OUT_NUMERIC_COLUMNS,
)
from analysis.oracle_signals.engine import OracleDecisionEngine
from analysis.oracle_signals.fetch import OracleSources

logger = setup_logging("oracle_signals")


TABLE = "analysis.oracle_signals"
SERVICE = "analysis.oracle_signals"
ANALYSIS_NAME = "oracle_signals"
ANALYSIS_DESCRIPTION = (
    "Hindsight oracle actions at the local extremes for every index "
    "code (the data-driven universe since the 2026-11-28 widening — "
    "the 10 study indices before) and, since 2026-11-30, for the "
    "ChinaBond yield curves (sec_type debt — every curve x standard "
    "tenor with published rows; the series is the yield, inverted (1/y) into "
    "the engine so the stored action is in BOND terms: buy at a yield "
    "local high, sell at a yield local low): every local min of the 5-bar window (2 rows each side) "
    "takes a buy, every local max a sell, consecutive same-side "
    "actions >= 5 traded rows apart — a 5-row window holds one buy "
    "AND one sell (the per-side one-action window); each side then "
    "speaks only at a GENUINE EXTREME of its own horizon (the v7 "
    "rule, buy side refined v7.1): a BUY passes the genuine-deep-min "
    "test — the drawdown INTO the pivot from the prior 20 rows' high "
    "is 5%+ (a genuine deep min: always a buy, even when a deeper "
    "local min follows within the 20d horizon; a shallower min is a "
    "small fluctuation that omits only when a materially deeper "
    "level is imminent within those 20 rows) — and a SELL "
    "must be a genuine high — no more than a small fall from the "
    "prior 20 rows' ceiling (a weak bounce is not a high) and no "
    "close 5%+ above within the next 20 rows (a higher exit is "
    "imminent); each surviving pivot is then graded 0-100 by its "
    "favorable move on EITHER side (buy: biggest rise after / "
    "biggest drop before, sell: biggest drop after / biggest rise "
    "before — the forward window LOOKFORWARD_DAYS (20) traded rows "
    "(user-directed 2026-11-20 \"let future look only be 20d not "
    "60d\"; the backward LOOKBACK_DAYS unified at 20, 2026-11-21 "
    "user-directed \"also only look back 20d not 60d\"); each leg ramped "
    "linearly 2% floor / 10% full and combined as the weighted sum "
    "0.3 * pre-action leg + 0.7 * forward leg), with a zero weighted "
    "grade (both legs below the floor) the pivot emits nothing and a "
    "backward-dust unrealized frontier window rides confidence NULL; "
    "each kept row carries the next opposite pivot as its hindsight "
    "swing target (the v7 grammar — v3.1's detection + selection, "
    "the genuine-extreme gate on both sides, graded by the "
    "favorable-move validation)."
)


def _decision_tuple(
    action: int, window_days: int | None, confidence: float | None,
    ext_date: datetime.date | None, ext_offset: int | None,
    ext_price: float | None,
) -> tuple[int, int | None, float | None, datetime.date | None,
           int | None, float | None]:
    """One decision row's comparable value tuple — the DB-read shape
    (asyncpg: SMALLINT → python int, DOUBLE PRECISION → python float,
    DATE → datetime.date) and the sanitized-row shape normalized into
    one form, so the incremental diff compares VALUES and not their
    containers. Floats round to the write boundary's round_to=6
    first: any real change moves a value by >= 1e-6, so the comparison
    never misses one (a hairline rounding flap would only re-upsert
    identical values — idempotent)."""
    return (
        int(action),
        None if window_days is None else int(window_days),
        None if confidence is None else round(float(confidence), 6),
        ext_date,
        None if ext_offset is None else int(ext_offset),
        None if ext_price is None else round(float(ext_price), 6),
    )


class OracleAnalysis(DataAnalysis):
    """``python -m analysis.oracle_signals`` — the hindsight oracle
    tier, one decision row per (sec_type, code, decision date)."""

    title = ("ANALYZE ORACLE SIGNALS — hindsight oracle decisions "
             "(index + the ChinaBond debt curves)")
    component = "oracle_signals"
    sec_types = config.ENABLED_SEC_TYPES

    def add_arguments(self, parser) -> None:
        self.add_force_arg(parser)
        self.add_archive_arg(parser)
        self.add_sec_type_arg(
            parser, choices=(*config.SEC_TYPE_SOURCES, "debt"),
        )
        self.add_code_arg(parser)
        CodeScope.add_arg(parser)

    def apply_args(self) -> None:
        self.scope = CodeScope.parse(self.args.codes)
        if self.args.code and self.scope.is_narrowed:
            self.parser.error(
                "--code and --codes are mutually exclusive: a single-"
                "code recompute IS the narrowed scope (pass one or the "
                "other, not both)")

    def header_fields(self) -> dict:
        return {
            "tables": TABLE,
            "scope": self.scope.describe(),
            "mode": ("FORCE (scoped delete + full recompute)"
                     if self.args.force
                     else ("ARCHIVE (declared no-op — the incremental diff "
                           "already re-decides + restates the full grid)"
                           if self.args.archive
                           else ("single-code recompute" if self.args.code
                                 else "incremental (daily diff — add/"
                                      "remove/re-grade)"))),
        }

    async def run(self) -> None:
        t0 = time.time()
        force = bool(self.args.force)
        sec_types = self.resolve_sec_types()

        logger.info("=" * 78)
        logger.info("  ORACLE SIGNALS  (%s mode)  scope=%s  sec_types=%s",
                    "FORCE" if force else ("archive (no-op)" if self.args.archive
                                           else ("single-code" if self.args.code
                                                 else "incremental")),
                    self.scope.describe(), ",".join(sec_types))
        logger.info("=" * 78)

        if self.args.archive:
            # --archive: declared no-op (the module docstring's --archive
            # section) — the incremental diff below already re-decides
            # every code's full evaluable grid from the full close
            # history and diffs VALUES (missing / changed upsert, vanished
            # delete), so a key-grain source-vs-DB comparison would
            # decide strictly less. Nothing is purged, nothing is
            # skipped: the run proceeds exactly as an incremental one.
            logger.info(
                "\n  [archive] no-op for analysis.oracle_signals: the "
                "incremental mode already re-decides the FULL grid from "
                "the full close history each run and diffs VALUES — a "
                "key-grain archive compare would decide strictly less; "
                "proceeding unchanged.")

        n_total = 0
        # The chunk ledger (monitor.non_daily_progress): one chunk per
        # sec_type slice (each slice reads its own source, re-decides and
        # writes its own idempotent diff) — a killed / preempted run
        # resumes past its done sec_types
        progress = ChunkProgress(self.conn, SERVICE, "source")
        resume = await progress.begin(ChunkPlan(
            chunk_kind="source", chunks=list(sec_types)))
        success = False
        try:
            for sec_type in resume.todo:
                try:
                    n_total += await self._run_sec_type(sec_type, t0)
                except Exception as exc:
                    await progress.chunk_failed(
                        sec_type, f"{type(exc).__name__}: {exc}")
                    raise
                await progress.chunk_done(sec_type)
            await self.upsert_identity(
                ANALYSIS_NAME, ANALYSIS_NAME, ANALYSIS_DESCRIPTION)
            logger.info("[done] %s row(s) written across %d sec_type(s) "
                        "(%.1fs).", f"{n_total:,}", len(sec_types),
                        time.time() - t0)
            success = True
        finally:
            await progress.finish(success=success)

    async def _resolve_codes(self, sources: OracleSources,
                             sec_type: str) -> list[str]:
        """The run's codes for one sec_type: --code (single-code
        recompute), else the parsed scope — narrowed through CodeScope
        (explicit codes / the test scope), 'all' through the sec_type's
        own data-driven universe view."""
        if self.args.code:
            return [self.args.code]
        if not self.scope.is_all:
            # 'test' never reaches a non-index sec_type (the guard in
            # _run_sec_type skips it first — the test scope is the 10
            # named indices, index only); explicit codes pass.
            # SOURCE resolution (stats base table) — read conn.
            return sorted(await self.scope.resolve(self.read_conn, sec_type))
        if sec_type == "debt":
            return await sources.resolve_debt_universe()
        return await sources.resolve_universe()

    async def _run_sec_type(self, sec_type: str, t0: float) -> int:
        """One sec_type's slice: gate → universe → fetch + decide →
        scope → write. Returns the rows written."""
        if self.scope.is_test and sec_type != "index":
            # The test scope is the 10 named indices (index only) —
            # skip the sec_type the scope does not define instead of
            # letting CodeScope.resolve raise through the whole run
            # (2026-11-30: a --codes test run died on the debt leg).
            logger.info("[%s] the test scope is the index-only %d-code "
                        "list — skipping this sec_type.",
                        sec_type, len(TEST_INDEX_CODES))
            return 0
        sec_code = SEC_TYPE_CODE[sec_type]
        # SOURCE reads (closes / universes — all stats.*) ride the
        # lag-gated read conn; the diff's existing_decisions read (own
        # table) and the writes stay on self.conn.
        sources = OracleSources(self.read_conn, sec_type, codes=[])
        codes = await self._resolve_codes(sources, sec_type)
        sources.codes = codes
        if not codes:
            logger.info("[%s] no codes with close data — skipping.",
                        sec_type)
            return 0
        tag = f"oracle:{sec_type}"

        # ---- fetch + decide --------------------------------------------
        closes = await (sources.fetch_debt_yields() if sec_type == "debt"
                        else sources.fetch_daily_closes())
        logger.info("[%s] %s close row(s).", tag, f"{len(closes):,}")
        if closes.empty:
            logger.info("[%s] no closes — nothing to compute.", tag)
            return 0
        engine_frame = closes
        window_sides = one_action_span = None   # the security 5-bar grammar
        if sec_type == "debt":
            # INVERTED yield into the engine (1/y — config's debt block):
            # the level-fraction grammar is sign-asymmetric (its ratios
            # assume a positive series), so the polarity flip rides a
            # positive monotone transform: a local min of 1/y is a local
            # max of the yield, and every bar reads as a fraction of the
            # YIELD LEVEL with flipped sign (d(1/y)/(1/y) = -dy/y) — the
            # engine's local-min buy / local-max sell land in BOND terms
            # (buy at a yield local high — the bond cheap; sell at a
            # yield local low — the bond rich); ext_price inverts back
            # below. The WINDOW rides the debt pair too (config's debt
            # block — the low-vol curves' 20-row density cap,
            # user-directed "the signals are too dense for debt ... 5d
            # to 20d").
            engine_frame = closes.assign(close=1.0 / closes["close"])
            window_sides = config.DEBT_WINDOW_SIDES
            one_action_span = config.DEBT_ONE_ACTION_SPAN
        engine = OracleDecisionEngine(
            engine_frame, sec_code,
            window_sides=window_sides,
            one_action_span=one_action_span,
        )
        frame = engine.build()
        if sec_type == "debt" and not frame.empty:
            # ext_price back to the positive yield for storage/display
            frame["ext_price"] = 1.0 / frame["ext_price"]
        logger.info("[%s]        -> %s decision row(s) (%.1fs)",
                    tag, f"{len(frame):,}", time.time() - t0)
        if frame.empty:
            return 0

        # ---- write ------------------------------------------------------
        if self.args.force:
            # Scoped force clear: DELETE only this sec_type's rows (a
            # TRUNCATE would wipe sec_types this run does not rebuild
            # — the multi-sec_type contract). A NARROWED scope
            # (--code / --codes) purges only the codes it recomputes —
            # the sec_type-wide DELETE would wipe every other code's
            # rows and write back just the scoped slice (2026-12-14:
            # --codes 000867 000869 --force deleted all 133,997 index
            # rows and rewrote 2 codes).
            if self.args.code or not self.scope.is_all:
                from _common.db_commons import chunked_purge_async

                n_purged = await chunked_purge_async(
                    self.conn, TABLE,
                    where_sql="sec_type = $1 AND code = ANY($2::text[])",
                    params=(sec_code, list(codes)),
                )
                logger.info("[%s] narrowed force: purged %s row(s) for "
                            "%d code(s).", tag, f"{n_purged:,}", len(codes))
            else:
                await self.delete_sec_type_rows(TABLE, [sec_code])
            n = await copy_frame_chunked_async(
                self.conn, TABLE, frame,
                columns=OUT_COLUMNS,
                numeric_cols=OUT_NUMERIC_COLUMNS,
                round_to=6,
                date_cols=["date", "ext_date"],
                label=f"[{tag}]",
            )
            await analyze_tables_async(self.conn, [TABLE])
            logger.info("[%s] wrote %s row(s) (force).", tag, f"{n:,}")
            return n

        if self.args.code:
            # single-code recompute: purge that code's rows first (the
            # engine re-decides its whole evaluable grid)
            await self._delete_code_rows(sec_code, self.args.code)

        rows = sanitize_for_db_insert(
            frame, numeric_cols=OUT_NUMERIC_COLUMNS,
            round_to=6, date_cols=["date", "ext_date"])
        if self.args.code:
            n = 0
            if rows:
                n = await bulk_upsert_async(
                    self.conn, TABLE, rows,
                    key_columns=["sec_type", "code", "date"])
        else:
            # incremental: DIFF the target against the engine's full
            # re-decision — the daily bars keep the recent window
            # alive (frontier pivots re-grade as their forward windows
            # realize, a frontier unit's placement can UPGRADE) and
            # the diff carries each add/remove/re-grade at ANY depth
            # of history
            n = await self._write_incremental(sec_code, rows)
        logger.info("[%s] wrote %s row(s).", tag, f"{n:,}")

        # ---- sanity ------------------------------------------------------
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

    async def _delete_code_rows(self, sec_code: int, code: str) -> None:
        """Purge one code's rows (the single-code recompute's clear)."""
        from _common.db_commons import chunked_purge_async

        n = await chunked_purge_async(
            self.conn, TABLE,
            where_sql="sec_type = $1 AND code = $2",
            params=(sec_code, code),
        )
        logger.info("[oracle] purged %s row(s) for code %s.", f"{n:,}",
                    code)

    async def _write_incremental(self, sec_code: int,
                                 rows: list[dict]) -> int:
        """The incremental write: DIFF the target against the engine's
        full re-decision. The engine re-decides every code's whole
        evaluable grid from the full close history each run, so the
        table mirrors that decision set exactly: every decided row
        that is missing or CHANGED is upserted, every row the engine
        no longer decides is deleted. The daily bars keep the recent
        window alive — a frontier pivot re-grades (confidence NULL →
        graded, or omitted once its realized move misses the floor), a
        frontier unit's placement upgrades, a tail row drops — and the
        diff carries each correction at ANY depth of history: the
        previous frontier action's swing-target legs (ext_*, NULL
        until the opposite pivot is placed) close the moment that
        pivot is placed, however far back the action sits. Only codes
        the engine decided are touched — rows at codes outside this
        run's universe stay as they are."""
        view = render_sql_view(
            "analysis/oracle_signals/existing_decisions",
            sec_type=sec_code)
        have = await self.conn.fetch(view.sql, *view.params)
        existing = {(r["code"], r["date"]): r for r in have}

        decided: dict[tuple[str, datetime.date], dict] = {}
        for r in rows:
            decided[(r["code"], r["date"])] = r
        decided_codes = {code for code, _ in decided}

        writes = [
            r for key, r in decided.items()
            if (old := existing.get(key)) is None
            or _decision_tuple(
                old["action"], old["window_days"], old["confidence"],
                old["ext_date"], old["ext_offset"], old["ext_price"])
            != _decision_tuple(
                r["action"], r["window_days"], r["confidence"],
                r["ext_date"], r["ext_offset"], r["ext_price"])
        ]
        deletes: dict[str, list[datetime.date]] = {}
        for key in existing:
            if key[0] in decided_codes and key not in decided:
                deletes.setdefault(key[0], []).append(key[1])

        n = 0
        if writes:
            n += await bulk_upsert_async(
                self.conn, TABLE, writes,
                key_columns=["sec_type", "code", "date"])
        n_deleted = 0
        for code, dates in sorted(deletes.items()):
            write = render_sql_write(
                "analysis/oracle_signals/delete_code_dates",
                sec_code, code, dates)
            status = await self.conn.execute(write.sql, *write.params)
            n_deleted += int(status.split()[-1])
        if writes or n_deleted:
            logger.info("[oracle] incremental diff: %s upsert(s), %s "
                        "delete(s).", f"{n:,}", f"{n_deleted:,}")
        return n + n_deleted


def main() -> None:
    OracleAnalysis().execute()


if __name__ == "__main__":
    main()
