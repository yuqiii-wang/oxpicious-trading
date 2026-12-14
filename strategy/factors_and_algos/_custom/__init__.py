"""strategy.factors_and_algos._custom — the custom rules as a signal
family.

A pluggable signal algo implementing
:class:`strategy.factors_and_algos._algo.AnalysisSignalAlgoBase`: the
Analysis Signals "Custom" page's fires are PICKED UP from
``analysis_signals.custom_signals``, never recomputed here. The family
joins a mixed portfolio's GATE KERNEL at t only — never the history lag
kernels (a today-only family). See ``algo.py`` for the pickup contract.

Public surface (consumed via
``strategy.factors_and_algos.get_algo("custom")`` — returns the ``ALGO``
singleton instance):

  - ALGO                       — singleton CustomSignalAlgo instance
  - fetch_signal_data(conn, sec_type, codes[, bars]) -> DataFrame
  - apply_signals(df, params) -> DataFrame                  (inherited)
  - build_signal_reason(row, side, params, confidence) -> str
  - run_backtest(df, params, sec_type, codes) -> list[dict]   (inherited)
  - compute_daily_rows(...)                                   (inherited)
  - DEFAULT_PARAMS, REQUIRED_COLUMNS, ALGO_PARAM_KEYS, build_params
"""
from __future__ import annotations

from strategy.factors_and_algos._custom.algo import (  # noqa: F401
    ALGO,
    CustomSignalAlgo,
)

# Backward-compat module-level re-exports (delegating to the ALGO
# singleton), the macd package's shape.
ALGO_NAME = ALGO.ALGO_NAME
POSITION_AWARE = ALGO.POSITION_AWARE
DEFAULT_PARAMS = ALGO.DEFAULT_PARAMS
REQUIRED_COLUMNS = ALGO.REQUIRED_COLUMNS
ALGO_PARAM_KEYS = ALGO.ALGO_PARAM_KEYS
build_params = ALGO.build_params
apply_signals = ALGO.apply_signals
build_signal_reason = ALGO.build_signal_reason
fetch_signal_data = ALGO.fetch_signal_data

__all__ = ["ALGO", "ALGO_NAME", "CustomSignalAlgo"]
