"""Fetch layer for analysis.debt_analytics — the pipeline's source frames
read through the SQL-view templates under
database/sql_views/analysis/debt_analytics/fetch/. Class-first: one
fetcher class owning the connection + config. Dates carry the
epoch-float8 DB-read convention, converted at the frame boundary via
epoch_col_to_dt64 (datetime64[us], cudf-clean)."""
from __future__ import annotations

from typing import Sequence

import pandas as pd

from _common.build_commons import rec_cols
from _common.df_utils import epoch_col_to_dt64
from _common.sql_views import frag, render_sql_view
from analysis.debt_analytics import config

_VIEW_ROOT = "analysis/debt_analytics/fetch/"


class DebtSources:
    """The pipeline's source readers — every source is a full-history
    frame (the analytics are point-in-time over the whole curve history,
    and the debt family is ~1.7k dates). Constructed with the run's
    lag-gated read connection — every fetch is a SRC read (stats.* /
    other pipelines' analysis.* this run never writes)."""

    def __init__(self, conn, cfg: config.DebtAnalyticsConfig) -> None:
        self.conn = conn
        self.cfg = cfg

    # -- public ----------------------------------------------------------

    async def fetch_calendar(self) -> pd.DataFrame:
        """The debt family's trading dates — [date]."""
        return await self._frame("calendar", ["date"])

    async def fetch_index_pe(self, codes: Sequence[str]) -> pd.DataFrame:
        """The indices' PE — [code, date, pe], one row per published
        positive PE (analysis.pe, sec_type = index). ``codes`` is the
        run's PASSED scope (``_common.code_scope.CodeScope`` — the full
        index universe on the nightly / dev run); the on-demand
        single-index run passes its one code. An index of the scope with
        no positive PE simply yields no premium row."""
        return await self._frame(
            "index_pe", ["code", "date", "pe"],
            codes=list(codes), sec_type=self.cfg.sec_type_index)

    async def fetch_index_close(self, codes: Sequence[str]) -> pd.DataFrame:
        """The indices' daily close — [code, date, close], one row per
        published close (stats.index_basic_stats). ``codes`` as in
        fetch_index_pe."""
        return await self._frame(
            "index_close", ["code", "date", "close"],
            codes=list(codes))

    async def fetch_treasury_curve(self) -> pd.DataFrame:
        """The ChinaBond treasury curve — [date, cb_1y .. cb_30y, cb_all,
        cb_short, cb_long] (the config's fetched treasury columns; PCA and
        Carry slice cfg.curve_columns explicitly)."""
        cols = list(self.cfg.treasury_fetch_columns)
        select_columns = ",\n           ".join(
            f"t.{col}::float8 AS {col}" for col in cols)
        return await self._frame(
            "treasury_curve", ["date", *cols],
            select_columns=frag(select_columns))

    async def fetch_repo_fixing(self) -> pd.DataFrame:
        """The DR007 fixing — [date, funding_rate] (FDR007)."""
        return await self._frame("repo_fixing", ["date", "funding_rate"])

    async def fetch_ncd_1y(self) -> pd.DataFrame:
        """The 1Y NCD curve yields by rating — [date, ncd_aaa_1y,
        ncd_aa_plus_1y, ncd_aa_1y]."""
        codes = dict(self.cfg.ncd_curves)
        return await self._frame(
            "ncd_1y", ["date", "ncd_aaa_1y", "ncd_aa_plus_1y", "ncd_aa_1y"],
            ncd_aaa=codes["ncd_aaa"],
            ncd_aa_plus=codes["ncd_aa_plus"],
            ncd_aa=codes["ncd_aa"],
            tenor=self.cfg.ncd_tenor)

    async def fetch_credit_curves(
        self, tenors: Sequence[int] | None = None,
    ) -> pd.DataFrame:
        """The ChinaBond CREDIT curve yields — long [curve, date, tenor,
        yield_pct] (stats.debt_credit_curve; curve = the classification
        identity key 'mtn_aaa' …). ``tenors`` pins the 'bond_tenor' codes
        (the yield-streaks config's standard {1y, 3y, 5y, 10y}); None —
        the default since 2026-12-01 — keeps EVERY (curve, tenor) pair
        the source publishes (the roof/floor registry's whole tenor
        ladder: the UI's tenor filter reads the registry, never a pinned
        list)."""
        if tenors is None:
            tenor_filter = frag("")
        else:
            joined = ", ".join(str(int(t)) for t in tenors)
            tenor_filter = frag(
                f"AND c.tenor = ANY(ARRAY[{joined}]::smallint[])")
        return await self._frame(
            "credit_curves",
            ["curve", "date", "tenor", "yield_pct"],
            tenor_filter=tenor_filter)

    async def fetch_mlf_tenders(self) -> pd.DataFrame:
        """The single-rate MLF tenders on record — [date, mlf_rate]
        (stats.debt_mlf.mlf_rate)."""
        return await self._frame("mlf_tenders", ["date", "mlf_rate"])

    async def fetch_omo_7d_rate(self) -> pd.DataFrame:
        """The 7D OMO operation days — [date, omo_rate_7d]."""
        return await self._frame("omo_7d_rate", ["date", "omo_rate_7d"])

    async def fetch_us_treasury(self) -> pd.DataFrame:
        """The US Treasury par yields at the matched tenors —
        [date, us_2y, us_5y, us_10y, us_30y] (stats.us_treasury, the US
        banking-day calendar)."""
        return await self._frame(
            "us_treasury",
            ["date", "us_2y", "us_5y", "us_10y", "us_30y"])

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
