"""analysis.signals_monthly — the MONTHLY analysis-signal rules review
(the ``analysis_monthly`` tier's second step, 2026-12-08).

The nightly ``analysis.analysis_signals`` run keeps the rules tier
current incrementally under the rules as they stand; THIS pass (the
``analysis.signals_monthly`` wrapper) asks whether each family's rule
definition still IS what the stored rules + history performance were
built under, and reruns the FULL history performance (--force) of the
families whose definition changed. Mechanics in ``state.py``; the CLI
entry is ``__main__.py``.
"""
