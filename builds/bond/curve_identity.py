"""builds.bond.curve_identity — the debt family's identity scope.

Two identity tables since 2026-11-29 (ONE date-only table before):

  stats.debt_calendar   the family's SESSION CALENDAR — one row per
                        published interbank session; the FK parent of every
                        date-keyed leaf.
  stats.debt_identity   which ChinaBond YIELD CURVE published on which
                        session, with the curve's name — (code, date), the
                        sibling of index_identity / etf_identity.

Each table diffs its OWN keys against the source, the rule every debt leaf
follows (builds/bond/incremental.py): the calendar its sessions, the curve
identity its (curve, session) pairs. The calendar's dates are the pipeline's
(the union of every source's sessions); the curve identity's pairs derive
from the two curve frames — the treasury frame × the ``cgb`` key, the credit
frame's (date, credit_curve) pairs — and the curve names come from the
debt-type classification static.debt_classification (the LINK: a curve the
classification does not list has no name, so the build refuses it rather
than writing an unnamed row).

cudf layout: the frames are unwrapped to host ONCE here (the pipeline's
write boundary, as pipeline.py::_host does) — the (date, code) pairs are
read off host numpy arrays; nothing here rides a frame.
"""
from __future__ import annotations

from datetime import date
from typing import Optional

import numpy as np
import pandas as pd

from _common.pre_check_and_load import find_missing_dates, find_missing_keys
from _common.sql_views import render_sql_view
from builds.bond.data_definitions import (
    CurveIdentityScope,
    DebtCalendarRow,
    DebtCurveIdentityRow,
    DebtCurveRef,
)

CALENDAR_TABLE = "stats.debt_calendar"
IDENTITY_TABLE = "stats.debt_identity"
# The sql_views template naming the classified curves (their names + link).
CURVES_VIEW = "builds/bond/curve_identity/classified_curves"
# The identity's key column order — the table's PK (stats.debt_identity).
IDENTITY_KEY_COLUMNS: list[str] = ["date", "code"]

# The treasury curve's key in static.debt_classification — its rows are the
# WIDE stats.debt_treasury (no credit_curve key), so the frame carries no
# code column and the key is attached here.
TREASURY_CODE = "cgb"


def _host(df):
    """Unwrap a cudf-backed frame to host pandas ONCE before numpy reads
    (the pipeline's write-boundary idiom)."""
    return df.to_pandas() if hasattr(df, "to_pandas") else df


def _frame_dates(df, start: str | None, end: str | None) -> set[date]:
    """A frame's ``date`` values as Python dates, clipped to the CLI window
    (builds.bond.pipeline._frame_dates — same host-unwrap + numpy pass)."""
    if df is None or len(df) == 0:
        return set()
    days = np.asarray(_host(df)["date"]).astype("datetime64[D]")
    if start:
        days = days[days >= np.datetime64(start, "D")]
    if end:
        days = days[days <= np.datetime64(end, "D")]
    return set(days.astype(object).tolist())


class CurveIdentityBuilder:
    """Source frames → the identity scope (missing calendar sessions +
    missing (curve, session) rows), named off the classification.

    Holds the CLI window; ``resolve`` diffs both tables against the source,
    ``rows_for`` materializes the typed rows at the write boundary (the
    pipeline hands them to its own COPY/upsert path — the write machinery
    is never reimplemented here).
    """

    def __init__(self, start_date: str | None = None, end_date: str | None = None) -> None:
        self.start_date: Optional[str] = start_date
        self.end_date: Optional[str] = end_date

    # ------------------------------------------------------------------
    # The classification: which curves exist, their names and their link
    # ------------------------------------------------------------------
    @staticmethod
    async def load_curves(conn) -> dict[Optional[int], DebtCurveRef]:
        """The classified curves keyed by their LINK — the credit_curve code
        their stats.debt_credit_curve rows carry, None for the treasury
        curve (read via the sql_views template, never inline SQL)."""
        view = render_sql_view(CURVES_VIEW)
        rows = await conn.fetch(view.sql, *view.params)
        curves = {r["credit_curve"]: DebtCurveRef(code=r["code"], name=r["name"],
                                                  credit_curve=r["credit_curve"])
                  for r in rows}
        if None not in curves:
            raise RuntimeError(
                "static.debt_classification lists no treasury curve (a row "
                "with credit_curve NULL) — stats.debt_identity cannot name "
                "the treasury curve; fix the seed "
                "(database/sql/static/debt_classification/)")
        return curves

    # ------------------------------------------------------------------
    # Source keys
    # ------------------------------------------------------------------
    def curve_keys(self, treasury_df: pd.DataFrame, credit_df: pd.DataFrame,
                   curves: dict[Optional[int], DebtCurveRef]) -> set[tuple[date, str]]:
        """Every (session, curve key) the two curve frames carry, clipped to
        the window — treasury dates × 'cgb', the credit frame's distinct
        (date, credit_curve) pairs mapped through the classification."""
        keys: set[tuple[date, str]] = {
            (d, TREASURY_CODE) for d in _frame_dates(treasury_df, self.start_date, self.end_date)}
        if credit_df is None or len(credit_df) == 0:
            return keys
        host = _host(credit_df)
        days = np.asarray(host["date"]).astype("datetime64[D]")
        codes = np.asarray(host["credit_curve"]).astype("int64")
        if self.start_date:
            keep = days >= np.datetime64(self.start_date, "D")
            days, codes = days[keep], codes[keep]
        if self.end_date:
            keep = days <= np.datetime64(self.end_date, "D")
            days, codes = days[keep], codes[keep]
        for day, code_int in set(zip(days.tolist(), codes.tolist())):
            curve = curves.get(int(code_int))
            if curve is None:
                raise RuntimeError(
                    f"stats.debt_credit_curve carries curve code {code_int} but "
                    f"static.debt_classification lists no such credit_curve — "
                    f"the curve has no name / debt type; add its seed row "
                    f"(database/sql/static/debt_classification/)"
                )
            keys.add((day, curve.code))
        return keys

    # ------------------------------------------------------------------
    # Diff against the two tables
    # ------------------------------------------------------------------
    async def resolve(self, conn, *, session_dates: set[date],
                      treasury_df: pd.DataFrame, credit_df: pd.DataFrame,
                      curves: dict[Optional[int], DebtCurveRef],
                      forced: Optional[date] = None) -> CurveIdentityScope:
        """Diff the source sessions / (curve, session) pairs against
        stats.debt_calendar / stats.debt_identity.

        ``forced`` (``--date`` mode) bypasses the diff: the forced date's
        rows are written whenever the source holds them."""
        source_keys = self.curve_keys(treasury_df, credit_df, curves)
        if forced is not None:
            calendar_new = {forced} & session_dates
            missing_keys = {k for k in source_keys if k[0] == forced}
        else:
            calendar_new = await find_missing_dates(conn, CALENDAR_TABLE, session_dates)
            missing_keys = await find_missing_keys(
                conn, IDENTITY_TABLE, IDENTITY_KEY_COLUMNS, source_keys)
        name_of = {c.code: c.name for c in curves.values()}
        curve_rows = [DebtCurveIdentityRow(date=d, code=c, name=name_of[c])
                      for d, c in sorted(missing_keys)]
        return CurveIdentityScope(calendar_dates=calendar_new, curve_rows=curve_rows)

    # ------------------------------------------------------------------
    # Write-boundary row materialization
    # ------------------------------------------------------------------
    @staticmethod
    def calendar_rows(scope: CurveIdentityScope) -> list[dict]:
        """The scope's stats.debt_calendar rows (date order)."""
        return [DebtCalendarRow(date=d).model_dump() for d in sorted(scope.calendar_dates)]

    @staticmethod
    def identity_rows(scope: CurveIdentityScope) -> list[dict]:
        """The scope's stats.debt_identity rows — the typed carriers dumped
        at the write boundary in the table's column order."""
        return [r.model_dump() for r in scope.curve_rows]
