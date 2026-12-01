"""Fetch layer for analysis.volatility — the per-sec_type source frames
(daily OHLC bars, 5-minute intraday closes) read through the SQL-view
templates under database/sql_views/analysis/volatility/. Class-first:
one fetcher class owning the sec_type + code scope; the sec_type's own
source tables ride as fragment args (the pipeline config's
SEC_TYPE_SOURCES mapping). All views carry epoch float8 dates (the
cudf-safe DB-read convention) converted at the frame boundary via
epoch_col_to_dt64."""
from __future__ import annotations

import pandas as pd

from _common.build_commons import rec_cols
from _common.code_scope import CodeScope
from _common.df_utils import epoch_col_to_dt64
from _common.sql_views import frag, render_sql_view
from analysis.volatility import config


class VolatilitySources:
    """The pipeline's source readers for one sec_type + code scope."""

    def __init__(self, conn, sec_type: str, codes: list[str]) -> None:
        self.conn = conn
        self.sec_type = sec_type
        self.codes = codes
        self.spec = config.SEC_TYPE_SOURCES[sec_type]

    async def fetch_daily_bars(self) -> pd.DataFrame:
        """Daily OHLC — [code, date, open, high, low, close] (one row
        per (code, date) bar in the sec_type's basic-stats table).
        is_ohl_estimated rows carry O ≈ H ≈ L ≈ C (the range estimators
        degenerate toward close-to-close there; documented in the DDL)."""
        view = render_sql_view(
            "analysis/volatility/daily_bars",
            bars_table=frag(self.spec.bars_table),
            codes=self.codes,
        )
        rows = await self.conn.fetch(view.sql, *view.params)
        if not rows:
            return pd.DataFrame(
                columns=["code", "date", "open", "high", "low", "close"])
        cols = rec_cols(rows)
        cols["date"] = epoch_col_to_dt64(cols.pop("date_epoch"))
        return pd.DataFrame(
            cols, columns=["code", "date", "open", "high", "low", "close"]
        ).sort_values(["code", "date"]).reset_index(drop=True)

    async def fetch_intraday_closes(self) -> pd.DataFrame | None:
        """The day's 5-minute bar closes per (code, date) from the
        sec_type's intraday table, ordered within the session (the SQL
        orders by code, date, time — the frame keeps that order so the
        bar-to-bar diffs are the intra-session returns; the overnight
        gap is excluded by construction). None when the sec_type has no
        intraday table (industry) — the rv leg stays NULL. No rows for
        dates outside the intraday retention window (~90 days)."""
        if self.spec.intraday_table is None:
            return None
        view = render_sql_view(
            "analysis/volatility/intraday_5min_closes",
            intraday_table=frag(self.spec.intraday_table),
            codes=self.codes,
        )
        rows = await self.conn.fetch(view.sql, *view.params)
        if not rows:
            return pd.DataFrame(columns=["code", "date", "close"])
        cols = rec_cols(rows)
        cols["date"] = epoch_col_to_dt64(cols.pop("date_epoch"))
        cols.pop("time_epoch")  # ordering already applied by the SQL
        return pd.DataFrame(
            cols, columns=["code", "date", "close"]
        ).sort_values(["code", "date"]).reset_index(drop=True)

    async def resolve_codes(self, scope: CodeScope) -> list[str]:
        """The run's code scope — the PASSED ``--codes`` value
        (``_common.code_scope.CodeScope``): the default 'all' resolves
        the sec_type's universe at run time (every code with bars in the
        sec_type's own basic-stats table — the universe_codes view; the
        nightly / dev scope since 2026-11-29), 'test' and an explicit
        list resolve through the scope itself."""
        if not scope.is_all:
            return list(await scope.resolve(self.conn, self.sec_type))
        view = render_sql_view(
            "analysis/volatility/universe_codes",
            bars_table=frag(self.spec.bars_table),
        )
        rows = await self.conn.fetch(view.sql, *view.params)
        return [r["code"] for r in rows if r["code"] is not None]
