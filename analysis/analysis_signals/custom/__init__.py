"""analysis.analysis_signals.custom — the CUSTOM rules tier.

The lightweight signal family behind the Analysis Signals "Custom" page
(/analysis/signals/custom): its own table pair
(analysis_signals.custom_rules + custom_signals, modelled on the signal
tier's signal_rules + history_signals) and its own module — the
valuation/risks tier shape, NOT a SIGNAL_FAMILY_ENTRIES entry (the
shared signal_rules / history_signals write path is untouched).

Run via ``python -m analysis.analysis_signals.custom``. Fired AS
DEFINED: the rule triggers exactly as its definition names — no
trend/regime cell split, no measured gate or pooled verdict; the
measured evidence rides custom_rules.rule_params.performance and is
informational. See config.py for the rule vocabulary and engine.py for
the compute (the ONE sanctioned host-numpy boundary is the stretch
walk-back grid).
"""
