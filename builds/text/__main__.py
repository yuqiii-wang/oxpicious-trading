"""builds.text — CLI entry point: load downloaded news into the text schema.

Pipeline (all steps reuse one DB connection):

  1. Connect + fetch the stored text.news state FIRST — the zhihu loader's
     title disambiguation claims stored titles from it so re-runs reproduce
     them instead of renaming already-stored answers into new rows (the
     duplicate-row guard; details in builds.text.loaders.zhihu).
  2. Parse the downloaded news artifacts (builds.text.loaders) for the
     requested --sources (zhihu items deduped across artifacts by
     ContentID — the same answer is routinely captured by the tmr_forcast
     and tday_snapshot/lookback artifacts of one market date).
  3. Restrict to the --start-date / --end-date window (default: all dates).
  3b. Enrich contents whose src images parse to text (builds.text.image_text —
     the jev vision gate "text screenshot?" then OCR; the parsed anchors are
     removed, the URL + transcription appended as a ````ocr fenced block).
  4. Tag industries + extract keywords (builds.text.keywords — integrated
     static.keyword_maps seed + sec_classification catalog metadata).
  5. Upsert text.news (only the new/changed articles — the stored state
     decides), refresh text.news_keywords for those articles (the corpus
     stats doc_freq / idf are the view text.news_keyword_stats — nothing
     to maintain), fill today_industry_change from
     stats.industry_basic_stats, recompute the is_big_fluctuation flag
     on text.news + llm.llm_qa (builds.text.big_market_mv — on text.news
     only the rows whose flag flips), and rewrite
     llm.llm_qa_keywords — the QA corpus's keyword audit (same vocabulary
     and negation rules), full-recompute over the ACTIVE llm_qa rows when
     a Q&A changed since the last rewrite.
  6. ai_daily source: store the downloaded Q&A envelopes into
     llm.llm_qa (+ llm.llm_qa_refs / news-group provenance) via
     builds.text.ai_daily_qa — idempotent per (question, qa_date), the
     DB half of downloads.macro.ai_daily since its --store removal.
  7. Source Data Audit: refresh monitor.src_data_audit's news + ai_daily
     rows (builds.text.src_data_audit — coverage per news pipeline source
     and per AI daily store, aggregated over the stored tables).  Runs on
     every build, the no-rows-in-scope path included.

Incremental semantics: text.news upserts are idempotent (also across runs —
stored titles are claimed back by their records) and touch only the
new/changed articles (word_count is the content proxy — downloaded files
are immutable per (title, source, date)); keyword rows are rewritten only
for articles whose stored word_count/industry_id changed. --force rewrites
every article in the selected window.

The schema is owned by database/sql/text/*.sql — run those first on a fresh
database; this build exits with a hint when the tables are missing.

Usage::

    python -m builds.text                                   # all sources
    python -m builds.text --sources gov,zhihu               # subset
    python -m builds.text --start-date 2026-09-01           # date window
    python -m builds.text --force                           # refresh all keyword rows
    python -m builds.text --no-keywords                     # text.news only
    python -m builds.text --no-image-text                   # skip the image OCR enrichment

The :class:`TextBuild` entry class (a :class:`DataBuild` subclass) owns
the runtime lifecycle; the loaders/keywords modules are pandas-free so
they stay importable at module level.
"""
from __future__ import annotations

import datetime
import sys
from typing import List, Optional

from _common.data_build import DataBuild
from _common.log_setup import setup_logging

from builds.text import big_market_mv, upsert
from builds.text.ai_daily_qa import AiDailyQaSync
from builds.text.keywords import extract_for_articles
from builds.text.loaders import ALL_SOURCES, load_news, load_zhihu_comments
from builds.text.src_data_audit import TextSourceDataAudit

logger = setup_logging("text")

TODAY_STR = datetime.date.today().isoformat()


def _parse_date_arg(value: Optional[str], flag: str) -> Optional[datetime.date]:
    if not value:
        return None
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        logger.error("    [FATAL] invalid %s (expected YYYY-MM-DD): %s",
                     flag, value)
        sys.exit(2)


async def _tables_exist(conn, tables: List[str]) -> List[str]:
    """Return the subset of schema-qualified *tables* missing from the DB."""
    missing = []
    for table in tables:
        schema, name = table.split(".", 1)
        exists = await conn.fetchval(
            "SELECT EXISTS (SELECT FROM information_schema.tables "
            "WHERE table_schema = $1 AND table_name = $2)", schema, name)
        if not exists:
            missing.append(table)
    return missing


class TextBuild(DataBuild):
    """``python -m builds.text`` — downloaded news → text.news(+keywords)."""

    title = "BUILD TEXT  ·  downloaded news -> text.news"
    component = "text"

    def add_arguments(self, parser) -> None:
        parser.add_argument("--sources", type=str, default=None,
                            help=f"Comma-separated source subset. Default: all of "
                                 f"{','.join(ALL_SOURCES)}")
        parser.add_argument("--start-date", type=str, default=None,
                            help="Only load articles dated on/after YYYY-MM-DD.")
        parser.add_argument("--end-date", type=str, default=None,
                            help="Only load articles dated on/before YYYY-MM-DD.")
        parser.add_argument("--force", action="store_true",
                            help="Rewrite keyword rows for every article (default: only "
                                 "new/changed articles).")
        parser.add_argument("--no-keywords", action="store_true",
                            help="Skip text.news_keywords (text.news only).")
        parser.add_argument("--no-industry-change", action="store_true",
                            help="Skip the today_industry_change update.")
        parser.add_argument("--no-digest", action="store_true",
                            help="Skip the jev news_digestions side task "
                                 "(default: jev-digest newly loaded articles).")
        parser.add_argument("--no-image-text", action="store_true",
                            help="Skip the image → embedded-text enrichment "
                                 "(jev text-screenshot gate + OCR; default: parse "
                                 "src images into ````ocr content blocks).")

    def apply_args(self) -> None:
        self.sources = ([s.strip() for s in self.args.sources.split(",") if s.strip()]
                        if self.args.sources else None)
        self.start = _parse_date_arg(self.args.start_date, "--start-date")
        self.end = _parse_date_arg(self.args.end_date, "--end-date")

    def header_fields(self) -> dict:
        return {
            "Sources": ",".join(self.sources or ALL_SOURCES),
            "Window": f"{self.start or '…'} → {self.end or '…'}",
            "Mode": "force (refresh keyword rows)" if self.args.force else "incremental",
            "Today": TODAY_STR,
        }

    async def run(self) -> None:
        from _common.build_commons import bulk_upsert_async

        # --- 1. Connect + load the stored news state ------------------------
        # BEFORE parsing: the stored-row map (author/url/news_id per zhihu
        # (title, date)) feeds the zhihu loader's stored-row claim, so a
        # re-run reproduces the stored keys instead of renaming
        # already-stored answers into new rows when the parsed artifact set
        # drifts (duplication guard — see builds.text.loaders.zhihu).
        logger.info("\n[1/5] Connecting to database …")
        conn = await self.connect_db()
        # Conn-scoped step instances — every DB call below routes through
        # them (upsert module-level names remain the pure helpers/constants).
        upserter = upsert.TextUpsert(conn)
        qa = AiDailyQaSync(conn)
        big_mv = big_market_mv.BigMarketMv(conn)
        src_audit = TextSourceDataAudit(conn)
        try:
            tables = ["text.news", "text.news_keywords"]
            if self.sources is None or "ai_daily" in self.sources:
                tables += ["llm.llm_qa", "text.news_groups",
                           "text.news_group_items", "llm.llm_qa_refs"]
            missing = await _tables_exist(conn, tables)
            if missing:
                logger.error("    [FATAL] missing tables %s — run "
                             "database/sql/text/*.sql first", missing)
                sys.exit(1)
            pre_existing = await upserter.fetch_existing_news()
            zhihu_stored_rows = {
                (title, date): {"author": entry.get("author"),
                                "url": entry.get("url"),
                                "news_id": entry["news_id"]}
                for (title, source, date), entry in pre_existing.items()
                if source == "zhihu"
            }

            # --- 2. Parse downloaded artifacts -------------------------------
            logger.info("\n[2/5] Parsing downloaded news …")
            rows = load_news(self.sources, zhihu_stored_rows)
            if self.start:
                rows = [r for r in rows if r["date"] >= self.start]
            if self.end:
                rows = [r for r in rows if r["date"] <= self.end]
            if not rows:
                logger.info("    no rows in scope — nothing to load")
                # The audit aggregates the STORED tables, so it refreshes
                # even when this run loads nothing.
                await src_audit.upsert()
                return
            logger.info("    %d articles in scope (%s → %s)",
                        len(rows), min(r["date"] for r in rows),
                        max(r["date"] for r in rows))

            # --- 2b. Image → embedded-text enrichment ------------------------
            # Src images (zhihu comment_img anchors; item-level images the
            # day any source carries them) gate through the jev vision read
            # ("text screenshot?") and OCR into ````ocr fenced blocks —
            # BEFORE tagging, so word_count / keywords see the final
            # content. Fail-soft: an unreachable model host warns here, it
            # never fails the news build (same discipline as 4b).
            if self.args.no_image_text:
                logger.info("\n[2b/5] image → text enrichment skipped "
                            "(--no-image-text)")
            else:
                logger.info("\n[2b/5] Enriching contents with src images "
                            "(jev gate + OCR) …")
                try:
                    from builds.text.image_text import (
                        ImageTextConfig, NewsImageTextEnricher)

                    enricher = NewsImageTextEnricher(ImageTextConfig())
                    stats = await enricher.enrich_rows(rows)
                    logger.info(
                        "    [image-text] %d/%d rows changed (candidates %d, "
                        "prefilter-skipped %d, gate-text %d, gate-chart %d, "
                        "gate-other %d, blocks %d, charts %d, failed %d)",
                        stats["rows_changed"], stats["rows"],
                        stats.get("candidates", 0),
                        stats.get("prefilter_skipped", 0),
                        stats.get("gate_yes", 0), stats.get("gate_chart", 0),
                        stats.get("gate_no", 0),
                        stats.get("blocks", 0), stats.get("charts", 0),
                        stats.get("failed", 0))
                except Exception as exc:
                    logger.warning(
                        "    [image-text] skipped (%s: %s) — catch up "
                        "with temp_scripts/backfill_news_comment_ocr.py",
                        type(exc).__name__, exc)

            # --- 3. Industry tags + keyword extraction -----------------------
            if not self.args.no_keywords:
                logger.info("\n[3/5] Tagging industries + extracting keywords …")
                extract_for_articles(rows)
                tagged = sum(1 for r in rows if r.get("industry_id"))
                kw_total = sum(len(r.get("keywords", {})) for r in rows)
                logger.info("    %d/%d articles industry-tagged, %d keyword rows",
                            tagged, len(rows), kw_total)
            else:
                logger.info("\n[3/5] Keyword extraction skipped (--no-keywords)")

            # --- 4. Upsert text.news ----------------------------------------
            # The pre-upsert state decides what this run writes: only new /
            # changed articles are upserted (and tokenized + indexed);
            # unchanged ones are skipped — until 2026-11-27 every in-scope
            # article was re-upserted on every run.
            plan = upsert.plan_article_writes(
                rows, pre_existing, force=self.args.force)
            logger.info("\n[4/5] Upserting %d articles into text.news "
                        "(%d in scope, %d unchanged, %d to re-keyword) …",
                        len(plan.upsert_rows), len(rows), plan.unchanged,
                        len(plan.keyword_rows))
            # KEEP UPSERT (not COPY): rows include EXISTING articles whose
            # columns changed — real PK conflicts by design.
            # Conflict key uses title_hash (WRITER-computed md5(title), see
            # build_news_rows — not a GENERATED column, which can't ride in
            # writer rows); the raw-title PK broke at the btree index-entry
            # cap on multi-KB titles (2026-11-20).
            news_rows = upsert.build_news_rows(plan.upsert_rows)
            if news_rows:
                await bulk_upsert_async(conn, upsert.NEWS_TABLE, news_rows,
                                        ["title_hash", "source", "date"])
            # search_tsv (TSV_SPECS): new rows and rows still without a
            # vector are indexed (the IS NULL guard skips the rest); a
            # stored row whose content changed is re-indexed unconditionally
            # — the guard would keep its stale vector.
            from _common.tokenization import SearchIndexer
            indexer = SearchIndexer.get()
            await indexer.set_search_tsv_async(
                conn, upsert.NEWS_TABLE, upsert.build_news_rows(plan.index_rows),
                only_missing=True)
            await indexer.set_search_tsv_async(
                conn, upsert.NEWS_TABLE, upsert.build_news_rows(plan.reindex_rows),
                only_missing=False)
            # news_ids: the stored rows among the just-written / re-keyword
            # articles (PK probes — not a second read of the whole table).
            written_ids = await upserter.fetch_news_ids_by_key(
                plan.upsert_rows + plan.keyword_rows)
            articles = upsert.map_news_ids(plan.keyword_rows, written_ids)

            # --- text.news_comments (zhihu only for now) ---------------------
            # Loader rows are PK-deduped in-batch; fetch_existing_comment_pks +
            # filter_new_comments drop already-stored PKs before the write, so a
            # re-run is idempotent and the upsert never conflicts twice.
            if self.sources is None or "zhihu" in self.sources:
                comment_rows = load_zhihu_comments(zhihu_stored_rows)
                # Every stored article's id (the pre-upsert state) plus the
                # ones this run just wrote.
                news_id_by_key = {
                    key: entry["news_id"] for key, entry in pre_existing.items()}
                news_id_by_key.update(written_ids)
                comments = upsert.build_comment_rows(comment_rows, news_id_by_key)
                existing_pks = await upserter.fetch_existing_comment_pks(comments)
                new_comments = upsert.filter_new_comments(comments, existing_pks)
                logger.info("    [DB] comments: %d parsed, %d resolved to news, "
                            "%d new", len(comment_rows), len(comments), len(new_comments))
                if not self.args.no_image_text:
                    # The same enrichment as the 2b phase, for the inline
                    # comment images — embed BEFORE the write so search_tsv
                    # lands on the final content. Fail-soft like 2b.
                    try:
                        from builds.text.image_text import (
                            ImageTextConfig, NewsImageTextEnricher)

                        comment_enricher = NewsImageTextEnricher(
                            ImageTextConfig())
                        c_stats = await comment_enricher.enrich_rows(
                            new_comments)
                        logger.info(
                            "    [image-text] comments: %d/%d changed "
                            "(candidates %d, gate-text %d, gate-chart %d, "
                            "gate-other %d, blocks %d, charts %d, failed %d)",
                            c_stats["rows_changed"], c_stats["rows"],
                            c_stats.get("candidates", 0),
                            c_stats.get("gate_yes", 0),
                            c_stats.get("gate_chart", 0),
                            c_stats.get("gate_no", 0),
                            c_stats.get("blocks", 0),
                            c_stats.get("charts", 0),
                            c_stats.get("failed", 0))
                    except Exception as exc:
                        logger.warning(
                            "    [image-text] comments skipped (%s: %s) — "
                            "catch up with "
                            "temp_scripts/backfill_news_comment_ocr.py",
                            type(exc).__name__, exc)
                await upserter.insert_comments(new_comments)

            # --- llm.llm_qa (ai_daily envelopes) --------------------------
            # The DB half of downloads.macro.ai_daily (artifact-only since
            # its --store removal): answers -> llm.llm_qa, references ->
            # provenance, deduped on (question, qa_date). Runs AFTER the
            # news upsert — refs resolve to the news_ids just written.
            if self.sources is None or "ai_daily" in self.sources:
                n_qa, n_skip = await qa.sync()
                logger.info("    [DB] ai_daily Q&A: %d stored, %d already "
                            "present", n_qa, n_skip)

            # --- monitor.src_data_audit (news + ai_daily rows) ----------
            # The Source Data Audit's text half: coverage per news
            # pipeline source + per AI daily store over what is now
            # stored (this run's upserts included). Whole-corpus, so it
            # runs whatever the --sources subset was.
            await src_audit.upsert()

            # --- is_big_fluctuation (text.news + llm.llm_qa) -----------------
            # Full-recompute flag pass: big-move trigger days from the
            # industry composite closes + the 5-trading-day cooldown, one
            # UPDATE per table (idempotent — also heals rows stored
            # directly by llm_agents since the last run).
            mv = await big_mv.apply()
            logger.info("    [DB] is_big_fluctuation: %d news / %d llm_qa "
                        "rows touched", mv["news_touched"], mv["qa_touched"])

            # --- search lexicon DF stats (text.search_lexicon_df) ---------
            # All of this build's tsv writes are done — recompute the
            # high-DF lexeme rows the MCP text_search ranking strategy
            # reads (news / news_comments / llm_qa here; the llm_agents
            # storages refresh their own tables at write time).
            for tbl in (upsert.NEWS_TABLE, "text.news_comments",
                        "llm.llm_qa"):
                n_lex = await SearchIndexer.get().refresh_lexicon_df_async(
                    conn, tbl)
                logger.info("    [DB] lexicon DF stats: %s — %d lexemes",
                            tbl, n_lex)

            # --- 4b. jev digestions (text.news_digestions) -------------------
            # Side task over the SAME connection: the local jev decision
            # model (onejev-1.6-4b, POST /v1/systemone) scores a sentiment
            # for every JUST-LOADED article still missing a digestion row
            # (idempotent — rows digested earlier, e.g. by the chat
            # engine, are skipped; --force does NOT re-digest). Fail-soft:
            # an unreachable model host warns here, it never fails the
            # news build — catch up later with
            # `python -m llm_agents.news_digestions run --engine jev`.
            if self.args.no_digest:
                logger.info("\n[4b/5] jev digestions skipped (--no-digest)")
            else:
                logger.info("\n[4b/5] jev digestions for newly loaded "
                            "articles …")
                try:
                    from llm_agents.news_digestions.jev_digest import (
                        digest_new_articles_jev,
                    )
                    stats = await digest_new_articles_jev(
                        conn, [news_id for news_id, _r in articles])
                    logger.info(
                        "    [DB] text.news_digestions: %d digested, "
                        "%d failed, %d still pending (jev)",
                        stats["digested"], stats["failed"],
                        stats["pending"])
                except Exception as exc:
                    logger.warning(
                        "    [DB] jev digestions skipped (%s: %s) — "
                        "catch up with `python -m "
                        "llm_agents.news_digestions run --engine jev`",
                        type(exc).__name__, exc)

            # --- 4. text.news_keywords --------------------------------------
            if self.args.no_keywords:
                logger.info("\n[5/5] text.news_keywords skipped (--no-keywords)")
                return
            logger.info("\n[5/5] Writing text.news_keywords …")
            kw_rows = await upserter.refresh_keyword_rows(articles)
            # The keyword-audit rollup (text.news_keyword_audit — the
            # Market Sentiments page's Ask AI insight metrics read it)
            # only changes when keyword rows change: refresh it when the
            # rewrite wrote rows (the whole-table CONCURRENTLY refresh on a
            # run that changed no keyword row was ~2 s of reads for nothing).
            # information_schema misses matviews, so the fresh-install
            # case (13_news_keyword_audit.sql not applied yet) warns
            # instead of failing the build.
            if kw_rows:
                try:
                    await conn.execute(
                        "REFRESH MATERIALIZED VIEW CONCURRENTLY "
                        "text.news_keyword_audit")
                except Exception as exc:
                    logger.warning(
                        "    [DB] news_keyword_audit refresh skipped "
                        "(run database/sql/text/13_news_keyword_audit.sql): %s",
                        exc)
            # --- 4b. llm.llm_qa_keywords — the QA corpus's keyword audit
            #     (the ai-market-qa insight metrics read its rollup view;
            #     missing-table fresh installs warn like the matview above).
            try:
                n_qa_kw = await upserter.rewrite_qa_keyword_rows()
                logger.info("    [DB] llm_qa_keywords: %d rows", n_qa_kw)
            except Exception as exc:
                logger.warning(
                    "    [DB] llm_qa_keywords rewrite skipped "
                    "(run database/sql/text/llm/12_llm_qa_keywords.sql): %s",
                    exc)
            if not self.args.no_industry_change:
                n = await upserter.apply_today_industry_change(articles)
                logger.info("    [DB] today_industry_change set for %d "
                            "(industry, date) pairs", n)
        finally:
            from _common.db_commons import close_pools_async
            await close_pools_async()

        logger.info("BUILD TEXT DONE — wall time %.1fs",
                    (datetime.datetime.now() - self.t0_datetime).total_seconds())

    # text reports its wall time inline (DONE banner) — base template's
    # print_wall_time still fires; keep the old datetime-based value handy.
    @property
    def t0_datetime(self) -> datetime.datetime:
        return datetime.datetime.fromtimestamp(self.t0)


if __name__ == "__main__":
    TextBuild().execute()
