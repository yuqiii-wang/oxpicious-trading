"""Download the US equity index daily bars (SPX / IXIC / DJI) — the TREND
half: the lightweight 1-day / recent-tail incremental fetch with automatic
multi-source failover. The deep-history archive
``[range.start, today - recent_years]`` (the ``static.download_range``
'archive' row, currently 2018-01-01) is the once main's
(``downloads.macro.us_index.archive``, ``downloads_once`` tier) — the
trend/archive split (2026-12-17) moved the former embedded ``--full``
mode there.

Daily incremental source chain (distinct from the archive sources):
  1. ``tencent_daily`` (primary)  — Tencent 10-day settled tail (~1.8 KB)
     → cumulative merge into ``temps/us_index/tencent_daily_<code>.csv``
  2. ``sina_quote`` (fallback #1) — Sina 1-day batch quote (1 GET, 800 B)
     → cumulative merge into ``temps/us_index/sina_daily_<code>.csv``
  3. ``sina_tail`` (fallback #2)  — last N bars of Sina daily kline
     → cumulative merge into ``temps/us_index/sina_daily_<code>.csv``

Usage:
  python -m downloads.macro.us_index
  python -m downloads.macro.us_index --source sina_quote --sleep-sec 2
"""
from __future__ import annotations

import argparse
from typing import Dict, List, Optional, Set

from downloads._common import (
    DownloadJob,
    RunStats,
    build_default_session,
    resolve_out_dir,
    setup_logger,
)
from downloads.macro.us_index._endpoints import (
    CSV_COLUMNS,
    DAILY_SOURCE_NAMES,
    DEFAULT_DAILY_DAYS,
    DEFAULT_START_YEAR,
    INDEX_CODES,
    UsIndexEndpoints,
    UsIndexSource,
    merge_rows_into_csv,
)

logger = setup_logger("macro_us_index")

SERVICE = "downloads.macro.us_index"

CSV_ENCODING = "utf-8-sig"


class UsIndexKlinesDownload(DownloadJob):
    """DownloadJob for the US equity index daily incremental fetch (the
    TREND half — automatic multi-source failover over the daily tail
    sources; the archive mode lives in ``downloads.macro.us_index.archive``)."""

    description = ("Download US equity index daily bars (trend half: "
                   "incremental tencent_daily → sina_quote → sina_tail; "
                   "the deep-history archive is downloads.macro.us_index.archive).")
    component = "macro_us_index"
    service = SERVICE

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--out-root", type=str, default=None,
                            help="Alternative output root directory")
        parser.add_argument("--sleep-sec", type=float, default=None,
                            help="Sleep seconds between requests "
                                 f"(default: external_request_config JSON for {SERVICE})")
        parser.add_argument("--start-year", type=int,
                            default=DEFAULT_START_YEAR,
                            help=f"First year to keep (default: {DEFAULT_START_YEAR})")
        parser.add_argument("--days", type=int, default=DEFAULT_DAILY_DAYS,
                            help=f"Recent daily-bar tail for incremental mode (default: {DEFAULT_DAILY_DAYS})")
        parser.add_argument("--source", type=str, default=None,
                            choices=sorted(DAILY_SOURCE_NAMES),
                            help="Pin a single daily source instead of automatic failover")

    @staticmethod
    def _ordered_candidates(
        sources: List[UsIndexSource],
        failed_sources: Set[str],
    ) -> List[UsIndexSource]:
        """Try sources that have not failed yet in this run first."""
        healthy = [s for s in sources if s.name not in failed_sources]
        unhealthy = [s for s in sources if s.name in failed_sources]
        return healthy + unhealthy

    def download_us_index_klines(
        self,
        *,
        out_root: Optional[str] = None,
        sleep_sec: Optional[float] = None,
        start_year: int = DEFAULT_START_YEAR,
        source: Optional[str] = None,
        days: int = DEFAULT_DAILY_DAYS,
    ) -> Dict[str, object]:
        """One TREND cycle: for each index merge the newest settled bars
        into the cumulative daily CSV (the latest missing dates; the deep
        history is the once archive's)."""
        out_dir = resolve_out_dir("", "us_index", out_root)
        session = build_default_session()
        endpoints = UsIndexEndpoints()
        sources = endpoints.resolve_daily_sources(source, days=days)
        proxy = endpoints.build_proxy(SERVICE, sleep_sec)
        stats = RunStats()
        failed_sources: Set[str] = set()
        used_sources: Dict[str, str] = {}

        for code in INDEX_CODES:
            candidates = self._ordered_candidates(sources, failed_sources)
            saved = False
            for idx, src in enumerate(candidates):
                try:
                    rows = src.fetch(
                        session, proxy, code, start_year, SERVICE,
                        logger=logger,
                    )
                except Exception as exc:
                    logger.warning(
                        "[%s] source '%s' raised %s: %s",
                        code, src.name, type(exc).__name__, exc,
                    )
                    rows = []

                if rows:
                    stem = src.csv_stem(code)
                    out_path = out_dir / f"{stem}.csv"
                    final_rows = merge_rows_into_csv(
                        out_path, rows, CSV_COLUMNS, encoding=CSV_ENCODING)
                    stats.downloaded += 1
                    stats.files.append(str(out_path))
                    used_sources[code] = src.name
                    logger.info(
                        "[%s] saved %s via '%s' (+%d fetched, %d total: %s → %s)",
                        code, out_path.name, src.name, len(rows),
                        len(final_rows), final_rows[0]["date"],
                        final_rows[-1]["date"],
                    )
                    saved = True
                    break

                failed_sources.add(src.name)
                if idx + 1 < len(candidates):
                    nxt = candidates[idx + 1].name
                    logger.warning(
                        "[%s] source '%s' failed — switching to fallback '%s'",
                        code, src.name, nxt,
                    )

            if not saved:
                logger.warning(
                    "[%s] all sources failed (%s) — no CSV written",
                    code, ", ".join(s.name for s in candidates),
                )
                stats.empty += 1

        if stats.empty:
            logger.warning("[us_index] %d index(es) produced no rows",
                           stats.empty)
        return stats.to_dict(
            out_dir=str(out_dir),
            mode="daily",
            instruments=len(INDEX_CODES) - stats.empty,
            sources=used_sources,
        )

    def run(self) -> None:
        self.download_us_index_klines(
            out_root=self.args.out_root,
            sleep_sec=self.args.sleep_sec,
            start_year=self.args.start_year,
            source=self.args.source,
            days=self.args.days,
        )


if __name__ == "__main__":
    UsIndexKlinesDownload().execute()
