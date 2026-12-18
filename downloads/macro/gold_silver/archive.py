"""One-time archive backfill for the macro daily bars (SGE gold/silver
spot + COMEX/NYMEX main-continuous + Binance-mirror crypto) —
``downloads.macro.gold_silver.archive`` (``downloads_once`` tier).

    python -m downloads.macro.gold_silver.archive
    python -m downloads.macro.gold_silver.archive --force

The trend/archive split (2026-12-15): the daily
``downloads.macro.gold_silver`` keeps the nightly refresh; this once job
owns the deep-history seed for the archive window
``[range.start, today - ARCHIVE_RECENT_YEARS]``. The range resolves from
the ``static.download_range`` row ``'archive'`` via
``downloads._common.load_archive_range`` (code fallback:
``DEFAULT_START_DATE`` = 2018-01-01, ``ARCHIVE_RECENT_YEARS`` = 1) — every
download archive task follows the same row.

Reuses the daily service's per-instrument unit verbatim
(``GoldSilverDownload.download_instrument`` — same endpoints, same
full-history CSV contract the ``builds.macro`` upsert consumes). The
three sources serve the FULL inception-to-date series per request (no
date params), so each instrument's chunk = one fetch + full-file write
that inherently covers the archive window; the seed role is the
completed coverage, not a date-sliced fetch. The chunk ledger
(``monitor.non_daily_progress``) keeps one ``instrument`` chunk per
series so a failed instrument retries on the next chain pass without
re-fetching the done ones, and the Monitor board shows live progress.

Exit contract (the once gate): a normal exit means every instrument's
file was written (zero failures); anything less — a failed instrument,
an interrupt — ``note_exit``s non-normal so the arranger keeps the job
due and the next chain pass resumes past the done instruments.

``--force`` re-fetches every instrument (the temps-backfill repair path
for corrupted/superseded CSVs — the full-history write overwrites in
place).
"""
from __future__ import annotations


import argparse
from typing import Dict, List

from downloads._common import (
    DownloadJob,
    build_default_session,
    load_archive_range,
    resolve_out_dir,
    setup_logger,
)
from downloads.macro.gold_silver.__main__ import (
    BINANCE_SYMBOLS,
    SGE_INSTRUMENTS,
    SINA_SYMBOLS,
    GoldSilverDownload,
)
from downloads.macro.gold_silver._endpoints import GoldSilverEndpoints

from _common.non_daily_progress import ChunkPlan, ChunkProgressSync

SERVICE = "downloads.macro.gold_silver.archive"

logger = setup_logger("macro_gold_silver_archive")


class GoldSilverArchiveDownload(DownloadJob):
    """DownloadJob for the macro daily-bars archive backfill (once tier).

    One ``instrument`` chunk per series (sge_au99.99 … binance_eth); each
    chunk = the daily service's per-instrument fetch + full-history CSV
    write."""

    description = ("One-time archive backfill of the macro daily bars "
                   "(SGE Au99.99/Ag99.99 + COMEX/NYMEX GC/SI/NG/CL + "
                   "Binance BTC/ETH — full-history CSV per instrument "
                   "over the deep-history window [range.start, today - "
                   "recent_years]); the daily downloads.macro.gold_silver "
                   "keeps the nightly refresh.")
    component = "macro_gold_silver_archive"
    service = SERVICE

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--force", action="store_true",
            help="Re-fetch every instrument (repair path; the full-history "
                 "write overwrites in place)",
        )
        parser.add_argument(
            "--out-root", type=str, default=None,
            help="Override output directory root (default: temps/gold_silver)",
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
        out_dir = resolve_out_dir("", "gold_silver", args.out_root)

        jobs: List[Dict[str, str]] = [dict(job) for job in SGE_INSTRUMENTS] \
            + [dict(job) for job in SINA_SYMBOLS] \
            + [dict(job) for job in BINANCE_SYMBOLS]
        jobs_by_stem = {job["csv_stem"]: job for job in jobs}

        # The archive's pacing resolves from THIS service's row (the daily
        # passes its own SERVICE into endpoints.build_proxy; the archive
        # builds its proxy the same way with its identity).
        endpoints = GoldSilverEndpoints()
        session = build_default_session()
        proxy = endpoints.build_proxy(SERVICE, args.sleep_sec)

        progress = ChunkProgressSync(SERVICE, "instrument")
        resume = progress.begin(ChunkPlan(
            chunk_kind="instrument",
            chunks=sorted(jobs_by_stem),
        ))
        todo_stems = sorted(resume.todo)
        logger.info(
            "[archive] gold_silver window [%s, %s]: %d instrument(s), %d to "
            "walk (done instruments resume-skipped)",
            rng.start, rng.end(), len(jobs_by_stem), len(todo_stems),
        )

        downloader = GoldSilverDownload()
        failed = 0
        completed = False
        try:
            for stem in todo_stems:
                progress.chunk_started(stem)
                out_path = downloader.download_instrument(
                    jobs_by_stem[stem], out_dir, session, endpoints, proxy,
                )
                if out_path is None:
                    failed += 1
                    progress.chunk_failed(stem, "no rows parsed")
                else:
                    progress.chunk_done(stem)
            else:
                completed = True
        except KeyboardInterrupt:
            logger.warning("[archive] interrupted by user")
        finally:
            # a failed / interrupted pass keeps its done instruments: the
            # next chain pass resumes past them
            success = completed and failed == 0
            progress.finish(success=success)

        if not success:
            # a clean process exit that did NOT cover the window must not
            # read normal — it would satisfy the once gate prematurely
            note_exit(
                f"archive window incomplete: failed={failed}",
                normal=False,
            )
        logger.info(
            "[archive] done gold_silver archive: window [%s, %s] "
            "instruments=%d failed=%d completed=%s out=%s",
            rng.start, rng.end(), len(jobs_by_stem), failed, completed,
            out_dir,
        )


if __name__ == "__main__":
    GoldSilverArchiveDownload().execute()
