"""Fetch the missing tail sessions' PE per SSE stock into the archive.

Nightly companion to ``downloads.stock.sse.pe`` (the weekly anchor
crawl): for each IMPORTANT SSE stock (curated importance rank 0-1 of the
importance_rules stock JSONs — the shared ``load_important_stocks``
universe), request 静态市盈率(倍) + 总换手率(%) for the trading sessions
its ``{code}_pe.csv`` still lacks and append one row per session.

builds.stock's PE loader (``_read_sse_pe_files``) already auto-loads the
missing tail of those files, so fresh daily anchors keep the stock-PE
estimation ladder (``PE_ESTIMATE_MAX_MONTHS = 3``) permanently valid —
the 2026-11-04 estimate expiry happened because the archive's
quarterly-snapshot + big-jump request dates stopped being fetched when
its "once" schedule ended, and the SSE snapshot feed no longer carries
市盈率.

Sweep target and missing-tail semantics (2026-12-05):
  * target — the newest trading session SSE has PUBLISHED by now
    (``published_target_date``: today's only from 17:00 China time on a
    trading day — SSE's 成交统计 lands ~16:30 — otherwise the previous
    session). The former ``last_business_day(today)`` named the same
    day: every run fired before publication asked for rows that did not
    exist yet (the 07:15-07:45 and 16:03-16:05 fires fetched nothing and
    burned 154-476 requests each), and since the universe is ordered by
    importance rank the SAME first ~90 stocks missed every such evening.
  * per stock — EVERY trading session of the trailing
    ``NIGHTLY_TAIL_LOOKBACK_DAYS`` the file still lacks, newest first,
    at most ``NIGHTLY_TAIL_MAX_DATES`` dates (``_missing_tail_dates``):
    a fully current stock costs only the in-memory read; a lagging
    frontier or an interior hole catches up over one or a few sweeps
    (the old newest-only step never revisited a date below the file's
    newest row — publication-lag holes drained one date per week
    through the Saturday crawl).
  * a stock's walk stops at its first no-data answer (both APIs empty:
    PE not yet published / suspended that day / fetch failure) — its
    older dates stay missing for the next sweep, so publication lag
    self-heals at no extra cost.

The gap-anchor crawl (quarterly snapshots + big-jump dates, and the
wider weekly tail repair) is the weekly ``downloads.stock.sse.pe`` sweep
(2026-11-20: the archive module's former PE half, migrated to the trend
side — this module imports the shared 成交概况 fetch helpers from there).

Entry point: ``python -m downloads.stock.sse.pe_latest`` — a DownloadJob
reusing the pe module's 成交概况 fetch helpers and its
``load_important_stocks`` universe loader.

Throttle backoff (2026-12-05, ``downloads._common.gating``): a sweep
whose requests repeatedly failed the way a source rejecting the request
volume fails (429 / 400 / 403, or any failures without end) STOPS at the
verdict. Unlike the two weekly sweeps it then exits NORMAL with the
``source throttled`` marker riding ``exit_reason`` only: this service
rides ``downloads_daily``, whose services the nightly stage gate judges
by "a normal exit since the arrangement" — a non-normal exit would
re-run the daily tier and then block the builds over one throttled
host. Its next nightly start is T+1 anyway; the in-module backoff holds
only a same-day re-start (a manual run, a morning back-fill), and
``--force`` bypasses it.
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Tuple

import requests

from downloads._common import (
    AntiBotProxy,
    DownloadJob,
    ThrottleBackoff,
    ThrottleVerdict,
    antibot_config_for,
    china_today,
    note_backoff_hold,
    note_throttled_exit,
    resolve_out_dir,
)
from downloads._common.exchanges.sse import CSV_ENCODING
from downloads.stock.sse.archive.__main__ import ARCHIVE_DIRNAME
from downloads.stock.sse.pe.__main__ import (
    NIGHTLY_TAIL_LOOKBACK_DAYS,
    NIGHTLY_TAIL_MAX_DATES,
    PE_FULL_COLUMNS,
    SSE_TRADE_STATS_URL,
    _fetch_trade_stats_alt,
    _fetch_trade_stats_primary,
    _missing_tail_dates,
    _pe_csv_row,
    _read_existing_trade_stats,
    _throttled_now,
    _write_stats_csv,
    load_important_stocks,
    published_target_date,
)
from _common.db_commons import get_db_connection
from _common.log_setup import setup_logging  # noqa: E402

logger = setup_logging("pe_latest")

SERVICE = "downloads.stock.sse.pe_latest"


class SseStockPeLatestDownload(DownloadJob):
    """DownloadJob: append the missing tail sessions' PE rows per stock."""

    description = __doc__
    service = SERVICE  # single-instance lock — overlapping sweeps would double-fetch the same (code, date)

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--target-date", type=str, default=None,
            help="PE date ceiling (YYYY-MM-DD; default: the newest session "
                 "SSE has published by now — today's from 17:00 China time "
                 "on a trading day, else the previous session). Stocks "
                 "already holding every session of the tail window are "
                 "skipped without a request.",
        )
        parser.add_argument(
            "--sleep-sec", type=float, default=None,
            help="Override the trade_stats pacing sleep seconds "
                 "(default: external_request_config JSON for "
                 f"{SERVICE}).",
        )
        parser.add_argument(
            "--force", action="store_true",
            help="Bypass the throttle backoff (the T+1 wait after a "
                 "source-throttled run) — a manual re-run.",
        )

    # ------------------------------------------------------------------
    # Fetch cycle
    # ------------------------------------------------------------------
    def fetch_latest_missing_pe(
        self,
        target_date: date,
        archive_dir: Path,
        sess: requests.Session,
        stats_proxy: AntiBotProxy,
        stocks: List[Tuple[str, str]],
    ) -> Dict[str, Any]:
        """One sweep: for every stock, append PE for the trading sessions
        of the trailing window that its ``{code}_pe.csv`` still lacks.

        The per-stock plan is ``_missing_tail_dates`` (newest first, the
        trailing NIGHTLY_TAIL_LOOKBACK_DAYS, at most NIGHTLY_TAIL_MAX_DATES
        dates): a fully current stock costs only the in-memory file read;
        a lagging or holey one catches up over one or a few sweeps. The
        walk stops going older at the stock's first no-data answer (PE
        not yet published / suspended / fetch failure) — the older dates
        stay missing for the next sweep (publication lag self-heals; the
        weekly crawl bridges a day the source has nothing for). Returns
        the summary dict logged by ``run()``.
        """
        fetched = 0
        skipped_current = 0
        new_files = 0
        tail_dates_planned = 0
        no_data: List[str] = []
        blocked_early = False
        throttled_early = False

        for bare, name in stocks:
            pe_file = archive_dir / f"{bare}_pe.csv"
            existing = _read_existing_trade_stats(pe_file)

            # The trading sessions of the trailing window the file still
            # lacks — pure calendar/set arithmetic, no requests.
            tail_dates = _missing_tail_dates(
                existing, target_date,
                lookback_days=NIGHTLY_TAIL_LOOKBACK_DAYS,
                max_dates=NIGHTLY_TAIL_MAX_DATES,
            )
            if not tail_dates:
                skipped_current += 1
                continue
            tail_dates_planned += len(tail_dates)

            if stats_proxy.is_blocked(SSE_TRADE_STATS_URL):
                logger.warning(
                    "  [host-blocked] query.sse.com.cn blocked — stopping "
                    "sweep at %s (remaining stocks stay missing)",
                    bare,
                )
                blocked_early = True
                break

            # The throttle verdict (gating.ThrottleVerdict): once this
            # sweep's requests have repeatedly failed the over-requesting
            # way (429 / 400 / 403, or failures without end), stop paying
            # the remaining stocks into the source — they stay missing
            # for the T+1 start.
            throttle_reason = _throttled_now(stats_proxy)
            if throttle_reason is not None:
                logger.warning(
                    "  [throttled] stopping sweep at %s (remaining stocks "
                    "stay missing): %s", bare, throttle_reason,
                )
                throttled_early = True
                break

            for pos, fetch_date in enumerate(tail_dates):
                throttle_reason = _throttled_now(stats_proxy)
                if throttle_reason is not None:
                    logger.warning(
                        "  [throttled] stopping mid-stock %s at %s: %s",
                        bare, fetch_date.isoformat(), throttle_reason,
                    )
                    throttled_early = True
                    break

                # Alternative first, primary fallback (the archive's
                # alternation strategy mirrored): the primary
                # queryNewAllQuatAbel.do stopped serving usable rows in
                # mid-2026 (empty shells for every date, incl. known-good
                # ones), so paying its request+sleep first doubles the
                # sweep time for nothing. When the primary recovers, the
                # fallback still catches it.
                raw = _fetch_trade_stats_alt(sess, bare, fetch_date, stats_proxy)
                used_alt = True
                if raw is None:
                    raw = _fetch_trade_stats_primary(sess, bare, fetch_date, stats_proxy)
                    used_alt = False
                if raw is None:
                    # Both APIs returned nothing (PE not yet published for
                    # the date, suspended stock, or fetch failure) — leave
                    # this date and the older ones missing; the next sweep
                    # retries them.
                    logger.info(
                        "  -> %s pe %s: FAILED (no data, both APIs) — %d "
                        "older date(s) left for the next sweep",
                        bare, fetch_date.isoformat(), len(tail_dates) - pos - 1,
                    )
                    no_data.append(bare)
                    break

                row = _pe_csv_row(raw, bare, name)
                if not pe_file.exists():
                    # Create the file with its header before the first append
                    # (mirrors the archive's resumable file bootstrap).
                    _write_stats_csv(pe_file, [], PE_FULL_COLUMNS)
                    new_files += 1
                with open(pe_file, "a", encoding=CSV_ENCODING, newline="") as f:
                    writer = csv.DictWriter(
                        f, fieldnames=PE_FULL_COLUMNS, extrasaction="ignore"
                    )
                    writer.writerow(row)
                fetched += 1

                api_tag = "alt" if used_alt else "primary"
                logger.info(
                    "  -> %s pe %s [%s]: PE=%s, turnover=%s",
                    bare, fetch_date.isoformat(), api_tag,
                    row.get("静态市盈率(倍)", ""),
                    row.get("总换手率(%)", ""),
                )

            if blocked_early or throttled_early:
                break

        return {
            "target_date": target_date.isoformat(),
            "stocks": len(stocks),
            "fetched": fetched,
            "skipped_current": skipped_current,
            "tail_dates_planned": tail_dates_planned,
            "new_files": new_files,
            "no_data": len(no_data),
            "blocked_early": blocked_early,
            "throttled_early": throttled_early,
        }

    def run(self) -> None:
        """One fetch cycle (default target: the newest published session)."""
        if not self.args.force:
            backoff = ThrottleBackoff.read(SERVICE)
            if backoff.blocked_on(china_today()):
                # T+1 rule: the last run was source-throttled today. This
                # service's held start exits NORMAL (a non-normal exit
                # would put it back in the daily stage gate's to-run
                # queue) — the hold is noted in the reason text only.
                logger.info(
                    "throttle backoff: %s — nothing to do today.",
                    backoff.backoff_reason(),
                )
                note_backoff_hold(backoff, normal=True)
                return
        if self.args.target_date:
            target = date.fromisoformat(self.args.target_date)
        else:
            target = published_target_date()

        archive_dir = resolve_out_dir(str(Path(__file__).resolve()), ARCHIVE_DIRNAME)
        sess = requests.Session()
        if self.args.sleep_sec is not None:
            stats_proxy = AntiBotProxy(replace(
                antibot_config_for(SERVICE, "trade_stats"),
                base_sleep_sec=self.args.sleep_sec,
            ))
        else:
            stats_proxy = AntiBotProxy(
                antibot_config_for(SERVICE, "trade_stats")
            )

        # Universe: the IMPORTANT SSE stocks only (curated rank 0-1 of the
        # importance_rules stock JSONs) — the same universe pe service's
        # weekly anchor sweep loads. Non-important {code}_pe.csv files keep
        # their history on disk but stop getting fresh anchors.
        conn = get_db_connection()
        try:
            stocks = load_important_stocks(conn)
        finally:
            conn.close()
        if not stocks:
            logger.warning("No target SSE stocks resolved — nothing to do.")
            return

        logger.info(
            "SSE PE missing-tail sweep: target=%s (the newest session SSE has "
            "published by now), stocks=%d (important rank 0-1), tail "
            "window=%dd cap=%d, archive_dir=%s",
            target.isoformat(), len(stocks), NIGHTLY_TAIL_LOOKBACK_DAYS,
            NIGHTLY_TAIL_MAX_DATES, archive_dir,
        )
        logger.info(self.fetch_latest_missing_pe(
            target, archive_dir, sess, stats_proxy, stocks,
        ))
        verdict = ThrottleVerdict.from_tally(stats_proxy.tally)
        if verdict.throttled:
            # The sweep stopped at the verdict. The exit stays NORMAL
            # (the module docstring: this service rides the daily tier the
            # nightly stage gate judges); the marker rides exit_reason —
            # the backoff's ledger — next start not before T+1.
            logger.warning(
                "source throttled — sweep stopped early, next start not "
                "before T+1: %s", verdict.reason)
            note_throttled_exit(SERVICE, verdict, normal=True)


if __name__ == "__main__":
    SseStockPeLatestDownload().execute()
