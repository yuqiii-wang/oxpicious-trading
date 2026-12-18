"""Constants and shared setup for the CNINDEX (国证指数) daily archive downloader.

Refreshes ``{code}_history.csv`` under ``temps/cnindex_archive`` (the
CSIndex-schema daily records ``builds.index.daily.loaders.load_cnindex_history``
reads) for CNINDEX-published indices that NO other source covers —
csindex.com.cn returns empty exports for them (verified 2026-09-25:
header-only 1m and from2020 files) and the SZSE trend export does not
carry them.

API: https://hq.cnindex.com.cn/market/market/getIndexDailyData
  GET params: indexCode
  Response: {"code": 200, "data": {"indexCode", "indexName", "item",
             "data": [ [timestamp, current, high, open, low, close, chg,
                        percent, amount, volume, avg], ... ]}}
  Full history per call (~5KB/decade); amount in YUAN, volume in SHARES
  (unit-verified 2026-09-25 against the 2026-08-07 archive row:
  amount 747812282826.23 ↔ 成交额 7478.12亿; volume 42117380635 ↔
  42117.38万手 × 1e6).

TREND/ARCHIVE SPLIT (2026-12-17, user-directed "let split archive vs trend
as two processes"): the endpoint URLs / headers / pacing are NOT module
constants any more — :class:`~._api.CnindexApi` resolves them from the
calling process's external_request_config JSON row (``downloads.index.cnindex``
for the daily trend, ``downloads.index.cnindex.archive`` for the once seed).
"""
from __future__ import annotations

from downloads._common import setup_logger

# Service name of the ONCE archive process (the default identity; the
# daily trend process ``downloads.index.cnindex`` passes its own).
SERVICE = "downloads.index.cnindex.archive"

# CNINDEX-published indices not covered by csindex/SZSE/SSE sources.
#   399303 = 国证2000, 399311 = 国证1000, 399310 = 国证A50
CNINDEX_ARCHIVE_CODES = ["399303", "399310", "399311"]

# Retry backoff for the content-freshness gate (runner.py): when a code's
# history CSV lacks the newest publishable session, the daily history is
# re-fetched at most once per this many hours.
REFETCH_MIN_INTERVAL_HOURS = 6.0

logger = setup_logger("cnindex_archive")
