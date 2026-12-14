"""Config for text.news_topics — the keyword-presence panel per TOPIC.

Three output tables in the text schema (DDL: database/sql/text/
news_topic_days.sql, news_topic_presence.sql, news_topic_keywords.sql):
  text.news_topic_days     — per trading day: the corpus's attention
                             volume (articles, distinct keywords, topics)
                             and the article count's trailing z; also the
                             panel's coverage ledger
  text.news_topic_presence — per (trading day, topic): how many articles
                             mention the topic's keywords, the increment
                             against the topic's own trailing baseline,
                             the trend level / streak, and the up-talk /
                             down-talk inside the topic's articles
  text.news_topic_keywords — per (trading day, topic, keyword): the words
                             that carried the topic

A TOPIC is one category of the seeded keyword vocabulary
(static.keyword_maps) — the explicit keyword -> category map — in three
kinds: industry (the keywords mapped to one sec_classification
industry_id), market_state (a kw_market word family) and theme (a
kw_theme macro theme). The article basis is the text.news_keyword_audit
one (digested, non-fake) plus non-blocked origins; article dates roll
forward to the SSE Composite trading calendar. What the increment was
measured to mean lives in the DDL header and the __main__.py docstring;
the windows and thresholds are the 2026-12-13 study's settings.
"""
from __future__ import annotations

from _common.labels import (
    KW_MARKET_CODE,
    NEWS_TOPIC_KIND_CODE,
    NEWS_TREND_LEVEL_CODE,
)

ANALYSIS_NAME = "news_topics"
DESCRIPTION = (
    "Keyword-presence panel per news topic (text.news_topic_presence / "
    "news_topic_keywords / news_topic_days): per trading day and topic "
    "(industry / market-state word family / macro theme — one category of "
    "the seeded keyword vocabulary) the articles mentioning the topic's "
    "keywords, the increment against the topic's own trailing-60d "
    "baseline (sqrt-count z), its share of the day's talk, the trend "
    "level and streak, and the up-talk / down-talk inside the topic's "
    "articles. A same-day reading of the topic's underlying (a magnitude "
    "link, no forward relation), never a forecast. Weekend articles roll "
    "to the next SSE trading day."
)

# --- Tables ------------------------------------------------------------------

TABLE_DAYS = "text.news_topic_days"
TABLE_PRESENCE = "text.news_topic_presence"
TABLE_KEYWORDS = "text.news_topic_keywords"
#: Write order: the day ledger first (the coverage probe), then the two
#: grain tables.
TABLES = [TABLE_DAYS, TABLE_PRESENCE, TABLE_KEYWORDS]

# --- Topics ------------------------------------------------------------------

#: The calendar's index (its bar dates are the trading-day grid).
CALENDAR_INDEX_CODE = "000001"

KIND_INDUSTRY = NEWS_TOPIC_KIND_CODE["industry"]
KIND_MARKET_STATE = NEWS_TOPIC_KIND_CODE["market_state"]
KIND_THEME = NEWS_TOPIC_KIND_CODE["theme"]

#: static.keyword_maps.category_type -> the panel's topic kind (only the
#: three extracted audit families become topics).
TOPIC_KIND_BY_CATEGORY_TYPE: dict[int, int] = {
    0: KIND_INDUSTRY,
    1: KIND_MARKET_STATE,
    2: KIND_THEME,
}

LEVEL_NONE = NEWS_TREND_LEVEL_CODE["none"]
LEVEL_ELEVATED = NEWS_TREND_LEVEL_CODE["elevated"]
LEVEL_BURST = NEWS_TREND_LEVEL_CODE["burst"]
LEVEL_STRONG = NEWS_TREND_LEVEL_CODE["strong"]

#: The kw_market families that read the up / down talk inside a topic's
#: articles — the three SHARP price-event families per side. Chosen by the
#: 2026-12-13 measurement on the industry composites' same-day return
#: (temp_scripts/news_topics_direction_families_2026-12-13.py): on burst
#: days the tone-return correlation is +0.32 with these families, +0.24
#: when the limit / bullish families are added, +0.08 with the plain
#: 上涨 / 下跌 families too (they sit in 81% / 70% of the articles and
#: carry no sign); burst days leaning up / down by >= 2 articles average
#: +1.66% / -2.02% (verified on the built table, 2020-2026). The volume
#: / divergence / mood / position families carry no direction and stay
#: out.
UP_FAMILY = (
    KW_MARKET_CODE["sharp_up"], KW_MARKET_CODE["gap_up"],
    KW_MARKET_CODE["break_up"],
)
DOWN_FAMILY = (
    KW_MARKET_CODE["sharp_dn"], KW_MARKET_CODE["gap_dn"],
    KW_MARKET_CODE["break_dn"],
)

# --- Baseline + trend thresholds (the 2026-12-13 study's settings) ----------

#: Trailing window of every baseline, in trading days, the day ITSELF
#: excluded (a burst never inflates its own baseline).
BASE_WINDOW = 60
#: Minimum covered days the window needs before a baseline exists.
MIN_OBS = 20
#: Floor on the trailing sd, sqrt-count scale — the small counts a
#: topic-day carries would otherwise read as huge z on a near-flat base.
SD_FLOOR = 0.35
#: The same floor on the sqrt-SHARE scale (shares run 0..1).
SHARE_SD_FLOOR = 0.05

#: Trend levels: (z cut, article floor) — a z on 1-2 articles is noise.
TREND_ELEVATED = (1.5, 2)
TREND_BURST = (2.0, 3)
TREND_STRONG = (3.0, 5)
#: The streak counts consecutive days at this level or above.
STREAK_FROM_LEVEL = LEVEL_BURST

# --- Run scope ---------------------------------------------------------------

#: Calendar days of keyword rows loaded before the earliest target day so
#: the 60-trading-day baselines are defined from the first computed day.
WARMUP_CAL_DAYS = 120

#: Trailing article days recomputed EVERY run — late web articles and
#: digestions correct the just-closed days (the news_audit grace
#: convention).
GRACE_DAYS = 10
