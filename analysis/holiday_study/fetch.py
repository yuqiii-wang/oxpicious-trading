"""Fetch layer for analysis.holiday_study — the per-sec_type source reads
through the SQL-view templates under
database/sql_views/analysis/holiday_study/. Class-first: one fetcher
class owning the sec_type + code scope; the sec_type's own source tables
ride as fragment args (the pipeline config's SEC_TYPE_SOURCES mapping).
Frames carry epoch float8 dates (the cudf-safe DB-read convention)
converted at the frame boundary via epoch_col_to_dt64; the session
lists stay plain python dates (host-side set arithmetic, no frame).
Every frame comes back in a :class:`SourceFrame` with its row count
taken host-side BEFORE the frame exists — an emptiness / length probe
on a cudf.pandas frame (``.empty`` / ``len``) pays an Index.__len__
fallback, which this pipeline keeps at zero."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pandas as pd

from _common.build_commons import rec_cols
from _common.df_utils import epoch_col_to_dt64
from _common.sql_views import frag, render_sql_view
from analysis.holiday_study import config

CROSS_COLUMNS = ["date", "n_codes", "up", "down", "median_ret",
                 "mean_ret", "trimmed_mean_ret"]
TURNOVER_COLUMNS = ["date", "turnover"]


@dataclass(frozen=True)
class SourceFrame:
    """One source read: its frame and the row count the SQL returned."""

    frame: pd.DataFrame
    n_rows: int

    @property
    def is_empty(self) -> bool:
        return self.n_rows == 0


def _frame_of(columns: list[str]) -> pd.DataFrame:
    """The column-only frame of an empty read."""
    return pd.DataFrame(columns=columns)


class HolidayStudySources:
    """The pipeline's source readers for one sec_type + code scope
    (constructed with the run's lag-gated read connection)."""

    def __init__(self, conn, sec_type: str, codes: list[str]) -> None:
        self.conn = conn
        self.sec_type = sec_type
        self.codes = list(codes)
        self.spec = config.SEC_TYPE_SOURCES[sec_type]

    async def fetch_source_sessions(self) -> list[date]:
        """Every date at least one scoped code carries a bar for."""
        view = render_sql_view(
            "analysis/holiday_study/source_sessions",
            bars_table=frag(self.spec.bars_table), codes=self.codes)
        rows = await self.conn.fetch(view.sql, *view.params)
        return [r["date"] for r in rows]

    async def fetch_cross_section(
        self, dates: list[date],
    ) -> SourceFrame:
        """The scope's cross-section per candidate session — [date,
        n_codes, up, down, median_ret, mean_ret, trimmed_mean_ret]
        (returns in percent)."""
        if not dates:
            return SourceFrame(frame=_frame_of(CROSS_COLUMNS), n_rows=0)
        view = render_sql_view(
            "analysis/holiday_study/cross_section_daily",
            bars_table=frag(self.spec.bars_table),
            ret_col=frag(self.spec.ret_col),
            codes=self.codes, dates=list(dates))
        rows = await self.conn.fetch(view.sql, *view.params)
        cols = rec_cols(rows)
        if not cols:
            return SourceFrame(frame=_frame_of(CROSS_COLUMNS), n_rows=0)
        cols["date"] = epoch_col_to_dt64(cols.pop("date_epoch"))
        return SourceFrame(
            frame=pd.DataFrame(cols, columns=CROSS_COLUMNS),
            n_rows=len(rows))

    async def fetch_turnover(self, lo: date) -> SourceFrame:
        """The scope's total trading amount per session from ``lo`` on —
        [date, turnover] (yuan)."""
        view = render_sql_view(
            "analysis/holiday_study/turnover_daily",
            amt_table=frag(self.spec.amt_table), codes=self.codes, lo=lo)
        rows = await self.conn.fetch(view.sql, *view.params)
        cols = rec_cols(rows)
        if not cols:
            return SourceFrame(frame=_frame_of(TURNOVER_COLUMNS), n_rows=0)
        cols["date"] = epoch_col_to_dt64(cols.pop("date_epoch"))
        return SourceFrame(
            frame=pd.DataFrame(cols, columns=TURNOVER_COLUMNS),
            n_rows=len(rows))

    @staticmethod
    async def fetch_reference_sessions(
        conn, lo: date, hi: date,
    ) -> list[date]:
        """The A-share session axis as the STOCK bars table recorded it
        inside [lo, hi] — what the published calendar is audited
        against (the whole universe's dates, never one code's)."""
        view = render_sql_view(
            "analysis/holiday_study/reference_sessions", lo=lo, hi=hi)
        rows = await conn.fetch(view.sql, *view.params)
        return [r["date"] for r in rows]
