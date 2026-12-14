"""StockReport — data definition for the SZSE stock report downloader.

The model + title classifiers live in
``downloads._common.data_definitions.stock_report`` (shared with the
SSE fund-report downloader); this module re-exports them so the
package-local import path stays stable.
"""
from __future__ import annotations

from downloads._common.data_definitions.stock_report import (  # noqa: F401
    EXCLUDE_TITLE_TOKENS,
    PERIOD_PATTERNS,
    RE_YEAR,
    StockReport,
)

__all__ = ["EXCLUDE_TITLE_TOKENS", "PERIOD_PATTERNS", "RE_YEAR", "StockReport"]
