"""Endpoint access layer + multi-source failover adapters for the US
Treasury daily par yield-curve downloader.

Ordered failover chain:

  1. ``treasury_gov`` (primary) — home.treasury.gov static archive CSVs
     (``daily-treasury-rate-archives/par-yield-curve-rates-2020-2023.csv``
     for 2020–2023 and ``par-yield-curve-rates-<year>.csv`` for 2024+;
     replaces the legacy ``/daily-treasury-rates.csv/<year>/all`` path
     which went 404 on 2026-12-02)
     → ``temps/us_treasury/yields_<year>.csv``
  2. ``eastmoney_datacenter`` (fallback #1) — ``datacenter-web.eastmoney.com``
     ``RPTA_WEB_TREASURYYIELD`` JSON API (separate host from blocked
     ``push2his``; exact-match 2Y/5Y/10Y/30Y par yields)
     → ``temps/us_treasury/eastmoney_yields_<year>.csv``
  3. ``fred`` (fallback #2) — FRED ``fredgraph.csv`` constant-maturity
     H.15 par yield series (``DGS1MO`` … ``DGS30``)
     → ``temps/us_treasury/fred_yields_<year>.csv``

Every source writes the same canonical schema (``date, us_1m, …,
us_30y``); ``builds.us_macro`` merges all present treasury CSVs by
source priority.
"""
from __future__ import annotations

import csv
import io
import json
import logging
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

# Published tenors → stats.us_treasury columns (matched case-insensitively
# because the 2020–2023 archive uses lowercase "date,1 mo,..." while 2024+
# uses title-case 'Date,"1 Mo",...').
TENOR_COLUMNS: tuple[tuple[str, str], ...] = (
    ("1 mo", "us_1m"),
    ("2 mo", "us_2m"),
    ("3 mo", "us_3m"),
    ("4 mo", "us_4m"),
    ("6 mo", "us_6m"),
    ("1 yr", "us_1y"),
    ("2 yr", "us_2y"),
    ("3 yr", "us_3y"),
    ("5 yr", "us_5y"),
    ("7 yr", "us_7y"),
    ("10 yr", "us_10y"),
    ("20 yr", "us_20y"),
    ("30 yr", "us_30y"),
)

# Eastmoney datacenter RPTA_WEB_TREASURYYIELD field → stats.us_treasury col.
EASTMONEY_UST_FIELDS: tuple[tuple[str, str], ...] = (
    ("EMG00001306", "us_2y"),
    ("EMG00001308", "us_5y"),
    ("EMG00001310", "us_10y"),
    ("EMG00001312", "us_30y"),
)

# FRED H.15 constant-maturity series id → stats.us_treasury column.
FRED_SERIES_BY_COL: tuple[tuple[str, str], ...] = (
    ("DGS1MO", "us_1m"),
    ("DGS2MO", "us_2m"),
    ("DGS3MO", "us_3m"),
    ("DGS4MO", "us_4m"),
    ("DGS6MO", "us_6m"),
    ("DGS1", "us_1y"),
    ("DGS2", "us_2y"),
    ("DGS3", "us_3y"),
    ("DGS5", "us_5y"),
    ("DGS7", "us_7y"),
    ("DGS10", "us_10y"),
    ("DGS20", "us_20y"),
    ("DGS30", "us_30y"),
)

# Uniform CSV schema the builds.us_macro pipeline reads.
CSV_COLUMNS = ["date"] + [col for _, col in TENOR_COLUMNS]

# The repo-wide backfill horizon (the static.download_range 'archive'
# row's start; code fallback downloads._common.DEFAULT_START_DATE).
DEFAULT_START_YEAR = date.fromisoformat(DEFAULT_START_DATE).year

# home.treasury.gov serves 2020–2023 in one combined CSV and 2024+ per year.
_TREASURY_MULTIYEAR_END = 2023


def _parse_us_date(token: str) -> str:
    """Treasury CSV date 'MM/DD/YYYY' or 'YYYY-MM-DD' → ISO 'YYYY-MM-DD'."""
    s = (token or "").strip()
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        return s
    parts = s.split("/")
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


def _parse_yield(token: Any) -> Optional[float]:
    """Yield cell → float ('' / '.' / None → None)."""
    if token is None:
        return None
    s = str(token).strip()
    if not s or s in (".", "-", "--", "N/A"):
        return None
    try:
        v = float(s)
    except ValueError:
        return None
    if v != v or v in (float("inf"), float("-inf")):
        return None
    return v


def yields_csv_to_rows(text: str) -> List[Dict[str, Any]]:
    """Treasury archive CSV text → uniform CSV rows (ascending dates,
    case-insensitive header match for both 2020–2023 and 2024+ files)."""
    reader = csv.DictReader(io.StringIO(text))
    rows: Dict[str, Dict[str, Any]] = {}
    for record in reader:
        norm_rec = {
            str(k).lstrip("\ufeff").strip().lower(): v
            for k, v in record.items()
            if k is not None
        }
        iso = _parse_us_date(norm_rec.get("date") or "")
        if not iso:
            continue
        rows[iso] = {
            "date": iso,
            **{col: _parse_yield(norm_rec.get(token))
               for token, col in TENOR_COLUMNS},
        }
    return [rows[d] for d in sorted(rows)]


def fred_series_csv_to_map(text: str) -> Dict[str, Optional[float]]:
    """Single-series FRED fredgraph CSV → ``iso_date → float | None``."""
    reader = csv.reader(io.StringIO(text))
    next(reader, None)  # header: observation_date,<SERIES_ID>
    out: Dict[str, Optional[float]] = {}
    for row in reader:
        if len(row) < 2:
            continue
        iso = row[0].strip()
        if len(iso) != 10 or iso[4] != "-" or iso[7] != "-":
            continue
        val = _parse_yield(row[1])
        if val is not None:
            out[iso] = val
    return out


class UsTreasurySource(ABC):
    """Base contract for one US Treasury yield-curve data source."""

    name: str = ""

    @abstractmethod
    def csv_filename(self, year: int) -> str:
        """Output CSV filename for *year* inside ``temps/us_treasury/``."""

    @abstractmethod
    def fetch_years(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        years: List[int],
        service: str,
        logger: Optional[logging.Logger] = None,
    ) -> Dict[int, List[Dict[str, Any]]]:
        """Fetch daily par yields for *years*; return ``year → rows`` for
        every year that succeeded (failed years are omitted)."""


class TreasuryGovSource(UsTreasurySource):
    """Primary source — home.treasury.gov archive CSVs."""

    name = "treasury_gov"

    def csv_filename(self, year: int) -> str:
        return f"yields_{year}.csv"

    def fetch_years(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        years: List[int],
        service: str,
        logger: Optional[logging.Logger] = None,
    ) -> Dict[int, List[Dict[str, Any]]]:
        from downloads._common import service_urls

        if not years:
            return {}
        urls = service_urls(service)
        headers = build_headers_with_referer(
            urls["treasury_rates_page"],
            extra={"Accept": "text/csv, text/plain, */*"},
        )
        target_years = set(years)
        result: Dict[int, List[Dict[str, Any]]] = {}

        # Years 2020–2023 live in one combined archive CSV; 2024+ are per-year.
        stems: List[str] = []
        if any(2020 <= y <= _TREASURY_MULTIYEAR_END for y in years):
            stems.append("2020-2023")
        if any(y < 2020 for y in years):
            stems.insert(0, "1990-2023")
        for y in sorted(y for y in years if y > _TREASURY_MULTIYEAR_END):
            stems.append(str(y))

        for stem in stems:
            resp = proxy.get(
                session,
                urls["treasury_archive_csv"].format(stem=stem),
                headers=headers,
                logger=logger,
                log_tag=f"[treasury {stem}]",
            )
            if resp is None or resp.status_code != 200:
                continue
            for row in yields_csv_to_rows(resp.text):
                yr = int(row["date"][:4])
                if yr in target_years:
                    result.setdefault(yr, []).append(row)

        # Sort & dedupe per year
        for yr, yrows in list(result.items()):
            dedup = {r["date"]: r for r in yrows}
            result[yr] = [dedup[d] for d in sorted(dedup)]
        return result


class EastmoneyDatacenterTreasurySource(UsTreasurySource):
    """Fallback #1 — datacenter-web.eastmoney.com RPTA_WEB_TREASURYYIELD.

    Carries the four headline US Treasury par yields (2Y / 5Y / 10Y / 30Y)
    on a separate host from blocked ``push2his``; fills outage dates for
    the US Macro curve panel without overwriting full 13-tenor primary rows.
    """

    name = "eastmoney_datacenter"

    def csv_filename(self, year: int) -> str:
        return f"eastmoney_yields_{year}.csv"

    def fetch_years(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        years: List[int],
        service: str,
        logger: Optional[logging.Logger] = None,
    ) -> Dict[int, List[Dict[str, Any]]]:
        from downloads._common import service_urls

        if not years:
            return {}
        urls = service_urls(service)
        headers = build_headers_with_referer(
            urls["eastmoney_ust_page"],
            extra={"Accept": "application/json, text/plain, */*"},
        )
        min_date = f"{min(years):04d}-01-01"
        target_years = set(years)
        by_date: Dict[str, Dict[str, Any]] = {}
        page = 1
        max_pages = 20
        while page <= max_pages:
            resp = proxy.get(
                session,
                urls["eastmoney_ust_api"],
                params={
                    "reportName": "RPTA_WEB_TREASURYYIELD",
                    "columns": "ALL",
                    "pageSize": "500",
                    "pageNumber": str(page),
                    "sortColumns": "SOLAR_DATE",
                    "sortTypes": "-1",
                },
                headers=headers,
                logger=logger,
                log_tag=f"[em-ust p{page}]",
            )
            if resp is None or resp.status_code != 200:
                break
            try:
                payload = resp.json()
            except (ValueError, json.JSONDecodeError):
                break
            result = (payload or {}).get("result") or {}
            items = result.get("data") or []
            if not items:
                break

            reached_cutoff = False
            for item in items:
                raw_date = str(item.get("SOLAR_DATE") or "")[:10]
                iso = _parse_us_date(raw_date)
                if not iso:
                    continue
                if iso < min_date:
                    reached_cutoff = True
                    continue
                yr = int(iso[:4])
                if yr not in target_years:
                    continue
                vals = {col: _parse_yield(item.get(field))
                        for field, col in EASTMONEY_UST_FIELDS}
                if not any(v is not None for v in vals.values()):
                    continue
                row: Dict[str, Any] = {col: None for col in CSV_COLUMNS}
                row["date"] = iso
                row.update(vals)
                by_date[iso] = row

            total_pages = int(result.get("pages") or page)
            if reached_cutoff or page >= total_pages:
                break
            page += 1

        by_year: Dict[int, List[Dict[str, Any]]] = {}
        for iso in sorted(by_date):
            by_year.setdefault(int(iso[:4]), []).append(by_date[iso])
        return by_year


class FredTreasurySource(UsTreasurySource):
    """Fallback #2 — FRED constant-maturity H.15 par yield CSVs."""

    name = "fred"

    def csv_filename(self, year: int) -> str:
        return f"fred_yields_{year}.csv"

    def fetch_years(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        years: List[int],
        service: str,
        logger: Optional[logging.Logger] = None,
    ) -> Dict[int, List[Dict[str, Any]]]:
        from downloads._common import service_urls

        if not years:
            return {}
        urls = service_urls(service)
        headers = build_headers_with_referer(
            urls["fred_page"],
            extra={"Accept": "text/csv, text/plain, */*"},
        )
        min_year = min(years)
        target_years = set(years)
        by_date: Dict[str, Dict[str, Any]] = {}
        ok_tenors = 0
        for series_id, col in FRED_SERIES_BY_COL:
            resp = proxy.get(
                session,
                urls["fred_csv"],
                params={"id": series_id, "cosd": f"{min_year:04d}-01-01"},
                headers=headers,
                logger=logger,
                log_tag=f"[fred {series_id}]",
            )
            if resp is None or resp.status_code != 200:
                continue
            series = fred_series_csv_to_map(resp.text)
            if not series:
                continue
            ok_tenors += 1
            for iso, val in series.items():
                yr = int(iso[:4])
                if yr not in target_years:
                    continue
                slot = by_date.setdefault(iso, {"date": iso})
                slot[col] = val

        if ok_tenors == 0:
            return {}
        by_year: Dict[int, List[Dict[str, Any]]] = {}
        for iso in sorted(by_date):
            slot = by_date[iso]
            row = {col: slot.get(col) for col in CSV_COLUMNS}
            by_year.setdefault(int(iso[:4]), []).append(row)
        return by_year


class TreasuryGovCurrentMonthSource(UsTreasurySource):
    """Primary daily incremental — home.treasury.gov current-month CSV
    (1 tiny GET, ~200 B–2 KB, all 13 tenors for the current month)."""

    name = "treasury_cur_month"

    def csv_filename(self, year: int) -> str:
        return f"daily_yields_{year}.csv"

    def fetch_years(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        years: List[int],
        service: str,
        logger: Optional[logging.Logger] = None,
    ) -> Dict[int, List[Dict[str, Any]]]:
        from downloads._common import service_urls

        urls = service_urls(service)
        headers = build_headers_with_referer(
            urls["treasury_rates_page"],
            extra={"Accept": "text/csv, text/plain, */*"},
        )
        resp = proxy.get(
            session,
            urls["treasury_current_month_csv"],
            headers=headers,
            logger=logger,
            log_tag="[treasury current-month]",
        )
        if resp is None or resp.status_code != 200:
            return {}
        by_year: Dict[int, List[Dict[str, Any]]] = {}
        for row in yields_csv_to_rows(resp.text):
            yr = int(row["date"][:4])
            by_year.setdefault(yr, []).append(row)
        return by_year


class EastmoneyDatacenterDailyTreasurySource(UsTreasurySource):
    """Fallback #1 daily incremental — single page (15 latest rows) from
    datacenter-web.eastmoney.com RPTA_WEB_TREASURYYIELD (~2 KB)."""

    name = "eastmoney_daily"

    def csv_filename(self, year: int) -> str:
        return f"eastmoney_daily_yields_{year}.csv"

    def fetch_years(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        years: List[int],
        service: str,
        logger: Optional[logging.Logger] = None,
    ) -> Dict[int, List[Dict[str, Any]]]:
        from downloads._common import service_urls

        urls = service_urls(service)
        headers = build_headers_with_referer(
            urls["eastmoney_ust_page"],
            extra={"Accept": "application/json, text/plain, */*"},
        )
        resp = proxy.get(
            session,
            urls["eastmoney_ust_api"],
            params={
                "reportName": "RPTA_WEB_TREASURYYIELD",
                "columns": "ALL",
                "pageSize": "15",
                "pageNumber": "1",
                "sortColumns": "SOLAR_DATE",
                "sortTypes": "-1",
            },
            headers=headers,
            logger=logger,
            log_tag="[em-ust daily]",
        )
        if resp is None or resp.status_code != 200:
            return {}
        try:
            payload = resp.json()
        except (ValueError, json.JSONDecodeError):
            return {}
        items = ((payload or {}).get("result") or {}).get("data") or []
        by_date: Dict[str, Dict[str, Any]] = {}
        for item in items:
            iso = _parse_us_date(str(item.get("SOLAR_DATE") or "")[:10])
            if not iso:
                continue
            vals = {col: _parse_yield(item.get(field))
                    for field, col in EASTMONEY_UST_FIELDS}
            if not any(v is not None for v in vals.values()):
                continue
            row: Dict[str, Any] = {col: None for col in CSV_COLUMNS}
            row["date"] = iso
            row.update(vals)
            by_date[iso] = row
        by_year: Dict[int, List[Dict[str, Any]]] = {}
        for iso in sorted(by_date):
            by_year.setdefault(int(iso[:4]), []).append(by_date[iso])
        return by_year


class FredDailyTreasurySource(UsTreasurySource):
    """Fallback #2 daily incremental — last 20 days of FRED DGS* series."""

    name = "fred_daily"

    def csv_filename(self, year: int) -> str:
        return f"fred_daily_yields_{year}.csv"

    def fetch_years(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        years: List[int],
        service: str,
        logger: Optional[logging.Logger] = None,
    ) -> Dict[int, List[Dict[str, Any]]]:
        from downloads._common import service_urls

        urls = service_urls(service)
        headers = build_headers_with_referer(
            urls["fred_page"],
            extra={"Accept": "text/csv, text/plain, */*"},
        )
        cosd = (date.today() - timedelta(days=20)).isoformat()
        by_date: Dict[str, Dict[str, Any]] = {}
        ok_tenors = 0
        for series_id, col in FRED_SERIES_BY_COL:
            resp = proxy.get(
                session,
                urls["fred_csv"],
                params={"id": series_id, "cosd": cosd},
                headers=headers,
                logger=logger,
                log_tag=f"[fred-1d {series_id}]",
            )
            if resp is None or resp.status_code != 200:
                continue
            series = fred_series_csv_to_map(resp.text)
            if not series:
                continue
            ok_tenors += 1
            for iso, val in series.items():
                slot = by_date.setdefault(iso, {"date": iso})
                slot[col] = val
        if ok_tenors == 0:
            return {}
        by_year: Dict[int, List[Dict[str, Any]]] = {}
        for iso in sorted(by_date):
            slot = by_date[iso]
            row = {col: slot.get(col) for col in CSV_COLUMNS}
            by_year.setdefault(int(iso[:4]), []).append(row)
        return by_year


DEFAULT_SOURCES: tuple[UsTreasurySource, ...] = (
    TreasuryGovSource(),
    EastmoneyDatacenterTreasurySource(),
    FredTreasurySource(),
)
SOURCE_BY_NAME: Dict[str, UsTreasurySource] = {s.name: s for s in DEFAULT_SOURCES}

DAILY_SOURCES: tuple[UsTreasurySource, ...] = (
    TreasuryGovCurrentMonthSource(),
    EastmoneyDatacenterDailyTreasurySource(),
    FredDailyTreasurySource(),
)
DAILY_SOURCE_BY_NAME: Dict[str, UsTreasurySource] = {s.name: s for s in DAILY_SOURCES}


class UsTreasuryEndpoints:
    """Factory / proxy builder for the US Treasury multi-source downloader."""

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
    ) -> List[UsTreasurySource]:
        if not source_name:
            return list(DEFAULT_SOURCES)
        src = SOURCE_BY_NAME.get(source_name.strip().lower())
        if src is None:
            valid = ", ".join(SOURCE_BY_NAME)
            raise ValueError(
                f"Unknown US treasury archive source '{source_name}' (valid: {valid})")
        return [src]

    def resolve_daily_sources(
        self, source_name: Optional[str] = None,
    ) -> List[UsTreasurySource]:
        if not source_name:
            return list(DAILY_SOURCES)
        src = DAILY_SOURCE_BY_NAME.get(source_name.strip().lower())
        if src is None:
            valid = ", ".join(DAILY_SOURCE_BY_NAME)
            raise ValueError(
                f"Unknown US treasury daily source '{source_name}' (valid: {valid})")
        return [src]
