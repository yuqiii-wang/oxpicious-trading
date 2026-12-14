"""The ORACLE mode package — the hindsight strategy tier's algo module
(2026-11-19; dedicated optimizer DEMISED 2026-11-21; NOT TRAINED since
2026-12-10).

``python -m strategy.singleton_trading --algo oracle`` (Run Strategy)
resolves this package's ``ALGO`` singleton through the algo registry.
Everything oracle-mode-specific lives in
:mod:`strategy.factors_and_algos._oracle.algo` — see its module
docstring for the hindsight disclosure and the swing-proportional
confidence design. The replay's confidence scaling
(:mod:`._oracle.scaling`) completes the package (the shadow-book
amplification, :mod:`._oracle.amplify`, was REMOVED 2026-12-09 with
the signal-amplification feature cleanup — user-directed).

Nothing optimizes the oracle: the former dedicated optimization engine
(``optimizer.py`` + ``python -m strategy.factors_and_algos._oracle``,
the hand-pinned champion convention) is DEMISED (2026-11-21,
user-directed), and the kernel trainer (``_kernel.train``,
2026-12-12) REJECTS oracle — it trains the convolution kernels of a
mixed signal-family portfolio (at least two families; oracle is never
blended). The replay runs on the algo's ``DEFAULT_PARAMS``; a
hand-authored ``algo_configs`` row may still set the scaling knobs.
"""
from strategy.factors_and_algos._oracle.algo import OracleSignalAlgo
from strategy.factors_and_algos._oracle.scaling import (
    ConfidenceScale,
    ConfidenceScaleCfg,
)

__all__ = [
    "OracleSignalAlgo",
    "ALGO",
    "ConfidenceScale",
    "ConfidenceScaleCfg",
]

# The registry's contract: one ALGO singleton per package.
ALGO = OracleSignalAlgo()
