"""Write layer for analysis.macro_analytics — the debt analytics writer's
contract (analysis.debt_analytics.writer.DebtTableWriter), reused:

  * ``--force``: COPY-rebuild of the whole frame into the purged table.
  * incremental (default): only the rows whose primary key is missing are
    upserted — the per-index table (key ``[code, date]``) diffs per code,
    and an INTERIOR backfill (a missing key behind the table's newest row
    — a source bar that arrived late) restates that code's rows forward.
  * ``only_missing=False`` — the on-demand single-index run (--code):
    every row of the one code is upserted.
  * REPLACE_TABLES: the three MARKET-level tables (the half-year regime,
    the market daily, the policy events) whose stored rows SHIFT whenever
    new observations arrive (the current half-year's row is
    year-to-date, the newest event's forward windows mature, every
    rolling correlation is restated at each new row) — wholesale DELETE +
    COPY-rebuild on EVERY run, incremental included. They are built by
    the full-scope run only; a --code run never touches them.
"""
from __future__ import annotations

from analysis.debt_analytics.writer import DebtTableWriter
from analysis.macro_analytics import config


class MacroTableWriter(DebtTableWriter):
    """Writes one macro analytics output table."""

    # The market-level tables — wholesale-rebuilt on every run (see the
    # module docstring).
    REPLACE_TABLES: frozenset[str] = frozenset({
        config.MARKET_REGIME_TABLE,
        config.MARKET_DAILY_TABLE,
        config.POLICY_EVENTS_TABLE,
    })
    # No macro table reads observations over a trailing calendar window
    # the key diff cannot see (the overnight windows are row-based).
    LOOKBACK_HORIZON_DAYS: dict[str, int] = {}
