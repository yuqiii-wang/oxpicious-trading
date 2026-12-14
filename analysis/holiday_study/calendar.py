"""The market-closure calendar of the holiday / weekend study
(analysis.holiday_study.calendar).

The published CN trading calendar (``_common._holidays_and_weekdays`` —
the CN_HOLIDAYS table under database/sql/static/holiday_calendar/) is
turned into the study's three layers:

  closures  every maximal run of closed days between two consecutive
            sessions (:class:`HolidayClosure`)
  events    the closures as the study categorizes them
            (:class:`HolidayEvent`): the plain WEEKEND, a SHORT_HOLIDAY
            (1..4 closed sessions), or a LONG_HOLIDAY — 5+ closed
            sessions, or two holiday closures with fewer than
            ``config.BRIDGE_MAX_GAP_SESSIONS`` sessions between them
            (people take leave to bridge them into one long break and
            are less vigilant across the whole span; user-directed
            2026-12-13)
  days      each coverage session's position against the next / previous
            holiday event (:class:`MarketCalendar.day_rows`) — the
            weekend is periodic and rides the weekday instead

:class:`MarketCalendar.audit` compares the calendar's sessions with the
sessions the bars tables actually hold — the run-time check that the
published table still matches the market.

Class-first pydantic per oxpicious-dev-conventions: the models here are
calendar carriers (a few hundred rows) and never ride inside a frame.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from datetime import date, timedelta
from typing import Callable, Sequence

from pydantic import BaseModel, ConfigDict

from _common._holidays_and_weekdays import (
    CN_HOLIDAYS,
    date_range_forward,
    is_trading_day,
)
from _common.labels import HOLIDAY_KIND_CODE, HOLIDAY_NAME_CODE
from analysis.holiday_study import config
from analysis.holiday_study.data_definitions import (
    HolidayDayRow,
    HolidayEventRow,
)

WEEKEND = "weekend"
SHORT_HOLIDAY = "short_holiday"
LONG_HOLIDAY = "long_holiday"

# the festival a public-holiday closure is named by: the first rule whose
# anchor date the closure's span contains wins (a merged 国庆+中秋
# closure contains Oct 1 and reads as national_day)
_ANCHORS: tuple[tuple[str, tuple[date, ...]], ...] = (
    ("national_day", (date(2001, 10, 1),)),
    ("new_year", (date(2001, 1, 1),)),
    ("labour_day", (date(2001, 5, 1),)),
    ("qingming", (date(2001, 4, 4), date(2001, 4, 5), date(2001, 4, 6))),
)


def _span_contains(start: date, end: date, month: int, day: int) -> bool:
    """Whether [start, end] contains that month/day of either year its
    endpoints may lie in."""
    for year in (start.year, start.year + 1):
        if start <= date(year, month, day) <= end:
            return True
    return False


class HolidayClosure(BaseModel):
    """One maximal run of closed days between two consecutive sessions.
    ``prev_idx`` is the closure's eve, ``next_idx`` the first session
    back — indices into the calendar's session list."""

    model_config = ConfigDict(frozen=True)

    prev_idx: int
    next_idx: int
    prev_session: date
    next_session: date
    start: date
    end: date

    @property
    def calendar_days(self) -> int:
        return (self.end - self.start).days + 1

    @property
    def closed_sessions(self) -> int:
        """Weekdays the market sat out (the A-share market never opens
        on a weekend make-up day — CN_ADJUSTED_WORKDAYS is empty)."""
        return sum(
            1 for i in range(self.calendar_days)
            if (self.start + timedelta(days=i)).weekday() < 5)

    @property
    def name(self) -> str | None:
        return self.festival_of(self.start, self.end)

    @property
    def kind(self) -> str:
        if self.closed_sessions == 0:
            return WEEKEND
        return (LONG_HOLIDAY
                if self.closed_sessions >= config.LONG_MIN_CLOSED_SESSIONS
                else SHORT_HOLIDAY)

    @classmethod
    def festival_of(cls, start: date, end: date) -> str | None:
        """The festival a public-holiday closure belongs to, by its span:
        an anchor date it contains (Oct 1 / Jan 1 / May 1 / Apr 4..6),
        else a Jan-Feb closure is the 春节 golden week, a late-May / June
        one the 端午, a September one the 中秋. None when no rule names
        it."""
        for name, anchors in _ANCHORS:
            if any(_span_contains(start, end, a.month, a.day)
                   for a in anchors):
                return name
        if start.month in (1, 2):
            return "spring_festival"
        if start.month == 6 or (start.month == 5 and start.day >= 20):
            return "dragon_boat"
        if start.month == 9:
            return "mid_autumn"
        return None


class HolidayEvent(BaseModel):
    """A closure as the study categorizes it: one closure, or — under the
    bridging rule — two or more holiday closures joined into one long
    break. ``block_prev_idx`` / ``block_next_idx`` are each block's eve
    and first-session-back indices into the calendar's session list."""

    model_config = ConfigDict(frozen=True)

    start: date
    end: date
    kind: str
    name: str | None
    name_to: str | None
    calendar_days: int
    closed_sessions: int
    prev_session: date
    next_session: date
    block_prev_idx: tuple[int, ...]
    block_next_idx: tuple[int, ...]

    @classmethod
    def of(cls, *closures: HolidayClosure) -> "HolidayEvent":
        """The event of one or more consecutive holiday closures."""
        if not closures:
            raise ValueError("an event needs at least one closure")
        first, last = closures[0], closures[-1]
        # a lone closure keeps its own class (weekend / short / long);
        # bridged closures are ONE long break whatever they were
        kind = (LONG_HOLIDAY if len(closures) > 1 else first.kind)
        return cls(
            start=first.start,
            end=last.end,
            kind=kind,
            name=first.name,
            name_to=last.name if len(closures) > 1 else None,
            calendar_days=sum(c.calendar_days for c in closures),
            closed_sessions=sum(c.closed_sessions for c in closures),
            prev_session=first.prev_session,
            next_session=last.next_session,
            block_prev_idx=tuple(c.prev_idx for c in closures),
            block_next_idx=tuple(c.next_idx for c in closures),
        )

    @property
    def blocks(self) -> int:
        return len(self.block_prev_idx)

    @property
    def bridged(self) -> bool:
        return self.blocks > 1

    @property
    def is_holiday(self) -> bool:
        return self.kind != WEEKEND

    @property
    def span_days(self) -> int:
        return (self.end - self.start).days + 1

    def in_long_span(self, session_idx: int) -> bool:
        """Whether a session sits BETWEEN the blocks of a bridged event
        (neither its pre- nor its post-window)."""
        return (self.bridged
                and self.block_next_idx[0] <= session_idx
                <= self.block_prev_idx[-1])

    def to_row(self) -> HolidayEventRow:
        """The analysis.holiday_events carrier (label codes resolved)."""
        return HolidayEventRow(
            start_date=self.start,
            end_date=self.end,
            kind=HOLIDAY_KIND_CODE[self.kind],
            name=HOLIDAY_NAME_CODE[self.name] if self.name else None,
            name_to=(HOLIDAY_NAME_CODE[self.name_to]
                     if self.name_to else None),
            calendar_days=self.calendar_days,
            closed_sessions=self.closed_sessions,
            blocks=self.blocks,
            span_days=self.span_days,
            prev_session=self.prev_session,
            next_session=self.next_session,
        )


class CalendarAudit(BaseModel):
    """The published calendar against the sessions the bars tables
    hold. ``data_not_in_calendar`` = real sessions the calendar calls
    closed (a closure the published table lacks — or a special closure
    it wrongly carries); ``calendar_not_in_data`` = calendar sessions up
    to the data's frontier with no bar at all (a data hole, or a false
    holiday in the published table)."""

    reference_sessions: int
    data_not_in_calendar: tuple[date, ...]
    calendar_not_in_data: tuple[date, ...]

    @property
    def ok(self) -> bool:
        return not self.data_not_in_calendar and not self.calendar_not_in_data

    def summary(self) -> str:
        if self.ok:
            return (f"calendar matches the {self.reference_sessions:,} "
                    "recorded sessions")
        parts = []
        if self.data_not_in_calendar:
            parts.append(
                f"{len(self.data_not_in_calendar)} recorded session(s) the "
                f"calendar calls closed: "
                f"{[d.isoformat() for d in self.data_not_in_calendar[:12]]}")
        if self.calendar_not_in_data:
            parts.append(
                f"{len(self.calendar_not_in_data)} calendar session(s) with "
                f"no bars: "
                f"{[d.isoformat() for d in self.calendar_not_in_data[:12]]}")
        return "calendar vs recorded sessions MISMATCH — " + "; ".join(parts)


class MarketCalendar:
    """The study's trading calendar: the published holiday table over
    its coverage years, expanded into sessions, closures, events and
    each session's holiday position."""

    def __init__(
        self,
        coverage_start: date,
        coverage_end: date,
        is_session: Callable[[date], bool],
        *,
        lead_in_days: int = config.LEAD_IN_DAYS,
    ) -> None:
        if coverage_end < coverage_start:
            raise ValueError(
                f"coverage end {coverage_end} precedes its start "
                f"{coverage_start}")
        self.coverage_start = coverage_start
        self.coverage_end = coverage_end
        self.is_session = is_session
        self.sessions: list[date] = [
            d for d in date_range_forward(
                coverage_start - timedelta(days=lead_in_days), coverage_end)
            if is_session(d)
        ]
        self.session_set: frozenset[date] = frozenset(
            d for d in self.sessions if d >= coverage_start)
        self.closures: list[HolidayClosure] = self._build_closures()
        self.events: list[HolidayEvent] = self._build_events()

    @classmethod
    def from_published_calendar(cls) -> "MarketCalendar":
        """The calendar the published CN_HOLIDAYS table covers — whole
        calendar years from its earliest to its latest holiday."""
        years = sorted({d.year for d in CN_HOLIDAYS})
        if not years:
            raise RuntimeError(
                "the published holiday calendar is empty — "
                "database/sql/static/holiday_calendar/cn.json")
        return cls(date(years[0], 1, 1), date(years[-1], 12, 31),
                   is_trading_day)

    # -- construction -------------------------------------------------------

    @property
    def _coverage_start_idx(self) -> int:
        return bisect_left(self.sessions, self.coverage_start)

    def _build_closures(self) -> list[HolidayClosure]:
        """Every maximal closed run between consecutive sessions, from
        the coverage's first closure on (the lead-in sessions only give
        that first closure its eve)."""
        sessions = self.sessions
        return [
            HolidayClosure(
                prev_idx=i, next_idx=i + 1,
                prev_session=sessions[i], next_session=sessions[i + 1],
                start=sessions[i] + timedelta(days=1),
                end=sessions[i + 1] - timedelta(days=1),
            )
            for i in range(len(sessions) - 1)
            if (sessions[i + 1] - sessions[i]).days > 1
            and sessions[i] + timedelta(days=1) >= self.coverage_start
        ]

    def _build_events(self) -> list[HolidayEvent]:
        """Closures -> events: weekend closures stand alone; holiday
        closures chain into one long event while fewer than
        BRIDGE_MAX_GAP_SESSIONS sessions separate them."""
        events = [HolidayEvent.of(c) for c in self.closures
                  if c.kind == WEEKEND]
        group: list[HolidayClosure] = []
        for closure in (c for c in self.closures if c.kind != WEEKEND):
            if group and (closure.prev_idx - group[-1].next_idx + 1
                          >= config.BRIDGE_MAX_GAP_SESSIONS):
                events.append(HolidayEvent.of(*group))
                group = []
            group.append(closure)
        if group:
            events.append(HolidayEvent.of(*group))
        events.sort(key=lambda e: e.start)
        return events

    # -- views --------------------------------------------------------------

    @property
    def holiday_events(self) -> list[HolidayEvent]:
        """The public-holiday events (weekends excluded), by date."""
        return [e for e in self.events if e.is_holiday]

    def counts(self) -> dict[str, int]:
        """How many of each the calendar holds (the run header)."""
        holidays = self.holiday_events
        return {
            "sessions": len(self.session_set),
            "closures": len(self.events),
            "weekends": sum(e.kind == WEEKEND for e in self.events),
            "short_holiday": sum(e.kind == SHORT_HOLIDAY for e in holidays),
            "long_holiday": sum(e.kind == LONG_HOLIDAY for e in holidays),
            "bridged": sum(e.bridged for e in holidays),
        }

    def day_rows(self) -> list[HolidayDayRow]:
        """Each coverage session's context row: the weekday, and the
        class / festival / session-offset of the next and the previous
        public-holiday event (to_offset 1 = its eve, from_offset 1 =
        the first session back)."""
        holidays = self.holiday_events
        eves = [e.block_prev_idx[0] for e in holidays]
        backs = [e.block_next_idx[-1] for e in holidays]
        bridged = [e for e in holidays if e.bridged]
        rows: list[HolidayDayRow] = []
        for i in range(self._coverage_start_idx, len(self.sessions)):
            d = self.sessions[i]
            j_to = bisect_left(eves, i)
            to = holidays[j_to] if j_to < len(holidays) else None
            j_from = bisect_right(backs, i) - 1
            frm = holidays[j_from] if j_from >= 0 else None
            rows.append(HolidayDayRow(
                date=d,
                weekday=d.weekday(),
                to_kind=HOLIDAY_KIND_CODE[to.kind] if to else None,
                to_name=HOLIDAY_NAME_CODE[to.name]
                if to and to.name else None,
                to_offset=to.block_prev_idx[0] - i + 1 if to else None,
                to_start=to.start if to else None,
                from_kind=HOLIDAY_KIND_CODE[frm.kind] if frm else None,
                from_name=HOLIDAY_NAME_CODE[frm.name]
                if frm and frm.name else None,
                from_offset=i - frm.block_next_idx[-1] + 1 if frm else None,
                from_start=frm.start if frm else None,
                in_long_span=any(e.in_long_span(i) for e in bridged),
            ))
        return rows

    def audit(self, reference_sessions: Sequence[date]) -> CalendarAudit:
        """Compare the calendar's coverage sessions with the sessions a
        bars table recorded (the stock bars' dates — the A-share session
        axis). Only sessions up to the data's own frontier are demanded
        of the data: the calendar reaches into the future."""
        reference = sorted(set(reference_sessions))
        if not reference:
            return CalendarAudit(
                reference_sessions=0,
                data_not_in_calendar=(), calendar_not_in_data=())
        frontier = reference[-1]
        recorded = set(reference)
        return CalendarAudit(
            reference_sessions=len(reference),
            data_not_in_calendar=tuple(
                d for d in reference if d not in self.session_set),
            calendar_not_in_data=tuple(
                d for d in self.sessions
                if self.coverage_start <= d <= frontier and d not in recorded
            ),
        )
