"""Main orchestrator: download CSI index composition (closeweight) xls per index code.

Quarterly refresh trigger (2026-11: moved off the monthly tier to
downloads_quarterly): per-index check — if the latest cached CSV's quarter
is before yesterday's quarter (i.e., we crossed a quarter boundary since
last refresh), the cache is bypassed and that index is re-downloaded with
the CSV stamped to today's date.  This catches all quarter-boundary
scenarios (1st day of Jan/Apr/Jul/Oct, first trading day after a
quarter-start weekend, etc.) without hard-coding day==1.

Default sleep between requests is ``SLEEP_SEC``, resolved from the service's
external_request_config JSON row (sleep_sec=300, jitter 0.3).

Code motion only (2026-11-07): the former module-level
``download_index_composition`` orchestrator is now the method of the same
name on :class:`CsindexCompositionRunner` (body verbatim); the cache /
fetch / parse helpers in ``_cache.py`` / ``_fetch.py`` / ``_parse.py``
stay module-level.
"""
from __future__ import annotations

import re
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from _common.importance import (
    exchange_map_or_empty,
    order_codes_or_sorted,
    szse_downloader_codes,
)
from downloads._common import (
    MIN_VALID_BYTES,
    AntiBotProxy,
    RunStats,
    antibot_config_for,
    build_default_session,
    is_valid_file,
    load_classification_indices,
    load_classification_index_names,
    resolve_out_dir,
)
from downloads._common.monthly import in_same_quarter

from _common.non_daily_progress import ChunkPlan, ChunkProgressSync

from ._cache import csv_filename_for, find_cached_csv
from ._config import (
    CLOSEWEIGHT_URL_TEMPLATE,
    CSINDEX_SKIP_CODES,
    DEBT_SECTOR_ID,
    DEBT_SECTOR_INDUSTRY_IDS,
    SERVICE,
    SLEEP_SEC,
    logger,
)
from ._fetch import fetch_closeweight_xls
from ._parse import normalize_closeweight_df, parse_closeweight_xls


class CsindexCompositionRunner:
    """Runner for the CSI composition fetch cycle — the former
    ``download_index_composition`` function is the method of the same name
    (same keyword-only signature and body verbatim); state (session /
    proxy / stats) stays per-call locals exactly as before."""

    def download_index_composition(
        self,
        *,
        index_codes: Optional[List[str]] = None,
        out_root: Optional[str] = None,
        skip_cached: bool = True,
        sleep_sec: Optional[float] = None,
        force_quarter_start: bool = False,
    ) -> dict:
        """Download CSI index composition (closeweight) for the given index codes.

    Args:
        index_codes: list of 6-digit index codes (default: ICONIC_INDEXES keys)
        out_root: alternative output root directory
        skip_cached: skip indices that already have a cached CSV
        sleep_sec: sleep between downloads
        force_quarter_start: force quarterly-refresh behavior (bypass cache +
            stamp CSVs with today's date) regardless of cache age.
            Useful for testing the quarterly refresh flow on any day.

    Returns:
        Summary dict with download stats and output directory.
    """
        out_dir = resolve_out_dir(str(Path(__file__).resolve()), "csi_index_composition", out_root)

        if not index_codes:
            index_codes = sorted(load_classification_index_names().keys())

        if not index_codes:
            logger.warning("No index codes to download (sec_classification cache has no indices)")
            return {"out_dir": str(out_dir), "downloaded": 0, "skipped_cached": 0, "failed": 0}

        # Importance rank 0 -> 9 (monthly stats.sec_importance_ranks build):
        # study/benchmark/broad indices' compositions first so an interrupted
        # monthly sweep has covered the important codes. Falls back to sorted()
        # when the rank table is unavailable (fresh install before the first build).
        index_codes = order_codes_or_sorted(index_codes)

        # Load index metadata from the sec_classification cache (replaces _classification.py).
        _index_meta = load_classification_indices()
        _index_names = {c: info.get("name", c) for c, info in _index_meta.items()}

        today = date.today()
        yday = today - timedelta(days=1)
        forced = force_quarter_start
        if forced:
            logger.info(
                "Force-quarter-start: all indices will be re-downloaded and stamped "
                "with today's date (%s).",
                today.isoformat(),
            )
        logger.info(
            "Starting CSI index composition download: %d indices, out=%s",
            len(index_codes), out_dir,
        )

        session = build_default_session()
        stats = RunStats()

        # Pacing from the service's external_request_config JSON row (sleep_sec,
        # sleep_jitter=0.3, timeouts, anti-bot toggles); an explicit --sleep-sec
        # overrides the row's base sleep only.
        if sleep_sec is None:
            sleep_sec = SLEEP_SEC
        proxy = AntiBotProxy(replace(
            antibot_config_for(SERVICE), base_sleep_sec=sleep_sec,
        ))

        results: List[Dict[str, Any]] = []

        # Download-service routing by exchange (stats.sec_importance_ranks
        # via _common.importance, cache-first): codes whose curated exchange
        # carries the SZSE published-index marker are OWNED by the SZSE
        # downloader — csindex.com.cn does not serve them.
        # CSINDEX_SKIP_CODES (exclusion-store backed, see _config) adds the
        # codes csindex.com.cn never serves regardless of routing — and
        # covers codes with no rank row (fresh install before the first
        # monthly build).
        _szse_owned = (set(szse_downloader_codes(exchange_map_or_empty()))
                       | CSINDEX_SKIP_CODES)

        # The chunk ledger (monitor.non_daily_progress): one chunk per
        # index code — a killed / preempted run resumes past its done
        # chunks (the cached codes re-skip instantly either way)
        progress = ChunkProgressSync(SERVICE, "code")
        resume = progress.begin(ChunkPlan(
            chunk_kind="code",
            chunks=[str(c).strip() for c in index_codes if str(c).strip()],
        ))

        try:
            for code in resume.todo:
                code = str(code).strip()
                if not code:
                    continue

                progress.chunk_started(code)
                name = _index_names.get(code, code)

                if code in _szse_owned:
                    logger.info("== Index %s (%s) — skipped (exchange-routed: SZSE downloader owns it) ==", code, name)
                    stats.skipped_cached += 1
                    results.append({
                        "code": code, "name": name,
                        "status": "szse_index_skip",
                    })
                    progress.chunk_done(code)
                    continue

                logger.info("== Index %s (%s) ==", code, name)

                # Debt sector indices (国债指数, 企债指数) track bonds, not stocks,
                # so they don't have meaningful composition data. Skip them —
                # daily index OHLCV data (downloaded by download_csindex.py) is
                # sufficient.  Sector/industry are read from the sec_classification cache.
                idx_info = _index_meta.get(code, {})
                sid = idx_info.get("sector_id")
                iid = idx_info.get("industry_id")
                ilabel = idx_info.get("name", code)
                if sid == DEBT_SECTOR_ID or iid in DEBT_SECTOR_INDUSTRY_IDS:
                    logger.info("  [debt] %s is a debt sector index (%s), skipping "
                                "composition download (daily index only)", code, ilabel)
                    stats.skipped_cached += 1
                    results.append({
                        "code": code, "name": name,
                        "status": "debt_index_skip",
                        "sector": sid,
                        "industry": iid,
                    })
                    progress.chunk_done(code)
                    continue

                # Check cache & determine if quarterly refresh is needed for
                # THIS specific index code.
                cached = find_cached_csv(out_dir, code)
                today_csv = out_dir / f"{code}_closeweight_{today.strftime('%Y%m%d')}.csv"
                quarterly_refresh = forced
                if not quarterly_refresh and cached:
                    m = re.search(r'_closeweight_(\d{8})\.csv$', cached.name)
                    if m:
                        cached_ym = int(m.group(1)[:6])  # YYYYMM
                        cached_qdate = date(cached_ym // 100, cached_ym % 100, 1)
                        if not in_same_quarter(cached_qdate, yday):
                            quarterly_refresh = True

                if quarterly_refresh:
                    # Quarterly refresh mode: skip only if already downloaded TODAY
                    if is_valid_file(today_csv, min_bytes=MIN_VALID_BYTES):
                        logger.info("  [cache] %s quarterly-refresh but already done today: %s", code, today_csv.name)
                        stats.skipped_cached += 1
                        results.append({"code": code, "name": name, "status": "cached", "file": str(today_csv)})
                        progress.chunk_done(code)
                        continue
                    log_tag = "force-quarter-start" if forced else "quarterly-refresh"
                    logger.info("  [%s] %s cache=%s yday_quarter=%s → refreshing",
                                log_tag, code,
                                cached.name if cached else "(none)",
                                f"{yday.year}Q{(yday.month - 1) // 3 + 1}")
                elif skip_cached and cached:
                    # Normal nightly mode: any valid cache is good enough
                    logger.info("  [cache] %s already cached: %s", code, cached.name)
                    stats.skipped_cached += 1
                    results.append({"code": code, "name": name, "status": "cached", "file": str(cached)})
                    progress.chunk_done(code)
                    continue

                if proxy.is_blocked(CLOSEWEIGHT_URL_TEMPLATE):
                    logger.warning("  [host-blocked] OSS bucket blocked, skipping %s", code)
                    stats.failed += 1
                    results.append({"code": code, "name": name, "status": "blocked"})
                    progress.chunk_failed(code, "host blocked")
                    continue

                # Download
                raw = fetch_closeweight_xls(session, code, proxy)
                if raw is None:
                    stats.failed += 1
                    results.append({"code": code, "name": name, "status": "download_failed"})
                    progress.chunk_failed(code, "download failed")
                    continue

                # Parse
                df = parse_closeweight_xls(raw)
                if df is None:
                    stats.failed += 1
                    results.append({"code": code, "name": name, "status": "parse_failed"})
                    progress.chunk_failed(code, "parse failed")
                    continue

                normalized = normalize_closeweight_df(df)
                if normalized is None or len(normalized) == 0:
                    stats.empty += 1
                    results.append({"code": code, "name": name, "status": "empty"})
                    progress.chunk_failed(code, "empty composition")
                    continue

                # Save CSV. On quarterly refresh, stamp the CSV with today's
                # date (overriding the xls's snapshot_date, which is usually the
                # previous business day) so a fresh quarterly snapshot flows to
                # prod (stats.sec_composition) under the new quarter's date.
                if quarterly_refresh:
                    snapshot_date = today.isoformat()
                    normalized["snapshot_date"] = snapshot_date
                else:
                    snapshot_date = normalized["snapshot_date"].iloc[0]
                csv_name = csv_filename_for(code, snapshot_date)
                csv_path = out_dir / csv_name
                normalized.to_csv(csv_path, index=False, encoding="utf-8-sig")

                stats.downloaded += 1
                stats.files.append(str(csv_path))
                results.append({
                    "code": code,
                    "name": name,
                    "status": "downloaded",
                    "file": str(csv_path),
                    "n_constituents": len(normalized),
                    "snapshot_date": snapshot_date,
                    "quarterly_refresh": quarterly_refresh,
                })
                progress.chunk_done(code)
                logger.info("  [ok] %s: %d constituents, snapshot=%s → %s%s",
                            code, len(normalized), snapshot_date, csv_name,
                            " (quarterly stamp)" if quarterly_refresh else "")

        except KeyboardInterrupt:
            logger.warning("Interrupted by user")
        finally:
            progress.finish(success=stats.failed == 0)

        summary = stats.to_dict(
            out_dir=str(out_dir),
            n_indices=len(index_codes),
            results=results,
        )
        logger.info(
            "Done CSI index composition. downloaded=%d skipped_cached=%d failed=%d empty=%d",
            stats.downloaded, stats.skipped_cached, stats.failed, stats.empty,
        )
        return summary
