"""One-time archive backfill for the US equity index daily bars (SPX /
IXIC / DJI) — ``downloads.macro.us_index.archive`` (``downloads_once``
tier).

    python -m downloads.macro.us_index.archive
    python -m downloads.macro.us_index.archive --force

The trend/archive split (2026-12-17): the daily
``downloads.macro.us_index`` keeps the TREND half (the incremental
tencent_daily → sina_quote → sina_tail tail merge); this once job owns
the deep-history seed ``[range.start, today - ARCHIVE_RECENT_YEARS]``.
The range resolves from the ``static.download_range`` row ``'archive'``
via ``downloads._common.load_archive_range`` (code fallback:
``DEFAULT_START_DATE`` = 2018-01-01, ``ARCHIVE_RECENT_YEARS`` = 1) —
every download archive task follows the same row (the former hardcoded
2020+ seed is gone; a file seeded under the old range no longer covers
the window's start and re-seeds).

Reuses the archive sources of ``_endpoints`` verbatim (``sina → tencent
→ eastmoney`` full-history failover, same canonical CSV schema into
``temps/us_index/<source>_<code>.csv`` for ``builds.us_macro``), paced
from THIS service's external_request_config row. The present-data probe
reads the local temp files: an instrument whose archive CSV already
spans the window (first bar ≤ start, last bar ≥ end, sane row floor)
counts as present — the walk stops for it at zero requests ("check from
the archive start time until meeting present data"); the sources serve
the full start-to-today series per request, so a re-seed inherently
covers the window. The chunk ledger (``monitor.non_daily_progress``)
keeps one ``instrument`` chunk per index so a failed index retries on
the next chain pass without re-fetching the done ones, and the Monitor
board shows live progress.

Exit contract (the once gate): a normal exit means every instrument's
archive file covers the window (or was written this pass); anything less
— a failed index, an interrupt — ``note_exit``s non-normal so the
arranger keeps the job due and the next chain pass resumes past the done
instruments.

``--force`` re-fetches every instrument (the temps-backfill repair path
for corrupted/superseded CSVs — the full-history write overwrites in
place).
"""
from __future__ import annotations


import argparse
import csv
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, List

import pandas as pd

from downloads._common import (
    DownloadJob,
    build_default_session,
    load_archive_range,
    resolve_out_dir,
    setup_logger,
)
from downloads.macro.us_index.__main__ import (
    CSV_ENCODING,
    UsIndexKlinesDownload,
)
from downloads.macro.us_index._endpoints import (
    CSV_COLUMNS,
    DEFAULT_SOURCES,
    INDEX_CODES,
    UsIndexEndpoints,
)

from _common.non_daily_progress import ChunkPlan, ChunkProgressSync

SERVICE = "downloads.macro.us_index.archive"

# File-sanity floor under the span probe: a CSV spanning [2018, today-1y]
# holds ~2,000 trading rows; fewer means a truncated write even when the
# span happens to read wide.
MIN_ARCHIVE_ROWS = 1500

logger = setup_logger("macro_us_index_archive")


class UsIndexArchiveDownload(DownloadJob):
    """DownloadJob for the US equity index archive backfill (once tier).

    One ``instrument`` chunk per index (SPX / IXIC / DJI); each chunk =
    the present-data probe over the local archive CSVs (span check) or a
    full-history fetch + write through the sina → tencent → eastmoney
    failover chain."""

    description = ("One-time archive backfill of the US equity index "
                   "daily bars (SPX / IXIC / DJI via sina → tencent → "
                   "eastmoney) over the deep-history window [range.start, "
                   "today - recent_years]; the daily downloads.macro.us_index "
                   "keeps the trend tail.")
    component = "macro_us_index_archive"
    service = SERVICE

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--force", action="store_true",
            help="Re-download every instrument's archive (repair path; the "
                 "full-history write overwrites in place)",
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
            help="Override output directory root (default: temps/us_index)",
        )
        parser.add_argument(
            "--sleep-sec", type=float, default=None,
            help="Override the inter-request sleep (default: this service's "
                 "external_request_config row — keep unless directed)",
        )
        parser.add_argument(
            "--source", type=str, default=None,
            choices=sorted(src.name for src in DEFAULT_SOURCES),
            help="Pin a single archive source instead of the failover chain",
        )

    def _archive_rows(self, out_dir: Path, code: str) -> List[Dict[str, str]]:
        """The first archive-source CSV holding *code* (sina → tencent →
        eastmoney file priority), read as canonical rows."""
        for src in DEFAULT_SOURCES:
            path = out_dir / f"{src.csv_stem(code)}.csv"
            if not path.exists():
                continue
            try:
                with open(path, "r", encoding=CSV_ENCODING, newline="") as fh:
                    rows = [
                        {c: (rec.get(c) or "") for c in CSV_COLUMNS}
                        for rec in csv.DictReader(fh)
                    ]
            except (OSError, csv.Error):
                continue
            if rows:
                return rows
        return []

    def _window_covered(
        self, out_dir: Path, code: str, start: date, end: date,
    ) -> bool:
        """The present-data probe: an archive CSV whose bar span already
        covers the window above the row floor — walking stops for the
        instrument at zero requests. Bars exist only on sessions, so a
        window edge landing on a weekend / holiday shifts the file's edge
        bar a few days inside — a 10-day calendar tolerance covers every
        holiday stretch on both edges."""
        rows = self._archive_rows(out_dir, code)
        if len(rows) < MIN_ARCHIVE_ROWS:
            return False
        first, last = rows[0]["date"], rows[-1]["date"]
        try:
            return (date.fromisoformat(first) <= start + timedelta(days=10)
                    and date.fromisoformat(last) >= end - timedelta(days=10))
        except ValueError:
            return False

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
        out_dir = resolve_out_dir("", "us_index", args.out_root)

        # The archive's pacing resolves from THIS service's row (the daily
        # passes its own SERVICE into endpoints.build_proxy; the archive
        # builds its proxy the same way with its identity — the source
        # fetches read the row's urls the same way).
        endpoints = UsIndexEndpoints()
        session = build_default_session()
        proxy = endpoints.build_proxy(SERVICE, args.sleep_sec)
        sources = endpoints.resolve_sources(args.source)

        progress = ChunkProgressSync(SERVICE, "instrument")
        resume = progress.begin(ChunkPlan(
            chunk_kind="instrument",
            chunks=list(INDEX_CODES),
        ))
        todo_codes = (
            list(INDEX_CODES) if args.force
            else [c for c in INDEX_CODES if c in resume.todo]
        )
        logger.info(
            "[archive] US equity index window [%s, %s]: %d instrument(s), "
            "%d to walk%s",
            start, end, len(INDEX_CODES), len(todo_codes),
            " (--force: present-data probe bypassed)" if args.force else "",
        )

        failed = 0
        completed = False
        try:
            for code in todo_codes:
                progress.chunk_started(code)
                if not args.force and self._window_covered(out_dir, code, start, end):
                    logger.info(
                        "[archive] %s archive already covers the window — "
                        "present data, skipping", code,
                    )
                    progress.chunk_done(code)
                    continue
                candidates = UsIndexKlinesDownload._ordered_candidates(
                    sources, set(),
                )
                saved = False
                for idx, src in enumerate(candidates):
                    try:
                        rows = src.fetch(
                            session, proxy, code, start.year, SERVICE,
                            logger=logger,
                        )
                    except Exception as exc:
                        logger.warning(
                            "[archive %s] source '%s' raised %s: %s",
                            code, src.name, type(exc).__name__, exc,
                        )
                        rows = []
                    if rows:
                        out_path = out_dir / f"{src.csv_stem(code)}.csv"
                        frame = pd.DataFrame(rows, columns=CSV_COLUMNS)
                        frame.to_csv(out_path, index=False, encoding=CSV_ENCODING)
                        logger.info(
                            "[archive %s] wrote %s via '%s' (%d rows: %s → %s)",
                            code, out_path.name, src.name, len(rows),
                            rows[0]["date"], rows[-1]["date"],
                        )
                        saved = True
                        break
                    if idx + 1 < len(candidates):
                        logger.warning(
                            "[archive %s] source '%s' failed — switching to "
                            "fallback '%s'",
                            code, src.name, candidates[idx + 1].name,
                        )
                if saved and (args.force or self._window_covered(out_dir, code, start, end)):
                    progress.chunk_done(code)
                else:
                    failed += 1
                    progress.chunk_failed(
                        code, "archive fetch failed / window not covered",
                    )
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
                f"archive window incomplete: failed_instruments={failed}",
                normal=False,
            )
        logger.info(
            "[archive] done US equity index archive: window [%s, %s] "
            "instruments=%d walked=%d failed=%d completed=%s out=%s",
            start, end, len(INDEX_CODES), len(todo_codes), failed, completed,
            out_dir,
        )


if __name__ == "__main__":
    UsIndexArchiveDownload().execute()
