"""strategy.portfolio — the Portfolio tab's data sync.

Classifies the singleton universe into the Portfolio tab's 4 categories
(debt treasury / debt credit / equity defensive / equity high-vol) into
``strategy.portfolio_classification``, and mirrors every ACTIVE baseline
run's performance (total PnL + return, official risk score) into
``strategy.portfolio_performance`` — refreshed on every singleton run via
the ``sync_after_run`` hook (``PortfolioSyncRunner``) and runnable
standalone as ``python -m strategy.portfolio``.

The classification rule + its study anchors live in ``config.py``
(temp_scripts/portfolio_class_study.py, 2026-12-10).
"""
from strategy.portfolio.classify import PortfolioClassifier
from strategy.portfolio.config import (
    ALL_SEC_TYPES,
    CATEGORY_CREDIT,
    CATEGORY_DEFENSIVE,
    CATEGORY_HIGH_VOL,
    CATEGORY_TREASURY,
    CLASSIFY_PARAMS,
    MODE_CODES,
    MODE_MULTI,
    MODE_PAIRS,
    MODE_SINGLETON,
    PortfolioClassifyParams,
)
from strategy.portfolio.data_definitions import (
    PortfolioClassificationRow,
    PortfolioPerformanceRow,
)
from strategy.portfolio.performance import PortfolioPerformanceSync
from strategy.portfolio.runner import PortfolioSyncRunner

__all__ = [
    "ALL_SEC_TYPES",
    "CATEGORY_CREDIT",
    "CATEGORY_DEFENSIVE",
    "CATEGORY_HIGH_VOL",
    "CATEGORY_TREASURY",
    "CLASSIFY_PARAMS",
    "MODE_CODES",
    "MODE_MULTI",
    "MODE_PAIRS",
    "MODE_SINGLETON",
    "PortfolioClassificationRow",
    "PortfolioClassifyParams",
    "PortfolioClassifier",
    "PortfolioPerformanceRow",
    "PortfolioPerformanceSync",
    "PortfolioSyncRunner",
]
