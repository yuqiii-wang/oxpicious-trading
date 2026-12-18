"""One-time archive backfill for the PBoC repo news (公开市场业务交易公告
+ 公开市场买断式逆回购业务公告) — ``downloads.macro.pboc.repo_news.archive``
(``downloads_once`` tier).

    python -m downloads.macro.pboc.repo_news.archive
    python -m downloads.macro.pboc.repo_news.archive --force

The trend/archive split (2026-12-17): the daily
``downloads.macro.pboc.repo_news`` walks ONLY the trend window
``(today - ARCHIVE_RECENT_YEARS, today]`` — the latest missing dates; this
once job owns the deep history ``[range.start, today -
ARCHIVE_RECENT_YEARS]``. The range resolves from the ``static.download_range``
row ``'archive'`` via ``downloads._common.load_archive_range`` (code
fallback: ``DEFAULT_START_DATE`` = 2018-01-01, ``ARCHIVE_RECENT_YEARS`` =
1) — every download archive task follows the same row.

Reuses the daily service's fetch cycle verbatim
(``PbocRepoNewsDownload.download_pboc_repo_news`` — same list-page walk
stopped at the oldest missing date, same per-announcement slug cache and
confirmed-empty-marker semantics, pacing from THIS service's
external_request_config row via the ``service`` identity), so
already-stored dates skip at the announcement cache — the forward walk
from the archive start runs at zero request cost wherever the local temp
files already hold the data, and stops paying for list pages the moment
it reaches present data. The chunk ledger (``monitor.non_daily_progress``)
keeps one ``source`` chunk per category corpus (omo_transaction /
outright_repo) so a failed corpus retries on the next chain pass without
re-walking the done one, and the Monitor board shows live progress.

Exit contract (the once gate): a normal exit means the WHOLE archive
window is covered (every expected business day of both corpora held by a
real announcement or a confirmed empty marker); anything less — a failed
corpus, a host block, an interrupt — ``note_exit``s non-normal so the
arranger keeps the job due and the next chain pass resumes past the done
corpora.

``--force`` re-walks both corpora even where the coverage probe already
holds (the repair for holes the cache hides — the slug cache keeps every
announcement already on disk request-free; nothing is ever deleted).
"""
from __future__ import annotations


import argparse
from datetime import date, datetime
from pathlib import Path
from typing import List, Set

from downloads._common import (
    DownloadJob,
    business_days,
    load_archive_range,
    resolve_out_dir,
    setup_logger,
)
from downloads.macro.pboc.repo_news.__main__ import (
    PbocRepoNewsDownload,
    scan_announcement_cache,
)
from downloads.macro.pboc.repo_news.data_definitions import (
    CATEGORY_CONFIGS,
    CATEGORY_OMO_TRANSACTION,
    CATEGORY_OUTRIGHT_REPO,
)

from _common.non_daily_progress import ChunkPlan, ChunkProgressSync

SERVICE = "downloads.macro.pboc.repo_news.archive"

logger = setup_logger("pboc_repo_news_archive")


class PbocRepoNewsArchiveDownload(DownloadJob):
    """DownloadJob for the PBoC repo-news archive backfill (once tier).

    One ``source`` chunk per category corpus; each chunk's walk is the
    daily service's fetch cycle over the archive window (its missing-dates
    walk skips the dates the local temp files already hold, so a resumed
    pass re-fetches only what is genuinely missing)."""

    description = ("One-time archive backfill of the PBoC repo news (OMO "
                   "transaction + outright repo announcements) over the "
                   "deep-history window [range.start, today - "
                   "recent_years]; the daily downloads.macro.pboc.repo_news "
                   "keeps the trend window.")
    component = "pboc_repo_news_archive"
    service = SERVICE

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--force", action="store_true",
            help="Re-walk both corpora even where the coverage probe already "
                 "holds (repair path; the slug cache keeps cached "
                 "announcements request-free)",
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
            help="Override output directory root (default: temps/pboc_repo_news)",
        )
        parser.add_argument(
            "--sleep-sec", type=float, default=None,
            help="Override the inter-request sleep (default: this service's "
                 "external_request_config row — keep unless directed)",
        )

    def _window_covered(
        self, out_dir: Path, category: str, start: date, end: date,
    ) -> bool:
        """The present-data probe: every expected business day of the
        window is held by a real announcement or an empty marker — a
        FRESH one included. The daily's marker-confirmation clock
        (``EMPTY_MARKER_RETRY_DAYS``) protects the TREND window's recent
        edge, where a "no announcement" answer may just mean the bulletin
        was not published yet when asked; every day of the archive window
        is ≥ ``recent_years`` old, where a clean walk's fresh marker is a
        settled no-data answer (and a failed / host-blocked walk writes
        NO markers, so an uncovered day still fails the probe)."""
        prefix = CATEGORY_CONFIGS[category]["file_prefix"]
        cache = scan_announcement_cache(out_dir, prefix, datetime.now())
        expected: Set[date] = set(business_days(start, end, reverse=False))
        return expected <= (cache.dates | cache.owed_dates)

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
            str(Path(__file__).resolve()), "pboc_repo_news", args.out_root,
        )
        categories: List[str] = [CATEGORY_OMO_TRANSACTION, CATEGORY_OUTRIGHT_REPO]

        progress = ChunkProgressSync(SERVICE, "source")
        resume = progress.begin(ChunkPlan(
            chunk_kind="source",
            chunks=categories,
        ))
        if args.force:
            todo_cats = categories
        else:
            todo_cats = [c for c in categories if c in resume.todo]
        logger.info(
            "[archive] PBoC repo news window [%s, %s]: %d corpus(a), %d to "
            "walk%s",
            start, end, len(categories), len(todo_cats),
            " (--force: coverage probe bypassed)" if args.force else "",
        )

        downloader = PbocRepoNewsDownload()
        failed = 0
        completed = False
        walked = False
        try:
            for cat in todo_cats:
                progress.chunk_started(cat)
                logger.info("[archive] walking corpus %s", cat)
                fetch_kwargs = dict(
                    out_root=args.out_root,
                    start_date=start.isoformat(),
                    end_date=end.isoformat(),
                    categories=[cat],
                    build_csv=False,  # the combined CSV rebuilds once below
                    service=SERVICE,  # the archive's own pacing row
                )
                if args.sleep_sec is not None:
                    fetch_kwargs["sleep_sec"] = args.sleep_sec
                downloader.download_pboc_repo_news(**fetch_kwargs)
                walked = True
                if self._window_covered(out_dir, cat, start, end):
                    progress.chunk_done(cat)
                else:
                    failed += 1
                    progress.chunk_failed(
                        cat, "window not fully covered after the walk "
                             "(failed/blocked days stay owed)",
                    )
            else:
                completed = True
        except KeyboardInterrupt:
            logger.warning("[archive] interrupted by user")
        finally:
            # a failed / interrupted pass keeps its done corpora: the next
            # chain pass resumes past them
            success = completed and failed == 0
            progress.finish(success=success)

        # One combined-CSV rebuild for the whole archive (the per-corpus
        # walks skipped it) — leaves the cycle's CSV consistent.
        if walked:
            try:
                counts = downloader.build_instruments_csv(out_dir)
                logger.info("[archive] combined CSV rebuilt: %s", counts)
            except Exception as e:  # noqa: BLE001 — CSV rebuild never gates the walk
                logger.error("[archive] build_instruments_csv failed: %s", e)

        if not success:
            # a clean process exit that did NOT cover the window must not
            # read normal — it would satisfy the once gate prematurely
            note_exit(
                f"archive window incomplete: failed_corpora={failed}",
                normal=False,
            )
        logger.info(
            "[archive] done PBoC repo news archive: window [%s, %s] "
            "corpora=%d walked=%d failed=%d completed=%s out=%s",
            start, end, len(categories), len(todo_cats), failed, completed,
            out_dir,
        )


if __name__ == "__main__":
    PbocRepoNewsArchiveDownload().execute()
