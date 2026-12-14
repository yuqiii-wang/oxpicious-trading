"""Endpoint access layer + multi-source adapters for the US overnight-rates
downloader (SOFR + IORB → ``stats.us_short_rate``).

The two sources are COMPLEMENTARY, not substitutes — one covers SOFR
(with the official percentiles + volume), the other carries IORB:

  1. ``nyfed`` (SOFR primary) — NY Fed markets API
     (``markets.newyorkfed.org``). Archive: per-year
     ``/api/rates/secured/sofr/search.json?startDate=&endDate=`` (history
     back to the series' 2018-04-02 inception); daily incremental:
     ``/api/rates/secured/sofr/last/30.json`` (1 tiny GET, ~10 KB).
     Fields: percentRate + percentPercentile1/25/75/99 + volumeInBillions
     → ``temps/us_short_rate/nyfed_sofr_<year>.csv`` /
     ``nyfed_daily_sofr_<year>.csv``
  2. ``fred`` (IORB primary + SOFR failover) — FRED ``fredgraph.csv``
     keyless CSVs (``id=SOFR``, ``id=IORB``). Archive: per-year
     ``cosd=<year>-01-01&coed=<year>-12-31``; daily incremental: 20-day
     tails (the ustreasury ``fred_daily`` pattern) →
     ``temps/us_short_rate/fred_rates_<year>.csv`` /
     ``fred_daily_rates_<year>.csv``. FRED is the ONLY keyless source for
     IORB (the Board publishes the administered rate; FRED mirrors it —
     series from 2021-07-29, when IOER/IOERR consolidated into IORB).

Every source writes the same canonical schema (``date, sofr, sofr_p1,
sofr_p25, sofr_p75, sofr_p99, sofr_volume_bn, iorb``) with the columns it
does not carry left NULL — ``builds.us_macro`` merges all present CSVs
per cell by source priority (nyfed 30/36 above fred 20/22), so a nyfed
outage degrades only the percentiles/volume while fred's SOFR cell fills
the headline rate.

Publish timing: SOFR for day D lands ~08:00 ET the NEXT business day
(~21:00 Beijing); IORB is known ahead (constant between FOMC moves).
"""
from __future__ import annotations

import json
import logging
from abc import ABC, abstractmethod
from dataclasses import replace
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

import requests

from downloads._common import (
    AntiBotProxy,
    antibot_config_for,
    build_headers_with_referer,
)
from downloads.macro.ustreasury._endpoints import fred_series_csv_to_map

# Uniform CSV schema the builds.us_macro pipeline reads.
CSV_COLUMNS = ["date", "sofr", "sofr_p1", "sofr_p25", "sofr_p75",
               "sofr_p99", "sofr_volume_bn", "iorb"]

SOFR_START_DATE = "2018-04-02"   # NY Fed SOFR series inception
DEFAULT_START_YEAR = 2018        # first year the archive walks

_NYFED_API = "https://markets.newyorkfed.org/api/rates/secured/sofr"

# fred.stlouisfed.org TARPITS requests that CLAIM a browser identity from
# this host's network: a Chrome User-Agent read-timeouts (120 s stall,
# 2026-12-04 probes — 18/18 audit failures all-time) while an honest tool
# UA returns 200 in <1 s (the same behavior that silently killed the
# ustreasury FRED fallback legs). Send the downloader's real UA; the
# service's external_request_config also sets rotate_browser_profile
# false so rotation cannot clobber it.
HONEST_UA = "oxpicious-trading-downloader/1.0"


def _parse_num(token: Any) -> Optional[float]:
    """Rate/volume cell → float ('' / '.' / None → None)."""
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


def nyfed_ref_rates_to_rows(text: str) -> Dict[str, Dict[str, Any]]:
    """NY Fed refRates JSON text → ``iso_date → canonical row`` (sorted)."""
    payload = json.loads(text or "{}")
    by_date: Dict[str, Dict[str, Any]] = {}
    for entry in payload.get("refRates") or []:
        iso = str(entry.get("effectiveDate") or "")[:10]
        if not (len(iso) == 10 and iso[4] == "-" and iso[7] == "-"):
            continue
        row: Dict[str, Any] = {col: None for col in CSV_COLUMNS}
        row["date"] = iso
        row["sofr"] = _parse_num(entry.get("percentRate"))
        row["sofr_p1"] = _parse_num(entry.get("percentPercentile1"))
        row["sofr_p25"] = _parse_num(entry.get("percentPercentile25"))
        row["sofr_p75"] = _parse_num(entry.get("percentPercentile75"))
        row["sofr_p99"] = _parse_num(entry.get("percentPercentile99"))
        row["sofr_volume_bn"] = _parse_num(entry.get("volumeInBillions"))
        if row["sofr"] is not None:
            by_date[iso] = row
    return by_date


def _rows_by_year(by_date: Dict[str, Dict[str, Any]],
                  target_years: set[int]) -> Dict[int, List[Dict[str, Any]]]:
    """Canonical rows keyed by date → ``year → rows`` (ascending) for the
    target years."""
    by_year: Dict[int, List[Dict[str, Any]]] = {}
    for iso in sorted(by_date):
        yr = int(iso[:4])
        if yr not in target_years:
            continue
        by_year.setdefault(yr, []).append(by_date[iso])
    return by_year


class UsShortRateSource(ABC):
    """Base contract for one US overnight-rates data source."""

    name: str = ""

    @abstractmethod
    def csv_filename(self, year: int) -> str:
        """Output CSV filename for *year* inside ``temps/us_short_rate/``."""

    @abstractmethod
    def fetch_years(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        years: List[int],
        service: str,
        logger: Optional[logging.Logger] = None,
    ) -> Dict[int, List[Dict[str, Any]]]:
        """Fetch rows for *years*; return ``year → rows`` for every year
        that succeeded (failed years are omitted)."""


class NyFedSofrSource(UsShortRateSource):
    """Primary SOFR source — NY Fed markets API per-year search spans
    (archive). Carries rate + percentiles + volume; no IORB."""

    name = "nyfed"

    def csv_filename(self, year: int) -> str:
        return f"nyfed_sofr_{year}.csv"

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
            urls["nyfed_rates_page"],
            extra={"Accept": "application/json, text/plain, */*"},
        )
        target_years = set(years)
        by_date: Dict[str, Dict[str, Any]] = {}
        for yr in sorted(target_years):
            resp = proxy.get(
                session,
                urls["nyfed_sofr_search"],
                params={"startDate": f"{yr:04d}-01-01",
                        "endDate": f"{yr:04d}-12-31"},
                headers=headers,
                logger=logger,
                log_tag=f"[nyfed sofr {yr}]",
            )
            if resp is None or resp.status_code != 200:
                continue
            try:
                by_date.update(nyfed_ref_rates_to_rows(resp.text))
            except (ValueError, json.JSONDecodeError):
                continue
        if not by_date:
            return {}
        return _rows_by_year(by_date, target_years)


class NyFedDailySofrSource(UsShortRateSource):
    """Primary daily incremental — NY Fed ``last/30.json`` (1 tiny GET,
    the ~30 latest published SOFR reference rates)."""

    name = "nyfed_daily"

    def csv_filename(self, year: int) -> str:
        return f"nyfed_daily_sofr_{year}.csv"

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
            urls["nyfed_rates_page"],
            extra={"Accept": "application/json, text/plain, */*"},
        )
        resp = proxy.get(
            session,
            urls["nyfed_sofr_last"],
            headers=headers,
            logger=logger,
            log_tag="[nyfed sofr last]",
        )
        if resp is None or resp.status_code != 200:
            return {}
        try:
            by_date = nyfed_ref_rates_to_rows(resp.text)
        except (ValueError, json.JSONDecodeError):
            return {}
        target_years = set(years)
        return _rows_by_year(by_date, target_years)


class FredShortRateSource(UsShortRateSource):
    """IORB primary + SOFR failover — FRED per-year fredgraph CSVs (both
    series per year; IORB is empty before its 2021-07-29 inception)."""

    name = "fred"

    def csv_filename(self, year: int) -> str:
        return f"fred_rates_{year}.csv"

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
            extra={"Accept": "text/csv, text/plain, */*",
                   "User-Agent": HONEST_UA},
        )
        target_years = set(years)
        # date → {"sofr": val, "iorb": val} — one slot per series fetch
        slots: Dict[str, Dict[str, Optional[float]]] = {}
        for series_id, col in (("SOFR", "sofr"), ("IORB", "iorb")):
            for yr in sorted(target_years):
                resp = proxy.get(
                    session,
                    urls["fred_csv"],
                    params={"id": series_id,
                            "cosd": f"{yr:04d}-01-01",
                            "coed": f"{yr:04d}-12-31"},
                    headers=headers,
                    logger=logger,
                    log_tag=f"[fred {series_id} {yr}]",
                )
                if resp is None or resp.status_code != 200:
                    continue
                series = fred_series_csv_to_map(resp.text)
                if not series:
                    continue
                for iso, val in series.items():
                    slot = slots.setdefault(iso, {})
                    slot[col] = val

        by_date: Dict[str, Dict[str, Any]] = {}
        for iso in sorted(slots):
            if int(iso[:4]) not in target_years:
                continue
            row: Dict[str, Any] = {col: None for col in CSV_COLUMNS}
            row["date"] = iso
            row["sofr"] = slots[iso].get("sofr")
            row["iorb"] = slots[iso].get("iorb")
            if row["sofr"] is not None or row["iorb"] is not None:
                by_date[iso] = row
        if not by_date:
            return {}
        return _rows_by_year(by_date, target_years)


class FredDailyShortRateSource(UsShortRateSource):
    """Daily incremental — last 20 days of FRED SOFR + IORB (2 tiny GETs;
    the ustreasury ``fred_daily`` tail pattern). Provides the IORB update
    every day AND the SOFR failover when the NY Fed leg fails."""

    name = "fred_daily"

    def csv_filename(self, year: int) -> str:
        return f"fred_daily_rates_{year}.csv"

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
            extra={"Accept": "text/csv, text/plain, */*",
                   "User-Agent": HONEST_UA},
        )
        cosd = (date.today() - timedelta(days=20)).isoformat()
        target_years = set(years)
        slots: Dict[str, Dict[str, Optional[float]]] = {}
        for series_id, col in (("SOFR", "sofr"), ("IORB", "iorb")):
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
            for iso, val in series.items():
                slots.setdefault(iso, {})[col] = val

        by_date: Dict[str, Dict[str, Any]] = {}
        for iso in sorted(slots):
            if int(iso[:4]) not in target_years:
                continue
            row: Dict[str, Any] = {col: None for col in CSV_COLUMNS}
            row["date"] = iso
            row["sofr"] = slots[iso].get("sofr")
            row["iorb"] = slots[iso].get("iorb")
            if row["sofr"] is not None or row["iorb"] is not None:
                by_date[iso] = row
        if not by_date:
            return {}
        return _rows_by_year(by_date, target_years)


ARCHIVE_SOURCES: tuple[UsShortRateSource, ...] = (
    NyFedSofrSource(),
    FredShortRateSource(),
)
SOURCE_BY_NAME: Dict[str, UsShortRateSource] = {s.name: s for s in ARCHIVE_SOURCES}

DAILY_SOURCES: tuple[UsShortRateSource, ...] = (
    NyFedDailySofrSource(),
    FredDailyShortRateSource(),
)
DAILY_SOURCE_BY_NAME: Dict[str, UsShortRateSource] = {s.name: s for s in DAILY_SOURCES}


class UsShortRateEndpoints:
    """Factory / proxy builder for the US overnight-rates downloader."""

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
    ) -> List[UsShortRateSource]:
        if not source_name:
            return list(ARCHIVE_SOURCES)
        src = SOURCE_BY_NAME.get(source_name.strip().lower())
        if src is None:
            valid = ", ".join(SOURCE_BY_NAME)
            raise ValueError(
                f"Unknown US short-rate archive source '{source_name}' (valid: {valid})")
        return [src]

    def resolve_daily_sources(
        self, source_name: Optional[str] = None,
    ) -> List[UsShortRateSource]:
        if not source_name:
            return list(DAILY_SOURCES)
        src = DAILY_SOURCE_BY_NAME.get(source_name.strip().lower())
        if src is None:
            valid = ", ".join(DAILY_SOURCE_BY_NAME)
            raise ValueError(
                f"Unknown US short-rate daily source '{source_name}' (valid: {valid})")
        return [src]
