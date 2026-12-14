"""SZSE ETF/fund (tab2) archive market data download — day by day.

Uses CATALOGID=1815_stock, TABKEY=tab2 from
https://www.szse.cn/market/trend/archive/index.html. Writes
``szse_etf_{YYYYMMDD}.xlsx/.csv`` under ``temps/sse_archive/``.

DB-first mode: queries ``stats.etf_identity`` (exchange='SZ').

Class motion (behavior-preserving, 2026-11-07): the orchestration function
``download_szse_archive_etf`` is now the method of the same name on
``SzseArchiveMarket`` (same signature and body); the endpoint/service
constants and the tiny param/log-tag builders stay module-level.
"""
from __future__ import annotations

import random
from datetime import date
from pathlib import Path
from typing import Dict, Optional

import requests

from downloads._common import DEFAULT_START_DATE, service_urls
from downloads._common.exchanges.szse import (
    build_headers,
    run_szse_download,
)

from _common.non_daily_progress import ChunkPlan, ChunkProgressSync

SERVICE = "downloads.etf.szse.archive"

# Endpoint URLs — the service's external_request_config JSON row (urls
# object) is the single source; a missing role raises at the point of use.
URLS = service_urls(SERVICE)
REFERER_ARCHIVE = URLS["referer_archive"]


ETF_EXTRA_PARAMS: Dict[str, Optional[str]] = {
    "txtHistoryMaxDate": None,
    "radioClass": "15,16,18,38,55,56,58,65,MF",
    "txtSite": "all",
}

SECURITY_CFGS: Dict[str, Dict[str, object]] = {
    "etf": {
        "catalogid": "1815_stock",
        "tabkey": "tab2",
        "prefix": "szse_etf",
        "extra": ETF_EXTRA_PARAMS,
    },
}

DB_TABLE_BY_TYPE: Dict[str, str] = {
    "etf": "stats.etf_identity",
}

ARCHIVE_HEADERS = build_headers(REFERER_ARCHIVE)


def _build_archive_params(security_type: str, trade_date: date) -> Dict[str, object]:
    cfg = SECURITY_CFGS[security_type]
    date_str = trade_date.strftime("%Y-%m-%d")
    params: Dict[str, object] = {
        "SHOWTYPE": "xlsx",
        "CATALOGID": cfg["catalogid"],
        "TABKEY": cfg["tabkey"],
        "txtBeginDate": date_str,
        "random": random.random(),
    }
    extra = cfg["extra"]
    if extra:
        for k, v in extra.items():
            params[k] = date_str if v is None else v
    return params


def _archive_log_tag(security_type: str, ymd: str) -> str:
    return f"[{security_type} {ymd}]"


class SzseArchiveMarket:
    """The SZSE ETF archive market-data download — the former module-level
    ``download_szse_archive_etf`` function, now the method of the same name
    with the same signature and body. Stateless: out_root / date range /
    pacing / session stay per-call arguments."""

    def download_szse_archive_etf(
        self,
        out_root: Optional[str] = None,
        end_date: Optional[str] = None,
        start_date: str = DEFAULT_START_DATE,
        sleep_sec: Optional[float] = None,
        session: Optional[requests.Session] = None,
    ) -> dict:
        # The daily market-archive path paces at 5s via the service file's
        # "market" request_type row (the default row's 90s is the quarterly-
        # reports sweep); sleep_sec still overrides the row's base when given.
        #
        # The chunk ledger (monitor.non_daily_progress): the per-date loop
        # lives in the shared run_szse_download helper, so this side wraps
        # the whole pass as ONE "run" chunk (started → done, failed on
        # exception).
        progress = ChunkProgressSync(SERVICE, "run")
        progress.begin(ChunkPlan(chunk_kind="run", chunks=["run"]))
        try:
            progress.chunk_started("run")
            result = run_szse_download(
                caller_file=str(Path(__file__).resolve()),
                out_dirname="szse_archive",
                banner_label="archive-etf",
                security_cfgs=SECURITY_CFGS,
                headers=ARCHIVE_HEADERS,
                params_builder=_build_archive_params,
                log_tag_fn=_archive_log_tag,
                out_root=out_root,
                end_date=end_date,
                start_date=start_date,
                security_types=["etf"],
                sleep_sec=sleep_sec,
                session=session,
                service=SERVICE,
                request_type="market",
                exchange="SZ",
                db_table_by_type=DB_TABLE_BY_TYPE,
                db_exchange="SZ",
            )
            progress.chunk_done("run")
            return result
        except BaseException:
            progress.chunk_failed("run", "download failed")
            raise
        finally:
            progress.finish(success=True)
