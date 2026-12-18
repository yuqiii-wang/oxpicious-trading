"""The COMPOUNDING pass (analysis.analysis_signals.compounding) — the
co-fire twins of the signal rules tier (2026-12-15).

User-directed after the co-fire study of the same day ("add
is_compounding in signal_rules and set CONSTRAINT pk_signal_rules
PRIMARY KEY (…, is_valid, is_compounding), then implement above
study"): same-side co-occurrence COMPOUNDS, opposite-side co-fires
CANCEL — so every standalone TRADING cell gets a CO-FIRE TWIN
(signal_rules.is_compounding TRUE): the SAME rule whose population is
the plain cell's triggers on the (code, date) day-sides where at least
one OTHER detection family fires the SAME side, measured with the
engines' own arithmetic and carrying its OWN dated snapshots
(history_signal_performance.is_compounding TRUE). The twin has no
history_signals rows and never enters the trading set (the live active
set and the forecast's active cells exclude it) — it is the EVIDENCE
variant of its cell, the record of what the cell's triggers do when
they are confirmed by another family.

  fetch.py    the three scope reads (SQL-file-first)
  engine.py   the measurement (CompoundingEngine)
  runner.py   the orchestration + writes (CompoundingPass)
"""
from __future__ import annotations

from .runner import CompoundingPass, run_compounding_pass, \
    trend_split_families

__all__ = ["CompoundingPass", "run_compounding_pass",
           "trend_split_families"]
