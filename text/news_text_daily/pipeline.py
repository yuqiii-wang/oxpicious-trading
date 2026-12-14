"""text.news_text_daily.pipeline — the entry pipeline class.

``NewsTextDailyAnalysis`` (a :class:`DataAnalysis` subclass) owns the
run lifecycle: the trading calendar, the incremental target set
(missing article-bearing trade days + the GRACE_DAYS tail — late
digestions correct the just-closed days), the shared fetches, and the
market step's build + write. The metric definitions and what they were
measured to mean live in the DDL header and the __main__.py docstring.

Force mode purges ONLY the produced scope kind and rebuilds it — the
table's legacy rows (scope kinds no longer produced) are never touched.
"""
from __future__ import annotations

import numpy as np

from _common.data_analysis import DataAnalysis
from _common.db_commons import analyze_tables_async, chunked_purge_async
from _common.df_utils import host_array
from text._common.calendar_roll import day_number_to_date, roll_to_calendar
from text.news_text_daily.config import (
    DESCRIPTION,
    GRACE_DAYS,
    MARKET_INDEX_CODE,
    PRODUCED_KINDS,
    TABLE,
    WARMUP_CAL_DAYS,
)
from text.news_text_daily.fetch import NewsTextDailySource
from text.news_text_daily.steps import MarketMoodStep, MoodPanelInput


class NewsTextDailyAnalysis(DataAnalysis):
    """``python -m text.news_text_daily`` — the daily news-text panel."""

    title = "NEWS TEXT DAILY (news mood per source class)"
    description = DESCRIPTION
    component = "news_text_daily"

    def add_arguments(self, ap) -> None:
        self.add_force_arg(ap)

    def header_fields(self) -> dict:
        return {
            "mode": (
                "FORCE (market scope purged, full rebuild)"
                if self.args.force
                else f"incremental (missing article days + {GRACE_DAYS}-day tail)"
            ),
        }

    async def _purge_market_scope(self) -> int:
        """--force: delete the rows this run rebuilds (the produced scope
        kinds); the legacy rows of the other kinds stay. Chunked by the
        scope's index code (the purge helper's text-comparable key)."""
        return await chunked_purge_async(
            conn=self.conn,
            table_name=TABLE,
            where_sql="scope_kind = ANY($1::int4[])",
            params=(list(PRODUCED_KINDS),),
            key_column="scope_code",
        )

    async def _target_days(self, source: NewsTextDailySource,
                           cal_days: np.ndarray) -> set[int]:
        """Article-bearing trade days missing from the produced scopes,
        plus the trailing grace window (recomputed EVERY run — late
        digestions correct the just-closed days). The coverage probe
        loads from the OLDEST existing row so a pipeline-down gap longer
        than the grace window still heals."""
        existing_days = await source.existing_days()
        probe_from_day = (
            int(cal_days[0])
            if self.args.force or not existing_days
            else min(existing_days)
        )
        coverage = await source.coverage_days(probe_from_day)
        market_cov = coverage[
            (coverage["industry_id"] == MARKET_INDEX_CODE)
            & (coverage["n_articles"] > 0)
        ]
        if market_cov.empty:
            print("[news_text_daily] text.news_coverage_audit has no "
                  "market coverage rows in scope — run "
                  "text.news_audit (coverage) first")
            return set()
        article_days = set(
            host_array(market_cov["day"]).astype("int64").tolist()
        )
        max_day = max(article_days)
        missing = article_days - existing_days
        grace = {d for d in article_days if d > max_day - GRACE_DAYS}
        return missing | grace

    async def run(self) -> None:
        conn = self.conn
        source = NewsTextDailySource(conn)
        if self.args.force:
            purged = await self._purge_market_scope()
            print(f"[news_text_daily] force: purged {purged:,} market-scope rows")

        cal_days = await source.calendar_days()
        if len(cal_days) == 0:
            print("[news_text_daily] empty trading calendar — nothing to do")
            return

        targets = await self._target_days(source, cal_days)
        if not targets:
            print("[news_text_daily] all article days up to date — "
                  "nothing to compute")
            return

        from_day = min(targets) - WARMUP_CAL_DAYS
        scored = roll_to_calendar(
            await source.scored_articles(from_day), cal_days)
        if scored.empty:
            # Coverage rows exist but nothing digested yet (digestions
            # mid-rebuild / upstream crash) — the sentiment panel has no
            # basis. Bail with a message instead of writing empty
            # metrics; the grace-tail target set heals the days once
            # the digestion source repopulates.
            print("[news_text_daily] no digested market articles in scope "
                  "— nothing to compute")
            return
        tone = await source.keyword_tone()
        print(
            f"[news_text_daily] {len(targets)} target day(s); fetched "
            f"{len(scored):,} scored market articles from "
            f"{day_number_to_date(from_day)}"
        )

        step = MarketMoodStep()
        result = step.build(MoodPanelInput(
            days=cal_days, scored=scored, tone=tone, target_days=targets,
        ))
        await step.write(conn, result)
        await analyze_tables_async(conn, [TABLE])
