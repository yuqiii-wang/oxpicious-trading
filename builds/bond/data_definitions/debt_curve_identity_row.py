"""DebtCurveIdentityRow — data definition: one stats.debt_identity row.

Which ChinaBond yield curve published on which trading session, with the
curve's name (database/sql/stats/debt_identity.sql) — the sibling of
index_identity / etf_identity / macro_identity (code, date, name)."""

from __future__ import annotations

import datetime as dt
from typing import ClassVar

from pydantic import BaseModel, Field


class DebtCurveIdentityRow(BaseModel):
    """One (curve, session) of the yield-curve identity: the treasury curve
    ('cgb') or one of the credit curves, on a session it published. The
    curve's name is carried from its static.debt_classification row (a
    logical reference by code). Grain: curve x session."""

    # The table's primary key (database/sql/stats/debt_identity.sql) —
    # the upsert's conflict target.
    KEY_COLUMNS: ClassVar[list[str]] = ["code", "date"]

    date: dt.date = Field(description="The session — a stats.debt_calendar date.")
    code: str = Field(
        description="Curve key = static.debt_classification.code: 'cgb' for "
                    "the treasury curve (stats.debt_treasury), a credit_curve "
                    "label ('mtn_aaa' …) for the curves of "
                    "stats.debt_credit_curve.")
    name: str = Field(
        description="The curve's display name carried from "
                    "static.debt_classification.name (中债国债收益率曲线 / "
                    "中债中短期票据收益率曲线(AAA)).")


# The DB column order (the table's DDL order).
OUT_COLUMNS: list[str] = ["date", "code", "name"]
