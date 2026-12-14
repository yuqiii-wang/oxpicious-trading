"""ChinaMoney CDS index family (CFETS-SHCH CDS指数) daily downloader.

The chinamoney.com.cn CDS index page (/chinese/cdsindx/) publishes five
CFETS-SHCH credit default swap indexes, each a daily term structure
(3M..5Y) quoted in basis points:

  high_grade     CFETS-SHCH-GTHT高等级CDS指数  (High Grade)
  private_ent    CFETS-SHCH民企CDS指数         (Private Enterprise)
  yrd            CFETS-SHCH-CBR长三角区域CDS指数 (Yangtze River Delta)
  sci_tech       CFETS-SHCH-CBR科创CDS指数     (Sci-Tech Innovation)
  carbon_neutral CFETS-SHCH-CBR碳中和CDS指数   (Carbon-Neutral)

Two source endpoints (roles of the service's external_request_config row):

  * cds_snapshot — the static day-quote JSON (bond/CDSIndex.json): ONE
    request carrying every index's latest session term structure;
  * cds_his — the paged CDSIndexHis POST: one index per request, windows
    capped at ONE calendar month ("只提供一个月历史数据查询及下载" past
    the span) and pages capped around 50 rows (pageSize 100 403s), sorted
    newest-first. History reaches back to the family's launch day only
    (CDS_ANCHOR_START), which anchors the daily window and the archive.

Files land temps/chinamoney/cds/ as MONTH chunks per index —
cds_his_<slug>_<YYYYMM01>_<YYYYMMLAST>.json + canonical CSV sibling
(date, cds_index, prd, index_bp; builds read CSV ONLY). The trailing
current-month chunk is keyed by its MONTH end (the month-grain twin of
stabilize_open_chunk's year key) so the partial month keeps one stable
file that refreshes by overwrite.

Daily cycle (downloads_daily step, python -m downloads.bond.cds):
  1. snapshot leg — merge the day-quote rows into their month chunk
     (one request on a normal day, all five indexes at once);
  2. coverage leg — per index, ChunkCoverage vs the debt family calendar
     (stats.debt_calendar) names the month chunks that still owe a date
     (interior holes + the publish-hour frontier); only those are
     re-fetched through the paged history walk.

The one-time full-depth archive is the sibling module
downloads.bond.cds.archive (downloads_once tier) — it rides this module's
fetch cycle with fetch_all=True.
"""
from __future__ import annotations


import argparse
import csv
import json as _json
import logging
import re
from calendar import monthrange
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import requests

from _common._holidays_and_weekdays import expected_publish_session, last_business_day
from _common.service_heartbeat import eod_hour_for

from downloads._common import (
    COMMON_BASE_HEADERS,
    ChunkCoverage,
    DownloadJob,
    AntiBotProxy,
    antibot_config_for,
    service_urls,
    sleep_sec_for,
    setup_logger,
    resolve_out_dir,
    parse_date_window,
    is_valid_file,
    safe_write_bytes,
    build_default_session,
    build_chunk_download_plan,
    scan_present_chunk_dates,
    ChunkDownloadPlanItem,
    RunStats,
)

SERVICE = "downloads.bond.cds"

# Endpoint URLs — the service's external_request_config JSON row (urls
# object) is the single source; a missing role raises at the point of use.
URLS = service_urls(SERVICE)
CDS_BASE = URLS["site"]

API_CDS_SNAPSHOT = URLS["cds_snapshot"]
API_CDS_HIS = URLS["cds_his"]
REFERER_CDSINDX = URLS["referer_cdsindx"]

# The five published indexes: slug → the cnName the CDSIndexHis endpoint
# keys on (its indxName param) and the snapshot records' cnName. Slugs are
# the static.label_dim 'cds_index' labels (_common.labels.CDS_INDEX_CODE;
# TS mirror data_viz api/services/infra/label-codes.ts) and the chunk file
# prefix (cds_his_<slug>_...). Order = the site's index tab order = the
# label codes. A new index joins here AND the three label mirrors.
CDS_INDEXES: Dict[str, str] = {
    "high_grade": "CFETS-SHCH-GTHT高等级CDS指数",
    "private_ent": "CFETS-SHCH民企CDS指数",
    "yrd": "CFETS-SHCH-CBR长三角区域CDS指数",
    "sci_tech": "CFETS-SHCH-CBR科创CDS指数",
    "carbon_neutral": "CFETS-SHCH-CBR碳中和CDS指数",
}

# The family's first published session — the CDSIndexHis endpoint serves
# nothing older (every index's no-date probe reports minDate on this day),
# so this anchors the daily window and the archive depth. A --force
# archive re-walk re-fetches from here; older history, if the source ever
# publishes it, is a one-line anchor move plus a re-run.
CDS_ANCHOR_START = "2025-12-03"

AJAX_HEADERS: Dict[str, str] = dict(COMMON_BASE_HEADERS)
AJAX_HEADERS.update(
    {
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "Origin": CDS_BASE,
        "X-Requested-With": "XMLHttpRequest",
        "Referer": REFERER_CDSINDX,
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    }
)

# Anti-bot sleep between requests — resolved from the service's
# external_request_config JSON row (sleep_sec); the adaptive 0.3x/0.5x
# multipliers in the download loop scale this base.
SLEEP_SEC = sleep_sec_for(SERVICE)

# Source contract: ONE calendar month per request, ~50 rows per page.
MAX_CHUNK_MONTHS = 1
PAGE_SIZE = 50

# Index closes publish after the interbank close; at/after this hour the
# day's session is expected, before it only the previous one
# (expected_publish_session) — a morning run finds the previous session
# complete and makes no request. The hour lives in the service's
# service_config ``eod_hour`` (2026-12-08 migration of the hardcoded 17)
# — the literal is the fail-soft fallback.
EOD_EXPECT_HOUR = eod_hour_for(SERVICE, fallback=17)

# The canonical CSV's date column and header (builds read CSV ONLY).
DATE_COLUMN = "date"
CSV_COLUMNS = ["date", "cds_index", "prd", "index_bp"]

# Month chunks hold ~20x fewer rows than the family's yearly siblings, so
# the validity cut sits below MIN_VALID_BYTES: a snapshot-merged one-day
# chunk (7 records) is a valid file at ~700B, while the confirmed-empty
# marker stays the 0-byte file.
MIN_CHUNK_BYTES = 256

RE_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


logger = setup_logger("cds_download")


def build_session() -> requests.Session:
    s = build_default_session()
    return s


def _ymd(d: date) -> str:
    return d.strftime("%Y-%m-%d")


def split_chunks(
    start: date, end: date, months: int = MAX_CHUNK_MONTHS
) -> List[Tuple[date, date]]:
    # CDSIndexHis enforces a ONE calendar month window per request.
    if end < start:
        return []
    chunks: List[Tuple[date, date]] = []
    cur = start
    while cur <= end:
        y = cur.year + (cur.month - 1 + months) // 12
        m = (cur.month - 1 + months) % 12 + 1
        try:
            nxt = date(y, m, 1) - timedelta(days=1)
        except ValueError:
            nxt = date(y, m, 28)
        chunk_end = min(nxt, end)
        chunks.append((cur, chunk_end))
        cur = chunk_end + timedelta(days=1)
    return chunks


def _month_bounds(d: date) -> Tuple[date, date]:
    last = monthrange(d.year, d.month)[1]
    return date(d.year, d.month, 1), date(d.year, d.month, last)


def _stabilize_open_month_chunk(
    chunks: List[Tuple[date, date]],
    end: date,
    today: Optional[date] = None,
) -> List[Tuple[date, date]]:
    """Key a window's open-ended trailing MONTH chunk by its month end.

    The month-grain twin of stabilize_open_chunk's year key: a trailing
    chunk keyed at "today" would mint a new file name every run
    (cds_his_high_grade_20261201_20261203, …_20261204, …), so the partial
    month keeps ONE stable name the refresh overwrites. Only a chunk of a
    window that actually reaches the present is re-keyed; a historical
    window (an explicit past --end-date) keeps its exact chunks. The
    REQUEST window stays clamped to ``end`` (min(chunk_end, end)).
    """
    today = today or date.today()
    if not chunks:
        return []
    cs, ce = chunks[-1]
    m_end = _month_bounds(cs)[1]
    if (ce == end and ce < m_end and end >= last_business_day(today)):
        return [*chunks[:-1], (cs, m_end)]
    return list(chunks)


def _chunk_filename(slug: str, start: date, end: date) -> str:
    return f"cds_his_{slug}_{start.strftime('%Y%m%d')}_{end.strftime('%Y%m%d')}.json"


def _records_from_json_file(json_path: Path) -> List[dict]:
    with json_path.open("r", encoding="utf-8") as fh:
        return _json.load(fh).get("records") or []


def _fetch_cds_snapshot(
    session: requests.Session,
    proxy: Optional[AntiBotProxy] = None,
) -> Tuple[Optional[Dict[str, List[dict]]], str]:
    """GET the day-quote JSON (ONE request, all five indexes) →
    ({slug: dataList rows}, message). Unknown cnNames with rows are
    logged loudly — adding an index is a code change in CDS_INDEXES plus
    the three label mirrors, never a silent skip."""
    if proxy is None:
        proxy = AntiBotProxy(service=SERVICE)

    tag = "[cds_snapshot]"
    resp = proxy.get(
        session,
        API_CDS_SNAPSHOT,
        headers=AJAX_HEADERS,
        logger=logger,
        log_tag=tag,
    )
    if resp is None:
        return None, "request failed"

    try:
        payload = resp.json()
    except ValueError as e:
        return None, f"json parse error: {e}"

    records = payload.get("records") or []
    name_to_slug = {cn: slug for slug, cn in CDS_INDEXES.items()}
    by_slug: Dict[str, List[dict]] = {}
    for rec in records:
        cn_name = (rec.get("cnName") or "").strip()
        slug = name_to_slug.get(cn_name)
        rows = rec.get("dataList") or []
        if slug is None:
            if rows:
                logger.warning(
                    "  [cds_snapshot] unknown index %r with %d row(s) — add it "
                    "to CDS_INDEXES and the cds_index label mirrors",
                    cn_name, len(rows),
                )
            continue
        by_slug[slug] = rows
    return by_slug, "ok"


def _fetch_cds_his_records(
    session: requests.Session,
    slug: str,
    start: date,
    end: date,
    proxy: Optional[AntiBotProxy] = None,
) -> Tuple[Optional[List[dict]], str]:
    """POST CDSIndexHis for one index over one <=1-month window, paging
    at PAGE_SIZE until the window's total is collected → (records
    oldest-first or None, message). A dataless window is an empty list
    (confirmed-empty chunk); a non-200 head or the span-cap message is a
    failure."""
    if proxy is None:
        proxy = AntiBotProxy(service=SERVICE)

    cn_name = CDS_INDEXES[slug]
    s_s, s_e = _ymd(start), _ymd(end)
    tag = f"[cds_his {slug} {s_s}~{s_e}]"

    collected: List[dict] = []
    page = 1
    while True:
        params = {
            "indxName": cn_name,
            "startDate": s_s,
            "endDate": s_e,
            "pageNum": page,
            "pageSize": PAGE_SIZE,
        }
        resp = proxy.post(
            session,
            API_CDS_HIS,
            params=params,
            headers=AJAX_HEADERS,
            logger=logger,
            log_tag=tag,
        )
        if resp is None:
            return None, "request failed"

        try:
            payload = resp.json()
        except ValueError as e:
            return None, f"json parse error: {e}"

        head = payload.get("head") or {}
        rep_code = str(head.get("rep_code") or "")
        data = payload.get("data") or {}
        records = payload.get("records") or []
        err = (data.get("errorMessage") or "").strip()
        if rep_code != "200" or err:
            return None, err or (head.get("rep_message") or "") or f"rep_code {rep_code}"

        collected.extend(records)
        total = data.get("total")
        page_total = data.get("pageTotal")
        done = not records
        if isinstance(total, int) and len(collected) >= total:
            done = True
        if isinstance(page_total, int) and page >= page_total:
            done = True
        if done:
            break
        page += 1

    # Dedupe on (date, prd) — overlapping pages must not double rows —
    # then store oldest-first so the CSV (and the build reader) see
    # chronological order without a re-sort.
    merged: Dict[Tuple[str, str], dict] = {}
    for rec in collected:
        merged[((rec.get("date") or "").strip(), (rec.get("prd") or "").strip())] = rec
    ordered = [merged[k] for k in sorted(merged)]
    return ordered, "ok"


def _write_cds_csv(json_path: Path, slug: str, records: List[dict]) -> Path:
    """Canonical CSV sibling of a raw JSON chunk — builds read CSV ONLY.

    Header is date, cds_index (the slug), prd (the source's tenor token
    verbatim, e.g. 3M — the builder lowercases into the bond_tenor codes),
    index_bp (cdIndxVl). Rows without a parsable date or value are dropped.
    """
    csv_path = json_path.with_suffix(".csv")
    rows: List[List[str]] = []
    for rec in records:
        d = (rec.get("date") or "").strip()
        prd = (rec.get("prd") or "").strip()
        val = (rec.get("cdIndxVl") or "").strip()
        if not RE_ISO_DATE.fullmatch(d) or not prd or not val:
            continue
        rows.append([d, slug, prd, val])
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(CSV_COLUMNS)
        w.writerows(rows)
    return csv_path


def _write_chunk(fpath: Path, slug: str, records: List[dict]) -> bool:
    saved = safe_write_bytes(
        fpath,
        _json.dumps({"records": records}, ensure_ascii=False).encode("utf-8"),
        min_bytes=MIN_CHUNK_BYTES, logger=logger, log_tag=fpath.name,
    )
    if saved:
        _write_cds_csv(fpath, slug, records)
    return saved


def _cds_coverage(
    out_dir: Path,
    slug: str,
    *,
    db_table: Optional[str],
    window_start: Optional[date],
) -> ChunkCoverage:
    """The content gate for one index's month chunks — ChunkCoverage with
    TWO family-specific adjustments (the 2026-12-04 first-daily-run study,
    logs/downloads.bond.cds.log):

      * the validity cut is MIN_CHUNK_BYTES, not the default 1024 — a
        2-3 session month chunk (~600B CSV) is a valid file the default
        scan cannot see, so its dates read as owed and the chunk got
        refetched on every run;
      * the family calendar starts at the index's OWN earliest held date
        (the LAUNCH floor), not the window start: sci_tech (launched
        2025-12-23) and carbon_neutral (2026-11-04) would otherwise owe
        their pre-launch sessions forever — the Dec-2025 / pre-Nov-2026
        chunks came back empty on every run (empty markers rewritten,
        20+ wasted requests daily). The floor is data-driven: an index
        that publishes older history later needs an archive --force walk
        to widen (fetch_all ignores coverage), and a fresh install with
        no files falls back to the window start, so the first pass still
        covers the full window like a mini-archive.

    The DB-unreachable degradation mirrors ChunkCoverage.of: no family
    dates, the frontier rule alone.
    """
    held = scan_present_chunk_dates(
        out_dir, prefix=f"cds_his_{slug}", date_column=DATE_COLUMN,
        min_bytes=MIN_CHUNK_BYTES)
    floor = min(held) if held else window_start
    family: Set[date] = set()
    if db_table and floor is not None:
        from _common.pre_check_and_load.identity import identity_dates
        try:
            family = identity_dates(db_table, floor)
        except Exception as e:
            logger.warning(
                "family table %s unreachable (%s: %s) — chunk coverage "
                "falls back to the frontier rule alone",
                db_table, type(e).__name__, e)
    return ChunkCoverage(
        held,
        family_dates=family,
        expected_latest=expected_publish_session(eod_hour=EOD_EXPECT_HOUR),
    )


def _merge_snapshot_chunk(out_dir: Path, slug: str, rows: List[dict]) -> Optional[Path]:
    """Merge the snapshot's day rows into the month chunk they belong to,
    keeping every (date, prd) already held (the snapshot is one day's
    quote; the chunk may hold the rest of the month). Returns the chunk
    path when it was rewritten, None when there was nothing new to write.
    """
    dated: Dict[Tuple[str, str], dict] = {}
    for r in rows:
        d = (r.get("date") or "").strip()
        if RE_ISO_DATE.fullmatch(d):
            dated[(d, (r.get("prd") or "").strip())] = r
    if not dated:
        return None

    snap_date = date.fromisoformat(max(d for d, _ in dated))
    cs, ce = _month_bounds(snap_date)
    fpath = out_dir / _chunk_filename(slug, cs, ce)

    existing: Dict[Tuple[str, str], dict] = {}
    if is_valid_file(fpath, min_bytes=MIN_CHUNK_BYTES):
        for rec in _records_from_json_file(fpath):
            key = ((rec.get("date") or "").strip(), (rec.get("prd") or "").strip())
            existing[key] = rec
    new_keys = {k for k in dated if k not in existing}
    if not new_keys:
        return None

    existing.update(dated)
    merged = [existing[k] for k in sorted(existing)]
    if _write_chunk(fpath, slug, merged):
        return fpath
    return None


class CdsDownload(DownloadJob):
    """DownloadJob for the ChinaMoney CDS index family (CFETS-SHCH CDS指数).

    Five indexes, month chunks per index, raw JSON + canonical CSV
    siblings under temps/chinamoney/cds/. Two legs per cycle: the
    day-quote snapshot (one request, all indexes) merged into its month
    chunk, then the content-gated history walk (ChunkCoverage) for
    whatever still owes a date. The sibling downloads.bond.cds.archive
    module runs this cycle with fetch_all=True for the one-time
    full-depth backfill.
    """

    component = "cds_download"

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--start-date", default=CDS_ANCHOR_START,
            help="window start (default: the family's launch-day anchor)")
        parser.add_argument(
            "--end-date", default=None,
            help="window end (default: today)")

    def download_cds_index(
        self,
        *,
        out_root: Optional[str] = None,
        start_date: Optional[str] = CDS_ANCHOR_START,
        end_date: Optional[str] = None,
        fetch_all: bool = False,
        sleep_sec: Optional[float] = None,
        db_table: Optional[str] = "stats.debt_calendar",
    ) -> dict:
        """One fetch cycle, incremental by CONTENT (ChunkCoverage): the
        snapshot leg merges the latest session into its month chunk, and
        a month chunk goes out through the paged history walk only when
        it still owes a date — a session of ``db_table`` (the debt
        family's own calendar) no chunk holds, or the newest session the
        source may have published. ``fetch_all=True`` (the archive) skips
        the snapshot leg and re-fetches every chunk of the window."""
        out_dir = resolve_out_dir(str(Path(__file__).resolve()), "chinamoney/cds", out_root)

        _start, _end = parse_date_window(
            end_date=end_date,
            start_date=start_date,
        )

        session = build_session()
        stats = RunStats()

        # Pacing from the service's external_request_config JSON row (sleep_sec,
        # sleep_jitter, timeouts, anti-bot toggles); an explicit sleep_sec
        # argument overrides the row's base sleep only.
        if sleep_sec is None:
            sleep_sec = SLEEP_SEC
        proxy = AntiBotProxy(replace(
            antibot_config_for(SERVICE), base_sleep_sec=sleep_sec,
        ))

        logger.info(
            "Starting ChinaMoney CDS index download: requested %s -> %s "
            "(indexes=%d, fetch_all=%s). chunk_months=%d, out=%s",
            _start, _end, len(CDS_INDEXES), fetch_all, MAX_CHUNK_MONTHS, out_dir,
        )

        try:
            if proxy.is_blocked(CDS_BASE):
                logger.warning("  [host-blocked] chinamoney.com.cn is blocked, skipping run")
                stats.failed += 1
                return stats.to_dict(
                    out_dir=str(out_dir), start_date=str(_start), end_date=str(_end),
                    data_types=["cds_his"], chunk_months=MAX_CHUNK_MONTHS,
                )

            # The trailing chunk of a window that reaches the present is
            # keyed by its MONTH end — one stable file for the partial
            # month; the request window stays clamped to _end below.
            chunks = _stabilize_open_month_chunk(
                split_chunks(_start, _end, MAX_CHUNK_MONTHS), _end)

            # Leg 1 — the day-quote snapshot: one request, every index's
            # latest session merged into its month chunk. Skipped on the
            # archive walk (fetch_all re-fetches whole months anyway).
            if not fetch_all:
                snap_by_slug, msg = _fetch_cds_snapshot(session, proxy=proxy)
                if snap_by_slug is None:
                    logger.warning(
                        "  [cds_snapshot] %s — the history walk below still covers the gap",
                        msg,
                    )
                else:
                    for slug, rows in snap_by_slug.items():
                        merged = _merge_snapshot_chunk(out_dir, slug, rows)
                        if merged is not None:
                            logger.info(
                                "  [cds_snapshot] %s: %d row(s) merged into %s",
                                slug, len(rows), merged.name,
                            )
                            stats.downloaded += 1
                            stats.files.append(str(merged))

            # Leg 2 — the content-gated history walk, per index: only the
            # month chunks that still owe a date go back through the
            # paged endpoint (every chunk of the window on fetch_all).
            for slug in CDS_INDEXES:
                if proxy.is_blocked(CDS_BASE):
                    logger.warning(
                        "  [host-blocked] chinamoney.com.cn blocked, skipping remaining chunks")
                    break

                prefix = f"cds_his_{slug}"
                coverage = None
                if fetch_all:
                    stale: Set[Tuple[date, date]] = set(chunks)
                else:
                    coverage = _cds_coverage(
                        out_dir, slug, db_table=db_table,
                        window_start=chunks[0][0] if chunks else None)
                    stale = coverage.stale_keys(chunks)

                chunk_plan = build_chunk_download_plan(
                    out_dir=out_dir,
                    chunks_by_type={slug: chunks},
                    type_configs={slug: {"prefix": prefix}},
                    min_bytes=MIN_CHUNK_BYTES,
                    ext_glob="*.json",
                    always_refresh_keys=stale,
                )
                stats.skipped_cached += chunk_plan.present_count
                logger.info(
                    "  [%s] %d month chunk(s), cached=%d to fetch=%d (stale=%d)%s",
                    prefix, len(chunks), chunk_plan.present_count,
                    len(chunk_plan.items), len(stale),
                    "" if coverage is None else f"; coverage: {coverage.summary()}",
                )

                citem: ChunkDownloadPlanItem
                for citem in chunk_plan.items:
                    if proxy.is_blocked(CDS_BASE):
                        logger.warning(
                            "  [host-blocked] chinamoney.com.cn blocked, skipping remaining chunks")
                        break

                    cs, ce = citem.chunk_start, citem.chunk_end
                    fname = _chunk_filename(slug, cs, ce)
                    fpath = out_dir / fname
                    refresh = (cs, ce) in stale
                    # A stabilized key's month end lies ahead — ask the
                    # source for the window that actually closed.
                    req_end = min(ce, _end)
                    tag = f"[cds_his {slug} {_ymd(cs)}~{_ymd(req_end)}]"

                    if not refresh and is_valid_file(fpath, min_bytes=MIN_CHUNK_BYTES):
                        stats.skipped_cached += 1
                        csv_file = fpath.with_suffix(".csv")
                        if is_valid_file(csv_file, min_bytes=MIN_CHUNK_BYTES):
                            logger.info("%s csv already converted, skipping", tag)
                        else:
                            # Raw JSON on disk without its CSV sibling — a
                            # pre-conversion crash; rebuild the CSV from the
                            # stored records (no request).
                            _write_cds_csv(fpath, slug, _records_from_json_file(fpath))
                            logger.info("%s csv rebuilt from cached json", tag)
                        # No request was made — nothing to pace.
                        continue

                    # Skip chunks previously confirmed to have no data (empty marker)
                    if not refresh and fpath.exists() and not is_valid_file(fpath, min_bytes=MIN_CHUNK_BYTES):
                        stats.empty += 1
                        continue

                    records, msg = _fetch_cds_his_records(session, slug, cs, req_end, proxy=proxy)
                    if records is None:
                        logger.warning("  [fetch-fail] %s (%s)", tag, msg)
                        stats.failed += 1
                        proxy.sleep(max(0.2, sleep_sec * 0.5))
                        continue
                    if not records:
                        logger.info("  [empty] %s (%s), writing empty marker", tag, msg)
                        # A stale chunk's re-check that came back empty must not
                        # clobber a valid file with an empty marker.
                        if not refresh:
                            fpath.parent.mkdir(parents=True, exist_ok=True)
                            fpath.write_bytes(b"")
                        stats.empty += 1
                        proxy.sleep(max(0.2, sleep_sec * 0.5))
                        continue

                    if _write_chunk(fpath, slug, records):
                        stats.downloaded += 1
                        stats.files.append(str(fpath))
                    else:
                        stats.failed += 1

                    # Auto-sleep handled by proxy.post()

        except KeyboardInterrupt:
            logger.warning("Interrupted by user")

        summary = stats.to_dict(
            out_dir=str(out_dir),
            start_date=str(_start),
            end_date=str(_end),
            data_types=["cds_snapshot", "cds_his"],
            chunk_months=MAX_CHUNK_MONTHS,
            fetch_all=fetch_all,
        )
        logger.info(
            "Done ChinaMoney CDS index download. downloaded=%d skipped(cached)=%d failed=%d empty(check)=%d out=%s",
            stats.downloaded, stats.skipped_cached, stats.failed, stats.empty, out_dir,
        )
        return summary

    def run(self) -> None:
        args = self.args
        logger.info(self.download_cds_index(
            start_date=args.start_date if args else CDS_ANCHOR_START,
            end_date=args.end_date if args else None,
        ))


if __name__ == "__main__":
    CdsDownload().execute()
