"""Entry point: ``python -m downloads.index.bse`` — the DAILY trend
process (freq ``daily`` in service_config).

Keeps the BSE index daily CSVs (temps/bse_index_archive) current from
www.bse.cn — each index page's own kline endpoint (北证50 bse_bz50.html,
北证专精特新 bse_zjtx.html): the content-gated incremental refresh appends
each newly published session's final row (the endpoint always returns the
full daily series, so the fetch is one GET per index). The one-time
history seed is the once archive process ``downloads.index.bse.archive``
(the ``archive/`` subpackage; trend/archive split 2026-12-17, user-directed
"let split archive vs trend as two processes") — its once window closed on
its first normal exit and this daily refresh takes over from there.

The entry point is the :class:`BseTrendDownload` DownloadJob over the SAME
:class:`~downloads.index.bse.archive.runner.BseArchiveRunner` fetch cycle —
only the service identity differs (pacing / anti-bot / session-end lookups
and the request audit resolve from ``downloads.index.bse`` rows).
"""
from __future__ import annotations

import argparse

from downloads._common import DownloadJob

from .archive.runner import BseArchiveRunner

from _common.log_setup import setup_logging  # noqa: E402
logger = setup_logging("bse_index_trend")

SERVICE = "downloads.index.bse"


class BseTrendDownload(DownloadJob):
    """DownloadJob for the BSE daily trend refresh — the archive seed's
    :class:`BseArchiveRunner` cycle under the trend service identity."""

    description = __doc__
    service = SERVICE

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--code", type=str, default=None,
            help="Download a single index code then exit (e.g. --code 899050 or "
                 "--code 899601).",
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
        logger.info(BseArchiveRunner().download_bse_index_archive(
            index_codes=[self.args.code] if self.args.code else None,
            force=self.args.force,
            sleep_sec=self.args.sleep_sec,
            service=SERVICE,
        ))


if __name__ == "__main__":
    BseTrendDownload().execute()
