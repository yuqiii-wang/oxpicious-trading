"""One-time archive backfill for SHIBOR / LPR / repo fixings —
``downloads.bond.shibor.archive`` (``downloads_once`` tier).

    python -m downloads.bond.shibor.archive
    python -m downloads.bond.shibor.archive --archive
    python -m downloads.bond.shibor.archive --force

The trend/archive split (2026-12-15): the daily ``downloads.bond.shibor``
now walks ONLY the recent window ``(today - ARCHIVE_RECENT_YEARS, today]``
— the latest missing dates; this once job owns the deep history
``[range.start, today - ARCHIVE_RECENT_YEARS]``. The range resolves from
the ``static.download_range`` row ``'archive'`` via
``downloads._common.load_archive_range`` (code fallback:
``DEFAULT_START_DATE`` = 2018-01-01, ``ARCHIVE_RECENT_YEARS`` = 1) — every
download archive task follows the same row.

Reuses the daily service's fetch cycle verbatim
(``ShiborDownload.download_shibor`` — same content-gated year chunks
(``ChunkCoverage`` over the debt family calendar), same xlsx+csv cache and
empty-marker semantics, pacing from THIS service's external_request_config
row via ``sleep_sec``), so already-stored chunks skip at the content gate —
the first passes fetch only what the old full-range nightly walks never
covered (2018 → 2019 initially; a closed year costs ~1 request per data
type). The chunk ledger (``monitor.non_daily_progress``) keeps one ``year``
chunk per calendar year of the window — the walker's loop is the unit of
work, so year is the resume granularity; within a year the content gate
makes a resumed year cheap.

Exit contract (the once gate): a normal exit means the WHOLE archive
window is covered (every year walked with zero failed requests); anything
less — a failed year, a host block, an interrupt — ``note_exit``s
non-normal so the arranger keeps the job due and the next chain pass
resumes past the done years.

``--archive`` (user-directed 2026-12-17 — the NON-destructive repair,
mirrors ``downloads.bond.chinabond.archive``): walk from the window's
EARLIEST year toward the future and STOP at the first year whose chunk
files are already present (every data type holds a valid chunk intersecting
the year); walked years re-fetch through the content gate — stale/empty
chunks holding owed dates are refreshed over the same file names, and
nothing is ever unlinked. Mutually exclusive with ``--force``.

``--force`` purges the window's chunk files (the temps-backfill repair
path for corrupted/superseded xlsx/csv) and re-walks — destructive by
design; prefer ``--archive``.
"""
from __future__ import annotations


import argparse
import re
from datetime import date, datetime
from pathlib import Path
from typing import List, Optional, Tuple

from downloads._common import (
    MIN_VALID_BYTES,
    DownloadJob,
    is_valid_file,
    load_archive_range,
    resolve_out_dir,
    setup_logger,
    sleep_sec_for,
)
from downloads.bond.shibor.__main__ import DATA_TYPES, ShiborDownload

from _common.non_daily_progress import ChunkPlan, ChunkProgressSync

SERVICE = "downloads.bond.shibor.archive"

logger = setup_logger("shibor_archive")


def _purge_window_chunks(out_dir: Path, start: date, end: date) -> int:
    """--force repair path: unlink the window's chunk files (a chunk is
    purged when its stored [start, end] range INTERSECTS the archive
    window — the content gate then re-fetches exactly what it owes)."""
    n = 0
    for cfg in DATA_TYPES.values():
        prefix = cfg["prefix"]
        for f in out_dir.glob(f"{prefix}_*.xlsx"):
            m = re.fullmatch(rf"{prefix}_(\d{{8}})_(\d{{8}})", f.stem)
            if not m:
                continue
            cs = datetime.strptime(m.group(1), "%Y%m%d").date()
            ce = datetime.strptime(m.group(2), "%Y%m%d").date()
            if cs <= end and ce >= start:  # ranges intersect
                f.unlink(missing_ok=True)
                f.with_suffix(".csv").unlink(missing_ok=True)
                n += 1
    return n


def _chunk_files_covering(
    out_dir: Path, start: date, end: date,
) -> Tuple[bool, Optional[str]]:
    """The --archive walk's present-data probe: EVERY data type holds a
    valid chunk file whose stored range intersects [start, end]. Returns
    (all_present, first_missing_prefix)."""
    for key, cfg in DATA_TYPES.items():
        prefix = cfg["prefix"]
        covered = False
        for f in out_dir.glob(f"{prefix}_*.xlsx"):
            m = re.fullmatch(rf"{prefix}_(\d{{8}})_(\d{{8}})", f.stem)
            if not m:
                continue
            cs = datetime.strptime(m.group(1), "%Y%m%d").date()
            ce = datetime.strptime(m.group(2), "%Y%m%d").date()
            if cs <= end and ce >= start and is_valid_file(
                f, min_bytes=MIN_VALID_BYTES,
            ):
                covered = True
                break
        if not covered:
            return False, key
    return True, None


def _window_years(start: date, end: date) -> List[int]:
    """The calendar years the window spans (one chunk each)."""
    return list(range(start.year, end.year + 1))


class ShiborArchiveDownload(DownloadJob):
    """DownloadJob for the SHIBOR/LPR archive backfill (once tier).

    One ``year`` chunk per calendar year of the archive window; each
    chunk's walk is the daily service's fetch cycle over the year slice
    (its content gate skips chunks that owe nothing, so a resumed year
    re-fetches only what is genuinely missing)."""

    description = ("One-time archive backfill of SHIBOR / LPR / repo "
                   "fixings (shibor_his / shibor_pri_his / shibor_mn / "
                   "lpr_his xlsx chunks) over the deep-history window "
                   "[range.start, today - recent_years]; the daily "
                   "downloads.bond.shibor keeps the recent window.")
    component = "shibor_archive"
    service = SERVICE

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--force", action="store_true",
            help="Purge the window's chunk files and re-fetch (repair path — "
                 "DESTRUCTIVE; prefer --archive)",
        )
        parser.add_argument(
            "--archive", action="store_true",
            help="Forward-walk repair (user-directed 2026-12-17): from the "
                 "window's earliest year toward the future, walk every year "
                 "whose chunk files are not all present and STOP at the "
                 "first present year — never a purge. Mutually exclusive "
                 "with --force.",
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
            help="Override output directory root (default: temps/shibor)",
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
            str(Path(__file__).resolve()), "shibor", args.out_root,
        )
        archive_mode = bool(getattr(args, "archive", False))

        if args.force:
            purged = _purge_window_chunks(out_dir, start, end)
            logger.info(
                "[archive] --force purged %d chunk file(s) in [%s, %s]",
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
                present, missing = _chunk_files_covering(
                    out_dir, y_start, y_end,
                )
                if present:
                    logger.info(
                        "[archive] %d already present — walk stops here "
                        "(found already-present data)", y,
                    )
                    break
                logger.info(
                    "[archive] %d not fully present (%s has no covering "
                    "chunk) — queued", y, missing,
                )
                walk_years.append(y)
            logger.info(
                "[archive] SHIBOR FORWARD WALK [%s, %s]: %d year(s) to walk "
                "of %d (stop-at-first-present)", start, end,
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
                "[archive] SHIBOR window [%s, %s]: %d year(s), %d to walk "
                "(done years resume-skipped)",
                start, end, len(years), len(walk_years),
            )

        downloader = ShiborDownload()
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
                summary = downloader.download_shibor(
                    out_root=args.out_root,
                    start_date=y_start.isoformat(),
                    end_date=y_end.isoformat(),
                    sleep_sec=sleep_sec,
                )
                year_failed = int(summary.get("failed", 0))
                if year_failed > 0:
                    failed_years += 1
                    progress.chunk_failed(
                        y_key, f"{year_failed} chunk fetch(es) failed",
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
            "[archive] done SHIBOR archive%s: window [%s, %s] years=%d "
            "walked=%d failed_years=%d completed=%s out=%s",
            " (forward walk)" if archive_mode else "",
            start, end, len(years), len(walk_years), failed_years,
            completed, out_dir,
        )


if __name__ == "__main__":
    ShiborArchiveDownload().execute()
