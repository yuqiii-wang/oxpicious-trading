"""DebtCurveRef — data definition: one classified ChinaBond yield curve.

How the identity build reads a row of the debt-type classification
(static.debt_classification — database/sql/static/debt_classification/
debt_classification.sql): the curve's key and display name, and its LINK
to the yield rows — ``credit_curve``, the key its stats.debt_credit_curve
rows carry, or None for the treasury curve (the wide stats.debt_treasury).
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class DebtCurveRef(BaseModel):
    """A curve as the classification names it (not a DB row of any table
    the build writes — a read-side carrier)."""

    code: str = Field(description="The curve key (static.debt_classification.code).")
    name: str = Field(description="The curve's display name.")
    credit_curve: Optional[int] = Field(
        description="The 'credit_curve' label code the curve's "
                    "stats.debt_credit_curve rows carry; None = the treasury "
                    "curve (no key — its rows are the wide stats.debt_treasury).")
