"""Steps for text.news_text_daily — the market mood panel builder + write.

Compute layout (a CPU-only pipeline — text-scale frames): the
calendar-aligned scored-article frame is aggregated in ONE grouped pass
per grain (per (source_class, day) for the single classes, per day for
the all-classes row); the trailing curves (z / ewm / day change) run as
whole-series rolling ops on the trading-day-indexed daily frame of each
of the four series (ewm / rolling may log sanctioned pandas fallbacks —
the cuDF-misdiagnosis list names them, not dtype breaches). The ONE
sanctioned host core is the calendar ALIGNMENT of the articles
(text._common.calendar_roll.roll_to_calendar — a searchsorted gather on
the unwrapped host day-number array, a positional gather with no
cuDF-native form). Label strings never ride the compute: the int
news_source_class codes do, and the constant scope identity is attached
once, after the blocks concatenate. Dates materialize once at the write
boundary (epoch_col_to_dt64 -> sanitize_for_db_insert date_cols).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict

from _common.db_commons import bulk_upsert_async
from _common.df_utils import epoch_col_to_dt64, host_array
from _common.df_utils.sanitize import sanitize_for_db_insert
from text._common.calendar_roll import SECONDS_PER_DAY
from text.news_text_daily.config import (
    CLASS_ALL,
    EMA10_HALFLIFE,
    EMA3_HALFLIFE,
    KIND_MARKET,
    LEVEL_MIN_SCORED,
    MARKET_INDEX_CODE,
    SOURCE_CLASSES,
    TABLE,
    Z_MIN_OBS,
    Z_WINDOW,
)

_FRAME_COLUMNS = [
    "day", "source_class", "n_scored", "sent_level", "sent_z",
    "sent_ema3", "sent_ema10", "sent_delta", "kw_tone_z", "scope_kind",
    "scope_code",
]
_ROW_COLUMNS = [
    "date", "scope_kind", "scope_code", "source_class", "n_scored",
    "sent_level", "sent_z", "sent_ema3", "sent_ema10", "sent_delta",
    "kw_tone_z",
]
_LEVEL_COLUMNS = (
    "sent_level", "sent_z", "sent_ema3", "sent_ema10", "sent_delta",
    "kw_tone_z",
)


class MoodPanelInput(BaseModel):
    """What the market step builds from — the pipeline's shared fetches
    (already calendar-aligned)."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    days: np.ndarray        # sorted int64 trading-day numbers (the day grid)
    scored: pd.DataFrame    # day / sentiment_level / source_class
    tone: pd.DataFrame      # day / tone, on NATURAL days
    target_days: set[int]   # trading-day numbers the run must write


class MoodPanelResult(BaseModel):
    """The built panel: one row per (target day, source class)."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    rows: pd.DataFrame
    n_target_days: int
    n_scored_articles: int


class MoodCurves(BaseModel):
    """The trailing curves of one daily mood level — the z, the two ewm
    lines and the day change."""

    model_config = ConfigDict(frozen=True)

    z_window: int = Z_WINDOW
    z_min_obs: int = Z_MIN_OBS
    ema3_halflife: float = EMA3_HALFLIFE
    ema10_halflife: float = EMA10_HALFLIFE

    def z(self, level: pd.Series) -> pd.Series:
        """(level - trailing mean) / std with the day INSIDE its own
        window. A flat or too-short trailing history reads NEUTRAL 0, not
        a hole; a day without a level stays NaN."""
        mu = level.rolling(self.z_window, min_periods=self.z_min_obs).mean()
        sd = level.rolling(self.z_window, min_periods=self.z_min_obs).std()
        z = ((level - mu) / sd.where(sd > 0)).fillna(0.0)
        return z.where(level.notna())

    def build(self, level: pd.Series) -> pd.DataFrame:
        z = self.z(level)
        return pd.DataFrame({
            "sent_z": z,
            "sent_ema3": z.ewm(halflife=self.ema3_halflife, ignore_na=True).mean(),
            "sent_ema10": z.ewm(halflife=self.ema10_halflife, ignore_na=True).mean(),
            "sent_delta": level.diff(),
        })


class TalkToneCurve(BaseModel):
    """The keyword tone cross-check: the daily net tone (up-family minus
    down-family kw_market mentions) rolled FORWARD to the trading days
    like the articles (a weekend's mentions land on Monday), compressed
    by sign(t) * log1p(|t|) so the bearish side keeps its resolution (the
    former clip-at-0 flattened 38% of the days), then z-scored."""

    model_config = ConfigDict(frozen=True)

    z_window: int = Z_WINDOW
    z_min_obs: int = Z_MIN_OBS

    def z(self, tone: pd.DataFrame, days: np.ndarray) -> pd.Series:
        first, last = int(days[0]), int(days[-1])
        by_day = tone.groupby("day")["tone"].sum()
        natural = pd.Index(
            np.arange(first, last + 1, dtype="int64"), name="day")
        # cumulative mentions over the natural days, read off at the
        # trading days: the difference of two trading days is every
        # mention published after the earlier one, through the later one
        cum = by_day.reindex(natural).fillna(0.0).cumsum()
        at = cum.reindex(np.asarray(days, dtype="int64"))
        rolled = at.diff().fillna(at)
        signed = np.sign(rolled) * np.log1p(np.abs(rolled))
        curves = MoodCurves(z_window=self.z_window, z_min_obs=self.z_min_obs)
        return curves.z(signed)


class MarketMoodStep:
    """Build + write the market scope's daily rows — one per source class
    (all / social / official / web) per trading day: the LLM-read
    sentiment level of the day's scored articles, its trailing curves,
    and the keyword tone z on the base (all-classes) row."""

    title = "text.news_text_daily market mood"

    def __init__(
        self,
        curves: MoodCurves | None = None,
        talk: TalkToneCurve | None = None,
    ) -> None:
        self.curves = curves or MoodCurves()
        self.talk = talk or TalkToneCurve()

    def build(self, panel: MoodPanelInput) -> MoodPanelResult:
        index = pd.Index(panel.days, name="day")
        scored = panel.scored
        per_class = scored.groupby(["source_class", "day"])[
            "sentiment_level"].agg(["size", "sum"])
        per_day = scored.groupby("day")["sentiment_level"].agg(["size", "sum"])

        blocks = []
        for source_class in SOURCE_CLASSES:
            hit = (per_class.index.get_level_values("source_class")
                   == source_class)
            totals = (per_day if source_class == CLASS_ALL
                      else per_class[hit].droplevel("source_class"))
            n = totals["size"].reindex(index).fillna(0).astype("int64")
            level = (totals["sum"].reindex(index).astype("float64") / n).where(
                n >= LEVEL_MIN_SCORED
            )
            block = self.curves.build(level)
            block.insert(0, "sent_level", level)
            block.insert(0, "n_scored", n)
            block["kw_tone_z"] = (
                self.talk.z(panel.tone, panel.days)
                if source_class == CLASS_ALL else np.nan
            )
            block.insert(0, "source_class", np.int64(source_class))
            blocks.append(block)

        out = pd.concat(blocks)
        out = out[out.index.isin(list(panel.target_days))]
        out = out.sort_index(kind="stable").reset_index()
        out["scope_kind"] = np.int64(KIND_MARKET)
        out["scope_code"] = MARKET_INDEX_CODE
        out = out[_FRAME_COLUMNS]
        return MoodPanelResult(
            rows=out,
            n_target_days=len(panel.target_days),
            n_scored_articles=len(scored),
        )

    async def write(self, conn, result: MoodPanelResult) -> int:
        rows = self._to_rows(result.rows)
        if not rows:
            print(f"[{self.title}] no target-day rows")
            return 0
        written = await bulk_upsert_async(
            conn, TABLE, rows,
            key_columns=["date", "scope_kind", "scope_code", "source_class"],
        )
        print(
            f"[{self.title}] upserted {written:,} rows "
            f"({result.n_target_days} target day(s) x {len(SOURCE_CLASSES)} "
            f"source classes, {result.n_scored_articles:,} scored articles)"
        )
        return written

    @staticmethod
    def _to_rows(frame: pd.DataFrame) -> list[dict]:
        """Materialize the row dicts for bulk_upsert_async.

        Dates convert at THIS boundary: day numbers -> epoch seconds ->
        datetime64[us] (one epoch_col_to_dt64 host pass) -> python dates
        via sanitize's date_cols branch. NULL-able columns stay NaN until
        the sanitize sweep turns them into None.
        """
        out = pd.DataFrame(index=frame.index)
        out["date"] = epoch_col_to_dt64(
            host_array(frame["day"]).astype("float64") * SECONDS_PER_DAY,
            unit="us",
            index=frame.index,
        )
        out["scope_kind"] = frame["scope_kind"].astype("int64")
        out["scope_code"] = frame["scope_code"]
        out["source_class"] = frame["source_class"].astype("int64")
        out["n_scored"] = frame["n_scored"].astype("int64")
        for col in _LEVEL_COLUMNS:
            out[col] = frame[col].astype("float64")
        out = out[_ROW_COLUMNS]
        return sanitize_for_db_insert(out, date_cols=["date"], round_to=4)
