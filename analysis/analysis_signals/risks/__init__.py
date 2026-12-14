"""Signals Risks pipeline (analysis.analysis_signals.risks) — the
Analysis Signals 'Risks' page's substrate (analysis_signals.risk), its
rule layer (analysis_signals.risk_rules) and its dated forecast runs
(analysis_signals.risk_performance).

Structural twin of analysis.analysis_signals.valuation (2026-12-08):
v1 sets up the MARGIN risk type (risk_type 0 = margin, sub type 0 =
balance) — importing the margin financing balance (融资余额, yuan)
from the margins analytics as its EMA6 (2026-12-12, user-directed
"for analysis signals risk margin, only industry and exchange are
included, remove other scopes" — margin's TWO scopes and no others;
then "for industry, let use stock margin, not etf"):
industry riding analysis.margin_industry_stats' per-member-NORMALIZED
STOCK balance (the stock *_norm side alone — the industry's stock
margin members only) and exchange riding
analysis.exchange_margin_summary's official market-wide rz_balance
totals (codes 'SS' / 'SZ'; no contributing-membership), computing
each curve's own-history trailing percentile rank (756 / min 252,
imported from valuation), and running month-end forward-extreme
forecasts across 1y / 2y / 3y / 5y on both the balance curve and the
underlying price movement curve (exchange has no underlying price
curve — its forecast is the curve target only)."""
