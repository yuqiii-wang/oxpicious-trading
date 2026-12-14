"""Row contracts for the holiday / weekend study pipeline (class-first per
oxpicious-dev-conventions — pydantic carriers crossing module
boundaries; they never ride inside frame compute, materializing only at
the write boundary)."""
from __future__ import annotations

from datetime import date
from typing import Optional

from pydantic import BaseModel


class HolidayEventRow(BaseModel):
    """One analysis.holiday_events row (grain: the closure's start date).
    Mirrors database/sql/analysis/holiday_events.sql; EVENTS_COLUMNS
    derives from the field order so the carrier->row contract stays
    single-sourced. kind / name / name_to carry static.label_dim codes."""

    start_date: date
    end_date: date
    kind: int
    name: Optional[int] = None
    name_to: Optional[int] = None
    calendar_days: int
    closed_sessions: int
    blocks: int
    span_days: int
    prev_session: date
    next_session: date


class HolidayDayRow(BaseModel):
    """One analysis.holiday_days row (grain: the trading session).
    Mirrors database/sql/analysis/holiday_days.sql; DAYS_COLUMNS derives
    from the field order."""

    date: date
    weekday: int
    to_kind: Optional[int] = None
    to_name: Optional[int] = None
    to_offset: Optional[int] = None
    to_start: Optional[date] = None
    from_kind: Optional[int] = None
    from_name: Optional[int] = None
    from_offset: Optional[int] = None
    from_start: Optional[date] = None
    in_long_span: bool


class HolidayStudyDayRow(BaseModel):
    """One analysis.holiday_study_days row (grain: sec_type, scope,
    session). Mirrors database/sql/analysis/holiday_study_days.sql;
    STUDY_COLUMNS / STUDY_FLOAT_COLUMNS derive from the field order."""

    sec_type: int
    scope: int
    date: date
    n_codes: Optional[int] = None
    up_ratio: Optional[float] = None
    down_ratio: Optional[float] = None
    median_ret: Optional[float] = None
    mean_ret: Optional[float] = None
    trimmed_mean_ret: Optional[float] = None
    turnover: Optional[float] = None
    amt_vs_ma20: Optional[float] = None


# The DB column orders (the carriers' / frame's write-boundary contract).
EVENTS_COLUMNS: list[str] = list(HolidayEventRow.model_fields.keys())
DAYS_COLUMNS: list[str] = list(HolidayDayRow.model_fields.keys())
STUDY_COLUMNS: list[str] = list(HolidayStudyDayRow.model_fields.keys())

# float64 frame columns of the study frame (everything except the two
# SMALLINT codes, the date and the int count — sanitize_for_db_insert
# must never float-coerce an integer DB column).
STUDY_FLOAT_COLUMNS: list[str] = [
    name for name in STUDY_COLUMNS
    if name not in ("sec_type", "scope", "date", "n_codes")
]
