"""Data definitions for the SZSE stock report downloader."""
from downloads.stock.szse.reports.data_definitions.stock_report import (  # noqa: F401
    EXCLUDE_TITLE_TOKENS,
    PERIOD_PATTERNS,
    RE_YEAR,
    StockReport,
)

__all__ = ["EXCLUDE_TITLE_TOKENS", "PERIOD_PATTERNS", "RE_YEAR", "StockReport"]
