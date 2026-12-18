"""CNINDEX daily-history API fetch (hq.cnindex.com.cn getIndexDailyData).

Code motion only (2026-11-07): the former ``fetch_daily_data`` function is
now the method of the same name on :class:`CnindexApi` (body verbatim);
the pure ``ms_to_date``/``to_float`` helpers and the COL_* daily-bar
column indices stay module-level.

TREND/ARCHIVE SPLIT (2026-12-17): the endpoint URL / request headers are
resolved per service identity at construction — the daily trend process
(``downloads.index.cnindex``) and the once archive seed
(``downloads.index.cnindex.archive``) each read their own
external_request_config JSON row.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, Optional, Tuple

from downloads._common import (
    COMMON_BASE_HEADERS,
    AntiBotProxy,
    service_urls,
)

from ._config import SERVICE

# Daily-bar array column indices:
#   [timestamp, current, high, open, low, close, chg, percent, amount,
#    volume, avg]
COL_TIMESTAMP = 0
COL_CURRENT = 1
COL_HIGH = 2
COL_OPEN = 3
COL_LOW = 4
COL_CLOSE = 5
COL_CHG = 6
COL_PERCENT = 7
COL_AMOUNT = 8
COL_VOLUME = 9


def ms_to_date(ms: Any) -> Optional[date]:
    """Convert epoch milliseconds to a date.

    Daily bars are stamped at the session day (00:00 UTC / 08:00 CST), so
    the naive host-local conversion lands on the session date for both UTC
    and CST hosts.
    """
    if ms is None:
        return None
    try:
        return datetime.fromtimestamp(int(ms) / 1000).date()
    except (ValueError, TypeError, OSError):
        return None


def to_float(val: Any) -> Optional[float]:
    """Safely convert a value to float, returning None on failure."""
    if val is None:
        return None
    try:
        f = float(val)
        return f if f == f else None  # NaN check (NaN != NaN)
    except (ValueError, TypeError):
        return None


class CnindexApi:
    """CNINDEX daily-history API scope — the former ``fetch_daily_data``
    function is the method of the same name (same signature and body
    verbatim); the endpoint URL / request headers resolve from the
    service's external_request_config JSON row at construction, the
    pacing proxy stays a per-call argument / lazily built exactly as
    before."""

    def __init__(self, service: str = SERVICE) -> None:
        self.service = service
        # Endpoint URLs — the service's external_request_config JSON row
        # (urls object) is the single source; a missing role raises at the
        # point of use.
        urls = service_urls(service)
        self.daily_api = urls["cnindex_daily_api"]
        headers: Dict[str, str] = dict(COMMON_BASE_HEADERS)
        headers["Accept"] = "application/json, text/plain, */*"
        headers["Referer"] = urls["referer"]
        self.headers = headers

    def fetch_daily_data(
        self,
        session,
        code: str,
        proxy: Optional[AntiBotProxy] = None,
    ) -> Optional[Tuple[str, list]]:
        """Fetch the FULL daily history for one index code from cnindex.com.cn.

        Returns (index_name, bars) where *bars* is the raw daily-bar array
        ([timestamp, current, high, open, low, close, chg, percent, amount,
        volume, avg] rows, oldest first), or None on failure.
        """
        if proxy is None:
            # Pacing (sleep/jitter/timeouts/toggles) from the service's
            # external_request_config JSON row.
            proxy = AntiBotProxy(service=self.service)

        resp = proxy.get(
            session,
            self.daily_api,
            params={"indexCode": code},
            headers=self.headers,
        )
        if resp is None:
            return None

        try:
            result = resp.json()
        except (ValueError, TypeError):
            return None

        if not result or result.get("code") != 200:
            return None

        data = result.get("data") or {}
        bars = data.get("data") or []
        index_name = data.get("indexName") or code
        return index_name, bars
