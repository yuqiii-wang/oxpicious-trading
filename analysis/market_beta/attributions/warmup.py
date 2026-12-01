"""Once-per-run warm-up staging for the industry-attributions step.

The non-this-industry return decomposition — the expensive half of the
broad-market write (stock returns, the shared-portfolio GROUP BY, the
rolling-window pass) — has no cross-date dependency beyond one LAG row,
yet the former per-batch INSERT re-derived all of it for EVERY date
batch, over a range open up to the latest source date. A 1,670-date
rebuild therefore re-aggregated ~92,000 pair-days to emit 2,180 (11-17 h;
see sql_broad_market's module docstring).

AttributionWarmup stages the chain ONCE per run into two SESSION temp
tables over [lookback, last target date]; every date batch's INSERT then
reads the staged rows. Trailing-ROW windows make the staged values
identical to the per-batch form's — it only ever adds history ahead of a
batch's first date.

The tables live in pg_temp: they vanish with the connection, hold no
schema of record, and a killed run loses nothing — the next run simply
stages again (one pass) and resumes from the missing / still-repairable
dates.
"""
from __future__ import annotations

import datetime
import logging
import time
from typing import Sequence

from analysis.market_beta.attributions.sql_broad_market import (
    ANALYZE_COMPUTED_TEMP_TABLE_SQL,
    DROP_COMPUTED_TEMP_TABLE_SQL,
    DROP_WARMUP_TEMP_TABLE_SQL,
    build_computed_ctas_sql,
    build_warmup_ctas_sql,
)

logger = logging.getLogger(__name__)


class AttributionWarmup:
    """Stages the broad-market warm-up chain for one run_attributions run.

    Holds the run's target-date axis and its resolved lookback;
    ``stage()`` fills the two session temp tables, ``drop()`` removes
    them. Staging is idempotent (drop, recreate) and the drop is safe on
    a never-staged session.
    """

    def __init__(
        self,
        conn,
        *,
        target_dates: Sequence[datetime.date],
        lookback_date: datetime.date,
    ) -> None:
        self._conn = conn
        # Ascending by contract (the caller sorts): the first date anchors
        # the lookback, the last bounds the history range.
        self._target_dates: list[datetime.date] = list(target_dates)
        self._lookback_date = lookback_date

    async def stage(self) -> None:
        """Fill the staged series, then its price + rolling windows."""
        if not self._target_dates:
            return
        first, last = self._target_dates[0], self._target_dates[-1]
        t_series = time.time()
        logger.info("\n[a4/6] Staging the non-industry return warm-up "
              f"(ONE pass for {len(self._target_dates):,} dates "
              f"{first} .. {last}; history {self._lookback_date} .. {last})...")
        await self._conn.execute(DROP_COMPUTED_TEMP_TABLE_SQL)
        await self._conn.execute(DROP_WARMUP_TEMP_TABLE_SQL)
        # $1 = every target date (needed pairs), $2 = history start,
        # $3 = history end.
        n_series = _parse_row_count(await self._conn.execute(
            build_warmup_ctas_sql(),
            self._target_dates, self._lookback_date, last,
        ))
        logger.info(f"      -> {n_series:,} (pair, date) non-industry "
              f"returns staged ({time.time() - t_series:.1f}s)")

        t_windows = time.time()
        n_priced = _parse_row_count(
            await self._conn.execute(build_computed_ctas_sql()))
        # Real row counts for the per-batch INSERT's join.
        await self._conn.execute(ANALYZE_COMPUTED_TEMP_TABLE_SQL)
        logger.info(f"      -> {n_priced:,} rows priced + rolling windows "
              f"({time.time() - t_windows:.1f}s)")
        await self._conn.execute(DROP_WARMUP_TEMP_TABLE_SQL)

    async def drop(self) -> None:
        """Remove the staged tables (no-op when they were never created)."""
        await self._conn.execute(DROP_COMPUTED_TEMP_TABLE_SQL)
        await self._conn.execute(DROP_WARMUP_TEMP_TABLE_SQL)


def _parse_row_count(status: str) -> int:
    """Parse the row count from an asyncpg ``CREATE TABLE AS`` status.

    ``Connection.execute`` returns ``"SELECT 18128883"`` for a CTAS (two
    tokens — unlike ``"INSERT 0 n"``). Returns 0 when the status can't be
    parsed.
    """
    try:
        return int((status or "").rsplit(" ", 1)[-1])
    except ValueError:
        return 0
