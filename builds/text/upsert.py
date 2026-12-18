"""builds.text.upsert — DB writers for text.news / text.news_keywords.

Write order (one connection, no cross-table transactions beyond what the
bulk helpers already wrap):

  1. text.news          — upsert on the natural key (title_hash =
                          md5(title), source, date; pk_news is hashed —
                          raw-title btree entries capped at ~2704 bytes).
                          ONLY the new/changed articles are written:
                          plan_article_writes compares each parsed row with
                          its stored state BEFORE the upsert (downloaded
                          files are immutable per key, so equal word_count ⇒
                          equal content; --force rewrites everything anyway).
                          Until 2026-11-27 the build re-upserted every
                          in-scope article (12.9k–25.9k rows) to change
                          21–155 of them.
  2. text.news_comments — zhihu comments (fetched by --with-comments
                          downloads): loader rows are resolved to news_id,
                          PK-checked against stored rows and in-batch
                          duplicates, then upserted.
  3. text.news_keywords — for those articles: replace all keyword rows
                          (delete + insert). No corpus stats are written:
                          doc_freq / idf are the view text.news_keyword_stats
                          (computed on read) — the former per-row columns
                          made every new article rewrite each mentioned
                          keyword's rows. No SQL triggers: the pipeline owns
                          the writes.
  4. today_industry_change — per (industry_id, date): the industry's
                          mean_close move (pool_size='all' from
                          stats.industry_basic_stats) on the article date, or
                          the NEXT trading date's move when the article date
                          is a non-trading day (weekend/holiday) — computed
                          data-driven from the stored close series.
  5. llm.llm_qa_keywords — the QA corpus's keyword audit (same vocabulary
                          and negation rules as news): a full rewrite per
                          changed corpus over the ACTIVE llm_qa rows (the
                          corpus is small and answers can be rewritten /
                          soft-deleted in place); skipped while no Q&A was
                          written since the last rewrite.
  6. text.keyword_taxonomy_state — per source, the taxonomy fingerprint
                          under which the run derived (or carried) every
                          in-scope article. An unchanged article skips the
                          extraction while its source's stamp equals the
                          current fingerprint (builds.text.keywords
                          .ArticleTagger); a missing / different stamp
                          re-derives the source and re-keywords ALL its
                          articles — the keyword-seeded-later case the
                          word_count proxy cannot see.
"""
from __future__ import annotations

import asyncio
import datetime
import hashlib
import logging
from typing import Any, Dict, FrozenSet, List, Mapping, Sequence, Tuple

from _common.build_commons import copy_insert_async
from _common.db_commons import DEFAULT_CHUNK_PAUSE_S, analyze_tables_async
from _common.sql_views import render_sql_view
from _common.sql_writes import load_sql_write, render_sql_write
from _common.tokenization import SearchIndexer

from builds.text.data_definitions import ArticleWritePlan

logger = logging.getLogger(__name__)

# Kept aligned with database/sql/text/*.sql — the build only writes rows;
# schema changes belong to the DDL files.
NEWS_TABLE = "text.news"
KEYWORDS_TABLE = "text.news_keywords"
COMMENTS_TABLE = "text.news_comments"
TAXONOMY_STATE_TABLE = "text.keyword_taxonomy_state"
# Sentinel source key in text.keyword_taxonomy_state tracking non-file-loader
# text.news rows (Q&A / online_search_summary web-reference articles).
EXTERNAL_SOURCES_STAMP = "__external__"
# Aligned with database/sql/text/llm/12_llm_qa_keywords.sql.
QA_KEYWORDS_TABLE = "llm.llm_qa_keywords"

# Article batch size for chunked DELETE+COPY in refresh_keyword_rows (~60-75k
# keyword rows/chunk, well below DEFAULT_COMMIT_CHUNK_ROWS so WAL advances
# smoothly on taxonomy re-derives and backfills; small daily runs stay 1 chunk).
KEYWORD_REFRESH_ARTICLE_CHUNK = 2500
KEYWORD_ANALYZE_THRESHOLD = 100_000

NewsKey = Tuple[str, str, datetime.date]


def title_hash_of(title: str) -> str:
    """md5(title) — the PK's title member (pk_news = title_hash, source, date).

    Writers compute it (the raw-title PK broke at the btree index-entry cap,
    2026-11-20); lookups by natural key pass it too — the raw title has no
    index, so a title-keyed match read the whole table.
    """
    return hashlib.md5(title.encode("utf-8")).hexdigest()


class TextUpsert:
    """Conn-scoped DB writers for the text build (one asyncpg connection).

    Each writer keeps its name, SQL, sequencing and log lines — the ``conn``
    parameter became ``self.conn``. The pure row-shaping helpers (no conn)
    stay module-level below, and the table-name constants stay module-level
    (``NEWS_TABLE`` is an external import contract —
    llm_agents.news_digestions.store). SQL lives in the template trees:
    reads ``database/sql_views/builds/text/upsert/``, writes
    ``database/sql_writes/builds/text/upsert/``.
    """

    def __init__(self, conn) -> None:
        self.conn = conn

    # ----------------------------------------------------------------------------
    # 1. text.news
    # ----------------------------------------------------------------------------
    async def fetch_existing_news(
        self,
    ) -> Dict[NewsKey, Dict[str, Any]]:
        """{(title, source, date): {news_id, word_count, industry_id,
        sector_id, author, url, votes, needs_tsv}} currently stored — the
        state plan_article_writes compares against. ``author`` / ``url`` /
        ``news_id`` also feed the zhihu loader's stored-row claim
        (builds.text.__main__ passes it pre-parse)."""
        view = render_sql_view("builds/text/upsert/stored_news")
        rows = await self.conn.fetch(view.sql, *view.params)
        return {
            (r["title"], r["source"] or "", r["date"]): {
                "news_id": r["news_id"],
                "word_count": r["word_count"],
                "industry_id": r["industry_id"],
                "sector_id": r["sector_id"],
                "author": r["author"],
                "url": r["url"],
                "votes": r["votes"],
                "needs_tsv": r["needs_tsv"],
            }
            for r in rows
        }

    async def fetch_news_ids_by_key(
        self,
        rows: List[Dict[str, Any]],
    ) -> Dict[NewsKey, int]:
        """{(title, source, date): news_id} for the stored rows among *rows*
        — PK-index probes on the hashed natural key. Replaces the post-upsert
        re-read of the whole table."""
        if not rows:
            return {}
        view = render_sql_view(
            "builds/text/upsert/news_ids_by_key",
            title_hashes=[title_hash_of(r["title"]) for r in rows],
            sources=[r["source"] for r in rows],
            dates=[r["date"] for r in rows],
        )
        found = await self.conn.fetch(view.sql, *view.params)
        return {
            (r["title"], r["source"] or "", r["date"]): r["news_id"]
            for r in found
        }

    # ----------------------------------------------------------------------------
    # 2. text.news_keywords  (delete + insert per touched article)
    # ----------------------------------------------------------------------------
    async def refresh_keyword_rows(
        self,
        articles: List[Tuple[int, Dict[str, Any]]],
    ) -> int:
        """Replace keyword rows of *articles*: chunked delete + COPY per batch."""
        if not articles:
            return 0
        total_written = 0
        for start in range(0, len(articles), KEYWORD_REFRESH_ARTICLE_CHUNK):
            if start > 0:
                await asyncio.sleep(DEFAULT_CHUNK_PAUSE_S)
            batch = articles[start : start + KEYWORD_REFRESH_ARTICLE_CHUNK]
            news_ids = [nid for nid, _ in batch]
            delete = render_sql_write(
                "builds/text/upsert/news_keywords/delete_of_articles", news_ids)
            await self.conn.execute(delete.sql, *delete.params)
            batch_rows: List[Dict[str, Any]] = []
            for nid, row in batch:
                batch_rows.extend(build_keyword_rows(nid, row))
            if batch_rows:
                # Conflict-free by construction: the DELETE above emptied every
                # touched news_id's rows and build_keyword_rows emits one row per
                # distinct keyword per article (dict keys) — COPY fast path.
                await copy_insert_async(self.conn, KEYWORDS_TABLE, batch_rows)
                total_written += len(batch_rows)
        if total_written >= KEYWORD_ANALYZE_THRESHOLD:
            await analyze_tables_async(self.conn, [KEYWORDS_TABLE])
        logger.info("    [DB] keyword rows rewritten for %d articles "
                    "(%d rows)", len(articles), total_written)
        return total_written

    async def fetch_external_keyword_candidates(
        self,
        loader_sources: Sequence[str],
        *,
        only_missing: bool,
    ) -> List[Dict[str, Any]]:
        """Non-empty text.news rows outside *loader_sources* (Q&A / web refs).

        ``only_missing=True`` fetches only rows with no text.news_keywords
        entry (newly stored refs, placeholder-to-content upgrades, plus any
        zero-hit residual); ``only_missing=False`` fetches every non-empty
        external row (first backfill, taxonomy change, or --force).
        """
        view_name = (
            "builds/text/upsert/news_keywords/external_news_missing"
            if only_missing else
            "builds/text/upsert/news_keywords/external_news_all"
        )
        view = render_sql_view(view_name, loader_sources=list(loader_sources))
        rows = await self.conn.fetch(view.sql, *view.params)
        return [dict(r) for r in rows]

    # ----------------------------------------------------------------------------
    # 3. llm.llm_qa_keywords (the QA corpus's keyword audit)
    # ----------------------------------------------------------------------------
    async def rewrite_qa_keyword_rows(self) -> int:
        """Full rewrite of llm.llm_qa_keywords over the ACTIVE llm_qa rows.

        The QA corpus is small (10^2–10^3 posts) and answers are rewritten in
        place (upsert_qa) or soft-deleted (is_active) — a whole-table rewrite
        is cheaper than staleness tracking and drops inactive rows naturally.
        Skipped while no Q&A was written since the last rewrite (every
        llm_qa writer stamps updated_at, the rewrite stamps the keyword
        rows' created_at) — the DELETE + COPY of ~12k rows on every run was
        write churn for an unchanged audit. ``date`` is the qa_date
        Shanghai day, the AI page calendar's convention. Returns the
        table's row count.
        """
        from builds.text.keywords import extract_for_qa  # same package, no cycle

        gate = render_sql_view(
            "builds/text/upsert/llm_qa_keywords/qa_changed_since_rewrite")
        if await self.conn.fetchval(gate.sql, *gate.params) is False:
            rows_stored = await self.conn.fetchval(
                f"SELECT count(*) FROM {QA_KEYWORDS_TABLE}")
            logger.info("    [DB] llm_qa_keywords unchanged since the last "
                        "rewrite — skipped (%s rows)", rows_stored)
            return int(rows_stored or 0)
        rows = [dict(r) for r in await self.conn.fetch(
            "SELECT qa_id, question, answer, industry_id, "
            "(qa_date AT TIME ZONE 'Asia/Shanghai')::date AS date "
            "FROM llm.llm_qa WHERE is_active")]
        extract_for_qa(rows)
        await self.conn.execute(f"DELETE FROM {QA_KEYWORDS_TABLE}")
        kw_rows: List[Dict[str, Any]] = []
        for row in rows:
            for kw, count in sorted(row["keywords"].items()):
                kw_rows.append({
                    "qa_id": row["qa_id"],
                    "keyword": kw,
                    "date": row["date"],
                    "industry_id": row["industry_id"],
                    "count": count,
                })
        if kw_rows:
            # Conflict-free by construction: the DELETE above emptied the table
            # and each (keyword, qa_id) pair is emitted once — COPY fast path.
            await copy_insert_async(self.conn, QA_KEYWORDS_TABLE, kw_rows)
        logger.info("    [DB] llm_qa_keywords rewritten for %d QA posts "
                    "(%d rows)", len(rows), len(kw_rows))
        return len(kw_rows)

    # ----------------------------------------------------------------------------
    # 3b. text.keyword_taxonomy_state (the per-source taxonomy stamps)
    # ----------------------------------------------------------------------------
    async def fetch_keyword_fingerprints(self) -> Dict[str, str]:
        """{source: fingerprint} — the taxonomy each source's in-scope
        articles were last derived under. Empty when nothing is stamped or
        the table does not exist yet (a fresh install before its DDL): the
        caller then derives every article, as before the stamps."""
        try:
            view = render_sql_view(
                "builds/text/upsert/keyword_taxonomy_state/stored_fingerprints")
            rows = await self.conn.fetch(view.sql, *view.params)
        except Exception as exc:  # noqa: BLE001 — an unreadable stamp is never fatal
            logger.warning(
                "    [DB] %s unreadable (%s: %s) — deriving every article "
                "(run database/sql/text/keyword_taxonomy_state.sql)",
                TAXONOMY_STATE_TABLE, type(exc).__name__, exc)
            return {}
        return {r["source"]: r["fingerprint"] for r in rows}

    async def store_keyword_fingerprints(
        self, fingerprints: Mapping[str, str],
    ) -> int:
        """Stamp each source with the fingerprint its in-scope articles were
        just derived (or carried) under. Returns the number of sources
        stamped; 0 when there is nothing to stamp or the table does not
        exist — an unstamped source is simply re-derived by the next run."""
        if not fingerprints:
            return 0
        try:
            sql = load_sql_write(
                "builds/text/upsert/keyword_taxonomy_state/store_fingerprints")
            await self.conn.executemany(sql, list(fingerprints.items()))
        except Exception as exc:  # noqa: BLE001 — fail-soft like the matview refresh
            logger.warning(
                "    [DB] %s not stamped (%s: %s) — the next run re-derives "
                "(run database/sql/text/keyword_taxonomy_state.sql)",
                TAXONOMY_STATE_TABLE, type(exc).__name__, exc)
            return 0
        return len(fingerprints)

    # ----------------------------------------------------------------------------
    # 4. today_industry_change
    # ----------------------------------------------------------------------------
    async def fetch_industry_stats_rows(self) -> List[Any]:
        # pool_size / aggregation_src filter by their static.label_dim
        # SMALLINT codes (3 = 'all' — the composite row).
        return await self.conn.fetch(
            f'SELECT industry_id, date, mean_close '
            f'FROM stats.industry_basic_stats '
            f'WHERE pool_size = 3 AND aggregation_src = 3')

    async def apply_today_industry_change(
        self,
        articles: List[Tuple[int, Dict[str, Any]]],
    ) -> int:
        """Fill today_industry_change for the keyword rows just written."""
        if not articles:
            return 0
        change_map = build_industry_change_map(await self.fetch_industry_stats_rows())
        # One value per (industry_id, date) across the touched articles.
        wanted = {
            (row.get("industry_id"), row["date"])
            for _, row in articles if row.get("industry_id")
        }
        updates = [
            (chg, industry_id, d)
            for (industry_id, d) in wanted
            if (chg := change_map.get((industry_id, d))) is not None
        ]
        if not updates:
            return 0
        await self.conn.executemany(
            f'UPDATE {KEYWORDS_TABLE} '
            f'SET today_industry_change = $1 '
            f'WHERE industry_id = $2 AND date = $3',
            updates)
        return len(updates)

    # ----------------------------------------------------------------------------
    # 5. text.news_comments (zhihu only for now)
    # ----------------------------------------------------------------------------
    async def fetch_existing_comment_pks(
        self,
        comment_rows: List[Dict[str, Any]],
    ) -> set:
        """Stored comment PKs {(source, comment_id)} among *comment_rows* —
        the pre-load PK check (PK-index probes).

        Re-loading an artifact must not re-write comments it already stored
        (duplicate load), and a batch must never carry a PK twice (bulk_upsert's
        ON CONFLICT DO UPDATE would raise "cannot affect row a second time").
        Both are filtered before any write happens.
        """
        keyed = [r for r in comment_rows if r.get("comment_id") is not None]
        if not keyed:
            return set()
        view = render_sql_view(
            "builds/text/upsert/news_comments/stored_pks",
            sources=[r["source"] for r in keyed],
            comment_ids=[int(r["comment_id"]) for r in keyed])
        rows = await self.conn.fetch(view.sql, *view.params)
        return {(r["source"], r["comment_id"]) for r in rows}

    async def insert_comments(self, comment_rows: List[Dict[str, Any]]) -> int:
        """Write PK-checked comment rows (COPY — see the conflict note)."""
        if not comment_rows:
            return 0
        # Conflict-free by construction: filter_new_comments dropped stored PKs
        # AND in-batch duplicates (first occurrence wins) — COPY fast path.
        await copy_insert_async(self.conn, COMMENTS_TABLE, comment_rows)
        # search_tsv (TSV_SPECS): comments are insert-only, so the
        # IS NULL guard is always live on fresh rows.
        await SearchIndexer.get().set_search_tsv_async(
            self.conn, COMMENTS_TABLE, comment_rows, only_missing=True)
        logger.info("    [DB] %d comment rows written", len(comment_rows))
        return len(comment_rows)


# ----------------------------------------------------------------------------
# Pure row-shaping helpers (no conn — stay module-level)
# ----------------------------------------------------------------------------

# ----------------------------------------------------------------------------
# 1. text.news
# ----------------------------------------------------------------------------
def build_news_rows(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Project parsed rows to the text.news column shape.

    title_hash = md5(title) rides on every row: it is the PK's title
    member (pk_news = title_hash, source, date — the raw-title PK broke
    at the btree ~2704-byte entry cap) and bulk_upsert_async dedupes key
    columns from the row dicts, so the writer computes it (2026-11-20).
    """
    return [{
        "title": r["title"],
        "title_hash": title_hash_of(r["title"]),
        "content": r.get("content"),
        "date": r["date"],
        "source": r["source"],
        "url": r.get("url"),
        "author": r.get("author"),
        "industry_id": r.get("industry_id"),
        "sector_id": r.get("sector_id"),
        "word_count": r.get("word_count"),
        "votes": r.get("votes"),
    } for r in rows]


def plan_article_writes(
    rows: List[Dict[str, Any]],
    pre_existing: Dict[NewsKey, Dict[str, Any]],
    force: bool,
    rekeyword_sources: FrozenSet[str] = frozenset(),
) -> ArticleWritePlan:
    """What this run writes for *rows*, decided from the stored state.

    *pre_existing* must be the state of text.news BEFORE the news upsert
    (fetch_existing_news). A stored article is UNCHANGED when word_count —
    the content proxy: downloaded files are immutable per (title, source,
    date), so equal counts ⇒ equal content — plus industry_id, sector_id,
    author, url and votes all match; unchanged articles are skipped
    entirely. The keyword refresh needs the narrower test (word_count +
    industry_id drive the extraction). A stored article whose content
    changed is re-indexed even though its tsvector exists — the indexer's
    IS NULL guard would otherwise keep the stale vector.

    *rekeyword_sources* names the sources whose stored keyword rows
    predate the current taxonomy (text.keyword_taxonomy_state): every
    in-scope article of such a source gets its keyword rows rewritten,
    unchanged content or not — an equal word_count says the CONTENT did
    not move, never that the seeded vocabulary did not. --force covers
    them all.

    Returns the parsed rows grouped by work; pair the keyword set with its
    news_ids via map_news_ids after the upsert.
    """
    upsert_rows: List[Dict[str, Any]] = []
    keyword_rows: List[Dict[str, Any]] = []
    index_rows: List[Dict[str, Any]] = []
    reindex_rows: List[Dict[str, Any]] = []
    unchanged = 0
    for r in rows:
        cur = pre_existing.get((r["title"], r["source"], r["date"]))
        if cur is None:  # new article
            upsert_rows.append(r)
            keyword_rows.append(r)
            index_rows.append(r)
            continue
        if r.get("word_count") is None:
            # The derivation step never ran (--no-keywords skips
            # extract_for_articles), so the parsed row carries no
            # word_count / industry_id / sector_id. Carry the STORED
            # values: otherwise every stored article compares as changed
            # (same_words False on None) and the upsert blanks the three
            # derived columns over the stored ones (the 2026-11-28
            # --no-keywords incident, caution 15349). A row whose stored
            # word_count is NULL stays "changed" — a later full run
            # derives it.
            r["word_count"] = cur["word_count"]
            r["industry_id"] = cur["industry_id"]
            r["sector_id"] = cur["sector_id"]
        same_words = (
            cur["word_count"] is not None
            and cur["word_count"] == r.get("word_count")
        )
        same_industry = (
            (cur["industry_id"] or None) == (r.get("industry_id") or None))
        same_meta = (
            same_industry
            and (cur["sector_id"] or None) == (r.get("sector_id") or None)
            and (cur["author"] or None) == (r.get("author") or None)
            and (cur["url"] or None) == (r.get("url") or None)
            and cur["votes"] == r.get("votes")
        )
        # A source stamped under another taxonomy: its stored keyword rows
        # predate the current vocabulary — rewrite them whatever the
        # content proxy says.
        rekeyword = r["source"] in rekeyword_sources
        upsert_needed = force or not (same_words and same_meta)
        keywords_needed = (
            force or rekeyword or not (same_words and same_industry))
        if upsert_needed:
            upsert_rows.append(r)
        if keywords_needed:
            keyword_rows.append(r)
        if force or not same_words:
            reindex_rows.append(r)
        elif cur["needs_tsv"]:
            index_rows.append(r)
        if not (upsert_needed or keywords_needed or cur["needs_tsv"]):
            unchanged += 1
    return ArticleWritePlan(
        upsert_rows=upsert_rows, keyword_rows=keyword_rows,
        index_rows=index_rows, reindex_rows=reindex_rows, unchanged=unchanged)


def map_news_ids(
    rows: List[Dict[str, Any]],
    news_id_by_key: Dict[NewsKey, int],
) -> List[Tuple[int, Dict[str, Any]]]:
    """Pair rows with their stored news_id (read AFTER the news upsert)."""
    pairs: List[Tuple[int, Dict[str, Any]]] = []
    for r in rows:
        news_id = news_id_by_key.get((r["title"], r["source"], r["date"]))
        if news_id is not None:
            pairs.append((news_id, r))
    return pairs


# ----------------------------------------------------------------------------
# 2. text.news_keywords  (delete + insert per touched article)
# ----------------------------------------------------------------------------
def build_keyword_rows(
    news_id: int,
    row: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """keyword rows for one article (today_industry_change filled by SQL later)."""
    word_count = row.get("word_count") or 0
    return [{
        "news_id": news_id,
        "keyword": kw,
        "date": row["date"],
        "industry_id": row.get("industry_id"),
        "today_industry_change": None,
        "count": count,
        "count_pct": (count / word_count) if word_count else None,
    } for kw, count in sorted(row.get("keywords", {}).items())]


# ----------------------------------------------------------------------------
# 4. today_industry_change
# ----------------------------------------------------------------------------
def build_industry_change_map(
    stats_rows: List[Any],
) -> Dict[Tuple[str, datetime.date], float]:
    """{(industry_id, date): pct_change} from stats.industry_basic_stats rows.

    Input rows must carry (industry_id, date, mean_close) for ONE pool_size.
    change(d) = close(d) / close(prev trading date) - 1 — for a non-trading
    article date d this automatically resolves to the next stored date's
    move (see the module docstring).
    """
    by_industry: Dict[str, Tuple[List[datetime.date], Dict[datetime.date, float]]] = {}
    for r in stats_rows:
        dates, closes = by_industry.setdefault(r["industry_id"], ([], {}))
        if r["mean_close"] is None:
            continue
        dates.append(r["date"])
        closes[r["date"]] = float(r["mean_close"])
    for dates in by_industry.values():
        dates[0].sort()

    out: Dict[Tuple[str, datetime.date], float] = {}
    for industry_id, (dates, closes) in by_industry.items():
        for i in range(1, len(dates)):
            prev, cur = closes[dates[i - 1]], closes[dates[i]]
            if prev:
                out[(industry_id, dates[i])] = (cur / prev - 1.0) * 100.0
    return out


# ----------------------------------------------------------------------------
# 5. text.news_comments (zhihu only for now)
# ----------------------------------------------------------------------------
def build_comment_rows(
    comment_rows: List[Dict[str, Any]],
    news_id_by_key: Dict[NewsKey, int],
) -> List[Dict[str, Any]]:
    """Resolve loader comment rows to the text.news_comments column shape.

    Each row's parent (title, 'zhihu', parent_date) maps to the stored
    news_id; rows whose parent has no stored news row are dropped.
    """
    out: List[Dict[str, Any]] = []
    for r in comment_rows:
        news_id = news_id_by_key.get((r["title"], r["source"], r["parent_date"]))
        if news_id is None:
            continue
        out.append({
            "comment_id": r["comment_id"],
            "parent_comment_id": r.get("parent_comment_id"),
            "source": r["source"],
            "news_id": news_id,
            "author": r.get("author"),
            "content": r.get("content"),
            "date": r.get("date"),
            "votes": r.get("votes"),
            "is_reply": r.get("is_reply"),
        })
    return out


def filter_new_comments(
    comment_rows: List[Dict[str, Any]],
    existing_pks: set,
) -> List[Dict[str, Any]]:
    """Keep only comments whose PK is new — in-batch duplicates are dropped
    too (first occurrence wins), so the upsert batch never conflicts twice."""
    out: List[Dict[str, Any]] = []
    seen: set = set()
    for r in comment_rows:
        pk = (r["source"], r["comment_id"])
        if pk in existing_pks or pk in seen:
            continue
        seen.add(pk)
        out.append(r)
    return out
