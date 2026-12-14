"""analysis.analysis_signals.valuation — the Signals Valuation page's substrate + rules +
evaluation.

Per-(sec_type, code, date, valuation_type) valuation level + the level's
own-history trailing percentile rank -> ``analysis_signals.valuation``. Every
valuation RULE reads its VALUATION CURVE off this table: a rule is a
(valuation_type, valuation_sub_type) pair in ``analysis_signals.valuation_rules``
(the rules step) and its document names the column its curve reads, its
two SIDES (cheap / expensive — valuation does not trigger buy/sell) and
its forward-extremes evaluation. The page is modelled on Short-Term Movs
— the rules sit above the chart, the performance history below it.

Valuation types (static.label_dim domain 'valuation_type'):
  0 pe              — raw PE, source analysis.pe (the equity scopes
                      etf / index / stock / industry);
  1 spread_treasury — credit yield minus the same-tenor treasury, bp
                      (stats.debt_credit_curve.spread_pct; cgb has no
                      rows — spread to its own curve is degenerate);
  2 spread_policy   — yield minus the OMO policy step rate, bp (the
                      PolicyBoundStep P semantics, imported verbatim).

A row exists wherever the LEVEL is defined; the trailing rank is NULL
inside the warm-up head.

THE RUN HISTORY IS A FORECAST MADE ON A HISTORY DATE
(``analysis.analysis_signals.valuation.evaluation`` -> ``analysis_signals.valuation_performance``,
user-directed 2026-12-06 "for evaluation, let do 1y, 2y, 3y, 5y forecast
the highs and lows" / "just evaluate the curve highs/lows even if it is
based on benchmark offset, rather than src underlying movement curves" /
"do evaluation with a stride of month end"; 2026-12-07 "add another dim
for underlying curve not pe no benchmark the curve 1,2,3,5 year highs
and lows", then "the history run is for on a history date to do
forecast" / "remove legacy lookback implementation" / "ok to set empty if
less than one month"): a run stands on each MONTH END of the rule's own
curve and states, per TARGET and horizon, the forward HIGH / LOW the
target curve reaches over the next horizon rows after that date — TWO
TARGETS: the rule's OWN CURVE (the PE level, no benchmark; a spread
level, a benchmark offset) and the security's UNDERLYING movement curve,
NO benchmark (the raw close / the industry composite, the source
daily-change chain on etf / stock, the raw yield on debt). A run records
which side was in force on its date; a forecast is realized once its
horizon has elapsed, live before that, EMPTY while fewer than one month
(21 rows) follows the date. The zone-entry statistics (a look back at
each side's matured entries) were removed 2026-12-07.
"""
