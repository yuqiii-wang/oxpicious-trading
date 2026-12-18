"""The ORACLE MODE package — the hindsight strategy tier's isolated
module set (2026-11-19; restructured into three modules 2026-12-14).

``python -m strategy.singleton_trading --algo oracle`` (Run / Refresh)
resolves this package's ``ALGO`` singleton through the algo registry.

THE MODULE SET (user-directed 2026-12-14: the oracle signal training
model config in strategy singleton is totally different from the
signal families' — it is simply the source signals of the analysis
oracle, each at a gap-proportional confidence — "need to explicitly
isolate the signals and model config and training optimization in
implementation as diff module to ensure no intervention"):

    ``signals.py``  [1] THE SIGNALS — :class:`OracleSignalSource`, the
                    pickup of ``analysis.oracle_signals``: the static
                    pivot stream (a local min takes a BUY, a local max a
                    SELL), each pivot at the analysis tier's own
                    favorable-move grade
    ``config.py``   [2] THE MODEL CONFIG — :class:`OracleModelConfig`,
                    how a pivot becomes the replayed confidence. The
                    default since 2026-12-15 is the COMPOUNDING SWING
                    ACCOUNT (all-in of the whole current wealth at a
                    run's lowest-priced BUY pivot, all-out at its sell
                    pivot, the net-negative swings not taken — the
                    fixed-lot grade curve it replaced stays loadable as
                    ``sizing="units"``)
    ``train/``      [3] THE TRAINING OPTIMIZATION — ``python -m
                    strategy.factors_and_algos._oracle.train``: an
                    EXHAUSTIVE, deterministic replay of every model of
                    the closed space for the HIGHEST PNL / return under
                    the drawdown cap (the inputs are static — nothing
                    is learned), a strict test gate against the
                    production default, the trained ``algo_configs``
                    row, then a real run
    ``algo.py``         the adapter that satisfies ``AlgoBase`` by
                        delegating to [1] and [2]

ISOLATION: the package imports nothing from the kernel machinery
(``_kernel``) and nothing of it is imported there; the oracle is never
blended (a multi-name selection carrying it is rejected at parse; the
kernel trainer rejects it outright). The former dedicated optimizer
(2026-11-20) was demised 2026-11-21 and the trainer-less interim ended
2026-12-14 with ``train/`` — the oracle's own trainer, in its own
module. The shadow-book amplification (``_oracle.amplify``) was REMOVED
2026-12-09 with the signal-amplification feature cleanup.
"""
from __future__ import annotations

# IMPORTANT: this package init is deliberately LAZY (PEP 562 __getattr__)
# — the strategy.factors_and_algos facade's own rule.
#
# ``python -m strategy.factors_and_algos._oracle.train`` executes THIS
# __init__ (and the trainer sub-package's) BEFORE the trainer's
# ``__main__.py`` gets to run its cudf.pandas bootstrap. An eager import
# here (``algo`` → the engine → pandas; ``config`` → pandas) put plain
# pandas in sys.modules ahead of the GPU decision, so cudf.pandas could
# never patch the import — and the fetch's real-ctor seam
# (``pd.DataFrame._fsproxy_slow``) does not exist on an unpatched
# pandas (the first real-stack trainer run, 2026-12-14, died exactly
# there). Keep this module pandas-free at import time.

__all__ = [
    "ALGO",
    "ConfidenceScaleCfg",
    "DEFAULT_ORACLE_MODEL",
    "OracleModelConfig",
    "OracleSignalAlgo",
]

_ALGO_NAMES = {"ALGO", "OracleSignalAlgo"}
_CONFIG_NAMES = {"OracleModelConfig", "ConfidenceScaleCfg",
                 "DEFAULT_ORACLE_MODEL"}


def __getattr__(name: str):
    if name in _ALGO_NAMES:
        from strategy.factors_and_algos._oracle import algo

        return getattr(algo, name)
    if name in _CONFIG_NAMES:
        from strategy.factors_and_algos._oracle import config

        return getattr(config, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
