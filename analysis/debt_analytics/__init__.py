"""Debt Analytics — the debt / rates analytics behind the Analysis app's
"Debt" tab (/analysis/debt): six derived tables, one pipeline run
(python -m analysis.debt_analytics; see database/sql/analysis/debt_*.sql):

  equity premium   — analysis.debt_equity_premium: each index's
                     earnings yield over the 10Y CGB yield (股债性价比),
                     its rolling 3-year z-score channel and expanding
                     percentile rank.
  stock-bond       — analysis.debt_stock_bond_seesaw: each index's
  see-saw            return against the CGB yield change (股债跷跷板) —
                     rolling correlation / beta per tenor per window,
                     the expanding and the calendar-year correlation.
  curve pca        — analysis.debt_curve_pca: the level / slope /
                     curvature principal components of the treasury
                     curve's daily changes, point-in-time, cumulative
                     scores (+ the slope factor's variance share and the
                     three-factor share).
  carry            — analysis.debt_carry: each CGB tenor's carry over the
                     DR007 fixing, one-year roll-down and their sum.
  ncd vs policy    — analysis.debt_ncd_policy_spread: the 1Y NCD yields
                     against the MLF and 7D OMO policy rates.

Serves GET /api/analysis/debt/* (the Analysis "Debt" page).
"""
