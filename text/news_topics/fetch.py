"""Input reads for text.news_topics (sql_views tree text/news_topics/) —
the :class:`NewsTopicsSource` reader.

Dates land as epoch float8 (the cudf DB-read convention) and stay in
int64 DAY-NUMBER space through the compute — the conversion to real
dates happens once at the write boundary (epoch_col_to_dt64). The
calendar-roll helper lives in text._common.calendar_roll (shared with
the news_audit coverage step and the news-text panel).

Source-table reads (the calendar, the keyword rows, the article-day
probe) ride the run's routed READ connection; the own-target read (the
days the panel already covers) stays on the write connection.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict

from _common.build_commons import rec_cols
from _common.df_utils import host_array
from _common.sql_views import render_sql_view
from text._common.calendar_roll import day_number_to_date, day_numbers
from text.news_topics.config import (
    CALENDAR_INDEX_CODE,
    DOWN_FAMILY,
    TOPIC_KIND_BY_CATEGORY_TYPE,
    UP_FAMILY,
)

_VIEW_ROOT = "text/news_topics/"

# Each read's column contract (SELECT order): the typed scaffold an EMPTY
# result keeps, so downstream column access sees a typed empty frame
# instead of KeyError-ing on a columnless one (rec_cols returns {} for no
# rows).
_ROW_COLUMNS: dict[str, str] = {
    "news_id": "int64", "date_epoch": "float64", "keyword": "object",
    "n_count": "int64", "category_type": "int64", "industry_id": "object",
    "category_code": "float64",
}
_EPOCH_COLUMNS: dict[str, str] = {"date_epoch": "float64"}

_ROWS_COLUMNS = ["news_id", "day", "topic_id", "kw_id", "n_count"]
_TOPIC_COLUMNS = ["topic_id", "topic_kind", "industry_id", "category_code"]
_TOPIC_DTYPES = {
    "topic_id": "int64", "topic_kind": "int64", "industry_id": "object",
    "category_code": "float64",
}


def _rows_frame(rows, dtypes: dict[str, str]) -> pd.DataFrame:
    """DB rows -> DataFrame carrying the read's column contract — a
    non-empty result materializes as-is (the cudf DB-read boundary); an
    EMPTY one keeps the typed scaffold instead of a columnless frame."""
    cols = rec_cols(rows)
    if cols:
        return pd.DataFrame(cols)
    return pd.DataFrame({c: pd.Series(dtype=d) for c, d in dtypes.items()})


def _empty_keyword_rows() -> KeywordRows:
    return KeywordRows(
        rows=pd.DataFrame({c: pd.Series(dtype="int64") for c in _ROWS_COLUMNS}),
        topics=pd.DataFrame({c: pd.Series(dtype=d) for c, d in _TOPIC_DTYPES.items()}),
        keywords=pd.DataFrame({
            "kw_id": pd.Series(dtype="int64"),
            "keyword": pd.Series(dtype="object"),
        }),
        up_kw_ids=[], dn_kw_ids=[])


class KeywordRows(BaseModel):
    """The keyword rows of a run, already reduced to int codes: ``rows``
    is one line per (article, keyword, mapped topic) — ``topics`` the
    topic lookup (topic_id -> kind / identity), ``keywords`` the keyword
    lookup (kw_id -> keyword)."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    rows: pd.DataFrame      # news_id / day / topic_id / kw_id / n_count
    topics: pd.DataFrame    # topic_id / topic_kind / industry_id / category_code
    keywords: pd.DataFrame  # kw_id / keyword
    up_kw_ids: list[int]    # keywords carrying an up-family kw_market row
    dn_kw_ids: list[int]    # keywords carrying a down-family kw_market row


class NewsTopicsSource:
    """The pipeline's reads, one method per sql_view template."""

    def __init__(self, read_conn, conn) -> None:
        self._read = read_conn
        self._conn = conn

    async def calendar_days(self) -> np.ndarray:
        """The SSE Composite trading calendar as a sorted HOST int64
        day-number array (the alignment core's left operand — unwrapped
        once)."""
        view = render_sql_view(
            _VIEW_ROOT + "index_calendar", index_code=CALENDAR_INDEX_CODE)
        rows = await self._read.fetch(view.sql, *view.params)
        days = day_numbers(_rows_frame(rows, _EPOCH_COLUMNS)["date_epoch"])
        return np.sort(host_array(days).astype("int64"))

    async def keyword_rows(self, from_day: int) -> KeywordRows:
        """Every keyword row of the basis from from_day on, factorized to
        int codes: a TOPIC is one keyword_maps category (kind + its
        industry_id or code), a keyword one distinct word. The up / down
        family memberships read off the kw_market rows of the same fetch."""
        view = render_sql_view(
            _VIEW_ROOT + "keyword_rows",
            from_date=day_number_to_date(from_day))
        rows = await self._read.fetch(view.sql, *view.params)
        df = _rows_frame(rows, _ROW_COLUMNS)
        if df.empty:
            return _empty_keyword_rows()

        df["day"] = day_numbers(df.pop("date_epoch"))
        kind = df["category_type"].map(
            TOPIC_KIND_BY_CATEGORY_TYPE).astype("int64").to_numpy()
        industry = df["industry_id"].fillna("").to_numpy()
        code = df["category_code"].fillna(-1.0).astype("int64")
        # host-built identity key: the kind plus its industry id or code
        tail = np.where(
            kind == 0, industry, code.astype(str).to_numpy()).astype(object)
        key = (pd.Series(kind.astype(str), index=df.index) + "|"
               + pd.Series(tail, index=df.index))
        topic_id, _ = pd.factorize(key)
        df["topic_id"] = topic_id
        kw_id, kw_unique = pd.factorize(df["keyword"].to_numpy())
        df["kw_id"] = kw_id

        # one lookup line per topic: its FIRST occurrence's identity
        first = pd.Series(np.arange(len(df))).groupby(df["topic_id"]).first()
        at = first.to_numpy()
        is_industry = kind[at] == 0
        topics = pd.DataFrame({
            "topic_id": np.arange(len(at), dtype="int64"),
            "topic_kind": kind[at],
            "industry_id": np.where(is_industry, industry[at], None),
            "category_code": np.where(is_industry, np.nan,
                                      df["category_code"].to_numpy()[at]),
        })
        keywords = pd.DataFrame({
            "kw_id": np.arange(len(kw_unique), dtype="int64"),
            "keyword": kw_unique,
        })

        market = df["category_type"].to_numpy() == 1
        market_code = df["category_code"].fillna(-1.0).astype("int64").to_numpy()
        up_kw_ids = sorted(set(kw_id[market & np.isin(market_code, UP_FAMILY)].tolist()))
        dn_kw_ids = sorted(set(kw_id[market & np.isin(market_code, DOWN_FAMILY)].tolist()))

        out = df[_ROWS_COLUMNS].reset_index(drop=True)
        return KeywordRows(
            rows=out, topics=topics, keywords=keywords,
            up_kw_ids=up_kw_ids, dn_kw_ids=dn_kw_ids)

    async def article_days(self, from_day: int, cal_days: np.ndarray) -> set[int]:
        """The article-day probe: publish dates carrying keyword rows of
        the basis, rolled forward to trading days — the days the panel
        must cover."""
        view = render_sql_view(
            _VIEW_ROOT + "article_days",
            from_date=day_number_to_date(from_day))
        rows = await self._read.fetch(view.sql, *view.params)
        days = np.sort(host_array(
            day_numbers(_rows_frame(rows, _EPOCH_COLUMNS)["date_epoch"])
        ).astype("int64"))
        pos = cal_days.searchsorted(days, side="left")
        ok = pos < len(cal_days)
        return set(cal_days[pos[ok]].tolist())

    async def existing_days(self) -> tuple[set[int], set[int]]:
        """The panel's own coverage: -> (ledger days, covered days). The
        ledger days are every trading day the day ledger holds a row for;
        the covered days those with at least one article. A zero-article
        row is an UNCOVERED day (no digested, non-blocked article reached
        the basis) — it stays a target until its articles arrive."""
        view = render_sql_view(_VIEW_ROOT + "existing_days")
        rows = await self._conn.fetch(view.sql, *view.params)
        frame = _rows_frame(rows, {"date_epoch": "float64",
                                   "n_articles": "int64"})
        days = host_array(day_numbers(frame["date_epoch"])).astype("int64")
        ledger = set(days.tolist())
        covered = set(days[np.asarray(frame["n_articles"]) > 0].tolist())
        return ledger, covered
