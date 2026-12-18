"""The oracle trainer's in-memory grading seam — its OWN, isolated from
the Singleton's kernel trainer.

[3 of 3] of the oracle's ISOLATED MODULE SET (``_oracle.signals`` /
``_oracle.config`` / ``_oracle.train``): this package imports NOTHING
from ``_kernel`` — not its evaluation adapter, its loss, its bootstrap,
its ledger store. A change to the kernel trainer's grading can never
move the oracle's, and the reverse; the two share only the neutral
engine (``strategy._trading``), the official risk read
(``strategy._risks``) and the ledger TABLES.

THE STATIC-INPUT REUSE. The oracle's signals and each pivot's grade are
fixed by the analysis tier, so a model config acts on the replay ONLY
through the ``signal_confidence`` column it maps the frame onto. Two
configs whose mapping produces the same column have the same replay to
the last digit — the engine reads nothing else off the signal layer —
so the second one reuses the first one's backtest (:class:`OracleStudy`
memoizes on the column's exact bytes). In the exhaustive grid this is
the common case, not the exception: a floor that never binds, a null
size on a frame with no NULL grade, a curve that leaves every grade
unchanged — each collapses onto the replay it equals.

THE GRADE is the oracle's OWN (since 2026-12-15, user-directed "fix
oracle buy/sell confidence so that its PNL and returns are much
higher"), not a copy of the kernel trainer's: the PNL / RETURN the page
shows — the median per-code annualized return of the model's account,
the summed account PNL as the tiebreak — under one guard, no code's
account drawing down more than 25% of its peak wealth; the official
``compute_risk_seq`` score is the out-of-sample tiebreak, and a
never-trading model ranks worst. The kernel trainer's Calmar rewarded
shrinking the replay; an oracle exists to show what perfect timing is
worth. This module stays pandas-free (the trainer's ``python -m``
bootstrap order — see the package's ``__init__``).
"""
