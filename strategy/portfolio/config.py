"""Portfolio-sync config — the classification rule's named constants.

The 4-category classification (study temp_scripts/portfolio_class_study.py,
2026-12-10 — user direction: banks / utilities / 红利 / benchmark broad
indices must land defensive; STAR / GEM / CSI500 growth must not):

- **Debt first** (classification-driven, no thresholds): sec_type='debt'
  codes bucket by ``static.debt_classification.sector_id`` of the code's
  curve (RATES = cgb treasury; CREDIT = mtn/lgbv/t2/ncd credit); bond ETFs
  bucket by their ``stats.sec_classification`` industry (DEBT_TREASURY
  treasury; the other DEBT_* credit) and never enter the equity rule.
- **Equity score rule**: per code, vol_ann = trailing-252-row annualized
  close-to-close vol (%) — the analysis.volatility hv formula, min 60
  rows — percentile-ranked within the sec_type's classified universe;
  pe = latest analysis.pe_codes.latest_pe likewise ranked (missing PE
  counts as the median).  defensive score = 0.5*(1-vol_pct) +
  0.5*(1-pe_pct); >= threshold lands equity_defensive, everything else
  (including a missing vol) lands equity_high_vol — the split is
  exhaustive.

Measured anchors at the shipped threshold 0.60: 000001 (SSE Composite)
0.73, 000015 红利 0.84, 000016 0.81, 000300 0.70 → defensive; 000688 STAR
0.05, 399006 GEM 0.33, 000905 CSI500 0.37 → high-vol.
"""
from __future__ import annotations

from pydantic import BaseModel

# static.label_dim 'portfolio_mode' (mirrors _common.labels)
MODE_SINGLETON = 0
MODE_PAIRS = 1
MODE_MULTI = 2
MODE_CODES: dict[str, int] = {"singleton": 0, "pairs": 1, "multi": 2}

# static.label_dim 'portfolio_category' (mirrors _common.labels)
CATEGORY_TREASURY = 0
CATEGORY_CREDIT = 1
CATEGORY_DEFENSIVE = 2
CATEGORY_HIGH_VOL = 3

# The oracle (perfect-foresight hindsight replay) never ranks in the
# Portfolio list (user-directed 2026-12-10 "in portfolio remove oracle
# related"): oracle runs are solo-only — strategy_name 'oracle' /
# 'oracle_ft{N}' (any multi-name selection carrying oracle is rejected at
# parse), so a prefix exclusion drops every oracle run and no
# portfolio:<families> comb can carry one.
ORACLE_STRATEGY_PREFIX = "oracle"

# The Portfolio list mirrors THE SINGLETON STRATEGY only (user-directed
# 2026-12-10 "the strategy in portfolio should be just Singleton, take the
# active one, not individual analysis signals"): the mixed multi-family
# runs whose strategy_name is the portfolio comb ('portfolio:<families>' +
# the _ft{N} suffix — what Run Strategy produces on the Singleton page for
# a multi-family selection). The per-family rows (macd, mov_rsi, ...) are
# the INDIVIDUAL analysis-signal backtests and never rank; among a code's
# active combs the sync takes the newest (a retrained / re-selected comb
# supersedes the old one). The oracle exclusion above is subsumed by this
# include — oracle can never ride a comb.
SINGLETON_STRATEGY_PREFIX = "portfolio:"


class PortfolioClassifyParams(BaseModel):
    """The classification rule's tunables (study-derived; no per-run
    search — changing these is a deliberate re-classification)."""

    vol_window_rows: int = 252
    """Trading rows of log returns behind vol_ann (needs window+1 closes)."""

    vol_min_rows: int = 60
    """Minimum trailing rows for a vol reading (younger codes read NULL)."""

    defensive_score_threshold: float = 0.60
    """defensive score >= threshold lands equity_defensive."""

    missing_pe_pctile: float = 0.5
    """The percentile a code without a PE reading contributes to the score."""


CLASSIFY_PARAMS = PortfolioClassifyParams()

# static.debt_classification.sector_id — the treasury / credit split of the
# ChinaBond curves (a debt code is '<curve>_<tenor>'; the curve is its
# underscore prefix)
DEBT_TREASURY_CURVE_SECTORS: frozenset[str] = frozenset({"RATES"})
DEBT_CREDIT_CURVE_SECTORS: frozenset[str] = frozenset({"CREDIT"})

# stats.sec_classification.industry_id — the bond-ETF split (DEBT_* sector)
DEBT_TREASURY_ETF_INDUSTRIES: frozenset[str] = frozenset({"DEBT_TREASURY"})
DEBT_CREDIT_ETF_INDUSTRIES: frozenset[str] = frozenset({
    "DEBT_CORP", "DEBT_CONVERTIBLE", "DEBT_LOCAL", "DEBT_POLICY", "DEBT_GENERAL",
})

EQUITY_SEC_TYPES: tuple[str, ...] = ("index", "etf", "stock")
ALL_SEC_TYPES: tuple[str, ...] = ("index", "etf", "stock", "debt")

# The sec_type smallint codes of analysis.pe_codes (0 etf / 1 index / 2 stock
# — debt carries no PE row)
PE_CODES_SEC_TYPE: dict[str, int] = {"etf": 0, "index": 1, "stock": 2}
