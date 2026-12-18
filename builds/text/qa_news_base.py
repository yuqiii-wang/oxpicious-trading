"""builds.text.qa_news_base — the shared llm-qa news build flow.

The common engine behind the domain news builds that FILL the AI page's
knowledge base with one LLM explanation per detected market event,
requested THROUGH THE EXISTING llm qa flow (the
``llm_agents.online_search_summary`` web-search summarize agent storing
via ``OnlineSearchSummaryStore`` / ``llm_agents.llm_qa.upsert_qa`` into
``llm.llm_qa`` — the ai_daily movers' exact path):

  * ``builds.text.debt_news``      — the debt family's big daily
    rises/drops (category ``debt``);
  * ``builds.text.industry_news``  — the industry composites'
    big-fluctuation days — the same events the ``is_big_fluctuation``
    flag marks (category ``industry_fluctuation``);
  * ``builds.text.macro_news``     — the macro panel's big daily
    rises/drops (category ``macro``).

A MISSING-DATE build, never an archive (user-directed 2026-12-04: the
archive is a DOWNLOADS concept only — for builds, only the missing-date
data build is implemented). The event date is the build's date grain:
every run plans the domain's FULL event universe, reads the questions
the category already stored, and builds ONLY the events still missing —
so the first run over an empty category fills the whole history and each
later run fills just the new event dates (and converges
provider-timeout gaps anywhere in the history, which a recent-date
window never would). The history fill IS that first run, done manually
(``python -m builds.text.<domain>_news`` — resumable: a stopped run
continues from the stored rows); no build is registered as a ``once``
archive task for it.

A nightly run never grinds that fill IN-TIER (2026-12-09, the
news_daily chain-blockage incident: industry_news's + macro_news's
never-done manual first fills became ~20-30h in-tier sweeps holding
analysis_daily / strategy_daily hostage behind the serial chain): the
orchestrated steps pass ``--max-asks`` (a bounded per-run slice of the
due list, NEWEST-FIRST so the freshness-sensitive recent events land
first and the arrangement's recent-row due-check flips early) and the
backlog converges over successive nights plus manual day-runs; the
default (no flag) stays unbounded for the deliberate manual fill. The
due list is still the WHOLE gap — never a recent-date window — only the
per-run ask slice is bounded.

Provider-content-poisoned asks (the Zhipu 1301 content-safety rejection
— deterministic for the same question text, observed re-failing the
same first events on every 2026-12-08 run) are skipped after
``POISON_AFTER`` consecutive failures, tracked in a small per-category
JSON ledger under ``server_cluster/_state/qa_news/`` — a poison entry
never writes data, it only stops paying requests into a wall.
Transport failures (ReadTimeout &c.) are NEVER poisoned — they converge
on later runs (the 2026-12-07 debt_news precedent).

Subclasses provide the DOMAIN PLANNER (:meth:`plan_asks` — a date-ordered
list of :class:`StoredAsk`, each a date-embedded question + its event
date + optional industry_id + optional ``context`` material block) and
the two identity attributes. Everything else is shared:

  * incremental default — a planned ask whose question text is already
    stored is a stored date, not a missing one (skipped; the domain
    planner may apply its own coarser skip first, e.g. the industry one
    drops (industry, date) pairs any category already covered);
  * ``--max-asks N`` — ask at most N due events this run, newest-first
    (the nightly tier's bounded slice; default unbounded);
  * ``--force`` — purge the category's rows (llm_qa_refs cascade; the
    orphaned ``qa: `` news groups cleaned), clear the poison ledger,
    and rebuild every planned ask;
  * each ask stores with ``qa_date`` = the event date (Asia/Shanghai
    midnight), ``request_ids`` backlink, the response's hits as
    text.news rows + news-group provenance + ``llm.llm_qa_refs`` rows
    (``resolve=False`` — echo metadata, network-free beyond the search);
  * a post-run pass backfills the ``request_ids`` of rows whose
    store-time collect raced the async request-log writer (the shared
    views/writes live under ``builds/text/qa_news_base/``);
  * one failed ask never kills the batch; the run FAILS only when dates
    were missing AND nothing stored AND something failed, so a dead
    provider never reads as a completed build (the next run asks the
    still-missing events again).

Orchestration: all three are DAILY tasks (scripts/orchestration/
news_daily.json; service_config freq ``daily``) — the tier steps carry
``--max-asks`` so a night never blocks on a fill.
"""
from __future__ import annotations

import asyncio
import datetime
import json
import logging
from pathlib import Path
from typing import ClassVar, Dict, List, Optional

from pydantic import BaseModel

from _common.data_build import DataBuild
from _common.sql_views import render_sql_view
from _common.sql_writes import render_sql_write

logger = logging.getLogger("qa_news")

# The search+summary provider (the movers flow's default) and its knobs:
# historical events need the search WITHOUT a publish-date window, so
# recency is noLimit (the daily flow's oneWeek only fits fresh dates).
SEARCH_COUNT = 15          # DAILY_COUNT — the movers asks' reference count

# The provider error code for a CONTENT-POLICY rejection (Zhipu 1301 —
# deterministic for the same question text; never a transport problem).
POISON_CODE = "1301"
# Consecutive content-policy failures before an ask is skipped for good.
POISON_AFTER = 3

# The per-category poison ledger: server_cluster/_state/qa_news/
# <category>_failures.json — {question: consecutive 1301 failures}.
# A plain file (no DDL, no llm_qa pollution — an is_active=false row
# would hide from every reader AND from the stored-questions skip, which
# reads is_active only).
_LEDGER_DIR = (Path(__file__).resolve().parents[2]
               / "server_cluster" / "_state" / "qa_news")

_SEARCH_OPTS = None        # built lazily (keeps the import surface light)


class StoredAsk(BaseModel):
    """One planned explanation: the question, its event date and the
    industry it belongs to (None = broad-market — the taxonomy fills
    industry/sector from the stored refs, like the general summary).

    ``context`` — optional caller-supplied material anchored into the
    summarize step's user message (the AI Ask chart adviser's
    mechanism): an ask whose material must ride WITH the question but
    must NOT become the search query (the provider recommends ~70
    chars there) keeps its question compact and passes the material
    here. None = the plain summarize (every weekday ask)."""

    date: datetime.date
    question: str
    industry_id: Optional[str] = None
    label: str = ""
    context: Optional[str] = None


def _midnight(d: datetime.date) -> datetime.datetime:
    """The event date's Asia/Shanghai midnight — the llm_qa.qa_date."""
    from llm_agents.online_search_summary.core.models import SHANGHAI_TZ
    return datetime.datetime.combine(d, datetime.time.min, tzinfo=SHANGHAI_TZ)


class QaNewsBuild(DataBuild):
    """Base for ``python -m builds.text.<domain>_news`` — plan the
    domain's events, build the missing ones through the existing llm
    qa flow."""

    CATEGORY: ClassVar[str]
    SERVICE: ClassVar[str]
    PROVIDER: ClassVar[str] = "zhipu"

    def add_arguments(self, parser) -> None:
        self.add_force_arg(parser)
        # --archive (user-directed 2026-12-16) — declared on the shared
        # base parser; the generated-question planners run a NO-OP under
        # it (see run()). The usage contract (--archive ⊕ --force) is
        # validated centrally in DataPipeline.parse_argv.
        self.add_archive_arg(parser)
        parser.add_argument(
            "--max-asks", type=int, default=None,
            help="Ask at most N due events this run, newest-first (the "
                 "nightly tier's bounded slice — the backlog converges "
                 "over runs; default: every due event, the manual "
                 "history-fill mode)")

    def header_fields(self) -> dict:
        mode = ("FORCE (purge + rebuild)" if self.args.force
                else "incremental (build missing event dates only)")
        if getattr(self.args, "archive", False):
            mode += " [archive: no-op — generated-question planner]"
        if not self.args.force and self.args.max_asks is not None:
            mode += f", newest-first cap {self.args.max_asks} ask(s)"
        return {
            "Category": self.CATEGORY,
            "Mode": mode,
            "Provider": self.PROVIDER,
        }

    # -- poison ledger -----------------------------------------------------
    def _ledger_path(self) -> Path:
        return _LEDGER_DIR / f"{self.CATEGORY}_failures.json"

    def _load_failure_ledger(self) -> Dict[str, int]:
        """{question: consecutive content-policy failures} (empty on a
        missing/corrupt file — the ledger is an optimization, never a
        dependency)."""
        try:
            return {str(k): int(v) for k, v in
                    json.loads(self._ledger_path().read_text()).items()}
        except (OSError, ValueError):
            return {}

    def _save_failure_ledger(self, ledger: Dict[str, int]) -> None:
        try:
            self._ledger_path().parent.mkdir(parents=True, exist_ok=True)
            self._ledger_path().write_text(
                json.dumps(ledger, ensure_ascii=False, indent=1))
        except OSError as e:  # never fail a data run over the ledger
            logger.warning("    [ledger] poison ledger write failed: %s", e)

    # -- domain hook -------------------------------------------------------
    async def plan_asks(self, conn) -> List[StoredAsk]:
        """The date-ordered planned asks (the domain's detection — the
        FULL event universe; which of them are missing is the engine's
        question, never the planner's)."""
        raise NotImplementedError

    # -- shared flow -------------------------------------------------------
    async def _stored_questions(self, conn) -> set:
        """The questions this category already stored (the stored dates
        the incremental run skips)."""
        view = render_sql_view(
            "builds/text/qa_news_base/stored_questions",
            category=self.CATEGORY)
        rows = await conn.fetch(view.sql, *view.params)
        return {r["question"] for r in rows}

    async def _purge(self, conn) -> None:
        """--force: drop the category's Q&A rows (refs cascade) and the
        orphaned 'qa: ' news groups, then every ask is rebuilt."""
        write = render_sql_write(
            "builds/text/qa_news_base/purge_category", self.CATEGORY)
        n = await conn.execute(write.sql, *write.params)
        logger.info("    [DB] purged llm.llm_qa %s rows (category=%s)",
                    n, self.CATEGORY)
        write = render_sql_write(
            "builds/text/qa_news_base/purge_orphan_groups")
        n = await conn.execute(write.sql, *write.params)
        logger.info("    [DB] purged orphaned news groups: %s", n)

    async def _ask_one(self, conn, ask: StoredAsk) -> int:
        """Request ONE explanation through the existing llm qa flow;
        return the stored qa_id. An ask carrying ``context`` composes
        EXPLICITLY — search on the compact question, then summarize
        over the hits with the context anchored ahead of the references
        (the summarize_via_compose body plus the context block); the
        search query stays inside the provider's recommended length
        while the answer is still grounded in the ask's material."""
        from llm_agents._core.request_log import collect_request_ids
        from llm_agents.online_search_summary import SearchOptions, \
            get_provider
        from llm_agents.online_search_summary.core.errors import \
            OnlineSearchError
        from llm_agents.online_search_summary.storage.store import \
            OnlineSearchSummaryStore

        global _SEARCH_OPTS
        if _SEARCH_OPTS is None:
            _SEARCH_OPTS = SearchOptions(
                count=SEARCH_COUNT, recency="noLimit", content_size="high")

        flow_start = datetime.datetime.now(datetime.timezone.utc)
        provider = get_provider(self.PROVIDER)()
        if ask.context is None:
            summary = await provider.summarize(
                ask.question, opts=_SEARCH_OPTS, lang="zh")
        else:
            resp = await provider.search(ask.question, _SEARCH_OPTS)
            if not resp.hits:
                raise OnlineSearchError(
                    f"{self.PROVIDER}: search returned no references "
                    f"for {ask.question!r}")
            summary = await provider.summarize_hits_via_compose(
                ask.question, resp.hits, lang="zh", engine=resp.engine,
                request_id=resp.request_id or _SEARCH_OPTS.request_id,
                created=resp.created, context=ask.context)
        request_ids = await collect_request_ids(flow_start, conn=conn)
        store = OnlineSearchSummaryStore(conn)
        qa_id, _ = await store.store_summary(
            summary, industry_id=ask.industry_id, category=self.CATEGORY,
            language="zh", resolve=False, qa_date=_midnight(ask.date),
            request_ids=request_ids)
        return qa_id

    async def _backfill_request_ids(self, conn) -> None:
        """Link the stored rows to this flow's chat-completions requests.

        The store-time ``collect_request_ids`` window races the async
        request-log writer (the chat row persists ~1s after the summary
        returns, the fetch misses it), so the backlink is redone here
        DETERMINISTICALLY once the run's requests are all persisted:
        each stored question is matched to the one logged chat request
        whose payload embeds it (the date-embedded question text is
        unique per event), and the empty backlink is filled. Rows the
        in-store collect did catch stay untouched (the write is guarded
        to request_ids = '{}').
        """
        view = render_sql_view(
            "builds/text/qa_news_base/stored_qa_without_requests",
            category=self.CATEGORY)
        bare = await conn.fetch(view.sql, *view.params)
        if not bare:
            return
        view = render_sql_view(
            "builds/text/qa_news_base/chat_requests",
            service=self.SERVICE)
        reqs = await conn.fetch(view.sql, *view.params)
        payloads = [(r["request_id"], str(r["request_payload"]))
                    for r in reqs]
        n_linked = 0
        for row in bare:
            needle = row["question"][:48]
            hits = [rid for rid, text in payloads if needle in text]
            if not hits:
                logger.warning("    [DB] no chat request found for qa_id=%s "
                               "(%s) — request_ids stays empty", row["qa_id"],
                               needle)
                continue
            write = render_sql_write(
                "builds/text/qa_news_base/set_request_ids",
                row["qa_id"], hits)
            await conn.execute(write.sql, *write.params)
            n_linked += 1
        logger.info("    [DB] request_ids backfilled for %d/%d row(s)",
                    n_linked, len(bare))

    async def run(self) -> None:
        conn = await self.connect_db()
        try:
            if self.args.archive:
                # --archive is a NO-OP here (user-directed 2026-12-16):
                # the generated-question planners have no staged
                # source-of-record dataset to compare — the "source" is
                # the planner's own question list, generated fresh each
                # run, and the existing StoredAsk skip below already
                # recomputes the FULL key comparison over it (every
                # planned event whose question is not stored is due
                # again, any history depth, on EVERY run). A
                # source-vs-DB comparison would re-implement that same
                # anti-join with nothing on the source side. Log the
                # reason and fall through to the plain incremental run.
                logger.info(
                    "archive mode: no-op — generated-question planner "
                    "(category=%s): the source is the planner's own "
                    "event list, and the stored-questions skip already "
                    "recompares the full plan vs llm.llm_qa on every "
                    "run; nothing staged to diff", self.CATEGORY)
            asks = await self.plan_asks(conn)
            logger.info("plan: %d event date(s) qualify (%s … %s)",
                        len(asks),
                        asks[0].date.isoformat() if asks else "-",
                        asks[-1].date.isoformat() if asks else "-")
            if self.args.force:
                await self._purge(conn)
                ledger = {}
                self._save_failure_ledger(ledger)
                due = asks
            else:
                stored = await self._stored_questions(conn)
                ledger = self._load_failure_ledger()
                poisoned = {q for q, n in ledger.items()
                            if n >= POISON_AFTER}
                due = [a for a in asks
                       if a.question not in stored
                       and a.question not in poisoned]
                if poisoned:
                    logger.info("poison ledger: %d ask(s) skipped after "
                                "%d+ content-policy rejection(s)",
                                sum(1 for a in asks
                                    if a.question in poisoned),
                                POISON_AFTER)
                logger.info("missing-date: %d stored, %d to build",
                            len(asks) - len(due), len(due))
            # NEWEST-FIRST: the recent events are the freshness-sensitive
            # half (the nightly chain reads yesterday's rows), and the
            # oldest-first order kept the arrangement's recent-row
            # due-check unsatisfied for the whole history fill (the
            # 2026-12-08 chain blockage). Ties keep the planner's order.
            due.sort(key=lambda a: a.date, reverse=True)
            if (self.args.max_asks is not None
                    and len(due) > self.args.max_asks):
                logger.info("cap: %d due, asking the newest %d this run "
                            "(--max-asks; the rest converge on later "
                            "runs)", len(due), self.args.max_asks)
                due = due[:self.args.max_asks]

            n_stored = n_failed = 0
            for i, ask in enumerate(due, 1):
                logger.info("[%d/%d] %s :: %s%s", i, len(due),
                            ask.date.isoformat(), ask.question,
                            f" (context {len(ask.context)} chars)"
                            if ask.context else "")
                try:
                    qa_id = await self._ask_one(conn, ask)
                    n_stored += 1
                    ledger.pop(ask.question, None)
                    self._save_failure_ledger(ledger)
                    logger.info("    stored qa_id=%s", qa_id)
                except Exception as e:  # noqa: BLE001 — one failed ask
                        # must not kill the batch (the movers rule)
                    n_failed += 1
                    if getattr(e, "code", None) == POISON_CODE:
                        # a deterministic content-policy rejection: count
                        # it toward the poison ledger; transport failures
                        # never count (they converge on later runs)
                        ledger[ask.question] = \
                            ledger.get(ask.question, 0) + 1
                        self._save_failure_ledger(ledger)
                        logger.warning(
                            "    FAILED content-policy (%s): %s "
                            "(consecutive %d/%d)", POISON_CODE, e,
                            ledger[ask.question], POISON_AFTER)
                    else:
                        logger.warning("    FAILED %s: %s",
                                       type(e).__name__, e)

            logger.info("summary: %d asked, %d stored, %d failed",
                        len(due), n_stored, n_failed)
            await self._backfill_request_ids(conn)
            if due and n_stored == 0 and n_failed:
                # A dead provider must not read as a completed build: the
                # missing dates stay missing and the next run asks again.
                raise RuntimeError(
                    f"all {n_failed} ask(s) failed — the build stored "
                    "nothing (provider/keys/network?)")
        finally:
            await self.close_conn(conn)
