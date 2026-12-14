"""Typed payloads for builds.financial_report (pydantic row contracts)."""
from __future__ import annotations

from datetime import date
from typing import Optional

from pydantic import BaseModel

# filename period tag → (ordinal, report period-end month/day)
TAG_PERIOD_END: dict[str, tuple[int, tuple[int, int]]] = {
    "Q1": (1, (3, 31)),
    "H1": (2, (6, 30)),
    "Q3": (3, (9, 30)),
    "FY": (4, (12, 31)),
}


class HolderRow(BaseModel):
    """One parsed holder-list row, pre-DB (the sec_holder_positions grain
    minus the registry-resolved columns holder_type / is_self / source,
    which the pipeline adds at materialization)."""

    code: str                      # DB format: ETF bare, stock WITH suffix
    sec_type: int                  # label_dim 'sec_type': 0=etf, 2=stock
    report_date: date              # the report period end
    list_type: int                 # label_dim 'holder_list_type'
    rank: int                      # 1-based position in the printed list
    holder_name: str               # verbatim (whitespace-normalized)
    holder_nature: Optional[str] = None   # the report's 股东性质 verbatim
    hold_shares: Optional[float] = None
    hold_ratio_pct: Optional[float] = None


class StockReportDividendRow(BaseModel):
    """One dividend fact parsed from a stock report's markdown, pre-DB
    (the stock_report_dividends grain minus the source/report_date
    provenance columns, which the pipeline adds at materialization)."""

    code: str                      # DB format: stock WITH suffix
    dividend_year: int             # the distribution year the fact describes
    kind: int                      # label_dim 'stock_report_dividend_kind'
    seq: int                       # the source report's period ordinal
    per_10_cash: Optional[float] = None       # 每10股派现金X元（含税）
    bonus_shares_per_10: Optional[float] = None    # 送股X股
    conversion_per_10: Optional[float] = None      # 转增X股
    total_cash: Optional[float] = None        # 合计派发现金股息总额（含税）, yuan
    payout_ratio_pct: Optional[float] = None  # 占归母净利润比例
    record_date: Optional[date] = None        # 股权登记日 (kind 1)
    ex_date: Optional[date] = None            # 除息交易日 (kind 1)
    pay_date: Optional[date] = None           # 派息日 (kind 1)


class ParsedReport(BaseModel):
    """The holder + dividend tables parsed out of ONE report file (or SSE
    payload)."""

    code: str
    report_date: date
    source: str                    # szse_stock_reports | sse_stock_holders | szse_etf_reports | sse_etf_reports
    rows: list[HolderRow] = []
    dividend_rows: list[StockReportDividendRow] = []   # stock reports only
    # True when the report SHOULD carry holder tables (H1/FY stock, FY
    # fund) but none were found by the keyword pass — the LLM-locate
    # fallback fires on these.
    needs_llm_fallback: bool = False
    md_headings: list[str] = []    # the MD heading outline (LLM fallback input)
    md_path: Optional[str] = None  # the cached MD file (LLM section extraction)
    note: Optional[str] = None     # human-readable parse outcome
