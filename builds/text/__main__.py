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
     static.keyword_maps seed + sec_classification catalog metadata). An
     unchanged article of a source stamped with the current taxonomy
     (text.keyword_taxonomy_state) carries its stored tags instead — the
     extraction runs only where something can have moved.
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
  8. External rows (a full unwindowed run, and ``--external-only``): text.news
     rows stored OUTSIDE the file loaders — the Q&A / web-reference articles
     llm_agents.online_search_summary writes — join the keyword corpus. Their
     missing search_tsv rows are healed, and their text.news_keywords rows
     are synced under their own ``__external__`` taxonomy stamp (missing rows
     only while the stamp is current; every non-empty external row when it is
     absent, different, or under --force).

Incremental semantics: text.news upserts are idempotent (also across runs —
stored titles are claimed back by their records) and touch only the
new/changed articles (word_count is the content proxy — downloaded files
are immutable per (title, source, date)); keyword rows are rewritten only
for articles whose stored word_count/industry_id changed — and for EVERY
in-scope article of a source whose stored keyword rows predate the current
taxonomy (text.keyword_taxonomy_state: a changed seeded vocabulary
re-derives and re-keywords the whole source; an unwindowed run then
stamps the sources it covered). --force rewrites every article in the
selected window.

With --archive: the archive repair mode (_common.archive_compare,
user-directed 2026-12-16) — the staged loaders are re-parsed and compared
against text.news over the FULL in-scope history, ONE comparison per
--sources source (keys = the text.news PK members (date, source,
title_hash); value compare on word_count, the content proxy per the
incremental contract above; scope_col = source, so the target read binds
the source exactly). The comparison's recompute set (missing ∪ divergent)
is forced through the write plan (step 4) — the stored-state skip would
have caught the same rows, the plan injection makes the contract literal —
and the keyword/digest/index stages run for the recomputed records per
their stage flags exactly as for any written row. Rows stored but absent
from the staged source ("db-only" — external Q&A / web-ref rows, rows
whose files rotated away) are REPORTED per source, never deleted.
llm.llm_qa's staged envelopes are inherently re-compared whole by
AiDailyQaSync.sync every run (idempotent per (question, qa_date)); the
Source Data Audit (monitor.src_data_audit) refreshes on every build
including this one. Mutually exclusive with --force (and --date — this
task has window flags instead; the window narrows the comparison's
dates, the --sources subset narrows its sources).

The schema is owned by database/sql/text/*.sql — run those first on a fresh
database; this build exits with a hint when the tables are missing.

Usage::

    python -m builds.text                                   # all sources
    python -m builds.text --sources gov,zhihu               # subset
    python -m builds.text --start-date 2026-09-01           # date window
    python -m builds.text --force                           # refresh all keyword rows
    python -m builds.text --no-keywords                     # text.news only
    python -m builds.text --no-image-text                   # skip the image OCR enrichment
    python -m builds.text --external-only                   # only Q&A / web-ref rows
    python -m builds.text --archive                         # full staged-vs-DB repair comparison

The :class:`TextBuild` entry class (a :class:`DataBuild` subclass) owns
the runtime lifecycle; the loaders/keywords modules are pandas-free so
they stay importable at module level.
"""
from __future__ import annotations

import datetime
import sys
from typing import Any, Dict, FrozenSet, List, Optional, Set, Tuple

from _common.data_build import DataBuild
from _common.log_setup import setup_logging

from builds.text import big_market_mv, upsert
from builds.text.ai_daily_qa import AiDailyQaSync
from builds.text.keywords import (
    ArticleTagger,
    stable_sources,
    taxonomy_fingerprint,
)
from builds.text.loaders import (
    ALL_SOURCES,
    FILE_LOADER_SOURCES,
    load_news,
    load_zhihu_comments,
)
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
        parser.add_argument("--external-only", action="store_true",
                            help="Skip file-loader sources; only heal missing "
                                 "search_tsv and sync text.news_keywords for "
                                 "external (Q&A / web-ref) text.news rows.")
        # --archive repair mode (user-directed 2026-12-16) — the usage
        # contract (--archive ⊕ --force) is validated centrally in
        # DataPipeline.parse_argv; the window flags compose as scope.
        self.add_archive_arg(parser)

    def apply_args(self) -> None:
        self.sources = ([s.strip() for s in self.args.sources.split(",") if s.strip()]
                        if self.args.sources else None)
        self.start = _parse_date_arg(self.args.start_date, "--start-date")
        self.end = _parse_date_arg(self.args.end_date, "--end-date")

    def header_fields(self) -> dict:
        return {
            "Sources": ("external-only (Q&A / web refs)"
                        if self.args.external_only
                        else ",".join(self.sources or ALL_SOURCES)),
            "Window": f"{self.start or '…'} → {self.end or '…'}",
            "Mode": ("force (refresh keyword rows)" if self.args.force
                     else "archive (full staged-vs-DB comparison)"
                     if self.args.archive
                     else "incremental"),
            "Today": TODAY_STR,
        }

    async def _collect_external_keyword_articles(
        self,
        upserter: upsert.TextUpsert,
        stable: FrozenSet[str],
        skip_news_ids: Set[int],
    ) -> Tuple[List[Tuple[int, Dict[str, Any]]], bool]:
        """Derive keywords for non-file-loader text.news rows (Q&A / web refs).

        When ``EXTERNAL_SOURCES_STAMP`` matches the current taxonomy (and not
        ``--force``), only rows missing text.news_keywords are scanned and
        zero-hit rows are skipped; otherwise all non-empty external rows are
        re-derived and the caller stamps ``EXTERNAL_SOURCES_STAMP``.
        """
        only_missing = (
            upsert.EXTERNAL_SOURCES_STAMP in stable and not self.args.force
        )
        candidates = await upserter.fetch_external_keyword_candidates(
            FILE_LOADER_SOURCES, only_missing=only_missing)
        if skip_news_ids:
            candidates = [
                r for r in candidates if int(r["news_id"]) not in skip_news_ids
            ]
        if not candidates:
            logger.info("    [external] 0 external articles to keyword "
                        "(mode=%s)", "missing-only" if only_missing else "full")
            return [], not only_missing
        ArticleTagger().run(candidates)
        to_write = [
            (int(r["news_id"]), r) for r in candidates
            if (not only_missing or r.get("keywords"))
        ]
        n_kw = sum(len(r.get("keywords", {})) for _, r in to_write)
        logger.info(
            "    [external] %d external article(s) scanned (mode=%s) -> "
            "%d to rewrite (%d keyword rows)",
            len(candidates), "missing-only" if only_missing else "full",
            len(to_write), n_kw)
        return to_write, not only_missing

    # ------------------------------------------------------------------
    # --archive repair mode (user-directed 2026-12-16)
    # ------------------------------------------------------------------
    @staticmethod
    def _row_word_count(row: Dict[str, Any]) -> float:
        """The row's word_count — the content proxy — computing it off the
        staged content when no derivation ran (--no-keywords). Same
        definition the tagging uses (KeywordTaxonomy.word_count: CJK
        chars + ASCII word tokens over title + body). Computes WITHOUT
        mutating the row: a --no-keywords row must keep carrying no
        word_count so plan_article_writes' stored-values carry stays
        intact (the 2026-11-28 caution — a parsed row with a word_count
        but no industry_id would blank the stored derived columns)."""
        wc = row.get("word_count")
        if wc is None:
            from builds.text.keywords import KeywordTaxonomy

            wc = KeywordTaxonomy.word_count(
                row["title"] + "\n" + (row.get("content") or ""))
        return float(wc)

    def _archive_news_frame(self, rows: List[Dict[str, Any]]):
        """One source's staged loader rows as the comparison's source
        frame: keys (date, source, title_hash) = the text.news PK
        members (pk_news = title_hash, source, date — the ON CONFLICT
        key the upsert writes, title_hash = md5(title) computed by the
        writer), value col word_count (the ONLY source-provided stored
        field the incremental skip compares — never the derived
        industry/keyword columns). Host numpy 1-D arrays through the
        real DataFrame ctor — the sanctioned boundary; no mid-flow
        hybrids."""
        import numpy as np
        import pandas as pd

        from builds.text.upsert import title_hash_of

        return pd.DataFrame({
            "date": np.array([r["date"] for r in rows],
                             dtype="datetime64[ns]"),
            "source": np.array([r["source"] for r in rows], dtype=object),
            "title_hash": np.array(
                [title_hash_of(r["title"]) for r in rows], dtype=object),
            "word_count": np.array(
                [self._row_word_count(r) for r in rows], dtype="float64"),
        })

    async def _archive_comparisons(
        self, conn: Any, rows: List[Dict[str, Any]],
    ) -> Set[Tuple[str, str, datetime.date]]:
        """The --archive plan: ONE ArchiveComparison per staged source.

        Source = the loader rows in this run's scope (--sources narrows
        the sources, the window narrows the dates — scope composition);
        target = text.news, the target read bounded by the comparison's
        own source values (scope_col = source, dates = the source's
        dates). Returns the recompute keys
        {(source, title_hash, date)} — missing ∪ divergent; db-only rows
        are reported by the engine's plan lines, never deleted.
        """
        from _common.archive_compare import (
            ArchiveComparison,
            CallableSourceAdapter,
        )
        from _common.df_utils import to_py_dates

        by_source: Dict[str, List[Dict[str, Any]]] = {}
        for r in rows:
            by_source.setdefault(r["source"], []).append(r)
        logger.info("\n[3c/5] Archive comparison: staged loaders vs "
                    "text.news over the FULL in-scope history …")
        keys: Set[Tuple[str, str, datetime.date]] = set()
        for source, source_rows in sorted(by_source.items()):
            frame = self._archive_news_frame(source_rows)
            comparison = ArchiveComparison(
                source=CallableSourceAdapter(
                    loader=lambda frame=frame: frame,
                    key_cols=("date", "source", "title_hash"),
                    value_cols=("word_count",),
                    label=f"staged {source} rows",
                ),
                target_table=upsert.NEWS_TABLE,
                conn=conn,
                logger=logger,
            )
            plan = await comparison.run()
            if plan.is_noop or comparison.recompute_frame is None:
                continue
            rec_frame = to_py_dates(
                comparison.recompute_frame, ["date"])
            for rec in rec_frame[list(comparison.source.key_cols)].to_dict(
                    orient="records"):
                keys.add(
                    (str(rec["source"]), str(rec["title_hash"]),
                     rec["date"]))
        if not keys:
            logger.info("    [archive] nothing missing or divergent in "
                        "scope — the plan forces no rows")
        return keys

    @staticmethod
    def _force_archive_rows(
        plan: "upsert.ArticleWritePlan",
        rows: List[Dict[str, Any]],
        archive_keys: Set[Tuple[str, str, datetime.date]],
    ) -> "upsert.ArticleWritePlan":
        """Force the comparison's recompute set through the write plan.

        The stored-state skip (word_count-based) already catches the same
        rows; the injection makes the --archive contract LITERAL —
        exactly the comparison's missing ∪ divergent keys ride the
        upsert / keyword / re-index stages even if a future skip
        disagrees — and re-runs the keyword/digest stages for them per
        the pipeline's stage flags. Rows already in a bucket stay once
        (dedupe on the natural key); ``unchanged`` keeps its count (a
        forced row may still be counted there — cosmetic log number
        only)."""
        import dataclasses

        from builds.text.upsert import title_hash_of

        by_key = {
            (r["source"], title_hash_of(r["title"]), r["date"]): r
            for r in rows
        }
        forced = [by_key[k] for k in archive_keys if k in by_key]

        def _keys(bucket):
            return {(r["source"], title_hash_of(r["title"]), r["date"])
                    for r in bucket}

        def _new(bucket):
            seen = _keys(bucket)
            return [r for r in forced
                    if (r["source"], title_hash_of(r["title"]), r["date"])
                    not in seen]

        return dataclasses.replace(
            plan,
            upsert_rows=plan.upsert_rows + _new(plan.upsert_rows),
            keyword_rows=plan.keyword_rows + _new(plan.keyword_rows),
            reindex_rows=plan.reindex_rows + _new(plan.reindex_rows),
        )

    async def _run_external_only(
        self,
        conn: Any,
        upserter: upsert.TextUpsert,
    ) -> None:
        """Incremental external-only slice: missing search_tsv + external keywords."""
        from _common.tokenization import SearchIndexer

        indexer = SearchIndexer.get()
        logger.info("\n[2/3] Healing missing search_tsv on text.news …")
        n_tsv = await indexer.refresh_missing_search_tsv_async(
            conn, upsert.NEWS_TABLE)
        if n_tsv == 0:
            logger.info("    [DB] search_tsv: 0 missing rows on text.news")
        else:
            n_lex = await indexer.refresh_lexicon_df_async(
                conn, upsert.NEWS_TABLE)
            logger.info("    [DB] lexicon DF stats: %s — %d lexemes",
                        upsert.NEWS_TABLE, n_lex)

        if self.args.no_keywords:
            logger.info("\n[3/3] text.news_keywords skipped (--no-keywords)")
            return

        logger.info("\n[3/3] Syncing text.news_keywords for external articles …")
        fingerprint = taxonomy_fingerprint()
        stable = (frozenset() if self.args.force
                  else stable_sources(
                      fingerprint, await upserter.fetch_keyword_fingerprints()))
        ext_articles, stamp_external = await self._collect_external_keyword_articles(
            upserter, stable, set())
        kw_rows = await upserter.refresh_keyword_rows(ext_articles)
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
        if not self.args.no_industry_change and ext_articles:
            n = await upserter.apply_today_industry_change(ext_articles)
            logger.info("    [DB] today_industry_change set for %d "
                        "(industry, date) pairs", n)
        if stamp_external:
            n_st = await upserter.store_keyword_fingerprints(
                {upsert.EXTERNAL_SOURCES_STAMP: fingerprint})
            if n_st:
                logger.info("    [DB] keyword taxonomy stamped for %s",
                            upsert.EXTERNAL_SOURCES_STAMP)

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
            if (not self.args.external_only
                    and (self.sources is None or "ai_daily" in self.sources)):
                tables += ["llm.llm_qa", "text.news_groups",
                           "text.news_group_items", "llm.llm_qa_refs"]
            missing = await _tables_exist(conn, tables)
            if missing:
                logger.error("    [FATAL] missing tables %s — run "
                             "database/sql/text/*.sql first", missing)
                sys.exit(1)
            if self.args.external_only:
                if self.args.archive:
                    # --archive is a NO-OP with --external-only
                    # (user-directed 2026-12-16): the external slice holds
                    # no staged source-of-record files to compare — its
                    # rows are stored outside the file loaders.
                    logger.info(
                        "archive mode: no-op with --external-only — "
                        "external (Q&A / web-ref) rows have no staged "
                        "source to diff")
                await self._run_external_only(conn, upserter)
                return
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
                        ImageTextConfig, NewsImageStore,
                        NewsImageTextEnricher)

                    enricher = NewsImageTextEnricher(ImageTextConfig())
                    stats = await enricher.enrich_rows(
                        rows, store=NewsImageStore(conn))
                    logger.info(
                        "    [image-text] %d/%d rows changed (candidates %d, "
                        "prefilter-skipped %d, gate-text %d, gate-chart %d, "
                        "gate-other %d, blocks %d, charts %d, failed %d, "
                        "store-loaded %d, store-hits %d, store-saved %d)",
                        stats["rows_changed"], stats["rows"],
                        stats.get("candidates", 0),
                        stats.get("prefilter_skipped", 0),
                        stats.get("gate_yes", 0), stats.get("gate_chart", 0),
                        stats.get("gate_no", 0),
                        stats.get("blocks", 0), stats.get("charts", 0),
                        stats.get("failed", 0),
                        stats.get("store_loaded", 0),
                        stats.get("store_hits", 0),
                        stats.get("store_saved", 0))
                except Exception as exc:
                    logger.warning(
                        "    [image-text] skipped (%s: %s) — catch up "
                        "with temp_scripts/backfill_news_comment_ocr.py",
                        type(exc).__name__, exc)

            # --- 3. Industry tags + keyword extraction -----------------------
            # The taxonomy stamp decides what an unchanged article costs: a
            # source stamped under the CURRENT fingerprint lets its
            # unchanged articles carry their stored tags (no extraction);
            # every other source is fully re-derived and re-keyworded below
            # (rekeyword_sources) — the seeded-vocabulary-changed case the
            # word_count proxy cannot see. --force derives everything.
            if not self.args.no_keywords:
                logger.info("\n[3/5] Tagging industries + extracting keywords …")
                fingerprint = taxonomy_fingerprint()
                stable = stable_sources(
                    fingerprint, await upserter.fetch_keyword_fingerprints())
                sources = {r["source"] for r in rows}
                if self.args.force:
                    stable = frozenset()
                rekeyword_sources = sources - stable
                logger.info(
                    "    taxonomy %s…: %d source(s) stamped current, %d to "
                    "re-derive", fingerprint[:12],
                    len(sources & stable), len(rekeyword_sources))
                tagging = ArticleTagger().run(
                    rows, stored=pre_existing, stable=stable)
                tagged = sum(1 for r in rows if r.get("industry_id"))
                kw_total = sum(len(r.get("keywords", {})) for r in rows)
                logger.info(
                    "    %d/%d articles industry-tagged — %d derived (%d "
                    "keyword rows), %d carried unchanged",
                    tagged, len(rows), tagging.derived, kw_total,
                    tagging.carried)
            else:
                logger.info("\n[3/5] Keyword extraction skipped (--no-keywords)")
                rekeyword_sources = frozenset()

            # --- 3c. --archive: staged-vs-DB comparison ---------------------
            # The FULL in-scope comparison (user-directed 2026-12-16): ONE
            # comparison per staged source vs text.news (keys = the PK
            # members (date, source, title_hash); value compare on
            # word_count, the content proxy). Runs AFTER the tagging —
            # every row carries its word_count (derived, or the stored one
            # a carry put back); --no-keywords runs compute it off the
            # staged content directly (_row_word_count). The recompute
            # keys are forced through the write plan below (the
            # stored-state skip would catch the same rows — the injection
            # makes the contract literal); db-only rows are reported per
            # source by the plan lines, never deleted. llm.llm_qa's
            # staged envelopes are re-compared whole by qa.sync() in step
            # "llm.llm_qa" below (idempotent per (question, qa_date));
            # monitor.src_data_audit refreshes on every build at the end.
            archive_keys: Set[Tuple[str, str, datetime.date]] = set()
            if self.args.archive:
                archive_keys = await self._archive_comparisons(conn, rows)

            # --- 4. Upsert text.news ----------------------------------------
            # The pre-upsert state decides what this run writes: only new /
            # changed articles are upserted (and tokenized + indexed);
            # unchanged ones are skipped — until 2026-11-27 every in-scope
            # article was re-upserted on every run.
            plan = upsert.plan_article_writes(
                rows, pre_existing, force=self.args.force,
                rekeyword_sources=rekeyword_sources)
            if archive_keys:
                plan = self._force_archive_rows(plan, rows, archive_keys)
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
            # Full unwindowed run: also heal any text.news rows stored outside
            # builds.text (e.g. Q&A / web refs) whose search_tsv is NULL.
            if (self.sources is None and self.start is None
                    and self.end is None):
                await indexer.refresh_missing_search_tsv_async(
                    conn, upsert.NEWS_TABLE)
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
                            ImageTextConfig, NewsImageStore,
                            NewsImageTextEnricher)

                        comment_enricher = NewsImageTextEnricher(
                            ImageTextConfig())
                        c_stats = await comment_enricher.enrich_rows(
                            new_comments, store=NewsImageStore(conn))
                        logger.info(
                            "    [image-text] comments: %d/%d changed "
                            "(candidates %d, gate-text %d, gate-chart %d, "
                            "gate-other %d, blocks %d, charts %d, failed %d, "
                            "store-hits %d)",
                            c_stats["rows_changed"], c_stats["rows"],
                            c_stats.get("candidates", 0),
                            c_stats.get("gate_yes", 0),
                            c_stats.get("gate_chart", 0),
                            c_stats.get("gate_no", 0),
                            c_stats.get("blocks", 0),
                            c_stats.get("charts", 0),
                            c_stats.get("failed", 0),
                            c_stats.get("store_hits", 0))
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
            stamp_external = False
            if (self.sources is None and self.start is None
                    and self.end is None):
                ext_articles, stamp_external = (
                    await self._collect_external_keyword_articles(
                        upserter, stable, {nid for nid, _ in articles})
                )
                if ext_articles:
                    articles = articles + ext_articles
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
            # --- text.keyword_taxonomy_state: stamp what this run derived --
            # The keyword rows of every source in this run are current for
            # `fingerprint` now (derived or carried under it). A windowed
            # run (--start-date / --end-date) re-derived only part of each
            # source's rows and stamps nothing; a source already stamped
            # with it is not written again.
            if self.start is None and self.end is None:
                to_stamp = {source: fingerprint for source in rekeyword_sources}
                if stamp_external:
                    to_stamp[upsert.EXTERNAL_SOURCES_STAMP] = fingerprint
                n = await upserter.store_keyword_fingerprints(to_stamp)
                if n:
                    logger.info("    [DB] keyword taxonomy stamped for %d "
                                "source(s)", n)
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
