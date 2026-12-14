"""builds.pboc_stats.paths — source discovery for the PBoC monthly
statistics build.

One source per (table slug, year): the downloader
(downloads.macro.pboc.stats) saves each year file as
``temps/pboc_stats/pboc_stats_{slug}_{year}.xlsx|xls`` plus its
``.meta.json`` sidecar, and converts it to CSV —
``pboc_stats_{slug}_{year}.csv`` for a single-sheet workbook, or one
``pboc_stats_{slug}_{year}__{sheet}.csv`` per sheet for a multi-sheet
one (the older ``.xls`` archives carry empty Sheet2 / Sheet3; only
Sheet1 holds the table).

A year file is a LIVING document the PBoC republishes under a new URL at
every monthly release, and a republication may switch extension — so a
target can hold an older ``.xls`` AND a newer ``.xlsx`` (nothing under
temps/ is ever deleted; the downloader overwrites in place). The build
reads ONE of them: the original with the NEWEST ``download_date`` in its
meta sidecar (file mtime when the sidecar is missing) that has at least
one converted CSV. Every file on disk stays in place.
"""
from __future__ import annotations

import json
import logging
import os
import re
from typing import Dict, List, Optional

from pydantic import BaseModel

from _common.build_commons import PROJECT_ROOT

logger = logging.getLogger(__name__)

PBOC_STATS_DIR: str = os.path.join(PROJECT_ROOT, "temps", "pboc_stats")

STATS_FILE_PREFIX = "pboc_stats"

# pboc_stats_{slug}_{year}.xlsx | .xls | .csv  (NOT the __Sheet CSVs)
RE_TARGET_FILE = re.compile(
    rf"^{STATS_FILE_PREFIX}_(.+)_(\d{{4}})\.(xlsx|xls|csv)$"
)


class PbocSourceFile(BaseModel):
    """The CSV(s) one (slug, year) target is read from."""
    slug: str
    year: int
    #: The converted CSV(s) to parse, in sheet order — the parser takes
    #: the first one that yields a table.
    csv_paths: tuple[str, ...]
    #: The original workbook (or the bare CSV) they come from — log lines.
    origin: str


def _target_of(name: str) -> Optional[tuple[str, int, str]]:
    m = RE_TARGET_FILE.match(name)
    if not m:
        return None
    return m.group(1), int(m.group(2)), m.group(3)


def _download_key(path: str) -> tuple[int, str]:
    """(has_meta, sort key) — the meta sidecar's download_date when there
    is one, else the file mtime; a dated sidecar always outranks a
    sidecar-less file of the same target."""
    meta_path = path + ".meta.json"
    try:
        with open(meta_path, "r", encoding="utf-8") as fh:
            meta = json.load(fh)
        return (1, str(meta.get("download_date", "")))
    except (OSError, ValueError):
        return (0, f"{os.path.getmtime(path):.0f}")


def _csv_conversions(original: str) -> List[str]:
    """The CSVs converted from THIS workbook: the single-sheet CSV, else
    every ``__Sheet`` CSV in sheet order — in either case only those at
    least as new as the workbook. A republication can change a workbook's
    sheet count, leaving an older ``{stem}.csv`` beside fresh
    ``__Sheet`` CSVs (nothing under temps/ is deleted); a leftover must
    never be read as the current publication. With no mtime evidence at
    all (no CSV as new as the workbook) every CSV of the stem is
    returned and the parser takes the first that yields a table."""
    folder, name = os.path.split(original)
    stem = name.rsplit(".", 1)[0]
    single = os.path.join(folder, stem + ".csv")
    candidates = ([single] if os.path.isfile(single) else []) + sorted(
        os.path.join(folder, entry) for entry in os.listdir(folder)
        if entry.startswith(stem + "__") and entry.endswith(".csv"))
    try:
        workbook_mtime = os.path.getmtime(original) - 2.0
        fresh = [p for p in candidates if os.path.getmtime(p) >= workbook_mtime]
    except OSError:
        return candidates
    return fresh or candidates


def discover_source_files(out_dir: str = PBOC_STATS_DIR) -> Dict[tuple[str, int], PbocSourceFile]:
    """{(slug, year): PbocSourceFile} for every target on disk — the
    newest-download original that has converted CSV(s) wins a target with
    more than one original (see the module docstring)."""
    originals: Dict[tuple[str, int], List[str]] = {}
    bare_csvs: Dict[tuple[str, int], str] = {}
    if not os.path.isdir(out_dir):
        return {}

    for name in sorted(os.listdir(out_dir)):
        target = _target_of(name)
        if target is None:
            continue
        slug, year, ext = target
        path = os.path.join(out_dir, name)
        if not os.path.isfile(path):
            continue
        if ext == "csv":
            bare_csvs[(slug, year)] = path
        else:
            originals.setdefault((slug, year), []).append(path)

    found: Dict[tuple[str, int], PbocSourceFile] = {}
    for target in sorted(set(originals) | set(bare_csvs)):
        slug, year = target
        chosen: Optional[str] = None
        csvs: List[str] = []
        # newest download first; the first one that was converted wins
        for original in sorted(originals.get(target, []), key=_download_key, reverse=True):
            csvs = _csv_conversions(original)
            if csvs:
                chosen = original
                break
        if chosen is None and target in bare_csvs:
            chosen = bare_csvs[target]
            csvs = [chosen]
        if chosen is None:
            logger.warning(
                "    [%s %d] no converted CSV for %s — target skipped "
                "(rerun downloads.macro.pboc.stats)",
                slug, year, originals.get(target))
            continue
        others = [p for p in originals.get(target, []) if p != chosen]
        if others:
            logger.info(
                "    [%s %d] newest publication %s chosen over %s",
                slug, year, os.path.basename(chosen),
                ", ".join(os.path.basename(p) for p in others))
        found[target] = PbocSourceFile(
            slug=slug, year=year, csv_paths=tuple(csvs),
            origin=os.path.basename(chosen))
    return found
