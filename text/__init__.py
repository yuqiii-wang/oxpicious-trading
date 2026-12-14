"""text — the news / text-corpus ANALYSIS pipelines (moved from
analysis.* 2026-11-29 to mirror the UI's Analysis "Text" tab and the
text.* DB schema; the ingestion side stays in builds.text).

  text.news_audit        — the 5-day provider/content/coverage audits
  text.news_lexicon      — the CFSD lexicon scores
  text.news_text_daily   — the daily news-mood panel per source class
  text.news_topics       — the keyword-presence panel per news topic
                           (industry / market-state / theme): what is
                           being talked about, by how much more than usual
  text.text_metrics      — the raw LLM-only daily mood layer (unregistered
                           and unread since the 2026-12-12 panel reshape)

Shared within this package only: text._common (calendar_roll — the
trading-calendar day-number arithmetic the news pipelines share).
"""
