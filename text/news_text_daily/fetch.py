"""Input reads for text.news_text_daily (sql_views tree
text/news_text_daily/) — the :class:`NewsTextDailySource` reader.

Dates land as epoch float8 (the cudf DB-read convention) and stay in
int64 DAY-NUMBER space through the compute — the conversion to real
dates happens once at the write boundary (epoch_col_to_dt64). The
calendar-roll helpers live in text._common.calendar_roll (shared with
the coverage audit step).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.build_commons import rec_cols
from _common.df_utils import host_array
from _common.sql_views import render_sql_view
from text._common.calendar_roll import day_number_to_date, day_numbers
from text.news_text_daily.config import PROVIDER_TYPE_CLASS, PRODUCED_KINDS

_VIEW_ROOT = "text/news_text_daily/"

# Each read's column contract (SELECT order): the typed scaffold an EMPTY
# result keeps, so downstream column access sees a typed empty frame
# instead of KeyError-ing on a columnless one (rec_cols returns {} for no
# rows — the 2026-11-21 'date_epoch' crash while the digestion source was
# mid-rebuild).
_SCORED_COLUMNS: dict[str, str] = {
    "news_id": "int64", "date_epoch": "float64",
    "sentiment_level": "float64", "provider_type": "int64",
}
_COVERAGE_COLUMNS: dict[str, str] = {
    "date_epoch": "float64", "industry_id": "object", "n_articles": "int64",
}
_CALENDAR_COLUMNS: dict[str, str] = {"date_epoch": "float64"}
_TONE_COLUMNS: dict[str, str] = {
    "date_epoch": "float64", "pos_mentions": "float64",
    "neg_mentions": "float64",
}
_DAY_COLUMNS: dict[str, str] = {"date_epoch": "float64"}


def _rows_frame(rows, dtypes: dict[str, str]) -> pd.DataFrame:
    """DB rows -> DataFrame carrying the read's column contract — a
    non-empty result materializes as-is (the cudf DB-read boundary); an
    EMPTY one keeps the typed scaffold instead of a columnless frame."""
    cols = rec_cols(rows)
    if cols:
        return pd.DataFrame(cols)
    return pd.DataFrame({c: pd.Series(dtype=d) for c, d in dtypes.items()})


def _day_column(df: pd.DataFrame) -> pd.DataFrame:
    """date_epoch (float8 epoch seconds) -> ``day`` (int64 day number)."""
    df["day"] = day_numbers(df["date_epoch"])
    return df.drop(columns=["date_epoch"])


class NewsTextDailySource:
    """The pipeline's reads, one method per sql_view template."""

    def __init__(self, conn) -> None:
        self._conn = conn

    async def scored_articles(self, from_day: int) -> pd.DataFrame:
        """Digested articles about the market (non-fake, non-blocked
        origin) from from_day on: ``news_id`` / ``day`` /
        ``sentiment_level`` / ``source_class`` (the news_source_class
        code mapped off the origin's provider_type)."""
        view = render_sql_view(
            _VIEW_ROOT + "daily_articles",
            from_date=day_number_to_date(from_day),
        )
        rows = await self._conn.fetch(view.sql, *view.params)
        df = _day_column(_rows_frame(rows, _SCORED_COLUMNS))
        df["source_class"] = df["provider_type"].map(PROVIDER_TYPE_CLASS)
        return df.drop(columns=["provider_type"])

    async def calendar_days(self) -> np.ndarray:
        """The SSE Composite trading calendar as a sorted HOST int64
        day-number array (the alignment core's left operand — unwrapped
        once)."""
        view = render_sql_view(
            _VIEW_ROOT + "index_calendar", index_code="000001")
        rows = await self._conn.fetch(view.sql, *view.params)
        days = day_numbers(_rows_frame(rows, _CALENDAR_COLUMNS)["date_epoch"])
        return np.sort(host_array(days).astype("int64"))

    async def keyword_tone(self) -> pd.DataFrame:
        """Daily up-family minus down-family kw_market mentions on the
        NATURAL-day grid (``day`` / ``tone``; non-trading days roll
        forward downstream). Days with no matview row read 0."""
        from _common.labels import KW_MARKET_CODE

        pos_codes = [
            KW_MARKET_CODE[k] for k in ("px_up", "sharp_up", "rebound")
        ]
        neg_codes = [
            KW_MARKET_CODE[k]
            for k in ("px_dn", "sharp_dn", "pullback", "break_dn")
        ]
        view = render_sql_view(
            _VIEW_ROOT + "keyword_tone",
            pos_codes=pos_codes,
            neg_codes=neg_codes,
        )
        rows = await self._conn.fetch(view.sql, *view.params)
        df = _day_column(_rows_frame(rows, _TONE_COLUMNS))
        tone = df["pos_mentions"].fillna(0.0) - df["neg_mentions"].fillna(0.0)
        out = pd.DataFrame({"day": df["day"], "tone": tone})
        return out.groupby("day", as_index=False).sum()

    async def coverage_days(self, from_day: int) -> pd.DataFrame:
        """The article-day probe: text.news_coverage_audit rows (per
        trading day, industry; '000001' = the whole-market rollup) —
        already calendar-rolled by the audit, so NO roll_to_calendar
        pass here."""
        view = render_sql_view(
            _VIEW_ROOT + "coverage_audit",
            from_date=day_number_to_date(from_day),
        )
        rows = await self._conn.fetch(view.sql, *view.params)
        return _day_column(_rows_frame(rows, _COVERAGE_COLUMNS))

    async def existing_days(self) -> set[int]:
        """The trading days the produced scope kinds already cover
        (legacy scope kinds' rows deliberately do not count)."""
        view = render_sql_view(
            _VIEW_ROOT + "existing_days", scope_kinds=list(PRODUCED_KINDS))
        rows = await self._conn.fetch(view.sql, *view.params)
        days = day_numbers(_rows_frame(rows, _DAY_COLUMNS)["date_epoch"])
        return set(host_array(days).astype("int64").tolist())
