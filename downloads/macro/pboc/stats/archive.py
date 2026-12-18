"""One-time archive backfill for the PBoC monthly statistics xls files —
``downloads.macro.pboc.stats.archive`` (``downloads_once`` tier).

    python -m downloads.macro.pboc.stats.archive
    python -m downloads.macro.pboc.stats.archive --force

The trend/archive split (2026-12-15): the monthly
``downloads.macro.pboc.stats`` now walks ONLY the recent window (the
living years — current + prior — plus the newest missing year files); this
once job owns the deep history ``[range.start, today -
ARCHIVE_RECENT_YEARS]``. The range resolves from the
``static.download_range`` row ``'archive'`` via
``downloads._common.load_archive_range`` (code fallback:
``DEFAULT_START_DATE`` = 2018-01-01, ``ARCHIVE_RECENT_YEARS`` = 1) — every
download archive task follows the same row.

Reuses the daily service's fetch cycle verbatim
(``PbocStatsDownload.download_pboc_stats`` — same year-archive scraping,
same URL-keyed cache (a newer monthly publication re-fetches in place),
same force purge semantics, pacing from THIS service's
external_request_config row via ``sleep_sec``), so already-stored year
files skip at the presence/URL cache — the first passes fetch only what
the old 2020-start runs never covered (2018 → 2019 initially, plus the
archive window's living tail). The chunk ledger
(``monitor.non_daily_progress``) keeps one ``year`` chunk per calendar
year of the window — the scraper's year-archive walk is the unit of work,
so year is the resume granularity.

Exit contract (the once gate): a normal exit means the WHOLE archive
window is covered (every year walked with zero failed downloads);
anything less — a failed year, a host block, an interrupt — ``note_exit``s
non-normal so the arranger keeps the job due and the next chain pass
resumes past the done years.

``--force`` purges the window's year files (the temps-backfill repair
path) and re-scrapes.
"""
from __future__ import annotations


import argparse
from datetime import date
from pathlib import Path
from typing import List

from downloads._common import (
    DownloadJob,
    load_archive_range,
    resolve_out_dir,
    setup_logger,
    sleep_sec_for,
)

from downloads.macro.pboc.stats.__main__ import PbocStatsDownload
from downloads.macro.pboc.stats._session import REQUEST_TYPE

from _common.non_daily_progress import ChunkPlan, ChunkProgressSync

SERVICE = "downloads.macro.pboc.stats.archive"

logger = setup_logger("pboc_stats_archive")


def _window_years(start: date, end: date) -> List[int]:
    """The calendar years the window spans (one chunk each)."""
    return list(range(start.year, end.year + 1))


class PbocStatsArchiveDownload(DownloadJob):
    """DownloadJob for the PBoC monthly-statistics archive backfill (once
    tier).

    One ``year`` chunk per calendar year of the archive window; each
    chunk's walk is the daily service's fetch cycle scoped to that year
    (its presence/URL cache skips present files, so a resumed year
    re-fetches only what is genuinely missing or republished)."""

    description = ("One-time archive backfill of the PBoC statistical "
                   "xls files (AFRE flow/stock, official reserve assets, "
                   "depository corporations survey, overseas RMB assets) "
                   "over the deep-history window [range.start, today - "
                   "recent_years]; the monthly downloads.macro.pboc.stats "
                   "keeps the recent window.")
    component = "pboc_stats_archive"
    service = SERVICE

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--force", action="store_true",
            help="Purge the window's year files and re-scrape (repair path)",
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
            help="Override output directory root (default: temps/pboc_stats)",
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
            date.fromisoformat(args.start_date)
            if args.start_date else rng.start
        )
        end = (
            date.fromisoformat(args.end_date)
            if args.end_date else rng.end()
        )
        out_dir = resolve_out_dir(
            str(Path(__file__).resolve()), "pboc_stats", args.out_root,
        )

        years = _window_years(start, end)
        progress = ChunkProgressSync(SERVICE, "year")
        resume = progress.begin(ChunkPlan(
            chunk_kind="year",
            chunks=[str(y) for y in years],
        ))
        todo_years = sorted(int(k) for k in resume.todo)
        logger.info(
            "[archive] PBoC stats window [%s, %s]: %d year(s), %d to walk "
            "(done years resume-skipped)",
            start, end, len(years), len(todo_years),
        )

        downloader = PbocStatsDownload()
        # Pacing: THIS service's row (request_type curl_cffi) — an explicit
        # --sleep-sec overrides the row's base sleep only.
        archive_sleep = (
            args.sleep_sec if args.sleep_sec is not None
            else sleep_sec_for(SERVICE, REQUEST_TYPE)
        )

        failed_years = 0
        completed = False
        try:
            for y in todo_years:
                y_key = str(y)
                progress.chunk_started(y_key)
                logger.info("[archive] walking year %d", y)
                summary = downloader.download_pboc_stats(
                    out_root=args.out_root,
                    start_year=y,
                    end_year=y,
                    sleep_sec=archive_sleep,
                    force=bool(args.force),
                )
                if "error" in summary:
                    failed_years += 1
                    progress.chunk_failed(y_key, str(summary["error"]))
                    continue
                year_failed = int(summary.get("failed", 0))
                if year_failed > 0:
                    failed_years += 1
                    progress.chunk_failed(
                        y_key, f"{year_failed} file download(s) failed",
                    )
                else:
                    progress.chunk_done(y_key)
            else:
                completed = True
        except KeyboardInterrupt:
            logger.warning("[archive] interrupted by user")
        finally:
            # a failed / interrupted pass keeps its done years: the next
            # chain pass resumes past them
            success = completed and failed_years == 0
            progress.finish(success=success)

        if not success:
            # a clean process exit that did NOT cover the window must not
            # read normal — it would satisfy the once gate prematurely
            note_exit(
                f"archive window incomplete: failed_years={failed_years}",
                normal=False,
            )
        logger.info(
            "[archive] done PBoC stats archive: window [%s, %s] years=%d "
            "failed_years=%d completed=%s out=%s",
            start, end, len(years), failed_years, completed, out_dir,
        )


if __name__ == "__main__":
    PbocStatsArchiveDownload().execute()
