"""Chinabond DAY-file reader — the per-date schema the deep-history crawl
stages (user-directed 2026-12-17, the day-endpoint archive walk).

The yield site's year export serves ONLY the current year (the
``downYearBzqxList`` page advertices exactly one link per curve — the
current year; a ``year=2018`` request answers with the 2026 workbook),
so the 2018–2019 deep history is crawled through the DAY endpoint
(``downBzqxDetail`` with ``workTime``) one date per request. Its
converted CSVs land beside the year files under temps/chinabond with the
SAME ``chinabond_bzqx_<curve>_`` prefix family, distinguished by the
8-digit date suffix::

    chinabond_bzqx_treasury_bond_2018.xlsx      # year file (4-digit)
    chinabond_bzqx_treasury_bond_20180605.xlsx  # day file (8-digit)

The day schema differs from the year schema (no 日期 column — the date
is the filename; no 标准期限说明 tokens — the numeric 标准期限(年)
column instead)::

    曲线名称,标准期限(年),收益率(%)
    中债国债收益率曲线(到期),0,2.6212
    中债国债收益率曲线(到期),0.08,2.9871

The numeric→token mapping is DATA-GROUNDED, extracted from the year
files' own (标准期限说明, 标准期限(年)) pairs (2026-12-17; the site
rounds the year fraction to 2dp)::

    0→0d  0.02→7d  0.04→14d  0.08→1m  0.17→2m  0.25→3m  0.5→6m
    0.75→9m  1→1y  2→2y  3→3y  4→4y  5→5y  6→6y  7→7y  8→8y
    9→9y  10→10y  15→15y  20→20y  30→30y  40→40y  50→50y

An unmapped numeric drops the row with a warning — the same contract as
the token readers (the vocabulary IS the verified site union; an unknown
numeric means the site changed and the row must not silently mis-tenor).
"""
from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from downloads._common import read_build_csv

# The 8-digit day-file suffix (vs the year files' 4-digit one).
DAY_CSV_RE = re.compile(r"^chinabond_bzqx_[a-z0-9_]+_(\d{8})\.csv$")

# 标准期限(年) (rounded to 2dp by the site) → the 标准期限说明 token the
# year files carry and every downstream reader keys on.
CHINABOND_NUMERIC_TENOR_TOKEN: dict[float, str] = {
    0.0: "0d",
    0.02: "7d",
    0.04: "14d",
    0.08: "1m",
    0.17: "2m",
    0.25: "3m",
    0.5: "6m",
    0.75: "9m",
    1.0: "1y",
    2.0: "2y",
    3.0: "3y",
    4.0: "4y",
    5.0: "5y",
    6.0: "6y",
    7.0: "7y",
    8.0: "8y",
    9.0: "9y",
    10.0: "10y",
    15.0: "15y",
    20.0: "20y",
    30.0: "30y",
    40.0: "40y",
    50.0: "50y",
}


def is_day_csv_name(basename: str) -> bool:
    """True when *basename* is a chinabond DAY-file CSV (8-digit suffix)."""
    return DAY_CSV_RE.match(basename) is not None


def day_csv_date(basename: str) -> date | None:
    """The day file's session date — the filename's 8-digit suffix."""
    m = DAY_CSV_RE.match(basename)
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1), "%Y%m%d").date()
    except ValueError:
        return None


def read_day_csv_long(path: str | Path) -> pd.DataFrame | None:
    """One chinabond DAY-file CSV → a LONG frame [日期, 标准期限说明,
    收益率(%)] — the year-schema columns the downstream readers pivot.

    The date comes from the filename (the day schema carries none); the
    tenor tokens come from the numeric 标准期限(年) column through
    :data:`CHINABOND_NUMERIC_TENOR_TOKEN` (float-rounded 2dp keys; the
    site's own values, e.g. ``0.08`` for 1m). Returns None when the file
    is unreadable or carries no usable rows.
    """
    basename = Path(path).name
    day = day_csv_date(basename)
    if day is None:
        return None
    try:
        df = read_build_csv(path, dtype={"曲线名称": str, "标准期限(年)": str})
    except Exception:
        return None
    if df is None or len(df) == 0:
        return None
    numeric = pd.to_numeric(df["标准期限(年)"], errors="coerce")
    token = numeric.round(2).map(CHINABOND_NUMERIC_TENOR_TOKEN)
    n_unknown = int(token.isna().sum())
    if n_unknown:
        import logging
        logging.getLogger(__name__).warning(
            "[CHINABOND-DAY] %s: %d rows with unmapped numeric tenors dropped",
            basename, n_unknown,
        )
    df["标准期限说明"] = token
    df["收益率(%)"] = pd.to_numeric(df["收益率(%)"], errors="coerce")
    df = df.dropna(subset=["标准期限说明", "收益率(%)"])
    if len(df) == 0:
        return None
    df["日期"] = day.isoformat()
    return df[["日期", "标准期限说明", "收益率(%)"]]
