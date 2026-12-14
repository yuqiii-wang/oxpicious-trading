"""text.news_topics.pipeline — the entry pipeline class.

``NewsTopicsAnalysis`` (a :class:`DataAnalysis` subclass) owns the run
lifecycle: the trading calendar, the incremental target set (trading
days the ledger lacks + uncovered days whose articles arrived + the
GRACE_DAYS tail — late web articles and digestions correct the
just-closed days), the shared fetches, and the panel step's build +
write. What the increment was measured to mean lives in the DDL header
and the __main__.py docstring.

Force mode truncates the three panel tables and rebuilds them.
"""
from __future__ import annotations

import numpy as np

from _common.data_analysis import DataAnalysis
from _common.db_commons import analyze_tables_async
from text._common.calendar_roll import day_number_to_date, roll_to_calendar
from text.news_topics.config import (
    DESCRIPTION,
    GRACE_DAYS,
    TABLES,
    WARMUP_CAL_DAYS,
)
from text.news_topics.fetch import NewsTopicsSource
from text.news_topics.steps import TopicPanelInput, TopicPresenceStep


class NewsTopicsAnalysis(DataAnalysis):
    """``python -m text.news_topics`` — the keyword-presence panel."""

    title = "NEWS TOPICS (keyword presence per topic)"
    description = DESCRIPTION
    component = "news_topics"

    def add_arguments(self, ap) -> None:
        self.add_force_arg(ap)

    def header_fields(self) -> dict:
        return {
            "mode": (
                "FORCE (panel tables truncated, full rebuild)"
                if self.args.force
                else f"incremental (unwritten / uncovered trading days + {GRACE_DAYS}-day tail)"
            ),
        }

    async def _target_days(self, source: NewsTopicsSource,
                           cal_days: np.ndarray) -> set[int]:
        """The trading days the run writes. The panel covers EVERY
        trading day from its first article day — a day the corpus has no
        digested, non-blocked article for gets a zero-article row (an
        uncovered day, never a hole in the ledger). Targets: ledger days
        not yet written, article-bearing days whose row is still
        uncovered (a repaired upstream gap), and the trailing grace
        window (recomputed EVERY run — late keyword rows correct the
        just-closed days). The probe loads from the OLDEST ledger day so
        a pipeline-down gap longer than the grace window still heals."""
        ledger, covered = await source.existing_days()
        probe_from_day = (
            int(cal_days[0])
            if self.args.force or not ledger
            else min(ledger)
        )
        article_days = await source.article_days(probe_from_day, cal_days)
        if not article_days:
            return set()
        last = max(article_days)
        span = cal_days[(cal_days >= min(article_days)) & (cal_days <= last)]
        tail = sorted(article_days)[-GRACE_DAYS:]
        return ((set(span.tolist()) - ledger) | (article_days - covered)
                | set(tail))

    async def run(self) -> None:
        conn = self.conn
        source = NewsTopicsSource(self.read_conn or conn, conn)
        if self.args.force:
            await self.truncate_tables(TABLES)
            print(f"[news_topics] force: truncated {', '.join(TABLES)}")

        cal_days = await source.calendar_days()
        if len(cal_days) == 0:
            print("[news_topics] empty trading calendar — nothing to do")
            return

        targets = await self._target_days(source, cal_days)
        if not targets:
            print("[news_topics] all article days up to date — nothing to compute")
            return

        # The warmup never reaches behind the calendar's first day: the
        # roll is a clamping searchsorted, so a row dated before it
        # would land ON day one — months of pre-calendar articles piled
        # into a single mega-day. (The bar series opens 2020-01-01, so
        # the panel's first days carry no baseline until it fills.)
        from_day = max(min(targets) - WARMUP_CAL_DAYS, int(cal_days[0]))
        days = cal_days[cal_days >= from_day]
        fetched = await source.keyword_rows(from_day)
        if fetched.rows.empty:
            print("[news_topics] no keyword rows in scope — nothing to compute")
            return
        rows = roll_to_calendar(fetched.rows, days)
        print(
            f"[news_topics] {len(targets)} target day(s) "
            f"({day_number_to_date(min(targets))}..{day_number_to_date(max(targets))}); "
            f"fetched {len(fetched.rows):,} keyword rows from "
            f"{day_number_to_date(from_day)}; {len(fetched.topics)} topics"
        )

        step = TopicPresenceStep()
        result = step.build(TopicPanelInput(
            days=days, rows=rows, topics=fetched.topics,
            keywords=fetched.keywords, up_kw_ids=fetched.up_kw_ids,
            dn_kw_ids=fetched.dn_kw_ids, target_days=targets,
        ))
        await step.write(conn, result)
        await analyze_tables_async(conn, TABLES)
