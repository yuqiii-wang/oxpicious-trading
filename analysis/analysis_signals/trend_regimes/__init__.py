"""Trends & Regimes pipeline (analysis.analysis_signals.trend_regimes) — the
rule layer of the Analysis Signals 'Trends & Regimes' page
(analysis_signals.trend_regimes_rules).

The page DESCRIBES THE DAY SIGNAL META (2026-12-14, user-directed "in
analysis signal add a new card metadata, which is to describe the day
signal meta"; the tier renamed to Trends & Regimes 2026-12-16): the
per-(security, day) CONTEXT states the signal rules split on or read
beside their trigger. Two trend-regime rules ship:

  trend_regimes      — the price TREND (analysis.trend_days: top /
                       bottom / rise / fall / unknown) and the MARKET
                       REGIME (stats.market_regimes: calm / hot / panic /
                       quiet) — the (trend, regime) pair every signal rule
                       cell's key carries;
  ma_chain_alignment — the five-leg MA-chain alignment (analysis.
                       mov_ave_spreads_detail.alignment_state: bearish /
                       mixed / bullish, with its 0..5 score).

BOTH HAVE EXISTING DATA: the underlying stores are IMPORTED as the
display's source and NEVER RECOMPUTED — this tier owns no substrate
table and computes nothing; its only write is the rule DOCUMENTS (the
valuation rules' shape: analysis.analysis_signals.valuation.rules), and
the page reads the owning pipelines' tables straight through the API's
sql views."""
