"""The MONEY-FLOW signal family package (analysis.analysis_signals.
engines.signal_families.money_flow, 2026-12-07) — the four volume-
weighted indicators the ma-spread pipeline materializes in
analysis.mov_ave_money_flow as rule cells, EACH its own signal type so
the Short-Term Movs pick strip can disable the ones a security's source
cannot compute:

  _base    the shared RuleEntry shape + the cross / lag building blocks
           + the divergence scan (the package's one host-numpy boundary)
  vwap     VwapEntry    — the rolling / month-anchored VWAP crosses,
           band stretch, bounce and reject (signal_type vwap)
  mfi      MfiEntry     — the Money Flow Index tail grid, failure swing
           and divergence (signal_type mfi)
  cmf      CmfEntry     — the Chaikin Money Flow buffered cross and
           divergence (signal_type cmf)
  ad       AdEntry      — the A/D line divergence, the Chaikin oscillator
           cross and the trend mismatch (signal_type ad)

OHLCV needs: vwap / mfi read turnover only (a close + turnover source
computes them); cmf / ad also the published high/low. Every entry rides
ONE fetch shape (fetch.inputs._money_flow) and the same family shape:
the security itself traded, regime-free + trend split, plain K=5
absorb, ohlcv boost off.
"""
from analysis.analysis_signals.engines.signal_families.money_flow.ad import (
    AdEntry,
)
from analysis.analysis_signals.engines.signal_families.money_flow.cmf import (
    CmfEntry,
)
from analysis.analysis_signals.engines.signal_families.money_flow.mfi import (
    MfiEntry,
)
from analysis.analysis_signals.engines.signal_families.money_flow.vwap import (
    VwapEntry,
)

__all__ = ["AdEntry", "CmfEntry", "MfiEntry", "VwapEntry"]
