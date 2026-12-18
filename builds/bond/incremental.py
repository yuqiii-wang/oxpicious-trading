"""builds.bond.incremental — the per-table missing-date scope of the debt
build (builds.bond.pipeline).

The debt family's incremental unit is ONE LEAF TABLE's own dates — never
the shared stats.debt_calendar date set (the session calendar; the
yield-curve identity stats.debt_identity rides the same rule over its
own (curve, session) keys — builds/bond/curve_identity.py). The calendar
carries one row per published session of ANY debt source, and the sources
advance it on their own clocks (ChinaBond's evening curve, the 11:00 SHIBOR
fixing, the 11:30 repo fixings, the PBoC's ~09:00 bulletins). A gate keyed
on the calendar therefore reads a session as loaded the moment the FIRST
source delivers it: a source that arrives later — a chunk fetched before
its fixing was published, a blocked download, a bulletin marked empty
before it existed — could never land. stats.debt_shibor sat without
2026-11-27 for exactly this reason while the calendar, the treasury curve
and the repo fixings held it (2026-11-28 study).

Each leaf instead diffs its OWN frame dates against its OWN table
(:func:`_common.pre_check_and_load.find_missing_dates` — the sanctioned
inline existence check against the pipeline's own target table) and
writes the rows whose date the table lacks.

PATH-DEPENDENT leaves restate forward. Two leaves carry columns a later
stored row derives from an EARLIER source row: stats.debt_repo
(``repo_cumulative`` is a running sum over the whole OMO history) and
stats.debt_omo (``omo_rate_1d`` on overnight-only days reads the running
7-day policy rate). Filling an INTERIOR hole there would leave every later
stored row stale — a cumulative that silently jumps at the seam — so when
the missing set reaches behind a date the table already holds, the scope
writes from the earliest missing date to the end of the frame.

cudf layout: a scope holds plain Python dates only; ``mask`` is host
numpy over ONE unwrapped date column (the pipeline unwraps at this write
boundary, as it always did) — nothing here rides a frame.
"""
from __future__ import annotations

from datetime import date
from typing import Iterable, Optional

import numpy as np
from pydantic import BaseModel, Field

from _common.pre_check_and_load import find_missing_dates


class LeafScope(BaseModel):
    """What one debt leaf table's run writes."""

    table: str = Field(description="The schema-qualified leaf table.")
    path_dependent: bool = Field(
        default=False,
        description="A later stored row depends on an earlier source row "
                    "(the repo cumulative, the overnight rate) — an interior "
                    "backfill restates forward.")
    missing_dates: set[date] = Field(
        default_factory=set,
        description="Frame dates the table lacks — interior holes and the "
                    "frontier alike.")
    restate_from: Optional[date] = Field(
        default=None,
        description="The earliest INTERIOR backfill of a path-dependent "
                    "leaf: every frame row from this date on is rewritten. "
                    "None = only the missing dates.")
    allowed_dates: Optional[frozenset[date]] = Field(
        default=None,
        description="The leaf's WRITABLE dates — the session-filtered frame "
                    "dates the scope was resolved from. A DERIVED frame can "
                    "carry non-session rows (the repo lifecycle's maturity "
                    "legs land on calendar dates, holidays and weekends "
                    "included): the forward restatement rides the RAW frame "
                    "and must never write those — the calendar FK parent "
                    "(stats.debt_calendar) holds sessions only. None = the "
                    "frame's own dates are the write set.")

    @property
    def is_empty(self) -> bool:
        return not self.missing_dates

    def mask(self, days: np.ndarray, upper: Optional[date] = None) -> np.ndarray:
        """Which rows of a host datetime64[D] date array this scope writes.

        The missing dates, plus — for an interior backfill of a
        path-dependent leaf — everything from ``restate_from`` up to
        ``upper`` (a CLI ``--end-date`` caps a restatement at the requested
        window; None runs it to the end of the frame), intersected with the
        leaf's ``allowed_dates`` when set (the repo lifecycle's non-session
        maturity legs stay outside every write)."""
        if self.is_empty:
            return np.zeros(days.shape, dtype=bool)
        keep = np.isin(days, np.asarray(sorted(self.missing_dates),
                                         dtype="datetime64[D]"))
        if self.restate_from is not None:
            keep |= days >= np.datetime64(self.restate_from, "D")
            if upper is not None:
                keep &= days <= np.datetime64(upper, "D")
        if self.allowed_dates is not None:
            # 2026-12-16: the first interior backfill of stats.debt_repo
            # (the deep-history OMO delivery reached 2018 back) wrote the
            # raw frame's weekend/holiday maturity legs and died on
            # fk_debt_repo_date — the restate branch must respect the
            # same session filter the scope's dates already carry.
            keep &= np.isin(days, np.asarray(sorted(self.allowed_dates),
                                             dtype="datetime64[D]"))
        return keep

    @classmethod
    async def resolve(cls, conn, table: str, frame_dates: Iterable[date], *,
                      path_dependent: bool = False,
                      forced: Optional[date] = None) -> "LeafScope":
        """Diff ``frame_dates`` against the table's own dates.

        ``forced`` (``--date`` mode) bypasses the diff: the forced date is
        written whenever the frame holds it, present in the table or not.
        The interior test needs no extra query — a frame date the table
        already holds (one outside the missing set) that sits after the
        earliest missing date IS the stored row the backfill would stale."""
        dates = set(frame_dates)
        if forced is not None:
            missing = {forced} & dates
        else:
            missing = await find_missing_dates(conn, table, dates)
        restate_from: Optional[date] = None
        if path_dependent and missing:
            earliest = min(missing)
            if any(d > earliest for d in dates - missing):
                restate_from = earliest
        return cls(table=table, path_dependent=path_dependent,
                   missing_dates=missing, restate_from=restate_from,
                   allowed_dates=frozenset(dates))
