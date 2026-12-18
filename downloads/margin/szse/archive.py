"""One-time archive backfill for SZSE margin (融资融券) —
``downloads.margin.szse.archive`` (``downloads_once`` tier).

    python -m downloads.margin.szse.archive
    python -m downloads.margin.szse.archive --force

The trend/archive split (2026-12-15): the daily ``downloads.margin.szse``
now walks ONLY the recent window ``(today - ARCHIVE_RECENT_YEARS, today]``
— the latest missing dates; this once job owns the deep history
``[range.start, today - ARCHIVE_RECENT_YEARS]``. The range resolves from
the ``static.download_range`` row ``'archive'`` via
``downloads._common.load_archive_range`` (code fallback:
``DEFAULT_START_DATE`` = 2018-01-01, ``ARCHIVE_RECENT_YEARS`` = 1) — every
download archive task follows the same row.

Reuses the daily service's SZSE walker verbatim
(``run_szse_download`` with the same REPORT_CFGS / params / headers, the
same per-day xlsx+csv cache and empty-marker semantics, pacing from THIS
service's external_request_config row) — already-stored dates skip at the
file check, so the first passes fetch only what the old full-range nightly
walks never covered (2018 → 2019 initially). The chunk ledger
(``monitor.non_daily_progress``) keeps one ``year`` chunk per calendar
year of the window — the walker's loop is the unit of work, so year is
the resume granularity; within a year the walker's own day plan skips
present dates, making a resumed year cheap.

Exit contract (the once gate): a normal exit means the WHOLE archive
window is covered (every year walked with zero failed dates); anything
less — a failed year, an interrupt — ``note_exit``s non-normal so the
arranger keeps the job due and the next chain pass resumes past the done
years.

``--archive`` (user-directed 2026-12-17 — the NON-destructive repair,
mirrors ``downloads.bond.chinabond.archive``): walk from the window's
EARLIEST year toward the future and STOP at the first year whose day
files are already present (every prefix holds a valid file inside the
year); walked years re-fetch through the day plan (stale empty markers
retried by its 10-day rule) — nothing is ever unlinked. Mutually
exclusive with ``--force``.

``--force`` purges the window's day files (the temps-backfill repair path
for corrupted/superseded xlsx/csv) and re-walks — destructive by design;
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
)
from downloads._common.exchanges.szse import run_szse_download
from downloads.margin.szse.__main__ import (
    REPORT_CFGS,
    MARGIN_HEADERS,
    _build_margin_params,
    _margin_log_tag,
)

from _common.non_daily_progress import ChunkPlan, ChunkProgressSync

SERVICE = "downloads.margin.szse.archive"

# The window's day-file prefixes (xlsx + csv pairs; empty markers are
# 0-byte CSVs of the same names).
_FILE_PREFIXES = ("szse_margin_summary", "szse_margin_detail")

logger = setup_logger("szse_margin_archive")


def _purge_window_files(out_dir: Path, start: date, end: date) -> int:
    """--force repair path: unlink the window's day files (xlsx + csv +
    empty markers) so the sweep re-fetches them."""
    n = 0
    for prefix in _FILE_PREFIXES:
        for f in out_dir.glob(f"{prefix}_*"):
            m = re.fullmatch(rf"{prefix}_(\d{{8}})", f.stem)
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
    """The --archive walk's present-data probe: EVERY prefix holds a valid
    day file dated inside [start, end] (0-byte empty markers and missing
    files read as not-present)."""
    for prefix in _FILE_PREFIXES:
        covered = False
        for f in out_dir.glob(f"{prefix}_*.xlsx"):
            m = re.fullmatch(rf"{prefix}_(\d{{8}})", f.stem)
            if not m:
                continue
            d = datetime.strptime(m.group(1), "%Y%m%d").date()
            if start <= d <= end and is_valid_file(
                f, min_bytes=MIN_VALID_BYTES,
            ):
                covered = True
                break
        if not covered:
            return False
    return True


class SzseMarginArchiveDownload(DownloadJob):
    """DownloadJob for the SZSE margin archive backfill (once tier).

    One ``year`` chunk per calendar year of the archive window; each
    chunk's walk is ``run_szse_download`` over the year slice (its own
    day plan skips present dates, so a resumed year re-fetches only what
    is genuinely missing)."""

    description = ("One-time archive backfill of SZSE margin (融资融券) data "
                   "— market-wide summary (tab1) + per-security detail "
                   "(tab2) per trade date over the deep-history window "
                   "[range.start, today - recent_years]; the daily "
                   "downloads.margin.szse keeps the recent window.")
    component = "szse_margin_archive"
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
                 "whose day files are not all present and STOP at the first "
                 "present year — never a purge. Mutually exclusive with "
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
            help="Override output directory root (default: temps/szse_margin)",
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
            str(Path(__file__).resolve()), "szse_margin", args.out_root,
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
                "[archive] SZSE margin FORWARD WALK [%s, %s]: %d year(s) to "
                "walk of %d (stop-at-first-present)", start, end,
                len(walk_years), len(years),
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
                "[archive] SZSE margin window [%s, %s]: %d year(s), %d to walk "
                "(done years resume-skipped)",
                start, end, len(years), len(walk_years),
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
                summary = run_szse_download(
                    caller_file=str(Path(__file__).resolve()),
                    out_dirname="szse_margin",
                    banner_label="margin-archive",
                    security_cfgs=REPORT_CFGS,
                    headers=MARGIN_HEADERS,
                    params_builder=_build_margin_params,
                    log_tag_fn=_margin_log_tag,
                    out_root=args.out_root,
                    end_date=y_end.isoformat(),
                    start_date=y_start.isoformat(),
                    sleep_sec=args.sleep_sec,
                    session=None,
                    service=SERVICE,
                    exchange="SZ",
                    skip_empty_markers=True,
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
            "[archive] done SZSE margin archive%s: window [%s, %s] "
            "years=%d walked=%d failed_years=%d completed=%s out=%s",
            " (forward walk)" if archive_mode else "",
            start, end, len(years), len(walk_years), failed_years,
            completed, out_dir,
        )


if __name__ == "__main__":
    SzseMarginArchiveDownload().execute()
