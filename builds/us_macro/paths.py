"""builds.us_macro.paths — Multi-source file discovery for the US macro build.

Source data produced by the three US macro download tasks, each with
ordered multi-source failover (readers scan ALL present source files
and merge by priority — consistent with temps-backfill's redundant-tree
contract):

  - temps/us_treasury/:
      yields_<year>.csv        (treasury_gov, priority 30 — primary)
      fred_yields_<year>.csv   (fred,         priority 20 — fallback)
  - temps/us_short_rate/:
      nyfed_sofr_<year>.csv         (nyfed,       priority 30 — SOFR primary)
      nyfed_daily_sofr_<year>.csv   (nyfed_daily, priority 36)
      fred_rates_<year>.csv         (fred,        priority 20 — IORB primary + SOFR fallback)
      fred_daily_rates_<year>.csv   (fred_daily,  priority 22)
  - temps/us_index/:
      sina_{spx,ixic,dji}.csv       (sina,        priority 30 — primary)
      tencent_{spx,ixic,dji}.csv    (tencent,     priority 20 — fallback)
      eastmoney_{spx,ixic,dji}.csv  (eastmoney,   priority 10 — fallback)
      sina_dxy.csv                  (sina,        priority 30 — primary)
      frankfurter_dxy.csv           (frankfurter, priority 20 — fallback)
      eastmoney_dxy.csv             (eastmoney,   priority 10 — fallback)

Any additional ``<src>_<code>.csv`` or ``<src>_yields_<year>.csv`` file
dropped in those directories is also picked up automatically with
default priority 15.
"""
from __future__ import annotations

import glob
import os
from typing import Dict, List

from pydantic import BaseModel, ConfigDict

from _common.build_commons import PROJECT_ROOT

US_TREASURY_DIR: str = os.path.join(PROJECT_ROOT, "temps", "us_treasury")
US_INDEX_DIR: str = os.path.join(PROJECT_ROOT, "temps", "us_index")
US_SHORT_RATE_DIR: str = os.path.join(PROJECT_ROOT, "temps", "us_short_rate")

INDEX_CODES: tuple[str, ...] = ("SPX", "IXIC", "DJI", "DXY")

# Source priority (higher wins on overlapping dates; lower-priority
# sources fill any missing dates or missing tenor cells). Daily
# incremental CSVs (written by downloads_daily) sit above their archive
# counterparts while close-only / partial-tenor fallbacks stay below
# full-OHLCV / full-13-tenor primary sources.
INDEX_SOURCE_PRIORITY: Dict[str, int] = {
    "eastmoney": 10,
    "tencent": 20,
    "frankfurter": 20,
    "frankfurter_daily": 22,
    "sina": 30,
    "tencent_daily": 35,
    "sina_daily": 36,
}
TREASURY_SOURCE_PRIORITY: Dict[str, int] = {
    "fred": 20,
    "fred_daily": 22,
    "eastmoney": 25,
    "eastmoney_daily": 26,
    "treasury_gov": 30,
    "daily": 35,
}
# US overnight rates (temps/us_short_rate/): nyfed carries the official
# SOFR percentiles/volume; fred carries IORB + the SOFR fallback cells —
# the merge is per cell, so the two families complement each other.
SHORT_RATE_SOURCE_PRIORITY: Dict[str, int] = {
    "fred": 20,
    "fred_daily": 22,
    "nyfed": 30,
    "nyfed_daily": 36,
}
DEFAULT_SOURCE_PRIORITY: int = 15


class CsvSourceFile(BaseModel):
    """Typed descriptor for one staged US macro source CSV on disk."""

    model_config = ConfigDict(frozen=True)

    path: str
    source: str
    priority: int


def _infer_treasury_source(filename: str) -> tuple[str, int]:
    lower = filename.lower()
    if lower.startswith("yields_"):
        return "treasury_gov", TREASURY_SOURCE_PRIORITY["treasury_gov"]
    prefix = lower.split("_yields_", 1)[0] if "_yields_" in lower else "unknown"
    return prefix, TREASURY_SOURCE_PRIORITY.get(prefix, DEFAULT_SOURCE_PRIORITY)


def _infer_index_source(filename: str, code: str) -> tuple[str, int]:
    suffix = f"_{code.lower()}.csv"
    lower = filename.lower()
    prefix = lower[:-len(suffix)] if lower.endswith(suffix) else "unknown"
    return prefix, INDEX_SOURCE_PRIORITY.get(prefix, DEFAULT_SOURCE_PRIORITY)


def _infer_short_rate_source(filename: str) -> tuple[str, int]:
    """``nyfed_sofr_2018.csv`` → nyfed · ``fred_rates_2021.csv`` → fred ·
    ``nyfed_daily_sofr_2026.csv`` → nyfed_daily ·
    ``fred_daily_rates_2026.csv`` → fred_daily (the source prefix is
    everything before the ``_sofr_`` / ``_rates_`` series token; the year
    follows it)."""
    lower = filename.lower()
    for token in ("_sofr_", "_rates_"):
        if token in lower:
            prefix = lower.split(token, 1)[0]
            return prefix, SHORT_RATE_SOURCE_PRIORITY.get(
                prefix, DEFAULT_SOURCE_PRIORITY)
    return "unknown", DEFAULT_SOURCE_PRIORITY


def discover_treasury_csvs(
    treasury_dir: str = US_TREASURY_DIR,
) -> List[CsvSourceFile]:
    """Discover all US Treasury source CSVs sorted lowest-priority first."""
    paths = sorted(set(
        glob.glob(os.path.join(treasury_dir, "yields_*.csv"))
        + glob.glob(os.path.join(treasury_dir, "*_yields_*.csv"))
    ))
    files: List[CsvSourceFile] = []
    for p in paths:
        src, prio = _infer_treasury_source(os.path.basename(p))
        files.append(CsvSourceFile(path=p, source=src, priority=prio))
    files.sort(key=lambda f: (f.priority, f.path))
    return files


def discover_index_csvs(
    index_dir: str = US_INDEX_DIR,
) -> Dict[str, List[CsvSourceFile]]:
    """Discover all source CSVs per index code, sorted lowest-priority first."""
    by_code: Dict[str, List[CsvSourceFile]] = {}
    for code in INDEX_CODES:
        pattern = os.path.join(index_dir, f"*_{code.lower()}.csv")
        files: List[CsvSourceFile] = []
        for p in sorted(glob.glob(pattern)):
            src, prio = _infer_index_source(os.path.basename(p), code)
            files.append(CsvSourceFile(path=p, source=src, priority=prio))
        files.sort(key=lambda f: (f.priority, f.path))
        by_code[code] = files
    return by_code


def discover_short_rate_csvs(
    short_rate_dir: str = US_SHORT_RATE_DIR,
) -> List[CsvSourceFile]:
    """Discover all US overnight-rate source CSVs (``*_sofr_<year>.csv`` +
    ``*_rates_<year>.csv``), sorted lowest-priority first."""
    paths = sorted(set(
        glob.glob(os.path.join(short_rate_dir, "*_sofr_*.csv"))
        + glob.glob(os.path.join(short_rate_dir, "*_rates_*.csv"))
    ))
    files: List[CsvSourceFile] = []
    for p in paths:
        src, prio = _infer_short_rate_source(os.path.basename(p))
        files.append(CsvSourceFile(path=p, source=src, priority=prio))
    files.sort(key=lambda f: (f.priority, f.path))
    return files
