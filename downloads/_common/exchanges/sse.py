"""SSE list-endpoint downloaders + SSE snapshot CSV format conventions.

The SSE ``list/exchange/{equity|fund|index}`` JSONP endpoint (yunhq.sse.com.cn)
powers several downloaders:

  * ``downloads/stock/sse/archive`` — historical per-stock dayk + PE backfill
    (uses the list endpoint only to enumerate target codes via LIST_SELECT_FIELDS)
  * ``downloads/stock/sse/trend``, ``downloads/etf/sse/trend``,
    ``downloads/index/sse/trend`` — today's end-of-day snapshot via
    :func:`run_snapshot_download` / :func:`download_one_type`
  * ``downloads/stream/sse/price`` — intraday 5-minute streaming

Consolidated here because the SSE snapshot CSV schema (COLUMNS below,
written utf-8-sig under ``temps/sse_trend/``) is this exchange's canonical
on-disk format.

Endpoint URLs are NOT owned here: every consumer service's
external_request_config JSON row carries the list URL it walks (roles
``list_equity`` / ``list_fund`` / ``list_index``) plus the page ``referer``,
and passes the URL into :func:`run_snapshot_download`; pacing resolves from
the same row via the caller's ``service`` name (required).
"""
from __future__ import annotations

import csv
import json
import re
from dataclasses import replace
from datetime import date, datetime, time as dtime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

from _common._holidays_and_weekdays import (
    is_trading_day,
    last_business_day,
)
from downloads._common import service_urls
from downloads._common.filescan import (
    MIN_VALID_BYTES,
    resolve_out_dir,
    is_valid_file,
)
from downloads._common.net import (
    AntiBotProxy,
    antibot_config_for,
    build_headers_with_referer,
    setup_logger,
)


# --- JSONP / pagination ----------------------------------------------------
JSONP_CALLBACK = "jQuery1"
PAGE_SIZE = 1000

# Minimal field set used by the archive enumerator (code+name only).
LIST_SELECT_FIELDS = "code,name"
# Full real-time field set for the list endpoint. The streaming/today-snapshot
# paths need last/volume/open/... — unlike the archive's list fetcher which
# only selects code+name (the OHLCV comes from the dayk endpoint there).
STREAM_SELECT_FIELDS = "code,name,open,high,low,last,prev_close,change,volume,amount"

# --- Output schema (mirrors szse_trend_stock CSV) --------------------------
COLUMNS: List[str] = [
    "交易日期",
    "证券代码",
    "证券简称",
    "前收",
    "开盘",
    "最高",
    "最低",
    "今收",
    "涨跌幅（%）",
    "成交量(万股)",
    "成交金额(万元)",
    "市盈率",
]
CSV_ENCODING = "utf-8-sig"


_RE_JSONP = re.compile(rf"^{re.escape(JSONP_CALLBACK)}\((.*)\);?\s*$", re.S)


logger = setup_logger("sse_trend")


def sse_list_headers(referer: str) -> Dict[str, str]:
    """Headers for the yunhq list endpoints: the page referer + Accept.

    Fingerprint rotation stays OFF for these endpoints (the proxy is built
    with rot=False in :func:`build_sse_proxy`) — they want the page's own
    stable header set.
    """
    return build_headers_with_referer(referer, extra={"Accept": "*/*"})


# ---------------------------------------------------------------------------
# Shared helpers (JSONP, number coercion)
# ---------------------------------------------------------------------------
def _parse_jsonp(text: str) -> Dict[str, Any]:
    """Strip the JSONP callback wrapper and parse the inner JSON."""
    m = _RE_JSONP.match(text)
    if m:
        return json.loads(m.group(1))
    # Fallback: grab the first balanced (...) group.
    start = text.find("(")
    end = text.rfind(")")
    if start != -1 and end != -1 and end > start:
        return json.loads(text[start + 1 : end])
    raise ValueError("Cannot parse JSONP response from SSE endpoint")


def _num(val: Any) -> Optional[float]:
    """Coerce a JSON value to float, returning None when not numeric."""
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _fmt_num(val: Any) -> Any:
    """Render a numeric cell: blank for None, otherwise the raw number."""
    if val is None:
        return ""
    return val


def _write_rows(
    out_file: Path,
    rows: List[Dict[str, Any]],
    *,
    write_header: bool,
) -> None:
    """Write rows to CSV file.

    Whole-file writes are ATOMIC: the frame lands in a sibling temp file
    renamed over the target in one step, so a concurrent reader (the
    stock build reading ``temps/sse_archive/{code}_trend.csv`` while this
    tree rewrites it) never sees a truncated file — a partial read
    surfaced as NaN identity columns and a DataError upsert failure
    (2026-12-17). The temp file lives in the target's own directory, so
    the rename stays on one filesystem and replaces atomically.
    """
    if out_file.exists() and not write_header:
        # Append path: short increments, no rename needed.
        with open(out_file, "a", encoding=CSV_ENCODING, newline="") as f:
            writer = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
            for r in rows:
                writer.writerow(r)
        return
    tmp_file = out_file.with_name(out_file.name + ".tmp")
    with open(tmp_file, "w", encoding=CSV_ENCODING, newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            writer.writerow(r)
    tmp_file.replace(out_file)


# ---------------------------------------------------------------------------
# Snapshot helpers (today's EOD snapshot)
# ---------------------------------------------------------------------------

def _get_out_file(
    out_dir: Path, trade_date_str: str, prefix: str = "sse_trend_stock"
) -> Path:
    """Get date-grouped trend CSV path under temps/sse_trend/."""
    ymd = trade_date_str.replace("-", "")
    return out_dir / f"{prefix}_{ymd}.csv"


def _extract_trade_date_str(payload: Dict[str, Any]) -> Optional[str]:
    """Extract the trade date from the SSE list endpoint response."""
    date_raw = payload.get("date")
    if not date_raw:
        return None
    try:
        date_str = str(date_raw)
        if len(date_str) < 8:
            return None
        return f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]}"
    except (ValueError, IndexError):
        return None


def _extract_update_datetime(payload: Dict[str, Any]) -> Optional[datetime]:
    """Extract the 更新时间 (update datetime) from the SSE list endpoint response."""
    date_raw = payload.get("date")
    time_raw = payload.get("time")
    if not date_raw:
        return None
    try:
        date_str = str(date_raw)
        time_str = str(time_raw).zfill(6) if time_raw is not None else "000000"
        dt_str = (
            f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]} "
            f"{time_str[:2]}:{time_str[2:4]}:{time_str[4:6]}"
        )
        return datetime.strptime(dt_str, "%Y-%m-%d %H:%M:%S")
    except (ValueError, IndexError):
        return None


def build_sse_proxy(service: str) -> AntiBotProxy:
    """The SSE list-endpoint proxy: pacing (inter-page sleep) resolves from
    the caller service's external_request_config JSON row, and fingerprint
    rotation stays OFF — the yunhq endpoints want the page's own stable
    header set (a deliberate code override of the JSON rows' rot flag);
    every page is audited."""
    return AntiBotProxy(replace(
        antibot_config_for(service), rotate_browser_profile=False,
    ))


def _parse_snapshot_to_trend_row(
    row: List[Any], trade_date_str: str
) -> Optional[Dict[str, Any]]:
    """Map one SSE list-endpoint row to the trend CSV column schema."""
    if not row:
        return None
    code = str(row[0]).strip() if row[0] is not None else ""
    if not code:
        return None
    name = str(row[1]).strip() if len(row) > 1 and row[1] is not None else ""
    open_ = _num(row[2]) if len(row) > 2 else None
    high = _num(row[3]) if len(row) > 3 else None
    low = _num(row[4]) if len(row) > 4 else None
    last = _num(row[5]) if len(row) > 5 else None
    prev_close = _num(row[6]) if len(row) > 6 else None
    volume = _num(row[8]) if len(row) > 8 else None
    amount = _num(row[9]) if len(row) > 9 else None

    pct: Any = ""
    if prev_close and last is not None:
        pct = round((last - prev_close) / prev_close * 100, 2)

    vol_wan: Any = ""
    if volume is not None:
        vol_wan = round(volume / 10000, 2)
    amt_wan: Any = ""
    if amount is not None:
        amt_wan = round(amount / 10000, 2)

    return {
        "交易日期": trade_date_str,
        "证券代码": code,
        "证券简称": name,
        "前收": _fmt_num(prev_close),
        "开盘": _fmt_num(open_),
        "最高": _fmt_num(high),
        "最低": _fmt_num(low),
        "今收": _fmt_num(last),
        "涨跌幅（%）": pct,
        "成交量(万股)": vol_wan,
        "成交金额(万元)": amt_wan,
        "市盈率": "",
    }


# The CN close — an SSE snapshot fetched at/after it carries the day's
# final values; one fetched before it carries intraday ones.
SESSION_CLOSE = dtime(15, 0)


def _fetched_after_close(out_file: Path, day: date) -> bool:
    """Whether ``out_file`` was last written at/after ``day``'s close —
    its rows are then an EOD snapshot, not an intraday one. A missing or
    unstatable file is never final."""
    try:
        written = datetime.fromtimestamp(out_file.stat().st_mtime)
    except OSError:
        return False
    return written >= datetime.combine(day, SESSION_CLOSE)


class SseSnapshotDownloader:
    """Downloader for the SSE list-endpoint EOD snapshots (stateless).

    Code motion only (2026-11-07): the former module-level fetch functions
    ``_fetch_snapshot_page`` / ``_fetch_today_snapshot`` /
    ``download_one_type`` / ``run_snapshot_download`` are now methods with
    the same names, signatures and sequencing. The class holds no state —
    each method still constructs its own ``AntiBotProxy`` per call exactly
    as the functions did (pacing / host-block lifecycle unchanged) — and
    the module-level ``download_one_type`` / ``run_snapshot_download``
    functions at the bottom of this file are thin delegates to the shared
    instance so every existing import keeps working. The JSONP/pagination
    constants and the pure parse/format helpers stay module-level.
    """

    def _fetch_snapshot_page(
        self,
        session: requests.Session,
        begin: int,
        end: int,
        list_url: str,
        headers: Dict[str, str],
        proxy: Optional[AntiBotProxy] = None,
    ) -> Optional[Dict[str, Any]]:
        """Fetch one page from an SSE list endpoint with full real-time fields."""
        if proxy is None:
            raise ValueError("build the proxy via build_sse_proxy(service)")
        params = {
            "callback": JSONP_CALLBACK,
            "begin": str(begin),
            "end": str(end),
            "select": STREAM_SELECT_FIELDS,
        }
        resp = proxy.get(
            session,
            list_url,
            params=params,
            headers=headers,
            logger=logger,
            log_tag=f"[sse-page {begin}-{end}] ",
        )
        if resp is None:
            logger.warning("SSE list page %d-%d request failed", begin, end)
            return None

        try:
            return _parse_jsonp(resp.text)
        except ValueError as e:
            logger.warning("SSE list page %d-%d JSONP parse failed: %s", begin, end, e)
            return None

    def _fetch_today_snapshot(
        self,
        session: requests.Session,
        list_url: str,
        service: str,
        proxy: Optional[AntiBotProxy] = None,
    ) -> Tuple[Optional[datetime], Optional[str], List[Dict[str, Any]]]:
        """Fetch the SSE list endpoint snapshot (all securities, full field set)."""
        if proxy is None:
            proxy = build_sse_proxy(service)
        headers = sse_list_headers(service_urls(service)["referer"])
        asset_tag = list_url.rsplit("/", 1)[-1]

        first = self._fetch_snapshot_page(
            session, 0, PAGE_SIZE, list_url=list_url, headers=headers, proxy=proxy
        )
        if first is None:
            logger.error("Failed to fetch first SSE list page (%s)", asset_tag)
            return None, None, []

        update_dt = _extract_update_datetime(first)
        trade_date_str = _extract_trade_date_str(first)
        if trade_date_str is None:
            logger.error("Failed to extract trade date from SSE list response (%s)", asset_tag)
            return update_dt, None, []

        total = int(first.get("total", 0))
        logger.info(
            "SSE snapshot [%s]: trade_date=%s 更新时间=%s total=%d",
            asset_tag, trade_date_str,
            update_dt.strftime("%Y-%m-%d %H:%M:%S") if update_dt else "N/A",
            total,
        )

        rows: List[Dict[str, Any]] = []
        for row in first.get("list", []) or []:
            parsed = _parse_snapshot_to_trend_row(row, trade_date_str)
            if parsed:
                rows.append(parsed)

        written = len(first.get("list", []) or [])
        page_index = 1
        while written < total:
            if proxy.is_blocked(list_url):
                logger.warning(
                    "SSE host blocked mid-pagination, using partial snapshot (%d items)",
                    len(rows),
                )
                break
            begin = page_index * PAGE_SIZE
            end = begin + PAGE_SIZE
            # Inter-page pacing is the proxy's post-success sleep.
            payload = self._fetch_snapshot_page(
                session, begin, end, list_url=list_url, headers=headers, proxy=proxy
            )
            if payload is None:
                logger.warning(
                    "page %d (begin=%d) failed; using partial snapshot",
                    page_index + 1, begin,
                )
                break
            page_rows = payload.get("list", []) or []
            if not page_rows:
                break
            for row in page_rows:
                parsed = _parse_snapshot_to_trend_row(row, trade_date_str)
                if parsed:
                    rows.append(parsed)
            written += len(page_rows)
            page_index += 1

        logger.info(
            "Fetched %d rows (total=%d, pages=%d) for trade_date=%s [%s]",
            len(rows), total, page_index, trade_date_str, asset_tag,
        )
        return update_dt, trade_date_str, rows

    def download_one_type(
        self,
        sess: requests.Session,
        out_dir: Path,
        expected_latest_str: str,
        list_url: str,
        prefix: str,
        *,
        force: bool = False,
        sec_type: str = "auto",
        proxy: Optional[AntiBotProxy] = None,
        service: str = "",
    ) -> dict:
        """Download one snapshot type (equity / fund / index) and write its CSV."""
        out_file = _get_out_file(out_dir, expected_latest_str, prefix=prefix)

        # FINALITY GATE — the cached file may only satisfy (skip) the
        # fetch when its session is CLOSED. This fetcher is the LIVE
        # snapshot: before the 15:00 close, today's rows carry intraday
        # values (the "close" is the last price at fetch time), and a
        # pre-close fetch may even serve the PREVIOUS session under
        # today's filename (the 2026-11-20 stub's root: the midnight
        # chain cached 11-19 rows as sse_trend_*_20261120, Friday's
        # 16:00 run skipped the valid-looking file, and the daily bars
        # for the SSE side never landed). A post-close fetch therefore
        # always re-fetches and overwrites today's pre-close file; the
        # daily builds additionally cap at the latest CLOSED session
        # (build_commons), so an intraday file can never reach the
        # daily tables.
        #
        # Finality is a property of the FILE, read off its own write
        # time — never off the clock now: a today-file last written
        # before the close stays non-final however late the current
        # fetch is (a now-based "session closed" test would accept the
        # 2026-11-23 10:31 intraday snapshot as final at 21:00).
        today = datetime.now().date()
        cached_is_final = (
            expected_latest_str != today.isoformat()
            or not is_trading_day(today)
            or _fetched_after_close(out_file, today)
        )

        if not force and cached_is_final and is_valid_file(out_file, min_bytes=MIN_VALID_BYTES):
            try:
                with open(out_file, encoding=CSV_ENCODING, newline="") as f:
                    reader = csv.DictReader(f)
                    file_rows = [dict(r) for r in reader]
                if file_rows:
                    dates_in_file = {r.get("交易日期", "") for r in file_rows}
                    if expected_latest_str in dates_in_file:
                        logger.info(
                            "  %s already exists with %d rows for %s, skipping "
                            "(use --force to overwrite)",
                            out_file.name, len(file_rows), expected_latest_str,
                        )
                        return {
                            "downloaded": 0,
                            "failed": 0,
                            "file": str(out_file),
                            "trade_date": expected_latest_str,
                            "skipped": True,
                            "cached_rows": len(file_rows),
                        }
                    else:
                        logger.info(
                            "  %s exists but does not contain %s, proceeding with fetch",
                            out_file.name, expected_latest_str,
                        )
            except Exception:
                logger.info(
                    "  %s exists but is unreadable, proceeding with fetch",
                    out_file.name,
                )

        update_dt, trade_date_str, rows = self._fetch_today_snapshot(
            sess, list_url=list_url, service=service, proxy=proxy
        )
        if trade_date_str is None or not rows:
            logger.error("No snapshot data fetched for %s", prefix)
            return {"downloaded": 0, "failed": 1, "file": str(out_file)}

        _write_rows(out_file, rows, write_header=True)
        # canonicalize 证券代码 -> "NNNNNN.SS" + exchange/board/sec_type columns
        from downloads._common.io_csv import ensure_canonical_csv
        ensure_canonical_csv(out_file, "SS", sec_type=sec_type)
        logger.info("Wrote %d rows -> %s", len(rows), out_file.name)

        return {
            "downloaded": len(rows),
            "failed": 0,
            "file": str(out_file),
            "trade_date": trade_date_str,
            "update_time": update_dt.strftime("%Y-%m-%d %H:%M:%S") if update_dt else None,
        }

    def run_snapshot_download(
        self,
        list_url: str,
        prefix: str,
        *,
        out_root: Optional[str] = None,
        force: bool = False,
        session: Optional[requests.Session] = None,
        service: str,
    ) -> dict:
        """Shared entry point for the equity / fund / index snapshot leaves.

        *service* (the caller's dotted service name, required) resolves the
        pacing row AND the page referer (urls role "referer") from the
        external_request_config JSON tree; *list_url* comes from the same
        row's urls object (the leaf passes it in).
        """
        out_dir = resolve_out_dir(__file__, "sse_trend", out_root)
        sess = session or requests.Session()

        today = date.today()
        expected_latest_biz_date = last_business_day(today)
        expected_latest_str = expected_latest_biz_date.isoformat()
        logger.info(
            "Today: %s, expected latest trading day: %s", today, expected_latest_biz_date,
        )

        # single-type exports: sse_trend_stock -> stock, sse_trend_etf -> etf,
        # sse_trend_index -> index
        prefix_sec_type = prefix.rsplit("_", 1)[-1] if prefix.rsplit("_", 1)[-1] in (
            "stock", "etf", "index") else "auto"
        result = self.download_one_type(
            sess, out_dir, expected_latest_str,
            list_url, prefix, force=force, sec_type=prefix_sec_type,
            proxy=build_sse_proxy(service), service=service,
        )
        return {"out_dir": str(out_dir), "result": result}


# ---------------------------------------------------------------------------
# Compatibility shims — the pre-conversion import surface (the class is
# stateless, so one shared instance serves every call).
# ---------------------------------------------------------------------------
_SSE_DOWNLOADER = SseSnapshotDownloader()


def download_one_type(
    sess: requests.Session,
    out_dir: Path,
    expected_latest_str: str,
    list_url: str,
    prefix: str,
    *,
    force: bool = False,
    sec_type: str = "auto",
    proxy: Optional[AntiBotProxy] = None,
    service: str = "",
) -> dict:
    return _SSE_DOWNLOADER.download_one_type(
        sess, out_dir, expected_latest_str, list_url, prefix,
        force=force, sec_type=sec_type, proxy=proxy, service=service,
    )


def run_snapshot_download(
    list_url: str,
    prefix: str,
    *,
    out_root: Optional[str] = None,
    force: bool = False,
    session: Optional[requests.Session] = None,
    service: str,
) -> dict:
    return _SSE_DOWNLOADER.run_snapshot_download(
        list_url, prefix, out_root=out_root, force=force,
        session=session, service=service,
    )


__all__ = [
    "JSONP_CALLBACK",
    "PAGE_SIZE",
    "LIST_SELECT_FIELDS",
    "STREAM_SELECT_FIELDS",
    "COLUMNS",
    "CSV_ENCODING",
    "_RE_JSONP",
    "_parse_jsonp",
    "_num",
    "_fmt_num",
    "_write_rows",
    "build_sse_proxy",
    "download_one_type",
    "run_snapshot_download",
    "sse_list_headers",
]
