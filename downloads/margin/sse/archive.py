"""One-time archive backfill for SSE margin (融资融券) —
``downloads.margin.sse.archive`` (``downloads_once`` tier).

    python -m downloads.margin.sse.archive
    python -m downloads.margin.sse.archive --force

The trend/archive split (2026-12-15): the daily ``downloads.margin.sse``
now walks ONLY the recent window ``(today - ARCHIVE_RECENT_YEARS, today]``
— the latest missing dates; this once job owns the deep history
``[range.start, today - ARCHIVE_RECENT_YEARS]``. The range resolves from
the ``static.download_range`` row ``'archive'`` via
``downloads._common.load_archive_range`` (code fallback:
``DEFAULT_START_DATE`` = 2018-01-01, ``ARCHIVE_RECENT_YEARS`` = 1) — every
download archive task follows the same row.

Reuses :class:`~downloads.margin.sse.__main__.SseMarginDownload`'s fetch
methods verbatim (same endpoints, per-date CSV cache + empty-marker
semantics), so already-stored dates skip at the file check — the first
passes fetch only what the old full-range nightly walks never covered
(2018 → 2019 initially). The chunk ledger (``monitor.non_daily_progress``)
keeps one ``date`` chunk per business day of the window, walked
OLDEST-first, so the multi-day grind resumes across chain passes and the
Monitor board shows live per-day progress.

Exit contract (the once gate): a normal exit means the WHOLE archive
window is covered (every business day fetched, cache-hit, or a stale
no-data marker); anything less — a failed date, a host block, an
interrupt — ``note_exit``s non-normal so the arranger keeps the job due
and the next chain pass resumes past the done days.

``--force`` purges the window's day files (the temps-backfill repair path
for corrupted/superseded CSVs) and re-walks.
"""
from __future__ import annotations


import argparse
import re
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from typing import List, Tuple

import requests

from downloads._common import (
    AntiBotProxy,
    DownloadJob,
    antibot_config_for,
    business_days,
    load_archive_range,
    resolve_out_dir,
    setup_logger,
    sleep_sec_for,
)
from downloads.margin.sse.__main__ import SSE_QUERY_URL, SseMarginDownload

from _common.non_daily_progress import ChunkPlan, ChunkProgressSync

SERVICE = "downloads.margin.sse.archive"

# The window's day-file prefixes (summary + detail CSVs; empty markers are
# 0-byte CSVs of the same names).
_FILE_PREFIXES: Tuple[str, ...] = ("sse_margin_summary", "sse_margin_detail")

logger = setup_logger("sse_margin_archive")


def _purge_window_files(out_dir: Path, start: date, end: date) -> int:
    """--force repair path: unlink the window's day files (data CSVs and
    empty markers alike) so the sweep re-fetches them."""
    n = 0
    for prefix in _FILE_PREFIXES:
        for f in out_dir.glob(f"{prefix}_*.csv"):
            m = re.fullmatch(rf"{prefix}_(\d{{8}})", f.stem)
            if not m:
                continue
            d = datetime.strptime(m.group(1), "%Y%m%d").date()
            if start <= d <= end:
                f.unlink(missing_ok=True)
                n += 1
    return n


class SseMarginArchiveDownload(DownloadJob):
    """DownloadJob for the SSE margin archive backfill (once tier).

    One ``date`` chunk per business day of the archive window, walked
    oldest-first; the per-date fetch reuses the daily service's methods
    (same CSV cache + empty-marker semantics), so a resumed pass re-checks
    done days at the file cache for free."""

    description = ("One-time archive backfill of SSE margin (融资融券) data "
                   "— market-wide summary + per-security detail per trade "
                   "date over the deep-history window [range.start, "
                   "today - recent_years]; the daily downloads.margin.sse "
                   "keeps the recent window.")
    component = "sse_margin_archive"
    service = SERVICE

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--force", action="store_true",
            help="Purge the window's day files and re-fetch (repair path)",
        )
        parser.add_argument(
            "--start-date", type=str, default=None,
            help="Window start override (default: the static.download_range "
                 "'archive' start)",
        )
        parser.add_argument(
            "--end-date", type=str, default=None,
            help="Window end override (default: today - ARCHIVE_RECENT_YEARS)",
        )
        parser.add_argument(
            "--out-root", type=str, default=None,
            help="Override output directory root (default: temps/sse_margin)",
        )
        parser.add_argument(
            "--sleep-sec", type=float, default=None,
            help="Override the inter-request sleep (default: this service's "
                 "external_request_config row — keep unless directed)",
        )

    def run(self) -> None:
        from _common.service_heartbeat import note_exit  # lazy: cheap-import convention

        args = self.args
        rng = load_archive_range()
        start = (
            datetime.strptime(args.start_date, "%Y-%m-%d").date()
            if args.start_date else rng.start
        )
        end = (
            datetime.strptime(args.end_date, "%Y-%m-%d").date()
            if args.end_date else rng.end()
        )
        out_dir = resolve_out_dir(
            str(Path(__file__).resolve()), "sse_margin", args.out_root,
        )
        sleep_sec = (
            args.sleep_sec if args.sleep_sec is not None
            else sleep_sec_for(SERVICE)
        )
        proxy = AntiBotProxy(replace(
            antibot_config_for(SERVICE), base_sleep_sec=sleep_sec,
        ))

        if args.force:
            purged = _purge_window_files(out_dir, start, end)
            logger.info(
                "[archive] --force purged %d file(s) in [%s, %s]",
                purged, start, end,
            )

        # One chunk per business day, oldest-first — the deep history fills
        # first, and the newest years stay the daily trend's domain anyway.
        days = business_days(start, end, reverse=False)
        progress = ChunkProgressSync(SERVICE, "date")
        resume = progress.begin(ChunkPlan(
            chunk_kind="date",
            chunks=[d.strftime("%Y%m%d") for d in days],
        ))
        todo_dates = [
            datetime.strptime(k, "%Y%m%d").date() for k in sorted(resume.todo)
        ]
        logger.info(
            "[archive] SSE margin window [%s, %s]: %d business day(s), "
            "%d to walk (done days resume-skipped)",
            start, end, len(days), len(todo_dates),
        )

        downloader = SseMarginDownload()
        sess = requests.Session()
        failed = 0
        completed = False
        blocked = False
        try:
            for d in todo_dates:
                key = d.strftime("%Y%m%d")
                if proxy.is_blocked(SSE_QUERY_URL):
                    logger.warning(
                        "[archive] query.sse.com.cn blocked, stopping at %s",
                        key,
                    )
                    blocked = True
                    progress.chunk_failed(key, "host blocked")
                    break
                progress.chunk_started(key)
                path_s, _n_s = downloader._download_summary(
                    sess, d, out_dir, proxy, sleep_sec,
                )
                path_d, _n_d = downloader._download_detail(
                    sess, d, out_dir, proxy, sleep_sec,
                )
                if path_s is None or path_d is None:
                    failed += 1
                    progress.chunk_failed(key, "summary/detail fetch failed")
                else:
                    progress.chunk_done(key)
            else:
                completed = True
        except KeyboardInterrupt:
            logger.warning("[archive] interrupted by user")
        finally:
            # a failed / interrupted pass keeps its done days: the next
            # chain pass resumes past them
            success = completed and failed == 0
            progress.finish(success=success)

        if not success:
            # a clean process exit that did NOT cover the window must not
            # read normal — it would satisfy the once gate prematurely
            note_exit(
                f"archive window incomplete: failed={failed}"
                + (", host blocked" if blocked else ""),
                normal=False,
            )
        logger.info(
            "[archive] done SSE margin archive: window [%s, %s] "
            "days=%d failed=%d completed=%s out=%s",
            start, end, len(days), failed, completed, out_dir,
        )


if __name__ == "__main__":
    SseMarginArchiveDownload().execute()
