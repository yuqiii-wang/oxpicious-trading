"""builds.us_macro.paths — Source file paths for the US macro build.

Source data produced by the two separate download tasks (one data, one
source each):
  - temps/us_treasury/yields_<year>.csv   (downloads.macro.ustreasury —
    home.treasury.gov daily par yield curve, one file per year, the 13
    published tenor columns)
  - temps/us_index/eastmoney_<code>.csv   (downloads.macro.us_index —
    eastmoney push2his kline API; SPX / IXIC / DJI)

The csv stems MUST match the downloaders' registries (the CSV_COLUMNS /
EASTMONEY_SYMBOLS sync points in their _endpoints.py modules).
"""
from __future__ import annotations

import glob
import os

from _common.build_commons import PROJECT_ROOT

US_TREASURY_DIR: str = os.path.join(PROJECT_ROOT, "temps", "us_treasury")
US_INDEX_DIR: str = os.path.join(PROJECT_ROOT, "temps", "us_index")

# One file per source year, ascending — the treasury downloader's output.
TREASURY_YEAR_CSVS: list[str] = sorted(
    glob.glob(os.path.join(US_TREASURY_DIR, "yields_*.csv")))

# Per-index CSVs — the stats.us_index code → downloader csv_stem.
INDEX_CSV_STEMS: dict[str, str] = {
    "SPX": "eastmoney_spx",
    "IXIC": "eastmoney_ixic",
    "DJI": "eastmoney_dji",
}
INDEX_CODES: tuple[str, ...] = tuple(INDEX_CSV_STEMS)

INDEX_CSVS: dict[str, str] = {
    code: os.path.join(US_INDEX_DIR, f"{stem}.csv")
    for code, stem in INDEX_CSV_STEMS.items()
}
