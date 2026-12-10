"""PortfolioPerformanceSync — refreshes ``strategy.portfolio_performance``
(the Portfolio ordered-list substrate) from the ACTIVE baseline runs of
THE SINGLETON STRATEGY only (the ``portfolio:<families>`` comb — user
direction 2026-12-10 "just Singleton, take the active one, not individual
analysis signals"): strategy_identity ⋈ strategy_results ⋈ strategy_risks
⋈ each run's LAST strategy_daily row (the realized + unrealized MTM
total), ONE newest row per (sec_type, code) via DISTINCT ON. One bounded
read pass + one bulk upsert + one stale-row delete per sec_type — cheap
enough to run inside every singleton invocation.

Pure SQL reads against the run registry (own-schema bookkeeping stays on
the write connection); derived columns (return_pct) compute here in Python,
never in the query.
"""
from __future__ import annotations

from _common.db_commons import bulk_upsert_async
from _common.log_setup import setup_logging

from strategy.portfolio.config import (
    MODE_SINGLETON,
    ORACLE_STRATEGY_PREFIX,
    SINGLETON_STRATEGY_PREFIX,
)
from strategy.portfolio.data_definitions import PortfolioPerformanceRow

logger = setup_logging("portfolio.performance")

TABLE = "strategy.portfolio_performance"

_ACTIVE_RUNS_SQL = f"""
    SELECT DISTINCT ON (i.sec_type, i.code)
           i.sec_type,
           i.code,
           i.strategy_name,
           i.seq_id,
           d.total_pnl,
           d.trade_date            AS as_of,
           r.total_buy_cost,
           r.start_date            AS run_start_date,
           r.end_date              AS run_end_date,
           (r.n_buys + r.n_sells)  AS n_trades,
           k.risk_score,
           k.risk_grade
    FROM strategy.strategy_identity i
    JOIN strategy.strategy_results r ON r.seq_id = i.seq_id
    LEFT JOIN strategy.strategy_risks k
           ON k.seq_id = i.seq_id AND k.code = i.code
    LEFT JOIN LATERAL (
        -- the run's newest daily row: PK (seq_id, trade_date) makes this a
        -- per-seq index seek (realized + unrealized MTM as of that day)
        SELECT s.total_pnl, s.trade_date
        FROM strategy.strategy_daily s
        WHERE s.seq_id = i.seq_id
        ORDER BY s.trade_date DESC
        LIMIT 1
    ) d ON TRUE
    WHERE i.is_active AND i.parent_seq_id IS NULL AND i.status = 'completed'
      AND i.sec_type = ANY($1)
      -- THE SINGLETON STRATEGY only (config.SINGLETON_STRATEGY_PREFIX):
      -- the mixed portfolio comb per security, never the individual
      -- analysis-signal family runs; among a code's active combs the
      -- newest supersedes (DISTINCT ON below). The oracle exclusion
      -- (config.ORACLE_STRATEGY_PREFIX) is subsumed — oracle can never
      -- ride a comb.
      AND i.strategy_name LIKE '{SINGLETON_STRATEGY_PREFIX}%'
      AND i.strategy_name NOT LIKE '{ORACLE_STRATEGY_PREFIX}%'
    ORDER BY i.sec_type, i.code, i.created_at DESC, i.seq_id DESC
"""


class PortfolioPerformanceSync:
    """Upserts the raw performance measures of every ACTIVE baseline run
    and deletes rows whose run is gone (superseded / deactivated / purged).
    """

    def __init__(self, conn, mode: int = MODE_SINGLETON) -> None:
        self.conn = conn
        self.mode = mode

    async def refresh(self, sec_types: tuple[str, ...]) -> int:
        run_rows = await self.conn.fetch(_ACTIVE_RUNS_SQL, list(sec_types))
        payloads: list[dict] = []
        active_seq_by_st: dict[str, list[int]] = {}
        for r in run_rows:
            total_pnl = float(r["total_pnl"]) if r["total_pnl"] is not None else None
            buy_cost = float(r["total_buy_cost"]) if r["total_buy_cost"] is not None else None
            return_pct = (
                total_pnl / buy_cost * 100.0
                if total_pnl is not None and buy_cost not in (None, 0.0)
                else None
            )
            row = PortfolioPerformanceRow(
                mode=self.mode,
                sec_type=r["sec_type"],
                code=r["code"],
                strategy_name=r["strategy_name"],
                seq_id=r["seq_id"],
                total_pnl=total_pnl,
                return_pct=return_pct,
                risk_score=float(r["risk_score"]) if r["risk_score"] is not None else None,
                risk_grade=r["risk_grade"],
                n_trades=r["n_trades"],
                run_start_date=r["run_start_date"],
                run_end_date=r["run_end_date"],
                as_of=r["as_of"],
            )
            payloads.append(row.model_dump())
            active_seq_by_st.setdefault(r["sec_type"], []).append(r["seq_id"])

        n = 0
        if payloads:
            n = await bulk_upsert_async(
                self.conn, TABLE, payloads,
                key_columns=["mode", "sec_type", "code", "strategy_name"],
            )

        # Stale-row cleanup per sec_type: a row whose seq_id is no longer an
        # active baseline run of that sec_type (superseded / deactivated /
        # purged run) must not linger on the list.
        for st in sec_types:
            seq_ids = active_seq_by_st.get(st, [])
            await self.conn.execute(
                f"DELETE FROM {TABLE} WHERE mode = $1 AND sec_type = $2 "
                "AND NOT (seq_id = ANY($3))",
                self.mode, st, seq_ids,
            )
        logger.info("refreshed %d performance row(s) across %s", n, list(sec_types))
        return n
