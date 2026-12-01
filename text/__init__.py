"""text — the news / text-corpus ANALYSIS pipelines (moved from
analysis.* 2026-11-29 to mirror the UI's Analysis "Text" tab and the
text.* DB schema; the ingestion side stays in builds.text).

  text.news_audit        — the 5-day provider/content/coverage audits
  text.news_lexicon      — the CFSD lexicon scores
  text.news_text_daily   — the validated daily news-text state panel
  text.text_metrics      — the raw LLM-only daily mood layer

Shared within this package only: text._common (calendar_roll — the
trading-calendar day-number arithmetic the news pipelines share).
"""
