"""llm_agents.online_search_summary.daily — the daily market request preset.

The scheduled requests the online-search summary agent serves every biz
day (driven by ``python -m downloads.macro.ai_daily``): the general
summary of the day's stock market — how the broad market traded and
which sectors saw significant rises and drops — plus the daily
geopolitics/economy asks (``daily_geo_asks``): the day's major GLOBAL
geopolitics/politics/economy news and its financial-market implications
(asked and answered in English) and the same for CHINA (asked and
answered in Chinese), plus the investor-focus pair — which areas,
factors, events and concerns investors care about most in recent
trading — asked once in ENGLISH and once in CHINESE.

By default the request triggers on TODAY (Asia/Shanghai) when today is
a trading day, else on the LATEST biz date before today — a weekend /
holiday run still summarizes the most recent session instead of asking
about a non-trading day. The biz date is embedded in the query text and
the search publish-date window defaults to 5d (``RECENCY_5D`` — the
provider enum has no 5-day step, so ``oneWeek`` carries the 5-trading-
day window), matching the recency flow's 5-trading-day cooldown.

Pure domain: no network, no DB — the calendar lookup comes from
``_common._holidays_and_weekdays``.
"""
from __future__ import annotations

import datetime
from dataclasses import dataclass
from typing import List, Optional, Tuple

from _common._holidays_and_weekdays import (
    is_trading_day, last_business_day,
)

from llm_agents.online_search_summary.core.models import (
    SHANGHAI_TZ, SearchOptions,
)

from llm_agents.online_search_summary.data_definitions import (
    GeoAsk,
)
# llm.llm_qa.category for the scheduled daily run (stored only with
# --store; the standalone artifact run skips the DB entirely).
DAILY_CATEGORY = "market_daily"

# Default reference count: a broad "which sectors moved" ask needs wider
# coverage than a single-newspoint question.
DAILY_COUNT = 15

# The recency flow's default publish-date window: 5d. The ZhiPu recency
# vocabulary has no 5-day step, so oneWeek (5 trading days) IS the 5d
# default — same horizon as the flow's cooldown.
RECENCY_5D = "oneWeek"


def default_daily_target(
    now: Optional[datetime.datetime] = None,
) -> datetime.date:
    """Today (Asia/Shanghai) when a trading day, else the latest biz date.

    This is the request's default trigger date: the most recent session
    a market summary can be about.
    """
    now = now or datetime.datetime.now(SHANGHAI_TZ)
    return last_business_day(now.date())


def daily_market_query(
    target: Optional[datetime.date] = None,
) -> str:
    """The daily question, with the biz date embedded.

    Asks for a general summary of the day's stock market and which
    sectors saw significant rises and drops. Passing *target* pins an
    explicit biz date (the ``ai_daily --date`` override); None anchors on
    the default trigger date (today / latest biz date).
    """
    d = target if target is not None else default_daily_target()
    return (f"{d.year}年{d.month}月{d.day}日股票市场整体行情如何？"
            f"当日哪些板块显著上涨，哪些板块明显下跌？")


def daily_recency(
    target: Optional[datetime.date] = None,
    today: Optional[datetime.date] = None,
) -> str:
    """The recency flow's default search publish-date window: 5d.

    Always ``RECENCY_5D`` (``oneWeek`` — the enum's 5-trading-day step);
    *target* / *today* are accepted for call-site compatibility but no
    longer shape the window. Dedupe over the same horizon is the flow's
    5-trading-day cooldown in ``downloads.macro.ai_daily.movers``.
    """
    return RECENCY_5D


def daily_request(
    target: Optional[datetime.date] = None,
    *,
    count: int = DAILY_COUNT,
    engine: Optional[str] = None,
) -> Tuple[str, SearchOptions]:
    """The complete daily request: (query, search options).

    The single entry point a scheduled driver needs — the query is the
    date-embedded market/sector question and the options carry the
    anchor-aware recency window and the wider default reference count.
    *engine* pins the search engine (None = the zhipu provider's
    pack-first round-robin across ENGINE_POOL).
    """
    d = target if target is not None else default_daily_target()
    query = daily_market_query(d)
    opts = SearchOptions(
        engine=engine, count=count, recency=daily_recency(d),
        content_size="high")
    opts.validate()
    return query, opts


def daily_target_or_clamp(
    target: datetime.date,
) -> Tuple[datetime.date, bool]:
    """Clamp a requested date onto the trading calendar.

    Returns (biz_date, clamped): a non-trading *target* (weekend /
    holiday) snaps back to the latest biz date on or before it, so an
    explicit ``--date`` never asks about a day with no session.
    """
    if is_trading_day(target):
        return target, False
    return last_business_day(target), True


# ----------------------------------------------------------------------------
# Daily geopolitics/economy asks — the questions besides the
# broad-market general summary. Global news asks (and answers) in
# English, China news in Chinese; both anchor the same trigger date as
# the general summary and run EVERY run — no gate, no cooldown (they
# are broad-market asks, not industry movers). The investor-focus pair
# joins the same list: the same attention question asked in English and
# in Chinese.
# ----------------------------------------------------------------------------
GEO_SCOPE_GLOBAL = "global"
GEO_SCOPE_CHINA = "china"
GEO_SCOPE_INVESTORS = "investors"




def daily_global_geo_query(
    target: Optional[datetime.date] = None,
) -> str:
    """The daily GLOBAL geopolitics/politics/economy question, in English.

    Asks for the day's major global geopolitics, politics and economy
    news and what they imply for financial markets. Passing *target*
    pins an explicit biz date; None anchors on the default trigger date
    (today / latest biz date).
    """
    d = target if target is not None else default_daily_target()
    return (f"As of {d.strftime('%B')} {d.day}, {d.year}, what are the "
            f"major global geopolitics, politics and economy news, and "
            f"what are their implications for financial markets?")


def daily_china_geo_query(
    target: Optional[datetime.date] = None,
) -> str:
    """The daily CHINA geopolitics/politics/economy question, in Chinese.

    Asks for the day's major China geopolitics, politics and economy
    news and their implications for financial markets — the Chinese
    counterpart of :func:`daily_global_geo_query`.
    """
    d = target if target is not None else default_daily_target()
    return (f"{d.year}年{d.month}月{d.day}日中国地缘政治、政治和经济方面"
            f"有哪些重要新闻？这些新闻对金融市场有什么影响？")


def daily_investor_focus_query_en(
    target: Optional[datetime.date] = None,
) -> str:
    """The daily investor-focus question, in English.

    Asks which areas, factors, events and concerns investors care about
    most in recent trading. Passing *target* pins an explicit biz date;
    None anchors on the default trigger date (today / latest biz date).
    """
    d = target if target is not None else default_daily_target()
    return (f"As of {d.strftime('%B')} {d.day}, {d.year}, which areas, "
            f"factors and events do investors care about most in recent "
            f"trading, and what are their main concerns?")


def daily_investor_focus_query_zh(
    target: Optional[datetime.date] = None,
) -> str:
    """The daily investor-focus question, in Chinese.

    Asks which areas, factors and events investors care about most in
    recent trading and what their main concerns are — the Chinese
    counterpart of :func:`daily_investor_focus_query_en`.
    """
    d = target if target is not None else default_daily_target()
    return (f"截至{d.year}年{d.month}月{d.day}日，最近投资者在交易中"
            f"最关注哪些板块、因子和事件？主要担忧有哪些？")




def daily_geo_asks(
    target: Optional[datetime.date] = None,
    *,
    count: int = DAILY_COUNT,
    engine: Optional[str] = None,
) -> List[GeoAsk]:
    """The daily broad-market asks besides the general summary.

    The geopolitics/economy pair (global in English, China in Chinese)
    plus the investor-focus pair — which areas, factors, events and
    concerns investors care about most in recent trading — asked in
    English and in Chinese. The single entry point the daily driver
    needs — one GeoAsk per (scope, language), each carrying the
    date-embedded question and the anchor-aware search options (same
    recency window and reference count as the broad-market summary).
    *engine* pins the search engine (None = the zhipu provider's
    pack-first round-robin across ENGINE_POOL).
    """
    d = target if target is not None else default_daily_target()
    asks = []
    for scope, query, lang in (
        (GEO_SCOPE_GLOBAL, daily_global_geo_query(d), "en"),
        (GEO_SCOPE_CHINA, daily_china_geo_query(d), "zh"),
        (GEO_SCOPE_INVESTORS, daily_investor_focus_query_en(d), "en"),
        (GEO_SCOPE_INVESTORS, daily_investor_focus_query_zh(d), "zh"),
    ):
        opts = SearchOptions(
            engine=engine, count=count, recency=daily_recency(d),
            content_size="high")
        opts.validate()
        asks.append(GeoAsk(scope=scope, lang=lang, query=query, opts=opts))
    return asks
