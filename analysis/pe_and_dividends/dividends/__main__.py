"""Entry point for analysis.pe_and_dividends.dividends — the DIVIDENDS PROCESS.

Run via ``python -m analysis.pe_and_dividends.dividends``.

(2026-12-17, user-directed "split analysis.pe_and_dividends to two main
processes to pe and dividends, pe is a weekly analysis task, dividend is
a monthly analysis task".) The MONTHLY analysis task over the shared
pe_and_dividends machinery (analysis_monthly tier): the dividend-side
stages only, across all four sec_types (index / etf / stock / industry
— 'industry' last: its yield cross-sectional-means the member indices'
own analysis.dividends rows, so it must run after the index processor).
Writes:

  - 'dividends' — analysis.dividends, per-(sec_type, code, date)
    trailing-12m D/P dividend yield (date-grain incremental + the
    invalid exact-zero self-heal);
  - 'tech' — analysis.dividend_est, the dividend price estimation curve
    (ETF only for now; index/stock/industry skip with a log line);
  - 'deliveries' — analysis.dividend_deliveries, the rolling 5y
    (1y-stride) dividend delivery audit (etf + stock; index skips) — a
    tiny wholesale-rebuild stage with NO missing-date gating (the
    pe_pct_streaks precedent), so it keeps every run alive.

The PE stage (analysis.pe + its bands / streaks / ratio steps) is the
WEEKLY PE process — ``analysis.pe_and_dividends.pe``.

``--metrics`` can narrow the run to a comma-separated subset of
dividends / tech / deliveries (default: all three in one process).

Cadence: MONTHLY — the arrangement's calendar-monthly boundary (due at
the 1st, run on the first trading night at/after, retried nightly until
it succeeds) in the non-daily pass behind analysis_daily (its build
sources are in by then). The yield series therefore trails the bars
frontier by up to ~1 month by design; a mid-month manual rerun fills
any newer missing dates (and rebuilds the tiny deliveries audit).
"""
from __future__ import annotations

# Runtime bootstrap — pre-check → silence warnings → cudf.pandas hook →
# UTF-8 stdout. MUST run before the pandas-importing modules below
# (the pe / dividends package __init__ files are import-light on
# purpose so this bootstrap is always first under python -m).
from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

from analysis.pe_and_dividends._common.runner import PeDividendsProcess


class DividendsAnalysis(PeDividendsProcess):
    """The MONTHLY dividends process — the 'dividends' / 'tech' /
    'deliveries' stages (see runner.py)."""

    title = ("ANALYZE DIVIDENDS (INDEX + ETF + STOCK + INDUSTRY, MONTHLY: "
             "YIELDS + ESTIMATION CURVE + DELIVERY AUDIT)")
    stages = frozenset({"dividends", "tech", "deliveries"})


if __name__ == "__main__":
    DividendsAnalysis().execute()
