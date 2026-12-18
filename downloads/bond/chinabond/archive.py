"""One-time archive backfill for the ChinaBond yield curves —
``downloads.bond.chinabond.archive`` (``downloads_once`` tier).

    python -m downloads.bond.chinabond.archive
    python -m downloads.bond.chinabond.archive --archive
    python -m downloads.bond.chinabond.archive --force

The trend/archive split (2026-12-15): the daily
``downloads.bond.chinabond`` now walks ONLY the recent window
``(today - ARCHIVE_RECENT_YEARS, today]`` — the latest missing dates; this
once job owns the deep history ``[range.start, today - recent_years]``.
The range resolves from the ``static.download_range`` row ``'archive'``
via ``downloads._common.load_archive_range`` (code fallback:
``DEFAULT_START_DATE`` = 2018-01-01, ``ARCHIVE_RECENT_YEARS`` = 1) — every
download archive task follows the same row.

Reuses the daily service's fetch cycle verbatim
(``ChinabondDownload.download_chinabond`` in ``mode="year"`` — same
per-curve year files over ``build_year_download_plan``'s DB-first plan
(``stats.debt_calendar``), same xlsx+csv cache and empty-marker
semantics, pacing from THIS service's external_request_config row via
``sleep_sec``), so already-stored years skip at the year plan — the first
passes fetch only what the old full-range nightly walks never covered
(2018 → 2019 initially; a closed year costs ~1 request per curve). The
chunk ledger (``monitor.non_daily_progress``) keeps one ``year`` chunk per
calendar year of the window — the walker's loop is the unit of work, so
year is the resume granularity; within a year the year plan makes a
resumed year cheap.

Exit contract (the once gate): a normal exit means the WHOLE archive
window is covered (every year walked with zero failed requests); anything
less — a failed year, a host block, an interrupt — ``note_exit``s
non-normal so the arranger keeps the job due and the next chain pass
resumes past the done years.

``--archive`` (user-directed 2026-12-17 — the NON-destructive repair; the
Dec-16 ``--force --end-date 2019-12-31`` pass purged the already-fetched
valid 2018/2019 workbooks and the site's wrong-year answers then re-wrote
them as 0-byte markers): walk from the window's EARLIEST year toward the
future, re-fetching every year whose files are not all present on disk
(empty markers re-tried via ``retry_empty`` — never a purge, nothing is
ever unlinked), and STOP at the first year that is already present —
the daily/trend service owns everything after it. Mutually exclusive
with ``--force``; ``--start-date`` / ``--end-date`` still scope the walk.
A walked year that is still not fully present after its pass counts as a
failed year (non-normal exit note) so the gap stays outstanding.

``--mode day`` (user-directed 2026-12-17): the deep-history crawl over
the DAY endpoint — the year export serves ONLY the current year (the
site's own ``downYearBzqxList`` page advertices one link per curve: the
current year; a ``year=2018`` request answers with the 2026 workbook),
while the day endpoint serves historical dates. One ``year`` ledger chunk
per calendar year as before; each walked year fetches every curve ×
every session of the year slice as per-date files
(``chinabond_bzqx_<curve>_<YYYYMMDD>.xlsx``, converted to CSV beside the
year files — the builds' readers normalize both schemas). The walk's
presence probe reads the day files (every curve × every session of the
year a valid file). ~487 sessions × 13 curves ≈ 6.3k paced requests per
2018+2019 — a multi-day grind, resumable at year granularity and
idempotent at date granularity (a done year re-walks only its missing
files).

``--force`` purges the window's year files (the temps-backfill repair
path for corrupted/superseded xlsx/csv) and re-walks — destructive by
design; prefer ``--archive``.
"""
from __future__ import annotations


import argparse
import re
from datetime import date, datetime
from pathlib import Path
from typing import List

from _common._holidays_and_weekdays import business_days
from downloads._common import (
    MIN_VALID_BYTES,
    DownloadJob,
    is_valid_file,
    load_archive_range,
    resolve_out_dir,
    setup_logger,
    sleep_sec_for,
)
from downloads.bond.chinabond.__main__ import (
    YC_CFG_BUILTIN,
    ChinabondDownload,
    _day_filename,
    _year_filename,
)

from _common.non_daily_progress import ChunkPlan, ChunkProgressSync

SERVICE = "downloads.bond.chinabond.archive"

logger = setup_logger("chinabond_archive")

# The day-file stem of one curve: <prefix>_<YYYYMMDD> — parsed against
# every curve prefix (the year files share the prefix family with a
# 4-digit suffix, so the 8-digit group pins the day files).
_DAY_FILE_RE = re.compile(r"^chinabond_bzqx_[a-z0-9_]+_(\d{8})\.xlsx$")


def _purge_window_years(out_dir: Path, start: date, end: date) -> int:
    """--force repair path: unlink the window's per-curve year files
    (xlsx + canonical csv sibling) so the year plan re-fetches them."""
    n = 0
    window_years = range(start.year, end.year + 1)
    for curve_key in YC_CFG_BUILTIN:
        for y in window_years:
            fpath = out_dir / _year_filename(curve_key, y)
            if fpath.exists():
                fpath.unlink(missing_ok=True)
                fpath.with_suffix(".csv").unlink(missing_ok=True)
                n += 1
    return n


def _year_files_present(out_dir: Path, year: int) -> bool:
    """The --archive walk's present-data probe (year mode): EVERY curve's
    year file for *year* is a valid cached workbook (0-byte empty markers
    and missing files read as not-present)."""
    for curve_key in YC_CFG_BUILTIN:
        fpath = out_dir / _year_filename(curve_key, year)
        if not is_valid_file(fpath, min_bytes=MIN_VALID_BYTES):
            return False
    return True


def _year_day_files_present(out_dir: Path, start: date, end: date) -> bool:
    """The --archive walk's present-data probe (``--mode day``): EVERY
    curve holds a valid per-date file for EVERY expected session of the
    window (the holiday calendar's business days)."""
    expected = set(business_days(start, end))
    held: set[date] = set()
    for f in out_dir.glob("chinabond_bzqx_*_*.xlsx"):
        m = _DAY_FILE_RE.match(f.name)
        if not m:
            continue
        try:
            d = datetime.strptime(m.group(1), "%Y%m%d").date()
        except ValueError:
            continue
        if start <= d <= end and is_valid_file(f, min_bytes=MIN_VALID_BYTES):
            held.add(d)
    return expected <= held


def _window_years(start: date, end: date) -> List[int]:
    """The calendar years the window spans (one chunk each)."""
    return list(range(start.year, end.year + 1))


class ChinabondArchiveDownload(DownloadJob):
    """DownloadJob for the ChinaBond yield-curve archive backfill (once
    tier).

    One ``year`` chunk per calendar year of the archive window; each
    chunk's walk is the daily service's fetch cycle over the year slice
    (its year plan skips years the DB already holds, so a resumed year
    re-fetches only what is genuinely missing)."""

    description = ("One-time archive backfill of the ChinaBond yield "
                   "curves (per-curve year xlsx files) over the "
                   "deep-history window [range.start, today - "
                   "recent_years]; the daily downloads.bond.chinabond "
                   "keeps the recent window.")
    component = "chinabond_archive"
    service = SERVICE

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--force", action="store_true",
            help="Purge the window's year files and re-fetch (repair path — "
                 "DESTRUCTIVE; prefer --archive)",
        )
        parser.add_argument(
            "--archive", action="store_true",
            help="Forward-walk repair (user-directed 2026-12-17): from the "
                 "window's earliest year toward the future, re-fetch every "
                 "year not fully present on disk (empty markers re-tried, "
                 "never a purge) and STOP at the first present year. "
                 "Mutually exclusive with --force.",
        )
        parser.add_argument(
            "--mode", choices=("year", "day"), default="year",
            help="The endpoint the walk fetches through: 'year' = the "
                 "per-curve year workbook export (the default; serves the "
                 "current year only), 'day' = the per-date deep-history "
                 "crawl (user-directed 2026-12-17 — the only endpoint that "
                 "serves 2018–2019; ~13 requests per session, a multi-day "
                 "grind). --archive is required for a deep walk either way.",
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
            help="Override output directory root (default: temps/chinabond)",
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
            str(Path(__file__).resolve()), "chinabond", args.out_root,
        )
        archive_mode = bool(getattr(args, "archive", False))
        day_mode = getattr(args, "mode", "year") == "day"

        def _present(y_start: date, y_end: date) -> bool:
            return (
                _year_day_files_present(out_dir, y_start, y_end)
                if day_mode else _year_files_present(out_dir, y_start.year)
            )

        if args.force:
            purged = _purge_window_years(out_dir, start, end)
            logger.info(
                "[archive] --force purged %d year file(s) in [%s, %s]",
                purged, start, end,
            )

        years = _window_years(start, end)
        progress = ChunkProgressSync(SERVICE, "year")
        if archive_mode:
            # --archive: a FRESH forward walk each time — oldest year first,
            # stop at the first present year; ledger resume is not consulted
            # (a done year whose files were later destroyed must re-walk).
            walk_years = []
            for y in years:
                y_start = max(start, date(y, 1, 1))
                y_end = min(end, date(y, 12, 31))
                if _present(y_start, y_end):
                    logger.info(
                        "[archive] %d already present — walk stops here "
                        "(found already-present data)", y,
                    )
                    break
                walk_years.append(y)
            else:
                logger.info(
                    "[archive] no present year in [%s, %s] — walking all",
                    start, end,
                )
            logger.info(
                "[archive] chinabond FORWARD WALK%s [%s, %s]: %d year(s) to "
                "walk of %d (stop-at-first-present)",
                " (day endpoint)" if day_mode else "", start, end,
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
                "[archive] chinabond window [%s, %s]: %d year(s), %d to walk "
                "(done years resume-skipped)",
                start, end, len(years), len(walk_years),
            )

        downloader = ChinabondDownload()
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
                summary = downloader.download_chinabond(
                    out_root=args.out_root,
                    mode="day" if day_mode else "year",
                    start_date=y_start.isoformat(),
                    end_date=y_end.isoformat(),
                    sleep_sec=sleep_sec,
                    retry_empty=archive_mode,
                )
                # bootstrap failures return {"error": ...} instead of stats
                year_failed = int(summary.get("failed", 0)) + (
                    1 if "error" in summary else 0
                )
                if archive_mode and not _present(y_start, y_end):
                    # the walk's own verdict: the year is STILL not fully
                    # present after its pass (wrong-year workbooks, failed
                    # requests) — the gap stays outstanding
                    year_failed += 1
                    logger.warning(
                        "[archive] %d still not fully present after the "
                        "walk (files empty/missing)", y,
                    )
                if year_failed > 0:
                    failed_years += 1
                    progress.chunk_failed(
                        y_key, f"{year_failed} year fetch(es) failed",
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
            "[archive] done chinabond archive%s: window [%s, %s] "
            "years=%d walked=%d failed_years=%d completed=%s out=%s",
            " (forward walk)" if archive_mode else "",
            start, end, len(years), len(walk_years), failed_years,
            completed, out_dir,
        )


if __name__ == "__main__":
    ChinabondArchiveDownload().execute()
