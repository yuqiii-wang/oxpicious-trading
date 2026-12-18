"""Entry point: ``python -m downloads.index.cnindex`` — the DAILY trend
process (freq ``daily`` in service_config).

Keeps the CNINDEX daily CSVs (temps/cnindex_archive) current from
hq.cnindex.com.cn — the only source covering 国证2000 (399303), 国证A50
(399310) and 国证1000 (399311): the content-gated incremental refresh
appends each newly published session's final row (codes whose history CSV
already covers the newest publishable session are skipped, so a fresh run
costs no request). The one-time history seed is the once archive process
``downloads.index.cnindex.archive`` (the ``archive/`` subpackage;
trend/archive split 2026-12-17, user-directed "let split archive vs trend
as two processes") — its once window closed on its first normal exit and
this daily refresh takes over from there.

The entry point is the :class:`CnindexTrendDownload` DownloadJob over the
SAME :class:`~downloads.index.cnindex.archive.runner.CnindexArchiveRunner`
fetch cycle — only the service identity differs (endpoint / headers /
pacing / anti-bot lookups resolve from the ``downloads.index.cnindex``
rows).
"""
from __future__ import annotations

import argparse

from downloads._common import DownloadJob

from .archive.runner import CnindexArchiveRunner

from _common.log_setup import setup_logging  # noqa: E402
logger = setup_logging("cnindex_trend")

SERVICE = "downloads.index.cnindex"


class CnindexTrendDownload(DownloadJob):
    """DownloadJob for the CNINDEX daily trend refresh — the archive seed's
    :class:`CnindexArchiveRunner` cycle under the trend service identity."""

    description = __doc__
    service = SERVICE

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--code", type=str, default=None,
            help="Download a single index code then exit (e.g. --code 399303).",
        )
        parser.add_argument(
            "--force", action="store_true",
            help="Rewrite the history CSV entirely from the API (default: "
                 "append-only merge).",
        )
        parser.add_argument(
            "--sleep-sec", type=float, default=None,
            help="Sleep seconds between requests "
                 f"(default: external_request_config JSON for {SERVICE})",
        )

    def run(self) -> None:
        logger.info(CnindexArchiveRunner(service=SERVICE).download_cnindex_archive(
            index_codes=[self.args.code] if self.args.code else None,
            force=self.args.force,
            sleep_sec=self.args.sleep_sec,
        ))


if __name__ == "__main__":
    CnindexTrendDownload().execute()
