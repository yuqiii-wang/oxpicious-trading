"""One-time archive backfill for the CSIndex index daily bars —
``downloads.index.csindex.price.archive`` (``downloads_once`` tier).

    python -m downloads.index.csindex.price.archive
    python -m downloads.index.csindex.price.archive --force

The trend/archive split (2026-12-15): the daily
``downloads.index.csindex.price`` now sweeps ONLY the recent window (the
1m incremental update — the latest missing dates; its from2020 seed step
moved here); this once job owns the deep history
``[range.start, today - ARCHIVE_RECENT_YEARS]``. The range resolves from
the ``static.download_range`` row ``'archive'`` via
``downloads._common.load_archive_range`` (code fallback:
``DEFAULT_START_DATE`` = 2018-01-01, ``ARCHIVE_RECENT_YEARS`` = 1) — every
download archive task follows the same row.

Per code: one ranged export over the whole archive window into the
LEGACY deep-export name ``{code}_from2020.xlsx`` — every history merge
(the archive's own and the weekly PE service's) reads that file, so the
deep rows survive every later merge. The cached-skip is a CONTENT check
(the converted CSV's earliest row must reach the window start + slack),
not a file-mtime one — the 2020→2018 horizon move re-exports files that
predate it, and a late-launch index simply re-exports once (its ledger
chunk then marks it done). ``CsindexQuoteHistory.build_history_csv``
folds the deep export (plus the 1m export and the code's existing PE
cache records — no PE fetch here, the weekly PE service owns that
series) into ``{code}_history.csv`` — the file ``builds.index.daily``
reads. The same universe/routing rules as the daily sweep apply (DUMMY_*
placeholders, importance order, SZSE-owned routing, CSINDEX_SKIP_CODES
exclusions).

The chunk ledger (``monitor.non_daily_progress``) keeps one ``code`` chunk
per index — the multi-day grind (anti-bot pacing, ~500 codes) resumes
across chain passes with done codes never re-fetched, and the Monitor
board shows live per-code progress.

Exit contract (the once gate): a normal exit means the WHOLE archive
window is covered (every code exported/merged with zero failures);
anything less — a failed code, a host block, an interrupt — ``note_exit``s
non-normal so the arranger keeps the job due and the next chain pass
resumes past the done codes.

``--force`` purges the walked codes' deep exports (the temps-backfill
repair path) and re-exports.
"""
from __future__ import annotations


import argparse
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import List, Optional

from _common.importance import (
    exchange_map_or_empty,
    order_codes_or_sorted,
    szse_downloader_codes,
)

from downloads._common import (
    AntiBotProxy,
    DownloadJob,
    antibot_config_for,
    load_archive_range,
    load_classification_index_names,
    resolve_out_dir,
    sleep_sec_for,
)
from downloads.index.csindex.price._config import (
    CSINDEX_BASE,
    CSINDEX_SKIP_CODES,
    build_session,
    logger,
)
from downloads.index.csindex.price._export import CsindexQuoteExport
from downloads.index.csindex.price._history import (
    CsindexQuoteHistory,
)
from downloads.index.csindex.price._pe import load_pe_cache

from _common.non_daily_progress import ChunkPlan, ChunkProgressSync

SERVICE = "downloads.index.csindex.price.archive"

# The deep-export coverage slack: a converted CSV whose earliest row sits
# within this many days of the window start counts as covering it (a
# late-launch index's first row is its launch date, not a missing backfill;
# its ledger chunk marks it done after the one redundant re-export).
_COVER_SLACK_DAYS = 31

_DATE_PATTERNS = ("%Y-%m-%d", "%Y%m%d", "%Y/%m/%d")


def _csv_earliest_date(csv_file) -> Optional[date]:
    """The earliest row date of a converted export CSV (its head's first
    data row — CSIndex exports are chronological), or None when
    unreadable/unparseable. Accepts the wire date formats the exports and
    the converter produce (ISO / compact / slashed)."""
    try:
        with open(csv_file, "r", encoding="utf-8-sig") as fh:
            header = fh.readline()
            if not header:
                return None
            for line in fh:
                cells = line.split(",")
                raw = cells[0].strip().strip('"')
                if not raw:
                    continue
                for fmt in _DATE_PATTERNS:
                    try:
                        return datetime.strptime(raw, fmt).date()
                    except ValueError:
                        continue
                return None  # first data row unparseable — don't trust the rest
    except OSError:
        return None
    return None


def _deep_export_covers(out_dir, code: str, start: date) -> bool:
    """True when the code's deep export already reaches the archive window
    start (within the slack): the converted CSV's earliest row date."""
    csv_file = out_dir / f"{code}_from2020.csv"
    earliest = _csv_earliest_date(csv_file)
    if earliest is None:
        return False
    return earliest <= start + timedelta(days=_COVER_SLACK_DAYS)


class CsindexPriceArchiveDownload(DownloadJob):
    """DownloadJob for the CSIndex price archive backfill (once tier).

    One ``code`` chunk per CSI index; each chunk = one ranged export over
    the archive window + the history-CSV merge that lands it where the
    build reads."""

    description = ("One-time archive backfill of CSIndex index daily bars "
                   "— one ranged export per code over the deep-history "
                   "window [range.start, today - recent_years], merged "
                   "into {code}_history.csv; the daily "
                   "downloads.index.csindex.price keeps the recent window.")
    component = "csindex_price_archive"
    service = SERVICE

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--force", action="store_true",
            help="Purge the window's archive exports and re-fetch (repair "
                 "path)",
        )
        parser.add_argument(
            "--codes", type=str, action="append", default=None,
            help="Process only these codes (repeatable). Default: the "
                 "daily sweep's routed universe.",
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
            help="Override output directory root (default: temps/csindex)",
        )
        parser.add_argument(
            "--sleep-sec", type=float, default=None,
            help="Override the inter-request sleep (default: this service's "
                 "external_request_config row — keep unless directed)",
        )

    def _universe(self, codes: Optional[List[str]]) -> List[str]:
        """The archive sweep's universe — the daily sweep's routing rules
        verbatim (DUMMY_ placeholders, importance order, SZSE-owned
        routing, CSINDEX_SKIP_CODES exclusions)."""
        if codes:
            return list(codes)
        index_codes = list(load_classification_index_names().keys())
        _dummy = [c for c in index_codes if c.startswith("DUMMY_")]
        if _dummy:
            logger.info(
                "[archive] Skipping %d DUMMY_* placeholder codes "
                "(not real CSI indices)", len(_dummy),
            )
            index_codes = [c for c in index_codes if not c.startswith("DUMMY_")]
        index_codes = order_codes_or_sorted(index_codes)
        _szse_owned = set(szse_downloader_codes(exchange_map_or_empty()))
        _skip = _szse_owned | set(CSINDEX_SKIP_CODES)
        if _szse_owned:
            logger.info(
                "[archive] Exchange routing: %d codes owned by the SZSE "
                "downloader (skipped here)", len(_szse_owned),
            )
        return [c for c in index_codes if c not in _skip]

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
            str(Path(__file__).resolve()), "csindex", args.out_root,
        )
        sleep_sec = (
            args.sleep_sec if args.sleep_sec is not None
            else sleep_sec_for(SERVICE, "export")
        )
        proxy = AntiBotProxy(
            replace(antibot_config_for(SERVICE, "export"),
                    base_sleep_sec=sleep_sec),
            audit_service=SERVICE,
        )
        session = build_session()

        codes = self._universe(
            args.codes if args.codes else None,
        )
        _index_names = load_classification_index_names()

        if args.force:
            purged = 0
            for code in codes:
                for suffix in ("xlsx", "csv"):
                    f = out_dir / f"{code}_from2020.{suffix}"
                    if f.exists():
                        f.unlink(missing_ok=True)
                        purged += 1
            logger.info(
                "[archive] --force purged %d deep-export file(s) for %d "
                "code(s)", purged, len(codes),
            )

        progress = ChunkProgressSync(SERVICE, "code")
        resume = progress.begin(ChunkPlan(
            chunk_kind="code",
            chunks=sorted(codes),
        ))
        todo_codes = sorted(resume.todo)
        logger.info(
            "[archive] CSIndex price window [%s, %s]: %d code(s), %d to "
            "walk (done codes resume-skipped)",
            start, end, len(codes), len(todo_codes),
        )

        export = CsindexQuoteExport()
        history = CsindexQuoteHistory()

        failed = 0
        completed = False
        try:
            for code in todo_codes:
                key = code
                if proxy.is_blocked(CSINDEX_BASE):
                    logger.warning(
                        "[archive] csindex.com.cn blocked, stopping at %s",
                        code,
                    )
                    progress.chunk_failed(key, "host blocked")
                    break
                progress.chunk_started(key)
                name = _index_names.get(code, code)
                deep_xlsx = out_dir / f"{code}_from2020.xlsx"
                try:
                    if not _deep_export_covers(out_dir, code, start):
                        # One ranged export over the whole archive window,
                        # into the LEGACY deep-export name every history
                        # merge reads (the archive's own below and the
                        # weekly PE service's).
                        ok = export.download_export_excel(
                            session, code, start, end, deep_xlsx, proxy,
                        )
                        if not ok:
                            raise RuntimeError("export download failed")
                    # Fold the deep export (+ the 1m export and the code's
                    # existing PE cache records — no PE fetch here, the
                    # weekly PE service owns that series) into the history
                    # CSV the build reads.
                    pe_records = load_pe_cache(
                        out_dir / f"{code}_pe.json") or []
                    history_file = history.build_history_csv(
                        code, name, out_dir, pe_records,
                    )
                    if history_file is None:
                        raise RuntimeError("history merge produced nothing")
                    progress.chunk_done(key)
                except Exception as exc:  # noqa: BLE001 — one code fails, the walk continues
                    failed += 1
                    progress.chunk_failed(key, f"{type(exc).__name__}: {exc}")
                    logger.warning("[archive] %s failed: %s", code, exc)
            else:
                completed = True
        except KeyboardInterrupt:
            logger.warning("[archive] interrupted by user")
        finally:
            # a failed / interrupted pass keeps its done codes: the next
            # chain pass resumes past them
            success = completed and failed == 0
            progress.finish(success=success)

        if not success:
            # a clean process exit that did NOT cover the window must not
            # read normal — it would satisfy the once gate prematurely
            note_exit(
                f"archive window incomplete: failed={failed}"
                + (" host blocked" if not completed and failed == 0 else ""),
                normal=False,
            )
        logger.info(
            "[archive] done CSIndex price archive: window [%s, %s] "
            "codes=%d failed=%d completed=%s out=%s",
            start, end, len(codes), failed, completed, out_dir,
        )


if __name__ == "__main__":
    CsindexPriceArchiveDownload().execute()
