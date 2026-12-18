"""builds/options/__main__.py — Build SZSE, CFFEX and SSE options data.

Orchestrates the three sub-builders sequentially:
  1. builds.options.szse  — SZSE ETF options (native ETF codes, 1599xx)
  2. builds.options.cffex — CFFEX index options (IO/HO/MO/CO → index codes)
  3. builds.options.sse   — SSE ETF options (native ETF codes, 510xxx/588xxx)

All three write into the same 7 options_* tables, separated by the
exchange column (and underlying code space: SZSE 1599xx, CFFEX index codes,
SSE 510050/510300/510500/588000/588080).

With --force: truncates all 7 tables ONCE upfront, then runs all three
builders in normal (non-force) mode so they repopulate from scratch.
With --force --code <underlying>: only that underlying's rows are
deleted instead of truncating.

With --date YYYY-MM-DD: all three builders are scoped to that single date
and the DB missing-date skip is bypassed — the date is always
(re)processed and rows already in the DB are refreshed through the
upsert write paths (no truncation, no deletes). Mutually exclusive
with --force.

With --archive: the archive repair mode (user-directed 2026-12-16) — the
flag is declared here and THREADED into the preset child Namespaces
(getattr pattern); each child builder runs its own --archive branch
(the exchange-scoped source-vs-stats.options_settlement comparison over
the full history — see the children's run()). The orchestrator itself
compares nothing and, like the children, never purges in archive mode
(the --force truncate/delete branch stays force-only). Mutually
exclusive with --force / --date (validated centrally in
DataPipeline.parse_argv).

Usage:
  python -m builds.options
  python -m builds.options --start-date 2026-07-01 --end-date 2026-07-31
  python -m builds.options --force
  python -m builds.options --code 159915              (single-underlying test filter)
  python -m builds.options --date 2026-08-28          (force single-date rebuild, no DB skip)

The :class:`OptionsBuild` entry class (a :class:`DataBuild` subclass)
composes the :class:`SzseOptionsBuild` / :class:`CffexOptionsBuild`
child pipelines directly (preset args + ``await child.amain()``) — the
old sys.argv mutation + child-argparse round-trip is gone. Child
modules are imported lazily (they run their own bootstrap, then import
pandas).
"""
from __future__ import annotations

import argparse
import sys

from _common.data_build import DataBuild
from _common.log_setup import setup_logging

logger = setup_logging("options")


async def _truncate_all_tables() -> None:
    """Truncate all 7 options_* tables (called once before force rebuild)."""
    from _common.build_commons import get_db_or_exit, truncate_table_async

    tables = (
        "stats.options_aggregate",
        "stats.options_volume_oi",
        "stats.options_greeks",
        "stats.options_settlement",
        "stats.options_strike",
        "stats.options_terms",
        "stats.options_identity",
    )
    conn = await get_db_or_exit()
    try:
        for tbl in tables:
            await truncate_table_async(conn, tbl)
    finally:
        await conn.close()


async def _purge_for_force(underlying: str | None) -> None:
    """--force: truncate all 7 options_* tables, or delete only the
    --code underlying's rows when a code filter is set."""
    if underlying:
        from builds.options.tables import delete_underlying_rows_async
        from _common.build_commons import get_db_or_exit

        conn = await get_db_or_exit()
        try:
            n = await delete_underlying_rows_async(conn, underlying)
            logger.info(f"    Deleted {n:,} (date, contract_code) rows of underlying {underlying}")
        finally:
            await conn.close()
    else:
        await _truncate_all_tables()


class OptionsBuild(DataBuild):
    """``python -m builds.options`` — SZSE + CFFEX + SSE options orchestrator."""

    title = "BUILD OPTIONS (SZSE + CFFEX + SSE)  ·  missing-data-only → DATABASE"
    component = "options"

    def add_arguments(self, parser) -> None:
        self.add_date_range_args(parser)
        self.add_code_arg(parser)
        # --archive repair mode (user-directed 2026-12-16): declared here
        # and threaded into the preset child Namespaces below — each
        # child runs its own comparison branch.
        self.add_archive_arg(parser)

    def apply_args(self) -> None:
        # --date / --force are mutually exclusive; parse the forced single date.
        # When set, the date also supersedes any explicit --start/--end range so
        # downstream discovery/loading is scoped to this single day.
        self.forced_date = self.apply_date_force_args()
        if self.forced_date:
            self.args.start_date = self.forced_date.isoformat()
            self.args.end_date = self.forced_date.isoformat()

        # Normalized code filter (e.g. 159915 → 159915.SZ). Sub-builds compare
        # against the BARE underlying_code column, so forward the bare form.
        self.code_filter = self.resolve_code_filter(strip_suffix=True)

    def header_fields(self) -> dict:
        return {
            "Date range":   f"{self.args.start_date or '(all)'} → {self.args.end_date or '(all)'}",
            "Force rebuild": str(self.args.force),
            "Archive repair": str(getattr(self.args, "archive", False)),
            "Code filter":  self.code_filter or "(none — all underlyings)",
            "Today":        self._today(),
        }

    @staticmethod
    def _today() -> str:
        from _common.build_commons import TODAY_STR
        return TODAY_STR

    def _child_args(self) -> argparse.Namespace:
        """Preset argparse.Namespace forwarded to both child builders.

        Children run WITHOUT --force: the purge already happened here, so
        a child truncate would erase the other child's freshly written
        rows (they share the same 7 tables). --archive threads through
        (getattr — a child run standalone declares its own flag): each
        child executes its own comparison branch; the orchestrator
        purges nothing in that mode.
        """
        args = self.args
        return argparse.Namespace(
            start_date=args.start_date,
            end_date=args.end_date,
            force=False,
            date=args.date,
            code=args.code,
            archive=getattr(args, "archive", False),
        )

    async def _run_child(self, child_cls, error_label: str) -> None:
        child = child_cls(args=self._child_args())
        child.apply_args()
        try:
            await child.amain()
        except SystemExit as e:
            if e.code not in (None, 0):
                logger.error(f"[ERROR] {error_label} exited with code {e.code}")

    async def run(self) -> None:
        if self.code_filter:
            logger.info(f"    [CODE FILTER] Restricting build to single underlying: {self.code_filter}")
        if self.forced_date:
            logger.info(f"[DATE MODE] Forced single-date build: {self.forced_date}")

        # --force: purge tables ONCE before running both builders
        if self.args.force:
            if self.code_filter:
                logger.info(f"\n[FORCE] Deleting rows of underlying {self.code_filter} from the 7 options_* tables …")
            else:
                logger.info("\n[FORCE] Truncating all 7 options_* tables …")
            await _purge_for_force(self.code_filter)
            logger.info("    Done.")

        # ---- 1. SZSE ETF options ----
        logger.info("\n" + "=" * 60)
        logger.info("PHASE 1: SZSE ETF OPTIONS")
        logger.info("=" * 60)
        from builds.options.szse.__main__ import SzseOptionsBuild
        await self._run_child(SzseOptionsBuild, "SZSE builder")

        # ---- 2. CFFEX index options ----
        logger.info("\n" + "=" * 60)
        logger.info("PHASE 2: CFFEX INDEX OPTIONS")
        logger.info("=" * 60)
        from builds.options.cffex.__main__ import CffexOptionsBuild
        await self._run_child(CffexOptionsBuild, "CFFEX builder")

        # ---- 3. SSE ETF options ----
        logger.info("\n" + "=" * 60)
        logger.info("PHASE 3: SSE ETF OPTIONS")
        logger.info("=" * 60)
        from builds.options.sse.__main__ import SseOptionsBuild
        await self._run_child(SseOptionsBuild, "SSE builder")

        logger.info("\n" + "=" * 60)
        logger.info("OPTIONS BUILD COMPLETE (SZSE + CFFEX + SSE)")
        logger.info("=" * 60)


if __name__ == "__main__":
    OptionsBuild().execute()
