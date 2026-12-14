"""Compute steps for analysis.analysis_signals.risks:
  margin_risk      — per-scope margin financing balance level +
                     own-history trailing percentile rank ->
                     analysis_signals.risk (sub type balance).
  roof_floor_gap   — the ma-spread roof/floor range position (risk_type
                     1, ONE sub-type rule per day range —
                     config.POSITION_RULES: range_position_60d / 120d /
                     252d / 504d; the 2026-12-13 split that mapped the
                     slope family's ranges) -> analysis_signals.risk.
  roof_floor_slope — the family's signed slope gauge (risk_type 1, ONE
                     sub-type rule per day range — config.SLOPE_RULES):
                     the pace off the active extreme (climbing off the
                     floor in the upper half of the range, the negated
                     fall off the roof below it) ->
                     analysis_signals.risk.
  forward_extremes — RisksForwardExtremesStep subclassing valuation's
                     ForwardExtremesStep with the risk_* label maps ->
                     analysis_signals.risk_performance."""
