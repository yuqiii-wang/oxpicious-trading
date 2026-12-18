"""analysis.smallcap_rotation.fetch — raw-input SQL reads.

Renders the templates under
database/sql_views/analysis/smallcap_rotation/fetch/ at call time —
SQL stays in the files, logic keeps only arg names and row mapping.
All reads ride the lag-gated routed read connection (``read_conn``).
"""
import pandas as pd

from _common.df_utils import epoch_col_to_dt64
from _common.sql_views import render_sql_view

from analysis.smallcap_rotation import config


class SmallcapRotationSources:
    """The study's three source reads: the theme membership, the
    members'+benchmark's closes, and the crowd gauge's online curve."""

    def __init__(self, conn) -> None:
        self.conn = conn

    async def fetch_theme_members(self) -> list[str]:
        """The 中小盘 theme's active index member codes (run-time
        resolution — the classification is the membership's source of
        record)."""
        view = render_sql_view(
            "analysis/smallcap_rotation/fetch/theme_members",
            industry_id=config.THEME_INDUSTRY_ID,
        )
        rows = await self.conn.fetch(view.sql, *view.params)
        return sorted(r["code"] for r in rows)

    async def fetch_closes(self, codes: list[str]) -> pd.DataFrame:
        """Close per (code, date) for the members + the benchmark, one
        datetime64[us]-indexed row per date."""
        view = render_sql_view(
            "analysis/smallcap_rotation/fetch/index_closes",
            codes=codes,
        )
        rows = await self.conn.fetch(view.sql, *view.params)
        df = pd.DataFrame([dict(r) for r in rows])
        if df.empty:
            return pd.DataFrame(columns=["code", "close"])
        df["date"] = epoch_col_to_dt64(df["date_epoch"])
        return df[["code", "date", "close"]]

    async def fetch_crowd(self) -> pd.DataFrame:
        """The gauge pool's crowdedness_score_ma5 series (its own date
        axis — a pool date with no defined score has no row). The pool
        is the LARGE-CAP index (config.LARGE_CAP_CODE)."""
        view = render_sql_view(
            "analysis/smallcap_rotation/fetch/crowd_series",
            code=config.LARGE_CAP_CODE,
        )
        rows = await self.conn.fetch(view.sql, *view.params)
        df = pd.DataFrame([dict(r) for r in rows])
        if df.empty:
            return pd.DataFrame(columns=["score_ma5"])
        df["date"] = epoch_col_to_dt64(df["date_epoch"])
        return df.set_index("date")[["score_ma5"]]

    async def fetch_stored_dates(self) -> set:
        """The target table's stored dates (the incremental planner's
        anti-join side), as python dates."""
        view = render_sql_view("analysis/smallcap_rotation/fetch/stored_dates")
        rows = await self.conn.fetch(view.sql, *view.params)
        return {r["date"] for r in rows}
