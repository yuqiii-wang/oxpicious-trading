"""builds.us_macro.csv_converter — Multi-source CSV normalizer & merger
for the US macro build (US Treasury yields + US equity/dollar indices +
the US overnight rates SOFR/IORB).

Handles both canonical downloader CSVs and raw/variant source schemas:
  - Index CSVs (sina / tencent / eastmoney / frankfurter / raw OHLCV):
    case-insensitive header aliases (date/d/observation_date, open/o,
    high/h, low/l, close/c/value, volume/v), comma-thousands cleaning,
    ISO and US date formats, and priority-ordered deduplication on
    (code, date) so primary sources win on overlaps while fallback
    sources seamlessly fill missing dates.
  - Treasury CSVs (home.treasury.gov / FRED DGS* / canonical yields):
    maps canonical ``us_1m..us_30y``, treasury.gov ``1 Mo..30 Yr``, and
    FRED ``DGS1MO..DGS30`` headers into one schema and merges per date
    taking the highest-priority non-null value per tenor cell.
  - Short-rate CSVs (NY Fed SOFR / FRED SOFR+IORB / canonical): the same
    per-cell priority merge over the nyfed (rate + percentiles + volume)
    and fred (SOFR + IORB) families, plus the derived SOFR−IORB spread.
"""
from __future__ import annotations

import csv
import logging
from typing import Dict, List, Optional

import pandas as pd

from _common.df_utils import grouped_shift
from builds.us_macro.paths import CsvSourceFile

logger = logging.getLogger(__name__)

TENOR_COLS: List[str] = [
    "us_1m", "us_2m", "us_3m", "us_4m", "us_6m", "us_1y",
    "us_2y", "us_3y", "us_5y", "us_7y", "us_10y", "us_20y",
    "us_30y",
]
OHLCV_COLS: List[str] = ["open", "high", "low", "close", "volume"]
SHORT_RATE_COLS: List[str] = [
    "sofr", "sofr_p1", "sofr_p25", "sofr_p75", "sofr_p99",
    "sofr_volume_bn", "iorb",
]

_INDEX_COL_ALIASES: Dict[str, str] = {
    "date": "date",
    "d": "date",
    "observation_date": "date",
    "trade_date": "date",
    "datetime": "date",
    "time": "date",
    "open": "open",
    "o": "open",
    "open_price": "open",
    "high": "high",
    "h": "high",
    "high_price": "high",
    "low": "low",
    "l": "low",
    "low_price": "low",
    "close": "close",
    "c": "close",
    "close_price": "close",
    "adj close": "close",
    "adj_close": "close",
    "value": "close",
    "volume": "volume",
    "v": "volume",
    "vol": "volume",
}

_TREASURY_COL_ALIASES: Dict[str, str] = {
    "date": "date",
    "observation_date": "date",
    # Canonical columns
    **{c: c for c in TENOR_COLS},
    # Raw home.treasury.gov headers
    "1 mo": "us_1m",
    "2 mo": "us_2m",
    "3 mo": "us_3m",
    "4 mo": "us_4m",
    "6 mo": "us_6m",
    "1 yr": "us_1y",
    "2 yr": "us_2y",
    "3 yr": "us_3y",
    "5 yr": "us_5y",
    "7 yr": "us_7y",
    "10 yr": "us_10y",
    "20 yr": "us_20y",
    "30 yr": "us_30y",
    # Raw FRED H.15 headers
    "dgs1mo": "us_1m",
    "dgs2mo": "us_2m",
    "dgs3mo": "us_3m",
    "dgs4mo": "us_4m",
    "dgs6mo": "us_6m",
    "dgs1": "us_1y",
    "dgs2": "us_2y",
    "dgs3": "us_3y",
    "dgs5": "us_5y",
    "dgs7": "us_7y",
    "dgs10": "us_10y",
    "dgs20": "us_20y",
    "dgs30": "us_30y",
}

_SHORT_RATE_COL_ALIASES: Dict[str, str] = {
    "date": "date",
    "observation_date": "date",
    # Canonical columns
    **{c: c for c in SHORT_RATE_COLS},
    # Raw NY Fed JSON keys (in case a raw NY Fed export lands in temps)
    "percentrate": "sofr",
    "percentpercentile1": "sofr_p1",
    "percentpercentile25": "sofr_p25",
    "percentpercentile75": "sofr_p75",
    "percentpercentile99": "sofr_p99",
    "volumeinbillions": "sofr_volume_bn",
    # Raw FRED series headers
    "sofr": "sofr",
    "iorb": "iorb",
}


def _read_csv_header(path: str) -> List[str]:
    """Read the CSV header row on host so column-alias resolution never
    triggers a cudf Index transfer fallback."""
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        return next(csv.reader(fh), [])


def _clean_date_series(series: pd.Series) -> pd.Series:
    """Parse ISO YYYY-MM-DD dates on GPU without fallback, falling back
    to US MM/DD/YYYY or flexible parsing only for non-ISO source CSVs."""
    trimmed = series.astype(str).str.strip()
    try:
        return pd.to_datetime(trimmed, format="%Y-%m-%d")
    except ValueError:
        pass
    try:
        return pd.to_datetime(trimmed, format="%m/%d/%Y")
    except ValueError:
        pass
    parsed = pd.to_datetime(trimmed, format="%Y-%m-%d", errors="coerce")
    if parsed.isna().any():
        us_parsed = pd.to_datetime(trimmed, format="%m/%d/%Y", errors="coerce")
        parsed = parsed.fillna(us_parsed)
    if parsed.isna().any():
        parsed = parsed.fillna(pd.to_datetime(trimmed, errors="coerce"))
    return parsed


def _clean_numeric_series(series: pd.Series) -> pd.Series:
    """Strip comma thousands and coerce missing sentinels to float64 NaN."""
    cleaned = series.astype(str).str.strip().str.replace(",", "", regex=False)
    return pd.to_numeric(cleaned, errors="coerce")


class IndexCsvConverter:
    """Normalize and priority-merge multi-source US index CSVs."""

    def read_source(
        self, src_file: CsvSourceFile, code: str,
    ) -> Optional[pd.DataFrame]:
        raw_cols = _read_csv_header(src_file.path)
        if not raw_cols:
            logger.warning("    [%s:%s] empty CSV %s — skipped",
                           code, src_file.source, src_file.path)
            return None

        rename_map: Dict[str, str] = {}
        seen_targets: set[str] = set()
        for raw_col in raw_cols:
            norm = str(raw_col).lstrip("\ufeff").strip().lower()
            target = _INDEX_COL_ALIASES.get(norm)
            if target and target not in seen_targets:
                rename_map[raw_col] = target
                seen_targets.add(target)

        if "date" not in seen_targets or "close" not in seen_targets:
            logger.warning(
                "    [%s:%s] missing date/close columns in %s — skipped",
                code, src_file.source, src_file.path,
            )
            return None

        df = pd.read_csv(src_file.path, dtype=str, encoding="utf-8-sig")
        if df is None or len(df) == 0:
            logger.warning("    [%s:%s] empty CSV %s — skipped",
                           code, src_file.source, src_file.path)
            return None
        df = df.rename(columns=rename_map)

        out = pd.DataFrame()
        out["date"] = _clean_date_series(df["date"])
        for col in OHLCV_COLS:
            if col in seen_targets:
                out[col] = _clean_numeric_series(df[col])
            else:
                out[col] = float("nan")
        out = out.dropna(subset=["date", "close"]).copy()
        if len(out) == 0:
            return None
        out["code"] = code
        out["_src_priority"] = src_file.priority
        return out

    def load_and_merge(
        self, sources_by_code: Dict[str, List[CsvSourceFile]],
    ) -> Optional[pd.DataFrame]:
        frames: List[pd.DataFrame] = []
        for code, src_files in sources_by_code.items():
            if not src_files:
                logger.error("    [FATAL] no source CSVs found for %s", code)
                return None
            code_frames: List[pd.DataFrame] = []
            for sf in src_files:
                part = self.read_source(sf, code)
                if part is not None and len(part) > 0:
                    code_frames.append(part)
                    logger.info(
                        "    [%s] loaded %d rows from %s (priority=%d)",
                        code, len(part), sf.source, sf.priority,
                    )
            if not code_frames:
                logger.error("    [FATAL] all source CSVs empty/unusable for %s", code)
                return None
            frames.extend(code_frames)

        df = pd.concat(frames, ignore_index=True)
        # Highest priority wins on duplicate (code, date); fallback sources
        # supply any dates missing from higher-priority CSVs.
        df = (
            df.sort_values(["code", "date", "_src_priority"])
            .drop_duplicates(["code", "date"], keep="last")
            .drop(columns=["_src_priority"])
            .sort_values(["code", "date"])
            .reset_index(drop=True)
        )
        grouped_shift(df, "code", "close", "prev_close", periods=1)
        df["change"] = df["close"] - df["prev_close"]
        df["change_pct"] = (df["close"] / df["prev_close"] - 1.0) * 100.0
        return df


class TreasuryCsvConverter:
    """Normalize and priority-merge multi-source US Treasury yield CSVs."""

    def read_source(self, src_file: CsvSourceFile) -> Optional[pd.DataFrame]:
        raw_cols = _read_csv_header(src_file.path)
        if not raw_cols:
            return None

        rename_map: Dict[str, str] = {}
        seen_targets: set[str] = set()
        for raw_col in raw_cols:
            norm = str(raw_col).lstrip("\ufeff").strip().lower()
            target = _TREASURY_COL_ALIASES.get(norm)
            if target and target not in seen_targets:
                rename_map[raw_col] = target
                seen_targets.add(target)

        if "date" not in seen_targets:
            logger.warning(
                "    [treasury:%s] missing date column in %s — skipped",
                src_file.source, src_file.path,
            )
            return None

        df = pd.read_csv(src_file.path, dtype=str, encoding="utf-8-sig")
        if df is None or len(df) == 0:
            return None
        df = df.rename(columns=rename_map)

        out = pd.DataFrame()
        out["date"] = _clean_date_series(df["date"])
        for col in TENOR_COLS:
            if col in seen_targets:
                out[col] = _clean_numeric_series(df[col])
            else:
                out[col] = float("nan")
        out = out.dropna(subset=["date"]).copy()
        if len(out) == 0:
            return None
        out["_src_priority"] = src_file.priority
        return out

    def load_and_merge(
        self, src_files: List[CsvSourceFile],
    ) -> Optional[pd.DataFrame]:
        if not src_files:
            return None
        frames: List[pd.DataFrame] = []
        for sf in src_files:
            part = self.read_source(sf)
            if part is not None and len(part) > 0:
                frames.append(part)
        if not frames:
            return None

        df = pd.concat(frames, ignore_index=True)
        # Sort lowest-priority → highest-priority, then groupby.last() picks
        # the highest-priority non-null value per tenor cell per date.
        df = (
            df.sort_values(["date", "_src_priority"])
            .groupby("date", sort=True, as_index=False)[TENOR_COLS]
            .last()
        )
        df["term_spread_2s10s"] = df["us_10y"] - df["us_2y"]
        df["term_spread_3m10s"] = df["us_10y"] - df["us_3m"]
        return df.sort_values("date").reset_index(drop=True)


class ShortRateCsvConverter:
    """Normalize and priority-merge the US overnight-rate CSVs (SOFR +
    IORB). The nyfed family carries rate + percentiles + volume, the fred
    family carries SOFR + IORB — groupby.last() picks the highest-priority
    non-null value PER CELL, so nyfed wins the SOFR fields wherever
    present while fred supplies IORB and any SOFR fallback cells."""

    def read_source(self, src_file: CsvSourceFile) -> Optional[pd.DataFrame]:
        raw_cols = _read_csv_header(src_file.path)
        if not raw_cols:
            return None

        rename_map: Dict[str, str] = {}
        seen_targets: set[str] = set()
        for raw_col in raw_cols:
            norm = str(raw_col).lstrip("\ufeff").strip().lower()
            target = _SHORT_RATE_COL_ALIASES.get(norm)
            if target and target not in seen_targets:
                rename_map[raw_col] = target
                seen_targets.add(target)

        if "date" not in seen_targets:
            logger.warning(
                "    [short-rate:%s] missing date column in %s — skipped",
                src_file.source, src_file.path,
            )
            return None

        df = pd.read_csv(src_file.path, dtype=str, encoding="utf-8-sig")
        if df is None or len(df) == 0:
            return None
        df = df.rename(columns=rename_map)

        out = pd.DataFrame()
        out["date"] = _clean_date_series(df["date"])
        for col in SHORT_RATE_COLS:
            if col in seen_targets:
                out[col] = _clean_numeric_series(df[col])
            else:
                out[col] = float("nan")
        # Keep rows carrying ANY series value (a fred row may hold only
        # iorb before SOFR publishes for that date; the build's frontier
        # refresh re-visits it the next run).
        out = out.dropna(subset=["date"]).dropna(subset=SHORT_RATE_COLS,
                                                 how="all").copy()
        if len(out) == 0:
            return None
        out["_src_priority"] = src_file.priority
        return out

    def load_and_merge(
        self, src_files: List[CsvSourceFile],
    ) -> Optional[pd.DataFrame]:
        if not src_files:
            return None
        frames: List[pd.DataFrame] = []
        for sf in src_files:
            part = self.read_source(sf)
            if part is not None and len(part) > 0:
                frames.append(part)
                logger.info(
                    "    [short-rate] loaded %d rows from %s (priority=%d)",
                    len(part), sf.source, sf.priority,
                )
        if not frames:
            return None

        df = pd.concat(frames, ignore_index=True)
        # Same per-cell priority merge as the treasury curve: lowest
        # priority first, groupby.last() keeps the highest-priority
        # non-null value per column per date (nyfed SOFR fields over fred
        # cells; fred IORB over nyfed's always-NULL iorb).
        df = (
            df.sort_values(["date", "_src_priority"])
            .groupby("date", sort=True, as_index=False)[SHORT_RATE_COLS]
            .last()
        )
        # Derived here (the term-spread precedent; the UI stays a pure
        # data surface): market rate minus the administered rate, in
        # percentage points. NaN wherever IORB is unpublished (pre-2021).
        df["sofr_iorb_spread"] = df["sofr"] - df["iorb"]
        return df.sort_values("date").reset_index(drop=True)
