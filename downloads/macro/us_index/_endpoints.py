"""Endpoint access layer + parser for the US equity index daily-kline
downloader (eastmoney push2his global-index kline API).

Studied from akshare's global-index endpoint family (the same
push2his/stock/kline/get surface akshare wraps) and probed live
(2026-11-28):

  eastmoney global-index daily klines (per code, per year window):
    GET https://push2his.eastmoney.com/api/qt/stock/kline/get
        ?secid=100.SPX|100.NDX|100.DJIA
        &fields1=f1,f2,f3,f4,f5,f6
        &fields2=f51,f52,f53,f54,f55,f56
        &klt=101&fqt=0&beg={beg}&end={end}
    → JSON ``{"data": {"code", "name", "klines": [...]}}`` where each
    kline is a CSV string ``date,open,close,high,low,volume`` (the
    eastmoney wire order — CLOSE precedes HIGH/LOW, like the SGE
    feed), dates ISO ``YYYY-MM-DD`` ascending.
    secid → index mapping (probed 2026-11-28): 100.SPX = 标普500
    (S&P 500), 100.NDX = 纳斯达克 (NASDAQ COMPOSITE — the eastmoney raw
    code is NDX but the index IS the composite; 纳斯达克100 lives under
    100.NDX100), 100.DJIA = 道琼斯 (Dow Jones Industrial Average).
    Russell 2000 is NOT on the eastmoney global board (the full
    fs=m:100 list, 63 indices, carries none) — deferred.

Anti-bot: the fetch routes through the shared AntiBotProxy with the
service's external_request_config row pacing (base sleep 5 s, ~21
year-requests per run over one host).
"""
from __future__ import annotations

import json
import logging
from dataclasses import replace
from typing import Any, Dict, List, Optional

import requests

from downloads._common import (
    AntiBotProxy,
    antibot_config_for,
    build_headers_with_referer,
)

# Index universe — (code, secid, csv_stem). *code* is the stats.us_index
# code (the market-standard symbol); *secid* is the eastmoney quote id.
EASTMONEY_SYMBOLS: tuple[Dict[str, str], ...] = (
    {"code": "SPX", "secid": "100.SPX", "csv_stem": "eastmoney_spx"},
    {"code": "IXIC", "secid": "100.NDX", "csv_stem": "eastmoney_ixic"},
    {"code": "DJI", "secid": "100.DJIA", "csv_stem": "eastmoney_dji"},
)

# Uniform CSV schema the builds.us_macro pipeline reads (volume = the
# index composite volume as published by eastmoney).
CSV_COLUMNS = ["date", "open", "high", "low", "close", "volume"]

DEFAULT_START_YEAR = 2020  # the repo-wide backfill horizon


def _parse_number(token: Any) -> Optional[float]:
    """Kline CSV cell → float ('' / '-' → None; comma-thousands kept)."""
    if token is None:
        return None
    s = str(token).strip().replace(",", "")
    if s in ("", "-", "--"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def kline_payload_to_csv_rows(
    payload: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """eastmoney kline payload → uniform CSV rows.

    The wire row order is (date, open, close, high, low, volume) —
    close precedes high/low. Rows sort ascending by date and dedupe
    (the later row wins); unparseable rows drop.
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
        iso = cells[0].strip()
        if len(iso) != 10 or iso[4] != "-" or iso[7] != "-":
            continue
        rows[iso] = {
            "date": iso,
            "open": _parse_number(cells[1]),
            "high": _parse_number(cells[3]),   # wire order: close, high
            "low": _parse_number(cells[4]),
            "close": _parse_number(cells[2]),
            "volume": _parse_number(cells[5]),
        }
    return [rows[d] for d in sorted(rows)]


class UsIndexEndpoints:
    """Endpoint access layer of the US index kline downloader
    (stateless — ``session`` / ``proxy`` / ``service`` stay per-call
    arguments, the GoldSilverEndpoints pattern)."""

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

    def fetch_year_klines(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        secid: str,
        year: int,
        service: str,
        logger: Optional[logging.Logger] = None,
    ) -> Optional[Dict[str, Any]]:
        """GET one index's daily klines for one year window.

        Returns the parsed payload dict (data.klines parsed by
        :func:`kline_payload_to_csv_rows`), or None on request/parse
        failure.
        """
        from downloads._common import service_urls

        urls = service_urls(service)
        headers = build_headers_with_referer(
            urls["eastmoney_quote_page"],
            extra={"Accept": "application/json, text/plain, */*"},
        )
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
            return None
        try:
            payload = resp.json()
        except (ValueError, json.JSONDecodeError):
            return None
        return payload if isinstance(payload, dict) else None
