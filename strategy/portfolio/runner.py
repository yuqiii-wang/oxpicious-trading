"""PortfolioSyncRunner — the facade both the singleton run hook and the
standalone ``python -m strategy.portfolio`` CLI drive.

``sync_after_run`` (the hook): PERFORMANCE refresh for exactly the
sec_types the run touched (their runs just changed) + CLASSIFICATION for
every sec_type ONCE PER DAY (the metrics move daily at most; percentiles
stay consistent universe-wide) — ``force`` bypasses both guards.
Everything is idempotent upserts + diff deletes, so an over-eager call
only costs time, never correctness.
"""
from __future__ import annotations

from _common.log_setup import setup_logging

from strategy.portfolio.classify import PortfolioClassifier
from strategy.portfolio.config import (
    ALL_SEC_TYPES,
    CLASSIFY_PARAMS,
    MODE_SINGLETON,
    PortfolioClassifyParams,
)
from strategy.portfolio.performance import PortfolioPerformanceSync

logger = setup_logging("portfolio.sync")


class PortfolioSyncRunner:
    """Runs the classification + performance sync against an open
    connection (the caller's lifecycle; nothing here closes it)."""

    def __init__(
        self,
        conn,
        read_conn=None,
        params: PortfolioClassifyParams = CLASSIFY_PARAMS,
        mode: int = MODE_SINGLETON,
    ) -> None:
        self.classifier = PortfolioClassifier(
            conn, read_conn=read_conn, params=params, mode=mode)
        self.performance = PortfolioPerformanceSync(conn, mode=mode)

    async def sync_after_run(
        self, sec_types: tuple[str, ...], force: bool = False,
    ) -> None:
        """The singleton-run hook: best-effort — a sync failure must never
        turn a finished strategy run into a failed one (the next run
        re-syncs everything anyway); it logs loudly instead."""
        try:
            await self.sync(sec_types=ALL_SEC_TYPES,
                            performance_sec_types=sec_types, force=force)
        except Exception:
            logger.exception(
                "[portfolio-sync] FAILED after singleton run (sec_types=%s) "
                "— portfolio data stays at its previous state; the next run "
                "re-syncs it.", list(sec_types))

    async def sync(
        self,
        sec_types: tuple[str, ...] = ALL_SEC_TYPES,
        performance_sec_types: tuple[str, ...] | None = None,
        codes_by_st: dict[str, list[str]] | None = None,
        force: bool = False,
    ) -> dict[str, int]:
        """Classification (+ performance) for ``sec_types``.

        - classification: each sec_type whose classification is not already
          current today (the date guard) unless ``force``;
        - performance: ``performance_sec_types`` (default = ``sec_types``).
        """
        if force:
            stale_st: set[str] = set()
        else:
            stale_st = await self.classifier.classified_today(sec_types)
        classify_st = tuple(st for st in sec_types if st not in stale_st)
        n_cls = 0
        if classify_st:
            n_cls = await self.classifier.classify(classify_st, codes_by_st)
            logger.info("[portfolio-sync] classified %d row(s) for %s",
                        n_cls, list(classify_st))
        else:
            logger.info("[portfolio-sync] classification current today for %s "
                        "(pass --force to re-classify)", list(sec_types))

        perf_st = performance_sec_types if performance_sec_types is not None else sec_types
        n_perf = await self.performance.refresh(perf_st)
        return {"classified": n_cls, "performance": n_perf}
