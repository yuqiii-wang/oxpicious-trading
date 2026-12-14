"""Config for text.news_text_daily — the daily news-text sentiment panel.

One output table in the text schema (DDL: database/sql/text/
news_text_daily.sql):
  text.news_text_daily — per (date, scope_kind, scope_code,
  source_class): the day's news mood ABOUT the market for one source
  class (all / social / official / web) — the LLM-read sentiment level,
  its trailing z, the ewm halflife-3/10 lines and the day change, plus
  the keyword tone cross-check on the base (scope 0, class 0) row.

The article basis is digested articles the digestion flags is_market
(about the market), non-fake, from non-blocked origins. The metric
definitions and what they were measured to mean live in the DDL header
and the __main__.py docstring; the window knobs are the 2026-11-21
study's settings.
"""
from __future__ import annotations

from _common.labels import (
    NEWS_SCOPE_KIND_CODE,
    NEWS_SOURCE_CLASS_CODE,
    PROVIDER_TYPE_CODE,
)

ANALYSIS_NAME = "news_text_daily"
DESCRIPTION = (
    "Daily news-text sentiment panel (text.news_text_daily): per trading "
    "day and source class (all / social media / official / web) — the "
    "mean LLM sentiment of the digested articles about the market "
    "(non-fake, non-blocked origins), its trailing-60d z, ewm "
    "halflife-3/10 lines and day change, and the kw_market tone "
    "cross-check on the base row. A same-day reading of the index, never "
    "a forecast. Weekend articles roll to the next SSE trading day "
    "(T+1-compatible)."
)

# --- Tables ------------------------------------------------------------------

TABLE = "text.news_text_daily"

# --- Scope + source classes --------------------------------------------------

#: The market scope's return index (the calendar + the scope_code stored
#: on every produced row).
MARKET_INDEX_CODE = "000001"

#: The one produced scope kind ('news_scope_kind'); the other codes are
#: legacy rows the pipeline no longer writes.
KIND_MARKET = NEWS_SCOPE_KIND_CODE["market_all"]
PRODUCED_KINDS = [KIND_MARKET]

CLASS_ALL = NEWS_SOURCE_CLASS_CODE["all"]
CLASS_SOCIAL = NEWS_SOURCE_CLASS_CODE["social"]
CLASS_OFFICIAL = NEWS_SOURCE_CLASS_CODE["official"]
CLASS_WEB = NEWS_SOURCE_CLASS_CODE["web"]
SOURCE_CLASSES = [
    CLASS_ALL, CLASS_SOCIAL, CLASS_OFFICIAL, CLASS_WEB,
]

#: provider_type ('provider_type' label code) -> the source class it
#: reads as. The market link differs by class (2026-12-12 study, 2023+
#: same-day r: social 0.66 / web 0.14 / official 0.02), so a class is
#: never folded into another beyond the web/other bucket.
PROVIDER_TYPE_CLASS: dict[int, int] = {
    PROVIDER_TYPE_CODE["social_media"]: CLASS_SOCIAL,
    PROVIDER_TYPE_CODE["prc_gov"]: CLASS_OFFICIAL,
    PROVIDER_TYPE_CODE["web"]: CLASS_WEB,
    PROVIDER_TYPE_CODE["ai_digest"]: CLASS_WEB,
    PROVIDER_TYPE_CODE["other"]: CLASS_WEB,
}

# --- Windows (trading days; the 2026-11-21 study's settings) -----------------

#: Trailing window of the sentiment z-score and the keyword-tone z.
Z_WINDOW = 60
#: Min observations the trailing z needs (10 keeps the z defined ~2
#: weeks in; the thin days show in n_scored, next to the level).
Z_MIN_OBS = 10

#: ewm halflives on sent_z — the shock line and the persistent line.
EMA3_HALFLIFE = 3
EMA10_HALFLIFE = 10

# --- Guards ------------------------------------------------------------------

#: The level computes from this many scored articles (1 — a thin day
#: still carries a reading instead of a hole; n_scored rides along so
#: the reader sees how thin it is).
LEVEL_MIN_SCORED = 1

# --- Run scope ---------------------------------------------------------------

#: Calendar days of warmup loaded before the earliest target date so the
#: trailing windows are defined from the first computed day.
WARMUP_CAL_DAYS = 120

#: Trailing calendar days recomputed every run — late digestions
#: correct the just-closed days (the news_audit grace convention).
GRACE_DAYS = 15
