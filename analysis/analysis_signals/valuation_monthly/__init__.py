"""analysis.analysis_signals.valuation_monthly — the analysis_monthly tier's step: the
MONTHLY review of the premium valuation curves (equity-bond premium
股债性价比 / the reverse bond-equity premium 债股性价比). The gate
decides force-vs-incremental from the tracked rules fingerprints
(state.py), spawns the scoped child ``analysis.analysis_signals.valuation`` run, and
captures the fingerprints after a successful child. See
``analysis/analysis_signals/valuation_monthly/__main__.py`` for the design contract."""
