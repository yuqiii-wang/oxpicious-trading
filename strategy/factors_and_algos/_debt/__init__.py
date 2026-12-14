"""Debt Roof/Floor Trendlines signal algos (``strategy.factors_and_algos._debt``).

Isolated package mirroring ``_oracle/``: implements the three strictly-causal
ChinaBond yield-curve Roof/Floor Trendlines signal rules (matching
``data_viz/src/analysis/pages/Debt/chartOption/curveSignalOption.ts`` verbatim
and obeying the house debt axiom: yield HIGH -> BUY, yield LOW -> SELL):

  - ``debt_rf_reject``           60d OLS channel roof rejection / floor bounce
  - ``debt_rf_touch``            60d OLS channel roof (>=85%) / floor (<=15%) entry
  - ``debt_rf_trendline_reject`` 120d anchor trendline rejection / floor bounce

Backtest fills and P&L run on the par-bond constant-duration total-return
price image (``strategy._common.debt_series``), while ``signal_value`` carries
the event-day yield (%) and ``signal_reason`` explains the trigger in yield
and band-position terms.
"""
from strategy.factors_and_algos._debt.algo import (
    DEBT_RF_ALGO_NAMES,
    DebtRfRejectAlgo,
    DebtRfTouchAlgo,
    DebtRfTrendlineRejectAlgo,
    DebtRoofFloorAlgoBase,
    RF_RULE_FLOOR_ZONE,
    RF_RULE_ROOF_ZONE,
    RF_RULE_SLOPE_LOOKBACK,
    RF_RULE_WARMUP_ROWS,
    evaluate_curve_rf_arrays,
)

__all__ = [
    "DEBT_RF_ALGO_NAMES",
    "DebtRoofFloorAlgoBase",
    "DebtRfRejectAlgo",
    "DebtRfTouchAlgo",
    "DebtRfTrendlineRejectAlgo",
    "RF_RULE_FLOOR_ZONE",
    "RF_RULE_ROOF_ZONE",
    "RF_RULE_SLOPE_LOOKBACK",
    "RF_RULE_WARMUP_ROWS",
    "evaluate_curve_rf_arrays",
]
