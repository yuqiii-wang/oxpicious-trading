"""DebtCalendarRow — data definition: one stats.debt_calendar row.

The debt family's session calendar (database/sql/stats/debt_calendar.sql):
the date identity every date-keyed debt leaf FKs to. Until 2026-11-29 this
role was stats.debt_identity's — that table is the per-curve (code, date)
identity of the ChinaBond yield curves now (debt_curve_identity_row)."""

from __future__ import annotations

import datetime as dt
from typing import ClassVar

from pydantic import BaseModel, Field


class DebtCalendarRow(BaseModel):
    """One published interbank session — advanced by ANY debt source (the
    PBoC's bulletins, SHIBOR, the repo fixings, ChinaBond's curves, LPR),
    incl. the 调休 make-up weekends and the year-end valuation days only
    ChinaBond publishes. Grain: date."""

    # The table's primary key (database/sql/stats/debt_calendar.sql) —
    # the upsert's conflict target.
    KEY_COLUMNS: ClassVar[list[str]] = ["date"]

    date: dt.date = Field(description="The session (PK).")


# The DB column order (the model's field order — the write-boundary contract).
OUT_COLUMNS: list[str] = list(DebtCalendarRow.model_fields.keys())
