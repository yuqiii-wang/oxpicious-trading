"""builds.text.src_data_audit — the text sources' half of the Source Data
Audit (monitor.src_data_audit).

The audit's news + ai_daily rows: coverage (n_days / first_date /
last_date) per audited member, aggregated over what the text build lands
in the DB.  The security rows (etf / index / stock) belong to the
classification and ETF builds (sector_industry.src_data_audit,
etf.pipeline.quality); this step owns the two TEXT datasets, typed on the
same ``src_type`` axis:

  news (one row per news PIPELINE source — builds.text.loaders.ALL_SOURCES
        minus ai_daily, code = text.news.source):
      gov / gov_policy / gov_yaowen / ndrc / pboc_lpr / pboc_omo /
      pboc_oma / zhihu — the sources the news downloaders feed.
  ai_daily (the AI daily flow's stores — the downloads.macro.ai_daily
        artifacts as builds.text persists them):
      ai_daily — the answers in text.news (source 'ai_daily')
      qa       — the Q&A in llm.llm_qa (category market_daily)
      refs     — the web-search reference hits: every text.news source
                 OUTSIDE the pipeline registry

The news rows + the ai_daily rows partition text.news exactly (every
article is a pipeline source's, an AI daily answer, or a reference hit).
n_days is DAYS WITH DATA on every row — COUNT(DISTINCT date) here (many
articles per day), mirroring the security rows' one-identity-row-per-day
COUNT(*).  A registry member with no rows still gets its row (n_days 0,
NULL dates), like a security with no source data.

Refresh = a full snapshot of the two datasets: upsert every member, then
drop the stored members that left the registry.  There is no purge window
(the page reads the table live), so the build's --force needs no special
mode here.

Runs inside ``python -m builds.text`` on EVERY build — also when the
--sources subset or the date window leaves no rows to load: the audit is
a whole-corpus aggregate over the STORED tables, not over this run's
rows.  The API re-derives last_date live for these members at read time
(data_viz/api/routes/monitor/src-data-audit.ts builds its live CTEs on
the ai_daily / qa member codes — keep the two sides in step).

Pandas-free (like the loaders): plain asyncpg reads + pydantic carriers.
"""
from __future__ import annotations

import datetime
import logging
from typing import Dict, List, Optional, Set, Tuple, TYPE_CHECKING

from pydantic import BaseModel

from _common.build_commons import bulk_upsert_async
from _common.labels import SRC_TYPE_CODE
from _common.sql_views import render_sql_view
from _common.sql_writes import render_sql_write
from llm_agents.online_search_summary import DAILY_CATEGORY

from builds.text.loaders import ALL_SOURCES, ai_daily

if TYPE_CHECKING:  # pragma: no cover - annotation-only
    import asyncpg

logger = logging.getLogger(__name__)

AUDIT_TABLE = "monitor.src_data_audit"

# The text datasets this step owns (src_type labels).
NEWS, AI_DAILY = "news", "ai_daily"

# The AI daily store members' codes (PK members under src_type ai_daily).
AI_DAILY_ANSWERS = ai_daily.SOURCE   # text.news rows with source 'ai_daily'
AI_DAILY_QA = "qa"                   # llm.llm_qa rows (category market_daily)
AI_DAILY_REFS = "refs"               # every text.news source outside the registry

# Display names of the news pipeline sources (keyed by text.news.source —
# the loaders' own descriptions).
NEWS_SOURCE_NAMES: Dict[str, str] = {
    "gov": "gov.cn policy interpretations (政策解读)",
    "gov_policy": "gov.cn latest policies (最新政策)",
    "gov_yaowen": "gov.cn top news (要闻)",
    "ndrc": "NDRC news releases (ndrc.gov.cn 新闻发布)",
    "pboc_lpr": "PBoC LPR announcements (贷款市场报价利率)",
    "pboc_omo": "PBoC open-market transaction notices (公开市场业务交易公告)",
    "pboc_oma": "PBoC open-market business announcements (公开市场业务公告)",
    "zhihu": "Zhihu answers, articles + comments",
}


class SourceMember(BaseModel):
    """One audited member of a text dataset — a (src_type, code) row of
    the audit with its display name."""
    src_type: str
    code: str
    name: str


# The AI daily flow's stores, in display order.
AI_DAILY_MEMBERS: Tuple[SourceMember, ...] = (
    SourceMember(src_type=AI_DAILY, code=AI_DAILY_ANSWERS,
                 name="AI daily answers (text.news)"),
    SourceMember(src_type=AI_DAILY, code=AI_DAILY_QA,
                 name="AI daily Q&A (llm.llm_qa)"),
    SourceMember(src_type=AI_DAILY, code=AI_DAILY_REFS,
                 name="AI daily search references (web + media)"),
)


class SourceCoverage(BaseModel):
    """One member's aggregate over its store (a sql_view row); n_days is
    the distinct data dates, NULL dates = no rows."""
    n_rows: int
    n_days: int
    first_date: Optional[datetime.date]
    last_date: Optional[datetime.date]


class AuditRefreshStats(BaseModel):
    """The refresh's outcome — the log line + the caller's return value."""
    n_news: int = 0
    n_ai_daily: int = 0
    n_upserted: int = 0
    n_stale: int = 0


def news_members() -> Tuple[SourceMember, ...]:
    """One member per news pipeline source, in the loaders' registry order
    (every ALL_SOURCES entry but ai_daily).  A source that joined the
    registry without a display name is audited under its code — a missing
    caption must never shrink the audit."""
    members: List[SourceMember] = []
    for source in ALL_SOURCES:
        if source == ai_daily.SOURCE:
            continue
        if source not in NEWS_SOURCE_NAMES:
            logger.warning("    [src_data_audit] news source %r has no "
                           "audit display name — using the code", source)
        members.append(SourceMember(
            src_type=NEWS, code=source,
            name=NEWS_SOURCE_NAMES.get(source, source)))
    return tuple(members)


class TextSourceDataAudit:
    """Conn-scoped refresh of the audit's news + ai_daily rows (one asyncpg
    connection — the text build's)."""

    def __init__(self, conn: "asyncpg.Connection") -> None:
        self.conn = conn

    async def upsert(self) -> AuditRefreshStats:
        """Refresh the two text datasets' rows — a full snapshot: upsert
        every member, then drop the stored members the registry no longer
        lists."""
        news = news_members()
        pipeline_sources = [m.code for m in news]
        # The news sources and the AI daily answers are both text.news
        # sources — ONE grouped read covers them.
        by_source = await self._coverage_by_source(
            pipeline_sources + [AI_DAILY_ANSWERS])
        ai_daily_members = {m.code: m for m in AI_DAILY_MEMBERS}
        empty = SourceCoverage(n_rows=0, n_days=0, first_date=None,
                               last_date=None)
        covered: List[Tuple[SourceMember, SourceCoverage]] = [
            (m, by_source.get(m.code, empty)) for m in news]
        covered.append((ai_daily_members[AI_DAILY_ANSWERS],
                        by_source.get(AI_DAILY_ANSWERS, empty)))
        covered.append((ai_daily_members[AI_DAILY_QA],
                        await self._ai_daily_qa()))
        covered.append((ai_daily_members[AI_DAILY_REFS],
                        await self._ai_daily_refs(pipeline_sources)))

        now = datetime.datetime.now(datetime.timezone.utc)
        rows = [
            {"src_type": SRC_TYPE_CODE[m.src_type], "code": m.code,
             "name": m.name,
             "exchange": None,  # no listing venue / board for a text source
             "board": None,
             "n_days": c.n_days,
             "first_date": c.first_date, "last_date": c.last_date,
             "updated_at": now}
            for m, c in covered
        ]
        n_upserted = await bulk_upsert_async(
            self.conn, AUDIT_TABLE, rows, ["src_type", "code"])

        # Stale members: stored keys of the two text datasets the snapshot
        # no longer holds (a registry entry removed since the last build).
        fresh = {(r["src_type"], r["code"]) for r in rows}
        stale_by_type: Dict[int, List[str]] = {}
        for src_type, code in await self._stored_keys():
            if (src_type, code) not in fresh:
                stale_by_type.setdefault(src_type, []).append(code)
        n_stale = await self._delete_stale(stale_by_type)

        for member, cov in covered:
            logger.info("    [src_data_audit] %s/%s: %s articles / %s days, %s → %s",
                        member.src_type, member.code, f"{cov.n_rows:,}",
                        f"{cov.n_days:,}",
                        cov.first_date.isoformat() if cov.first_date else "—",
                        cov.last_date.isoformat() if cov.last_date else "—")
        stats = AuditRefreshStats(
            n_news=len(news), n_ai_daily=len(AI_DAILY_MEMBERS),
            n_upserted=n_upserted, n_stale=n_stale)
        logger.info("    [DB] source-data audit: %d news + %d ai_daily rows "
                    "upserted into %s (%d stale dropped)",
                    stats.n_news, stats.n_ai_daily, AUDIT_TABLE, stats.n_stale)
        return stats

    async def _coverage_by_source(
        self, sources: List[str],
    ) -> Dict[str, SourceCoverage]:
        """Per-source coverage over text.news ({source: coverage} — only
        the sources that have rows)."""
        view = render_sql_view("builds/text/src_data_audit/by_source",
                               sources=sources)
        return {
            r["source"]: SourceCoverage.model_validate(dict(r))
            for r in await self.conn.fetch(view.sql, *view.params)
        }

    async def _ai_daily_qa(self) -> SourceCoverage:
        """The AI daily Q&A store's coverage (llm.llm_qa market_daily)."""
        view = render_sql_view("builds/text/src_data_audit/ai_daily_qa",
                               category=DAILY_CATEGORY)
        row = await self.conn.fetchrow(view.sql, *view.params)
        return SourceCoverage.model_validate(dict(row))

    async def _ai_daily_refs(
        self, pipeline_sources: List[str],
    ) -> SourceCoverage:
        """The search-reference hits' coverage (every text.news source
        outside the pipeline registry)."""
        view = render_sql_view("builds/text/src_data_audit/ai_daily_refs",
                               pipeline_sources=pipeline_sources)
        row = await self.conn.fetchrow(view.sql, *view.params)
        return SourceCoverage.model_validate(dict(row))

    async def _stored_keys(self) -> Set[Tuple[int, str]]:
        """The audit's stored (src_type, code) keys for the two text
        datasets."""
        view = render_sql_view(
            "builds/text/src_data_audit/stored_text_keys",
            src_types=[SRC_TYPE_CODE[NEWS], SRC_TYPE_CODE[AI_DAILY]])
        return {(r["src_type"], r["code"])
                for r in await self.conn.fetch(view.sql, *view.params)}

    async def _delete_stale(self, stale_by_type: Dict[int, List[str]]) -> int:
        """Drop the stale members per dataset; return the rows deleted
        (asyncpg's execute returns a status tag, so the action returns the
        deleted codes and the rows are counted)."""
        deleted: List[str] = []
        for src_type, codes in stale_by_type.items():
            action = render_sql_write(
                "builds/text/src_data_audit/src_data_audit/delete_stale",
                src_type, codes)
            deleted += [r["code"] for r in
                        await self.conn.fetch(action.sql, *action.params)]
        return len(deleted)
