from __future__ import annotations


import argparse
import csv
import json as _json
import logging
import re
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import requests

from downloads._common import (
    MIN_VALID_BYTES,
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
    stabilize_open_chunk,
    ChunkDownloadPlanItem,
    RunStats,
    load_archive_range,
)

from _common.service_heartbeat import eod_hour_for

SERVICE = "downloads.bond.chinamoney"

# Endpoint URLs — the service's external_request_config JSON row (urls
# object) is the single source; a missing role raises at the point of use.
URLS = service_urls(SERVICE)
CHINAMONEY_BASE = URLS["site"]

API_FRR_HIS = URLS["frr_his"]
REFERER_BKFRR = URLS["referer_bkfrr"]

# The one family this module serves: the repo fixing rates (回购定盘利率)
# history. Future chinamoney families (e.g. the DR/R weighted rates on the
# mkdatapm backend) join here as new T_* entries.
T_FRR_HIS = "frr_his"

DATA_TYPES = {
    T_FRR_HIS: {
        "label": "回购定盘利率 (repo fixing rates FR/FDR)",
        "prefix": "frr_his",
    },
}

# The six published fixings, in the endpoint's own baseCurveCfgList order:
# FR001/FR007/FR014 = 银行间回购定盘利率 (whole interbank market),
# FDR001/FDR007/FDR014 = 银银间回购定盘利率 (depositary institutions only,
# the DR-side fixing). All string % values inside each record's frValueMap.
FIXING_COLS = ["FR001", "FR007", "FR014", "FDR001", "FDR007", "FDR014"]

AJAX_HEADERS: Dict[str, str] = dict(COMMON_BASE_HEADERS)
AJAX_HEADERS.update(
    {
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "Origin": CHINAMONEY_BASE,
        "X-Requested-With": "XMLHttpRequest",
        "Referer": REFERER_BKFRR,
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    }
)

# Anti-bot sleep between requests — resolved from the service's
# external_request_config JSON row (sleep_sec); the adaptive 0.3x/0.5x
# multipliers in the download loop scale this base.
SLEEP_SEC = sleep_sec_for(SERVICE)
MAX_CHUNK_MONTHS = 12
RE_DATE_RANGE_IN_NAME = re.compile(r"_(\d{8})_(\d{8})\.json$")

# The fixings publish 11:30 China time; at/after this hour the day's
# session is expected, before it only the previous one
# (expected_publish_session) — a morning run finds the previous session
# complete and makes no request. The hour lives in the service's
# service_config ``eod_hour`` (2026-12-08 migration of the hardcoded
# 12 — deliberately NOT start_time: the late-morning publication
# precedes the 15:30 due boundary) — the literal is the fail-soft
# fallback.
EOD_EXPECT_HOUR = eod_hour_for(SERVICE, fallback=12)

# The canonical CSV's date column (_write_frr_csv's header).
DATE_COLUMN = "date"


logger = setup_logger("chinamoney_download")


def build_session() -> requests.Session:
    s = build_default_session()
    return s


def _ymd(d: date) -> str:
    return d.strftime("%Y-%m-%d")


def split_chunks(
    start: date, end: date, months: int = MAX_CHUNK_MONTHS
) -> List[Tuple[date, date]]:
    # FrrHis enforces a ~1 year window per request (the akshare-tested
    # contract; the shibor family's chunker is identical).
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


def _chunk_filename(data_type: str, start: date, end: date) -> str:
    prefix = DATA_TYPES[data_type]["prefix"]
    return f"{prefix}_{start.strftime('%Y%m%d')}_{end.strftime('%Y%m%d')}.json"


def _fetch_frr_records(
    session: requests.Session,
    start: date,
    end: date,
    proxy: Optional[AntiBotProxy] = None,
) -> Tuple[Optional[List[dict]], str]:
    """POST FrrHis for one chunk → (records oldest→newest or None, message).

    The endpoint answers ``{"head": {"rep_code": "200"}, "records": [...]}``
    with each record's ``frValueMap`` carrying the six string-% fixings;
    ``records`` comes newest-first and may be empty for a dataless window
    (that is a confirmed-empty chunk, not a failure).
    """
    if proxy is None:
        proxy = AntiBotProxy(service=SERVICE)

    s_s, s_e = _ymd(start), _ymd(end)
    tag = f"[frr_his {s_s}~{s_e}]"
    params = {"lang": "CN", "startDate": s_s, "endDate": s_e}
    resp = proxy.post(
        session,
        API_FRR_HIS,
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
    rep_msg = (head.get("rep_message") or "").strip()
    records = payload.get("records") or []
    if rep_code != "200":
        return None, rep_msg or f"rep_code {rep_code}"
    # records are newest-first → store oldest-first so the CSV (and the
    # build reader) see chronological order without a re-sort.
    return list(reversed(records)), rep_msg or "ok"


def _write_frr_csv(json_path: Path, records: List[dict]) -> Path:
    """Canonical CSV sibling of a raw JSON chunk — builds read CSV ONLY.

    Header is ``date`` + the six FIXING_COLS verbatim (the source's own
    vocabulary; the builder renames FR001→fr_001 …). Rows with no single
    fixing value are dropped (holidays inside a chunk window).
    """
    csv_path = json_path.with_suffix(".csv")
    rows: List[List[str]] = []
    for rec in records:
        vm = rec.get("frValueMap") or {}
        d = (vm.get("date") or rec.get("lfiProducDate") or "").strip()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
            continue
        vals = [(vm.get(c) or "").strip() for c in FIXING_COLS]
        if not any(vals):
            continue
        rows.append([d] + vals)
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["date"] + FIXING_COLS)
        w.writerows(rows)
    return csv_path


def _records_from_json_file(json_path: Path) -> List[dict]:
    with json_path.open("r", encoding="utf-8") as fh:
        return _json.load(fh).get("records") or []


class ChinamoneyDownload(DownloadJob):
    """DownloadJob for the ChinaMoney FrrHis (回购定盘利率) JSON fetch cycle.

    One family (frr_his), yearly chunks, raw JSON + canonical CSV siblings
    under temps/chinamoney/. There is NO xlsx leg: the dqs/rest Excel twin
    403s without the dqs session registration dance, so the canonical CSV
    is written straight from the JSON records (the shibor module's
    download→convert step collapses into one JSON→CSV write here).
    """

    component = "chinamoney_download"

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--start-date", default=None,
            help="window start (default: the TREND window start — today − "
                 "ARCHIVE_RECENT_YEARS + 1 day, from the static.download_range "
                 "'archive' row; the deep history is the once archive's, "
                 "downloads.bond.chinamoney.archive)")
        parser.add_argument(
            "--end-date", default=None,
            help="window end (default: today)")
        parser.add_argument(
            "--lookback-years", type=int, default=3,
            help="trailing window when --start-date is not given (default 3)")

    def download_frr(
        self,
        *,
        out_root: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        lookback_years: int = 3,
        chunk_months: int = MAX_CHUNK_MONTHS,
        sleep_sec: Optional[float] = None,
        db_table: Optional[str] = "stats.debt_calendar",
    ) -> dict:
        """One fetch cycle — the TREND half (trend/archive split
        2026-12-15): the default window is the trend window
        ``(today - ARCHIVE_RECENT_YEARS, today]`` — the latest missing
        dates (resolved from the ``static.download_range`` 'archive' row);
        the deep history is the once archive's
        (``downloads.bond.chinamoney.archive``).

        Incremental by CONTENT (ChunkCoverage): a
        request goes out only for a chunk that still owes a date — a
        session of ``db_table`` (the debt family's own calendar) no chunk
        holds, or the newest session the source may have published. The
        current year keeps ONE chunk file across runs
        (stabilize_open_chunk), so a refresh overwrites it."""
        out_dir = resolve_out_dir(str(Path(__file__).resolve()), "chinamoney", out_root)

        if start_date is None:
            start_date = load_archive_range().recent_start().isoformat()

        _start, _end = parse_date_window(
            end_date=end_date,
            start_date=start_date,
            lookback_years=lookback_years,
        )

        if chunk_months <= 0 or chunk_months > MAX_CHUNK_MONTHS:
            raise ValueError(
                f"chunk_months must be within [1, {MAX_CHUNK_MONTHS}]. "
                f"The FrrHis engine enforces a ~1 year window per request."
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
            "Starting ChinaMoney FRR download: requested %s -> %s (lookback=%dy). "
            "chunk_months=%d, out=%s",
            _start, _end, lookback_years, chunk_months, out_dir,
        )

        try:
            if proxy.is_blocked(CHINAMONEY_BASE):
                logger.warning("  [host-blocked] chinamoney.com.cn is blocked, skipping run")
                stats.failed += 1
                return stats.to_dict(
                    out_dir=str(out_dir), start_date=str(_start), end_date=str(_end),
                    data_types=[T_FRR_HIS], chunk_months=chunk_months,
                )

            # The trailing chunk of a window that reaches the present is
            # keyed by its YEAR END — one stable file for the partial year
            # (stabilize_open_chunk); the request window stays clamped to
            # _end below.
            chunks = stabilize_open_chunk(
                split_chunks(_start, _end, chunk_months), _end)
            chunks_by_type: Dict[str, List[Tuple[date, date]]] = {T_FRR_HIS: chunks}
            type_cfgs: Dict[str, Dict[str, str]] = {
                T_FRR_HIS: {"prefix": DATA_TYPES[T_FRR_HIS]["prefix"]}
            }

            # Content gate: which chunks still owe a date. Presence in the
            # plan is the local file alone — the "chunk end date in the
            # identity table" heuristic does not fit this family — and a
            # chunk that owes a date is queued although a valid file sits
            # on disk.
            coverage = ChunkCoverage.of(
                out_dir, DATA_TYPES[T_FRR_HIS]["prefix"], date_column=DATE_COLUMN,
                family_table=db_table, eod_hour=EOD_EXPECT_HOUR,
                first_chunk_start=chunks[0][0] if chunks else None)
            stale = coverage.stale_keys(chunks)

            chunk_plan = build_chunk_download_plan(
                out_dir=out_dir,
                chunks_by_type=chunks_by_type,
                type_configs=type_cfgs,
                min_bytes=MIN_VALID_BYTES,
                ext_glob="*.json",
                always_refresh_keys=stale,
            )
            stats.skipped_cached += chunk_plan.present_count
            logger.info(
                "  [%s] range %s~%s split into %d chunk(s) (max %d mo each). "
                "coverage: %s; cached=%d to fetch=%d (of which %d stale)",
                T_FRR_HIS, _start, _end, len(chunks), chunk_months,
                coverage.summary(), chunk_plan.present_count,
                len(chunk_plan.items), len(stale),
            )

            citem: ChunkDownloadPlanItem
            for citem in chunk_plan.items:
                if proxy.is_blocked(CHINAMONEY_BASE):
                    logger.warning("  [host-blocked] chinamoney.com.cn blocked, skipping remaining chunks")
                    stats.failed += len(chunk_plan.items) - chunk_plan.items.index(citem)
                    break

                cs, ce = citem.chunk_start, citem.chunk_end
                fname = _chunk_filename(T_FRR_HIS, cs, ce)
                fpath = out_dir / fname
                refresh = (cs, ce) in stale
                # A stabilized key's year end lies ahead — ask the source
                # for the window that actually closed.
                req_end = min(ce, _end)
                tag = f"[{T_FRR_HIS} {_ymd(cs)}~{_ymd(req_end)}]"

                if not refresh and is_valid_file(fpath, min_bytes=MIN_VALID_BYTES):
                    stats.skipped_cached += 1
                    csv_file = fpath.with_suffix(".csv")
                    if is_valid_file(csv_file, min_bytes=MIN_VALID_BYTES):
                        logger.info("%s csv already converted, skipping", tag)
                    else:
                        # Raw JSON on disk without its CSV sibling — a
                        # pre-conversion crash; rebuild the CSV from the
                        # stored records (no request).
                        _write_frr_csv(fpath, _records_from_json_file(fpath))
                        logger.info("%s csv rebuilt from cached json", tag)
                    # No request was made — nothing to pace.
                    continue

                # Skip chunks previously confirmed to have no data (empty marker)
                if not refresh and fpath.exists() and not is_valid_file(fpath, min_bytes=MIN_VALID_BYTES):
                    stats.empty += 1
                    continue

                records, msg = _fetch_frr_records(session, cs, req_end, proxy=proxy)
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

                saved = safe_write_bytes(
                    fpath, _json.dumps(
                        {"records": records}, ensure_ascii=False,
                    ).encode("utf-8"),
                    min_bytes=MIN_VALID_BYTES, logger=logger, log_tag=tag,
                )
                if saved:
                    _write_frr_csv(fpath, records)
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
            data_types=[T_FRR_HIS],
            chunk_months=chunk_months,
        )
        logger.info(
            "Done ChinaMoney FRR download. downloaded=%d skipped(cached)=%d failed=%d empty(check)=%d out=%s",
            stats.downloaded, stats.skipped_cached, stats.failed, stats.empty, out_dir,
        )
        return summary

    def run(self) -> None:
        args = self.args
        logger.info(self.download_frr(
            start_date=args.start_date if args else None,
            end_date=args.end_date if args else None,
            lookback_years=args.lookback_years if args else 3,
        ))


if __name__ == "__main__":
    ChinamoneyDownload().execute()
