"""Shared download infrastructure — the public API for all downloaders.

Previously one monolithic ``core.py``; now split into focused modules:

  * ``net``      — HTTP layer: sessions/headers/browser profiles, anti-bot
                   proxy, host-blocking tracker, logger setup, safe_get/post
  * ``filescan`` — cached-file validity checks and filename date-key scans
  * ``codes``    — security-code canonicalization ("NNNNNN.XX" schema),
                   exchange/board/sec_type classification
  * ``io_csv``   — xlsx/csv persistence & reading (CSV-preferred reads,
                   byte-level code pre-filtering, xlsx→csv conversion)
  * ``plans``    — download plan builders (day/year/chunk) + run loop
  * ``exchanges``— per-exchange adapters: SZSE runner (xlsx ShowReport),
                   SSE list-endpoint snapshot downloader, BJS/BSE price

Trading-day calendar helpers are re-exported from the global
``_common._holidays_and_weekdays`` for backward compatibility with the old
``from downloads._common import is_trading_day`` pattern. DB access
lives in the global ``_common`` package (pre_check_and_load), never here.
"""
from __future__ import annotations

# --- trading-day calendar (compat re-exports from global _common) ----------
from _common._holidays_and_weekdays import (
    CN_ADJUSTED_WORKDAYS,
    CN_HOLIDAYS,
    business_days,
    count_weekdays,
    date_range_backward,
    date_range_forward,
    is_trading_day,
    last_business_day,
    next_business_day,
    parse_date_window,
)

# --- HTTP / anti-bot --------------------------------------------------------
# Pacing values live in the static external_request_config JSON tree
# (global _common.request_config reads it); net.py's DEFAULT_* constants
# are the last-resort fallback.
from _common.request_config import (
    RequestConfig,
    clear_request_config_cache,
    host_block_cooldown_for,
    poll_interval_sec_for,
    request_config_for,
    retry_policy_for,
    service_urls,
    settle_sleep_sec_for,
    sleep_sec_for,
)
from downloads._common.net import (
    BROWSER_PROFILES,
    COMMON_BASE_HEADERS,
    DEFAULT_ACCEPT,
    DEFAULT_ACCEPT_LANG,
    DEFAULT_SLEEP_SEC,
    DEFAULT_TIMEOUT,
    DEFAULT_USER_AGENT,
    AntiBotConfig,
    AntiBotProxy,
    HostStatus,
    HostStatusTracker,
    RequestTally,
    antibot_config_for,
    build_default_session,
    build_headers_with_referer,
    merge_browser_profile,
    random_browser_profile,
    random_sleep,
    random_sleep_range,
    safe_get,
    safe_post,
    setup_logger,
)

# --- file scanning & validity ----------------------------------------------
from downloads._common.filescan import (
    EMPTY_HTML_MAX_BYTES,
    MIN_VALID_BYTES,
    RE_CHUNKKEY_RANGE,
    RE_DATEKEY_YYYYMMDD,
    RE_DATEKEY_YYYYMMDD_DASH,
    RE_YEARKEY_YYYY,
    _extract_chunkkey,
    _extract_datekey,
    _extract_yearkey,
    is_error_html,
    is_fresh_within,
    is_valid_file,
    resolve_out_dir,
    scan_present_chunk_keys,
    scan_present_chunk_dates,
    scan_present_day_keys,
    scan_present_dates_with_pattern,
    scan_present_filenames,
    scan_present_year_keys,
    scan_valid_files,
)

# --- code canonicalization ---------------------------------------------------
from downloads._common.codes import (
    AMBIGUOUS_PREFIXES,
    ETF_CODE_PREFIXES,
    SHANGHAI_BROADMARKET_INDEX_CODES,
    SHANGHAI_EXCLUSIVE_PREFIXES,
    SHENZHEN_EXCLUSIVE_PREFIXES,
    _normalize_raw_code,
    add_exchange_suffix,
    canonicalize_code_column,
    classify_board,
    classify_sec_type,
    clean_fund_share_class_names,
    filter_by_code,
    get_exchange_from_code,
    load_classification_index_names,
    load_classification_indices,
    normalize_code_column,
    sec_type_of_code,
    strip_exchange_suffix,
)

# --- xlsx/csv io --------------------------------------------------------------
from downloads._common.io_csv import (
    RE_NUMERIC_PATTERN,
    clean_table_cell,
    clean_table_rows,
    convert_xlsx_to_csv,
    ensure_canonical_csv,
    normalize_dataframe_numbers,
    normalize_numeric_string,
    read_build_csv,
    read_csv_code_filtered_bytes,
    read_csv_gpu_safe,
    read_csv_preferred,
    safe_write_bytes,
)

# --- download plans -----------------------------------------------------------
from downloads._common.plans import (
    ARCHIVE_RECENT_YEARS,
    DEFAULT_START_DATE,
    EMPTY_MARKER_RETRY_DAYS,
    ArchiveRange,
    load_archive_range,
    ChunkCoverage,
    build_chunk_download_plan,
    build_day_download_plan,
    build_year_download_plan,
    run_plan_with_sleep,
    stabilize_open_chunk,
    ChunkDownloadPlan,
    ChunkDownloadPlanItem,
    DayDownloadPlan,
    DayDownloadPlanItem,
    YearDownloadPlan,
    YearDownloadPlanItem,
    RunStats,
)

# --- cross-process single-instance locks -------------------------------------
from downloads._common.locking import single_instance_lock

# --- scheduled-run cadence gates (weekly PE sweeps) + the throttle ---
# backoff (T+1 after a source-throttled run)
from downloads._common.gating import (
    ThrottleBackoff,
    ThrottleVerdict,
    china_today,
    days_since_last_normal_exit,
    note_backoff_hold,
    note_throttled_exit,
)

# --- entry-point lifecycle (the downloads.* DataPipeline counterpart) --------
from downloads._common.job import DownloadJob

# --- PDF → Markdown (the shared _common.pdf_to_md re-export) ------------------
# One converter, four modes (markitdown | pymupdf4llm | pymupdf4llm_llm |
# hybrid — the DEFAULT); the report downloaders produce the .md beside each
# PDF.
from downloads._common.pdf_to_md import (
    DEFAULT_MODE,
    PdfToMarkdown,
    PdfToMdConfig,
    PdfToMdMode,
)

__all__ = [name for name in dir() if not name.startswith("_")]
