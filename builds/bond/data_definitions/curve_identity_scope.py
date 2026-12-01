"""CurveIdentityScope — data definition: what one build run writes to the
debt family's identity tables.

The curve-side twin of builds.bond.incremental.LeafScope: each table diffs
its OWN keys against the source — the session calendar its dates, the
yield-curve identity its (curve, session) pairs."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

from builds.bond.data_definitions.debt_curve_identity_row import DebtCurveIdentityRow


class CurveIdentityScope(BaseModel):
    """The missing rows of stats.debt_calendar + stats.debt_identity."""

    calendar_dates: set[date] = Field(
        default_factory=set,
        description="Source sessions stats.debt_calendar holds no row for "
                    "yet (interior holes and the frontier alike).")
    curve_rows: list[DebtCurveIdentityRow] = Field(
        default_factory=list,
        description="(curve, session) rows stats.debt_identity lacks, in "
                    "(date, code) order.")

    @property
    def is_empty(self) -> bool:
        return not self.calendar_dates and not self.curve_rows
