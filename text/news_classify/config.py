"""Rule tables for the news origin / item classification
(text.news_classify — moved out of text/news_audit/config.py 2026-11-29
so builds.text, the registry sync and the fake-news detector share ONE
rule home instead of each re-deriving source semantics).

Two label_dim domains classify an ORIGIN from its text.news.source —
  news_type      the outlet's MEDIA type (what it publishes)
  provider_type  the outlet's PROVIDER family (who runs it)
— and two item-grain rules derive what the origin alone cannot say:
  scope_kind     market_all / market_recap / industry / sector (label_dim
                 'news_scope_kind'), from the article's industry tag +
                 title shape
  category hint  a deterministic news_category fallback for the fake-news
                 detector's low-confidence reads (announcements are not
                 market discourse; a zhihu asking-title is a discussion
                 even when the jev read gates out).

The source vocabulary itself is OPEN (every web scrape can surface a new
portal name), so each classify is an ordered rule chain with a semantic
DEFAULT: an unmapped source is a scraped web portal (provider_type 3) /
a news article (news_type 0), never the 99-other fallback — that code
stays for genuinely unrecognized cases and manual rows.
"""
from __future__ import annotations

import re

from _common.labels import NEWS_CATEGORY_CODE, NEWS_TYPE_CODE, PROVIDER_TYPE_CODE

# --- Origin rules: exact maps ------------------------------------------------

#: Exact source → news_type code assignments (the pipeline-owned sources).
SOURCE_NEWS_TYPE: dict[str, int] = {
    # official monetary-policy / financial data releases
    "pboc_lpr": NEWS_TYPE_CODE["financial_report"],
    "pboc_omo": NEWS_TYPE_CODE["financial_report"],
    "pboc_oma": NEWS_TYPE_CODE["financial_report"],
    # the repo's own AI digest
    "ai_daily": NEWS_TYPE_CODE["ai_digest"],
    # the UGC platforms that arrive as their own pipeline source
    "zhihu": NEWS_TYPE_CODE["social_media"],
    "web": NEWS_TYPE_CODE["news_article"],
    "gov": NEWS_TYPE_CODE["news_article"],
    "ndrc": NEWS_TYPE_CODE["news_article"],
    # the gov crawl channels + their policy sub-lists are news articles
    # (the announcements' discourse category is the hint rule's job, not
    # the outlet's media type)
    "gov_policy": NEWS_TYPE_CODE["news_article"],
    "gov_yaowen": NEWS_TYPE_CODE["news_article"],
}

#: Exact source → provider_type code assignments — the pipeline-owned
#: official gov-family sources + the repo's own digest + the UGC platform
#: that arrives as its own source (the rest classify by the substring
#: guards / the web default; see NewsOriginClassifier.standard).
SOURCE_PROVIDER_TYPE: dict[str, int] = {
    "gov": PROVIDER_TYPE_CODE["prc_gov"],
    "gov_policy": PROVIDER_TYPE_CODE["prc_gov"],
    "gov_yaowen": PROVIDER_TYPE_CODE["prc_gov"],
    "ndrc": PROVIDER_TYPE_CODE["prc_gov"],
    "pboc_lpr": PROVIDER_TYPE_CODE["prc_gov"],
    "pboc_omo": PROVIDER_TYPE_CODE["prc_gov"],
    "pboc_oma": PROVIDER_TYPE_CODE["prc_gov"],
    "ai_daily": PROVIDER_TYPE_CODE["ai_digest"],
    "zhihu": PROVIDER_TYPE_CODE["social_media"],
}

# --- Origin rules: substring guards ------------------------------------------
#
# Order matters: OFFICIAL media beats SOCIAL (a 央视 group-account handle
# must not out-rank the outlet itself), and both beat the defaults. Case-
# insensitive `in` over the LOWERED source string — the scraped variants
# carry prefixes/domains (ai.xueqiu.com, news.cctv.cn, guba.eastmoney.com).

#: Case-insensitive substrings identifying a PRC OFFICIAL-MEDIA outlet:
#: central state media + any *.gov.cn domain. Written after the direct
#: cctv.cn scrapes (news.cctv.cn / jingji.cctv.com) landed provider_type 3
#: web while the same outlet captured through the gov aggregator
#: (author=央视网) landed prc_gov — the outlet, not the capture channel,
#: decides the family (2026-11-29). DOMAIN needles are DOT-PREFIXED
#: (".gov.cn", ".news.cn") so only real subdomains match — a bare suffix
#: needle would swallow look-alike registrants (sputniknews.cn,
#: 3news.cn both contain "news.cn" as a plain substring).
OFFICIAL_MEDIA_SOURCE_SUBSTRINGS: tuple[str, ...] = (
    # any government domain — the strongest, cheapest guard
    ".gov.cn",
    "中国政府网", "发改委网站", "国新办",
    # central television / broadcast (央视网, news.cctv.cn, jingji.cctv.com)
    "cctv", "央视", "cntv",
    # Xinhua (新华网 / 新华社 / its news.cn domain) + the group's
    # 上海证券报/中国证券网 (cnstock), 中国证券报 (中证网), 中国金融信息网,
    # 经济参考报
    "xinhuanet", "新华网", "新华社", ".news.cn", "cnstock",
    "中证网", "中国金融信息网", "经济参考报",
    # People's Daily + Economic Daily family
    ".people.com.cn", "人民网", "人民日报",
    "经济日报", "中国经济网",
    # Guangming / CNR / China News / China Daily / China.com.cn / CRI
    ".gmw.cn", "光明网", "光明日报",
    ".cnr.cn", "央广", "中央人民广播",
    "chinanews", "中新网", "中国新闻网",
    "chinadaily", "中国日报",
    ".china.com.cn", "中国网",
    ".cri.cn", "国际在线",
)

#: Case-insensitive substrings identifying a SOCIAL-MEDIA / UGC platform
#: source (the scraped variants: 知乎专栏, ai.xueqiu.com, guba.eastmoney.com,
#: caifuhao.eastmoney.com, www.jiuyangongshe.com, broker communities …).
SOCIAL_MEDIA_SOURCE_SUBSTRINGS: tuple[str, ...] = (
    "zhihu", "知乎", "xueqiu", "雪球", "weibo", "微博",
    "guba", "股吧", "caifuhao", "财富号", "淘股吧", "tgb.cn",
    "jiuyangongshe", "韭研公社", "bilibili", "哔哩",
    "hstong", "华盛通", "itiger", "老虎社区", "moomoo", "富途",
    "longbridge", "长桥", "blockbeats",
)

# The substring guards' codes (kept beside their needle lists so a family
# change never edits two files).
OFFICIAL_MEDIA_PROVIDER_TYPE_CODE = PROVIDER_TYPE_CODE["prc_gov"]
OFFICIAL_MEDIA_NEWS_TYPE_CODE = NEWS_TYPE_CODE["news_article"]
SOCIAL_MEDIA_PROVIDER_TYPE_CODE = PROVIDER_TYPE_CODE["social_media"]
SOCIAL_MEDIA_NEWS_TYPE_CODE = NEWS_TYPE_CODE["social_media"]

# The semantic defaults (the long-tail norms — see the module docstring).
DEFAULT_PROVIDER_TYPE_CODE = PROVIDER_TYPE_CODE["web"]
DEFAULT_NEWS_TYPE_CODE = NEWS_TYPE_CODE["news_article"]

# --- Item rules: deterministic category hints --------------------------------

#: Sources whose items are ANNOUNCEMENTS — outside the discourse taxonomy
#: by construction (the audits show them 97-100% category 99 other, every
#: year): their "kind" lives one level up in the source itself.
ANNOUNCEMENT_SOURCE_EXACT: frozenset[str] = frozenset({
    "gov", "gov_policy", "gov_yaowen", "ndrc",
    "pboc_lpr", "pboc_omo", "pboc_oma",
})

#: The repo's own AI digest is evidence-based analysis by construction
#: (the digested corpus reads 95% category 1 analysis).
AI_DIGEST_SOURCE_EXACT: frozenset[str] = frozenset({"ai_daily"})

#: A zhihu title ASKING about the coming session(s) — the detector's
#: asks-tomorrow shape (明天怎么走？) as a conservative regex: a forward
#: window term + a question mark, or a stock phrase that only question
#: titles carry. The discussion hint fires only as the detector's
#: low-confidence fallback, never over a jev read.
ASKING_TITLE_RE: re.Pattern[str] = re.compile(
    r"(明天|明日|后市|下周)[^？?]*[？?]"
    r"|(怎么走|如何走|会涨吗|会跌吗|还能涨吗|还能跌吗|怎么看)"
)

# Hint codes (same beside-the-rule-table discipline as above).
ANNOUNCEMENT_HINT_CODE = NEWS_CATEGORY_CODE["other"]
AI_DIGEST_HINT_CODE = NEWS_CATEGORY_CODE["analysis"]
ASKING_TITLE_HINT_CODE = NEWS_CATEGORY_CODE["discussion"]
HINT_DEFAULT_CODE = NEWS_CATEGORY_CODE["other"]
