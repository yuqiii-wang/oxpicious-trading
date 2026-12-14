"""Source paths for builds.financial_report — the five downloaded report
corpora (each dir one source; codes are per-code subdirs or JSON files).
"""
from __future__ import annotations

from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
TEMPS = _REPO_ROOT / "temps"

# SZSE listed-company periodic reports (stock H1/FY/Q PDFs per code).
SZSE_STOCK_REPORTS_DIR = TEMPS / "szse_stock_reports"
# SSE stock top-10-holder JSON payloads (one file per code).
SSE_STOCK_HOLDERS_DIR = TEMPS / "sse_stock_holders"
# SSE listed-company periodic reports (stock H1/FY/Q PDFs per code;
# crawled since 2026-12-13 — the listedinfo acw challenge is solved
# in-process by the downloader).
SSE_STOCK_REPORTS_DIR = TEMPS / "sse_stock_reports"
# SZSE ETF fund reports (quarterly + 半年度/年度 PDFs per code).
SZSE_ETF_REPORTS_DIR = TEMPS / "szse_etf_reports"
# SSE ETF fund periodic reports (半年度/年度 PDFs per code).
SSE_ETF_REPORTS_DIR = TEMPS / "sse_fund_reports"

# code suffix by stock source dir (ETF codes stay bare).
STOCK_SUFFIX_BY_SOURCE = {
    "szse_stock_reports": ".SZ",
    "sse_stock_holders": ".SS",
    "sse_stock_reports": ".SS",
}

SOURCE_DIRS = {
    "szse_stock_reports": SZSE_STOCK_REPORTS_DIR,
    "sse_stock_holders": SSE_STOCK_HOLDERS_DIR,
    "sse_stock_reports": SSE_STOCK_REPORTS_DIR,
    "szse_etf_reports": SZSE_ETF_REPORTS_DIR,
    "sse_etf_reports": SSE_ETF_REPORTS_DIR,
}
