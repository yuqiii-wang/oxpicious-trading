"""Shared helpers for the text.* pipelines (the news-corpus analyses).

  calendar_roll   — the trading-calendar day-number arithmetic shared by
                    text.news_audit and text.news_text_daily (moved from
                    analysis/_common 2026-11-29: its only consumers were
                    the news pipelines, which now live here).
  md_frontmatter  — the downloader .md pseudo-YAML front-matter parser
                    (repr-literal decode; extracted from
                    builds.text.loaders._parsing 2026-12-01 so the
                    ingestion loaders and the text analyses parse these
                    files one way).
"""
