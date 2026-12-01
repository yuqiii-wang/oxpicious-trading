"""Endpoint access layer + parsers for the macro daily downloader
(上海黄金交易所 SGE spot bars + sina 外盘期货 COMEX/NYMEX daily klines +
Binance public-mirror crypto daily klines).

Studied from the akshare source (2026-11-21 — ``spot_sge.py`` /
``futures_foreign.py``, the same endpoints akshare wraps) and probed
live (2026-11-28 — the crypto endpoint):

  SGE daily spot bars (FULL history per instrument, ONE POST):
    POST https://www.sge.com.cn/graph/Dailyhq
         Content-Type: application/x-www-form-urlencoded; charset=UTF-8
         X-Requested-With: XMLHttpRequest
         Referer: https://www.sge.com.cn/sjzx/mrhq
         body instid=Au99.99        (also Ag99.99, ...)
    → {"time": [["2024-01-02", open, close, low, high], ...]} — the row
      order is (date, open, close, LOW, HIGH) — close precedes low.
      Values arrive as strings; blank tokens are possible.

  sina 外盘期货 daily kline (FULL history per symbol, ONE GET):
    GET https://stock2.finance.sina.com.cn/futures/api/jsonp.php/
        var%20_S{Y}_{M}_{D}=/GlobalFuturesService.getGlobalFuturesDailyKLine
        ?symbol=GC&_=...&source=web
    → jsonp text wrapping a JSON array of
      {"date": "2024-01-02", "open", "high", "low", "close", "volume"}
      objects (volume "" for old rows) — symbol GC = COMEX gold main
      continuous, SI = COMEX silver main continuous, NG = NYMEX natural
      gas (Henry Hub) main continuous, CL = NYMEX WTI crude oil main
      continuous (https://finance.sina.com.cn/money/future/hf.html).

  Binance public market-data mirror daily klines (FULL history per
  symbol, paginated — ~4 pages per coin at limit=1000):
    GET https://data-api.binance.vision/api/v3/klines
        ?symbol=BTCUSDT&interval=1d&startTime=...&limit=1000
    → a JSON array of arrays
      [openTime_ms, "open", "high", "low", "close", "volume", close_ms, ...]
      — real volume (base asset); daily bars are 00:00-UTC aligned and
      the LAST bar is in-progress until the UTC day closes, so bars
      with openTime >= today-UTC-midnight are dropped (the same
      "today's bar lands with the next run" semantics as COMEX).
      BTCUSDT/ETHUSDT — the USDT pair as the USD proxy; history starts
      2017-08-17 (Binance's launch).

Anti-bot: the fetch helpers route through the shared AntiBotProxy with
the service's external_request_config row pacing (base sleep 30 s —
~14 requests per run over the three hosts).
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import replace
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

import requests

from downloads._common import (
    AntiBotProxy,
    antibot_config_for,
    build_headers_with_referer,
    service_urls,
)

# Instrument universe — code order (code, csv_stem, source):
#   SGE    Au99.99 / Ag99.99 — onshore 人民币金价/银价 (CNY/克, CNY/kg)
#   sina   GC / SI           — COMEX gold/silver main continuous (USD/ozt)
#   sina   NG / CL           — NYMEX nat gas / WTI crude main continuous
#   binance BTC / ETH        — crypto daily klines (USD, USDT pair)
SGE_INSTRUMENTS: tuple[Dict[str, str], ...] = (
    {"code": "Au99.99", "csv_stem": "sge_au99.99", "source": "sge"},
    {"code": "Ag99.99", "csv_stem": "sge_ag99.99", "source": "sge"},
)
SINA_SYMBOLS: tuple[Dict[str, str], ...] = (
    {"code": "GC", "csv_stem": "comex_gc", "source": "sina"},
    {"code": "SI", "csv_stem": "comex_si", "source": "sina"},
    {"code": "NG", "csv_stem": "comex_ng", "source": "sina"},
    {"code": "CL", "csv_stem": "comex_cl", "source": "sina"},
)
BINANCE_SYMBOLS: tuple[Dict[str, str], ...] = (
    {"code": "BTC", "symbol": "BTCUSDT", "csv_stem": "binance_btc",
     "source": "binance"},
    {"code": "ETH", "symbol": "ETHUSDT", "csv_stem": "binance_eth",
     "source": "binance"},
)

# Uniform CSV schema the builds.macro pipeline reads (volume stays empty
# for the SGE spot bars — the source publishes none).
CSV_COLUMNS = ["date", "open", "high", "low", "close", "volume"]

_RE_JSON_ARRAY = re.compile(r"\[.*\]", re.S)

# The jsonp wrapper assigns the array: `var _S{...}=[...]` (an optional
# CDATA comment may precede it — anchor on the assignment, not the first
# bracket).
_RE_ASSIGN_ANCHOR = "=["


def parse_comma_number(token: Any) -> Optional[float]:
    """'"613.5"' → 613.5; ''/'--'/None → None (never raises)."""
    if token is None:
        return None
    s = str(token).strip().replace(",", "")
    if s in ("", "-", "--"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _to_iso_date(token: Any) -> str:
    """Row date token → 'YYYY-MM-DD' ('' when unparseable — never raises)."""
    s = str(token or "").strip()
    if len(s) > 10:
        s = s[:10]
    try:
        return date.fromisoformat(s).isoformat()
    except ValueError:
        return ""


def sge_rows_to_csv_rows(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    """SGE Dailyhq payload ``time`` rows → uniform CSV rows.

    The wire row order is (date, open, close, LOW, HIGH); blanks map to
    None. Rows sort ascending by date and dedupe (the later row wins).
    """
    raw = payload.get("time") or []
    rows: Dict[str, Dict[str, Any]] = {}
    for item in raw:
        if not isinstance(item, (list, tuple)) or len(item) < 5:
            continue
        iso = _to_iso_date(item[0])
        if not iso:
            continue
        rows[iso] = {
            "date": iso,
            "open": parse_comma_number(item[1]),
            "high": parse_comma_number(item[4]),
            "low": parse_comma_number(item[3]),
            "close": parse_comma_number(item[2]),
            "volume": None,
        }
    return [rows[d] for d in sorted(rows)]


def sina_kline_text_to_csv_rows(text: str) -> List[Dict[str, Any]]:
    """jsonp kline text → uniform CSV rows (same sort/dedupe contract)."""
    anchor = text.find(_RE_ASSIGN_ANCHOR)
    end = text.rfind("]")
    if anchor >= 0 and end > anchor:
        body = text[anchor + 1:end + 1]
    else:
        match = _RE_JSON_ARRAY.search(text)
        if not match:
            return []
        body = match.group(0)
    try:
        payload = json.loads(body)
    except (ValueError, json.JSONDecodeError):
        return []
    if not isinstance(payload, list):
        return []
    rows: Dict[str, Dict[str, Any]] = {}
    for item in payload:
        if not isinstance(item, dict):
            continue
        iso = _to_iso_date(item.get("date"))
        if not iso:
            continue
        rows[iso] = {
            "date": iso,
            "open": parse_comma_number(item.get("open")),
            "high": parse_comma_number(item.get("high")),
            "low": parse_comma_number(item.get("low")),
            "close": parse_comma_number(item.get("close")),
            "volume": parse_comma_number(item.get("volume")),
        }
    return [rows[d] for d in sorted(rows)]


# Binance 1d klines: 1000 bars per page (the endpoint cap); openTime is
# a ms-epoch int, 00:00-UTC aligned; one bar per UTC day (crypto trades
# 7 days a week).
_BINANCE_PAGE_LIMIT = 1000
_BINANCE_DAY_MS = 86_400_000


def _utc_date_from_ms(ms: int) -> str:
    """Binance openTime (ms epoch, 00:00-UTC aligned) → 'YYYY-MM-DD'."""
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).date().isoformat()


def binance_klines_to_csv_rows(
    pages: List[Any],
) -> List[Dict[str, Any]]:
    """Concatenated Binance kline pages → uniform CSV rows.

    Each kline is ``[openTime_ms, "open", "high", "low", "close",
    "volume", close_ms, ...]``. Bars sort ascending by date and dedupe
    (the later bar wins); the IN-PROGRESS bar (openTime ≥ today-UTC
    midnight) is dropped — its close is not final until the UTC day
    ends, so it lands with the next run.
    """
    cutoff_ms = int(datetime.now(tz=timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0).timestamp() * 1000)
    rows: Dict[str, Dict[str, Any]] = {}
    for page in pages:
        if not isinstance(page, list):
            continue
        for k in page:
            if not isinstance(k, list) or len(k) < 6:
                continue
            open_ms = k[0]
            if not isinstance(open_ms, int) or open_ms >= cutoff_ms:
                continue
            iso = _utc_date_from_ms(open_ms)
            rows[iso] = {
                "date": iso,
                "open": parse_comma_number(k[1]),
                "high": parse_comma_number(k[2]),
                "low": parse_comma_number(k[3]),
                "close": parse_comma_number(k[4]),
                "volume": parse_comma_number(k[5]),
            }
    return [rows[d] for d in sorted(rows)]


class GoldSilverEndpoints:
    """Endpoint access layer of the macro gold/silver downloader
    (stateless, the EFundsEndpoints pattern — ``session`` / ``proxy`` /
    ``service`` stay per-call arguments)."""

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

    def fetch_sge_daily(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        inst_id: str,
        service: str,
        logger: Any = None,
    ) -> Optional[Dict[str, Any]]:
        """POST the SGE daily spot history for one instrument.

        Returns the parsed payload dict, or None on request/parse failure.
        """
        urls = service_urls(service)
        headers = build_headers_with_referer(
            urls["sge_quote_page"],
            extra={
                "Accept": "text/html, */*; q=0.01",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                "Origin": "https://www.sge.com.cn",
                "X-Requested-With": "XMLHttpRequest",
            },
        )
        resp = proxy.post(
            session,
            urls["sge_dailyhq"],
            data={"instid": inst_id},
            headers=headers,
            logger=logger,
            log_tag=f"[sge {inst_id}]",
        )
        if resp is None or resp.status_code != 200:
            return None
        try:
            payload = resp.json()
        except (ValueError, json.JSONDecodeError):
            return None
        return payload if isinstance(payload, dict) else None

    def fetch_sina_kline(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        symbol: str,
        service: str,
        logger: Any = None,
    ) -> Optional[str]:
        """GET the sina 外盘期货 daily kline jsonp text for one symbol.

        Returns the raw response text (parsed by
        :func:`sina_kline_text_to_csv_rows`), or None on request failure.
        """
        today = f"{date.today():%Y_%m_%d}"
        urls = service_urls(service)
        headers = build_headers_with_referer(
            urls["sina_future_page"],
            extra={
                "Accept": "*/*",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            },
        )
        resp = proxy.get(
            session,
            urls["sina_global_kline"].format(today=today),
            params={"symbol": symbol, "_": today, "source": "web"},
            headers=headers,
            logger=logger,
            log_tag=f"[sina {symbol}]",
        )
        if resp is None or resp.status_code != 200:
            return None
        return resp.text

    def fetch_binance_klines(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        symbol: str,
        service: str,
        logger: Any = None,
    ) -> Optional[List[Any]]:
        """GET the full daily kline history for one Binance symbol from
        the public market-data mirror (paginated at 1000 bars per page —
        ~4 pages per coin for the full 2017→ history; EVERY page request
        rides the AntiBotProxy pacing).

        Returns the list of raw kline pages (parsed by
        :func:`binance_klines_to_csv_rows`), or None on first-page
        failure.
        """
        urls = service_urls(service)
        headers = build_headers_with_referer(
            urls["binance_page"],
            extra={
                "Accept": "application/json",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            },
        )
        pages: List[Any] = []
        start_ms = 0
        while True:
            # Full anti-bot stays ON (profile rotation + pacing + host
            # tracking); only the random cache-buster param is dropped —
            # Binance's strict param validation answers an unknown query
            # param with HTTP 400 (probed 2026-11-28).
            resp = proxy.get(
                session,
                urls["binance_kline"],
                params={
                    "symbol": symbol,
                    "interval": "1d",
                    "startTime": start_ms,
                    "limit": _BINANCE_PAGE_LIMIT,
                },
                headers=headers,
                add_random_param=False,
                logger=logger,
                log_tag=f"[binance {symbol} @{start_ms}]",
            )
            if resp is None or resp.status_code != 200:
                return None
            try:
                page = resp.json()
            except (ValueError, json.JSONDecodeError):
                return None
            if not isinstance(page, list):
                return None
            pages.append(page)
            if len(page) < _BINANCE_PAGE_LIMIT:
                return pages
            last_open_ms = page[-1][0]
            if not isinstance(last_open_ms, int):
                return pages
            next_start_ms = last_open_ms + _BINANCE_DAY_MS
            if next_start_ms <= start_ms:
                return pages
            start_ms = next_start_ms
