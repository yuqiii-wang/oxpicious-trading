"""builds._commons.paths — Centralized source CSV directory paths.

All build scripts share the same set of temps/ directories for source CSVs.
This module defines them once so builds/stock, builds/etf, builds/index,
builds/bond, and builds/options can import from a single source.

Usage:
    from builds._commons.paths import (
        SZSE_ARCHIVE_DIR, SZSE_TREND_DIR, SSE_TREND_DIR, BSE_TREND_DIR,
        SZSE_MARGIN_DIR, SSE_MARGIN_DIR, SSE_PE_DIR,
        COMP_DIR, INDEX_COMP_DIR, SZSE_INDEX_COMP_DIR,
        CSINDEX_DIR, CNINDEX_DIR, SHIBOR_DIR, CHINABOND_DIR,
    )
"""
from __future__ import annotations

import os

from _common.build_commons import PROJECT_ROOT

# ---------------------------------------------------------------------------
# Source CSV directories — shared across stock, etf, index, options
# ---------------------------------------------------------------------------
SZSE_ARCHIVE_DIR   = os.path.join(PROJECT_ROOT, "temps", "szse_archive")
SZSE_TREND_DIR     = os.path.join(PROJECT_ROOT, "temps", "szse_trend")
SSE_TREND_DIR      = os.path.join(PROJECT_ROOT, "temps", "sse_trend")
BSE_TREND_DIR      = os.path.join(PROJECT_ROOT, "temps", "bse_trend")
BSE_ARCHIVE_DIR    = os.path.join(PROJECT_ROOT, "temps", "bse_archive")
BSE_INDEX_ARCHIVE_DIR = os.path.join(PROJECT_ROOT, "temps", "bse_index_archive")

# SSE PE files are per-stock ({code}_pe.csv) in the sse_archive dir
SSE_PE_DIR         = os.path.join(PROJECT_ROOT, "temps", "sse_archive")

# Margin detail CSVs (per-security 融资融券)
SZSE_MARGIN_DIR    = os.path.join(PROJECT_ROOT, "temps", "szse_margin")
SSE_MARGIN_DIR     = os.path.join(PROJECT_ROOT, "temps", "sse_margin")

# ETF composition CSVs (per-ETF holdings snapshots)
COMP_DIR           = os.path.join(PROJECT_ROOT, "temps", "szse_etf_composition")
# Huatai-PB (华泰柏瑞) fund-site PCF composition CSVs — same COMBINED_COLS
# schema as the szse files (downloads.etf.huatai_pb.composition)
HUATAI_COMP_DIR    = os.path.join(PROJECT_ROOT, "temps", "huatai_etf_composition")
# Huatai-PB fund-site NAV CSVs — full-history archives
# (huatai_pb_nav_archive_<code>.csv) + daily all-funds snapshots
# (huatai_pb_nav_trend_<date>.csv); consumed by builds.etf.feeder_nav
# (downloads.etf.huatai_pb.archive/trend)
HUATAI_NAV_DIR     = os.path.join(PROJECT_ROOT, "temps", "huatai_pb_nav")
# E Fund fund-site NAV CSVs — full-history archives for the curated
# active-ETF registry (efunds_nav_archive_<code>.csv,
# downloads.etf.efunds.archive); the archives are consumed by
# builds.etf.feeder_nav's listed backfill. (The daily all-funds trend
# snapshot downloads.etf.efunds.trend was REMOVED 2026-12-14 — no build
# ever read efunds_nav_trend_<date>.csv; the accumulated files stay on
# disk as the registry curation's reference.)
EFUNDS_NAV_DIR     = os.path.join(PROJECT_ROOT, "temps", "efunds_nav")

# Index composition CSVs
INDEX_COMP_DIR      = os.path.join(PROJECT_ROOT, "temps", "csi_index_composition")
SZSE_INDEX_COMP_DIR = os.path.join(PROJECT_ROOT, "temps", "szse_index_composition")

# CSIndex / CNINDEX history CSVs (index OHLCV + PE)
CSINDEX_DIR        = os.path.join(PROJECT_ROOT, "temps", "csindex")
CNINDEX_DIR        = os.path.join(PROJECT_ROOT, "temps", "cnindex_archive")

# SHIBOR + China bond yield curve (debt/bond builds)
SHIBOR_DIR         = os.path.join(PROJECT_ROOT, "temps", "shibor")
CHINABOND_DIR      = os.path.join(PROJECT_ROOT, "temps", "chinabond")

# OTC fund NAV csvs (per-fund fund_nav_<code>.csv + the fund_nav_universe_
# date registry) — downloads.fund.eastmoney.nav's output dir
# (resolve_out_dir("", "fund_nav", out_root) → temps/fund_nav, mkdir on
# demand); loaded by builds.fund into stats.fund_nav. 2026-12-16: the
# constant was referenced by builds.fund but never defined here (a broken
# import) — added at the downloader's own path.
FUND_NAV_DIR       = os.path.join(PROJECT_ROOT, "temps", "fund_nav")

# SZSE options source dir (same as szse_trend for trend CSVs)
SZSE_OPTION_DIR    = SZSE_TREND_DIR

# ---------------------------------------------------------------------------
# SZSE broad-market index codes (supplement CSIndex history)
# ---------------------------------------------------------------------------
SZSE_INDEX_CODES = {"399001", "399006"}  # 深证成指, 创业板指
