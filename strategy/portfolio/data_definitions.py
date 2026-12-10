"""Portfolio-sync row contracts — the pydantic carriers that cross module
boundaries and materialize at the write boundary (model_dump() into the
db_commons bulk helpers)."""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel


class PortfolioClassificationRow(BaseModel):
    """One strategy.portfolio_classification row."""

    mode: int
    sec_type: str
    code: str
    category: int
    vol_ann: float | None = None
    vol_pctile: float | None = None
    pe: float | None = None
    pe_pctile: float | None = None
    div_yield: float | None = None
    classified_date: date


class PortfolioPerformanceRow(BaseModel):
    """One strategy.portfolio_performance row — an ACTIVE baseline run's
    raw performance measures (the ranking blend lives in the read views)."""

    mode: int
    sec_type: str
    code: str
    strategy_name: str
    seq_id: int
    total_pnl: float | None = None
    return_pct: float | None = None
    risk_score: float | None = None
    risk_grade: str | None = None
    n_trades: int | None = None
    run_start_date: date | None = None
    run_end_date: date | None = None
    as_of: date | None = None
