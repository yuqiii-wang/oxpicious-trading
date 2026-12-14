"""Macro Analytics — the US / global → CN macro transmission analytics
behind the Analysis app's Composites "Macro" card
(/analysis/composites/macro): four derived tables, one pipeline run
(python -m analysis.macro_analytics; see database/sql/analysis/
macro_*.sql; the study behind them is the 2026-12-05 macro regions
knowledge guide, docs/macro_regions_knowledge_guide_2026-12-05.md):

  overnight pass-through — analysis.macro_overnight_passthrough: each
                     index's open gap / day / open→close return against
                     the US / global overnight window (the sessions
                     labelled in [prev bar date, date) — the information
                     known at the CN open): rolling / expanding /
                     calendar-year corr and beta per driver, and the 2s10s
                     curve lead record (隔夜外盘传导).
  market regime      — analysis.macro_market_regime: per calendar
                     half-year, whether the pass-through worked — the
                     cross-index medians of the within-period
                     correlations, the rates pass-through, the CN
                     realized-vol regime, the US / global co-movements
                     (外盘传导机制).
  market daily       — analysis.macro_market_daily: per ChinaBond curve
                     date, the overnight moves into the CN day, the CGB
                     changes, the rolling US → CN 10Y rates pass-through,
                     the COMEX → SGE gold / silver pass-through, the
                     CN-US spread and the liquidity gauges.
  policy events      — analysis.macro_policy_events: each 7D OMO rate
                     step with the CGB 10Y and the CN equity universe's
                     answer over the event day and the next 20 / 60
                     sessions (逆回购降息事件).

Serves GET /api/analysis/macro/* (the Commons "Macro" page).
"""
