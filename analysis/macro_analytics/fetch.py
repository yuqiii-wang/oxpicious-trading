"""Fetch layer for analysis.macro_analytics — the pipeline's source frames
read through the SQL-view templates under
database/sql_views/analysis/macro_analytics/fetch/. Class-first: one
fetcher class owning the connection + config. Dates carry the
epoch-float8 DB-read convention, converted at the frame boundary via
epoch_col_to_dt64 (datetime64[us], cudf-clean); every numeric column is
``::float8`` at the SQL source."""
from __future__ import annotations

from typing import Sequence

import pandas as pd

from _common.build_commons import rec_cols
from _common.df_utils import epoch_col_to_dt64
from _common.sql_views import render_sql_view
from analysis.macro_analytics import config

_VIEW_ROOT = "analysis/macro_analytics/fetch/"


class MacroSources:
    """The pipeline's source readers — every source is a full-history
    frame (the analytics are point-in-time over the whole history).
    Constructed with the run's lag-gated read connection — every fetch is
    a SRC read (stats.* this run never writes)."""

    def __init__(self, conn, cfg: config.MacroAnalyticsConfig) -> None:
        self.conn = conn
        self.cfg = cfg

    # -- public ----------------------------------------------------------

    async def fetch_index_bars(self, codes: Sequence[str]) -> pd.DataFrame:
        """The indices' daily bars — [code, date, open, high, low, close,
        is_ohl_estimated] (stats.index_basic_stats), one row per published
        bar. ``codes`` is the run's PASSED scope
        (``_common.code_scope.CodeScope`` — the full index universe on the
        nightly / dev run); the on-demand single-index run passes its one
        code."""
        return await self._frame(
            "index_bars",
            ["code", "date", "open", "high", "low", "close", "is_ohl_estimated"],
            codes=list(codes))

    async def fetch_us_index(self) -> pd.DataFrame:
        """The US index session closes, wide — [date, spx, ixic, dxy]
        (stats.us_index; each row carries its US trade date)."""
        return await self._wide("us_index", self.cfg.us_index_series)

    async def fetch_us_treasury(self) -> pd.DataFrame:
        """The US Treasury par yields and the 2s10s spread — [date, us2,
        us10, d2s10s] (stats.us_treasury, the US banking-day calendar)."""
        return await self._frame(
            "us_treasury", ["date", *self.cfg.us_treasury_series])

    async def fetch_macro_daily(self) -> pd.DataFrame:
        """The global commodity / crypto and the SGE session closes, wide
        — [date, gc, si, cl, btc, au9999, ag9999]
        (stats.macro_basic_stats)."""
        return await self._wide("macro_daily", self.cfg.macro_daily_series)

    async def fetch_cgb_curve(self) -> pd.DataFrame:
        """The ChinaBond treasury curve — [date, cb_10y, cb_30y]
        (stats.debt_treasury, one row per curve date with a 10Y)."""
        return await self._frame("cgb_curve", ["date", "cb_10y", "cb_30y"])

    async def fetch_omo_7d_rate(self) -> pd.DataFrame:
        """The 7D OMO operation days — [date, omo_rate_7d]
        (stats.debt_omo; the policy events' event series)."""
        return await self._frame("omo_7d_rate", ["date", "omo_rate_7d"])

    async def fetch_repo_fixing(self) -> pd.DataFrame:
        """The DR007 fixing — [date, fdr_007]
        (stats.debt_repo_fixing)."""
        return await self._frame("repo_fixing", ["date", "fdr_007"])

    async def fetch_repo_outstanding(self) -> pd.DataFrame:
        """The reverse-repo outstanding balance — [date, repo_cumulative]
        (stats.debt_repo, 亿元)."""
        return await self._frame("repo_outstanding", ["date", "repo_cumulative"])

    # -- shared ----------------------------------------------------------

    async def _frame(self, view: str, columns: list[str], **args) -> pd.DataFrame:
        """Render one fetch template, run it, build the frame in
        ``columns`` order (the epoch date column converted in place)."""
        rendered = render_sql_view(_VIEW_ROOT + view, **args)
        rows = await self.conn.fetch(rendered.sql, *rendered.params)
        if not rows:
            return pd.DataFrame(columns=columns)
        cols = rec_cols(rows)
        if "date_epoch" in cols:
            cols["date"] = epoch_col_to_dt64(cols.pop("date_epoch"))
        return pd.DataFrame(cols, columns=columns)

    async def _wide(self, view: str, series: dict[str, str]) -> pd.DataFrame:
        """A long ``[code, date, close]`` source pivoted to one column per
        series — ``[date, <series name>...]`` — by as many small merges
        as there are series (no ``pivot``: a series' holes stay NaN on
        the union calendar)."""
        long = await self._frame(view, ["code", "date", "close"],
                                 codes=list(series.values()))
        out: pd.DataFrame | None = None
        for name, source_code in series.items():
            part = long.loc[long["code"] == source_code, ["date", "close"]]
            part = part.rename(columns={"close": name}).reset_index(drop=True)
            out = part if out is None else out.merge(part, on="date", how="outer")
        if out is None:
            return pd.DataFrame(columns=["date", *series])
        return out.sort_values("date").reset_index(drop=True)

