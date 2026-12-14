"""analysis.signal_rules_audit — the signal rules audit.

Audits the standalone signal families' HISTORY (analysis_signals.
history_signals standalone trading tier) at two grains:

  - analysis_signals.signal_type_audit   — per YEAR period per family:
    trigger-day counts, buy/sell split, code/day spread, the share of
    the period's signal universe;
  - analysis_signals.signal_overlap_audit — per YEAR period per ORDERED
    pair (A = base, B = other): how much of A's history is also
    observed in B's (overlap_pct = |A∩B| / |A|), against the chance
    expectation (expected_pct = |B| / universe) — the lift, Jaccard and
    same/opposite-action splits judge whether a co-firing is structural
    or chance, and where families conflict (buy on another's sell);

  - analysis_signals.signal_side_balance — the buy/sell SIDE-BALANCE
    ladder (``--balance``, balance.py): per swept SERIES (a family's
    window | axis) per side per BAR STEP — the step's cells, gate pass
    rate, raw episodes and post-gate fires, the in-sample / ungated /
    walk-forward edges, the cumulative at-bar view, and the EVEN row
    (the thin side's interpolated bar matching the other side's shipped
    fires, with the stylized long/flat stance comparison). Whole-history
    current-state per scope — the audit of whether the two sides
    should be evened and what it costs.

Read by the Analysis → Signals → Signal Rules Audit (信号规则审计)
page (/api/analysis/signals-audit/*).
"""
