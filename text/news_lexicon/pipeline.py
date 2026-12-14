"""text.news_lexicon.pipeline — the entry pipeline class.

``NewsLexiconAnalysis`` (a :class:`DataAnalysis` subclass): incremental
by the missing-article anti-join, --force truncates + re-scores the
whole corpus. Runs AFTER builds.text has digested the day's articles
(text.news_text_daily no longer reads the scores — the 2026-12-12
reshape dropped the lexicon blend).
"""
from __future__ import annotations

from _common.data_analysis import DataAnalysis
from _common.db_commons import analyze_tables_async
from text.news_lexicon.config import DESCRIPTION, LEXICON_TABLE
from text.news_lexicon.steps import LexiconScoreStep


class NewsLexiconAnalysis(DataAnalysis):
    """``python -m text.news_lexicon`` — CFSD lexicon scoring."""

    title = "NEWS LEXICON (CFSD scoring)"
    description = DESCRIPTION
    component = "news_lexicon"

    def add_arguments(self, ap) -> None:
        self.add_force_arg(ap)

    def header_fields(self) -> dict:
        return {
            "mode": (
                "FORCE (scores truncated, whole corpus re-scored)"
                if self.args.force
                else "incremental (digested articles missing a score)"
            ),
        }

    async def run(self) -> None:
        conn = self.conn
        if self.args.force:
            await self.truncate_tables([LEXICON_TABLE])

        written = await LexiconScoreStep().run(conn)
        if written:
            await analyze_tables_async(conn, [LEXICON_TABLE])
