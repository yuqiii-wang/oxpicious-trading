"""One-time archive backfill for SSE options risk indicators —
``downloads.options.sse.risk.archive`` (``downloads_once`` tier).

    python -m downloads.options.sse.risk.archive
    python -m downloads.options.sse.risk.archive --force

The trend/archive split (2026-12-15): the daily
``downloads.options.sse.risk`` now walks ONLY the recent window
``(today - ARCHIVE_RECENT_YEARS, today]`` — the latest missing dates; this
once job owns the deep history ``[range.start, today - recent_years]``.
The range resolves from the ``static.download_range`` row ``'archive'``
via ``downloads._common.load_archive_range`` (code fallback:
``DEFAULT_START_DATE`` = 2018-01-01, ``ARCHIVE_RECENT_YEARS`` = 1) — every
download archive task follows the same row.

Reuses the daily service's fetch cycle verbatim
(``SseOptionsRiskDownload.download_sse_options_risk`` — same DB-first
identity gate with the SSE exchange filter, same listing-CSV bound
(dates without a 当日合约 listing file are not buildable and legitimately
skip), same CSV cache + no-data markers), so already-stored dates skip at
the DB/file checks — the first passes fetch only what the old full-range
nightly walks never covered. The chunk ledger
(``monitor.non_daily_progress``) keeps one ``year`` chunk per calendar
year of the window — the walker's loop is the unit of work, so year is
the resume granularity; within a year the identity/file checks make a
resumed year cheap.

Exit contract (the once gate): a normal exit means the WHOLE archive
window is covered (every year walked with zero failed dates); anything
less — a failed year, a host block, an interrupt — ``note_exit``s
non-normal so the arranger keeps the job due and the next chain pass
resumes past the done years.

``--archive`` (user-directed 2026-12-17 — the NON-destructive repair,
mirrors ``downloads.bond.chinabond.archive``): walk from the window's
EARLIEST year toward the future and STOP at the first year that already
holds a valid risk CSV (the walk finds already-present data); walked
years re-fetch through the daily cycle's own identity/file checks
(including its stale-empty-marker retry) — nothing is ever unlinked.
Mutually exclusive with ``--force``.

``--force`` purges the window's day files (the temps-backfill repair path
for corrupted/superseded CSVs) and re-walks — destructive by design;
prefer ``--archive``.
"""
from __future__ import annotations


import argparse
import re
from datetime import date, datetime
from pathlib import Path
from typing import List

from downloads._common import (
    MIN_VALID_BYTES,
    DownloadJob,
    is_valid_file,
    load_archive_range,
    resolve_out_dir,
    setup_logger,
    sleep_sec_for,
)
from downloads.options.sse.risk.__main__ import SseOptionsRiskDownload

from _common.non_daily_progress import ChunkPlan, ChunkProgressSync

SERVICE = "downloads.options.sse.risk.archive"

# The window's day-file prefix (CSVs; no-data markers are sub-threshold
# files of the same names).
_FILE_PREFIX = "sse_options_risk"

logger = setup_logger("sse_options_risk_archive")


def _purge_window_files(out_dir: Path, start: date, end: date) -> int:
    """--force repair path: unlink the window's day files (data CSVs and
    no-data markers alike) so the sweep re-fetches them."""
    n = 0
    for f in out_dir.glob(f"{_FILE_PREFIX}_*.csv"):
        m = re.fullmatch(rf"{_FILE_PREFIX}_(\d{{8}})", f.stem)
        if not m:
            continue
        d = datetime.strptime(m.group(1), "%Y%m%d").date()
        if start <= d <= end:
            f.unlink(missing_ok=True)
            n += 1
    return n


def _window_years(start: date, end: date) -> List[int]:
    """The calendar years the window spans (one chunk each)."""
    return list(range(start.year, end.year + 1))


def _year_files_present(out_dir: Path, start: date, end: date) -> bool:
    """The --archive walk's present-data probe: at least one valid risk
    CSV is dated inside [start, end] (0-byte empty markers and missing
    files read as not-present)."""
    for f in out_dir.glob(f"{_FILE_PREFIX}_*.csv"):
        m = re.fullmatch(rf"{_FILE_PREFIX}_(\d{{8}})", f.stem)
        if not m:
            continue
        d = datetime.strptime(m.group(1), "%Y%m%d").date()
        if start <= d <= end and is_valid_file(f, min_bytes=MIN_VALID_BYTES):
            return True
    return False


class SseOptionsRiskArchiveDownload(DownloadJob):
    """DownloadJob for the SSE options risk archive backfill (once tier).

    One ``year`` chunk per calendar year of the archive window; each
    chunk's walk is the daily service's fetch cycle over the year slice
    (its identity/file checks skip present dates, so a resumed year
    re-fetches only what is genuinely missing)."""

    description = ("One-time archive backfill of SSE options risk "
                   "indicators per trade date over the deep-history window "
                   "[range.start, today - recent_years]; the daily "
                   "downloads.options.sse.risk keeps the recent window.")
    component = "sse_options_risk_archive"
    service = SERVICE

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--force", action="store_true",
            help="Purge the window's day files and re-fetch (repair path — "
                 "DESTRUCTIVE; prefer --archive)",
        )
        parser.add_argument(
            "--archive", action="store_true",
            help="Forward-walk repair (user-directed 2026-12-17): from the "
                 "window's earliest year toward the future, walk every year "
                 "that holds no valid risk CSV yet and STOP at the first "
                 "year that does — never a purge. Mutually exclusive with "
                 "--force.",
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
            help="Override output directory root (default: "
                 "temps/sse_options_risk)",
        )
        parser.add_argument(
            "--sleep-sec", type=float, default=None,
            help="Override the inter-request sleep (default: this service's "
                 "external_request_config row — keep unless directed)",
        )

    def apply_args(self) -> None:
        """Pre-registration validation: --archive and --force are mutually
        exclusive (the archive walk never purges; --force is the purge)."""
        args = self.args
        if getattr(args, "archive", False) and getattr(args, "force", False):
            self.parser.error(
                "--archive and --force are mutually exclusive (--archive "
                "never deletes; --force purges). Drop one of them."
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
            str(Path(__file__).resolve()), "sse_options_risk", args.out_root,
        )
        archive_mode = bool(getattr(args, "archive", False))

        if args.force:
            purged = _purge_window_files(out_dir, start, end)
            logger.info(
                "[archive] --force purged %d file(s) in [%s, %s]",
                purged, start, end,
            )

        years = _window_years(start, end)
        progress = ChunkProgressSync(SERVICE, "year")
        if archive_mode:
            # --archive: a FRESH forward walk each time — oldest year first,
            # stop at the first present year; ledger resume is not consulted.
            walk_years = []
            for y in years:
                y_start = max(start, date(y, 1, 1))
                y_end = min(end, date(y, 12, 31))
                if _year_files_present(out_dir, y_start, y_end):
                    logger.info(
                        "[archive] %d already present — walk stops here "
                        "(found already-present data)", y,
                    )
                    break
                walk_years.append(y)
            logger.info(
                "[archive] SSE options risk FORWARD WALK [%s, %s]: %d "
                "year(s) to walk of %d (stop-at-first-present)",
                start, end, len(walk_years), len(years),
            )
            progress.begin(ChunkPlan(
                chunk_kind="year",
                chunks=[str(y) for y in (walk_years or years)],
            ))
        else:
            resume = progress.begin(ChunkPlan(
                chunk_kind="year",
                chunks=[str(y) for y in years],
            ))
            walk_years = sorted(int(k) for k in resume.todo)
            logger.info(
                "[archive] SSE options risk window [%s, %s]: %d year(s), %d to "
                "walk (done years resume-skipped)",
                start, end, len(years), len(walk_years),
            )

        downloader = SseOptionsRiskDownload()
        # Pacing: THIS service's row via sleep_sec (the reused cycle's
        # jitter/timeouts resolve from the daily's row — same host, same
        # anti-bot toggles).
        sleep_sec = (
            args.sleep_sec if args.sleep_sec is not None
            else sleep_sec_for(SERVICE)
        )

        failed_years = 0
        completed = False
        try:
            for y in walk_years:
                y_key = str(y)
                y_start = max(start, date(y, 1, 1))
                y_end = min(end, date(y, 12, 31))
                progress.chunk_started(y_key)
                logger.info(
                    "[archive] walking %d (%s -> %s)", y, y_start, y_end,
                )
                summary = downloader.download_sse_options_risk(
                    out_root=args.out_root,
                    end_date=y_end.isoformat(),
                    start_date=y_start.isoformat(),
                    sleep_sec=sleep_sec,
                )
                year_failed = int(summary.get("failed", 0))
                if year_failed > 0:
                    failed_years += 1
                    progress.chunk_failed(
                        y_key, f"{year_failed} date fetch(es) failed",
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
            "[archive] done SSE options risk archive%s: window [%s, %s] "
            "years=%d walked=%d failed_years=%d completed=%s out=%s",
            " (forward walk)" if archive_mode else "",
            start, end, len(years), len(walk_years), failed_years,
            completed, out_dir,
        )


if __name__ == "__main__":
    SseOptionsRiskArchiveDownload().execute()
