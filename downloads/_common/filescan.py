"""Filesystem scanning & validity helpers for cached download files.

Output-dir resolution, file validity/freshness checks, and the filename
date-key scan family ({prefix}_{YYYYMMDD}, {prefix}_{YYYY},
{prefix}_{YYYYMMDD}_{YYYYMMDD} chunks, custom patterns) used by the
download-plan builders in ``plans.py``.
"""
from __future__ import annotations

import csv
import re
from datetime import date, datetime
from pathlib import Path
from typing import Dict, Iterable, Optional, Set, Tuple


MIN_VALID_BYTES = 1024
EMPTY_HTML_MAX_BYTES = 8192

# Project root = three levels up from this module
# (downloads/_common/filescan.py -> _common -> downloads -> <project root>).
# Computed once at import time so all downloaders write ``temps/`` under the
# project root regardless of where the calling script lives in the tree.
_PROJECT_ROOT = Path(__file__).resolve().parents[2]


def resolve_out_dir(
    caller_file: str,
    out_dirname: str,
    out_root: Optional[str] = None,
) -> Path:
    # *caller_file* is kept for backward compatibility but no longer drives
    # the output location — scripts now live at varying depths under
    # ``downloads/``, so the project root is derived from this module's path.
    out_dir = Path(out_root) if out_root else _PROJECT_ROOT / "temps" / out_dirname
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


def is_valid_file(path: Path, *, min_bytes: int = MIN_VALID_BYTES) -> bool:
    try:
        return path.exists() and path.is_file() and path.stat().st_size >= min_bytes
    except OSError:
        return False


def is_fresh_within(
    path: Path, *, hours: float, min_bytes: int = MIN_VALID_BYTES,
) -> bool:
    """Check if a file exists, is valid, and was modified within the last *hours* hours.

    Retry-backoff guard only — NEVER a completeness gate. A download
    timestamp says nothing about whether the source has published newer
    records since (publishes land at arbitrary times of day), so
    skip-decisions must be content-based (see the per-downloader
    csv/record coverage checks); this only bounds how often a code whose
    content check keeps failing re-hits the network.
    """
    if not is_valid_file(path, min_bytes=min_bytes):
        return False
    try:
        age_sec = datetime.now().timestamp() - path.stat().st_mtime
        return age_sec <= hours * 3600
    except OSError:
        return False


def is_error_html(
    content_type: str,
    content: bytes,
    *,
    max_html_bytes: int = EMPTY_HTML_MAX_BYTES,
) -> bool:
    if "html" not in content_type.lower():
        return False
    if len(content) > max_html_bytes:
        return False
    text = content.decode("utf-8", errors="ignore")
    return "错误" in text or "error" in text.lower()


RE_DATEKEY_YYYYMMDD = re.compile(r"_(\d{8})\.(xlsx|xls|csv|md|json)$")
RE_YEARKEY_YYYY = re.compile(r"_(\d{4})\.(xlsx|xls|csv|md|json)$")
# json included: the ChinaMoney repo-fixing chunks are stored as raw JSON
# (with a CSV sibling), and without it the chunk plan read all of them as
# missing on every run — harmless (the loop's own file check skipped
# them) but the plan's cached count was always 0.
RE_CHUNKKEY_RANGE = re.compile(r"_(\d{8})_(\d{8})\.(xlsx|xls|csv|json)$")

RE_DATEKEY_YYYYMMDD_DASH = re.compile(r"_(\d{4}-\d{2}-\d{2})_")


def scan_valid_files(
    out_dir: Path,
    *,
    glob_pattern: str = "*",
    min_bytes: int = MIN_VALID_BYTES,
) -> Dict[Path, int]:
    if not out_dir.exists():
        return {}
    result: Dict[Path, int] = {}
    for p in out_dir.glob(glob_pattern):
        if not p.is_file():
            continue
        try:
            sz = p.stat().st_size
        except OSError:
            continue
        if sz >= min_bytes:
            result[p] = sz
    return result


# Pattern A: {prefix}_{YYYYMMDD}.{ext}
def _extract_datekey(name: str, prefix: str) -> Optional[date]:
    # EXACT-token match: the remainder after `prefix` must be exactly
    # `_<YYYYMMDD>.{ext}` — a plain startswith would let a LONGER prefix's
    # file ({prefix}_plus_20201102.xlsx) count for this prefix (the
    # 2026-11-28 chinabond mtn_aa / mtn_aa_plus cache collision)
    rest = name[len(prefix):] if name.startswith(prefix) else None
    if not rest or not rest.startswith("_"):
        return None
    m = RE_DATEKEY_YYYYMMDD.fullmatch(rest)
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1), "%Y%m%d").date()
    except ValueError:
        return None


def scan_present_day_keys(
    out_dir: Path,
    *,
    prefixes: Iterable[str],
    min_bytes: int = MIN_VALID_BYTES,
    ext_glob: str = "*.xlsx",
) -> Dict[str, Set[date]]:
    present: Dict[str, Set[date]] = {p: set() for p in prefixes}
    valid_files = scan_valid_files(out_dir, glob_pattern=ext_glob, min_bytes=min_bytes)
    for path in valid_files:
        for prefix in prefixes:
            d = _extract_datekey(path.name, prefix)
            if d is not None:
                present[prefix].add(d)
                break
    return present


# Pattern B: {prefix}_{YYYY}.{ext}
def _extract_yearkey(name: str, prefix: str) -> Optional[int]:
    # EXACT-token match (see _extract_datekey) — a longer sibling prefix's
    # file ({prefix}_plus_2020.xlsx) must not count for this prefix
    rest = name[len(prefix):] if name.startswith(prefix) else None
    if not rest or not rest.startswith("_"):
        return None
    m = RE_YEARKEY_YYYY.fullmatch(rest)
    if not m:
        return None
    try:
        return int(m.group(1))
    except ValueError:
        return None


def scan_present_year_keys(
    out_dir: Path,
    *,
    prefixes: Iterable[str],
    min_bytes: int = MIN_VALID_BYTES,
    ext_glob: str = "*.xlsx",
) -> Dict[str, Set[int]]:
    present: Dict[str, Set[int]] = {p: set() for p in prefixes}
    valid_files = scan_valid_files(out_dir, glob_pattern=ext_glob, min_bytes=min_bytes)
    for path in valid_files:
        for prefix in prefixes:
            y = _extract_yearkey(path.name, prefix)
            if y is not None:
                present[prefix].add(y)
                break
    return present


# Pattern C: {prefix}_{YYYYMMDD}_{YYYYMMDD}.{ext}
def _extract_chunkkey(name: str, prefix: str) -> Optional[Tuple[date, date]]:
    # EXACT-token match (see _extract_datekey)
    rest = name[len(prefix):] if name.startswith(prefix) else None
    if not rest or not rest.startswith("_"):
        return None
    m = RE_CHUNKKEY_RANGE.fullmatch(rest)
    if not m:
        return None
    try:
        s = datetime.strptime(m.group(1), "%Y%m%d").date()
        e = datetime.strptime(m.group(2), "%Y%m%d").date()
        return (s, e)
    except ValueError:
        return None


def scan_present_chunk_keys(
    out_dir: Path,
    *,
    prefixes: Iterable[str],
    min_bytes: int = MIN_VALID_BYTES,
    ext_glob: str = "*.xlsx",
) -> Dict[str, Set[Tuple[date, date]]]:
    present: Dict[str, Set[Tuple[date, date]]] = {p: set() for p in prefixes}
    valid_files = scan_valid_files(out_dir, glob_pattern=ext_glob, min_bytes=min_bytes)
    for path in valid_files:
        for prefix in prefixes:
            key = _extract_chunkkey(path.name, prefix)
            if key is not None:
                present[prefix].add(key)
                break
    return present


# Pattern C content: the DATES INSIDE a prefix's {prefix}_{YYYYMMDD}_{YYYYMMDD}.csv
def scan_present_chunk_dates(
    out_dir: Path,
    *,
    prefix: str,
    date_column: str,
    min_bytes: int = MIN_VALID_BYTES,
    date_format: str = "%Y-%m-%d",
) -> Set[date]:
    """The dates a prefix's chunk CSVs actually HOLD — content, not file
    presence (is_fresh_within's rule: a file on disk says nothing about
    whether the source published newer records since it was written).

    Reads one column of every valid ``{prefix}_<YYYYMMDD>_<YYYYMMDD>.csv``
    (the canonical CSVs the builds read). Dates are ISO or slash
    ``YYYY/MM/DD`` (the xlsx conversion writes both); junk rows — the
    SHIBOR export's trailing ``,,,,,,,`` — simply add nothing.
    """
    held: Set[date] = set()
    for path in sorted(scan_valid_files(
            out_dir, glob_pattern=f"{prefix}_*.csv", min_bytes=min_bytes)):
        if _extract_chunkkey(path.name, prefix) is None:
            continue
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as fh:
                reader = csv.reader(fh)
                header = next(reader, None)
                if header is None or date_column not in header:
                    continue
                col = header.index(date_column)
                for row in reader:
                    if len(row) <= col:
                        continue
                    value = row[col].strip()
                    if len(value) < 10:
                        continue
                    try:
                        held.add(datetime.strptime(
                            value[:10].replace("/", "-"), date_format).date())
                    except ValueError:
                        continue
        except (OSError, UnicodeDecodeError, csv.Error):
            continue
    return held


# Pattern D: arbitrary by filename (returns set of valid filenames)
def scan_present_filenames(
    out_dir: Path,
    *,
    glob_pattern: str = "*.md",
    min_bytes: int = 200,
) -> Set[str]:
    valid_files = scan_valid_files(out_dir, glob_pattern=glob_pattern, min_bytes=min_bytes)
    return {p.name for p in valid_files.keys()}


def scan_present_dates_with_pattern(
    out_dir: Path,
    *,
    prefixes: Iterable[str],
    min_bytes: int = MIN_VALID_BYTES,
    ext_glob: str = "*.md",
    date_pattern: re.Pattern = RE_DATEKEY_YYYYMMDD_DASH,
    date_format: str = "%Y-%m-%d",
) -> Dict[str, Set[date]]:
    present: Dict[str, Set[date]] = {p: set() for p in prefixes}
    valid_files = scan_valid_files(out_dir, glob_pattern=ext_glob, min_bytes=min_bytes)
    for path in valid_files:
        for prefix in prefixes:
            if path.name.startswith(prefix + "_"):
                m = date_pattern.search(path.name)
                if m:
                    try:
                        d = datetime.strptime(m.group(1), date_format).date()
                        present[prefix].add(d)
                        break
                    except ValueError:
                        continue
    return present
