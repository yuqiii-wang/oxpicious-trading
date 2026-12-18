"""Build stock dividend (利润分配/分红) data into ``stats.stock_dividends``.

TWO sources, tried FIRST → fallback PER CODE:

  1. REPORT — the financial-report corpus' implementation (执行情况)
     facts, parsed by the nightly ``builds.financial_report`` out of the
     downloaded ``temps/szse_stock_reports/**.md`` into
     ``stats.stock_report_dividends`` (kind=implementation, ex_date set).
     This build maps 每10股派X元 → per share and folds the facts per
     (code, ex_dividend_date); rows get ``source='REPORT'``. A code with
     no usable report facts falls back to source 2 (the report corpus
     currently covers SZSE stocks only — SSE codes always fall back).
  2. Per-stock CSVs produced by two request-based downloaders, one file
     per stock per download date as ``{code}_dividend_{YYYYMMDD}.csv``
     (legacy files without a date suffix are also supported):

     • SSE  — ``downloads.stock.sse.dividend``  → ``temps/sse_archive/``
       (SSE commonQuery.do, sqlId COMMON_SSE_CP_GPJCTPZ_GPLB_LRFP_FH_L)
     • SZSE — ``downloads.stock.szse.dividend`` → ``temps/szse_archive/``
       (cninfo webapi.cninfo.com.cn p_sysapi1139 分红转增信息)

When multiple CSVs exist for the same code (from different download dates),
this script loads only the LATEST one (highest date suffix). Legacy files
(``{code}_dividend.csv`` without a date) are used only when no dated file
exists for that code.

Report rows MERGE over the CSV rows (union by PK): the CSV row stays the
base (its announcement_date / prices / name survive), non-null report
fields win (record_date + pre-tax per-share cash), and report-only
ex-dates are added — a report-covered code keeps its full pre-report CSV
history. The upsert PK is (code, ex_dividend_date), so re-runs are
idempotent and each key carries its best merged facts.

OUTSTANDING PLANS (2026-12-06): the report corpus' PLAN facts (announced
distributions, no ex-date yet) also land — folded per (code,
dividend_year) into the truth table's ``ex_dividend_date IS NULL`` rows
(source='REPORT', announcement_date = the source report's date), one
outstanding plan per year via the partial unique index. A plan an
implemented event already covers (same per-share, ex-date after the
announcement) is skipped, and the purge removes any stale plan row whose
event has since landed — the plan is a distribution's pre-implementation
face, never a second row for a landed one. Dated-event consumers filter
``ex_dividend_date IS NOT NULL``.

CSV schema (shared by both sources — cninfo leaves the columns it does not
provide empty, so they are stored as NULL):
    公告日期, 证券代码, 证券简称, 股权登记日, 除息交易日,
    每股红利(含税)(元), 每股红利(税后)(元), 分红总额(万元),
    除息前日收盘价, 除息报价, 总股本(万股)

Unit consolidation (2026-12-09): the CSV's 分红总额(万元) / 总股本(万股)
are scaled ×10,000 at parse — the DB stores ``total_dividend`` in **元**
and ``total_shares`` in shares, and the report-corpus fold (total_cash,
already 元) lands direct.

Notes:
  • ``公告日期`` is left blank by the SSE 分红 API — stored as NULL. The
    SZSE (cninfo) API DOES populate it (F018D 实施方案公告日期).
  • Stock code is suffixed with ``.SS`` (Shanghai) or ``.SZ`` (Shenzhen)
    to match ``stats.stock_identity.code``. Bare 6-digit codes in the CSV
    are suffixed before insert.
  • PK (code, ex_dividend_date) means upsert is idempotent — re-running
    the script on the same data is safe.
  • Empty dividend CSVs (stocks with no dividend history) are silently
    skipped — they don't contribute any rows to the DB.
  • In all-stocks mode, only stocks whose ``stats.sec_classification``
    row has ``is_active=TRUE`` (>=1 record in ``stock_identity`` within
    the trailing 365 days) are loaded. Delisted / dead stocks are
    skipped. Single-stock ``--code`` mode bypasses this filter.

Usage:
  python -m builds.stock.dividends                    # all SSE + SZSE stocks
  python -m builds.stock.dividends --code 600008      # single SSE stock
  python -m builds.stock.dividends --code 000651      # single SZSE stock
  python -m builds.stock.dividends --force            # truncate first
  python -m builds.stock.dividends --archive          # repair mode

With --archive (user-directed 2026-12-16, _common.archive_compare): the
merged dividend source (the report fold + the latest CSVs — exactly the
rows the run would upsert) is compared against stats.stock_dividends
over the FULL history on the (code, ex_dividend_date) event key; every
event missing from the DB plus every shared event whose staged numeric
dividend fields diverged (6-dp tolerance) is upserted. DB-only rows are
reported, never deleted — in archive mode the implemented-plan purge is
skipped too (archive never purges; the next plain run folds the plans).
Outstanding plans (ex_dividend_date NULL) are outside the comparison's
dated key. Mutually exclusive with --force (validated centrally).
"""
from __future__ import annotations

import csv
import datetime
import glob
import os
import re
import sys
import time
from operator import itemgetter
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from builds.stock.__main__ import StockBuild
from _common.build_commons import PROJECT_ROOT
from _common.db_commons import get_db_connection
from _common.db_commons._router import read_pool_async, read_target_async
from _common.labels import STOCK_REPORT_DIVIDEND_KIND_CODE
from _common.non_daily_progress import ChunkPlan, ChunkProgress
from _common.sql_views import render_sql_view
from _common.sql_writes import load_sql_write, render_sql_write

from _common.log_setup import setup_logging  # noqa: E402
from builds._commons.units import YUAN_PER_WAN
logger = setup_logging("dividends")

# ============================================================================
# Paths + constants
# ============================================================================
SERVICE = "builds.stock.dividends"

# the SQL tree locations (view templates / write actions mirror this
# module) — the table-named leaf.
_ACTIONS = "builds/stock/dividends/__main__/stock_dividends/"

SSE_ARCHIVE_DIR = os.path.join(PROJECT_ROOT, "temps", "sse_archive")
SZSE_ARCHIVE_DIR = os.path.join(PROJECT_ROOT, "temps", "szse_archive")

# CSV column → DB column map. The CSV uses Chinese headers (mirroring the
# SSE API); the DB uses English snake_case names.
CSV_TO_DB = {
    "公告日期":         "announcement_date",
    "证券代码":         "code_raw",
    "证券简称":         "name",
    "股权登记日":       "record_date",
    "除息交易日":       "ex_dividend_date",
    "每股红利(含税)(元)": "dividend_per_share_pre_tax",
    "每股红利(税后)(元)": "dividend_per_share_post_tax",
    "分红总额(万元)":   "total_dividend",
    "除息前日收盘价":   "pre_close_price",
    "除息报价":         "open_price",
    "总股本(万股)":     "total_shares",
}

# DB columns in the order they appear in bulk_upsert rows. `code` is added
# later (with .SS / .SZ suffix); `source` is set per-row ('SSE' or 'SZSE');
# `last_updated` has a DB default (NOW()).
DB_COLUMNS = [
    "code",
    "name",
    "announcement_date",
    "record_date",
    "ex_dividend_date",
    "dividend_per_share_pre_tax",
    "dividend_per_share_post_tax",
    "total_dividend",
    "pre_close_price",
    "open_price",
    "total_shares",
    "source",
]


# ============================================================================
# CSV reader
# ============================================================================
def _to_date(val: str) -> Optional[datetime.date]:
    """Parse 'YYYY-MM-DD' → datetime.date. Returns None for empty/invalid."""
    if not val:
        return None
    s = str(val).strip()
    if not s or s in ("-", "--", "null", "NULL"):
        return None
    try:
        return datetime.date.fromisoformat(s)
    except (ValueError, TypeError):
        return None


def _to_num(val: str) -> Optional[float]:
    """Parse a numeric CSV cell to float. Returns None for empty/invalid.

    The SSE API returns numeric fields as strings; '-' / '' markers are
    treated as NULL.
    """
    if val is None:
        return None
    s = str(val).strip()
    if not s or s in ("-", "--", "null", "NULL", "None", "nan", "NaN"):
        return None
    s = s.replace(",", "").replace("，", "").replace(" ", "")
    try:
        v = float(s)
        return v if np.isfinite(v) else None
    except (ValueError, TypeError):
        return None


def _read_dividend_csv(path: str, exchange: str, source: str) -> List[Dict[str, Any]]:
    """Read one {code}_dividend.csv and return a list of DB-row dicts.

    The CSV's bare 6-digit code is suffixed with *exchange* (``SS`` for
    Shanghai, ``SZ`` for Shenzhen) before insert, matching the format used
    in ``stats.stock_identity.code``. *source* is set on every row
    (``'SSE'`` or ``'SZSE'``) so the DB's ``source`` column reflects the
    data origin.
    """
    rows: List[Dict[str, Any]] = []
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for raw in reader:
                # Skip empty rows (the SSE API occasionally returns blank
                # rows for stocks with no dividend history).
                if not raw.get("除息交易日"):
                    continue
                ex_date = _to_date(raw.get("除息交易日", ""))
                if ex_date is None:
                    continue  # malformed row, skip
                code_raw = str(raw.get("证券代码", "")).strip()
                # SSE CSVs are canonicalized to "NNNNNN.SS" by
                # ensure_canonical_csv; SZSE CSVs keep the bare 6-digit
                # code. Accept both — the directory's exchange arg stays
                # authoritative for the DB suffix.
                if "." in code_raw:
                    code_raw = code_raw.split(".")[0]
                if not code_raw or not code_raw.isdigit():
                    continue
                code = f"{code_raw.zfill(6)}.{exchange}"
                # 万元 → 元 and 万股 → shares (2026-12-09 unit consolidation)
                total_dividend = _to_num(raw.get("分红总额(万元)", ""))
                total_shares = _to_num(raw.get("总股本(万股)", ""))
                row = {
                    "code": code,
                    "name": (raw.get("证券简称") or "").strip() or None,
                    "announcement_date": _to_date(raw.get("公告日期", "")),
                    "record_date": _to_date(raw.get("股权登记日", "")),
                    "ex_dividend_date": ex_date,
                    "dividend_per_share_pre_tax":
                        _to_num(raw.get("每股红利(含税)(元)", "")),
                    "dividend_per_share_post_tax":
                        _to_num(raw.get("每股红利(税后)(元)", "")),
                    "total_dividend":
                        None if total_dividend is None
                        else total_dividend * YUAN_PER_WAN,
                    "pre_close_price":
                        _to_num(raw.get("除息前日收盘价", "")),
                    "open_price": _to_num(raw.get("除息报价", "")),
                    "total_shares":
                        None if total_shares is None
                        else total_shares * YUAN_PER_WAN,
                    "source": source,
                }
                rows.append(row)
    except (OSError, csv.Error) as e:
        logger.warning(f"    [WARN] Failed to read {path}: {e}")
    return rows


# Each source directory paired with its exchange and source label.
# SSE codes:  600xxx/601xxx/603xxx/605xxx/688xxx → SS
# SZSE codes: 000xxx/001xxx/002xxx/003xxx/300xxx/301xxx → SZ
SOURCE_DIRS = [
    (SSE_ARCHIVE_DIR,  "SS", "SSE"),
    (SZSE_ARCHIVE_DIR, "SZ", "SZSE"),
]

# SSE-exclusive prefixes (6xx). Everything else found in the SZSE dir is
# treated as SZSE. Used to resolve --code to the right directory.
_SSE_CODE_PREFIXES = ("600", "601", "603", "605", "688")


def _resolve_code_source(bare_code: str) -> Tuple[str, str, str]:
    """Return (archive_dir, exchange, source) for a bare 6-digit code.

    SSE prefixes (600/601/603/605/688) → SSE_ARCHIVE_DIR, 'SS', 'SSE'.
    All others → SZSE_ARCHIVE_DIR, 'SZ', 'SZSE'.
    """
    if bare_code[:3] in _SSE_CODE_PREFIXES:
        return (SSE_ARCHIVE_DIR, "SS", "SSE")
    return (SZSE_ARCHIVE_DIR, "SZ", "SZSE")


# Regex patterns for dividend CSV filenames.
#   New:  {code}_dividend_{YYYYMMDD}.csv  — date suffix from download date
#   Legacy: {code}_dividend.csv           — pre-date-suffix convention
_RE_DATED = re.compile(r'^(\d{6})_dividend_(\d{8})\.csv$')
_RE_LEGACY = re.compile(r'^(\d{6})_dividend\.csv$')


def _extract_code_date(path: str) -> Optional[Tuple[str, str]]:
    """Extract (bare_code, sort_key) from a dividend CSV path.

    ``sort_key`` is the 8-digit date suffix for new-format files, or '0' for
    legacy files (so any dated file outranks a legacy file). Returns None if
    the filename doesn't match either dividend CSV pattern.
    """
    base = os.path.basename(path)
    m = _RE_DATED.match(base)
    if m:
        return (m.group(1), m.group(2))
    m = _RE_LEGACY.match(base)
    if m:
        return (m.group(1), "0")
    return None


def _find_latest_dividend_csvs(archive_dir: str) -> Dict[str, str]:
    """Find the latest dividend CSV per stock code in ``archive_dir``.

    Globs both ``*_dividend_*.csv`` (new dated format) and ``*_dividend.csv``
    (legacy). For each stock code, returns the file with the highest date
    suffix. Legacy files (no date) rank below any dated file.

    Returns ``{bare_code: path_to_latest_csv}``.
    """
    latest: Dict[str, Tuple[str, str]] = {}  # code → (sort_key, path)
    # Glob both patterns — they're mutually exclusive (a file ending in
    # _dividend.csv cannot also end in _dividend_YYYYMMDD.csv).
    for pattern in ("*_dividend_*.csv", "*_dividend.csv"):
        for p in glob.glob(os.path.join(archive_dir, pattern)):
            result = _extract_code_date(p)
            if result is None:
                continue
            code, sort_key = result
            if code not in latest or sort_key > latest[code][0]:
                latest[code] = (sort_key, p)
    return {code: path for code, (_, path) in latest.items()}


def _find_latest_for_code(archive_dir: str, bare_code: str) -> Optional[str]:
    """Find the latest dividend CSV for a single stock code.

    Returns the path to the file with the highest date suffix, or the legacy
    file if no dated files exist. Returns None if no file is found.
    """
    latest = _find_latest_dividend_csvs(archive_dir)
    return latest.get(bare_code)


def _fetch_active_stock_codes() -> Optional[set]:
    """Return the set of active stock codes (with .SS/.SZ suffix) from
    ``stats.sec_classification`` (type='stock', is_active=TRUE), or None
    if the table has no rows (e.g. classification not yet built).

    A security is marked active iff it has >=1 record in
    ``stats.stock_identity`` within the trailing 365 days (see
    ``builds.classification.sector_industry.upsert._update_is_active``).
    Used to filter dividend CSV files so we don't read / upsert data for
    delisted stocks (whose dividend history is no longer relevant).
    """
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT code FROM stats.sec_classification "
                "WHERE type = 'stock' AND is_active = TRUE"
            )
            rows = cur.fetchall()
    finally:
        conn.close()
    if not rows:
        return None
    # Whole-column extraction (positional single-column rows)
    return set(map(itemgetter(0), rows))


# ============================================================================
# Report source — the FIRST dividend source (the CSVs are the fallback)
# ============================================================================
REPORT_SOURCE = "REPORT"

# The report fact's fields that overlay an existing CSV row (non-null
# wins). The report corpus carries record/ex/pay dates + the per-10 cash
# amount but no announcement date, post-tax amount, totals, prices or
# share counts — those CSV-only fields survive the merge untouched.
REPORT_OVERLAY_FIELDS = ("record_date", "dividend_per_share_pre_tax")


class ReportDividendSource:
    """The FIRST dividend source: the implementation (执行情况) facts the
    nightly ``builds.financial_report`` parsed out of the downloaded
    stock financial-report markdown corpus into
    ``stats.stock_report_dividends`` (kind=implementation, ex_date set).

    ``load()`` fetches the whole fact set (small — the report corpus)
    through the lag-gated routed read path and folds it per
    (code, ex_dividend_date): several reports restate the same
    distribution (an H1's 执行情况 and a later FY's restatement), so
    facts merge OLDEST → NEWEST report_date with non-null winning per
    field — the builds.financial_report fold idiom.
    ``merge_over`` then overlays the mapped rows onto the CSV rows: the
    CSV row stays the base, non-null report fields win, report-only
    ex-dates are appended. Codes with NO scoped facts simply fall back
    to their CSV rows unchanged.
    """

    SOURCE = REPORT_SOURCE
    # The reports state 每10股派X元; the table is per single share — the
    # same ÷10 the cninfo downloader applies to its 派息比例.
    _PER10_DIVISOR = 10.0

    def __init__(self) -> None:
        # (code, ex_dividend_date) → folded fact row, already in the
        # stock_dividends row shape (source='REPORT').
        self._by_key: Dict[Tuple[str, datetime.date], Dict[str, Any]] = {}
        # (code, dividend_year) → folded OUTSTANDING-PLAN row (ex-date
        # None; the corpus' announced distributions awaiting
        # implementation — the truth table's plan face).
        self._plans: Dict[Tuple[str, int], Dict[str, Any]] = {}

    async def load(self) -> int:
        """Fetch + fold the implementation facts. Returns the folded
        event count."""
        view = render_sql_view(
            "builds/stock/dividends/__main__/report_implementation",
            kind=STOCK_REPORT_DIVIDEND_KIND_CODE["implementation"],
        )
        route = await read_target_async()
        detail = (f"backlog {route.backlog_bytes / 1048576:.1f}MB"
                  if route.backlog_bytes is not None else "probe failed")
        logger.info(f"    [report] read pool -> {route.target} ({detail})")
        pool = await read_pool_async()
        async with pool.acquire() as rc:
            records = await rc.fetch(view.sql, *view.params)
        facts: List[Dict[str, Any]] = [
            {"code": rec["code"], "ex_date": rec["ex_date"],
             "record_date": rec["record_date"],
             "per_10_cash": rec["per_10_cash"],
             "report_date": rec["report_date"]}
            for rec in records
        ]
        facts.sort(key=itemgetter("code", "ex_date", "report_date"))
        for fact in facts:
            row = self.db_row(fact)
            key = (row["code"], row["ex_dividend_date"])
            prev = self._by_key.get(key)
            if prev is None:
                self._by_key[key] = row
                continue
            for field in REPORT_OVERLAY_FIELDS:
                if row[field] is not None:
                    prev[field] = row[field]
        logger.info(f"    → {len(records)} implementation facts folded "
                    f"into {len(self._by_key)} ex-date events "
                    f"({len({k[0] for k in self._by_key})} codes)")
        return len(self._by_key)

    async def load_plans(self) -> int:
        """Fetch + fold the PLAN facts (kind=plan — the announced
        distributions no report dates yet). One OUTSTANDING-PLAN row per
        (code, dividend_year), the corpus fold (OLDEST → NEWEST
        report_date, non-null wins per field): the year's last-reported
        plan wording carries. Returns the folded plan count."""
        view = render_sql_view(
            "builds/stock/dividends/__main__/report_plans",
            kind=STOCK_REPORT_DIVIDEND_KIND_CODE["plan"],
        )
        pool = await read_pool_async()
        async with pool.acquire() as rc:
            records = await rc.fetch(view.sql, *view.params)
        for rec in records:
            key = (rec["code"], int(rec["dividend_year"]))
            row = {
                "code": rec["code"],
                "announcement_date": rec["report_date"],
                "dividend_year": key[1],
                "dividend_per_share_pre_tax": (
                    round(float(rec["per_10_cash"]) / 10.0, 6)
                    if rec["per_10_cash"] is not None else None),
                "total_dividend": (
                    # stock_report_dividends.total_cash is already 元 —
                    # direct (the former ÷1e4 → 万元 fold is gone with the
                    # 2026-12-09 unit consolidation)
                    round(float(rec["total_cash"]), 4)
                    if rec["total_cash"] is not None else None),
            }
            prev = self._plans.get(key)
            if prev is None:
                self._plans[key] = row
                continue
            for field in ("announcement_date",
                          "dividend_per_share_pre_tax",
                          "total_dividend"):
                if row[field] is not None:
                    prev[field] = row[field]
        logger.info(f"    → {len(records)} plan facts folded into "
                    f"{len(self._plans)} outstanding plans "
                    f"({len({k[0] for k in self._plans})} codes)")
        return len(self._plans)

    def plans_outstanding(
        self, event_rows: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """The folded plans with NO matching implemented event — same
        code, per-share equal within 0.001 yuan, ex-date on/after the
        plan's announcement. A matched plan is its event's
        pre-implementation face: dropped here, and the same rule (as the
        rendered purge action) removes any stale row a previous run
        wrote once the event arrives."""
        out: List[Dict[str, Any]] = []
        n_superseded = 0
        for (code, _year), p in sorted(self._plans.items()):
            dps = p["dividend_per_share_pre_tax"]
            ann = p["announcement_date"]
            if dps is not None and ann is not None and any(
                    e["code"] == code
                    and e["ex_dividend_date"] is not None
                    and e["dividend_per_share_pre_tax"] is not None
                    and abs(float(e["dividend_per_share_pre_tax"]) - dps)
                    < 0.001
                    and e["ex_dividend_date"] >= ann
                    for e in event_rows):
                n_superseded += 1
                continue
            out.append(p)
        logger.info(f"    → {len(out)} plans outstanding "
                    f"({n_superseded} superseded by implemented events)")
        return out

    @staticmethod
    def db_row(fact: Dict[str, Any]) -> Dict[str, Any]:
        """One fact → a ``stats.stock_dividends`` row dict (source=
        'REPORT'). The fields the corpus does not carry stay NULL —
        they fill from a CSV row at merge time when one exists."""
        cash = fact["per_10_cash"]
        return {
            "code": fact["code"],
            "name": None,
            "announcement_date": None,
            "record_date": fact["record_date"],
            "ex_dividend_date": fact["ex_date"],
            "dividend_per_share_pre_tax": (
                round(float(cash) / ReportDividendSource._PER10_DIVISOR, 6)
                if cash is not None else None),
            "dividend_per_share_post_tax": None,
            "total_dividend": None,
            "pre_close_price": None,
            "open_price": None,
            "total_shares": None,
            "source": ReportDividendSource.SOURCE,
        }

    def merge_over(
        self,
        csv_rows: List[Dict[str, Any]],
        codes: Optional[set],
    ) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
        """Overlay the scope's report rows onto the CSV rows.

        ``codes`` is the scope's suffixed-code set (None = no filter).
        Per (code, ex_dividend_date) key: a CSV row stays the base and
        the non-null report fields overlay it (its source flips to
        REPORT — the report facts are the authoritative overlay); a
        report-only key is appended as-is. Returns the merged row list
        and the merge stats (report_codes / report_events /
        overlay_events / report_only_events).
        """
        scoped = self.rows_for_codes(codes)
        merged = list(csv_rows)
        index_by_key: Dict[Tuple[str, datetime.date], Dict[str, Any]] = {
            (r["code"], r["ex_dividend_date"]): r for r in merged}
        n_overlay = 0
        for key, row in scoped.items():
            base = index_by_key.get(key)
            if base is None:
                merged.append(row)
                continue
            n_overlay += 1
            for field in REPORT_OVERLAY_FIELDS:
                if row[field] is not None:
                    base[field] = row[field]
            base["source"] = self.SOURCE
        stats = {
            "report_codes": len({k[0] for k in scoped}),
            "report_events": len(scoped),
            "overlay_events": n_overlay,
            "report_only_events": len(scoped) - n_overlay,
        }
        return merged, stats

    def rows_for_codes(
        self, codes: Optional[set]
    ) -> Dict[Tuple[str, datetime.date], Dict[str, Any]]:
        """The folded rows for the scope's codes (None = no filter)."""
        if codes is None:
            return dict(self._by_key)
        return {k: v for k, v in self._by_key.items() if k[0] in codes}


# ============================================================================
# Main pipeline — StockDividendsBuild entry class
# ============================================================================
class StockDividendsBuild(StockBuild):
    """``python -m builds.stock.dividends`` — SSE+SZSE dividends loader.

    The only build with fully custom flags (bare 6-digit --code without
    exchange suffix; no date args), so add_arguments/apply_args are
    custom. Also the only build mixing a sync DB read (the
    sec_classification.is_active prefilter in _fetch_active_stock_codes)
    with the async bulk write.
    """

    title = "STOCK DIVIDENDS BUILDER  ·  SSE + SZSE  →  stats.stock_dividends"
    component = "dividends"
    # StockBuild delegates argv to its pipeline.cli (allow_unknown_args
    # True); this child owns its argparse — restore the strict default.
    allow_unknown_args = False

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--code", type=str, default=None,
            help="Single-stock mode: load dividend data for one stock "
                 "(bare 6-digit code, e.g. 600008 for SSE, 000651 for SZSE). "
                 "The exchange is auto-detected from the code prefix.",
        )
        parser.add_argument(
            "--force", action="store_true",
            help="Truncate stats.stock_dividends before loading (full reload).",
        )
        # --archive (user-directed 2026-12-16): the repair run mode — its
        # --force conflict is validated centrally in DataPipeline.parse_argv.
        self.add_archive_arg(parser)

    def header_fields(self) -> dict:
        return {
            "Report source": "stats.stock_report_dividends "
                             "(kind=implementation) → source='REPORT'",
            "SSE dir":   SSE_ARCHIVE_DIR,
            "SZSE dir":  SZSE_ARCHIVE_DIR,
            "Mode":      "archive (full source-vs-DB comparison)"
                         if self.args.archive
                         else (f"single-stock ({self.args.code})"
                               if self.args.code
                               else "all SSE + SZSE stocks"),
            "Force":     str(self.args.force),
        }

    async def run(self) -> None:
        from _common.build_commons import bulk_upsert_async, truncate_table_async

        args = self.args

        # ------------------------------------------------------------------
        # 1. Discover dividend CSV files (the FALLBACK source)
        # ------------------------------------------------------------------
        logger.info("\n[1/4] Discovering dividend CSV files …")
        # Build a list of (path, exchange, source) tuples. For each stock
        # code, only the LATEST CSV (by date suffix) is loaded — older files
        # from previous download dates are ignored. Legacy files without a
        # date suffix are used only when no dated file exists for that code.
        # Missing CSVs are NOT fatal here — step 2 keeps the run alive on
        # report facts (the FIRST source) alone.
        file_specs: List[Tuple[str, str, str]] = []
        if args.code:
            bare = args.code.split(".")[0]
            archive_dir, exchange, source = _resolve_code_source(bare)
            path = _find_latest_for_code(archive_dir, bare)
            if path is None:
                logger.warning(f"    [WARN] No dividend CSV for {bare} found "
                      f"in {archive_dir} — report facts may still cover it")
            else:
                file_specs.append((path, exchange, source))
        else:
            for archive_dir, exchange, source in SOURCE_DIRS:
                latest_map = _find_latest_dividend_csvs(archive_dir)
                for code in sorted(latest_map):
                    file_specs.append((latest_map[code], exchange, source))
        logger.info(f"    → {len(file_specs)} dividend CSV files found "
              f"(SSE + SZSE)")
        if not file_specs:
            logger.info("    [INFO] No dividend CSV files — the run proceeds "
                  "on report facts alone (run `python -m "
                  "downloads.stock.sse.dividend` and/or `python -m "
                  "downloads.stock.szse.dividend` to refresh the fallback "
                  "corpus).")

        # Filter to active stocks (sec_classification.is_active=TRUE). Skip in
        # single-stock mode (explicit --code is always processed). If
        # sec_classification has no stock rows yet (classification not built),
        # skip the filter to avoid dropping all data. The same set gates the
        # report-sourced rows (step 2) so both sources share one scope.
        active_codes: Optional[set] = None
        if not args.code:
            active_codes = _fetch_active_stock_codes()
            if active_codes is not None:
                filtered: List[Tuple[str, str, str]] = []
                n_dropped = 0
                for path, suffix, source in file_specs:
                    result = _extract_code_date(path)
                    if result is None:
                        continue
                    bare_code = result[0]
                    full_code = f"{bare_code}.{suffix}"
                    if full_code in active_codes:
                        filtered.append((path, suffix, source))
                    else:
                        n_dropped += 1
                logger.info(f"    → is_active filter: kept {len(filtered)}, "
                      f"dropped {n_dropped} (delisted / no recent identity "
                      f"records) out of {len(file_specs)}")
                file_specs = filtered
                if not file_specs:
                    logger.info("    [INFO] No active stock dividend CSV files "
                          "to process — the run proceeds on report facts "
                          "alone.")
            else:
                logger.info("    → sec_classification empty, skipping is_active "
                      "filter")

        # ------------------------------------------------------------------
        # 2. Load the report facts (the FIRST source)
        # ------------------------------------------------------------------
        logger.info("\n[2/4] Loading report-sourced dividend facts …")
        report = ReportDividendSource()
        await report.load()
        await report.load_plans()
        # The report scope mirrors the CSV scope: the single --code, else
        # the is_active-filtered universe (None = no filter). The facts are
        # SZSE-only — an SSE --code finds none and falls back to CSVs.
        if args.code:
            bare = args.code.split(".")[0]
            _archive_dir, exchange, _source = _resolve_code_source(bare)
            report_scope: Optional[set] = {f"{bare}.{exchange}"}
        else:
            report_scope = active_codes
        scoped_events = report.rows_for_codes(report_scope)
        if not file_specs and not scoped_events:
            if args.code:
                logger.error(f"    [FATAL] No dividend CSV and no report "
                      f"facts for {args.code}")
            else:
                logger.error("    [FATAL] No dividend CSV files and no "
                      "report facts. Run `python -m "
                      "downloads.stock.sse.dividend` / `python -m "
                      "downloads.stock.szse.dividend` and/or `python -m "
                      "builds.financial_report` first.")
            sys.exit(1)
        if scoped_events:
            logger.info(f"    → {len({k[0] for k in scoped_events})} codes "
                  "report-covered — their CSV rows merge under the report "
                  "facts, every other code falls back to CSVs")
        else:
            logger.info("    → no scoped report facts — every code falls "
                  "back to CSVs")

        # ------------------------------------------------------------------
        # 3. Read all CSVs into DB rows + merge the report rows over them
        # ------------------------------------------------------------------
        logger.info("\n[3/4] Reading dividend CSVs …")
        all_rows: List[Dict[str, Any]] = []
        n_files_with_data = 0
        n_files_empty = 0
        for path, exchange, source in file_specs:
            rows = _read_dividend_csv(path, exchange, source)
            if rows:
                all_rows.extend(rows)
                n_files_with_data += 1
            else:
                n_files_empty += 1
        logger.info(f"    → {len(all_rows):,} dividend rows from {n_files_with_data} files "
              f"({n_files_empty} empty)")
        if not all_rows:
            logger.info("    [INFO] No CSV dividend rows — report facts "
                        "carry the run")

        # Dedupe by (code, ex_dividend_date) — keep last in case multiple CSV
        # files reference the same stock (e.g. downloaded twice).
        seen: set = set()
        deduped: List[Dict[str, Any]] = []
        for r in all_rows:
            key = (r["code"], r["ex_dividend_date"])
            if key in seen:
                continue
            seen.add(key)
            deduped.append(r)
        n_dupes = len(all_rows) - len(deduped)
        if n_dupes > 0:
            logger.info(f"    → {n_dupes} duplicate rows removed ({len(deduped):,} unique)")
            all_rows = deduped

        # Union by PK with report precedence: CSV row base, non-null report
        # fields overlay (source flips to REPORT where report facts landed),
        # report-only ex-dates appended — full CSV history survives.
        merged_rows, merge_stats = report.merge_over(all_rows, report_scope)
        if not merged_rows:
            logger.info("    [INFO] No dividend rows to insert")
            return
        n_fallback_codes = len({r["code"] for r in all_rows}
                               - {k[0] for k in scoped_events})
        logger.info(f"    → merged {len(merged_rows):,} rows: "
              f"{merge_stats['overlay_events']} CSV events overlaid by "
              f"report facts, {merge_stats['report_only_events']} report-only "
              f"events added, {n_fallback_codes} codes CSV-only (fallback)")

        n_codes = len({r["code"] for r in merged_rows})
        n_sse = sum(1 for r in merged_rows if r["source"] == "SSE")
        n_szse = sum(1 for r in merged_rows if r["source"] == "SZSE")
        n_report = sum(1 for r in merged_rows if r["source"] == "REPORT")
        d_min = min(r["ex_dividend_date"] for r in merged_rows)
        d_max = max(r["ex_dividend_date"] for r in merged_rows)
        logger.info(f"    → {n_codes} unique stocks | ex-dividend dates "
              f"{d_min} → {d_max}")
        logger.info(f"    → SSE rows: {n_sse:,} | SZSE rows: {n_szse:,} | "
              f"REPORT rows: {n_report:,}")

        # ------------------------------------------------------------------
        # 4. Connect to DB and upsert
        # ------------------------------------------------------------------
        logger.info("\n[4/4] Connecting to database …")
        conn = await self.connect_db()
        # The chunk ledger (monitor.non_daily_progress): the run is ONE
        # bulk op (all CSVs read first, then a single idempotent upsert),
        # so the whole build is the single "run" chunk — a killed /
        # preempted run re-runs whole (per-file chunks would let a
        # resumed attempt upsert only its not-done files' rows and drop
        # the rest)
        progress = ChunkProgress(conn, SERVICE, "run")
        await progress.begin(ChunkPlan(chunk_kind="run", chunks=["run"]))
        success = False
        try:
            if args.force:
                logger.info("    [DB] Force mode: truncating stats.stock_dividends")
                await truncate_table_async(conn, "stats.stock_dividends")

            if args.archive:
                # --archive (user-directed 2026-12-16): the FULL source-vs-DB
                # comparison decides WHAT is upserted — the merged dividend
                # source (exactly the rows this run would have written) is
                # compared against the table's implemented-event keys over
                # the whole history; only the missing ∪ divergent events are
                # loaded. DB-only rows are reported by the plan, never
                # deleted. Value columns are the staged numeric dividend
                # fields only (name/announcement/record dates and `source`
                # are not judged — the non-numeric fields the CSV corpus
                # leaves per-provider inconsistent).
                import pandas as pd
                from _common.archive_compare import (
                    ArchiveComparison,
                    CallableSourceAdapter,
                )

                logger.info("\n    [ARCHIVE] comparing the merged dividend "
                      "source vs stats.stock_dividends over the FULL "
                      "history …")
                src_frame = pd.DataFrame(merged_rows)
                # implemented events only — an outstanding plan's NULL
                # ex-date is outside the comparison's dated key (the plan
                # face is the normal path's own fold, below).
                src_frame = src_frame[
                    src_frame["ex_dividend_date"].notna()]
                comparison = ArchiveComparison(
                    source=CallableSourceAdapter(
                        loader=lambda: src_frame,
                        key_cols=("ex_dividend_date", "code"),
                        date_col="ex_dividend_date",
                        value_cols=(
                            "dividend_per_share_pre_tax",
                            "dividend_per_share_post_tax",
                            "total_dividend",
                            "pre_close_price",
                            "open_price",
                            "total_shares",
                        ),
                        label="merged dividend source (report fold + latest CSVs)",
                    ),
                    target_table="stats.stock_dividends",
                    conn=conn,
                    logger=logger,
                )
                plan = await comparison.run()
                recompute_pairs = {
                    (code, d)
                    for code, dates
                    in comparison.missing_dates_by_scope().items()
                    for d in dates
                }
                merged_rows = [
                    r for r in merged_rows
                    if (r["code"], r["ex_dividend_date"]) in recompute_pairs
                ]
                logger.info(f"    [ARCHIVE] plan → {len(merged_rows):,} "
                      "event row(s) to restate")
                if not merged_rows:
                    logger.info("    [ARCHIVE] stats.stock_dividends matches "
                          "its source — nothing to compute")
                    await progress.chunk_done("run")
                    success = True
                    return

            inserted = await bulk_upsert_async(
                conn, "stats.stock_dividends", merged_rows,
                key_columns=["code", "ex_dividend_date"],
            )
            logger.info(f"    [DB] Upserted {inserted:,} rows into stats.stock_dividends "
                  f"(unique (code, ex_dividend_date) — conflicts overwrite)")

            if args.archive:
                # Archive never purges (the plan's db-only rows are
                # report-only) and the outstanding-plan fold is the normal
                # path's own truth-judgment the comparison did not cover —
                # both stay to the next plain run.
                logger.info("    [ARCHIVE] plan purge/upsert skipped (archive "
                      "restates compared event rows only, never purges)")
            else:
                # --- the OUTSTANDING PLANS (the truth table's ex-date-NULL
                # face): the report corpus' announced distributions, folded
                # per (code, dividend_year), an implemented event superseding
                # its plan — which the purge then also removes from the table
                # when a previous run wrote it and the event has since
                # landed. Plans are few (the corpus' outstanding years) — a
                # small executemany behind the events' bulk upsert.
                plans = report.plans_outstanding(merged_rows)
                purge_tag = await conn.execute(
                    render_sql_write(
                        _ACTIONS + "purge_implemented_plans").sql)
                n_purged = int(str(purge_tag).split()[-1]) if "DELETE" in str(purge_tag) else 0
                logger.info(f"    [DB] Purged {n_purged} implemented plan row(s)")
                plan_upserts = [
                    (p["code"], p["announcement_date"], p["dividend_year"],
                     p["dividend_per_share_pre_tax"], p["total_dividend"])
                    for p in plans
                ]
                if plan_upserts:
                    await conn.executemany(
                        load_sql_write(
                            _ACTIONS + "upsert_outstanding_plans"),
                        plan_upserts)
                logger.info(f"    [DB] Upserted {len(plan_upserts)} outstanding "
                            "plan row(s) (ex_dividend_date NULL, source REPORT)")
            await progress.chunk_done("run")
            success = True
        except Exception as exc:
            await progress.chunk_failed("run", f"{type(exc).__name__}: {exc}")
            raise
        finally:
            await progress.finish(success=success)
            await conn.close()


if __name__ == "__main__":
    StockDividendsBuild().execute()
