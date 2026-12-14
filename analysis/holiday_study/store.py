"""The holiday study's writer (analysis.holiday_study.store) — the three
target tables' writes on the run's WRITE connection: the calendar tables
(upsert + stale-row prune, or truncate under --force) and the study
table's (sec_type, scope) slice (scoped purge under --force, upsert
otherwise). Class-first: :class:`HolidayStore` owns the table names and
the action-file names; the row-dict writes ride the ``_common.db_commons``
bulk helpers, the custom scoped deletes the ``database/sql_writes/``
action files — never inline SQL."""
from __future__ import annotations

from datetime import date
from typing import Sequence

from pydantic import BaseModel

from _common.db_commons import (
    bulk_upsert_async,
    get_existing_keys_async,
    truncate_table_async,
)
from _common.sql_views import render_sql_view
from _common.sql_writes import render_sql_write
from analysis.holiday_study.calendar import HolidayEvent
from analysis.holiday_study.data_definitions import HolidayDayRow


class CalendarWrite(BaseModel):
    """What one run wrote into the two calendar tables."""

    events: int
    days: int
    pruned_events: int
    pruned_days: int


def _deleted(status: str | None) -> int:
    """The row count of an asyncpg DELETE status tag."""
    try:
        return int(status.rsplit(" ", 1)[-1]) if status else 0
    except ValueError:
        return 0


class HolidayStore:
    """The pipeline's writer, conn-scoped to one run."""

    EVENTS_TABLE = "analysis.holiday_events"
    DAYS_TABLE = "analysis.holiday_days"
    STUDY_TABLE = "analysis.holiday_study_days"

    _EVENTS_PRUNE = "analysis/holiday_study/store/holiday_events/prune_stale"
    _DAYS_PRUNE = "analysis/holiday_study/store/holiday_days/prune_stale"
    _STUDY_PURGE = (
        "analysis/holiday_study/store/holiday_study_days/purge_scope")
    _TARGET_SESSIONS = (
        "analysis/holiday_study/incremental/target_sessions")

    def __init__(self, conn) -> None:
        self._conn = conn

    # -- the calendar tables ------------------------------------------------

    async def write_calendar(
        self,
        events: Sequence[HolidayEvent],
        days: Sequence[HolidayDayRow],
        *,
        force: bool,
    ) -> CalendarWrite:
        """Upsert the freshly derived closures and session contexts.
        ``--force`` truncates both tables first; otherwise the keys the
        target holds but the derivation no longer carries are pruned
        after the upsert (a corrected calendar entry must not leave a
        phantom closure or session behind)."""
        stale_events: list[date] = []
        stale_days: list[date] = []
        if force:
            await truncate_table_async(self._conn, self.EVENTS_TABLE)
            await truncate_table_async(self._conn, self.DAYS_TABLE)
        else:
            have_events = await get_existing_keys_async(
                self._conn, self.EVENTS_TABLE, ["start_date"])
            have_days = await get_existing_keys_async(
                self._conn, self.DAYS_TABLE, ["date"])
            stale_events = sorted(
                {key[0] for key in have_events}
                - {event.start for event in events})
            stale_days = sorted(
                {key[0] for key in have_days} - {row.date for row in days})
        event_rows = [event.to_row().model_dump() for event in events]
        day_rows = [row.model_dump() for row in days]
        n_events = (await bulk_upsert_async(
            self._conn, self.EVENTS_TABLE, event_rows,
            key_columns=["start_date"]) if event_rows else 0)
        n_days = (await bulk_upsert_async(
            self._conn, self.DAYS_TABLE, day_rows,
            key_columns=["date"]) if day_rows else 0)
        pruned_events = pruned_days = 0
        if stale_events:
            write = render_sql_write(self._EVENTS_PRUNE, stale_events)
            pruned_events = _deleted(
                await self._conn.execute(write.sql, *write.params))
        if stale_days:
            write = render_sql_write(self._DAYS_PRUNE, stale_days)
            pruned_days = _deleted(
                await self._conn.execute(write.sql, *write.params))
        return CalendarWrite(
            events=n_events, days=n_days,
            pruned_events=pruned_events, pruned_days=pruned_days)

    # -- the study table ------------------------------------------------------

    async def study_sessions(self, sec_code: int, scope_code: int) -> set[date]:
        """The sessions the target already holds for one (sec_type,
        scope) — the incremental plan's target side (own-target read on
        the table's primary key columns)."""
        view = render_sql_view(
            self._TARGET_SESSIONS, sec_type=sec_code, scope=scope_code)
        rows = await self._conn.fetch(view.sql, *view.params)
        return {row["date"] for row in rows}

    async def purge_study_scope(self, sec_code: int, scope_code: int) -> int:
        """``--force``: delete the (sec_type, scope) slice the run is
        about to regenerate."""
        write = render_sql_write(self._STUDY_PURGE, sec_code, scope_code)
        return _deleted(
            await self._conn.execute(write.sql, *write.params))

    async def write_study_rows(self, rows: list[dict]) -> int:
        """Upsert the slice's rows (key: sec_type, scope, date)."""
        if not rows:
            return 0
        return await bulk_upsert_async(
            self._conn, self.STUDY_TABLE, rows,
            key_columns=["sec_type", "scope", "date"])
