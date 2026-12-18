"""Endpoint access layer + multi-source failover adapters for the USD
Index (DXY) downloader (stats.us_index code DXY).

Ordered failover chain:

  1. ``sina`` (primary) — sina forex 6 basket pairs + ICE USDX formula
     (``vip.stock.finance.sina.com.cn`` NewForexService.getDayKLine;
     exact simultaneous OHLC, validated vs ICE quote to ±0.02)
     → ``temps/us_index/sina_dxy.csv``
  2. ``frankfurter`` (fallback #1) — ECB daily reference rates via
     ``api.frankfurter.dev`` (1 GET for all 6 basket currencies quoted
     against ``base=USD``) + ICE USDX formula (close-only; open=high=low
     =close, volume=0)
     → ``temps/us_index/frankfurter_dxy.csv``
  3. ``eastmoney`` (fallback #2) — eastmoney push2his ``100.UDI`` direct
     ICE quote per year (atomic all-years guard — aborts if any year
     fails so partial CSVs are never written)
     → ``temps/us_index/eastmoney_dxy.csv``

The ICE USDX formula (base March 1973 = 100):
  USDX = 50.14348112 × EURUSD^(−0.576) × USDJPY^(+0.136)
                       × GBPUSD^(−0.119) × USDCAD^(+0.091)
                       × USDSEK^(+0.042) × USDCHF^(+0.036)
When quoted as foreign-per-1-USD (Frankfurter ``base=USD``), EUR and
GBP are inverted (1/EURUSD, 1/GBPUSD), so all six exponents are
positive: EUR^(+0.576) × JPY^(+0.136) × GBP^(+0.119) × CAD^(+0.091)
× SEK^(+0.042) × CHF^(+0.036).
"""
from __future__ import annotations

import json
import logging
import math
from abc import ABC, abstractmethod
from dataclasses import replace
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

import requests

from downloads._common import (
    DEFAULT_START_DATE,
    AntiBotProxy,
    antibot_config_for,
    build_headers_with_referer,
)
from downloads.macro.us_index._endpoints import (
    eastmoney_kline_payload_to_csv_rows,
    merge_rows_into_csv,
)

# The six basket pairs — sina forex daily-kline symbol → the pair's role
# in the index. Exponents are ICE's published USDX weights.
PAIR_SYMBOLS: tuple[Dict[str, str], ...] = (
    {"symbol": "fx_seurusd", "name": "EURUSD"},
    {"symbol": "fx_susdjpy", "name": "USDJPY"},
    {"symbol": "fx_sgbpusd", "name": "GBPUSD"},
    {"symbol": "fx_susdcad", "name": "USDCAD"},
    {"symbol": "fx_susdsek", "name": "USDSEK"},
    {"symbol": "fx_susdchf", "name": "USDCHF"},
)

# ICE USDX exponents by pair name (EUR/GBP negative — foreign-base quotes).
DXY_EXPONENTS: Dict[str, float] = {
    "EURUSD": -0.576,
    "USDJPY": 0.136,
    "GBPUSD": -0.119,
    "USDCAD": 0.091,
    "USDSEK": 0.042,
    "USDCHF": 0.036,
}

# ICE USDX exponents when all six currencies are quoted per 1 USD (base=USD).
USD_BASE_EXPONENTS: Dict[str, float] = {
    "EUR": 0.576,
    "JPY": 0.136,
    "GBP": 0.119,
    "CAD": 0.091,
    "SEK": 0.042,
    "CHF": 0.036,
}

DXY_CONSTANT: float = 50.14348112  # the March-1973 base scaling

# Uniform CSV schema the builds.us_macro pipeline reads.
CSV_COLUMNS = ["date", "open", "high", "low", "close", "volume"]

# The repo-wide backfill horizon (the static.download_range 'archive'
# row's start; code fallback downloads._common.DEFAULT_START_DATE).
DEFAULT_START_YEAR = date.fromisoformat(DEFAULT_START_DATE).year
DEFAULT_DAILY_DAYS = 14    # recent-window span for daily fallback


def sina_diniw_quote_to_rows(text: str) -> List[Dict[str, Any]]:
    """Parse ``hq.sinajs.cn/list=DINIW`` → 1-day direct DXY OHLC row.

    Wire fields: [0] time, [1] close, [3] prev_close, [5] open,
    [6] high, [7] low, [8] close, [10] date (YYYY-MM-DD).
    """
    q1 = text.find('"')
    q2 = text.rfind('"')
    if q1 < 0 or q2 <= q1:
        return []
    fields = text[q1 + 1:q2].split(",")
    if len(fields) < 11:
        return []
    iso = fields[10].strip()
    if len(iso) != 10 or iso[4] != "-" or iso[7] != "-":
        return []
    close = _parse_float(fields[1]) or _parse_float(fields[8])
    open_ = _parse_float(fields[5])
    high = _parse_float(fields[6])
    low = _parse_float(fields[7])
    if close is None or close <= 0:
        return []
    return [{
        "date": iso,
        "open": open_ if (open_ is not None and open_ > 0) else close,
        "high": high if (high is not None and high > 0) else close,
        "low": low if (low is not None and low > 0) else close,
        "close": close,
        "volume": 0,
    }]


def sina_fx6_quote_to_rows(text: str) -> List[Dict[str, Any]]:
    """Parse ``hq.sinajs.cn/list=fx_seurusd,...`` → 1-day ICE DXY row."""
    pair_map: Dict[str, Dict[str, float]] = {}
    dates: List[str] = []
    sym_to_name = {j["symbol"]: j["name"] for j in PAIR_SYMBOLS}
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("var hq_str_"):
            continue
        eq = line.find("=")
        if eq < 0:
            continue
        sym = line[len("var hq_str_"):eq].strip()
        name = sym_to_name.get(sym)
        if not name:
            continue
        q1 = line.find('"', eq)
        q2 = line.rfind('"')
        if q1 < 0 or q2 <= q1:
            continue
        fields = line[q1 + 1:q2].split(",")
        if len(fields) < 18:
            continue
        iso = fields[17].strip()
        if len(iso) != 10 or iso[4] != "-" or iso[7] != "-":
            continue
        close = _parse_float(fields[1]) or _parse_float(fields[8])
        open_ = _parse_float(fields[5]) or close
        high = _parse_float(fields[6]) or close
        low = _parse_float(fields[7]) or close
        if any(v is None or v <= 0 for v in (open_, high, low, close)):
            continue
        pair_map[name] = {
            "open": open_,  # type: ignore[dict-item]
            "high": high,   # type: ignore[dict-item]
            "low": low,     # type: ignore[dict-item]
            "close": close, # type: ignore[dict-item]
        }
        dates.append(iso)
    if len(pair_map) != len(PAIR_SYMBOLS) or not dates:
        return []
    iso = max(dates)
    row: Dict[str, Any] = {"date": iso, "volume": 0}
    for field in ("open", "high", "low", "close"):
        row[field] = round(DXY_CONSTANT * math.prod(
            pair_map[name][field] ** DXY_EXPONENTS[name]
            for name in DXY_EXPONENTS
        ), 6)
    return [row]


def _parse_float(token: Any) -> Optional[float]:
    try:
        v = float(token)
    except (TypeError, ValueError):
        return None
    if v != v or v in (float("inf"), float("-inf")):
        return None
    return v


def forex_kline_text_to_series(text: str) -> Dict[str, Dict[str, float]]:
    """sina forex jsonp text → ``date → {open, low, high, close}`` map."""
    series: Dict[str, Dict[str, float]] = {}
    body = text[text.find("(") + 1:text.rfind(")")]
    for bar in body.strip("(\"| \n\r").split("|"):
        fields = bar.split(",")
        if len(fields) < 5:
            continue
        iso = fields[0].strip()
        if len(iso) != 10 or iso[4] != "-" or iso[7] != "-":
            continue
        vals = [_parse_float(f) for f in fields[1:5]]
        if any(v is None for v in vals):
            continue
        open_, low, high, close = vals  # type: ignore[misc]
        if min(open_, low, high, close) <= 0:
            continue
        series[iso] = {"open": open_, "low": low, "high": high, "close": close}
    return series


def compute_dxy_rows(
    pair_series: Dict[str, Dict[str, Dict[str, float]]],
    *,
    start_year: int = DEFAULT_START_YEAR,
) -> List[Dict[str, Any]]:
    """Per-pair series maps → the computed DXY CSV rows (intersection dates)."""
    if len(pair_series) != len(PAIR_SYMBOLS):
        return []
    dates = None
    for series in pair_series.values():
        s = set(series)
        dates = s if dates is None else (dates & s)
    prefix = f"{start_year - 1:04d}-12-31"
    rows: List[Dict[str, Any]] = []
    for iso in sorted(dates or set()):
        if iso <= prefix:
            continue
        day: Dict[str, Dict[str, float]] = {}
        for job in PAIR_SYMBOLS:
            day[job["name"]] = pair_series[job["symbol"]][iso]
        row: Dict[str, Any] = {"date": iso, "volume": 0}
        for field in ("open", "high", "low", "close"):
            row[field] = round(DXY_CONSTANT * math.prod(
                day[name][field] ** DXY_EXPONENTS[name]
                for name in DXY_EXPONENTS), 6)
        rows.append(row)
    return rows


def frankfurter_payload_to_dxy_rows(
    payload: Dict[str, Any],
    *,
    start_year: int = DEFAULT_START_YEAR,
) -> List[Dict[str, Any]]:
    """Frankfurter ``base=USD`` range payload → computed DXY CSV rows."""
    rates = payload.get("rates")
    if not isinstance(rates, dict):
        return []
    cutoff = f"{start_year:04d}-01-01"
    rows: List[Dict[str, Any]] = []
    for iso in sorted(rates):
        if len(iso) != 10 or iso[4] != "-" or iso[7] != "-" or iso < cutoff:
            continue
        day = rates.get(iso)
        if not isinstance(day, dict):
            continue
        parsed: Dict[str, float] = {}
        ok = True
        for ccy in USD_BASE_EXPONENTS:
            v = _parse_float(day.get(ccy))
            if v is None or v <= 0:
                ok = False
                break
            parsed[ccy] = v
        if not ok:
            continue
        level = round(DXY_CONSTANT * math.prod(
            parsed[ccy] ** exp for ccy, exp in USD_BASE_EXPONENTS.items()
        ), 6)
        rows.append({
            "date": iso,
            "open": level,
            "high": level,
            "low": level,
            "close": level,
            "volume": 0,
        })
    return rows


class UsdIndexSource(ABC):
    """Base contract for one USD Index (DXY) data source."""

    name: str = ""
    csv_stem: str = ""

    @abstractmethod
    def fetch(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        start_year: int,
        service: str,
        logger: Optional[logging.Logger] = None,
    ) -> List[Dict[str, Any]]:
        """Fetch DXY history from *start_year*, returning canonical rows or ``[]``."""


class SinaForexUsdIndexSource(UsdIndexSource):
    """Primary source — 6 sina forex pair klines + ICE USDX formula."""

    name = "sina"
    csv_stem = "sina_dxy"

    def fetch(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        start_year: int,
        service: str,
        logger: Optional[logging.Logger] = None,
    ) -> List[Dict[str, Any]]:
        from downloads._common import service_urls

        urls = service_urls(service)
        headers = build_headers_with_referer(
            urls["sina_forex_page"],
            extra={"Accept": "*/*"},
        )
        pair_series: Dict[str, Dict[str, Dict[str, float]]] = {}
        for job in PAIR_SYMBOLS:
            symbol = job["symbol"]
            resp = proxy.get(
                session,
                urls["sina_forex_kline"],
                params={"symbol": symbol},
                headers=headers,
                logger=logger,
                log_tag=f"[sina {symbol}]",
            )
            if resp is None or resp.status_code != 200:
                return []
            series = forex_kline_text_to_series(resp.text)
            if not series:
                return []
            pair_series[symbol] = series
            if logger is not None:
                logger.info("[%s] %d bars (%s → %s)", symbol, len(series),
                            min(series), max(series))
        return compute_dxy_rows(pair_series, start_year=start_year)


class FrankfurterUsdIndexSource(UsdIndexSource):
    """Fallback #1 — Frankfurter ECB daily USD rates + ICE USDX formula."""

    name = "frankfurter"
    csv_stem = "frankfurter_dxy"

    def fetch(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        start_year: int,
        service: str,
        logger: Optional[logging.Logger] = None,
    ) -> List[Dict[str, Any]]:
        from downloads._common import service_urls

        urls = service_urls(service)
        headers = build_headers_with_referer(
            urls["frankfurter_page"],
            extra={"Accept": "application/json, */*"},
        )
        start_s = f"{start_year:04d}-01-01"
        end_s = date.today().isoformat()
        resp = proxy.get(
            session,
            urls["frankfurter_range"].format(start=start_s, end=end_s),
            params={"base": "USD", "symbols": ",".join(USD_BASE_EXPONENTS)},
            headers=headers,
            logger=logger,
            log_tag="[frankfurter DXY]",
        )
        if resp is None or resp.status_code != 200:
            return []
        try:
            payload = resp.json()
        except (ValueError, json.JSONDecodeError):
            return []
        if not isinstance(payload, dict):
            return []
        return frankfurter_payload_to_dxy_rows(payload, start_year=start_year)


class EastmoneyUsdIndexSource(UsdIndexSource):
    """Fallback #2 — eastmoney push2his 100.UDI direct quote (atomic guard)."""

    name = "eastmoney"
    csv_stem = "eastmoney_dxy"
    SECID = "100.UDI"

    def fetch(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        start_year: int,
        service: str,
        logger: Optional[logging.Logger] = None,
    ) -> List[Dict[str, Any]]:
        from downloads._common import service_urls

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
                    "secid": self.SECID,
                    "fields1": "f1,f2,f3,f4,f5,f6",
                    "fields2": "f51,f52,f53,f54,f55,f56",
                    "klt": "101",
                    "fqt": "0",
                    "beg": f"{year}0101",
                    "end": f"{year}1231",
                },
                headers=headers,
                logger=logger,
                log_tag=f"[eastmoney {self.SECID} {year}]",
            )
            if resp is None or resp.status_code != 200:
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


class SinaDiniwDailySource(UsdIndexSource):
    """Primary daily incremental — Sina 1-day direct DXY quote (113 B, 1 GET)."""

    name = "sina_diniw"
    csv_stem = "sina_daily_dxy"

    def fetch(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        start_year: int,
        service: str,
        logger: Optional[logging.Logger] = None,
    ) -> List[Dict[str, Any]]:
        from downloads._common import service_urls

        urls = service_urls(service)
        headers = build_headers_with_referer(
            urls["sina_forex_page"],
            extra={"Accept": "*/*"},
        )
        resp = proxy.get(
            session,
            urls["sina_hq_url"].format(symbols="DINIW"),
            headers=headers,
            add_random_param=False,
            logger=logger,
            log_tag="[sina-hq DINIW]",
        )
        if resp is None or resp.status_code != 200:
            return []
        resp.encoding = "gbk"
        return sina_diniw_quote_to_rows(resp.text)


class FrankfurterDailyUsdIndexSource(UsdIndexSource):
    """Fallback #1 daily incremental — Frankfurter recent 14-day range (~700 B)."""

    name = "frankfurter_daily"
    csv_stem = "frankfurter_daily_dxy"

    def __init__(self, days: int = DEFAULT_DAILY_DAYS) -> None:
        self.days = max(1, min(days, 90))

    def fetch(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        start_year: int,
        service: str,
        logger: Optional[logging.Logger] = None,
    ) -> List[Dict[str, Any]]:
        from downloads._common import service_urls

        urls = service_urls(service)
        headers = build_headers_with_referer(
            urls["frankfurter_page"],
            extra={"Accept": "application/json, */*"},
        )
        end_d = date.today()
        start_d = end_d - timedelta(days=self.days)
        resp = proxy.get(
            session,
            urls["frankfurter_range"].format(
                start=start_d.isoformat(), end=end_d.isoformat()),
            params={"base": "USD", "symbols": ",".join(USD_BASE_EXPONENTS)},
            headers=headers,
            logger=logger,
            log_tag="[frankfurter-1d DXY]",
        )
        if resp is None or resp.status_code != 200:
            return []
        try:
            payload = resp.json()
        except (ValueError, json.JSONDecodeError):
            return []
        if not isinstance(payload, dict):
            return []
        return frankfurter_payload_to_dxy_rows(payload, start_year=start_year)


class SinaFx6QuoteDailySource(UsdIndexSource):
    """Fallback #2 daily incremental — Sina 1-day 6-pair FX batch quote (1 KB)."""

    name = "sina_fx6"
    csv_stem = "sina_daily_dxy"

    def fetch(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        start_year: int,
        service: str,
        logger: Optional[logging.Logger] = None,
    ) -> List[Dict[str, Any]]:
        from downloads._common import service_urls

        urls = service_urls(service)
        headers = build_headers_with_referer(
            urls["sina_forex_page"],
            extra={"Accept": "*/*"},
        )
        symbols = ",".join(j["symbol"] for j in PAIR_SYMBOLS)
        resp = proxy.get(
            session,
            urls["sina_hq_url"].format(symbols=symbols),
            headers=headers,
            add_random_param=False,
            logger=logger,
            log_tag="[sina-hq fx6]",
        )
        if resp is None or resp.status_code != 200:
            return []
        resp.encoding = "gbk"
        return sina_fx6_quote_to_rows(resp.text)


DEFAULT_SOURCES: tuple[UsdIndexSource, ...] = (
    SinaForexUsdIndexSource(),
    FrankfurterUsdIndexSource(),
    EastmoneyUsdIndexSource(),
)
SOURCE_BY_NAME: Dict[str, UsdIndexSource] = {s.name: s for s in DEFAULT_SOURCES}

DAILY_SOURCE_NAMES: tuple[str, ...] = ("sina_diniw", "frankfurter_daily", "sina_fx6")


class UsdIndexEndpoints:
    """Factory / proxy builder for the USD index multi-source downloader."""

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
    ) -> List[UsdIndexSource]:
        if not source_name:
            return list(DEFAULT_SOURCES)
        src = SOURCE_BY_NAME.get(source_name.strip().lower())
        if src is None:
            valid = ", ".join(SOURCE_BY_NAME)
            raise ValueError(
                f"Unknown USD index archive source '{source_name}' (valid: {valid})")
        return [src]

    def resolve_daily_sources(
        self,
        source_name: Optional[str] = None,
        *,
        days: int = DEFAULT_DAILY_DAYS,
    ) -> List[UsdIndexSource]:
        by_name: Dict[str, UsdIndexSource] = {
            "sina_diniw": SinaDiniwDailySource(),
            "frankfurter_daily": FrankfurterDailyUsdIndexSource(days=days),
            "sina_fx6": SinaFx6QuoteDailySource(),
        }
        if not source_name:
            return [by_name[n] for n in DAILY_SOURCE_NAMES]
        src = by_name.get(source_name.strip().lower())
        if src is None:
            valid = ", ".join(by_name)
            raise ValueError(
                f"Unknown USD index daily source '{source_name}' (valid: {valid})")
        return [src]
