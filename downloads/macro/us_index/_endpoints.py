"""Endpoint access layer + multi-source failover adapters for the US
equity index daily-kline downloader (SPX / IXIC / DJI).

Ordered failover chain (tried in priority order; a failed source switches
automatically to the next source, and sources that failed earlier in the
same run are deprioritized for remaining codes):

  1. ``sina`` (primary) — sina US_MinKService.getDailyK
     GET https://stock.finance.sina.com.cn/usstock/api/jsonp_v2.php/
         var%20t=/US_MinKService.getDailyK?symbol=.INX|.IXIC|.DJI
     → full daily OHLCV history from 2004 in ONE atomic GET per index.
  2. ``tencent`` (fallback #1) — Tencent fqkline API
     GET https://web.ifzq.gtimg.cn/appstock/app/fqkline/get
         ?param=us.INX|us.IXIC|us.DJI,day,<beg>,<end>,<count>,qfq
     → JSON ``{"data": {"<sym>": {"day": [[date,open,close,high,low,vol],...]}}}``
     — full daily OHLCV history in ONE atomic GET per index (wire order:
     close precedes high/low).
  3. ``eastmoney`` (fallback #2) — eastmoney push2his kline API
     GET https://push2his.eastmoney.com/api/qt/stock/kline/get
         ?secid=100.SPX|100.NDX|100.DJIA&...&beg=YYYY0101&end=YYYY1231
     → per-year windows; ATOMIC all-years guard — if ANY year fails,
     returns empty so a truncated/holey CSV is never written.

Every source emits the same canonical CSV schema (``date, open, high,
low, close, volume``) into ``temps/us_index/<source>_<code>.csv``;
``builds.us_macro`` merges all present source CSVs by priority.

Anti-bot: every source routes through the shared AntiBotProxy with the
service's external_request_config pacing (base sleep 300 s / 5 min,
jitter 0.5).
"""
from __future__ import annotations

import csv
import json
import logging
import re
from abc import ABC, abstractmethod
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
import requests

from downloads._common import (
    DEFAULT_START_DATE,
    AntiBotProxy,
    antibot_config_for,
    build_headers_with_referer,
)

INDEX_CODES: tuple[str, ...] = ("SPX", "IXIC", "DJI")

# Uniform CSV schema the builds.us_macro pipeline reads.
CSV_COLUMNS = ["date", "open", "high", "low", "close", "volume"]

# The repo-wide backfill horizon (the static.download_range 'archive'
# row's start; code fallback downloads._common.DEFAULT_START_DATE).
DEFAULT_START_YEAR = date.fromisoformat(DEFAULT_START_DATE).year
DEFAULT_DAILY_DAYS = 10    # tiny settled-bar tail for daily incremental


def merge_rows_into_csv(
    out_path: Path,
    new_rows: List[Dict[str, Any]],
    columns: List[str],
    encoding: str = "utf-8-sig",
) -> List[Dict[str, Any]]:
    """Cumulative append-merge by ``date`` into a daily incremental CSV.

    Preserves earlier days already recorded in *out_path* while letting
    *new_rows* update overlapping dates (sorted ascending by date).
    """
    merged: Dict[str, Dict[str, Any]] = {}
    if out_path.exists():
        try:
            with open(out_path, "r", encoding=encoding, newline="") as fh:
                for rec in csv.DictReader(fh):
                    d = (rec.get("date") or "").strip()
                    if len(d) == 10 and d[4] == "-" and d[7] == "-":
                        merged[d] = {c: rec.get(c) for c in columns}
        except OSError:
            pass
    for row in new_rows:
        d = str(row.get("date") or "").strip()
        if len(d) == 10 and d[4] == "-" and d[7] == "-":
            merged[d] = {c: row.get(c) for c in columns}
    ordered = [merged[d] for d in sorted(merged)]
    if ordered:
        frame = pd.DataFrame(ordered, columns=columns)
        frame.to_csv(out_path, index=False, encoding=encoding)
    return ordered


_EST_DATE_RE = re.compile(r"([A-Z][a-z]{2})\s+(\d{1,2})\b")


def sina_us_quote_text_to_rows(text: str) -> Dict[str, List[Dict[str, Any]]]:
    """Parse ``hq.sinajs.cn/list=gb_inx,gb_ixic,gb_dji`` → ``code → [row]``.

    Each line carries: [1] close, [3] Beijing timestamp, [5] open,
    [6] high, [7] low, [10] volume, [25] US Eastern date (e.g.
    ``Dec 2 11:21AM EST``), [29] year.
    """
    sym_to_code = {"gb_inx": "SPX", "gb_ixic": "IXIC", "gb_dji": "DJI"}
    out: Dict[str, List[Dict[str, Any]]] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("var hq_str_"):
            continue
        eq = line.find("=")
        if eq < 0:
            continue
        sym = line[len("var hq_str_"):eq].strip()
        code = sym_to_code.get(sym)
        if not code:
            continue
        q1 = line.find('"', eq)
        q2 = line.rfind('"')
        if q1 < 0 or q2 <= q1:
            continue
        fields = line[q1 + 1:q2].split(",")
        if len(fields) < 11:
            continue
        close = _parse_number(fields[1])
        if close is None:
            continue

        iso = ""
        if len(fields) > 25 and fields[25]:
            m = _EST_DATE_RE.search(fields[25])
            yr_tok = fields[29].strip() if len(fields) > 29 and fields[29].strip().isdigit() else str(date.today().year)
            if m:
                try:
                    iso = datetime.strptime(
                        f"{m.group(1)} {int(m.group(2))} {yr_tok}", "%b %d %Y"
                    ).date().isoformat()
                except ValueError:
                    iso = ""
        if not iso and len(fields) > 3 and len(fields[3]) >= 10:
            iso = _valid_iso_date(fields[3][:10])
        if not iso:
            continue

        out[code] = [{
            "date": iso,
            "open": _parse_number(fields[5]),
            "high": _parse_number(fields[6]),
            "low": _parse_number(fields[7]),
            "close": close,
            "volume": _parse_number(fields[10]),
        }]
    return out


def _parse_number(token: Any) -> Optional[float]:
    """Kline cell → float ('' / '-' / NaN → None; comma-thousands kept)."""
    if token is None:
        return None
    s = str(token).strip().replace(",", "")
    if s in ("", "-", "--", "."):
        return None
    try:
        v = float(s)
    except ValueError:
        return None
    if v != v or v in (float("inf"), float("-inf")):
        return None
    return v


def _valid_iso_date(token: Any) -> str:
    iso = str(token or "").strip()
    if len(iso) != 10 or iso[4] != "-" or iso[7] != "-":
        return ""
    return iso


def sina_kline_text_to_csv_rows(
    text: str,
    *,
    start_year: int = DEFAULT_START_YEAR,
) -> List[Dict[str, Any]]:
    """sina US_MinKService.getDailyK jsonp text → uniform CSV rows."""
    start_idx = text.find("[")
    end_idx = text.rfind("]")
    if start_idx < 0 or end_idx <= start_idx:
        return []
    try:
        raw = json.loads(text[start_idx:end_idx + 1])
    except (ValueError, json.JSONDecodeError):
        return []
    if not isinstance(raw, list):
        return []

    cutoff = f"{start_year:04d}-01-01"
    rows: Dict[str, Dict[str, Any]] = {}
    for item in raw:
        if not isinstance(item, dict):
            continue
        iso = _valid_iso_date(item.get("d"))
        if not iso or iso < cutoff:
            continue
        close = _parse_number(item.get("c"))
        if close is None:
            continue
        rows[iso] = {
            "date": iso,
            "open": _parse_number(item.get("o")),
            "high": _parse_number(item.get("h")),
            "low": _parse_number(item.get("l")),
            "close": close,
            "volume": _parse_number(item.get("v")),
        }
    return [rows[d] for d in sorted(rows)]


def tencent_kline_payload_to_csv_rows(
    payload: Dict[str, Any],
    symbol: str,
    *,
    start_year: int = DEFAULT_START_YEAR,
) -> List[Dict[str, Any]]:
    """Tencent fqkline JSON payload → uniform CSV rows.

    Wire row order is ``[date, open, close, high, low, volume, ...]`` —
    close precedes high/low.
    """
    data = payload.get("data")
    if not isinstance(data, dict):
        return []
    slot = data.get(symbol)
    if not isinstance(slot, dict):
        return []
    bars = slot.get("day") or slot.get("qfqday") or []
    if not isinstance(bars, list):
        return []

    cutoff = f"{start_year:04d}-01-01"
    rows: Dict[str, Dict[str, Any]] = {}
    for item in bars:
        if not isinstance(item, list) or len(item) < 6:
            continue
        iso = _valid_iso_date(item[0])
        if not iso or iso < cutoff:
            continue
        close = _parse_number(item[2])
        if close is None:
            continue
        rows[iso] = {
            "date": iso,
            "open": _parse_number(item[1]),
            "high": _parse_number(item[3]),   # wire order: open, close, high, low
            "low": _parse_number(item[4]),
            "close": close,
            "volume": _parse_number(item[5]),
        }
    return [rows[d] for d in sorted(rows)]


def eastmoney_kline_payload_to_csv_rows(
    payload: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """eastmoney kline payload → uniform CSV rows.

    Wire row order is ``date,open,close,high,low,volume``.
    """
    data = payload.get("data") or {}
    raw = data.get("klines") or []
    rows: Dict[str, Dict[str, Any]] = {}
    for item in raw:
        if not isinstance(item, str):
            continue
        cells = item.split(",")
        if len(cells) < 6:
            continue
        iso = _valid_iso_date(cells[0])
        if not iso:
            continue
        close = _parse_number(cells[2])
        if close is None:
            continue
        rows[iso] = {
            "date": iso,
            "open": _parse_number(cells[1]),
            "high": _parse_number(cells[3]),
            "low": _parse_number(cells[4]),
            "close": close,
            "volume": _parse_number(cells[5]),
        }
    return [rows[d] for d in sorted(rows)]


class UsIndexSource(ABC):
    """Base contract for one US equity index data source."""

    name: str = ""

    def csv_stem(self, code: str) -> str:
        return f"{self.name}_{code.lower()}"

    @abstractmethod
    def fetch(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        code: str,
        start_year: int,
        service: str,
        logger: Optional[logging.Logger] = None,
    ) -> List[Dict[str, Any]]:
        """Fetch full history from *start_year* for *code*.

        Returns canonical CSV row dicts ascending by date, or ``[]`` on
        failure (callers switch to the next fallback source when empty).
        """


class SinaUsIndexSource(UsIndexSource):
    """Primary source — sina US_MinKService.getDailyK (1 GET per index)."""

    name = "sina"
    SYMBOLS: Dict[str, str] = {
        "SPX": ".INX",
        "IXIC": ".IXIC",
        "DJI": ".DJI",
    }

    def fetch(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        code: str,
        start_year: int,
        service: str,
        logger: Optional[logging.Logger] = None,
    ) -> List[Dict[str, Any]]:
        from downloads._common import service_urls

        symbol = self.SYMBOLS.get(code)
        if not symbol:
            return []
        urls = service_urls(service)
        headers = build_headers_with_referer(
            urls["sina_us_page"],
            extra={"Accept": "*/*"},
        )
        resp = proxy.get(
            session,
            urls["sina_us_kline"],
            params={"symbol": symbol},
            headers=headers,
            logger=logger,
            log_tag=f"[sina {symbol}]",
        )
        if resp is None or resp.status_code != 200:
            return []
        return sina_kline_text_to_csv_rows(resp.text, start_year=start_year)


class TencentUsIndexSource(UsIndexSource):
    """Fallback #1 — Tencent fqkline API (1 GET per index)."""

    name = "tencent"
    SYMBOLS: Dict[str, str] = {
        "SPX": "us.INX",
        "IXIC": "us.IXIC",
        "DJI": "us.DJI",
    }

    # Tencent fqkline rejects bar limits > 2000 with "param error"; chunk
    # into 7-year windows (~1,760 trading days each) so 2020–2026 is 1 GET
    # and longer spans remain atomic without exceeding the 2000-bar cap.
    MAX_BARS_PER_WINDOW = 2000
    YEARS_PER_WINDOW = 7

    def fetch(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        code: str,
        start_year: int,
        service: str,
        logger: Optional[logging.Logger] = None,
    ) -> List[Dict[str, Any]]:
        from downloads._common import service_urls

        symbol = self.SYMBOLS.get(code)
        if not symbol:
            return []
        urls = service_urls(service)
        end_year = date.today().year
        headers = build_headers_with_referer(
            urls["tencent_quote_page"],
            extra={"Accept": "application/json, text/plain, */*"},
        )
        merged: Dict[str, Dict[str, Any]] = {}
        win_start = start_year
        while win_start <= end_year:
            win_end = min(end_year, win_start + self.YEARS_PER_WINDOW - 1)
            resp = proxy.get(
                session,
                urls["tencent_kline"],
                params={
                    "param": (
                        f"{symbol},day,{win_start:04d}-01-01,"
                        f"{win_end:04d}-12-31,{self.MAX_BARS_PER_WINDOW},qfq"
                    ),
                },
                headers=headers,
                logger=logger,
                log_tag=f"[tencent {symbol} {win_start}-{win_end}]",
            )
            if resp is None or resp.status_code != 200:
                return []
            try:
                payload = resp.json()
            except (ValueError, json.JSONDecodeError):
                return []
            if not isinstance(payload, dict):
                return []
            win_rows = tencent_kline_payload_to_csv_rows(
                payload, symbol, start_year=start_year)
            if not win_rows:
                return []
            for row in win_rows:
                merged[row["date"]] = row
            win_start = win_end + 1
        return [merged[d] for d in sorted(merged)]


class EastmoneyUsIndexSource(UsIndexSource):
    """Fallback #2 — eastmoney push2his kline API (per-year, atomic guard)."""

    name = "eastmoney"
    SYMBOLS: Dict[str, str] = {
        "SPX": "100.SPX",
        "IXIC": "100.NDX",
        "DJI": "100.DJIA",
    }

    def fetch(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        code: str,
        start_year: int,
        service: str,
        logger: Optional[logging.Logger] = None,
    ) -> List[Dict[str, Any]]:
        from downloads._common import service_urls

        secid = self.SYMBOLS.get(code)
        if not secid:
            return []
        urls = service_urls(service)
        headers = build_headers_with_referer(
            urls["eastmoney_quote_page"],
            extra={"Accept": "application/json, text/plain, */*"},
        )
        merged: Dict[str, Dict[str, Any]] = {}
        current_year = date.today().year
        for year in range(start_year, current_year + 1):
            resp = proxy.get(
                session,
                urls["eastmoney_kline"],
                params={
                    "secid": secid,
                    "fields1": "f1,f2,f3,f4,f5,f6",
                    "fields2": "f51,f52,f53,f54,f55,f56",
                    "klt": "101",
                    "fqt": "0",
                    "beg": f"{year}0101",
                    "end": f"{year}1231",
                },
                headers=headers,
                logger=logger,
                log_tag=f"[eastmoney {secid} {year}]",
            )
            if resp is None or resp.status_code != 200:
                if logger is not None:
                    logger.warning(
                        "[eastmoney %s %d] year failed — aborting to "
                        "prevent partial CSV overwrite", secid, year)
                return []
            try:
                payload = resp.json()
            except (ValueError, json.JSONDecodeError):
                return []
            if not isinstance(payload, dict):
                return []
            year_rows = eastmoney_kline_payload_to_csv_rows(payload)
            if not year_rows:
                return []
            for row in year_rows:
                merged[row["date"]] = row
        return [merged[d] for d in sorted(merged)]


class TencentDailyUsIndexSource(UsIndexSource):
    """Primary daily incremental source — Tencent tiny settled-bar tail
    (``param=us.<sym>,day,,,<days>,qfq``, ~1.8 KB per index, settled
    daily OHLCV bars; intentionally distinct from the Sina archive)."""

    name = "tencent_daily"
    SYMBOLS: Dict[str, str] = TencentUsIndexSource.SYMBOLS

    def __init__(self, days: int = DEFAULT_DAILY_DAYS) -> None:
        self.days = max(1, min(days, 60))

    def csv_stem(self, code: str) -> str:
        return f"tencent_daily_{code.lower()}"

    def fetch(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        code: str,
        start_year: int,
        service: str,
        logger: Optional[logging.Logger] = None,
    ) -> List[Dict[str, Any]]:
        from downloads._common import service_urls

        symbol = self.SYMBOLS.get(code)
        if not symbol:
            return []
        urls = service_urls(service)
        headers = build_headers_with_referer(
            urls["tencent_quote_page"],
            extra={"Accept": "application/json, text/plain, */*"},
        )
        resp = proxy.get(
            session,
            urls["tencent_kline"],
            params={"param": f"{symbol},day,,,{self.days},qfq"},
            headers=headers,
            logger=logger,
            log_tag=f"[tencent-1d {symbol}]",
        )
        if resp is None or resp.status_code != 200:
            return []
        try:
            payload = resp.json()
        except (ValueError, json.JSONDecodeError):
            return []
        if not isinstance(payload, dict):
            return []
        return tencent_kline_payload_to_csv_rows(
            payload, symbol, start_year=start_year)


class SinaQuoteDailyUsIndexSource(UsIndexSource):
    """Fallback #1 daily incremental — Sina 1-day batch quote
    (``hq.sinajs.cn/list=gb_inx,gb_ixic,gb_dji``, ONE 800 B GET for all 3)."""

    name = "sina_quote"

    def __init__(self) -> None:
        self._cached: Optional[Dict[str, List[Dict[str, Any]]]] = None

    def csv_stem(self, code: str) -> str:
        return f"sina_daily_{code.lower()}"

    def fetch(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        code: str,
        start_year: int,
        service: str,
        logger: Optional[logging.Logger] = None,
    ) -> List[Dict[str, Any]]:
        from downloads._common import service_urls

        if self._cached is None:
            urls = service_urls(service)
            headers = build_headers_with_referer(
                urls["sina_us_page"],
                extra={"Accept": "*/*"},
            )
            resp = proxy.get(
                session,
                urls["sina_hq_url"].format(symbols="gb_inx,gb_ixic,gb_dji"),
                headers=headers,
                add_random_param=False,
                logger=logger,
                log_tag="[sina-hq us_index]",
            )
            if resp is None or resp.status_code != 200:
                self._cached = {}
            else:
                resp.encoding = "gbk"
                self._cached = sina_us_quote_text_to_rows(resp.text)
        return list(self._cached.get(code) or [])


class SinaTailUsIndexSource(UsIndexSource):
    """Fallback #2 daily incremental — last *days* bars of Sina full kline."""

    name = "sina_tail"

    def __init__(self, days: int = DEFAULT_DAILY_DAYS) -> None:
        self.days = max(1, days)
        self._full = SinaUsIndexSource()

    def csv_stem(self, code: str) -> str:
        return f"sina_daily_{code.lower()}"

    def fetch(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        code: str,
        start_year: int,
        service: str,
        logger: Optional[logging.Logger] = None,
    ) -> List[Dict[str, Any]]:
        rows = self._full.fetch(
            session, proxy, code, start_year, service, logger=logger)
        return rows[-self.days:] if rows else []


DEFAULT_SOURCES: tuple[UsIndexSource, ...] = (
    SinaUsIndexSource(),
    TencentUsIndexSource(),
    EastmoneyUsIndexSource(),
)
SOURCE_BY_NAME: Dict[str, UsIndexSource] = {s.name: s for s in DEFAULT_SOURCES}

DAILY_SOURCE_NAMES: tuple[str, ...] = ("tencent_daily", "sina_quote", "sina_tail")


class UsIndexEndpoints:
    """Factory / proxy builder for the US index multi-source downloader."""

    def build_proxy(
        self, service: str, sleep_sec: Optional[float] = None,
    ) -> AntiBotProxy:
        """AntiBotProxy over the service's external_request_config row
        (a non-None *sleep_sec* overrides only the base sleep)."""
        if sleep_sec is None:
            return AntiBotProxy(service=service)
        return AntiBotProxy(
            replace(antibot_config_for(service), base_sleep_sec=sleep_sec),
            service=service,
        )

    def resolve_sources(
        self, source_name: Optional[str] = None,
    ) -> List[UsIndexSource]:
        """Return the ordered archive source chain (or a pinned source)."""
        if not source_name:
            return list(DEFAULT_SOURCES)
        src = SOURCE_BY_NAME.get(source_name.strip().lower())
        if src is None:
            valid = ", ".join(SOURCE_BY_NAME)
            raise ValueError(
                f"Unknown US index archive source '{source_name}' (valid: {valid})")
        return [src]

    def resolve_daily_sources(
        self,
        source_name: Optional[str] = None,
        *,
        days: int = DEFAULT_DAILY_DAYS,
    ) -> List[UsIndexSource]:
        """Return the ordered 1-day/tail incremental source chain."""
        by_name: Dict[str, UsIndexSource] = {
            "tencent_daily": TencentDailyUsIndexSource(days=days),
            "sina_quote": SinaQuoteDailyUsIndexSource(),
            "sina_tail": SinaTailUsIndexSource(days=days),
        }
        if not source_name:
            return [by_name[n] for n in DAILY_SOURCE_NAMES]
        src = by_name.get(source_name.strip().lower())
        if src is None:
            valid = ", ".join(by_name)
            raise ValueError(
                f"Unknown US index daily source '{source_name}' (valid: {valid})")
        return [src]
