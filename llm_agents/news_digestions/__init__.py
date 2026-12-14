"""llm_agents.news_digestions — Per-article LLM digestion agent.

Summarizes every text.news article and scores its sentiment in [-5, 5],
persisting one row per article into ``text.news_digestions`` (canonical
DDL: database/sql/text/news_digestions.sql). The production engine is the
resident Jev decision model (``jev_digest``); the generative chat path
(``agent``) delegates to a registered online-search provider's plain
chat completion (no web search involved). Digestions are content-only.

Package layout (small files, builds.text-style):

  * ``agent`` — the generative chat digestion prompt (Chinese analyst:
    2-4 sentence summary + strict-JSON ``{"summary", "sentiment"}``
    contract), fence-tolerant parsing with the score clamped to [-5, 5]
    (the DDL CHECK), and ``digest_article`` (one article -> one row
    dict, one parse-retry).
  * ``jev_digest`` — the Jev (System One) digestion engine: bullish /
    bearish / intensity reads composed into the sentiment, plus the four
    registered verdict reads — ``is_stimulus`` (does the article carry
    concrete content that could stimulate some industry's market: the
    CATALYST test), ``is_market`` (is the article ABOUT the market, news,
    analysis AND investor discussions: the market-RELEVANCE test),
    ``is_industry`` (is a specific industry / sector or its companies the
    subject, real-economy news AND sector discussion: the
    industry-RELEVANCE test; it reads a state without the article's
    industry tag) and ``is_funding`` (does the article EXPLICITLY report
    new capital about to flow — state-backed funds investing an industry,
    central increases, explicit market-entry arrangements: the
    FUNDING-inflow test; KEYWORD-GATED on static.keyword_maps category
    'funding') — plus the gated policy-importance score read
    (importance_score → the rounded importance_rank, 'news_importance'
    普通/部委级/中央级, gated on keyword 'official'). The first three
    verdicts replaced the former finance-relevance bool (2026-12-07);
    funding + importance shipped the same day behind their gates. Also
    the builds.text side task that runs the engine.
  * ``store`` — the work queue (articles missing a digestion row; title-
    only placeholders skipped unless asked) and the (news_id)-keyed
    upsert into text.news_digestions.
  * ``fake_news`` — the fake-news detector (``FakeNewsDetector``),
    running alongside the sentiment read on EVERY digested article:
    a Jev (System One) category read (discussion / analysis / opinion /
    statement -> ``category``, label_dim ``news_category``) plus the
    disingenuous tomorrow-question verdict -> ``is_fake_news`` (a title
    asking 明天怎么走 while the same origin's earlier items already
    made explicit directional statements; opinions never trigger it).
  * ``verdict_backfill`` — the resumable queue behind the jev verdict
    reads (rows still missing one: a NULL ``p_*``).
  * ``cli``   — argparse CLI (run / list / backfill-category /
    backfill-verdicts, date/industry/source windows, --force,
    --dry-run, --concurrency).

CLI::

    python -m llm_agents.news_digestions run [--limit 100] [--force] \
        [--start-date …] [--end-date …] [--industry BANKS] [--source gov]
    python -m llm_agents.news_digestions list [--limit 20]
    python -m llm_agents.news_digestions backfill-verdicts [--limit 0]

(``python -m llm_agents digest|digestions …`` dispatches here too, see
llm_agents.__main__.)

The package re-exports its public surface so ``from
llm_agents.news_digestions import X`` keeps working regardless of which
file X lives in.
"""
from __future__ import annotations

from llm_agents.news_digestions.agent import (
    DigestionError, build_digest_messages, digest_article,
    digest_system_prompt, parse_digest_json, truncate_content,
)
from llm_agents.news_digestions.fake_news import (
    FakeNewsConfig, FakeNewsDetector, FakeNewsVerdict,
)
from llm_agents.news_digestions.store import (
    DIGESTIONS_TABLE, count_pending, fetch_digestions,
    fetch_pending_articles, fetch_prior_articles,
    fetch_undetected_articles, update_digestion_verdict,
    upsert_digestions,
)
from llm_agents.news_digestions.cli import main

__all__ = [
    "DigestionError",
    "digest_system_prompt", "build_digest_messages", "parse_digest_json",
    "truncate_content", "digest_article",
    "FakeNewsConfig", "FakeNewsDetector", "FakeNewsVerdict",
    "DIGESTIONS_TABLE", "fetch_pending_articles", "fetch_prior_articles",
    "fetch_undetected_articles", "update_digestion_verdict",
    "upsert_digestions", "fetch_digestions", "count_pending",
    "main",
]
