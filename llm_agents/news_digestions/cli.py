"""llm_agents.news_digestions.cli — argparse CLI.

Usage::

    python -m llm_agents.news_digestions run [--limit 100] \
        [--start-date YYYY-MM-DD] [--end-date YYYY-MM-DD] \
        [--industry BANKS] [--source gov] [--force] [--include-empty] \
        [--provider zhipu] [--model glm-5.3-flash] [--concurrency 4] \
        [--max-content-chars 8000] [--lang zh] [--dry-run]
    python -m llm_agents.news_digestions list [--limit 20] [--industry BANKS]
    python -m llm_agents.news_digestions backfill-category [--limit 0] \
        [--start-date YYYY-MM-DD] [--end-date YYYY-MM-DD] \
        [--industry BANKS] [--source gov] [--concurrency 4] [--dry-run]
    python -m llm_agents.news_digestions backfill-verdicts [--limit 0] \
        [--start-date YYYY-MM-DD] [--end-date YYYY-MM-DD] \
        [--concurrency 8] [--dry-run]

``python -m llm_agents digest|digestions …`` dispatches here too (see
llm_agents.__main__). ``run`` digests every in-scope article that has no
text.news_digestions row yet (--force re-digests all in-scope articles,
overwriting), writing each row as its LLM call completes so a crash never
loses completed work; ``--dry-run`` just lists the work queue.
``backfill-category`` runs the fake-news detector over digested rows
still at the un-classified default category=99 — the resumable queue for
covering rows digested before the detector shipped — writing only
category / is_fake_news (never the engine's summary / sentiment).
``backfill-verdicts`` runs the jev verdict reads (market stimulus, market
relevance, industry relevance, funding inflow + the gated policy-
importance score read) over digested rows still missing one (a NULL p_* —
rows digested before the column shipped, and the chat engine's rows,
which never carry them; the funding / importance reads queue only the
rows their keyword gates admit — a static.keyword_maps match), writing
only each verdict's p_* / is_* columns (+ the importance pair). The
package ``__main__`` self-registers every run with the monitor; a
populate run is triggered through the owning area server's jobs API
(service-run-trigger).
"""
from __future__ import annotations

# resource pre-check runs in main() (NOT at import time): the package
# __init__ imports cli, so an import-time pre_check would gate every
# consumer of the package (the builds.text side task included) on GPU RAM.
from _common.build_commons import (  # noqa: E402
    get_db_or_exit, setup_utf8_stdout,
)

setup_utf8_stdout()

import argparse  # noqa: E402
import asyncio  # noqa: E402
import datetime  # noqa: E402
import sys  # noqa: E402
from typing import Any, Dict, List, Optional  # noqa: E402

from _common.log_setup import setup_logging  # noqa: E402

from llm_agents.news_digestions.agent import digest_article  # noqa: E402
from llm_agents.news_digestions.fake_news import FakeNewsDetector  # noqa: E402
from llm_agents.news_digestions.store import (  # noqa: E402
    DIGESTIONS_TABLE, count_pending, fetch_digestions,
    fetch_pending_articles, upsert_digestions,
)
from llm_agents.online_search_summary import (  # noqa: E402
    PROVIDERS, get_provider,
)

logger = setup_logging("news_digestions")

# Digested rows are upserted in batches of this size (see _run): each store
# pass runs the search-index and lexicon-DF work once for the whole batch.
DIGEST_UPSERT_BATCH = 50


async def _run_tables_check(conn) -> None:
    for table in ("text.news", "text.news_digestions"):
        schema, name = table.split(".", 1)
        exists = await conn.fetchval(
            "SELECT EXISTS (SELECT FROM information_schema.tables "
            "WHERE table_schema = $1 AND table_name = $2)", schema, name)
        if not exists:
            logger.error("    [FATAL] missing table %s — run "
                         "database/sql/text/*.sql first", table)
            sys.exit(1)


def _parse_date_arg(value: Optional[str], flag: str
                    ) -> Optional[datetime.date]:
    if not value:
        return None
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        logger.error("    [FATAL] invalid %s (expected YYYY-MM-DD): %s",
                     flag, value)
        sys.exit(2)


def _fmt_sentiment(level: Optional[float]) -> str:
    return f"{level:+.1f}" if level is not None else "  n/a"


async def _run(args) -> None:
    conn = await get_db_or_exit()
    try:
        await _run_tables_check(conn)
        articles = await fetch_pending_articles(
            conn,
            start=_parse_date_arg(args.start_date, "--start-date"),
            end=_parse_date_arg(args.end_date, "--end-date"),
            industry_id=args.industry, source=args.source,
            include_empty=args.include_empty, force=args.force,
            limit=args.limit or None)
        if not articles:
            logger.info("    no articles in scope — nothing to digest")
            return
        span = f"{articles[-1]['date']} → {articles[0]['date']}"
        logger.info("    %d article(s) in scope (%s)%s", len(articles),
                    span, ", force (overwrite existing)" if args.force
                    else "")

        if args.dry_run:
            for a in articles:
                logger.info("    news_id=%-8s %s [%s/%s] %s",
                            a["news_id"], a["date"], a["source"] or "-",
                            a["industry_id"] or "-", a["title"][:70])
            logger.info("%d article(s) would be digested", len(articles))
            return

        if args.engine == "jev":
            # Jev path: the local decision model scores the sentiment;
            # --provider/--model do not apply (the model is fixed).
            from llm_agents.news_digestions.jev_digest import (
                JevDigestionConfig, JevDigestionEngine,
            )

            engine = JevDigestionEngine(JevDigestionConfig(
                max_content_chars=max(args.max_content_chars, 200)))
            logger.info("    digesting with jev/%s (concurrency=%d) …",
                        engine.config.model, args.concurrency)
        else:
            engine = None
            provider = get_provider(args.provider)()
            model = args.model or getattr(provider, "DEFAULT_MODEL", None)
            if not model:
                logger.error("    [FATAL] no chat model — pass --model")
                sys.exit(2)
            logger.info("    digesting with %s/%s (concurrency=%d) …",
                        provider.name, model, args.concurrency)
        if engine is not None:
            # the jev weights in VRAM before the first read's 20 s clock
            # starts (a cold load outruns it — JevDigestionEngine.warm_up)
            await engine.warm_up()

        sem = asyncio.Semaphore(max(1, args.concurrency))
        # The fake-news pass rides EVERY digestion (either engine): merge
        # its category + verdict into each row before the store upsert
        # (conn unlocks the prior hunt for asking titles).
        detector = FakeNewsDetector()

        async def run_one(article):
            async with sem:
                if engine is not None:
                    # The keyword gates ride the queue's match flags (the
                    # jev engine's module docstring): a below-gate article
                    # skips the funding / importance reads (its columns
                    # stay NULL — the backfill never queues it).
                    row = await engine.digest_article(
                        article,
                        read_funding=bool(article.get("match_funding", True)),
                        read_importance=bool(article.get("match_official",
                                                         True)))
                else:
                    row = await digest_article(
                        provider, article, model=model, lang=args.lang,
                        max_content_chars=args.max_content_chars)
                return await detector.annotate_row(row, article, conn=conn)

        ok = failed = 0
        batch: List[Dict[str, Any]] = []

        async def store(rows: List[Dict[str, Any]]) -> None:
            nonlocal ok
            # The upsert shares the detector's ONE asyncpg conn — hold the
            # detector's db_lock so it never overlaps a concurrent prior
            # hunt (the 2026-11-21 "another operation is in progress" race;
            # the daily side task never overlapped them — it gathers all
            # detections before upserting).
            async with detector.db_lock:
                await upsert_digestions(conn, rows)
            for row in rows:
                ok += 1
                logger.info("    [%d/%d] news_id=%s sentiment=%s %s",
                            ok + failed, len(articles), row["news_id"],
                            _fmt_sentiment(row["sentiment_level"]),
                            row["summary"][:60])

        for fut in asyncio.as_completed([run_one(a) for a in articles]):
            try:
                row = await fut
            except Exception as e:  # one bad article never kills the run
                failed += 1
                logger.error("    [digest] failed: %s: %s",
                             type(e).__name__, e)
                continue
            # Rows are stored in BATCHES, not one upsert per article: every
            # upsert_digestions call runs the search-index and lexicon-DF
            # passes, which per article meant a whole-table ts_stat per
            # digested row (2026-11-27). The batch bound keeps a crash's
            # loss to at most DIGEST_UPSERT_BATCH - 1 articles.
            batch.append(row)
            if len(batch) >= DIGEST_UPSERT_BATCH:
                await store(batch)
                batch = []
        if batch:
            await store(batch)

        pending = await count_pending(conn)
        logger.info("    [DB] %d digested, %d failed; %d article(s) still "
                    "pending", ok, failed, pending)
        if engine is None and ok:
            # The chat engine writes no jev verdict — its rows sit at a
            # NULL p_* until the verdict backfill reads them.
            logger.info("    [chat] %d row(s) carry no jev verdict read — "
                        "catch up with `backfill-verdicts`", ok)
    finally:
        from _common.db_commons import close_pools_async
        await close_pools_async()


async def _backfill_category(args) -> None:
    """Run the detector over digested rows still at category = 99 (other).

    Writes ONLY the two detector columns (category / is_fake_news) — the
    summary / sentiment the chat or jev engine produced stay untouched.
    Resumable: rows already classified (any code != 99) are skipped, so
    an interrupted run continues where it stopped.
    """
    from _common.labels import NEWS_CATEGORY_LABEL

    from llm_agents.news_digestions.fake_news import FakeNewsDetector
    from llm_agents.news_digestions.store import (
        fetch_undetected_articles, update_digestion_verdict,
    )

    conn = await get_db_or_exit()
    try:
        await _run_tables_check(conn)
        # Guard the premise: the verdict columns are SMALLINT / BOOLEAN
        # codes (the label-code contract), not TEXT labels.
        col_type = await conn.fetchval(
            "SELECT data_type FROM information_schema.columns "
            "WHERE table_schema = 'text' AND table_name = 'news_digestions' "
            "AND column_name = 'category'")
        if col_type != "smallint":
            logger.error("    [FATAL] text.news_digestions.category is %s, "
                         "expected smallint — apply the DDL first", col_type)
            sys.exit(1)

        articles = await fetch_undetected_articles(
            conn,
            start=_parse_date_arg(args.start_date, "--start-date"),
            end=_parse_date_arg(args.end_date, "--end-date"),
            industry_id=args.industry, source=args.source,
            limit=args.limit or None)
        if not articles:
            logger.info("    no digested rows awaiting classification — "
                        "nothing to backfill")
            return
        span = f"{articles[-1]['date']} → {articles[0]['date']}"
        logger.info("    %d digestion row(s) at category=99 (%s)", len(articles), span)

        if args.dry_run:
            for a in articles[:50]:
                logger.info("    news_id=%-8s %s [%s/%s] %s",
                            a["news_id"], a["date"], a["source"] or "-",
                            a["industry_id"] or "-", a["title"][:70])
            logger.info("%d row(s) would be classified", len(articles))
            return

        detector = FakeNewsDetector()
        sem = asyncio.Semaphore(max(1, args.concurrency))
        ok = failed = fake = 0
        spread: Dict[int, int] = {}

        # The run holds ONE asyncpg connection for its whole multi-hour
        # window — a DB restart (machine reboot, container bounce) must not
        # burn the rest of the queue the way the first full run did (the
        # 2026-11-18 outage failed 9.9k rows after the drop). Connection
        # death lands as a typed asyncpg error (or OSError on the socket):
        # reconnect once and retry the row; anything else counts failed.
        import asyncpg  # noqa: E402  (already a dependency of db_commons)
        from _common.db_commons import get_db_connection_async  # noqa: E402

        conn_exc = (asyncpg.exceptions.PostgresError,
                    asyncpg.exceptions.InterfaceError, OSError)
        holder = {"conn": conn}

        async def reconnect() -> None:
            async with detector.db_lock:
                try:
                    await holder["conn"].close()
                except Exception:
                    pass
                holder["conn"] = await get_db_connection_async()
                logger.info("    [backfill] DB connection restored")

        async def run_one(article):
            async with sem:
                for attempt in (1, 2):
                    try:
                        verdict = await detector.detect_article(
                            article, conn=holder["conn"])
                        # The verdict UPDATE shares the connection — same
                        # db_lock the detector's prior hunt holds (one
                        # asyncpg conn).
                        async with detector.db_lock:
                            await update_digestion_verdict(
                                holder["conn"], article["news_id"],
                                verdict.category, verdict.is_fake_news)
                        return verdict
                    except conn_exc as e:
                        if attempt == 1:
                            logger.warning(
                                "    [backfill] news_id=%s DB connection "
                                "lost (%s: %s) — reconnecting",
                                article["news_id"], type(e).__name__, e)
                            await reconnect()
                            continue
                        raise

        for fut in asyncio.as_completed([run_one(a) for a in articles]):
            try:
                verdict = await fut
            except Exception as e:  # one bad row never kills the backfill
                failed += 1
                logger.error("    [backfill] failed: %s: %s",
                             type(e).__name__, e)
                continue
            ok += 1
            fake += int(verdict.is_fake_news)
            spread[verdict.category] = spread.get(verdict.category, 0) + 1
            if ok % 200 == 0:
                done = ok + failed
                logger.info("    [%d/%d] … %d flagged fake so far",
                            done, len(articles), fake)

        logger.info("    [DB] %d classified, %d failed, %d flagged fake",
                    ok, failed, fake)
        for code in sorted(spread):
            logger.info("    [DB] category %-4d %-10s %d", code,
                        NEWS_CATEGORY_LABEL.get(code, "?"), spread[code])
        try:
            left = await holder["conn"].fetchval(
                f'SELECT COUNT(*) FROM {DIGESTIONS_TABLE} '
                f'WHERE category = 99')
            logger.info("    [DB] %d row(s) still at category=99", left)
        except conn_exc as e:
            logger.warning("    [DB] final count skipped (%s: %s) — "
                           "re-run backfill-category to finish the rest",
                           type(e).__name__, e)
    finally:
        from _common.db_commons import close_pools_async
        await close_pools_async()


async def _backfill_verdicts(args) -> None:
    """Run the jev verdict reads over digested rows missing one.

    Writes ONLY each verdict's two columns (p_* / is_*) — the summary /
    sentiment / category the digesting engine produced stay untouched.
    Resumable: the queue is exactly the rows at a NULL p_*, so an
    interrupted run continues where it stopped and a re-run over a
    finished queue is a no-op.
    """
    from llm_agents.news_digestions.verdict_backfill import VerdictBackfill

    conn = await get_db_or_exit()
    backfill = VerdictBackfill(concurrency=args.concurrency)
    try:
        await _run_tables_check(conn)
        stats = await backfill.run(
            conn,
            start=_parse_date_arg(args.start_date, "--start-date"),
            end=_parse_date_arg(args.end_date, "--end-date"),
            limit=args.limit or None, dry_run=args.dry_run)
        left = ", ".join(f"{key} {n}" for key, n in stats.unread_left.items())
        if args.dry_run:
            logger.info("%d row(s) would be read; still unread — %s",
                        stats.queued, left)
        else:
            logger.info(
                "    [DB] %d row(s) queued, %d failed; read — %s; still "
                "unread — %s",
                stats.queued, stats.failed_rows,
                ", ".join(f"{key} {stats.read[key]} ({stats.true[key]} true)"
                          for key in stats.read),
                left)
        if stats.cut_short:
            # The host-outage wait gave up (verdict_backfill module
            # docstring): exit 1 — the run registry logs the non-zero
            # exit; every untouched row is still queued for the re-run.
            logger.error(
                "    [FATAL] the local model host went away mid-run — %d "
                "row(s) of the queue were never read and stay queued; "
                "re-run backfill-verdicts once the host is up",
                stats.skipped_rows)
            sys.exit(1)
    finally:
        # The backfill reconnects in place on a lost connection — close
        # whichever connection the run ended on.
        if backfill.conn is not None:
            try:
                await backfill.conn.close()
            except Exception:
                pass
        from _common.db_commons import close_pools_async
        await close_pools_async()


async def _list(args) -> None:
    from _common.labels import NEWS_CATEGORY_LABEL

    conn = await get_db_or_exit()
    try:
        await _run_tables_check(conn)
        rows = await fetch_digestions(conn, limit=args.limit,
                                      industry_id=args.industry)
        for r in rows:
            category = NEWS_CATEGORY_LABEL.get(r.get("category"), "other")
            logger.info(
                "#%s %s [%s/%s] sentiment=%s category=%s model=%s%s\n    %s\n    %s",
                r["news_id"], r["date"], r["source"] or "-",
                r["industry_id"] or "-", _fmt_sentiment(r["sentiment_level"]),
                category, r["llm_model"] or "-",
                " [FAKE]" if r["is_fake_news"] else "",
                r["title"][:80],
                (r["summary"] or "")[:120])
        logger.info("%d row(s)", len(rows))
    finally:
        from _common.db_commons import close_pools_async
        await close_pools_async()


async def main() -> None:
    # resource pre-check — exit early when sys/GPU memory is insufficient
    from _common.pre_check import pre_check

    pre_check()

    ap = argparse.ArgumentParser(
        prog="python -m llm_agents.news_digestions",
        description="Per-article LLM digestion agent: summarize every "
                    "text.news article, score its sentiment in [-5, 5], and "
                    "run the fake-news detector "
                    "-> text.news_digestions.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    # "digest" / "digestions" aliases so `python -m llm_agents digest …`
    # (the __main__ dispatch words) also parse; args.cmd carries the alias.
    p_run = sub.add_parser(
        "run", aliases=("digest", "digestions"),
        help="digest in-scope articles missing a digestion row")
    p_run.add_argument("--limit", type=int, default=100,
                       help="Max articles this run; 0 = no limit "
                            "(default 100).")
    p_run.add_argument("--start-date", type=str, default=None,
                       help="Only articles dated on/after YYYY-MM-DD.")
    p_run.add_argument("--end-date", type=str, default=None,
                       help="Only articles dated on/before YYYY-MM-DD.")
    p_run.add_argument("--industry", type=str, default=None,
                       help="Only this industry_id (BANKS, SEMI, …).")
    p_run.add_argument("--source", type=str, default=None,
                       help="Only this text.news source (gov, zhihu, …).")
    p_run.add_argument("--force", action="store_true",
                       help="Re-digest every in-scope article, overwriting "
                            "existing rows (default: only missing ones).")
    p_run.add_argument("--include-empty", action="store_true",
                       help="Also digest NULL/empty-content rows "
                            "(title-only placeholders; default skipped).")
    p_run.add_argument("--engine", default="chat", choices=("chat", "jev"),
                       help="Digestion engine: chat = provider chat "
                            "completion (summary + sentiment), jev = the "
                            "local onejev-1.6-4b decision model "
                            "(calibrated sentiment only, --provider/--model "
                            "ignored; default chat).")
    p_run.add_argument("--provider", default="zhipu",
                       choices=sorted(PROVIDERS),
                       help="Chat provider (default zhipu; chat engine only).")
    p_run.add_argument("--model", type=str, default=None,
                       help="Chat model (default: provider default).")
    p_run.add_argument("--concurrency", type=int, default=4,
                       help="Parallel LLM calls (default 4).")
    p_run.add_argument("--max-content-chars", type=int, default=8000,
                       help="Article body truncation for the prompt "
                            "(default 8000).")
    p_run.add_argument("--lang", type=str, default="zh",
                       help="Summary language (default zh).")
    p_run.add_argument("--dry-run", action="store_true",
                       help="List the work queue without calling the LLM.")

    p_list = sub.add_parser("list", help="list digestion rows, newest first")
    p_list.add_argument("--limit", type=int, default=20)
    p_list.add_argument("--industry", type=str, default=None)

    p_bf = sub.add_parser(
        "backfill-category", aliases=("backfill",),
        help="run the fake-news detector over digested rows still at "
             "category=99 (other), writing only category / is_fake_news")
    p_bf.add_argument("--limit", type=int, default=0,
                      help="Max rows this run; 0 = no limit (default 0).")
    p_bf.add_argument("--start-date", type=str, default=None,
                      help="Only rows dated on/after YYYY-MM-DD.")
    p_bf.add_argument("--end-date", type=str, default=None,
                      help="Only rows dated on/before YYYY-MM-DD.")
    p_bf.add_argument("--industry", type=str, default=None,
                      help="Only this industry_id (BANKS, BROAD_SSE, …).")
    p_bf.add_argument("--source", type=str, default=None,
                      help="Only this text.news source (gov, zhihu, …).")
    p_bf.add_argument("--concurrency", type=int, default=4,
                      help="Parallel detector reads (default 4).")
    p_bf.add_argument("--dry-run", action="store_true",
                      help="List the work queue without reading jev.")

    p_st = sub.add_parser(
        "backfill-verdicts",
        help="run the jev verdict reads over digested rows still missing "
             "one (a NULL p_*), writing only each verdict's p_* / is_*")
    p_st.add_argument("--limit", type=int, default=0,
                      help="Max rows this run; 0 = no limit (default 0).")
    p_st.add_argument("--start-date", type=str, default=None,
                      help="Only rows dated on/after YYYY-MM-DD.")
    p_st.add_argument("--end-date", type=str, default=None,
                      help="Only rows dated on/before YYYY-MM-DD.")
    p_st.add_argument("--concurrency", type=int, default=8,
                      help="Parallel verdict reads (default 8).")
    p_st.add_argument("--dry-run", action="store_true",
                      help="List the work queue without reading jev.")

    args = ap.parse_args()
    if args.cmd in ("run", "digest", "digestions"):
        await _run(args)
    elif args.cmd == "list":
        await _list(args)
    elif args.cmd in ("backfill-category", "backfill"):
        await _backfill_category(args)
    elif args.cmd == "backfill-verdicts":
        await _backfill_verdicts(args)
