"""Entry point: ``python -m downloads.index.csindex.pe`` — the WEEKLY
PE service (service split 2026-11-23, out of the nightly
``downloads.index.csindex.quote --pe-only`` step that ran
2026-11-20..22): per code ONLY the incremental PE (peg) series fetch +
the ``{code}_history.csv`` merge that folds it in (no from2020/1m/
intraday/mop-up work). The PE series has no other source —
``stats.index_valuation.pe`` folds it in via builds CSINDEX DAILY.

Weekly gate: the scheduled run no-ops while the last NORMAL exit of
THIS service in monitor.service_audit is younger than WEEKLY_GATE_DAYS
calendar days (the nightly chain fires the downloads_weekly tier every
trading day, so the gate is what makes off-cadence fires no-ops).
``--force`` bypasses the gate; no audit history (first run) proceeds by
design.

Throttle backoff (2026-12-05, ``downloads._common.gating``): a sweep
whose requests repeatedly failed the way a source rejecting the request
volume fails (429 / 400 / 403, or any failures without end) STOPS at the
verdict and exits ``source throttled`` — NON-normal, so the weekly gate
and the arrangement both still see the sweep as outstanding. The
service's next start is held until T+1 (the China day after that exit):
the nightly chain re-spawns the step the next night and the gate lets
that start through. A start the backoff holds is a non-normal no-op too.
``--force`` bypasses.

The fetch is the shared :class:`CsindexQuoteRunner` (the price
package's machinery) driven with ``pe_only=True`` — see that
docstring for the mode's semantics.

``--archive`` (user-directed 2026-12-17): the PE caches were seeded while
the backfill horizon was 2020-01-01 and the incremental fetch_start
never looks backward, so the peg series in the caches/history CSVs (and
``stats.index_valuation.pe``) starts 2020-01-02 even though the price
rows reach the 2018 horizon. The archive walk re-fetches the peg series
from the ``static.download_range`` 'archive' start per code whose cache
starts after it; the merge dedupes by date, so nothing already present
is re-paid and nothing is ever deleted.
"""
from __future__ import annotations


import argparse

from downloads._common import (
    DownloadJob,
    ThrottleBackoff,
    ThrottleVerdict,
    china_today,
    days_since_last_normal_exit,
    note_backoff_hold,
    note_throttled_exit,
)
from _common.db_commons import get_db_connection
from _common.non_daily_progress import ChunkPlan, ChunkProgressSync

from downloads.index.csindex.price.runner import CsindexQuoteRunner

from _common.log_setup import setup_logging  # noqa: E402
logger = setup_logging("csindex_pe")

SERVICE = "downloads.index.csindex.pe"

# The weekly orchestration gate: the scheduled run no-ops while the last
# normal exit (monitor.service_audit) is younger than this many calendar
# days — the nightly chain fires the downloads_weekly tier every trading
# day, so the gate is what makes off-cadence fires no-ops. --force
# bypasses (explicit runs).
WEEKLY_GATE_DAYS = 6


class CsindexPeDownload(DownloadJob):
    """DownloadJob: the weekly CSIndex index-PE fetch (the price
    runner's ``pe_only`` path under its own service name)."""

    description = (
        "Weekly CSIndex index-PE fetch: per index ONLY the incremental "
        "PE (peg) series fetch + the {code}_history.csv merge — the PE "
        "series has no other source. Own weekly gate (>= 6 days since "
        "the last normal exit) no-ops off-cadence fires; --force bypass."
    )

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--force", action="store_true",
            help="Bypass the weekly gate and the throttle backoff (run "
                 "the PE fetch even when the last normal exit is recent "
                 "or the last run was source-throttled today).",
        )
        parser.add_argument(
            "--archive", action="store_true",
            help="Forward-walk repair (user-directed 2026-12-17): per code, "
                 "re-fetch the PE (peg) series from the static.download_range "
                 "'archive' start when the cached series starts after it "
                 "(the caches were seeded while the horizon was 2020-01-01 "
                 "and the incremental fetch never looks backward); caches "
                 "already reaching the start are the walk's "
                 "found-already-present stop. Nothing is ever deleted. "
                 "Mutually exclusive with --force.",
        )
        parser.add_argument(
            "--sleep-sec", type=float, default=None,
            help="Sleep seconds between requests "
                 f"(default: external_request_config JSON for {SERVICE})",
        )

    def apply_args(self) -> None:
        """Pre-registration validation: --archive and --force are mutually
        exclusive (--archive never deletes; --force is the bypass hammer)."""
        args = self.args
        if getattr(args, "archive", False) and getattr(args, "force", False):
            self.parser.error(
                "--archive and --force are mutually exclusive. Drop one."
            )

    def run(self) -> None:
        # An explicit --archive run is an operator repair, not a scheduled
        # sweep: the weekly gate and the T+1 backoff hold stand aside for it
        # exactly as for --force (the in-sweep throttle verdict below still
        # stops the walk and records the throttled exit).
        if not (self.args.force or self.args.archive):
            backoff = ThrottleBackoff.read(SERVICE)
            if backoff.blocked_on(china_today()):
                # T+1 rule: the last run was source-throttled today. A
                # NON-normal no-op — a normal exit would reset the weekly
                # clock and mark the arrangement done for another week.
                logger.info(
                    "throttle backoff: %s — nothing to do today.",
                    backoff.backoff_reason(),
                )
                note_backoff_hold(backoff, normal=False)
                return
            if not backoff.retry_due(china_today()):
                # The outstanding T+1 start of a throttled run is the
                # retry — only an ordinary off-cadence fire meets the
                # weekly gate.
                days_idle = days_since_last_normal_exit(SERVICE)
                if days_idle is not None and days_idle < WEEKLY_GATE_DAYS:
                    logger.info(
                        "weekly gate: last normal exit %.1f day(s) ago "
                        "(< %d) — nothing to do.",
                        days_idle, WEEKLY_GATE_DAYS,
                    )
                    return
            elif backoff.throttled_on is not None:
                logger.info(
                    "throttle backoff: the %s run was source-throttled — "
                    "this is its T+1 start (the weekly gate stands aside).",
                    backoff.throttled_on.isoformat(),
                )
        # The chunk ledger (monitor.non_daily_progress): the whole fetch
        # is ONE chunk ("run") — the per-code sweep loop lives in the
        # shared price-package runner (downloads.index.csindex.price, the
        # nightly price service's engine too), so this package's view of
        # the work is one bulk op; a killed / preempted sweep re-runs
        # whole (each code's PE fetch + merge is idempotent either way)
        progress = ChunkProgressSync(SERVICE, "run")
        progress.begin(ChunkPlan(chunk_kind="run", chunks=["run"]))
        archive_start = None
        if getattr(self.args, "archive", False):
            from downloads._common import load_archive_range  # lazy: cheap-import convention
            archive_start = load_archive_range().start
            logger.info(
                "[archive] PE forward walk from %s: codes whose cached "
                "series already reach it are skipped", archive_start,
            )
        success = False
        try:
            runner = CsindexQuoteRunner(service=SERVICE)
            runner.download_index(
                pe_only=True,
                sleep_sec=self.args.sleep_sec,
                pe_archive_start=archive_start,
            )
            verdict = ThrottleVerdict.from_tally(runner.last_tally)
            if verdict.throttled:
                # The sweep stopped at the verdict: the chunk did NOT
                # complete, and the exit is recorded throttled (the
                # backoff's ledger) — next start not before T+1.
                logger.warning(
                    "source throttled — sweep stopped early, next start "
                    "not before T+1: %s", verdict.reason)
                progress.chunk_failed("run", verdict.exit_reason)
            else:
                progress.chunk_done("run")
                success = True
        except Exception as exc:
            progress.chunk_failed("run", f"{type(exc).__name__}: {exc}")
            raise
        finally:
            progress.finish(success=success)
        if verdict.throttled:
            note_throttled_exit(SERVICE, verdict, normal=False)


if __name__ == "__main__":
    CsindexPeDownload().execute()
