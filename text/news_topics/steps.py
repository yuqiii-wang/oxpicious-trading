"""Steps for text.news_topics — the keyword-presence panel builder + write.

Compute layout (a CPU-only pipeline — text-scale frames, plain pandas):
the calendar-aligned keyword rows are aggregated in ONE grouped pass per
grain (per (day, topic), per (day, topic, keyword), per day), each
result pivoted to a wide (trading day x topic / pair) frame so the
trailing baselines, the z scores, the trend levels and the streaks run
as whole-frame columnar ops (rolling / cumsum / where-chains — no
per-topic loop). Label strings never ride the compute: int topic /
keyword codes do, and the small lookup frames attach the identity once,
after the long frames are assembled. Dates materialize once at the write
boundary (epoch_col_to_dt64 -> sanitize's date_cols branch).

THE SANCTIONED HOST CORES are the calendar ALIGNMENT of the keyword rows
(text._common.calendar_roll.roll_to_calendar — a searchsorted gather on
the unwrapped host day-number array) and the factorization of the
topic / keyword identities at the fetch boundary (fetch.py).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict

from _common.db_commons import copy_frame_chunked_async
from _common.df_utils import epoch_col_to_dt64
from _common.sql_writes import render_sql_write
from text._common.calendar_roll import SECONDS_PER_DAY, day_number_to_date
from text.news_topics.config import (
    BASE_WINDOW,
    KIND_INDUSTRY,
    LEVEL_BURST,
    LEVEL_ELEVATED,
    LEVEL_NONE,
    LEVEL_STRONG,
    MIN_OBS,
    SD_FLOOR,
    SHARE_SD_FLOOR,
    STREAK_FROM_LEVEL,
    TABLE_DAYS,
    TABLE_KEYWORDS,
    TABLE_PRESENCE,
    TREND_BURST,
    TREND_ELEVATED,
    TREND_STRONG,
)

_WRITE_ROOT = "text/news_topics/steps/"

_DAYS_COLUMNS = ["date", "n_articles", "n_keywords", "n_topics",
                 "base_articles", "z"]
_DAYS_NUMERIC = ["n_articles", "n_keywords", "n_topics",
                 "base_articles", "z"]

_PRESENCE_COLUMNS = [
    "date", "topic_kind", "industry_id", "category_code", "n_articles",
    "n_mentions", "n_keywords", "share", "base_articles", "z", "share_z",
    "trend_level", "streak_days", "n_up_articles", "n_dn_articles",
]
#: The identity columns that are an int on SOME rows and NULL on others
#: (a topic is an industry OR a coded family) — nullable ints at the
#: emit boundary only.
_PRESENCE_NULLABLE_INT = ["category_code", "n_up_articles", "n_dn_articles"]
_PRESENCE_INT = ["topic_kind", "n_articles", "n_mentions", "n_keywords",
                 "trend_level", "streak_days"]
_PRESENCE_FLOAT = ["share", "base_articles", "z", "share_z"]

_KEYWORD_COLUMNS = [
    "date", "topic_kind", "industry_id", "category_code", "keyword",
    "n_articles", "n_mentions", "base_articles", "z",
]
_KEYWORD_NULLABLE_INT = ["category_code"]
_KEYWORD_INT = ["topic_kind", "n_articles", "n_mentions"]
_KEYWORD_FLOAT = ["base_articles", "z"]


class TopicPanelInput(BaseModel):
    """What the step builds from — the pipeline's shared fetches (the
    keyword rows already calendar-aligned)."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    days: np.ndarray            # sorted int64 trading-day numbers (the day grid)
    rows: pd.DataFrame          # news_id / day / topic_id / kw_id / n_count
    topics: pd.DataFrame        # topic_id / topic_kind / industry_id / category_code
    keywords: pd.DataFrame      # kw_id / keyword
    up_kw_ids: list[int]
    dn_kw_ids: list[int]
    target_days: set[int]       # trading-day numbers the run must write


class TopicPanelResult(BaseModel):
    """The built panel: the day ledger, the topic rows and the keyword
    rows of the target days — real dates, ready for the writer."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    days: pd.DataFrame
    presence: pd.DataFrame
    keywords: pd.DataFrame
    target_days: list[int]      # sorted int64 day numbers of the run
    n_articles: int
    n_topics: int


class TrailingBaseline(BaseModel):
    """The trailing baseline of one wide count frame: the expected count
    and the z of the day's own value against the window BEFORE it."""

    model_config = ConfigDict(frozen=True)

    window: int = BASE_WINDOW
    min_obs: int = MIN_OBS
    sd_floor: float = SD_FLOOR

    def build(self, counts: pd.DataFrame,
              valid: np.ndarray) -> tuple[pd.DataFrame, pd.DataFrame]:
        """-> (base, z). ``counts`` is (trading day x series); an
        UNCOVERED day (valid False) reads NaN — no articles is missing
        coverage, not zero interest — and is skipped by the window. The
        z runs on the sqrt scale (a count's variance grows with its mean;
        the sqrt makes the sd comparable between a 1-a-day and a
        20-a-day topic), the day ITSELF excluded from its baseline."""
        x = counts.astype("float64")
        if not valid.all():
            # DataFrame.where takes NO broadcasting: the day mask must
            # arrive at the frame's own (day x series) shape
            x = x.where(np.broadcast_to(valid[:, None], x.shape))
        prior = x.shift(1)
        base = prior.rolling(self.window, min_periods=self.min_obs).mean()
        sx = np.sqrt(prior)
        mu = sx.rolling(self.window, min_periods=self.min_obs).mean()
        sd = sx.rolling(self.window, min_periods=self.min_obs).std()
        z = (np.sqrt(x) - mu) / np.maximum(sd, self.sd_floor)
        return base, z


def _trend_level(z: pd.DataFrame, n: pd.DataFrame) -> np.ndarray:
    """The trend level matrix: the highest (z cut, article floor) rung
    the day clears, else 0. A NaN z (no baseline yet) clears nothing."""
    zz = z.to_numpy(dtype="float64", na_value=np.nan)
    nn = n.to_numpy(dtype="float64", na_value=np.nan)
    level = np.full(zz.shape, LEVEL_NONE, dtype="int64")
    for code, (z_cut, min_n) in (
        (LEVEL_ELEVATED, TREND_ELEVATED),
        (LEVEL_BURST, TREND_BURST),
        (LEVEL_STRONG, TREND_STRONG),
    ):
        level = np.where((zz >= z_cut) & (nn >= min_n), code, level)
    return level


def _streak(level: np.ndarray) -> np.ndarray:
    """Consecutive rows at or above STREAK_FROM_LEVEL through each row
    (the cumulative-sum-minus-last-reset identity — no per-column loop)."""
    burst = pd.DataFrame(level >= STREAK_FROM_LEVEL)
    total = burst.cumsum()
    reset = total.where(~burst).ffill().fillna(0)
    return (total - reset).to_numpy().astype("int64")


def _wide(s: pd.Series, index: pd.Index, columns: pd.Index,
          fill: float | None = None) -> pd.DataFrame:
    """A (day, id)-indexed aggregate -> the full (day x id) grid; absent
    cells stay NaN, or read ``fill`` where the absence means zero."""
    out = s.unstack().reindex(index=index, columns=columns).astype("float64")
    return out if fill is None else out.fillna(fill)


def _with_dates(frame: pd.DataFrame) -> pd.DataFrame:
    """Materialize the real dates at the write boundary: day numbers ->
    epoch seconds -> datetime64[us] (one epoch_col_to_dt64 host pass)."""
    out = frame.copy()
    out["date"] = epoch_col_to_dt64(
        out.pop("day").astype("float64") * SECONDS_PER_DAY,
        unit="us",
        index=out.index,
    )
    return out


class TopicPresenceStep:
    """Build + write the three panel tables for the target trading days:
    the day ledger, the topic rows and the keyword rows."""

    title = "text.news_topics panel"

    def __init__(
        self,
        baseline: TrailingBaseline | None = None,
        share_baseline: TrailingBaseline | None = None,
    ) -> None:
        self.baseline = baseline or TrailingBaseline()
        self.share_baseline = share_baseline or TrailingBaseline(
            sd_floor=SHARE_SD_FLOOR)

    def build(self, panel: TopicPanelInput) -> TopicPanelResult:
        index = pd.Index(np.asarray(panel.days, dtype="int64"), name="day")
        rows = panel.rows
        n_topics = len(panel.topics)
        topic_cols = pd.Index(np.arange(n_topics), name="topic_id")

        # ---- day ledger: the corpus's attention volume
        articles = rows.drop_duplicates(["day", "news_id"])
        n_day = (articles.groupby("day").size().reindex(index)
                 .fillna(0).astype("int64"))
        n_kw_day = (rows.groupby("day")["kw_id"].nunique().reindex(index)
                    .fillna(0).astype("int64"))
        n_topics_day = (rows.groupby("day")["topic_id"].nunique().reindex(index)
                        .fillna(0).astype("int64"))
        valid = n_day.to_numpy() > 0
        day_base, day_z = self.baseline.build(
            pd.DataFrame({"n": n_day.astype("float64")}), valid)

        # ---- topic presence (one grouped pass per aggregate)
        per_topic = rows.groupby(["day", "topic_id"])
        pairs = rows.drop_duplicates(["day", "topic_id", "news_id"])
        n_art = _wide(pairs.groupby(["day", "topic_id"]).size(),
                      index, topic_cols, fill=0.0)
        n_men = _wide(per_topic["n_count"].sum(), index, topic_cols, fill=0.0)
        n_kws = _wide(per_topic["kw_id"].nunique(), index, topic_cols, fill=0.0)
        # axis=0 is NOT optional: a bare frame / series matches the
        # series on the frame's COLUMNS (the day numbers would be joined
        # into the topic columns)
        with np.errstate(divide="ignore", invalid="ignore"):
            share = n_art.div(n_day, axis=0).replace([np.inf, -np.inf], np.nan)
        base, z = self.baseline.build(n_art, valid)
        _, share_z = self.share_baseline.build(share, valid)

        level = _trend_level(z, n_art)
        streak = _streak(level)

        # ---- up-talk / down-talk inside the INDUSTRY topics' articles:
        # the topic's articles joined to the articles carrying an up- /
        # down-family market word, then counted per (day, topic)
        up = pd.DataFrame(0.0, index=index, columns=topic_cols)
        dn = pd.DataFrame(0.0, index=index, columns=topic_cols)
        industry_ids = set(panel.topics.loc[
            panel.topics["topic_kind"] == KIND_INDUSTRY, "topic_id"].tolist())
        if industry_ids:
            ip = pairs[pairs["topic_id"].isin(industry_ids)]
            for kw_ids, col in ((panel.up_kw_ids, "has_up"),
                                (panel.dn_kw_ids, "has_dn")):
                if kw_ids:
                    art = rows.loc[rows["kw_id"].isin(set(kw_ids)),
                                   ["day", "news_id"]].drop_duplicates()
                    ip = ip.merge(art.assign(**{col: 1.0}),
                                  on=["day", "news_id"], how="left")
                    ip[col] = ip[col].fillna(0.0)
            if "has_up" in ip.columns:
                up = _wide(ip.groupby(["day", "topic_id"])["has_up"].sum(),
                           index, topic_cols, fill=0.0)
            if "has_dn" in ip.columns:
                dn = _wide(ip.groupby(["day", "topic_id"])["has_dn"].sum(),
                           index, topic_cols, fill=0.0)
        is_industry = panel.topics["topic_kind"].to_numpy() == KIND_INDUSTRY
        non_industry = topic_cols[~is_industry]
        if len(non_industry):
            # no underlying industry -> no talk-direction reading (NULL,
            # never a 0 that reads as "balanced")
            up[non_industry] = np.nan
            dn[non_industry] = np.nan

        # ---- the long topic frame on the FULL grid; a topic's cells
        # start at its FIRST appearance (cells before it carry no reading)
        long = pd.DataFrame({
            "n_articles": n_art.stack(),
            "n_mentions": n_men.stack(),
            "n_keywords": n_kws.stack(),
            "share": share.stack(),
            "base_articles": base.stack(),
            "z": z.stack(),
            "share_z": share_z.stack(),
            "trend_level": pd.DataFrame(level, index=index, columns=topic_cols).stack(),
            "streak_days": pd.DataFrame(streak, index=index, columns=topic_cols).stack(),
            "n_up_articles": up.stack(),
            "n_dn_articles": dn.stack(),
        }).reset_index()
        appeared = n_art.cumsum().to_numpy() > 0
        keep = appeared[index.get_indexer(long["day"]), long["topic_id"].to_numpy()]
        presence = long[keep].merge(panel.topics, on="topic_id", how="left")
        presence = presence[presence["day"].isin(panel.target_days)]
        presence = presence.sort_values(["day", "topic_id"], kind="stable").reset_index(drop=True)

        # ---- keyword grain: the words that carried each topic
        kg = (rows.groupby(["day", "topic_id", "kw_id"])
              .agg(n_articles=("news_id", "nunique"),
                   n_mentions=("n_count", "sum"))
              .reset_index())
        kg["pair_id"] = kg.groupby(["topic_id", "kw_id"], sort=True).ngroup()
        pair_cols = pd.Index(np.arange(int(kg["pair_id"].max()) + 1), name="pair_id")
        by_pair = kg.set_index(["day", "pair_id"])
        kw_n = _wide(by_pair["n_articles"], index, pair_cols)
        kw_m = _wide(by_pair["n_mentions"], index, pair_cols, fill=0.0)
        kw_base, kw_z = self.baseline.build(kw_n.fillna(0.0), valid)
        # a cell (day, keyword-in-topic) is a row ONLY where the keyword
        # fired — stack() KEEPS the NaN cells under pandas 3, so the
        # never-fired cells of the full grid are dropped by hand here
        klong = pd.DataFrame({
            "n_articles": kw_n.where(kw_n.notna()).stack(),
            "n_mentions": kw_m.where(kw_n.notna()).stack(),
            "base_articles": kw_base.where(kw_n.notna()).stack(),
            "z": kw_z.where(kw_n.notna()).stack(),
        }).reset_index()
        klong = klong[klong["n_articles"].notna()
                      & klong["day"].isin(panel.target_days)]
        klong = (klong.merge(kg.drop_duplicates("pair_id")[["pair_id", "topic_id", "kw_id"]],
                             on="pair_id", how="left")
                 .merge(panel.keywords, on="kw_id", how="left")
                 .merge(panel.topics, on="topic_id", how="left"))
        klong = klong.sort_values(["day", "topic_id", "kw_id"], kind="stable").reset_index(drop=True)

        days_out = pd.DataFrame({
            "day": index,
            "n_articles": n_day.to_numpy(),
            "n_keywords": n_kw_day.to_numpy(),
            "n_topics": n_topics_day.to_numpy(),
            "base_articles": day_base["n"].to_numpy(),
            "z": day_z["n"].to_numpy(),
        })
        days_out = days_out[days_out["day"].isin(panel.target_days)].reset_index(drop=True)

        # ints ONLY from here on (the emit boundary): the wide grids ran
        # float64 (NaN cells), but the writer sends a column's values AS
        # THEY ARE — a float into an INTEGER column is a COPY error, so
        # the count / level columns land as int64 and the two-sided
        # identity columns as nullable Int64
        presence[_PRESENCE_INT] = presence[_PRESENCE_INT].astype("int64")
        presence[_PRESENCE_NULLABLE_INT] = presence[_PRESENCE_NULLABLE_INT].astype("Int64")
        klong[_KEYWORD_INT] = klong[_KEYWORD_INT].astype("int64")
        klong[_KEYWORD_NULLABLE_INT] = klong[_KEYWORD_NULLABLE_INT].astype("Int64")

        targets = sorted(panel.target_days)
        return TopicPanelResult(
            days=_with_dates(days_out),
            presence=_with_dates(presence),
            keywords=_with_dates(klong),
            target_days=targets,
            n_articles=int(len(articles)),
            n_topics=n_topics,
        )

    async def write(self, conn, result: TopicPanelResult) -> dict[str, int]:
        """Purge the recomputed trading days of each table, then COPY the
        new rows in (conflict-free after the purge; chunked by date — the
        bulk-write rule)."""
        target_dates = [day_number_to_date(d) for d in result.target_days]
        written: dict[str, int] = {}
        for table, frame, columns, numeric in (
            (TABLE_DAYS, result.days, _DAYS_COLUMNS,
             _DAYS_NUMERIC),
            (TABLE_PRESENCE, result.presence, _PRESENCE_COLUMNS,
             _PRESENCE_INT + _PRESENCE_FLOAT + _PRESENCE_NULLABLE_INT),
            (TABLE_KEYWORDS, result.keywords, _KEYWORD_COLUMNS,
             _KEYWORD_INT + _KEYWORD_FLOAT + _KEYWORD_NULLABLE_INT),
        ):
            short = table.split(".", 1)[1]
            purge = render_sql_write(
                f"{_WRITE_ROOT}{short}/purge_days", target_dates)
            await conn.execute(purge.sql, *purge.params)
            written[short] = await copy_frame_chunked_async(
                conn, table, frame,
                columns=columns,
                numeric_cols=numeric,
                round_to=4,
                date_cols=["date"],
                partition_key="date",
                label=f"[{self.title}] {short}",
            )
        print(
            f"[{self.title}] {len(result.target_days)} target day(s), "
            f"{result.n_articles:,} articles, {result.n_topics} topics: "
            + ", ".join(f"{k} {v:,} rows" for k, v in written.items()))
        return written
