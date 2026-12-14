"""llm_agents.news_digestions.verdict_backfill — the resumable queue behind
the jev verdict reads.

Every digestion row carries the verdict reads from the pipeline (the
jev engine's ``digest_article`` asks each registered ``VerdictRead``
alongside the sentiment questions), EXCEPT rows digested before a column
shipped and rows of the generative chat path — those sit at a NULL
``p_<key>`` (THAT verdict not yet read). ``VerdictBackfill`` reads exactly
what is missing with the engine's own verdict-only read
(``JevDigestionEngine.read_verdicts`` — the same state plan, questions
and gates the pipeline row carries, so a re-read is byte-identical to it:
a read that must not see a state fact, e.g. the industry read and the
article's industry tag, gets its own request here too) and
writes ONLY each verdict's two columns (the summary / sentiment /
category and the other verdicts stay untouched).

The class is verdict-agnostic: the queue view flags each row with
``need_<key>`` per registered read, one request per row carries exactly
the missing questions, and each verdict flushes through its own write
action. Adding a verdict is an entry in ``VERDICT_READS`` plus its SQL
(the queue view's header lists the three places). The FUNDING verdict
(2026-12-07) is exactly such an entry — everything below rides it
unchanged. The policy-IMPORTANCE score read (same day) is the one
NON-noul member: its queue flag is ``need_importance`` (a NULL
``importance_score`` AND the article matching the official keyword
gate — the queue view's EXISTS against static.keyword_maps, like the
funding gate), its read is the engine's ``read_importance`` (score →
the threshold-mapped 'news_importance' rank through
``importance_rank_of``) and its write action is ``set_importance_rank``
(the pair, mapped in Python — never in SQL). Both gated reads queue ONLY their gate's
matches: a below-gate row keeps its NULL forever by design, and the
stats carry them under the keys ``funding`` / ``importance``.

Resumable by construction: a write clears the NULL that queued the row,
so an interrupted run continues at the remainder and a re-run over a
finished queue is a no-op. A False verdict is a completed read, never
re-read. Reached through ``python -m llm_agents.news_digestions
backfill-verdicts`` (the package ``__main__`` self-registers the run
with the monitor; trigger it through the owning area server's jobs API
per the service-run-trigger skill — ~0.12 s per verdict read on the
host).

HOST OUTAGES: one bad read never kills the run, but a DEAD host must not
be mistaken for thousands of bad rows. The resident host restarts on the
supervisor's staleness pass whenever a fingerprinted source changes (a
``_common/*.py`` edit restarts the whole resident fleet) and needs ~35 s
until its weights answer again. On 2026-12-07 two such restarts met a
running backfill: the per-row fail-soft consumed 5,081 queued rows in
six seconds, every one "failed" with connection-refused (nothing was
written, but the run exited 0 with a log full of noise). So:

  * reads that fail at the TRANSPORT level (``LocalModelHostError`` with
    no status code, or the 503 the host answers while its weights are
    not loaded) count toward a streak — once more than a full wave of
    concurrent reads has failed back-to-back with no success in between,
    the breaker trips and the rest of the batch is never sent;
  * the batch's good reads are written; the run then WAITS, polling the
    host with the engine's liveness probe (one tiny read through the
    very client call the queue uses), and when the host answers again
    re-reads exactly the rows the dead host never judged — a row is
    never recorded as failed for the host's sake;
  * only when the host stays away past the whole wait budget does the
    run end cut short (the CLI exits 1 — the run registry logs the
    non-zero exit; the heartbeat audit's is_normal_exit stays true, it
    flags only signals and unhandled exceptions), every untouched row
    still queued for the next run.

  * ``VerdictBackfillStats`` — the typed run outcome.
  * ``VerdictBackfill``     — queue → reads → per-verdict batched writes.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

import asyncpg
from pydantic import BaseModel, Field

from _common.sql_views import render_sql_view
from _common.sql_writes import load_sql_write

from llm_agents.news_digestions.jev_digest import (
    IMPORTANCE_RESOLVER,
    VERDICT_READS,
    JevDigestionEngine,
    Verdict,
)

logger = logging.getLogger(__name__)

# The SELECTs live in the sql views (the queue + its unbounded counts +
# deterministic rule-reconciliation candidates), the UPDATEs in one write
# action per verdict (all mirror this module's path; the action file is
# named set_<key>_verdict) — plus the importance score read's own action
# (set_importance_rank: the raw score + the resolved rank).
VIEW_STEM = "llm_agents/news_digestions/verdict_backfill"
QUEUE_VIEW = f"{VIEW_STEM}/unread_verdicts"
COUNT_VIEW = f"{VIEW_STEM}/unread_verdicts_count"
RECONCILE_VIEW = f"{VIEW_STEM}/rule_reconcile_candidates"
WRITE_ACTIONS = {read.key: f"{VIEW_STEM}/news_digestions/set_{read.key}_verdict"
                 for read in VERDICT_READS}
IMPORTANCE_WRITE_ACTION = f"{VIEW_STEM}/news_digestions/set_importance_rank"
IMPORTANCE_KEY = "importance"   # the stats/unread dict key of the score read

DEFAULT_CONCURRENCY = 8   # the host serializes forwards; this keeps its queue full
DEFAULT_BATCH_SIZE = 256  # rows per verdict write (a crash loses one batch's reads)
HOST_POLL_S = 5.0         # outage wait: how often the host is probed
HOST_WAIT_TOTAL_S = 900.0  # outage wait: the whole budget one run may spend waiting

# One read result: the digestion row's key + the noul verdicts it was
# missing + the importance pair when that read was queued for the row
# (None otherwise).
_ReadResult = Tuple[int, Dict[str, Verdict], Optional[Tuple[float, int]]]


class VerdictBackfillStats(BaseModel):
    """The typed outcome of one backfill run (per-verdict counts keyed by
    the read's key)."""

    queued: int = Field(description="Rows missing at least one verdict at the start.")
    read: Dict[str, int] = Field(description="Per verdict: rows that received it this run.")
    true: Dict[str, int] = Field(description="Per verdict: read rows whose bool is True.")
    failed_rows: int = Field(description="Rows whose jev read failed for their own sake "
                                         "(stay queued). A row the host never judged is "
                                         "not counted here — it was re-read, or is in "
                                         "skipped_rows.")
    unread_left: Dict[str, int] = Field(description="Per verdict: rows still without it after the run.")
    outage_waits: int = Field(default=0, description="Host outages waited out (each one's "
                                                     "undelivered rows were re-read).")
    cut_short: bool = Field(default=False, description="The host stayed away past the wait "
                                                      "budget: the run stopped before the "
                                                      "queue's end.")
    skipped_rows: int = Field(default=0, description="Queue rows a cut-short run never judged "
                                                     "(still queued).")
    reconciled_importance: int = Field(default=0, description="Already-scored rows whose "
                                                              "importance_rank was reconciled "
                                                              "by deterministic rules (zero LLM calls).")
    reconciled_stimulus: int = Field(default=0, description="Already-scored rank-2 central "
                                                            "economic meeting rows whose "
                                                            "is_stimulus was preserved.")


def _is_host_outage(exc: Exception) -> bool:
    """A read that failed because the HOST is gone, not because the row is
    bad: a transport-level failure (no status code) or the 503 the host
    answers while its weights are not loaded. The client module is
    imported here, lazily, exactly as the engine imports it."""
    from server_cluster.llm.client import LocalModelHostError

    return (isinstance(exc, LocalModelHostError)
            and (exc.status_code is None or exc.status_code == 503))


class _OutageBreaker:
    """One read round's host-outage breaker state (module docstring): the
    current streak of host-unreachable reads and whether it tripped. The
    trip is STICKY for the round — only ``begin_round`` clears it."""

    def __init__(self, trip_at: int):
        self.trip_at = trip_at
        self.streak = 0
        self.tripped = False

    def begin_round(self) -> None:
        """A new read round (the first one of a batch, or the re-read
        after a waited-out outage): armed again."""
        self.streak = 0
        self.tripped = False

    def record(self, exc: Exception) -> None:
        """A failed read: a host-outage failure lengthens the streak, to
        the trip; any other failure means the host is answering and
        clears the streak. Never un-trips: once more than a wave has
        failed back-to-back the round ends in the outage branch — a
        late in-flight success does not make the host healthy again
        (2026-12-07: recomputing the trip from the streak let ONE such
        success un-trip it, and 47 rows the dead host never judged were
        booked as failed rows)."""
        if _is_host_outage(exc):
            self.streak += 1
            if self.streak >= self.trip_at:
                self.tripped = True
        else:
            self.streak = 0

    def reset(self) -> None:
        """A read succeeded: the host is answering — the streak starts
        over (the trip, if any, stands until the round ends)."""
        self.streak = 0


class VerdictBackfill:
    """text.news_digestions rows missing a jev verdict → the verdicts."""

    def __init__(self, engine: Optional[JevDigestionEngine] = None, *,
                 concurrency: int = DEFAULT_CONCURRENCY,
                 batch_size: int = DEFAULT_BATCH_SIZE,
                 host_wait_total_s: float = HOST_WAIT_TOTAL_S):
        self.engine = engine or JevDigestionEngine()
        self.concurrency = max(1, concurrency)
        self.batch_size = max(1, batch_size)
        self.host_wait_total_s = max(0.0, host_wait_total_s)
        # The connection the run writes through — replaced in place when
        # a lost one is reconnected (``_write``), so the caller can close
        # whichever connection the run ended on.
        self.conn: Optional[asyncpg.Connection] = None

    async def fetch_queue(self, conn: asyncpg.Connection, *,
                          start: Optional[date] = None,
                          end: Optional[date] = None,
                          limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """The rows missing a verdict, newest first (the engine's article
        fields + one ``need_<key>`` flag per registered read)."""
        view = render_sql_view(QUEUE_VIEW, start_date=start, end_date=end,
                               limit=limit)
        return [dict(r) for r in await conn.fetch(view.sql, *view.params)]

    async def count_unread(self, conn: asyncpg.Connection) -> Dict[str, int]:
        """Rows still missing each verdict (plus the gated importance
        read under its own key) — the unbounded counts."""
        view = render_sql_view(COUNT_VIEW)
        row = await conn.fetchrow(view.sql, *view.params)
        counts = {read.key: int(row[read.key]) for read in VERDICT_READS}
        counts[IMPORTANCE_KEY] = int(row[IMPORTANCE_KEY])
        return counts

    @staticmethod
    def _missing(article: Dict[str, Any]) -> List[str]:
        """The noul verdict keys this row still needs (the importance
        score read is not one — ``need_importance`` carries it)."""
        return [read.key for read in VERDICT_READS if article.get(f"need_{read.key}")]

    async def run(self, conn: asyncpg.Connection, *,
                  start: Optional[date] = None, end: Optional[date] = None,
                  limit: Optional[int] = None,
                  dry_run: bool = False) -> VerdictBackfillStats:
        """Read the queue and write the verdicts in batches.

        Reads are pure (no connection use), so they run concurrently
        under a semaphore; each batch's writes then run alone on the
        connection, one executemany per verdict. A batch is read again
        only after a host outage (module docstring). ``dry_run`` only
        reports the queue.
        """
        self.conn = conn
        zero = {read.key: 0 for read in VERDICT_READS}
        zero[IMPORTANCE_KEY] = 0
        stats = VerdictBackfillStats(queued=0, read=dict(zero), true=dict(zero),
                                     failed_rows=0, unread_left=dict(zero))
        write_sql = {read.key: load_sql_write(WRITE_ACTIONS[read.key])
                     for read in VERDICT_READS}
        write_sql[IMPORTANCE_KEY] = load_sql_write(IMPORTANCE_WRITE_ACTION)

        queue = await self.fetch_queue(conn, start=start, end=end, limit=limit)
        stats.queued = len(queue)
        if not queue:
            logger.info("    no digestion row awaits a verdict read — "
                        "nothing to backfill")
            await self._reconcile_rules(write_sql, stats, start=start, end=end,
                                        dry_run=dry_run)
            stats.unread_left = await self.count_unread(self.conn)
            return stats
        span = f"{queue[-1]['date']} → {queue[0]['date']}"
        logger.info("    %d digestion row(s) missing a verdict (%s)", len(queue), span)
        if dry_run:
            for a in queue[:50]:
                keys = self._missing(a) + (
                    [IMPORTANCE_KEY] if a.get("need_importance") else [])
                logger.info("    news_id=%-8s %s [%s] %s",
                            a["news_id"], a["date"], ",".join(keys),
                            a["title"][:64])
            await self._reconcile_rules(write_sql, stats, start=start, end=end,
                                        dry_run=True)
            stats.unread_left = await self.count_unread(conn)
            return stats

        sem = asyncio.Semaphore(self.concurrency)
        # Trips once MORE than a full wave of concurrent reads has failed
        # back-to-back — a streak unreachable while the host answers at all.
        breaker = _OutageBreaker(trip_at=self.concurrency + 4)

        async def read_row(article: Dict[str, Any]) -> Optional[_ReadResult]:
            keys = self._missing(article)
            want_importance = bool(article.get("need_importance"))
            async with sem:
                if breaker.tripped:
                    return None   # never sent: re-read after the wait
                try:
                    got = await self.engine.read_verdicts(article, keys)
                    importance = (await self.engine.read_importance(article)
                                  if want_importance else None)
                except Exception as exc:  # one bad read never kills the run — a dead host trips the breaker
                    breaker.record(exc)
                    logger.warning("    [verdict] news_id=%s failed: %s: %s",
                                   article["news_id"], type(exc).__name__, exc)
                    return None
                breaker.reset()
                return (int(article["news_id"]), got, importance)

        wait_left = self.host_wait_total_s
        judged_upto = 0
        for offset in range(0, len(queue), self.batch_size):
            batch = queue[offset:offset + self.batch_size]
            judged_upto = offset + len(batch)
            retry = batch
            while True:
                breaker.begin_round()
                results = [r for r in await asyncio.gather(
                    *(read_row(a) for a in retry)) if r is not None]
                await self._flush(write_sql, results, stats)
                if not breaker.tripped:
                    stats.failed_rows += len(retry) - len(results)
                    break
                # HOST OUTAGE (module docstring): what this round did not
                # deliver was hit by the dead host, never judged.
                delivered = {news_id for news_id, _verdicts, _imp in results}
                undelivered = [a for a in retry if int(a["news_id"]) not in delivered]
                logger.error(
                    "    [verdict] HOST OUTAGE — %d consecutive unreachable "
                    "reads; %d row(s) of this batch were never judged — "
                    "waiting for the host (budget %.0f s)",
                    breaker.streak, len(undelivered), wait_left)
                waited, back = await self._await_host(wait_left)
                wait_left -= waited
                if not back:
                    stats.cut_short = True
                    stats.skipped_rows = len(undelivered) + (len(queue) - judged_upto)
                    logger.error(
                        "    [verdict] HOST OUTAGE — the host did not return "
                        "within the wait budget: stopping with %d row(s) of "
                        "the queue never judged (still queued — re-run "
                        "backfill-verdicts once the host is up)",
                        stats.skipped_rows)
                    break
                stats.outage_waits += 1
                logger.info("    [verdict] host back after %.0f s — re-reading "
                            "%d row(s)", waited, len(undelivered))
                retry = undelivered
            logger.info("    [%d/%d] %s; failed rows %d",
                        judged_upto, len(queue),
                        ", ".join(f"{key} read {stats.read[key]} "
                                  f"({stats.true[key]} true)"
                                  for key in (*[read.key for read in VERDICT_READS],
                                              IMPORTANCE_KEY)),
                        stats.failed_rows)
            if stats.cut_short:
                break
        if not stats.cut_short:
            await self._reconcile_rules(write_sql, stats, start=start, end=end,
                                        dry_run=False)
        stats.unread_left = await self.count_unread(self.conn)
        return stats

    async def _reconcile_rules(
        self,
        write_sql: Dict[str, str],
        stats: VerdictBackfillStats,
        *,
        start: Optional[date] = None,
        end: Optional[date] = None,
        dry_run: bool = False,
    ) -> None:
        """Apply deterministic IMPORTANCE_RESOLVER rules to already-scored rows
        (zero jev calls; updates only rows whose derived rank or stimulus bool
        actually flips)."""
        view = render_sql_view(
            RECONCILE_VIEW,
            start_date=start,
            end_date=end,
            pboc_sources=list(IMPORTANCE_RESOLVER.pboc_ministry_sources),
            official_sources=list(IMPORTANCE_RESOLVER.official_central_sources),
            central_floor_score=IMPORTANCE_RESOLVER.central_title_floor_score,
            central_stimulus_min_p=IMPORTANCE_RESOLVER.central_stimulus_min_p,
        )
        candidates = await self.conn.fetch(view.sql, *view.params)
        rank_updates: List[Tuple[float, int, int]] = []
        stim_updates: List[Tuple[float, bool, int]] = []
        for row in candidates:
            news_id = int(row["news_id"])
            imp_score = row["importance_score"]
            old_rank = row["importance_rank"]
            new_rank = old_rank
            if imp_score is not None:
                resolved = IMPORTANCE_RESOLVER.resolve_rank(
                    float(imp_score),
                    source=row["source"],
                    title=row["title"],
                )
                if resolved != old_rank:
                    new_rank = resolved
                    rank_updates.append((float(imp_score), resolved, news_id))
            p_stim = row["p_stimulus"]
            old_stim = bool(row["is_stimulus"])
            if p_stim is not None:
                resolved_stim = IMPORTANCE_RESOLVER.resolve_stimulus_flag(
                    is_stimulus=old_stim,
                    p_stimulus=float(p_stim),
                    is_market=bool(row["is_market"]),
                    importance_rank=new_rank,
                    title=row["title"],
                )
                if resolved_stim != old_stim:
                    stim_updates.append((float(p_stim), resolved_stim, news_id))
        if dry_run:
            logger.info(
                "    [reconcile dry-run] %d importance_rank update(s), "
                "%d stimulus preservation update(s)",
                len(rank_updates), len(stim_updates),
            )
            return
        if rank_updates:
            await self._write(write_sql[IMPORTANCE_KEY], rank_updates)
            stats.reconciled_importance = len(rank_updates)
        if stim_updates:
            await self._write(write_sql["stimulus"], stim_updates)
            stats.reconciled_stimulus = len(stim_updates)
        if rank_updates or stim_updates:
            logger.info(
                "    [reconcile] updated %d importance_rank row(s), "
                "%d central-meeting stimulus row(s)",
                len(rank_updates), len(stim_updates),
            )

    async def _flush(self, write_sql: Dict[str, str],
                     results: List[_ReadResult],
                     stats: VerdictBackfillStats) -> None:
        """Write one round's verdicts (one executemany per verdict, plus
        the importance score read's pair) and fold them into the stats."""
        for read in VERDICT_READS:
            got = [(news_id, verdicts[read.key])
                   for news_id, verdicts, _imp in results
                   if read.key in verdicts]
            if got:
                await self._write(
                    write_sql[read.key],
                    [(v.p, v.flag, news_id) for news_id, v in got])
            stats.read[read.key] += len(got)
            stats.true[read.key] += sum(1 for _nid, v in got if v.flag)
        imp = [(news_id, score, rank)
               for news_id, _verdicts, score_rank in results
               if score_rank is not None
               for (score, rank) in (score_rank,)]
        if imp:
            # set_importance_rank's param order is ($1 score, $2 rank,
            # $3 news_id) — NOT the stats tuple's (news_id first).
            await self._write(write_sql[IMPORTANCE_KEY],
                              [(score, rank, news_id)
                               for news_id, score, rank in imp])
        stats.read[IMPORTANCE_KEY] += len(imp)
        stats.true[IMPORTANCE_KEY] += sum(1 for _nid, _score, rank in imp
                                          if rank >= 1)

    async def _await_host(self, budget_s: float) -> Tuple[float, bool]:
        """Wait out a host outage: poll the engine's liveness probe every
        HOST_POLL_S until it answers or ``budget_s`` is spent. Returns
        (seconds waited, host back?)."""
        waited = 0.0
        while waited < budget_s:
            await asyncio.sleep(HOST_POLL_S)
            waited += HOST_POLL_S
            try:
                await asyncio.to_thread(self.engine.probe)
            except Exception:
                continue
            return waited, True
        return waited, False

    async def _write(self, write_sql: str, rows: List[Tuple[int, ...]]) -> None:
        """One executemany for a verdict's batch (row tuples already in
        the action's param order — the noul actions take (p, flag,
        news_id), the importance action (score, rank, news_id)). A dead
        connection is replaced ONCE and the batch retried; the retry's own
        failure propagates (an abnormal exit — the next run resumes at the
        remainder)."""
        conn_exc = (asyncpg.exceptions.PostgresError,
                    asyncpg.exceptions.InterfaceError, OSError)
        try:
            await self.conn.executemany(write_sql, rows)
            return
        except conn_exc as exc:
            logger.warning("    [verdict] DB connection lost (%s: %s) — "
                           "reconnecting", type(exc).__name__, exc)
        from _common.db_commons import get_db_connection_async
        try:
            await self.conn.close()
        except Exception:
            pass
        self.conn = await get_db_connection_async()
        logger.info("    [verdict] DB connection restored")
        await self.conn.executemany(write_sql, rows)
