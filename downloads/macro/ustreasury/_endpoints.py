"""Endpoint access layer + parser for the US Treasury yield-curve
downloader.

Studied from the US Treasury's own data center and probed live
(2026-11-28):

  US Treasury daily par yield curve CSV (FULL history per year, ONE GET
  per year):
    GET https://home.treasury.gov/resource-center/data-chart-center/
        interest-rates/daily-treasury-rates.csv/{year}/all
        ?type=daily_treasury_yield_curve
        &field_tdr_date_value={year}&page&_format=csv
    → CSV text, header
      ``Date,"1 Mo","2 Mo","3 Mo","4 Mo","6 Mo","1 Yr","2 Yr","3 Yr",
      "5 Yr","7 Yr","10 Yr","20 Yr","30 Yr"``
      — one row per US banking day, DESCENDING dates, MM/DD/YYYY tokens.
      Empty cells = the tenor was not published that day (4 Mo only
      exists from 2022-10). Yields are par yields in %.

Anti-bot: the fetch routes through the shared AntiBotProxy with the
service's external_request_config row pacing — a .gov host, keep it
polite (base sleep 10 s, ~7 year-requests per run).
"""
from __future__ import annotations

import csv
import io
import logging
from dataclasses import replace
from typing import Any, Dict, List, Optional

import requests

from downloads._common import (
    AntiBotProxy,
    antibot_config_for,
    build_headers_with_referer,
)

# Published tenors → the stats.us_treasury columns (ascending maturity;
# the header tokens are the treasury.gov CSV header verbatim).
TENOR_COLUMNS: tuple[tuple[str, str], ...] = (
    ("1 Mo", "us_1m"),
    ("2 Mo", "us_2m"),
    ("3 Mo", "us_3m"),
    ("4 Mo", "us_4m"),
    ("6 Mo", "us_6m"),
    ("1 Yr", "us_1y"),
    ("2 Yr", "us_2y"),
    ("3 Yr", "us_3y"),
    ("5 Yr", "us_5y"),
    ("7 Yr", "us_7y"),
    ("10 Yr", "us_10y"),
    ("20 Yr", "us_20y"),
    ("30 Yr", "us_30y"),
)

# Uniform CSV schema the builds.us_macro pipeline reads.
CSV_COLUMNS = ["date"] + [col for _, col in TENOR_COLUMNS]

DEFAULT_START_YEAR = 2020  # the repo-wide backfill horizon


def _parse_us_date(token: str) -> str:
    """Treasury CSV date 'MM/DD/YYYY' → ISO 'YYYY-MM-DD' ('' if bad)."""
    parts = token.strip().split("/")
    if len(parts) != 3:
        return ""
    month, day, year = (p.strip() for p in parts)
    if not (len(year) == 4 and month.isdigit() and day.isdigit()):
        return ""
    try:
        from datetime import date

        return date(int(year), int(month), int(day)).isoformat()
    except ValueError:
        return ""


def _parse_yield(token: str) -> Optional[float]:
    """Treasury CSV yield cell → float ('' / whitespace → None)."""
    s = (token or "").strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def yields_csv_to_rows(text: str) -> List[Dict[str, Any]]:
    """Treasury per-year CSV text → uniform CSV rows (ascending dates,
    dedupe with the later row winning, unparseable rows dropped)."""
    reader = csv.DictReader(io.StringIO(text))
    rows: Dict[str, Dict[str, Any]] = {}
    for record in reader:
        iso = _parse_us_date(record.get("Date") or "")
        if not iso:
            continue
        rows[iso] = {
            "date": iso,
            **{col: _parse_yield(record.get(token) or "")
               for token, col in TENOR_COLUMNS},
        }
    return [rows[d] for d in sorted(rows)]


class UsTreasuryEndpoints:
    """Endpoint access layer of the treasury-curve downloader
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

    def fetch_year_yields(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        year: int,
        service: str,
        logger: Optional[logging.Logger] = None,
    ) -> Optional[str]:
        """GET one year's daily par yield curve CSV text.

        Returns the raw CSV text (parsed by
        :func:`yields_csv_to_rows`), or None on request failure.
        """
        from downloads._common import service_urls

        urls = service_urls(service)
        headers = build_headers_with_referer(
            urls["treasury_rates_page"],
            extra={"Accept": "text/csv, text/plain, */*"},
        )
        resp = proxy.get(
            session,
            urls["treasury_rates_csv"].format(year=year),
            params={"type": "daily_treasury_yield_curve",
                    "field_tdr_date_value": year, "page": "",
                    "_format": "csv"},
            headers=headers,
            logger=logger,
            log_tag=f"[treasury {year}]",
        )
        if resp is None or resp.status_code != 200:
            return None
        return resp.text
