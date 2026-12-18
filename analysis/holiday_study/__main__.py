"""Entry point for analysis.holiday_study.

Run via ``python -m analysis.holiday_study``.

Holiday / weekend study — how the A-share market trades around its
closures (user-directed 2026-12-13: facing a coming weekend or holiday
some investors sell to step away from the holiday risk, and individuals
cash out positions to spend). Three tables:

  analysis.holiday_events     every market closure with its class —
                              WEEKEND / SHORT_HOLIDAY / LONG_HOLIDAY
                              (5+ closed sessions, or two holiday
                              closures bridged by fewer than 5 sessions)
  analysis.holiday_days       each session's position against the next
                              and the previous public-holiday event
  analysis.holiday_study_days per (sec_type, run scope, session): the
                              scope's cross-section that day — median /
                              mean / trimmed-mean return, the share up
                              and down, the total turnover and its gap
                              to the prior-20-session mean

The calendar comes from the project's published CN holiday table
(``_common._holidays_and_weekdays``) and is audited at run time against
the sessions the stock bars recorded. The RUN SCOPE is a passed
argument (``_common.code_scope.CodeScope``: no ``--codes`` = every code
of the sec_type, ``--codes important`` = the curated important codes,
``--codes test``, or explicit codes) and each study row records which
scope it aggregates. Serves the Commons "Holiday" page
(/analysis/commons/holiday) through GET /api/analysis/holiday/*.

Incremental by missing sessions per (sec_type, scope) plus a rewrite of
the newest sessions (bar arrival is staggered); --force deletes the
run's slices and regenerates. The two calendar tables are re-derived
whole on every run.

With --archive (user-directed 2026-12-16): the same FULL-HISTORY
session diff — the source calendar (the sec_type's bars table, per
config.SEC_TYPE_SOURCES) vs the (sec_type, scope) slice of
analysis.holiday_study_days — computing EXACTLY the missing sessions:
the newest-N refresh rewrite is an incremental-mode staleness hedge,
not a missing key, and is dropped in this mode. Sessions stored but
absent from the source calendar are reported (db-only), never deleted.
The satellite calendar tables (holiday_events / holiday_days) ride the
same dates — they are re-derived whole on every run either way.
Mutually exclusive with --force / --date.
"""
from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

import time
from datetime import date, timedelta

from _common.code_scope import CodeScope
from _common.labels import CODE_SCOPE_CODE, SEC_TYPE_CODE
from _common.log_setup import setup_logging

from _common.data_analysis import DataAnalysis
from analysis._common import sanitize_for_db_insert
from analysis.holiday_study import config
from analysis.holiday_study.calendar import MarketCalendar
from analysis.holiday_study.compute import ScopeSessionFrame
from analysis.holiday_study.data_definitions import STUDY_FLOAT_COLUMNS
from analysis.holiday_study.fetch import HolidayStudySources
from analysis.holiday_study.incremental import SessionPlanner
from analysis.holiday_study.store import HolidayStore

logger = setup_logging("holiday_study")

ANALYSIS_NAME = "holiday_study"
ANALYSIS_DESCRIPTION = (
    "Holiday / weekend study: every A-share market closure categorized "
    "as weekend / short holiday / long holiday (5+ closed sessions, or "
    "two holiday closures bridged by fewer than 5 sessions), each "
    "session's position against the next and previous holiday, and per "
    "(sec_type, run scope, session) the cross-section's median / mean "
    "return, the share up and down, the total turnover and its gap to "
    "the prior-20-session mean."
)

TABLES = ", ".join((
    HolidayStore.EVENTS_TABLE, HolidayStore.DAYS_TABLE,
    HolidayStore.STUDY_TABLE))


class HolidayStudyAnalysis(DataAnalysis):
    """``python -m analysis.holiday_study`` — the holiday / weekend
    study: the closure calendar + each run scope's per-session
    cross-section."""

    title = ("ANALYZE HOLIDAY STUDY — how the market trades around "
             "weekends and holidays")
    component = "holiday_study"

    def add_arguments(self, parser) -> None:
        self.add_force_arg(parser)
        self.add_archive_arg(parser)
        parser.add_argument(
            "--sec-type", nargs="+",
            choices=tuple(config.SEC_TYPE_SOURCES), default=None,
            metavar="SEC_TYPE",
            help="Process these sec_types (default: "
                 + ", ".join(config.ENABLED_SEC_TYPES) + ").")
        CodeScope.add_arg(parser)

    def apply_args(self) -> None:
        self.scope = CodeScope.parse(self.args.codes)
        self.sec_types = tuple(self.args.sec_type
                               or config.ENABLED_SEC_TYPES)
        # user-directed 2026-12-06: only the important stocks are used
        # for computation — the whole stock universe is never an
        # IMPLICIT default (--codes all states it).
        if (self.args.codes is None and config.SCOPE_REQUIRED_SEC_TYPES
                .intersection(self.sec_types)):
            self.parser.error(
                f"--sec-type {' '.join(sorted(config.SCOPE_REQUIRED_SEC_TYPES))} "
                "needs an explicit --codes scope (only the important "
                "stocks are used for computation — pass --codes important, "
                "or --codes all to run the whole universe deliberately)")

    def header_fields(self) -> dict:
        return {
            "tables": TABLES,
            "sec_types": ", ".join(self.sec_types),
            "scope": self.scope.describe(),
            "mode": ("FORCE (scoped delete + full recompute)"
                     if self.args.force
                     else "archive (full source-vs-DB comparison, "
                          "missing sessions only)"
                     if self.args.archive
                     else "incremental (missing sessions + newest refresh)"),
        }

    async def run(self) -> None:
        t0 = time.time()
        force = bool(self.args.force)

        logger.info("=" * 78)
        logger.info("  HOLIDAY STUDY  (%s mode)  sec_types=%s",
                    "FORCE" if force
                    else "archive" if self.args.archive else "incremental",
                    ",".join(self.sec_types))
        logger.info("=" * 78)

        # ---- [1/3] the closure calendar --------------------------------
        # Derived whole on every run from the published table; the
        # audit is a SOURCE read (lag-gated read conn), the writes stay
        # on the write conn.
        calendar = MarketCalendar.from_published_calendar()
        counts = calendar.counts()
        logger.info(
            "[calendar] %s .. %s: %s sessions, %s closures — %s weekend / "
            "%s short_holiday / %s long_holiday event(s) (%s bridged)",
            calendar.coverage_start, calendar.coverage_end,
            f"{counts['sessions']:,}", f"{counts['closures']:,}",
            f"{counts['weekends']:,}", f"{counts['short_holiday']:,}",
            f"{counts['long_holiday']:,}", f"{counts['bridged']:,}")
        await self._audit_calendar(calendar)
        store = HolidayStore(self.conn)
        written = await store.write_calendar(
            calendar.events, calendar.day_rows(), force=force)
        logger.info(
            "[calendar] wrote %s event row(s) (%s stale pruned), %s day "
            "row(s) (%s stale pruned).",
            f"{written.events:,}", f"{written.pruned_events:,}",
            f"{written.days:,}", f"{written.pruned_days:,}")

        # ---- [2/3] the study slices ------------------------------------
        for sec_type in self.sec_types:
            await self._run_sec_type(sec_type, calendar, store, force, t0)

        # ---- [3/3] identity ---------------------------------------------
        await self.upsert_identity(
            ANALYSIS_NAME, ANALYSIS_NAME, ANALYSIS_DESCRIPTION)
        logger.info("[done] %.1fs.", time.time() - t0)

    # -- pieces ------------------------------------------------------------

    async def _audit_calendar(self, calendar: MarketCalendar) -> None:
        """The published calendar against the sessions the stock bars
        recorded inside its coverage. A closure the calendar lacks
        leaves sessions mis-tagged, so it is a caution row; a calendar
        session with no bar at all is logged (data holes are the
        morning checks' domain)."""
        reference = await HolidayStudySources.fetch_reference_sessions(
            self.read_conn, calendar.coverage_start, calendar.coverage_end)
        audit = calendar.audit(reference)
        if audit.ok:
            logger.info("[calendar] audit: %s.", audit.summary())
            return
        logger.warning("[calendar] audit: %s.", audit.summary())
        if audit.data_not_in_calendar:
            self._caution(
                "published trading calendar misses recorded A-share "
                "sessions",
                detail={
                    "sessions": [d.isoformat() for d in
                                 audit.data_not_in_calendar[:60]],
                    "n_sessions": len(audit.data_not_in_calendar),
                    "calendar_file":
                        "database/sql/static/holiday_calendar/cn.json",
                    "note": "sessions the bars hold but the calendar "
                            "calls closed — the holiday study cannot "
                            "tag them; add the missing closure's "
                            "neighbors / correct the entry",
                })

    async def _run_sec_type(
        self, sec_type: str, calendar: MarketCalendar,
        store: HolidayStore, force: bool, t0: float,
    ) -> None:
        """One sec_type's slice: the PASSED code scope -> the session
        plan -> the cross-section + turnover reads -> the frame -> the
        upsert."""
        sec_code = SEC_TYPE_CODE[sec_type]
        scope_code = CODE_SCOPE_CODE[self.scope.kind]
        tag = f"[{sec_type}/{self.scope.kind}]"
        codes = await self.scope.resolve(self.read_conn, sec_type)
        logger.info("%s scope: %s — %s code(s).",
                    tag, self.scope.describe(), f"{len(codes):,}")
        if not codes:
            logger.info("%s no codes — skipping.", tag)
            return
        sources = HolidayStudySources(self.read_conn, sec_type, codes)
        source_sessions = await sources.fetch_source_sessions()
        beyond = [d for d in source_sessions if d > calendar.coverage_end]
        if beyond:
            self._warn_calendar_exhausted(calendar, beyond)
        # only the sessions the published calendar holds (an index-scope
        # read also carries the overseas indices' off-calendar dates)
        calendar_sessions = [
            d for d in source_sessions if d in calendar.session_set]
        if not calendar_sessions:
            logger.info("%s no session inside the calendar coverage — "
                        "skipping.", tag)
            return
        have = await store.study_sessions(sec_code, scope_code)
        # --archive (user-directed 2026-12-16): the planner's own
        # session diff IS the archive comparison — a FULL-HISTORY
        # source-vs-target key compare (the source calendar the sec_type's
        # bars table carries vs the (sec_type, scope) slice of
        # analysis.holiday_study_days) at the slice's own grain; the
        # rendered comparison views cannot bind the slice key
        # (sec_type, scope), so the engine is not substituted. Archive
        # computes EXACTLY the missing sessions (refresh_sessions=0 — the
        # newest-N rewrite is the incremental staleness hedge, not a
        # missing key) and REPORTS db-only sessions below, never deletes.
        # The satellite calendar tables ride the same dates (re-derived
        # whole on every run regardless).
        archive = bool(getattr(self.args, "archive", False))
        plan = SessionPlanner.plan(
            calendar_sessions, have, force=force,
            refresh_sessions=0 if archive else config.REFRESH_SESSIONS)
        if archive and not force:
            db_only = sorted(have - set(calendar_sessions))
            if db_only:
                logger.info(
                    "%s [archive] %d session(s) stored but not in the "
                    "source calendar (db-only, report-only): %s .. %s",
                    tag, len(db_only), db_only[0], db_only[-1])
        if force:
            n_del = await store.purge_study_scope(sec_code, scope_code)
            logger.info("%s force: deleted %s row(s) of the slice.",
                        tag, f"{n_del:,}")
        elif plan.is_noop:
            logger.info("%s %s.", tag, plan.summary())
            return
        logger.info("%s %s.", tag, plan.summary())

        lo = plan.candidates[0] - timedelta(days=config.AMT_LOOKBACK_DAYS)
        cross = await sources.fetch_cross_section(list(plan.candidates))
        turnover = await sources.fetch_turnover(lo)
        logger.info("%s %s cross-section row(s), %s turnover row(s).",
                    tag, f"{cross.n_rows:,}", f"{turnover.n_rows:,}")
        grid = [d for d in calendar.sessions if d >= lo]
        frame = ScopeSessionFrame(
            cross, turnover, grid, sec_code, scope_code).build()
        rows = sanitize_for_db_insert(
            frame, numeric_cols=STUDY_FLOAT_COLUMNS,
            round_to=None, date_cols=["date"])
        n = await store.write_study_rows(rows)
        logger.info("%s wrote %s row(s) (%.1fs).",
                    tag, f"{n:,}", time.time() - t0)
        summary = await self.conn.fetchrow(f"""
            SELECT COUNT(*) AS n_rows, MIN(date) AS first_date,
                   MAX(date) AS last_date
              FROM {HolidayStore.STUDY_TABLE}
             WHERE sec_type = $1 AND scope = $2
        """, sec_code, scope_code)
        if summary:
            logger.info(
                "%s %s row(s) now, %s .. %s.", tag,
                f"{summary['n_rows']:,}", summary["first_date"],
                summary["last_date"])

    # -- cautions ------------------------------------------------------------

    def _warn_calendar_exhausted(
        self, calendar: MarketCalendar, beyond: list[date],
    ) -> None:
        """Source sessions past the published calendar's last day cannot
        be placed against any holiday."""
        logger.warning(
            "the published trading calendar ends %s — %s source "
            "session(s) beyond it (%s ..) are left out of the study",
            calendar.coverage_end, f"{len(beyond):,}", beyond[0])
        self._caution(
            "published trading calendar ended — holiday study skips the "
            "newer sessions",
            detail={
                "calendar_end": calendar.coverage_end.isoformat(),
                "n_sessions": len(beyond),
                "first_session": beyond[0].isoformat(),
                "calendar_file":
                    "database/sql/static/holiday_calendar/cn.json",
                "note": "add the next year's State Council schedule to "
                        "the holiday calendar (each January)",
            })

    @staticmethod
    def _caution(title: str, *, detail: dict) -> None:
        """One warning row on the Cautions tab (recurring issues dedupe
        onto one open row); drained before the step ends."""
        from _common import caution_log

        caution_log.record(
            "service", "warning", title,
            dedupe_key=f"{ANALYSIS_NAME}:{title}", detail=detail)
        caution_log.flush()


def main() -> None:
    HolidayStudyAnalysis().execute()


if __name__ == "__main__":
    main()
