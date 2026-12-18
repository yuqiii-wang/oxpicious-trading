"""Main orchestrator for the csindex.com.cn quote download pipeline.

Flow per index (the TREND sweep, plus end-of-sweep mop-up; the
deep-history ranged export moved to the once archive
``downloads.index.csindex.price.archive`` 2026-12-15):
  1. Download 1-month daily history via export Excel (incremental update;
     skip when the local CSVs already cover the newest publishable session,
     append missing dates to the csv).
  2. Optional (``--refresh-history`` or ``--pe-only``): fetch PE (peg) series
     for the full range (skip when the PE cache already covers the newest
     publishable session).
  3. Optional (``--refresh-history`` or ``--pe-only``): merge full-range +
     1m + PE into ``{indexCode}_history.csv``.

Intraday ticks are no longer fetched by the price sweep (dropped 2026-12-02):
``stats.index_intraday_5min`` is owned by the live stream pollers, and no
consumer reads ``temps/csindex/*_intraday_*.csv``. ``_intraday.py`` /
``fetch_intraday`` stay exported from this package solely for
``downloads.stream.csindex.price``.

CONTENT FRESHNESS, NOT MTIME: the skip decisions for the daily-record
steps (2 and 3) compare the local records against the newest session whose
data CSIndex could have published — time-of-day aware via
``_expected_session``: today's session after EOD_EXPECT_HOUR (17:00) on a
CN trading day, else the last completed session — never against the file
mtime. A morning fetch must not pin the whole calendar day: CSIndex
publishes laggard indices' rows hours behind peers, so a code whose CSVs
lack the expected session is re-fetched by every later run that day
(bounded by REFETCH_MIN_INTERVAL_HOURS so indices CSIndex stopped
publishing don't burn the anti-bot sleep budget). The nightly full sweep
ends with a time-budgeted MOP-UP pass: codes still missing the expected
session get one more 1m fetch (backoff bypassed) so late publishers and
mid-sweep hiccups land the same night instead of on the next trading
day's run (there are no weekend runs — a Friday gap would otherwise wait
until Monday).

Targeted mode (``ensure_prev_trading_day=True`` — used by the "Build Yday
Ref" UI button chain): only codes MISSING the expected session run the
per-code pipeline (steps 1-2; PE and history merge stay out of targeted
mode). Turns the common case (nightly run already fetched the
previous session) into a seconds-long local check instead of a ~500-code
full sweep.

PE-only mode (``pe_only=True`` — the WEEKLY pe service's fetch,
``downloads.index.csindex.pe``; split out of the nightly chain as its
own service on 2026-11-23, having run as a nightly diff-src-wave step
2026-11-20..22): per code ONLY step 3 (the incremental PE fetch) +
step 4's history merge folding it in. The PE series has no other
source, so the pe service runs as its own weekly-gated step in the
downloads_weekly tier, well clear of this same-host daily sweep (the
wave scheduler never holds two csindex steps in one wave). The sweep's
fresh 1m rows ride ``{code}_1m.csv`` directly (the baseline build reads
those) and converge into the history CSV on the next PE step's merge —
the history CSV is the deep-history fallback, so a few days'
convergence lag there costs nothing. The PE-only sweep STOPS at the
throttle verdict (``downloads._common.gating``): once its requests have
repeatedly failed the way a source rejecting the request volume fails,
the remaining codes are left for the T+1 start instead of being paid
into the source one by one — the pe service reads the sweep's tally off
:attr:`CsindexQuoteRunner.last_tally` and records the throttled exit.

Code motion only (2026-11-07): the former module-level
``download_index`` orchestrator and its ``_run_1m`` /
``_run_pe`` step functions are now the methods of the same names on
:class:`CsindexQuoteRunner` (bodies verbatim); the fetch layers are the
``_export`` / ``_pe`` / ``_history`` class instances held
in ``__init__`` and the pure ``_expected_session`` helper stays
module-level.
"""
from __future__ import annotations

import datetime as _dt
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from _common._holidays_and_weekdays import expected_publish_session
from _common.importance import (
    exchange_map_or_empty,
    order_codes_or_sorted,
    szse_downloader_codes,
)
from database.sec_statics.exclusion_rules_store import exclusion_scopes

from downloads._common import (
    MIN_VALID_BYTES,
    DEFAULT_START_DATE,
    AntiBotProxy,
    RequestTally,
    RunStats,
    antibot_config_for,
    resolve_out_dir,
    parse_date_window,
    is_fresh_within,
    load_classification_index_names,
)
from downloads._common.gating import ThrottleVerdict

from ._config import (
    CSINDEX_BASE,
    CSINDEX_SKIP_CODES,
    UPDATE_WINDOW_DAYS,
    REFETCH_MIN_INTERVAL_HOURS,
    EOD_EXPECT_HOUR,
    MOPUP_BUDGET_MIN,
    MOPUP_MAX_CONSECUTIVE_MISSES,
    SERVICE,
    SLEEP_SEC,
    logger,
    build_session,
    make_proxy,
    ymd,
)
from ._export import CsindexQuoteExport
from ._pe import (
    CsindexQuotePe,
    load_pe_cache,
    save_pe_cache,
    index_pe_by_date,
)
from ._history import (
    CsindexQuoteHistory,
)


def _expected_session(now: Optional[datetime] = None) -> _dt.date:
    """Newest session whose data CSIndex may have published (delegates to
    :func:`_common._holidays_and_weekdays.expected_publish_session` with
    the service's EOD_EXPECT_HOUR) — see that docstring for the
    2026-10-17 study (the previous always-T-1 rule gated the evening
    sweep to the previous session, so 186 CSI-sourced codes' Friday rows
    landed only on the Monday run).
    """
    return expected_publish_session(now, eod_hour=EOD_EXPECT_HOUR)


class CsindexQuoteRunner:
    """Runner for the CSIndex quote fetch cycle — the former
    ``download_index`` function is the method of the same name (same
    keyword-only signature and body verbatim); the fetch layers are the
    collaborator instances held in ``__init__`` and state (session /
    proxy / stats) stays per-call locals exactly as before."""

    def __init__(self, service: Optional[str] = None) -> None:
        self.export = CsindexQuoteExport()
        self.pe = CsindexQuotePe()
        self.history = CsindexQuoteHistory()
        # Pacing/audit identity override — the weekly pe service drives
        # this runner with its OWN name so its requests pace and
        # attribute under downloads.index.csindex.pe (the price
        # module's SERVICE stays the default).
        self.service = service or SERVICE
        # The request tally of the LAST download_index call (set there) —
        # read by the pe service for its end-of-run throttle verdict.
        self.last_tally: Optional[RequestTally] = None

    def download_index(
        self,
        *,
        index_codes: Optional[List[str]] = None,
        out_root: Optional[str] = None,
        start_date: str = DEFAULT_START_DATE,
        update_days: int = UPDATE_WINDOW_DAYS,
        sleep_sec: Optional[float] = None,
        ensure_prev_trading_day: bool = False,
        refresh_history: bool = False,
        pe_only: bool = False,
        pe_archive_start: Optional["date"] = None,
    ) -> dict:
        """Download iconic CSI index daily history (OHLCV + amount + optional PE).

        Runs the trend sweep (1m window, optional PE fetch, optional history
        CSV merge) plus an end-of-sweep mop-up pass.
        Intraday ticks are no longer fetched here (``stats.index_intraday_5min``
        is owned by the live stream pollers; ``_intraday.py`` / ``fetch_intraday``
        stay exported solely for ``downloads.stream.csindex.price``).

        ``refresh_history``: the nightly default skips the PE fetch +
        history merge entirely (the SSE trend / SZSE / CNINDEX / BSE
        snapshots carry the recent rows to the DB via builds CSINDEX
        DAILY's source ladder; the history CSVs are only the
        deep-history fallback). --refresh-history runs the full PE fetch
        + history merge (also the one-time convergence for a pe
        cache/history pair left behind by skipped runs).
        ``pe_only``: the pe service's mode (``downloads.index.csindex.pe``,
        the weekly PE fetch) — per code run ONLY the incremental PE
        fetch + the history-CSV merge that folds it in (no price sweep
        or mop-up work; the price sweep is a SEPARATE
        orchestration step — same src_host keeps the two
        serial, while the PE step shares its wave with unrelated-src
        steps). The PE series (indexCsiDsPe) has no other source, so it
        is the one csindex output the nightly chain truly needs early;
        the sweep tail may trail it by hours or miss a slow night's
        tier cap without ever delaying a PE row.
        ``pe_archive_start`` (user-directed 2026-12-17, the ``--archive``
        forward walk): the pe service's non-destructive repair — per code,
        when the cached PE series starts AFTER this date (the caches were
        seeded while the backfill horizon was 2020-01-01, so their
        earliest row is 2020-01-02 and the incremental fetch_start never
        looks backward), fetch the peg series from this date instead of
        the latest cached row; the merge dedupes by date, so the
        already-present part is reconciled, never re-paid twice. Codes
        whose cache already reaches this date are the walk's
        found-already-present stop.
        ``ensure_prev_trading_day``: targeted mode — skip ALL network work for
        codes whose local 1m/history CSV already contains the previous trading
        day (computed from the holiday calendar). Laggard codes run only the
        1m step; PE / history-merge stay skipped.
        The baseline build reads the 1m CSVs directly, so yday rows land in
        the DB without the heavy extras.
        """
        out_dir = resolve_out_dir(str(Path(__file__).resolve()), "csindex", out_root)

        if index_codes is None:
            index_codes = list(load_classification_index_names().keys())

        # DUMMY_* codes are synthetic classification placeholders (strategy /
        # broad-market buckets used by builds & analysis), not real CSI indices
        # — csindex.com.cn has no data for them, so every per-code step would
        # only warn and burn anti-bot sleeps (~1 min each).
        _dummy_codes = [c for c in index_codes if c.startswith("DUMMY_")]
        if _dummy_codes:
            logger.info(
                "Skipping %d DUMMY_* placeholder codes (not real CSI indices)",
                len(_dummy_codes),
            )
            index_codes = [c for c in index_codes if not c.startswith("DUMMY_")]

        # Importance rank 0 -> 9 (stats.sec_importance_ranks, monthly build):
        # study/benchmark/broad indices first so an interrupted or throttled
        # sweep has covered the important codes. Falls back to sorted() when
        # the rank table is unavailable (fresh install before the first build).
        index_codes = order_codes_or_sorted(index_codes)

        # Load index names from the sec_classification cache (replaces _classification.py).
        _index_names = load_classification_index_names()

        _start, _end = parse_date_window(start_date=start_date)
        update_end = _end
        update_start = _end - timedelta(days=update_days)

        # Newest COMPLETED session whose data CSIndex may have published —
        # time-of-day aware (see _expected_session): today's session after
        # EOD_EXPECT_HOUR on a trading day, else the last completed session
        # (weekend/holiday runs expect Friday's session; morning runs expect
        # yesterday's). ONE expectation for both the targeted-mode target
        # and the per-step content gates below.
        expected_day = _expected_session()
        expected_yyyymmdd = expected_day.strftime("%Y%m%d")

        # Targeted mode: resolve the expected session ONCE (calendar-aware).
        target_yyyymmdd: Optional[str] = None
        if ensure_prev_trading_day:
            target_yyyymmdd = expected_yyyymmdd
            logger.info(
                "Targeted mode: ensuring session %s is present in local "
                "CSVs (codes already covering it are skipped entirely)",
                target_yyyymmdd,
            )

        logger.info(
            "Starting csindex download: codes=%s window=%s->%s (start=%s) "
            "update=%s->%s out=%s",
            index_codes, _start, _end, start_date,
            update_start, update_end, out_dir,
        )

        session = build_session()
        stats = RunStats()

        # Pacing from the service's "close" external_request_config JSON row
        # (sleep_sec, sleep_jitter, timeouts, anti-bot toggles); an explicit
        # --sleep-sec overrides the row's base sleep only. ONE proxy threads
        # every step so host-block tracking stays shared; the sub-fetchers'
        # fallbacks resolve their own per-flow rows (export/pe/intraday —
        # same pacing values). audit_service stays explicit: the runner is
        # long-lived (see _config.SERVICE).
        if sleep_sec is None:
            sleep_sec = SLEEP_SEC
        proxy = AntiBotProxy(
            replace(antibot_config_for(self.service, "close"), base_sleep_sec=sleep_sec),
            audit_service=self.service,
        )
        # The sweep's request-outcome tally, exposed for the caller's
        # end-of-run verdict (the weekly pe service judges it against the
        # throttle rules — downloads/_common/gating.ThrottleVerdict); the
        # same object mutates in place, so a sweep that raises or is
        # interrupted still leaves its counts readable.
        self.last_tally = proxy.tally

        try:
            # Download-service routing by exchange (stats.sec_importance_ranks
            # via _common.importance, cache-first): codes whose curated
            # exchange carries the SZSE published-index marker are OWNED by
            # the SZSE downloader — csindex.com.cn does not serve them.
            # CSINDEX_SKIP_CODES (exclusion-store backed, see _config) adds
            # the codes csindex.com.cn never serves regardless of routing
            # (cnindex-owned trio, SSE-covered 0008xx) — and stays the
            # fresh-install fallback for codes with no rank row.
            _szse_owned = set(szse_downloader_codes(exchange_map_or_empty()))
            _csindex_excluded = CSINDEX_SKIP_CODES
            _skip = _szse_owned | _csindex_excluded
            if _szse_owned:
                logger.info("Exchange routing: %d codes owned by the SZSE "
                            "downloader (skipped here): %s",
                            len(_szse_owned), sorted(_szse_owned))
            if _csindex_excluded:
                logger.info("Exclusion rules: %d codes csindex.com.cn never "
                            "serves (skipped here): %s",
                            len(_csindex_excluded), sorted(_csindex_excluded))
            for pos, code in enumerate(index_codes):
                name = _index_names.get(code, code)

                if code in _szse_owned:
                    logger.info("== Index %s (%s) — skipped (exchange-routed: SZSE downloader owns it) ==", code, name)
                    stats.skipped_cached += 1
                    continue
                if code in _csindex_excluded:
                    logger.info("== Index %s (%s) — skipped (excluded: csindex.com.cn never serves it) ==", code, name)
                    stats.skipped_cached += 1
                    continue

                # Targeted fast path: local CSVs already cover the expected
                # session → nothing to fetch for the yday-ref purpose.
                if (
                    target_yyyymmdd is not None
                    and self.history.csv_has_date(out_dir, code, target_yyyymmdd)
                ):
                    stats.skipped_cached += 1
                    continue

                logger.info("== Index %s (%s) ==", code, name)

                if pe_only:
                    verdict = ThrottleVerdict.from_tally(proxy.tally)
                    if verdict.throttled:
                        # The sweep's requests repeatedly failed the way a
                        # source rejecting the request volume fails (the
                        # throttle rules — gating.ThrottleVerdict): stop
                        # HERE instead of paying the remaining codes into
                        # it. The codes left stay missing for the T+1
                        # start, which the pe service's throttled exit
                        # schedules. Checked before the host-block skip
                        # below, whose `continue` would else carry the
                        # sweep silently past every remaining code.
                        logger.warning(
                            "  [pe] source throttled (%s) — stopping the "
                            "sweep at %s: %d code(s) left for the T+1 start",
                            verdict.reason, code, len(index_codes) - pos - 1,
                        )
                        stats.failed += len(index_codes) - pos - 1
                        break

                if proxy.is_blocked(CSINDEX_BASE):
                    logger.warning("  [host-blocked] csindex.com.cn is blocked, skipping all tasks for %s", code)
                    stats.failed += 3
                    continue

                if pe_only:
                    # PE-only mode (the nightly PE orchestration step):
                    # the incremental PE fetch + the history-CSV merge
                    # that folds it in — nothing else. The price sweep
                    # is a separate step; same src_host keeps them
                    # serial, so this branch must never touch those flows.
                    if "csindex_pe" in exclusion_scopes("index", code):
                        # Exclusion store: the PE (peg) series never
                        # returns for this code — skip the fetch.
                        logger.info("  [pe] %s: excluded (PE series never "
                                    "returns) — skipped", code)
                        continue
                    pe_records = self._run_pe(
                        session, code, _start, _end, out_dir, proxy,
                        stats, expected_yyyymmdd,
                        archive_start=pe_archive_start)
                    history_file = self.history.build_history_csv(
                        code, name, out_dir, pe_records)
                    if history_file:
                        stats.files.append(str(history_file))
                    continue

                # The deep-history ranged export (the former from2020 seed
                # step) moved to the once archive
                # (downloads.index.csindex.price.archive, 2026-12-15) — the
                # daily trend sweep is the 1m incremental update only.
                self._run_1m(session, code, update_start, update_end, out_dir, proxy,
                             stats, expected_yyyymmdd)

                if target_yyyymmdd is not None:
                    # Targeted mode stops after the daily rows: PE / history
                    # merge stay skipped; the build reads the 1m CSV directly.
                    continue

                if proxy.is_blocked(CSINDEX_BASE):
                    logger.warning("  [host-blocked] csindex.com.cn blocked after 1m download, skipping remaining tasks for %s", code)
                    stats.failed += 1
                    continue

                if not refresh_history:
                    # Default increment: skip the PE fetch + history merge —
                    # the recent rows reach the DB via SSE trend / SZSE /
                    # CNINDEX / BSE snapshots (builds CSINDEX DAILY source
                    # ladder); the pe cache + history CSV converge on
                    # --refresh-history.
                    logger.info("  [pe]/[history] %s: skipped (default "
                                "increment; --refresh-history fetches)",
                                code)
                    stats.skipped_cached += 1
                    continue

                if "csindex_pe" in exclusion_scopes("index", code):
                    # Exclusion store: the PE (peg) series never returns for
                    # this code (daily export flows) — skip the fetch.
                    logger.info("  [pe] %s: excluded (PE series never "
                                "returns) — skipped", code)
                    pe_records = []
                else:
                    pe_records = self._run_pe(session, code, _start, _end, out_dir,
                                              proxy, stats, expected_yyyymmdd)

                # --- Step 4: Merge into history CSV ---
                history_file = self.history.build_history_csv(code, name, out_dir, pe_records)
                if history_file:
                    stats.files.append(str(history_file))

            # ---- Mop-up pass (nightly full sweep only): one content-gated
            # retry of the 1m window for codes still missing the expected
            # session. Late publishers (HK/overseas indices land their rows
            # hours behind peers) and mid-sweep fetch hiccups otherwise wait
            # for the NEXT trading day's run — with no weekend runs that is
            # up to 3 days. The REFETCH_MIN_INTERVAL_HOURS backoff is
            # bypassed here: it bounds cross-RUN retries, not one extra
            # in-process attempt; the content gate still skips codes that
            # already cover the session. Time-budgeted so a total CSIndex
            # outage cannot extend the nightly chain unboundedly.
            if not ensure_prev_trading_day and not pe_only:
                mopup_deadline = datetime.now() + timedelta(minutes=MOPUP_BUDGET_MIN)
                mopup_codes = [
                    c for c in index_codes
                    if c not in _skip
                    and not self.history.csv_has_date(out_dir, c, expected_yyyymmdd)
                ]
                if mopup_codes:
                    logger.info(
                        "Mop-up: %d codes still missing session %s — "
                        "retrying 1m fetches (budget %.0f min, max %d "
                        "consecutive misses, backoff bypassed)",
                        len(mopup_codes), expected_yyyymmdd,
                        MOPUP_BUDGET_MIN, MOPUP_MAX_CONSECUTIVE_MISSES,
                    )
                    mopup_done = 0
                    consecutive_misses = 0
                    for code in mopup_codes:
                        if datetime.now() >= mopup_deadline:
                            logger.warning(
                                "  [mop-up] budget exhausted with %d codes "
                                "untried (they retry on the next run)",
                                len(mopup_codes) - mopup_done,
                            )
                            break
                        if proxy.is_blocked(CSINDEX_BASE):
                            logger.warning(
                                "  [mop-up] csindex.com.cn blocked — stopping "
                                "mop-up (remaining codes retry next run)")
                            break
                        name = _index_names.get(code, code)
                        logger.info("  [mop-up] %s (%s)", code, name)
                        self._run_1m(session, code, update_start, update_end, out_dir,
                                     proxy, stats, expected_yyyymmdd,
                                     bypass_backoff=True)
                        mopup_done += 1
                        if self.history.csv_has_date(out_dir, code, expected_yyyymmdd):
                            consecutive_misses = 0
                        else:
                            consecutive_misses += 1
                            if consecutive_misses >= MOPUP_MAX_CONSECUTIVE_MISSES:
                                logger.warning(
                                    "  [mop-up] %d consecutive misses for "
                                    "session %s — stopping mop-up early with "
                                    "%d codes untried (CSIndex likely still "
                                    "unpublished or out)",
                                    consecutive_misses, expected_yyyymmdd,
                                    len(mopup_codes) - mopup_done,
                                )
                                break
                    still = sum(
                        1 for c in mopup_codes
                        if not self.history.csv_has_date(out_dir, c, expected_yyyymmdd)
                    )
                    logger.info(
                        "Mop-up done: %d/%d codes now cover %s, %d still "
                        "missing (late publishers retry on the next run)",
                        len(mopup_codes) - still, len(mopup_codes),
                        expected_yyyymmdd, still,
                    )
                else:
                    logger.info(
                        "Mop-up: all codes already cover session %s — nothing "
                        "to retry", expected_yyyymmdd,
                    )

        except KeyboardInterrupt:
            logger.warning("Interrupted by user")

        summary = stats.to_dict(
            out_dir=str(out_dir),
            index_codes=index_codes,
            start_date=str(_start),
            end_date=str(_end),
            update_days=update_days,
        )
        logger.info(
            "Done csindex download. downloaded=%d skipped(cached)=%d failed=%d out=%s",
            stats.downloaded, stats.skipped_cached, stats.failed, out_dir,
        )
        return summary

    def _run_1m(
        self, session, code, update_start, update_end, out_dir, proxy, stats,
        expected_yyyymmdd: str, bypass_backoff: bool = False,
    ) -> None:
        """Step 2: 1-month export (incremental update window).

        Content-freshness gate: skip the download only when the local 1m or
        history CSV already contains a row for *expected_yyyymmdd* — the
        newest session CSIndex could have published. The xlsx mtime is NOT a
        skip reason by itself: a fetch from earlier the same day must not pin
        the day, because CSIndex publishes laggard indices' rows hours after
        peers (e.g. overseas indices landing their T-1 row mid-day). A code
        missing the expected session re-fetches on every later run, bounded by
        REFETCH_MIN_INTERVAL_HOURS so never-published indices don't burn the
        anti-bot sleep budget on every attempt. ``bypass_backoff=True``
        (end-of-sweep mop-up) skips ONLY the freshness backoff — the content
        gate still applies — because the backoff bounds cross-RUN retries,
        not a second in-process attempt.

        The xlsx is downloaded with auto_convert disabled so the companion csv
        is NOT overwritten; the append below merges only the dates missing
        from the existing csv, letting the 1m csv accumulate recent history
        across runs (idempotent — also runs after a skipped download so a
        still-unmerged xlsx from the backoff window is not lost).
        """
        onem_xlsx = out_dir / f"{code}_1m.xlsx"
        onem_csv = onem_xlsx.with_suffix(".csv")

        if self.history.csv_has_date(out_dir, code, expected_yyyymmdd):
            logger.info("  [1m] %s: local CSVs cover %s, skipping download", code, expected_yyyymmdd)
            stats.skipped_cached += 1
        elif (
            not bypass_backoff
            and is_fresh_within(onem_xlsx, hours=REFETCH_MIN_INTERVAL_HOURS,
                                min_bytes=MIN_VALID_BYTES)
        ):
            logger.info("  [1m] %s: missing %s but xlsx fetched <%.0fh ago, backing off",
                        code, expected_yyyymmdd, REFETCH_MIN_INTERVAL_HOURS)
            stats.skipped_cached += 1
        else:
            ok = self.export.download_export_excel(
                session, code, update_start, update_end, onem_xlsx, proxy,
                auto_convert=False,
            )
            if ok:
                stats.downloaded += 1
                stats.files.append(str(onem_xlsx))
            else:
                stats.failed += 1
        # Auto-sleep handled by proxy.post() inside download_export_excel

        # Append missing dates from the xlsx into the csv (idempotent —
        # safe to run every time even when the download was skipped).
        n_appended = self.history.append_missing_dates_to_csv(onem_xlsx, onem_csv, code)
        if n_appended is None:
            logger.warning("  [1m] %s: could not append to csv (xlsx missing/unreadable)", code)
        elif n_appended > 0:
            logger.info("  [1m] %s: appended %d new rows to %s", code, n_appended, onem_csv.name)
            stats.files.append(str(onem_csv))
        else:
            logger.info("  [1m] %s: csv already up to date (0 new rows)", code)

    def _run_pe(
        self, session, code, start, end, out_dir, proxy, stats,
        expected_yyyymmdd: str,
        archive_start: Optional["date"] = None,
    ) -> List[Dict[str, Any]]:
        """Step 3: PE series (incremental: skip already-fetched dates).

        Content-freshness gate: skip the fetch when the cache already covers
        *expected_yyyymmdd* (the newest session CSIndex could have published);
        the json mtime is only a REFETCH_MIN_INTERVAL_HOURS retry backoff for
        codes that keep failing the content check. PE publishes with the quote
        data (sometimes hours later for laggard indices), so a cache fetched
        earlier the same day must not pin the day.

        If PE is already present in the cache, only fetch dates newer than the
        latest cached PE date (instead of overwriting the whole history).

        ``archive_start`` (the pe service's ``--archive`` forward walk,
        user-directed 2026-12-17): when the cached series' EARLIEST row is
        after *archive_start*, the cache was seeded inside a narrower
        horizon — the walk re-fetches from *archive_start* (one request;
        the merge dedupes by date) instead of forward-only from the latest
        cached row, and the content gate stands aside (the gap is old
        history, not a freshness miss). A cache already reaching
        *archive_start* is the walk's found-already-present stop.
        """
        pe_cache_file = out_dir / f"{code}_pe.json"
        pe_records: List[Dict[str, Any]] = []

        # Load existing cache to enable incremental fetch
        existing_pe = load_pe_cache(pe_cache_file) or []
        existing_by_date = index_pe_by_date(existing_pe)

        archive_walk = False
        if archive_start is not None:
            earliest = min(existing_by_date) if existing_by_date else None
            if earliest is not None and earliest <= archive_start.strftime("%Y%m%d"):
                # the cache already reaches the walk's start — found
                # already-present data; nothing before it to find
                pe_records = list(existing_by_date.values())
                logger.info(
                    "  [pe] %s: cache reaches %s (<= archive start %s) — "
                    "walk stops here", code, earliest, archive_start,
                )
                stats.skipped_cached += 1
                return pe_records
            archive_walk = True
            logger.info(
                "  [pe] %s: cache starts %s (after archive start %s) — "
                "archive fetch %s~%s", code, earliest, archive_start,
                archive_start, end,
            )

        # Determine fetch start: latest cached PE date (overlap by 1 day to
        # allow override), else full-range start — unless the archive walk
        # already pinned it to the range start.
        fetch_start = start
        if existing_by_date and not archive_walk:
            latest_pe_str = max(existing_by_date.keys())
            try:
                latest_pe_dt = datetime.strptime(latest_pe_str, "%Y%m%d").date()
                fetch_start = latest_pe_dt
                logger.info(
                    "  [pe] %s: cache has %d records (latest=%s), incremental fetch %s~%s",
                    code, len(existing_by_date), latest_pe_str, fetch_start, end,
                )
            except ValueError:
                pass
        elif archive_walk:
            fetch_start = archive_start

        # Content gate: cache covers the newest publishable session → nothing
        # to gain from a fetch. Backoff guard otherwise (never a skip reason
        # on its own — see _run_1m). The archive walk stands aside: its gap
        # is the deep history before the cache's earliest row, not freshness.
        if (existing_by_date and not archive_walk
                and max(existing_by_date.keys()) >= expected_yyyymmdd):
            pe_records = list(existing_by_date.values())
            logger.info(
                "  [pe] %s: cache covers %s (latest=%s), skipping fetch",
                code, expected_yyyymmdd, max(existing_by_date.keys()),
            )
            stats.skipped_cached += 1
        elif (not archive_walk and existing_by_date
              and is_fresh_within(pe_cache_file,
                                  hours=REFETCH_MIN_INTERVAL_HOURS,
                                  min_bytes=MIN_VALID_BYTES)):
            pe_records = list(existing_by_date.values())
            logger.info(
                "  [pe] %s: missing %s (latest=%s) but cache fetched <%.0fh ago, backing off",
                code, expected_yyyymmdd, max(existing_by_date.keys()),
                REFETCH_MIN_INTERVAL_HOURS,
            )
            stats.skipped_cached += 1
        else:
            new_records = self.pe.fetch_pe_series(session, code, fetch_start, end, proxy)
            if new_records:
                # Merge: new records override existing for same date
                new_by_date = index_pe_by_date(new_records)
                existing_by_date.update(new_by_date)
                pe_records = list(existing_by_date.values())
                if save_pe_cache(pe_cache_file, pe_records):
                    logger.info(
                        "  [pe] %s: cached to %s (total=%d, fetched=%d new)",
                        code, pe_cache_file.name, len(pe_records), len(new_by_date),
                    )
                else:
                    logger.info(
                        "  [pe] %s: %d records (fetched %d new, merged total %d)",
                        code, len(pe_records), len(new_by_date), len(pe_records),
                    )
                stats.downloaded += 1
            else:
                pe_records = list(existing_by_date.values())
                if pe_records:
                    logger.warning(
                        "  [pe] %s: fetch returned no data, using existing cache (%d records)",
                        code, len(pe_records),
                    )
                else:
                    logger.warning("  [pe] %s: no PE data returned", code)
                    stats.failed += 1
        # Auto-sleep handled by proxy.get() inside fetch_pe_series (only when fetched)
        return pe_records
